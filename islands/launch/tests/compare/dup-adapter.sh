# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `fu042-guard-a` and `fu042-wip-cap` comparisons'
# throwaway copy of the replay harness. Its two clauses define what the old launcher's two define —
# `fu042-guard-a` (the function `fu042_guard_a`) and `fu042-wip-cap` (inline) — and hand each ride's
# variables to `duplicate.py` / `wip_cap.py` (dup-adapter.py), which prints what the component answers and
# ends as it answers (a refusal or a deferral: its code; a clear: 0). Nothing here holds the text of a line
# or makes a choice a row of the page makes.
# >>>REPLAY:fu042-guard-a>>>
fu042_guard_a() {
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/dup-adapter.py" guard "$PF_SLUG" "$PF_ISSUE" "${WORK_BRANCH:-}" || exit $?
}
# <<<REPLAY:fu042-guard-a<<<
# >>>REPLAY:fu042-wip-cap>>>
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/dup-adapter.py" cap "$NS" ${AGENT_WIP_LIMIT+"$AGENT_WIP_LIMIT"} || exit $?
# <<<REPLAY:fu042-wip-cap<<<
