# gh_label_add / gh_label_rm — the shipped REST label transport the clause calls (FU-290); sourced, never stubbed.
. "$REPLAY_ROOT/agents/machine-comment.sh"
# ── bridge ── the per-stack loop variables the goal-lane block reads. Every name here is a SCAN
# variable set earlier in the per-repo loop (`slug`, `repo`, `openall`, `orphans`, `units`), never
# a harness invention — a bridge that renames things is a bridge that pins a different clause.
#
# `openall` is the ONE open-issue fetch the whole per-repo loop derives from (coordinator-scan.sh
# §"ONE fetch, two derivations"). It is read far above the sentinel, so it arrives as a fixture
# file rather than a stub recording — the honest split: what the block CALLS is recorded under
# world/gh/, what it INHERITS is set here.
# The REAL findings-store helpers, SOURCED from the checkout unconditionally (extraction-never-
# transcription — the goal-ancestor family's goal-budget.sh precedent). Production's scan sources
# them at top; the extracted block gets them here. Only the checkpoint-due and nonassembly rows
# reach the store fns, but sourcing a helper with a source-guard is harmless on the terminal rows.
# Every read/write they make rides the PATH-shim gh.
. "$REPLAY_ROOT/agents/goal-budget.sh"
. "$REPLAY_ROOT/agents/footprint.sh"
. "$REPLAY_ROOT/agents/goal-findings.sh"
HERE="$REPLAY_ROOT/agents"
slug="$IN_SLUG"
repo="$IN_REPO"
openall="$(cat "$REPLAY_FIXTURE/world/openall.json")"
# `prsjson` is the per-repo OPEN-PR fetch (coordinator-scan.sh §"ONE fetch, two derivations",
# the same fetch the changes-requested clause reads). The (b) HOLD (homelab#2477) probes it for
# an OPEN `goal/**`-head PR carrying the goal's `Assembly-for:` trailer, so it arrives the same
# way `openall` does: a variable the block INHERITS, set here from the world, never a recorded
# call. Both worlds carry `[]` — no assembly PR — which is why every pre-#2477 row's stream is
# byte-identical; the #2477 rows overlay a world whose file carries the open assembly PR.
prsjson="$(cat "$REPLAY_FIXTURE/world/prsjson.json")"
orphans=""
units=""
punits=""
# The (b) HOLD's side map (homelab#2477) — the `assembly_cr_prs` shape, initialised per stack in
# the scan's per-repo loop. The goal lane appends to it when (b) fires against an OPEN assembly PR.
goal_ckpt_b_prs=""
# The (c) HOLD's side map (homelab#2565) — same shape, carrying the undispositioned-member SET's
# fingerprint. The goal lane appends to it when (c) fires against a set the marker does not
# already record; the dispatch-marker block (a separate fixture) reads it back.
goal_ckpt_c_issues=""
# ── goal-decompose block variables ── set via env for the two new rows (base-required,
# base-master-pass); empty for existing rows so the block is a no-op.
qclass="${QCLASS:-}"
qnum="${QNUM:-}"
qbase_raw="${QBASE_RAW:-}"
qpin="${QPIN:-}"
# ── stub ── the scan accumulates rows during a pass and flushes one POST per (tick, namespace),
# so a harness running one extracted block has no flush to assert on.
item_class_push() { :; }

# ── FIX #1451: cross-repo goal member fixture ──
# For the cross-repo test, manually construct _kidsall_stack with issues from the goal's tree
# across multiple repos. The code will then see the cross-repo member and count it.
# This simulates what the union-across-repos code path (post-fix) produces.
if [ "${CROSS_REPO_TEST:-}" = 1 ]; then
  # Manually construct kidsall with repo-qualified keys for all descendants
  # Goal #29's tree: #30, #31 (closed, circles), #77 (open post-launch, circles), #115 (open, agent-runtime)
  # Plus #240 (unrelated, circles), and collision case: agent-runtime#30 (same number, different repo/parent)
  _kidsall_stack='[
    {"number": 29, "state": "OPEN", "closedAt": null, "parent": null, "labels": [], "repo": "circles", "parentKey": null},
    {"number": 30, "state": "CLOSED", "closedAt": "2026-08-08T12:00:00Z", "parent": {"number": 29}, "labels": [{"name": "agent-fix"}, {"name": "agent/done"}], "repo": "circles", "parentKey": "circles#29"},
    {"number": 31, "state": "CLOSED", "closedAt": "2026-08-09T09:10:00Z", "parent": {"number": 29}, "labels": [{"name": "agent-fix"}, {"name": "agent/done"}], "repo": "circles", "parentKey": "circles#29"},
    {"number": 77, "state": "OPEN", "closedAt": null, "parent": {"number": 29}, "labels": [], "repo": "circles", "parentKey": "circles#29"},
    {"number": 240, "state": "OPEN", "closedAt": null, "parent": null, "labels": [{"name": "agent-fix"}, {"name": "agent/queued"}], "repo": "circles", "parentKey": null},
    {"number": 115, "state": "OPEN", "closedAt": null, "parent": {"number": 29}, "labels": [], "repo": "agent-runtime", "parentKey": "circles#29"},
    {"number": 30, "state": "CLOSED", "closedAt": "2026-08-08T12:00:00Z", "parent": {"number": 99}, "labels": [], "repo": "agent-runtime", "parentKey": "agent-runtime#99"}
  ]'
fi

# ── seam (ADR-122 (3), homelab#1431) ── the ONE issue-body parser. The scan resolves it beside
# itself; a composition sees config-defaults BEFORE this bridge, so the path is set here.
IB_PY="$REPLAY_ROOT/agents/issue_body.py"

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
