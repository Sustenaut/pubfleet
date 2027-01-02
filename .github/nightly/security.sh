#!/usr/bin/env bash
# The nightly's first pass in one governed repository, the half that holds the App's key: the pull
# request of the advisory floors. Run in its clone by the nightly workflow, before the bumps, on what
# security-make.sh made in the job before. It runs none of the repository's code. See
# .github/workflows/nightly.yml.
#
# It keeps one pull request, on pubrules-security, made from main every night. A green one is merged
# where the nightly merges (hand_on in
# lib.sh), and the bumps follow the same night; while it is open, they wait
# for another night. From its third night open, the night's message says
# that the bumps are waiting on it.
#
# A repair whose rule is on trial (mode propose, HEALING) makes the pull request a person's:
# green or not, the nightly doesn't merge it, and the message says that it waits and since when.
#
# Env: REPO (owner/name), HANDOVER (lib.sh, take),
# GH_TOKEN (may push and open pull requests there), and optionally TOLD (lib.sh, tell)
# and MERGED_FILE (lib.sh, hand_on), CLIENT_ID and APP_KEY (lib.sh, fresh_token). NOW (seconds since the epoch) stands in for the clock in tests.
set -euo pipefail

branch=pubrules-security
body=$(mktemp)
summary=${GITHUB_STEP_SUMMARY:-/dev/null}
# The night from which an open pull request's line says the bumps wait on it.
ESCALATE=3

. "$(dirname "$0")/lib.sh"

set -E
trap 'echo "$REPO: the security pass stopped before its pull request; the job log says why." >> "$summary"' ERR

take
open=$(gh pr list --repo "$REPO" --head "$branch" --state open --json number,createdAt \
  --jq '.[0] // empty | "\(.number) \(.createdAt)"')
pr=${open%% *}
since=""
[[ -z "$open" ]] || since=${open#* }

if [[ -z "$made" ]]; then
  if [[ -n "$left" ]]; then
    printf '%s: no locked copy moved; left:\n%s\n' "$REPO" "$left" >> "$summary"
    only_left=true tell person "advisory floors left without a pull request: ${left//$'\n'/; }"
  else
    echo "$REPO: no locked copy is below a floor." >> "$summary"
  fi
  if [[ -n "$pr" ]]; then
    gh pr close "$pr" --repo "$REPO" --delete-branch \
      --comment "Closed by the nightly: main is at or above every advisory floor."
  fi
  exit 0
fi

nights=0
if [[ -n "$open" ]]; then
  created=$(date -d "${open#* }" +%s)
  nights=$(( (${NOW:-$(date +%s)} - created) / 86400 + 1 ))
fi
waiting=""
if (( nights >= ESCALATE )); then
  waiting="; open for $nights nights, and the bumps wait on it"
fi

# The body is read whole before grep: `gh ... | grep -q` under pipefail fails when grep
# stops at the match and gh, still writing, dies of SIGPIPE, so a match read as none.
if [[ -n "$pr" ]] && grep -qF "tree=$tree" <<<"$(gh pr view "$pr" --repo "$REPO" --json body --jq .body)"; then
  if [[ -n "$on_trial" ]]; then
    head=$(git rev-parse "origin/$branch")
    red=$(red_runs "$head")
    if [[ -n "$red" ]]; then
      name_causes "$head" pr "$pr"
      tell failed "advisory floors fail, with a repair on trial ($on_trial): $red; the bumps wait on it since ${since%%T*}" "$pr"
    elif ci_passed "$head"; then
      tell person "advisory floors are green, with a repair on trial ($on_trial): merge it when you are ready; the bumps wait on it since ${since%%T*}" "$pr"
    else
      tell person "advisory floors carry a repair on trial ($on_trial), and its CI has not finished: merge it when it is green; the bumps wait on it since ${since%%T*}" "$pr"
    fi
    exit 0
  fi
  if hand_on_open "$pr" "$branch"; then
    echo "$REPO: [#$pr](https://github.com/$REPO/pull/$pr) already carried tonight's floors: $handed." >> "$summary"
    [[ -z "$merged" ]] || waiting=""
    tell "$state" "advisory floors were open and green, $handed$waiting" "$pr"
    exit 0
  fi
  echo "$REPO: [#$pr](https://github.com/$REPO/pull/$pr) already carries tonight's floors." >> "$summary"
  red=$(red_runs "$(git rev-parse "origin/$branch")")
  if [[ -n "$red" ]]; then
    name_causes "$(git rev-parse "origin/$branch")" pr "$pr"
    tell failed "advisory floors still fail: $red$waiting" "$pr"
    exit 0
  fi
  [[ -z "$waiting" ]] || tell person "advisory floors want a merge$waiting" "$pr"
  exit 0
fi

head=$full
git push -q --force origin "$head:refs/heads/$branch"
if [[ -n "$pr" ]]; then
  gh pr edit "$pr" --repo "$REPO" --body-file "$body"
else
  url=$(gh pr create --repo "$REPO" --head "$branch" --base main \
    --title "Security: advisory floors" --body-file "$body")
  pr=${url##*/}
fi
link="https://github.com/$REPO/pull/$pr"
echo "$REPO: [#$pr]($link), advisory floors." >> "$summary"
trap - ERR

if wait_ci "$head"; then
  if [[ -n "$on_trial" ]]; then
    echo "$REPO: [#$pr]($link) is green, with a repair on trial: a person merges it." >> "$summary"
    tell person "advisory floors are green, with a repair on trial ($on_trial): merge it when you are ready; the bumps wait on it${since:+ since ${since%%T*}}" "$pr"
    exit 0
  fi
  hand_on "$pr" "$head"
  [[ -z "$merged" ]] || waiting=""
  echo "$REPO: [#$pr]($link) is green: $handed." >> "$summary"
  tell "$state" "advisory floors are green, $handed$waiting" "$pr"
  exit 0
fi
echo "$REPO: [#$pr]($link) is made, and its CI fails: $failed" >> "$summary"
name_causes "$head" pr "$pr"
tell failed "advisory floors fail: $failed$waiting" "$pr"
exit 1
