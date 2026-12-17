# row dispatch-codex-big-brief — the live brief is >128 KiB (agents/coordinator/README.md, 161 KB at
# 2026-12-17): one execve argument is capped at MAX_ARG_STRLEN (131072 bytes), so the brief must
# reach codex through the prompt FILE, never argv (E2BIG = rc 126, no tick).
BRIEF_FILE_BODY="$(head -c 140000 /dev/zero | tr '\0' 'x')"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-coord-2","token":"gws_CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC","expires_at":"2026-11-01T18:00:00Z"},"rail":"codex","harness":"codex","model":"codex/gpt-6.1-sol","env":{"OPENAI_BASE_URL":"http://agent-gateway.agent-egress.svc.cluster.local:8080/openai/v1","OPENAI_API_KEY":"gws_CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC","CODEX_MODEL":"gpt-6.1-sol"},"context_tokens":null,"rail_choice":"policy"}'
