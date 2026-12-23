#!/usr/bin/env bash
# The shadow run: `shadow.sh <owner/repo> <dir>` — the island's pass and the old member's report mode on one live board,
# behind a write guard; prints `match` or a line per item they decide differently (specs/switch-over.md, SCAN-SWITCH-SHADOW).
# Not an entry point: it replaces nothing and pushes no report.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHONPATH="$here/../src${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m scan_island.shadow "$@"
