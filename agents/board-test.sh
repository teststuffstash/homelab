#!/usr/bin/env bash
# board-test.sh — the SMOKE pin for agents/board.sh (homelab#493).
#
#   bash agents/board-test.sh                   (also runs under `devbox run clause-replay`,
#                                                 registered as agents/replay/fixtures/board-classification)
#
# WHY THIS EXISTS. board.sh is the operator's who-acts todo view: read-only `gh`/`kubectl`
# retrieval whose only failure protection is a WARN belt over READ failures. The defect class a
# WARN belt cannot see is a silent jq-predicate break that EMPTIES a section while the board still
# renders healthy — PR#490's review already caught one (the SOLVE/TRIAGE disjointness bug). At
# SMOKE depth (operator scoping, 2026-08-18), this pins two things and nothing wider: one recorded
# world where each board section classifies known rows (incl. the BACKLOG aggregate/oldest math),
# and the PROBE-FAILED loudness so it cannot regress fail-open.
#
# MECHANICS. The suite is mode: suite in the replay harness: it lifts the real replay stubs
# (agents/replay/stubs/) onto a throwaway PATH bin and points them at the committed world
# (agents/replay/fixtures/board-classification/world/) — the same recorded-response machinery the
# actions-mode fixtures use, driven by the suite's own assertions. board.sh runs for REAL against
# that world with its clock pinned via BOARD_NOW (the seam it declares), so the expected/ outputs
# are the tool's own render of the recorded world, never a re-implementation.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
FIX="$ROOT/agents/replay/fixtures/board-classification/board-classification"
STUBS="$ROOT/agents/replay/stubs"
NOW=1787054400   # 2026-08-18T12:00:00Z — the world's pinned clock (world/ createdAt rows, fixture.yaml)

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ✓ %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  ✗ %s\n' "$1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/      /'; }

# present/absent read the haystack from a HERE-STRING, never `printf | grep -q`: this file runs
# under `set -o pipefail`, and grep -q exits on the first match — a printf still writing then
# takes EPIPE, the pipeline reads as failed, and a row that IS present reports "missing" (the
# 2026-09-05 CI flake on PR#1436: "printf: Broken pipe" beside a ✗ container row; local runs
# passed 5/5). Timing-dependent, so it only bites on a loaded runner.
present() { # present <desc> <needle> <haystack>
  if grep -Fq -- "$2" <<< "$3"; then ok "$1"; else bad "$1 — missing: $2"; fi
}
absent() { # absent <desc> <needle> <haystack>
  if grep -Fq -- "$2" <<< "$3"; then bad "$1 — present but must not be: $2"; else ok "$1"; fi
}
# section <header> <full-output> — the lines under one board section, up to the next § or the
# totals line (blank lines dropped). The disjointness checks must be scoped to a SECTION: an
# issue can legitimately appear elsewhere on the board (SOLVE owns agent/error, BACKLOG owns
# agent-fix), and a whole-output `absent` would red on that legitimate appearance.
section() {
  printf '%s\n' "$2" | awk -v h="$1" '
    $0 == h { insec=1; next }
    insec && /^§ / { exit }
    insec && /^totals —/ { exit }
    insec && NF { print }
  '
}

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin"
cp "$STUBS/gh" "$STUBS/kubectl" "$TMP/bin/" && chmod +x "$TMP/bin/gh" "$TMP/bin/kubectl"

# board <actions> <stderr> <extra-env> <args...>  → sets $BOARD_OUT (stdout) and $BOARD_RC
board() {
  local act="$1" err="$2" extra="$3"; shift 3
  : > "$act"; : > "$err"
  if ! BOARD_OUT="$(env $extra PATH="$TMP/bin:$PATH" REPLAY_WORLD="$FIX/world" \
      REPLAY_ACTIONS="$act" REPLAY_STUB_DIR="$STUBS" BOARD_NOW="$NOW" \
      bash "$ROOT/agents/board.sh" "$@" 2>"$err")"; then
    BOARD_RC=1
  else
    BOARD_RC=0
  fi
}

# The read-only contract: the happy runs must make exactly three calls — one AgentStack claim
# read, one issues list, one PR list — and nothing else (no loop-polls, no mutations).
readonly_calls() { # readonly_calls <desc> <actions-file>
  local desc="$1" act="$2" n
  n="$(grep -c . "$act" 2>/dev/null || true)"
  # The platform-request slice (ADR-119) adds 2 more calls: kubectl get all agentstacks
  # and gh issue list --label platform-request. Total = 5.
  if [ "$n" = 5 ] \
     && [ "$(grep -c '^CALL kubectl' "$act" || true)" = 2 ] \
     && [ "$(grep -c '^CALL gh issue list ' "$act" || true)" = 2 ] \
     && [ "$(grep -c '^CALL gh pr list ' "$act" || true)" = 1 ]; then
    ok "$desc — exactly 5 reads (2 kubectl + 2 issue list + 1 pr list), no mutations"
  else
    bad "$desc — expected exactly 5 read calls (2 kubectl + 2 issue list + 1 pr list)" "$(cat "$act")"
  fi
}

