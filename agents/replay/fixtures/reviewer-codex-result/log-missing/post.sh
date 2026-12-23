# ── observation point ── not pod code: the synthesized line exactly as `cat /tmp/result.json` puts it
# last on the pod log, then the launcher's own reduction of it (reviewer-session.sh, after `logs -f`:
# JSON = from the first ^{ line, one usage/cost line + the result text).
_res="$(codex_result_json "$CODEX_LOG" "$CODEX_RC" "gpt-6.1-sol")"
echo "RESULT $_res"
printf '%s' "$_res" | jq -r '"→ reviewer \(.subtype // "done"): in=\(.usage.input_tokens // 0) out=\(.usage.output_tokens // 0) cache_read=\(.usage.cache_read_input_tokens // 0) turns=\(.num_turns // 0) cost=$\(.total_cost_usd // 0)", (.result // "")'
