#!/usr/bin/env bash
# tool-phonehome-killswitch/claude-plugins — the pod env card ships FORCE_AUTOUPDATE_PLUGINS="0", ungated.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAUNCHER="${LAUNCHER:-$(cd "$HERE/../../../../.." && pwd)/agents/agent-session.sh}"
[ -f "$LAUNCHER" ] || { echo "claude-plugins: launcher not found: $LAUNCHER" >&2; exit 2; }
# from the devbox anchor to the var, only the env list's own lines: no harness gate, no other list
if awk '
    /- name: DEVBOX_DISABLE_TELEMETRY$/ { on = 1 }
    on && prev ~ /- name: FORCE_AUTOUPDATE_PLUGINS$/ { ok = ($0 ~ /^ *value: "0"$/); exit }
    on && $0 !~ /^ *(#|- name:|value:|$)/ { exit }
    { prev = $0 }
    END { exit !ok }' "$LAUNCHER"; then
  echo "  ok   the env card ships FORCE_AUTOUPDATE_PLUGINS=\"0\" beside the devbox block"
else
  echo "  FAIL no FORCE_AUTOUPDATE_PLUGINS=\"0\" in the always-rendered env list — claude's plugin update calls api.anthropic.com"
  exit 1
fi
