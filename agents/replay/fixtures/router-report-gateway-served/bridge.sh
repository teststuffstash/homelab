# ── bridge ── a headless /sessions ride on the opencode rail that ended clean (the retro's goose
# cell, homelab#4319); each row overrides the session row's answer from $REPLAY_WORLD/vars.sh.
HERE="$REPLAY_ROOT/agents"
PROXY_URL="http://openrouter-proxy.agent-egress.svc.cluster.local:8080"
GW_SESSIONS="1"; GW_SESSION_ID="0123abcd"; GW_URL="http://agent-gateway.agent-egress.svc.cluster.local:8080"
_keyref=""
POD="agent-openrouter-operator-051115"; PROJECT="openrouter-operator"; NS="openrouter-operator"
TASK="retro-r15"; ROUND="1"; KUBECTL="kubectl"; KUBE=""
MODEL="opencode-go/minimax-m4"; STRUCK_MODEL="opencode-go/minimax-m4"; AGENT_RAIL="opencode-go"
ERR_CLASS=""; PR_URL=""; WORK_BRANCH=""
STATS='{"exit_status":"clean","error_class":"","cost_usd":0}'
RUNLOG="/dev/null"
GW_ROW='{"id":"0123abcd","model":"opencode-go/minimax-m4","requests":3,"tokens_out":812}'; GW_ROW_FAILS=""
. "$REPLAY_WORLD/vars.sh"
gw_auth_header() { printf 'Authorization: Bearer fake-caller-token-projected\n' 2>/dev/null; }
gw_release() { printf 'CALL gw_release %s\n' "$GW_SESSION_ID" >> "$REPLAY_ACTIONS"; GW_SESSION_ID=""; }
kubectl() { printf 'Succeeded'; }
curl() {
  local _d="" _u="" _prev=""
  for _a in "$@"; do
    case "$_prev" in -d) _d="$_a";; esac
    # `-H @<(gw_auth_header)`: read it, as curl does — unread, its writer races a closed pipe
    case "$_a" in http*) _u="$_a";; @/dev/fd/*) cat "${_a#@}" >/dev/null;; esac
    _prev="$_a"
  done
  case "$_u" in
    */sessions/0123abcd)
      printf 'CALL curl GET %s\n' "$_u" >> "$REPLAY_ACTIONS"
      [ -z "$GW_ROW_FAILS" ] || return 22
      printf '%s' "$GW_ROW";;
    */outcome)
      printf 'CALL curl POST %s %s\n' "$_u" "$_d" >> "$REPLAY_ACTIONS"
      printf '{"id":"0123abcd","outcome":{"class":"clean"},"strike":null,"refuted":0,"replay":false}';;
    *)
      printf 'CALL curl POST %s %s\n' "$_u" "$_d" >> "$REPLAY_ACTIONS"
      printf '{}\n';;
  esac
}
