"""Steps for `pubfleet board`: the rules on plain fact files
(tests/fixtures/board/package.json and service.json), each connector
against the recorded responses of a made-up build
(tests/fixtures/board/recorded.json), and the command replaying it."""

from __future__ import annotations

import ast
import copy
import json
import re
from datetime import datetime
from types import SimpleNamespace
from pathlib import Path

import pytest
from pubrules.api import ruleset, tag_ruleset
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet.board import build
from pubfleet.board import rules as grading
from pubfleet.board.collect import Gatherer
from pubfleet.board.connectors.actions import Actions
from pubfleet.board.connectors.base import Fact, Ledger, Recording, Replay
from pubfleet.board.connectors.github import GitHub
from pubfleet.board.connectors.live import Live
from pubfleet.board.connectors.repos import Repos
from pubfleet.board.connectors.scorecard import Scorecard
from pubfleet.board.connectors.sonarcloud import SonarCloud
from pubfleet.state import PROFILES

scenarios("board.feature")

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "board"
BOARD = ROOT / "src" / "pubfleet" / "board"


# The rules, on fact files.

@pytest.fixture
def case():
    return {"rules": grading.load()}


def _load(case, name):
    data = json.loads((FIXTURES / name).read_text())
    case["facts"] = data["facts"]
    case["now"] = datetime.fromisoformat(data["now"].replace("Z", "+00:00"))


def _set(case, name, value, note=None):
    case["facts"][name] = {"value": value, **({"note": note} if note else {})}


@given("the facts of a package with nothing wrong")
def package(case):
    _load(case, "package.json")


@given("the facts of a service with nothing wrong")
def service(case):
    _load(case, "service.json")


@given(parsers.parse('Sonar rates reliability "{r}", maintainability "{m}" and security "{s}"'))
def sonar_rates(case, r, m, s):
    _set(case, "sonar", {"reliability": r, "maintainability": m, "security": s, "gate": "OK"})


@given(parsers.parse('its profile is "{name}"'))
def profiled(case, name):
    _set(case, "profile", name)


@given("pubrules.json doesn't say it is a service")
def not_declared_service(case):
    _set(case, "kind", "package")


@given("it has a release.json and no pubrel pin")
def release_without_pin(case):
    _set(case, "integration", {"pubrules": True, "pubrel": False, "release_json": True})


@given("SonarQube Cloud has no analysis of it")
def no_sonar(case):
    _set(case, "sonar", None)


@given(parsers.parse('main\'s last CI run has the failed jobs "{jobs}"'))
def failed_jobs(case, jobs):
    run = case["facts"]["ci"]["value"]
    names = [j.strip() for j in jobs.split(",")]
    known = {j["name"] for j in run["jobs"]}
    run["jobs"] = [{**j, "conclusion": "failure" if j["name"] in names else j["conclusion"]}
                   for j in run["jobs"]] + [{"name": n, "conclusion": "failure"}
                                            for n in names if n not in known]
    run["conclusion"] = "failure"


@given(parsers.parse("it has {count:d} open Dependabot alerts"))
def dependabot(case, count):
    _set(case, "dependabot_alerts", count)


@given(parsers.parse('its Dependabot alerts could not be read, "{note}"'))
def dependabot_unread(case, note):
    _set(case, "dependabot_alerts", None, note)


@given(parsers.parse("OpenSSF Scorecard scores it {score:g}"))
def scorecard(case, score):
    _set(case, "scorecard", {"score": score, "failing": ["Branch-Protection"]})


@given(parsers.parse('it pins pubrules "{pinned}" where the latest is "{latest}"'))
def behind(case, pinned, latest):
    case["facts"]["pins"]["value"]["pubrules"] = [pinned]
    case["facts"]["latest"]["value"]["pubrules"] = latest


@given(parsers.parse('its secret scanning is "{scanning}" and its push protection "{push}"'))
def secret_settings(case, scanning, push):
    _set(case, "secret_protection", {"secret_scanning": scanning, "secret_scanning_push_protection": push})


