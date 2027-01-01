"""The healing loop: a known failure repaired by a known repair, by a rule a file gives.

    pubfleet healing --check FILE
    pubfleet heal floors FLOORS [--rules FILE] [--no-trial] [--out FILE]

One loop for every use: heal_floors.py, and nightly_causes.py, which repairs nothing. A use looks and names what is wrong,
each by a cause of its own. The loop finds the cause's rule, runs the repair the rule
names, looks again, and undoes the repair when what it was for is still there, something
new is wrong, or a file outside the use's own changed. One repair at a time.

The rules file (release-state's healing.json) says which repair and how far, never how:

    {"version": 1, "rules": {
      "floors/exact-override": {"repair": "raise-override", "within": "major", "mode": "heal",
                                "why": "an exact version beats the range the nightly adds"}}}

- `mode`: `report` changes nothing, `propose` leaves the pull request for a person to merge,
  `heal` lets it merge where the nightly merges anyway. A repair has a highest mode of its
  own here in code. A run with `--no-trial` makes no repair at `propose`: what it changes
  merges by itself.
- `within` is what the repair may cross, and only what the repair allows.
- A rule at `report` may leave `repair` and `within` out: it records the decision that a
  person handles this cause, and no issue asks for a rule any more (healing_issues.py).
- `why` is one sentence, for a person. It names no repository: the nightly's logs are public.

It has no conditions: what needs one is a cause of its own. The file can only take away.
Where it can't be read, or a rule in it can't be used, what it is about is reported and
nothing else changes: the ordinary work of the night doesn't depend on it.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .git import git

NAME = "pubfleet healing"
VERSION = 1
# What a repair or a look may raise: pubrules ends a command it can't finish with SystemExit.
STOPS = (Exception, SystemExit)
# From the least to the most a rule may do by itself.
MODES = ("report", "propose", "heal")
KEYS = {"repair", "within", "mode", "why"}
# owner/name, name#12 and an address: how a repository is named.
REPOSITORY = re.compile(r"[\w.-]/[\w.-]|[\w-]#\d|://")


@dataclass(frozen=True)
class Found:
    """One thing wrong: its cause by name, what it is about (a package), the line that says
    it to a person, whatever the use's repairs need to know of it, and the facts of it that
    are recorded beside its cause (for floors, the floor and since when)."""
    cause: str
    about: str
    line: str
    data: Any = field(default=None, compare=False)
    facts: Mapping[str, str] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class Repair:
    """One kind of change. `run` makes it, and returns why it could not, or nothing."""
    run: Callable[[Found], str]
    within: tuple[str, ...] = ("major",)
    most: str = "heal"


@dataclass(frozen=True)
class Column:
    """One fact of what a cause holds, in an issue's table: where it is told, its heading, its
    shape, and the words for it when it isn't known (none: it must be)."""
    key: str
    title: str
    shape: re.Pattern[str]
    empty: str = ""


# The repository, which every use's table says.
IN = Column("repo", "Repository", re.compile(r"[\w.-]{1,100}/[\w.-]{1,100}", re.A))


@dataclass(frozen=True)
class Use:
    """What a use brings: its causes, each with what it says to a person, its repairs, how
    it looks, the files a repair of what was found may change, from the root, and the causes
    that go by themselves, which nobody needs to make a rule for. Then what its issues say
    (healing_issues.py): the sentence above the table, the table's columns, and the causes
    that want a name of their own here, not a rule, which would silence every later one."""
    name: str
    causes: Mapping[str, str]
    repairs: Mapping[str, Repair]
    look: Callable[[], list[Found]] = list
    files: Callable[[Found], list[str]] = lambda _: []
    passing: frozenset[str] = frozenset()
    holds: str = "It holds these:"
    columns: tuple[Column, ...] = ()
    unnamed: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Repaired:
    found: Found
    repair: str
    mode: str


@dataclass
class Outcome:
    repaired: list[Repaired] = field(default_factory=list)
    left: list[Found] = field(default_factory=list)

    def record(self, causes: Mapping[str, str]) -> dict:
        """What the scripts and the message read: names and lines, no data of the use's."""
        def said(f: Found) -> dict:
            return {"cause": f.cause, "says": causes[f.cause], "about": f.about, "line": f.line, **f.facts}

        return {"repaired": [said(r.found) | {"repair": r.repair, "mode": r.mode} for r in self.repaired],
                "left": [said(f) for f in self.left]}


