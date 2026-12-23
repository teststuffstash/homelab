#!/usr/bin/env bash
# fu124-nudge suite — the scan issues no update (fixture.yaml holds the contract).
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
script=agents/coordinator-scan.sh
fns='renovate_(author|probe|green|red|untouched|merged_into|handback)'
# check <file> → prints one line per violation; the non-comment lines only.
check() {
  grep -nE '^[[:space:]]*[^[:space:]#]' "$1" | grep -vE '^[0-9]+:[[:space:]]*#' | {
    grep -E 'update-branch' | sed 's/^/(a) update-branch: /'
    :
  }
  grep -nE '^[[:space:]]*[^[:space:]#]' "$1" | grep -vE '^[0-9]+:[[:space:]]*#' | grep -E "\\b${fns}\\b" | sed 's/^/(b) renovate-currency call: /'
  grep -nE '^[[:space:]]*[^[:space:]#]' "$1" | grep -vE '^[0-9]+:[[:space:]]*#' | grep -F 'FU-124:' | sed 's/^/(c) FU-124: line: /'
  grep -nE '(>>>|<<<)REPLAY:fu124-nudge(>>>|<<<)' "$1" | sed 's/^/(d) sentinel: /'
}
rc=0
v="$(check "$script")"
if [ -z "$v" ]; then echo "✓ $script: no update-branch, no renovate-currency call, no FU-124: line, no fu124-nudge sentinel"
else echo "✗ $script still carries the nudge:"; printf '%s\n' "$v"; rc=1; fi
# SELF-CHECK: the check must catch each shape put back (outside any old sentinel).
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
probe() {   # probe <label> <line>
  { cat "$script"; printf '%s\n' "$2"; } > "$tmp/s.sh"
  if [ -n "$(check "$tmp/s.sh")" ]; then echo "✓ self-check: $1 put back is caught"
  else echo "✗ self-check: $1 put back is NOT caught — the family cannot fail"; rc=1; fi
}
probe '(a) update-branch' 'gh api -X PUT "repos/${slug}/pulls/${u}/update-branch" >/dev/null'
probe '(b) renovate_probe' 'u_cj="$(renovate_probe "$slug" "$u" "$u_oid")"'
probe '(c) FU-124:' 'echo "  [$repo] FU-124: nudged updater"'
probe '(d) sentinel' '# >>>REPLAY:fu124-nudge>>>'
exit "$rc"
