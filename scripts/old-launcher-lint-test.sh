#!/usr/bin/env bash
# old-launcher-lint-test — drives the REAL scripts/old-launcher-lint.sh over file lists and texts
# (ADR-178). `devbox run old-launcher-lint-test`. Verdicts come from the lint's header.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
LINT="$HERE/old-launcher-lint.sh"
check() {  # check <label> <want-exit> <want-phrase> <files> <text> [head-ref]
  local out rc
  printf '%b' "$4" > "$T/files"; printf '%b' "$5" > "$T/text"
  out="$(bash "$LINT" --files "$T/files" --text "$T/text" --head-ref "${6-}" 2>&1)"; rc=$?
  if [ "$rc" = "$2" ] && grep -qF -- "$3" <<< "$out"; then pass=$((pass+1)); else
    fail=$((fail+1)); printf 'FAIL %s: want rc=%s "%s", got rc=%s\n%s\n' "$1" "$2" "$3" "$rc" "$out"; fi
}
OLD='agents/agent-session.sh\n'; PAGE='islands/launch/specs/outcome.md\n'; WHY='Old-launcher: outage #5043\n'
check "no member changed"            0 "no old launcher file changed" "agents/coordinator-scan.sh\ndocs/a.md\n" ""
check "a member's path as a prefix"  0 "no old launcher file changed" "agents/agent-session.sh.md\n" ""
check "a file read in place"         0 "no old launcher file changed" "agents/ground-rules.md\n.agents/fix.yaml\n" ""
check "a member's test"              0 "no old launcher file changed" "agents/model-id-test.sh\n" ""
for m in agent-session.sh gateway-admit.sh pr-open.sh recipe-lint.sh estimate_budget.py model_id.py; do
  check "member $m is known"         1 "why it cannot wait" "agents/$m\n" ""
done
check "neither line nor page"        1 "no page under" "$OLD" "Fixes #1\n"
check "a reason, no page"            1 "no page under" "$OLD" "$WHY"
check "a page, no reason"            1 "why it cannot wait" "$OLD$PAGE" "Fixes #1\n"
check "a reason and a page"          0 "reason given" "$OLD$PAGE" "Fixes #1\n\n$WHY"
for r in "proxy-retirement #4822" "switch-over teststuffstash/homelab#5021" "operator-ruling #2977 (2026-12-23)"; do
  check "reason: $r"                 0 "reason given" "$OLD$PAGE" "Old-launcher: $r\n"
done
check "CRLF body"                    0 "reason given" "$OLD$PAGE" "Old-launcher: outage #5043\r\nmore\r\n"
check "a reason with no issue"       1 "why it cannot wait" "$OLD$PAGE" "Old-launcher: outage\n"
check "a reason off the list"        1 "why it cannot wait" "$OLD$PAGE" "Old-launcher: cleanup #12\n"
check "the reason inside a sentence" 1 "why it cannot wait" "$OLD$PAGE" "See Old-launcher: outage #5043\n"
check "the template left unfilled"   1 "why it cannot wait" "$OLD$PAGE" "Old-launcher: outage #<n>\n"
check "no page, with its why"        0 "reason given" "$OLD" "${WHY}Launch-spec: none — the old proxy path, which no page holds\n"
check "no page, no why"              1 "no page under" "$OLD" "${WHY}Launch-spec: none\n"
check "a recorded world is no page"  1 "no page under" "${OLD}islands/launch/specs/worlds/README.md\n" "$WHY"
check "no behaviour, with its why"   0 "no behaviour changed" "$OLD" "Old-launcher: no-behaviour — a comment\n"
check "no behaviour, no why"         1 "why it cannot wait" "$OLD$PAGE" "Old-launcher: no-behaviour\n"
check "no behaviour, template"       1 "why it cannot wait" "$OLD$PAGE" "Old-launcher: no-behaviour — <why>\n"
check "no page, template"            1 "no page under" "$OLD" "${WHY}Launch-spec: none — <why>\n"
check "the specs index is no page"   1 "no page under" "${OLD}islands/launch/specs/README.md\n" "$WHY"
check "an assembly"                  0 "assembly head" "$OLD" "Assembly-for: #5021\n" "goal/5021-switch"
check "a goal head, no trailer"      1 "why it cannot wait" "$OLD$PAGE" "Fixes #1\n" "goal/5021-switch"
check "a branch that names a goal"   1 "why it cannot wait" "$OLD$PAGE" "" "fix/goal/5021"
# cannot judge = exit 2: a missing input, and a table that lists nothing
out="$(bash "$LINT" --files "$T/none" --text "$T/text" 2>&1)"; rc=$?
if [ "$rc" = 2 ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL missing --files: rc=$rc $out"; fi
mkdir -p "$T/r/scripts" "$T/r/islands/launch"; cp "$LINT" "$T/r/scripts/"; echo '## What this replaces' > "$T/r/islands/launch/README.md"
# a change that takes its member's row out is judged by the base's table
{ cat "$T/r/islands/launch/README.md"; echo '| [`agents/pr-open.sh`](x) | y | — |'; } > "$T/r/one.md"
{ cat "$T/r/one.md"; echo '| [`agents/agent-session.sh`](x) | y | — |'; } > "$T/base.md"
cp "$T/r/one.md" "$T/r/islands/launch/README.md"
printf '%b' "$OLD" > "$T/files"; : > "$T/text"
row() {  # row <label> <want-exit> [args]
  local l="$1" w="$2" rc; shift 2
  bash "$T/r/scripts/old-launcher-lint.sh" --files "$T/files" --text "$T/text" "$@" >/dev/null 2>&1; rc=$?
  if [ "$rc" = "$w" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL $l: want rc=$w, got rc=$rc"; fi
}
row "row gone, no base given" 0
row "row gone, the base has it" 1 --base-table "$T/base.md"
row "an unreadable base table" 2 --base-table "$T/none"
echo '## What this replaces' > "$T/r/islands/launch/README.md"
LINT="$T/r/scripts/old-launcher-lint.sh"; check "an empty table" 2 "no member read" "$OLD" "$WHY"
echo "old-launcher-lint-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
