# ── observation point ── what a caller reads after gw_admit returns.
echo "rc=${rc}"
echo "GW_SESSION_ID='${GW_SESSION_ID}' GW_HARNESS='${GW_HARNESS}' GW_WIRE_MODEL='${GW_WIRE_MODEL}' GW_PULL_PRELUDE set: $([ -n "${GW_PULL_PRELUDE}" ] && echo yes || echo no)"
echo "GW_DEFER_REASON='${GW_DEFER_REASON}' GW_RETRY_AFTER='${GW_RETRY_AFTER}'"
