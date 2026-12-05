# row holder-list-unreachable — the list read gets no answer (curl exit 7): fail-open — the request goes out.
TASK="issue-42"; ROUND="1"
GW_POD_PHASE=""
GW_LIST_HTTP="000"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-10-17T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/deepseek-v4-flash","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":1000000}'
