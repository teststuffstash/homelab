# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `gateway-outcome` comparison's throwaway copy of
# the replay harness and gives the family's one block its sentinel. The block hands the row's launcher state to
# `gateway-outcome-adapter.py`, which asks `outcome_report.OutcomeReport` and sends through the bridge's own `curl`
# and `gw_release`; then it does what the answer says (run the launcher again at an attempt). It holds no rule of the page.
# >>>REPLAY:gateway-outcome>>>
# shellcheck disable=SC2034  # read by the family's post.sh, a part composed after this block
GW_OUTCOME=""; GW_STRUCK=""; unset GW_RELEASED GW_AGAIN
if [ -n "${GW_SESSIONS:-}" ] && [ -n "${GW_SESSION_ID:-}" ]; then
  _gw_out="$(mktemp)"
  export -f curl gw_release
  export GW_OUTCOME_FAILS GW_REPLY_STRIKE REPLAY_ACTIONS GW_SESSION_ID GW_URL TASK NS POD ROUND POD_PHASE STRIKE_APPLIES \
    STRIKE_LINE STRIKE_BY_POD MODEL_RAIL ERR_CLASS KEY_RETRY_LINE STATS WORK_BRANCH AGENT_GATEWAY_ATTEMPT AGENT_GATEWAY_AUTO_ATTEMPTS
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/gateway-outcome-adapter.py" "$_gw_out" || true
  # shellcheck disable=SC1090  # the adapter's own mktemp output
  . "$_gw_out"; rm -f "$_gw_out"
  [ -z "${GW_RELEASED+x}" ] || GW_SESSION_ID=""
  if [ -n "${GW_AGAIN:-}" ]; then
    rm -f "$RUNLOG"
    AGENT_GATEWAY_ATTEMPT="$GW_AGAIN" bash "$0" "${ORIG_ARGS[@]}"
    exit $?
  fi
fi
# <<<REPLAY:gateway-outcome<<<
