#!/usr/bin/env bash
# log.sh — append one record to an island drive's own log (SKILL.md §The log).
#   bash .claude/skills/island-drive/log.sh <island> <kind> [key=value]...
#   bash .claude/skills/island-drive/pipeline.sh <island> --json | bash .claude/skills/island-drive/log.sh <island> snapshot -
# One JSON object per line in logs/<island>-<UTC date of the drive's first record>.jsonl — the
# file named in logs/<island>.current, so a drive that crosses midnight keeps one file. Values are
# strings; `-` as the last argument reads a JSON object from stdin into the record's `data`.
set -euo pipefail
ISLAND="${1:?island}"; KIND="${2:?kind}"; shift 2
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/logs"; mkdir -p "$DIR"
CUR="$DIR/$ISLAND.current"
[ -s "$CUR" ] || printf '%s\n' "$ISLAND-$(date -u +%Y-%m-%d).jsonl" > "$CUR"
python3 - "$DIR/$(cat "$CUR")" "$KIND" "$@" <<'PY'
import datetime, json, sys
path, kind, args = sys.argv[1], sys.argv[2], sys.argv[3:]
rec = {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind}
if args and args[-1] == "-":
    rec["data"] = json.load(sys.stdin); args = args[:-1]
for a in args:
    k, _, v = a.partition("="); rec[k] = v
with open(path, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
PY
