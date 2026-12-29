# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `strike-quota-classifier` comparison's throwaway
# copy of the replay harness. The family composes three blocks of that file; this file gives each its sentinel.
# The classifier block hands the row's variables to `strike-class-adapter.py`, which prints what
# `outcome_class.classify` answers, and ends the clause. The other two are empty on purpose (the island builds
# no comment line). Nothing here holds a signature or makes a choice a row of the page makes.
# >>>REPLAY:strike-classifier>>>
STATS="${STATS:-}" HARNESS="${HARNESS:-}" PR_URL="${PR_URL:-}" RUNLOG="$RUNLOG" \
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/strike-class-adapter.py" || exit $?
exit 0
# <<<REPLAY:strike-classifier<<<
# >>>REPLAY:strike-line-format>>>
:
# <<<REPLAY:strike-line-format<<<
# >>>REPLAY:strike-provider-append>>>
:
# <<<REPLAY:strike-provider-append<<<
