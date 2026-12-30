#!/usr/bin/env bash
# What a release wave's update did, posted to the engine: every repository's outcome (wave.sh), in
# one answer. A repository that left none is `late`: its job stopped, which says nothing of its code.
#
#   wave-report.sh DIR
#
# Env: UPDATES (the workflow's input: [{"repository", "sha"}]), WAVE, TIER, ENGINE (its address, the
# token's audience too), and the job's own ACTIONS_ID_TOKEN_REQUEST_URL and _TOKEN. The files come
# from jobs that worked in the repositories, so they are read as data alone, each repository's from its
# own job's artifact (DIR/outcome-NAME/, or DIR itself: download-artifact makes no folder for the only
# one there is), and the engine checks each commit they name at GitHub.
set -euo pipefail

found=$(mktemp)
while read -r repository; do
  name=${repository#*/}
  file="$1/outcome-$name/$name.json"
  [[ -d "$1/outcome-$name" ]] || file="$1/$name.json"
  [[ -f "$file" ]] && (( $(stat -c %s "$file") <= 100000 )) \
    && jq -ce --arg r "$repository" 'objects | select(.repository == $r)' "$file" >> "$found" || true
done < <(jq -r '.[].repository' <<<"$UPDATES")
body=$(jq -cn --argjson tier "$TIER" --argjson asked "$UPDATES" --slurpfile found "$found" '
  def text($n): if type == "string" then gsub("[[:cntrl:]]+"; " ") | .[:$n] else "" end;
  def lines: [arrays[] | strings | text(200)][:200];
  {$tier, updates: [$asked[].repository as $r | ([$found[] | select(.repository == $r)][0]
    // {outcome: "late", why: "its job stopped without an answer"})
    | {repository: $r, outcome: (.outcome | text(10)), why: (.why | text(300)), head: (.head | text(40)),
       merge: (.merge | text(40)), pr: (.pr | text(10)), moved: ([.moved | lines] | add // []), outside: ([.outside | lines] | add // []),
       waived: ([.waived | lines] | add // []), no_wheel: ([.no_wheel | lines] | add // [])}]}')
jq -r '.updates[] | "- \(.repository): \(.outcome)\(if .why == "" then "" else " (\(.why))" end)"' <<<"$body" \
  | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"

# The engine may be deployed between two tiers, so a post it doesn't answer is made again.
for look in $(seq 10); do
  token=$(curl -sS --fail --max-time 30 -H "Authorization: Bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
    "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=$ENGINE" | jq -re .value) || token=""
  if [[ -n "$token" ]]; then
    echo "::add-mask::$token"
    code=$(curl -sS --max-time 60 -o answer.json -w '%{http_code}' -X POST -H "Authorization: Bearer $token" \
      -H 'Content-Type: application/json' --data-binary @- "$ENGINE/whole-waves/$WAVE/updates" <<<"$body") || code=000
    case "$code" in
      2??) exit 0 ;;
      4??) echo "::error::The engine refused the updates ($code): $(head -c 300 answer.json | tr -d '\n')"; exit 1 ;;
    esac
  fi
  sleep $(( look * 6 ))
done
echo "::error::The engine did not take the updates."
exit 1
