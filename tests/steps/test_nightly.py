"""Steps for the nightly's loop across repositories: nightly.yml, the script
it runs in each checkout (`pubrules nightly` makes the commits there), and
install.sh and pubrel-version.sh, which choose what it installs."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from integrations.calls import find_program
from pubtest.steps.programs import run_command
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("nightly.feature")

GITHUB = Path(__file__).resolve().parents[2] / ".github"
SCRIPT = GITHUB / "nightly" / "update.sh"
SECURITY = GITHUB / "nightly" / "security.sh"
UPDATE = GITHUB / "nightly" / "update.sh"
MAKES = {SECURITY: GITHUB / "nightly" / "security-make.sh", UPDATE: GITHUB / "nightly" / "update-make.sh"}
NOW = 1798617600  # 30 December 2026, 08:00 UTC: when the message scenarios are written


@when(parsers.parse('I parse the workflow "{name}"'), target_fixture="workflow")
def parse(name):
    text = (GITHUB / "workflows" / name).read_text()
    return {"text": text, "data": yaml.safe_load(text), "script": SCRIPT.read_text(),
            "security": SECURITY.read_text()}


@then("it runs by hand and when called, with no schedule of its own")
def scheduled(workflow):
    on = workflow["data"][True]
    assert "workflow_dispatch" in on and "workflow_call" in on
    assert "schedule" not in on


@then("its scripts merge only at a commit they name, and never turn on auto-merge")
def merges_as_tested(workflow):
    lib = (GITHUB / "nightly" / "lib.sh").read_text()
    for text in (workflow["text"], workflow["script"], workflow["security"], lib):
        assert not re.search(r"gh pr merge|--auto\b|uses: \S*automerge|enablePullRequestAutoMerge|mergePullRequest", text)
    assert lib.count("/merge") == 1 and '/pulls/$pr/merge" -f merge_method=merge -f sha="$head"' in lib


@then("its script updates an open pull request before opening one")
def updates_open(workflow):
    script = workflow["script"]
    assert script.index("gh pr list") < script.index("gh pr edit") < script.index("gh pr create")
    assert "--force origin" in script


@then("its script re-tests the pins alone when CI fails")
def retests(workflow):
    script = workflow["script"]
    assert '"$alone:refs/heads/$branch"' in script
    assert script.index('wait_ci "$head"') < script.index('wait_ci "$alone"')


def _workflow(name):
    return yaml.safe_load((GITHUB / "workflows" / name).read_text())


def _steps(workflow):
    """The steps of the job that holds the App's key, which is not the parsed workflow's own."""
    return _land_steps()


def _land_steps():
    return _workflow("nightly-land.yml")["jobs"]["land"]["steps"]


def _make_steps():
    return _workflow("nightly-make.yml")["jobs"]["make"]["steps"]


@then("each repository's token comes from the Sustenaut nightly app, for that repository alone")
def app_token(workflow):
    app = next(s for s in _steps(workflow) if s.get("id") == "app")
    assert re.fullmatch(r"actions/create-github-app-token@[0-9a-f]{40}", app["uses"])
    handed = workflow["data"]["jobs"]["update"]["secrets"]
    assert handed == {"client-id": "${{ secrets.client-id || vars.NIGHTLY_APP_CLIENT_ID }}",
                      "app-key": "${{ secrets.app-key || secrets.NIGHTLY_APP_KEY }}"}
    given = app["with"]
    assert given["client-id"] == "${{ env.CLIENT_ID }}"
    assert "app-id" not in given
    assert given["private-key"] == "${{ secrets.app-key }}"
    assert given["owner"] == "${{ steps.where.outputs.owner }}"
    assert given["repositories"] == "${{ steps.where.outputs.name }}"
    # Each script that waits can mint the next token.
    for script, token in (("security.sh", "app"), ("update.sh", "app"), ("deploys.sh", "app-deploys")):
        step = next(s for s in _steps(workflow) if script in s.get("run", ""))
        assert step["env"]["APP_KEY"] == given["private-key"], script
        assert step["env"]["GH_TOKEN"] == f"${{{{ steps.{token}.outputs.token }}}}", script


@then("the token may write only contents, pull requests and workflows, and read actions")
def app_permissions(workflow):
    def asked(id_):
        given = next(s for s in _steps(workflow) if s.get("id") == id_)["with"]
        assert given["repositories"] == "${{ steps.where.outputs.name }}"
        return {k: v for k, v in given.items() if k.startswith("permission-")}

    write = {"permission-contents": "write", "permission-pull-requests": "write",
             "permission-workflows": "write", "permission-actions": "read"}
    assert asked("app") == write
    assert asked("app-deploys") == {"permission-contents": "read", "permission-actions": "read"}


@then("without the app it only reports, with a warning")
def no_app(workflow):
    jobs = workflow["data"]["jobs"]
    asked = next(s for s in jobs["report"]["steps"] if s.get("id") == "app")
    assert "::warning::No client-id or NIGHTLY_APP_CLIENT_ID" in asked["run"]
    for job in ("update", "issues", "message"):
        assert "needs.report.outputs.app == 'true'" in jobs[job]["if"], job
    everything = "".join(f.read_text() for f in GITHUB.rglob("*") if f.is_file())
    assert "BUMP_TOKEN" not in everything


@then(parsers.parse('it can be called with the input "{name}" and the secrets "{secrets}"'))
def called(workflow, name, secrets):
    call = workflow["data"][True]["workflow_call"]
    assert call["inputs"][name]["required"] is True
    assert set(call["secrets"]) == set(secrets.split(", "))


@then("run by hand it takes the same repos input")
def by_hand_repos(workflow):
    dispatch = workflow["data"][True]["workflow_dispatch"]["inputs"]
    assert dispatch["repos"]["required"] is True
    report = next(s for s in workflow["data"]["jobs"]["report"]["steps"] if s.get("id") == "report")
    assert "governed.json" not in report["run"]


@then("a repository it can't read for the report doesn't stop the others")
def private_report(workflow):
    report = next(s for s in workflow["data"]["jobs"]["report"]["steps"] if s.get("id") == "report")
    assert "can't be read for the report" in report["run"]
    assert 'if [ -n "$(ls repos)" ]' in report["run"]


@then("only what the repos input governs gets a pull request")
def only_governed(workflow):
    report = next(s for s in workflow["data"]["jobs"]["report"]["steps"] if s.get("id") == "report")
    assert "select(.govern)" in report["run"]
    assert report["env"]["REPOS"] == "${{ inputs.repos }}"
    update = workflow["data"]["jobs"]["update"]
    assert update["if"].startswith("needs.report.outputs.repos != '[]'")
    assert update["strategy"]["matrix"]["repo"] == "${{ fromJSON(needs.report.outputs.repos) }}"


@then("it takes pubfleet's script and wheel from the same latest release, whichever repository calls it")
def same_release(workflow):
    assert workflow["data"]["env"]["PUBFLEET"] == "${{ inputs.pubfleet || github.repository }}"
    assert workflow["data"]["jobs"]["update"]["with"]["tag"] == "${{ needs.report.outputs.tag }}"
    for steps, tag in ((workflow["data"]["jobs"]["report"]["steps"], "${{ steps.wheel.outputs.tag }}"),
                       (_make_steps(), "${{ inputs.tag }}"), (_land_steps(), "${{ inputs.tag }}")):
        checkout = next(s for s in steps if s.get("with", {}).get("path") == "pubfleet")
        assert checkout["with"]["repository"] == "${{ env.PUBFLEET }}"
        assert checkout["with"]["ref"] == tag
        assert any("pubfleet/.github/nightly/install.sh" in s.get("run", "") for s in steps)
    for name in ("nightly-make.yml", "nightly-land.yml", "nightly-repository.yml"):
        assert "github.repository }}" not in (GITHUB / "workflows" / name).read_text(), name


@then("the pubrules it installs is install.sh's choice, unless the pubrules input names one")
def pubrules_input(workflow):
    on = workflow["data"][True]
    for trigger in ("workflow_call", "workflow_dispatch"):
        assert on[trigger]["inputs"]["pubrules"]["default"] == ""
    assert workflow["data"]["env"]["PUBRULES_TAG"] == "${{ inputs.pubrules }}"
    assert "releases/download" not in "".join(
        s.get("run", "") for job in workflow["data"]["jobs"].values() for s in job.get("steps", [])
        if "pubrules-" in s.get("run", ""))


# Which pubrel the nightly takes, against pubtest's fake "crates" service.

@when(parsers.parse('I ask which pubrel to use for the release "{tag}"'))
def ask_pubrel(pubtest_ctx, monkeypatch, tag):
    monkeypatch.setenv("CRATES_API", os.environ["CRATES_URL"])
    run_command(pubtest_ctx, f"{GITHUB / 'nightly' / 'pubrel-version.sh'} {tag}", None)


@then("it chooses pubrel with pubrel-version.sh, and installs that version")
def chooses(workflow):
    steps = _make_steps()
    latest = next(s for s in workflow["data"]["jobs"]["report"]["steps"] if s.get("id") == "latest")
    assert 'pubrel=$(pubfleet/.github/nightly/pubrel-version.sh "$tag")' in latest["run"]
    install = next(s for s in steps if "cargo install --locked pubrel" in s.get("run", ""))
    assert install["env"]["PUBREL"] == "${{ inputs.pubrel }}"
    assert workflow["data"]["jobs"]["update"]["with"]["pubrel"] == "${{ needs.report.outputs.pubrel }}"


@given(parsers.parse("GitHub fails the first {count:d} questions of the night"), target_fixture="asking")
def github_fails_first(tmp_path, count):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gh").write_text(
        f'#!/usr/bin/env bash\necho asked >> "{tmp_path}/asked"\n'
        f'(( $(wc -l < "{tmp_path}/asked") > {count} )) || exit 1\necho "v1.2.3 of $4"\n')
    (bin_ / "sleep").write_text("#!/bin/sh\n")
    version = tmp_path / "pubfleet" / ".github" / "nightly" / "pubrel-version.sh"
    version.parent.mkdir(parents=True)
    version.write_text('#!/bin/sh\necho "${1#v}"\n')
    for stand_in in (bin_ / "gh", bin_ / "sleep", version):
        stand_in.chmod(0o755)
    return tmp_path


@when("the report job finds the night's releases", target_fixture="found")
def finds_releases(asking):
    report = yaml.safe_load((GITHUB / "workflows" / "nightly.yml").read_text())["jobs"]["report"]["steps"]
    run = next(s["run"] for s in report if s.get("id") == "latest")
    (asking / "output").touch()
    done = subprocess.run(["bash", "-e", "-c", run], cwd=asking, capture_output=True, text=True, env={
        **os.environ, "PATH": f"{asking / 'bin'}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(asking / "output")})
    return done.returncode, (asking / "output").read_text()


@then("every repository gets the releases GitHub then names")
def releases_found(found):
    assert found == (0, "pubdeploy=v1.2.3 of Sustenaut/pubdeploy\npubrel=1.2.3 of Sustenaut/pubrel\n"), found


@then("the report job fails and names no release")
def no_releases(found):
    assert found[0] != 0 and found[1] == "", found


@when("I read the nightly's update script", target_fixture="script")
def update_script():
    return MAKES[UPDATE].read_text()


@then("it runs not-backwards.sh before pubrules nightly")
def guard_first(script):
    assert script.index("/not-backwards.sh") < script.index("$(pubrules nightly")


@then("its cycles job runs pubfleet cycles on the repos input")
def cycles_job(workflow):
    steps = workflow["data"]["jobs"]["cycles"]["steps"]
    run = next(s for s in steps if "pubfleet cycles" in s.get("run", ""))
    assert "pubfleet cycles --repos repos.json" in run["run"]
    assert run["env"]["REPOS"] == "${{ inputs.repos }}"
    assert any("pubfleet/.github/nightly/install.sh" in s.get("run", "") for s in steps)


@then("the cycles job reads with the nightly app's token for the owner, contents read only")
def cycles_token(workflow):
    steps = workflow["data"]["jobs"]["cycles"]["steps"]
    app = next(s for s in steps if s.get("id") == "app")
    permissions = {k: v for k, v in app["with"].items() if k.startswith("permission-")}
    assert permissions == {"permission-contents": "read"}
    assert "repositories" not in app["with"]
    assert app["with"]["owner"] == "${{ steps.owner.outputs.owner }}"


@then("the update job does not wait for the cycles job")
def update_apart(workflow):
    needs = workflow["data"]["jobs"]["update"]["needs"]
    assert "cycles" not in ([needs] if isinstance(needs, str) else needs)


# --- The security pass (security.sh), run against a real git remote, with
# pubrules, gh and sleep standing in ----------------------------------------------

FAKE_PUBRULES = """#!/usr/bin/env bash
# record: write a change row named by the clock, as pubrel does, when $ROWS is set.
if [ "$1" = "record" ]; then
  [ "$2 $3 ${PUBRULES_ANY_VERSION:-}" = "--category security 1" ] || exit 2
  if [ -n "${RECORD_FAILS:-}" ]; then echo "pubrel check: $RECORD_FAILS" >&2; exit 1; fi
  if [ -n "${ROWS:-}" ]; then
    mkdir -p unreleased && printf '{"category": "security", "text": "%s"}' "$4" > "unreleased/$(date +%s%N).json"
  fi
  exit 0
