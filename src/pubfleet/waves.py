"""`pubfleet waves --next`: the next wave of the night's releases, in dependency order.

    pubfleet waves --next --repos FILE --ready DIR [--only PACKAGE | --wave FILE] [--out FILE] [--replay FILE]
                   [--record FILE]
    pubfleet waves --scope PACKAGE --repos FILE [--replay FILE] [--record FILE]

pubrules' release-wave workflow runs `pubrel ready --json` in every repository that
releases, one job each, and keeps each report in DIR as a JSON file:

    {"repository": "OWNER/NAME", "sha": "<the commit it ran on>", "package": "<release.json name>",
     "ready": <what `pubrel ready --json` printed, or null>}

A repository is **due** when its report is ready, holds no failure, plans its package and
gives a plan SHA-256. The dependency graph is `pubfleet cycles`' (cycles.py): what each
listed repository needs, test time included. The next wave is every due repository none of
whose dependencies, however far down, is due itself: those release first, the nightly's bump
moves the pins to their new tags, and the repositories that need them are due again in a later
wave with plans that name the new versions. A due repository in a cycle with another due one
waits: neither can go first. A wave holds at most 32 packages (the engine's limit); the rest
wait for the next.

With `--only PACKAGE` the wave is that package alone, whatever else is due: its code is released with the
versions its own lock names, which are released already and which its checks ran with. Order matters
only for bringing everything up to date. One that is not due is refused: it writes an empty wave,
says why and exits 1.

With `--wave FILE` the wave was fixed when a person approved it, and this finds its next tier. FILE is the
engine's list, with what became of each package so far:

    {"packages": [{"repository": "OWNER/NAME", "package": "...", "sha": "<main's commit at the start>",
                   "outcome": "waiting"|"released"|"nothing"|"failed"|"moved"|"left-out"}]}

Only a `waiting` package can be in a tier, so each is tried once, and only at the commit the list names: when
its report is of another one, what was approved is no longer what main holds. A package of the list that
isn't released holds back every one that needs it, unless it turned out to have `nothing` to release. One
that isn't on the list holds back nobody: the versions the locks name are released already. The output then has two
more lists, of {"repository", "package", "why"}: `out`, the waiting packages that can't go in this wave any
more, each with the `outcome` the list gives it from then on, and `held`, those that wait for another, or that
no report came for. With no package in `packages`, the wave is over.

`--scope PACKAGE` says which repository a wave of that package has to look at, as a JSON array: the one
that releases it. Nothing else decides whether it can go, so the workflow runs `pubrel ready` in no
other. It exits 1, printing none, when no listed repository, or more than one, is known to release it.

It writes `{"packages": [{"repository", "package", "version", "sha", "plan_sha256"}]}`, the
body the engine's POST /waves takes, to --out (or prints it), and says on stderr why each
other repository waits. A report or a repository it can't read leaves the graph unknown: it
writes an empty wave and exits 1. An empty wave is otherwise no failure, and the engine refuses
one, so the workflow posts nothing for it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from .board.connectors.base import Network, Recording, Replay, Transport, now
from .cycles import Graph, build

MAX_ROWS = 32
OUTCOMES = ("waiting", "released", "nothing", "failed", "moved", "left-out")
NOTHING = "nothing to release"
REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")
SHA = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


def due(report: Any) -> tuple[dict[str, str] | None, str]:
    """The wave row a report gives, or None and why the repository is not due."""
    if not isinstance(report, dict) or not REPOSITORY.fullmatch(str(report.get("repository", ""))):
        return None, "unreadable"
    if not SHA.fullmatch(str(report.get("sha", ""))):
        return None, "no commit"
    package, ready = report.get("package"), report.get("ready")
    if not isinstance(package, str) or not package:
        return None, "no package (release.json names none)"
    if not isinstance(ready, dict):
        return None, "`pubrel ready` printed no report"
    if ready.get("commit") not in (None, report["sha"]):
        return None, "the report is of another commit"
    if ready.get("failures") or not ready.get("ready"):
        reasons = [str(f.get("reason", "")) for f in ready.get("failures") or [] if isinstance(f, dict)]
        return None, "not ready" + (f": {'; '.join(r for r in reasons if r)}" if any(reasons) else "")
    mine = next((p for p in ready.get("packages") or [] if isinstance(p, dict) and p.get("name") == package), None)
    if mine is None:
        return None, NOTHING
    if not HEX64.fullmatch(str(ready.get("plan_sha256", ""))) or not isinstance(mine.get("to"), str):
        return None, "`pubrel ready` gave no plan SHA-256 or version"
    return {"repository": report["repository"], "package": package, "version": mine["to"],
            "sha": report["sha"], "plan_sha256": ready["plan_sha256"]}, ""


def below(g: Graph, start: str) -> set[str]:
    """Every repository `start` needs, however far down."""
    out, todo = set(), [start]
    while todo:
        for e in g.edges.get(todo.pop(), []):
            if e.target not in out:
                out.add(e.target)
                todo.append(e.target)
    return out


def next_wave(g: Graph, rows: dict[str, dict[str, str]], only: str = "") \
        -> tuple[list[dict[str, str]], dict[str, str]]:
    """The rows of the next wave, and why each other due repository waits. `only` is the one package
    to release, which waits for no other; empty for all that can go."""
    if only:
        return ([row for row in rows.values() if row["package"] == only],
                {r: f"this wave is of {only} only" for r, row in rows.items() if row["package"] != only})
    waiting: dict[str, str] = {}
    wave = []
    for repository in sorted(rows):
        under = below(g, repository)
        if any(other in under and repository in below(g, other) for other in rows if other != repository):
            waiting[repository] = "in a cycle with another due repository"
            continue
        first = sorted(r for r in under if r in rows and r != repository)
        if first:
            waiting[repository] = f"waits for {', '.join(first)}"
            continue
        wave.append(rows[repository])
    for row in wave[MAX_ROWS:]:
        waiting[row["repository"]] = f"over the wave's {MAX_ROWS} packages"
    return wave[:MAX_ROWS], waiting


def listed(path: Path) -> dict[str, dict[str, str]]:
    """The approved wave's packages, by repository. ValueError says what is wrong with the file."""
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{path.name} can't be read: {e}") from None
    rows = body.get("packages") if isinstance(body, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path.name} lists no packages")
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        repository = str(row.get("repository", "")) if isinstance(row, dict) else ""
        if not REPOSITORY.fullmatch(repository) or not isinstance(row.get("package"), str) or not row["package"] \
                or not SHA.fullmatch(str(row.get("sha", ""))) or row.get("outcome") not in OUTCOMES:
            raise ValueError(f"{path.name}: a package needs repository, package, sha and an outcome of "
                             f"{', '.join(OUTCOMES)}: {json.dumps(row)}")
        if repository in out:
            raise ValueError(f"{path.name} lists {repository} twice")
        out[repository] = row
    return out


