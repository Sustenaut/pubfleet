#!/usr/bin/env bash
# What the nightly's scripts share (security.sh, update.sh, in-step.sh, deploys.sh) and a release wave's
# (wave.sh): what the run's
# one message says of this repository, waiting for a commit's CI, what the
# job that made the commits handed over, and handing a green pull request on. Sourced, not run.
# What runs beside it runs no code of the repository: its jobs hold the App's key.
#
# Env: REPO, GH_TOKEN, TOLD (where `tell` writes; none: only the log), and optionally
# HANDOVER (take), and CLIENT_ID and APP_KEY (the App's client id and private key: fresh_token mints from them).

# The key can make a token for every repository the App is on, so nothing the scripts
# start (pubrules, cargo, npm) gets it in its environment.
export -n APP_KEY

# One line of the message the run ends with (message.sh): $1 is merged, person (left for
# one) or failed, or of an open pull request stepped or conflict (in-step.sh), $2 what happened, $3 the pull request's number, where there is one.
# Nothing is sent from here: a night is one message, not one for each repository. What
# raise_here (make.sh) left below a floor goes with it, by cause, each with the day its floor was added,
# or else since when the pull request is open ($since), so that the message can
# say one cause once for every repository it holds; only_left=true says that the line itself
# says no more than that, so the message leaves it out. told_of=images marks a line that is not
# of the job's own work (patches.sh): the job's last step doesn't take it for the reason it failed.
tell() {
  echo "$1: $2"
  [[ -z "${TOLD:-}" ]] || jq -cn --arg repo "$REPO" --arg state "$1" --arg text "$2" --arg pr "${3:-}" \
    --arg since "${since:-}" --argjson left "${left_causes:-[]}" \
    --argjson only_left "${only_left:-false}" --arg of "${told_of:-}" \
    '{$repo, $state, $text, $pr} + if $of == "" then {} else {$of} end + if $left == [] then {} else {$left, $since, $only_left} end' >> "$TOLD"
}

# Adds why this repository's update failed to $left_causes, by cause (pubfleet nightly-causes):
# the runs on commit $1, $2 saying where it is (pr or main), for pull request $3, and what
# pubrules found, in $NIGHTLY_RESULT. No commit: only the latter. What can't be told is left out.
name_causes() {
  local found
  found=$(pubfleet nightly-causes --repo "$REPO" --commit "$1" --where "$2" --pr "${3:-}" \
    ${NIGHTLY_RESULT:+--result "$NIGHTLY_RESULT"}) || found="[]"
  left_causes=$(jq -cn --argjson was "${left_causes:-[]}" --argjson found "${found:-[]}" '$was + $found')
}

# Whether every cause named is one of those given, and there is one.
only_causes() {
  jq -e 'length > 0 and all(.[]; .cause | IN($ARGS.positional[]))' --args "$@" <<<"${left_causes:-[]}" > /dev/null
}

# For a failed update, $1 the links of the runs that failed: the message's line for the cause
# says all there is to say, unless a person must look at a run itself. A check that failed beside
# no-versions is put down to it, and may have failed for another reason.
said_by_cause() {
  only_left=false
  if only_causes nightly/no-job nightly/no-runner \
      || { [[ -z "$1" ]] && only_causes nightly/no-versions nightly/no-job nightly/no-runner; }; then
    only_left=true
  fi
}

# The App's tokens last an hour, and a pass may wait on CI and the merge queue for longer.
# Called at each look, it mints another once the one in use is half an hour old (counted from
# the script's start, a while after the workflow minted the first), for this repository and
# with the same permissions ($token_permissions), and puts it where gh and git read it.
# Without the App's key it does nothing. A mint that fails is warned of once and tried again at the next look.
token_permissions='{"contents": "write", "pull_requests": "write", "workflows": "write", "actions": "read"}'
token_at=$(date +%s)
token_warned=""
fresh_token() {
  [[ -n "${APP_KEY:-}" && -n "${CLIENT_ID:-}" ]] || return 0
  local now token
  now=$(date +%s)
  (( now - token_at >= 1800 )) || return 0
  if ! token=$(mint_token "$now"); then
    [[ -n "$token_warned" ]] || echo "::warning::$REPO: no new token for the App; going on with the one that expires"
    token_warned=1
    return 0
  fi
  echo "::add-mask::$token"
  export GH_TOKEN=$token
  token_at=$now
  git remote set-url origin "https://x-access-token:$token@github.com/$REPO"
}