# ── the stderr contract, with the migration meter carved out (ADR-122 (3), homelab#1430) ──────
# board.sh reads the `Capability:` grammar through the ONE parser (agents/issue_body.py), which
# prints `LEGACY-GRAMMAR Capability <ref>` on stderr for every legacy fall-through. That line is
# the MIGRATION METER and is never suppressed by contract — but it is not a WARN, and the
# assertion this test has always made is "the board reported nothing wrong". So the meter lines
# are separated out, the no-WARN assertion is unchanged for everything else, and the meter is
# additionally pinned POSITIVELY: its absence would mean the board had quietly stopped reading
# through the shared parser. Both halves retire together at S8 closeout 2, with the legacy read.
stderr_clean() {   # stderr_clean <desc> <errfile>
  grep -v '^LEGACY-GRAMMAR ' "$2" > "$2.nometer" 2>/dev/null || true
  if [ ! -s "$2.nometer" ]; then ok "$1: no WARN on stderr (the LEGACY-GRAMMAR meter aside)"
  else bad "$1: unexpected stderr" "$(cat "$2.nometer")"; fi
  if grep -q '^LEGACY-GRAMMAR Capability ' "$2"; then
    ok "$1: the Capability: read ran through agents/issue_body.py (the meter fired)"
  else
    bad "$1: no LEGACY-GRAMMAR Capability line — the board is no longer reading the grammar through the one parser" "$(cat "$2")"
  fi
}

# ══ 1. the recorded world, plain view ═════════════════════════════════════════════════════════
board "$TMP/plain.actions" "$TMP/plain.err" "" platform
if [ "$BOARD_RC" = 0 ]; then ok "plain: board.sh exits 0"; else bad "plain: board.sh exited $BOARD_RC"; fi

if diff -u "$FIX/expected/board-plain.txt" <(printf '%s\n' "$BOARD_OUT") > "$TMP/plain.diff" 2>&1; then
  ok "plain: rendered board matches expected/board-plain.txt exactly"
else
  bad "plain: rendered board moved" "$(head -40 "$TMP/plain.diff")"
fi
stderr_clean "plain" "$TMP/plain.err"
readonly_calls "plain" "$TMP/plain.actions"

# ── the SOLVE/TRIAGE disjointness the round-1 review caught (PR#490) ─────────────────────────
# TRIAGE must never list an agent/*-labelled issue — those belong to SOLVE (agent/error,
# agent/blocked) or BACKLOG (agent-fix+agent/in-progress) — or a bot issue carrying agent-fix.
SEC_SOLVE="$(section '§ SOLVE (parks & latches)' "$BOARD_OUT")"
SEC_TRIAGE="$(section '§ TRIAGE' "$BOARD_OUT")"
SEC_BACKLOG="$(section '§ BACKLOG (suitable, unqueued)' "$BOARD_OUT")"
absent "disjoint: TRIAGE excludes agent/error issues (SOLVE owns them)"   "circles#101" "$SEC_TRIAGE"
absent "disjoint: TRIAGE excludes agent/blocked issues (SOLVE owns them)" "circles#102" "$SEC_TRIAGE"
absent "disjoint: TRIAGE excludes the error+blocked overlap"              "circles#103" "$SEC_TRIAGE"
absent "disjoint: TRIAGE excludes a queued (state-labelled) issue"        "circles#110" "$SEC_TRIAGE"
absent "disjoint: a bot issue with agent-fix is BACKLOG, not TRIAGE"      "circles#113" "$SEC_TRIAGE"
absent "triage: post-launch buckets are containers, not work"             "circles#112" "$SEC_TRIAGE"
absent "triage: stint: parents are containers, not strays (2026-08-19)"   "circles#115" "$SEC_TRIAGE"
absent "triage: a zero-label issue younger than a day waits"              "circles#106" "$SEC_TRIAGE"
# `agent/queued` WITHOUT `agent-fix` retired as an anti-pattern (ADR-122 (2), S8 #1432): it is a
# legal, dispatchable state now — no board line anywhere, same as an ordinary paired queued issue.
absent "triage: agent/queued WITHOUT agent-fix draws no line (legal state, ADR-122 (2), #1432)" "circles#114" "$SEC_TRIAGE"
absent "triage: a properly-paired queued issue draws no line either"      "circles#110" "$SEC_TRIAGE"
absent "backlog: agent/queued-without-agent-fix is not suitable-unqueued (no agent-fix)" "circles#114" "$SEC_BACKLOG"
# Within SOLVE, a blocked issue already flagged agent/error shows ⛔ only (FU-069), never ⏸ too.
absent "solve: agent/error overrides agent/blocked (no double line)"      "⏸ circles#103" "$SEC_SOLVE"
# ── the FIX row (2026-08-19): seat-authored changes-requested PRs are the seat's own queue ───
# (an operator-lane PR has no machine owner — the between-sessions backstop for the PR#568 class)
# ── the REVIEW park arm (homelab#1649): the board reads the codeowner-park predicate off
# `reviews[]`, never `latestReviews[]` (the PR#235 aside trap — a bot that APPROVEs and then posts
# a COMMENTED review reads non-APPROVED in latestReviews while reviews[] still carries the
# APPROVED). #211 is that shape and MUST list; #201 is the plain park and must keep listing. The
# whole-file diff above already pins both — these two assertions name the arm so a future edit that
# swaps the field back reds with a sentence instead of a render diff.
SEC_REVIEW="$(section '§ REVIEW (codeowner queue)' "$BOARD_OUT")"
present "review: a plain bot-approved park lists (the human gate)" "circles#201" "$SEC_REVIEW"
present "review: an approve-then-comment park still lists (reviews[], not latestReviews[])" \
  "circles#211 aside park (approve then comment)" "$SEC_REVIEW"
