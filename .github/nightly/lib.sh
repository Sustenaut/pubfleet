#!/usr/bin/env bash
# What the nightly's two passes share (security.sh, update.sh): the Slack DM,
# waiting for a commit's CI, and the floors commit on top of the bumps. Sourced,
# not run.
#
# Env: REPO, GH_TOKEN, optionally FLOORS (the fleet's floors file), SLACK_TOKEN
# and SLACK_USER.

# The integrations release that posts to Slack, installed once, when first needed.
INTEGRATIONS_WHEEL="https://github.com/Sustenaut/integrations/releases/download/v0.3.0/integrations-0.3.0-py3-none-any.whl"
INTEGRATIONS_SHA256=12b7741186db5e2fa50a4cbf4465b6e17d85d4c7624ef6ac5c1af9a2ba2d0628
slack_tool=""

post_to_slack() {
  if [[ -z "$slack_tool" ]]; then
    slack_tool=$(mktemp -d)
    echo "integrations @ $INTEGRATIONS_WHEEL --hash=sha256:$INTEGRATIONS_SHA256" > "$slack_tool/requirements.txt"
    python3 -m pip install --quiet --no-deps --require-hashes --target "$slack_tool" -r "$slack_tool/requirements.txt" \
      || return 1
  fi
  PYTHONPATH="$slack_tool" python3 -m integrations slack post --channel "$SLACK_USER" --text "$1"
}

notify() {
  if [[ -z "${SLACK_TOKEN:-}" ]] || [[ -z "${SLACK_USER:-}" ]]; then
    echo "No Slack secrets: not sending \"$1\""; return 0
  fi
  post_to_slack "$1" || echo "::warning::the Slack DM failed: $1"
}

# Every workflow run on commit $1 finished, and each succeeded or was
# skipped. Sets $failed to the failing runs' links.
wait_ci() {
  local runs i
  failed=""
  sleep 60
  for i in $(seq 330); do
    runs=$(gh run list --repo "$REPO" --commit "$1" --json status,conclusion,url)
    if [[ "$(jq length <<<"$runs")" -gt 0 ]] \
        && [[ "$(jq '[.[] | select(.status != "completed")] | length' <<<"$runs")" = 0 ]]; then
      failed=$(jq -r '[.[] | select(.conclusion | IN("success", "skipped", "neutral") | not) | .url] | join(" ")' <<<"$runs")
      [[ -z "$failed" ]]; return
    fi
    sleep 60
  done
  failed="CI did not finish within 5.5 hours"
  return 1
}

# The fleet's advisory floors, as one more commit on HEAD, "Advisory floors", with
# a security change row where pubrel wants one. Returns 1 when there is no floors
# file or nothing changed. Sets $floors_report to what `pubrules floors apply` said.
# update.sh runs it after the bumps, so a repository whose pinned pubrules predated
# floors gets them in the same pull request that moves the pin (the security pass
# skips such a repository), and no update leaves a floored copy below its floor.
floors_commit() {
  floors_report=""
  [[ -n "${FLOORS:-}" ]] && [[ -f "$FLOORS" ]] || return 1
  if ! floors_report=$(pubrules floors apply "$FLOORS" 2>&1); then
    echo "::warning::$REPO: pubrules floors apply failed: $(tail -n 1 <<<"$floors_report")"
    git checkout -q -- . && git clean -qfd
    floors_report=""
    return 1
  fi
  [[ -n "$(git status --porcelain)" ]] || return 1
  local commit=(git -c user.name="pubrules nightly" -c user.email=noreply@github.com commit -q)
  git add -A
  "${commit[@]}" -m "Advisory floors" -m "$floors_report"
  local recorded
  if ! recorded=$(PUBRULES_ANY_VERSION=1 pubrules record --category security \
      "Raise locked dependencies to the fleet's advisory floors" 2>&1); then
    echo "::warning::$REPO: change row not recorded: $(tail -n 1 <<<"$recorded")"
    git checkout -q -- . && git clean -qfd
  elif [[ -n "$(git status --porcelain)" ]]; then
    git add -A
    "${commit[@]}" --amend --no-edit
  fi
}

# A green pull request, #$1 at commit $2, handed on so that the only step left to a
# person is the release's approval: labelled `release-<package>` where the repository
# releases its one package by label (pubrules.json ci.release.label, release.json's
# name) and the pull request carries a change row, so its merge asks the engine for
# that release; then queued in main's merge queue, pinned to that commit, so it
# merges only as tested. A main without a merge queue is left for a person. Run in
# the clone, after the push. Sets $handed to what was done, for the DM.
hand_on() {
  local pr=$1 head=$2 label="" name id
  handed=""
  if [[ -f pubrules.json ]] && jq -e '.ci.release.label == true' pubrules.json > /dev/null 2>&1 \
      && name=$(jq -er '.name // empty' release.json 2>/dev/null) \
      && git diff --name-only origin/main "$head" | grep -qE '(^|/)unreleased/'; then
    label="release-$name"
    if gh pr edit "$pr" --repo "$REPO" --add-label "$label" > /dev/null; then
      handed="labelled $label, "
    else
      echo "::warning::$REPO: #$pr could not be labelled $label"
    fi
  fi
  # Only a repository that releases a package (pubrel's release.json) and deploys nothing
  # (no deploy block, not a service) has its pull request merged without a person, or
  # one that deploys whose entry in the state repository says `"queue": true`
  # ($QUEUE_DEPLOYING, from the repos input).
  if [[ ! -f release.json ]]; then
    handed+="this repository releases no package: merge it when you are ready"
    return 0
  fi
  if [[ "${QUEUE_DEPLOYING:-}" != true && -f pubrules.json ]] \
      && jq -e 'has("deploy") or .kind == "service"' pubrules.json > /dev/null 2>&1; then
    handed+="this repository deploys on merge: merge it when you are ready"
    return 0
  fi
  if [[ "$(gh api "repos/$REPO/rules/branches/main" --jq '[.[].type] | index("merge_queue") != null')" != true ]]; then
    handed+="main has no merge queue: merge it when you are ready"
    return 0
  fi
  id=$(gh pr view "$pr" --repo "$REPO" --json id --jq .id)
  if gh api graphql -f query='mutation($id: ID!, $head: GitObjectID!) {
      enqueuePullRequest(input: {pullRequestId: $id, expectedHeadOid: $head}) { clientMutationId } }' \
      -f id="$id" -f head="$head" > /dev/null; then
    handed+="queued to merge"
    [[ -z "$label" ]] || handed+=": approve its release when asked"
  else
    echo "::warning::$REPO: #$pr could not be queued"
    handed+="not queued (GitHub refused): merge it when you are ready"
  fi
}
