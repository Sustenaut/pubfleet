"""Steps for the healing loop (healing.py), on a use of the suite's own, and for the floors
(heal_floors.py), with pubrules' calls that need npm's registry standing in."""

from __future__ import annotations

import json
import subprocess

import pytest
from pubfleet import heal_floors, healing, healing_issues, nightly_causes
from pubrules.api import FLOOR_CAUSES, LeftCopy, RaisedFloors, locked_copies
from integrations.clients.gh import GhRefused
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("healing.feature")


def git(repo, *argv):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *argv], cwd=repo,
                          check=True, capture_output=True, text=True).stdout


def commit(repo):
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "first")


@given(parsers.parse('the healing rule "{cause}" to "{repair}" at "{mode}"'))
def rule(repo, cause, repair, mode):
    within = "parent-major" if repair == "raise-parent" else "major"
    (repo / "healing.json").write_text(json.dumps({"version": 1, "rules": {
        cause: {"repair": repair, "within": within, "mode": mode, "why": "it is known"}}}))


# --- The loop, on things that are wrong until a repair takes them away --------------------


@pytest.fixture
def things():
    return {"wrong": [], "rules": {}, "repair": None, "look": None}


@given(parsers.parse('things are wrong: "{one}" and "{other}"'))
def wrong(repo, things, one, other):
    commit(repo)
    things["wrong"] = [one, other]


@given(parsers.parse('the file "{path}" is changed already'))
def changed_already(repo, path):
    (repo / path).write_text("already")


@given(parsers.re(r'the rule for "(?P<cause>\w)" is at "(?P<mode>\w+)" and its repair writes "(?P<path>[^"]+)"'
                  r'(?: and (?P<then>refuses|does not help|breaks "c"|raises \w+ in the \w+))?'))
def rule_for(repo, things, cause, mode, path, then):
    def run(found):
        (repo / path).write_text("changed")
        if then and then.startswith("raises"):
            error = {"ValueError": ValueError, "SystemExit": SystemExit}[then.split()[1]]("no answer")
            if then.endswith("repair"):
                raise error
            things["look"] = error
        if then == "refuses":
            return "refused"
        if then != "does not help":
            things["wrong"].remove(found.about)
        if then == 'breaks "c"':
            things["wrong"].append("c")
        return ""

    things["rules"] = {f"things/{cause}": {"repair": "fix", "mode": mode}}
    things["repair"] = run


@when(parsers.parse('the loop heals {trial} trials'), target_fixture="outcome")
def loop(repo, things, trial):
    def look():
        error, things["look"] = things["look"], None
        if error:
            things["wrong"].insert(0, "a")
            raise error
        return [healing.Found(f"things/{t}", t, t) for t in things["wrong"]]

    use = healing.Use("things", {}, {"fix": healing.Repair(things["repair"])},
                      look,
                      lambda f: [f"{f.about}.txt", "kept.txt"])
    return healing.heal(repo, use, things["rules"], trial=trial == "with")


@then(parsers.re(r'it repaired "(?P<repaired>[^"]*)" and left "(?P<left>[^"]*)"'))
def repaired_and_left(outcome, repaired, left):
    assert (", ".join(r.found.about for r in outcome.repaired), ", ".join(f.about for f in outcome.left)) \
        == (repaired, left)


@then(parsers.parse('what is left says "{why}"'))
def left_says(outcome, why):
    assert any(why in f.line for f in outcome.left), outcome.left


@then("no file is changed")
def none_changed(repo):
    assert git(repo, "status", "--porcelain") == ""


@then(parsers.parse('the only changed files are "{path}"'))
def only_changed(repo, path):
    assert git(repo, "status", "--porcelain") == f"?? {path}\n"


@then(parsers.parse('"{path}" holds what it held'))
def as_it_was(repo, path):
    assert (repo / path).read_text() == "already"


# --- The floors -----------------------------------------------------------------------------


@when("the causes of the floors are read", target_fixture="causes")
def causes_read():
    return set(heal_floors.CAUSES)


