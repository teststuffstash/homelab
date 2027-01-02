#!/usr/bin/env bash
# Which scan each caller starts (islands/scan/specs/switch-over.md, SCAN-SWITCH-SELECT). The callers are one
# line of pod shell inside an Argo manifest and the AgentStack Composition: this test lifts the line and RUNS
# it in a small tree with the real islands/scan/bin and a stand-in for each scan. Run bare or as the
# `scan-caller` replay suite.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
FAIL=0
BELL=agents/coordinator/coordinate-argo.yaml
COMP=argocd/resources/agentstack/composition.yaml

mkdir -p "$T/homelab/agents" "$T/homelab/islands/scan" "$T/bin"
cp -r islands/scan/bin "$T/homelab/islands/scan/bin"
printf '%s\n' 'echo "OLD $*"' > "$T/homelab/agents/coordinator-scan.sh"
printf '%s\n' '#!/bin/sh' 'echo "NEW $*"' > "$T/bin/python3"; chmod +x "$T/bin/python3"

LINE='exec bash /work/homelab/[a-z/-]*(coordinator-scan|scan)\.sh --spawn'
# the Composition's scan lines in order: cron, janitor (one line for every stack; an arm is read when there is one)
comp() { # <platform|other>
  awk -v want="$1" '
    /\{\{- if eq \$stack "platform" \}\}/ { arm = "platform"; next }
    /\{\{- else \}\}/ && arm == "platform" { arm = "other"; next }
    /\{\{- end \}\}/ { arm = ""; next }
    arm == "" || arm == want' "$COMP" | grep -oE "$LINE"
}

expect() { # <what> <line> <OLD|NEW> [env…]
  local what="$1" line="$2" want="$3" got; shift 3
  got="$(env -u SCAN_STACK -u SCAN_JANITOR -u SCAN_ISLAND_FALLBACK AGENT_PUSHGATEWAY_URL= PATH="$T/bin:$PATH" "$@" \
    bash -c "${line//\/work\/homelab/$T/homelab}" 2>/dev/null)"
  case "$want:$got" in
    "NEW:NEW -m scan_island.scan.stack --spawn" | "OLD:OLD --spawn") printf '  ok   %s: %s\n' "$what" "$want" ;;
    *) printf '  FAIL %s: want %s, got "%s"\n' "$what" "$want" "$got"; FAIL=1 ;;
  esac
}

bell="$(grep -oE "$LINE" "$BELL")"
expect "doorbell, platform" "$bell" NEW SCAN_STACK=platform SCAN_ISLAND_FALLBACK=
expect "doorbell, another stack" "$bell" OLD SCAN_STACK=newborn SCAN_ISLAND_FALLBACK=
expect "doorbell, a stack on the list" "$bell" NEW SCAN_STACK=circles SCAN_ISLAND_FALLBACK=
expect "doorbell, a janitor call" "$bell" OLD SCAN_STACK=platform SCAN_JANITOR=1 SCAN_ISLAND_FALLBACK=
expect "doorbell, switched back" "$bell" OLD SCAN_STACK=platform SCAN_ISLAND_FALLBACK=1

expect "cron, platform" "$(comp platform | sed -n 1p)" NEW SCAN_STACK=platform SCAN_ISLAND_FALLBACK=
expect "cron, platform switched back" "$(comp platform | sed -n 1p)" OLD SCAN_STACK=platform SCAN_ISLAND_FALLBACK=1
expect "cron, another stack" "$(comp other | sed -n 1p)" OLD SCAN_STACK=newborn SCAN_ISLAND_FALLBACK=
expect "cron, a stack on the list" "$(comp other | sed -n 1p)" NEW SCAN_STACK=circles SCAN_ISLAND_FALLBACK=
expect "janitor cron, platform" "$(comp platform | sed -n 2p)" OLD SCAN_STACK=platform SCAN_JANITOR=1

# The switchboard's line: the island's member takes the ring as five arguments, the old script `--switchboard`.
expect_switchboard() { # <what> <NEW|OLD> <SCAN_ISLAND_FALLBACK>
  local what="$1" want="$2" got expected
  expected="OLD --switchboard"
  [ "$want" = NEW ] && expected="NEW -m scan_island.scan.wake.switchboard --repo homelab --unit - --loop-ns - --source  --rail "
  got="$(env -u SCAN_STACK AGENT_PUSHGATEWAY_URL= PATH="$T/bin:$PATH" SCAN_ISLAND_FALLBACK="$3" \
    SCAN_REPO=homelab SCAN_UNIT=- SCAN_RING_NS=- SCAN_SOURCE= SCAN_RAIL= bash -c "${switchboard//\/work\/homelab/$T/homelab}" 2>/dev/null)"
  if [ -n "$switchboard" ] && [ "$got" = "$expected" ]; then printf '  ok   %s: %s\n' "$what" "$want"
  else printf '  FAIL %s: want %s, got "%s"\n' "$what" "$want" "$got"; FAIL=1; fi
}

switchboard="$(grep -oE 'exec bash /work/homelab/[a-z/-]*(coordinator-scan|switchboard)\.sh --switchboard' "$BELL")"
expect_switchboard "switchboard" NEW ""
expect_switchboard "switchboard, switched back" OLD 1
exit "$FAIL"