fi
# nightly: one commit per word of $NIGHTLY (a file named by it), the body, and the
# commits' names as its last line, as pubrules nightly prints them.
if [ "$1" = "nightly" ]; then
  made=""
  for c in ${NIGHTLY:-}; do
    echo "$c" > "$c.txt" && git add -A && git -c user.name=t -c user.email=t@example.org commit -q -m "$c"
    made="$made $c"
  done
  echo "Tonight's updates." > "$5"
  echo "${made# }"
  exit 0
fi
exit 2
"""

# pubfleet as it is, except `nightly-causes`, which says $CAUSES of a commit and $NO_VERSIONS of
# none, and `heal floors`: raise what $MOVE names (a line of Cargo.lock), print the
# report, and write $HEALED, what was repaired and left by cause, to --out.
FAKE_PUBFLEET = f"""#!/usr/bin/env bash
if [ "$1" = "nightly-causes" ]; then
  echo "$*" >> "$GH_LOG.causes"
  if [[ "$*" == *"--commit  "* ]]; then echo "${{NO_VERSIONS:-[]}}"; else echo "${{CAUSES:-[]}}"; fi
  exit 0
fi
if [ "$1 $2" != "heal floors" ]; then exec "{Path(sys.executable).parent}/pubfleet" "$@"; fi
""" + """echo "$*" >> "$GH_LOG.heals"
for last; do :; done
if [ -n "${HEALED:-}" ]; then printf '%s' "$HEALED" > "$last"; fi
if [ -n "${MOVE:-}" ]; then printf '%s\\n' "$MOVE" >> Cargo.lock; fi
if [ -n "${COPIES:-}" ]; then echo '{"floors": ["new"]}' > floors.json; fi
printf '%s' "${REPORT:-}"
"""

FAKE_GH = """#!/usr/bin/env bash
# Logs each call; answers pr list from $OPEN_PR (\"number createdAt\"; the
# bumps' from $OPEN_NIGHTLY), pr create
# with a URL, pr view with $PR_BODY, and run list with one green run. Notes the clock and
# the token of each call made with $GH_TOKEN, and mints token-<the clock> for the App.
echo "gh $*" >> "$GH_LOG"
if [[ "$*" == *"Authorization: Bearer"* ]]; then
  if [[ "$2" == */installation ]]; then echo 42; exit 0; fi
  if [ -n "${NO_MINT:-}" ]; then echo "HTTP 500" >&2; exit 1; fi
  cat >> "$GH_LOG.minted"
  echo "token-$(date +%s)"
  exit 0
fi
echo "$(date +%s) $GH_TOKEN" >> "$GH_LOG.tokens"
case "$1 $2" in
  "pr list")
    if [[ "$*" == *pubrules-nightly* ]]; then echo "${OPEN_NIGHTLY:-}"
    elif [ -n "${OPEN_PR:-}" ]; then echo "$OPEN_PR"; fi ;;
  "pr create") echo "https://github.com/$REPO/pull/7" ;;
  # A long answer after the body, like a busy real gh: a reader that stops at the
  # match leaves gh writing into a closed pipe. Asked for its id, the node id.
  "pr view")
    if [[ "$*" == *"--json id"* ]]; then echo "PR_node7"; exit 0; fi
    echo "${PR_BODY:-}"; head -c 1000000 /dev/zero | tr '\\0' x; echo ;;
  # The branch rules of main ($MERGE_QUEUE false: none), and the queue ($QUEUE_REFUSED).
  "api repos/$REPO/rules/branches/main") echo "${MERGE_QUEUE:-true}" ;;
  # The queue's look at a pull request ($QUEUE_LOOK, else merged as main's tip), or an enqueue.
  "api graphql")
    if [[ "$*" == *isInMergeQueue* ]]; then
      if [ -n "${QUEUE_LOOK:-}" ]; then echo "$QUEUE_LOOK "; else echo "MERGED false $(git rev-parse origin/main)"; fi
      exit 0
    fi
    if [ -n "${QUEUE_REFUSED:-}" ]; then echo "GraphQL: refused" >&2; exit 1; fi
    echo '{"data": {}}' ;;
  "api -X")
    if [ -n "${MERGE_REFUSED:-}" ]; then echo "HTTP 405" >&2; exit 1; fi
    git rev-parse origin/main ;;
  # Green, unless $DEPS_FAIL and the commit carries the updates, or $FLOOR_NEEDED
  # and the commit's Cargo.lock is below the floor (audit would fail).
  "run list")
    sha=$(sed -n 's/.*--commit \\([^ ]*\\).*/\\1/p' <<<"$*")
    if [[ "$*" == *url,workflowName* ]]; then  # deploys.sh's look at main
      echo "[{\\"status\\": \\"completed\\", \\"conclusion\\": \\"success\\", \\"url\\": \\"u-ci\\", \\"workflowName\\": \\"ci\\"},
        {\\"status\\": \\"${DEPLOY_STATUS:-completed}\\", \\"conclusion\\": \\"${DEPLOY:-success}\\", \\"url\\": \\"u-deploy\\", \\"workflowName\\": \\"deploy\\"}
        ${IMAGE_RUN:+, $IMAGE_RUN}]"
      exit 0
    fi
    if [ -n "${CI_MINUTES:-}" ] && [ "$(awk '{s += $1} END {print s}' "$SLEPT")" -lt $((CI_MINUTES * 60)) ]; then
      echo '[{"status": "in_progress", "conclusion": "", "url": "u-ci", "workflowName": "ci"}]'; exit 0
    fi
    conclusion=${CI_RESULT:-success}
    if [ -n "${DEPS_FAIL:-}" ] && git cat-file -e "$sha:deps.txt" 2>/dev/null; then conclusion=failure; fi
    if [ -n "${FLOOR_NEEDED:-}" ] && ! git show "$sha:Cargo.lock" | grep -q serde_json; then conclusion=failure; fi
    echo "[{\\"status\\": \\"completed\\", \\"conclusion\\": \\"$conclusion\\", \\"url\\": \\"u-$conclusion\\", \\"workflowName\\": \\"ci\\"}
      ${REPORT_RUN:+, $REPORT_RUN}]" ;;