absent  "review: an APPROVED PR is not a park (the gate is satisfied)" "circles#204" "$SEC_REVIEW"
absent  "review: a draft park is not on the human gate" "circles#205" "$SEC_REVIEW"
SEC_FIX="$(section '§ FIX (seat PRs awaiting your fix round)' "$BOARD_OUT")"
present "fix: a seat-authored changes-requested PR lists"           "circles#207" "$SEC_FIX"
absent  "fix: a bot-authored changes-requested PR is machine-owned" "circles#203" "$SEC_FIX"
present "fix: a seat-authored merge-conflict PR lists (homelab#595)" "circles#209" "$SEC_FIX"
absent  "fix: a bot-authored merge-conflict PR is machine-owned"    "circles#210" "$SEC_FIX"
absent  "fix: agent/error stays SOLVE's line (no double list)"      "circles#208" "$SEC_FIX"
absent  "fix: major/awaiting-human stays REVIEW's"                  "circles#202" "$SEC_FIX"
present "solve: the error-latched seat PR shows under SOLVE"        "⛔ circles#208" "$SEC_SOLVE"
# Backlog aggregate counts only agent-fix issues with no agent/* state label.
present "backlog: aggregate pins count + oldest math" \
  "circles: 3 suitable-unqueued (oldest 17d)" "$SEC_BACKLOG"
absent "backlog: a state-labelled issue is not suitable-unqueued"         "circles#110" "$SEC_BACKLOG"
# ── the DEMAND section (ADR-119) ──────────────────────────────────────────────────────────────
SEC_DEMAND="$(section '§ DEMAND (platform-request)' "$BOARD_OUT")"
present "demand: platform-request section renders" "§ DEMAND (platform-request)" "$BOARD_OUT"
present "demand: capability fingerprint shown" "public-edge.abuse-fairness" "$SEC_DEMAND"
present "demand: oldest age shown" "oldest 17d" "$SEC_DEMAND"
present "demand: stack count shown" "1 stacks" "$SEC_DEMAND"
present "demand: first issue listed" "circles#116 public edge fairness" "$SEC_DEMAND"
present "demand: second issue listed" "circles#117 circles edge fairness" "$SEC_DEMAND"

# ══ 2. --full expands the backlog beneath the unchanged aggregate ═════════════════════════════
board "$TMP/full.actions" "$TMP/full.err" "" platform --full
if [ "$BOARD_RC" = 0 ]; then ok "full: board.sh exits 0"; else bad "full: board.sh exited $BOARD_RC"; fi
if diff -u "$FIX/expected/board-full.txt" <(printf '%s\n' "$BOARD_OUT") > "$TMP/full.diff" 2>&1; then
  ok "full: rendered board matches expected/board-full.txt exactly"
else
  bad "full: rendered board moved" "$(head -40 "$TMP/full.diff")"
fi
stderr_clean "full"  "$TMP/full.err"
readonly_calls "full" "$TMP/full.actions"
present "full: aggregate line unchanged under --full" "circles: 3 suitable-unqueued (oldest 17d)" "$BOARD_OUT"
present "full: backlog detail is sorted by number (oldest first)" "  circles#108 suitable backlog older (17d)" "$BOARD_OUT"
present "full: backlog detail includes the newer row"             "  circles#109 suitable backlog newer (16d)" "$BOARD_OUT"
present "full: backlog detail includes the bot row"               "  circles#113 bot queued fix (17d)" "$BOARD_OUT"
# ── DEMAND section under --full (ADR-119) ─────────────────────────────────────────────────────
SEC_DEMAND_FULL="$(section '§ DEMAND (platform-request)' "$BOARD_OUT")"
present "full-demand: platform-request section renders" "§ DEMAND (platform-request)" "$BOARD_OUT"
present "full-demand: capability fingerprint shown" "public-edge.abuse-fairness" "$SEC_DEMAND_FULL"
present "full-demand: oldest age shown" "oldest 17d" "$SEC_DEMAND_FULL"
present "full-demand: stack count shown" "1 stacks" "$SEC_DEMAND_FULL"

