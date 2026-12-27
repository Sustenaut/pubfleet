"""`pubfleet waves --next`: the next wave of the night's releases, in dependency order.

    pubfleet waves --next --repos FILE --ready DIR [--only PACKAGE] [--out FILE] [--replay FILE] [--record FILE]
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

With `--only PACKAGE` the wave is that package alone, when the next wave could hold it. One that is
not due, or waits for another, is refused: it writes an empty wave, says why and exits 1. What it
waits for is not added, since a package's pin can only move to a tag that exists.

`--scope PACKAGE` says which repositories a wave of that package has to look at, before any of them
is: the one that releases it and every one it needs, however far down, printed as a JSON array.
Nothing else decides whether it can go, so the workflow runs `pubrel ready` in no other. It exits 1,
printing none, when no listed repository releases the package, or one can't be read: a name that
nobody is known to own may be a need.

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
        return None, "nothing to release"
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
    """The rows of the next wave, and why each other due repository waits. `only` is the package
    that the wave is cut down to; empty for all of them."""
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
    if only:
        for row in (r for r in wave if r["package"] != only):
            waiting[row["repository"]] = f"this wave is of {only} only"
        wave = [r for r in wave if r["package"] == only]
    for row in wave[MAX_ROWS:]:
        waiting[row["repository"]] = f"over the wave's {MAX_ROWS} packages"
    return wave[:MAX_ROWS], waiting


def refusal(only: str, rows: dict[str, dict[str, str]], waiting: dict[str, str], undue: dict[str, str]) -> str:
    """Why the package asked for can't be in the next wave."""
    for repository, row in rows.items():
        if row["package"] == only:
            return f"{only} {waiting[repository]}"
    return f"{only} is not due: {undue.get(only, 'no repository here reports it')}"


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
    """Prints the repositories that decide whether `package` can be released."""
    g, problems = _graph(repos_file, replay, record)
    found = [name for name, repo in g.repos.items() if repo.releases == package]
    if problems or len(found) != 1:
        if not problems:
            said = f"{', '.join(sorted(found))} all release" if found else "no repository here releases"
            print(f"pubfleet waves: {said} {package}", file=sys.stderr)
        return 1
    print(json.dumps(sorted({found[0], *below(g, found[0])})))
    return 0


def run(repos_file: Path, ready_dir: Path, out: Path | None, replay: Path | None, record: Path | None,
        only: str = "") -> int:
    rows: dict[str, dict[str, str]] = {}
    undue: dict[str, str] = {}  # package -> why it is not due
    failed = False
    for path in sorted(ready_dir.glob("*.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        row, why = due(report)
        if row is not None:
            rows[row["repository"]] = row
        elif why == "unreadable":
            print(f"pubfleet waves: {path.name} is no report of `pubrel ready`", file=sys.stderr)
            failed = True
        else:
            print(f"not due: {report['repository']}: {why}", file=sys.stderr)
            undue[str(report.get("package"))] = why
    g, problems = _graph(repos_file, replay, record)
    unlisted = sorted(set(rows) - set(g.repos))
    for repository in unlisted:
        print(f"pubfleet waves: {repository} is not in the repos file", file=sys.stderr)
        del rows[repository]
    wave, waiting = next_wave(g, rows, only)
    for repository, why in sorted(waiting.items()):
        print(f"waiting: {repository}: {why}", file=sys.stderr)
    failed = failed or bool(problems or unlisted)
    if failed:
        # A report or a repository it couldn't read leaves edges unknown: the wave may be wrong,
        # so none is written, and a step that forgets the exit code posts nothing.
        wave = []
        print("pubfleet waves: no wave, since the above could not be read", file=sys.stderr)
    elif only and not wave:
        failed = True
        print(f"pubfleet waves: no wave: {refusal(only, rows, waiting, undue)}", file=sys.stderr)
    text = json.dumps({"packages": wave}, indent=2) + "\n"
    if out:
        out.write_text(text, encoding="utf-8")
        print(f"the next wave: {len(wave)} package{'s' if len(wave) != 1 else ''}"
              + (f" ({', '.join(r['package'] for r in wave)})" if wave else ""))
    else:
        print(text, end="")
    return 1 if failed else 0