esac
"""


# A sleep that only notes how long, and a clock that has moved by what was slept.
FAKE_SLEEP = """#!/bin/sh
echo "$1" >> "$SLEPT"
"""
FAKE_DATE = """#!/bin/sh
PATH=${PATH#*:}
if [ "$*" != "+%s" ] || [ ! -s "$SLEPT" ]; then exec date "$@"; fi
echo $(( $(date +%s) + $(awk '{s += $1} END {print s}' "$SLEPT") ))
"""


def _make(night, script):
    """What the job before hands over: the other half of `script`, in a clone and with an environment
    of its own, and then whatever the scenario does to it (night["tamper"])."""
    made = night["tmp"] / "made"
    shutil.rmtree(made, ignore_errors=True)
    subprocess.run(["git", "clone", "-q", str(night["tmp"] / "remote.git"), str(made)], check=True)
    handover = Path(night["env"]["HANDOVER"])
    handover.unlink(missing_ok=True)
    env = {k: v for k, v in night["env"].items() if k not in {"APP_KEY", "CLIENT_ID", "TOLD", "MERGED_FILE"}}
    done = subprocess.run([str(MAKES[script])], cwd=made, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    if "tamper" in night:
        handed = json.loads(handover.read_text())
        night["tamper"](handed, made)
        handover.write_text(json.dumps(handed))
    if night.get("nothing"):
        handover.unlink()
    return done.stdout + done.stderr


def _run(night, script):
    said = _make(night, script) if script in MAKES and "HANDOVER" in night["env"] else ""
    result = subprocess.run([str(script)], cwd=night["clone"], env=night["env"],  # noqa: PLW1510 - its code is the result
                            capture_output=True, text=True, timeout=60)

    def text(name):
        return (night["tmp"] / name).read_text() if (night["tmp"] / name).exists() else ""

    return {"code": result.returncode, "out": said + result.stdout + result.stderr, "gh": text("gh.log"),
            "summary": text("summary.md"), "told": [json.loads(ln) for ln in text("told.jsonl").splitlines()],
            "merged": text("merged").strip(), "night": night}


@pytest.fixture
def night(tmp_path, monkeypatch):
    # The scripts push to a repository in the scratch directory: the real git, not a recording's stand-in.
    monkeypatch.setenv("PATH", find_program("git", os.environ["PATH"])[1])
    remote = tmp_path / "remote.git"
    clone = tmp_path / "clone"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, text in (("pubrules", FAKE_PUBRULES), ("pubfleet", FAKE_PUBFLEET), ("gh", FAKE_GH), ("sleep", FAKE_SLEEP), ("date", FAKE_DATE)):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
    (clone / "Cargo.lock").write_text("version = 4\n")
    (tmp_path / "floors.json").write_text("{}")
    subprocess.run([*git, "-C", str(clone), "checkout", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "-C", str(clone), "add", "-A"], check=True)
    subprocess.run([*git, "-C", str(clone), "commit", "-q", "-m", "first"], check=True)
    subprocess.run([*git, "-C", str(clone), "push", "-q", "origin", "main"], check=True)
    env = {**os.environ, "PATH": f"{bin_}:{Path(sys.executable).parent}:{os.environ['PATH']}",  # with this pubfleet
           "REPO": "o/r", "GH_TOKEN": "t",
           "GH_LOG": str(tmp_path / "gh.log"), "SLEPT": str(tmp_path / "slept"), "FLOORS": str(tmp_path / "floors.json"),
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"), "TOLD": str(tmp_path / "told.jsonl"),
           "MERGED_FILE": str(tmp_path / "merged"), "HANDOVER": str(tmp_path / "handover.json"),
           "NIGHTLY_RESULT": str(tmp_path / "result.json"), "MOVE": "", "REPORT": ""}
    return {"clone": clone, "env": env, "tmp": tmp_path}


@given(parsers.parse('pubrules floors apply raises a copy, reporting "{line}"'))
def raises(night, line):
    night["env"].update(MOVE='[[package]] name = "serde_json" version = "1.0.157"', REPORT=line + "\n")


@given(parsers.re(r"pubrules floors apply (only|also) copies (?P<which>the|a newer) floors file"))
def copies(night, which):
    night["env"]["COPIES"] = "1"
    if which == "a newer":
        (night["clone"] / "floors.json").write_text('{"floors": []}\n')
        git = ["git", "-C", str(night["clone"]), "-c", "user.name=t", "-c", "user.email=t@example.org"]
        for command in (["add", "-A"], ["commit", "-q", "-m", "floors"], ["push", "-q", "origin", "main"]):
            subprocess.run([*git, *command], check=True)


@given(parsers.parse('the run\'s passes are "{passes}"'))
def passes_are(night, passes):
    night["env"]["PASSES"] = passes


@then(parsers.parse('it opens no pull request, and says "{text}"'))
def opens_none(ran, text):
    assert ran["code"] == 0, ran["out"]
    assert "gh pr create" not in ran["gh"] and text in ran["summary"], (ran["gh"], ran["summary"])


@given(parsers.parse('pubrules floors apply leaves a copy, reporting "{line}"'))
def leaves(night, line):
    night["env"]["REPORT"] += line + "\n"


@given(parsers.parse("the security pull request #{number:d} has been open for {nights:d} nights"))
def open_for(night, number, nights):
    created = time.gmtime(time.time() - (nights - 1) * 86400 - 3600)
    night["env"]["OPEN_PR"] = f"{number} {time.strftime('%Y-%m-%dT%H:%M:%SZ', created)}"


@given(parsers.parse("last night's security pass opened #{number:d} with the same floors"))
def same_last_night(night, number):
    first = _run(night, SECURITY)
    assert first["code"] == 0, first["out"]
    log = night["tmp"] / "gh.log"
    create = next(ln for ln in log.read_text().splitlines() if ln.startswith("gh pr create"))
    night["env"]["PR_BODY"] = Path(create.split("--body-file ", 1)[1].strip()).read_text()
    night["env"]["OPEN_PR"] = f"{number} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3600))}"
    log.unlink()
    (night["tmp"] / "told.jsonl").unlink()


@given(parsers.parse("last night's update left #{number:d} open with the same updates"))
def same_updates(night, number):
    night["env"]["QUEUE_REFUSED"] = "1"  # so the first night leaves it open
    first = _run(night, UPDATE)
    del night["env"]["QUEUE_REFUSED"]
    assert first["code"] == 0, first["out"]
    create = next(ln for ln in first["gh"].splitlines() if ln.startswith("gh pr create"))
    night["env"]["PR_BODY"] = Path(create.split("--body-file ", 1)[1].strip()).read_text()
    night["env"]["OPEN_NIGHTLY"] = str(number)
    for name in ("gh.log", "told.jsonl", "summary.md"):
        (night["tmp"] / name).unlink()


def healed(night, key, cause, says, about, **more):
    block = json.loads(night["env"].get("HEALED", '{"repaired": [], "left": []}'))
    block[key].append({"cause": cause, "says": says, "about": about, "line": f"{about}: {says}", **more})
    night["env"]["HEALED"] = json.dumps(block)


@given(parsers.parse('a repair at "{mode}" raised "{about}", which was held because "{says}"'))
def repaired(night, mode, about, says):
    healed(night, "repaired", "floors/exact-override", says, about, repair="raise-override", mode=mode)


@given(parsers.parse('"{about}" is left for the cause "{cause}", "{says}"'))
def left_by_cause(night, about, cause, says):
    healed(night, "left", cause, says, about)


@given("CI fails")
def ci_fails(night):
    night["env"]["CI_RESULT"] = "failure"


@given(parsers.parse('its causes are "{causes}"'))
def causes_are(night, causes):
    night["env"]["CAUSES"] = json.dumps([{"cause": c, "says": "s", "about": ""} for c in causes.split(", ")])


@given("pubrules found no set of versions")
def found_no_versions(night):
    night["env"]["NO_VERSIONS"] = json.dumps([{"cause": "nightly/no-versions", "says": "s", "about": ""}])


@given("CI never ends")
def ci_never_ends(night):
    night["env"]["CI_MINUTES"] = "1000000"


@then(parsers.re(r"the line says (?P<how>only its cause|more than its causes)"))
def only_cause(ran, how):
    assert ran["told"][-1]["only_left"] is (how == "only its cause"), ran["told"]


@then("no cause is told")
def no_cause(ran):
    assert "left" not in ran["told"][-1], ran["told"]


@given(parsers.parse('CI\'s result is "{result}"'))
def ci_result(night, result):
    night["env"]["CI_RESULT"] = result


@then(parsers.re(r'what is told carries the cause "(?P<cause>[^"]+)" for "(?P<about>[^"]*)"'))
def told_cause(ran, cause, about):
    assert [(x["cause"], x["about"]) for x in ran["told"][-1]["left"]] == [(cause, about)], ran["told"]


@then("the pull request is not queued")
def not_queued(ran):
    assert "enqueuePullRequest" not in ran["gh"] and ran["told"][-1]["state"] == "person", ran


@then("the floors were raised with no repair on trial")
def no_trial(ran):
    assert " --no-trial " in (ran["night"]["tmp"] / "gh.log.heals").read_text()


@given("the repository releases a package with pubrel")
def releases(night):
    night["env"]["ROWS"] = "1"


@then(parsers.parse('that commit carries a "{category}" change row saying "{text}"'))
def row(ran, category, text):
    assert ran["code"] == 0, ran["out"]
    clone = ran["night"]["clone"]
    files = subprocess.run(["git", "-C", str(clone), "show", "--name-only", "--format=", "origin/pubrules-security"],
                           capture_output=True, text=True, check=True).stdout.split()
    rows = [f for f in files if f.startswith("unreleased/")]
    assert len(rows) == 1, files
    data = json.loads(subprocess.run(["git", "-C", str(clone), "show", f"origin/pubrules-security:{rows[0]}"],
                                     capture_output=True, text=True, check=True).stdout)
    assert data == {"category": category, "text": text}


@given(parsers.parse('pubrules record fails, saying "{why}"'))
def record_fails(night, why):
    night["env"]["RECORD_FAILS"] = why


@when("the security pass runs", target_fixture="ran")
def security_pass(night):
    return _run(night, SECURITY)


@then(parsers.parse('it opens the pull request "{title}" from the branch "{branch}"'))
def opened(ran, title, branch):
    assert ran["code"] == 0, ran["out"]
    assert f"gh pr create --repo o/r --head {branch} --base main --title {title}" in ran["gh"], ran["gh"]


@then(parsers.parse('the branch "{branch}" carries one commit on main, "{subject}"'))
def one_commit(ran, branch, subject):
    out = subprocess.run(["git", "-C", str(ran["night"]["clone"]), "log", "--format=%s", f"origin/main..origin/{branch}"],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    assert out[:2] == [subject, ""], out


@then(parsers.parse('its body lists "{text}" under "{heading}"'))
def body_lists(ran, text, heading):
    body = next(ln for ln in ran["gh"].splitlines() if ln.startswith("gh pr create"))
    path = body.split("--body-file ", 1)[1].strip()
    content = Path(path).read_text()
    assert f"## {heading}\n\n- {text}" in content or f"- {text}" in content.split(f"## {heading}", 1)[1], content


def _told(ran):
    return "\n".join(f"{line['state']}: {line['text']}" for line in ran["told"])


@then(parsers.parse('the message says "{text}"'))
def message_says(ran, text):
    assert text in _told(ran), (ran["told"], ran["out"])


@then(parsers.parse('the message does not say "{text}"'))
def message_not(ran, text):
    assert text not in _told(ran), ran["told"]


@then("nothing is told of the repository")
def nothing_told(ran):
    assert ran["code"] == 0 and ran["told"] == [], (ran["told"], ran["out"])


@then(parsers.parse('it edits #{number:d} instead of opening another'))
def edits(ran, number):
    assert ran["code"] == 0, ran["out"]
    assert f"gh pr edit {number} --repo o/r" in ran["gh"] and "gh pr create" not in ran["gh"], ran["gh"]


@then(parsers.parse('it closes #{number:d}, saying main is at or above every floor'))
def closes(ran, number):
    assert ran["code"] == 0, ran["out"]
    assert f"gh pr close {number} --repo o/r --delete-branch" in ran["gh"], ran["gh"]


@then("it neither pushes, edits nor tells, and says #7 already carries tonight's floors")
def quiet_repeat(ran):
    assert ran["code"] == 0, ran["out"]
    assert "gh pr edit" not in ran["gh"] and "gh pr create" not in ran["gh"], ran["gh"]
    assert ran["told"] == [], ran["told"]
    assert "already carries tonight's floors" in ran["summary"]


@then("the update script waits while the security pull request is open")
def bumps_wait(workflow):
    script = workflow["script"]
    assert "--head pubrules-security --state open" in script
    assert script.index("pubrules-security") < script.index("\ntake\n")


@then("the floors input is checked by pubfleet floors before the pass reads it")
def floors_input(workflow):
    for trigger in ("workflow_call", "workflow_dispatch"):
        assert "floors" in workflow["data"][True][trigger]["inputs"]
    step = next(s for s in _make_steps() if s.get("id") == "floors")
    assert 'pubfleet floors --check "$RUNNER_TEMP/floors.json"' in step["run"]


# --- The floors on top of the bumps (update.sh) ---------------------------------------

@given(parsers.parse('pubrules nightly makes the commits "{names}"'))
def nightly_makes(night, names):
    night["env"].update(NIGHTLY=names, PUBREL="0.9.2")


@given("pubrules nightly has nothing to update")
def nightly_nothing(night):
    night["env"].update(NIGHTLY="", PUBREL="0.9.2")


@given("CI fails with the dependency updates")
def deps_fail(night):
    night["env"]["DEPS_FAIL"] = "1"


@given("CI fails below the floor")
def floor_needed(night):
    night["env"]["FLOOR_NEEDED"] = "1"


@when("the update script runs", target_fixture="ran")
def update_runs(night):
    return _run(night, UPDATE)


@then(parsers.parse('the branch "{branch}" carries the commits "{subjects}" on main'))
def commits_on_main(ran, branch, subjects):
    assert ran["code"] == 0, ran["out"]
    out = subprocess.run(["git", "-C", str(ran["night"]["clone"]), "log", "--reverse", "--format=%s",
                          f"origin/main..origin/{branch}"], capture_output=True, text=True, check=True).stdout
    assert out.split("\n")[:-1] == subjects.split(", "), out


@then(parsers.parse('the floors commit carries a "{category}" change row'))
def floors_row(ran, category):
    clone = ran["night"]["clone"]
    files = subprocess.run(["git", "-C", str(clone), "show", "--name-only", "--format=", "origin/pubrules-nightly"],
                           capture_output=True, text=True, check=True).stdout.split()
    rows = [f for f in files if f.startswith("unreleased/")]
    assert len(rows) == 1, files
    assert json.loads(subprocess.run(["git", "-C", str(clone), "show", f"origin/pubrules-nightly:{rows[0]}"],
                                     capture_output=True, text=True, check=True).stdout)["category"] == category


@then(parsers.parse('the nightly pull request\'s body lists "{text}" under "{heading}"'))
def nightly_body(ran, text, heading):
    body_lists(ran, text, heading)


@then("no floors are applied and no pull request is made")
def no_floors_applied(ran):
    assert ran["code"] == 0, ran["out"]
    assert "gh pr create" not in ran["gh"], ran["gh"]
    assert "nothing to update" in ran["summary"], ran["summary"]


@then(parsers.parse('the edited body lists "{text}" under "{heading}" once'))
def edited_body(ran, text, heading):
    edit = next(ln for ln in ran["gh"].splitlines() if ln.startswith("gh pr edit"))
    content = Path(edit.split("--body-file ", 1)[1].strip()).read_text()
    assert content.count(f"## {heading}") == 1 and f"- {text}" in content.split(f"## {heading}", 1)[1], content


# --- Passes ------------------------------------------------------------------------------


def _run_of(name):
    data = yaml.safe_load((GITHUB / "workflows" / "nightly.yml").read_text())
    for job in data["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == name or name in step.get("run", ""):
                return step["run"]
    raise AssertionError(f"no step {name}")


@pytest.fixture
def repository_run():
    """One repository's run of nightly-repository.yml, as far as its jobs' conditions go."""
    return {"results": {}, "floors": "{}", "go": "true"}


def _expression(text, known):
    """A GitHub expression of this workflow's, evaluated: what `known` says of each name."""
    text = text.removeprefix("${{ ").removesuffix(" }}").replace("!cancelled()", "True")
    text = re.sub(r"[a-z]+(?:\.[a-z-]+)+", lambda m: repr(known(m[0])), text)
    return eval(text.replace("&&", " and ").replace("||", " or "), {"__builtins__": {}})  # noqa: S307 - our own workflow


@given("the security pass fails")
def security_fails(repository_run):
    repository_run["results"]["security"] = "failure"


@given("the security pass's first half fails")
def security_make_fails(repository_run):
    repository_run["results"].update({"security-make": "failure", "security": "failure"})


@given("its pull request is open")
def security_open(repository_run):
    repository_run["go"] = "false"


@given("no floors file is handed in")
def no_floors(repository_run):
    repository_run["floors"] = ""


@when(parsers.parse('a repository\'s jobs run with the passes "{passes}"'), target_fixture="ran_passes")
def repository_jobs(repository_run, passes):
    inputs = {"passes": passes, "floors": repository_run["floors"]}
    results, told = {}, {}

    def known(name):
        kind, *rest = name.split(".")
        if kind == "inputs":
            return inputs[rest[0]]
        job, what = rest[0], rest[1:]
        if what == ["result"]:
            return results[job]
        return f"{job}'s" if what[1] != "go" and results[job] != "skipped" else repository_run["go"] if results[job] != "skipped" else ""

    for name, job in _workflow("nightly-repository.yml")["jobs"].items():
        needs = [job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])
        condition = job.get("if", "True")
        blocked = "!cancelled()" not in condition and any(results[n] != "success" for n in needs)
        runs = not blocked and bool(_expression(condition, known))
        results[name] = repository_run["results"].get(name, "success") if runs else "skipped"
        if runs:
            told[name] = {k: _expression(v, known) for k, v in {**job.get("secrets", {}), **job.get("with", {})}.items()
                          if k in {"seal", "token", "waited", "last"} and isinstance(v, str)}
    return {"ran": [n for n, r in results.items() if r != "skipped"], "told": told}