# ══ 3. the PROBE-FAILED loudness — a failed read is a WARN + a skipped repo, never a clean ═══
# board.sh cannot regress to fail-open: a gh probe that dies must still surface as a loud,
# per-repo skip (an empty board can be a probe, not a clean queue) and inflate the ⚠ totals.
board "$TMP/probe.actions" "$TMP/probe.err" "STUB_GH=fail" platform
if [ "$BOARD_RC" = 0 ]; then ok "probe-fail: board.sh warns and continues (exit 0)"; else bad "probe-fail: board.sh exited $BOARD_RC"; fi
if diff -u "$FIX/expected/board-probe-fail.txt" <(printf '%s\n' "$BOARD_OUT") > "$TMP/probe.diff" 2>&1; then
  ok "probe-fail: all-zero totals + ⚠ summary on stdout"
else
  bad "probe-fail: stdout moved" "$(head -40 "$TMP/probe.diff")"
fi
absent "probe-fail: no board section renders for a skipped repo" "§ " "$BOARD_OUT"
present "probe-fail: issue-list probe failure is WARNed (with the loud-absence contract)" \
  "WARN board: teststuffstash/circles issue list PROBE-FAILED — repo skipped (an empty board can be a probe, not a clean queue)" \
  "$(cat "$TMP/probe.err")"
present "probe-fail: PR-list probe failure is WARNed" \
  "WARN board: teststuffstash/circles PR list PROBE-FAILED — repo skipped (an empty board can be a probe, not a clean queue)" \
  "$(cat "$TMP/probe.err")"
present "probe-fail: platform-request probe failure is WARNed" \
  "WARN board: teststuffstash/circles platform-request probe PROBE-FAILED — repo skipped (an empty board can be a probe, not a clean queue)" \
  "$(cat "$TMP/probe.err")"

printf '\n  %s passed, %s failed\n' "$PASS" "$FAIL"

# ══ 4. --machine mode — derived classes from Prometheus (homelab#892) ════════════════════════
# Seam: PROMETHEUS_URL=${PROMETHEUS_URL:-http://kube-prometheus-stack-prometheus.monitoring.svc:9090}
# (overridable to http://stub for testing with a curl stub). The curl stub returns synthetic
# agent_item_class series data in Prometheus JSON format.

# Create a curl stub for Prometheus
cat > "$TMP/bin/curl" <<'CURLSTUB'
#!/usr/bin/env bash
# Stub curl for Prometheus queries — matches the most specific query FIRST.
# Distinguishes goal_descendant_info (scope resolution), agent_item_class_since_timestamp_seconds
# (age computation), and agent_item_class (classification). Scoped variants carry an
# item=~"..." filter that narrows the returned rows to the goal's descendants.
if [ -n "${STUB_CLASS_ROWS:-}" ] && [[ "$*" == *"/api/v1/query"* ]]; then
  # The class x who sweep below: its rows for the class series, nothing for every other query.
  if [[ "$*" == *"agent_item_class"* ]] && [[ "$*" != *"_since_"* ]]; then cat "$STUB_CLASS_ROWS"
  elif [ -n "${STUB_SINCE_ROWS:-}" ] && [[ "$*" == *"_since_"* ]]; then cat "$STUB_SINCE_ROWS"
  else echo '{"status":"success","data":{"resultType":"vector","result":[]}}'; fi
elif [[ "$*" == *'goal_descendant_info{stack="platform",goal="776"}'* ]]; then
  echo '{"status":"success","data":{"resultType":"vector","result":[]}}'   # a goal with no member series
elif [[ "$*" == *'goal_descendant_info{stack="platform",goal="777"}'* ]]; then   # one number, a goal in two repositories
  echo '{"status":"success","data":{"resultType":"vector","result":[{"metric":{"project":"homelab","issue":"777","depth":"0"},"value":[1787054400,"1"]},{"metric":{"project":"agent-runtime","issue":"777","depth":"0"},"value":[1787054400,"1"]}]}}'
elif [[ "$*" == *'goal_descendant_info{stack="platform",goal="778"}'* ]]; then   # members in two repositories, one of them numbered as the goal is
  echo '{"status":"success","data":{"resultType":"vector","result":[{"metric":{"project":"agent-runtime","issue":"778","depth":"1"},"value":[1787054400,"1"]},{"metric":{"project":"agent-runtime","issue":"833","depth":"1"},"value":[1787054400,"1"]},{"metric":{"project":"homelab","issue":"778","depth":"0"},"value":[1787054400,"1"]},{"metric":{"project":"homelab","issue":"833","depth":"1"},"value":[1787054400,"1"]}]}}'
elif [ -n "${STUB_SCOPED_ROWS:-}" ] && [[ "$*" == *'agent_item_class{repo=~"'*'",item=~"issue-('*')"}'* ]]; then
  cat "$STUB_SCOPED_ROWS"
elif [[ "$*" == *'since_timestamp_seconds{repo=~"agent-runtime|homelab",item=~"issue-(778|833)"}'* ]]; then
  echo '{"status":"success","data":{"resultType":"vector","result":[]}}'
