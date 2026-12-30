#!/usr/bin/env bash
# No pull request of a release wave's update stays open behind the wave's back. wave.sh sources
# this for its own ends. Run by itself, after wave.sh, it does the same for one that was stopped
# (its step ran out of time, the run was cancelled): it closes what is open on pubrules-wave, and
# where the update turns out to have merged, OUTCOME says so.
#
#   REPO=owner/name OUTCOME=FILE WAVE=ID GH_TOKEN=... wave-close.sh
set -euo pipefail

branch=pubrules-wave

# The open pull requests on that branch, never a fork's of the same name.
open_ones() {
  gh pr list --repo "$REPO" --head "$branch" --state open --json number,isCrossRepository \
    --jq '.[] | select(.isCrossRepository | not) | .number'
}

# Closes #$1, saying $2, and looks whether it is closed: one try may fail, or come after the merge.
# Sets $became to closed, merged or open, and $merged to the merge commit of a merged one.
close_it() {
  local look
  became=open
  for _ in 1 2 3 4 5; do
    fresh_token
    gh pr close "$1" --repo "$REPO" --delete-branch --comment "Closed by release wave $WAVE: $2" > /dev/null || true
    look=$(gh api "repos/$REPO/pulls/$1" --jq '"\(.state) \(.merged) \(.merge_commit_sha // "")"') || look=""
    case "$look" in
      "closed true "*) became=merged; merged=${look##* }; return 0 ;;
      "closed false "*) became=closed; return 0 ;;
    esac
    sleep 10
  done
  echo "::warning::$REPO: #$1 could not be closed"
}

[[ "${BASH_SOURCE[0]}" = "$0" ]] || return 0

. "$(dirname "$0")/lib.sh"
merged=""
pr=""
[[ ! -s "$OUTCOME" ]] || pr=$(jq -r 'select(.outcome == "late") | .pr // empty' "$OUTCOME")
numbers=$(open_ones) || numbers=""
for number in $(printf '%s\n' "$pr" "$numbers" | sort -un); do
  close_it "$number" "its update was stopped."
  if [[ "$number" = "$pr" ]]; then  # wave.sh may have said that it is still open
    jq -c --arg became "$became" --arg merge "$merged" '"; its pull request #\(.pr) is still open" as $open
      | .why |= rtrimstr($open)
      | if $became == "merged" then .outcome = "merged" | .why = "" | .merge = $merge
        elif $became == "open" then .why += $open else . end' "$OUTCOME" > "$OUTCOME.new"
    mv "$OUTCOME.new" "$OUTCOME"
  fi
done
