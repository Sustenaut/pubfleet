#!/usr/bin/env bash
# What the nightly's two passes share (security.sh, update.sh): the Slack DM and
# waiting for a commit's CI. Sourced, not run.
#
# Env: REPO, GH_TOKEN, and optionally SLACK_TOKEN and SLACK_USER.

# The integrations release that posts to Slack, installed once, when first needed.
INTEGRATIONS_WHEEL="https://github.com/Sustenaut/integrations/releases/download/v0.3.0/integrations-0.3.0-py3-none-any.whl"
INTEGRATIONS_SHA256=12b7741186db5e2fa50a4cbf4465b6e17d85d4c7624ef6ac5c1af9a2ba2d0628
slack_tool=""

post_to_slack() {
  if [[ -z "$slack_tool" ]]; then
    slack_tool=$(mktemp -d)
    echo "integrations @ $INTEGRATIONS_WHEEL --hash=sha256:$INTEGRATIONS_SHA256" > "$slack_tool/requirements.txt"
    python3 -m pip install --quiet --no-deps --require-hashes --target "$slack_tool" -r "$slack_tool/requirements.txt" \
      || return 1
  fi
  PYTHONPATH="$slack_tool" python3 -m integrations slack post --channel "$SLACK_USER" --text "$1"
}

notify() {
  if [[ -z "${SLACK_TOKEN:-}" ]] || [[ -z "${SLACK_USER:-}" ]]; then
    echo "No Slack secrets: not sending \"$1\""; return 0
  fi
  post_to_slack "$1" || echo "::warning::the Slack DM failed: $1"
}

# Every workflow run on commit $1 finished, and each succeeded or was
# skipped. Sets $failed to the failing runs' links.
wait_ci() {
  local runs i
  failed=""
  sleep 60
  for i in $(seq 330); do
    runs=$(gh run list --repo "$REPO" --commit "$1" --json status,conclusion,url)
    if [[ "$(jq length <<<"$runs")" -gt 0 ]] \
        && [[ "$(jq '[.[] | select(.status != "completed")] | length' <<<"$runs")" = 0 ]]; then
      failed=$(jq -r '[.[] | select(.conclusion | IN("success", "skipped", "neutral") | not) | .url] | join(" ")' <<<"$runs")
      [[ -z "$failed" ]]; return
    fi
    sleep 60
  done
  failed="CI did not finish within 5.5 hours"
  return 1
}
