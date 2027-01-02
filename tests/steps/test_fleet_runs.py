"""Steps for `pubfleet fleet-runs`: changing a fleet-runs file and the workflows beside
it in the scratch directory, and asking pubfleet.fleet_runs when a run falls due; the
command runs through pubtest's program steps."""

from __future__ import annotations

import datetime
import json

from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet.fleet_runs import due, dump, slots

scenarios("fleet_runs.feature")


def _change(repo, path, change):
    block = json.loads((repo / path).read_text())
    change(block["runs"])
    (repo / path).write_text(json.dumps(block))


@given(parsers.parse('the run "{name}" in "{path}" has {key} set to {value}'))
def set_key(repo, name, path, key, value):
    _change(repo, path, lambda runs: runs[name].__setitem__(key, json.loads(value)))


@given(parsers.re(r'the run "(?P<name>[^"]+)" in "(?P<path>[^"]+)" is (?P<run>\{.*\})'))
def add_run(repo, name, path, run):
    _change(repo, path, lambda runs: runs.__setitem__(name, json.loads(run)))


@given(parsers.parse('the run "{name}" in "{path}" has no {key}'))
def drop_key(repo, name, path, key):
    _change(repo, path, lambda runs: runs[name].pop(key))


@given(parsers.parse('the run "{name}" in "{path}" is renamed "{new}"'))
def rename(repo, name, path, new):
    _change(repo, path, lambda runs: runs.__setitem__(new, runs.pop(name)))


def _workflow(repo, where, workflow, text):
    path = repo / where / workflow
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@given(parsers.parse('the workflow "{workflow}" in "{where}" declares the inputs "{names}"'))
def declares(repo, workflow, where, names):
    inputs = "".join(f"      {n}:\n        type: string\n" for n in names.split(", "))
    _workflow(repo, where, workflow, f"name: x\non:\n  schedule: [{{cron: '41 2 * * *'}}]\n"
                                     f"  workflow_dispatch:\n    inputs:\n{inputs}jobs: {{}}\n")


@given(parsers.re(r'the workflow "(?P<workflow>[^"]+)" in "(?P<where>[^"]+)" requires the input "(?P<name>[^"]+)"'
                  r'(?:, with the default "(?P<default>[^"]*)")?$'))
def requires(repo, workflow, where, name, default):
    _workflow(repo, where, workflow, "name: x\non:\n  workflow_dispatch:\n    inputs:\n      passes: { type: string }\n"
                                     f"      {name}:\n        type: string\n        required: true\n"
                                     + (f'        default: "{default}"\n' if default is not None else "") + "jobs: {}\n")


@given(parsers.parse('the workflow "{workflow}" in "{where}" runs only on a schedule'))
def scheduled_only(repo, workflow, where):
    _workflow(repo, where, workflow, "name: x\non:\n  schedule: [{cron: '41 2 * * *'}]\njobs: {}\n")


@given(parsers.parse('a directory "{where}"'))
def directory(repo, where):
    (repo / where).mkdir()


def _at(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def _said(times):
    return " ".join(t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in times) or "none"


def _run(repo, name):
    return json.loads((repo / "fleet-runs.json").read_text())["runs"][name]


@when(parsers.parse('I ask when "{name}" is due at "{now}"'), target_fixture="answer")
def ask_due(repo, name, now):
    found = due(_run(repo, name), _at(now))
    return _said([found] if found else [])


@when(parsers.parse('I list the times "{name}" falls due from "{start}" to "{end}"'), target_fixture="answer")
def list_slots(repo, name, start, end):
    return _said(slots(_run(repo, name), _at(start), _at(end)))


@then(parsers.parse('the answer is "{expected}"'))
def answer_is(answer, expected):
    assert answer == expected


@then(parsers.parse('the run "{name}" in "{path}" starts at "{times}"'))
def starts_at(repo, name, path, times):
    assert json.loads((repo / path).read_text())["runs"][name]["at"] == times.split(", ")


@then(parsers.parse('the run "{name}" in "{path}" has no {key}'))
def has_no(repo, name, path, key):
    assert key not in json.loads((repo / path).read_text())["runs"][name]


@then(parsers.parse('"{path}" is in its canonical form'))
def canonical(repo, path):
    text = (repo / path).read_text()
    assert text == dump(json.loads(text))


@then(parsers.parse('"{command}" still succeeds'))
def still(pubtest_ctx, command):
    from pubtest.steps.programs import run_command  # noqa: PLC0415
    done = run_command(pubtest_ctx, command, None)
    assert done.code == 0, done
