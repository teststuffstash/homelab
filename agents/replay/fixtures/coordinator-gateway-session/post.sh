# ── observation point ── not launcher code: what the launcher rendered, then the in-pod function
# RUN against the seams (the pod's shell: bash, set +e, the manifest env exported).
echo "GW_COORD='${GW_COORD}'"
printf 'RUNNER %s\n' "$RUNNER"
if [ -z "$COORD_GW_FN" ]; then echo "COORD_GW_FN: empty"; echo "REACHED: end"; exit 0; fi
set +u +e
_t="$REPLAY_WORLD/pod"; mkdir -p "$_t/agents" "$_t/bin" "$_t/tmp"
ln -s "$REPLAY_ROOT/agents/gateway-admit.sh" "$_t/agents/gateway-admit.sh"
printf '#!/bin/sh\necho "CALL subscription-latch SUBSCRIPTION_TIER=$SUBSCRIPTION_TIER" >> %s\nexit %s\n' "$REPLAY_ACTIONS" "$LATCH_RC" > "$_t/agents/subscription-latch.sh"
printf '#!/bin/sh\necho "CALL claude $* [ANTHROPIC_BASE_URL=$ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN=$ANTHROPIC_AUTH_TOKEN ANTHROPIC_MODEL=${ANTHROPIC_MODEL:-} CLAUDE_CODE_MAX_CONTEXT_TOKENS=${CLAUDE_CODE_MAX_CONTEXT_TOKENS:-}]" >> %s\nexit 0\n' "$REPLAY_ACTIONS" > "$_t/bin/claude"
chmod +x "$_t/bin/claude"
# agent-codex: records argv, the env coord_codex hands it, prints a banner + one JSON line (which
# must stay off the pod log) and writes a codex event stream to RUN_LOG.
cat > "$_t/bin/agent-codex" <<STUB
#!/usr/bin/env bash
{ echo "CALL agent-codex argc=\$# [OPENAI_BASE_URL=\${OPENAI_BASE_URL-} OPENAI_API_KEY=\${OPENAI_API_KEY-} CODEX_MODEL=\${CODEX_MODEL-} RUN_LOG=\${RUN_LOG#\$REPLAY_WORLD/}]"
  i=0; for a in "\$@"; do i=\$((i + 1)); printf 'ARG%d %s\n' "\$i" "\$(printf '%s' "\$a" | sed "s|\$REPLAY_WORLD/||g" | tr '\n' '|')"; done
  # the prompt file argv points at: its size, first and last lines
  _pf="\$(printf '%s' "\${@: -1}" | sed -n 's/^Read \([^ ]*\) in full.*/\1/p')"
  [ -z "\$_pf" ] || printf 'PROMPT-FILE bytes=%s first=%s last=%s\n' "\$(wc -c < "\$_pf")" "\$(head -n1 "\$_pf" | cut -c1-60)" "\$(tail -n1 "\$_pf" | cut -c1-60)"; } >> "$REPLAY_ACTIONS"
echo "→ agent-codex: provider block rendered (stub)"
echo '{"type":"thread.started","thread_id":"stub-thread"}'
printf '%s\n' '{"type":"thread.started","thread_id":"stub-thread"}' \
  '{"type":"item.completed","item":{"id":"item_0","type":"agent_message","text":"tick done"}}' > "\$RUN_LOG"
exit 0
STUB
chmod +x "$_t/bin/agent-codex"
# opencode: records argv and the env the opencode arm hands it, and prints its event stream (the arm
# tees stdout to the run log). OC_FAIL=1 = an error event and rc 1, the shape of a serving failure.
[ -z "${OC_STDERR:-}" ] || printf '%s\n' "$OC_STDERR" > "$_t/oc.stderr"
cat > "$_t/bin/opencode" <<STUB
#!/usr/bin/env bash
{ echo "CALL opencode argc=\$# [OPENCODE_CONFIG_CONTENT=\${OPENCODE_CONFIG_CONTENT-} PROJECT_CONFIG_OFF=\${OPENCODE_DISABLE_PROJECT_CONFIG:-no}]"
  i=0; for a in "\$@"; do i=\$((i + 1)); printf 'ARG%d %s\n' "\$i" "\$a"; done
  printf 'AGENTS-MD %s\n' "\$(head -n1 "\$HOME/.config/opencode/AGENTS.md" | cut -c1-60)"; } >> "$REPLAY_ACTIONS"
