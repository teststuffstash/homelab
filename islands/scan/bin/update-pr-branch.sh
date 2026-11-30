#!/usr/bin/env bash
# Entry point for the updater: `update-pr-branch.sh <owner/repo>` — the island's member, or by
# SCAN_ISLAND_FALLBACK the old agents/update-pr-branch.sh (specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run updater "$@"
exit $?
