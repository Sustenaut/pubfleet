#!/usr/bin/env bash
# The nightly's one message: what the run did in every repository, from the lines
# each one's job told (lib.sh, tell). Prints it, in Slack's mrkdwn.
#
#   message.sh DIR
#
# DIR holds one file of JSON lines for each repository's job, empty where the night brought
# nothing. What failed and what waits for a person come first, a line each; what merged is
# a list of links. A repository whose job left no file did not get that far, so it failed.
#
# Env: REPOS (the governed repositories, a JSON array of OWNER/NAME), RUN_URL, and
# optionally CYCLES (the cycles job's result).
set -euo pipefail

dir=$1
lines=$(find "$dir" -type f -name '*.jsonl' -exec cat {} + | jq -cs .)
ran=$(find "$dir" -type f -name '*.jsonl' -exec basename {} .jsonl \; | jq -R . | jq -cs .)

jq -rn --argjson repos "$REPOS" --argjson lines "$lines" --argjson ran "$ran" \
  --arg run "$RUN_URL" --arg cycles "${CYCLES:-}" '
  def name: split("/")[1];
  def link: if .pr == "" then (.repo | name)
    else "\(.repo | name) <https://github.com/\(.repo)/pull/\(.pr)|#\(.pr)>" end;
  def cut: if length > 400 then .[:399] + "…" else . end;
  def of(state): map(select(.state == state));
  def listed(title): if length == 0 then empty
    else "*\(title)*", (.[] | "• \(link): \(.text | cut)") end;
  ($lines + [$repos[] | select(name as $n | $ran | index($n) | not)
    | {repo: ., state: "failed", text: "its job did not run to the end", pr: ""}]) as $all
  | ($all | of("failed")) as $failed
  | ($all | of("person")) as $person
  | ($all | of("merged")) as $merged
  | def repos: map(.repo) | unique | length;
  (($repos | length) - ($all | repos)) as $quiet
  | "*Nightly*: \($merged | repos) merged, \($person | repos) for you, \($failed | repos) failed, \($quiet) with nothing new. <\($run)|The run>",
    ($failed | listed("Failed")),
    (if $cycles == "failure" then "*Dependency cycles*: the check failed; its job says which." else empty end),
    ($person | listed("For you")),
    ($merged | map(select(.text | test("approve its release"))) | listed("Merged, with a release to approve")),
    ($merged | map(select(.text | test("approve its release") | not))
      | if length == 0 then empty else "*Merged*: \(map(link) | join(", "))" end)'
