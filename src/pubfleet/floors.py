"""`pubfleet floors`: the fleet's advisory floors file, release-state's
floors.json, which the nightly's security pass hands to `pubrules floors apply`
in every governed repository.

    pubfleet floors --check [--base FILE] [FILE]
    pubfleet floors --propose ADVISORIES [--today YYYY-MM-DD] [FILE]
    pubfleet floors --expired [--write] [FILE] --repos DIR...
    pubfleet floors --advisories OUT [--ready] [FILE] --repos DIR...

pubfleet owns the file; its shape is pubrules' (`pubrules.api.floors_problems`),
since pubrules reads it in each repository. Each but `--advisories` takes files and
reads no network:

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
  RUSTSEC) joins once. Every entry names its `source`, one of TRUSTED, and
  `source` records it on the floor; a file with an entry of no source or
  another is refused whole, so an untrusted advisory never becomes a floor.
- `--expired` lists each floor that no locked copy in the checked-out
  repositories is inside an affected range of, the rule `pubrules floors
  check` judges by (a copy of an older major outside every range needs no
  floor); `--write` removes them. The caller hands in every governed
  repository expected to hold locks, decided from something other than the
  checkout (one left out counts as past every floor); a repository handed in
  that yields no locked copy fails the command, `--write` or not, and nothing
  is removed: a broken checkout is noticed the night it happens. An npm floor
  stays while any package.json handed in still carries the override
  `pubrules floors apply` writes for it (`NAME@RANGE`): that override is what
  holds the copies up, and `apply` drops it the night the floor leaves, so
  the copies would fall back inside the range. It prints `held:` instead.
- `--advisories` asks OSV (integrations' `osv.audit`) which advisories affect
  each locked copy in the repositories, each (ecosystem, package, version)
  once, and writes to OUT, as `--propose` takes them, those that may propose
  a floor: a TRUSTED source, a `fixed` event in some range (an advisory whose
  ranges end only at `last_affected` names no version to raise to) and not
  withdrawn. It prints a line for each of the rest, which the caller shows as
  alerts: `alert:` for an untrusted source or no fixed version, `withdrawn:`
  for a withdrawn advisory, and, for the advisories FILE's floors name,
  `withdrawn floor:` for one OSV withdrew since (to take out by hand: no
  range expires it) and `unchecked:` for one OSV would not answer for. Lines
  name ids, ecosystems, packages, versions, sources and timestamps only,
  never an advisory's own text. A repository handed in with no locked copy
  fails it, as it does `--expired`. With `--ready` it also leaves out an advisory
  while a fix it names for a locked version is too new for pubrules to take
  (`pubrules.api.fixes_waiting`), and prints `waits:` with until when: for a
  floor merged at once, whose fix would otherwise be passed over.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from pubrules.api import fixes_waiting, floors_problems, in_affected_range, locked_copies, version_key

NAME = "pubfleet floors"

# The sources whose advisories may propose a floor (David, 2026-12-15): GitHub
# advisories GitHub reviewed, RustSec's and PyPA's. Every other source only alerts.
TRUSTED = ("ghsa-reviewed", "rustsec", "pysec")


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
    untrusted = [f"{a['id']} ({a.get('source') or 'no source'})" for a in items if a.get("source") not in TRUSTED]
    if untrusted:
        sys.exit(f"{NAME}: {path}: only advisories from {', '.join(TRUSTED)} may propose a floor, "
                 f"not {', '.join(untrusted)}")
    return items


def fixes(affected: list) -> list[str]:
    """The versions an advisory's `fixed` events name, lowest first."""
    return sorted((r["fixed"] for r in affected if isinstance(r, dict) and "fixed" in r), key=version_key)


