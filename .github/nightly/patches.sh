#!/usr/bin/env bash
# What the night's look at a governed repository's images left for a person. Run in the clone
# by the nightly workflow, before deploys.sh. See .github/workflows/nightly.yml.
#
# A repository that has its images patched every night (pubdeploy's k8s-patch.yml) has
# .github/workflows/patch.yml on main. Its newest run there left a report for each image, the
# artifact patch-report-<image>: {"format": "patch-report/1", "lines": [{"unit", "state",
# "text", "url"}]}, without lines when all is well. Each line is told (lib.sh): `failed` as
# failed, `waits` as left for a person. Told as failed too: a run that failed and whose report
# says nothing, a report that can't be read, and no run in the past 36 hours, or one that has
# not ended, since then nobody knows.
#
# It waits for nothing and fails nothing: the run is red by itself.
#
# Env: REPO (owner/name), GH_TOKEN (reads its runs and artifacts), and optionally TOLD.
set -uo pipefail

. "$(dirname "$0")/lib.sh"
told_of=images  # for tell

git cat-file -e origin/main:.github/workflows/patch.yml 2>/dev/null || exit 0
unread() { tell failed "what last night's look at its images found could not be read: https://github.com/$REPO/actions/workflows/patch.yml"; exit 0; }

run=$(gh api "repos/$REPO/actions/workflows/patch.yml/runs?branch=main&per_page=20" --jq '
  [.workflow_runs[] | select(.event == "schedule" or .event == "workflow_dispatch")] | max_by(.id) | select(. != null)
  | "\(.id) \(.status) \(.conclusion) \(.created_at | fromdate)"') || unread
if [[ -z "$run" ]]; then
  tell failed "its images are never looked at for security fixes: nothing started patch.yml yet"
  exit 0
fi
read -r id status ended at <<<"$run"
url="https://github.com/$REPO/actions/runs/$id"
if (( $(date +%s) - at > 36 * 3600 )); then
  tell failed "its images were last looked at for security fixes on $(date -u -d "@$at" +%F): $url"
  exit 0
fi
if [[ "$status" != completed ]]; then
  tell failed "the look at its images for security fixes had not ended: $url"
  exit 0
fi

reports=$(gh api "repos/$REPO/actions/runs/$id/artifacts?per_page=100" --jq '
  .artifacts[] | select(.name | startswith("patch-report-")) | select(.size_in_bytes < 1000000) | .id') || unread
zip=$(mktemp)
failed=""
for report in $reports; do
  # As text: what a report says is data, and may not add a line or a link to the message.
  lines=$(gh api "repos/$REPO/actions/artifacts/$report/zip" > "$zip" && unzip -p "$zip" patch-report.json | jq -r '
    def plain: tostring | gsub("[\\x00-\\x1f<>|`*]|://"; " ");
    if .format != "patch-report/1" then error("another format") else .lines[] end
    | (if .state == "waits" then "person" else "failed" end) + " the image of \(.unit | plain): \(.text | plain)"
      + (if (.url // "") | test("\\Ahttps://github\\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+\\z") then " \(.url)" else "" end)') || unread
  while read -r state text; do
    [[ -n "$state" ]] || continue
    tell "$state" "$text"
    [[ "$state" != failed ]] || failed=1
  done <<<"$lines"
done
if [[ "$ended" != success && -z "$failed" ]]; then
  tell failed "the look at its images for security fixes failed: $url"
fi
