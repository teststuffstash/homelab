# row dispatch-codex — the walk picked a codex cell: agent-codex runs on the dispatch env, the brief
# prepended to the run prompt; no claude; one DELETE.
BRIEF_FILE_BODY="You are the coordinator."
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-coord-2","token":"gws_CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC","expires_at":"2026-11-01T18:00:00Z"},"rail":"codex","harness":"codex","model":"codex/gpt-6.1-sol","env":{"OPENAI_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/openai/v1","OPENAI_API_KEY":"gws_CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC","CODEX_MODEL":"gpt-6.1-sol"},"context_tokens":null,"rail_choice":"policy"}'
