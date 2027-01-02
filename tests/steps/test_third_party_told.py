"""Steps for the package reports in the nightly's message (reports.sh, third_party_told.py):
the real script, with a `gh` that answers from files."""

import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet import cli, third_party_told

scenarios("../features/third_party_told.feature")

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "nightly" / "reports.sh"
HEAD = "0123456789abcdef0123456789abcdef01234567"
# Answers from a file named after the address, through jq as gh's own --jq would.
FAKE_GH = """#!/usr/bin/env bash
file="$GIVEN/$(tr '/?&=' '____' <<<"$2")"
[[ -f "$file" ]] || { echo "unexpected: $*" >&2; exit 1; }
if [[ "${3:-}" == --jq ]]; then jq -r "$4" "$file"; else cat "$file"; fi
"""
PULL, WORKFLOWS = "pulls/7", "actions/workflows?per_page=100"
RUNS = f"actions/runs?head_sha={HEAD}&event=pull_request&per_page=100"
JOBS, ARTIFACTS, ZIP = ("actions/runs/42/jobs?per_page=100", "actions/runs/42/artifacts?name=third-party-report",
                        "actions/artifacts/9/zip")
# The command in this process, so that its coverage counts, is run by `gathered` below.
FAKE_PYTHON = f"""#!/usr/bin/env bash
exec "{sys.executable}" "$@"
"""


def _at(night, address):
    return night["given"] / re.sub(r"[/?&=]", "_", f"repos/o/a/{address}")


def _answer(night, address, answer):
    _at(night, address).write_text(json.dumps(answer))


def _zip(night, text):
    with zipfile.ZipFile(_at(night, ZIP), "w", zipfile.ZIP_DEFLATED) as held:
        held.writestr("report.json", text)
        held.writestr("summary.md", "# Third-party updates")


def _run(night, conclusion="success", status="completed"):
    _answer(night, RUNS, {"workflow_runs": [
        {"name": "ci", "id": 50, "status": "completed", "conclusion": "success"},
        {"name": "third-party", "id": 41, "status": "completed", "conclusion": "cancelled"},
        {"name": "third-party", "id": 42, "status": status, "conclusion": conclusion}]})


@pytest.fixture
def night(tmp_path):
    given_, bin_ = tmp_path / "given", tmp_path / "bin"
    given_.mkdir()
    bin_.mkdir()
    for name, text in (("gh", FAKE_GH), ("python", FAKE_PYTHON)):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    return {"given": given_, "tmp": tmp_path, "env": {
        **os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "GIVEN": str(given_), "REPO": "o/a",
        "TOLD": str(tmp_path / "told.jsonl"), "REPORTS": str(tmp_path / "reports.json")}}


