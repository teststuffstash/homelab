#!/usr/bin/env bash
# subscription-latch — answers "clear" to the callers that still ask (homelab#5485, part of #4822).
#
# It asks nobody and counts nothing: whether a session may run is the agent-gateway's admission
# answer (POST /sessions, gateway/specs/endpoints/sessions.md GW-SESSIONS-ADMIT) and nothing else.
# It leaves with its last caller.
#
#   (no flag)     exit 0, nothing on stdout.
#   --pick-rail   prints "anthropic", exit 0.
set -u

# >>>REPLAY:pick-rail-ladder>>>
if [ "${1:-}" = "--pick-rail" ]; then
  echo "anthropic"
  exit 0
fi
# <<<REPLAY:pick-rail-ladder<<<

exit 0
