# ── pre ── opens read_repo(), whose body is the two real per-repo read blocks (closed in bridge.sh).
scan_island_impl() { echo new; }
scan_island_signals() { { printf 'CALL scan_island_signals'; printf ' [%s]' "$@"; printf '\n'; } >> "$REPLAY_ACTIONS"; cat >/dev/null; return 0; }
ISSUE_LIST_LIMIT=100
GH_FAIL=""
gh() {   # reads succeed with [] unless GH_FAIL names this "<repo> <issue|pr>" read
  case "$1 $2" in "issue list") k=issue ;; "pr list") k=pr ;; *) return 1 ;; esac
  case "$*" in *"--repo o/$FAIL_REPO "*) [ "$GH_FAIL" = "$k" ] && return 1 ;; esac
  echo '[]'
}
read_repo() {
  slug="o/$1"
