"""An issue for each cause without a healing rule, in the private state repository.

    pubfleet healing --issues TOLD --repo OWNER/NAME --governed JSON [FILE]

TOLD is what the nightly's jobs told of each repository (message.sh reads it too), FILE the
healing rules (healing.py). For each cause something is held by:

- without a rule, one issue is opened, or the open one brought up to date when what is held
  changed. It asks for a rule, and stays when nothing is held any more: the cause comes back;
- with a rule, whatever its mode, the open issue is closed. A rule at `report` is the decision
  that a person handles the cause.

A cause that goes by itself (`Use.passing`) gets none. A person who closes an issue without a
rule sees it opened again the next night the cause holds something.

The jobs that told ran other repositories' code, and a Claude session may act on the issue. So
nothing here is free text: a cause this pubfleet knows, with its own words for it, a governed
repository, and a package, a version and a day of the right shape. Anything else is left out
and counted. This prints counts alone, since the nightly's logs are public.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .healing import Use, read

# What GitHub is asked with: method, path, body.
Ask = Callable[..., Any]
SHAPES = {"about": re.compile(r"(@[\w.-]{1,100}/)?[\w.-]{1,100}", re.A), "floor": re.compile(r"\d[\w.+-]{0,60}", re.A),
          "since": re.compile(r"\d{4}-\d\d-\d\d")}
MARK = re.compile(r"<!-- pubfleet healing: ([a-z]{1,40}/[a-z-]{1,40}) -->")
Row = tuple[str, str, str, str]  # package, floor, repository, since


def held(told: Path, governed: set[str], uses: Mapping[str, Use]) -> tuple[dict[str, set[Row]], int]:
    """What each cause holds, and how many entries were not understood."""
    out: dict[str, set[Row]] = {}
    odd = 0
    for path in sorted(told.rglob("*.jsonl")):
        for text in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                line = json.loads(text)
                repo, left = line["repo"], line.get("left", [])
                entries = [(x["cause"], x["about"], x.get("floor", ""), x.get("since", "")) for x in left]
            except (ValueError, KeyError, TypeError, AttributeError):
                odd += 1
                continue
            for cause, about, floor, since in entries:
                if not all(isinstance(v, str) for v in (repo, cause, about, floor, since)) or repo not in governed \
                        or not any(cause in u.causes for u in uses.values()) or not SHAPES["about"].fullmatch(about) \
                        or (floor and not SHAPES["floor"].fullmatch(floor)) \
                        or (since and not SHAPES["since"].fullmatch(since)):
                    odd += 1
                    continue
                out.setdefault(cause, set()).add((about, floor, repo, since))
    return out, odd


def body(cause: str, says: str, rows: set[Row]) -> str:
    lines = [f"| `{about}` | {floor or 'none'} | {repo} | {since or 'not known'} |" for about, floor, repo, since in sorted(rows)]
    return "\n".join([
        f"The nightly has no rule for `{cause}`: {says}. It holds these below their floor:", "",
        "| Package | Floor | Repository | Since |", "|---|---|---|---|", *lines, "",
        f"This closes by itself once `healing.json` has a rule for `{cause}`: one that names a repair, or one at "
        "`report`, without a repair, when a person is to handle it. A repair pubfleet doesn't have yet is written there first.",
        "", "The nightly keeps the table up to date.", "", f"<!-- pubfleet healing: {cause} -->", ""])


def open_issues(ask: Ask, repo: str) -> dict[str, dict]:
    """The open issues this made, by cause."""
    out: dict[str, dict] = {}
    page = 1
    while True:
        batch = ask("GET", f"repos/{repo}/issues?state=open&sort=created&direction=asc&per_page=100&page={page}")
        for issue in batch:
            if "pull_request" not in issue and (found := MARK.search(issue.get("body") or "")):
                out.setdefault(found[1], issue)
        if len(batch) < 100:
            return out
        page += 1


def same(one: str, other: str) -> bool:
    return one.replace("\r\n", "\n").strip() == other.replace("\r\n", "\n").strip()


def run(told: Path, rules_file: Path, repo: str, governed: set[str], uses: Mapping[str, Use], ask: Ask) -> int:
    rules, problems = read(rules_file, uses)
    if problems:
        # A cause whose rule can't be read looks as if it had none.
        print("::warning::healing: the rules have problems, so no issue was opened or closed", file=sys.stderr)
        return 0
    causes = {c: says for u in uses.values() for c, says in u.causes.items() if c not in u.passing}
    found, odd = held(told, governed, uses)
    issues = open_issues(ask, repo)
    opened = updated = closed = 0
    for cause, says in causes.items():
        issue = issues.get(cause)
        if cause in rules:
            if issue:
                ask("POST", f"repos/{repo}/issues/{issue['number']}/comments",
                    {"body": f"Closed by the nightly: `healing.json` has a rule for `{cause}`."})
                ask("PATCH", f"repos/{repo}/issues/{issue['number']}", {"state": "closed", "state_reason": "completed"})
                closed += 1
        elif rows := found.get(cause):
            text = body(cause, says, rows)
            if issue is None:
                ask("POST", f"repos/{repo}/issues", {"title": f"Healing rule wanted: {cause}", "body": text})
                opened += 1
            elif not same(issue["body"], text):
                ask("PATCH", f"repos/{repo}/issues/{issue['number']}", {"body": text})
                updated += 1
    print(f"Issues for causes without a healing rule: {opened} opened, {updated} updated, {closed} closed")
    if odd:
        print(f"::warning::healing: {odd} of the lines told were not understood", file=sys.stderr)
    return 0
