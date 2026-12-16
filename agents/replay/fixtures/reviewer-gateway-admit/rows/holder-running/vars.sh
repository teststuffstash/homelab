# row holder-running — homelab#4541 (PR#4525, 2026-12-14): the exporter edge's review pod was Running when the cron reflex's
# launcher reached admission 12 s later. Refused with the FU-092 line, exit 3: NO POST /sessions (a
# re-admission supersedes the live session, GW-SESSIONS-RETRY), no list read and no DELETE.
GW_POD_PHASE="Running"
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"0123abcd","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env_keys":["ANTHROPIC_BASE_URL","ANTHROPIC_AUTH_TOKEN","ANTHROPIC_MODEL"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/0123abcd/env","context_tokens":null}'
