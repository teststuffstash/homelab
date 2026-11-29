#!/usr/bin/env bash
# Entry point for the major handoff: `major-handoff.sh <owner/repo> <pr>` — the island's member, or by
# SCAN_ISLAND_FALLBACK the old agents/major-handoff.sh (specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run major-handoff "$@"
exit $?