@then(parsers.parse('they have every one of pubrules\' own but "{one}" and "{other}"'))
def has_causes(causes, one, other):
    assert {f"floors/{c}" for c in FLOOR_CAUSES} - causes == {f"floors/{one}", f"floors/{other}"}


def floors_of(package, least):
    return [{"ecosystem": "npm", "package": package, "min": least, "added": "2026-12-30", "advisories": [
        {"id": "GHSA-demo", "affected": [{"introduced": "0", "fixed": least}]}]}]


@pytest.fixture
def left():
    """What pubrules says it left, for its stand-in to answer with."""
    return []


@given(parsers.re(r'an npm package that locks "(?P<name>\S+)" "(?P<version>\S+)" below the floor "(?P<least>\S+)", '
                  r'with (?P<manifest>.+)'))
def npm_package(repo, left, name, version, least, manifest):
    (repo / "package.json").write_text(manifest)
    (repo / "package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": {
        "": {}, f"node_modules/{name}": {"version": version}}}))
    (repo / "floors-in.json").write_text(json.dumps({"version": 1, "floors": floors_of(name, least)}))
    left.append(LeftCopy("still-below", f"{name}: still below", locked_copies(repo)[0], least))


@given(parsers.parse('the file "{path}" says "{text}"'))
def file_says(repo, path, text):
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(f"{text}\n")


@given(parsers.parse('pubrules leaves "{line}" for "{cause}" and a copy of "{name}" for "{other}"'))
def pubrules_leaves(repo, left, line, cause, name, other):
    npm_package(repo, left, name, "7.0.0", "8.2.1", "{}")
    left[:] = [LeftCopy(cause, line), LeftCopy(other, f"{name}: a newer major", left[0].copy, "8.2.1")]


@given(parsers.parse('the newest "{name}" that may be taken is "{version}"'))
def newest(monkeypatch, name, version):
    monkeypatch.setattr(heal_floors, "newest_fix", lambda below: version)

    def change(root, lock, _floors, edit):
        config = json.loads((root / "package.json").read_text())
        edit(config)
        (root / "package.json").write_text(json.dumps(config))
        block = json.loads((root / lock).read_text())
        block["packages"][f"node_modules/{name}"]["version"] = version
        (root / lock).write_text(json.dumps(block))
        return ""

    monkeypatch.setattr(heal_floors, "change_npm", change)


@given(parsers.parse('pubrules leaves it for a newer major, and names {parents} as what brings the fix'))
def brought(repo, monkeypatch, left, parents, heavier):
    """The parents, each held at 1.0.0; a change moves all of them and "tar" to 8.2.2."""
    them = json.loads(parents)
    path = repo / "package-lock.json"
    lock = json.loads(path.read_text())
    lock["packages"] |= {f"node_modules/{p}": {"version": "1.0.0"} for p in them}
    path.write_text(json.dumps(lock))
    left[:] = [LeftCopy("newer-major", "tar: needs a requirement change", left[0].copy, "8.2.1")]
    monkeypatch.setattr(heal_floors, "newest_parents", lambda _root, _below: them)

    def change(root, _lock, _floors, edit, majors):
        assert majors == set(heavier)
        config = json.loads((root / "package.json").read_text())
        edit(config)
        (root / "package.json").write_text(json.dumps(config))
        lock = json.loads(path.read_text())
        lock["packages"] |= {f"node_modules/{p}": {"version": v} for p, v in {**them, **dict.fromkeys(heavier, "8.2.2")}.items()}
        path.write_text(json.dumps(lock))
        return ""

    monkeypatch.setattr(heal_floors, "change_npm", change)


@pytest.fixture
def heavier():
    """What may come in a newer major when the parents are raised, and does."""
    return ["tar"]


