#!/usr/bin/env bash
# The report floor behind the fallback flag (RETRO-SWITCH-SELECT; specs/switch-over.md): takes the place of
# `bash agents/retro-report-floor.sh` in a caller. <in> and <out> are read from the caller's working directory.
#   islands/retro/bin/report-floor.sh <in> <out> <log|report>
# shellcheck source=member.sh
source "$(dirname "${BASH_SOURCE[0]}")/member.sh"
retro_island_exec retro_island.report_floor bash agents/retro-report-floor.sh "$@"
