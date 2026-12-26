#!/usr/bin/env bash
# tool-phonehome-killswitch/allure-deno — the pod env card's ALLURE_NO_ANALYTICS + DENO_NO_UPDATE_CHECK.
#
# WHAT IT PINS. Facts read OUT of agents/agent-session.sh at run time (never transcribed, #166):
#   1. the env card ships each var with value "1";
#   2. each sits after the DEVBOX_DISABLE_TELEMETRY anchor with only the env list's own shapes
#      (list item / value / comment) between — no HARNESS gate, no list-terminating key;
#   3. the comment above them names both denied destinations, so the pin carries its alert.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../../.." && pwd)"
LAUNCHER="${LAUNCHER:-$ROOT/agents/agent-session.sh}"
[ -f "$LAUNCHER" ] || { echo "allure-deno: launcher not found: $LAUNCHER" >&2; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  \033[31m✗\033[0m %s\n       %s\n' "$1" "${2:-}"; }
printf '\033[1mtool-phonehome-killswitch/allure-deno\033[0m — the pod env card ships the allure + deno kill-switches\n'

anchor_ln="$(grep -nF -- '- name: DEVBOX_DISABLE_TELEMETRY' "$LAUNCHER" | awk -F: 'NR==1{print $1}')"
[ -n "$anchor_ln" ] || { bad "devbox anchor present" "no '- name: DEVBOX_DISABLE_TELEMETRY' in the launcher"; exit 1; }

first_ln=""
for var in ALLURE_NO_ANALYTICS DENO_NO_UPDATE_CHECK; do
  ln="$(grep -nF -- "- name: $var" "$LAUNCHER" | awk -F: 'NR==1{print $1}')"
  if [ -z "$ln" ]; then bad "env card ships $var" "grep found no '- name: $var'"; continue; fi
  ok "env card ships $var"
  [ -z "$first_ln" ] || [ "$ln" -lt "$first_ln" ] && first_ln="$ln"
  val="$(sed -n "$((ln+1))p" "$LAUNCHER" | sed -E 's/^[ ]*value: *"?([^"]*)"?$/\1/')"
  [ "$val" = "1" ] && ok "$var value is \"1\"" || bad "$var value is \"1\"" "line $((ln+1)) reads: value=$val"
  if [ "$anchor_ln" -ge "$ln" ]; then
    bad "$var sits after the devbox block" "devbox anchor (L$anchor_ln) is NOT before the var (L$ln)"
  elif awk -v a="$anchor_ln" -v v="$ln" '
      NR >= a && NR <= v { line = $0; sub(/^[ \t]+/, "", line)
        if (line == "" || line ~ /^#/ || line ~ /^- name:/ || line ~ /^value:/) next; bad = 1 }
      END { exit bad }' "$LAUNCHER"; then
    ok "$var sits in the always-rendered env list next to the devbox block"
  else
    bad "$var sits in the always-rendered env list next to the devbox block" "a non-env-list line lies between L$anchor_ln and L$ln"
  fi
done

if [ -n "$first_ln" ]; then
  comment="$(sed -n "$((first_ln-6)),$((first_ln-1))p" "$LAUNCHER")"
  for dest in www.google-analytics.com dl.deno.land; do
    grep -qF -- "$dest" <<< "$comment" && ok "comment above the vars names $dest" \
      || bad "comment above the vars names $dest" "no '$dest' in L$((first_ln-6))–L$((first_ln-1))"
  done
fi

printf '  %s passed, %s failed\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
  printf '\nThe pod env card drifted from the allure/deno kill-switch contract. If that was deliberate,\n'
  printf 'update the fixture in the same PR (ADR-103).\n'
  exit 1
fi
printf '\n\033[32mThe allure + deno phone-home kill-switches hold.\033[0m\n'
