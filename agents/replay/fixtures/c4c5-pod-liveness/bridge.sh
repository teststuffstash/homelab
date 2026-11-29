# ── bridge ── per-repo loop variables for the C4/C5 selector test with per-issue liveness.
# Sets up the world-specific data. The replay harness will load world-specific files to test
# the selector with different combinations of live pods and phantom issues.
slug="teststuffstash/homelab"
repo="homelab"
dispatchable=1
c6g_nums=""
goalbased_nums=""
c4c5_cleared=""
orphans=""
units=""
resumable_branches=""
BODIES="$(cat "$REPLAY_WORLD/gh/pr-list-open.json")"
inprog="$(cat "$REPLAY_WORLD/gh/issue-list-inprog.json")"
db=""
sess_nums=""
cg=""
gb=""
infeas_done=""
c6db_nums=""
# Bind PODS from the world's kubectl stub (probe-fail world: let scan's probe fail)
if [ "${STUB_KUBECTL:-}" = "fail" ]; then
  PODS=""
  dispatchable=""
else
  PODS="$(jq -r '.items[]?.metadata.name' "$REPLAY_WORLD/kubectl/get-pods.json" 2>/dev/null)" || PODS=""
fi
C4C5_PERSIST_S=900
KUBECTL="kubectl"
KUBE=""
ITEM_CLASS_ROWS=""
item_class_push() {
  local repo="${1:?}" item="${2:?}" class="${3:?}" who="${4:?}"
  ITEM_CLASS_ROWS="${ITEM_CLASS_ROWS}${repo}|${item}|${class}|${who}|...\n"
}

# ── beyond-window ── active only for rows that set MODEL_MERGED_LIST=1 (the recorded merged list of
# every other row is served whatever the flags, as before). GitHub's own LIST semantics for `gh pr list --state merged` (homelab#3826), the
# server side the recorded stub cannot model: `--base <b>` keeps entries whose `baseRefName` is <b>,
# `--search "\"#<n>\" in:body"` keeps entries whose body contains `#<n>`, then `--limit <l>` keeps the
# first <l> of the recorded order (newest-CREATED first). Same shape as the fu143-goal-child-closeout
# bridge's wrapper, plus --search and a `--jq` that the stub evaluates before this filter sees the
# result (a bodies array is filtered as strings). The recorded file is 60 deep: an unscoped
# `--limit 40|30` read never reaches the one PR that cites the issue (entry 60).
gh() {
  [ "${MODEL_MERGED_LIST:-}" = 1 ] || { command gh "$@"; return; }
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
