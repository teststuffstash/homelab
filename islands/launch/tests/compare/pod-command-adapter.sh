# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the pod-command families' comparison's throwaway
# copy of the replay harness. Its three clauses (`harness-run-cmd`, `harness-enforce-default`,
# `opencode-session-config`) each hand the launcher variables the fixture set to `pod-command-adapter.py`,
# which builds the pod's command with `pod_command.py` and answers the variable the fixture's own post part
# prints: RUN_CMD, HARNESS, OC_SETUP. The fixture's harness is handed on as the dispatch's. It decides nothing
# itself. (A clause runs self-contained, so the three calls are written out.)
# >>>REPLAY:harness-run-cmd>>>
_pc_out="$(mktemp)"; _pc_rc=0
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-command-adapter.py" \
  "$_pc_out" run-cmd "${HARNESS:-}" "${OPENCODE_MODEL:-}" "${GW_CONTEXT_TOKENS:-}" "${MCP_ENDPOINT:-}" "${CTX_PRELUDE:-}" \
  "${RECIPE_B64:-}" "${ISSUE_N:-}" "${CLAUDE_MAX_TURNS:-}" || _pc_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pc_out"; rm -f "$_pc_out"
[ "$_pc_rc" -eq 0 ] || exit "$_pc_rc"
# <<<REPLAY:harness-run-cmd<<<
# >>>REPLAY:harness-enforce-default>>>
_pc_out="$(mktemp)"; _pc_rc=0
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-command-adapter.py" \
  "$_pc_out" harness "${HARNESS:-}" "${OPENCODE_MODEL:-}" "${GW_CONTEXT_TOKENS:-}" "${MCP_ENDPOINT:-}" "${CTX_PRELUDE:-}" \
  "${RECIPE_B64:-}" "${ISSUE_N:-}" "${CLAUDE_MAX_TURNS:-}" || _pc_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pc_out"; rm -f "$_pc_out"
[ "$_pc_rc" -eq 0 ] || exit "$_pc_rc"
# <<<REPLAY:harness-enforce-default<<<
# >>>REPLAY:opencode-session-config>>>
_pc_out="$(mktemp)"; _pc_rc=0
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-command-adapter.py" \
  "$_pc_out" oc-setup "${HARNESS:-}" "${OPENCODE_MODEL:-}" "${GW_CONTEXT_TOKENS:-}" "${MCP_ENDPOINT:-}" "${CTX_PRELUDE:-}" \
  "${RECIPE_B64:-}" "${ISSUE_N:-}" "${CLAUDE_MAX_TURNS:-}" || _pc_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pc_out"; rm -f "$_pc_out"
[ "$_pc_rc" -eq 0 ] || exit "$_pc_rc"
# <<<REPLAY:opencode-session-config<<<