@given("it is a private repository")
def private_repository(case):
    _set(case, "visibility", "private")


@given("its secret scanning settings can't be read")
def secret_unreadable(case):
    _set(case, "secret_protection", None)


@given("it is not governed and has no nightly workflow")
def ungoverned(case):
    _set(case, "nightly", {"governed": False, "last": None})


@given(parsers.parse("it has {count:d} open issues"))
def open_issues(case, count):
    _set(case, "issues", count)


@given("it has no release.json, so is not integrated with pubrel")
def no_pubrel(case):
    case["facts"]["integration"]["value"]["pubrel"] = False


@given(parsers.parse('its last release was "{tag}" on "{at}"'))
def last_release(case, tag, at):
    _set(case, "released", {"tag": tag, "at": at})


@given("its live block declares no health URL")
def no_health(case):
    case["facts"]["live"]["value"].pop("health")
    case["facts"].pop("health")


@given(parsers.parse('its live test last passed at "{at}"'))
def live_test_at(case, at):
    _set(case, "live_test", {"conclusion": "success", "at": at})


@given(parsers.parse("its health URL answered {status:d}"))
def health_status(case, status):
    _set(case, "health", {"answers": False, "status": status})


@given("it is private and GitHub's plan gives it no rulesets")
def plan_limit(case):
    _set(case, "visibility", "private")
    case["facts"].pop("scorecard")
    _set(case, "protection", {"differences": [
        "Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403)"],
        "limit": True})


@given(parsers.parse('its protection differs: "{difference}"'))
def drift(case, difference):
    _set(case, "protection", {"differences": [difference], "limit": False})


@given(parsers.parse('rules without the "{notch}" notch'))
def without(case, notch):
    case["rules"]["delivery"] = [d for d in case["rules"]["delivery"] if d["notch"] != notch]


@given(parsers.parse('rules with a delivery notch "{notch}"'))
def odd_rules(case, tmp_path, notch):
    rules = copy.deepcopy(case["rules"])
    rules["delivery"].append({"notch": notch, "applies": "all"})
    case["path"] = tmp_path / "rules.json"
    case["path"].write_text(json.dumps(rules))


@when("the rules are loaded")
def load_rules(ctx, case):
    ctx.attempt(lambda: grading.load(case["path"]))


@when("I grade them", target_fixture="graded")
def grade(case):
    return grading.grade(case["facts"], case["rules"], case["now"])


def _grade(graded, name):
    return graded["grades"][name.lower()]


@then(parsers.parse('Quality is "{q}", Security is "{s}", Delivery is "{d}" and overall "{o}"'))
def letters(graded, q, s, d, o):
    got = tuple(_grade(graded, c)["letter"] for c in ("quality", "security", "delivery"))
    assert got == (q, s, d), graded
    assert graded["overall"] == o


@then(parsers.re(r'(?P<name>Quality|Security|Delivery) is "(?P<letter>[A-E])"$'))
def one_letter(graded, name, letter):
    assert _grade(graded, name)["letter"] == letter, _grade(graded, name)


@then(parsers.parse('the overall grade is "{letter}"'))
def overall(graded, letter):
    assert graded["overall"] == letter


@then("no grade lists a notch")
def no_notches(graded):
    for name in grading.CATEGORIES:
        assert _grade(graded, name)["steps"] == [], _grade(graded, name)


@then(parsers.parse('{name} starts at "{letter}" from "{text}"'))
def starts(graded, name, letter, text):
    start = _grade(graded, name)["start"]
    assert (start["letter"], start["text"]) == (letter, text)


def _texts(graded, name, delta):
    return [s["text"] for s in _grade(graded, name)["steps"] if s["delta"] == delta]


@then(parsers.parse('{name} lists the notch "{text}"'))
def lists_notch(graded, name, text):
    assert any(t.startswith(text) for t in _texts(graded, name, -1)), _texts(graded, name, -1)


@then(parsers.parse('{name}\'s notches are "{text}"'))
def only_notches(graded, name, text):
    assert _texts(graded, name, -1) == [text]


