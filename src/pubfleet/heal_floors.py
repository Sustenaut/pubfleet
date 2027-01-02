"""Advisory floors, the healing loop's first use (healing.py).

    pubfleet heal floors FLOORS [--rules FILE] [--no-trial] [--out FILE]

Run in a repository's clone. pubrules raises what an update alone can raise
(`raise_floors`, which `pubrules floors apply` runs too) and says why it left the rest. For an npm copy
npm itself left where it was, this looks for what holds it:

- `floors/exact-override`: package.json overrides the package at the very version of the
  copy. npm lets that win over the range pubrules adds. `raise-override` raises it.
- `floors/pinned-elsewhere`: another file, such as a Dockerfile or a workflow, names the
  same version of the package. They must move together, and CI may not notice when they
  don't, so no repair takes it.
- `floors/direct-dependency`: package.json depends on the package itself, and npm refuses
  an override of that (EOVERRIDE), so none of the overrides the night adds goes in either.
  `raise-in-manifest` raises what package.json asks for: a version stays a version, and a
  range (`^` or `~`) a range.
- `floors/parent-package`: the fix is only in a newer major, which no override may bring, but
  package.json names each package that brings the copy, and a newer version of each, in its own
  major, asks for the fixed one. `raise-parent` raises those.
- `floors/unknown`: none of these. It is never guessed.

The other causes are pubrules' own: `newer-major` (where raising such packages isn't all it takes), `requirement`, `too-new`, `audit`,
`unresolved` and `old-pubrules`.

A repair can free what pubrules could not raise before it, so pubrules raises again after
one, and what is still left is looked at once more.

It prints what moved, a line each, then `left: ` lines, as `pubrules floors apply` does, and
writes the same to --out as JSON, with causes, each floor and the day it was added, for the
nightly's message and its issues (healing_issues.py).
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

from pubrules.api import (
    FLOOR_CAUSES,
    CopyBelow,
    LeftCopy,
    LockedCopy,
    RaisedFloors,
    change_npm,
    copies_below,
    locked_copies,
    newest_fix,
    newest_parents,
    raise_floors,
)

from .git import git
from .healing import IN, STOPS, Column, Found, Outcome, Repair, Use, changed, heal, put_back, read, reason

USE = "floors"
FILE = "floors.json"
MANIFEST = "package.json"
# pubrules' names for "npm was asked, and the copy is where it was".
HELD = ("still-below", "npm-failed")
# The causes that are pubrules' last word: nothing here looks further.
SAID = frozenset(FLOOR_CAUSES) - {*HELD}
CAUSES = {f"{USE}/{cause}": says for cause, says in {
    "newer-major": "its fix is only in a newer major",
    "requirement": "Cargo.toml allows no fixed version",
    "too-new": "its fix is too new, or needs something that is",
    "audit": "it needs a cargo vet audit",
    "unresolved": "pip finds no set of versions with its fix",
    "old-pubrules": "the repository's own pubrules is too old for floors",
    "exact-override": "an exact npm override holds it",
    "pinned-elsewhere": "another file names the same version",
    "direct-dependency": "package.json depends on it directly, and npm refuses an override",
    "parent-package": "a newer version of the package that brings it brings the fix, in a newer major",
    "unknown": "what holds it is not known",
}.items()}
# A fix that is not old enough yet, or needs something that is not: the next night tries again.
PASSING = frozenset({f"{USE}/too-new"})
# What an issue for one of the causes says of each copy.
COLUMNS = (Column("about", "Package", re.compile(r"(@[\w.-]{1,100}/)?[\w.-]{1,100}", re.A)),
           Column("floor", "Floor", re.compile(r"\d[\w.+-]{0,60}", re.A), "none"), IN,
           Column("since", "Since", re.compile(r"\d{4}-\d\d-\d\d"), "not known"))
# Files that name versions without choosing one, by name, by ending and by folder.
RECORDS = {"package-lock.json", "floors.json", "cublets.json"}
RECORD_ENDS = {".md", ".lock", ".publet"}
RECORD_FOLDERS = {"corpus", "node_modules", "unreleased"}
# Files that choose what runs: there the version alone is enough, since an image or an action
# often has another name than the package, and a wrong guess only asks a person.
CHOICES = {"makefile", ".tool-versions"}
CHOICE_ENDS = {".yml", ".yaml", ".toml", ".json", ".jsonc", ".txt", ".tf", ".mk"}
DEPENDENCIES = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
# How package.json may ask for a package raise-in-manifest raises: a version, or `^` or `~` and one.
ASKED = re.compile(r"([~^]?)(\d+)\.(\d+)\.(\d+)")
# What raise-parent stays within: the major of the packages package.json names, not that of the copy.
PARENTS = "parent-major"
# How often a run repairs, raises again and looks again: each time frees something, or it ends.
ROUNDS = 5


def manifest_of(lock: str) -> str:
    return (Path(lock).parent / MANIFEST).as_posix()


def records(path: str) -> bool:
    p = PurePosixPath(path)
    return (p.name in RECORDS or p.suffix in RECORD_ENDS or p.name.startswith("CHANGELOG")
            or not RECORD_FOLDERS.isdisjoint(p.parts[:-1]))


def chooses(path: str) -> bool:
    p = PurePosixPath(path.lower())
    return p.name in CHOICES or p.suffix in CHOICE_ENDS or "dockerfile" in p.name or "containerfile" in p.name


def named_elsewhere(root: Path, package: str, version: str, manifest: str) -> list[str]:
    """The other committed files that name this version of the package. In one that chooses what
    runs, the version, whatever comes after a dash (`v1.48.0-noble`); in any other, the name with it:
    `NAME@VERSION`, `NAME_VERSION=VERSION` and the like."""
    alone = re.compile(rf"(?<![\d.]){re.escape(version)}(?!\d|\.\d)")
    names = re.compile(rf"(?<![\w.-]){re.escape(package)}(?:[_-]version)?[\"']?\s*(?:@|={{1,2}}|:|/|\s)\s*[\"']?[v^~]?"
                       rf"{re.escape(version)}(?![\w-]|\.\d)", re.I)
    said = git(root, "grep", "-lzIF", "-e", version)  # exits 1 when no file does
    return [p for p in sorted(filter(None, said.text().split("\0"))) if p != manifest and not records(p)
            and (alone if chooses(p) else names).search((root / p).read_text(encoding="utf-8", errors="replace"))]


def what_holds(root: Path, copy: LockedCopy) -> str:
    """The cause's name, for a copy npm left below its floor."""
    if copy.ecosystem != "npm":
        return "unknown"
    manifest = manifest_of(copy.lock)
    config = json.loads((root / manifest).read_text(encoding="utf-8"))
    exact = config.get("overrides", {}).get(copy.package) == copy.version
    direct = any(copy.package in config.get(kind, {}) for kind in DEPENDENCIES)
    if (exact or direct) and named_elsewhere(root, copy.package, copy.version, manifest):
        return "pinned-elsewhere"
    # npm refuses an override of a direct dependency unless both ask for the same.
    return "direct-dependency" if direct else "exact-override" if exact else "unknown"


