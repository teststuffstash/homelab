# row lane-unresolved — gw_admit_lane: an unresolved (empty) stack — rc 1 with a cause, no request (#5324)
LANE=1
ADMIT_ARGS=(--stack '' --role responder --task 'respond unresolved')
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-resp-1","token":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env":{"ANTHROPIC_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","ANTHROPIC_MODEL":"sonnet"},"context_tokens":200000,"rail_choice":"policy"}'
