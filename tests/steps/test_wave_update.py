"""Steps for a release wave's updates between its tiers: wave.sh, run in a clone with the
nightly's stand-ins (test_nightly.py), what it reports, and wave-update.yml."""

from __future__ import annotations

import json
import subprocess

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from test_nightly import (
    FAKE_GH,
    GITHUB,
    _run,
    ci_fails,
    ci_takes,
    main_moved,
    night,  # noqa: F401 (a fixture)
    not_labelled,
    parse,
    queue_answers,
    queue_refused,
    queued,
    releases_and_deploys,
    releases_by_label,
    releases_package,
)

scenarios("wave-update.feature")

WAVE = GITHUB / "nightly" / "wave.sh"

# test_nightly.py's steps, which pytest-bdd finds only in the module that declares them.
given(parsers.parse('the repository releases "{name}" by label'))(releases_by_label)
given("the repository releases a package")(releases_package)
given("the repository releases a package and deploys on merge")(releases_and_deploys)
given("CI fails on every commit")(ci_fails)
given(parsers.parse("CI takes {minutes:d} minutes"))(ci_takes)
given(parsers.parse('the merge queue answers "{look}"'))(queue_answers)
given("GitHub refuses to queue the pull request")(queue_refused)
given("main moved after the clone")(main_moved)
when(parsers.parse('I parse the workflow "{name}"'), target_fixture="workflow")(parse)
then(parsers.parse('the pull request #{number:d} is queued in main\'s merge queue at the head of "{branch}"'))(queued)
then("no pull request is labelled")(not_labelled)

MOVES = """#!/usr/bin/env bash
[ "$1 $2 $4" = "wave-pins --versions --body" ] || exit 2
if [ -n "${APP_KEY:-}" ]; then echo "$1" >> "$GH_LOG.key-seen"; fi
if [ -n "${REFUSES:-}" ]; then echo "pubrules: wave-pins: $REFUSES" >&2; exit 3; fi
if [ -z "${MOVED:-}" ]; then echo '{"moved": [], "outside": [], "waived": [], "no_wheel": []}'; exit 0; fi
mkdir -p unreleased && echo '{}' > unreleased/row.json && echo "$MOVED" > pins.txt
git add -A && git -c user.name=t -c user.email=t@example.org commit -q -m moved
echo "The versions." > "$5"
jq -cn --arg m "$MOVED" '{moved: [$m], outside: ["parse 1.0 -> 1.1"], waived: [], no_wheel: []}'
"""


# What only a wave asks of GitHub, before the nightly's stand-in: the pull requests on the branch
# ($LEFT_OPEN, and #7 once it is made), their state, and closing them. $UNANSWERED is a call that fails.
PULLS = r"""#!/usr/bin/env bash
if [ -n "${UNANSWERED:-}" ] && [ "$1 $2" = "$UNANSWERED" ]; then echo "gh $*" >> "$GH_LOG"; echo "HTTP 502" >&2; exit 1; fi
case "$1 $2" in
  "pr list")
    for one in $(cat "$GH_LOG.open" 2>/dev/null); do echo "{\"number\": ${one%f}, \"isCrossRepository\": $([[ $one = *f ]] && echo true || echo false)}"; done \
      | jq -s . | jq -r "${@: -1}"
    exit 0 ;;
  "pr create")
    echo 7 >> "$GH_LOG.open"
    if [ -n "${MADE_UNSAID:-}" ]; then echo "gh $*" >> "$GH_LOG"; echo "HTTP 502" >&2; exit 1; fi ;;
  "pr close")
    echo "gh $*" >> "$GH_LOG"
    if [ -n "${MERGES_FIRST:-}" ]; then exit 1; fi
    if [ "$(grep -c "^gh pr close" "$GH_LOG")" -le "${CLOSE_FAILS:-0}" ]; then echo "HTTP 502" >&2; exit 1; fi
    sed -i "/^$3$/d" "$GH_LOG.open"; exit 0 ;;
  "api repos/$REPO/pulls/"*)
    if [ -n "${MERGES_FIRST:-}" ]; then echo "closed true abc123"
    elif grep -qx "${2##*/}" "$GH_LOG.open"; then echo "open false fff"; else echo "closed false fff"; fi
    exit 0 ;;
esac
"""