@given(parsers.parse('it locks "{name}" "{version}" below the floor "{least}" too, which comes with the same package'))
def same_parent(repo, left, heavier, name, version, least):
    file = repo / "floors-in.json"
    path = repo / "package-lock.json"
    lock, block = json.loads(path.read_text()), json.loads(file.read_text())
    lock["packages"][f"node_modules/{name}"] = {"version": version}
    path.write_text(json.dumps(lock))
    file.write_text(json.dumps(block | {"floors": block["floors"] + floors_of(name, least)}))
    copy = next(c for c in locked_copies(repo) if c.package == name)
    left.append(LeftCopy("newer-major", f"{name}: needs a requirement change", copy, least))
    heavier.append(name)


@given("what brings a package can't be read")
def not_brought(monkeypatch):
    def fails(_root, _below):
        raise ValueError("no answer")

    monkeypatch.setattr(heal_floors, "newest_parents", fails)


@given("the copies below a floor can't be read")
def no_look(monkeypatch):
    def fails(_root, _floors):
        raise ValueError("no answer")

    monkeypatch.setattr(heal_floors, "copies_below", fails)


@given(parsers.parse('no "{name}" may be taken yet'))
def none_yet(monkeypatch, name):
    monkeypatch.setattr(heal_floors, "newest_fix", lambda below: None)


@given(parsers.re(r'it locks "(?P<name>\S+)" "(?P<version>\S+)" below the floor "(?P<least>\S+)" too, '
                  r'which pubrules (?P<does>raises|stops at) once "tar" is repaired'))
def freed(repo, left, later, name, version, least, does):
    path, file = repo / "package-lock.json", repo / "floors-in.json"
    lock, block = json.loads(path.read_text()), json.loads(file.read_text())
    lock["packages"][f"node_modules/{name}"] = {"version": version}
    path.write_text(json.dumps(lock))
    file.write_text(json.dumps(block | {"floors": block["floors"] + floors_of(name, least)}))
    copy = next(c for c in locked_copies(repo) if c.package == name)
    left.append(LeftCopy("still-below", f"{name}: still below", copy, least))

    def raises(root):
        lock = json.loads(path.read_text())
        lock["packages"][f"node_modules/{name}"]["version"] = least
        path.write_text(json.dumps(lock))
        if does == "stops at":
            raise SystemExit("no answer")
        return [f"{name} {version} -> {least}"]

    later.append(raises)


@pytest.fixture
def later():
    """What pubrules does when it raises again after a repair."""
    return []


def healed(repo, monkeypatch, capsys, left, later, rules):
    commit(repo)
    floors = json.loads((repo / "floors-in.json").read_text())["floors"]
    asked = []

    def raise_floors(root, _path):
        asked.append(root)
        first = len(asked) == 1
        return RaisedFloors(moved=[] if first or not later else later[0](root), left=list(left) if first else [],
                            floors=floors, waiting=["tar 8.2.3, until later"])

    monkeypatch.setattr(heal_floors, "raise_floors", raise_floors)
    out = repo.parent / "healed.json"
    assert heal_floors.run(repo, repo / "floors-in.json", rules, True, out) == 0
    said = capsys.readouterr()
    assert "waits: tar 8.2.3, until later" in said.err
    return {"out": said.out, "err": said.err, "record": json.loads(out.read_text())}


@when("the floors are healed without rules", target_fixture="done")
def heal_without(repo, monkeypatch, capsys, left, later):
    return healed(repo, monkeypatch, capsys, left, later, None)


@when("the floors are healed by the rules", target_fixture="done")
def heal_by_rules(repo, monkeypatch, capsys, left, later):
    return healed(repo, monkeypatch, capsys, left, later, repo / "healing.json")


@then(parsers.parse('"{about}" is left for "{cause}"'))
def is_left(done, about, cause):
    assert [x["cause"] for x in done["record"]["left"] if x["about"] == about] == [cause], done


@then("nothing is left")
def nothing_left(done):
    assert done["record"]["left"] == [] and "left: " not in done["out"], done


@then(parsers.parse("package.json is {block}"))
def manifest_is(repo, block):
    assert json.loads((repo / "package.json").read_text()) == json.loads(block)


@then(parsers.parse('it says "{text}"'))
def it_says(done, text):
    assert text in done["out"], done


