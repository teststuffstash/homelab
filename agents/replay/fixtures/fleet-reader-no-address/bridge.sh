# gh_label_add / gh_label_rm — the shipped REST label transport the clause calls (FU-290); sourced, never stubbed.
. "$REPLAY_ROOT/agents/machine-comment.sh"
# ── bridge ── the per-repo loop variables the fleet reader holds by the time the block runs.
slug="teststuffstash/homelab"
repo="homelab"
dispatchable=1
orphans=""
openall="$(cat "$REPLAY_WORLD/gh/issue-list-openall.json")"
DATE_TS=1788285600   # 2026-09-01T18:00:00Z, 3h after the last strike — the live window

# ── stub ── the clock, deterministic from DATE_TS.
date() {
  case "$*" in
    *"+%s") printf '%s' "$DATE_TS" ;;
    *) printf 'CALL date %s\n' "$*" >> "$REPLAY_ACTIONS"; printf 'TIMESTAMP' ;;
  esac
}
item_class_push() { :; }

# ── stub ── `curl` is RECORDED (`gh` is recorded by the harness's stub): any call is a red.
curl() {
  printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"
  printf '%s' '{"serving_classes":[],"pair_cooldowns":[],"generations_24h":[]}'
}