# Prints a new installation token for $REPO alone: a JWT the App's key signs, at time $1,
# then the installation's id and its token.
mint_token() {
  local jwt id
  b64() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
  jwt="$(printf '{"alg":"RS256","typ":"JWT"}' | b64).$(jq -cnj --arg iss "$CLIENT_ID" --argjson now "$1" \
    '{iat: ($now - 60), exp: ($now + 540), iss: $iss}' | b64)" || return 1
  # As create-github-app-token reads it: a key kept on one line has \n for its line ends.
  jwt+=".$(printf '%s' "$jwt" | openssl dgst -sha256 -sign <(printf '%s\n' "${APP_KEY//\\n/$'\n'}") | b64)" || return 1
  id=$(gh api "repos/$REPO/installation" -H "Authorization: Bearer $jwt" --jq .id) || return 1
  jq -cn --arg name "${REPO#*/}" --argjson permissions "$token_permissions" '{repositories: [$name], $permissions}' \
    | gh api -X POST "app/installations/$id/access_tokens" -H "Authorization: Bearer $jwt" --input - --jq '.token // error("no token")'
}

# Reads what the job that made the commits handed over, the file $HANDOVER (hand_over in make.sh),
# and brings its commits into the clone. That job ran updated packages' code, so all of it is data:
# nothing here checks a commit out, runs it or takes its word for a branch. It sets $made, $pins,
# $skipped, $tree, $left, $left_causes and $on_trial, and $full and $alone to the two commits, and
# writes the bodies to $body and $body.pins and pubrules' result to $NIGHTLY_RESULT. It fails when
# there is no such file, or it holds anything but the commits it says, on main as GitHub has it.
take() {
  local data bundle heads
  git fetch -q origin main
  git checkout -q --detach origin/main  # merges_here and hand_on read main's files
  if [[ -z "${HANDOVER:-}" ]]; then
    echo "::error::$REPO: this workflow is older than the scripts it runs, which come from pubfleet's latest release: move the caller's pin of pubfleet's nightly.yml to that release"
    return 1
  fi
  [[ -s "$HANDOVER" ]] || { echo "::error::$REPO: no commits were handed over"; return 1; }
  data=$(mktemp)
  bundle=$(mktemp)
  jq -e 'def clean: strings | gsub("[\\x00-\\x1f\\x7f]+"; " ");
    def names: strings | select(test("\\A([a-z0-9-]+( [a-z0-9-]+)*)?\\z"));
    {made: (.made | names), pins: (.pins | names), skipped: (.skipped == true),
     tree: (.tree | strings | select(test("\\A([0-9a-f]{40})?\\z"))),
     left: (.left | strings | split("\n") | map(clean) | join("\n")),
     left_causes: [.left_causes | arrays | .[] | {cause, says, about, floor, since}
       | with_entries(select(.value | type == "string") | .value |= clean)],
     on_trial: (.on_trial | clean), body: (.body | strings), pins_body: (.pins_body | strings),
     result: .result, commits: (.commits | strings)}' "$HANDOVER" > "$data" \
    || { echo "::error::$REPO: what was handed over can't be read"; return 1; }
  made=$(jq -r .made "$data")
  pins=$(jq -r .pins "$data")
  skipped=$(jq -r .skipped "$data")
  tree=$(jq -r .tree "$data")
  left=$(jq -r .left "$data")
  left_causes=$(jq -c .left_causes "$data")
  on_trial=$(jq -r .on_trial "$data")
  jq -r .body "$data" > "$body"
  jq -r .pins_body "$data" > "$body.pins"
  [[ -z "${NIGHTLY_RESULT:-}" ]] || jq -c '.result // empty' "$data" > "$NIGHTLY_RESULT"
  full=""
  alone=""
  [[ -n "$made" ]] || return 0
  jq -r .commits "$data" | base64 -d > "$bundle" || { echo "::error::$REPO: the commits handed over can't be read"; return 1; }
  heads=$(git bundle list-heads "$bundle" | cut -d' ' -f2- | sort | xargs) || heads=""
  if [[ "$heads" != "refs/heads/full${pins:+ refs/heads/pins}" ]]; then
    echo "::error::$REPO: the commits handed over are for other branches than the ones asked for"
    return 1
  fi
  git -c fetch.fsckObjects=true fetch -q --no-tags "$bundle" "+refs/heads/*:refs/handed/*" || return 1
  on_main full "$made" && full=$(git rev-parse refs/handed/full) || return 1
  [[ -z "$pins" ]] || { on_main pins "$pins" && alone=$(git rev-parse refs/handed/pins); } || return 1
}

# Whether the handed-over branch $1 is main, or what main was a while ago, and then the commits named
# in $2, each on the one before.
on_main() {
  local words
  read -ra words <<<"$2"
  if git merge-base origin/main "refs/handed/$1" > /dev/null \
      && [[ "$(git rev-list --count "origin/main..refs/handed/$1")" = "${#words[@]}" ]] \
      && [[ "$(git rev-list --count --merges "origin/main..refs/handed/$1")" = 0 ]]; then
    return 0
  fi
  echo "::error::$REPO: the commits handed over are not the ones named, on main"
  return 1
}

# The workflow runs on commit $1 that a merge waits for: all but the reports, which
# are for a person to read and block nothing, however slow or red: on third-party updates
# (third-party.yml), and publet's on its change notes.
ci_runs() {
  gh run list --repo "$REPO" --commit "$1" --limit 100 --json workflowName,status,conclusion,url \
    | jq '[.[] | select(.workflowName | IN("third-party", "change-notes") | not)]'
}

# The links of those on commit $1 that have failed so far.
red_runs() {
  ci_runs "$1" | jq -r '[.[] | select(.status == "completed" and (.conclusion | IN("success", "skipped", "neutral") | not)) | .url] | join(" ")'
}

# Every one of those runs on commit $1 finished, and each succeeded or was
# skipped. Sets $failed to the failing runs' links. It looks each minute, $CI_LOOKS times
# (5.5 hours), and sets $unfinished when CI had not ended by then.
wait_ci() {
  local runs i looks=${CI_LOOKS:-330}
  failed=""
  unfinished=""
  sleep 60
  for i in $(seq "$looks"); do
    fresh_token
    runs=$(ci_runs "$1")
    if [[ "$(jq length <<<"$runs")" -gt 0 ]] \
        && [[ "$(jq '[.[] | select(.status != "completed")] | length' <<<"$runs")" = 0 ]]; then
      failed=$(jq -r '[.[] | select(.conclusion | IN("success", "skipped", "neutral") | not) | .url] | join(" ")' <<<"$runs")
      [[ -z "$failed" ]]; return
    fi
    sleep 60
  done
  unfinished=1
  failed="CI did not finish within $(( looks >= 120 ? looks / 60 : looks )) $( (( looks >= 120 )) && echo hours || echo minutes)"
  return 1
}

# Whether every such run on commit $1 has finished and passed, asked once.
ci_passed() {
  local runs
  runs=$(ci_runs "$1") || return 1
  jq -e 'length > 0 and all(.[]; .status == "completed"
    and (.conclusion | IN("success", "skipped", "neutral")))' <<<"$runs" > /dev/null
}

