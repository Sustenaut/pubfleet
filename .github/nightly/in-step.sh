#!/usr/bin/env bash
# The open pull requests of one governed repository, brought in step with the versions main has
# moved to. Run in the clone by the nightly workflow, after security.sh and update.sh. See
# .github/workflows/nightly.yml.
#
# For each, `pubfleet in-step` merges main into its branch where the nightly or a release wave has
# moved main's versions since the two parted, and settles what conflicts in versions alone. So a
# repository whose nightly pull request a person merges by day has its turn the night after. One
# that conflicts in more is left as it is, and told. The result is pushed as one more commit, never
# by force: where its author pushed meanwhile, it waits for the next night; where GitHub refuses, it is told. Nothing waits for its
# CI, which judges it as after any other push.
#
# Left alone: one a bot opened (whoever made it makes it again from main), a release's (release/*,
# signed as it stands), one from a fork, one onto another branch, and one in the merge queue, which
# a push would take out of it.
#
# The logs are public where the control plane is, so they say how many files conflict, not which.
#
# Env: REPO (owner/name), GH_TOKEN (may push there), and optionally TOLD (lib.sh, tell), CLIENT_ID
# and APP_KEY (lib.sh, fresh_token).
set -euo pipefail

summary=${GITHUB_STEP_SUMMARY:-/dev/null}

. "$(dirname "$0")/lib.sh"

open=$(gh api graphql -f query='query($owner: String!, $name: String!) {
    repository(owner: $owner, name: $name) { pullRequests(states: OPEN, first: 100, baseRefName: "main") { nodes {
      number headRefName isCrossRepository isInMergeQueue author { __typename } } } } }' \
    -f owner="${REPO%%/*}" -f name="${REPO#*/}" \
  | jq -r '.data.repository.pullRequests.nodes[]
      | select((.isCrossRepository or .isInMergeQueue or .author.__typename == "Bot"
          or (.headRefName | test("^(release/|pubrules-)"))) | not)
      | "\(.number) \(.headRefName)"')
[[ -n "$open" ]] || exit 0

# deploys.sh reads the repository's files after this.
start=$(git rev-parse HEAD)
trap 'git checkout -qf --detach "$start"' EXIT

git fetch -q origin main
wrong=0
while read -r pr branch; do
  fresh_token
  link="[#$pr](https://github.com/$REPO/pull/$pr)"
  if ! { git fetch -q origin "+refs/heads/$branch:refs/remotes/origin/$branch" \
      && git checkout -qf --detach "refs/remotes/origin/$branch" && git clean -qfd \
      && said=$(pubfleet in-step) && outcome=$(jq -er .outcome <<<"$said"); }; then
    echo "$REPO: $link could not be brought in step with main; the job log says why." >> "$summary"
    tell failed "could not be brought in step with main; the log says why" "$pr"
    wrong=1
    continue
  fi
  files=$(jq -r '.files | length | "\(.) \(if . == 1 then "file" else "files" end)"' <<<"$said")
  case "$outcome" in
    nothing) ;;
    conflict)
      echo "$REPO: $link conflicts with main in $files, in more than versions: left as it is." >> "$summary"
      tell conflict "conflicts with main in $files" "$pr" ;;
    stepped)
      if git push -q origin "HEAD:refs/heads/$branch"; then
        echo "$REPO: $link is in step with main; $files settled by version." >> "$summary"
        tell stepped "in step with main" "$pr"
      else
        was=$(git rev-parse "refs/remotes/origin/$branch")
        now=$(git ls-remote origin "refs/heads/$branch" | cut -f1) || now=$was
        if [[ "$now" != "$was" ]]; then
          echo "::warning::$REPO: #$pr was not pushed, its branch moved meanwhile: left for the next night"
        else # it would be refused the next night too
          echo "$REPO: $link could not be pushed, GitHub refused; the job log says why." >> "$summary"
          tell failed "could not be brought in step with main: GitHub refused the push; the log says why" "$pr"
          wrong=1
        fi
      fi ;;
  esac
done <<<"$open"
exit "$wrong"
