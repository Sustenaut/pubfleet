#!/usr/bin/env bash
# The package reports of one governed repository's nightly pull requests, for the run's one
# message. Run by the nightly workflow after security.sh and update.sh. See
# .github/workflows/nightly.yml.
#
# For each pull request the night told of it finds the third-party run on its head
# (third-party.yml; a repository without that workflow is passed over) and writes to $REPORTS a
# line of what its report says (pubfleet third-party --told): how many versions are new, and
# which are to look at. Where there is none to read, the line says why:
#
#   pending     the run has not ended, or there is none on the head yet
#   failed      the run did not succeed
#   unstarted   GitHub started no machine for it, as in a private repository without minutes
#   unreadable  GitHub, or the report, could not be read
#
# A run that left no report found nothing new, and is no line. It waits for nothing, and
# whatever goes wrong is said in the message and fails nothing: the report is for a person.
#
# Env: REPO (owner/name), TOLD (lib.sh, tell), REPORTS (the file to write), GH_TOKEN (reads
# its pull requests, runs and artifacts, and nothing else).
set -uo pipefail

: > "$REPORTS"
zip=$(mktemp)
most=60000000  # bytes: a report is at most 50 MB before it is packed (third_party_told.py)

none() {  # none PR RUN WHY; RUN is empty where there is none
  jq -cn --arg repo "$REPO" --argjson pr "$1" --argjson run "${2:-null}" --arg why "$3" '{$repo, $pr, $run, $why}' >> "$REPORTS"
}

one() {  # one PR
  local pr=$1 head found run status ended jobs artifact size
  head=$(gh api "repos/$REPO/pulls/$pr" --jq .head.sha) && [[ "$head" =~ ^[0-9a-f]{40}$ ]] \
    && found=$(gh api "repos/$REPO/actions/runs?head_sha=$head&event=pull_request&per_page=100" \
      --jq '[.workflow_runs[] | select(.name == "third-party")] | max_by(.id) | select(. != null) | "\(.id) \(.status) \(.conclusion)"') \
    || { none "$pr" "" unreadable; return; }
  [[ -n "$found" ]] || { none "$pr" "" pending; return; }
  read -r run status ended <<<"$found"
  [[ "$status" == completed ]] || { none "$pr" "$run" pending; return; }
  if [[ "$ended" != success ]]; then
    # A job no machine took has no runner and no steps.
    jobs=$(gh api "repos/$REPO/actions/runs/$run/jobs?per_page=100" \
      --jq '[.jobs[] | select(.conclusion == "failure")] | length > 0 and all(.[]; (.runner_id // 0) == 0 and (.steps // []) == [])') || jobs=
    if [[ "$jobs" == true ]]; then none "$pr" "$run" unstarted; else none "$pr" "$run" failed; fi
    return
  fi
  found=$(gh api "repos/$REPO/actions/runs/$run/artifacts?name=third-party-report" \
    --jq '.artifacts[0] | select(. != null) | "\(.id) \(.size_in_bytes)"') || { none "$pr" "$run" unreadable; return; }
  [[ -n "$found" ]] || return 0  # no version is new
  read -r artifact size <<<"$found"
  if ! { [[ "$size" =~ ^[0-9]+$ ]] && ((size <= most)) \
      && gh api "repos/$REPO/actions/artifacts/$artifact/zip" > "$zip" \
      && python -I -m pubfleet.cli third-party --told "$zip" --repo "$REPO" --pr "$pr" --run "$run" >> "$REPORTS"; }; then
    none "$pr" "$run" unreadable
  fi
}

prs=$(jq -r '.pr // "" | select(test("\\A[0-9]+\\z"))' "$TOLD" | sort -un)
[[ -n "$prs" ]] || exit 0
# Which repositories have the report: pubfleet's own calls it from a file of another name.
has=$(gh api "repos/$REPO/actions/workflows?per_page=100" --jq 'any(.workflows[]; .name == "third-party" and .state == "active")') || has=unknown
[[ "$has" != false ]] || exit 0
for pr in $prs; do
  if [[ "$has" == true ]]; then one "$pr"; else none "$pr" "" unreadable; fi
done
exit 0
