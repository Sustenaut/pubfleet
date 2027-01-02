#!/usr/bin/env bash
# What the job that makes a pass's commits needs of the App, minted in a job that holds its key:
#
#   mint.sh security|updates
#
#   go      whether that pass has anything to do now: false while the security pass's pull
#           request is open, since the bumps wait for it
#   token   a token for an hour that reads $REPO's contents and nothing else, encrypted with the seal
#   seal    a random key for this pass alone, which also encrypts what that job hands over, since
#           a public control plane's artifacts are public
#
# GitHub drops a job's output that looks like a token of its own, so the token goes encrypted. The
# seal goes as it is, to be a secret of the workflow the next job calls: GitHub masks it there, and
# nowhere before. So nothing here prints either one, no later step of this job is given one, and with
# GitHub's debug log on, which may print outputs, nothing is minted.
#
# Env: REPO, CLIENT_ID, APP_KEY, GITHUB_OUTPUT.
set -euo pipefail

if [[ "${RUNNER_DEBUG:-}" = 1 ]]; then
  echo "::error::GitHub's debug log could show what this mints: run it again without debug logging."
  exit 1
fi

. "$(dirname "$0")/lib.sh"

if [[ "$1" = updates ]]; then
  token_permissions='{"pull_requests": "read"}'
  GH_TOKEN=$(mint_token "$(date +%s)")
  echo "::add-mask::$GH_TOKEN"
  export GH_TOKEN
  security=$(gh pr list --repo "$REPO" --head pubrules-security --state open --json number --jq '.[0].number // empty')
  if [[ -n "$security" ]]; then
    echo "go=false" >> "$GITHUB_OUTPUT"
    exit 0
  fi
fi

token_permissions='{"contents": "read"}'
token=$(mint_token "$(date +%s)")
SEAL=$(openssl rand -hex 32)
export SEAL
sealed=$(printf %s "$token" | openssl enc -aes-256-cbc -pbkdf2 -pass env:SEAL -a -A)
{ echo "go=true"; echo "token=$sealed"; echo "seal=$SEAL"; } >> "$GITHUB_OUTPUT"
