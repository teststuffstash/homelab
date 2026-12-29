# row lane-sleep — gw_admit_lane: sleep is in the /sessions set — goes on to the admission; red if sleep is left out (#4823)
LANE=1
ADMIT_ARGS=(--stack sleep --role responder --task 'respond sleep#7')
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-resp-1","token":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env":{"ANTHROPIC_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","ANTHROPIC_MODEL":"sonnet"},"context_tokens":200000,"rail_choice":"policy"}'