@pytest.fixture
def wave(night):  # noqa: F811
    pubrules = night["tmp"] / "wave-pubrules"
    pubrules.write_text(MOVES)
    pubrules.chmod(0o755)
    (night["tmp"] / "bin" / "gh").write_text(PULLS + FAKE_GH.split("\n", 1)[1])
    (night["tmp"] / "versions.json").write_text('{"o/one": "1.1.0"}')
    night["env"] |= {"PUBRULES": str(pubrules), "VERSIONS": str(night["tmp"] / "versions.json"), "WAVE": "w1", "TIER": "2",
                     "OUTCOME": str(night["tmp"] / "outcome.json")}
    return night


@given(parsers.parse('the wave\'s pubrules moves "{line}"'))
def moves(wave, line):
    wave["env"]["MOVED"] = line


@given("the wave's pubrules moves nothing")
def moves_nothing(wave):
    wave["env"]["MOVED"] = ""


@given(parsers.parse('the wave\'s pubrules refuses, saying "{why}"'))
def refuses(wave, why):
    wave["env"]["REFUSES"] = why


@given("no pubrules can move its pins")
def none_can(wave):
    wave["env"]["PUBRULES"] = ""


@given(parsers.parse('no pubrules can move its pins, since "{why}"'))
def none_can_since(wave, why):
    wave["env"] |= {"PUBRULES": "", "LACKS": why}


@given(parsers.parse('GitHub doesn\'t answer "{call}"'))
def unanswered(wave, call):
    wave["env"]["UNANSWERED"] = call


@given("GitHub makes the pull request #7 without answering")
def made_unsaid(wave):
    wave["env"]["MADE_UNSAID"] = "1"


@given("the pull request merges before it can be closed")
def merges_first(wave):
    wave["env"]["MERGES_FIRST"] = "1"


@given(parsers.parse("GitHub fails to close the pull request {times:d} times"))
def close_fails(wave, times):
    wave["env"]["CLOSE_FAILS"] = str(times)


@given(parsers.parse("an earlier wave left the pull request #{number} open"))
def left_open(wave, number):
    (wave["tmp"] / "gh.log.open").write_text(f"{number}\n")


@given("an update was stopped after it opened #7")
def was_stopped(wave):
    left_open(wave, "7")
    (wave["tmp"] / "outcome.json").write_text(json.dumps({"repository": "o/r", "outcome": "late", "why": "its job stopped", "pr": "7"}))


@given("its answer says that #7 is still open")
def says_open(wave):
    path = wave["tmp"] / "outcome.json"
    said = json.loads(path.read_text())
    path.write_text(json.dumps({**said, "why": said["why"] + "; its pull request #7 is still open"}))


@given("an update that ended by itself, and a fork's pull request #9 on the same branch")
def ended(wave):
    left_open(wave, "9f")
    (wave["tmp"] / "outcome.json").write_text(json.dumps({"repository": "o/r", "outcome": "nothing", "why": "", "pr": ""}))


@when("what it left open is closed", target_fixture="ran")
def close_left(wave):
    ran = _run(wave, GITHUB / "nightly" / "wave-close.sh")
    assert ran["code"] == 0, ran["out"]
    return ran | {"outcome": json.loads((wave["tmp"] / "outcome.json").read_text())}


@then("its merge commit is the pull request's")
def its_merge(ran):
    assert ran["outcome"]["merge"] == "abc123" and ran["outcome"]["head"]


@then(parsers.parse("closing was tried {times:d} times"))
def tried(ran, times):
    assert ran["gh"].count("gh pr close 7") == times


@then(parsers.parse("CI is waited for {minutes:d} minutes"))
def waited(ran, minutes):
    slept = ran["night"]["tmp"] / "slept"
    assert (sum(map(int, slept.read_text().split())) if slept.exists() else 0) == minutes * 60


@when("the wave updates the repository", target_fixture="ran")
def updates(wave):
    clone = str(wave["clone"])
    wave["env"]["SHA"] = subprocess.run(["git", "-C", clone, "rev-parse", "main"], capture_output=True, text=True, check=True).stdout.strip()
    ran = _run(wave, WAVE)
    assert ran["code"] == 0, ran["out"]
    ran["outcome"] = json.loads((wave["tmp"] / "outcome.json").read_text())
    return ran


