"""`pubfleet in-step`: an open pull request's branch brought in step with main's dependencies.

    pubfleet in-step

Run in a clone, with the pull request's branch checked out and origin/main fetched. Once the nightly
or a release wave has moved main's versions, every pull request that moved one of its own, or that
touches a line beside one, conflicts with main. This merges main into the branch, as a person would
before a push, and settles what conflicts where only versions do:

- **nothing**: no commit of the nightly is on main that the branch lacks. The branch stays as it is.
- **stepped**: main is merged in, as one commit on the branch. The caller pushes it.
- **conflict**: some file conflicts in more than versions. Nothing is changed, and a person merges.

It settles the files that carry dependencies and no others, by what each side did since they parted:

- a lock (`requirements*.lock`, `Cargo.lock`, `package-lock.json`) package by package: main's version,
  but for what the branch itself added, moved or took out. Nothing is resolved again, so the branch
  gets the very versions main was tested with.
- any other (a manifest, a workflow, a file pubrules writes) where one side changed only versions: the
  other side's lines, with those versions in them.

Where both sides moved the same package, the newer version stays. Where that can't be told, where one
of them took a version back (a bad release, say, which the newer one would silently undo), or where a
file settled so can't be read any more, it is a conflict. The branch's CI then judges the whole.

It runs no code of the branch and asks no network. It prints one JSON object: `outcome`, and `files`,
those settled or those that conflict.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Hashable, Mapping
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from typing import Any, TypeVar

from pubcli import No
from pubrules.api import version_key

from .git import git

MAIN = "origin/main"
# Who commits in `pubrules nightly`, `pubrules wave-pins` and the floors pass.
MOVER = "pubrules nightly"
# Another name, so that this merge, once on main, is no reason to merge main again elsewhere.
WHO = ("-c", "user.name=pubfleet nightly", "-c", "user.email=noreply@github.com")
TITLE = "Merge main: the versions the nightly moved to"

# What a version or a checksum looks like, and what stands in its place when two lines are compared.
SUM = re.compile(r"sha\d{3}-[A-Za-z0-9+/]+=*|(?<![0-9A-Za-z])[0-9a-f]{40}(?:[0-9a-f]{24})?(?![0-9A-Za-z])")
TOKEN = re.compile(rf"{SUM.pattern}|\d+(?:\.\d+)+")
VERSION = re.compile(r"\d+(?:\.\d+)+")
# The files whose lines are settled by version. A number elsewhere may be anything.
NAMES = re.compile(r"(?:requirements[\w.-]*|constraints)\.(?:txt|in|lock)|(?:pyproject|Cargo)\.toml|[\w.-]+\.lock|package\.json"
                   r"|pubrules\.json|integrations\.json|SUPPLY-CHAIN\.md|AGENTS\.md|pubrules|pubsec|pubdeploy|with-secrets"
                   r"|pubrules-[\w-]+\.(?:mk|toml)|install-lock|[\w.-]+\.tf|\.terraform\.lock\.hcl")
WORKFLOW = re.compile(r"\.github/(?:workflows|actions)/.+\.ya?ml")


class Conflict(Exception):
    """The two sides differ in more than versions."""


def taken_back(base: str, *sides: str) -> None:
    """Raises Conflict where a side has a version below the base's, as who pins back a bad release
    does, or where that can't be told."""
    was = [version_key(v) for v in VERSION.findall(base)]
    for side in sides if was else ():
        now = [version_key(v) for v in VERSION.findall(side)]
        if len(now) != len(was) or any(n < w for n, w in zip(now, was, strict=True)):
            raise Conflict
        if now == was and masked(side) != masked(base):  # the same numbers written another way, as 2.0.0rc1
            raise Conflict


def newer(ours: str, mains: str, base: str = "") -> str:
    """The side whose every version is at least the other's, where neither took one back."""
    taken_back(base, ours, mains)
    a, b = ([version_key(v) for v in VERSION.findall(text)] for text in (ours, mains))
    if len(a) == len(b) and a != b:
        if all(x >= y for x, y in zip(a, b, strict=True)):
            return ours
        if all(x <= y for x, y in zip(a, b, strict=True)):
            return mains
    raise Conflict


def masked(text: str) -> str:
    return TOKEN.sub("\0", text)


# --- Lines ------------------------------------------------------------------------------------

