# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `strike-retry` comparison's throwaway copy of the
# replay harness. The island builds no same-round retry (specs/outcome.md §What the island does not build), so its
# `REPLAY:strike-retry` clause is empty, and its `REPLAY:doorbell-ring` clause hands the launcher's variables to
# `doorbell-adapter.py`, which prints what `doorbell.ring` sends. Nothing here holds the text of a line or makes a
# choice a row of the page makes.
# >>>REPLAY:strike-retry>>>
:
# <<<REPLAY:strike-retry<<<
# >>>REPLAY:doorbell-ring>>>
"${LAUNCH_PYTHON:-python3}" "${RIDE_SIGNALS_DIR:?RIDE_SIGNALS_DIR names islands/launch/tests/ride_signals}/doorbell-adapter.py" \
  "$TASK" "$PROJECT" "${AGENT_LOOP_WEBHOOK:-}" "$HERE/stacks.json" || true
# <<<REPLAY:doorbell-ring<<<