def propose(path: Path, given: Path, today: str) -> int:
    block = load(path)
    floors = {ident(f): f for f in block["floors"]}
    for a in advisories(given):
        fixed = fixes(a["affected"])
        if not fixed:
            print(f"left: {a['id']} ({a['ecosystem']} {a['package']}) names no fixed version, "
                  f"so it proposes no floor")
            continue
        entry = {"id": a["id"], "affected": a["affected"]}
        names = {a["id"], *a.get("aliases", [])}
        entry.update({k: a[k] for k in ("aliases", "source") if a.get(k)})
        top = fixed[-1]
        trial = {"version": 1, "floors": [{"ecosystem": a["ecosystem"], "package": a["package"],
                                           "min": top, "added": today, "advisories": [entry]}]}
        if bad := floors_problems(trial):
            print(f"left: {a['id']} ({a['ecosystem']} {a['package']}) can't be a floor: "
                  + "; ".join(x.removeprefix("floor 1: ") for x in bad))
            continue
        floor = floors.get((a["ecosystem"], normal(a["ecosystem"], a["package"])))
        if floor is None:
            floor = {"ecosystem": a["ecosystem"], "package": a["package"], "min": top,
                     "added": today, "advisories": [entry]}
            floors[ident(floor)] = floor
            block["floors"].append(floor)
            print(f"added: {a['ecosystem']} {a['package']} from {top} ({a['id']})")
            continue
        if any(names & {x["id"], *x.get("aliases", [])} for x in floor["advisories"]):
            continue
        floor["advisories"].append(entry)
        if version_key(top) > version_key(floor["min"]):
            print(f"raised: {a['ecosystem']} {a['package']} from {floor['min']} to {top} ({a['id']})")
            floor["min"] = top
        else:
            print(f"joined: {a['ecosystem']} {a['package']} at {floor['min']} ({a['id']})")
    write(path, block)
    return 0


# The overrides key `pubrules floors apply` writes for an npm floor: NAME@RANGE.
OVERRIDE_KEY = re.compile(r"(?P<name>(?:@[^@/\s]+/)?[^@\s]+)@(?P<range>[<>=][^@]*)")


def overridden(repo: Path) -> set[str]:
    """The npm packages a package.json in the checkout (outside node_modules)
    holds up with an override of the shape `pubrules floors apply` writes."""
    names = set()
    for manifest in sorted(repo.rglob("package.json")):
        if any(part == "node_modules" or part.startswith(".") for part in manifest.relative_to(repo).parts[:-1]):
            continue
        try:
            overrides = json.loads(manifest.read_text(encoding="utf-8")).get("overrides")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(overrides, dict):
            names |= {m.group("name") for k in overrides if (m := OVERRIDE_KEY.fullmatch(k))}
    return names


def expired(path: Path, repos: list[Path], remove: bool) -> int:
    block = load(path)
    below = set()
    held: dict[tuple[str, str], list[str]] = {}
    ranges = {ident(f): [r for a in f["advisories"] for r in a["affected"]] for f in block["floors"]}
    empty = []
    for repo in repos:
        if not repo.is_dir():
            sys.exit(f"{NAME}: {repo} is not a checked-out repository")
        found = locked_copies(repo)
        if not found:
            empty.append(repo)
        for c in found:
            at = (c.ecosystem, normal(c.ecosystem, c.package))
            if at in ranges and in_affected_range(c.version, ranges[at]):
                below.add(at)
        for name in overridden(repo):
            at = ("npm", normal("npm", name))
            if at in ranges:
                held.setdefault(at, []).append(repo.name)
    for f in block["floors"]:
        if ident(f) not in below and ident(f) in held:
            print(f"held: {f['ecosystem']} {f['package']} {f['min']}: no locked copy is below it, but its "
                  f"override in {', '.join(held[ident(f)])} holds them up; it stays")
    below |= set(held)
    gone = [f for f in block["floors"] if ident(f) not in below]
    for f in gone:
        print(f"expired: {f['ecosystem']} {f['package']} {f['min']} "
              f"({', '.join(a['id'] for a in f['advisories'])})")
    if empty:
        for repo in empty:
            print(f"no locks: {repo.name} has no locked copy, so it would count as past every floor")
        print(f"{NAME}: removing nothing: {', '.join(r.name for r in empty)} handed in with no locked copy; "
              f"check its checkout", file=sys.stderr)
        return 1
    if remove and gone:
        block["floors"] = [f for f in block["floors"] if ident(f) in below]
        write(path, block)
    return 0


def packages(repos: list[Path]) -> list[tuple[str, str, str]]:
    """Each (ecosystem, package, version) locked in the repositories, once."""
    found = {}
    for repo in repos:
        if not repo.is_dir():
            sys.exit(f"{NAME}: {repo} is not a checked-out repository")
        copies = locked_copies(repo)
        if not copies:
            sys.exit(f"{NAME}: {repo.name} was handed in with no locked copy; check its checkout")
        for c in copies:
            found.setdefault((c.ecosystem, normal(c.ecosystem, c.package), c.version),
                             (c.ecosystem, c.package, c.version))
    return sorted(found.values())


TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")


def when(text: str) -> str:
    """OSV's withdrawn time as printed: a timestamp, or none of what OSV sent (it lands in a PR body)."""
    return text if TIME.fullmatch(text) else "an unreadable time"


def consider(found: list, out: Path, locked: list[tuple[str, str, str]] | None = None) -> None:
    """Writes the advisories that may propose a floor to `out`; a line for each other.
    Given the `locked` versions, one whose fix for them is too new to take is left out."""
    keep, seen = [], set()
    for a in sorted(found, key=lambda a: (a.ecosystem, a.package, a.id)):
        what = f"{a.id} ({a.ecosystem} {a.package}, {a.source})"
        if (a.id, a.ecosystem, a.package) in seen:
            continue
        seen.add((a.id, a.ecosystem, a.package))
        if a.withdrawn:
            print(f"withdrawn: {what} was withdrawn at {when(a.withdrawn)}, so it proposes no floor")
        elif a.source not in TRUSTED:
            print(f"alert: {what}: its source may not propose a floor")
        elif not fixes(list(a.affected)):
            print(f"alert: {what} names no fixed version, so it proposes no floor")
        elif late := too_new(a, locked):
            print(f"waits: {what}: its fix is too new to take: {'; '.join(late)}")
        else:
            keep.append(a.entry())
    out.write_text(json.dumps({"advisories": keep}, indent=2) + "\n", encoding="utf-8")
    print(f"proposing: {len(keep)} advisories in {out.name}")


def too_new(a, locked: list[tuple[str, str, str]] | None) -> list[str]:  # noqa: ANN001 - integrations' Advisory
    """The fixes `a` names for the locked versions that pubrules would not take yet."""
    versions = [v for e, name, v in locked or []
                if e == a.ecosystem and normal(e, name) == normal(e, a.package)]
    return fixes_waiting(a.ecosystem, a.package, list(a.affected), versions) if versions else []


def check_floors(block: dict, osv) -> None:  # noqa: ANN001 - an Osv or a FakeOsv
    """A line for each advisory a floor names that OSV withdrew, or would not answer for."""
    from integrations.calls import IntegrationError  # noqa: PLC0415

    named = [(f, a["id"]) for f in block["floors"] for a in f["advisories"]]
    unchecked: dict = {}
    try:  # all at once; when OSV refuses one, each alone, so one gone id leaves the rest checked
        gone = osv.withdrawn([i for _, i in named]) if named else {}
    except IntegrationError:
        gone = {}
        for _, vid in named:
            try:
                gone.update(osv.withdrawn([vid]))
            except IntegrationError as e:
                unchecked[vid] = e
    for f, vid in named:
        where = f"{f['ecosystem']} {f['package']}"
        if vid in unchecked:
            print(f"unchecked: {vid} ({where}): OSV did not answer for it ({unchecked[vid]})")
        elif vid in gone:
            print(f"withdrawn floor: {where} {f['min']} names {vid}, withdrawn at {when(gone[vid])}: "
                  f"take it out of the floor by hand")


def ask(path: Path, out: Path, repos: list[Path], osv=None, ready: bool = False) -> int:  # noqa: ANN001 - an Osv
    """`--advisories`: `osv` is an Osv on a Caller of pubfleet's own, unless given."""
    from integrations.calls import IntegrationError  # noqa: PLC0415

    block = load(path)
    if osv is None:
        from integrations.calls import Caller  # noqa: PLC0415
        from integrations.clients.osv import Osv  # noqa: PLC0415
        osv = Osv(Caller("Sustenaut/pubfleet", "pubfleet"))
    asked = packages(repos)
    try:
        found = osv.advisories(asked)
    except IntegrationError as e:
        print(f"{NAME}: OSV could not be asked about {len(asked)} locked versions: {e}", file=sys.stderr)
        return 1
    consider(found, out, asked if ready else None)
    check_floors(block, osv)
    return 0


def today(text: str | None) -> str:
    if text is None:
        return datetime.datetime.now(datetime.UTC).date().isoformat()
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        sys.exit(f"{NAME}: --today takes YYYY-MM-DD, not {text!r}")
