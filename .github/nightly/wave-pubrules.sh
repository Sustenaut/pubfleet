#!/usr/bin/env bash
# Prints the pubrules that may move the pins of the repository in this directory during a
# release wave: the one the wave released (VERSIONS, a JSON file {"owner/name": "1.2.3"}), or
# else the one the repository runs, since another would write its own managed files. Nothing
# where the repository runs none.
#
#   wave-pubrules.sh VERSIONS
set -euo pipefail

version=$(jq -r '[to_entries[] | select(.key | endswith("/pubrules")) | .value][0] // empty' "$1")
managed=tests/requirements-pubrules.txt
if [[ -f "$managed" ]] && pinned=$(grep -oE '^pubrules==[0-9]+\.[0-9]+\.[0-9]+' "$managed"); then
  echo "${version:-${pinned#pubrules==}}"
fi