@given('the night told of "o/a" and its pull request #7')
def told_of(night):
    lines = [{"repo": "o/a", "state": "merged", "text": "merged", "pr": "7"}, {"repo": "o/a", "state": "failed", "text": "x", "pr": ""},
             {"repo": "o/a", "state": "merged", "text": "again", "pr": "7"}]
    (night["tmp"] / "told.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    _answer(night, WORKFLOWS, {"workflows": [{"name": "ci", "state": "active"}, {"name": "third-party", "state": "active"}]})
    _answer(night, PULL, {"head": {"sha": HEAD}})
    _run(night)
    _answer(night, ARTIFACTS, {"artifacts": [{"id": 9, "size_in_bytes": 1000}]})


@given("#7 brings a report of:")
def report_has(night, datatable):
    what = {"look": {"report": {"loud": True}}, "new": {"report": {"loud": False}, "record": []}, "unread": {"not_read": "out of time"}}
    odd = {"200 letters": "a" * 200, "no text": ["left-pad"], "left-pad\\n": "left-pad\n", "1.0.0\\n<!channel>": "1.0.0\n<!channel>"}
    _zip(night, json.dumps({"versions": [{"ecosystem": e, "name": odd.get(n, n), "version": odd.get(v, v), **what[w]}
                                         for e, n, v, w in datatable[1:]]}))


@given("#7 brought nothing new, so its run has no report")
def no_artifact(night):
    _answer(night, ARTIFACTS, {"artifacts": []})


@given("the repository has no third-party workflow")
def no_workflow(night):
    _answer(night, WORKFLOWS, {"workflows": [{"name": "ci", "state": "active"}]})


@given("the night told of no pull request")
def told_none(night):
    (night["tmp"] / "told.jsonl").write_text('{"repo": "o/a", "state": "failed", "text": "x", "pr": ""}\n')


@given(parsers.parse("the third-party run on #7 {why}"))
def run_bad(night, why):
    if why == "is not there yet":
        _answer(night, RUNS, {"workflow_runs": [{"name": "ci", "id": 50, "status": "completed", "conclusion": "success"}]})
    elif why == "has not ended":
        _run(night, None, "in_progress")
    elif why == "was cancelled":
        _run(night, "cancelled")
        _answer(night, JOBS, {"jobs": [{"conclusion": "cancelled", "runner_id": 0, "steps": []}]})
    else:
        _run(night, "failure")
        ran = {"conclusion": "failure", "runner_id": 1000095233, "steps": [{"name": "read"}]}
        idle = {"conclusion": "failure", "runner_id": 0, "steps": []}
        jobs = {"failed": [idle, ran], "got no machine": [idle, {"conclusion": "skipped", "runner_id": 0, "steps": []}]}
        if why in jobs:
            _answer(night, JOBS, {"jobs": jobs[why]})
        else:
            assert why == "failed, and its jobs can't be read"


@given(parsers.parse("the report on #7 {why}"))
def report_bad(night, why):
    texts = {"holds no JSON": "{", "holds a list": "[]", "holds versions of no shape": '{"versions": [1]}',
             "is longer than is read": '{"versions": []}' + " " * third_party_told.MOST_BYTES}
    if why in texts:
        _zip(night, texts[why])
    elif why == "is no zip":
        _at(night, ZIP).write_text("no zip")
    elif why == "is too big to download":
        _zip(night, '{"versions": []}')
        _answer(night, ARTIFACTS, {"artifacts": [{"id": 9, "size_in_bytes": 60000001}]})
    else:
        assert why == "could not be downloaded"


@given(parsers.parse("GitHub does not answer for {what}"))
def unanswered(night, what):
    _at(night, {"the pull request": PULL, "its runs": RUNS, "its artifacts": ARTIFACTS, "the workflows": WORKFLOWS}[what]).unlink()


@when("the reports are gathered", target_fixture="lines")
def gathered(night, capsys):
    done = subprocess.run([str(SCRIPT)], env=night["env"], capture_output=True, text=True, check=True)
    lines = [json.loads(line) for line in (night["tmp"] / "reports.json").read_text().splitlines()]
    report = _at(night, ZIP)
    if lines and report.exists():  # the same answer from the command run in this process
        assert cli.main(["third-party", "--told", str(report), "--repo", "o/a", "--pr", "7", "--run", "42"]) == 0
        here = json.loads(capsys.readouterr().out)
        assert here == lines[0] or "why" in lines[0], (here, lines, done.stderr)
    return lines


@then("the line for #7 has the versions:")
def has_versions(lines, datatable):
    assert [{k: lines[0][k] for k in ("repo", "pr", "run")}] == [{"repo": "o/a", "pr": 7, "run": 42}] and len(lines) == 1, lines
    assert [[v["is"], json.dumps(v["look"]), json.dumps(v["unread"])] for v in lines[0]["versions"]] == datatable[1:], lines
    assert all(v["is"].split(":", 1)[1] == v["says"] for v in lines[0]["versions"])


@then("the line for #7 counts 1 new version and 1 to look at, and names none")
def unnamed(lines):
    assert lines == [{"repo": "o/a", "pr": 7, "run": 42, "unnamed": {"new": 1, "look": 1, "unread": 0}, "versions": []}]


@then("nothing is written for #7")
def nothing(lines):
    assert lines == []


@then(parsers.parse('the line for #7 says "{why}", with {run}'))
def is_none(lines, why, run):
    assert lines == [{"repo": "o/a", "pr": 7, "run": {"its run": 42, "no run": None}[run], "why": why}]


def _stopped(*arguments):
    with pytest.raises(SystemExit) as stopped:
        cli.main(["third-party", *arguments])
    return str(stopped.value)


@when("--told is run without the pull request", target_fixture="said")
def told_bare():
    return _stopped("--told", "report.zip")


@when("--read is run without --out", target_fixture="said")
def read_bare():
    return _stopped("--read", "moved.json")


@then(parsers.parse('it stops with "{text}"'))
def stops(said, text):
    assert text in said
