# row worker-dispatch
ADMIT_ARGS=(--stack platform --role worker --task issue-42 --round 1 --attempt 1 --harness '' --rail '' --canary '' --bind homelab/agentstack-worker/agent-homelab-issue-42-r1)
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-ride-1","expires_at":"2026-12-23T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env_keys":["ANTHROPIC_BASE_URL","ANTHROPIC_AUTH_TOKEN","ANTHROPIC_MODEL"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-ride-1/env","context_tokens":null}'
LAUNCH_ISLAND_FALLBACK=1
