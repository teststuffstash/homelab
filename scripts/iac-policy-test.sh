#!/usr/bin/env bash
# iac-policy-test — fixture expectations for policy/iac + policy/iac-audit (run by `devbox run sentinel-smoke`).
#
# Each fixture is ONE k8s document named <case>.<expect>.fixture, expect ∈ pass|fail|warn: the
# verdict the sentinel's two kyverno passes must give it — `kyverno apply policy/iac` (a fail there
# is a violation) and `kyverno apply policy/iac-audit` (a fail there is a WARNING: the CLI cannot
# tell Audit from Deny for a ValidatingPolicy, so warn-only rules are warn-only by directory —
# homelab#3704). The `.fixture` extension is deliberate: the sentinel collects every *.yaml/*.yml
# in the homelab tree, so a deliberately-failing fixture with a yaml extension would red homelab's
# own `iac-sentinel` status.
#   fail = ≥1 enforce fail · warn = 0 enforce fails, ≥1 audit fail · pass = neither
#   An all-zero summary (no policy loaded — the CLI skips a dir it cannot parse) is a TOOL ERROR.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
POLICY_DIR="${POLICY_DIR:-policy/iac}"
AUDIT_POLICY_DIR="${AUDIT_POLICY_DIR:-policy/iac-audit}"
FIX="scripts/fixtures/iac-policy"
bad=0; n=0
# summary <policy-dir> <fixture> — prints "<fail> <error>" or nothing on a tool error
summary() {
  local out sum
  out="$(kyverno apply "$1" --resource "$2" 2>&1)"
  sum="$(grep -oE 'pass: [0-9]+, fail: [0-9]+, warn: [0-9]+, error: [0-9]+, skip: [0-9]+' <<<"$out" | head -1)"
  if [ -z "$sum" ] || [ "$sum" = "pass: 0, fail: 0, warn: 0, error: 0, skip: 0" ]; then
    echo "iac-policy-test: TOOL ERROR on $2 against $1 (${sum:-no summary line}):" >&2
    head -5 <<<"$out" | sed 's/^/    /' >&2; return 1
  fi
  sed -E 's/.*fail: ([0-9]+), warn: [0-9]+, error: ([0-9]+).*/\1 \2/' <<<"$sum"
}
for f in "$FIX"/*.fixture; do
  [ -e "$f" ] || { echo "iac-policy-test: no fixtures in $FIX — a test with no input is not a pass"; exit 1; }
  n=$((n + 1))
  base="$(basename "$f" .fixture)"; want="${base##*.}"
  e="$(summary "$POLICY_DIR" "$f")" || { bad=$((bad + 1)); continue; }
  a="$(summary "$AUDIT_POLICY_DIR" "$f")" || { bad=$((bad + 1)); continue; }
  read -r efail eerr <<<"$e"; read -r afail aerr <<<"$a"
  if [ "$eerr" -gt 0 ] || [ "$aerr" -gt 0 ]; then got=error
  elif [ "$efail" -gt 0 ]; then got=fail
  elif [ "$afail" -gt 0 ]; then got=warn
  else got=pass; fi
  if [ "$got" = "$want" ]; then echo "ok   $base (enforce fail/error: $e · audit fail/error: $a)"
  else echo "FAIL $base: want $want, got $got (enforce fail/error: $e · audit fail/error: $a)"; bad=$((bad + 1)); fi
done
[ "$bad" -eq 0 ] || { echo "iac-policy-test: $bad of $n fixture(s) off expectation"; exit 1; }
echo "iac-policy-test: OK — $n fixture(s)"
