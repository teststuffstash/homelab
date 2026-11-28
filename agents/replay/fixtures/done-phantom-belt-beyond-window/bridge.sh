# gh_label_add / gh_label_rm — the shipped REST label transport the clause calls (FU-290); sourced, never stubbed.
. "$REPLAY_ROOT/agents/machine-comment.sh"
# ── bridge ── the per-repo loop variables the agent/done phantom belt holds by the time the
# block runs. Every name is a SCAN name (`slug`, `repo`, `dispatchable`, `orphans`) — a bridge
# that invents one pins a different clause.
#
# `done_closed` and `done_merged` are fetched INSIDE the block via `gh issue list` and `gh pr list`;
# the gh stub serves them from world/gh/ files. The bridge provides the loop context variables.
slug="teststuffstash/homelab"
repo="homelab"
dispatchable=1
orphans=""
# C4C5_PERSIST_S is set by the scan's own config; provide a value for replay.
C4C5_PERSIST_S=300
ISSUE_LIST_LIMIT=200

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
