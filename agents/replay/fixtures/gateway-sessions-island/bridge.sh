# ── bridge ── a platform ride with a recipe, as the scan launches it; each row overrides from vars.sh.
set -euo pipefail
LAUNCH_ISLAND_FALLBACK=1; LAUNCH_ISLAND_SHADOW=0; AGENT_PUSHGATEWAY_URL=""
PROJECT="homelab"; TASK="issue-42"; ROUND="1"; HARNESS="opencode"; MODEL="x"; HARNESS_SET=""; MODEL_SET=""
KUBECTL="kubectl"; KUBE=""; NS="homelab"; RUN_CMD=""; RECIPE=".agents/fix.yaml"; POD="agent-homelab-issue-42-r1"
AGENT_GATEWAY=sessions; ORIG_ARGS=(homelab --task issue-42 --recipe .agents/fix.yaml)
_srow='{"name":"platform","repos":["homelab"]}'
_gw_tokf="$(mktemp)"; printf 'fake-caller-token-projected' > "$_gw_tokf"
AGENT_GATEWAY_CALLER_TOKEN_FILE="$_gw_tokf"
END_WITH=""; PREFETCH_TRAP=""; CREATE_FAILS=""; NO_GLUE=""; SIGNAL=""; CRASH=""
. "$REPLAY_WORLD/vars.sh"
if [ -n "$NO_GLUE" ]; then
  HERE="$(mktemp -d)/agents"; mkdir "$HERE"; cp "$REPLAY_ROOT/agents/gateway-admit.sh" "$HERE/"
else
  . "$REPLAY_ROOT/islands/launch/bin/launcher.sh"
  launch_island_ride() { printf 'CALL island-launcher %s\n' "$*" >> "$REPLAY_ACTIONS"; exit 0; }
  launch_island_ride_shadow() {
    printf 'CALL compare old=%s manifest=%s session=%s argv=%s\n' "$1" "$([ -z "$2" ] || head -1 "$2")" "$GW_SESSION_ID" "${*:3}" >> "$REPLAY_ACTIONS"
  }
fi
run_phase() { printf 'CALL run_phase %s\n' "$*" >> "$REPLAY_ACTIONS"; }
rm() {
  case "$*" in "-f ${POD_MANIFEST:-none}") echo "CALL rm the manifest file" >> "$REPLAY_ACTIONS";; esac
  command rm "$@"
}
kubectl() {
  case "$*" in
    *" create -f -") printf 'CALL kubectl %s < %s\n' "$*" "$(head -1)" >> "$REPLAY_ACTIONS"; [ -z "$CREATE_FAILS" ];;
    *) printf 'CALL kubectl %s\n' "$*" >> "$REPLAY_ACTIONS";;
  esac
}
curl() {
  local _o="" _m="POST" _u="" _prev="" _a
  for _a in "$@"; do
    case "$_prev" in -o) _o="$_a";; -X) _m="$_a";;
      -H) case "$_a" in @*) cat "${_a#@}" >/dev/null;; esac;; esac
    case "$_a" in http*) _u="$_a";; esac
    _prev="$_a"
  done
  printf 'CALL curl %s %s\n' "$_m" "$_u" >> "$REPLAY_ACTIONS"
  [ "$_m" = DELETE ] && return 0
  [ -z "$_o" ] || printf '%s' '{"decision":"dispatch","session":{"id":"s-1","expires_at":"2026-12-25T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/sonnet","env_keys":["ANTHROPIC_BASE_URL","ANTHROPIC_AUTH_TOKEN","ANTHROPIC_MODEL"],"pull_url":"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-1/env","context_tokens":null}' > "$_o"
  printf '200'
}