@then('the outcome is "merged", with the commit made and the merge')
def merged(ran):
    def rev(name):
        return subprocess.run(["git", "-C", str(ran["night"]["clone"]), "rev-parse", name], capture_output=True, text=True,
                              check=True).stdout.strip()
    assert ran["outcome"] == {
        "repository": "o/r", "outcome": "merged", "why": "", "pr": "7", "head": rev("origin/pubrules-wave"),
        "merge": rev("origin/main"),  # the stand-in's answer
        "moved": ["tests/requirements.txt: one 1.0.0 -> 1.1.0"], "outside": ["parse 1.0 -> 1.1"], "waived": [],
        "no_wheel": []}
    assert not (ran["night"]["tmp"] / "gh.log.key-seen").exists()


@then('the outcome is "late", and its reason is only "its job stopped"')
def only_stopped(ran):
    assert (ran["outcome"]["outcome"], ran["outcome"]["why"]) == ("late", "its job stopped")


@then(parsers.re(r'the outcome is "(?P<outcome>\w+)", saying "(?P<why>[^"]*)"$'))
def outcome_says(ran, outcome, why):
    assert ran["outcome"]["outcome"] == outcome and why in ran["outcome"]["why"], ran["outcome"]


@then("no pull request is made")
def none_made(ran):
    assert "gh pr create" not in ran["gh"], ran["gh"]


@then("no pull request is closed")
def none_closed(ran):
    assert "gh pr close" not in ran["gh"], ran["gh"]


@then(parsers.parse("the pull request #{number:d} is closed for the wave"))
def closed(ran, number):
    assert f"gh pr close {number} --repo o/r --delete-branch --comment Closed by release wave w1" in ran["gh"], ran["gh"]


@given(parsers.re(r'the repository runs pubrules "(?P<version>[^"]*)"'))
def runs(tmp_path, version):
    (tmp_path / "tests").mkdir()
    if version:
        (tmp_path / "tests" / "requirements-pubrules.txt").write_text(f"# managed\npubrules=={version}\n")


@when(parsers.parse("I ask which pubrules moves its pins, the wave having released '{versions}'"), target_fixture="answer")
def which(tmp_path, versions):
    (tmp_path / "versions.json").write_text(versions)
    return subprocess.run([str(GITHUB / "nightly" / "wave-pubrules.sh"), "versions.json"], cwd=tmp_path, check=True,
                          capture_output=True, text=True).stdout.strip()


@then(parsers.re(r'it answers "(?P<version>[^"]*)"'))
def answers(answer, version):
    assert answer == version


# --- The report ------------------------------------------------------------------------

CURL = """#!/usr/bin/env bash
if [[ "$*" == *audience=* ]]; then echo '{"value": "identity"}'; exit 0; fi
n=$(( $(cat tries 2>/dev/null || echo 0) + 1 )); echo $n > tries
cat > posted.json; echo "$*" > asked
if [ "${ENGINE_DOWN:-0}" -ge "$n" ]; then printf 503; exit 0; fi
echo '{"error": "no"}' > answer.json
printf '%s' "${ENGINE_CODE:-200}"
"""


