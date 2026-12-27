"""Steps for `pubfleet third-party`: lock files in two directories of the scratch
directory, read by the command; and archives built here, handed to the reader by
integrations' FakeRegistries and read by the same process of its own as in CI."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import runpy
import sys
import tarfile
import time
from types import SimpleNamespace

import pytest
from integrations.clients.registries import FakeRegistries, File, Release
from pubrules import age
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet import third_party

scenarios("third_party.feature")


# The locks


def _moved(repo):
    return json.loads((repo / "moved.json").read_text())


def _rows(table):
    return [dict(zip(table[0], row, strict=True)) for row in table[1:]]


@then("the new versions are:")
def new_versions(repo, datatable):
    def told(have):
        return " ".join([have["version"], *have["hashes"]]) if have else "none"
    assert [{**one, "hashes": " ".join(one["hashes"]), "have": told(one["have"])} for one in _moved(repo)["moved"]] == _rows(datatable)


@then("there are no new versions")
def none_new(repo):
    assert _moved(repo)["moved"] == []


@then("the notes are:")
def notes(repo, datatable):
    assert _moved(repo)["notes"] == [row["note"] for row in _rows(datatable)]


@then("the packages left out are those pubrules lets in without a wait")
def own_packages():
    assert third_party.OWN["pypi"] == frozenset(age.OWN["pypi"])


# The archives


@pytest.fixture
def npm():
    return SimpleNamespace(registries=FakeRegistries(), hashes={})


def _url(name, version):
    return f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"


def _put(npm, name, version, data, record):
    digest = f"sha512-{base64.b64encode(hashlib.sha512(data).digest()).decode()}"
    url = _url(name, version)
    npm.registries.releases.append(Release("npm", name, version, (File(url.rsplit("/", 1)[1], url, frozenset({digest})),), record))
    npm.registries.archives[url] = data
    npm.hashes[name, version] = [digest]


@given(parsers.parse('npm has "{name}" {version} with:'))
def npm_has(npm, name, version, datatable):
    packed, record = io.BytesIO(), {}
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for row in _rows(datatable):
            info = tarfile.TarInfo(f"package/{row['file']}")
            info.size = len(row["text"].encode())
            tar.addfile(info, io.BytesIO(row["text"].encode()))
            if row["file"] == "package.json":
                record = json.loads(row["text"])
    _put(npm, name, version, packed.getvalue(), record)


@given(parsers.parse('npm\'s record of "{name}" {version} also has {more}'))
def record_has(npm, name, version, more):
    npm.registries.release("npm", name, version).record.update(json.loads(more))


@given(parsers.parse('npm no longer has "{name}" {version}'))
def npm_lost(npm, name, version):
    npm.registries.releases.remove(npm.registries.release("npm", name, version))


@given(parsers.parse('the lock has another hash of "{name}"'))
def other_hash(npm, name):
    npm.hashes[name, "1.0.1"] = ["sha512-other="]


@given(parsers.parse('the lock has no hash of "{name}"'))
def no_hash(npm, name):
    npm.hashes[name, "1.0.1"] = []


@given(parsers.parse('npm\'s archive of "{name}" {version} is not an archive'))
def no_archive(npm, name, version):
    npm_lost(npm, name, version)
    _put(npm, name, version, b"hello", {})


@given(parsers.parse('reading "{name}" fails'))
def reading_fails(npm, name):
    release = npm.registries.release

    def fails(ecosystem, asked, version):
        if asked == name:
            raise RuntimeError(name)
        return release(ecosystem, asked, version)
    npm.registries.release = fails


@given(parsers.parse("npm takes {seconds:d} seconds to answer"))
def npm_slow(npm, seconds):
    npm.registries.release = lambda *asked: time.sleep(seconds)


@when(parsers.re(r"the report is read for (?P<asked>.*?)(?: in (?P<minutes>[\d.]+) minutes)?$"), target_fixture="ran")
def report_read(npm, repo, capsys, asked, minutes):
    moved = []
    for one in asked.split(" and "):
        name, version, *over = one.replace(" over ", " ").split(" ")
        name = json.loads(name)
        moved.append({"ecosystem": "npm", "name": name, "version": version, "hashes": npm.hashes[name, version],
                      "have": {"version": over[0], "hashes": npm.hashes[name, over[0]]} if over else None})
    (repo / "moved.json").write_text(json.dumps({"format": 1, "moved": moved, "notes": []}))
    began = time.monotonic()
    code = third_party.write_report(repo / "moved.json", repo / "out", float(minutes or 1), npm.registries)
    assert code == 0 and time.monotonic() - began < 30
    report = json.loads((repo / "out" / "report.json").read_text())
    assert [one["name"] for one in report["versions"]] == [one["name"] for one in moved]
    return SimpleNamespace(log=capsys.readouterr().out, summary=(repo / "out" / "summary.md").read_text())


@then(parsers.parse('it says "{said}"'))
def says(ran, said):
    assert ran.log.splitlines()[0] == said, ran.summary
    counted = said.replace(" third-party versions", "")
    assert f"\n{counted}. This report blocks nothing" in ran.summary, ran.summary


@then("it warns once, with counts only")
def warns(ran):
    first, *rest = ran.log.splitlines()
    assert len(rest) == 1 and rest[0].startswith("::warning title=Third-party updates::1 of 2 new versions ")
    assert "left" not in ran.log


@then(parsers.parse('the summary has "{text}" under "{part}"'))
def under(ran, text, part):
    after = ran.summary.split(part, 1)[1]
    assert text in after.split("</pre>", 1)[0].replace("&#x27;", "'"), ran.summary


@then("the summary and the log have neither \"<img\" nor a line starting with \"::error\"")
def escaped(ran):
    said = ran.summary + "\n" + ran.log
    assert "<img" not in said and not [line for line in said.splitlines() if line.strip().startswith("::error")], said


@given(parsers.parse("a package.json with {own}"), target_fixture="own")
def own_package(own):
    return json.loads(own)


@when(parsers.parse("it is held to the record {record}"), target_fixture="differences")
def held(npm, repo, monkeypatch, capsys, own, record):
    """By third_party_one.py's own main, in this process."""
    rows = [["file", "text"], ["package.json", json.dumps({"name": "left", "version": "1.0.0", **own})]]
    npm_has(npm, "left", "1.0.0", rows)
    (repo / "left.tgz").write_bytes(npm.registries.archives[_url("left", "1.0.0")])
    # An empty record is none: the registry's always has the name.
    given_ = {"new": str(repo / "left.tgz"), "record": {"name": "left", **json.loads(record)}}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given_)))
    monkeypatch.chdir(repo)
    assert runpy.run_path(str(third_party.READER))["main"]() == 0
    return json.loads(capsys.readouterr().out)["record"]


