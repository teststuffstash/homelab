# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `goal-budget-refusal` comparison's throwaway copy
# of the replay harness. Its `REPLAY:goal-budget-refusal` clause hands the bridge's variables to
# `budget-refusal-adapter.py`, which prints what `goal_step.refusal_body` and `budget_refusal.keep_refusal` answer
# and ends as the old launcher does (exit 1). Nothing here holds the text of a line or makes a choice a row of the
# page makes.
# >>>REPLAY:goal-budget-refusal>>>
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/budget-refusal-adapter.py" "${ORG:-teststuffstash}/${PROJECT}" "$GOAL_PARENT" "$GB_BUDGET" "$GB_SUM" || exit $?
exit 1
# <<<REPLAY:goal-budget-refusal<<<
