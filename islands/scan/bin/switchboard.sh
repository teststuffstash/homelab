#!/usr/bin/env bash
# Entry point for the switchboard: `switchboard.sh --switchboard`, in the environment of the Sensor's switchboard
# workflow — the island's switchboard (python -m scan_island.scan.wake.switchboard), or by SCAN_ISLAND_FALLBACK
# the old agents/coordinator-scan.sh (specs/switch-over.md). No caller yet.
. "$(dirname "${BASH_SOURCE[0]}")/member.sh"
scan_island_run switchboard "$@"
exit $?
