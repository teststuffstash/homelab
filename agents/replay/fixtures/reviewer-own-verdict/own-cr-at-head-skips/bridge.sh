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
