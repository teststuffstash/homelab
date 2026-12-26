# ── bridge ── a codex ride that ended clean: the RUN_LOG agent-codex tees (its banner line, then the
# `codex exec --json` events — constructed from codex-rs exec/src/exec_events.rs at rust-v0.175.0;
# the usage numbers are the 2026-10-22 canary turn's, TICK-LOG). Two agent messages: the LAST is
# the result. Exit 0.
CODEX_LOG="$(mktemp)"; CODEX_RC=0
cat > "$CODEX_LOG" <<'LOG'
→ agent-codex: provider block rendered into $CODEX_HOME/config.toml (base_url=http://agent-gateway/openai/v1, model=gpt-6.1-sol; the token stays in env)
{"type":"thread.started","thread_id":"0199a213-81c0-7800-8aa1-bbab2a035a53"}
{"type":"turn.started"}
{"type":"item.completed","item":{"id":"item_0","type":"reasoning","text":"Reading the PR."}}
{"type":"item.started","item":{"id":"item_1","type":"command_execution","command":"gh pr view 42","aggregated_output":"","exit_code":null,"status":"in_progress"}}
{"type":"item.completed","item":{"id":"item_1","type":"command_execution","command":"gh pr view 42","aggregated_output":"{}","exit_code":0,"status":"completed"}}
{"type":"item.completed","item":{"id":"item_2","type":"agent_message","text":"Checking the diff."}}
{"type":"item.completed","item":{"id":"item_3","type":"agent_message","text":"verdict-pin: APPROVE submitted on abc1234d"}}
{"type":"turn.completed","usage":{"input_tokens":21422,"cached_input_tokens":18176,"output_tokens":47,"reasoning_output_tokens":12}}
LOG