def rule_problems(cause: str, rule: Any, uses: Mapping[str, Use]) -> list[str]:
    """What is wrong with one rule: empty when it can be used."""
    use = uses.get(cause.partition("/")[0])
    if use is None or cause not in use.causes:
        return [f"{cause}: no such cause"]
    if cause in use.unnamed:
        return [f"{cause}: it wants a name of its own in pubfleet, and a rule would silence every later one"]
    if not isinstance(rule, dict):
        return [f"{cause}: not an object"]
    out = [f"{cause}: {key} is not a setting" for key in sorted(set(rule) - KEYS)]
    mode, repair = rule.get("mode"), use.repairs.get(str(rule.get("repair")))
    if mode not in MODES:
        out.append(f"{cause}: mode is one of {', '.join(MODES)}")
    if mode == "report" and not {"repair", "within"} & set(rule):
        pass  # a person handles it
    elif repair is None:
        out.append(f"{cause}: {rule.get('repair')} is not a repair; {use.name} has {', '.join(sorted(use.repairs)) or 'none'}")
    else:
        if rule.get("within") not in repair.within:
            out.append(f"{cause}: within is one of {', '.join(repair.within)} for {rule['repair']}")
        if mode in MODES and MODES.index(mode) > MODES.index(repair.most):
            out.append(f"{cause}: {rule['repair']} goes no further than {repair.most}")
    why = rule.get("why")
    if not isinstance(why, str) or not why.strip():
        out.append(f"{cause}: why is missing")
    elif REPOSITORY.search(why):
        out.append(f"{cause}: why names a repository, and the nightly's logs are public")
    return out


def read(path: Path | None, uses: Mapping[str, Use]) -> tuple[dict[str, dict], list[str]]:
    """The rules that can be used, and what is wrong with the file or the others."""
    if path is None:
        return {}, []
    try:
        block = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {}, [f"the rules can't be read: {e}"]
    if not isinstance(block, dict) or block.get("version") != VERSION or not isinstance(block.get("rules"), dict):
        return {}, [f'the rules are not {{"version": {VERSION}, "rules": {{…}}}}']
    problems = [f"{key} is not a setting" for key in sorted(set(block) - {"version", "rules"})]
    rules = {}
    for cause, rule in block["rules"].items():
        if found := rule_problems(cause, rule, uses):
            problems += found
        else:
            rules[cause] = rule
    return rules, problems


def check(path: Path, uses: Mapping[str, Use]) -> int:
    rules, problems = read(path, uses)
    for p in problems:
        print(f"{NAME}: {p}", file=sys.stderr)
    if problems:
        return 1
    print(f"{len(rules)} {'rule' if len(rules) == 1 else 'rules'}, sound")
    return 0


def changed(root: Path) -> dict[str, bytes | None]:
    """Each file that differs from the commit, with what it holds; None when it is gone."""
    said = git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
    paths = [entry[3:] for entry in said.text().split("\0") if entry]
    return {p: (root / p).read_bytes() if (root / p).is_file() else None for p in paths}


def put_back(root: Path, before: dict[str, bytes | None], now: dict[str, bytes | None]) -> None:
    """The working tree as it was `before`."""
    for path in now.keys() | before.keys():
        if path in before:
            data = before[path]
        else:  # it was as committed, or was not there
            shown = git(root, "show", f"HEAD:{path}", missing=(128,))
            data = shown.stdout if shown.ok else None
        if data is None:
            (root / path).unlink(missing_ok=True)
        elif not (root / path).is_file() or (root / path).read_bytes() != data:
            (root / path).write_bytes(data)


def reason(error: BaseException) -> str:
    """An error in one short line."""
    said = (str(error).strip().splitlines() or [""])[0]
    return f"{type(error).__name__}{': ' if said else ''}{said[:200]}"


def prove(root: Path, use: Use, one: Found, repair: Repair, before: dict[str, bytes | None]) -> str:
    """Make one repair and look again: why it can't stay, or nothing."""
    wrong = set(use.look())
    if why := repair.run(one):
        return why
    now, allowed = changed(root), set(use.files(one))
    if outside := sorted(p for p in now.keys() | before.keys() if now.get(p) != before.get(p) and p not in allowed):
        return f"it changed {', '.join(outside)}"
    after = set(use.look())
    if one in after:
        return "it did not help"
    if new := sorted(f.line for f in after - wrong):
        return f"it broke something else: {new[0]}"
    return ""


def attempt(root: Path, use: Use, one: Found, repair: Repair) -> str:
    """One repair, proved. Why it is not in, with everything as it was; empty when it is.
    An error on the way is a reason like any other: what was raised before it stays. Only a
    tree that can't be put back stops the run."""
    before = changed(root)
    try:
        why = prove(root, use, one, repair, before)
    except STOPS as e:
        why = f"it stopped ({reason(e)})"
    if why:
        put_back(root, before, changed(root))
    return why


def gone(use: Use, one: Found) -> bool:
    try:
        return one not in use.look()
    except STOPS:
        return False  # it is tried, and left with the reason


def heal(root: Path, use: Use, rules: Mapping[str, dict], *, trial: bool = True) -> Outcome:
    """Repair what the rules say may be repaired, those on trial (`propose`) only where
    `trial`, and say what is left."""
    modes = ("propose", "heal") if trial else ("heal",)
    out = Outcome()
    todo = use.look()
    for one in todo:
        if out.repaired and gone(use, one):
            continue  # a repair before this one saw to it
        rule = rules.get(one.cause)
        if rule is None or rule["mode"] not in modes:
            out.left.append(one)
            continue
        if why := attempt(root, use, one, use.repairs[rule["repair"]]):
            out.left.append(Found(one.cause, one.about, f"{one.line}; {rule['repair']} was undone: {why}", one.data, one.facts))
            continue
        out.repaired.append(Repaired(one, rule["repair"], rule["mode"]))
    return out
