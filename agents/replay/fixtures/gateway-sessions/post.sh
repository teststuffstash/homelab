# ── observation point ── not launcher code: what the rest of the launcher consumes. Reached only
# by rows the block lets through (off / other-stack / dispatch); the EXIT trap then releases.
echo "GW_SESSIONS='${GW_SESSIONS}' HARNESS='${HARNESS}' MODEL='${MODEL}'"
echo "GW_RAIL='${GW_RAIL}' GW_CONTEXT_TOKENS='${GW_CONTEXT_TOKENS}' GW_CLAUDE_MODEL='${GW_CLAUDE_MODEL}' OPENCODE_MODEL='${OPENCODE_MODEL:-}'"
echo "AGENT_ROUTER='${AGENT_ROUTER:-}' OR_CREDITS='${OR_CREDITS-unset}' STRUCK_MODEL='${STRUCK_MODEL:-}'"
echo "GW_POD='${GW_POD}' GW_ENV_KEYS='${GW_ENV_KEYS}' GW_PULL_URL='${GW_PULL_URL}' GW_PULL_PRELUDE set: $([ -n "${GW_PULL_PRELUDE}" ] && echo yes || echo no)"
# every variable holding a `gws_`, minus the lines inherited verbatim from the caller (bridge.sh's
# baseline): a launcher variable that copies, renames or overwrites a token still counts.
echo "gws_ in launcher state: $( (set -o posix; set) | grep 'gws_' | grep -cvxFf "$_gw_inherited" || true)"
GW_POD_SENT="${GW_ROW_POD_SENT:-}"   # stands in for the launcher's line before the pod create (row state)
