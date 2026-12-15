"""`pubfleet runners --check | --apply`: where an owner's private repositories run their CI.

A state file's `ci` block names the runners the private repositories' jobs on their
ci.runs-on default take, the labels that may be named, and the owner's billing page:

    "ci": {"version": 1, "private-runner": "my-runners", "runners": ["my-runners", "ubuntu-latest"],
           "billing": "https://github.com/organizations/OWNER/settings/billing",
           "included-compute-usd": 18}

pubrules' workflows read the organization variable CI_RUNS_ON when a run starts, and take
it only where it is one of the labels the repository's own runs-on names, or ubuntu-latest
(pubrules' README, ci block, runs-on). This keeps that variable to `private-runner`, visible
to the owner's private repositories only, so a public one never sees it. A change is a pull
request to the state file; merging it moves every private repository's next jobs, with no
sync anywhere.

`--check` changes nothing: it prints how the variable differs, and fails when it does.
`--apply` creates or updates it. Both then say, for this month or `--month YYYY-MM`, what the private repositories' Actions have
cost this month, from GitHub's usage report, beside the billing page: public repositories'
use is free and left out, and `included-compute-usd`, where the block gives it, is what the
plan includes. A report that can't be read is said, and fails nothing. Reading the variable
and the report takes a token with the organization permissions Variables (write, for
--apply) and Administration (read).

Later the block moves into pubforge with the rest of an owner's GitHub state.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

from .github import GITHUB_FAILED, GitHub, said, status

BLOCK = "ci"
VARIABLE = "CI_RUNS_ON"
VISIBILITY = "private"
SETTINGS = ("version", "private-runner", "runners", "billing", "included-compute-usd")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
PAGE = 100


def problems(state: dict) -> list[str]:
    """What is wrong with the state's ci block, one phrase each; nothing without one."""
    if BLOCK not in state:
        return []
    block = state[BLOCK]
    where = f"its {BLOCK} block"
    if not isinstance(block, dict):
        return [f"{where} must be an object"]
    out = [f"{where}: {key} is not a setting; it takes {', '.join(SETTINGS)}"
           for key in sorted(block.keys() - set(SETTINGS))]
    if block.get("version") != 1:
        out.append(f"{where}: version must be 1")
    runners = block.get("runners")
    if (not isinstance(runners, list) or not runners
            or not all(isinstance(r, str) and LABEL.fullmatch(r) for r in runners)):
        out.append(f'{where}: runners must list the runner labels it may name, such as ["my-runners", "ubuntu-latest"]')
        runners = []
    chosen = block.get("private-runner")
    if not isinstance(chosen, str) or chosen not in runners:
        out.append(f"{where}: private-runner must be one of its runners ({', '.join(runners) or 'none'}), "
                   f"not {json.dumps(chosen)}")
    owner = state.get("owner", "")
    page = f"https://github.com/organizations/{owner}/settings/billing"
    billing = block.get("billing")
    if not isinstance(billing, str) or not billing.startswith(page):
        out.append(f"{where}: billing must be the owner's billing page, {page}")
    included = block.get("included-compute-usd", 0)
    if isinstance(included, bool) or not isinstance(included, (int, float)) or included < 0:
        out.append(f"{where}: included-compute-usd must be a number of dollars")
    return out


def live(api: GitHub, owner: str) -> dict | None:
    """The organization's CI_RUNS_ON, or None when it holds none."""
    try:
        return api("GET", f"orgs/{owner}/actions/variables/{VARIABLE}", None)
    except GITHUB_FAILED as e:
        if status(e) == 404:
            return None
        raise


def private_repositories(api: GitHub, owner: str) -> set[str]:
    """The names of the owner's private repositories."""
    out: set[str] = set()
    page = 1
    while True:
        batch = api("GET", f"orgs/{owner}/repos?type=private&per_page={PAGE}&page={page}", None) or []
        out |= {r["name"] for r in batch if r.get("private")}
        if len(batch) < PAGE:
            return out
        page += 1


