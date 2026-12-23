# row holder-session-other-stack — a PLATFORM session of the same key is no holder of an oracle ride (the lookup matches .stack on the ride's own stack) (#4749)
# 20:18:38Z and had not created its pod yet; the relaunch at 20:18:47Z read no pod, POSTed, and the gateway
# superseded the live session. With the session-list half: no pod, an active same-key session 9 s old
# (1796501927 - 1796501918, the bridge's pinned clock) is a holder — one line, exit 0, no POST, no DELETE.
TASK="issue-42"; ROUND="1"
GW_POD_PHASE=""
GW_LIST_BODY='{"sessions":[{"id":"2277dae1","stack":"platform","role":"worker","task":"issue-42","round":1,"attempt":1,"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","created_at":"2026-12-05T20:18:38Z","expires_at":"2026-12-06T00:18:38Z","released_at":null,"requests":0,"tokens_in":0,"tokens_out":0,"tokens_cache_read":0,"tokens_cache_write":0,"caller":"system:serviceaccount:platform-agents:agentstack-loop","requests_incomplete":0,"state":"active","release_reason":null,"bind":{"namespace":"homelab","serviceaccount":"agentstack-worker","pod":"agent-homelab-issue-42-r1"}}]}'
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-10-17T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":1000000}'
_srow='{"name":"oracle","repos":["oracle-fleet"]}'