@then(parsers.parse('it ran "{jobs}"'))
def ran_jobs(ran_passes, jobs):
    assert ran_passes["ran"] == ["open", *jobs.split()], ran_passes


@then(parsers.parse('the second half of the updates is told that the first {waited}'))
def told_waited(ran_passes, waited):
    assert ran_passes["told"]["updates"]["waited"] is (waited == "waited"), ran_passes


@then(parsers.parse('both halves of "{pass_}" have the seal that "{job}" minted'))
def same_seal(ran_passes, pass_, job):
    halves = [ran_passes["told"][name] for name in (f"{pass_}-make", pass_)]
    assert [h["seal"] for h in halves] == [f"{job}'s"] * 2 and halves[0]["token"] == f"{job}'s", ran_passes


@when(parsers.re(r'the passes check runs with the passes "(?P<passes>[^"]*)" and floors "(?P<floors>[^"]*)"'),
      target_fixture="checked")
def passes_check(tmp_path, passes, floors):
    summary = tmp_path / "summary"
    env = {**os.environ, "PASSES": passes, "FLOORS": floors, "GITHUB_STEP_SUMMARY": str(summary)}
    done = subprocess.run(["bash", "-e", "-c", _run_of("The passes asked for")], cwd=tmp_path, env=env,
                          capture_output=True, text=True, check=False)
    return {"code": done.returncode, "out": done.stdout + done.stderr}


