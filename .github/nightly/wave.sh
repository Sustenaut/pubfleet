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
# PUBRULES (the pubrules that moves the pins, wave-pubrules.sh's), LACKS (why there is none, where
# that is known), and what lib.sh reads.
#
# OUTCOME gets one JSON object: `repository`, `outcome`, `why`, `head` (the commit it made), `merge`
# (the merge commit), `pr`, and what `pubrules wave-pins` said it moved. The outcomes:
#   merged   main has the new versions
#   nothing  no update was needed, or none may be made here: the repository goes on as it is
#   red      its CI, or the merge queue's, failed with the new versions
#   late     no answer about the new versions: CI or the merge didn't end in time, or GitHub refused
# After `red` and `late` the pull request is closed, so it can't merge behind the wave's back, and
# read again (wave-close.sh): one that merged just before is `merged`. From the moment there is one,
# OUTCOME says `late`, so an update that is stopped has left its pull request's number.
set -euo pipefail

body=$(mktemp)
moved='{"moved": [], "outside": [], "waived": [], "no_wheel": []}'
pr=""
head=""
merged=""
made=""  # from the push on, a pull request may be there
export CI_LOOKS=${CI_LOOKS:-45} QUEUE_LOOKS=${QUEUE_LOOKS:-18}

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/wave-close.sh"

# OUTCOME written: $1 the outcome, $2 why.
answer() {
  jq -cn --arg repository "$REPO" --arg outcome "$1" --arg why "$2" --arg head "$head" --arg merge "$merged" \
    --arg pr "$pr" --argjson moved "$moved" '{$repository, $outcome, $why, $head, $merge, $pr} + $moved' > "$OUTCOME"
}

# The answer, and the end.
outcome() {
  trap - ERR
  answer "$1" "$2"
  echo "$REPO: $1${2:+ ($2)}" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  exit 0
}

# The end of an update that did not merge: $1 the outcome, $2 why, $3 what its pull request is told.
give_up() {
  trap - ERR
  close_it "$pr" "$3"
  case "$became" in
    merged) outcome merged "" ;;
    open) outcome "$1" "$2; its pull request #$pr is still open" ;;
    *) outcome "$1" "$2" ;;
  esac
}

# A command that failed where nothing expects it. One inside $( ) fails its assignment too, and only
# that one counts: in the subshell this would write its words into the variable.
stopped() {
  (( BASH_SUBSHELL == 0 )) || return 0
  trap - ERR
  set +e
  # gh may have made the pull request and lost the answer.
  [[ -n "$pr" || -z "$made" ]] || pr=$(open_ones | head -n 1)
  [[ -z "$pr" ]] || give_up late "the update stopped; its log says why" "its update stopped."
  outcome late "the update stopped; its log says why"
}

set -E
trap stopped ERR

git fetch -q origin main
[[ "$(git rev-parse origin/main)" = "$SHA" ]] || outcome nothing "main moved since the wave took it"
git checkout -q -B "$branch" origin/main
merges_here || outcome nothing "$kept"
[[ -n "${PUBRULES:-}" ]] || outcome nothing "${LACKS:-it runs no pubrules that can move its pins}"

code=0
said=$("$PUBRULES" wave-pins --versions "$VERSIONS" --body "$body" 2> "$body.err") || code=$?
if (( code != 0 )); then
  cat "$body.err" >&2
  outcome nothing "its pins stay: $(tail -n 1 "$body.err" | sed 's/^pubrules: wave-pins: //')"
fi
moved=$(tail -n 1 <<<"$said" | jq -ce '{moved: (.moved | arrays), outside: (.outside | arrays), waived: (.waived | arrays), no_wheel: (.no_wheel | arrays)}')
head=$(git rev-parse HEAD)
if [[ "$head" = "$SHA" ]]; then
  head=""
  outcome nothing "it already has every version it uses"
fi

# One an earlier wave left open is closed first: the push would put this commit on it.
olds=$(open_ones)
for old in $olds; do
  close_it "$old" "a newer wave makes its own."
  [[ "$became" = closed ]] || outcome nothing "#$old, of an earlier wave, is $became"
done
merged=""
made=1
git push -q --force origin "$branch"
url=$(gh pr create --repo "$REPO" --head "$branch" --base main \
  --title "Release wave $WAVE, before tier $TIER: the versions it released" --body-file "$body")
pr=${url##*/}
answer late "its job stopped before it had an answer"

if ! wait_ci "$head"; then
  [[ -z "$unfinished" ]] || give_up late "$failed" "its CI did not end in time."
  give_up red "$failed" "its CI failed with the new versions."
fi
merge_green "$pr" "$head"
[[ -z "$merged" ]] || outcome merged ""
why=${handed%%[:;]*}  # what follows is for the nightly's reader
[[ "$settled" != dropped ]] || give_up red "$why" "the merge queue did not take it."
give_up late "$why" "it did not merge in time."
