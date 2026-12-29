# ── bridge ── what the decide step holds after a dispatch: the gateway helper's globals, the pending
# set, and the runner (the manifest defaults to the clone's copy).
set -u
_fx="$(mktemp -d)"
export HOME="$_fx/home" TMPDIR="$_fx" CODEX_HOME="$_fx/codex"; mkdir -p "$HOME"
. "$REPLAY_ROOT/agents/replay/fixtures/harness-stubs.sh"
hstub_install "$_fx/bin"
cat > "$_fx/bin/stub-answer" <<'SNIP'
#!/bin/sh
printf 'CALL session %s\n' "$1" >> "$REPLAY_ACTIONS"
[ -z "${STUB_HANG:-}" ] || sleep "$STUB_HANG"
grep -q 'THE PENDING SET' "$2" && echo "CALL brief reached $1" >> "$REPLAY_ACTIONS"
printf '{"queue":[{"repo":"teststuffstash/homelab","number":11}]}\n'
exit "${STUB_RC:-0}"
SNIP
chmod +x "$_fx/bin/stub-answer"
PATH="$_fx/bin:$PATH"
. "$REPLAY_WORLD/vars.sh"
export REPLAY_ACTIONS STUB_RC="${STUB_RC:-0}" STUB_HANG="${STUB_HANG:-}" HSTUB_SUBTYPE="${HSTUB_SUBTYPE:-}"
printf 'fake-caller-token-projected' > "$_fx/token"
AGENT_GATEWAY_CALLER_TOKEN_FILE="$_fx/token"
. "$REPLAY_ROOT/agents/gateway-admit.sh"
mapfile -t GW_LLM_ENV < <(hstub_reply "$H" s-sp | jq -r '.env | to_entries[] | "\(.key)=\(.value)"')
GW_HARNESS="$H"; GW_WIRE_MODEL="m-$H"; SP_MODEL="$GW_WIRE_MODEL"; GW_SESSION_ID="s-sp"
HARNESS_RUN="$REPLAY_ROOT/agents/harness-run.sh"
printf '{"repo":"teststuffstash/homelab","number":11,"title":"t"}\n' > /tmp/set.jsonl
curl() {
  local _d="" _u="" _prev="" _a
  for _a in "$@"; do
    [ "$_prev" != -d ] || _d="$_a"
    case "$_prev$_a" in -H@*) cat "${_a#@}" >/dev/null;; esac   # read the auth header, or its writer gets EPIPE
    case "$_a" in http*) _u="$_a";; esac
    _prev="$_a"
  done
  printf 'CALL curl %s%s\n' "$_u" "${_d:+ $_d}" >> "$REPLAY_ACTIONS"
}
