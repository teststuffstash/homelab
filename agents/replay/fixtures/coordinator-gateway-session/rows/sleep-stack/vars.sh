# row sleep-stack — sleep is in the /sessions set: the gateway function runs, its request carries --stack sleep (#4823)
STACK="sleep"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-coord-1","token":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","expires_at":"2026-11-01T18:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/opus","env":{"ANTHROPIC_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","ANTHROPIC_MODEL":"opus"},"context_tokens":200000,"rail_choice":"policy"}'
