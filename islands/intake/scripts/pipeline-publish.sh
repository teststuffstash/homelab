#!/usr/bin/env bash
# pipeline-publish — the pipeline read of every listed island, pushed as ONE Pushgateway group
# (job island_intake_pipeline), replaced whole at each publish so an item that closed keeps no series.
# What the Islands dashboard reads. Specified by islands/intake/specs/publish.md (INTAKE-PUBLISH-GROUP).
#
#   bash islands/intake/scripts/pipeline-publish.sh [<island> …]
#
# Contract (INTAKE-PUBLISH-GROUP): publishes the read of each island named as an argument — with none, of
# each island `intake-select.sh --list-islands` prints, in that order — as one `PUT` of a text exposition
# to $PUSHGATEWAY/metrics/job/island_intake_pipeline. The read of an island is the answer of
# `intake-select.sh --source pipeline --island <island>`; with INTAKE_PIPELINE_DIR set it is
# <dir>/<island>.json and no selector runs. A read has failed when the selector exits non-zero or the file
# is absent or not a JSON object. Without the seam the issue list is read once (gh issue list) and served to
# every selector call through INTAKE_ISSUES_JSON.
# Four families, in order: island_intake_pipeline_publish_timestamp_seconds (INTAKE_NOW or the clock),
# _probe_ok{island} (1/0), _items{island,state} (the seven counts, zeros included; read islands only),
# _item_updated_timestamp_seconds{island,repo,item,state,waits_on,wait_ended,next,title,line} (the issue's
# update, epoch seconds). A failed island has its probe_ok sample and no other. title is cut to 80
# characters; label values are escaped (\ " line feed). A family with no sample has no `# TYPE` line.
# Never fatal: with no PUSHGATEWAY it sends nothing and says so; a failed PUT says so — both exit 0
# (the dashboard shows a stale publish by the age of the publish timestamp).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELECT="$HERE/intake-select.sh"

[ -n "${PUSHGATEWAY:-}" ] || { echo "island-intake: no PUSHGATEWAY — island_intake_pipeline_* not pushed"; exit 0; }

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
islands=("$@")
if [ "${#islands[@]}" -eq 0 ]; then
  while IFS= read -r l; do [ -n "$l" ] && islands+=("$l"); done < <(bash "$SELECT" --list-islands 2>/dev/null)
fi

if [ -z "${INTAKE_PIPELINE_DIR:-}" ] && [ -z "${INTAKE_ISSUES_JSON:-}" ] && [ "${#islands[@]}" -gt 0 ]; then
  if gh issue list --repo teststuffstash/homelab --state open --limit 500 \
       --json number,title,body,labels,createdAt,updatedAt,author,comments > "$tmp/issues.json" 2>/dev/null; then
    export INTAKE_ISSUES_JSON="$tmp/issues.json"
  fi
fi

ok=()
for isl in "${islands[@]}"; do
  f="$tmp/read.${#ok[@]}.json"; good=0
  if [ -n "${INTAKE_PIPELINE_DIR:-}" ]; then
    [ -f "$INTAKE_PIPELINE_DIR/$isl.json" ] && cp "$INTAKE_PIPELINE_DIR/$isl.json" "$f" 2>/dev/null && good=1
  else
    bash "$SELECT" --source pipeline --island "$isl" > "$f" 2>/dev/null && good=1
  fi
  if [ "$good" = 1 ] && jq -e 'type=="object"' "$f" >/dev/null 2>&1; then ok+=("$f"); else ok+=(""); fi
done

now="${INTAKE_NOW:-$(date +%s)}"
ESC='def esc: gsub("\\\\";"\\\\") | gsub("\"";"\\\"") | gsub("\n";"\\n");'
body="$tmp/body.txt"
{
  printf '# TYPE island_intake_pipeline_publish_timestamp_seconds gauge\n'
  printf 'island_intake_pipeline_publish_timestamp_seconds %s\n' "$now"
  if [ "${#islands[@]}" -gt 0 ]; then
    printf '# TYPE island_intake_pipeline_probe_ok gauge\n'
    for i in "${!islands[@]}"; do
      v=0; [ -n "${ok[$i]}" ] && v=1
      jq -nr --arg i "${islands[$i]}" --arg v "$v" "$ESC"'"island_intake_pipeline_probe_ok{island=\"\($i|esc)\"} \($v)"'
    done
    any=0; for f in "${ok[@]}"; do [ -n "$f" ] && any=1; done
    if [ "$any" = 1 ]; then
      printf '# TYPE island_intake_pipeline_items gauge\n'
      for i in "${!islands[@]}"; do
        [ -n "${ok[$i]}" ] || continue
        jq -r --arg i "${islands[$i]}" "$ESC"'
          .counts as $c | ["queued","riding","review","blocked","breaker","standing","unruled"][] as $s
          | "island_intake_pipeline_items{island=\"\($i|esc)\",state=\"\($s)\"} \($c[$s] // 0)"' "${ok[$i]}"
      done
      has=0; for f in "${ok[@]}"; do [ -n "$f" ] && [ "$(jq '.items|length' "$f")" -gt 0 ] && has=1; done
      if [ "$has" = 1 ]; then
        printf '# TYPE island_intake_pipeline_item_updated_timestamp_seconds gauge\n'
        for i in "${!islands[@]}"; do
          [ -n "${ok[$i]}" ] || continue
          jq -r --arg i "${islands[$i]}" "$ESC"'
            .repo as $r | .items[]
            | "island_intake_pipeline_item_updated_timestamp_seconds{island=\"\($i|esc)\",repo=\"\($r|tostring|esc)\",item=\"\(.number)\",state=\"\(.state|esc)\",waits_on=\"\(.waits_on|esc)\",wait_ended=\"\(.wait_ended|esc)\",next=\"\(.next|esc)\",title=\"\(.title[:80]|esc)\",line=\"\(.line|esc)\"} \(.updated_at|fromdateiso8601)"' "${ok[$i]}"
        done
      fi
    fi
  fi
} > "$body"

curl -fsS --max-time 5 -X PUT --data-binary "@$body" "$PUSHGATEWAY/metrics/job/island_intake_pipeline" >/dev/null 2>&1 \
  || echo "island-intake: pushgateway unreachable — island_intake_pipeline_* not pushed (the previous publish stays in force)"
exit 0