@then(parsers.parse('the difference is "{says}"'))
def difference(differences, says):
    assert differences == ([] if says == "none" else [says])


@given(parsers.parse("a report of {many:d} versions with {lines:d} long lines each"), target_fixture="report")
def long_report(many, lines):
    one = {"ecosystem": "npm", "version": "1.0.0", "text": "\n".join(["<" * 1000] * lines), "record": []}
    parts = [{"report": {"loud": True}}, {"report": {"loud": False}}, {"not_read": "<" * 1000}]
    return {"notes": ["<" * 1000] * many, "versions": [
        {**one, "name": f"left-{at}", **parts[at % 3]} for at in range(many)]}


@when("its summary is written", target_fixture="long")
def summary_written(report):
    return third_party.summary(report)


@then(parsers.parse("its summary is under {most:d} bytes"))
def summary_short(long, most):
    assert len(long.encode()) < most


@then(parsers.parse('its summary ends with a part that says "{text}"'))
def summary_ends(long, text):
    assert text in long.rsplit("</pre>", 1)[1]


@given(parsers.parse('a release with the files "{files}", all in the lock'), target_fixture="files")
def release_files(files):
    return tuple(File(name, f"https://files.pythonhosted.org/{name}", frozenset({f"sha256:{name}"})) for name in files.split(" "))


@when("one is picked to read", target_fixture="picked")
def picked(files):
    try:
        return third_party.pick("pypi", files, {one for file in files for one in file.hashes}).name
    except third_party.NotRead:
        return "none"


@then(parsers.parse('the file read is "{name}"'))
def file_read(picked, name):
    assert picked == name
