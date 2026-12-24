# row worker-http-503
ADMIT_ARGS=(--stack platform --role worker --task issue-42 --round 1 --attempt 1 --harness '' --rail '' --canary '' --bind homelab/agentstack-worker/agent-homelab-issue-42-r1)
GW_REPLY_HTTP=503
GW_REPLY_BODY='{"error":"store"}'
LAUNCH_ISLAND_FALLBACK=1
