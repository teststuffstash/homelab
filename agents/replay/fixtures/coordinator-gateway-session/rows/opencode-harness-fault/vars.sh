# row opencode-harness-fault — opencode auto-rejected its own permission and still ended rc 0: the
# outcome is harness-fault, then the release.
OC_STDERR='! permission requested: external_directory (/tmp/*); auto-rejecting
Error: The user rejected permission to use this specific tool call.'
BRIEF_FILE_BODY="You are the coordinator."
GW_REPLY_BODY='{"decision":"dispatch","session":{"id":"s-coord-3","token":"gws_DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD","expires_at":"2026-11-01T18:00:00Z"},"rail":"opencode","harness":"opencode","model":"opencode-go/kimi-k3.1-pro","env":{"OPENCODE_CONFIG_CONTENT":"{}"},"context_tokens":null,"rail_choice":"policy"}'
