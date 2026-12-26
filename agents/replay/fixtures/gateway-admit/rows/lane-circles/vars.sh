# row lane-circles — gw_admit_lane: circles is in the /sessions set — goes on to the admission (#4823)
LANE=1
ADMIT_ARGS=(--stack circles --role responder --task 'respond circles#7')
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-resp-1","token":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env":{"ANTHROPIC_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","ANTHROPIC_MODEL":"sonnet"},"context_tokens":200000,"rail_choice":"policy"}'
