#!/usr/bin/env bash
# Entry point for the review reflex: `review-reflex.sh` (no argument) — the island's run, or by
# SCAN_ISLAND_FALLBACK the old agents/review-reflex.sh (specs/switch-over.md).
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run review-reflex "$@"
exit $?
