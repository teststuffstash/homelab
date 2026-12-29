# ── bridge ── the per-repo loop state the same-patch-merge + review-pick blocks read (reflex
# variable names: `prs`, `slug`, `REVIEWER_LOGIN`, `DEFAULT_BRANCH`) plus a function-shadowed `gh`
# serving the same-patch read its compare diffs (gh/compare-<oid>.diff) and recording each CALL to
# the action file. The helper is sourced from the tree (the reflex sources it at the top).
prs="$(cat "$REPLAY_WORLD/gh/pr-list.json")"
slug=teststuffstash/homelab
REVIEWER_LOGIN="homelab-reviewer"
DEFAULT_BRANCH="master"
. "${REPLAY_ROOT}/agents/pr-same-patch.sh"
gh() {
  {
    printf 'CALL gh'
    for _a in "$@"; do
      printf ' %s' "$_a"
    done
    printf '\n'
  } >> "$REPLAY_ACTIONS"
  for _a in "$@"; do
    case "$_a" in
      repos/*/compare/*...*)
        [ -f "$REPLAY_WORLD/gh/compare-${_a##*...}.diff" ] && { cat "$REPLAY_WORLD/gh/compare-${_a##*...}.diff"; return 0; }
        echo "gh: HTTP 404"; return 1 ;;
    esac
  done
  return 1
}
