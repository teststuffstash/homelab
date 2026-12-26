# row reviewer-defer
ADMIT_ARGS=(--stack platform --role reviewer --task review-homelab-7 --round 0 --attempt 1 --harnesses claude,codex --bind platform-agents/agentstack-reviewer/reviewer-homelab-7-abc)
GW_REPLY_BODY='{"decision":"defer","reason":"rail-capacity","retry_after_s":120}'
LAUNCH_ISLAND_FALLBACK=1