def recognized(root: Path, copy: LockedCopy) -> str:
    """what_holds, where what can't be read is a cause that isn't known."""
    try:
        return what_holds(root, copy)
    except STOPS as e:
        print(f"::warning::healing: what holds {copy.package} {copy.version} can't be told: {reason(e)}", file=sys.stderr)
        return "unknown"


NONE_READY = "no version it may go to is old enough yet"


def parents_of(root: Path, below: CopyBelow) -> dict[str, str]:
    """The packages package.json can be asked to raise for a fix in a newer major, each with the
    version that brings it. None when it can't be told, or when another file names one of them at
    the version it has: they must move together."""
    try:
        parents = newest_parents(root, below)
        has = {(c.lock, c.where): c.version for c in locked_copies(root)} if parents else {}
        lock = below.copy.lock
        return {} if any(named_elsewhere(root, p, has[lock, f"node_modules/{p}"], manifest_of(lock)) for p in parents) \
            else parents
    except STOPS as e:
        print(f"::warning::healing: what brings {below.copy.package} can't be told: {reason(e)}", file=sys.stderr)
        return {}


def override(config: dict, package: str, version: str) -> None:
    """Raise the exact override. The range pubrules added beside it goes: the exact one holds
    every copy. What a person wrote for some of its versions names one version, not a range,
    and stays."""
    kept = {k: v for k, v in config["overrides"].items()
            if not (k.startswith((f"{package}@<", f"{package}@>")) and re.fullmatch(r">=\S+ <\S+", str(v)))}
    config["overrides"] = kept | {package: version}


