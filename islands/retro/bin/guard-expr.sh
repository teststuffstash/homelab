#!/usr/bin/env bash
# The PromQL guard behind the fallback flag (RETRO-SWITCH-SELECT; specs/switch-over.md): takes the place of
# `python3 agents/retro_guard_expr.py` in a caller. No argument; the answer's body on stdin.
#   islands/retro/bin/guard-expr.sh
# shellcheck source=member.sh
source "$(dirname "${BASH_SOURCE[0]}")/member.sh"
retro_island_exec retro_island.guard_expr python3 agents/retro_guard_expr.py "$@"
