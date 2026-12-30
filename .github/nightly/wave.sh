#!/usr/bin/env bash
# One repository's update between two tiers of a release wave: its pins moved to what the wave
# has just released (`pubrules wave-pins`), on a branch of its own, merged once its CI passes.
# Run in its clone by the wave-update workflow; see .github/workflows/wave-update.yml.
#
# It is less than the nightly on purpose, since the wave's one approval covers it. The engine
# checks every merge it reports, so nothing here is taken at its word.
#
# Env: REPO (owner/name), SHA (the commit of main the wave holds), VERSIONS (the file of what the
# wave released), OUTCOME (where the answer goes), WAVE, TIER, GH_TOKEN (may push and merge there),
# PUBRULES (the pubrules that moves the pins, wave-pubrules.sh's), and what lib.sh reads.
#
# OUTCOME gets one JSON object: `repository`, `outcome`, `why`, `head` (the commit it made), `merge`
# (the merge commit), `pr`, and what `pubrules wave-pins` said it moved. The outcomes:
#   merged   main has the new versions
#   nothing  no update was needed, or none may be made here: the repository goes on as it is
#   red      its CI, or the merge queue's, failed with the new versions
#   late     no answer about the new versions: CI or the merge didn't end in time, or GitHub refused
# After `red` and `late` the pull request is closed, so it can't merge behind the wave's back.
set -euo pipefail

branch=pubrules-wave
body=$(mktemp)
moved='{"moved": [], "outside": [], "waived": []}'
pr=""
head=""
merged=""
export CI_LOOKS=${CI_LOOKS:-60} QUEUE_LOOKS=${QUEUE_LOOKS:-18}

. "$(dirname "$0")/lib.sh"

# The answer, and the end: $1 the outcome, $2 why.
outcome() {
  trap - ERR
  jq -cn --arg repository "$REPO" --arg outcome "$1" --arg why "$2" --arg head "$head" --arg merge "$merged" \
    --arg pr "$pr" --argjson moved "$moved" '{$repository, $outcome, $why, $head, $merge, $pr} + $moved' > "$OUTCOME"
  echo "$REPO: $1${2:+ ($2)}" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  exit 0
}

shut() {
  gh pr close "$pr" --repo "$REPO" --delete-branch --comment "Closed by release wave $WAVE: $1" > /dev/null \
    || echo "::warning::$REPO: #$pr could not be closed"
}

set -E
trap 'outcome late "the update stopped; its log says why"' ERR

git fetch -q origin main
[[ "$(git rev-parse origin/main)" = "$SHA" ]] || outcome nothing "main moved since the wave took it"
git checkout -q -B "$branch" origin/main
merges_here || outcome nothing "$kept"
[[ -n "${PUBRULES:-}" ]] || outcome nothing "it runs no pubrules that can move its pins"

code=0
said=$("$PUBRULES" wave-pins --versions "$VERSIONS" --body "$body" 2> "$body.err") || code=$?
if (( code != 0 )); then
  cat "$body.err" >&2
  outcome nothing "its pins stay: $(tail -n 1 "$body.err" | sed 's/^pubrules: wave-pins: //')"
fi
moved=$(tail -n 1 <<<"$said" | jq -ce '{moved: (.moved | arrays), outside: (.outside | arrays), waived: (.waived | arrays)}')
head=$(git rev-parse HEAD)
if [[ "$head" = "$SHA" ]]; then
  head=""
  outcome nothing "it already has every version it uses"
fi

# One an earlier wave left open is closed: the engine takes no commit but this run's.
old=$(gh pr list --repo "$REPO" --head "$branch" --state open --json number --jq '.[0].number // empty')
if [[ -n "$old" ]]; then
  pr=$old
  shut "a newer wave makes its own."
  pr=""
fi
git push -q --force origin "$branch"
url=$(gh pr create --repo "$REPO" --head "$branch" --base main \
  --title "Release wave $WAVE, before tier $TIER: the versions it released" --body-file "$body")
pr=${url##*/}

if ! wait_ci "$head"; then
  why=$failed
  if [[ -n "$unfinished" ]]; then
    shut "its CI did not end in time."
    outcome late "$why"
  fi
  shut "its CI failed with the new versions."
  outcome red "$why"
fi
merge_green "$pr" "$head"
[[ -z "$merged" ]] || outcome merged ""
if [[ "$settled" = dropped ]]; then
  shut "the merge queue did not take it."
  outcome red "$handed"
fi
shut "it did not merge in time."
outcome late "$handed"
