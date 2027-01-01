# ── bridge ── the launcher state the block reads once a gateway-admitted review pod has ended: a
# platform review (homelab PR 42, round 1, dispatched by the review-platform cron), the pod's log in
# $raw, its phase and exit code as the exit-contract leg resolved them, the ride's start stamp.
# Each row overrides from $REPLAY_WORLD/vars.sh.
GW_SESSIONS="1"; GW_SESSION_ID="0123abcd"; GW_URL="http://agent-gateway.agent-egress.svc.cluster.local:8080"
PROJECT="homelab"; PR="42"; ROUND="1"; REPO_SLUG="teststuffstash/homelab"; REVIEWER_LOGIN="homelab-reviewer"
KUBECTL="kubectl"; KUBE=""; HOSTNAME=""; REVIEW_T0=""; AGENT_GATEWAY_ATTEMPT=""
REVIEW_RIDE_AT="2026-12-14T10:00:00Z"
ORIG_ARGS=(homelab 42 --loop-ns platform-agents)
_pod_phase="Failed"; _pod_rc="1"; raw="claude: fatal: stream closed"
MODEL_RAIL=""; REVIEW_HARNESS=""
GW_REPLY_STRIKE="null"; GW_OUTCOME_FAILS=""; POD_START=""
GH_PR_JSON='{"reviews":[{"author":{"login":"homelab-reviewer"},"state":"APPROVED","submittedAt":"2026-12-13T09:00:00Z"}],"comments":[{"author":{"login":"homelab-agents"},"createdAt":"2026-12-14T10:05:00Z"}],"labels":[{"name":"agent/fix"}]}'
. "$REPLAY_WORLD/vars.sh"
gw_auth_header() { printf 'Authorization: Bearer fake-caller-token-projected\n'; }
gw_release() { printf 'CALL gw_release %s\n' "$GW_SESSION_ID" >> "$REPLAY_ACTIONS"; GW_SESSION_ID=""; }
kubectl() { printf 'CALL kubectl %s\n' "$*" >> "$REPLAY_ACTIONS"; printf '%s' "$POD_START"; }
gh() {
  printf 'CALL gh %s\n' "$*" >> "$REPLAY_ACTIONS"
  [ "$GH_PR_JSON" != FAIL ] || return 1
  printf '%s' "$GH_PR_JSON"
}
bash() { printf 'CALL bash %s [AGENT_GATEWAY_ATTEMPT=%s REVIEW_T0 set: %s]\n' "$*" "${AGENT_GATEWAY_ATTEMPT:-}" "$([ -n "${REVIEW_T0:-}" ] && echo yes || echo no)" >> "$REPLAY_ACTIONS"; return 0; }
curl() {
  local _d="" _u="" _prev=""
  for _a in "$@"; do
    case "$_prev" in -d) _d="$_a";; esac
    # `-H @<(gw_auth_header)`: read it, as curl does — unread, its writer races a closed pipe
    case "$_a" in http*) _u="$_a";; @/dev/fd/*) cat "${_a#@}" >/dev/null;; esac
    _prev="$_a"
  done
  printf 'CALL curl POST %s %s\n' "$_u" "$_d" >> "$REPLAY_ACTIONS"
  [ -z "$GW_OUTCOME_FAILS" ] || return 22
  # a `clean` outcome never counts a strike (sessions.schema.json x-scope clean: null)
  local _strike="$GW_REPLY_STRIKE"
  case "$_d" in *'"class":"clean"'*) _strike="null";; esac
  printf '{"id":"0123abcd","outcome":{"class":"x"},"strike":%s,"refuted":0,"replay":false}' "$_strike"
}
