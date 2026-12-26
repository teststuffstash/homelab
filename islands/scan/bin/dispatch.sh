#!/usr/bin/env bash
# Entry point for the dispatch: `dispatch.sh <create> [args…]` — the island's member, or with the old code
# selected nothing (the launcher runs its own gate and create; specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run dispatch "$@"
exit $?