@then(parsers.parse('it warns "{text}"'))
def it_warns(done, text):
    assert f"::warning::{text}" in done["err"], done


@then(parsers.parse("package.json overrides {block}"))
def overrides_are(repo, block):
    assert json.loads((repo / "package.json").read_text())["overrides"] == json.loads(block)


@then(parsers.parse('the record has "{about}" repaired at "{mode}"'))
def record_repaired(done, about, mode):
    assert [(r["about"], r["mode"]) for r in done["record"]["repaired"]] == [(about, mode)], done


@then(parsers.parse('the record has "{about}" left below "{floor}" since "{since}"'))
def record_left(done, about, floor, since):
    assert [(x["about"], x["floor"], x["since"]) for x in done["record"]["left"]] == [(about, floor, since)], done


# --- An issue for each cause without a rule --------------------------------------------------


class Refused(GhRefused):
    status = 403

    def __init__(self):
        Exception.__init__(self, "HTTP 403: secret words")


class Issues:
    """The issues of one repository, asked as github.GitHub is."""

    def __init__(self):
        self.all, self.asked, self.private, self.refuses = [], [], True, False

    def __call__(self, method, path, body=None):
        self.asked.append((method, path, body))
        where, _, query = path.partition("?")
        if self.refuses:
            raise Refused
        if path == "repos/o/state":
            return {"private": self.private}
        if method == "GET":
            assert where == "repos/o/state/issues" and "state=open" in query, path
            page = int(query.rpartition("page=")[2])
            return [i for i in self.all if i["state"] == "open"][(page - 1) * 100:page * 100]
        if where == "repos/o/state/issues":
            self.all.append({"number": len(self.all) + 1, "state": "open", **body})
            return self.all[-1]
        number = int(where.split("/")[4])
        if not where.endswith("/comments"):
            self.all[number - 1].update(body)
        return {}


@pytest.fixture
def kept(repo):
    (repo / "told").mkdir()
    (repo / "healing.json").write_text('{"version": 1, "rules": {}}')
    return {"github": Issues(), "told": repo / "told", "rules": repo / "healing.json"}


def tell(kept, repo, text):
    with (kept["told"] / f"{repo.split('/')[1]}.jsonl").open("a") as f:
        f.write(text + "\n")


@given(parsers.re(r'"(?P<repo>[^"]+)" told that "(?P<about>[^"]*)" is held below "(?P<floor>[^"]*)" by "(?P<cause>[^"]*)" '
                  r'since "(?P<since>[^"]*)"'))
def told_held(kept, repo, about, floor, cause, since):
    left = {"cause": cause, "says": "run this now", "about": about, "floor": floor} | ({"since": since} if since else {})
    tell(kept, repo, json.dumps({"repo": repo, "state": "failed", "text": "run this now", "pr": "", "left": [left]}))


@given(parsers.re(r'"(?P<repo>[^"]+)" told that its update failed by "(?P<cause>[^"]+)" in "(?P<job>[^"]+)" on (?P<on>.+)'))
def told_failed(kept, repo, cause, job, on):
    left = {"cause": cause, "says": "run this now", "about": "", "job": job, "pr": "" if on == "main" else on[1:],
            "where": "main" if on == "main" else "pull request"}
    tell(kept, repo, json.dumps({"repo": repo, "state": "failed", "text": "run this now", "pr": "", "left": [left]}))


@given(parsers.re(r'"(?P<repo>[^"]+)" told "(?P<text>[\[{].*)"'))
def told_text(kept, repo, text):
    tell(kept, repo, text)


@given("nothing changed")
def nothing_changed():
    pass


@given("another repository is held")
def another_held(kept):
    told_held(kept, "o/b", "tar", "8.2.1", "floors/unknown", "2026-12-30")


@given("nothing is held any more")
def none_held(kept):
    (kept["told"] / "a.jsonl").write_text("")


