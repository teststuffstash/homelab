# ── observation point ── not pod code: run the arm as the RUNPART does (under its `set +e`, here
# the `|| rc=$?` context), then print what agent-codex received and the result object the pod
# would `cat` last.
_rc=0; review_codex || _rc=$?
echo "review_codex rc=$_rc"
if [ -f "$STUB_REC" ]; then cat "$STUB_REC"; else echo "agent-codex: NOT CALLED"; fi
echo "RESULT $(cat /tmp/result.json)"
rm -f /tmp/mcp-config.json /tmp/result.json /tmp/codex-run.jsonl
