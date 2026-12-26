#!/usr/bin/env bash
# What the nightly's scripts share (security.sh, update.sh, deploys.sh): what the run's
# one message says of this repository, waiting for a commit's CI, the floors commit on top
# of the bumps, and handing a green pull request on. Sourced, not run.
#
# Env: REPO, GH_TOKEN, TOLD (where `tell` writes; none: only the log), and optionally
# FLOORS (the fleet's floors file).

# One line of the message the run ends with (message.sh): $1 is merged, person (left for
# one) or failed, $2 what happened, $3 the pull request's number, where there is one.
# Nothing is sent from here: a night is one message, not one for each repository.
tell() {
  echo "$1: $2"
  [[ -z "${TOLD:-}" ]] || jq -cn --arg repo "$REPO" --arg state "$1" --arg text "$2" --arg pr "${3:-}" \
    '{$repo, $state, $text, $pr}' >> "$TOLD"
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

# Whether every workflow run on commit $1 has finished and passed, asked once.
ci_passed() {
  local runs
  runs=$(gh run list --repo "$REPO" --commit "$1" --json status,conclusion,url) || return 1
  jq -e 'length > 0 and all(.[]; .status == "completed"
    and (.conclusion | IN("success", "skipped", "neutral")))' <<<"$runs" > /dev/null
}

# Whether merging in this repository deploys: a deploy block, or kind service.
deploys_on_merge() {
  [[ -f pubrules.json ]] && jq -e 'has("deploy") or .kind == "service"' pubrules.json > /dev/null 2>&1
}

# Whether the nightly merges this repository's green pull requests: one the state
# repository marks `"queue": true` ($QUEUE_MARKED, from the repos input), or one that
# releases a package (pubrel's release.json) and deploys nothing. Sets $kept to why not.
merges_here() {
  kept=""
  [[ "${QUEUE_MARKED:-}" != true ]] || return 0
  if [[ ! -f release.json ]]; then
    kept="this repository releases no package: merge it when you are ready"
    return 1
  fi
  if deploys_on_merge; then
    kept="this repository deploys on merge: merge it when you are ready"
    return 1
  fi
}

# Waits, up to an hour, for main's merge queue to be done with pull request #$1. Sets
# $settled to merged, dropped (the queue took it out, or it was closed) or waiting, and
# $merged to the merge commit. Two looks in a row must find it out of the queue: GitHub
# takes it out a moment before it says merged.
wait_queue() {
  local look out=0
  settled=waiting
  for _ in $(seq 60); do
    sleep 60
    look=$(gh api graphql -f query='query($owner: String!, $name: String!, $number: Int!) {
        repository(owner: $owner, name: $name) { pullRequest(number: $number) {
          state isInMergeQueue mergeCommit { oid } } } }' \
        -f owner="${REPO%%/*}" -f name="${REPO#*/}" -F number="$1" \
        --jq '.data.repository.pullRequest | "\(.state) \(.isInMergeQueue) \(.mergeCommit.oid // "")"') || continue
    case "$look" in
      "MERGED "*) settled=merged; merged=${look##* }; return 0 ;;
      "OPEN true "*) out=0 ;;
      *) out=$((out + 1)); if (( out == 2 )); then settled=dropped; return 0; fi ;;
    esac
  done
}

# A green pull request, #$1 at commit $2, handed on so that the only step left to a
# person is the release's approval: labelled `release-<package>` where the repository
# releases its one package by label (pubrules.json ci.release.label, release.json's
# name) and the pull request carries a change row, so its merge asks the engine for
# that release; then, where merges_here says so, merged, and only as tested. Through
# main's merge queue, pinned to that commit, waiting until the queue is done. A
# main without a queue (a private repository's) is merged at that commit, when the
# state marks the repository; GitHub refuses it when main's rules are not met. Run in
# the clone, after the push. Sets $handed to what was done and $state to merged or
# person, for tell, and $merged to
# the merge commit, empty when it is not merged; writes that commit to $MERGED_FILE,
# where deploys.sh finds it.
hand_on() {
  local pr=$1 head=$2 label="" name id settled=""
  handed=""
  merged=""
  state=person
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
  if ! merges_here; then
    handed+=$kept
    return 0
  fi
  if [[ "$(gh api "repos/$REPO/rules/branches/main" --jq '[.[].type] | index("merge_queue") != null')" != true ]]; then
    if [[ "${QUEUE_MARKED:-}" != true ]]; then
      handed+="main has no merge queue: merge it when you are ready"
      return 0
    fi
    if ! merged=$(gh api -X PUT "repos/$REPO/pulls/$pr/merge" -f merge_method=merge -f sha="$head" --jq .sha); then
      merged=""
      echo "::warning::$REPO: #$pr could not be merged"
      handed+="not merged, GitHub refused (main moved, a rule is unmet or the token ran out): merge it when you are ready"
      return 0
    fi
  else
    id=$(gh pr view "$pr" --repo "$REPO" --json id --jq .id)
    if ! gh api graphql -f query='mutation($id: ID!, $head: GitObjectID!) {
        enqueuePullRequest(input: {pullRequestId: $id, expectedHeadOid: $head}) { clientMutationId } }' \
        -f id="$id" -f head="$head" > /dev/null; then
      echo "::warning::$REPO: #$pr could not be queued"
      handed+="not queued, GitHub refused (a rule is unmet or the token ran out): merge it when you are ready"
      return 0
    fi
    wait_queue "$pr"
    if [[ "$settled" = dropped ]]; then
      echo "::warning::$REPO: #$pr left the merge queue unmerged"
      handed+="not merged (the merge queue dropped it): look at its checks"
      return 0
    fi
  fi
  if [[ -n "$merged" ]]; then
    handed+="merged"
    state=merged
    [[ -z "${MERGED_FILE:-}" ]] || echo "$merged" > "$MERGED_FILE"
  else
    handed+="queued to merge; if it merges later, its deploy is not watched"
  fi
  [[ -z "$label" ]] || handed+=": approve its release when asked"
}

# The open pull request #$1 on branch $2, which already carries tonight's change: merged
# now, when this repository's are and its CI has passed. Returns 1, saying nothing, when
# it is left as it is.
hand_on_open() {
  local head
  merges_here || return 1
  head=$(git rev-parse "origin/$2")
  ci_passed "$head" || return 1
  hand_on "$1" "$head"
}