[ ! -f "$_t/oc.stderr" ] || cat "$_t/oc.stderr" >&2
if [ "${OC_FAIL:-0}" = 1 ]; then
  echo '{"type":"error","sessionID":"ses_1","error":{"type":"provider.internal","message":"boom upstream"}}'
  exit 1
fi
printf '%s\n' '{"type":"text","sessionID":"ses_1","part":{"text":"tick done"}}' \
  '{"type":"step_finish","sessionID":"ses_1","part":{"tokens":{"input":10,"output":2}}}'
STUB
chmod +x "$_t/bin/opencode"
# goose: records argv and the dispatch env the goose arm hands it, and prints its stream-json events.
cat > "$_t/bin/goose" <<STUB
#!/usr/bin/env bash
{ echo "CALL goose argc=\$# [GOOSE_PROVIDER=\${GOOSE_PROVIDER-} GOOSE_MODEL=\${GOOSE_MODEL-} GOOSE_MAX_TURNS=\${GOOSE_MAX_TURNS-}]"
  i=0; for a in "\$@"; do i=\$((i + 1)); printf 'ARG%d %s\n' "\$i" "\$(printf '%s' "\$a" | sed "s|\$REPLAY_WORLD/||g")"; done
  printf 'INSTRUCTIONS %s\n' "\$(tr '\n' '|' < "\${@: -1}")"; } >> "$REPLAY_ACTIONS"
printf '%s\n' '{"type":"message","message":{"id":"m1","role":"assistant","content":[{"type":"text","text":"tick done"}]}}' \
  '{"type":"complete","input_tokens":10,"output_tokens":2}'
STUB
chmod +x "$_t/bin/goose"
export HOME="$_t/home"; unset XDG_CONFIG_HOME
PATH="$_t/bin:$PATH"; COORD_HOMELAB="$_t"; TMPDIR="$_t/tmp"
AGENT_GATEWAY_CALLER_TOKEN_FILE="$_t/caller-token"
[ "$TOKEN_PRESENT" = 1 ] && printf 'fake-caller-token-projected' > "$AGENT_GATEWAY_CALLER_TOKEN_FILE"
# an ambient environment the dispatch env must override (the manifest carries neither)
export ANTHROPIC_BASE_URL="http://openrouter-proxy.agent-egress.svc.cluster.local:8080/anthropic"
export ANTHROPIC_AUTH_TOKEN="ref:agent-coordinator/coordinator-claude"
export MODEL
cat() { if [ "${1:-}" = "/work/coord-run" ]; then printf '%s' "$RUN_CMD"; else command cat "$@"; fi; }
curl() {
  local _o="" _d="" _m="POST" _u="" _prev="" _auth="" _a
  for _a in "$@"; do
    case "$_prev" in -o) _o="$_a";; -d) _d="$_a";; -X) _m="$_a";;
      -H) case "$_a" in @*) _auth="$(sed -n 's/^Authorization: //p' "${_a#@}")";; esac;; esac
    case "$_a" in http*) _u="$_a";; esac
    _prev="$_a"
  done
  printf 'CALL curl %s %s [auth: %s]%s\n' "$_m" "$_u" "${_auth:-none}" "${_d:+ $_d}" >> "$REPLAY_ACTIONS"
  [ "$_m" = "DELETE" ] && return 0
  if [ "$GW_REPLY_HTTP" = "000" ]; then printf '000'; return 7; fi
  [ -z "$_o" ] || printf '%s' "$GW_REPLY_BODY" > "$_o"
  printf '%s' "$GW_REPLY_HTTP"
}
[ -z "${BRIEF_FILE_BODY:-}" ] || { printf '%s' "$BRIEF_FILE_BODY" > "$_t/brief.md"; CS_BRIEF_OVERRIDE="$_t/brief.md"; }
eval "$COORD_GW_FN"
[ -z "${CS_BRIEF_OVERRIDE:-}" ] || CS_BRIEF="$CS_BRIEF_OVERRIDE"
[ -z "${NO_OPENCODE:-}" ] || { rm "$_t/bin/opencode"; command() { case "$*" in "-v opencode") return 1;; *) builtin command "$@";; esac; }; }
export REPLAY_WORLD
coord_gw_claude; rc=$?
echo "rc=${rc} CS_DEFERRED='${CS_DEFERRED:-}' MODEL='${MODEL}' env file left: $([ -e "$_t/tmp/coord-gw.env" ] && echo yes || echo no)"
echo "REACHED: end"