# Whether merging in this repository deploys: a deploy block, or kind service.
deploys_on_merge() {
  [[ -f pubrules.json ]] && jq -e 'has("deploy") or .kind == "service"' pubrules.json > /dev/null 2>&1
}

# Whether the nightly merges this repository's green pull requests: `pubfleet merges` says,
# from the repository's files, what the state repository says of it ($QUEUE_MARKED) and the
# state's automerge block ($AUTOMERGE), both from the repos input. Sets $kept to why not. An
# answer it can't get is a no.
merges_here() {
  local code=0
  kept=$(pubfleet merges --queue "${QUEUE_MARKED:-false}" --automerge "${AUTOMERGE:-}") || code=$?
  (( code != 0 )) || return 0
  (( code == 1 )) && [[ -n "$kept" ]] || kept="whether it merges by itself could not be told"
  kept+=": merge it when you are ready"
  return 1
}

# Waits, up to an hour, for main's merge queue to be done with pull request #$1. Sets
# $settled to merged, dropped (the queue took it out, or it was closed) or waiting, and
# $merged to the merge commit. Two looks in a row must find it out of the queue: GitHub
# takes it out a moment before it says merged.
wait_queue() {
  local look out=0
  settled=waiting
  for _ in $(seq "${QUEUE_LOOKS:-60}"); do
    sleep 60
    fresh_token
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
# releases its one package by label (main's pubrules.json ci.release.label and release.json's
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
  local pr=$1 head=$2 label="" name before=""
  handed=""
  if [[ -f pubrules.json ]] && jq -e '.ci.release.label == true' pubrules.json > /dev/null 2>&1 \
      && name=$(jq -er '.name // empty' release.json 2>/dev/null) \
      && git diff --name-only origin/main "$head" | grep -qE '(^|/)unreleased/'; then
    label="release-$name"
    if gh pr edit "$pr" --repo "$REPO" --add-label "$label" > /dev/null; then
      before="labelled $label, "
    else
      echo "::warning::$REPO: #$pr could not be labelled $label"
    fi
  fi
  merge_green "$pr" "$head"
  handed=$before$handed
  [[ -z "$label" || "$handed" != "$before"@(merged|queued)* ]] || handed+=": approve its release when asked"
}

# The merging half of hand_on, with no label: a release wave's update (wave.sh) must not ask
# for a release of its own. Sets $handed, $state and $merged as hand_on says, and $settled to
# what the queue did (wait_queue; empty where the pull request never was in it).
merge_green() {
  local pr=$1 head=$2 id
  handed=""
  merged=""
  settled=""
  state=person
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