def raise_override(root: Path, found: Found) -> str:
    below: CopyBelow = found.data[0]
    floors: list[dict] = found.data[1]
    package, version = below.copy.package, newest_fix(below)
    if version is None:
        return NONE_READY
    return change_npm(root, below.copy.lock, floors, lambda config: override(config, package, version))


def raise_in_manifest(root: Path, found: Found) -> str:
    """package.json asks for the fix itself. A peer dependency is what the package asks of those
    who use it, so it stays as it is, and npm refuses the change when the two don't go together."""
    below: CopyBelow = found.data[0]
    floors: list[dict] = found.data[1]
    package, version = below.copy.package, newest_fix(below)
    if version is None:
        return NONE_READY
    config = json.loads((root / manifest_of(below.copy.lock)).read_text(encoding="utf-8"))
    asked = asks(config, package, version)
    if isinstance(asked, str):
        return asked

    def edit(config: dict) -> None:
        ask(config, package, version, asked)
        if config.get("overrides", {}).get(package) == below.copy.version:  # npm wants the two alike
            override(config, package, version)

    return change_npm(root, below.copy.lock, floors, edit)


def together(found: Found) -> list[LockedCopy]:
    """The held copies that come with a package this one comes with, itself first; only itself
    where no such package was looked for."""
    copy: LockedCopy = found.data[0].copy
    brought: dict[LockedCopy, dict[str, str]] = found.data[2]
    parents = brought.get(copy, {})
    return [copy, *(c for c, theirs in brought.items()
                    if c != copy and c.lock == copy.lock and theirs.keys() & parents.keys())]


def raise_parent(root: Path, found: Found) -> str:
    """package.json asks for the versions that bring the fix. The copy may come in a newer major
    then, and so may another held one that comes with the same package; a package that stays as it was still gets the major it had."""
    below: CopyBelow = found.data[0]
    floors: list[dict] = found.data[1]
    parents: dict[str, str] = found.data[2][below.copy]
    majors = {c.package for c in together(found)}
    config = json.loads((root / manifest_of(below.copy.lock)).read_text(encoding="utf-8"))
    asked = {parent: asks(config, parent, version) for parent, version in parents.items()}
    for parent, one in asked.items():
        if isinstance(one, str):
            return f"{parent}: {one}"

    def edit(config: dict) -> None:
        for parent, one in asked.items():
            ask(config, parent, parents[parent], one)

    return change_npm(root, below.copy.lock, floors, edit, majors)


def asks(config: dict, package: str, version: str) -> dict[str, str] | str:
    """How package.json asks for a package it can ask for at `version`: `^`, `~` or nothing, for
    each kind of dependency. Or why it can't."""
    asked = {kind: ASKED.fullmatch(config[kind][package]) for kind in DEPENDENCIES
             if kind != "peerDependencies" and package in config.get(kind, {})}
    if not asked:
        return "package.json names it as a peer dependency only"
    to = tuple(map(int, version.split(".")))
    for m in asked.values():
        if m is None:
            return "package.json asks for it as neither a version nor a ^ or ~ range"
        base = tuple(map(int, m.group(2, 3, 4)))
        # npm reads a new minor below 1.0 as a new major.
        if base[:1 if base[0] else 2] != to[:1 if base[0] else 2]:
            return "package.json asks for another major of it, so the copy is another package's"
        if base >= to:
            return "package.json asks for that version or a later one already"

    return {kind: m.group(1) for kind, m in asked.items()}


def ask(config: dict, package: str, version: str, asked: dict[str, str]) -> None:
    for kind, sign in asked.items():
        config[kind][package] = f"{sign}{version}"


