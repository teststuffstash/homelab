#!/usr/bin/env bash
# Entry point for the signals: `signals.sh <phase|dispatch|board> [args…]` — the island's member, or with the old
# code selected nothing (the scan runs its own function bodies; specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run signals "$@"
exit $?