@then("the check passes")
def check_passes(checked):
    assert checked["code"] == 0, checked


@then(parsers.parse('the check fails saying "{text}"'))
def check_fails(checked, text):
    assert checked["code"] != 0 and text in checked["out"], checked


@then(parsers.parse('the input "{name}" defaults to "{value}" by hand and when called'))
def input_default(workflow, name, value):
    on = workflow["data"][True]
    assert on["workflow_dispatch"]["inputs"][name]["default"] == value
    assert on["workflow_call"]["inputs"][name]["default"] == value
    assert workflow["data"]["env"]["PASSES"] == "${{ inputs.passes || 'all' }}"


@then(parsers.parse('the cycles job is skipped when the passes are "{passes}"'))
def cycles_skipped(workflow, passes):
    assert workflow["data"]["jobs"]["cycles"]["if"] == f"(inputs.passes || 'all') != '{passes}'"


# --- A green pull request handed on (lib.sh hand_on) ---------------------------------

def _commit(clone, message):
    git = ["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", message], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


@given("the repository releases a package and deploys on merge")
def releases_and_deploys(night):
    clone = night["clone"]
    (clone / "pubrules.json").write_text(json.dumps({"kind": "utility", "ci": {"release": {"pubrel": "0.10.0"}},
                                                     "deploy": {"providers": {}}}))
    (clone / "release.json").write_text(json.dumps({"name": "demo", "package": "pkg.demo"}))
    _commit(clone, "releases and deploys")


@given("the repository releases a package")
def releases_package(night):
    clone = night["clone"]
    (clone / "pubrules.json").write_text(json.dumps({"ci": {"release": {"pubrel": "0.10.0"}}}))
    (clone / "release.json").write_text(json.dumps({"name": "demo", "package": "pkg.demo"}))
    git = ["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "releases a package"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


@given(parsers.parse('the repository releases "{name}" by label'))
def releases_by_label(night, name):
    clone = night["clone"]
    (clone / "pubrules.json").write_text(json.dumps({"ci": {"release": {"uses": "local", "label": True}}}))
    (clone / "release.json").write_text(json.dumps({"name": name, "package": f"pkg.{name}"}))
    git = ["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "releases by label"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


@given("the state marks the repository to queue")
def marked_to_queue(night):
    night["env"]["QUEUE_MARKED"] = "true"


@given(parsers.parse('merging in the repository applies Terraform, with the state\'s automerge block "{block}"'))
def applies_terraform(night, block):
    workflows = night["clone"] / ".github" / "workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    (workflows / "infra.yml").write_text(
        "jobs:\n  apply:\n    uses: example-org/pubhost/.github/workflows/terraform.yml@v0.5.1\n")
    _commit(night["clone"], "terraform")
    night["env"]["AUTOMERGE"] = block


@given("pubfleet can't say what merges by itself")
def cannot_say(night):
    night["env"]["AUTOMERGE"] = "nonsense"


@given("main has no merge queue")
def no_queue(night):
    night["env"]["MERGE_QUEUE"] = "false"


@given("GitHub refuses to queue the pull request")
def queue_refused(night):
    night["env"]["QUEUE_REFUSED"] = "1"


def _head(ran, branch):
    return subprocess.run(["git", "-C", str(ran["night"]["clone"]), "rev-parse", f"origin/{branch}"],
                          capture_output=True, text=True, check=True).stdout.strip()


@then(parsers.parse('the pull request #{number:d} is queued in main\'s merge queue at the head of "{branch}"'))
def queued(ran, number, branch):
    assert ran["code"] == 0, ran["out"]
    assert ran["gh"].count("enqueuePullRequest") == 1, ran["gh"]
    assert "enqueuePullRequest(input: {pullRequestId: $id, expectedHeadOid: $head})" in ran["gh"], ran["gh"]
    assert f"-f id=PR_node{number}" in ran["gh"] and f"-f head={_head(ran, branch)}" in ran["gh"], ran["gh"]
    # Queued only after CI passed on that commit, and after any label.
    log = ran["gh"]
    assert log.rindex("run list") < log.index("enqueuePullRequest"), log
    if "--add-label" in log:
        assert log.index("--add-label") < log.index("enqueuePullRequest"), log


@then("no pull request is queued")
def not_queued(ran):
    assert ran["code"] == 0, ran["out"]
    assert "gh api graphql" not in ran["gh"], ran["gh"]


@then("no pull request is merged")
def not_merged(ran):
    assert "/merge " not in ran["gh"], ran["gh"]


@then(parsers.parse('the pull request #{number:d} is merged at the head of "{branch}"'))
def merged_at(ran, number, branch):
    call = f"gh api -X PUT repos/o/r/pulls/{number}/merge -f merge_method=merge -f sha={_head(ran, branch)}"
    assert call in ran["gh"] and ran["gh"].rindex("run list") < ran["gh"].index(call), ran["gh"]


@then(parsers.parse('the pull request #{number:d} is labelled "{label}"'))
def labelled(ran, number, label):
    assert f"gh pr edit {number} --repo o/r --add-label {label}" in ran["gh"], ran["gh"]


@then("no pull request is labelled")
def not_labelled(ran):
    assert "--add-label" not in ran["gh"], ran["gh"]


@then(parsers.parse('it succeeds with the warning "{text}"'))
def warned(ran, text):
    assert ran["code"] == 0, ran["out"]
    assert f"::warning::{text}" in ran["out"], ran["out"]


@given("the repository is a service")
def service(night):
    (night["clone"] / "pubrules.json").write_text(json.dumps({"kind": "service", "deploy": {"providers": []}}))
    _commit(night["clone"], "a service")


@given("GitHub refuses to merge the pull request")
def merge_refused(night):
    night["env"]["MERGE_REFUSED"] = "1"


@given(parsers.parse('the merge queue answers "{look}"'))
def queue_answers(night, look):
    night["env"]["QUEUE_LOOK"] = look


@given("CI fails on every commit")
def ci_fails(night):
    night["env"]["CI_RESULT"] = "failure"


@given(parsers.re(r'the report "(?P<name>[^"]+)" on every commit is (?P<status>in_progress|completed)(?: with (?P<conclusion>\w+))?$'))
def report_run(night, name, status, conclusion):
    night["env"]["REPORT_RUN"] = json.dumps({"workflowName": name, "status": status, "conclusion": conclusion or "", "url": "u-report"})


@given("main moved after the clone")
def main_moved(night):
    other = night["tmp"] / "other"
    subprocess.run(["git", "clone", "-q", str(night["tmp"] / "remote.git"), str(other)], check=True)
    (other / "new.txt").write_text("new\n")
    _commit(other, "moved")
    night["tip"] = subprocess.run(["git", "-C", str(other), "rev-parse", "HEAD"],
                                  capture_output=True, text=True, check=True).stdout.strip()


@given("the App's key is given")
def app_key(night):
    subprocess.run(["openssl", "genrsa", "-out", str(night["tmp"] / "key.pem"), "2048"], check=True, capture_output=True)
    night["env"] |= {"CLIENT_ID": "Iv1.app", "APP_KEY": (night["tmp"] / "key.pem").read_text()}


@given(parsers.parse("CI takes {minutes:d} minutes"))
def ci_takes(night, minutes):
    night["env"]["CI_MINUTES"] = str(minutes)


@given("GitHub mints no token")
def mints_none(night):
    night["env"]["NO_MINT"] = "1"


@then("every call after the first hour is made with a token less than an hour old")
def tokens_fresh(ran):
    calls = [line.split() for line in (ran["night"]["tmp"] / "gh.log.tokens").read_text().splitlines()]
    start = int(calls[0][0])
    late = [(int(at), token) for at, token in calls if int(at) - start >= 3600]
    assert late, calls
    assert all(token.startswith("token-") and at - int(token.removeprefix("token-")) < 3600 for at, token in late), late


@then(parsers.parse('each new token is for "{repo}" alone, with "{permissions}"'))
def token_scope(ran, repo, permissions):
    """What each mint asked for, by a JWT the App's key signed for its client id."""
    tmp = ran["night"]["tmp"]
    asked = [json.loads(line) for line in (tmp / "gh.log.minted").read_text().splitlines()]
    wanted = {"repositories": [repo.split("/")[1]], "permissions": dict(p.split(": ") for p in permissions.split(", "))}
    assert asked and all(a == wanted for a in asked), asked
    assert f"repos/{repo}/installation" in ran["gh"]
    public = tmp / "key.pub"
    subprocess.run(["openssl", "rsa", "-in", str(tmp / "key.pem"), "-pubout", "-out", str(public)],
                   check=True, capture_output=True)

    def raw(part):
        return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

    for jwt in set(re.findall(r"Bearer (\S+)", ran["gh"])):
        signed, _, signature = jwt.rpartition(".")
        claims = json.loads(raw(signed.split(".")[1]))
        assert claims["iss"] == "Iv1.app" and 0 < claims["exp"] - claims["iat"] <= 600, claims
        (tmp / "signature").write_bytes(raw(signature))
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(tmp / "signature")],
                       input=signed.encode(), check=True, capture_output=True)


