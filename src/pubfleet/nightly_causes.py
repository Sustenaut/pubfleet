"""Why the nightly's update of a repository failed, by causes of its own.

    pubfleet nightly-causes --repo OWNER/NAME [--commit SHA --where pr|main] [--pr N] [--result FILE] [--stopped]

The second use of the healing loop (healing.py), `nightly`: it names, groups and reports, and
repairs nothing. It prints a JSON list, an entry for each cause and failed job, which the
nightly's scripts tell (lib.sh) for the message and the issues.

The cause comes from what GitHub answers about each job, and from what `pubrules nightly
--result` wrote, never from a log:

- `no-job`: the job failed without a runner or a step, so it never began;
- `no-runner`: the job has waited for a runner for over an hour;
- `tests`: one of the jobs that run tests in pubrules' CI failed;
- `no-versions`: pubrules found no set of versions for a file. What else fails on that pull
  request but tests and jobs that never ran is put down to it;
- `unknown`: anything else, the nightly's own job among it (`--stopped`). It asks for a name here, not for a rule.

A job is looked at in the same way on the pull request and on main after a merge, and the
entry says where it was. A job's name is given only when it is one of pubrules' own, since a
repository chooses the others. The result file is written in a job that also runs the
repository's code: look at that again before a repair hangs on one of these causes.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .github import GITHUB_FAILED, status
from .healing import IN, Column, Use

USE = "nightly"
CAUSES = {f"{USE}/{cause}": says for cause, says in {
    "no-versions": "pip or uv finds no set of versions that meets every requirement",
    "no-job": "GitHub did not start the job",
    "no-runner": "the job waits for a runner that does not come",
    "tests": "tests fail with the new versions",
    "unknown": "what failed has no name yet",
}.items()}
UNKNOWN = f"{USE}/unknown"
# The jobs of pubrules' CI, by the name each has there; those that run tests; the one that sums up.
TESTS = frozenset({"functional", "browser", "test", "tests", "cross", "fuzz"})
JOBS = TESTS | {"tested", "lint", "audit", "osv", "review", "sonar", "checks", "links", "gates", "msrv", "toolchains", "terraform"}
SUMMARY = "passed"
OTHER = "other"
OWN = "nightly"  # the nightly's own job in the repository
# The reports no merge waits for (lib.sh, ci_runs).
REPORTS = frozenset({"third-party", "change-notes"})
FINE = frozenset({"success", "skipped", "neutral"})
WHERE = {"pr": "pull request", "main": "main"}
WAITED = dt.timedelta(hours=1)

Ask = Callable[..., Any]


def called(name: str) -> str:
    """A job's own name: `ci / functional / functional (3.14)` is functional."""
    last = name.rsplit(" / ", 1)[-1].split(" (", 1)[0].strip().lower()
    return last if last in JOBS or last == SUMMARY else OTHER


def waits(job: dict, now: dt.datetime) -> bool:
    """Whether the job has been queued for so long that no runner will come."""
    if job.get("status") != "queued":
        return False
    return now - dt.datetime.fromisoformat(job["created_at"].replace("Z", "+00:00")) >= WAITED


def cause_of(job: dict, now: dt.datetime) -> str:
    """One job's cause, without the use's name; empty when nothing is wrong with it."""
    if waits(job, now):
        return "no-runner"
    if job.get("status") != "completed" or job.get("conclusion") in FINE:
        return ""
    if job.get("conclusion") == "failure" and not job.get("runner_id") and not job.get("steps"):
        return "no-job"
    return "tests" if called(job["name"]) in TESTS and job.get("conclusion") != "cancelled" else "unknown"


def pages(ask: Ask, path: str, key: str) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        batch = ask("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")[key]
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def failed_jobs(ask: Ask, repo: str, commit: str, now: dt.datetime) -> list[tuple[str, str]]:
    """Each thing wrong with the commit's runs: its cause and the job's name. A run that failed
    with no job to blame, such as one whose workflow file is broken, is unknown. An image built
    ahead that failed held nothing up where the deploy passed: it built its own (deploys.sh)."""
    out = []
    runs = pages(ask, f"repos/{repo}/actions/runs?head_sha={commit}", "workflow_runs")
    beside = REPORTS | ({"image"} if any(r["name"] == "deploy" and r["conclusion"] == "success" for r in runs) else set())
    for run in runs:
        if run["name"] in beside or (run["status"] == "completed" and run["conclusion"] in FINE):
            continue
        found = [(cause, called(job["name"]), job.get("conclusion") == "cancelled") for job in pages(ask, f"repos/{repo}/actions/runs/{run['id']}/jobs", "jobs")
                 if (cause := cause_of(job, now))]
        # A job that fails cancels others, and the one that sums up fails with it.
        blamed = [f for f in found if f[1] != SUMMARY]
        blamed = [f for f in blamed if not f[2]] or blamed
        out += [f[:2] for f in blamed] or ([("unknown", OTHER)] if run["status"] == "completed" else [])
    return out


def no_versions(result: Path | None) -> bool:
    """Whether `pubrules nightly --result` names a file without a set of versions."""
    if result is None or not result.is_file():
        return False
    try:
        return bool(json.loads(result.read_text(encoding="utf-8"))["no_versions"])
    except (ValueError, KeyError, TypeError):
        return False


def entries(ask: Ask, repo: str, commit: str, where: str, pr: str, result: Path | None, stopped: bool,
            now: dt.datetime) -> list[dict]:
    """What is told of each cause, once for each job it is the cause of."""
    found: list[tuple[str, str]] = []
    if commit:
        try:
            found = failed_jobs(ask, repo, commit, now)
        except (*GITHUB_FAILED, KeyError, TypeError, ValueError) as e:
            code = status(e) if isinstance(e, GITHUB_FAILED) else None
            print(f"::warning::{repo}: why the runs failed can't be read ({code or 'no answer that can be read'})", file=sys.stderr)
            found = [("unknown", OTHER)]
    if where == "pr" and no_versions(result):
        found = [("no-versions", ""), *(f for f in found if f[0] != "unknown")]
    elif stopped:
        found.append(("unknown", OWN))
    return [{"cause": f"{USE}/{cause}", "says": CAUSES[f"{USE}/{cause}"], "about": "", "where": WHERE[where], "job": job, "pr": pr}
            for cause, job in dict.fromkeys(found)]


COLUMNS = (IN, Column("pr", "Pull request", re.compile(r"[1-9]\d{0,8}", re.A), "none"),
           Column("where", "Where", re.compile("|".join(WHERE.values()))),
           Column("job", "Job", re.compile("|".join(sorted({*JOBS, SUMMARY, OTHER, OWN}))), "none"))
USES = {USE: Use(USE, CAUSES, {}, holds="It is why these failed in the last night:", columns=COLUMNS, unnamed=frozenset({UNKNOWN}))}


def run(ask: Ask, repo: str, commit: str, where: str, pr: str, result: Path | None, stopped: bool) -> int:
    print(json.dumps(entries(ask, repo, commit, where, pr, result, stopped, dt.datetime.now(dt.timezone.utc))))
    return 0