WORD = re.compile(rf"{TOKEN.pattern}|\n|[^\S\n]+|[^\W\d]+|\d+|.")
# What says that a checksum's line pins something itself: a version, even `v7`, or an address' `@`.
PINS = re.compile(r"(?<![\w.])v?\d+(?:\.\d+)*(?!\w)|@")
Sides = tuple[list[str], list[str], list[str]]  # ours, the base's and main's, where both changed them


def pieces(ours: list[str], base: list[str], mains: list[str]) -> list[str | Sides]:
    """Three lists merged: each line that one side changed or none, and the sides of each place where
    both did. In Python, since it merges words too, which git doesn't."""
    def same(other: list[str]) -> list[tuple[int, int, int]]:
        return [tuple(m) for m in SequenceMatcher(None, base, other, autojunk=False).get_matching_blocks()]
    out: list[str | Sides] = []
    at, o, m = 0, 0, 0
    for start, end, to_ours, to_mains in sorted(
            (max(b, c), min(b + n, c + k), i - b, j - c) for b, i, n in same(ours) for c, j, k in same(mains)
            if max(b, c) < min(b + n, c + k) or b == c == len(base)):  # the last, empty one: the end
        sides = (ours[o:start + to_ours], base[at:start], mains[m:start + to_mains])
        if sides[0] == sides[1] or sides[0] == sides[2]:
            out += sides[2]
        elif sides[1] == sides[2]:
            out += sides[0]
        else:
            out.append(sides)
        out += base[start:end]
        at, o, m = end, end + to_ours, end + to_mains
    return out


def settled(ours: str, base: str, mains: str) -> str:
    """One place where both sides changed lines. One of them must have changed versions alone, as
    against the base or the other side: then the two go together word by word, and where both moved
    a version, the newer one stays, with the checksum it came with."""
    if masked(base) in (masked(ours), masked(mains)):
        found = pieces(*(WORD.findall(side) for side in (ours, base, mains)))
        for piece in found:
            if not isinstance(piece, str):
                if len(piece[0]) != len(piece[1]):
                    raise Conflict
                taken_back(*("".join(side) for side in (piece[1], piece[0], piece[2])))
    elif masked(ours) == masked(mains):  # the same lines, which both wrote anew
        taken_back(base, ours, mains)
        found = [o if o == m else ([o], [], [m]) for o, m in zip(WORD.findall(ours), WORD.findall(mains), strict=True)]
    else:
        raise Conflict
    said: list[tuple[str, str]] = []  # each word, ours and main's
    for piece in found:
        if isinstance(piece, str):
            said.append((piece, piece))
            continue
        if len(piece[0]) != len(piece[2]):
            raise Conflict
        said += zip(piece[0], piece[2], strict=True)
    at_line = [0]
    for our, _ in said:
        at_line.append(at_line[-1] + (our == "\n"))
    taken: dict[int, int] = {}  # the word's place, and the side taken: 0 ours, 1 main's
    sums = []
    for at, (our, main) in enumerate(said):
        if our == main:
            continue
        if VERSION.fullmatch(our) and VERSION.fullmatch(main):
            taken[at] = 0 if newer(our, main) == our else 1
        elif TOKEN.fullmatch(our) and TOKEN.fullmatch(main):
            sums.append(at)
        else:
            raise Conflict
    versions = dict(taken)
    for at in sums:
        # `name-1.2.3.whl#sha256=...`, else `@<commit> # v1.2.3`, else one on the line below its version's,
        # where its own line pins nothing itself: a commit's version that can't be told isn't its neighbour's.
        same = {a: side for a, side in versions.items() if at_line[a] == at_line[at]}
        above = [side for a, side in versions.items() if at_line[a] == at_line[at] - 1]
        own = ["".join(pair[n] for a, pair in enumerate(said) if at_line[a] == at_line[at]) for n in (0, 1)]
        if any(PINS.search(SUM.sub("", line)) for line in own):
            above = []
        near = [side for a, side in same.items() if a < at][-1:] or list(same.values())[:1] or above[-1:]
        if not near:
            raise Conflict
        taken[at] = near[0]
    return "".join(pair[taken.get(at, 0)] for at, pair in enumerate(said))


def lines(base: str, ours: str, mains: str) -> str:
    """A text merged line by line, each place that conflicts settled by version."""
    return "".join(piece if isinstance(piece, str) else settled(*("".join(side) for side in piece))
                   for piece in pieces(*(side.splitlines(keepends=True) for side in (ours, base, mains))))