@given(parsers.parse('the job of "{repo}" {told}'))
def job_ended(kept, repo, told):
    path = kept["told"] / f"{repo.split('/')[1]}.jsonl"
    if told == "left nothing":
        path.unlink()
    elif told == "garbled it":
        path.write_text("{\n")
    else:
        path.write_text(json.dumps({"repo": repo, "state": "failed", "text": "its job stopped; the log says why", "pr": ""}) + "\n")


@given("the state repository is public")
def public(kept):
    kept["github"].private = False


@given("GitHub refuses")
def refuses(kept):
    kept["github"].refuses = True


@given(parsers.parse('"{repo}" told of {n:d} packages held by "{cause}"'))
def told_many(kept, repo, n, cause):
    for i in range(n):
        told_held(kept, repo, f"p{i:04}", "1.0.0", cause, "2026-12-30")


@then("no issue is written")
def none_written(kept):
    assert {m for m, _, _ in kept["github"].asked} <= {"GET"}


@then(parsers.parse('it warns "{text}" and nothing of what GitHub said'))
def warns_status(said, text):
    assert text in said.err and "secret" not in said.err + said.out


@then(parsers.parse('the issue says "{text}" and has {n:d} rows'))
def issue_says(kept, text, n):
    body = kept["github"].all[-1]["body"]
    assert text in body and body.count("\n| `") == n and len(body) < 65536, body


@then(parsers.re(r'the issue says "(?P<text>[^"]+)"$'))
def issue_has(kept, text):
    assert text in kept["github"].all[-1]["body"]


@given("the cause has a rule")
def has_rule(kept):
    kept["rules"].write_text(json.dumps({"version": 1, "rules": {"floors/unknown": {"mode": "report", "why": "a person looks"}}}))


@given("a person closed it")
def person_closed(kept):
    kept["github"].all[-1]["state"] = "closed"


@given("the repository has 100 older issues and pull requests that copy the marker")
def older(kept):
    mark = "<!-- pubfleet healing: floors/unknown -->"
    kept["github"].all = [{"number": n + 1, "state": "open", **({"body": mark, "pull_request": {}} if n % 2 else {"body": None})}
                          for n in range(100)]


@given("the rules can't be read")
def no_rules(kept):
    kept["rules"].write_text("{")


@given("the issues are kept")
@when("the issues are kept", target_fixture="said")
@when(parsers.parse('the issues are kept after the passes "{passes}"'), target_fixture="said")
def keep(kept, capsys, passes="all"):
    capsys.readouterr()
    kept["github"].asked.clear()
    healing_issues.run(kept["told"], kept["rules"], "o/state", {"o/a", "o/b"}, heal_floors.USES | nightly_causes.USES, kept["github"],
                       frozenset({"security": ["nightly"], "updates": ["floors"]}.get(passes, ())))
    return capsys.readouterr()


@when("the issues are shown", target_fixture="said")
def show(kept, capsys):
    healing_issues.run(kept["told"], kept["rules"], "o/state", {"o/a", "o/b"}, heal_floors.USES | nightly_causes.USES,
                       healing_issues.shown(kept["github"]))
    return capsys.readouterr()


@then(parsers.parse('it notes "{text}"'))
def notes(said, text):
    assert text in said.err, said


@then(parsers.parse('it opens the issue "{title}" with the rows:'))
def opens_issue(kept, title, datatable):
    [issue] = kept["github"].all
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in issue["body"].splitlines()
            if line.startswith("| ") and not line.startswith(("| Package", "| Repository"))]
    assert (issue["title"], rows) == (title, [list(r) for r in datatable]), issue


@then("the issue holds nothing a job wrote freely")
def nothing_free(kept):
    assert "run this now" not in json.dumps(kept["github"].asked)


@then(parsers.parse('it prints only "{counts}"'))
def prints_counts(said, counts):
    assert said.out == f"Issues for causes without a healing rule: {counts}\n"


@then(parsers.re(r"it warns that (?P<n>\d+) lines? (was|were) not understood"))
def warns_odd(said, n):
    assert f"{n} of the lines told were not understood" in said.err


@then("GitHub is asked nothing")
def asked_nothing(kept, said):
    assert not kept["github"].asked and "no issue was opened or closed" in said.err
