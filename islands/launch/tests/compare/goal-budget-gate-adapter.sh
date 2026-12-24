# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `goal-budget-gate` comparison's throwaway copy
# of the replay harness. Its `REPLAY:goal-budget-gate` clause hands the bridge's variables, the answer of the
# bridge's `gb_cap` and the answer of the bridge's `gb_ledger` to `goal-budget-gate-adapter.py`, which makes the
# old launcher's calls, hands `goal_step` their answers, prints what it answers on stderr and ends as it answers.
# Nothing here holds the text of a line or makes a choice a row of the page makes.
# >>>REPLAY:goal-budget-gate>>>
GBA_CAP="$(gb_cap)"
GBA_LEDGER="$(gb_ledger)" || GBA_LEDGER=""
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/goal-budget-gate-adapter.py" \
  "${ORG}/${PROJECT}" "$ISSUE_N" "$GOAL_PARENT" "$GBA_CAP" "$GBA_LEDGER" "$REPLAY_ROOT/agents/issue_body.py"
GBA_RC=$?
if [ "$GBA_RC" -ne 0 ]; then exit "$GBA_RC"; fi
# <<<REPLAY:goal-budget-gate<<<
