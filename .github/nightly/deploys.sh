#!/usr/bin/env bash
# The nightly's last step in one governed repository: what its merge set off. Run in the
# clone by the nightly workflow, after security.sh and update.sh. See
# .github/workflows/nightly.yml.
#
# Where hand_on merged a pull request and merging deploys, it waits, up to 90 minutes, for
# every workflow run on the merge commit, main's CI and the deploy it starts, and says in
# the summary which passed. One that fails is told and fails the job: nothing is
# rolled back, so a person looks. A failed `image` run, which builds the deploy's image ahead
# (pubdeploy's k8s-image.yml), is only noted when the deploy passed: it built its own.
#
# Env: REPO (owner/name), MERGED_FILE (the merge commit, written by hand_on; no file:
# nothing merged), GH_TOKEN (reads its runs), and optionally TOLD (lib.sh,
# tell), CLIENT_ID and APP_KEY (lib.sh, fresh_token).
set -euo pipefail

summary=${GITHUB_STEP_SUMMARY:-/dev/null}

. "$(dirname "$0")/lib.sh"
token_permissions='{"contents": "read", "actions": "read"}'

[[ -s "${MERGED_FILE:-}" ]] || exit 0
deploys_on_merge || exit 0
merged=$(cat "$MERGED_FILE")

# Three looks in a row must find the same finished runs: a deploy starts only once main's
# CI has ended, so for a moment there is nothing running.
quiet=0
before=""
for _ in $(seq 90); do
  sleep 60
  fresh_token
  runs=$(gh run list --repo "$REPO" --commit "$merged" --json status,conclusion,url,workflowName) || continue
  if ! jq -e 'length > 0 and all(.[]; .status == "completed")' <<<"$runs" > /dev/null; then
    quiet=0
    continue
  fi
  if [[ "$runs" = "$before" ]]; then quiet=$((quiet + 1)); else quiet=1; before=$runs; fi
  (( quiet < 3 )) || break
done
if (( quiet < 3 )); then
  echo "$REPO: the runs on main's ${merged:0:7} had not ended after 90 minutes." >> "$summary"
  name_causes "$merged" main
  tell failed "merged, but the runs on main's ${merged:0:7} had not ended after 90 minutes: https://github.com/$REPO/actions"
  exit 1
fi
image=$(jq -r 'if any(.[]; .workflowName == "deploy" and .conclusion == "success")
  then first(.[] | select(.workflowName == "image" and .conclusion != "success") | .url) else empty end' <<<"$runs")
if [[ -n "$image" ]]; then
  echo "$REPO: the image built ahead failed, and the deploy built its own: $image" >> "$summary"
  runs=$(jq '[.[] | select(.workflowName != "image")]' <<<"$runs")
fi
failed=$(jq -r '[.[] | select(.conclusion | IN("success", "skipped", "neutral") | not)
  | "\(.workflowName) \(.url)"] | join(", ")' <<<"$runs")
if [[ -n "$failed" ]]; then
  echo "$REPO: after the merge, main's ${merged:0:7} failed: $failed" >> "$summary"
  name_causes "$merged" main
  tell failed "merged, but main's ${merged:0:7} failed: $failed. Nothing was rolled back"
  exit 1
fi
echo "$REPO: after the merge, main's ${merged:0:7} passed: $(jq -r '[.[] | select(.conclusion == "success")
  | .workflowName] | unique | join(", ")' <<<"$runs")." >> "$summary"
