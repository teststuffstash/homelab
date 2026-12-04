# row holder-unreadable — a pod read that fails names no holder: the request goes out (the island's
# session-list half is not ported to this launcher; the atomic gate still refuses at create).
TASK="issue-42"; ROUND="1"
GW_POD_READ_FAILS=1
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-10-17T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":1000000}'
