#!/usr/bin/env bash
# One governed repository's nightly pull request; run in its clone by the
# nightly workflow. See .github/workflows/nightly.yml.
#
# Env: REPO (owner/name), PUBREL and PUB (their latest releases), GH_TOKEN
# (may push and open pull requests there), RUN_URL, and optionally FLOORS (the
# fleet's floors file), TOLD (lib.sh, tell), NIGHTLY_RESULT (lib.sh, name_causes), MERGED_FILE (lib.sh, hand_on), and
# CLIENT_ID and APP_KEY (lib.sh, fresh_token).
set -euo pipefail

branch=pubrules-nightly
body=$(mktemp)
summary=${GITHUB_STEP_SUMMARY:-/dev/null}

. "$(dirname "$0")/lib.sh"

# A step that fails before the pull request is made or updated says so in the
# summary, apart from a pull request whose CI fails, which is said below.
set -E
trap 'echo "$REPO: the nightly stopped before its pull request; the job log says why." >> "$summary"' ERR

# Main as it is now: the security pass may have merged since the clone.
git fetch -q origin main
git checkout -q -B "$branch" origin/main
# Never to an older pubrules than main already runs: the open pull request, if any,
# is left for a night whose pubrules is new enough.
if ! why=$("$(dirname "$0")/not-backwards.sh" .); then
  echo "$REPO: $why." >> "$summary"
  echo "::warning::$REPO: $why"
  exit 0
fi
# While the security pass's pull request is open, the bumps wait: the floors
# land first, on a main the bumps then start from (the same night, where it merged).
# security.sh says so from the third night, so a stuck one can't hold them back unseen.
security=$(gh pr list --repo "$REPO" --head pubrules-security --state open --json number --jq '.[0].number // empty')
if [[ -n "$security" ]]; then
  echo "$REPO: the bumps wait for the advisory floors' [#$security](https://github.com/$REPO/pull/$security)." >> "$summary"
  exit 0
fi
made=$(pubrules nightly --pubrel "$PUBREL" --body "$body" ${NIGHTLY_RESULT:+--result "$NIGHTLY_RESULT"} | tail -n 1)
# The floors last, on the bumps: see floors_commit in lib.sh.
cp "$body" "$body.base"
if [[ -n "$made" ]] && floors_commit; then
  made+=" floors"
  { printf '\n## Advisory floors\n\n'; sed 's/^/- /' <<<"$floors_report"; } >> "$body"
