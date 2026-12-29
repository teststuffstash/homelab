# shellcheck shell=bash
# harness-stubs.sh — PATH stubs for the four harnesses agents/harness-run.sh runs (homelab#5558),
# shared by the lane tests (responder, deep dig, island rules digest) and the fix-debounce set-pass
# fixtures. Sourcing defines functions only.
#
#   hstub_install <bindir>   writes claude, agent-codex, opencode and goose stubs. Each calls the
#       test's own `stub-answer <harness> <prompt-file> <argv...>` (on PATH): its stdout is the
#       session's answer and its rc the harness's. The stub wraps the answer in the harness's
#       native output (claude's result object; codex, opencode and goose event streams).
#   hstub_reply <harness> <session-id>   the gateway's POST /sessions dispatch body naming it.
hstub_install() {
  local bin="$1"; mkdir -p "$bin"
  cat > "$bin/claude" <<'STUB'
#!/bin/bash
for p in "$@"; do :; done
f="$(mktemp)"
case "$p" in "Read "*" in full"*) p="${p#Read }"; cat "${p%% in full*}" > "$f";; *) printf '%s' "$p" > "$f";; esac
a="$(stub-answer claude "$f" "$@")"; rc=$?; rm -f "$f"
# HSTUB_SUBTYPE: claude ends in an error object of that subtype, with no `result`.
[ -z "${HSTUB_SUBTYPE:-}" ] || { jq -cn --arg s "$HSTUB_SUBTYPE" '{type:"result", subtype:$s, is_error:true, num_turns:1, usage:{}}'; exit 1; }
jq -cn --arg r "$a" --argjson e "$([ $rc = 0 ] && echo false || echo true)" '{type:"result", subtype:"success", is_error:$e, result:$r, num_turns:1, usage:{}}'
exit $rc
STUB
  cat > "$bin/agent-codex" <<'STUB'
#!/bin/bash
for p in "$@"; do :; done
f="$(mktemp)"
case "$p" in "Read "*" in full"*) p="${p#Read }"; cat "${p%% in full*}" > "$f";; *) printf '%s' "$p" > "$f";; esac
a="$(stub-answer codex "$f" "$@")"; rc=$?; rm -f "$f"
jq -cn --arg r "$a" '{type:"item.completed", item:{type:"agent_message", text:$r}}, {type:"turn.completed", usage:{}}' > "$RUN_LOG"
exit $rc
STUB
  cat > "$bin/opencode" <<'STUB'
#!/bin/bash
for p in "$@"; do :; done
f="$(mktemp)"
case "$p" in "Read "*" in full"*) p="${p#Read }"; cat "${p%% in full*}" > "$f";; *) printf '%s' "$p" > "$f";; esac
a="$(stub-answer opencode "$f" "$@")"; rc=$?; rm -f "$f"
jq -cn --arg r "$a" '{type:"text", part:{text:$r}}, {type:"step_finish", part:{tokens:{}}}'
exit $rc
STUB
  cat > "$bin/goose" <<'STUB'
#!/bin/bash
f=""; prev=""; for p in "$@"; do [ "$prev" = -i ] && f="$p"; prev="$p"; done
a="$(stub-answer goose "$f" "$@")"; rc=$?
jq -cn --arg r "$a" '{type:"message", message:{id:"m1", role:"assistant", content:[{type:"text", text:$r}]}}, {type:"complete"}'
exit $rc
STUB
  chmod +x "$bin/claude" "$bin/agent-codex" "$bin/opencode" "$bin/goose"
}

hstub_reply() {
  local rail key
  case "$1" in
    claude) rail=anthropic; key=ANTHROPIC_MODEL;;
    codex) rail=codex; key=CODEX_MODEL;;
    opencode) rail=opencode; key=OPENCODE_CONFIG_CONTENT;;
    goose) rail=opencode; key=GOOSE_MODEL;;
  esac
  jq -cn --arg h "$1" --arg id "$2" --arg rail "$rail" --arg k "$key" \
    '{decision:"dispatch", session:{id:$id, token:"gws_STUB", expires_at:"2026-12-29T00:00:00Z"}, rail:$rail, harness:$h,
      model:("m-" + $h), env:{($k):("m-" + $h), STUB_GW_TOKEN:"gws_STUB"}, context_tokens:200000}'
}
