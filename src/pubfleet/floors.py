"""`pubfleet floors`: the fleet's advisory floors file, release-state's
floors.json, which the nightly's security pass hands to `pubrules floors apply`
in every governed repository.

    pubfleet floors --check [--base FILE] [FILE]
    pubfleet floors --propose ADVISORIES [--today YYYY-MM-DD] [FILE]
    pubfleet floors --expired [--write] [FILE] --repos DIR...

pubfleet owns the file; its shape is pubrules' (`pubrules.api.floors_problems`),
since pubrules reads it in each repository. Each takes files and reads no
network:

- `--check` fails on a file pubrules would refuse and, given the file on the
  base branch, on a floor that went down: a floor only rises, and goes only
  once it has expired.
- `--propose` adds the advisories in ADVISORIES (`{"advisories": [{"id",
  "ecosystem", "package", "affected": [OSV ranges], "aliases"?: [ids],
  "source"?: name}]}`) as floors: a new
  package's floor is the highest fixed version they name, and an advisory for
  a package with a floor joins it and raises it when its fix is higher. An
  advisory naming no fixed version proposes nothing and is reported. An
  advisory whose id or alias the floor already names (a GHSA and its
  RUSTSEC) joins once. Trust is the caller's: it hands in only advisories from
  the sources it trusts, and `source` records which on the entry.
- `--expired` lists each floor that no locked copy in the checked-out
  repositories is inside an affected range of, the rule `pubrules floors
  check` judges by (a copy of an older major outside every range needs no
  floor); `--write` removes them. The caller hands in every
  governed repository, since one left out counts as past every floor.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from pubrules.api import floors_problems, in_affected_range, locked_copies, version_key

NAME = "pubfleet floors"


def normal(ecosystem: str, name: str) -> str:
    """PyPI names compare as PEP 503 normalises them, as pubrules compares them."""
    return re.sub(r"[-_.]+", "-", name).lower() if ecosystem == "pypi" else name


def ident(floor: dict) -> tuple[str, str]:
    return floor["ecosystem"], normal(floor["ecosystem"], floor["package"])


def load(path: Path) -> dict:
    """A floors file pubrules can use; stops on one it can't."""
    try:
        block = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"{NAME}: {path} can't be read as JSON: {e}")
    found = floors_problems(block)
    if found:
        sys.exit(f"{NAME}: {path}:\n" + "\n".join(f"  {p}" for p in found))
    return block


def write(path: Path, block: dict) -> None:
    block["floors"].sort(key=ident)
    found = floors_problems(block)
    if found:  # pragma: no cover - what it writes is built from sound parts
        sys.exit(f"{NAME}: refusing to write {path}:\n" + "\n".join(f"  {p}" for p in found))
    path.write_text(json.dumps(block, indent=2) + "\n", encoding="utf-8")


def lowered(old: dict, new: dict) -> list[str]:
    """The floors `new` holds lower than `old` did."""
    before = {ident(f): f for f in old.get("floors", [])}
    out = []
    for f in new["floors"]:
        was = before.get(ident(f))
        if was and version_key(f["min"]) < version_key(was["min"]):
            out.append(f"{f['ecosystem']} {f['package']}: the floor went down, from {was['min']} "
                       f"to {f['min']}; a floor only rises")
    return out


def check(path: Path, base: Path | None) -> int:
    try:
        block = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"{NAME}: {path} can't be read as JSON: {e}", file=sys.stderr)
        return 1
    found = floors_problems(block)
    if not found and base is not None and base.is_file():
        found = lowered(load(base), block)
    for p in found:
        print(f"{NAME}: {path}: {p}", file=sys.stderr)
    return 1 if found else 0


def advisories(path: Path) -> list[dict]:
    try:
        given = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"{NAME}: {path} can't be read as JSON: {e}")
    items = given.get("advisories") if isinstance(given, dict) else None
    if not isinstance(items, list) or not all(
            isinstance(a, dict) and {"id", "ecosystem", "package", "affected"} <= set(a) for a in items):
        sys.exit(f'{NAME}: {path} must hold {{"advisories": [{{"id", "ecosystem", "package", '
                 f'"affected"}}, ...]}}')
    return items


def propose(path: Path, given: Path, today: str) -> int:
    block = load(path)
    floors = {ident(f): f for f in block["floors"]}
    for a in advisories(given):
        fixes = sorted((r["fixed"] for r in a["affected"] if isinstance(r, dict) and "fixed" in r),
                       key=version_key)
        if not fixes:
            print(f"left: {a['id']} ({a['ecosystem']} {a['package']}) names no fixed version, "
                  f"so it proposes no floor")
            continue
        entry = {"id": a["id"], "affected": a["affected"]}
        names = {a["id"], *a.get("aliases", [])}
        entry.update({k: a[k] for k in ("aliases", "source") if a.get(k)})
        trial = {"version": 1, "floors": [{"ecosystem": a["ecosystem"], "package": a["package"],
                                           "min": fixes[-1], "added": today, "advisories": [entry]}]}
        if bad := floors_problems(trial):
            print(f"left: {a['id']} ({a['ecosystem']} {a['package']}) can't be a floor: "
                  + "; ".join(x.removeprefix("floor 1: ") for x in bad))
            continue
        floor = floors.get((a["ecosystem"], normal(a["ecosystem"], a["package"])))
        if floor is None:
            floor = {"ecosystem": a["ecosystem"], "package": a["package"], "min": fixes[-1],
                     "added": today, "advisories": [entry]}
            floors[ident(floor)] = floor
            block["floors"].append(floor)
            print(f"added: {a['ecosystem']} {a['package']} from {fixes[-1]} ({a['id']})")
            continue
        if any(names & {x["id"], *x.get("aliases", [])} for x in floor["advisories"]):
            continue
        floor["advisories"].append(entry)
        if version_key(fixes[-1]) > version_key(floor["min"]):
            print(f"raised: {a['ecosystem']} {a['package']} from {floor['min']} to {fixes[-1]} ({a['id']})")
            floor["min"] = fixes[-1]
        else:
            print(f"joined: {a['ecosystem']} {a['package']} at {floor['min']} ({a['id']})")
    write(path, block)
    return 0


def expired(path: Path, repos: list[Path], remove: bool) -> int:
    block = load(path)
    below = set()
    ranges = {ident(f): [r for a in f["advisories"] for r in a["affected"]] for f in block["floors"]}
    for repo in repos:
        if not repo.is_dir():
            sys.exit(f"{NAME}: {repo} is not a checked-out repository")
        for c in locked_copies(repo):
            at = (c.ecosystem, normal(c.ecosystem, c.package))
            if at in ranges and in_affected_range(c.version, ranges[at]):
                below.add(at)
    gone = [f for f in block["floors"] if ident(f) not in below]
    for f in gone:
        print(f"expired: {f['ecosystem']} {f['package']} {f['min']} "
              f"({', '.join(a['id'] for a in f['advisories'])})")
    if remove and gone:
        block["floors"] = [f for f in block["floors"] if ident(f) in below]
        write(path, block)
    return 0


def today(text: str | None) -> str:
    if text is None:
        return datetime.datetime.now(datetime.UTC).date().isoformat()
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        sys.exit(f"{NAME}: --today takes YYYY-MM-DD, not {text!r}")