fi
# The pull request that is open, and since when.
open=$(gh pr list --repo "$REPO" --head "$branch" --state open --json number,createdAt --jq '.[0] // empty | "\(.number) \(.createdAt)"')
pr=${open%% *}
since=""
[[ "$open" != *" "* ]] || since=${open#* }

if [[ -z "$made" ]]; then
  echo "$REPO: nothing to update." >> "$summary"
  if [[ -n "$pr" ]]; then
    gh pr close "$pr" --repo "$REPO" --delete-branch \
      --comment "Closed by the nightly: main has everything this pull request carried."
  fi
  name_causes "" pr
  if [[ "$left_causes" != "[]" ]]; then
    only_left=true
    tell person "nothing to update, and a lock that can't move" ""
  fi
  exit 0
fi

# The same change as the open pull request's: leave it and its CI alone, unless it is
# green and the nightly merges here (hand_on_open).
tree=$(git rev-parse 'HEAD^{tree}')
printf '\n<!-- pubrules-nightly tree=%s -->\n' "$tree" >> "$body"
# The body is read whole before grep: `gh ... | grep -q` under pipefail fails when grep
# stops at the match and gh, still writing, dies of SIGPIPE, so a match read as none.
if [[ -n "$pr" ]] && grep -qF "tree=$tree" <<<"$(gh pr view "$pr" --repo "$REPO" --json body --jq .body)"; then
  if hand_on_open "$pr" "$branch"; then
    echo "$REPO: [#$pr](https://github.com/$REPO/pull/$pr) already carried tonight's update: $handed." >> "$summary"
    tell "$state" "updates were open and green, $handed" "$pr"
    exit 0
  fi
  echo "$REPO: #$pr already carries tonight's update." >> "$summary"
  # It is as red as it was, or still waits for a runner: said again, or nobody hears of it.
  open_head=$(git rev-parse "origin/$branch")
  red=$(red_runs "$open_head")
  name_causes "$open_head" pr "$pr"
  if [[ "$left_causes" != "[]" ]]; then
    said_by_cause "$red"
    if [[ -n "$red" ]]; then tell failed "updates still fail: $red" "$pr"
    else tell person "updates are open, and can't all be made or tested" "$pr"; fi
  fi
  exit 0
fi

head=$(git rev-parse HEAD)
git push -q --force origin "$branch"
if [[ -n "$pr" ]]; then
  gh pr edit "$pr" --repo "$REPO" --body-file "$body"
else
  url=$(gh pr create --repo "$REPO" --head "$branch" --base main \
    --title "Nightly: latest pub* releases and dependency updates" --body-file "$body")
  pr=${url##*/}
fi
link="https://github.com/$REPO/pull/$pr"
echo "$REPO: [#$pr]($link), commits: $made." >> "$summary"
trap - ERR

if wait_ci "$head"; then
  name_causes "" pr "$pr"
  hand_on "$pr" "$head"
  echo "$REPO: [#$pr]($link) is green: $handed." >> "$summary"
  tell "$state" "updates are green ($made), $handed" "$pr"
  exit 0
fi
with_updates=$failed
name_causes "$head" pr "$pr"
said_by_cause "$with_updates"

# Re-test the pins alone: if they pass, the dependency updates caused the
# failure and stay out. Where no job began, none would for the pins either.
read -ra commits <<<"$made"
if [[ "${commits[0]}" = pins ]] && [[ ${#commits[@]} -gt 1 ]] \
    && ! [[ "${made}" = "pins floors" ]] && ! only_causes nightly/no-job; then
  pins=$(git rev-parse "HEAD~$(( ${#commits[@]} - 1 ))")
  # The floors go with the pins alone too: without them CI fails on the advisory.
  if [[ "${commits[-1]}" = floors ]]; then
    git checkout -q --detach "$pins"
    # The body lists what this apply raised, not the first one's.
    cp "$body.base" "$body"
    if floors_commit; then
      pins=$(git rev-parse HEAD)
      { printf '\n## Advisory floors\n\n'; sed 's/^/- /' <<<"$floors_report"; } >> "$body"
    fi
    printf '\n<!-- pubrules-nightly tree=%s -->\n' "$tree" >> "$body"
    git checkout -q "$branch"
  fi
  git push -q --force origin "$pins:$branch"
  if wait_ci "$pins"; then
    { cat "$body"; printf '\n## Dependency updates dropped\n\nWith them CI failed (%s); without them it passes, so this pull request carries the pins alone.\n' "$with_updates"; } > "$body.new"
    gh pr edit "$pr" --repo "$REPO" --body-file "$body.new"
    left_causes="[]"
    only_left=false
    hand_on "$pr" "$pins"
    echo "$REPO: [#$pr]($link) is green with the pins alone: $handed." >> "$summary"
    tell "$state" "updates are green with the pub* pins alone, $handed; the dependency updates failed CI ($with_updates) and were dropped" "$pr"
    exit 0
  fi
  git push -q --force origin "$head:$branch"
  echo "$REPO: [#$pr]($link) is made, and its CI fails with the dependency updates ($with_updates) and without them ($failed)." >> "$summary"
  tell failed "updates fail, with the dependency updates ($with_updates) and without them ($failed)" "$pr"
  exit 1
fi
echo "$REPO: [#$pr]($link) is made, and its CI fails: $with_updates" >> "$summary"
tell failed "updates fail: $with_updates" "$pr"
exit 1
