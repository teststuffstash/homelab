#!/usr/bin/env bash
# research-fanout.sh — the FU-126 multi-model spec-writer fan-out: dispatch the SAME mission issue
# to N models, each as its own un-armed research ride, so the operator can compare and
# cherry-pick the resulting research/* branches (the nemotron /workspace/idp jail run is the
# reference output shape; oracle-fleet#166 / sleep PR port the grow-mode research recipes).
#
#   bash agents/research-fanout.sh <project> <mission-issue> --arms N [--start-slot 1] [--dry-run]
#   bash agents/research-fanout.sh oracle-fleet 210 --arms 7
#
# THE CALLER NAMES ZERO MODELS. Each arm is ONE agent-gateway admission for role `researcher`
# (agent-session.sh under AGENT_GATEWAY=sessions, the shared helper agents/gateway-admit.sh), for
# every stack: the gateway picks the model per role/tier and every arm's log records the model it
# SERVED, which the closing arm table prints. The arms are independent admissions: if the policy
# serves one model twice, the table says so — nothing here forces them apart (the controlled
# comparison is given up, FU-270, operator ruling 2026-11-01). Model ids are refused.
#
# Over-provision instead of retrying (ADR-104 (3)): ask for 7 arms when 5 are needed. An arm whose
# admission is refused or deferred is that arm's end: the table says `no ride (<cause>)` and nothing
# is substituted. An arm that ended non-zero shows its status in the table, and the script exits 3
# when no arm exited 0.
#
# Arm tasks are `research-<issue>-arm<slot>` (no model is known before admission), so N parallel
# rides never collide on the (task, round) idempotency key. research-* tasks are ADHOC to the
# launcher (no strike bookkeeping, no issue-* atomic gate) and a research* recipe auto-derives
# --no-arm (the FU-105 human gate; C9 skips research/* branches). The recipes tell each worker to
# suffix its branch with the model slug so branches don't collide either.
#
# WIP: parallel rides need AGENT_WIP_LIMIT ≥ N — set here per dispatch, scoped to this script.
# No key mint: the gateway holds the credentials and the budget.
#
# The caller is the loop account of the stack that claims the project (agents/stacks.json:
# `<stack>-agents/agentstack-loop`; AGENT_GATEWAY_CALLER_SA overrides it). A project no stack claims
# is refused before any arm starts. The gateway is reached at AGENT_GATEWAY_URL (a port-forward to
# svc/agent-gateway in ns agent-egress).
#
# Jail-run (operator-invoked; FU-090(c) remains the future auto-dispatch path).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

USAGE="usage: research-fanout.sh <project> <mission-issue> --arms N [--start-slot 1] [--dry-run]"
PROJECT="${1:?$USAGE}"
ISSUE="${2:?mission issue number}"
shift 2

