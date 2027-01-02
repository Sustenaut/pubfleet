#!/usr/bin/env bash
# One governed repository's nightly update, the half that makes the commits; run in its clone by the
# nightly workflow, in a job without the App's key. update.sh, in the next job, makes the pull
# request of what this hands over. See make.sh.
#
# `pubrules nightly` makes the commits, and the floors go on top. Where there is more than the pins,
# the pins alone are made too, on a branch of their own: update.sh tries those when CI fails with
# the rest.
#
# Env: what make.sh reads, PUBREL (its latest release), GH_TOKEN (only reads), and optionally
# NIGHTLY_RESULT (where pubrules writes what it found).
set -euo pipefail

summary=${GITHUB_STEP_SUMMARY:-/dev/null}

. "$(dirname "$0")/make.sh"

git checkout -q -B full origin/main
# Never to an older pubrules than main already runs: the open pull request, if any,
# is left for a night whose pubrules is new enough.
if ! why=$("$(dirname "$0")/not-backwards.sh" .); then
  echo "$REPO: $why." >> "$summary"
  echo "::warning::$REPO: $why"
  skipped=true
  hand_over
  exit 0
fi
made=$(pubrules nightly --pubrel "$PUBREL" --body "$body" ${NIGHTLY_RESULT:+--result "$NIGHTLY_RESULT"} | tail -n 1)
# The floors last, on the bumps: see floors_commit in make.sh.
cp "$body" "$body.base"
if [[ -n "$made" ]] && floors_commit; then
  made+=" floors"
  { printf '\n## Advisory floors\n\n'; sed 's/^/- /' <<<"$floors_report"; } >> "$body"
fi
[[ -n "$made" ]] || { hand_over; exit 0; }
tree=$(git rev-parse 'HEAD^{tree}')
mark() { printf '\n<!-- pubrules-nightly tree=%s -->\n' "$tree" >> "$1"; }

read -ra commits <<<"$made"
if [[ "${commits[0]}" = pins ]] && [[ ${#commits[@]} -gt 1 ]] && [[ "$made" != "pins floors" ]]; then
  pins=pins
  git branch -q -f pins "HEAD~$(( ${#commits[@]} - 1 ))"
  cp "$body.base" "$body.pins"
  # The floors go with the pins alone too: without them CI fails on the advisory.
  if [[ "${commits[-1]}" = floors ]]; then
    git checkout -q pins
    # The body lists what this apply raised, not the first one's.
    if floors_commit; then
      pins+=" floors"
      { printf '\n## Advisory floors\n\n'; sed 's/^/- /' <<<"$floors_report"; } >> "$body.pins"
    fi
  fi
  mark "$body.pins"
fi
mark "$body"
hand_over
