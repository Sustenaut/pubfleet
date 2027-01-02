#!/usr/bin/env bash
# The nightly's first pass in one governed repository: the advisory floors.
# Run in its clone by the nightly workflow, before update.sh. See
# .github/workflows/nightly.yml.
#
# It runs `pubfleet heal floors FLOORS` on a branch made fresh from main every
# night, pubrules-security, and keeps one pull request there: the locked
# copies the floors raised, and those it could not (a requirement that excludes
# the floor, a crate cargo vet does not cover yet, a repository whose pinned
# pubrules predates floors). A green one is merged where the nightly merges (hand_on in
# lib.sh), and the bumps follow the same night; while it is open, update.sh leaves
# them for another night. From its third night open, the night's message says
# that the bumps are waiting on it. Each package pubrel releases gets a `security` change
# row in the same commit (`pubrules record --category security`).
#
# A repair whose rule is on trial (mode propose, HEALING) makes the pull request a person's:
# green or not, the nightly doesn't merge it, and the message says that it waits and since when.
#
# A repository where only floors.json itself would change gets no pull request here: the
# bumps' own (update.sh) brings the file along.
#
# Env: REPO (owner/name), FLOORS (the fleet's floors file; none: no pass), HEALING (its healing rules; none: no repair),
# GH_TOKEN (may push and open pull requests there), and optionally TOLD (lib.sh, tell)
# and MERGED_FILE (lib.sh, hand_on), CLIENT_ID and APP_KEY (lib.sh, fresh_token). NOW (seconds since the epoch) stands in for the clock in tests.
set -euo pipefail

branch=pubrules-security
summary=${GITHUB_STEP_SUMMARY:-/dev/null}
# The night from which an open pull request's line says the bumps wait on it.
ESCALATE=3

. "$(dirname "$0")/lib.sh"

if [[ -z "${FLOORS:-}" ]] || [[ ! -f "$FLOORS" ]]; then
  echo "$REPO: no floors file was handed in, so no security pass." >> "$summary"
  exit 0
fi

set -E
trap 'echo "$REPO: the security pass stopped before its pull request; the job log says why." >> "$summary"' ERR

git checkout -q -B "$branch" origin/main
report=$(raise_here)
raised_here
moved=$(grep -v '^left: ' <<<"$report" || true)
left=$(grep '^left: ' <<<"$report" | sed 's/^left: //' || true)
open=$(gh pr list --repo "$REPO" --head "$branch" --state open --json number,createdAt \
  --jq '.[0] // empty | "\(.number) \(.createdAt)"')
pr=${open%% *}
since=""
[[ -z "$open" ]] || since=${open#* }

changed=$(git status --porcelain)
# floors.json alone fixes nothing here. A pull request for it would hold the bumps back while
# it is open, every night a floor is new where a person merges, and would redeploy a service at
# whatever hour a security pass runs by itself: the bumps' pull request carries the file in.
if [[ "${changed:3}" == floors.json ]]; then
  git checkout -q -f "$branch" && git clean -qfd
  changed=""
fi

if [[ -z "$changed" ]]; then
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

git add -A
commit=(git -c user.name="pubrules nightly" -c user.email=noreply@github.com commit -q)
"${commit[@]}" -m "Advisory floors" -m "$report"
# The marker is the floors' own tree, taken before the change rows: a row's file is
# named by the time it was written, so it differs every night for the same floors.
tree=$(git rev-parse 'HEAD^{tree}')
# A security row for each package pubrel says the commit needs one for, in the same
# commit. This pubrules is the fleet's latest, whatever the repository pins.
# A row that could not be recorded withholds no floor: the pull request still goes up,
# its CI's pubrel check is red for the row, and the body says why.
if ! recorded=$(PUBRULES_ANY_VERSION=1 pubrules record --category security \
    "Raise locked dependencies to the fleet's advisory floors" 2>&1); then
  why=$(tail -n 1 <<<"$recorded")
  echo "::warning::$REPO: change row not recorded: $why"
  git checkout -q -- . && git clean -qfd
  left+="${left:+$'\n'}change row not recorded: $why"
elif [[ -n "$(git status --porcelain)" ]]; then
  git add -A
  "${commit[@]}" --amend --no-edit
fi

body=$(mktemp)
{
  echo "The fleet's advisory floors, applied by \`pubfleet heal floors\` on a branch made from main tonight."
  echo
  echo "## Raised"
  echo
  sed 's/^/- /' <<<"$moved"
  if [[ -n "$left" ]]; then
    echo
    echo "## Left, for a person"
    echo
    sed 's/^/- /' <<<"$left"
  fi
  if [[ -n "$on_trial" ]]; then
    echo
    echo "## On trial"
    echo
    echo "A person merges this one: the rule for a repair in it is at \`propose\` ($on_trial)."
  fi
  echo
  echo "Recreated from main every night. While it is open, the nightly's bumps wait for it."
} > "$body"
printf '\n<!-- pubrules-security tree=%s -->\n' "$tree" >> "$body"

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

head=$(git rev-parse HEAD)
git push -q --force origin "$branch"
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