@then(parsers.parse('{name} lists the note "{text}"'))
def lists_note(graded, name, text):
    assert text in _texts(graded, name, 0), _texts(graded, name, 0)


@then(parsers.parse("{name} lists, in order, {texts}"))
def lists_in_order(graded, name, texts):
    assert _texts(graded, name, -1) == re.findall(r'"([^"]*)"', texts)


@then(parsers.parse("{name} takes {count:d} notches"))
def takes(graded, name, count):
    grade = _grade(graded, name)
    assert grade["notches"] == count == len(_texts(graded, name, -1)), grade["steps"]


@given(parsers.parse("graded rows {rows}"), target_fixture="rows")
def rows(rows):
    found = re.findall(r'"([^"]+)" "([A-E])" with (\d+) notch', rows)
    return [{"repo": r, "overall": g, "notches": int(n)} for r, g, n in found]


@when("I order them", target_fixture="ordered")
def order(rows):
    return grading.order(rows)


@then(parsers.parse('the order is "{names}"'))
def the_order(ordered, names):
    assert [r["repo"] for r in ordered] == [n.strip() for n in names.split(",")]


# The connectors, against recorded responses.

@given("recorded responses from the build recording", target_fixture="sources")
def recording():
    ledger = Ledger(clock=lambda: datetime.fromisoformat("2026-10-27T12:00:00+00:00"))
    return {"ledger": ledger, "transport": Replay(FIXTURES / "recorded.json")}


def _connector(sources, cls):
    return cls(sources["ledger"], sources["transport"])


@when(parsers.parse('the repos connector reads "{name}"'), target_fixture="read")
def read_repos_file(sources, name):
    return {"listed": _connector(sources, Repos).listed(FIXTURES / name)}


@then(parsers.parse('it lists "{names}"'))
def it_lists(read, names):
    assert [e["repo"] for e in read["listed"].value] == [n.strip() for n in names.split(",")]


@then(parsers.parse('"{repo}" is governed'))
def is_governed(read, repo):
    assert repo in [e["repo"] for e in read["listed"].value if e["govern"]]


@then("every call is recorded with its connector, method, endpoint and time")
def every_call(sources, read):
    calls = sources["ledger"].calls
    assert calls
    ids = {c["id"] for c in calls}
    for call in calls:
        assert {"connector", "method", "endpoint", "at"} <= call.keys(), call
        assert call["at"] == "2026-10-27T12:00:00Z"
    for fact in read.values():
        assert fact.sources and set(fact.sources) <= ids, fact


@when(parsers.parse('the github connector reads "{repo}"'), target_fixture="read")
def read_github(sources, repo):
    gh = _connector(sources, GitHub)
    return {"repository": gh.repository(repo), "pubrules_json": gh.pubrules_json(repo),
            "issues": gh.open_issues(repo), "dependabot": gh.dependabot_alerts(repo),
            "release": gh.latest_release(repo)}


@then(parsers.parse('its visibility is "{visibility}"'))
def visibility(read, visibility):
    assert read["repository"].value["visibility"] == visibility


@then(parsers.parse('its pubrules.json has the kind "{kind}"'))
def kind(read, kind):
    assert json.loads(read["pubrules_json"].value)["kind"] == kind


@then(parsers.parse("it has {count:d} open issue, the pull request it lists not counted"))
def issue_count(read, count):
    assert read["issues"].value == count


@then(parsers.parse('its Dependabot alerts could not be read: "{note}"'))
def unread(read, note):
    assert read["dependabot"].value is None and read["dependabot"].note == note


@then(parsers.parse('its latest release is "{tag}"'))
def latest(read, tag):
    assert read["release"].value["tag"] == tag


@when(parsers.parse('the actions connector reads main\'s runs of "{repo}"'), target_fixture="read")
def read_actions(sources, repo):
    actions = _connector(sources, Actions)
    runs = actions.main_runs(repo)
    return {"runs": runs, "jobs": actions.jobs(repo, runs.value[0]["id"])}