def spent(rows: list[dict], private: set[str]) -> tuple[float, float]:
    """What the private repositories' Actions cost in the rows of a usage report: before any
    discount (what counts against the included compute), and what is billed."""
    mine = [r for r in rows if str(r.get("product", "")).lower() == "actions"
            and str(r.get("repositoryName", "")).rpartition("/")[2] in private]
    return (round(sum(float(r.get("grossAmount") or 0) for r in mine), 2),
            round(sum(float(r.get("netAmount") or 0) for r in mine), 2))


def usage(api: GitHub, owner: str, block: dict, today: dt.date) -> list[str]:
    """This month's private Actions cost, as lines, beside the billing page."""
    link = f"  billing: {block['billing']}"
    try:
        report = api("GET", f"organizations/{owner}/settings/billing/usage?year={today.year}&month={today.month}",
                     None) or {}
        private = private_repositories(api, owner)
    except GITHUB_FAILED as e:
        return [f"{owner}: this month's Actions use can't be read ({said(e)})", link]
    gross, net = spent(report.get("usageItems") or [], private)
    included = block.get("included-compute-usd")
    of = f" of ${included:.2f} included" if included else ""
    return [f"{owner}: private repositories' Actions in {today:%Y-%m}: ${gross:.2f}{of}, ${net:.2f} billed", link]


def converge(api: GitHub, owner: str, block: dict, apply: bool) -> tuple[list[str], bool, bool]:
    """Lines, whether the variable differs, and whether setting it failed."""
    want = block["private-runner"]
    try:
        have = live(api, owner)
    except GITHUB_FAILED as e:
        return [f"{owner}: {VARIABLE} can't be read ({said(e)})"], False, True
    if have and have.get("value") == want and have.get("visibility") == VISIBILITY:
        return [f"{owner}: {VARIABLE} is {want}, for private repositories, as the state says"], False, False
    lines = [f"{owner}: {VARIABLE} differs from the state"]
    if have is None:
        lines.append(f"  not set; the state has {want}, for private repositories")
    else:
        lines += [f"  - {have.get('value')} (visibility {have.get('visibility')})",
                  f"  + {want} (visibility {VISIBILITY})"]
    if not apply:
        return lines, True, False
    body = {"name": VARIABLE, "value": want, "visibility": VISIBILITY}
    try:
        if have is None:
            api("POST", f"orgs/{owner}/actions/variables", body)
        else:
            api("PATCH", f"orgs/{owner}/actions/variables/{VARIABLE}", body)
    except GITHUB_FAILED as e:
        return [*lines, f"  FAILED   {said(e)}"], True, True
    return [*lines, f"  set      {VARIABLE}"], True, False


def month(text: str | None) -> dt.date:
    """The first day of the month YYYY-MM, or of this one (UTC)."""
    if text is None:
        return dt.datetime.now(dt.UTC).date().replace(day=1)
    try:
        return dt.datetime.strptime(text, "%Y-%m").date()
    except ValueError:
        sys.exit(f"pubfleet runners: --month takes YYYY-MM, not {text!r}")


def run(path: Path, apply: bool, api: GitHub | None = None, today: dt.date | None = None) -> int:
    from .state import shape  # noqa: PLC0415 - state reads this module's problems
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"pubfleet runners: {path}: {e}")
    if bad := shape(state):
        sys.exit(f"pubfleet runners: {path}: {'; '.join(bad)}")
    if BLOCK not in state:
        print(f"{path}: no {BLOCK} block, so {VARIABLE} is left as it is")
        return 0
    api = api or GitHub()
    owner, block = state["owner"], state[BLOCK]
    lines, differs, failed = converge(api, owner, block, apply)
    lines += usage(api, owner, block, today or month(None))
    print("\n".join(lines))
    return 1 if failed or (differs and not apply) else 0
