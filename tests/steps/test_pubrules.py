"""Steps for pubfleet's use of pubrules: the names it imports from pubrules.api,
which its README lists and the installed pubrules.api must export."""

from __future__ import annotations

import ast
import importlib
import json
import re
from pathlib import Path

from pytest_bdd import given, parsers, scenarios, then, when

scenarios("pubrules.feature")

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src" / "pubfleet"


@when("I read every import of pubrules in src/pubfleet", target_fixture="imported")
def imports():
    found = set()
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module \
                    and node.module.split(".")[0] == "pubrules":
                found |= {f"{node.module}.{a.name}" for a in node.names}
            elif isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] == "pubrules" for a in node.names), \
                    f"{path}: import pubrules names nothing; take the names with from"
    assert found
    return found


def listed():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    section = text.split("## What pubfleet takes from pubrules", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"`(pubrules(?:\.[A-Za-z_]+)+)`", section))


@then(parsers.parse('each is one the README lists under "{heading}"'))
def all_listed(imported, heading):
    missing = imported - listed()
    assert not missing, f"imported from pubrules but not listed under {heading}: {sorted(missing)}"


@then("the README lists none that pubfleet does not import")
def none_extra(imported):
    extra = listed() - imported
    assert not extra, f"listed but not imported: {sorted(extra)}"


@then("each is from pubrules.api")
def from_api(imported):
    elsewhere = sorted(name for name in imported if name.rpartition(".")[0] != "pubrules.api")
    assert not elsewhere, f"imported from pubrules but not from pubrules.api: {elsewhere}"


@then("the installed pubrules.api exports each of them")
def installed(imported):
    exported = set(importlib.import_module("pubrules.api").__all__)
    missing = sorted(name for name in imported if name.rpartition(".")[2] not in exported)
    assert not missing, f"pubrules.api does not export {missing}"


@then("src/pubfleet/pubrules-api.txt records each of them and no other")
def recorded_names(imported):
    from pubfleet.pubrules_api import recorded  # noqa: PLC0415
    names = {name.rpartition(".")[2] for name in imported}
    assert set(recorded()) == names, (
        f"imported but not recorded: {sorted(names - set(recorded()))}; "
        f"recorded but not imported: {sorted(set(recorded()) - names)}")


@then("each recorded shape is the installed pubrules.api's")
def recorded_shapes():
    from pubfleet.pubrules_api import differences  # noqa: PLC0415
    found = differences()
    assert not found, ("src/pubfleet/pubrules-api.txt is not the installed pubrules.api, which "
                       "pubfleet is tested on; write the installed shapes there:\n" + "\n".join(found))


@when(parsers.parse('the installed pubrules.api is compared with a record where "{changed}" takes '
                    'other arguments and "{gone}" is a name'), target_fixture="found")
def compared(changed, gone):
    from pubfleet.pubrules_api import differences, recorded  # noqa: PLC0415
    fixture = recorded()
    fixture[changed] = "function(path) -> 'Path'"
    fixture[gone] = "constant 1"
    return differences(fixture)


@then(parsers.parse('the differences are "{first}" and "{second}"'))
def differences_are(found, first, second):
    assert found == [first, second]


@given("a state file whose repositories hold every role pubfleet knows, on and off", target_fixture="state")
def every_role():
    """Made from pubfleet's own lists of roles, so a role added to them is in it with no change here."""
    from pubfleet.state import OPTIONAL, ROLES, shape  # noqa: PLC0415

    roles = (*ROLES, *OPTIONAL)
    repos = {"all-on": {**dict.fromkeys(roles, True), "project": "tools"},
             "all-off": dict.fromkeys(roles, False)}
    repos |= {f"only-{role}": {**dict.fromkeys(ROLES, False), role: True} for role in roles}
    state = {"owner": "o", "repos": repos}
    assert not shape(state)
    return state


@when("pubfleet makes the repos file for each role", target_fixture="made")
def repos_files(state):
    from pubfleet.state import OPTIONAL, ROLES, repos_file  # noqa: PLC0415

    return {role: repos_file(state, role) for role in (*ROLES, *OPTIONAL)}


@then("the installed pubrules.api reads each of them, every entry as written")
def pubrules_reads(made):
    """A signature says nothing of the settings an entry may hold: pubrules refuses one it doesn't know."""
    from pubrules.api import repo_entries  # noqa: PLC0415

    for role, made_file in made.items():
        assert made_file["repositories"], role
        assert repo_entries(json.dumps(made_file), f"the repos file for {role}") == made_file["repositories"]
