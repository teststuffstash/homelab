# row refused-codex-child — the child block already admitted a codex child and set its EXIT trap, and
# the parent's admission then fails closed: the tick ends without a parent run and still releases the child.
GW_REPLY_HTTP=503; GW_REPLY_BODY='{"error":"tokenreview-transient"}'
export PROBE_CHILD_HARNESS=codex PROBE_CHILD_MODEL=gpt-6-luna
_gw_sid="s-child-1"
_gw_release() { echo "→ gateway(sessions): released $_gw_sid (the codex child)"; }
trap _gw_release EXIT
