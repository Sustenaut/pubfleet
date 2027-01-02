"""Steps for the open pull requests the nightly brings in step: `pubfleet in-step` in a real
clone, in-step.sh over several branches of one, its place in nightly.yml, and the message."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from integrations.calls import find_program
from pytest_bdd import given, parsers, scenarios, then, when
from test_nightly import (
    GITHUB,
    _steps,
    it_reads,
    jobs_told,
    message_written,
    parse,
    told,  # noqa: F401 (a fixture)
)

scenarios("in-step.feature")

given("the jobs told:")(jobs_told)
when("the message is written", target_fixture="message")(message_written)
when(parsers.parse('I parse the workflow "{name}"'), target_fixture="workflow")(parse)
then("it reads:")(it_reads)

MOVER = "pubrules nightly"
# Stand-ins in a table for commits (small) and sha256s (capital).
SUMS = {"{%s}" % c: c * 40 for c in "abc"} | {"{%s}" % c: c.lower() * 64 for c in "ABC"}


def spelled(text):
    for short, full in SUMS.items():
        text = text.replace(short, full)
    return text.replace(" ⏎ ", "\n") + "\n"


class Clone:
    """A clone with a remote, whose branch and main part from one commit."""

    def __init__(self, tmp):
        self.tmp, self.root, self.remote = tmp, tmp / "clone", tmp / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.root)], check=True, capture_output=True)
        self.git("checkout", "-q", "-b", "main")
        self.write("README.md", "first\n")
        self.commit("first")
        self.path = ""
        self.also = {}

    def git(self, *args, who="t"):
        return subprocess.run(["git", "-c", f"user.name={who}", "-c", "user.email=t@example.org", *args], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text)

    def commit(self, message, who="t"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, who=who)
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("push", "-q", "-u", "origin", branch)

    def sides(self, path, base, ours, mains, who=MOVER):
        """`path` as each side has it: the base on both, then the branch's, then main's."""
        self.had(path, base)
        self.on_branch(path, ours)
        self.on_main(path, mains, who)

    def had(self, path, text):
        self.path = path
        self.write(path, text)
        self.commit("base")
        self.git("checkout", "-q", "-b", "branch")
        self.git("push", "-q", "-u", "origin", "branch")

    def on_branch(self, path, text):
        self.git("checkout", "-q", "branch")
        self.write(path, text)
        if "branch" in self.also:
            self.write(*self.also["branch"])
        self.commit("the branch's")

    def on_main(self, path, text, who=MOVER):
        self.git("checkout", "-q", "main")
        self.write(path, text)
        if "main" in self.also:
            self.write(*self.also["main"])
        self.commit("main's", who)


@pytest.fixture
def clone(tmp_path, monkeypatch):
    # The real git, not a recording's stand-in.
    monkeypatch.setenv("PATH", find_program("git", os.environ["PATH"])[1])
    return Clone(tmp_path)


@given(parsers.parse('main and the branch had the file "{path}" as "{text}"'))
def had(clone, path, text):
    clone.had(path, spelled(text))


@given(parsers.parse('the branch adds the file "{path}"'))
def branch_adds(clone, path):
    clone.on_branch(path, "new\n")


@given(parsers.parse('the branch makes it "{text}"'))
def branch_makes(clone, text):
    clone.on_branch(clone.path, spelled(text))


@given("the branch takes it out")
def branch_removes(clone):
    clone.git("checkout", "-q", "branch")
    (clone.root / clone.path).unlink()
    clone.commit("out")


@given(parsers.re(r'(?P<who>the nightly|a person) makes it "(?P<text>.*)" on main'))
def main_makes(clone, who, text):
    clone.on_main(clone.path, spelled(text), MOVER if who == "the nightly" else "someone")


@given(parsers.parse('both will move "{name}" in "{path}"'))
def both_move(clone, name, path):
    """With what each side does next."""
    clone.write(path, f"{name}==1.0.0\n")
    clone.also = {"branch": (path, f"{name}==1.1.0\n"), "main": (path, f"{name}==1.2.0\n")}


@given("another branch brought in step is merged to main")
def other_in_step(clone):
    clone.git("checkout", "-q", "-b", "another", "main")
    clone.write("another.txt", "x\n")
    clone.commit("another")
    clone.git("checkout", "-q", "main")
    clone.write("more.txt", "x\n")
    clone.commit("a person's", "someone")
    clone.git("checkout", "-q", "another")
    clone.git("merge", "-q", "-m", "Merge main", "main", who="pubfleet nightly")
    clone.git("checkout", "-q", "main")
    clone.git("merge", "-q", "--no-ff", "-m", "Merge another", "another", who="someone")
    clone.git("push", "-q", "origin", "main")


# --- Locks ------------------------------------------------------------------------------


def columns(datatable):
    """package -> version, for each of base, branch and main."""
    return [{row[0]: row[n] for row in datatable[1:] if row[n]} for n in (1, 2, 3)]


def sum_of(name, version):
    return hashlib.sha256(f"{name} {version}".encode()).hexdigest()


def pip_lock(packages):
    return "# Locked.\n\n" + "".join(f"{n}=={v} \\\n    --hash=sha256:{sum_of(n, v)}\n" for n, v in sorted(packages.items()))


@given(parsers.parse('main and the branch had the lock "{path}" of:'))
def had_lock(clone, path, datatable):
    clone.sides(path, *(pip_lock(side) for side in columns(datatable)))


@then(parsers.parse('the lock holds "{packages}", each with its own sum'))
def lock_holds(clone, packages):
    assert (clone.root / clone.path).read_text() == pip_lock(dict(p.split(" ") for p in packages.split(", ")))


SOURCE = 'source = "registry+https://github.com/rust-lang/crates.io-index"'


def crate(name, version, needs=(), *, own=False):
    block = f'[[package]]\nname = "{name}"\nversion = "{version}"'
    if not own:
        block += f'\n{SOURCE}\nchecksum = "{sum_of(name, version)}"'
    if needs:
        block += "\ndependencies = [\n" + "".join(f' "{n}",\n' for n in sorted(needs)) + "]"
    return block


def cargo_lock(blocks):
    return "\n\n".join(["# This file is automatically @generated by Cargo.\nversion = 4", *blocks]) + "\n"


@given(parsers.parse('main and the branch had a Cargo.lock whose crate "{own}" needs:'))
def had_cargo(clone, own, datatable):
    clone.sides("Cargo.lock", *(cargo_lock(
        [text for _, text in sorted([(own, crate(own, "0.1.0", side, own=True)), *((n, crate(n, v)) for n, v in side.items())])])
        for side in columns(datatable)))


@then(parsers.parse('the Cargo.lock holds "{packages}", all needed by "{own}"'))
def cargo_holds(clone, packages, own):
    text = (clone.root / "Cargo.lock").read_text()
    found = {p["name"]: p for p in tomllib.loads(text)["package"]}
    wanted = dict(p.split(" ") for p in packages.split(", "))
    assert {n: p["version"] for n, p in found.items() if n != own} == wanted
    assert all(found[n]["checksum"] == sum_of(n, v) for n, v in wanted.items())
    assert found[own]["dependencies"] == sorted(wanted)
    assert text == cargo_lock([crate(n, v["version"], v.get("dependencies", ()), own=n == own) for n, v in sorted(found.items())])


def crates(text):
    out = []
    for one in text.split(", "):
        if one == "patch":
            out.append('[[patch.unused]]\nname = "x"\nversion = "1.0.0"')
            continue
        name, version, *needs = one.split(" ")
        out.append(crate(name, version, needs[1:]))
    return cargo_lock(out)


@given(parsers.parse('main and the branch had "{name}" in "{lock}" at "{base}", "{ours}" and "{mains}"'))
def had_package(clone, name, lock, base, ours, mains):
    write = {"Cargo.lock": lambda found: cargo_lock([crate(*one) for one in found.items()]), "package-lock.json": npm_lock}.get(lock, pip_lock)
    clone.sides(lock, *(write({name: version}) for version in (base, ours, mains)))


@given(parsers.parse('main and the branch had the crates "{base}" in Cargo.lock'))
def had_crates(clone, base):
    clone.had("Cargo.lock", crates(base))


@given(parsers.parse('the branch makes them "{ours}", and the nightly "{mains}"'))
def crates_moved(clone, ours, mains):
    clone.on_branch("Cargo.lock", crates(ours))
    clone.on_main("Cargo.lock", crates(mains))


def npm_lock(packages):
    root = {"name": "own", "dependencies": {n: f"^{v}" for n, v in packages.items()}}
    return json.dumps({"name": "own", "lockfileVersion": 3, "packages": {"": root} | {
        f"node_modules/{n}": {"version": v, "resolved": f"https://r/{n}-{v}.tgz", "integrity": f"sha512-{sum_of(n, v)}=="}
        for n, v in packages.items()}}, indent=2) + "\n"


@given("main and the branch had a package-lock.json of:")
def had_npm(clone, datatable):
    clone.sides("package-lock.json", *(npm_lock(side) for side in columns(datatable)))


@then(parsers.parse('the package-lock.json holds "{packages}", in that order, as its root asks'))
def npm_holds(clone, packages):
    assert (clone.root / "package-lock.json").read_text() == npm_lock(dict(p.split(" ") for p in packages.split(", ")))


# --- pubfleet in-step ---------------------------------------------------------------------


@when("the branch is brought in step", target_fixture="stepped")
def in_step(clone):
    clone.git("checkout", "-q", "--detach", "origin/branch")
    done = subprocess.run([str(Path(sys.executable).parent / "pubfleet"), "in-step"], cwd=clone.root,  # noqa: PLW1510 - asserted below
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@then(parsers.re(r'it is "(?P<outcome>\w+)", with (?:no file settled|"(?P<path>[^"]+)" (?:settled|named))'))
def outcome_is(stepped, outcome, path):
    assert stepped == {"outcome": outcome, "files": [path] if path else []}


@then(parsers.parse('"{path}" is "{text}"'))
def file_is(clone, path, text):
    assert (clone.root / path).read_text() == spelled(text)


def _in_step(clone, commit, was):
    """Whether `commit` is one merge of main on `was`."""
    return clone.git("log", "-1", "--format=%P", commit).split() == [
        clone.git("rev-parse", was).strip(), clone.git("rev-parse", "origin/main").strip()]


@then("the branch is one merge of main ahead, and lacks nothing of it")
def one_merge(clone):
    assert _in_step(clone, "HEAD", "origin/branch") and clone.git("status", "--porcelain") == ""


@then("the branch is as it was")
def as_it_was(clone):
    assert clone.git("rev-parse", "HEAD") == clone.git("rev-parse", "origin/branch")
    assert clone.git("status", "--porcelain") == ""


# --- in-step.sh -----------------------------------------------------------------------------

# GitHub's answer to the one question, and, before pubfleet, a push by the branch's author.
FAKE_GH = """#!/usr/bin/env bash
[ "$1 $2" = "api graphql" ] && [[ "$*" == *"-f owner=o -f name=r"* ]] || exit 2
cat "$PULLS"
"""
FAKE_PUBFLEET = f"""#!/usr/bin/env bash
if [ "$(git rev-parse HEAD)" = "$(git rev-parse -q --verify origin/busy)" ]; then
  more=$(git -C "$REMOTE" -c user.name=t -c user.email=t@example.org commit-tree "busy^{{tree}}" -p busy -m more)
  git -C "$REMOTE" update-ref refs/heads/busy "$more"