@then("it mints no token")
def no_mint(ran):
    assert ran["code"] == 0 and "Bearer" not in ran["gh"], ran


@then("the run remembers the merge, for the deploy")
def remembers(ran):
    assert re.fullmatch(r"[0-9a-f]{40}", ran["merged"]), ran
    assert ran["told"][-1]["state"] == "merged", ran["told"]


@then("the run remembers no merge")
def no_merge(ran):
    assert ran["merged"] == ""


# --- Two jobs, and what the first hands the second ---------------------------------------


@then("the job that runs updated code names no key, and may only read")
def make_has_no_key():
    data = _workflow("nightly-make.yml")
    text = (GITHUB / "workflows" / "nightly-make.yml").read_text()
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert set(data[True]["workflow_call"]["secrets"]) == {"token", "seal"}
    assert set(re.findall(r"secrets\.([\w-]+)", code)) == {"token", "seal"}
    assert not re.search(r"app-key|APP_KEY|private-key|client-id|create-github-app-token", code)
    assert data["permissions"] == {"contents": "read"} and "permissions" not in data["jobs"]["make"]
    # And the scripts that run that code are in no other job.
    for other in ("nightly.yml", "nightly-land.yml", "nightly-repository.yml"):
        assert "-make.sh" not in json.dumps(_workflow(other)), other


@then("the job that holds the key restores no cache and runs no updated code")
def land_is_clean():
    steps = _land_steps()
    assert not any("cache" in s.get("uses", "") or "cache" in s.get("with", {}) for s in steps)
    runs = "\n".join(s.get("run", "") for s in steps)
    assert 'install.sh "$TAG" locked' in runs
    for name in ("security.sh", "update.sh", "in-step.sh", "deploys.sh", "reports.sh", "lib.sh", "mint.sh"):
        runs += "\n".join(ln for ln in (GITHUB / "nightly" / name).read_text().splitlines() if not ln.lstrip().startswith("#"))
    assert not re.search(r"^\s*(?:\./|make\b|npm\b|npx\b|cargo\b|pip\b|pubrel\b|pubrules\b)|\$\((?:pubrules|npm|cargo|pip)\b", runs, re.M)


@then("what the key's job mints for the next is its last step, and no step of it is given that")
def minted_last():
    for name, job in (("nightly-land.yml", "land"), ("nightly-repository.yml", "open")):
        steps = _workflow(name)["jobs"][job]["steps"]
        assert steps[-1]["id"] == "mint" and "mint.sh" in steps[-1]["run"]
        assert "steps.mint" not in json.dumps(steps), name
    script = (GITHUB / "nightly" / "mint.sh").read_text()
    assert not re.search(r"set -\w*x|^#!.*-x", script, re.M)


@then("each repository's jobs wait for its own alone")
def own_pace(workflow):
    update = workflow["data"]["jobs"]["update"]
    assert update["uses"] == "./.github/workflows/nightly-repository.yml" and update["strategy"]["fail-fast"] is False
    jobs = _workflow("nightly-repository.yml")["jobs"]
    assert not any("strategy" in job for job in jobs.values())


def _git(at, *args):
    return subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _bundled(handed, made, *refs):
    _git(made, "bundle", "create", "-q", "b.bundle", *refs, "^origin/main")
    handed["commits"] = base64.b64encode((made / "b.bundle").read_bytes()).decode()


@given(parsers.re("what is handed over (?P<how>.+)"))
def tampered(night, how):
    def another(handed, made):
        _git(made, "branch", "-f", "release/v9", "full")
        _bundled(handed, made, "full", "release/v9")

    def more(handed, made):
        _git(made, "commit", "-q", "--allow-empty", "-m", "more")
        _bundled(handed, made, "full")

    def orphan(handed, made):
        _git(made, "checkout", "-q", "--orphan", "other")
        _git(made, "commit", "-q", "-m", "other")
        _git(made, "branch", "-f", "full", "other")
        _bundled(handed, made, "full")

    def claims(handed, made):
        (made / "pubrules.json").write_text(json.dumps({"ci": {"release": {"uses": "local", "label": True}}}))
        (made / "release.json").write_text(json.dumps({"name": "demo", "package": "pkg.demo"}))
        (made / "unreleased").mkdir()
        (made / "unreleased" / "1.json").write_text("{}")
        _git(made, "add", "-A")
        _git(made, "commit", "-q", "--amend", "--no-edit")
        _bundled(handed, made, "full")

    def garbled(handed, made):
        handed["tree"] = "::set-output name=x::y"

    if how == "is nothing":
        night["nothing"] = True
        return
    night["tamper"] = {"names another branch": another, "has a commit more than it says": more, "is not on main": orphan,
                       "says in its own files that it merges by itself and has a label": claims,
                       "has something else for a tree": garbled}[how]


@then(parsers.parse('it fails before it pushes, and the log says "{text}"'))
def refused(ran, text):
    assert ran["code"] != 0 and text in ran["out"], ran["out"]
    assert "gh pr create" not in ran["gh"] and "stopped before its pull request" in ran["summary"], ran
    assert _git(ran["night"]["tmp"] / "remote.git", "for-each-ref", "--format=%(refname)") == "refs/heads/main"


@given("the workflow hands nothing over, since it is older than the scripts")
def older_workflow(night):
    del night["env"]["HANDOVER"]


@given("GitHub's debug log is on")
def debug_on(night):
    night["env"]["RUNNER_DEBUG"] = "1"


@when(parsers.parse('the key\'s job mints for the pass "{pass_}"'), target_fixture="minted")
def mints(night, pass_):
    output = night["tmp"] / "output"
    output.touch()
    done = subprocess.run([str(GITHUB / "nightly" / "mint.sh"), pass_], cwd=night["tmp"], capture_output=True, text=True,
                          env={**night["env"], "GITHUB_OUTPUT": str(output)}, timeout=60, check=False)
    return {"code": done.returncode, "out": done.stdout + done.stderr, "night": night, "gh": (night["tmp"] / "gh.log").read_text()
            if (night["tmp"] / "gh.log").exists() else "",
            "outputs": dict(ln.split("=", 1) for ln in output.read_text().splitlines())}


@then(parsers.parse('the next job gets a token for "{repo}" alone, with "{permissions}", and nobody else can read it'))
def sealed_token(minted, repo, permissions):
    """Opened as nightly-make.yml opens it, and nothing of it in the log or in the output."""
    given = minted["outputs"]
    assert minted["code"] == 0 and given["go"] == "true" and re.fullmatch(r"[0-9a-f]{64}", given["seal"]), minted
    opens = next(s for s in _make_steps() if s.get("id") == "clone")["run"].splitlines()[0]
    token = subprocess.run(["bash", "-c", f'{opens}; printf %s "$token"'], capture_output=True, text=True, check=True,
                           env={**os.environ, "SEALED": given["token"], "SEAL": given["seal"]}).stdout
    assert re.fullmatch(r"token-\d+", token), token
    assert "token-" not in given["token"] and token not in minted["out"] and given["seal"] not in minted["out"]
    asked = [json.loads(ln) for ln in (minted["night"]["tmp"] / "gh.log.minted").read_text().splitlines()]
    wanted = {"repositories": [repo.split("/")[1]], "permissions": dict(p.split(": ") for p in permissions.split(", "))}
    assert asked[-1] == wanted, asked


@then("it says that the bumps wait, and hands on no token")
def minted_wait(minted):
    assert minted["code"] == 0 and minted["outputs"] == {"go": "false"}, minted


@then("it mints nothing, and says why")
def minted_nothing(minted):
    assert minted["code"] != 0 and minted["outputs"] == {} and "Bearer" not in minted["gh"], minted
    assert "without debug logging" in minted["out"]


