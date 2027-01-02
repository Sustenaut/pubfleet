#!/usr/bin/env bash
# The nightly's first pass in one governed repository, the half that makes the commit: the advisory
# floors. Run in its clone by the nightly workflow, in a job without the App's key. security.sh, in
# the next job, makes the pull request of what this hands over. See make.sh.
#
# It runs `pubfleet heal floors FLOORS` on a branch made fresh from main every night, and commits the
# locked copies the floors raised; the body lists them, and those it could not raise (a requirement
# that excludes the floor, a crate cargo vet does not cover yet, a repository whose pinned
# pubrules predates floors). Each package pubrel releases gets a `security` change
# row in the same commit (`pubrules record --category security`).
#
# A repository where only floors.json itself would change gets no commit here: the
# bumps' own (update-make.sh) brings the file along.
#
# Env: what make.sh reads; HEALING none: no repair.
set -euo pipefail

. "$(dirname "$0")/make.sh"

git checkout -q -B full origin/main
report=$(raise_here)
raised_here
moved=$(grep -v '^left: ' <<<"$report" || true)
left=$(grep '^left: ' <<<"$report" | sed 's/^left: //' || true)

changed=$(git status --porcelain)
# floors.json alone fixes nothing here. A pull request for it would hold the bumps back while
# it is open, every night a floor is new where a person merges, and would redeploy a service at
# whatever hour a security pass runs by itself: the bumps' pull request carries the file in.
if [[ "${changed:3}" == floors.json ]]; then
  git checkout -q -f full && git clean -qfd
  changed=""
fi

if [[ -z "$changed" ]]; then
  hand_over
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

made=floors
hand_over