elif [[ "$*" == *"goal_descendant_info"* ]]; then
  # Goal descendant info: return a strict subset of the agent_item_class items
  # (items 833-839 are in scope for goal 775; 889, 840-842, issue-843, aggregate are out)
  cat <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"project":"homelab","issue":"775","depth":"0"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"833","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"834","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"835","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"836","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"837","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"838","depth":"1"},"value":[1787054400,"1"]},
  {"metric":{"project":"homelab","issue":"839","depth":"1"},"value":[1787054400,"1"]}
]}}
JSON
elif [[ "$*" == *"agent_item_class_since_timestamp_seconds"* ]]; then
  if [[ "$*" == *'repo=~"homelab",item=~"issue-(775|833|834|835|836|837|838|839)"'* ]]; then
    # Scoped timestamp series — only items in scope (833-839)
    cat <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-833","class":"strike-held"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-834","class":"queued-held-by-ghost"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-835","class":"phantom"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-836","class":"phantom"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-837","class":"parked-blocked"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-838","class":"parked-blocked"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-839","class":"parked-blocked"},"value":[1787054400,"1787027400"]}
]}}
JSON
  else
    # Full timestamp series: item -> start epoch in value[1]
    cat <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-833","class":"strike-held"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-834","class":"queued-held-by-ghost"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-835","class":"phantom"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-836","class":"phantom"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-837","class":"parked-blocked"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-838","class":"parked-blocked"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"issue-839","class":"parked-blocked"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"homelab","item":"889","class":"riding"},"value":[1787054400,"1787054040"]},
  {"metric":{"repo":"homelab","item":"840","class":"container"},"value":[1787054400,"1787054400"]},
  {"metric":{"repo":"homelab","item":"aggregate","class":"backlog-aggregate"},"value":[1787054400,"1785931200"]}
]}}
JSON
  fi
elif [[ "$*" == *"/api/v1/query"* ]]; then
  if [[ "$*" == *'repo=~"homelab",item=~"issue-(775|833|834|835|836|837|838|839)"'* ]]; then
    # Scoped class series — only items in scope (833-839)
    cat <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-833","class":"strike-held","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-834","class":"queued-held-by-ghost","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-835","class":"phantom","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-836","class":"phantom","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-837","class":"parked-blocked","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-838","class":"parked-blocked","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-839","class":"parked-blocked","who":"none"},"value":[1787054400,"1"]}
]}}
JSON
  else
    # Full class series (includes one item absent from timestamp series to test unknown case)
    cat <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-833","class":"strike-held","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-834","class":"queued-held-by-ghost","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-835","class":"phantom","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-836","class":"phantom","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-837","class":"parked-blocked","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-838","class":"parked-blocked","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-839","class":"parked-blocked","who":"none"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"842","class":"phantom","who":"none"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"issue-843","class":"phantom","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"889","class":"riding","who":"machine"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"840","class":"container","who":"none"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"841","class":"parked-blocked","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"homelab","item":"aggregate","class":"backlog-aggregate","who":"operator"},"value":[1787054400,"1"]}
]}}
JSON
  fi
fi
exit 0
CURLSTUB
chmod +x "$TMP/bin/curl"

board "$TMP/machine.actions" "$TMP/machine.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW" --machine platform
if [ "$BOARD_RC" = 0 ]; then ok "machine: board.sh --machine exits 0"; else bad "machine: board.sh --machine exited $BOARD_RC"; fi
present "machine: header has board v1 prefix" "board v1" "$BOARD_OUT"
present "machine: header has scope=stack:platform" "scope=stack:platform" "$BOARD_OUT"
present "machine: header has sources=labels:live pods:live derived:tick@" "sources=labels:live pods:live derived:tick@" "$BOARD_OUT"
present "machine: strike-held row (who=operator)" "who=operator class=strike-held id=homelab#issue-833" "$BOARD_OUT"
present "machine: queued-held-by-ghost row (who=operator)" "who=operator class=queued-held-by-ghost id=homelab#issue-834" "$BOARD_OUT"
present "machine: computed elapsed times (7h30m for items 833 and 834)" "since=7h30m" "$BOARD_OUT"
present "machine: backlog-aggregate row (who=operator)" "who=operator class=backlog-aggregate id=homelab/aggregate" "$BOARD_OUT"
present "machine: riding row (who=machine) with computed age" "who=machine  class=riding id=homelab#889 age=6m" "$BOARD_OUT"
# ── the two kinds of phantom row (homelab#5315): who and note follow the series' `who` ──────
# Whole-line matches (-x), so a missing note or a stray trailing token reds.
line() { # line <desc> <exact-line> <haystack>
  if grep -Fxq -- "$2" <<< "$3"; then ok "$1"; else bad "$1 — no such line: $2" "$3"; fi
}
line "machine: phantom operator row (review with no pull request)" \
  'who=operator class=phantom id=homelab#issue-835 since=7h30m note="agent/review with no open pull request — check for a merged one, then close or re-queue"' "$BOARD_OUT"
line "machine: phantom machine row (in-progress with no ride)" \
  'who=machine  class=phantom id=homelab#issue-836 since=7h30m note="agent/in-progress with no live ride — the scan sends it again"' "$BOARD_OUT"
line "machine: phantom row of another who prints the generic form, no note" \
  'who=none     class=phantom id=homelab#842 since=unknown' "$BOARD_OUT"