# --- Locks ------------------------------------------------------------------------------------

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


def merged(base: Mapping[K, V], ours: Mapping[K, V], mains: Mapping[K, V],
                           both: Callable[[V | None, V, V], V]) -> dict[K, V]:
    """Three maps as one, in main's order, each key only the branch has after the one it follows there.
    `both` settles a key both sides changed. One the branch took out stays out."""
    found: dict[K, V] = {}
    for key in ours.keys() | mains.keys():
        was, our, main = base.get(key), ours.get(key), mains.get(key)
        if our == main or our == was:
            value = main
        elif main == was:
            value = our
        elif our is None:
            continue
        elif main is None:
            raise Conflict
        else:
            value = both(was, our, main)
        if value is not None:
            found[key] = value
    order = list(mains)
    before = None
    for key in ours:
        if key not in mains:
            order.insert(order.index(before) + 1 if before is not None else 0, key)
        before = key
    return {key: found[key] for key in order if key in found}


PINNED = re.compile(r"^(?P<name>[A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?(?:==(?P<version>[^\s;\\]+)|\s*@\s*(?P<url>[^\s;]+))\s*(?P<marker>;[^\\\n]*)?")


def pins(text: str) -> tuple[str, dict[tuple[str, str], str]]:
    """A Python lock: what stands before its first package, and each package's lines."""
    head, found = "", {}
    last = None
    for line in text.splitlines(keepends=True):
        if m := PINNED.match(line):
            last = (re.sub(r"[-_.]+", "-", m["name"]).lower(), (m["marker"] or "").strip())
            if last in found:
                raise Conflict
            found[last] = line
        elif last is None:
            head += line
        elif line[0].isspace():
            found[last] += line
        else:
            raise Conflict
    return head, found


def python_lock(base: str, ours: str, mains: str) -> str:
    def both(was: str | None, our: str, main: str) -> str:
        first = [text.split("--hash", 1)[0].split("\n", 1)[0] for text in (our, main, was or "")]
        # The same version: only the comments that say what needs it differ, and main's stand.
        return main if first[0] == first[1] else our if newer(*first) == first[0] else main
    (_, b), (_, o), (head, m) = pins(base), pins(ours), pins(mains)
    return head + "".join(merged(b, o, m, both).values())


def crates(text: str) -> tuple[str, dict[str, tuple[str, ...]]]:
    """A Cargo.lock: its head, and each crate's blocks, one for every version it has."""
    head, *blocks = text.rstrip("\n").split("\n\n")
    found: dict[str, tuple[str, ...]] = {}
    for block in blocks:
        m = re.match(r'\[\[package\]\]\nname = "([^"]+)"\n', block)
        if not m:
            raise Conflict
        found[m[1]] = (*found.get(m[1], ()), block)
    return head, found


def cargo_lock(base: str, ours: str, mains: str) -> str:
    def both(was: tuple[str, ...] | None, our: tuple[str, ...], main: tuple[str, ...]) -> tuple[str, ...]:
        if len(our) != 1 or len(main) != 1:
            raise Conflict
        said = [tomllib.loads(block)["package"][0] for block in (our[0], main[0])]
        # Of several versions the base had, every one counts as taken back: it can't be told which.
        before = " ".join(tomllib.loads(block)["package"][0]["version"] for block in was or ())
        newest = main if said[0]["version"] == said[1]["version"] else (
            our if newer(*(s["version"] for s in said), before) == said[0]["version"] else main)
        if said[0].get("source") or said[1].get("source"):
            if newest == main and said[0]["version"] == said[1]["version"]:
                raise Conflict
            return newest
        # A crate of the repository itself: each side may have changed what it needs.
        needs = [set(tomllib.loads(block)["package"][0].get("dependencies", [])) for block in ((was or main)[0], our[0], main[0])]
        listed = sorted((needs[1] & needs[2]) | (needs[1] - needs[0]) | (needs[2] - needs[0]))
        top = newest[0].split("\ndependencies = [", 1)[0]
        return (top + ("\ndependencies = [\n" + "".join(f' "{n}",\n' for n in listed) + "]" if listed else ""),)
    (_, b), (_, o), (head, m) = crates(base), crates(ours), crates(mains)
    found = merged(b, o, m, both)
    text = "\n\n".join([head, *(block for name in sorted(found) for block in found[name])]) + "\n"
    whole(text)
    return text


