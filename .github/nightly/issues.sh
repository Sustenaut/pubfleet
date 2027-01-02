#!/usr/bin/env bash
# Keeps the issues in $ISSUES for causes without a healing rule ($HEALING_JSON), from what the
# jobs told, in told/. $REPOS are the repositories the run governs, as JSON, and $PASSES the
# passes it made. A script for the same reason as floors.sh.
set -euo pipefail

mkdir -p told
printf '%s' "$HEALING_JSON" > healing.json
pubfleet healing issues told --yes --repo "$ISSUES" --governed "$REPOS" --passes "$PASSES" healing.json | tee -a "$GITHUB_STEP_SUMMARY"
