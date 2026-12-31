"""Steps for `pubfleet waves --next`: repositories served as recorded GitHub responses (as
`pubfleet cycles`' steps serve them), `pubrel ready` reports in a directory, and the command."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest
from pubtest.steps.programs import run_command
from pubtest.steps.result import Current
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet.cycles import FILES

scenarios("waves.feature")

API = "https://api.github.com/repos"


def sha(repository: str) -> str:
    return hashlib.sha1(repository.encode()).hexdigest()


def plan(repository: str) -> str:
    return hashlib.sha256(repository.encode()).hexdigest()


@pytest.fixture
def listed():
    return {}


@pytest.fixture
def reports():
    return {}


@pytest.fixture
def needs():
    """What each package's manifest requires, by package: the facts of a repository with no record."""
    return {}


@pytest.fixture
def records():
    """What the record of a package says, for repositories that keep one: its cublets and changes."""
    return {}


def _cublet(uses: list[str]) -> dict:
    return {"tier": 0, "uses": uses, "inside": [], "programs": [], "unresolved": []}


@given(parsers.parse('the record of "{name}" says it uses "{other}"'))
def record_uses(records, name, other):
    one = records.setdefault(name, {"cublets": {}, "changes": {}})
    one["cublets"][name] = _cublet([f"{other}:{other}"])


@given(parsers.parse('the record of "{name}" says it starts the program "{program}"'))
def record_starts(records, name, program):
    one = records.setdefault(name, {"cublets": {}, "changes": {}})
    one["cublets"][name] = {**_cublet([]), "programs": [program]}


@given(parsers.parse('the record of "{name}" says its code is "{kind}"'))
def record_changed(records, name, kind):
    one = records.setdefault(name, {"cublets": {}, "changes": {}})
    one["cublets"].setdefault(name, _cublet([]))
    if kind != "unchanged":
        one["changes"][name] = {"class": kind, "moved": True, "within": kind}


@given("the reports are of a workflow before facts")
def before_facts(records):
    records["*"] = None


@given(parsers.parse('pubdep gave no facts for "{name}": "{why}"'))
def no_facts(records, name, why):
    records[name] = {"error": why}


@given(parsers.parse('the facts of "{name}" say "{line}"'))
def facts_unread(records, name, line):
    records.setdefault(name, {})["unread"] = [line]


def facts(name: str, required: list[str], record: dict | None = None) -> dict:
    """What `pubdep facts` prints of a repository that keeps no record: its package, what its
    manifest requires, and nothing known of its code, so each requirement it shares with a
    due repository makes it wait."""
    return {"format": 1, "ecosystem": "pypi", "programs": {}, "cublets": None, "changes": None, "unread": [],
            "packages": {name: {"version": "0.1.0", "module": name,
                                "requires": {one: {"range": ">=0.1", "exact": False} for one in required}}},
            **(record or {})}


@given(parsers.re(r'the repository "(?P<repo>[^"]+)" is the package "(?P<name>[^"]+)"'
                  r'(?:, which needs "(?P<needs_one>[^"]+)")?$'))
def package(listed, needs, repo, name, needs_one=None):
    needs[name] = [needs_one] if needs_one else []
    deps = f'dependencies = ["{needs_one}>=0.1"]\n' if needs_one else ""
    listed[repo] = {"pyproject.toml": f'[project]\nname = "{name}"\n{deps}',
                    "release.json": json.dumps({"name": name}) + "\n"}


@given(parsers.parse('the repository "{repo}" can\'t be read'))
def unreadable(listed, repo):
    listed[repo] = None


def _name(repository: str) -> str:
    return repository.split("/")[1]


def ready(repository: str, version: str) -> dict:
    return {"repository": repository, "sha": sha(repository), "package": _name(repository),
            "ready": {"ready": True, "failures": [], "plan_sha256": plan(repository),
                      "packages": [{"name": _name(repository), "from": "0.0.1", "to": version, "rows": []}]}}


@given(parsers.re(r'"(?P<repository>[^"]+)" is due to release (?P<version>\S+)$'))
def is_due(reports, repository, version):
    reports[repository] = ready(repository, version)


@given(parsers.parse('"{repository}" is not ready: "{reason}"'))
def not_ready(reports, repository, reason):
    report = ready(repository, "0.3.0")
    report["ready"] = {"ready": False, "failures": [{"reason": reason}], "packages": []}
    reports[repository] = report


@given(parsers.parse('"{repository}" has nothing to release'))
def nothing(reports, repository):
    report = ready(repository, "0.3.0")
    report["ready"]["packages"] = []
    reports[repository] = report


@given("33 more repositories, each due and needing nothing")
def many(listed, needs, reports):
    for n in range(33):
        repository = f"example-org/extra{n:02d}"
        package(listed, needs, repository, f"extra{n:02d}", None)
        reports[repository] = ready(repository, "1.0.0")


