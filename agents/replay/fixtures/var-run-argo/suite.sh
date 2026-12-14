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
# The PENDING list was the one-off bridge while the pin-only-guarded files waited for their operator-lane PR
# (#4547). Once they landed it must stay empty: a new manifest that needs the bridge is a new design question,
# not a quiet entry.
if python3 -c 'import importlib.util,sys; s=importlib.util.spec_from_file_location("l","scripts/var-run-argo-lint.py"); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); sys.exit(1 if m.PENDING else 0)'; then
  echo "✓ PENDING is empty — every manifest is covered, no bridge entries"
else
  echo "✗ PENDING is not empty — the bridge closed with #4547"; rc=1
fi
exit "$rc"
