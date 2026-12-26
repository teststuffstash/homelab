# ── bridge ── the helper sourced as a launcher sources it, under set -u, with the checkout's own
# islands/launch beside it; a row with NO_MEMBER sources it from a directory without one.
set -u
_gw_tokf="$(mktemp)"; printf 'fake-caller-token-projected' > "$_gw_tokf"
AGENT_GATEWAY_CALLER_TOKEN_FILE="$_gw_tokf"
AGENT_PUSHGATEWAY_URL="http://pushgateway.test"
GW_REPLY_HTTP="200"; GW_REPLY_BODY='""'; ENVF="$REPLAY_WORLD/llm.env"; ADMIT_ARGS=(); NO_MEMBER=""
. "$REPLAY_WORLD/vars.sh"
_gw_src="$REPLAY_ROOT/agents"
if [ -n "$NO_MEMBER" ]; then _gw_src="$(mktemp -d)/agents"; mkdir "$_gw_src"; cp "$REPLAY_ROOT/agents/gateway-admit.sh" "$_gw_src/"; fi
. "$_gw_src/gateway-admit.sh"
curl() {
  local _o="" _d="" _m="POST" _u="" _prev="" _a
  for _a in "$@"; do
    case "$_prev" in -o) _o="$_a";; -d) _d="$_a";; -X) _m="$_a";;
      -H) case "$_a" in @*) cat "${_a#@}" >/dev/null;; esac;; esac
    case "$_a" in http*) _u="$_a";; esac
    _prev="$_a"
  done
  printf 'CALL curl %s %s%s\n' "$_m" "$_u" "${_d:+ $_d}" >> "$REPLAY_ACTIONS"
  case "$_m" in DELETE) return 0;; PUT) cat >/dev/null; return 0;; esac
  [ -z "$_o" ] || printf '%s' "$GW_REPLY_BODY" > "$_o"
  printf '%s' "$GW_REPLY_HTTP"
}
gw_preflight_caller
rc=0
gw_admit "${ADMIT_ARGS[@]}" || rc=$?
