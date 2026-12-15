"""Steps for `pubfleet floors`: reading and changing a floors file in the scratch
directory; the command runs through pubtest's program steps."""

from __future__ import annotations

import json

from pubrules.api import floors_problems
from pytest_bdd import given, parsers, scenarios, then

scenarios("floors.feature")


def floors(repo, path):
    return json.loads((repo / path).read_text())["floors"]


def floor(repo, path, package):
    return next(f for f in floors(repo, path) if f["package"].lower() == package.lower())


@given(parsers.parse('the floor of "{package}" in "{path}" is "{version}"'))
def set_floor(repo, package, path, version):
    block = json.loads((repo / path).read_text())
    next(f for f in block["floors"] if f["package"] == package)["min"] = version
    (repo / path).write_text(json.dumps(block))


@given(parsers.parse('"{path}" is kept as "{copy}"'))
def kept(repo, path, copy):
    (repo / copy).write_text((repo / path).read_text())


@given(parsers.parse('the floor of "{package}" in "{path}" is "{version}", fixed there'))
def set_floor_and_fix(repo, package, path, version):
    block = json.loads((repo / path).read_text())
    f = next(f for f in block["floors"] if f["package"] == package)
    f["min"] = version
    f["advisories"][0]["affected"][-1]["fixed"] = version
    (repo / path).write_text(json.dumps(block))


@then(parsers.parse('the floor of "{package}" in "{path}" is "{version}"'))
def floor_is(repo, package, path, version):
    assert floor(repo, path, package)["min"] == version


@then(parsers.parse('the floor of "{package}" in "{path}" was added "{date}" from "{version}"'))
def floor_added(repo, package, path, date, version):
    f = floor(repo, path, package)
    assert (f["added"], f["min"]) == (date, version), f


@then(parsers.parse('the floor of "{package}" in "{path}" names "{ids}"'))
def floor_names(repo, package, path, ids):
    assert [a["id"] for a in floor(repo, path, package)["advisories"]] == ids.split(", ")


@then(parsers.parse('the floor of "{package}" in "{path}" came from "{source}"'))
def floor_source(repo, package, path, source):
    assert [a.get("source") for a in floor(repo, path, package)["advisories"]] == [source]


@then(parsers.re(r'"(?P<path>[^"]+)" has (?P<count>\d+) floors?$'))
def floor_count(repo, path, count):
    assert len(floors(repo, path)) == int(count), floors(repo, path)


@then(parsers.parse('"{path}" is a sound floors file'))
def sound(repo, path):
    assert floors_problems(json.loads((repo / path).read_text())) == []
