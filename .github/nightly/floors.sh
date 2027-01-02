#!/usr/bin/env bash
# The fleet's floors file, from the nightly's input ($FLOORS_JSON), checked as pubrules will
# read it. Writes it to $RUNNER_TEMP and its path to $GITHUB_OUTPUT.
#
# A script and not a step of nightly.yml: a control plane calls that file at a commit of its
# own, while the pubfleet installed is the latest release, which this comes from.
set -euo pipefail

file=$RUNNER_TEMP/floors.json
printf '%s' "$FLOORS_JSON" > "$file"
pubfleet floors check "$file"
echo "path=$file" >> "$GITHUB_OUTPUT"