def use(root: Path = Path(), raised: RaisedFloors | None = None) -> Use:
    """The use, for a repository pubrules has raised what it can in; without one, its names."""
    brought: dict[LockedCopy, dict[str, str]] = {}  # asked of npm's registry, so once for a copy

    def look() -> list[Found]:
        if raised is None:
            return []
        why: dict[LockedCopy, LeftCopy] = {x.copy: x for x in raised.left if x.copy}
        out = []
        for b in copies_below(root, raised.floors):
            c = b.copy
            said = why.get(c)
            told = said is not None and said.cause in SAID
            cause = said.cause if told else recognized(root, c)
            at = f"{c.package} {c.version} at {c.where or c.lock}" + (f" ({c.lock})" if "/" in c.lock and c.where else "")
            line = said.why if told else f"{at}: still below {b.floor['min']} after the update"
            if cause == "newer-major" and c.ecosystem == "npm":
                if c not in brought:
                    brought[c] = parents_of(root, b)
                if brought[c]:
                    cause = "parent-package"
                    line = f"{at}: its fix comes with {', '.join(f'{p} {v}' for p, v in brought[c].items())}"
            out.append(Found(f"{USE}/{cause}", c.package, line, (b, raised.floors, brought),
                             {"floor": b.floor["min"], "since": b.floor.get("added", "")}))
        return out

    return Use(USE, CAUSES, {"raise-override": Repair(lambda f: raise_override(root, f)),
                             "raise-in-manifest": Repair(lambda f: raise_in_manifest(root, f)),
                             "raise-parent": Repair(lambda f: raise_parent(root, f), (PARENTS,))}, look,
               lambda f: [manifest_of(f.data[0].copy.lock), f.data[0].copy.lock], PASSING,
               "It holds these below their floor:", COLUMNS)


USES = {USE: use()}


def healed(root: Path, raised: RaisedFloors, rules: Mapping[str, dict], trial: bool) -> Outcome:
    """What the loop does about what pubrules left, and what is left after it."""
    # What is about no copy below a floor: a missing audit, or a pubrules too old for floors.
    apart = [Found(f"{USE}/{x.cause}", x.why.split()[0] if x.cause == "audit" else "pubrules", x.why)
             for x in raised.left if x.copy is None]
    floor_use = use(root, raised)
    try:
        floor_use.look()
    except STOPS as e:  # no repair, then, and what pubrules raised still goes in
        print(f"::warning::healing: nothing could be looked at: {reason(e)}", file=sys.stderr)
        done = Outcome(left=[Found(f"{USE}/{x.cause if x.cause in SAID else 'unknown'}", x.copy.package, x.why)
                             for x in raised.left if x.copy])
    else:
        done = heal(root, floor_use, rules, trial=trial)
    done.left = apart + done.left
    return done


def again(root: Path, floors: Path) -> RaisedFloors | None:
    """What pubrules raises once a repair is in; None, with everything as it was, when it stops."""
    before = changed(root)
    try:
        return raise_floors(root, floors)
    except STOPS as e:
        put_back(root, before, changed(root))
        print(f"::warning::healing: nothing more could be raised after a repair: {reason(e)}", file=sys.stderr)
        return None


def run(root: Path, floors: Path, rules_file: Path | None, trial: bool, out: Path | None,
        uses: Mapping[str, Use] = USES) -> int:
    """`uses` are those the rules file may have rules for, this one among them."""
    rules, problems = read(rules_file, uses)
    for p in problems:
        print(f"::warning::healing: {p}", file=sys.stderr)
    raised = raise_floors(root, floors)
    moved = list(raised.moved)
    done = healed(root, raised, rules, trial)
    new = done.repaired
    for _ in range(ROUNDS):
        if not (new and done.left and (more := again(root, floors))):
            break
        raised = more
        moved += raised.moved
        after = healed(root, raised, rules, trial)
        new = after.repaired
        done = Outcome(done.repaired + new, after.left)
    now = {(c.lock, c.where): c.version for c in locked_copies(root)} if done.repaired else {}
    for r in done.repaired:
        for c in together(r.found):
            if (to := now.get((c.lock, c.where), "gone")) != c.version:
                moved.append(f"{c.package} {c.version} -> {to} at {c.where} in {c.lock}: "
                             f"{CAUSES[r.found.cause]}, so {r.repair} changed {manifest_of(c.lock)} ({r.mode})")
    for line in dict.fromkeys(moved):  # two repairs of one parent say the same of what moved
        print(line)
    for f in done.left:
        print(f"left: {f.line}")
    for line in raised.waiting:
        print(f"waits: {line}", file=sys.stderr)
    if out:
        out.write_text(json.dumps(done.record(CAUSES), indent=2) + "\n", encoding="utf-8")
    return 0
