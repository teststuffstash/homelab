#!/usr/bin/env bash
# Entry point for the stack's scan: `scan.sh --spawn` — the island's run of a stack that member.sh lists (python -m scan_island.scan.stack), or
# the old agents/coordinator-scan.sh by SCAN_ISLAND_FALLBACK, for any other stack and for a janitor call (specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run scan "$@"
exit $?
