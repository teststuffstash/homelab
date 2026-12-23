# ── bridge ── the launcher state the block reads, as a platform (homelab project) ad-hoc ride with
# today's argv defaults; each row overrides from $REPLAY_WORLD/vars.sh. `curl` serves the row's
# gateway answer ($GW_REPLY_HTTP + $GW_REPLY_BODY; HTTP 000 = connection refused, curl exit 7)
# and records every call. A bound answer carries no token; the one row whose gateway answers one
# anyway uses `gws_` + 32 A's — post.sh greps every launcher variable for it.
# The leak probe's baseline (homelab#3092): the `gws_`-bearing state INHERITED from the caller —
# a gateway-ride worker pod's own ANTHROPIC_AUTH_TOKEN holds one — snapshotted to a file BEFORE
# anything here or in the block runs, so post.sh counts only state the block set or changed.
_gw_inherited="$(mktemp)"; (set -o posix; set) | grep 'gws_' > "$_gw_inherited" || true
# The old admission alone: the launch island's seam in front of it is gateway-admit-island's.
LAUNCH_ISLAND_FALLBACK=1; LAUNCH_ISLAND_SHADOW=0; AGENT_PUSHGATEWAY_URL=""
PROJECT="homelab"; TASK=""; ROUND="1"; HARNESS="opencode"; MODEL="openrouter/deepseek/deepseek-v4-flash"
HARNESS_SET=""; MODEL_SET=""; KUBECTL="kubectl"; KUBE=""; NS="homelab"
RUN_CMD="echo replay"; RECIPE=""   # headless by default (an interactive ride is its own row)
# The clock, pinned: +%s (the session-list half's age read) answers GW_NOW_EPOCH — default
# 1796501927 = 2026-12-05T20:18:47Z, homelab#4142 r1's relaunch instant; anything else answers the
# ad-hoc pod name's clock (agent-homelab-120000).
date() { case "$*" in *+%s*) echo "${GW_NOW_EPOCH:-1796501927}";; *) echo 120000;; esac; }
_srow='{"name":"platform","repos":["homelab"]}'
GW_REPLY_HTTP="200"; GW_REPLY_BODY=""
# GET /sessions?task= (the same-key gate's session-list half) answers GW_LIST_HTTP + GW_LIST_BODY
# (default: 200, no sessions); HTTP 000 = connection refused, curl exit 7.
GW_LIST_HTTP="200"; GW_LIST_BODY='{"sessions":[]}'
# The caller token (GW-SESSIONS-AUTH): by default the pod's projected file, here a temp file holding
# a plain fixture string (never JWT-shaped); a row unsets it via AGENT_GATEWAY_CALLER_TOKEN_FILE.
_gw_tokf="$(mktemp)"; printf 'fake-caller-token-projected' > "$_gw_tokf"
AGENT_GATEWAY_CALLER_TOKEN_FILE="${AGENT_GATEWAY_CALLER_TOKEN_FILE-$_gw_tokf}"
. "$REPLAY_WORLD/vars.sh"
# `kubectl create token` (the jail canary's mint) answers a fixture token and records the call.
kubectl() {
  printf 'CALL kubectl %s\n' "$*" >> "$REPLAY_ACTIONS"
  case "$*" in
    *"create token"*) [ -n "${GW_MINT_FAILS:-}" ] && return 1; printf 'fake-caller-token-minted';;
    *"get pod"*) [ -z "${GW_POD_READ_FAILS:-}" ] || return 1; printf '%s' "${GW_POD_PHASE:-}";;
  esac
}
curl() {
  local _o="" _d="" _m="POST" _u="" _prev="" _auth=""
  for _a in "$@"; do
    case "$_prev" in -o) _o="$_a";; -d) _d="$_a";; -X) _m="$_a";;
      -H) case "$_a" in @*) _auth="$(sed -n 's/^Authorization: //p' "${_a#@}")";; esac;; esac
    case "$_a" in http*) _u="$_a";; esac
    _prev="$_a"
  done
  printf 'CALL curl %s %s [auth: %s]%s\n' "$_m" "$_u" "${_auth:-none}" "${_d:+ $_d}" >> "$REPLAY_ACTIONS"
  [ "$_m" = "DELETE" ] && return 0
  if [ "$_m" = "GET" ]; then
    if [ "$GW_LIST_HTTP" = "000" ]; then printf '000'; return 7; fi
    [ -z "$_o" ] || printf '%s' "$GW_LIST_BODY" > "$_o"
    printf '%s' "$GW_LIST_HTTP"; return 0
  fi
  if [ "$GW_REPLY_HTTP" = "000" ]; then printf '000'; return 7; fi
  [ -z "$_o" ] || printf '%s' "$GW_REPLY_BODY" > "$_o"
  printf '%s' "$GW_REPLY_HTTP"
}
