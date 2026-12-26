# ── observation point ── reached only when the gateway admitted (any other answer ends the step inside
# the block, so these lines are absent): the model and env the set-pass claude call gets; whether the
# env file survived. Then the EXIT trap's release.
echo "SP_STACK='${SP_STACK}' SP_MODEL='${SP_MODEL}'"
echo "GW_LLM_ENV keys: $(printf '%s\n' "${GW_LLM_ENV[@]}" | cut -d= -f1 | paste -sd, -) · env file left: $([ -e /tmp/gw-llm.env ] && echo yes || echo no)"
echo "the set-pass session runs"
gw_release