@then(parsers.parse('the newest run is "{workflow}", "{conclusion}"'))
def newest(read, workflow, conclusion):
    run = read["runs"].value[0]
    assert (run["workflow"], run["conclusion"]) == (workflow, conclusion)


@then(parsers.parse('its jobs include "{name}" "{conclusion}"'))
def job(read, name, conclusion):
    assert {"name": name, "conclusion": conclusion} in read["jobs"].value


@when(parsers.parse('the sonarcloud connector reads "{a}" and "{b}"'), target_fixture="read")
def read_sonar(sources, a, b):
    sonar = _connector(sources, SonarCloud)
    return {a: sonar.ratings(a), b: sonar.ratings(b)}


@then(parsers.parse('"{repo}" rates reliability "{r}", maintainability "{m}" and security "{s}"'))
def rates(read, repo, r, m, s):
    assert read[repo].value == {"reliability": r, "maintainability": m, "security": s, "gate": "OK"}


@then(parsers.parse('"{repo}" has no ratings, and no note'))
def no_ratings(read, repo):
    assert read[repo].value is None and not read[repo].note


@when(parsers.parse('the scorecard connector reads "{a}" and "{b}"'), target_fixture="read")
def read_scorecard(sources, a, b):
    card = _connector(sources, Scorecard)
    return {a: card.score(a), b: card.score(b)}


@then(parsers.parse('"{repo}" scores {score:g}'))
def scores(read, repo, score):
    assert read[repo].value["score"] == score
    assert read[repo].value["failing"] == ["Branch-Protection"]


@then(parsers.parse('"{repo}" is not scored'))
def not_scored(read, repo):
    assert read[repo].value is None


@when(parsers.parse('the live connector reads "{a}" and "{b}"'), target_fixture="read")
def read_live(sources, a, b):
    live = _connector(sources, Live)
    return {"first": live.health(a), "second": live.health(b)}


@then("the first answers 200 and the second does not answer")
def answers(read):
    assert read["first"].value == {"answers": True, "status": 200}
    assert read["second"].value == {"answers": False, "status": None}
    assert read["second"].note.startswith("no answer")


# The command, replaying the recorded build.

def _board(repo, path):
    return json.loads((repo / path).read_text())


@then(parsers.parse('"{path}" lists the repositories worst first'))
def worst_first(repo, path):
    board = _board(repo, path)
    assert [r["repo"] for r in board["repos"]] == [
        "example-org/private-thing", "example-org/site-thing", "example-org/pubthing"]
    assert [r["overall"] for r in board["repos"]] == ["E", "C", "B"]


@then(parsers.parse('every fact and notch in "{path}" names calls that board.json records'))
def linked(repo, path):
    board = _board(repo, path)
    ids = {c["id"] for c in board["calls"]}
    assert not [c for c in board["calls"] if c.get("error") == "not recorded"]
    for row in board["repos"]:
        for name, fact in row["facts"].items():
            assert set(fact["sources"]) <= ids, (row["repo"], name)
        for grade in row["grades"].values():
            for step in grade["steps"]:
                assert step["sources"] and set(step["sources"]) <= ids, (row["repo"], step)


@then(parsers.parse('"{path}" shows "{name}" as private, with its grades'))
def private_row(repo, path, name):
    html = (repo / path).read_text()
    row = next(line for line in html.splitlines() if name in line)  # one line per row
    assert "<span class=tag>private</span>" in row
    assert row.count("class=grade") == 3


@then(parsers.parse('"{path}" loads no script'))
def no_script(repo, path):
    html = (repo / path).read_text().lower()
    assert "<script" not in html and "src=" not in html


@when("I build the board while recording it, then build it again from that recording",
      target_fixture="boards")
def record_then_replay(sources, tmp_path, monkeypatch):
    monkeypatch.chdir(FIXTURES)
    when_built = sources["transport"].recorded_at
    recording = Recording(sources["transport"])
    first = build(Path("repos.json"), grading.load(), recording, when_built)
    recording.save(tmp_path / "again.json", when_built)
    second = build(Path("repos.json"), grading.load(), Replay(tmp_path / "again.json"), when_built)
    return first, second


