#!/usr/bin/env bash
# prep-rows.sh <out-dir> <issue>... — the rows lens's inputs for a seat-run sitting (SKILL.md §Sittings, step 2):
# <out-dir>/<n>/process/ (the snippets release gateway/scripts/lib/snippets.sh pins) and <out-dir>/<n>/masked/<n>.md.
#   devbox run -- bash .claude/skills/island-drive/prep-rows.sh "$SCRATCH/rows" 5022 5023
# The mask is islands/intake/scripts/sitting.sh `_mask` plus the repairs it lacks (homelab#5051): a section ends only at
# a heading OUTSIDE a fence, and a table that is indented or in a `>` quote is masked too. Exit 1 = an issue whose tables were not all keyed.
set -uo pipefail
OUT="${1:?out dir}"; shift; [ $# -gt 0 ] || { echo "usage: prep-rows.sh <out-dir> <issue>..." >&2; exit 2; }
cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
mkdir -p "$OUT/.bodies"
if [ ! -d "$OUT/.snip" ]; then
  # shellcheck source=/dev/null
  . gateway/scripts/lib/snippets.sh; _snippets_fetch || exit 2
  mkdir -p "$OUT/.snip"; python3 -m zipfile -e "${SNIPPETS_WHEEL_LOCAL#file://}" "$OUT/.snip" || exit 2
fi
rc=0
for n in "$@"; do
  d="$OUT/$n"; mkdir -p "$d/masked"; cp -r "$OUT/.snip/allure_behavior_snippets/process" "$d/"
  gh api "repos/teststuffstash/homelab/issues/$n" -q .body > "$OUT/.bodies/$n.md" || { echo "$n: body not read" >&2; rc=1; continue; }
  python3 - "$OUT/.snip" "$OUT/.bodies/$n.md" > "$d/masked/$n.md" <<'PY' || { echo "$n: NOT usable — see above" >&2; rc=1; }
import re, sys
sys.path.insert(0, sys.argv[1])
from allure_behavior_snippets.evidence import mask_page
lines = open(sys.argv[2], encoding="utf-8").read().split("\n")
start = end = fence = None
for i, line in enumerate(lines):
    m = re.match(r"\s*(`{3,}|~{3,})(.*)$", line)
    if m:
        if fence is None:
            fence = m[1]
        elif m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
            fence = None
        continue
    if fence is None and re.match(r"##\s+\S", line):
        if start is None and re.match(r"##\s+Spec changes\b", line):
            start = i
        elif start is not None:
            end = i
            break
if start is None:
    sys.exit("no `## Spec changes` section")
sec = [re.sub(r"^\s+(?=\|)", "", re.sub(r"^\s*> ?", "", x)) for x in lines[start:end] if not re.match(r"\s*`{4,}", x)]
masked, keys = mask_page("\n".join(sec))
print(masked)
print(f"{sys.argv[2]}: {len(keys)} description cells keyed", file=sys.stderr)
sys.exit(0 if keys else "0 keys: nothing was masked")
PY
done
exit $rc
