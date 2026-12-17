# row codex-unusable — a codex answer whose env lacks CODEX_MODEL: the helper fails closed (rc 3) AFTER
# setting GW_HARNESS=codex, and the old-proxy fallback must still run claude (REVIEW_HARNESS stays claude)
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"c0dex456","expires_at":"2026-11-01T16:00:00Z"},"rail":"codex","harness":"codex","model":"codex/gpt-6.1-sol","env_keys":["OPENAI_BASE_URL","OPENAI_API_KEY"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/c0dex456/env","context_tokens":null}'