line "machine: phantom row with an issue-<n> item prints the label as it is" \
  'who=machine  class=phantom id=homelab#issue-843 since=unknown note="agent/in-progress with no live ride — the scan sends it again"' "$BOARD_OUT"
# ── parked-blocked (homelab#5434): who and note follow the series' `who` ─────────────────────
line "machine: parked-blocked operator row (blocker not seen moving)" \
  'who=operator class=parked-blocked id=homelab#issue-837 since=7h30m note="agent/queued, waits on an open blocker the loop is not seen moving — look at the blocker"' "$BOARD_OUT"
line "machine: parked-blocked operator row with no timestamp" \
  'who=operator class=parked-blocked id=homelab#841 since=unknown note="agent/queued, waits on an open blocker the loop is not seen moving — look at the blocker"' "$BOARD_OUT"
line "machine: parked-blocked machine row (the loop is moving the blocker)" \
  'who=machine  class=parked-blocked id=homelab#issue-838 since=7h30m note="agent/queued, waits on an open blocker the loop is moving — nothing to do"' "$BOARD_OUT"
line "machine: parked-blocked row of another who prints the generic form, no note" \
  'who=none     class=parked-blocked id=homelab#issue-839 since=7h30m' "$BOARD_OUT"
# ── every class prints the series' `who` ──────────────────────────────────────────────────────
# The classes are the scan's own enum, so a class added there is swept without an edit here.
SCHEMA="$HERE/../islands/scan/specs/signals.schema.json"
jq '[.. | objects | .enum? // empty | select(index("phantom"))][0] as $c
  | {status: "success", data: {resultType: "vector", result:
      [$c[] as $k | ("operator", "machine", "none") as $w
       | {metric: {repo: "homelab", item: "\($k)-\($w)", class: $k, who: $w}, value: [1787054400, "1"]}]}}' \
  "$SCHEMA" > "$TMP/class-rows.json"
WANT="$(jq -r '.data.result[].metric | "who=\(.who) class=\(.class) id=homelab#\(.item)"' "$TMP/class-rows.json" | sort)"
swept="$(grep -c . <<< "$WANT")"
MAIN_OUT="$BOARD_OUT"
board "$TMP/sweep.actions" "$TMP/sweep.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_CLASS_ROWS=$TMP/class-rows.json" --machine platform
# The backlog row's id is <repo>/<item>; the capability demand rows are no item rows.
GOT="$(awk '/^who=/ && !/class=platform-request/ {sub("/", "#", $3); print $1, $2, $3}' <<< "$BOARD_OUT" | sort)"
if [ "$swept" -ge 50 ] && [ "$GOT" = "$WANT" ]; then ok "machine: every class prints the who the series carries ($swept rows)"
else bad "machine: a row's who is not the series' ($swept rows)" "$(diff <(echo "$WANT") <(echo "$GOT"))"; fi
if [ "$(awk '/^who=/ && !/class=platform-request/ {print $1, $2}' <<< "$BOARD_OUT")" = "$(awk '/^who=/ && !/class=platform-request/ {print $1, $2}' <<< "$BOARD_OUT" | LC_ALL=C sort)" ]
then ok "machine: rows are sorted by who, then class"; else bad "machine: rows are not sorted by who, then class" "$BOARD_OUT"; fi
note() { # note <class> <who> <text>
  present "machine: note of $1 / $2" "class=$1 id=homelab#$1-$2 since=unknown note=\"$3\"" "$BOARD_OUT"
}
note strike-held machine "the issue's machine block does not parse — held until the body is repaired"
note ci-red-held machine "red that is not this PR's own — held until it clears"
note queued-held-malformed-block operator "the issue's machine block does not parse — repair the body"
note parked-infeasible machine "pull request with a merge conflict — the scan queued a session"
note orphan-unarmed machine "open PR that does not move by itself — the scan queued a session"
present "machine: note of container" 'class=container id=homelab#container-machine note="goal container — its decomposition or a checkpoint is due"' "$BOARD_OUT"
# One issue number in two repositories: each row's age is its own repository's.
cat > "$TMP/two-repos.json" <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-11","class":"cap-held","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"oracle-fleet","item":"issue-11","class":"cap-held","who":"operator"},"value":[1787054400,"1"]}
]}}
JSON
cat > "$TMP/two-repos-ts.json" <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-11","class":"cap-held"},"value":[1787054400,"1787027400"]},
  {"metric":{"repo":"oracle-fleet","item":"issue-11","class":"cap-held"},"value":[1787054400,"1787054040"]}
]}}
JSON
board "$TMP/two.actions" "$TMP/two.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_CLASS_ROWS=$TMP/two-repos.json STUB_SINCE_ROWS=$TMP/two-repos-ts.json" --machine platform
present "machine: issue-11 of homelab has its own age" "id=homelab#issue-11 since=7h30m" "$BOARD_OUT"
present "machine: issue-11 of oracle-fleet has its own age" "id=oracle-fleet#issue-11 since=6m" "$BOARD_OUT"
echo '{"status":"error","errorType":"timeout","error":"query timed out"}' > "$TMP/ts-err.json"
board "$TMP/noage.actions" "$TMP/noage.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_CLASS_ROWS=$TMP/two-repos.json STUB_SINCE_ROWS=$TMP/ts-err.json" --machine platform
present "machine: a failed age query keeps the row" "id=homelab#issue-11 since=unknown" "$BOARD_OUT"
BOARD_OUT="$MAIN_OUT"
present "machine: container row (who=none)" "who=none     class=container id=homelab#840" "$BOARD_OUT"
present "machine: item absent from timestamp series renders unknown" "since=unknown" "$BOARD_OUT"
absent "machine: no § REVIEW section" "§ " "$BOARD_OUT"
absent "machine: UNSCOPED board carries no disposition token (no container to ask)" "disposition=" "$BOARD_OUT"
absent "machine: UNSCOPED board makes no store read" "issues/775/comments" "$(cat "$TMP/machine.actions")"
absent "machine: no totals line" "totals —" "$BOARD_OUT"
# ── platform-request rows in machine mode (ADR-119) ────────────────────────────────────────────
present "machine: platform-request row" "who=operator class=platform-request" "$BOARD_OUT"
present "machine: platform-request capability" "capability=public-edge.abuse-fairness" "$BOARD_OUT"
present "machine: platform-request stacks count" "stacks=1" "$BOARD_OUT"
present "machine: platform-request oldest age" "oldest=17d" "$BOARD_OUT"

