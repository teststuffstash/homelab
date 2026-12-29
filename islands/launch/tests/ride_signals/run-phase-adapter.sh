# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `run-phase-metric` comparison's throwaway copy of the
# replay harness. Its `REPLAY:run-phase-metric` clause keeps the variables the fixture's bridge sets
# (`RUN_PHASE_PGW`, `RUN_PHASE_FAMILY`, `RUN_PHASE_WARNED`, `RUN_PHASE_MARK`, `rp_now`) and hands each close to
# `run-phase-adapter.py`, which prints what `RunPhase.close` does and gives the state back. Nothing here holds the
# text of a line or makes a choice a row of the page makes.
# >>>REPLAY:run-phase-metric>>>
RUN_PHASE_PGW="${AGENT_PUSHGATEWAY_URL-}"
RUN_PHASE_FAMILY=""
RUN_PHASE_WARNED=""
rp_now() { date -u +%s; }
RUN_PHASE_MARK="$(rp_now)"
run_phase() {
  _rp_out="$(mktemp)"
  "${LAUNCH_PYTHON:-python3}" "${RIDE_SIGNALS_DIR:?RIDE_SIGNALS_DIR names islands/launch/tests/ride_signals}/run-phase-adapter.py" \
    "$_rp_out" "${1:-}" "$(rp_now)" "$RUN_PHASE_MARK" "$PROJECT" "$TASK" "$ROUND" "${RUN_PHASE_PGW-}" \
    "$RUN_PHASE_FAMILY" "$RUN_PHASE_WARNED" || true
  # shellcheck disable=SC1090  # the adapter's own mktemp output
  . "$_rp_out"; rm -f "$_rp_out"
  return 0
}
# <<<REPLAY:run-phase-metric<<<
