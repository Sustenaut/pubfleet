#!/usr/bin/env bash
# What the scripts that make the nightly's commits share (security-make.sh, update-make.sh): raising
# the clone to the fleet's floors, the floors commit on top of the bumps, and handing the
# commits over. Sourced, not run.
#
# These scripts run the code of packages they have just moved (npm, cargo, pip), so their job has no
# key: it can only read the one repository. It makes commits and writes them, with what is to be said
# of them, to one file, $HANDOVER. The job that holds the key reads that file as data (take in
# lib.sh), pushes, waits for CI and merges (security.sh, update.sh).
#
# Env: REPO, HANDOVER, and optionally FLOORS (the fleet's floors file) and HEALING (its healing rules).

made=""         # the commits made, a word each; none: nothing to do
pins=""         # the same of the branch pins
skipped=false   # whether this night leaves the repository as it is
left=""         # what was left below a floor, a line each
left_causes="[]"
on_trial=""
tree=""         # what the pull request's body is marked with, to know the same change again
body=$(mktemp)  # its body, and with .pins after it the one for the pins alone

# Writes $HANDOVER: the above, and the branches full, and pins where there is one, as a git bundle.
hand_over() {
  local bundle
  bundle=$(mktemp)
  [[ -z "$made" ]] || git bundle create -q "$bundle" refs/heads/full ${pins:+refs/heads/pins} ^origin/main
  [[ -f "$body.pins" ]] || : > "$body.pins"
  base64 -w0 "$bundle" > "$bundle.64"
  [[ -s "${NIGHTLY_RESULT:-}" ]] || NIGHTLY_RESULT=/dev/null
  jq -n --arg made "$made" --arg pins "$pins" --argjson skipped "$skipped" --arg tree "$tree" --arg left "$left" \
    --argjson left_causes "$left_causes" --arg on_trial "$on_trial" --rawfile body "$body" --rawfile pins_body "$body.pins" \
    --slurpfile result "$NIGHTLY_RESULT" --rawfile commits "$bundle.64" \
    '{$made, $pins, $skipped, $tree, $left, $left_causes, $on_trial, $body, $pins_body, result: $result[0], $commits}' > "$HANDOVER"
}

# Raises the clone to the fleet's floors, and repairs by the healing rules what an update
# alone can't raise; with --no-trial, by no rule a person must merge. Prints what moved and
# what was left. raised_here then reads what it wrote of the causes.
healed=$(mktemp)
raise_here() {
  echo '{"repaired": [], "left": []}' > "$healed"
  pubfleet heal floors "$FLOORS" ${HEALING:+--rules "$HEALING"} "$@" --output "$healed"
}

# Sets $left_causes to what was left, as JSON, and $on_trial to what the repairs a person
# still merges were for (mode propose), empty when there is none.
raised_here() {
  left_causes=$(jq -c '[.left[] | {cause, says, about, floor, since} | with_entries(select((.value // "") != ""))] | unique' "$healed")
  on_trial=$(jq -r '[.repaired[] | select(.mode == "propose") | "\(.about): \(.says)"] | unique | join("; ")' "$healed")
}

# The fleet's advisory floors, as one more commit on HEAD, "Advisory floors", with
# a security change row where pubrel wants one. Returns 1 when there is no floors
# file or nothing changed. Sets $floors_report to what raise_here said. No repair on trial goes
# in here (mode propose): this pull request merges by itself.
# update-make.sh runs it after the bumps, so a repository whose pinned pubrules predated
# floors gets them in the same pull request that moves the pin (the security pass
# skips such a repository), and no update leaves a floored copy below its floor.
floors_commit() {
  floors_report=""
  [[ -n "${FLOORS:-}" ]] && [[ -f "$FLOORS" ]] || return 1
  if ! floors_report=$(raise_here --no-trial 2>&1); then
    echo "::warning::$REPO: raising the floors failed: $(tail -n 1 <<<"$floors_report")"
    git checkout -q -- . && git clean -qfd
    floors_report=""
    return 1
  fi
  [[ -n "$(git status --porcelain)" ]] || return 1
  local commit=(git -c user.name="pubrules nightly" -c user.email=noreply@github.com commit -q)
  git add -A
  "${commit[@]}" -m "Advisory floors" -m "$floors_report"
  local recorded
  if ! recorded=$(PUBRULES_ANY_VERSION=1 pubrules record --category security \
      "Raise locked dependencies to the fleet's advisory floors" 2>&1); then
    echo "::warning::$REPO: change row not recorded: $(tail -n 1 <<<"$recorded")"
    git checkout -q -- . && git clean -qfd
  elif [[ -n "$(git status --porcelain)" ]]; then
    git add -A
    "${commit[@]}" --amend --no-edit
  fi
}
