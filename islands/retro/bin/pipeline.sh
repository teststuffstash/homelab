#!/usr/bin/env bash
# The retro pipeline's entry point (RETRO-SWITCH-SELECT, RETRO-SWITCH-REPORT; specs/switch-over.md): takes the
# place of `python3 agents/retro_pipeline.py <action> [args…]` in a caller. It starts the island's member or
# the old script, chosen by bin/member.sh's flag, and reports the run.
#   islands/retro/bin/pipeline.sh <collect|prepare|publish|reconcile|accept> [args…]
# shellcheck source=member.sh
source "$(dirname "${BASH_SOURCE[0]}")/member.sh"
retro_island_run "$@"