# --- After a merge (deploys.sh) ------------------------------------------------------


@given("the nightly merged")
def merged_already(night):
    (night["tmp"] / "merged").write_text("a" * 40 + "\n")


@given("the nightly merged nothing")
def merged_nothing():
    """No file: hand_on writes one only when it merged."""


@given("the deploy fails")
def deploy_fails(night):
    night["env"]["DEPLOY"] = "failure"


@given("the image built ahead failed")
def image_fails(night):
    night["env"]["IMAGE_RUN"] = json.dumps(
        {"status": "completed", "conclusion": "failure", "url": "u-image", "workflowName": "image"})


@given("the deploy never ends")
def deploy_runs_on(night):
    night["env"]["DEPLOY_STATUS"] = "in_progress"


@when("the deploys are watched", target_fixture="ran")
def deploys_watched(night):
    return _run(night, GITHUB / "nightly" / "deploys.sh")


@then(parsers.parse('it passes and the summary says "{text}"'))
def deploy_passed(ran, text):
    assert ran["code"] == 0 and text in ran["summary"], ran


@then(parsers.parse('it fails and the message says "{text}"'))
def deploy_failed(ran, text):
    assert ran["code"] == 1 and text in _told(ran) and ran["told"][0]["state"] == "failed", ran


@then("it asks GitHub nothing")
def asks_nothing(ran):
    assert ran["code"] == 0 and ran["gh"] == "", ran


# --- The night's look at the images (patches.sh) ---------------------------------------

# GitHub with the newest patch.yml run in $PATCH_RUN and its report in $PATCH_REPORT.
PATCH_GH = f"""#!{sys.executable}
import io, json, os, subprocess, sys, zipfile
args = sys.argv[1:]
with open(os.environ["GH_LOG"], "a") as log:
    print("gh", *args, file=log)
if args[1].endswith("/actions/artifacts/3/zip"):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("patch-report.json", os.environ["PATCH_REPORT"])
    sys.stdout.buffer.write(packed.getvalue())
    sys.exit()
if args[1].startswith("repos/o/r/actions/workflows/patch.yml/runs?branch=main"):
    answer = {{"workflow_runs": json.loads(os.environ["PATCH_RUN"])}}
else:
    assert args[1].startswith("repos/o/r/actions/runs/9/artifacts"), args
    answer = {{"artifacts": [{{"id": 3, "name": "patch-report-app", "size_in_bytes": 300}}, {{"id": 4, "name": "looked-app", "size_in_bytes": 1}}]}}
sys.exit(subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(answer), text=True).returncode)
"""


@given(parsers.parse('the repository has its images patched, and the last run {hours:d} hours ago was "{ended}"'))
def has_patch(night, hours, ended):
    path = night["clone"] / ".github" / "workflows" / "patch.yml"
    path.parent.mkdir(parents=True)
    path.write_text("name: patch\n")
    git = ["git", "-C", str(night["clone"]), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    for command in (["add", "-A"], ["commit", "-q", "-m", "patch"], ["push", "-q", "origin", "main"]):
        subprocess.run([*git, *command], check=True)
    (night["tmp"] / "bin" / "gh").write_text(PATCH_GH)
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))
    running = ended == "running"
    run = {"id": 9, "event": "workflow_dispatch", "status": "in_progress" if running else "completed",
           "conclusion": None if running else ended, "created_at": at}
    night["env"]["PATCH_RUN"] = json.dumps([] if ended == "never" else [{**run, "id": 8, "conclusion": "failure"}, run, {**run, "id": 10, "event": "push"}])


@given(parsers.re(r'its report has "(?P<state>\w+)" of "(?P<unit>\w+)": "(?P<text>.*)"$'))
def patch_report(night, state, unit, text):
    line = {"unit": unit, "commit": "a" * 40, "state": state, "text": text, "url": "https://github.com/o/r/actions/runs/5"}
    night["env"]["PATCH_REPORT"] = json.dumps({"format": "another/1" if state == "other" else "patch-report/1",
                                               "lines": [] if state == "none" else [line]})


@when("the night asks for it", target_fixture="ran")
def asks_patches(night):
    return _run(night, GITHUB / "nightly" / "patches.sh")


@then(parsers.re(r'it tells "(?P<state>\w+)": "(?P<text>.+)"$'))
def tells_line(ran, state, text):
    assert ran["code"] == 0, ran["out"]
    [line] = ran["told"]
    assert line["state"] == state and line["text"].startswith(text), line


@then("it tells nothing")
def tells_nothing(ran):
    assert ran["code"] == 0 and ran["told"] == [], ran


@given(parsers.re(r'the job told "(?P<state>\w+)" of its (?P<of>images|update)$'))
def told_before(night, state, of):
    told_of, text = ("images", "the image of app failed") if of == "images" else ("", "the update failed")
    subprocess.run(["bash", "-c", f'. "{GITHUB / "nightly" / "lib.sh"}"; told_of={told_of}; tell {state} "{text}"'],
                   env=night["env"], check=True, capture_output=True)


@when(parsers.parse('the job\'s last step runs after a "{status}"'), target_fixture="ran")
def last_step(night, status):
    [step] = [s for s in _land_steps() if "its job stopped" in s.get("run", "")]
    (night["tmp"] / "last.sh").write_text(f"#!/usr/bin/env bash\nset -e\n{step['run']}")
    (night["tmp"] / "last.sh").chmod(0o755)
    night["env"].update(STATUS=status, NIGHTLY_RESULT="", REPORTS=str(night["tmp"] / "none"))
    return _run(night, night["tmp"] / "last.sh")


@then(parsers.re(r'the message\'s lines are "(?P<first>[^"]+)"(?: and "(?P<second>[^"]+)")?$'))
def told_lines(ran, first, second):
    assert ran["code"] == 0 and [line["text"] for line in ran["told"]] == [text for text in (first, second) if text], ran


@then("patches.sh runs after in-step.sh and before deploys.sh, and not in a security pass")
def patches_between(workflow):
    steps = _steps(workflow)
    at = {name: n for n, s in enumerate(steps) for name in ("in-step.sh", "patches.sh", "deploys.sh") if name in s.get("run", "")}
    assert at["in-step.sh"] < at["patches.sh"] < at["deploys.sh"], at
    step = steps[at["patches.sh"]]
    assert step["continue-on-error"] is True and "inputs.pass == 'updates'" in step["if"]
    assert step["env"] == {"GH_TOKEN": "${{ steps.app-deploys.outputs.token }}"}


# --- The one message (message.sh) ------------------------------------------------------


@pytest.fixture
def told(tmp_path):
    (tmp_path / "told").mkdir()
    return {"dir": tmp_path / "told", "repos": [], "cycles": "success"}


@given("the jobs told:")
def jobs_told(told, datatable):
    for repo, state, text, pr in datatable[1:]:
        if repo not in told["repos"]:
            told["repos"].append(repo)
        folder = told["dir"] / f"told-{repo.split('/')[1]}"
        folder.mkdir(exist_ok=True)
        with (folder / f"{repo.split('/')[1]}.jsonl").open("a") as f:
            if state:
                f.write(json.dumps({"repo": repo, "state": state, "text": text, "pr": pr}) + "\n")


@given(parsers.parse('the line of "{repo}" has the cause 7, and one that is no cause at all'))
def line_odd(told, repo):
    name = repo.split("/")[1]
    path = told["dir"] / f"told-{name}" / f"{name}.jsonl"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"left": [{"cause": 7, "says": {}, "about": 1}, "x"]}) + "\n")


@given(parsers.re(r'the line of "(?P<repo>\S+)" says (?P<only>only that )?"(?P<about>\S+)" is left for "(?P<cause>\S+)", '
                  r'"(?P<says>[^"]+)", open for (?P<days>\d+) days'))
def line_left(told, repo, only, about, cause, says, days):
    name = repo.split("/")[1]
    path = told["dir"] / f"told-{name}" / f"{name}.jsonl"
    *others, last = path.read_text().splitlines()
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - int(days) * 86400))
    line = json.loads(last) | {"left": [{"cause": cause, "says": says, "about": about}], "since": since,
                               "only_left": bool(only)}
    path.write_text("\n".join([*others, json.dumps(line)]) + "\n")


@given(parsers.re(r'the line of "(?P<repo>\S+)" says (?P<only>only )?its cause "(?P<cause>\S+)", "(?P<says>[^"]+)"'))
def line_cause(told, repo, only, cause, says):
    name = repo.split("/")[1]
    path = told["dir"] / f"told-{name}" / f"{name}.jsonl"
    line = json.loads(path.read_text()) | {"left": [{"cause": cause, "says": says, "about": ""}], "only_left": bool(only)}
    path.write_text(json.dumps(line) + "\n")


@given(parsers.parse('the job of "{repo}" left nothing'))
def left_nothing(told, repo):
    told["repos"].append(repo)


@given("the cycles job failed")
def cycles_failed(told):
    told["cycles"] = "failure"


@when("the message is written", target_fixture="message")
def message_written(told):
    env = {**os.environ, "REPOS": json.dumps(told["repos"]), "RUN_URL": "https://run", "CYCLES": told["cycles"], "NOW": str(NOW)}
    done = subprocess.run([str(GITHUB / "nightly" / "message.sh"), str(told["dir"])], env=env,
                          capture_output=True, text=True, check=True)
    return done.stdout


