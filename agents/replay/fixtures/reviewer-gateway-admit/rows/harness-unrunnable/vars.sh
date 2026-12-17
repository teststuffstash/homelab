# row harness-unrunnable — the walk picked an openai-only Go cell, so the answer names opencode: this pod
# runs claude and codex only, so the helper releases it and fails closed (rc 3) → old-proxy fallback
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"89abcdef","expires_at":"2026-11-01T16:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/qwen3.7-plus","env_keys":["OPENCODE_CONFIG_CONTENT"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/89abcdef/env","context_tokens":null}'