@given(parsers.parse('"{repository}" reports {report}'))
def odd_report(reports, repository, report):
    found = ready(repository, "0.2.0")
    if report == "no report":
        found["ready"] = None
    elif report == "no package":
        del found["package"]
    elif report == "no commit":
        found["sha"] = "main"
    elif report == "ready, of another commit":
        found["ready"]["commit"] = "0" * 40
    elif report == "no facts":
        found["facts"] = None
        found["facts_error"] = "no tag before this release"
    elif report == "ready, with no plan SHA-256":
        del found["ready"]["plan_sha256"]
    else:
        found["ready"] = {"ready": False, "packages": []}
    reports[repository] = found


@given("a report file that is not JSON")
def not_json(reports):
    reports["junk"] = "not json"


@pytest.fixture
def approved():
    return {"packages": []}


@given(parsers.re(r"the approved wave is (?P<text>\w+ [a-z-]+(?:, \w+ [a-z-]+)*)$"))
def approved_wave(approved, text):
    for name, outcome in (one.split(" ") for one in text.split(", ")):
        approved["packages"].append({"repository": f"example-org/{name}", "package": name,
                                     "sha": sha(f"example-org/{name}"), "outcome": outcome})


@given("the approved wave is those 33")
def approved_many(approved):
    approved_wave(approved, ", ".join(f"extra{n:02d} waiting" for n in range(33)))


@given(parsers.parse('"{repository}" was approved at another commit'))
def approved_elsewhere(approved, repository):
    next(p for p in approved["packages"] if p["repository"] == repository)["sha"] = "0" * 40


@given(parsers.parse('"{repository}" was approved as the package "{package}"'))
def approved_as(approved, repository, package):
    next(p for p in approved["packages"] if p["repository"] == repository)["package"] = package


@given(parsers.parse("the approved wave's file holds {text}"))
def approved_text(approved, text):
    approved["text"] = text


@given(parsers.parse('no report came for "{repository}"'))
def no_report(reports, repository):
    del reports[repository]


def _served(listed, repo):
    """The repos file, and the listed repositories as recorded GitHub responses."""
    responses = {}
    for name, files in listed.items():
        for path in FILES:
            url = f"{API}/{name}/contents/{path}"
            if files is None:
                responses[url] = {"status": 403, "json": {"message": "Not Found for this token"}}
            elif path in files:
                content = base64.b64encode(files[path].encode("utf-8")).decode("ascii")
                responses[url] = {"status": 200, "json": {"type": "file", "content": content}}
            else:
                responses[url] = {"status": 404, "json": {"message": "Not Found"}}
    (repo / "repos.json").write_text(json.dumps({"repositories": [
        {"repo": name, "protect": False, "govern": False} for name in listed]}), encoding="utf-8")
    (repo / "recorded.json").write_text(json.dumps({"recorded": "2026-12-22T00:00:00Z",
                                                    "responses": responses}), encoding="utf-8")


def _run(listed, reports, repo, pubtest_ctx, out, more="", needs=None, records=None):
    _served(listed, repo)
    (repo / "ready").mkdir()
    for name, report in reports.items():
        package_name = report.get("package") or _name(name) if isinstance(report, dict) else ""
        record = (records or {}).get(package_name)
        if not isinstance(report, dict) or "facts" in report or "*" in (records or {}):
            pass
        elif record and "error" in record:
            report = {**report, "facts": None, "facts_error": record["error"]}
        else:
            report = {**report, "facts": facts(package_name, (needs or {}).get(package_name, []), record)}
        text = report if isinstance(report, str) else json.dumps(report)
        (repo / "ready" / f"{name.replace('/', '__')}.json").write_text(text, encoding="utf-8")
    command = "pubfleet waves --next --repos repos.json --ready ready --replay recorded.json" + more
    run_command(pubtest_ctx, command + (" --out wave.json" if out else ""), None)
    return Current(pubtest_ctx)


@when("I find the next wave", target_fixture="result")
def find(listed, needs, records, reports, repo, pubtest_ctx):
    return _run(listed, reports, repo, pubtest_ctx, True, needs=needs, records=records)


@when(parsers.parse('I find the next wave of "{package}" only'), target_fixture="result")
def find_only(listed, needs, records, reports, repo, pubtest_ctx, package):
    return _run(listed, reports, repo, pubtest_ctx, True, f" --only {package}", needs=needs, records=records)


@when("I find the next tier", target_fixture="result")
def find_tier(listed, needs, records, reports, repo, pubtest_ctx, approved):
    (repo / "approved.json").write_text(approved.pop("text", None) or json.dumps(approved), encoding="utf-8")
    return _run(listed, reports, repo, pubtest_ctx, True, " --wave approved.json", needs=needs, records=records)


