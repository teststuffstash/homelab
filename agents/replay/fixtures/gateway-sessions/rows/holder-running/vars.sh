# row holder-running — homelab#4095 (2026-12-04): the coordinator relaunched a ride whose pod
# agent-homelab-issue-42-r1 was still Running. The relaunch reports the holder and exits 0 with NO
# POST /sessions (a re-admission supersedes the live session, GW-SESSIONS-RETRY) and no DELETE.
TASK="issue-42"; ROUND="1"
GW_POD_PHASE="Running"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-10-17T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":1000000}'