@then("it reads:")
def it_reads(message, docstring):
    assert message.splitlines() == docstring.splitlines(), message


@then("only the message job has the Slack secrets")
def slack_once(workflow):
    jobs = workflow["data"]["jobs"]
    assert [name for name, job in jobs.items() if "SLACK_TOKEN" in json.dumps(job)] == ["message"]


@then("the message is an output for the caller")
def message_output(workflow):
    outputs = workflow["data"][True]["workflow_call"]["outputs"]
    assert outputs["message"]["value"] == "${{ jobs.message.outputs.message }}"


@then("without the Slack secrets nothing is sent")
def nothing_sent():
    env = {k: v for k, v in os.environ.items() if k not in ("SLACK_TOKEN", "SLACK_USER")}
    done = subprocess.run([str(GITHUB / "nightly" / "post.sh")], env={**env, "TEXT": "x"},
                          capture_output=True, text=True, check=True)
    assert "No Slack secrets" in done.stdout


@given(parsers.re(r'the line of "(?P<repo>\S+)" says only that "(?P<about>\S+)" is left for "(?P<cause>\S+)", "(?P<says>[^"]+)", '
                  r'with no pull request and a floor (?P<days>\d+) days old'))
def line_left_alone(told, repo, about, cause, says, days):
    line_left(told, repo, "only that ", about, cause, says, days)
    path = told["dir"] / f"told-{repo.split('/')[1]}" / f"{repo.split('/')[1]}.jsonl"
    line = json.loads(path.read_text())
    line["left"][0]["since"], line["since"] = line["since"][:10], ""
    path.write_text(json.dumps(line) + "\n")


@then("the issues job's token is for the issues input's repository, with issues write alone")
def issues_token(workflow):
    job = workflow["data"]["jobs"]["issues"]
    asked = next(s for s in job["steps"] if s.get("id") == "app")["with"]
    assert {k: v for k, v in asked.items() if k.startswith("permission-")} == {"permission-issues": "write"}
    assert job["env"]["ISSUES"] == "${{ inputs.issues }}" and asked["repositories"] == "${{ steps.where.outputs.name }}"


@then("the issues job clones no governed repository, and without the permission only warns")
def issues_apart(workflow):
    steps = workflow["data"]["jobs"]["issues"]["steps"]
    assert not any("git clone" in s.get("run", "") for s in steps)
    assert next(s for s in steps if s.get("id") == "app")["continue-on-error"] is True
    assert any("::warning::" in s.get("run", "") and s["if"] == "steps.app.outputs.token == ''" for s in steps)


@given(parsers.parse('the job of "{repo}" says the floor was added "{day}"'))
def odd_day(told, repo, day):
    path = told["dir"] / f"told-{repo.split('/')[1]}" / f"{repo.split('/')[1]}.jsonl"
    line = json.loads(path.read_text())
    line["left"][0]["since"] = day
    path.write_text(json.dumps(line) + "\n")


def _reports(told, repo, lines):
    name = repo.split("/")[1]
    folder = told["dir"] / f"told-{name}"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.third-party.json").write_text("".join(json.dumps(line) + "\n" for line in lines))


def _version(says, what="look"):
    return {"is": f"npm:{says}", "says": says, "look": what == "look", "unread": what == "unread"}


@given("the reports on outside packages say:")
def reports_say(told, datatable):
    lines = {}
    for repo, pr, run, version, what in datatable[1:]:
        line = lines.setdefault(repo, {"repo": repo, "pr": int(pr), "run": int(run or 0)})
        if what in ("pending", "failed", "unstarted", "unreadable"):
            line |= {"why": what, "run": int(run) if run else None}
            continue
        line.setdefault("unnamed", {"new": 0, "look": 0, "unread": 0})
        line.setdefault("versions", []).append(_version(version, what))
    for repo, line in lines.items():
        _reports(told, repo, [line])


@given(parsers.parse("{versions:d} versions to look at, each in {repos:d} repositories"))
def many_versions(told, versions, repos):
    told["repos"] = [f"o/r{n}" for n in range(repos)]
    for n, repo in enumerate(told["repos"]):
        _reports(told, repo, [{"repo": repo, "pr": n + 1, "run": n + 10, "unnamed": {"new": 0, "look": 0, "unread": 0},
                               "versions": [_version(f"package-{v:04} 1.0.0") for v in range(versions)]}])


@given(parsers.parse('the reports on outside packages of "{repo}" are cut short'))
def reports_cut(told, repo):
    name = repo.split("/")[1]
    (told["dir"] / f"told-{name}" / f"{name}.third-party.json").write_text('{"repo": "o/a", "ver')


@then("the message has the lines:")
def has_lines(message, docstring):
    assert docstring in message, message


def _outside(message):
    lines = message.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("*Outside packages*")) + 1
    return [line for line in lines[start:] if line.startswith("• ")]


@then(parsers.parse('the message has {versions:d} versions of outside packages, each with {links:d} links "{more}"'))
def versions_named(message, versions, links, more):
    named = [line for line in _outside(message) if ": " in line]
    assert len(named) == versions and all(line.count("/actions/runs/") == links and line.endswith(more) for line in named), message


@then(parsers.parse('the message ends its outside packages with "{text}"'))
def outside_ends(message, text):
    assert _outside(message)[-1] == text, message


def _reports_step(workflow):
    steps = _steps(workflow)
    at = {name: n for n, s in enumerate(steps) for name in ("update.sh", "reports.sh", "deploys.sh") if name in s.get("run", "")}
    return steps, at


@then("the reports step runs after the updates and before the deploys, and fails nothing")
def reports_between(workflow):
    steps, at = _reports_step(workflow)
    assert at["update.sh"] < at["reports.sh"] < at["deploys.sh"], at
    assert steps[at["reports.sh"]]["continue-on-error"] is True and steps[at["reports.sh"]]["if"].startswith("!cancelled()")


@then("the reports step's token may read and nothing else")
def reports_token(workflow):
    steps, at = _reports_step(workflow)
    step = steps[at["reports.sh"]]
    assert step["env"] == {"GH_TOKEN": "${{ steps.app-reports.outputs.token }}"}
    assert step["if"] == "!cancelled() && steps.app-reports.outputs.token != ''"
    made = next(s for s in steps if s.get("id") == "app-reports")
    assert made["continue-on-error"] is True and made["with"]["repositories"] == "${{ steps.where.outputs.name }}"
    asked = {k: v for k, v in made["with"].items() if k.startswith("permission-")}
    assert asked == {"permission-actions": "read", "permission-pull-requests": "read"}


# --- Where the result of pubrules lies ---------------------------------------------------


@when("the update job's first step runs, and pubrules writes its result", target_fixture="placed")
def first_step(tmp_path):
    """The env and first step of the job that reads it as nightly-land.yml has them, in a workspace
    that is in no temporary directory as the commands see it (TMPDIR), as on a runner. The job that
    writes it has it in the same place."""
    make = next(s for s in _make_steps() if "update-make.sh" in s.get("run", ""))
    assert make["env"]["NIGHTLY_RESULT"] == "${{ runner.temp }}/result.json"
    for name in ("work/repo", "runner", "tmp"):
        (tmp_path / name).mkdir(parents=True)
    workflow = _workflow("nightly-land.yml")
    job = workflow["jobs"]["land"]
    context = {"github.workspace": str(tmp_path / "work"), "inputs.repo": "o/r"}
    given_env = {k: re.sub(r"\$\{\{ (.*?) \}\}", lambda m: context.get(m[1], ""), str(v)) for k, v in {**workflow["env"], **job["env"]}.items()}
    env = os.environ | given_env | {"RUNNER_TEMP": str(tmp_path / "runner"), "TMPDIR": str(tmp_path / "tmp"),
                                    "GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_ENV": str(tmp_path / "env")}
    subprocess.run(["bash", "-euc", job["steps"][0]["run"]], cwd=tmp_path / "work", env=env, check=True)
    if (tmp_path / "env").exists():
        env |= dict(line.split("=", 1) for line in (tmp_path / "env").read_text().splitlines())
    Path(env["NIGHTLY_RESULT"]).write_text('{"version": 1, "no_versions": ["tests/requirements.txt"]}\n')
    return {"cwd": tmp_path / "work" / "repo", "env": env}


def in_repository(placed, tool, *args):
    """The real command, as the scripts run it in the clone."""
    subprocess.run(["git", "init", "-q", "."], **placed, check=True)
    program = find_program(tool, os.environ["PATH"])[0]
    return subprocess.run([program, *args, "--result", placed["env"]["NIGHTLY_RESULT"]], **placed, capture_output=True, text=True)


@then(parsers.parse('pubfleet names "{cause}" from it in the repository\'s folder'))
def real_names(placed, cause):
    done = in_repository(placed, "pubfleet", "nightly-causes", "--repo", "o/r")
    assert done.returncode == 0, done.stderr
    assert [x["cause"] for x in json.loads(done.stdout)] == [cause]


@then("pubrules, with nothing to update there, writes that it found no such file")
def real_writes(placed):
    done = in_repository(placed, "pubrules", "nightly", "--pubrel", "1.0.0", "--body", str(Path(placed["env"]["TMPDIR"]) / "body"))
    assert done.returncode == 0, done.stderr
    assert json.loads(Path(placed["env"]["NIGHTLY_RESULT"]).read_text())["no_versions"] == []