ARMS=""; START_SLOT=1; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --arms)       ARMS="${2:?--arms needs a count}"; shift 2;;
    --start-slot) START_SLOT="${2:?--start-slot needs a slot}"; shift 2;;
    --dry-run)    DRY=1; shift;;
    # The old interface took model ids here. Refuse them by name rather than mis-parsing: a
    # fan-out that quietly ignored a hand-picked roster would be the same class of invisible
    # slip ADR-104 was written for.
    */*|claude/*) echo "research-fanout takes no model ids — the gateway serves each arm's model (FU-270). Use --arms N." >&2; exit 2;;
    *)            echo "$USAGE" >&2; exit 2;;
  esac
done
case "$ARMS" in ''|*[!0-9]*) echo "$USAGE" >&2; exit 2;; esac
[ "$ARMS" -ge 1 ] || { echo "--arms must be ≥ 1" >&2; exit 2; }
case "$START_SLOT" in ''|*[!0-9]*) echo "--start-slot must be a positive integer" >&2; exit 2;; esac
[ "$START_SLOT" -ge 1 ] || { echo "--start-slot must be a positive integer (got 0)" >&2; exit 2; } # PR#320 review finding: the pattern alone admitted 0

RECIPE="${RESEARCH_RECIPE:-/workspace/${PROJECT}/.agents/research.yaml}"
if [ "$DRY" = 0 ] && [ ! -f "$RECIPE" ]; then
  echo "recipe not found: ${RECIPE} (set RESEARCH_RECIPE)" >&2; exit 2
fi

STACK="$(jq -r --arg p "$PROJECT" '[.stacks[] | select(.repos[]? == $p)][0].name // ""' "$HERE/stacks.json" 2>/dev/null)" || STACK=""

# >>>REPLAY:research-gateway-arms>>>
rf_gateway_arm() {   # rf_gateway_arm <slot> <arm-count> <log> — one admission + ride; its status is the arm's
  local _rc=0
  AGENT_GATEWAY=sessions AGENT_GATEWAY_ROLE=researcher \
  AGENT_GATEWAY_CALLER_SA="${AGENT_GATEWAY_CALLER_SA:-${STACK}-agents/agentstack-loop}" AGENT_WIP_LIMIT="$2" \
    bash "${HERE}/agent-session.sh" "$PROJECT" --task "research-${ISSUE}-arm${1}" --round 1 --recipe "$RECIPE" \
    2>&1 | tee "$3" || _rc="${PIPESTATUS[0]}"
  return "$_rc"
}
rf_arm_served() {   # rf_arm_served <log> <arm-status> → the table cell: the served model, or why there is none
  local _m _refused
  _refused="$(sed -n -E '/^PREFLIGHT REFUSED[^:]*: /{s/^PREFLIGHT REFUSED[^:]*: //p;q}' "$1" 2>/dev/null)" || _refused=""
  # A refusal can follow the dispatch line (a later launcher check): that arm never rode.
  if [ "$2" -ne 0 ] && [ -n "$_refused" ]; then printf 'no ride (%s)\n' "$_refused"; return 0; fi
  _m="$(sed -n -E '/^→ gateway\(sessions\): dispatch [^ ]+ \[/{s/^→ gateway\(sessions\): dispatch ([^ ]+) \[.*/\1/p;q}' "$1" 2>/dev/null)" || _m=""
  if [ -n "$_m" ]; then
    if [ "$2" -eq 0 ]; then printf 'served %s\n' "$_m"; else printf 'served %s — exit %s\n' "$_m" "$2"; fi
    return 0
  fi
  _m="$(sed -n -E '/^→ gateway\(sessions\): defer — \[/{s/^→ gateway\(sessions\): defer — \[([^]]*)\].*/\1/p;q}' "$1" 2>/dev/null)" || _m=""
  printf 'no ride (%s)\n' "${_m:-${_refused:-see the arm log}}"
}
if [ -z "$STACK" ]; then
  echo "FATAL: no stack claims project '${PROJECT}' (agents/stacks.json) — no arm started" >&2
  exit 2
fi
echo "→ FU-126 fan-out: ${PROJECT}#${ISSUE} → ${ARMS} arm(s), each admitted by the agent-gateway as role researcher (FU-270 — the gateway serves the model)"
if [ "$DRY" = 1 ]; then
  echo "→ --dry-run: nothing dispatched — each arm's model is served at admission"
  exit 0
fi
ARMLOGS="$(mktemp -d)"
_pids=(); _rode=0
_slot="$START_SLOT"; _last=$(( START_SLOT + ARMS - 1 ))
while [ "$_slot" -le "$_last" ]; do
  echo "── arm ${_slot}: task research-${ISSUE}-arm${_slot} (log ${ARMLOGS}/arm-${_slot}.log) ──"
  rf_gateway_arm "$_slot" "$ARMS" "${ARMLOGS}/arm-${_slot}.log" &
  _pids[_slot]=$!
  sleep 5   # stagger pod creates (image-pull thundering herd on one node; distinct ad-hoc pod names)
  _slot=$(( _slot + 1 ))
done
_rcs=()
_slot="$START_SLOT"
while [ "$_slot" -le "$_last" ]; do
  _rc=0; wait "${_pids[_slot]}" || _rc=$?
  _rcs[_slot]="$_rc"
  [ "$_rc" -ne 0 ] || _rode=1
  _slot=$(( _slot + 1 ))
done
echo "→ arm table (the model each admission SERVED):"
_slot="$START_SLOT"
while [ "$_slot" -le "$_last" ]; do
  echo "  arm ${_slot}: $(rf_arm_served "${ARMLOGS}/arm-${_slot}.log" "${_rcs[_slot]}")"
  _slot=$(( _slot + 1 ))
done
echo "→ branches arrive as research/issue-${ISSUE}-<model-slug> (two arms served one model share a slug — the recipe's branch rule); arm logs in ${ARMLOGS}"
[ "$_rode" = 1 ] || exit 3
# <<<REPLAY:research-gateway-arms<<<
