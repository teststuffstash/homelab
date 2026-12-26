#!/usr/bin/env bash
# log.sh — append one record to an island drive's own log (SKILL.md §The log).
#   bash .claude/skills/island-drive/log.sh <island> <kind> [key=value]...
#   bash .claude/skills/island-drive/pipeline.sh <island> --json | bash .claude/skills/island-drive/log.sh <island> snapshot -
# One JSON object per line in logs/<island>-<UTC date of the drive's first record>.jsonl — the
# file named in logs/<island>.current, so a drive that crosses midnight keeps one file (a pointer
# older than 36 h is a dead drive's and is replaced). Values are
# strings; `-` as the last argument reads a JSON object from stdin into the record's `data`.
set -euo pipefail
ISLAND="${1:?island}"; KIND="${2:?kind}"; shift 2
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/logs"; mkdir -p "$DIR"
CUR="$DIR/$ISLAND.current"
# a pointer left by a drive that died before its wind-down is not this drive's: older than 36 h = start a new file
[ -z "$(find "$CUR" -mmin +2160 2>/dev/null)" ] || rm -f "$CUR"
[ -s "$CUR" ] || printf '%s\n' "$ISLAND-$(date -u +%Y-%m-%d).jsonl" > "$CUR"
# the heredoc below IS python's stdin, so a `-` payload is read here first and handed over by env
DATA=""; [ "${*: -1}" != "-" ] || DATA="$(cat)"
DRIVE_LOG_DATA="$DATA" python3 - "$DIR/$(cat "$CUR")" "$KIND" "$@" <<'PY'
import datetime, json, os, sys
path, kind, args = sys.argv[1], sys.argv[2], sys.argv[3:]
rec = {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind}
if args and args[-1] == "-":
    rec["data"] = json.loads(os.environ["DRIVE_LOG_DATA"]); args = args[:-1]
for a in args:
    k, _, v = a.partition("="); rec[k] = v
with open(path, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
PY
