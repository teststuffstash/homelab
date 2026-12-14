#!/usr/bin/env bash
# var-run-argo suite — the detector's own table, a real manifest with the volume stripped (must be
# red), then the repo scan (fixture.yaml).
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
rc=0
if out="$(python3 scripts/var-run-argo-lint.py --self-test 2>&1)"; then printf '%s\n' "$out"; else printf '%s\n✗ self-test failed\n' "$out"; rc=1; fi
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
src=agents/coordinator/automerge-stamp-argo.yaml
grep -v 'name: var-run-argo' "$src" > "$tmp/stripped.yaml"
if python3 scripts/var-run-argo-lint.py "$tmp/stripped.yaml" > "$tmp/neg.log" 2>&1; then
  echo "✗ $src with the var-run-argo line stripped passed — the detector is blind"; rc=1
else
  echo "✓ $src with the var-run-argo line stripped is red ($(grep -c 'no Memory' "$tmp/neg.log") miss)"
fi
if out="$(python3 scripts/var-run-argo-lint.py 2>&1)"; then echo "✓ ${out##*$'\n'}"; else printf '✗ %s\n' "$out"; rc=1; fi
exit "$rc"
