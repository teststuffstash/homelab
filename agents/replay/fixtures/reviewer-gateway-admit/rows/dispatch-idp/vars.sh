# row dispatch-idp — a review of a PR in an idp repo rides /sessions (#5248): --stack idp, the pod bound to the idp-agents namespace
PROJECT="idp-system"; NS="idp-agents"; POD="reviewer-idp-system-42-0a1b2c3d"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env_keys":["ANTHROPIC_BASE_URL","ANTHROPIC_AUTH_TOKEN","ANTHROPIC_MODEL"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":null}'
