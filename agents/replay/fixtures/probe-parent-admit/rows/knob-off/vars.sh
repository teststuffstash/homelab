# row knob-off — a claim without prober.gateway (oracle's shape): the parent reaches the admission
# like every other stack's, and a claude child rides the same session and model.
export PROBE_STACK=oracle
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-probe-1","token":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env":{"ANTHROPIC_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","ANTHROPIC_MODEL":"sonnet"},"context_tokens":200000,"rail_choice":"policy"}'
hostname() { printf 'probe-oracle-1798116060\n'; }
