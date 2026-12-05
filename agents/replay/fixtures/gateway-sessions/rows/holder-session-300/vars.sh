# row holder-session-300 — 20:18:47Z - 20:13:47Z = 300 s, not < 300: an active session with no pod at 300 s is
# a leak (LAUNCH-ADMIT-LAUNCHER), and the request goes out.
TASK="issue-42"; ROUND="1"
GW_POD_PHASE=""
GW_LIST_BODY='{"sessions":[{"id":"2277dae1","stack":"platform","role":"worker","task":"issue-42","round":1,"attempt":1,"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","created_at":"2026-12-05T20:13:47Z","expires_at":"2026-12-06T00:18:38Z","released_at":null,"requests":0,"tokens_in":0,"tokens_out":0,"tokens_cache_read":0,"tokens_cache_write":0,"caller":"system:serviceaccount:platform-agents:agentstack-loop","requests_incomplete":0,"state":"active","release_reason":null,"bind":{"namespace":"homelab","serviceaccount":"agentstack-worker","pod":"agent-homelab-issue-42-r1"}}]}'
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-10-17T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":1000000}'
