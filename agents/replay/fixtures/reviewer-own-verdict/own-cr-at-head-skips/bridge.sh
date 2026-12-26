# ── bridge — seams only, no gate logic (shared by every reviewer-own-verdict row). Function-shadow
# `gh` so the fixture controls the EXACT payload the currency-gate probe returns, which the
# own-verdict gate then parses (the reviewer-currency bridge shape: the CALL line goes STRAIGHT to
# the action file, never to stdout — the block runs `PR_JSON="$(gh …)"`). Hard values, no ambient
# defaults (README §Hermeticity): REVIEWER_LOGIN is the launcher's literal identity.
HERE="$REPLAY_FIXTURE"
PROJECT=test-project
PR=42
REPO_SLUG=teststuffstash/test-project
REVIEWER_LOGIN=homelab-reviewer
. "${REPLAY_ROOT}/agents/pr-last-edited.sh"
. "${REPLAY_ROOT}/agents/pr-same-patch.sh"

gh() {
  {
    printf 'CALL gh'
    for _a in "$@"; do
      printf ' %s' "$_a"
    done
    printf '\n'
  } >> "$REPLAY_ACTIONS"
  if [ "${1-}" = api ] && [ "${2-}" = graphql ]; then
    if [ -f "$REPLAY_WORLD/gh/graphql-last-edited.json" ]; then
      cat "$REPLAY_WORLD/gh/graphql-last-edited.json"
      return 0
    fi
    echo "gh: graphql read failed (the world holds no gh/graphql-last-edited.json)"
    return 1
  fi
  # The same-patch case's REST reads: the PR's base ref, then one diff per commit
  # (compare/<base>...<oid>, served from gh/compare-<oid>.diff). A world without the file fails
  # the read, as an unreachable API would.
  if [ "${1-}" = api ]; then
    for _a in "$@"; do
      case "$_a" in
        repos/*/pulls/42)
          [ -f "$REPLAY_WORLD/gh/pulls-42.json" ] && { cat "$REPLAY_WORLD/gh/pulls-42.json"; return 0; }
          echo "gh: HTTP 404"; return 1 ;;
        repos/*/compare/*...*)
          [ -f "$REPLAY_WORLD/gh/compare-${_a##*...}.diff" ] && { cat "$REPLAY_WORLD/gh/compare-${_a##*...}.diff"; return 0; }
          echo "gh: HTTP 404"; return 1 ;;
      esac
    done
  fi
  if [ -f "$REPLAY_WORLD/gh/pr-view-42.json" ]; then
    cat "$REPLAY_WORLD/gh/pr-view-42.json"
    return 0
  fi
  if [ -f "$REPLAY_WORLD/gh/pr-view-42.txt" ]; then
    cat "$REPLAY_WORLD/gh/pr-view-42.txt"
    return 0
  fi
  return 1
}