@when("I find the next wave, printed", target_fixture="result")
def find_printed(listed, needs, records, reports, repo, pubtest_ctx):
    return _run(listed, reports, repo, pubtest_ctx, False, needs=needs, records=records)


@when(parsers.parse('I ask what a wave of "{package}" looks at'), target_fixture="result")
def ask_scope(listed, repo, pubtest_ctx, package):
    return with_options(listed, repo, pubtest_ctx, f"--scope {package}")


@when(parsers.parse('I run pubfleet waves with "{options}"'), target_fixture="result")
def with_options(listed, repo, pubtest_ctx, options):
    _served(listed, repo)
    run_command(pubtest_ctx, f"pubfleet waves {options} --repos repos.json --replay recorded.json", None)
    return Current(pubtest_ctx)


@then(parsers.parse('it looks at "{repositories}"'))
def looks_at(result, repositories):
    assert json.loads(result.stdout) == repositories.split(", ")


@then(parsers.parse('it is a usage error: "{why}"'))
def usage_error(result, why):
    assert result.code == 2
    assert result.stderr.splitlines()[-1] == f"pubfleet: error: {why}"


@then("nothing is printed")
def prints_nothing(result):
    assert result.stdout == ""


def _rows(text: str) -> list[tuple[str, str]]:
    return [(r["package"], r["version"]) for r in json.loads(text)["packages"]]


def _wanted(text: str) -> list[tuple[str, str]]:
    pairs = [p.strip().split(" ") for p in text.replace(" and ", ", ").split(", ")]
    return sorted((name, version) for name, version in pairs)


@then(parsers.re(r"the wave is (?P<text>\w+ \d\S* and \w+ \d\S*)$"))
def wave_pair(repo, text):
    assert sorted(_rows((repo / "wave.json").read_text())) == _wanted(text)


@then(parsers.parse("the wave is base 0.2.0 and apart 0.9.0, each at its commit with its plan SHA-256"))
def wave_two(repo):
    rows = json.loads((repo / "wave.json").read_text())["packages"]
    assert rows == [{"repository": f"example-org/{n}", "package": n, "version": v, "sha": sha(f"example-org/{n}"),
                     "plan_sha256": plan(f"example-org/{n}")} for n, v in (("apart", "0.9.0"), ("base", "0.2.0"))]


@then(parsers.re(r"the wave is (?P<text>\w+ \d\S*)$"))
def wave_is(repo, text):
    assert sorted(_rows((repo / "wave.json").read_text())) == _wanted(text)


@then(parsers.re(r'the tier is "(?P<names>[^"]*)"$'))
def tier_is(repo, names):
    assert ", ".join(name for name, _ in _rows((repo / "wave.json").read_text())) == names


def _whys(repo, which: str) -> str:
    return "; ".join(" ".join(filter(None, (one["package"], one.get("outcome")))) + f": {one['why']}" for one in json.loads((repo / "wave.json").read_text())[which])


@then(parsers.re(r'out of the wave is "(?P<whys>[^"]*)"$'))
def out_is(repo, whys):
    assert _whys(repo, "out") == whys


@then(parsers.re(r'held back is "(?P<whys>[^"]*)"$'))
def held_is(repo, whys):
    assert _whys(repo, "held") == whys


@then(parsers.re(r'of what is held, only (?P<package>\w+) names what it needs: "(?P<needs>[^"]*)"$'))
def needs_named(repo, package, needs):
    held = json.loads((repo / "wave.json").read_text())["held"]
    assert {one["package"]: one["needs"] for one in held if "needs" in one} == {package: needs.split(", ")}


@then("the wave is empty")
def wave_empty(repo):
    assert _rows((repo / "wave.json").read_text()) == []


@then(parsers.parse("the wave holds {count:d} packages"))
def wave_holds(repo, count):
    assert len(_rows((repo / "wave.json").read_text())) == count


@then(parsers.parse("the printed wave is {text}"))
def printed(result, text):
    assert sorted(_rows(result.stdout)) == _wanted(text)


@when("the engine forecasts the next wave of base, middle and top", target_fixture="forecast")
def engine_forecast(capsys):
    from pubfleet import waves
    from pubfleet.cycles import Edge, Graph
    g = Graph(repos={}, undeclared=[], edges={
        "example-org/middle": [Edge("example-org/middle", "example-org/base", "pyproject.toml:1")],
        "example-org/top": [Edge("example-org/top", "example-org/middle", "pyproject.toml:1")]})
    rows = {r: {"repository": r} for r in ("example-org/base", "example-org/middle", "example-org/top")}
    found = waves.next_wave(g, rows)
    return found, capsys.readouterr().err


@then("the forecast is base, and middle and top wait")
def forecast_is(forecast):
    (wave, waiting), said = forecast
    assert wave == [{"repository": "example-org/base"}]
    assert sorted(waiting) == ["example-org/middle", "example-org/top"] and said == ""