def next_tier(g: Graph, wave: dict[str, dict[str, str]], reports: dict[str, tuple[dict[str, str] | None, str, str]]) \
        -> tuple[list[dict[str, str]], dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """The rows of the approved wave's next tier, the outcome of each other waiting repository that can't go in
    this wave any more, and why the rest are held back. A report is its row, or None and why not, and the commit it is of."""
    able: dict[str, dict[str, str]] = {}
    out: dict[str, dict[str, str]] = {}
    held: dict[str, dict[str, str]] = {}
    for repository, one in wave.items():
        if one["outcome"] != "waiting":
            continue
        if repository not in reports:  # its job was lost, not the package: the next tier asks again
            held[repository] = {"why": "no report of it came"}
            continue
        row, why, sha = reports[repository]
        if SHA.fullmatch(sha) and sha != one["sha"]:
            out[repository] = {"outcome": "moved",
                               "why": f"main moved from {one['sha'][:12]}, which was approved, to {sha[:12]}"}
        elif row is None:
            out[repository] = {"outcome": "nothing" if why == NOTHING else "left-out", "why": why}
        elif row["package"] != one["package"]:
            out[repository] = {"outcome": "left-out", "why": f"it releases {row['package']}, and {one['package']} was approved"}
        else:
            able[repository] = row
    outcomes = {r: out[r]["outcome"] if r in out else one["outcome"] for r, one in wave.items()}
    unreleased = {r for r, outcome in outcomes.items() if outcome not in ("released", "nothing")}
    tier: list[dict[str, str]] = []
    for repository in sorted(able):
        under = below(g, repository)
        if any(repository in below(g, other) for other in under & able.keys() if other != repository):
            held[repository] = {"why": "in a cycle with another package of the wave"}
        elif first := sorted(under & unreleased - {repository}):
            held[repository] = {"why": "needs " + ", ".join(r if outcomes[r] == "waiting" else f"{r} ({outcomes[r]})" for r in first)}
        else:
            tier.append(able[repository])
    for row in tier[MAX_ROWS:]:
        held[row["repository"]] = {"why": f"over the tier's {MAX_ROWS} packages"}
    return tier[:MAX_ROWS], out, held


def _graph(repos_file: Path, replay: Path | None, record: Path | None) -> tuple[Graph, list[str]]:
    """The dependency graph, and what could not be read, which is also said."""
    if replay:
        transport: Transport = Replay(replay)
    else:
        transport = Recording(Network()) if record else Network()
    g, problems = build(repos_file, transport)
    if record and isinstance(transport, Recording):
        transport.save(record, now())
    for line in problems:
        print(f"pubfleet waves: {line}", file=sys.stderr)
    return g, problems


def scope(repos_file: Path, package: str, replay: Path | None, record: Path | None) -> int:
    """Prints the repository that decides whether `package` can be released."""
    g, problems = _graph(repos_file, replay, record)
    found = [name for name, repo in g.repos.items() if repo.releases == package]
    if len(found) != 1:
        if found or not problems:  # one that could not be read may release it: that is said already
            said = f"{', '.join(sorted(found))} all release" if found else "no repository here releases"
            print(f"pubfleet waves: {said} {package}", file=sys.stderr)
        return 1
    print(json.dumps(found))
    return 0


def run(repos_file: Path, ready_dir: Path, out: Path | None, replay: Path | None, record: Path | None,
        only: str = "", approved: Path | None = None) -> int:
    failed = False
    wave_list: dict[str, dict[str, str]] = {}
    if approved:
        try:
            wave_list = listed(approved)
        except ValueError as e:
            print(f"pubfleet waves: {e}", file=sys.stderr)
            failed = True
    reports: dict[str, tuple[dict[str, str] | None, str, str]] = {}
    rows: dict[str, dict[str, str]] = {}
    undue: dict[str, str] = {}  # package -> why it is not due
    for path in sorted(ready_dir.glob("*.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        row, why = due(report)
        if why != "unreadable":
            reports[report["repository"]] = (row, why, str(report.get("sha", "")))
        if row is not None:
            rows[row["repository"]] = row
        elif why == "unreadable":
            print(f"pubfleet waves: {path.name} is no report of `pubrel ready`", file=sys.stderr)
            failed = True
        else:
            print(f"not due: {report['repository']}: {why}", file=sys.stderr)
            undue[str(report.get("package"))] = why
    g, problems = _graph(repos_file, replay, record)
    unlisted = sorted({*rows, *wave_list} - set(g.repos))
    for repository in unlisted:
        print(f"pubfleet waves: {repository} is not in the repos file", file=sys.stderr)
        rows.pop(repository, None)
    more: dict[str, list[dict[str, str]]] = {}
    if approved:
        wave, gone, held = next_tier(g, wave_list, reports)
        waiting = {repository: one["why"] for repository, one in held.items()}
        for repository, one in sorted(gone.items()):
            print(f"out of this wave: {repository}: {one['why']}", file=sys.stderr)
        more = {name: [{"repository": r, "package": wave_list[r]["package"], **one} for r, one in sorted(some.items())]
                for name, some in (("out", gone), ("held", held))}
    else:
        wave, waiting = next_wave(g, rows, only)
    for repository, why in sorted(waiting.items()):
        print(f"waiting: {repository}: {why}", file=sys.stderr)
    failed = failed or bool(problems or unlisted)
    if failed:
        # A report or a repository it couldn't read leaves edges unknown: the wave may be wrong,
        # so none is written, and a step that forgets the exit code posts nothing.
        wave, more = [], {}
        print("pubfleet waves: no wave, since the above could not be read", file=sys.stderr)
    elif only and not wave:
        failed = True
        print(f"pubfleet waves: no wave: {only} is not due: {undue.get(only, 'no repository here reports it')}", file=sys.stderr)
    text = json.dumps({"packages": wave, **more}, indent=2) + "\n"
    if out:
        out.write_text(text, encoding="utf-8")
        print(f"the next {'tier' if approved else 'wave'}: {len(wave)} package{'s' if len(wave) != 1 else ''}"
              + (f" ({', '.join(r['package'] for r in wave)})" if wave else ""))
    else:
        print(text, end="")
    return 1 if failed else 0
