"""Steps for the repos file and `pubfleet state`. What GitHub holds is integrations'
`Given the GitHub repository "o/r" is:`, recorded and replayed (pubtest's harness)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("repos.feature")

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "board"
WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


@given("the build recording, and a repos file with projects")
def recording_with_repos(repo):
    shutil.copy(FIXTURES / "recorded.json", repo / "recorded.json")
    (repo / "repos.json").write_text(json.dumps({"repositories": [
        {"repo": "example-org/pubthing", "protect": True, "govern": True, "project": "pub"},
        {"repo": "example-org/site-thing", "protect": False, "govern": False}]}))


@when(parsers.parse('I parse the workflow "{name}"'), target_fixture="workflow")
def parse_workflow(name):
    return {"data": yaml.safe_load((WORKFLOWS / name).read_text())}


def _row(repo, path, slug):
    board = json.loads((repo / path).read_text())
    return next(r for r in board["repos"] if r["repo"] == slug)


@then(parsers.parse('"{path}" lists "{slug}" in the project "{project}"'))
def in_project(repo, path, slug, project):
    assert _row(repo, path, slug)["project"] == project


@then(parsers.parse('"{path}" says "{slug}" has no protection to differ'))
def no_protection(repo, path, slug):
    row = _row(repo, path, slug)
    assert row["facts"]["protection"]["value"] == {"differences": [], "limit": False}
    assert "project" not in row


@then(parsers.parse('"{path}" says "{slug}" is governed'))
def governed(repo, path, slug):
    assert _row(repo, path, slug)["facts"]["nightly"]["value"]["governed"] is True


@then(parsers.parse('"{path}" names its calls under the connector "{name}"'))
def connector(repo, path, name):
    calls = json.loads((repo / path).read_text())["calls"]
    assert [c for c in calls if c["connector"] == name and c["method"] == "listed"]
    assert not [c for c in calls if c["connector"] == "lists"]


@then(parsers.parse('"{path}" shows "{slug}" in the project "{project}"'))
def shows_project(repo, path, slug, project):
    assert f"{slug} <span class=tag>{project}</span>" in (repo / path).read_text()


@then(parsers.parse('it passes the "{name}" input to pubfleet board as a file'))
def board_input(workflow, name):
    assert name in workflow["data"][True]["workflow_call"]["inputs"]
    run = next(s for s in workflow["data"]["jobs"]["board"]["steps"] if "pubfleet board" in s.get("run", ""))
    assert "--repos .pubrules-repos.json" in run["run"]
    assert run["env"]["REPOS"] == "${{ inputs.repos }}"


def _state(repo):
    """The state file the run wrote, its test-org names read as the scenario's (recording)."""
    from pubtest import names  # noqa: PLC0415
    return json.loads(names.to_scenario((repo / "state.json").read_text()))


@then(parsers.parse('the state file lists "{name}" as {roles}'))
def lists_as(repo, name, roles):
    state = _state(repo)
    want = {"board": True, "protect": "protect on" in roles, "govern": False}
    assert state["repos"][name] == want, state["repos"].get(name)


@then(parsers.parse('the state file lists only "{names}"'))
def lists_only(repo, names):
    """The names, in any order: recording sorts the test org's names, replaying the scenario's."""
    state = _state(repo)
    assert sorted(state["repos"]) == sorted(names.split(", ")), list(state["repos"])