# ══ --scope content assertions (homelab#914) ═══════════════════════════════════════════════
# The two --scope cases below test BOTH flag forms AND assert row content. The curl stub's
# goal_descendant_info response seeds items 833 and 834 as descendants of goal 775, leaving
# items 889, 840, 841, and aggregate out of scope. Assertions:
#   - in-scope items (833, 834) ARE present in $BOARD_OUT
#   - out-of-scope items (889, 840) ARE absent from $BOARD_OUT
# This catches the regression class where the unwrapping bug on board.sh:220 silently returned
# the full unscoped board while BOARD_RC=0 — the absence assertion would red.

# --scope=goal:775 (equals form) — also tests the --scope=value parsing codepath
board "$TMP/scope-eq.actions" "$TMP/scope-eq.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW" --machine --scope=goal:775 platform 2>/dev/null || true
if [ "$BOARD_RC" = 0 ]; then ok "machine: --scope=goal:775 (equals form) parsing works"; else bad "machine: --scope=goal:775 parsing failed"; fi
present "scope-eq: in-scope item 833 present" "id=homelab#issue-833" "$BOARD_OUT"
present "scope-eq: in-scope item 834 present" "id=homelab#issue-834" "$BOARD_OUT"
absent  "scope-eq: out-of-scope item 889 absent" "id=homelab#889" "$BOARD_OUT"
absent  "scope-eq: out-of-scope item 840 absent" "id=homelab#840" "$BOARD_OUT"
# ── dispositions in goal scope (ADR-122 (4), homelab#1419) ─────────────────────────────────
# The recorded store on goal 775 carries `#833 adopted` and `#834 deferred` (world/gh/
# api-repos-teststuffstash-homelab-issues-775-comments-per-page-100.json), so the two in-scope
# rows must render the CONTAINER's ruling verbatim. The board never derives one — the
# one-computer rule — so these tokens can only come from the store.
present "scope-eq: member 833 carries its adopted disposition" \
  "id=homelab#issue-833 pod=none since=7h30m next=\"verify goal branch, then close or re-queue\" disposition=adopted" "$BOARD_OUT"
present "scope-eq: member 834 carries its deferred disposition" "disposition=deferred" "$BOARD_OUT"
line "scope-eq: phantom operator member ends with its disposition" \
  'who=operator class=phantom id=homelab#issue-835 since=7h30m note="agent/review with no open pull request — check for a merged one, then close or re-queue" disposition=adopted' "$BOARD_OUT"
line "scope-eq: phantom machine member ends with its disposition" \
  'who=machine  class=phantom id=homelab#issue-836 since=7h30m note="agent/in-progress with no live ride — the scan sends it again" disposition=deferred' "$BOARD_OUT"
line "scope-eq: parked-blocked operator member ends with its disposition" \
  'who=operator class=parked-blocked id=homelab#issue-837 since=7h30m note="agent/queued, waits on an open blocker the loop is not seen moving — look at the blocker" disposition=adopted' "$BOARD_OUT"
line "scope-eq: parked-blocked machine member ends with its disposition" \
  'who=machine  class=parked-blocked id=homelab#issue-838 since=7h30m note="agent/queued, waits on an open blocker the loop is moving — nothing to do" disposition=deferred' "$BOARD_OUT"
line "scope-eq: parked-blocked member of another who ends with its disposition" \
  'who=none     class=parked-blocked id=homelab#issue-839 since=7h30m disposition=adopted' "$BOARD_OUT"
absent  "scope-eq: no member is reported undispositioned (all carry rows)" "disposition=undispositioned" "$BOARD_OUT"

