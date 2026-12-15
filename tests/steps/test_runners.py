"""Steps for `pubfleet runners`. GitHub's answers about the organization's CI_RUNS_ON and its
billing are cassettes written by hand (pubfleet-data, "source": "written"), each answer
citing GitHub's docs: the test org can't be recorded for them yet."""

from __future__ import annotations

import json

from pytest_bdd import given, parsers, scenarios

scenarios("runners.feature")


@given(parsers.re(r"the state's ci block is '(?P<text>.+)'$"))
def ci_block(repo, text):
    (repo / "state.json").write_text(json.dumps({"owner": "o", "repos": {
        "one": {"board": True, "protect": False, "govern": False}}, "ci": json.loads(text)}))
