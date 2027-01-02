"""An issue for each cause without a healing rule, in the private state repository.

    pubfleet healing issues TOLD --repo OWNER/NAME --governed JSON [FILE]

TOLD is what the nightly's jobs told of each repository (message.sh reads it too), FILE the
healing rules (healing.py). For each cause something is held by:

- without a rule, one issue is opened, or the open one brought up to date when what is held
  changed. A repository whose job failed without saying what it left, or told nothing, keeps
  the rows it had. The issue asks for a rule, and stays, saying so, when nothing is held any
  more: the cause comes back;
- with a rule, whatever its mode, the open issue is closed. A rule at `report` is the decision
  that a person handles the cause.

A cause with no name of its own yet (`Use.unnamed`) asks for one, and never for a rule: only a
person closes its issue. A cause that goes by itself (`Use.passing`) gets none. A person who closes an issue without a
rule sees it opened again the next night the cause holds something.

The jobs that told ran other repositories' code, and a Claude session may act on the issue. So
nothing here is free text: a cause this pubfleet knows, with its own words for it, a governed
repository, and facts of the shape the use gives them (`Use.columns`), such as a version. Anything else is left out
and counted. This prints counts alone, since the nightly's logs are public. The table may say
which repositories hold a version with a known hole, so it is written in a private repository
only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .github import GITHUB_FAILED, status
from .healing import IN, Column, Use, read
from .notes import note

# What GitHub is asked with: method, path, body.
Ask = Callable[..., Any]
MARK = re.compile(r"<!-- pubfleet healing: ([a-z]{1,40}/[a-z-]{1,40}) -->")
# GitHub takes 65,536 characters; a row is 400 at the most.
ROWS = 150
Row = tuple[str, ...]  # a value for each of the use's columns, empty when it isn't known


def shaped(columns: tuple[Column, ...], row: Row) -> bool:
    return len(row) == len(columns) and all(c.shape.fullmatch(v) if v else c.empty for c, v in zip(columns, row, strict=True))


class PublicRepository(Exception):
    """The issues would be public."""


def use_of(cause: str, uses: Mapping[str, Use]) -> Use | None:
    return next((u for u in uses.values() if cause in u.causes), None)


def held(told: Path, governed: set[str], uses: Mapping[str, Use]) -> tuple[dict[str, set[Row]], dict[str, set[str]], int]:
    """What each cause holds, for each use the repositories of which that is not known, and how
    many entries were not understood."""
    out: dict[str, set[Row]] = {}
    files = {p.stem for p in told.rglob("*.jsonl")}
    unknown = {r for r in governed if r.partition("/")[2] not in files}
    # A file is named after its repository, which a line that can't be read doesn't say.
    of = {r.partition("/")[2]: r for r in governed}
    said: dict[str, set[str]] = {name: set() for name in uses}
    odd = 0
    for path in sorted(told.rglob("*.jsonl")):
        for text in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                line = json.loads(text)
                repo, left = line["repo"], line.get("left", [])
                if not isinstance(repo, str):
                    raise TypeError("a repository's name is text")
                if line.get("state") == "failed" and repo in governed:
                    unknown.add(repo)
                entries = [(x["cause"], x | {"repo": repo}) for x in left]
            except (ValueError, KeyError, TypeError, AttributeError):
                odd += 1
                unknown |= {of[path.stem]} if path.stem in of else set()
                continue
            for cause, entry in entries:
                use = use_of(cause, uses) if isinstance(cause, str) else None
                row = tuple(entry.get(c.key, "") for c in use.columns) if use else ()
                if use is None or repo not in governed or not all(isinstance(v, str) for v in row) or not shaped(use.columns, row):
                    odd += 1
                    continue
                out.setdefault(cause, set()).add(row)
                said[use.name].add(repo)
    return out, {name: unknown - repos for name, repos in said.items()}, odd


def written(text: str, repos: set[str], columns: tuple[Column, ...]) -> set[Row]:
    """The rows an issue's table has for these repositories."""
    at = [c.key for c in columns].index(IN.key)
    found = [[v.strip("`") for v in line[2:-2].split(" | ")] for line in text.splitlines()
             if line.startswith("| ") and line.endswith(" |")]
    rows = {tuple("" if c.empty and v == c.empty else v for c, v in zip(columns, values, strict=True))
            for values in found if len(values) == len(columns)}
    return {r for r in rows if r[at] in repos and shaped(columns, r)}