# --scope goal:775 (space form) — the form that was actually broken in round 3
board "$TMP/scope-sp.actions" "$TMP/scope-sp.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW" --machine --scope goal:775 platform 2>/dev/null || true
if [ "$BOARD_RC" = 0 ]; then ok "machine: --scope goal:775 (space form) parsing works"; else bad "machine: --scope goal:775 parsing failed"; fi
present "scope-sp: in-scope item 833 present" "id=homelab#issue-833" "$BOARD_OUT"
present "scope-sp: in-scope item 834 present" "id=homelab#issue-834" "$BOARD_OUT"
absent  "scope-sp: out-of-scope item 889 absent" "id=homelab#889" "$BOARD_OUT"
absent  "scope-sp: out-of-scope item 840 absent" "id=homelab#840" "$BOARD_OUT"
present "scope-sp: member 833 carries its adopted disposition" "id=homelab#issue-833" "$BOARD_OUT"
present "scope-sp: dispositions ride the space form of --scope too" "disposition=adopted" "$BOARD_OUT"

# A goal with no member series prints no row; the whole board under a goal's name would mislead.
board "$TMP/scope-none.actions" "$TMP/scope-none.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW" --machine --scope goal:776 platform 2>/dev/null || true
present "scope-none: the header names the goal" "scope=goal:776" "$BOARD_OUT"
absent  "scope-none: no row of the unscoped board" "who=" "$BOARD_OUT"
# A goal whose members have no classed item says so, and does not call Prometheus unreachable.
echo '{"status":"success","data":{"resultType":"vector","result":[]}}' > "$TMP/no-rows.json"
board "$TMP/scope-idle.actions" "$TMP/scope-idle.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_SCOPED_ROWS=$TMP/no-rows.json" --machine --scope goal:775 platform 2>/dev/null || true
present "scope-idle: the goal is named as having no classified item" "# no classified issue among the members of goal:775" "$BOARD_OUT"
# A query that failed is never an idle goal: an error reply, and no reply at all.
echo '{"status":"error","errorType":"timeout","error":"query timed out"}' > "$TMP/err-rows.json"
: > "$TMP/void-rows.json"
for f in err void; do
  board "$TMP/scope-$f.actions" "$TMP/scope-$f.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_SCOPED_ROWS=$TMP/$f-rows.json" --machine --scope goal:775 platform 2>/dev/null || true
  present "scope-$f: the failed query is named" "# agent_item_class query FAILED" "$BOARD_OUT"
  present "scope-$f: the stamp claims no tick" "derived:tick@none" "$BOARD_OUT"
  absent  "scope-$f: the goal is not called idle" "no classified issue" "$BOARD_OUT"
done
board "$TMP/scope-two.actions" "$TMP/scope-two.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW" --machine --scope goal:777 platform 2>/dev/null || true
present "scope-two: one number in two repositories is refused" "is a goal in more than one repository" "$BOARD_OUT"
absent  "scope-two: no row is printed" "who=" "$BOARD_OUT"
# A row the crossed filter lets in and the goal does not hold.
cat > "$TMP/cross-rows.json" <<'JSON'
{"status":"success","data":{"resultType":"vector","result":[
  {"metric":{"repo":"homelab","item":"issue-833","class":"cap-held","who":"operator"},"value":[1787054400,"1"]},
  {"metric":{"repo":"agent-runtime","item":"issue-833","class":"cap-held","who":"operator"},"value":[1787054400,"1"]}
]}}
JSON
board "$TMP/scope-cross.actions" "$TMP/scope-cross.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_SCOPED_ROWS=$TMP/cross-rows.json" --machine --scope goal:775 platform 2>/dev/null || true
present "scope-cross: the member prints" "id=homelab#issue-833" "$BOARD_OUT"
absent  "scope-cross: the same number of another repository does not" "id=agent-runtime#issue-833" "$BOARD_OUT"
present "scope-cross: the output says it lists issues only" "# goal scope lists issues only" "$BOARD_OUT"
# Members in two repositories: the store is the goal's own, and the other repository's member has
# its qualified key there. The other repository's row comes first in the answer.
jq '.data.result |= reverse' "$TMP/cross-rows.json" > "$TMP/cross-rev.json"
board "$TMP/scope-x.actions" "$TMP/scope-x.err" "PROMETHEUS_URL=http://stub BOARD_NOW=$NOW STUB_SCOPED_ROWS=$TMP/cross-rev.json" --machine --scope goal:778 platform 2>/dev/null || true
line "scope-x: the goal's own member has its ruling" \
  'who=operator class=cap-held id=homelab#issue-833 since=unknown note="held by PR budget cap" disposition=deferred' "$BOARD_OUT"
line "scope-x: the other repository's member has its own" \
  'who=operator class=cap-held id=agent-runtime#issue-833 since=unknown note="held by PR budget cap" disposition=adopted' "$BOARD_OUT"
present "scope-x: the header names the goal" "board v1 scope=goal:778 " "$BOARD_OUT"

[ "$FAIL" -eq 0 ] || exit 1