fi
exec "{Path(sys.executable).parent}/pubfleet" "$@"
"""


@pytest.fixture
def pulls(clone):
    return {"nodes": [], "was": {}}


@given(parsers.parse('the nightly moved "{name}" to "{version}" on main'))
def moved_on_main(clone, name, version):
    clone.write("src/secret_plan.py", "x = 1\n")
    clone.write("tests/requirements.txt", f"{name}==1.0.0\n")
    clone.commit("base")
    clone.git("tag", "base")
    clone.write("src/secret_plan.py", "x = 2\n")
    clone.write("tests/requirements.txt", f"{name}=={version}\n")
    clone.commit("moved", MOVER)


@given("the open pull requests:")
def open_pulls(clone, pulls, datatable):
    for number, branch, how in datatable[1:]:
        clone.git("checkout", "-q", "-b", branch, "base")
        clone.write(f"{number}.txt", "x\n")
        if how == "adds a requirement":
            clone.write("tests/requirements.txt", "one==1.0.0\ntwo==2.0.0\n")
        if how == "changes the code":
            clone.write("src/secret_plan.py", "x = 3\n")
        clone.commit(branch)
        pulls["was"][branch] = clone.git("rev-parse", "HEAD").strip()
        if how == "may not be pushed to":
            hook = clone.remote / "hooks" / "update"
            hook.write_text(f'#!/bin/sh\n[ "$1" != "refs/heads/{branch}" ]\n')
            hook.chmod(0o755)
        if how == "has no branch":
            clone.git("push", "-q", "origin", "--delete", branch)
        pulls["nodes"].append({
            "number": int(number), "headRefName": branch, "isCrossRepository": how == "is from a fork",
            "isInMergeQueue": how == "is in the merge queue", "author": {"__typename": "Bot" if how == "is a bot's" else "User"}})
    clone.git("checkout", "-q", "main")


@when(parsers.re(r"the open pull requests are brought in step(?P<fails>, and one fails)?"), target_fixture="ran")
def all_in_step(clone, pulls, fails):
    bin_ = clone.tmp / "bin"
    bin_.mkdir()
    for name, text in (("gh", FAKE_GH), ("pubfleet", FAKE_PUBFLEET)):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    answer = clone.tmp / "pulls.json"
    answer.write_text(json.dumps({"data": {"repository": {"pullRequests": {"nodes": pulls["nodes"]}}}}))
    files = {name: clone.tmp / name for name in ("told.jsonl", "summary.md")}
    done = subprocess.run([str(GITHUB / "nightly" / "in-step.sh")], cwd=clone.root, capture_output=True, text=True,  # noqa: PLW1510 - asserted below
                          env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "REPO": "o/r", "GH_TOKEN": "t", "PULLS": str(answer),
                               "REMOTE": str(clone.remote), "TOLD": str(files["told.jsonl"]), "GITHUB_STEP_SUMMARY": str(files["summary.md"])})
    assert done.returncode == (1 if fails else 0), done.stdout + done.stderr
    texts = {name: path.read_text() if path.exists() else "" for name, path in files.items()}
    return {"out": done.stdout + done.stderr, "summary": texts["summary.md"],
            "told": [json.loads(line) for line in texts["told.jsonl"].splitlines()]}


@then(parsers.parse('"{branches}" are pushed, each with main merged in and "{name}" at "{version}"'))
def pushed(clone, pulls, ran, branches, name, version):
    clone.git("fetch", "-q", "origin")
    for branch in branches.split(", "):
        assert _in_step(clone, f"origin/{branch}", pulls["was"][branch]), ran["out"]
        assert f"{name}=={version}\n" in clone.git("show", f"origin/{branch}:tests/requirements.txt")


@then(parsers.parse('"{branch}" is not pushed'))
def not_pushed(clone, pulls, branch):
    clone.git("fetch", "-q", "origin")
    assert clone.git("rev-parse", f"origin/{branch}").strip() == pulls["was"][branch]


@then(parsers.parse('what is told is "{lines}"'))
def told_lines(ran, lines):
    assert ", ".join(f"{line['state']} {line['pr']}" for line in ran["told"]) == lines, ran


@then("nothing is told")
def nothing_told(ran):
    assert ran["told"] == [] and ran["summary"] == "", ran


@then("no conflicting file is named in the log or the summary")
def unnamed(ran):
    assert "conflicts with main in 1 file" in ran["summary"]
    assert "secret_plan" not in ran["out"] + ran["summary"] + json.dumps(ran["told"])


@then("the clone is where it was")
def where_it_was(clone):
    assert clone.git("rev-parse", "HEAD") == clone.git("rev-parse", "main")


@then(parsers.parse("the log warns that #{number:d} was not pushed"))
def warns(ran, number):
    assert f"::warning::o/r: #{number} was not pushed" in ran["out"], ran["out"]


# --- nightly.yml -----------------------------------------------------------------------------


@then("in-step.sh runs after update.sh and before deploys.sh, whatever they did")
def in_order(workflow):
    at = {name: n for n, s in enumerate(_steps(workflow)) for name in ("update.sh", "in-step.sh", "deploys.sh") if name in s.get("run", "")}
    assert at["update.sh"] < at["in-step.sh"] < at["deploys.sh"]
    assert _steps(workflow)[at["in-step.sh"]]["if"].startswith("!cancelled() && steps.token.outputs.present == 'true'")


@then("not in a security pass alone, which would push each branch twice a night")
def not_in_security(workflow):
    for step in _steps(workflow):
        if step.get("id") == "app-open" or "in-step.sh" in step.get("run", ""):
            assert step["if"].endswith(" && env.PASSES != 'security'")


@then("its token is its own, for that repository alone")
def own_token(workflow):
    step = next(s for s in _steps(workflow) if "in-step.sh" in s.get("run", ""))
    assert re.fullmatch(r"\$\{\{ steps\.app-open\.outputs\.token \|\| steps\.token\.outputs\.token \}\}", step["env"]["GH_TOKEN"])
    asked = next(s for s in _steps(workflow) if s.get("id") == "app-open")["with"]
    assert asked["repositories"] == "${{ steps.where.outputs.name }}"
    assert {k for k, v in asked.items() if k.startswith("permission-") and v == "write"} == {
        "permission-contents", "permission-pull-requests", "permission-workflows"}
