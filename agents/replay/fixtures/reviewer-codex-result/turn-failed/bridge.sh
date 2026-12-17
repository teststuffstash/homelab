# ── bridge ── a codex ride whose turn failed (the rail's usage limit) after a stream error, with a
# non-JSON stderr line between the events; codex exited 1.
CODEX_LOG="$(mktemp)"; CODEX_RC=1
cat > "$CODEX_LOG" <<'LOG'
{"type":"thread.started","thread_id":"0199a213-0000-7800-8aa1-000000000002"}
{"type":"turn.started"}
ERROR codex_api: stream disconnected before completion
{"type":"error","message":"stream error: 429 Too Many Requests"}
{"type":"turn.failed","error":{"message":"usage limit reached"}}
LOG
