#!/usr/bin/env bash
# Sends $TEXT as a Slack DM: SLACK_TOKEN (a bot's, chat:write) to SLACK_USER, through the
# integrations release pinned here. Without both it sends nothing, and says so.
set -euo pipefail

INTEGRATIONS_WHEEL="https://github.com/Sustenaut/integrations/releases/download/v0.3.0/integrations-0.3.0-py3-none-any.whl"
INTEGRATIONS_SHA256=12b7741186db5e2fa50a4cbf4465b6e17d85d4c7624ef6ac5c1af9a2ba2d0628

if [[ -z "${SLACK_TOKEN:-}" ]] || [[ -z "${SLACK_USER:-}" ]]; then
  echo "No Slack secrets: the caller sends the message, or nobody does."
  exit 0
fi
tool=$(mktemp -d)
echo "integrations @ $INTEGRATIONS_WHEEL --hash=sha256:$INTEGRATIONS_SHA256" > "$tool/requirements.txt"
python3 -m pip install --quiet --no-deps --require-hashes --target "$tool" -r "$tool/requirements.txt"
PYTHONPATH="$tool" python3 -m integrations slack post --channel "$SLACK_USER" --text "$TEXT"
