# gh_label_add / gh_label_rm — the shipped REST label transport the clause calls (FU-290); sourced, never stubbed.
. "$REPLAY_ROOT/agents/machine-comment.sh"
# ── bridge ── the per-repo loop variables the agent/review phantom belt holds by the time the
# block runs. Every name is a SCAN name (`slug`, `repo`, `BODIES`, `review_only`, `dispatchable`,
# `c4c5_cleared`, `infeas_done`, `orphans`, `units`) — a bridge that invents one pins a different
# clause.
#
# `BODIES` and `review_only` arrive as recorded files rather than stubbed calls because the
# enclosing loop fetches both far above the block under replay. The pod probes that gate the whole
# C4/C5 clause are the same story: this fixture's world is "no live worker pod, no open PR", which
# is the state the block is only ever reached in.
slug="teststuffstash/homelab"
repo="homelab"
dispatchable=1
c4c5_cleared=""
infeas_done=""
orphans=""
units=""
BODIES="$(cat "$REPLAY_WORLD/gh/pr-list-bodies.json")"
review_only="$(cat "$REPLAY_WORLD/gh/review-only.json")"
# C4C5_PERSIST_S is set by the scan's own config; provide a value for replay.
C4C5_PERSIST_S=300
# now_s must be set for the frozen-open-PR belt to measure age; use a timestamp well past C4C5_PERSIST_S from the frozen PR's updatedAt.
now_s="1787688000"  # 2026-08-25T20:00:00Z — 13h 45m past the 300s guard from frozen PR's 2026-08-25T06:15:00Z

# ── beyond-window ── GitHub's own LIST semantics for `gh pr list --state merged` (homelab#3826), the
# server side the recorded stub cannot model: `--base <b>` keeps entries whose `baseRefName` is <b>,
# `--search "\"#<n>\" in:body"` keeps entries whose body contains `#<n>`, then `--limit <l>` keeps the
# first <l> of the recorded order (newest-CREATED first). Same shape as the fu143-goal-child-closeout
# bridge's wrapper, plus --search and a `--jq` that the stub evaluates before this filter sees the
# result (a bodies array is filtered as strings). The recorded file is 60 deep: an unscoped
# `--limit 40|30` read never reaches the one PR that cites the issue (entry 60).
gh() {
  case " $* " in *" pr list "*" --state merged "*) ;; *) command gh "$@"; return ;; esac
  local _b="" _l="30" _s="" _p="" _a _n=""
  for _a in "$@"; do
    case "$_p" in --base) _b="$_a" ;; --limit) _l="$_a" ;; --search) _s="$_a" ;; esac
    _p="$_a"
  done
  _n="$(printf '%s' "$_s" | sed -n 's/^"#\([0-9][0-9]*\)" in:body$/\1/p')"
  command gh "$@" | jq -c --arg b "$_b" --arg n "$_n" --argjson l "$_l" \
    '[.[] | select($b == "" or (type == "object" and .baseRefName == $b))
          | select($n == "" or ((if type == "object" then (.body // "") else . end) | contains("#" + $n)))] | .[0:$l]'
}
