"""Steps for why the nightly's update of a repository failed (nightly_causes.py), with GitHub's answers as data."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from integrations.calls import Unavailable
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet import nightly_causes

scenarios("nightly_causes.feature")

NOON = dt.datetime(2027, 1, 2, 12, tzinfo=dt.timezone.utc)


@pytest.fixture
def world(tmp_path, capsys):
    return {"runs": {}, "result": tmp_path / "result.json", "refuses": False, "passed": set()}


def ask_of(world):
    def ask(method, path, body=None):
        assert method == "GET" and body is None
        if world["refuses"]:
            raise Unavailable("gh", "no answer")
        where, _, query = path.partition("?")
        assert "page=1" in query, path
        names = list(world["runs"])
        if where == "repos/o/r/actions/runs":
            assert "head_sha=abc" in query, path
            return {"workflow_runs": [{"id": n, "name": name, "status": "in_progress" if name == "waiting" else "completed",
                                       "conclusion": None if name == "waiting" else "success" if name in world["passed"] else "failure"} for n, name in enumerate(names)]}
        return {"jobs": world["runs"][names[int(where.split("/")[-2])]]}

    return ask


@given(parsers.re(r'the run "(?P<run>[^"]+)" failed with the job "(?P<name>[^"]+)", (?P<job>.+)'))
def run_failed(world, run, name, job):
    how, _, never = job.partition(", ")
    queued = how.startswith("queued since ")
    world["runs"].setdefault(run, []).append({
        "name": name, "status": "queued" if queued else "completed", "conclusion": None if queued else how,
        "created_at": f"2027-01-02T{how.split()[-1] if queued else '09:00'}:00Z",
        "runner_id": 0 if never or queued else 7, "steps": [] if never or queued else [{"name": "x"}]})


@given(parsers.parse('the run "{run}" failed without a job'))
def run_without_job(world, run):
    world["runs"][run] = []


@given(parsers.parse('the run "{run}" passed'))
def run_passed(world, run):
    world["runs"][run] = []
    world["passed"].add(run)


@given("pubrules found no set of versions")
def none_found(world):
    world["result"].write_text('{"version": 1, "no_versions": ["tests/requirements.txt"]}\n')


@given("pubrules wrote nothing")
def wrote_nothing(world):
    assert not world["result"].exists()


@given("pubrules' result is garbled")
def garbled(world):
    world["result"].write_text("[")


@given("GitHub doesn't answer")
def refuses(world):
    world["refuses"] = True


@when(parsers.re(r"the causes are asked for (?P<where>on the pull request #7|on main|of the nightly's own job)"), target_fixture="causes")
def asked(world, where):
    own = where.startswith("of")
    return nightly_causes.entries(ask_of(world), "o/r", "" if own else "abc", "main" if where == "on main" else "pr",
                                  "7" if "#7" in where else "", world["result"], own, NOON)


@then("they are:")
def they_are(causes, datatable):
    head, *rows = datatable
    assert [[x["cause"].removeprefix("nightly/") if k == "cause" else x[k] for k in head] for x in causes] == rows, causes
    for x in causes:  # what an issue takes
        assert nightly_causes.CAUSES[x["cause"]] == x["says"]
    json.dumps(causes)


@then("there are none")
def none(causes):
    assert causes == []


@then(parsers.parse('it warns "{words}"'))
def warns(capsys, words):
    assert words in capsys.readouterr().err
