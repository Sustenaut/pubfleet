"""`pubfleet third-party --told`: what one pull request's report says, for the nightly's message.

    pubfleet third-party --told REPORT.zip --repo OWNER/NAME --pr N --run ID

REPORT.zip is the artifact third-party.yml leaves. The job that wrote it had opened archives
that may have been written to attack it, and this command runs beside the nightly's token.
So the report is data: read from the zip without unpacking it, no further than MOST_BYTES,
and only counted. A name or a version leaves here only when it looks like one; any other is
counted without it. Prints one line of JSON, which message.sh puts together:

    {"repo", "pr", "run", "unnamed": {"new", "look", "unread"},
     "versions": [{"is": "pypi:NAME VERSION", "says": "NAME VERSION", "look", "unread"}]}

A report that can't be read is {"repo", "pr", "run", "why": "unreadable"}; reports.sh says the
same of one that is not there, with why it isn't. The names are a pointer to the report, for a
person: whoever can publish a package chose them, and they prove nothing.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

from .third_party import REGISTRY, counts, to_look_at

MOST_BYTES = 50_000_000
NAME = re.compile(r"(?:@[A-Za-z0-9][A-Za-z0-9._-]{0,99}/)?[A-Za-z0-9_][A-Za-z0-9._-]{0,127}")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+!_-]{0,79}")


def _report(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as held, held.open("report.json") as report:
        text = report.read(MOST_BYTES + 1)
    if len(text) > MOST_BYTES:
        raise ValueError("the report is too long")
    said = json.loads(text)
    ones = said["versions"]
    if not isinstance(ones, list) or not all(isinstance(one, dict) for one in ones):
        raise ValueError("the report's versions are no list of objects")
    return {"versions": ones}


def _names(one: dict[str, Any]) -> tuple[str, str] | None:
    """What tells this version from any other, and what the message calls it."""
    name, version, ecosystem = one.get("name"), one.get("version"), one.get("ecosystem")
    if (isinstance(name, str) and isinstance(version, str) and isinstance(ecosystem, str) and ecosystem in REGISTRY
            and NAME.fullmatch(name) and VERSION.fullmatch(version)):
        return f"{ecosystem}:{name} {version}", f"{name} {version}"
    return None


def told(path: Path, repo: str, pr: int, run: int) -> dict[str, Any]:
    where: dict[str, Any] = {"repo": repo, "pr": pr, "run": run}
    versions = []
    try:
        report = _report(path)
        new, look, unread = counts(report)
        for one in report["versions"]:
            if names := _names(one):
                versions.append({"is": names[0], "says": names[1], "look": to_look_at(one), "unread": "not_read" in one})
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, NotImplementedError, RuntimeError,
            zipfile.BadZipFile):
        return where | {"why": "unreadable"}
    return where | {"versions": versions, "unnamed": {
        "new": new - len(versions), "look": look - sum(one["look"] for one in versions),
        "unread": unread - sum(one["unread"] for one in versions)}}
