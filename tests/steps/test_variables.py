"""Steps for `pubfleet variables` and the state check of variables. What GitHub holds,
and what it holds after, are integrations' GitHub repository steps, recorded and
replayed (pubtest's harness)."""

from __future__ import annotations

import json

from pytest_bdd import given, parsers, scenarios

scenarios("variables.feature")


@given(parsers.re(r'the state gives "(?P<name>[^"]+)" the variables "(?P<text>.+)"$'))
def state_gives(repo, name, text):
    (repo / "state.json").write_text(json.dumps({"owner": "o", "repos": {
        name: {"board": True, "protect": False, "govern": False, "variables": json.loads(text)},
        "two": {"board": True, "protect": False, "govern": False}}}))


@given(parsers.re(r"its pubrules.json's variables block is \"(?P<text>.+)\"$"))
def variables_block(repo, text):
    path = repo / "pubrules.json"
    config = json.loads(path.read_text())
    path.write_text(json.dumps({**config, "variables": json.loads(text)}))