def table(rows: set[Row], use: Use) -> list[str]:
    if not rows:
        return ["It holds nothing now."]
    lines = ["| " + " | ".join(f"`{v}`" if c.key == "about" else v or c.empty for c, v in zip(use.columns, row, strict=True)) + " |"
             for row in sorted(rows)]
    more = [f"And {len(lines) - ROWS} more.", ""] if len(lines) > ROWS else []
    return [use.holds, "", "| " + " | ".join(c.title for c in use.columns) + " |", "|" + "---|" * len(use.columns),
            *lines[:ROWS], "", *more][:-1]


def wanted(cause: str, use: Use) -> str:
    """The issue's title."""
    return f"{'Name' if cause in use.unnamed else 'Healing rule'} wanted: {cause}"


def asks(cause: str, use: Use) -> str:
    """What an issue asks for, and when it goes."""
    if cause in use.unnamed:
        return ("This asks for a name: a cause of its own in pubfleet, which looks for it, so that the next one is told apart. "
                "A rule can't answer it, since it would silence every later one. A person closes this.")
    repair = ("one that names a repair, or one at `report`, without a repair, when a person is to handle it. "
              "A repair pubfleet doesn't have yet is written there first." if use.repairs else
              "one at `report`, which says that a person handles it. pubfleet has no repair for it.")
    return f"This closes by itself once `healing.json` has a rule for `{cause}`: {repair}"


def body(cause: str, rows: set[Row], use: Use) -> str:
    lacks = "no name for what failed" if cause in use.unnamed else f"no rule for `{cause}`: {use.causes[cause]}"
    return "\n".join([
        f"The nightly has {lacks}.", "", *table(rows, use), "", asks(cause, use), "",
        "The nightly keeps this up to date. A repository it could not look at keeps the rows it had.", "", f"<!-- pubfleet healing: {cause} -->", ""])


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


def run(told: Path, rules_file: Path, repo: str, governed: set[str], uses: Mapping[str, Use], ask: Ask,
        skipped: frozenset[str] = frozenset()) -> None:
    """Keep the issues, but those of the uses `skipped`, which this run didn't look at."""
    rules, problems = read(rules_file, uses)
    if problems:
        # A cause whose rule can't be read looks as if it had none.
        note("::warning::healing: the rules have problems, so no issue was opened or closed")
        return
    try:
        opened, updated, closed, odd = keep(told, rules, repo, governed, uses, ask, skipped)
    except GITHUB_FAILED as e:
        note(f"::warning::healing: GitHub refused a call for the issues ({status(e) or 'no answer'})")
        return
    except PublicRepository:
        note("::warning::healing: the issues input names a repository that isn't private, so no issue was written")
        return
    print(f"Issues for causes without a healing rule: {opened} opened, {updated} updated, {closed} closed")
    if odd:
        note(f"::warning::healing: {odd} of the lines told were not understood")


def shown(ask: Ask) -> Ask:
    """`ask`, but each change is said and not made."""
    def only_read(method: str, path: str, body: Any = None) -> Any:
        if method == "GET":
            return ask(method, path, body)
        note(f"would {method} {path}: {body.get('title') or body.get('state') or 'its text'}")
        return {}
    return only_read


def keep(told: Path, rules: Mapping[str, dict], repo: str, governed: set[str], uses: Mapping[str, Use],
         ask: Ask, skipped: frozenset[str] = frozenset()) -> tuple[int, int, int, int]:
    """How many issues were opened, updated and closed, and how many entries were not understood."""
    if ask("GET", f"repos/{repo}").get("private") is not True:
        raise PublicRepository
    causes = {c: u for u in uses.values() if u.name not in skipped for c in u.causes if c not in u.passing}
    found, unknown, odd = held(told, governed, uses)
    issues = open_issues(ask, repo)
    opened = updated = closed = 0
    for cause, use in causes.items():
        issue = issues.get(cause)
        if cause in rules:
            if issue:
                ask("POST", f"repos/{repo}/issues/{issue['number']}/comments",
                    {"body": f"Closed by the nightly: `healing.json` has a rule for `{cause}`."})
                ask("PATCH", f"repos/{repo}/issues/{issue['number']}", {"state": "closed", "state_reason": "completed"})
                closed += 1
            continue
        rows = found.get(cause, set()) | (written(issue["body"], unknown[use.name], use.columns) if issue else set())
        text = body(cause, rows, use)
        if issue is None:
            if rows:
                ask("POST", f"repos/{repo}/issues", {"title": wanted(cause, use), "body": text})
                opened += 1
        elif not same(issue["body"], text):
            ask("PATCH", f"repos/{repo}/issues/{issue['number']}", {"body": text})
            updated += 1
    return opened, updated, closed, odd