def whole(text: str) -> None:
    """Each crate a Cargo.lock says is needed must be in it, named as cargo names it: with its version
    where there are several, and only then."""
    packages = tomllib.loads(text).get("package", [])
    have: dict[str, list[str]] = {}
    for p in packages:
        have.setdefault(p["name"], []).append(p["version"])
    for p in packages:
        for need in p.get("dependencies", []):
            name, *version = need.split(" ")
            found = have.get(name, [])
            if not found or (len(found) > 1) != bool(version) or (version and version[0] not in found):
                raise Conflict


def tree(base: Any, ours: Any, mains: Any) -> Any:
    """Two JSON values that both changed."""
    if isinstance(ours, dict) and isinstance(mains, dict):
        if "version" in ours and "version" in mains and "resolved" in ours and "resolved" in mains:  # a package
            was = base.get("version", "") if isinstance(base, dict) else ""
            return ours if newer(ours["version"], mains["version"], was) == ours["version"] else mains
        return merged(base if isinstance(base, dict) else {}, ours, mains, tree)
    if isinstance(ours, str) and isinstance(mains, str) and masked(ours) == masked(mains):
        return newer(ours, mains, base if isinstance(base, str) else "")
    raise Conflict


def npm_lock(base: str, ours: str, mains: str) -> str:
    def written(data: Any) -> str:
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    said = [json.loads(text) for text in (base, ours, mains)]
    if written(said[2]) != mains:  # npm wrote it another way: it would change whole
        raise Conflict
    return written(tree(*said))


# --- A merge ---------------------------------------------------------------------------------

def carries(path: str) -> bool:
    """Whether a file carries dependencies, and so is settled here."""
    return bool(NAMES.fullmatch(PurePosixPath(path).name) or WORKFLOW.fullmatch(path)) or path.endswith("package-lock.json")


def readable(path: str, text: str) -> None:
    """Raises ValueError where a settled file can't be read as what it is."""
    if path.endswith(".json"):
        json.loads(text)
    elif path.endswith((".toml", "Cargo.lock")):
        tomllib.loads(text)


def settle(root: Path, path: str) -> str:
    """What a file that conflicts holds once settled."""
    if not carries(path):
        raise Conflict
    sides = []
    for stage in "123":
        said = git(root, "show", f":{stage}:{path}", missing=(128,))
        if not said.ok:  # one side added it, or took it out
            raise Conflict
        sides.append(said.stdout.decode("utf-8"))
    name = PurePosixPath(path).name
    try:
        if name == "Cargo.lock":
            text = cargo_lock(*sides)
        elif name == "package-lock.json":
            text = npm_lock(*sides)
        elif name.endswith(".lock") and "requirements" in name:
            text = python_lock(*sides)
        else:
            text = lines(*sides)
        readable(path, text)
    except (ValueError, KeyError) as e:
        raise Conflict from e
    return text


def step(root: Path) -> dict[str, Any]:
    """The branch in step with main: its outcome and the files it concerns."""
    moved = git(root, "log", "-1", "--format=%H", "--no-merges", f"--author=^{MOVER} <", f"HEAD..{MAIN}")
    if not moved.text().strip():
        return {"outcome": "nothing", "files": []}
    said = git(root, *WHO, "merge", "-q", "--no-ff", "-m", TITLE, MAIN)
    if said.ok:
        return {"outcome": "stepped", "files": []}
    files = [f for f in git(root, "diff", "--name-only", "-z", "--diff-filter=U").text().split("\0") if f]
    if not files:
        raise No(f"git merge failed: {said.error_text().strip()}")
    left = []
    for path in files:
        try:
            text = settle(root, path)
        except (Conflict, UnicodeDecodeError):
            left.append(path)
            continue
        (root / path).write_bytes(text.encode("utf-8"))
        git(root, "add", "--", path)
    if left:
        git(root, "merge", "--abort")
        return {"outcome": "conflict", "files": left}
    git(root, *WHO, "commit", "-q", "-m", TITLE, "-m", "Settled by version: " + ", ".join(files))
    return {"outcome": "stepped", "files": files}


def run(root: Path) -> int:
    print(json.dumps(step(root)))
    return 0