@pytest.fixture
def report(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, text in (("curl", CURL), ("sleep", "#!/bin/sh\n")):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    import os  # noqa: PLC0415
    return {"tmp": tmp_path, "env": {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "WAVE": "w1", "TIER": "2",
                                     "ENGINE": "https://engine.example", "ACTIONS_ID_TOKEN_REQUEST_URL": "https://id.example/?a=1",
                                     "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "t", "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")}}


@given(parsers.parse('the outcome of "{one}" is merged, and "{two}" left none'))
def outcomes(report, one, two):
    folder = report["tmp"] / "outcomes" / "outcome-a"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text(json.dumps({"repository": one, "outcome": "merged", "why": "", "head": "a" * 40, "merge": "b" * 40,
                                               "pr": "7", "moved": ["x 1 -> 2"], "outside": [], "extra": "dropped"}))
    report["env"]["UPDATES"] = json.dumps([{"repository": r, "sha": "c" * 40} for r in (one, two)])


@given("it is the only artifact, so it has no folder")
def flat(report):
    folder = report["tmp"] / "outcomes" / "outcome-a"
    (folder / "a.json").rename(folder.parent / "a.json")
    folder.rmdir()


@given(parsers.parse('the job of "o/a" also answers for "o/b", and its reason starts a line with "::error::"'))
def for_another(report):
    folder = report["tmp"] / "outcomes" / "outcome-a"
    (folder / "b.json").write_text(json.dumps({"repository": "o/b", "outcome": "merged"}))
    said = json.loads((folder / "a.json").read_text())
    (folder / "a.json").write_text(json.dumps({**said, "moved": ["x 1 -> 2"], "why": "\n::error::no"}))


@then('no line of the report starts with "::error::"')
def no_command(reported):
    assert not [ln for ln in reported.stdout.splitlines() if ln.startswith("::error::")] and "::error::no" in reported.stdout


@given("the engine does not answer at first")
def down(report):
    report["env"]["ENGINE_DOWN"] = "2"


@given("the engine refuses the updates")
def refused(report):
    report["env"]["ENGINE_CODE"] = "409"


@when("the wave's updates are reported", target_fixture="reported")
def reported(report):
    return subprocess.run([str(GITHUB / "nightly" / "wave-report.sh"), "outcomes"], cwd=report["tmp"], env=report["env"],
                          capture_output=True, text=True, check=False)


@then(parsers.parse('the engine is told "{one}" is "{first}" and "{two}" is "{second}"'))
def told(report, reported, one, first, two, second):
    assert reported.returncode == 0, reported.stdout + reported.stderr
    posted = json.loads((report["tmp"] / "posted.json").read_text())
    assert posted["tier"] == 2
    assert posted["updates"] == [
        {"repository": one, "outcome": first, "why": posted["updates"][0]["why"], "head": "a" * 40, "merge": "b" * 40, "pr": "7", "moved": ["x 1 -> 2"], "outside": [], "waived": [], "no_wheel": []},
        {"repository": two, "outcome": second, "why": "its job stopped without an answer", "head": "", "merge": "", "pr": "",
         "moved": [], "outside": [], "waived": [], "no_wheel": []}]
    assert "https://engine.example/whole-waves/w1/updates" in (report["tmp"] / "asked").read_text()


@then(parsers.parse('the report fails, saying "{text}"'))
def report_fails(reported, text):
    assert reported.returncode == 1 and text in reported.stdout, reported.stdout + reported.stderr


# --- The workflow ------------------------------------------------------------------------


@then(parsers.parse('only its job "{name}" may ask for an identity'))
def identity(workflow, name):
    jobs = workflow["data"]["jobs"]
    assert "id-token" not in workflow["data"]["permissions"]
    assert [n for n, job in jobs.items() if "id-token" in job.get("permissions", {})] == [name]


@then("that job clones no repository but pubfleet and takes no secret")
def report_job(workflow):
    job = workflow["data"]["jobs"]["report"]
    checkouts = [s["with"] for s in job["steps"] if "actions/checkout" in s.get("uses", "")]
    assert [c["repository"] for c in checkouts] == ["${{ env.PUBFLEET }}"] and "secrets." not in json.dumps(job)
    assert not any("git clone" in s.get("run", "") for s in job["steps"])


@then("its token for a repository is for that repository alone")
def token_alone(workflow):
    app = next(s for s in workflow["data"]["jobs"]["update"]["steps"] if s.get("id") == "app")
    assert app["with"]["repositories"] == "${{ steps.where.outputs.name }}"


@then("a job that is stopped still closes what it left open, with a token of its own")
def closes_always(workflow):
    steps = workflow["data"]["jobs"]["update"]["steps"]
    [close] = [s for s in steps if "wave-close.sh" in s.get("run", "")]
    maker = next(s for s in steps if s.get("id") == "closer")
    assert "always()" in close["if"] and "always()" in maker["if"] and "steps.closer.outputs.token" in close["env"]["GH_TOKEN"]
    limits = [s.get("timeout-minutes", 0) for s in steps]
    assert sum(limits) < workflow["data"]["jobs"]["update"]["timeout-minutes"] < 90