@then("the two boards grade every repository the same, from the same calls")
def same_boards(boards):
    first, second = boards
    assert [(r["repo"], r["grades"]) for r in first["repos"]] == \
        [(r["repo"], r["grades"]) for r in second["repos"]]
    assert [c["endpoint"] for c in first["calls"]] == [c["endpoint"] for c in second["calls"]]


# Where the network is reached.

@when("I read the board's modules outside its connectors", target_fixture="modules")
def modules():
    return [p for p in BOARD.rglob("*.py") if "connectors" not in p.relative_to(BOARD).parts]


@then("none imports urllib, http, socket, ssl or subprocess")
def no_network(modules):
    assert modules
    banned = {"urllib", "http", "socket", "ssl", "subprocess"}
    for path in modules:
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert name.split(".")[0] not in banned, f"{path.name} imports {name}"


@when(parsers.parse('the board reads the pin "{line}"'), target_fixture="read")
def board_reads_pin(line):
    from pubfleet.board import collect  # noqa: PLC0415
    m = collect.PUBRULES_PIN.search(line)
    assert m, line
    return (m["owner"], m["version"], m["commit"])


@then(parsers.parse('it reads owner "{owner}", version "{version}" and commit "{commit}"'))
def board_read_as(read, owner, version, commit):
    assert read == (owner, version, None if commit == "none" else commit)


# Single reads, against responses written here.

def _replayed(tmp_path, responses):
    path = tmp_path / "responses.json"
    path.write_text(json.dumps({"recorded": "2026-10-27T12:00:00Z", "responses": {
        f"https://api.github.com/repos/o/r/{url}": {"status": 200, "json": body}
        for url, body in responses.items()}}))
    return GitHub(Ledger(), Replay(path))


def _without_queue(tmp_path, visibility):
    held = {**ruleset(["ci / passed"], queue=False), "id": 1}
    tags = {**tag_ruleset(1), "id": 2}
    github = _replayed(tmp_path, {
        "rulesets?includes_parents=false": [{"id": 1}, {"id": 2}], "rulesets/1": held, "rulesets/2": tags})
    return {"github": github, "visibility": visibility}


@given("a private repository whose ruleset has no merge queue, as pubrules protect leaves it",
       target_fixture="protected")
def private_without_queue(tmp_path):
    return _without_queue(tmp_path, "private")


@given("a public repository whose ruleset has no merge queue", target_fixture="protected")
def public_without_queue(tmp_path):
    return _without_queue(tmp_path, "public")


@when("the board reads its protection", target_fixture="protection")
def read_protection(protected):
    config = {"protect": {"checks": ["ci / passed"], "release_app": 1}}
    gatherer = Gatherer(SimpleNamespace(github=protected["github"]), grading.load())
    return gatherer.protection("o/r", {"protect": True, "sources": []}, config, Fact("", ()),
                               Fact(protected["visibility"], ())).value


@then("its protection has no differences")
def no_differences(protection):
    assert protection["differences"] == []


@then(parsers.parse('its protection differs by "{difference}"'))
def differs_by(protection, difference):
    assert difference in protection["differences"]


@given('open issues labelled "Bug", "docs" and nothing', target_fixture="tracker")
def labelled_issues(tmp_path):
    return _replayed(tmp_path, {"issues?state=open&per_page=100&page=1": [
        {"labels": [{"name": "Bug"}]}, {"labels": [{"name": "docs"}]}, {"labels": []}]})


@when("the github connector counts the issues labelled bug or security", target_fixture="counted")
def count_labelled(tracker):
    return tracker.open_issues("o/r", ["bug", "security"]).value


@then("it counts 1")
def counts_one(counted):
    assert counted == 1


@when("I read the names of the rules' profiles", target_fixture="names")
def profile_names():
    return set(grading.load()["profiles"])


@then("they are the profiles state.json accepts")
def same_profiles(names):
    assert names == set(PROFILES)
