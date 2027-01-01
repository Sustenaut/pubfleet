#!/usr/bin/env bash
# The nightly's one message: what the run did in every repository, from the lines
# each one's job told (lib.sh, tell). Prints it, in Slack's mrkdwn.
#
#   message.sh DIR
#
# DIR holds one file of JSON lines for each repository's job, empty where the night brought
# nothing. What failed and what waits for a person come first, a line each. Then what one cause
# holds below an advisory floor, once for every repository it holds, with a warning sign from
# its seventh day; a line that says no more than that (only_left) is left out above. What merged
# is a list of links, and so are the open pull requests brought in step with main, and those that
# conflict with it in more than versions (in-step.sh). A repository whose job left no file did not get that far, so it failed.
#
# Env: REPOS (the governed repositories, a JSON array of OWNER/NAME), RUN_URL, and
# optionally CYCLES (the cycles job's result) and NOW (seconds since the epoch, for tests).
set -euo pipefail

dir=$1
lines=$(find "$dir" -type f -name '*.jsonl' -exec cat {} + | jq -cs 'sort_by(.repo)')  # find has no order of its own
ran=$(find "$dir" -type f -name '*.jsonl' -exec basename {} .jsonl \; | jq -R . | jq -cs .)

jq -rn --argjson repos "$REPOS" --argjson lines "$lines" --argjson ran "$ran" \
  --arg run "$RUN_URL" --arg cycles "${CYCLES:-}" --argjson now "${NOW:-$(date +%s)}" '
  def name: split("/")[1];
  def link: if .pr == "" then (.repo | name)
    else "\(.repo | name) <https://github.com/\(.repo)/pull/\(.pr)|#\(.pr)>" end;
  def cut: if length > 400 then .[:399] + "…" else . end;
  def of(state): map(select(.state == state));
  def day: if type == "string" and test("^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])") then .[:10] else "" end;
  def held: (.left // []) != [];
  def own: .only_left != true;
  def by_cause: [.[] | select(held) | . as $line | .left[] | {cause, says, about, since: (.since // $line.since | day), line: $line}]
    | group_by([.cause, .about]) | map(
        (map(.since | select(. != "")) | min) as $since
        | {n: (map(.line.repo) | unique | length), since: $since,
           old: ($since != null and $now - ("\($since)T00:00:00Z" | fromdate) >= 7 * 86400),
           text: "\(.[0].about): \(.[0].says)", links: (map(.line) | unique_by(.repo) | map(link) | join(", "))});
  def listed(title): if length == 0 then empty
    else "*\(title)*", (.[] | "• \(link): \(.text | cut)") end;
  ($lines | map(select(.state | IN("stepped", "conflict") | not))) as $night
  | ($night + [$repos[] | select(name as $n | $ran | index($n) | not)
    | {repo: ., state: "failed", text: "its job did not run to the end", pr: ""}]) as $all
  | ($all | of("failed")) as $failed
  | ($all | of("person")) as $person
  | ($all | of("merged")) as $merged
  | def repos: map(.repo) | unique | length;
  (($repos | length) - ($all | repos)) as $quiet
  | "*Nightly*: \($merged | repos) merged, \($person | repos) for you, \($failed | repos) failed, \($quiet) with nothing new. <\($run)|The run>",
    ($failed | map(select(own)) | listed("Failed")),
    ($all | by_cause | if length == 0 then empty else "*Held below an advisory floor*",
      (.[] | "• \(if .old then ":warning: " else "" end)\(.text), in \(.n) \(if .n == 1 then "repository" else "repositories" end)\(
        if .since then " since \(.since[:10])" else "" end): \(.links)") end),
    (if $cycles == "failure" then "*Dependency cycles*: the check failed; its job says which." else empty end),
    ($person | map(select(own)) | listed("For you")),
    ($merged | map(select(.text | test("approve its release"))) | listed("Merged, with a release to approve")),
    ($merged | map(select(.text | test("approve its release") | not))
      | if length == 0 then empty else "*Merged*: \(map(link) | join(", "))" end),
    ($lines | of("stepped") | if length == 0 then empty
      else "*Open pull requests, now in step with main*: \(map(link) | join(", "))" end),
    ($lines | of("conflict") | if length == 0 then empty
      else "*Open pull requests that conflict with main in more than versions*: \(map(link) | join(", "))" end)'
