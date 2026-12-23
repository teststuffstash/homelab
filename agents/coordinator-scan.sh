#!/usr/bin/env bash
# coordinator-scan — the DETERMINISTIC gate in front of the LLM coordinator. The cheap sibling
# of review-reflex.sh: per stack, list open issues/PRs across the stack's repos and answer the boolean
# "is there anything a coordinator TICK would act on?" — and ONLY spawn the LLM coordinator when yes.
# No subscription tokens are ever spent to discover "nothing to do".
#
# Actionability predicate (MUST track agents/coordinator/README.md §State machine — keep in sync):
#   issue: open ∧ `agent/queued`                                      (ready to dispatch — the
#          ONE dispatch precondition, ADR-122 (2), S8 #1432; `agent-fix` is never re-tested here)
#   PR:    open ∧ ¬`major/awaiting-human` ∧ (`major` ∨ `merge-conflict` ∨ reviewDecision=CHANGES_REQUESTED
#          ∨ (`deps-review` ∧ armed ∧ (red ∨ CHANGES_REQUESTED))   (FU-046, 2026-10-12: the reviewable
#          bump the green-only reflex cannot own rides the `unarmed-major` unit — five rides, then a human)
#          ∨ (`automerge` ∧ armed ∧ ¬`major` ∧ red at a settled head))   (G12b, 2026-10-28: the mechanical
#          bump whose CI went red — #2919 — rides the same unit, same bound)
#   v2:    issue open ∧ `agent-fix` ∧ `agent/in-progress` ∧ no Running worker pod ∧ no open PR
#          referencing it (C4/C5 — a worker went terminal and nothing re-ticked; pod read via
#          kubectl, probe failures skip the clause rather than fail into a wake). Once that state
#          has PERSISTED past C4C5_PERSIST_S and no merged PR mentions the issue, the scan
#          RECONCILES the label itself — agent/queued back on, agent/in-progress off, audit
#          commented (homelab#155) — because the phantom label also holds every sibling through
#          the ADR-097 footprint intersection. Everything it holds still rides as a unit.
# Deliberately EXCLUDES (so the LLM never wakes for a no-op): human-waiting states (`agent/blocked`,
# `major/awaiting-human`), the `agent/error` anomaly-breaker items (FU-069 — human-first,
# report-only), done/merged, everything on the review-reflex's ARMED track — arming is the
# boundary (docs/agents/merge-path.md) — and queued issues whose declared `Touches:` footprint
# lands on a pin-only-lint GUARDED file (homelab#309, §PIN-ONLY GUARDED PATHS below: report-only,
# no label written, because no PR can deliver them). red-beyond-T = the ci-red clause (FU-115) (guarded checks
# probe — a 403 skips it loudly); rounds-exhausted = the arbitrate clause (both 2026-07-27). Both
# of those two are CURRENCY-gated as well as condition-gated (homelab#198): a condition that holds
# over unchanged PR state is a report line, not a fresh unit — see §PR STATE FINGERPRINT below. The
# per-stack `coordinate-<stack>` CronWorkflows run `--spawn` on their schedules (the level
# backstop); the GLOBAL surface is the switchboard (`--switchboard`, ADR-120) — Sensor-edge only,
# its `coordinator-reflex` cron retired 2026-08-31 (18/18 no-op ticks; nothing to catch).
#
# STACK SOURCE — `stacks_json()` is the single swap-point: TODAY it reads agents/stacks.json; the
# TARGET is the cluster, where each stack's -iac repo owns a Crossplane `AgentStack` claim and this reads
# `kubectl get agentstacks -o json`. Policy (repos/models/tools) then lives in the stack, not here.
# See docs/agents/platform-and-stacks.md.
#
#   bash agents/coordinator-scan.sh            # REPORT: per-stack actionable items + the command to run
#   bash agents/coordinator-scan.sh --spawn    # for each stack with work, spawn a headless coordinator tick
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
. "${HERE}/machine-comment.sh"
. "${HERE}/kube.sh"
. "${HERE}/pr-last-edited.sh"   # pr_last_edited_merge — the body-edit leg of the changes-requested hold
. "${HERE}/renovate-currency.sh"   # the Renovate-currency predicate — the FU-124 nudge, shared with update-pr-branch.sh
# >>>REPLAY:config-defaults>>>
# Config defaults that extracted clause blocks depend on. The replay harness (run.sh)
# prepends this block to every composition sourced from coordinator-scan.sh, so a
# `set -u` clause never hits an unbound variable whose default lives outside the block.
# Add new defaults here when a replayed block references them.
ORG="${ORG:-teststuffstash}"
REPO_MAX_WIP="${REPO_MAX_WIP:-10}"   # ADR-097 hard ceiling: concurrent workers per repo (10 since the operator's 2026-11-29 ruling: a monorepo with islands carries many disjoint footprints, and the subscription no longer bounds parallel sessions; the footprint holds and REPO_PR_CAP stay the collision guards). TRACKS rule 1 counts armed PRs per base; was binary WIP=1 until meta-8 proved two dispatchers race inside one scan window (2026-07-21 #55). Was 3 (slack for a second worker) until that ruling.
SCAN_AGING_N="${SCAN_AGING_N:-3}"   # #829 / ADR-125 (3): a NEW-WORK unit that has lost this many consecutive LANE dispatches escalates to the front of its lane's walk. 3 = the smallest count that is not one unlucky tick: the #818 evening lost ~45 min, which at the measured ride length is four to five recovery rides, so two losses is ordinary contention and three is a pattern.
ISSUE_LIST_LIMIT="${ISSUE_LIST_LIMIT:-200}"
# ── the coordinator's rail ladder (homelab#439 leg 3, 2026-09-18) ──────────────────────────────
# The COORDINATOR lane was the last boolean-latch consumer: review-reflex.sh, agent-session.sh,
# responder-argo.yaml and fix-debounce-argo.yaml have all used `--pick-rail` since #439, so on
# 2026-09-18 — Anthropic 7d at 0.95, Go 7d at 0.03 — every other role failed over to the Go rail
# while the coordinator alone deferred, and a coordinator that never spawns stops dispatch for the
# WHOLE loop (PR#1755 sat CHANGES_REQUESTED with CI green and no fix round). Same ladder, and the
# Go model id keeps its ONE home in agents/subscription-latch.sh — no model literal enters here.
# In THIS block, not beside the dispatch sites, for the reason stated above: run.sh prepends it to
# every composition, so the extracted clauses get the helpers without a per-fixture copy.
#
# coordinator_rail: echoes "anthropic" or an `opencode-go/<model>` id; exit 1 = BOTH rails latched.
coordinator_rail() {
  SUBSCRIPTION_TIER=dispatch bash "${HERE}/subscription-latch.sh" --pick-rail
}
# rail_model: $1 = the picked rail, $2 = the stack's coordinatorModel. A Go pick REPLACES the
# model (the session is dispatched with --model, so the launcher owns the choice — ADR-094);
# "anthropic" leaves the stack's own coordinatorModel standing.
rail_model() {
  case "$1" in opencode-go/*) printf '%s' "$1";; *) printf '%s' "$2";; esac
}
# goal_lane_clause: TRUE for the clauses whose class policy pins a SPECIFIC subscription model.
# `model-classes.json` → classes.goal-decompose is `claude/fable` for a recorded reason — "the
# design-agents corpus has only ever been written/read by fable, and the decompose is the
# load-bearing corpus read" — so substituting the Go rail there is the quality regression the class
# policy exists to prevent. Caught live 2026-09-18: the first latched tick after the ladder landed
# put a flash model on the decompose of Goal #1769, minutes after it was filed. These clauses
# therefore DEFER while Anthropic is latched, exactly as before the ladder — a late decompose beats
# a cheap one, and the goal lane is the one place in this scan where that trade is not close.
goal_lane_clause() {
  case "${1:-}" in goal-decompose|goal-checkpoint) return 0;; *) return 1;; esac
}
# goal_lane_gateway <stack>: TRUE when that stack's coordinator session admits through the agent-gateway
# — coordinator-session.sh's GW_COORD test, the same stack name (FU-270 (c)). There the gateway owns the
# model and the capacity answer (role coordinator, tier heavy for these clauses; latch_scope per MODEL,
# #3622), so the old proxy's rail pick above — which reads one model's 429 as "Anthropic latched" — is
# not this unit's capacity question. Without this, a spent Fable week held every Goal checkpoint
# while opus stood free (Goal #3586's assembly, 2026-11-21).
goal_lane_gateway() { [ "${1:-}" = platform ]; }
# goal_lane_defers <clause> <rail> <stack>: TRUE when the unit must DEFER on capacity — a goal-lane clause,
# a Go pick, and a stack whose coordinator does NOT admit through the gateway.
goal_lane_defers() {
  goal_lane_clause "${1:-}" || return 1
  case "${2:-}" in opencode-go/*) ;; *) return 1;; esac
  goal_lane_gateway "${3:-}" && return 1
  return 0
}
# dispatch_model <clause> <rail> <stack> <stack-model> → the --model the dispatch passes. A goal-lane unit
# of a gateway stack keeps the stack's own (subscription) model, never the Go substitute: the gateway
# ignores --model, and if it refuses, the launcher's old-proxy fallback then meets the FU-088 latch with
# a claude model and DEFERS — never a flash-model decompose (the 2026-09-18 case).
dispatch_model() {
  if goal_lane_clause "${1:-}" && goal_lane_gateway "${3:-}"; then printf '%s' "${4:-}"; else rail_model "${2:-}" "${4:-}"; fi
}   # homelab#840: gh's unstated 30-result default silently hid queued #110 for 24 days (46 open issues, window floor #840). 200 is well above any repo's open-issue count; the scan prints a loud TRUNCATED warning if the fetch fills the limit.
# Goal #1640 acceptance 5: the router's `/router-status` — the ONE home of live CELL state
# (`pair_cooldowns`, `serving_classes`, `generations_24h`). ClusterIP-local, unauthenticated, the
# same endpoint the launcher's FU-088 probe reads. The fleet reader ASKS it; it never rebuilds the
# state from a comment timeline. An unreadable status is fail-closed (rule #6).
ROUTER_STATUS_URL="${ROUTER_STATUS_URL:-${AGENT_EGRESS_PROXY:-${AGENT_OPENROUTER_PROXY:-http://openrouter-proxy.agent-egress.svc.cluster.local:8080}}}"
# ── the ONE issue-body parser (ADR-122 (3), homelab#1431) ──────────────────────────────────────
# Every body-grammar READ in this file goes through `agents/issue_body.py`; no reader here carries
# its own line-anchored regex any more (`Touches:` alone had four spellings in this file). The
# helpers live in THIS block because run.sh prepends it to every composition, so an extracted
# clause gets them without a per-fixture copy — extraction, never transcription.
# PATH SEAM: the real scan resolves the module beside itself (`$HERE`, set at the top of this
# file); a replay composition sees this block BEFORE its bridge sets HERE — $REPLAY_ROOT covers it.
# Resolution order: an explicit IB_PY (a bridge seam) > $HERE (the real script dir) >
# $REPLAY_ROOT/agents (run.sh cds into the FIXTURE dir, so a bare relative path would miss —
# the pin-vacuity lesson on PR#1459: a per-fixture seam is a fixture CHANGE the gate then
# judges vacuous) > `agents` (cwd = repo root).
IB_PY="${IB_PY:-${HERE:-${REPLAY_ROOT:+$REPLAY_ROOT/agents}}}"
case "$IB_PY" in "") IB_PY=agents;; esac
case "$IB_PY" in *.py) ;; *) IB_PY="$IB_PY/issue_body.py";; esac
# ib_get <Key> <ref> <body> → the value on stdout, empty when the key is absent (the greps it
# replaces behaved the same way). EXIT 2 = the body's machine block is MALFORMED — rule #6, never
# fail INTO a write: every caller that would dispatch, lane-key or classify on the value treats 2
# as a HOLD, never as "absent". The parser's `LEGACY-GRAMMAR <key> <ref>` line stays on stderr on
# purpose — it is the transition's only progress meter (issue_body.py §The legacy read).
ib_get() { printf '%s' "${3:-}" | python3 "$IB_PY" get "$1" --ref "${2:--}"; }
# ib_rows <issues-json-array> → one `<number>|<base64 body>` line per element, input order. The
# body is base64'd because a line-oriented read loop cannot carry a multi-line body intact.
ib_rows() { printf '%s' "${1:-[]}" | jq -r '.[] | "\(.number)|\(.body // "" | @base64)"' 2>/dev/null || true; }
# ib_body <base64> → the decoded body.
ib_body() { printf '%s' "${1:-}" | base64 -d 2>/dev/null || true; }
# <<<REPLAY:config-defaults<<<
STACKS_FILE="${STACKS_FILE:-${HERE}/stacks.json}"
SPAWN=""; [ "${1:-}" = "--spawn" ] && SPAWN=1
# ADR-120: --switchboard = the global Sensor edge's mode. Spawn semantics for the fan-out gates
# (fanout_eligible tests SPAWN), plus the SWITCHBOARD terminal below — resolve/fan out, then
# exit BEFORE any GitHub listing. The global instance never board-scans any more.
SWITCHBOARD=""; [ "${1:-}" = "--switchboard" ] && { SPAWN=1; SWITCHBOARD=1; }
# ADR-097 footprint-intersection dispatch: the predicate lives in a sourceable helper so the
# double-dispatch belt (agents/footprint-test.sh, in ci) exercises the exact code the scan runs.
# Source touches-check.sh which contains fp_norm_entry, fp_pair_conflict, fp_conflict,
# fp_conflict_multi (the core prefix-intersection logic). The same helper is sourced by
# reviewer-session.sh for computing escape sets — zero drift, two callers, one logic home (homelab#379).
. "${HERE}/touches-check.sh"
# ADR-106 (3): the findings-store helpers (burn-down write + checkpoint counts) — the store
# format's ONE home; the coordinator session uses the same file's CLI verbs.
. "${HERE}/goal-findings.sh"

# ── PIN-ONLY GUARDED PATHS — a pre-dispatch routing check (homelab#309, repo-general #1855) ─────
# `scripts/pin-only-lint.sh` refuses any PR that writes anything but a pin line into its carved-out
# files. So a queued issue whose DECLARED footprint lands on one of them cannot be delivered by a
# PR at all: the required `ci` check is structurally red before the worker writes a line, and the
# documented route past it is the operator's direct-to-master push (CODEOWNERS §Carve-outs).
# #299 spent a whole ROUND discovering that. The worker did everything right — shipped the landable
# half as PR#306, posted `AGENT_INFEASIBLE` for the `reflexes-argo.yaml` edit, named the exact line
# for the operator — and every fact needed to know it in advance was on disk at dispatch time. The
# scan already reads each issue's footprint and already HOLDS units on it (ADR-097); this is the
# same predicate against a second, static set, so the routing decision costs a report line instead
# of a session.
#
# REPO-GENERAL (homelab#1855). The same guard exists per repo — agent-runtime's `deps-pin-guard.sh`
# runs inside its required `ci` check and admits only a pure `agent-base/devbox.{json,lock}` diff —
# and a footprint landing on it is just as undeliverable. The check was scoped to homelab, so that
# repo's guard was invisible to dispatch and the constraint was rediscovered by a ride
# (agent-runtime#145). The set is now read from the repo the issue belongs to.
#
# READ THE SET, NEVER RE-DECLARE IT. A second copy is the drift bug in the direction that hurts:
# the lint widens, the scan keeps dispatching into the widened set. Each repo's declaration is the
# one home; the scan is the reader. Two declaration shapes exist on the platform:
#   • a `GUARDED=` line in `scripts/pin-only-lint.sh` (homelab's pin-only-lint);
#   • a `GUARD_SET:` env in the `ci` job of `.github/workflows/ci.yaml` (agent-runtime's
#     deps-pin-guard).
# The checkout's own repo is read from disk (no API call, no second copy); every other repo's
# declaration is read from the repo itself through the API, because the scan clones only this repo.
# >>>REPLAY:guarded-set>>>
PIN_ONLY_LINT="${PIN_ONLY_LINT:-${HERE}/../scripts/pin-only-lint.sh}"
# The repo whose checkout this scan runs in — its declaration is the local file above. Overridable
# for the same reason STACKS_FILE is.
GUARDED_REPO="${GUARDED_REPO:-homelab}"

# _guarded_from_sh <text> → one guarded PATH per line from a `GUARDED=` line; rc 1 = no such line.
_guarded_from_sh() {
  local line="" GUARDED=""
  line="$(grep -m1 '^GUARDED=' <<< "$1" || true)"
  [ -n "$line" ] || return 1
  eval "$line" || return 1
  [ -n "$GUARDED" ] || return 1
  # The lint holds its set as a grep alternation (`a\.yaml|b\.yaml`); the footprint predicate wants
  # plain paths, so split on `|` and drop the regex escapes.
  printf '%s\n' "$GUARDED" | tr '|' '\n' | sed 's/\\\(.\)/\1/g' | grep -v '^[[:space:]]*$' || return 1
}

# _guarded_from_workflow <text> → one guarded PATH per line from a `GUARD_SET:` env; rc 1 = none.
# GUARD_SET is a whitespace-separated list (agent-runtime's deps-pin-guard reads it the same way).
_guarded_from_workflow() {
  local line="" GUARD_SET=""
  line="$(grep -m1 -E '^[[:space:]]*GUARD_SET:' <<< "$1" || true)"
  [ -n "$line" ] || return 1
  GUARD_SET="$(printf '%s' "${line#*:}" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
  [ -n "$GUARD_SET" ] || return 1
  printf '%s\n' "$GUARD_SET" | tr ' ' '\n' | grep -v '^[[:space:]]*$' || return 1
}

# _repo_file <slug> <path> → the file's text on stdout.
#   rc 0 = present; rc 1 = the repo has no such file (404); rc 2 = unreadable (any other failure).
# The absent/unreadable split is the "unknown, not false" posture: absent = the repo declares
# nothing here; unreadable = we cannot tell, so the caller holds rather than dispatching blind.
_repo_file() {
  local slug="$1" path="$2" body="" rc=0
  body="$(gh api "repos/${slug}/contents/${path}" 2>/dev/null)" || rc=$?
  # A 404 body is the API's own "no such file": the live API returns it with a non-zero exit, the
  # replay stub serves it as a world file with exit 0 — read the body, not the exit code.
  if printf '%s' "$body" | jq -e '.status == "404"' >/dev/null 2>&1; then return 1; fi
  if [ "$rc" != 0 ] || ! printf '%s' "$body" | jq -e '.content' >/dev/null 2>&1; then return 2; fi
  printf '%s' "$body" | jq -r '.content' | base64 -d
}

# guarded_paths <repo> → one guarded PATH per line.
#   rc 0 = read OK; rc 1 = the repo declares a guarded set but it could not be read (PROBE-FAILED
#   → hold); rc 2 = the repo declares no guarded set (nothing to guard → dispatch).
guarded_paths() {
  local repo="$1" text="" rc=0
  if [ "$repo" = "$GUARDED_REPO" ]; then
    # The checkout's own repo: the one definition on disk. `pin-only-lint.sh` IS the declaration,
    # so its presence with no `GUARDED=` line is a broken declaration (hold), not "none guarded".
    [ -r "$PIN_ONLY_LINT" ] || return 1
    text="$(cat "$PIN_ONLY_LINT" 2>/dev/null)" || return 1
    _guarded_from_sh "$text" || return 1
    return 0
  fi
  # A stack repo: read the declaration the repo itself carries, via the API. Probe the two shapes
  # in order; a present-but-unparseable declaration is unreadable (hold), never "none guarded".
  local slug="${ORG}/${repo}" text="" rc=0
  # Shape 1: the CI workflow's GUARD_SET env. A workflow with no GUARD_SET is not a declaration —
  # the file exists for every repo — so it falls through to shape 2.
  rc=0; text="$(_repo_file "$slug" ".github/workflows/ci.yaml")" || rc=$?
  [ "$rc" = 2 ] && return 1
  if [ "$rc" = 0 ] && _guarded_from_workflow "$text"; then return 0; fi
  # Shape 2: a pin-only-lint.sh GUARDED= line. This file IS the declaration, so its presence with
  # no GUARDED line is a broken declaration (hold), not "none guarded".
  rc=0; text="$(_repo_file "$slug" "scripts/pin-only-lint.sh")" || rc=$?
  [ "$rc" = 2 ] && return 1
  if [ "$rc" = 0 ]; then _guarded_from_sh "$text" || return 1; return 0; fi
  return 2
}
# <<<REPLAY:guarded-set<<<

# ── OPERATOR-LANE PATHS — a pre-dispatch routing check (homelab#1151) ────────────────────────────
# `classify_touches()` in agents/footprint.sh is the ONE machine-readable home for the platform
# lane path tables (docs/agents/iac-lane.md §The platform lane). It returns `codeowner-author`
# for the ❌ operator-author set — paths where authoring takes effect BEFORE a human approves
# (`.github/`, `.agents/`, `devbox.json|lock`, `mgmt/scripts/` + the box-executed `scripts/` verbs — ADR-142 trial). A queued issue whose declared
# `Touches:` footprint lands on any of these paths is undeliverable by any worker PR — the
# required `ci` check is structurally red before the worker writes a line, and the documented
# route is an operator push to master. The scan must not dispatch into that hole.
#
# ONE DEFINITION, N READERS. The same predicate is used by fix-debounce-argo.yaml's queue-time
# deny (Consumer 2) — the second inline copy that used to live there is collapsed onto this call.
# The governance-lint.sh CI check (`scripts/governance-lint.sh`) remains a separate reader of
# its own GOVERNANCE set for CI-time enforcement; the dispatch-time hold uses classify_touches().
# >>>REPLAY:operator-lane-set>>>
# No set to read — classify_touches() in footprint.sh IS the definition.
# <<<REPLAY:operator-lane-set<<<

# ── GOVERNANCE PATHS — a pre-dispatch routing check (homelab#1070) ────────────────────────────
# `scripts/governance-lint.sh` refuses PRs touching its GOVERNANCE set without specific
# credentials or configurations. So a queued issue whose footprint lands on one of them cannot
# be delivered by a worker PR: the required `ci` check is structurally red before the worker
# writes a line, and the documented route is an operator push to master.
#
# READ THE SET, NEVER RE-DECLARE IT. Same one-greppable-line convention as the GUARDED set: the
# lint's own `GOVERNANCE=` line is the single source of truth. A second copy here would drift.
# >>>REPLAY:governance-set>>>
GOVERNANCE_LINT="${GOVERNANCE_LINT:-${HERE}/../scripts/governance-lint.sh}"
governance_paths() {   # → one governance PATH per line. NO output = could not read (never "none governed")
  local line="" GOVERNANCE=""
  [ -r "$GOVERNANCE_LINT" ] && line="$(grep -m1 '^GOVERNANCE=' "$GOVERNANCE_LINT" || true)"
  [ -n "$line" ] || return 1
  eval "$line" || return 1
  [ -n "$GOVERNANCE" ] || return 1
  # The lint holds its set as a regex alternation (`(a|b)`); split and unescape the same way
  # guarded_paths does: the capture-group form `s/\\\(.\)/\1/g` correctly unescapes any character,
  # not just dots.
  printf '%s\n' "$GOVERNANCE" | sed 's/^\^(//; s/\$)//' | tr '|' '\n' | sed 's/\$//; s/\\\(.\)/\1/g' | grep -v '^[[:space:]]*$'
}
# Read ONCE per scan; the empty-vs-unreadable distinction is made at the use site, where it holds
# work rather than releasing it (rule #6 — never fail INTO a dispatch).
GOVERNANCE_PATHS="$(governance_paths || true)"
# <<<REPLAY:governance-set<<<

# ── SCAN PHASE MARKER (FU-145) ──────────────────────────────────────────────────────────────────
# `AgentCoordinateScanWedged` keyed on POD LIFETIME, and this pod's lifetime is not the thing that
# alert names. When the scan dispatched it used to stream the item session synchronously, so a
# perfectly healthy ride >15m read as a wedge: twice in one hour on 2026-08-06 (the goal-decompose,
# then #30's ride), both healthy, both self-resolving, two false issues minted (#120, #134).
# Evidence, the two remedies ruled OUT (raising the threshold, special-casing goal-decompose) and
# why `fc7e9fb`'s calibration cannot be reused: docs/agents/observability-and-retro.md §Part A″.
# (Since ADR-106 (5) the launcher DETACHES at pod-Ready, so the `dispatch` phase is minutes of
# spin-up at most — the marker machinery stays because the phases are still real, just shorter.)
#
# So the scan PUBLISHES the phase it is in and the alert keys on that instead of on the pod:
#   agent_scan_phase_start_timestamp   epoch at which the CURRENT phase began
#   agent_scan_in_deterministic        1 = deterministic pass, 0 = blocked streaming a session
# Pushed to the pushgateway — the `agent_run_*` precedent (FU-057), same best-effort contract as
# `responder-budget.sh`: a dead gateway is an observability fault and must never change what the
# scan dispatches.
#
# GROUPED BY NAMESPACE, with the pod as a metric LABEL — deliberately not grouped by pod. The
# pushgateway serves every pushed group FOREVER (the lesson AgentRunInfraDeathBurst is still
# carrying), so a per-pod grouping key would leak one group per scan, ~350/day; a per-namespace key
# is overwritten by the next scan in that namespace and a stale marker just names a pod the alert's
# `on(pod)` join no longer matches. One scan per namespace at a time is not an assumption — the
# `coordinator-scan` mutex in the WorkflowTemplate serializes cron + Sensor submissions
# (agents/coordinator/coordinate-argo.yaml). If that mutex ever goes, two concurrent scans in one
# namespace trade markers and the loser falls back to the pod-lifetime branch below — i.e. to
# today's false-positive, never to a missed wedge.
#
# ⚠ NOTHING IS PUSHED BEFORE THE FIRST TRANSITION, and that is the design, not an omission: until
# then the pod has been in the deterministic phase since it started, so pod lifetime IS the phase
# duration and the alert's no-marker branch measures it exactly — including a wedge that dies
# before this script runs at all, which is the shape the alert was built for (2026-08-05,
# homelab#103: zero log bytes, stuck in `git clone`, holding the mutex with twins Pending).
# >>>REPLAY:scan-phase>>>
# The scan island's switch for the signals (islands/scan/specs/switch-over.md): scan_island_impl, scan_island_signals.
# A checkout without the island, or a composition without HERE, keeps both undefined, and every block runs its old body.
if [ -n "${HERE:-}" ] && [ -f "$HERE/../islands/scan/bin/member.sh" ]; then . "$HERE/../islands/scan/bin/member.sh"; fi
SCAN_PHASE_PGW="${AGENT_PUSHGATEWAY_URL-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
SCAN_PHASE_POD="${SCAN_PHASE_POD:-${HOSTNAME:-}}"
SCAN_PHASE_NS="${SCAN_PHASE_NS:-$(cat /var/run/secrets/kubernetes.io/serviceaccount/namespace 2>/dev/null || echo unknown)}"
sp_now() { date -u +%s; }   # replay seam: the wall clock
scan_phase() {   # $1 = dispatch | deterministic — record a phase transition for the wedge alert
  # The scan island's member (Goal #4141; islands/scan/specs/switch-over.md); the body below is the fallback.
  if [ "$(scan_island_impl 2>/dev/null)" = new ]; then scan_island_signals phase "${1:-}" || true; return 0; fi
  local phase="${1:-}" indet
  case "$phase" in
    dispatch)      indet=0 ;;
    deterministic) indet=1 ;;
    *) echo "scan_phase: unknown phase '${phase}' — nothing pushed" >&2; return 0 ;;
  esac
  # No gateway or no pod identity (a jail/manual run) → no marker, and the alert's no-marker branch
  # is correct for exactly that case. Never a failure: this is a report, not a gate.
  [ -n "$SCAN_PHASE_PGW" ] && [ -n "$SCAN_PHASE_POD" ] || return 0
  printf '%s\n' \
    "# TYPE agent_scan_phase_start_timestamp gauge" \
    "# HELP agent_scan_phase_start_timestamp Unix epoch at which this coordinate scan entered its current phase." \
    "agent_scan_phase_start_timestamp{pod=\"${SCAN_PHASE_POD}\"} $(sp_now)" \
    "# TYPE agent_scan_in_deterministic gauge" \
    "# HELP agent_scan_in_deterministic 1 = running the deterministic pass; 0 = blocked streaming a dispatched session." \
    "agent_scan_in_deterministic{pod=\"${SCAN_PHASE_POD}\"} ${indet}" \
    | curl -fsS --max-time 5 --data-binary @- \
        "${SCAN_PHASE_PGW}/metrics/job/agent_scan_phase/namespace/${SCAN_PHASE_NS}" >/dev/null 2>&1 \
    || echo "scan_phase: pushgateway unreachable (${SCAN_PHASE_PGW}) — dispatch unaffected; AgentCoordinateScanWedged falls back to pod lifetime for this scan" >&2
  return 0
}
# <<<REPLAY:scan-phase<<<

# ── LANES: the serialization unit is (repo, base) — ADR-125 ─────────────────────────────────────
# A LANE is a (repo, base-branch) pair. ADR-125's ground: the serializer exists to avoid the
# merge→behind→dismiss-approval chain, and that chain only runs between PRs sharing a BASE. Work on
# `master` and work on `goal/**` cannot invalidate each other, so queueing one behind the other is
# starvation with no safety purchased by it (goal #278's 361 starved minutes; #818's decompose
# losing ~45 min to a self-regenerating changes-requested stream, 2026-08-23 — homelab#829).
# The clause priority walk below therefore runs ONCE PER LANE instead of once per stack.
#
# WHERE A UNIT'S BASE COMES FROM, and why it is RECORDED here rather than re-read at dispatch:
#   - an ISSUE unit's base is the issue body's `Base:` line, defaulted to the repo's default
#     branch. That is the SAME read the homelab#849 per-base cap already does (`qbase`); this map
#     reuses the existing body, never a second regex — S8 original 1b migrates every `Base:`
#     reader onto agents/issue_body.py, and a new regex here would be a reader it must then delete.
#   - a PR unit's base is `baseRefName`, already on the per-repo `prsjson` fetch.
# Both are known inside the per-repo pass; the dispatch loop runs AFTER that pass, so the pass
# records and the loop reads. Recording costs no API call; re-reading at dispatch would.
#
# THE FALLBACK CHAIN IS FAIL-SAFE: unknown item → the repo's default branch → `master`. An unknown
# lane never invents parallelism; it folds the item into the default-branch lane, which is exactly
# the whole-stack behaviour that shipped before this.
#
# ⚠ The base is stored VERBATIM off `Base:` / `baseRefName`, whitespace-trimmed and nothing else —
# the #849 cap already matches a raw `Base:` value against a raw `baseRefName`, so trimming further
# (backticks, `refs/heads/`) here would make the two disagree about what one lane is. Trimming
# whitespace is not cosmetic: a lane key with a space in it would word-split the walk below.
# >>>REPLAY:unit-lane>>>
UNIT_LANES=""             # newline-joined "repo|item|base"   (item = issue-N / pr-N)
REPO_DEFAULT_BRANCHES=""  # newline-joined "repo|default-branch"

unit_lane_record() {   # unit_lane_record <repo> <item> <base>
  local b="${3:-}"
  b="${b#"${b%%[![:space:]]*}"}"; b="${b%"${b##*[![:space:]]}"}"
  [ -n "${1:-}" ] && [ -n "${2:-}" ] && [ -n "$b" ] || return 0
  # A lane key is word-split by the walk, and git refuses a ref name containing whitespace — so a
  # `Base:` line with an internal space is prose, not a branch. Record nothing: the item falls back
  # to the repo's default-branch lane, which is the pre-ADR-125 behaviour for it.
  case "$b" in *[[:space:]]*) return 0;; esac
  UNIT_LANES="${UNIT_LANES}${1}|${2}|${b}
"
}

unit_lane_default_record() {   # unit_lane_default_record <repo> <default-branch>
  [ -n "${1:-}" ] && [ -n "${2:-}" ] || return 0
  REPO_DEFAULT_BRANCHES="${REPO_DEFAULT_BRANCHES}${1}|${2}
"
}

unit_lane_default() {   # unit_lane_default <repo> → its default branch, `master` when unrecorded
  local d
  d="$(printf '%s' "$REPO_DEFAULT_BRANCHES" | awk -F'|' -v r="${1:-}" '$1 == r { print $2; exit }')"
  printf '%s' "${d:-master}"
}

unit_lane_of() {   # unit_lane_of <repo> <item> → the lane's base branch (never empty)
  local b
  b="$(printf '%s' "$UNIT_LANES" | awk -F'|' -v r="${1:-}" -v i="${2:-}" '$1 == r && $2 == i { print $3; exit }')"
  [ -n "$b" ] || b="$(unit_lane_default "${1:-}")"
  printf '%s' "$b"
}

# The WALK ORDER over lanes. Repos come in EMISSION order and lanes are ordered WITHIN a repo by
# their oldest item: GitHub numbers issues and PRs out of ONE per-repo sequence, so a lower number
# IS an older item. Across repos the same comparison is meaningless (two sequences), which is why
# repos are grouped rather than globally sorted — a global number sort would interleave two repos
# on a number that means nothing between them. Ties (only reachable when an item id does not parse)
# put the repo's DEFAULT-BRANCH lane first, then sort by lane key, so the order is total and the
# walk is reproducible from the unit list alone.
unit_lane_keys() {   # unit_lane_keys <units-blob> → "repo|base" lines, in walk order
  local ln clause rest repo item base num rows=""
  while IFS= read -r ln; do
    [ -n "$ln" ] || continue
    clause="${ln%%|*}"; rest="${ln#*|}"; repo="${rest%%|*}"; rest="${rest#*|}"; item="${rest%%|*}"
    [ -n "$clause" ] && [ -n "$repo" ] && [ -n "$item" ] || continue
    base="$(unit_lane_of "$repo" "$item")"
    num="${item##*-}"
    case "$num" in ''|*[!0-9]*) num=999999999;; esac
    rows="${rows}${repo}	${base}	${num}	$( [ "$base" = "$(unit_lane_default "$repo")" ] && echo 0 || echo 1 )
"
  done <<EOF
$(printf '%b' "${1:-}")
EOF
  printf '%s' "$rows" | awk -F'\t' '
    NF < 4 { next }
    {
      key = $1 "|" $2
      if (!($1 in ridx)) ridx[$1] = ++rn
      if (!(key in seen)) { seen[key] = 1; ord[key] = ridx[$1]; minnum[key] = $3 + 0; isdef[key] = $4 + 0; keys[++n] = key }
      else if ($3 + 0 < minnum[key]) minnum[key] = $3 + 0
    }
    END { for (i = 1; i <= n; i++) { k = keys[i]; printf "%d\t%d\t%d\t%s\n", ord[k], minnum[k], isdef[k], k } }
  ' | sort -t'	' -k1,1n -k2,2n -k3,3n -k4,4 | cut -f4
}

unit_lane_units() {   # unit_lane_units <units-blob> <repo> <base> → the unit lines in that lane
  local ln clause rest repo item
  while IFS= read -r ln; do
    [ -n "$ln" ] || continue
    clause="${ln%%|*}"; rest="${ln#*|}"; repo="${rest%%|*}"; rest="${rest#*|}"; item="${rest%%|*}"
    [ -n "$clause" ] && [ -n "$repo" ] && [ -n "$item" ] || continue
    [ "$repo" = "${2:-}" ] || continue
    [ "$(unit_lane_of "$repo" "$item")" = "${3:-}" ] || continue
    printf '%s\n' "$ln"
  done <<EOF
$(printf '%b' "${1:-}")
EOF
}
# <<<REPLAY:unit-lane<<<
# ── ITEM CLASS EXPORT (homelab#892) — per-tick derived class → pushgateway ─────────────────────
# The scan classifies every open issue/PR it sees into one of the derived classes below. At the
# end of each stack's pass, the class map is pushed to the pushgateway (job `agent_board`, grouped
# per namespace) so `board.sh --machine` can consume it from Prometheus instead of re-deriving it.
# Group-replace per tick (FU-176 semantics): a closed item drops off at the next tick, and a quiet
# tick that empties the group is not a health signal.
#
# Classes (low-cardinality enum, v1):
#   riding, phantom, strike-held, parked-blocked, parked-infeasible,
#   arbitrate-standing, queued-held, queued-held-by-ghost, queued-held-malformed-block, queued-ready,
#   deferred-capacity, guarded-path, orphan-unarmed, container, backlog-aggregate,
#   footprint-held, cap-held, blockpark, ci-red-held
# who ∈ operator | machine | none
# >>>REPLAY:item-class>>>
# Per-pass accumulator: newline-joined lines "repo|item|class|who|base" (ADR-125 lane label)
# Gets flushed once after the stacks loop via item_class_flush.
ITEM_CLASS_ROWS=""
# The pass's read status (homelab#4768): how many repos reached BOTH list reads, and whether any of
# those reads failed. Only a pass that read at least one repo with every read ok may empty the board.
SCAN_READS_REPOS=0
SCAN_READS_FAILED=0
scan_reads_note() {   # $1 = the repo's `gh issue list` status, $2 = its `gh pr list` status
  SCAN_READS_REPOS=$((SCAN_READS_REPOS + 1))
  if [ "${1:-1}" != 0 ] || [ "${2:-1}" != 0 ]; then SCAN_READS_FAILED=1; fi
}

item_class_push() {   # accumulate one item class row for batch push
  local repo="${1:?}" item="${2:?}" class="${3:?}" who="${4:?}" base="${5:-}"
  # ADR-125 per-lane famine gauge: every row carries the item's LANE base, so a starved lane is a
  # query (`agent_item_class{class="queued-ready"} by (base)`) instead of an anecdote. The base is
  # OPTIONAL at the call site on purpose, and every caller passes it as `${var:-}` for a second
  # reason: a replay composition runs ONE extracted block without the per-repo pass that assigns
  # `default_branch`/`qbase`, and a bare `$var` there is an unbound-variable death under `set -u`.
  # Guarding at the call site keeps the fixtures' bridges free of scaffolding they would otherwise
  # have to declare (and which the ADR-103 pin-vacuity gate would then read as a pin claim). In
  # production both variables are always assigned before these lines, so the guard never degrades — `unit_lane_of` is the ONE resolution home (record at
  # emission, fall back to the repo default branch, then `master`), so a caller only passes it
  # explicitly where it holds a better answer than the map: the queued clause's own `$qbase`, and
  # the aggregate/container rows, which are not one item's lane and take the default branch.
  [ -n "$base" ] || base="$(unit_lane_of "$repo" "$item")"
  ITEM_CLASS_ROWS="${ITEM_CLASS_ROWS}${repo}|${item}|${class}|${who}|${base}\n"
}

item_class_flush() {   # batch-push all accumulated rows, carrying first-transition timestamps
  # `--pass-complete` (the one flush after the stacks loop ONLY) lets a pass with no row empty the
  # board — when it read at least one repo and every list read succeeded. The early flush before a
  # hard exit passes nothing: that pass did not finish its reads (homelab#4768).
  local reads_ok=""
  if [ "${1:-}" = --pass-complete ] && [ "${SCAN_READS_REPOS:-0}" -gt 0 ] && [ "${SCAN_READS_FAILED:-1}" = 0 ]; then reads_ok=1; fi
  # The scan island's member (Goal #4141): one `board` call, the rows on standard input; the body below is the fallback.
  if [ "$(scan_island_impl 2>/dev/null)" = new ]; then
    if [ -n "$ITEM_CLASS_ROWS" ]; then
      printf '%b' "$ITEM_CLASS_ROWS" | tr '|' ' ' | scan_island_signals board || true
    elif [ -n "$reads_ok" ]; then
      printf '' | scan_island_signals board --reads-ok || true
    fi
    ITEM_CLASS_ROWS=""
    return 0
  fi
  [ -n "$SCAN_PHASE_PGW" ] && [ -n "$SCAN_PHASE_POD" ] || return 0
  if [ -z "$ITEM_CLASS_ROWS" ]; then
    # No row, reads ok: one empty-body PUT replaces the group with nothing (keeps push_time fresh).
    [ -z "$reads_ok" ] || printf '' | curl -fsS --max-time 5 -X PUT --data-binary @- \
      "${SCAN_PHASE_PGW}/metrics/job/agent_board/namespace/${SCAN_PHASE_NS}" >/dev/null 2>&1 || true
    return 0
  fi

  local now rows_body metrics_before metric_line repo item class who base since_ts ts_line
  now="$(sp_now)"

  # Query pushgateway to get existing metrics for timestamp carry-over (GET the group's current state)
  # The pushgateway persists every pushed group until it is replaced, so we can read back the last tick's
  # timestamp values and preserve them for unchanged (item, class) pairs.
  metrics_before="$(curl -fsS --max-time 5 \
    "${SCAN_PHASE_PGW}/metrics?job=agent_board&namespace=${SCAN_PHASE_NS}" 2>/dev/null || echo "")"

  # Build the new exposition batch, preserving timestamps for unchanged items
  rows_body="# TYPE agent_item_class gauge
# HELP agent_item_class 1 = the scan classified this item in this class this tick.
# TYPE agent_item_class_since_timestamp_seconds gauge
# HELP agent_item_class_since_timestamp_seconds Unix epoch at which this item was classified into this class.
"

  while IFS= read -r line; do
    [ -n "$line" ] || continue
    IFS='|' read -r repo item class who base <<<"$line"
    [ -n "$repo" ] && [ -n "$item" ] && [ -n "$class" ] && [ -n "$who" ] || continue
    # A row with no base is a caller that predates the lane map, not a reason to drop the row:
    # fall back to the repo default branch so the series never loses a member to a missing label.
    [ -n "$base" ] || base="$(unit_lane_default "$repo")"

    # Look up the timestamp from the previous tick (if the item+class pair existed and is unchanged)
    # Extract from metrics_before: agent_item_class_since_timestamp_seconds{...repo="X",item="Y",class="Z",...} VALUE
    if [ -n "$metrics_before" ]; then
      # ⚠ The carry-over must match on the FULL label set the row is pushed with — `base` included.
      # A since-timestamp looked up on four of five labels would survive a lane change and report
      # the item as having been in its new lane since before it moved (ADR-125 per-lane rows).
      ts_line="$(printf '%s' "$metrics_before" | grep -F "agent_item_class_since_timestamp_seconds" \
        | grep "repo=\"${repo}\"" | grep "item=\"${item}\"" | grep "class=\"${class}\"" \
        | grep "who=\"${who}\"" | grep "base=\"${base}\"" | sed 's/.*} //' | sed -n 1p || true)"
    else
      ts_line=""
    fi

    # Use existing timestamp if found; otherwise use now (first transition)
    case "$ts_line" in
      *[0-9]*) since_ts="$ts_line" ;;
      *) since_ts="$now" ;;
    esac

    rows_body="${rows_body}agent_item_class{repo=\"${repo}\",item=\"${item}\",class=\"${class}\",who=\"${who}\",base=\"${base}\"} 1
agent_item_class_since_timestamp_seconds{repo=\"${repo}\",item=\"${item}\",class=\"${class}\",who=\"${who}\",base=\"${base}\"} ${since_ts}
"
  done <<<"$(printf '%b' "$ITEM_CLASS_ROWS")"

  # Do ONE batched POST for this (tick, namespace) pair
  printf '%s' "$rows_body" \
    | curl -fsS --max-time 5 --data-binary @- \
        "${SCAN_PHASE_PGW}/metrics/job/agent_board/namespace/${SCAN_PHASE_NS}" >/dev/null 2>&1 \
    || true   # pushgateway unreachable — observability fault, never a dispatch blocker

  ITEM_CLASS_ROWS=""
}
# <<<REPLAY:item-class<<<
# NO-OP ROUND PREDICATE — shared by the ci-red clause (FU-115b) and changes-requested (FU-147).
# Input: `gh pr view N --json comments,commits`. Prints "1" when the LAST completed round pushed
# nothing. Defined once because two copies WILL drift, and this one was already wrong twice:
#   (1) it read `.commits[]?.commit.committedDate` — but that field is TOP-LEVEL in gh output, so
#       every commit was null, $head was "", and the `$head == ""` branch fired "no-op" on every
#       PR it ever saw. Never observed only because no ci-red PR reached a completed round since
#       2026-08-02 (zero agent/arbitrate labels fleet-wide, zero of its comments in search).
#   (2) COUNTING is the fix, not comparison: a SUCCESSFUL round pushes its commit and only THEN
#       posts stats, so `newest_stats > newest_commit` is true for good rounds too. The round that
#       produced the newest commit posts exactly ONE stats comment after it — so a SECOND one
#       means a later round finished without pushing. Hence `>= 2`.
# Verified against circles PR#39 real history: final state (r6 pushed) -> no; state after r3 (the
# real truncation no-op) -> YES; state after r4 (real push) -> no. Merge commits excluded (the
# updater BEHIND merges are not round output — the nine-review-loop lesson).
#
# ── THE ROUND EVIDENCE, TWO CHANNELS ────────────────────────────────────────────────────────────
# Three clauses in this file count completed fix rounds off "one 🤖 Agent run stats comment per
# round" — the no-op predicate below, the per-PR `attempts` counter, and the issue-keyed ceiling.
# ADR-103/#210 moves that table off the timeline onto the `agent-ride` check-run plus ONE line
# appended to a single `<!-- agent-summary -->` comment, so "one round = one more comment" stops
# being true and a shape-only reader silently counts ZERO. That is not a cosmetic regression: at
# attempts=0 the ci-red clause never reaches RED_ROUNDS_MAX, never escalates to arbitrate, and
# re-dispatches the same red input forever — the exact livelock FU-115 built the cap to bound.
#
# So this def reads BOTH channels and is the ONLY place either shape is matched:
#   new — `<!-- agent-event kind=stats ts=… -->` markers inside the summary comment, one per round;
#   old — a whole comment containing "Agent run stats", timestamped by the comment itself.
# A UNION, not a replacement, and it stays one for as long as both emitters can post. The primary
# emitter is agent-finalize in the POD (agent-runtime#62, not yet landed); only the launcher
# fallback moves in this repo. Until the cross-repo half merges, a single PR can carry rounds in
# both shapes, and a reader that picked one would under-count either the old rides or the new.
# Delete the old branch when agent-runtime#62 has shipped AND no open PR still carries the shape —
# not before, and not by assuming the timeline is clean.
# >>>REPLAY:round-evidence>>>
STATS_TS_DEF='def stats_ts: [ .comments[]? | (.body // "") as $b
  | if ($b | startswith("<!-- agent-summary -->"))
    then [ $b | scan("<!-- agent-event kind=stats ts=([^ ]+) -->")[0] ]
    elif ($b | test("Agent run stats")) then [ .createdAt ]
    else [] end | .[] ];'
# COMMENT TRUST (homelab#3203's predicate, applied to the ARBITRATE selects below). Most claim
# repos are PUBLIC, so anyone can post a comment that starts `ARBITRATE`; counted, it moves the
# arbitration fingerprint ($arb_ts) or the re-run directive ($dir) and buys an extra round. An
# ARBITRATE comment counts only from a GitHub App (user.type Bot: our own loop identities, the only
# Apps installed) or a repo OWNER/MEMBER/COLLABORATOR — the same predicate as the launcher's
# prefetch (agent-session.sh `comment-trust` block). `gh pr/issue view --json comments` carries
# `authorAssociation` but no author type, and our App identities read CONTRIBUTOR/NONE, so
# arb_trust_enrich lazily joins the REST `user.type` (by node id) onto exactly the ARBITRATE comments
# the association alone does not trust — no extra read on a PR without one. An unreadable REST read
# fails CLOSED (only association-trusted ARBITRATE counts) with a WARN.
TRUST_DEF='def trusted: ((.user.type // "") == "Bot") or ((.authorAssociation // .author_association // "") | IN("OWNER","MEMBER","COLLABORATOR"));'
arb_trust_enrich() {   # <slug> <number> <json with .comments> → the same json, REST user.type joined in
  local need raw m
  need="$(printf '%s' "$3" | jq -r "${TRUST_DEF}"'any(.comments[]?; ((.body // "") | startswith("ARBITRATE")) and (trusted | not))' 2>/dev/null)" || need=''
  [ "$need" = true ] || { printf '%s' "$3"; return 0; }
  m=''
  if raw="$(gh api "repos/$1/issues/$2/comments" --paginate 2>/dev/null)"; then
    m="$(printf '%s' "$raw" | jq -cs '[ add // [] | .[] | select((.node_id // "") != "") | {key: .node_id, value: (.user.type // "")} ] | from_entries' 2>/dev/null)" || m=''
  fi
  if [ -z "$m" ]; then
    echo "  WARN: comment trust: REST comments of ${1}#${2} unreadable — ARBITRATE from non-collaborators ignored this tick (homelab#3203)" >&2
    m='{}'
  fi
  printf '%s' "$3" | jq -c --argjson m "$m" '.comments |= map((.id // "" | tostring) as $i | if ($m[$i] // "") != "" then .user.type = $m[$i] else . end)'
}
# FU-147 (homelab#868): the re-label must not fire over a NEWER arbitration ruling. The 12:18
# re-fire on PR#862 re-read "stats without commits" minutes after the 12:15 arbitration had
# already ruled that same round a strike — the predicate had no notion of an arbitration event
# newer than the evidence it was built on. So the no-op predicate now also requires that the
# newest no-op stats marker POST-DATES the newest arbitration event (an "ARBITRATE" comment or
# machine event). An arbitration event newer than the stats marker means the ruling already covered
# this round; re-labelling would re-dispatch the same escalation the ruling just resolved.
NOOP_ROUND_JQ="${STATS_TS_DEF}${TRUST_DEF}"'
  ([.commits[]? | select((.messageHeadline // "" | startswith("Merge branch")) | not) | .committedDate] | max // "") as $head
  | ([ stats_ts[] | select($head == "" or . > $head) ] | length) as $after
  | ([ .comments[]? | select((.body // "") | startswith("ARBITRATE")) | select(trusted) | .createdAt ] + [ .comments[]? | select((.body // "") | startswith("<!-- agent-summary -->")) | (.body | [scan("kind=arbitrate ts=([^ >]+)")][] | .[0] // empty) ] | map(select(. != "")) | max // "") as $arb_ts
  | ([ stats_ts[] | select($head == "" or . > $head) ] | max // "") as $newest_noop_ts
  | if $after >= 2 and ($arb_ts == "" or $newest_noop_ts > $arb_ts) then "1" else "" end'
# <<<REPLAY:round-evidence<<<
# ── NO-OP AFTER A DIRECTIVE: RE-RUN, DON'T RE-RULE (Goal #1906 pin 3, homelab#1910) ─────────────
# Read ONLY once NOOP_ROUND_JQ above said "the last completed round pushed nothing". Most no-op
# rulings (14 of 20 in retro r5) were "the directive stands unchanged — re-dispatch": a session
# spent to restate a directive already on the thread. So the FIRST no-op after an `ARBITRATE`
# directive is re-run by the LAUNCHER at the same round (the prefetch bundle already hands the
# directive to the ride, homelab#1205); only what the re-run cannot answer reaches arbitrate.
#   directive = the newest top-level comment matching `^ARBITRATE\b` on the PR OR its issue — the
#               launcher prefetch's own selector (the #1467 marker contract); the scan's escalation
#               lines live inside the agent-summary comment and never match.
#   rerun     ⇔ a directive exists ∧ exactly ONE completed round post-dates it (the no-op is the
#               first after it) ∧ no `kind=noop-rerun` event post-dates it (one re-run per directive).
#   otherwise → arbitrate, exactly as before: no directive (a ruling is genuinely needed), ≥2 rounds
#               since it (the re-run's own stats marker is what makes the next no-op the second),
#               or a re-run already spent that completed no round.
# The round is the PR's completed-round count — the no-op round's own number under the brief's
# dispatch numbering — so the re-run lands on the same pod-name key (agent-<project>-<task>-r<k>).
# An unreadable issue read degrades to PR-side directives only (worst case: today's arbitrate).
# >>>REPLAY:noop-rerun-predicate>>>
NOOP_RERUN_JQ="${STATS_TS_DEF}${TRUST_DEF}"'
  ([ (.comments[]?), ($ic[]?) | select((.body // "") | test("^ARBITRATE\\b")) | select(trusted) | .createdAt ] | max // "") as $dir
  | ([ .comments[]? | select((.body // "") | startswith("<!-- agent-summary -->"))
       | (.body | [scan("kind=noop-rerun ts=([^ >]+)")][] | .[0]) ] | max // "") as $rr
  | ([ stats_ts[] | select($dir != "" and . > $dir) ] | length) as $after
  | if $dir == "" then "arbitrate|no ARBITRATE directive on the PR or its issue"
    elif $after != 1 then "arbitrate|\($after) completed rounds since the directive at \($dir)"
    elif $rr != "" and $rr > $dir then "arbitrate|the launcher re-run of the directive at \($dir) (\($rr)) completed no round"
    else "rerun|\([ stats_ts[] ] | length)" end'
noop_rerun_check() {   # <slug> <pr-probe-json> <issue-or-empty> → "rerun|<round>" | "arbitrate|<reason>"
  local ic='[]' v
  if [ -n "${3:-}" ]; then
    ic="$(gh issue view "$3" --repo "$1" --json comments 2>/dev/null | jq -c '.comments' 2>/dev/null)" || ic=''
    if ! jq -e 'type == "array"' >/dev/null 2>&1 <<<"${ic:-null}"; then
      echo "  WARN: noop-rerun: comments of ${1}#${3} unreadable — PR-side directives only (homelab#1910)" >&2
      ic='[]'
    fi
    ic="$(arb_trust_enrich "$1" "$3" "{\"comments\":${ic}}" | jq -c '.comments' 2>/dev/null)" || ic='[]'
    [ -n "$ic" ] || ic='[]'
  fi
  v="$(printf '%s' "$2" | jq -r --argjson ic "$ic" "$NOOP_RERUN_JQ" 2>/dev/null)" || v=''
  case "$v" in rerun\|[0-9]*|arbitrate\|*) printf '%s\n' "$v" ;; *) printf 'arbitrate|noop-rerun predicate unreadable\n' ;; esac
}
# The unit: `noop-rerun|<repo>|pr-<n>` + what the launcher call needs, nothing more (ADR-094 — the
# scan supplies repo/PR/branch/round/class; model, rail, key and Base stay the launcher's). The
# recipe is the brief's mapping: the issue's `task/<c>` label → `.agents/<c>.yaml`, none → fix.
# Executed by the deterministic pass (the noop-rerun-exec block, before the unit walk), never by a coordinator session.
noop_rerun_emit() {   # <repo> <slug> <pr> <issue-or-empty> <round> <branch>
  local key="pr-$3" cls="fix"
  if [ -n "${4:-}" ]; then
    key="issue-$4"
    cls="$(printf '%s' "${openall:-null}" | jq -r --argjson n "$4" '[.[]? | select(.number == $n) | .labels[]?.name | select(startswith("task/")) | ltrimstr("task/")] | first // "fix"' 2>/dev/null)" || cls="fix"
    case "$cls" in ''|*[!a-z0-9-]*) cls="fix" ;; esac
  fi
  noop_units="${noop_units:-}noop-rerun|$1|pr-$3|$2|${key}|$5|$6|${cls}\n"
  items="${items:-}[$1] PR #$3 — noop-rerun (first no-op after an ARBITRATE directive: the launcher re-runs round $5 on $6, no coordinator session — homelab#1910)\n"
  item_class_push "$1" "pr-$3" "riding" "machine"
}
# <<<REPLAY:noop-rerun-predicate<<<
REPO_PR_CAP="${REPO_PR_CAP:-3}"
# FU-199 / #1240 CAP SPLIT: codeowner-parked PRs (bot-approved ∧ REVIEW_REQUIRED) count
# against their own larger bound so parked nits never freeze the dispatch lane.
REPO_BLOCKPARK_CAP="${REPO_BLOCKPARK_CAP:-10}"

# ── PR STATE FINGERPRINT (homelab#198) ────────────────────────────────────────────────────────
# The arbitrate, ci-red and merge-conflict (homelab#595) DISPATCH legs are level-triggered off a
# label / a red rollup, so they re-emit their unit every scan for as long as that condition holds
# — existence, not currency.
# Live 2026-08-09 (oracle-fleet PR#234): five coordinator rides in ~30 minutes against BYTE-
# IDENTICAL state (same head, same red `e2e`, same stale CHANGES_REQUESTED, a `gh run rerun` 403),
# each correctly ruling "no change, escalation stands" and exiting. The anomaly breaker latched
# `agent/error` on the 4th — correctly, but a belt is not a guard: four opus rides had already
# been spent to conclude nothing.
#
# So the emission gains CURRENCY, keyed on a fingerprint of the state a ride would actually read:
#   head sha | reviewDecision | every check's conclusion | newest verdict's submittedAt
# Nothing else — a comment (including OUR marker and the coordinator's own ruling prose) must not
# move the hash, or the debounce disarms itself on the very ride it is debouncing. In-flight checks
# normalize to PENDING so a re-run reads as one state change, not one per polled sample.
#
# The marker is a `state-fp:<hash>` line in a PR comment, written at DISPATCH time by the block at
# the bottom of this script — deliberately NOT at emission time. The scan emits many units and
# dispatches exactly ONE (the priority loop): marking at emission would silently retire an
# arbitrate unit that lost the race to a higher-priority clause and never rode at all.
# FAIL-OPEN throughout, matching this file's guarded-probe posture: an unreadable probe or a
# missing hasher yields an empty fingerprint, which can never equal a recorded one, so the clause
# behaves exactly as it did before this guard existed. The breaker stays as the backstop for
# fingerprint BUGS (a hash that moves on its own re-arms the churn this guard removes).
# The five blocks below carry `>>>REPLAY:<name>>>>` sentinels: agents/state-fp-replay.sh EXTRACTS
# and executes them against fixtures (homelab#201, the rail-degrade-replay pattern) rather than
# transcribing them, so the pin cannot drift from this code. Moving a block is fine; dropping a
# sentinel is not — the harness exits 3 and says which one it could not find.
# >>>REPLAY:state-fp-jq>>>
STATE_FP_JQ='[ "head=" + (.headRefOid // "")
  , "review=" + (.reviewDecision // "NONE")
  , "checks=" + ([ .statusCheckRollup[]?
                   | ((.name // .context // "?") + "="
                      + (((.conclusion // .state) // "") | if . == "" then "PENDING" else . end)) ]
                 | sort | join(","))
  , "verdict=" + ([ .reviews[]? | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED")
                    | .submittedAt ] | max // "")
  ] | join("|")'
# ci-red clause fingerprint (homelab#1108): same as STATE_FP_JQ but folds each check's startedAt
# into the checks line, so a CI rerun (same head_sha, new startedAt) changes the hash and the
# debounce releases. Deliberately NOT used by arbitrate — per-check churn was re-arming arbitrate
# as noise (homelab#1011); the two clauses want different sensitivity, which is itself the finding.
STATE_FP_JQ_CIRED='[ "head=" + (.headRefOid // "")
  , "review=" + (.reviewDecision // "NONE")
  , "checks=" + ([ .statusCheckRollup[]?
                   | ((.name // .context // "?") + "="
                      + (((.conclusion // .state) // "") | if . == "" then "PENDING" else . end)
                      + "@" + (.startedAt // "")) ]
                 | sort | join(","))
  , "verdict=" + ([ .reviews[]? | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED")
                    | .submittedAt ] | max // "")
  ] | join("|")'
# unarmed-major clause fingerprint (homelab#2066, narrowed after #2100): what a ride would DECIDE on,
# never what merely moved. Three differences from STATE_FP_JQ:
#   content= replaces head=. An un-armed major waiting on upstream is rebased by Renovate onto
#     every moved master (#2100: five force-pushes in ~30 h, four with byte-identical deno.json +
#     deno.lock), and every new head oid bought a ride that re-ruled the same ADR-143 red — seven
#     rides, one decision. `contentId` is the changed files' blob ids at head (the clause's
#     `pulls/<n>/files` probe); a push that changes what the PR changes moves it, a rebase does not.
#     No contentId (probe unreadable) → falls back to head=, the pre-#2100 behaviour.
#   checks= folds only the entries that have SETTLED on a non-passing conclusion: passing ones
#     (SUCCESS/SKIPPED/NEUTRAL) are dropped, and so is every entry still in flight (no conclusion
#     yet, PENDING, EXPECTED — the settling hold's own in-flight set). A flip is settled-to-settled
#     and still moves the hash either way (the entry appears or leaves); a green sentinel posting
#     on a fresh head does not — #2100's 7th ride was `management-sentinel` arriving SUCCESS
#     minutes after the 6th ride's dispatch, with nothing to decide. A check that merely goes in
#     flight and comes back does not either: green → pending → green hashes identically at all
#     three points, so a re-run (a push, a rebase, an updater master-merge) costs no ride on the
#     way in and none on the way out. A re-run that settles somewhere else moves the hash when it
#     settles, which is the only point at which there is something to rule on. A RED entry going
#     in flight DOES leave the line (red → pending reads as the red clearing), so the fold alone
#     is not the whole contract: the caller holds on `pr_rollup_settling` (below) before it
#     compares, and the fingerprint is only ever judged against a settled rollup.
#   `@startedAt` rides only on a non-passing `management-sentinel`: `mgmt_post_status` is an
#     unconditional POST, so a re-judge on the same head (same FAILURE, new engine revision, fresh
#     position lines for the lens) moves only its startedAt. Every other entry keeps name=state —
#     third-party heartbeat re-posts must not re-arm (`iac-sentinel` re-posts on every open head
#     every ~4 min, 30 posts in 2 h on PR #2047; the #2065 all-startedAt fold bought a ride per beat).
# Statuses arrive as {context,state,startedAt} and check-runs as {name,conclusion,startedAt}; the
# fold reads both shapes. Sibling #1939 (assembly-cr over-sensitivity) rides STATE_FP_JQ_ARBITRATE.
STATE_FP_JQ_UNARMED='[ (if ((.contentId // "") != "") then "content=" + .contentId else "head=" + (.headRefOid // "") end)
  , "review=" + (.reviewDecision // "NONE")
  , "checks=" + ([ .statusCheckRollup[]?
                   | ((.name // .context // "?") as $n
                      | (((.conclusion // .state) // "") | if . == "" then "PENDING" else . end) as $s
                      | select(($s == "PENDING" or $s == "EXPECTED") | not)
                      | select(($s == "SUCCESS" or $s == "SKIPPED" or $s == "NEUTRAL") | not)
                      | $n + "=" + $s
                        + (if $n == "management-sentinel" then "@" + (.startedAt // "") else "" end)) ]
                 | sort | join(","))
  , "verdict=" + ([ .reviews[]? | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED")
                    | .submittedAt ] | max // "")
  ] | join("|")'
# arbitrate (+ assembly-cr, homelab#1939) clause fingerprint (homelab#1011): narrower than STATE_FP_JQ — drops per-check
# conclusions (PR#1003's mover — checks completing one at a time inside a rollup are not
# arbitration-relevant) and narrows head= to the newest NON-merge commit (PR#1030's mover —
# the updater merging master rewrites head unconditionally, reusing the NOOP_ROUND_JQ idiom).
STATE_FP_JQ_ARBITRATE='[ "head=" + ([ .commits[]? | select((.messageHeadline // "" | startswith("Merge branch")) | not) | .oid ] | last // "")
  , "review=" + (.reviewDecision // "NONE")
  , "verdict=" + ([ .reviews[]? | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED")
                    | .submittedAt ] | max // "")
  ] | join("|")'
# goal-checkpoint-b clause fingerprint: the assembly PR's IDENTITY and nothing else. Trigger (b)
# exists to get the assembly PR opened, so one ride per assembly PR is the whole budget: once it
# is open a checkpoint has nothing left to rule on it (it cannot push to the protected `goal/**`
# head; a CHANGES_REQUESTED is the `assembly-cr` trigger's, with its own fingerprint). Every other
# input the wider folds carry — verdicts, `reviewDecision`, content, checks — is subtracted, so
# nothing that happens ON the PR moves the hash. `number` is the probed PR's own number, supplied
# by pr_state_fp_pair; the clause only ever probes an OPEN PR, so "open" is the caller's selection
# rather than a hashed field. The hold therefore releases exactly when that PR closes (no open
# assembly PR is left to probe) or is replaced (another PR number, which carries no marker).
STATE_FP_JQ_IDENTITY='"pr=" + (.number | tostring)'
# assembly-ci-red clause fingerprint: ONE red state of an assembly PR — the head sha and the
# check-runs that have SETTLED red on it, each with its startedAt. "Red" is the ci-red clause's own
# predicate (`.conclusion` FAILURE / TIMED_OUT), so the fold and the clause that summons it can
# never disagree on what is red — and a commit STATUS never enters it: statuses carry `.state`, not
# `.conclusion`, which is what keeps the heartbeat re-posts (`iac-sentinel`, `management-sentinel`
# — the #2065 ride-per-beat class) out of a fold that reads startedAt. For a check-run, startedAt
# is the run attempt: a re-run that settles red AGAIN is a new state and buys a ride (the #1108
# semantic — the play re-runs an environmental red once and needs to see the second red), while an
# in-flight entry has no conclusion and contributes nothing — the caller holds on
# `pr_rollup_settling` before comparing. Review state is deliberately absent: a verdict on the
# assembly PR is `assembly-cr`'s. No settled red → "" → no fingerprint → the caller's report line.
STATE_FP_JQ_ASSEMBLY_RED='([ .statusCheckRollup[]?
    | select(.conclusion == "FAILURE" or .conclusion == "TIMED_OUT")
    | (.name // "?") + "@" + (.startedAt // "") ] | sort) as $red
  | if ($red | length) == 0 then ""
    else "head=" + (.headRefOid // "") + "|red=" + ($red | join(",")) end'
# Newest recorded marker, by comment createdAt — `last` on the raw list would trust gh ordering.
# Supports BOTH old format (state-fp:<hash>) and new format (state-fp:<clause>:<hash>) for backwards compatibility.
STATE_FP_LAST_JQ='([ .comments[]? | select((.body // "") | test("state-fp:([a-z-]+:)?[0-9a-f]{6,64}")) ]
  | sort_by(.createdAt) | last // {})
  | (((.body // "") | scan("state-fp:(?:[a-z-]+:)?([0-9a-f]{6,64})") | .[0]) // "")'

# Clause-scoped state-fp reader: helper to extract clause-scoped state-fp markers.
# Takes a clause name as an argument and returns the hash from state-fp:<clause>:<hash>,
# falling back to state-fp:<hash> (old format) if no clause-scoped marker exists.
# Called from pr_state_fp_pair when a clause is specified.
state_fp_for_clause() {
  local clause="${1:?}" fp_probe="${2:?}"
  local clause_marker hash
  # Try to find clause-scoped marker first: state-fp:<clause>:<hash>
  clause_marker="$(printf '%s' "$fp_probe" | jq -r --arg c "$clause" \
    '([ .comments[]? | select((.body // "") | test("state-fp:" + $c + ":[0-9a-f]{6,64}")) ]
      | sort_by(.createdAt) | last // {})
     | (((.body // "") | scan("state-fp:" + $c + ":([0-9a-f]{6,64})") | .[0]) // "")' 2>/dev/null)" || clause_marker=""
  if [ -n "$clause_marker" ]; then
    printf '%s' "$clause_marker"
    return 0
  fi
  # Fall back to old format: state-fp:<hash> (backwards compatibility)
  hash="$(printf '%s' "$fp_probe" | jq -r \
    '([ .comments[]? | select((.body // "") | test("state-fp:[0-9a-f]{6,64}")) ]
      | sort_by(.createdAt) | last // {})
     | (((.body // "") | [ scan("state-fp:([0-9a-f]{6,64})") ] | last | .[0]) // "")' 2>/dev/null)" || hash=""
  printf '%s' "$hash"
  return 0
}

# Clause-scoped state-fp reader for an ISSUE-shaped clause (homelab#2565). `state_fp_for_clause`
# reads a PR VIEW (`.comments[]`); the goal lane holds the goal issue's comments as a BARE array
# (agents/goal-findings.sh `_gf_comments` flattens the slurped pages), so it cannot be handed to
# that reader. Deliberately NO legacy `state-fp:<hash>` fallback: this clause's surface is new, so
# there is no pre-clause-scoped marker to stay compatible with, and a bare marker some other
# clause wrote on the same issue must never arm — or hold — this one. Always exits 0: an
# unreadable payload yields "", which can never equal a fingerprint, so the clause behaves exactly
# as it did before the guard existed (the state-fp idiom's own fail-open direction).
issue_state_fp_for_clause() {   # $1 clause, $2 comments json (bare array)
  printf '%s' "${2:-[]}" | jq -r --arg c "${1:?}" \
    '([ .[]? | select((.body // "") | test("state-fp:" + $c + ":[0-9a-f]{6,64}")) ]
      | sort_by(.createdAt) | last // {})
     | (((.body // "") | scan("state-fp:" + $c + ":([0-9a-f]{6,64})") | .[0]) // "")' 2>/dev/null || true
  return 0
}

# pr_rollup_settling <pr view json> → the number of in-flight rollup entries YOUNGER than
# UM_SETTLE_S (0 when none, or when the payload is unreadable). The settling predicate of the
# clause that rides STATE_FP_JQ_UNARMED — `unarmed-major` (#2100) — and the other half of that
# fold's contract: the fold ignores an in-flight entry,
# so a re-run over a GREEN state hashes the same throughout, but over a RED state the settled
# entry leaves `checks=` while the re-run is in flight and returns when it settles red again.
# The caller holds while this is non-zero, so neither edge buys a ride; the fingerprint is compared
# only against a settled rollup. In flight = no conclusion, PENDING or EXPECTED (the set the fold
# drops). Age is the entry's startedAt, else the newest commit's date; an entry whose age cannot
# be read counts as settling (the `fromdateiso8601? // null` → recent idiom — holding is the safe
# side). The window is the wedge bound: an entry in flight for longer stops holding, so a wedged
# check never holds a ride that is otherwise owed. Always exits 0 and always prints an integer.
um_now() { date -u +%s; }   # replay seam: the wall clock
pr_rollup_settling() {
  local n
  n="$(printf '%s' "${1:-null}" | jq -r --argjson now "$(um_now)" --argjson win "${UM_SETTLE_S:-1800}" '
      ([ .commits[]? | .committedDate // empty ] | max // "") as $hc
      | [ .statusCheckRollup[]?
          | select((((.conclusion // .state) // "") | . == "" or . == "PENDING" or . == "EXPECTED"))
          | ((.startedAt // "") | if . == "" or startswith("0001-") then $hc else . end)
          | (fromdateiso8601? // null)
          | select(. == null or $now - . < $win) ] | length' 2>/dev/null)" || n=0
  case "$n" in ''|*[!0-9]*) n=0 ;; esac
  printf '%s\n' "$n"
  return 0
}

# pr_reviewable_again <pr-view-json> → "held" | "held-body" | "" — THE scan's `reviewable_again`
# predicate (homelab#975; the body-edit leg homelab#2168), the same one review-reflex.sh uses: the
# newest NON-MERGE commit ("held"), or else the body's lastEditedAt ("held-body", merged into the
# JSON by the caller from pr_last_edited_merge), is newer than the newest APPROVED/CHANGES_REQUESTED
# review. "" = nothing newer than the verdict, or an unreadable probe (fail-safe: the caller treats
# the PR as not reviewable again). Two readers, one definition: the changes-requested hold
# ("re-review pending") and the merge-conflict clause's admission of a CHANGES_REQUESTED PR whose
# round is already pushed (the homelab#3841/#4382 deadlock: DIRTY → no CI → no re-review).
pr_reviewable_again() {
  printf '%s' "${1:-}" | jq -r '
    def newest_review_at:
      ([ .reviews[]? | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED") | .submittedAt ] | max) // "";
    def is_merge:
      (.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "));
    def newest_commit_at:
      ([ .commits[]? | select(is_merge | not) | .committedDate ] | max) // "";
    if (newest_commit_at != "" and newest_commit_at > newest_review_at) then "held"
    elif ((.lastEditedAt // "") > newest_review_at) then "held-body"
    else "" end
  ' 2>/dev/null || true
}
# <<<REPLAY:state-fp-jq<<<

# pr_state_fp_pair <slug> <pr> [clause] → "<current>|<recorded>", either side empty when unknown.
# ONE probe answers both halves, so the comparison can never straddle two snapshots of the PR.
# When clause is "ci-red" uses STATE_FP_JQ_CIRED (includes check startedAt — homelab#1108) so a
# CI rerun changes the fingerprint; "arbitrate" uses STATE_FP_JQ_ARBITRATE (drops per-check
# conclusions and narrows head to the newest non-merge commit — homelab#1011; "assembly-cr" too,
# homelab#1939); "unarmed-major"
# uses STATE_FP_JQ_UNARMED (content id for head, SETTLED non-passing
# checks only — an in-flight check contributes nothing — startedAt for a
# non-passing management-sentinel — homelab#2066, #2100); "goal-checkpoint-b" uses
# STATE_FP_JQ_IDENTITY (the PR's number only — homelab#2477); other clauses use STATE_FP_JQ. Always exits 0: under `set -e` a probe failure here must skip the guard, never
# kill the scan.
# >>>REPLAY:state-fp-pair>>>
pr_state_fp_pair() {
  # Declared on their own line, never `local x="$(cmd)"` — that form makes `local` the command
  # whose status is tested, so the `|| fallback` and `set -e` both read the wrong exit code.
  local fp_probe fp_raw fp_prev fp_cur fp_jq pr_json clause fp_files fp_cid
  # Use pre-fetched JSON if provided and valid. When the 4th argument IS provided (even if
  # empty — the hoisted fetch failed), treat it as the probe result rather than falling back
  # to a second fetch (homelab#1211). When it is NOT provided, fetch independently.
  if [ "${4+set}" = "set" ]; then
    pr_json="$4"
    if [ -n "$pr_json" ] && jq -e . >/dev/null 2>&1 <<<"${pr_json:-null}"; then
      fp_probe="$pr_json"
    else
      fp_probe=''
    fi
  else
    fp_probe="$(gh pr view "$2" --repo "$1" \
        --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits 2>/dev/null)" || fp_probe=''
  fi
  if ! jq -e . >/dev/null 2>&1 <<<"${fp_probe:-null}"; then printf '%s|%s\n' '' ''; return 0; fi
  clause="${3:-}"
  case "$clause" in
    ci-red)    fp_jq="$STATE_FP_JQ_CIRED" ;;
    # unarmed-major (homelab#2066, #2100): a sentinel re-judge re-opens the debounce; a Renovate
    # rebase with unchanged content, a heartbeat re-post, a green check arriving or a check that
    # is merely in flight does not.
    # The CI re-run a rebase starts is inert in the fold only over a green state; the caller
    # holds on `pr_rollup_settling` before comparing, which is what covers a red one.
    unarmed-major)
      fp_jq="$STATE_FP_JQ_UNARMED"
      # the content id (#2100) — probed HERE, so the clause and the dispatch-marker site (which
      # calls this without a pre-fetched probe) hash the same thing. Changed files' blob ids at
      # head; unreadable or any blob id missing → no contentId → head= (the old behaviour).
      fp_files="$(gh api "repos/${1}/pulls/${2}/files" --paginate 2>/dev/null)" || fp_files=''
      fp_cid="$(printf '%s' "$fp_files" | jq -rs 'add // [] | if length == 0 or any(.[]; (.sha // "") == "") then "" else ([ .[] | .filename + "@" + .sha + "@" + (.status // "") ] | sort | join(",")) end' 2>/dev/null)" || fp_cid=''
      if [ -n "$fp_cid" ]; then
        fp_raw="$(printf '%s' "$fp_probe" | jq -c --arg c "$fp_cid" '. + {contentId: $c}' 2>/dev/null)" && fp_probe="$fp_raw"
      fi
      ;;
    # assembly-cr (homelab#1939) shares arbitrate's fold: the condition is a stale
    # CHANGES_REQUESTED, so only a verdict, a reviewDecision flip or a non-merge push may re-arm
    # it. The assembly PR is BEHIND by construction (#1935), so every updater master-merge moved
    # the generic head= and re-ran CI (per-check flips) — a ride per merge that ruled nothing.
    arbitrate|assembly-cr) fp_jq="$STATE_FP_JQ_ARBITRATE" ;;
    # goal-checkpoint-b (homelab#2477): the PR's identity only. The number is the one this probe
    # was asked for, added HERE so the clause and the dispatch-marker site hash the same thing.
    goal-checkpoint-b)
      fp_jq="$STATE_FP_JQ_IDENTITY"
      fp_raw="$(printf '%s' "$fp_probe" | jq -c --arg n "$2" '. + {number: ($n | tonumber)}' 2>/dev/null)" && fp_probe="$fp_raw"
      ;;
    # assembly-ci-red: head sha + the settled-red check-runs (name@startedAt) and nothing else.
    assembly-ci-red) fp_jq="$STATE_FP_JQ_ASSEMBLY_RED" ;;
    *)         fp_jq="$STATE_FP_JQ" ;;
  esac
  fp_raw="$(printf '%s' "$fp_probe" | jq -r "$fp_jq" 2>/dev/null)" || fp_raw=''
  # Clause-scoped state-fp read: if a clause is provided, use the clause-scoped reader
  if [ -n "$clause" ]; then
    fp_prev="$(state_fp_for_clause "$clause" "$fp_probe")" || fp_prev=''
  else
    fp_prev="$(printf '%s' "$fp_probe" | jq -r "$STATE_FP_LAST_JQ" 2>/dev/null)" || fp_prev=''
  fi
  fp_cur=''
  # `sha256sum` is coreutils, which this script already requires (`date -u -d`), but a missing
  # hasher must degrade to "no fingerprint" rather than abort the stack's whole scan.
  [ -n "$fp_raw" ] && fp_cur="$(printf '%s' "$fp_raw" | sha256sum 2>/dev/null | cut -c1-12)"
  case "$fp_cur" in *[!0-9a-f]*|'') fp_cur='';; esac
  printf '%s|%s\n' "$fp_cur" "$fp_prev"
  return 0
}
# <<<REPLAY:state-fp-pair<<<

# ── BLOCKED-ON PREDICATE (homelab#1188) ────────────────────────────────────────────────────────
# A terminal ruling may record what it waits on via a `blocked-on:` marker on its own LINE (like
# every other marker in this lane — `ci-cause:`, `AGENT_STRIKE:`, `AGENT_INFEASIBLE:`, `state-fp:`).
# The scan suppresses re-dispatch while that predicate holds.
#
# Grammar: `blocked-on: <kind>=<ref>` with `kind ∈ {human, issue, pr}`.
#   - `blocked-on: human`              → waiting on a human (no new review/comment since marker)
#   - `blocked-on: issue=<number>`     → waiting on issue #number to close
#   - `blocked-on: pr=<number>`        → waiting on PR #number to merge/close
#
# The marker is read from the PR's comments (newest by createdAt). While the marker is present
# AND its named blocker is still unresolved, the clause reports instead of dispatching — the same
# report-vs-dispatch shape the `state-fp:` debounce already has.
#
# ONE GRAMMAR, ONE READER (homelab#1566). The suppression predicate here and the arbitrate
# ordinary-path belt both read the marker through `blocked_on_kind` below — never a second regex.
# The anchor is the START OF A LINE, not the start of the comment: a ruling is a human-readable
# document with a heading, and every sibling marker it embeds is line-anchored, so a comment-start
# anchor silently disarmed the hold whenever the marker sat under a heading (live on PR #1542).
#
# >>>REPLAY:blocked-on-jq>>>
# The ONE marker grammar: given a comment body, yield the marker kind (`human` / `issue=<n>` /
# `pr=<n>`) or the empty string. Line-anchored; a blockquote (`> blocked-on: …`) or a mid-sentence
# mention does not match, so talking ABOUT a past ruling latches nothing (IL-T26).
BLOCKED_ON_DEF='def blocked_on_kind: [ split("\n")[] | select(startswith("blocked-on: ")) ] | last // "" | if test("^blocked-on: (human|issue=[0-9]+|pr=[0-9]+)") then (capture("^blocked-on: (?<kind>human|issue=[0-9]+|pr=[0-9]+)") | .kind) else "" end;'
# Extract the newest blocked-on marker from PR comments (line-anchored, via blocked_on_kind).
BLOCKED_ON_JQ="$BLOCKED_ON_DEF"'([ .comments[]? | select((.body // "") | blocked_on_kind != "") ]
  | sort_by(.createdAt) | last // {})
  | ((.body // "") | blocked_on_kind)'
# <<<REPLAY:blocked-on-jq<<<

# pr_blocked_on_check <slug> <pr> [pr_json] → "blocked|<reason>" or "clear".
# ONE probe reads the marker and checks the blocker state. Fail-closed for blocker-state reads
# (homelab#1528): when checking a blocker's resolution (PR/issue state), an unreadable probe is
# treated as blocked, not clear. Missing marker yields "clear" (dispatch proceeds if no block).
# When a 3rd argument (pre-fetched PR JSON) is provided, it is used instead of fetching — the
# caller has already fetched the superset for pr_state_fp_pair (homelab#1211).
# >>>REPLAY:blocked-on-check>>>
pr_blocked_on_check() {
  local slug="${1:?}" pr="${2:?}" pr_json marker kind ref probe rc
  # Use pre-fetched JSON if provided and valid. When the 3rd argument IS provided (even if
  # empty — the hoisted fetch failed), treat it as the probe result rather than falling back
  # to a second fetch (homelab#1211). When it is NOT provided, fetch independently.
  if [ "${3+set}" = "set" ]; then
    pr_json="$3"
    if [ -n "$pr_json" ] && jq -e . >/dev/null 2>&1 <<<"${pr_json:-null}"; then
      probe="$pr_json"
    else
      probe=''
    fi
  else
    probe="$(gh pr view "$pr" --repo "$slug" --json comments,reviews 2>/dev/null)" || probe=''
  fi
  if ! jq -e . >/dev/null 2>&1 <<<"${probe:-null}"; then printf 'clear\n'; return 0; fi
  marker="$(printf '%s' "$probe" | jq -r "$BLOCKED_ON_JQ" 2>/dev/null)" || marker=''
  [ -n "$marker" ] || { printf 'clear\n'; return 0; }
  kind="${marker%%=*}"
  ref="${marker#*=}"
  # If ref equals kind (no '=' separator), it's a bare kind like "human"
  [ "$ref" = "$marker" ] && ref=""
  case "$kind" in
    human)
      # Check if there's been any human review or comment since the marker was written.
      # Read the marker's timestamp and compare against the newest review/comment.
      # `gh pr view --json comments,reviews` populates ONLY `.author.login` on comment/review
      # authors — there is no `.author.is_bot` here (that exists on issue/PR-LEVEL author objects,
      # which is what lines 1662/1672 read). And WORKER_AUTHOR's default is the `app/`-prefixed
      # form, which never equals a comment author login. So normalize to the comment-author form
      # and exclude the loop's own identities by login.
      local marker_ts newest_ts wa_login rv_login
      wa_login="${WORKER_AUTHOR:-app/homelab-agents-1234}"; wa_login="${wa_login#app/}"; wa_login="${wa_login%\[bot\]}"
      rv_login="${REVIEWER_AUTHOR:-homelab-reviewer}"; rv_login="${rv_login%\[bot\]}"
      marker_ts="$(printf '%s' "$probe" | jq -r "$BLOCKED_ON_DEF"'[.comments[]? | select((.body // "") | blocked_on_kind == "human") | .createdAt] | max // ""' 2>/dev/null)" || marker_ts=''
      [ -n "$marker_ts" ] || { printf 'clear\n'; return 0; }
      # A HUMAN review or a HUMAN non-marker comment clears the block — the README's own
      # Resolution rule. Reviews carry `submittedAt`, comments `createdAt`; an entry with no
      # resolvable author does not count as human engagement.
      newest_ts="$(printf '%s' "$probe" | jq -r --arg wa "$wa_login" --arg rv "$rv_login" "$BLOCKED_ON_DEF"'
        [ (.comments[]? | select(((.body // "") | blocked_on_kind == "human") | not)
                        | select((.author.login // "") != "" and (.author.login != $wa) and (.author.login != $rv))
                        | .createdAt),
          (.reviews[]?  | select((.author.login // "") != "" and (.author.login != $wa) and (.author.login != $rv))
                        | .submittedAt) ]
        | map(select(. != null)) | max // ""' 2>/dev/null)" || newest_ts=''
      # If there's a non-marker entry newer than the marker, a human has engaged
      if [ -n "$newest_ts" ] && [[ "$newest_ts" > "$marker_ts" ]] 2>/dev/null; then
        printf 'clear\n'
      else
        printf 'blocked|human\n'
      fi
      return 0
      ;;
    issue)
      # Check if the issue is still open. Fail-closed on transient read failure (homelab#1528).
      local state
      state="$(gh issue view "$ref" --repo "$slug" --json state --jq '.state' 2>/dev/null)" || state=''
      case "$state" in
        OPEN) printf 'blocked|issue=%s\n' "$ref";;
        '')   printf 'blocked|issue=%s\n' "$ref";;
        *)    printf 'clear\n';;
      esac
      return 0
      ;;
    pr)
      # Check if the PR is still open. Fail-closed on transient read failure (homelab#1528).
      local pr_state
      pr_state="$(gh pr view "$ref" --repo "$slug" --json state --jq '.state' 2>/dev/null)" || pr_state=''
      case "$pr_state" in
        OPEN) printf 'blocked|pr=%s\n' "$ref";;
        '')   printf 'blocked|pr=%s\n' "$ref";;
        *)    printf 'clear\n';;
      esac
      return 0
      ;;
    *)
      printf 'clear\n'
      return 0
      ;;
  esac
}
# <<<REPLAY:blocked-on-check<<<

# ── THE ONE STRONG-LINK PREDICATE (ADR-122 one-parser rule) ────────────────────────────────────
# A PR IMPLEMENTS issue #N iff its body carries a verb keyword (`implements|closes|fixes|resolves
# #N`) or a line-anchored `Issue: #N` trailer. This is the grammar `finalize` writes and the
# merged-closeout clauses read. `ghit` (the goal-child leg's merged-PR test) and `gref` (its
# open-PR hold) are TWO READERS of this ONE grammar — homelab#1720 found them disagreeing: `ghit`
# demanded a strong link while `gref` accepted a bare `#<n>` substring, so a prose sibling citation
# in an unrelated open PR held a finished goal child open indefinitely. Both now call THIS
# function, so they cannot drift again. `$3` (base) empty = any base; a non-empty base scopes the
# count to PRs whose `baseRefName` equals it (an open PR on master is not live work on a goal
# child by construction).
# >>>REPLAY:strong-link-count>>>
# The predicate itself, in ONE place: a body STRING in, a boolean out. `$n` is the issue number
# (--argjson n). Every reader interpolates THIS string, so the grammar has one home and the
# readers cannot drift: the goal-child pair below applies it to a PR's `.body`, and the C4/C5
# open-PR test (`C4C5_SEL`, plus the IL-T16/IL-T27 belts and the c4c5-derivations report that
# share that test) applies it to each recorded body. homelab#2562 (FU-204) is the same asymmetry
# ruling #1720 made for `gref`: a false HOLD is an indefinite silent stall (fleet#345 — r1 died on
# a rate-limit and assembly PR#346's coverage-map bare mention held the issue out of both the
# stall wake and the review flip), a false RELEASE is at worst one wasted ride, and the launcher
# pre-flight already refuses a dispatch when the issue has an open agent PR.
STRONG_LINK_JQ='((test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($n)\\b"; "i"))
  or (test("(?m)^[ \\t]*issue:[ \\t]*#\($n)\\b"; "i")))'
# strong_link_count <issue-n> <prs-json> [base] → how many PRs strongly link the issue.
strong_link_count() {
  local n="${1:?}" prs="${2:-[]}" base="${3:-}"
  jq -r --argjson n "$n" --arg b "$base" \
    "[.[] | select(\$b == \"\" or .baseRefName == \$b) | select((.body // \"\") | $STRONG_LINK_JQ)] | length" <<<"$prs"
}
# strong_link_pr <issue-n> <prs-json> [base] → the NEWEST strongly-linking PR number, or empty.
strong_link_pr() {
  local n="${1:?}" prs="${2:-[]}" base="${3:-}"
  jq -r --argjson n "$n" --arg b "$base" \
    "[.[] | select(\$b == \"\" or .baseRefName == \$b) | select((.body // \"\") | $STRONG_LINK_JQ) | .number] | sort | last // \"\"" <<<"$prs"
}
# <<<REPLAY:strong-link-count<<<

# homelab#155 belt: how long a phantom `agent/in-progress` (no pod, no PR) must PERSIST before the
# scan reconciles the label itself. One full scan interval is the */30 per-stack coordinate-<stack> cron
# (agents/coordinator/reflexes-argo.yaml); 15 min is that plus margin for cron jitter and the
# doorbell, so the belt can never actuate on the same instant of state it first observed. The
# asymmetry sets the default: a phantom held one extra pass costs 10 minutes, a wrongly cleared
# label costs a duplicate ride on live work.
C4C5_PERSIST_S="${C4C5_PERSIST_S:-900}"

# kubectl for the v2 (C4/C5) predicate — same resolution as agent-session.sh: jail → tofu/kubeconfig;
# in-cluster (the coordinator-reflex CronJob) → the pod ServiceAccount (KUBE empty).
if [ -f "${HERE}/../tofu/kubeconfig" ]; then KUBE="--kubeconfig ${HERE}/../tofu/kubeconfig"; else KUBE=""; fi

KUBECTL="$(command -v kubectl || true)"
[ -n "$KUBECTL" ] || KUBECTL="${HERE}/../.devbox/nix/profile/default/bin/kubectl"

# SESSION-POD JANITOR (2026-07-24 — the 118-pod audit): coordinator item/tick pods and reviewer
# pods are bare `kubectl create` pods (the pod-name idempotency design) — nothing TTLs them, and
# the reviewer launcher's "remove the pod:" line was a manual instruction nobody ran (55+33 in
# agent-coordinator, 30 in oracle-agents). Each scan janitors its OWN namespace: terminal
# session pods >24h (incident-forensics window; transcripts/stats upload in-pod before exit).
# No PVCs on these — clutter, not the scratch-pool hazard — but clutter compounds.
OWN_NS="$(cat /var/run/secrets/kubernetes.io/serviceaccount/namespace 2>/dev/null || true)"
if [ -n "$OWN_NS" ]; then
  for c in $("$KUBECTL" $KUBE -n "$OWN_NS" get pods -o json 2>/dev/null | jq -r --arg now "$(date -u +%s)" '
      .items[]
      | select(.status.phase == "Succeeded" or .status.phase == "Failed")
      | select(.metadata.name | test("^(coordinator|reviewer)-"))
      | select((.metadata.creationTimestamp | fromdateiso8601) < (($now | tonumber) - 86400))
      | .metadata.name' 2>/dev/null); do
    echo "janitor: deleting terminal session pod ${OWN_NS}/${c} (>24h; transcripts are in S3)"
    "$KUBECTL" $KUBE -n "$OWN_NS" delete pod "$c" --ignore-not-found >/dev/null 2>&1 || true
  done
fi

# ── DOORBELL COLLAPSE (ADR-106 (5) — the goal-#278 convoy) ──────────────────────────────────────
# Argo collapses nothing: every /coordinate ring became one `generateName` Workflow queued on the
# `coordinator-scan` mutex, and the goal night turned ~100–150 rings into 56 Pending workflows
# draining serially — a fresh edge queued BEHIND stale wakes (ADR-093 regression; the CronJob era
# collapsed via fixed-name `kubectl create`). The collapse is RECEIVER-side, not Sensor-side:
# a fixed name at the Sensor silently drops any ring that lands while a same-named workflow is
# Running or awaiting TTL — each a lost edge the cron must service, i.e. a defect by 017790c's
# accounting. Instead, at scan start — STRICTLY BEFORE the first GitHub listing — this scan
# absorbs every PENDING sibling ring in its namespace: any state that caused those rings is by
# definition older than this moment and therefore visible to the re-list that follows; any ring
# arriving AFTER the sweep creates a fresh workflow that survives and runs next. Zero lost edges.
#   - FULL scans only. A unit fast-path scan (SCAN_UNIT set) is NARROWER than a pending full
#     sweep — absorbing one would silently drop work (rule #6).
#   - Name prefix `coordinate` catches the Sensor's `coordinate-`/`coordinate-perstack-` and the
#     per-stack `coordinate-<stack>` cron children; it deliberately misses `switchboard-*`
#     (the ADR-120 global runs — seconds-long resolvers, nothing to absorb), `review-*`,
#     `janitor-*` — those are different functions, not rings.
#   - Fail-open, loudly: an unreadable list or refused delete absorbs nothing and the extra
#     workflow just runs behind the mutex — today's behavior, never a lost edge.
#   - The list is LABEL-SCOPED to non-terminal workflows (`workflows.argoproj.io/completed!=true`
#     — the controller stamps `completed=true` on every Succeeded/Failed/Error workflow; a ring
#     the controller has not touched yet carries no label at all and `!=true` matches it too).
#     An unscoped `get workflows -o json` returns the namespace's whole RETAINED history — in
#     agent-coordinator that is ~1,000 review/respond runs under the 7d TTL, 53 MB of JSON
#     held in a bash variable and then parsed by jq: 450–500 Mi resident, over the switchboard
#     pod's 512 Mi limit. 153 consecutive switchboard runs OOMKilled 2026-09-05/06 on exactly
#     this line, silently (docs/incidents/2026-09-06-switchboard-oom-silent-failures.md). The
#     jq phase filter below stays as the belt — the replay stub drops the selector from its key.
# >>>REPLAY:doorbell-collapse>>>
DOORBELL_WF_SELF="${DOORBELL_WF_SELF:-${HOSTNAME:-}}"
absorb_pending_rings() {
  case "${SCAN_UNIT:-}" in ""|"-") ;; *) return 0;; esac
  [ -n "$SPAWN" ] || return 0
  [ -n "$DOORBELL_WF_SELF" ] || return 0
  local ns raw names n
  ns="${SCAN_PHASE_NS:-}"
  { [ -n "$ns" ] && [ "$ns" != "unknown" ]; } || return 0   # jail/manual run — no workflow world
  if ! raw="$("$KUBECTL" $KUBE -n "$ns" get workflows -l 'workflows.argoproj.io/completed!=true' -o json 2>/dev/null)" \
     || ! jq -e . >/dev/null 2>&1 <<<"${raw:-null}"; then
    echo "doorbell-collapse: workflow list PROBE-FAILED in ${ns} — absorbing nothing (extra wakes just queue)" >&2
    return 0
  fi
  # No .status yet (the controller hasn't touched it) counts as Pending — that is the freshest
  # kind of sibling ring and exactly the one worth absorbing.
  names="$(jq -r --arg self "$DOORBELL_WF_SELF" '.items[]?
      | select((.metadata.name // "") != $self)
      | select((.metadata.name // "") | startswith("coordinate"))
      | select((.status.phase // "Pending") == "Pending")
      | .metadata.name' <<<"$raw" 2>/dev/null)" || names=""
  for n in $names; do
    if "$KUBECTL" $KUBE -n "$ns" delete workflow "$n" --ignore-not-found >/dev/null 2>&1; then
      echo "doorbell-collapse: absorbed pending ring ${ns}/${n} — this scan's re-list covers it"
    else
      echo "doorbell-collapse: could not delete ${ns}/${n} (RBAC?) — it runs behind the mutex instead" >&2
    fi
  done
  return 0
}
# <<<REPLAY:doorbell-collapse<<<
absorb_pending_rings

# ── DISPATCH PHASE TIMINGS — the rows ABOVE the launcher (FU-160 coordinator half, homelab#319) ──
# `agent_run_phase_seconds` (agents/agent-session.sh, homelab#287) opens at `dispatch-gates`, which
# is the moment the LAUNCHER starts. Everything before that stayed archaeology, and it is not
# small: in the reconstructed specimen (docs/spikes/ride-latency-breakdown.md) the dispatch chain
# is 2m16s of an 8m46s ride, its single biggest line 51s of coordinator pod spin-up — the shape
# that presents as "the loop feels slow" and as nothing else. These are the COORDINATOR's
# timestamps, which is exactly why the launcher half could not emit them.
#
#   agent_dispatch_phase_seconds{phase=ring-to-scan|scan}                        ← here
#   agent_dispatch_phase_seconds{phase=coordinator-spinup|coordinator-session}   ← coordinator-session.sh
#
# ITS OWN METRIC NAME, not the launcher's, and the reasons compound:
#   (1) HELP is per metric NAME. A third emitter pushing `agent_run_phase_seconds` with a third
#       HELP string is an exposition-level inconsistency the pushgateway resolves by picking a
#       winner and logging it (prometheus/pushgateway#194) — and the honest text for these rows is
#       not the launcher's ("this ride spent … in one LAUNCHER-owned phase").
#   (2) These rows are per STACK, not per ride. The scan runs BEFORE an item is picked, so there is
#       no (project, issue, round) tuple for it to carry; folding two denominators into one
#       `by (phase)` aggregate yields a fleet p50 that means nothing.
#   (3) AgentRunPhaseSlow's guards do not inherit sensibly — the note beside it in
#       argocd/resources/pushgateway/prometheusrule.yaml says which guard fails how.
#
# GROUPED BY (project, role), `project` = the stack's MAIN repo — the FU-061 convention the
# transcript manifests already use (main repo, never the stack name). One group per stack per
# emitter, overwritten by the next dispatch: the pushgateway serves every pushed group FOREVER, so
# a per-dispatch key would leak one group per ride (the lesson `agent_scan_phase`'s namespace key
# is already carrying). TWO groups, not one, because the scan and coordinator-session.sh are two
# PROCESSES and a POST replaces a metric name within a group — share a group and one of them
# silently deletes the other's rows.
#
# Best-effort throughout, exactly like `scan_phase` above: a metrics sink being down is an
# observability fault and must never defer or fail a dispatch.
# >>>REPLAY:dispatch-phase>>>
DISPATCH_PHASE_PGW="${AGENT_PUSHGATEWAY_URL-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
DISPATCH_PHASE_POD="${SCAN_PHASE_POD:-${HOSTNAME:-}}"
DISPATCH_PHASE_NS="${SCAN_PHASE_NS:-$(cat /var/run/secrets/kubernetes.io/serviceaccount/namespace 2>/dev/null || echo unknown)}"
DISPATCH_PHASE_WAKE=""       # "<source>|<ring-epoch>" — probed at most once per scan (retried while unreadable)
DISPATCH_PHASE_WARNED=""
dp_now() { date -u +%s; }    # replay seam: the wall clock
# replay seam: HOW THIS SCAN WAS WOKEN, read off its own Workflow object rather than plumbed
# through the CronWorkflow spec — that spec lives in agents/coordinator/, which pin-only-lint guards
# and which homelab#309 holds this issue's whole footprint on. `creationTimestamp` is the moment the
# Sensor (or the cron) submitted the Workflow, so the row it feeds includes the `coordinator-scan`
# mutex wait, the schedule, the image pull and container start — all of it, deliberately: that IS
# dispatch latency, whatever caused it. Argo names a single-template Workflow's pod after the
# workflow (`coordinate-perstack-mnhzm`, the spike's specimen), so the pod name is the key; if that
# naming ever changes the read misses, the row is simply absent, and nothing else moves.
#
# THE WAKE SOURCE decides two things (017790c: ALL events have doorbells, cron demoted to failure
# detector — MEASURED, not promised): a cron-submitted Workflow carries the controller's
# `workflows.argoproj.io/cron-workflow` label and its creationTimestamp is a schedule, not a ring,
# so (1) the `ring-to-scan` row is emitted for EDGE wakes only — a row exists ⇔ edge-woken — and
# (2) each dispatch stamps an epoch-valued wake gauge below, TWO metric NAMES rather than one
# `source` label because a pushgateway POST replaces per metric name within a group: one name per
# source is what lets an edge dispatch land without deleting the record of the last cron one.
# `changes()` over an epoch gauge counts dispatches, so "% edge-woken" is a query and a recurring
# cron-woken dispatch is an alert (AgentDispatchCronWoken), not an anecdote.
dp_wake() {   # → "edge|<ring-epoch>" | "cron|" | "" (unreadable — the caller retries next dispatch)
  local raw cron ts
  [ -n "$DISPATCH_PHASE_POD" ] || return 0
  raw="$("$KUBECTL" $KUBE -n "$DISPATCH_PHASE_NS" get workflow "$DISPATCH_PHASE_POD" -o json 2>/dev/null)" || return 0
  jq -e . >/dev/null 2>&1 <<<"${raw:-null}" || return 0
  cron="$(jq -r '.metadata.labels["workflows.argoproj.io/cron-workflow"] // ""' <<<"$raw" 2>/dev/null)" || cron=""
  if [ -n "$cron" ]; then printf 'cron|'; return 0; fi
  ts="$(jq -r '(.metadata.creationTimestamp // "") | select(. != "") | fromdateiso8601' <<<"$raw" 2>/dev/null)" || ts=""
  printf 'edge|%s' "$ts"
}
# TWO marks, and conflating them is the bug this comment exists to prevent. `SECONDS` is bash's own
# count since this shell started, so T0 is the SCRIPT's start rather than this line — the janitor
# and the guarded-set read above are part of the deterministic pass and belong inside the number.
# T0 is the RIGHT edge of the ring row and never moves; MARK is the left edge of the open `scan`
# segment and moves at every dispatch (see below).
DISPATCH_PHASE_T0="$(( $(dp_now) - SECONDS ))"
DISPATCH_PHASE_MARK="$DISPATCH_PHASE_T0"
dispatch_phase() {   # $1 = the stack's MAIN repo — publish the scan-side rows, at a dispatch
                     # $2 = clause (queued-dispatch / changes-requested / ci-red / …) — keys the per-clause wake series (homelab#459)
                     # $3 = unit class, BARE (`fix` / `goal` — :1642 defaults it; never `task/fix`) — populated on queued-dispatch/c4c5 only
                     # $4 = the dispatched unit's LANE base (ADR-125) — keys the per-lane wake series; empty = unkeyed (the pre-ADR-125 group)
  local project="${1:-}" clause="${2:-}" ukind="${3:-}" ubase="${4:-}" now ring family="" wake="" cseg="" useg="" bseg=""
  # The scan island's member (Goal #4141): the scan keeps T0 and moves the mark; the body below is the fallback.
  if [ "$(scan_island_impl 2>/dev/null)" = new ]; then
    now="$(dp_now)"
    scan_island_signals dispatch "$project" --scan-start "$DISPATCH_PHASE_T0" --mark "$DISPATCH_PHASE_MARK" \
      --clause "$clause" --unit "$ukind" --base "$ubase" || true
    DISPATCH_PHASE_MARK="$now"
    return 0
  fi
  now="$(dp_now)"
  # The per-clause breakdown (homelab#459 — the FU-168 emitter hunt) rides a SECOND push below
  # whose GROUPING KEY carries the dimensions. It cannot be body labels on any shared-group
  # metric: pushgateway replacement scope is (grouping key, metric name) — a POST replaces every
  # stored sample sharing a metric NAME within the group, irrespective of label values, so two
  # consecutive dispatches with different clauses would evict each other (the PR#1192 round-3
  # arbitration; the same FU-176 semantics iac-lane.md documents). Per-(clause, unit) groups make
  # each series its own group — sticky, so `topk by (clause)` is meaningful over a window.
  # Guard, not ceremony: production values are fixed clause slugs and the bare class, but a path
  # segment must never be empty or carry `/`, so strip to [A-Za-z0-9._-] and drop what's left empty.
  cseg="$(printf '%s' "$clause" | tr -cd 'A-Za-z0-9._-')"
  [ -n "$ukind" ] && useg="$(printf '%s' "$ukind" | tr -cd 'A-Za-z0-9._-')"
  # ADR-125 per-lane famine gauge. The base rides the GROUPING KEY, never a body label, for the
  # same pushgateway reason the two wake metric NAMES exist: a POST replaces every sample sharing
  # a metric name within a group irrespective of label values, so a `base` body label would make a
  # master-lane dispatch EVICT the goal lane's last stamp — and `changes()` over an evicted gauge
  # undercounts exactly the dispatches this alert is built to count. A key segment cannot contain
  # `/`, and a goal lane base is `goal/<n>`: `/` → `-` FIRST, then the same strip as the others, so
  # `goal/278` and `goal-278` are one lane's key only if they were one lane's branch (they are not:
  # `-` is legal in a branch name, but two branches differing solely in `/`-vs-`-` at the same
  # position do not occur in this scheme — `goal/<n>` is minted by the launcher, ADR-102).
  [ -n "$ubase" ] && bseg="$(printf '%s' "$ubase" | tr '/' '-' | tr -cd 'A-Za-z0-9._-')"
  # A scan that dispatches twice (the global instance sweeping two stacks) measures the SECOND
  # dispatch from the first one's end, not from the pod's start — otherwise stack B's `scan` row
  # would carry stack A's whole streamed session. The mark moves whether or not anything is
  # published, so a gateway-less run cannot fold two dispatches into one number.
  local scan=$(( now - DISPATCH_PHASE_MARK )); DISPATCH_PHASE_MARK="$now"
  # No gateway (explicitly disabled) or no project (a caller with nothing to key on) → nothing is
  # published. Never a failure: this is a report, not a gate.
  [ -n "$DISPATCH_PHASE_PGW" ] && [ -n "$project" ] || return 0
  [ -n "$DISPATCH_PHASE_WAKE" ] || DISPATCH_PHASE_WAKE="$(dp_wake)"
  if [ "${DISPATCH_PHASE_WAKE%%|*}" = "edge" ] && [ -n "${DISPATCH_PHASE_WAKE#edge|}" ]; then
    # T0, NOT the moving mark: this row is "how long from the doorbell until the scan pod was
    # running", a property of the POD. Measuring it to the mark instead would make a second
    # dispatch report the ring as having happened one whole session earlier than it did.
    ring=$(( DISPATCH_PHASE_T0 - ${DISPATCH_PHASE_WAKE#edge|} ))
    # A ring AFTER the pod started is a clock disagreement, not a negative duration. Clamp: a
    # gauge that goes negative is the AgentRunNegativeCost class, and it is never informative.
    [ "$ring" -ge 0 ] || ring=0
    family="agent_dispatch_phase_seconds{phase=\"ring-to-scan\"} ${ring}
"
  fi
  # Both rows ride ONE POST, so unlike the launcher's family there is nothing to accumulate — the
  # push that carries `scan` carries `ring-to-scan` beside it or the row does not exist at all.
  # NEWLINE-TERMINATED, and that is not cosmetic: the exposition format is line-oriented and a body
  # whose last sample has no trailing newline is a parse error, so the whole push would 400. The
  # launcher's accumulator gets this for free by appending; a single-shot family has to say it.
  family="${family}agent_dispatch_phase_seconds{phase=\"scan\"} ${scan}
"
  # The 017790c invariant rows (rationale at dp_wake): the wake source of THIS dispatch, as an
  # epoch so `changes()` counts dispatches. An unreadable Workflow (a jail run) stamps neither —
  # absence of both is "not measured", never "edge".
  # ⚠ The JANITOR tick stamps NEITHER (homelab#459, 2026-08-23): it is report-only BY DESIGN — no
  # doorbell exists for "run the periodic janitor", so its cron label is not a missed edge. Before
  # this gate every janitor pass contributed one guaranteed "dead doorbell edge" sample (the cron
  # gauge's own HELP), leaving AgentDispatchCronWoken one tolerated race away from firing on any
  # janitor day. The phase-timing rows above still ship — those ARE meaningful for the janitor.
  if [ "${SCAN_JANITOR:-}" != "1" ]; then
  case "${DISPATCH_PHASE_WAKE%%|*}" in
    edge) wake="# TYPE agent_dispatch_edge_woken_timestamp gauge
# HELP agent_dispatch_edge_woken_timestamp Epoch of this stack's last EDGE-woken dispatch (017790c: changes() over this counts them).
agent_dispatch_edge_woken_timestamp ${now}
" ;;
    cron) wake="# TYPE agent_dispatch_cron_woken_timestamp gauge
# HELP agent_dispatch_cron_woken_timestamp Epoch of this stack's last CRON-woken dispatch — each one is a dead doorbell edge with an id (017790c).
agent_dispatch_cron_woken_timestamp ${now}
" ;;
  esac
  fi
  printf '%s\n%s\n%s%s' \
    "# TYPE agent_dispatch_phase_seconds gauge" \
    "# HELP agent_dispatch_phase_seconds Seconds one dispatch spent in a COORDINATOR-owned phase above the launcher (FU-160)." \
    "$family" \
    "$wake" \
    | curl -fsS --max-time 5 --data-binary @- \
        "${DISPATCH_PHASE_PGW}/metrics/job/agent_dispatch_phase/project/${project}/role/coordinator-scan${bseg:+/base/${bseg}}" >/dev/null 2>&1 \
    || { [ -n "$DISPATCH_PHASE_WARNED" ] \
           || echo "dispatch_phase: pushgateway unreachable (${DISPATCH_PHASE_PGW}) — dispatch unaffected; this scan contributes no agent_dispatch_phase_seconds (a jail run lands here: the ClusterIP does not cross the BGP boundary)" >&2
         DISPATCH_PHASE_WARNED=1; }
  # The per-clause wake series (homelab#459): own metric name, NO body labels — the dimensions
  # live in the grouping key, so each (project, clause, unit) is its own group and pushes never
  # evict a sibling clause's sample. Janitor-exempt exactly like the wake stamps above (report-only
  # by design — its cron label is not a missed edge). Unit segment only where the class is known
  # (queued-dispatch/c4c5; 3-field merge-path units carry none). Failure is already named once by
  # the main push's warn-latch — a second warning per dispatch would be the #103 noise floor.
  if [ -n "$cseg" ] && [ "${SCAN_JANITOR:-}" != "1" ]; then
    local wurl="${DISPATCH_PHASE_PGW}/metrics/job/agent_dispatch_phase/project/${project}/role/coordinator-scan/clause/${cseg}"
    [ -n "$useg" ] && wurl="${wurl}/unit/${useg}"
    [ -n "$bseg" ] && wurl="${wurl}/base/${bseg}"
    printf '%s\n%s\n%s\n' \
      "# TYPE agent_dispatch_wake_clause_timestamp gauge" \
      "# HELP agent_dispatch_wake_clause_timestamp Epoch of this stack's last dispatch for this clause (homelab#459 — clause/unit ride the grouping key, one sticky series per (project, clause, unit))." \
      "agent_dispatch_wake_clause_timestamp ${now}" \
      | curl -fsS --max-time 5 --data-binary @- "$wurl" >/dev/null 2>&1 || true
  fi
  return 0
}
# <<<REPLAY:dispatch-phase<<<

# The ONE source of the stack list (FU-048): cluster `AgentStack` claims first, stacks.json for
# stacks not yet migrated (cluster wins per stack name). PROBE-FIRST (meta-5 principle): a failed
# kubectl read is PROBE-FAILED — warn loudly + fall back to the file, never silently drop a
# migrated stack (migrated entries stay in stacks.json as the belt until the in-cluster reflex
# path is verified reading claims). Cached: one cluster read per scan.
STACKS_CACHE=""
stacks_json() {
  [ -n "$STACKS_CACHE" ] && { printf '%s' "$STACKS_CACHE"; return; }
  local file cluster
  file="$(cat "$STACKS_FILE")"
  if cluster="$($KUBECTL $KUBE get agentstacks.platform.teststuff.net -o json 2>/dev/null)"; then
    STACKS_CACHE="$(jq -n --argjson c "$cluster" --argjson f "$file" '
      (($c.items // []) | map({
        name: .metadata.name,
        repos: [.spec.repos[].name],
        mainRepo: (.spec.mainRepo // "homelab"),
        coordinatorModel: (.spec.coordinatorModel // "sonnet"),
        workerModel: .spec.workerModel,
        workerModelFallbacks: (.spec.workerModelFallbacks // []),
        # FU-080 per-stack autonomy knob: only spawn the LLM coordinator for a stack that opted in
        # (default false). Graduated autonomy — enable a proven stack while newer ones stay off.
        coordinatorEnabled: (.spec.coordinator.enabled // false),
        # ADR-096 P4 per-stack knob (2026-08-03): shadow|authoritative|off; chainless stacks
        # (no workerModel) declare authoritative — the launcher enforces.
        routerMode: (.spec.routerMode // "shadow"),
        modelDeny: (.spec.modelDeny // []),
        # FU-080 cutover: a graduated stack is OWNED by its own per-stack loop (coordinate-<stack>
        # in <stack>-agents + the doorbell edge); the GLOBAL scan skips it below so the two never
        # double-run. Default false — perStack renders the loop, graduated retires the global belt.
        graduated: ((.spec.loop.graduated) // false),
        # repos whose fixer declared docker=true: dispatch their workers with
        # agent-session.sh --docker (kata microVM + dind — the CI-gate runtime choice)
        dockerRepos: [.spec.repos[] | select(.fixer.docker == true) | .name],
        # ADR-094 dispatchability predicate: only repos with a fixer block can run workers —
        # a context-only repo (oracle-iac) becomes a VISIBLE predicate, not an implicit
        # clone-but-cant-work state. Absent from the file fallback → null → treated as unknown
        # (all repos dispatchable — the belt stays permissive, never silently narrower).
        fixerRepos: [.spec.repos[] | select(.fixer) | .name]
      })) as $claims
      | {stacks: ($claims + [$f.stacks[] | select(.name as $n | $claims | all(.name != $n))])}
    ')"
  else
    echo "WARN coordinator-scan: agentstacks read PROBE-FAILED — stack list from ${STACKS_FILE} only" >&2
    STACKS_CACHE="$file"
  fi
  printf '%s' "$STACKS_CACHE"
}
# Populate the cache HERE, in the main shell — every later call sites inside $(…) subshells, where
# an assignment would not survive. One cluster read per scan, not one per jq lookup.
STACKS_CACHE="$(stacks_json)"

# ── FU-144 RECEIVER-SIDE FAN-OUT (ruled 2026-08-12; builds with the collapse per ADR-106 (5)) ───
# An emitter that edits a repo must not need to know stack mechanics — `{repo}` is the honest
# payload (the two live holdouts: renovate.yaml `{"repo":"all"}`, devbox-update.yaml
# `{"repo":"<repo>"}`). Before this, such a ring woke the GLOBAL scan, which printed
# "graduated — skipped" for every stack and dispatched nothing (circles#29 waited out the cron,
# 8m35s measured). Now the RECEIVER resolves: the global scan maps repo → {stack, loop_ns} off
# stacks_json() — the AgentStack claims merged over the committed mirror, the same one source the
# scan already trusts (generating the mirror FROM claims stays FU-049) — and re-rings /coordinate
# with the resolved pair, so the per-stack trigger fires and the stack's own loop takes it.
# Loop-break, twice over: the re-ring carries loop_ns, so the junk global workflow it also spawns
# (a graduated POST satisfies both Sensor deps, the tolerated shape) arrives with SCAN_RING_NS
# set and fans out nothing — and the collapse above absorbs it while Pending anyway. Gates:
#   - EDGE-woken scans only (dp_wake): the cron backstop fanning out would re-launder every
#     */10 tick as a fresh edge and the 017790c metric would read 100% edge-woken while lying.
#   - SCAN_RING_NS empty/"-" only: an emitter that already carried loop_ns was already routed.
#   - Latch-gated like every ring (coordinate-ring.sh is the reference): a woken scan could only
#     dispatch work that defers for the same reason. Fail-open — an unreadable latch rings.
# >>>REPLAY:doorbell-fanout>>>
AGENT_LOOP_WEBHOOK="${AGENT_LOOP_WEBHOOK:-http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000}"
FANOUT_LATCH=""; FANOUT_LATCH_SAID=""
fanout_clear() {   # seam: the FU-088 latch probe (fail-open by the script's own design)
  SUBSCRIPTION_TIER=dispatch bash "${HERE}/subscription-latch.sh" 2>/dev/null
}

fanout_eligible() {   # the gates common to both call sites; caller passes nothing
  [ -n "$SPAWN" ] || return 1
  [ -z "${SCAN_STACK:-}" ] || return 1                       # per-stack instances never fan out
  case "${SCAN_RING_NS:-}" in ""|"-") ;; *) return 1;; esac  # emitter already carried loop_ns
  [ -n "$DISPATCH_PHASE_WAKE" ] || DISPATCH_PHASE_WAKE="$(dp_wake)"
  case "$DISPATCH_PHASE_WAKE" in edge*) ;; *) return 1;; esac
  if [ -z "$FANOUT_LATCH" ]; then
    if fanout_clear; then FANOUT_LATCH=clear; else FANOUT_LATCH=latched; fi
  fi
  if [ "$FANOUT_LATCH" != "clear" ]; then
    # Once per scan, not once per skipped stack — a line per stack is the noise floor that hid
    # a spinning Sensor for ~50 minutes (homelab#103).
    if [ -z "$FANOUT_LATCH_SAID" ]; then
      echo "  fan-out: SKIPPED — subscription latched; a woken scan would only re-defer (cron backstop owns it)"
      FANOUT_LATCH_SAID=1
    fi
    return 1
  fi
  return 0
}
fanout_ring() {   # $1 = stack, $2 = unit ("-"/empty = none) — one POST, the resolved pair
  local body
  body="{\"stack\":\"$1\",\"loop_ns\":\"$1-agents\",\"unit\":\"${2:--}\"}"
  if curl -m 5 -s -X POST -H "Content-Type: application/json" -d "$body" \
       "${AGENT_LOOP_WEBHOOK}/coordinate" >/dev/null 2>&1; then
    echo "  fan-out: doorbell rung for graduated stack $1 (${body})"
  else
    echo "  fan-out: RING FAILED for $1 — its */30 cron backstop owns the edge (a defect if recurring, 017790c)" >&2
  fi
  return 0
}
fanout_stack() {   # $1 = a graduated stack the global scan is skipping — ring it iff in scope
  fanout_eligible || return 0
  # Repo scope: "all"/empty rings every graduated stack; a named repo rings only its stack.
  case "${SCAN_REPO:-all}" in
    all|"") ;;
    *) stacks_json | jq -e --arg n "$1" --arg r "${SCAN_REPO}" \
         '.stacks[]|select(.name==$n)|.repos|index($r)' >/dev/null 2>&1 || return 0 ;;
  esac
  fanout_ring "$1" "-"
}
capacity_fanout_ring() {   # $1 = stack, $2 = rail — re-ring a graduated stack with capacity source
  local body
  body="{\"source\":\"capacity\",\"rail\":\"$2\",\"stack\":\"$1\",\"loop_ns\":\"$1-agents\"}"
  if curl -m 5 -s -X POST -H "Content-Type: application/json" -d "$body" \
       "${AGENT_LOOP_WEBHOOK}/coordinate" >/dev/null 2>&1; then
    echo "  capacity-fan-out: doorbell re-rung for graduated stack $1 rail $2 (${body})"
  else
    echo "  capacity-fan-out: RING FAILED for $1 — no fallback for capacity rings (a defect if recurring)" >&2
  fi
  return 0
}
capacity_fanout_stacks() {   # $1 = rail — re-ring every graduated stack for a capacity transition
  local stack_name
  fanout_eligible || return 0
  for stack_name in $(stacks_json | jq -r '.stacks[]|select(.graduated // false)|.name'); do
    capacity_fanout_ring "$stack_name" "$1"
  done
}
fanout_graduated_stack() {   # $1 = stack — ring if not in capacity fan-out mode (issue#779 fix)
  [ "${SCAN_SOURCE:-}" != "capacity" ] || return 0
  fanout_stack "$1"
}

# issue#779: capacity doorbell fan-out — re-ring every graduated stack for a capacity transition
case "${SCAN_SOURCE:-}" in capacity)
  if [ -n "${SCAN_RAIL:-}" ]; then
    echo "capacity doorbell: ringing every graduated stack for $SCAN_RAIL cleared"
    capacity_fanout_stacks "$SCAN_RAIL"
    # Capacity rings are informational re-rings; a ring alone doesn't stop the main scan
    # (each per-stack coordinator probes its own subscription latch)
  fi
;; esac
# <<<REPLAY:doorbell-fanout<<<

# ── SWITCHBOARD TERMINAL (ADR-120, homelab#994) ────────────────────────────────────────────────
# The global instance is a RESOLVER, not a coordinator: with every stack graduated it may only
# (1) drop a ring the Sensor already routed per-stack (the #994 junk shape — 92% of global runs
# were full board sweeps that dispatched nothing by construction), (2) finish after the capacity
# fan-out above, (3) delegate a repo-dumb unit ring to its stack's own loop (FU-144), or
# (4) fan a repo-dumb full ring out to the graduated stacks. It NEVER lists GitHub. A dropped or
# ineligible ring costs nothing durable — the per-stack */30 crons re-derive all real work (the
# level-triggered failure detector; the global cron that used to shadow them retired with this).
# >>>REPLAY:switchboard>>>
if [ -n "${SWITCHBOARD:-}" ]; then
  case "${SCAN_SOURCE:-}" in capacity)
    echo "switchboard: capacity fan-out complete — no board scan (ADR-120)"; exit 0
  ;; esac
  case "${SCAN_RING_NS:-}" in ""|"-") ;; *)
    echo "switchboard: ring already carried loop_ns=${SCAN_RING_NS} — the perstack trigger routed it; nothing to do (homelab#994)"; exit 0
  ;; esac
  if [ "${SCAN_UNIT:-"-"}" != "-" ]; then
    swb_repo="$(printf '%s' "$SCAN_UNIT" | cut -d'|' -f2)"
    swb_stack="$(stacks_json | jq -r --arg r "$swb_repo" '[.stacks[]|select(.repos|index($r))|.name]|first // ""')"
    if [ -n "$swb_stack" ] && [ "$(stacks_json | jq -r --arg n "$swb_stack" '.stacks[]|select(.name==$n)|.graduated // false')" = "true" ]; then
      if fanout_eligible; then
        fanout_ring "$swb_stack" "$SCAN_UNIT"
      else
        echo "switchboard: unit ring for ${swb_stack} not fan-out-eligible (latched/unreadable wake) — its per-stack cron re-derives the work"
      fi
    else
      echo "switchboard: unit ring for repo ${swb_repo} resolves to no graduated stack — dropped (per-stack crons re-derive real work)" >&2
    fi
    exit 0
  fi
  for swb_stack in $(stacks_json | jq -r '.stacks[].name'); do
    if [ "$(stacks_json | jq -r --arg n "$swb_stack" '.stacks[]|select(.name==$n)|.graduated // false')" = "true" ]; then
      fanout_graduated_stack "$swb_stack"
    else
      echo "⚠ switchboard: stack ${swb_stack} is NOT graduated — the global board scan retired with ADR-120, so NO scan path serves it; set loop.perStack/graduated on its claim or it gets no coordination" >&2
    fi
  done
  exit 0
fi
# <<<REPLAY:switchboard<<<

# FU-085/FU-086(1) compound: an edge that already KNOWS its unit (a reviewer verdict is
# item-shaped — reviewer-session.sh computes `changes-requested|repo|pr-N` in SCRIPT code,
# never the LLM) skips the full multi-repo sweep. The fast path re-validates everything it
# relies on, scoped to the one item; ANY doubt returns 1 and the caller falls through to the
# FULL scan (rule #6 — the compound may only ever be cheaper, never weaker). v1 whitelist:
# changes-requested — the high-volume edge; in-flight clauses are exempt from the ADR-097
# new-work predicates (footprint/PR-cap), so the scoped checks match the main path exactly:
# breaker label, capacity latch, WIP probe.
# >>>REPLAY:unit-fast-path>>>
fast_unit_dispatch() {
  fu="$1"
  fclause="${fu%%|*}"; frest="${fu#*|}"; frepo="${frest%%|*}"; fitem="${frest#*|}"
  # Accept changes-requested (PR-shaped) OR goal-decompose/goal-checkpoint (issue-shaped).
  # The goal clauses open new work (decompose a goal into child issues, or checkpoint a goal's
  # burn-down) — they are NOT fix rounds, so the re-validation below is issue-shaped, not PR-shaped.
  case "$fclause" in
    changes-requested)
      case "$fitem" in pr-[1-9]*) ;; *)
        echo "unit fast-path: malformed item '${fitem}' for clause '${fclause}'"; return 1;;
      esac ;;
    goal-decompose|goal-checkpoint)
      case "$fitem" in issue-[1-9]*) ;; *)
        echo "unit fast-path: malformed item '${fitem}' for clause '${fclause}'"; return 1;;
      esac ;;
    *)
      echo "unit fast-path: clause '${fclause}' not whitelisted"; return 1;;
  esac
  fstack="$(stacks_json | jq -r --arg r "$frepo" '[.stacks[]|select(.repos|index($r))|.name]|first // ""')"
  [ -n "$fstack" ] || { echo "unit fast-path: repo ${frepo} in no stack"; return 1; }
  # Scoping mirrors the main loop: a per-stack instance only serves its own stack; the global
  # instance never touches a graduated stack (its per-stack loop owns it — the doorbell routes
  # graduated events there with loop_ns, so this only rejects mis-routed events).
  if [ -n "${SCAN_STACK:-}" ]; then
    [ "$fstack" = "$SCAN_STACK" ] || { echo "unit fast-path: ${frepo} not in scoped stack ${SCAN_STACK}"; return 1; }
  elif [ "$(stacks_json | jq -r --arg n "$fstack" '.stacks[]|select(.name==$n)|.graduated // false')" = "true" ]; then
    # FU-144: a repo-dumb unit doorbell for a graduated repo is LEGITIMATE now — resolve and
    # delegate to the stack's own loop (which re-validates everything: delegation, never a
    # weaker check). Ineligible (cron wake / already-routed / latched) keeps the old rejection.
    if fanout_eligible; then
      fanout_ring "$fstack" "$fu"
      echo "unit fast-path: delegated to ${fstack}'s own loop (FU-144 receiver-side fan-out)"
      return 0
    fi
    echo "unit fast-path: ${fstack} graduated — global instance won't dispatch it"; return 1
  fi
  [ "$(stacks_json | jq -r --arg n "$fstack" '.stacks[]|select(.name==$n)|.coordinatorEnabled // false')" = "true" ] \
    || { echo "unit fast-path: coordinator.enabled=false for ${fstack}"; return 1; }
  # ── GOAL-DECOMPOSE BRANCH: issue-shaped re-validation ─────────────────────────────────────
  # goal-decompose units carry issue-N items. Re-validate live with an issue-shaped probe that
  # is no weaker than the main scan's predicate for these clauses (homelab#828).
  # Probe failure → full scan decides (conservative, unchanged).
  if [ "$fclause" = "goal-decompose" ]; then
    fijson="$(gh issue view "${fitem#issue-}" --repo "${ORG}/${frepo}" \
      --json state,labels,body 2>/dev/null)" \
      || { echo "unit fast-path: issue probe FAILED"; return 1; }
    [ "$(jq -r .state <<<"$fijson")" = "OPEN" ] || { echo "unit fast-path: issue not open"; return 0; }
    # Must still carry agent/queued (the label that makes it dispatchable).
    jq -e '.labels|map(.name)|index("agent/queued")' >/dev/null <<<"${fijson:-null}" \
      || { echo "unit fast-path: issue no longer agent/queued"; return 0; }
    # Breaker labels: agent/error (FU-069 human-first) and agent/blocked (human-waiting).
    jq -e '.labels|map(.name)|index("agent/error")' >/dev/null <<<"${fijson:-null}" \
      && { echo "unit fast-path: agent/error breaker on the issue — human-first"; return 0; }
    jq -e '.labels|map(.name)|index("agent/blocked")' >/dev/null <<<"${fijson:-null}" \
      && { echo "unit fast-path: agent/blocked on the issue — human-waiting"; return 0; }
    # BREAKER #1 (homelab#828, ported from the main scan's goal-decompose gate): the actor who
    # applied agent/queued must not be a Bot — the loop may not authorise its own goal.
    # Same predicate as the main scan: last `labeled` event for agent/queued, actor.type.
    # Fail-closed: unreadable → refuse (an unreadable authorisation is not an authorisation).
    fqactor="$(gh api "repos/${ORG}/${frepo}/issues/${fitem#issue-}/events" --paginate \
      --jq '[.[] | select(.event=="labeled" and .label.name=="agent/queued")] | last | .actor.type // ""' 2>/dev/null || echo "")"
    if [ "$fqactor" = "Bot" ]; then
      echo "unit fast-path: goal #${fitem#issue-} was queued by a BOT — refusing to dispatch (breaker #1: a human must authorise a goal)"
      return 0
    fi
    if [ -z "$fqactor" ]; then
      echo "unit fast-path: goal #${fitem#issue-}: could not read who applied agent/queued — refusing to dispatch (fail-closed)"
      return 0
    fi
    # Base: line mandatory on task/goal containers (homelab#1053). Read through the ONE parser
    # (ADR-122 (3)): the machine block's `Base:` wins, else the legacy line-anchored form with the
    # main scan's exact semantics — at least one character after the colon (homelab#828 r2 f2).
    fqbody="$(jq -r '.body // ""' <<<"$fijson")"
    if ! fqbase="$(ib_get Base "${frepo}#${fitem#issue-}" "$fqbody")"; then
      echo "unit fast-path: goal #${fitem#issue-} has a MALFORMED machine block — refusing to dispatch (fail-closed, ADR-122 (3): a body the parser refuses is never read half-way into a dispatch)"
      return 0
    fi
    if [ -z "$fqbase" ]; then
      echo "unit fast-path: goal #${fitem#issue-} has no Base: body line — refusing to dispatch"
      return 0
    fi
    # Re-validated. Set fprjson to empty so the PR-specific checks below are skipped.
    fprjson=""
  # ── GOAL-CHECKPOINT BRANCH: issue-shaped re-validation ────────────────────────────────────
  # goal-checkpoint units carry issue-N items. Re-validate live with an issue-shaped probe
  # that is no weaker than the main scan's predicate for this clause (homelab#828).
  # A checkpoint-eligible goal carries task/goal + agent/blocked by design — agent/queued is
  # NOT required and agent/blocked is NOT a breaker for this clause.
  # Probe failure → full scan decides (conservative, unchanged).
  elif [ "$fclause" = "goal-checkpoint" ]; then
    fijson="$(gh issue view "${fitem#issue-}" --repo "${ORG}/${frepo}" \
      --json state,labels 2>/dev/null)" \
      || { echo "unit fast-path: issue probe FAILED"; return 1; }
    [ "$(jq -r .state <<<"$fijson")" = "OPEN" ] || { echo "unit fast-path: issue not open"; return 0; }
    # Must still carry task/goal (the label that makes it a goal).
    jq -e '.labels|map(.name)|index("task/goal")' >/dev/null <<<"${fijson:-null}" \
      || { echo "unit fast-path: issue no longer task/goal"; return 0; }
    # Breaker: agent/error (FU-069 human-first) only. agent/blocked is NOT a breaker for
    # checkpoint — a checkpoint-eligible goal carries agent/blocked by design.
    jq -e '.labels|map(.name)|index("agent/error")' >/dev/null <<<"${fijson:-null}" \
      && { echo "unit fast-path: agent/error breaker on the issue — human-first"; return 0; }
    # Breaker #1 (actor probe) is intentionally SKIPPED for checkpoint: the main scan does
    # not apply it at the checkpoint site, and the fqactor probe reads agent/queued events
    # which a checkpoint-eligible goal never has — an unchanged port would fail-closed on
    # empty and settle every legitimate checkpoint unit (homelab#828 r2 finding 1).
    # Base: check is also skipped — the main scan does not gate Base: at checkpoint.
    # Re-validated. Set fprjson to empty so the PR-specific checks below are skipped.
    fprjson=""
  else
    # ── PR-CLAUSE BRANCH: existing PR-shaped re-validation ──────────────────────────────────
    # Re-validate the item live (at-least-once delivery): still open, still CHANGES_REQUESTED,
    # no breaker label. Probe failure → full scan decides (conservative).
    # `body` rides this existing call for the FU-146 per-item hold below — no extra request.
    fprjson="$(gh pr view "${fitem#pr-}" --repo "${ORG}/${frepo}" --json state,reviewDecision,labels,body,author,headRefName 2>/dev/null)" \
      || { echo "unit fast-path: PR probe FAILED"; return 1; }
  fi
  # PR-specific re-validation checks (only when fprjson is set — i.e., changes-requested clause).
  if [ -n "$fprjson" ]; then
    [ "$(jq -r .state <<<"$fprjson")" = "OPEN" ] || { echo "unit fast-path: PR not open"; return 0; }
    [ "$(jq -r .reviewDecision <<<"$fprjson")" = "CHANGES_REQUESTED" ] || { echo "unit fast-path: verdict moved on"; return 0; }
    # FU-143: an ASSEMBLY PR (head goal/**) with changes-requested is EXCLUDED from fix-round
    # dispatch — a fix round pushes to the PR head, and the head IS the protected goal/**
    # integration branch (the push would be refused). Fall through to the full scan, which
    # emits a goal-checkpoint unit for the goal (trigger=assembly-cr) instead.
    # Checked BEFORE the author gate: the goal-checkpoint emit is author-agnostic (bot or
    # human CHANGES_REQUESTED both route as a NEW child on the goal).
    fhead="$(jq -r '.headRefName // ""' <<<"$fprjson")"
    if [[ "$fhead" == goal/* ]]; then
      echo "unit fast-path: ASSEMBLY PR has changes-requested (FU-143) — falling through to full scan for goal-checkpoint emit"
      return 1
    fi
    # homelab#397 (rule #6 — the compound was WEAKER than the scan on exactly this predicate): the
    # main path scopes changes-requested to the WORKER author (671a053 — the snore#15 per-tick
    # sonnet leak), and the reviewer rings on EVERY verdict citing "the scan re-applies the full
    # predicate". This path re-validated everything BUT author, so each human/jail PR verdict
    # burned a no-mandate session — hot since the PR-lane reversal (#387: #386/#396 both drew one
    # on day one). Guard sits BEFORE the latch/WIP probes: no spend on a unit with no mandate.
    fauthor="$(jq -r '.author.login // ""' <<<"$fprjson")"
    if [ "$fauthor" != "${WORKER_AUTHOR:-app/homelab-agents-1234}" ]; then
      echo "unit fast-path: PR author '${fauthor}' is not the worker lane — no fix-round mandate (homelab#397); settled"
      return 0
    fi
    jq -e '.labels|map(.name)|index("agent/error")' >/dev/null <<<"${fprjson:-null}" \
      && { echo "unit fast-path: agent/error breaker on the PR — human-first"; return 0; }
    # agent/blocked on the PR is the main path's own PR-label exclusion, beside major/awaiting-human,
    # agent/error and agent/arbitrate (the `prsjson` selector, homelab#1097) — a HUMAN gate the
    # doorbell edge could not see (homelab#1772). Free here: it rides the probe already fetched.
    jq -e '.labels|map(.name)|index("agent/blocked")' >/dev/null <<<"${fprjson:-null}" \
      && { echo "unit fast-path: agent/blocked on the PR — human-waiting"; return 0; }
  fi
  if ! FAST_RAIL="$(coordinator_rail)"; then
    echo "unit fast-path: capacity limited (FU-088, BOTH rails) — no dispatch (cron sweep re-checks)"
    item_class_push "$frepo" "$fitem" "deferred-capacity" "machine"
    return 0
  fi
  # WIP probe, same shape as the main loop (null-strip is load-bearing — issue-96):
  # probe failure pins wip=1 (belt-only), never blocks the in-flight fix round.
  fwip=1
  # The PR's linked issue (its `Fixes #N` trailer), read ONCE here for BOTH the FU-146 per-item
  # hold below and the blocked-source hold further down. PR#480 review: this assignment used to
  # sit INSIDE the pod probe's success block, so a failed probe left every later read unbound
  # under `set -u` — a whole-scan death for a routine probe failure. It depends on nothing but
  # fprjson, so it is computed unconditionally (empty for the goal clauses — fprjson is unset).
  fpr_issue="$(jq -r '(.body // "")
      | (capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i) // ""' \
      <<<"$fprjson" 2>/dev/null)" || fpr_issue=""
  if FPODS="$("$KUBECTL" $KUBE -n "$frepo" get pods -l app=agent-session,project="$frepo" \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json 2>/dev/null)" \
     && jq -e . >/dev/null 2>&1 <<<"${FPODS:-null}"; then
    flive="$(jq -r '[.items[] | select(([.status.containerStatuses[]? | select(.name == "agent")
        | .state.terminated | select(. != null)] | length) == 0)] | length' <<<"$FPODS")"
    case "${flive:-}" in ''|*[!0-9]*) flive=0;; esac
    if [ "$flive" -ge "$REPO_MAX_WIP" ]; then
      echo "unit fast-path: ${frepo} at WIP ceiling (${flive}) — cron sweep re-checks"; return 0
    fi
    # FU-146 PER-ITEM hold, ported here 2026-08-07. `fc606e2` put it in the MAIN scan path only,
    # and the doorbell takes THIS path — so the hold was bypassed on exactly the high-volume edge
    # it was written for. The WIP check above cannot substitute: it is a COUNT against
    # REPO_MAX_WIP, so one live pod (flive=1 < 3) still dispatches. Proven live in a single
    # window: tick `t967f` dispatched pr-45 while `agent-circles-issue-18-r3` had been Running 13
    # minutes, while the next FULL scan on the same state correctly reported nothing dispatchable.
    # This function's contract is "only ever cheaper, never weaker" (rule #6) — it was weaker.
    # Same predicate and same fail-safes as the main path: no link or no pod probe → fall through
    # unchanged, and the hold needs a LIVE pod so it self-releases and cannot wedge.
    # (fpr_issue is read from the hoisted extraction above, not re-derived here.)
    if [ -n "$fpr_issue" ] \
       && jq -e --arg pat "issue-${fpr_issue}-" \
            '[.items[]? | select((.metadata.name // "") | contains($pat))] | length > 0' >/dev/null 2>&1 <<<"$FPODS"; then
      echo "unit fast-path: held — a worker is already riding issue #${fpr_issue} (FU-146 per-item); PR ${fitem#pr-}"
      return 0
    fi
    fwip=$((flive + 1))
  fi
  # FU-146 session-currency (the #153 storm): a RUNNING `coordinator-<repo>-<item>` session pod is
  # the item's in-flight work. The doorbell takes this path, so the belt belongs here exactly as in
  # the main loop. Probe the LOOP ns; fail-open to the launcher atomic gate on a dead probe
  # (matches the worker-WIP belt's direction — units flow, the gate refuses, rule #6).
  # Two names to hold on: the PR's OWN session pod (a live changes-requested session for this PR)
  # and the linked issue's session pod (a queued-dispatch session riding the PR's issue — the same
  # shape the main-loop changes-requested hold uses).
  if SESSPODS="$("$KUBECTL" $KUBE -n "${LOOP_NS:-agent-coordinator}" get pods -l app=agent-coordinator \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json 2>/dev/null)" \
     && jq -e . >/dev/null 2>&1 <<<"${SESSPODS:-null}"; then
    if printf '%s' "$SESSPODS" | jq -e --arg p "coordinator-${frepo}-${fitem}" \
          '[.items[]? | (.metadata.name // "") | select(. == $p)] | length > 0' >/dev/null 2>&1; then
      echo "unit fast-path: held — a coordinator session is riding ${frepo} ${fitem} (FU-146 session belt)"
      return 0
    fi
    if [ -n "${fpr_issue:-}" ] \
       && printf '%s' "$SESSPODS" | jq -e --arg p "coordinator-${frepo}-issue-${fpr_issue}" \
            '[.items[]? | (.metadata.name // "") | select(. == $p)] | length > 0' >/dev/null 2>&1; then
      echo "unit fast-path: held — a coordinator session is riding issue #${fpr_issue} (FU-146 session belt); PR ${fitem#pr-}"
      return 0
    fi
  else
    echo "unit fast-path: ⚠ coordinator session-pod probe FAILED — FU-146 session belt off this tick; the launcher atomic gate is the backstop" >&2
  fi
  # ── BLOCKED-SOURCE + BLOCKED-ON holds, ported from the MAIN path 2026-09-18 (homelab#1772) ────
  # Both predicates landed in the MAIN scan path — the `agent/blocked` source-issue hold
  # (2026-08-07) and the `blocked-on` terminal-ruling hold (#1188/#1427) — and neither got the
  # port the FU-146 per-item hold above records (fc606e2): the doorbell takes THIS path, so both
  # were bypassed on exactly the high-volume edge they were written for. Receipt (homelab#1755):
  # a terminal ruling posted `blocked-on: human` at 16:30:13Z and a coordinator pod spawned 3m17s
  # later on `changes-requested|homelab|pr-1755`, while the full scan's own predicate returns
  # `blocked|human` on that PR. This function's contract is "only ever cheaper, never weaker"
  # (rule #6) — it was weaker. Placed with the session belt (the main path's order: item hold,
  # session belt, blocked-source, blocked-on) and guarded on fprjson so the goal clauses above
  # never pay for a PR-shaped read.
  if [ -n "$fprjson" ]; then
    # BLOCKED-SOURCE hold: an `agent/blocked` source issue is a HUMAN gate (budget refusal, design
    # decision) — re-judging its PR cannot move it. One read, only when the body carries a closing
    # link; an unreadable probe falls through unchanged, exactly as the main path's does. The OPEN
    # conjunct is the main path's: it reads `openall` (the repo's OPEN issues), so a CLOSED issue
    # wearing a stale label is not a hold there and must not become one here.
    if [ -n "$fpr_issue" ]; then
      fisjson="$(gh issue view "$fpr_issue" --repo "${ORG}/${frepo}" --json state,labels 2>/dev/null)" || fisjson=''
      if printf '%s' "${fisjson:-null}" | jq -e '(.state == "OPEN") and ([.labels[]?.name] | index("agent/blocked") != null)' >/dev/null 2>&1; then
        echo "unit fast-path: held — source issue #${fpr_issue} is agent/blocked (human-gated); PR ${fitem#pr-}"
        return 0
      fi
    fi
    # BLOCKED-ON hold (homelab#1188): a terminal ruling that recorded `blocked-on: <kind>` holds
    # until its blocker resolves. The marker grammar, the fail-closed blocker-state reads and the
    # resolution rule are the SAME shared helper the main path calls — never a re-implementation.
    # The read is scoped to the dispatch path (not folded into the PR probe above): a ring that
    # settles at the state/head/author/breaker gates never pays for it, and the minimal probe
    # stays minimal.
    fboc_probe="$(gh pr view "${fitem#pr-}" --repo "${ORG}/${frepo}" --json comments,reviews 2>/dev/null)" || fboc_probe=''
    fboc="$(pr_blocked_on_check "${ORG}/${frepo}" "${fitem#pr-}" "$fboc_probe")"
    case "$fboc" in
      blocked|blocked\|*)
        echo "unit fast-path: held — ${frepo} ${fitem} blocked-on: ${fboc#blocked|} (a terminal ruling's own predicate, homelab#1188); no ride re-derives the same answer"
        return 0
        ;;
    esac
  fi
  frepos="$(stacks_json | jq -r --arg n "$fstack" '.stacks[]|select(.name==$n)|.repos[]' | tr '\n' ' ')"
  fmain="$(stacks_json | jq -r --arg n "$fstack" '.stacks[]|select(.name==$n)|.mainRepo // "homelab"')"
  fmodel="$(stacks_json | jq -r --arg n "$fstack" '.stacks[]|select(.name==$n)|.coordinatorModel // "sonnet"')"
  case "${FAST_RAIL:-anthropic}" in
    opencode-go/*)
      if goal_lane_defers "$fclause" "$FAST_RAIL" "$fstack"; then
        echo "unit fast-path: ${frepo} ${fitem} (${fclause}) NOT dispatched on the Go rail — its class pins claude/fable; deferring on capacity"
        item_class_push "$frepo" "$fitem" "deferred-capacity" "machine"
        return 0
      elif goal_lane_clause "$fclause"; then
        echo "  unit fast-path: Anthropic latched per the old proxy — goal lane of ${fstack} admits through the gateway, which answers capacity per model"
      else
        echo "  unit fast-path: Anthropic latched — dispatching on the Go rail (${FAST_RAIL})"
      fi
      ;;
  esac
  fmodel="$(dispatch_model "$fclause" "${FAST_RAIL:-anthropic}" "$fstack" "$fmodel")"
  echo "→ unit fast-path dispatch for ${fstack}: ${frepo} ${fitem} (${fclause}, model ${fmodel}, wip ${fwip})"
  # FU-145/ADR-106 (5): the launcher DETACHES at pod-Ready — the dispatch phase below is pod
  # spin-up only, and the `coordinator-scan` mutex now spans just the deterministic pass (the
  # session pod uploads, pushes its own row, and rings the doorbell itself).
  dispatch_phase "$fmain" "$fclause"   # FU-160: same boundary, the coordinator-owned rows above the launcher
  scan_phase dispatch
  bash "${HERE}/coordinator-session.sh" --stack "$fstack" --repos "${frepos% }" --main-repo "$fmain" \
    --model "$fmodel" ${LOOP_NS:+--loop-ns "$LOOP_NS"} --wip "$fwip" --detach \
    --item "repo=${frepo} item=${fitem} clause=${fclause}"
  scan_phase deterministic
  return 0
}
# <<<REPLAY:unit-fast-path<<<
case "${SCAN_UNIT:-}" in ""|"-") ;; *)
  if [ -n "$SPAWN" ]; then
    if fast_unit_dispatch "$SCAN_UNIT"; then exit 0; fi
    echo "unit fast-path fell through — running the full scan"
  fi
;; esac

any_work=""
resumable_branches=""   # FU-199: space-separated repo#N=branch pairs for goal children with
                        # AGENT_STRIKE: + Resumable branch pushed: — consumed in the dispatch
                        # loop to add work-branch=<branch> to the item. REPO-QUALIFIED keys and
                        # per-stack reset (round-1 review): issue numbers are per-repo, and a
                        # bare-number key let repo A's #N attach its branch to repo B's #N
                        # dispatch later in the same tick — cross-repo resume corruption.

# ── Ratchet clause files (homelab#825, #853) ─────────────────────────────
# CANONICAL LIST IN .github/workflows/ci.yaml:118, ONE HOME.
# Parity assertion below verifies this list matches the regex at runtime.
clause_files="agents/coordinator-scan.sh
agents/review-reflex.sh
agents/reviewer-session.sh
agents/reviewer-optout.sh
agents/machine-comment.sh
agents/goal-budget.sh
agents/agent-session.sh
agents/retro-session.sh
agents/argv-guard.sh
agents/coordinator/reflexes-argo.yaml
agents/coordinator/review-argo.yaml
agents/coordinator/reviewer-git.yaml
agents/coordinator/coordinate-argo.yaml
agents/coordinator/responder-argo.yaml
agents/coordinator/retro-argo.yaml
agents/coordinator/fix-debounce-argo.yaml
agents/coordinator/deploy-revert-argo.yaml
agents/coordinator/corpus-dispatch-argo.yaml"

# ── PARITY ASSERTION: clause_files vs ci.yaml ratchet regex (homelab#853) ──
# The canonical ratchet regex lives in .github/workflows/ci.yaml:118 (ONE HOME).
# Reads the regex at runtime so no copy can silently drift. Degrade honestly:
# >>>REPLAY:parity-assertion>>>
# if ci.yaml is unreadable, report that verification could not be done.
# Computed once (not per-repo) since the fact is platform-wide.
PARITY_ISSUES=""
_pci_yaml=""
if [ -n "${REPLAY_ROOT:-}" ] && [ -f "$REPLAY_ROOT/.github/workflows/ci.yaml" ]; then
  _pci_yaml="$REPLAY_ROOT/.github/workflows/ci.yaml"
elif [ -n "${HERE:-}" ] && [ -f "${HERE}/../.github/workflows/ci.yaml" ]; then
  _pci_yaml="$(cd "${HERE}/.." && pwd)/.github/workflows/ci.yaml"
fi
if [ -n "$_pci_yaml" ]; then
  _pregex=$(grep -E "grep -E.*agents/" "$_pci_yaml" | sed "s/.*grep -E '//;s/'.*//" | head -1 || true)
  if [ -n "$_pregex" ]; then
    _proot="$(dirname "$(dirname "$(dirname "$_pci_yaml")")")"
    while IFS= read -r _pfile; do
      [ -n "$_pfile" ] || continue
      _pfound=0
      while IFS= read -r _pcf; do
        [ -n "$_pcf" ] || continue
        if [ "$_pcf" = "$_pfile" ]; then
          _pfound=1
          break
        fi
      done <<< "$clause_files"
      [ "$_pfound" = 0 ] && PARITY_ISSUES="${PARITY_ISSUES}  PARITY FAIL: \`${_pfile}\` matches ratchet regex but is missing from \`clause_files\`\n"
    done <<< "$(cd "$_proot" && find . -type f -not -path './.git/*' -print | sed 's|^\./||' | grep -E "$_pregex" | sort || true)"
  else
    PARITY_ISSUES="  PARITY FAIL: could not extract ratchet regex from .github/workflows/ci.yaml\n"
  fi
else
  PARITY_ISSUES="  PARITY FAIL: .github/workflows/ci.yaml not found — cannot verify clause_files parity\n"
fi
# <<<REPLAY:parity-assertion<<<

for name in $(stacks_json | jq -r '.stacks[].name'); do
  # FU-080 perStack: a stack-scoped instance (the coordinate-<stack> CronWorkflow in
  # <stack>-agents sets SCAN_STACK) scans ONLY its own stack; the global reflex keeps sweeping
  # everything as the migration belt.
  [ -n "${SCAN_STACK:-}" ] && [ "$name" != "$SCAN_STACK" ] && continue
  # FU-080 cutover: the GLOBAL instance (SCAN_STACK unset) skips a graduated stack — its own
  # per-stack coordinate loop (cron + doorbell edge) owns it, so scanning here too would double-run
  # (the #134 label-race class). The per-stack instance (SCAN_STACK == name) reaches this line only
  # for its own stack and proceeds. Graduation is retirable in one flag flip (claim loop.graduated).
  # >>>REPLAY:doorbell-fanout-callsite>>>
  if [ -z "${SCAN_STACK:-}" ] \
     && [ "$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.graduated // false')" = "true" ]; then
    echo "  [$name] graduated — owned by its per-stack loop; skipped in the global scan" >&2
    # FU-144: skipped is no longer dropped — an edge-woken repo-dumb ring resolves here and
    # re-rings the stack's own loop (gates + rationale at the fan-out block above).
    fanout_graduated_stack "$name"
  fi
  # <<<REPLAY:doorbell-fanout-callsite<<<
  if [ -z "${SCAN_STACK:-}" ] \
     && [ "$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.graduated // false')" = "true" ]; then
    continue
  fi
  repos="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.repos[]' | tr '\n' ' ')"
  # mainRepo is stack POLICY (the coordinator's cwd) — default homelab for stacks whose
  # deploy/agent knowledge still lives in homelab docs.
  mainrepo="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.mainRepo // "homelab"')"
  items=""; orphans=""; units=""; punits=""; noop_units=""; wipmap=""; assembly_cr_prs=""; assembly_red_prs=""; resumable_branches=""; goal_theme_side=""; goal_ckpt_b_prs=""; goal_ckpt_c_issues=""; um_lane_side=""
  # ADR-094 dispatchability: repos with a fixer block (from the claim; null = unknown → permissive)
  fixer_repos="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|(.fixerRepos // ["__ALL__"])[]' | tr '\n' ' ')"
  # #1451: the stack-wide sub-issue tree is fetched LAZILY — by the first repo in this stack that
  # carries a task/goal (below), memoized here for the stack's remaining repos. Reset per stack.
  unset _kidsall_stack
  for repo in $repos; do
    slug="$ORG/$repo"
    case " $fixer_repos" in *" __ALL__ "*|*" $repo "*) dispatchable=1;; *) dispatchable="";; esac
    # gh's built-in --jq keeps this to one repo-read scope — no statusCheckRollup (checks:read) needed.
    # `direction-change` (C10): a human reversed direction (language/architecture) — every carrying
    # item needs a human SWEEP (re-scope the issue / close the PR + delete its branch) BEFORE any
    # dispatch, or the tick works a dead assumption (live 2026-07-09: the TS→Python flip left a
    # CHANGES_REQUESTED PR the scan would happily have burned a round on). Excluded + reported.
    # FU-087/FU-111: native GitHub `blockedBy` edges gate the queue — the machine-readable
    # dependency graph. (The `Depends-on:` body-line reader retired 2026-08-07 after native
    # edges were observed flowing under the App token — circles #30→#31→#32 full lifecycle;
    # the one open body-line holdout, oracle-fleet#84, was migrated to a native edge first.)
    # Level-triggered each scan: any referenced issue still OPEN → the issue is ⏳ queued-blocked
    # (reported, never dispatched; closure is seen next pass — *closed* is the right satisfaction
    # proxy because `Fixes #N` closes on merge). A dep closed as NOT-PLANNED → still actionable
    # but flagged stale (the dependent's premise may have died with it). A direct A↔B cycle →
    # human-first report (agent/error style), not dispatched. A FAILED dep probe blocks
    # CONSERVATIVELY with a PROBE-FAILED marker — rule #6: never fail INTO a dispatch.
    # ONE fetch, two derivations (leg (c)): `queued` is the dispatchable set; `openall` keeps the
    # unfiltered list so the goal lane can find goals that have LEFT agent/queued for the
    # non-dispatchable tracking state. Deriving beats a second call — the App's GraphQL pool is
    # what this loop actually runs out of (FU-084).
    # >>>REPLAY:scan-reads-issue>>>
    openall_fetch_rc=0
    openall="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,body,isPinned,blockedBy,parent,author 2>/dev/null)" || openall_fetch_rc=$?
    jq -e . >/dev/null 2>&1 <<<"${openall:-null}" || { openall='[]'; openall_fetch_rc=1; }
    if [ "$openall_fetch_rc" != 0 ]; then openall='[]'; fi
    # <<<REPLAY:scan-reads-issue<<<
    if [ "$(printf '%s' "$openall" | jq 'length' 2>/dev/null || echo 0)" -ge "$ISSUE_LIST_LIMIT" ]; then
      echo "[$repo] ⚠ TRUNCATED: open-issue fetch filled ISSUE_LIST_LIMIT=$ISSUE_LIST_LIMIT — the oldest open issues are INVISIBLE to this scan; raise the limit"
    fi
    # >>>REPLAY:queued-derivation>>>
    queued="$(printf '%s' "$openall" \
      | jq '[.[]|(.labels|map(.name)) as $L|select(($L|index("agent/queued")) and (($L|index("direction-change"))|not) and (($L|index("agent/error"))|not))] | sort_by(.number)' 2>/dev/null)" || queued='[]'
    jq -e . >/dev/null 2>&1 <<<"${queued:-null}" || queued='[]'
    # <<<REPLAY:queued-derivation<<<
    # ── BODY-BLOCK MALFORMED (ADR-122 (3), homelab#1431) — the fail-CLOSED gate ───────────────
    # `agents/issue_body.py` exits 2 on a machine block it REFUSES: an unknown key, an indented or
    # bulleted line, a duplicate key, an unterminated fence. That is the one thing the collapse of
    # thirteen grammars into one buys — a line the author believed was read is now loud instead of
    # silently skipped. Rule #6 (never fail INTO a write) fixes the disposition: the issue is HELD
    # (never dispatched) and reported ONCE here, in the shape of the TOUCHES-MALFORMED probe below,
    # rather than reported by each of the five readers that would each hit the same exit 2.
    # The report carries the parser's own message — it names the offending line and the grammar.
    # >>>REPLAY:body-block-malformed>>>
    bbm_nums=""
    if [ "${openall_fetch_rc:-0}" = 0 ] && jq -e . >/dev/null 2>&1 <<<"${openall:-null}"; then
      bbm_lines=""
      while IFS='|' read -r _bbn _bbb; do
        [ -n "$_bbn" ] || continue
        _bberr="$(ib_body "$_bbb" | python3 "$IB_PY" json --ref "${repo:-}#${_bbn}" 2>&1 >/dev/null)" && continue
        bbm_nums="${bbm_nums}${_bbn} "
        bbm_lines="${bbm_lines}  ⛔ issue #${_bbn} — ${_bberr}\n"
      done <<EOF_BBM
$(ib_rows "$openall")
EOF_BBM
      [ -n "$bbm_lines" ] && orphans="${orphans}[$repo] ⛔ BODY-BLOCK MALFORMED: the machine block does not parse, so the issue is HELD — never dispatched, never read half-way (ADR-122 (3), fail-closed). Fix the block (\`agents/issue_body.py\` names the line and the grammar):\n${bbm_lines}\n"
    fi
    # <<<REPLAY:body-block-malformed<<<
    # In-progress issues once per repo — the C4/C5 clause below AND the ADR-097 footprint
    # predicate (declared `Touches:` body lines; no line = exclusive `*`) read it.
    # NB agent/error stays IN this fetch (an error-flagged in-progress issue still holds its
    # footprint — a human is on it) but is excluded from the C4/C5 clause below: FU-069 makes it
    # invisible to every ACTIONABLE clause (missed on the first item-mode cut — two workers were
    # dispatched INTO a breaker-flagged issue 2026-07-21 before the breaker was cleared).
    # `updatedAt` is fetched for the homelab#155 belt's persistence guard (condition (c)) — read
    # the mergeStateStatus warning by the PR fetch below before touching this list: a selector
    # field that is not in --json comes back absent and silently matches nothing.
    # >>>REPLAY:inprog-selector>>>
    # The in-progress predicate, sentinelled (homelab#2280): the clause-coverage case lifts it and
    # runs it over its enumerated states, so a widening/narrowing of THIS selector moves that
    # fixture. A retyped copy in the fixture would stay green while this one regressed.
    inprog_jq='[.[]|(.labels|map(.name)) as $L|select(($L|index("agent-fix")) and ($L|index("agent/in-progress")))]'
    # <<<REPLAY:inprog-selector<<<
    inprog="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,body,updatedAt \
      --jq "$inprog_jq" 2>/dev/null || echo '[]')"
    jq -e . >/dev/null 2>&1 <<<"${inprog:-null}" || inprog='[]'
    # review_only (homelab#928): issues with agent/review but NOT agent/in-progress — used by the
    # phantom-label belt inside C4/C5 to detect phantom agent/review labels (no open PR, no merged
    # PR mentioning it, persisted past C4C5_PERSIST_S). Includes both agent-fix and non-agent-fix
    # cases (homelab#2164). Queried here alongside $inprog because the C4/C5 clause is gated by a
    # pod-probe and may be skipped; the variable is cheap and consistent.
    # >>>REPLAY:review-only-selector>>>
    review_only_jq='[.[]|(.labels|map(.name)) as $L|select(($L|index("agent/review")) and (($L|index("agent/in-progress"))|not))]'
    # <<<REPLAY:review-only-selector<<<
    review_only="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,body,updatedAt \
      --jq "$review_only_jq" 2>/dev/null || echo '[]')"
    jq -e . >/dev/null 2>&1 <<<"${review_only:-null}" || review_only='[]'
    # ADR-097: one line per in-progress issue = its declared footprint; missing Touches: → `*`
    # (exclusive). The queued predicate below holds any unit whose footprint intersects a line.
    # Direction 2 of the homelab#822 goal exemption: a `task/goal` issue contributes NO entry to
    # busy_fps, so it does not hold sibling dispatches (cross-reference fp_goal_exempt in
    # agents/footprint.sh — both readers share `task/goal` as the exemption key).
    # >>>REPLAY:busy-fps>>>
    # ADR-122 (3): the footprint is read by `agents/issue_body.py` (block `Touches:` wins, else
    # the legacy line-anchored union — the same `flatten | join(",")` semantics this clause had).
    # A body the parser REFUSES stays `*` (exclusive, conflicts with everything): fail-closed is
    # the safe side here, and the malformed pass above already reported it by number.
    # `busy_fp_rows` keeps the issue number beside each footprint (`<n>|<touches>`, one per line)
    # so the writer-less release below (`busy-fps-writerless`) can drop one issue's entry once the
    # pod and PR reads are in hand; `busy_fps` itself is unchanged until then.
    busy_fps=""; busy_fp_rows=""
    while IFS='|' read -r _bfn _bfb; do
      [ -n "$_bfn" ] || continue
      _bft="$(ib_get Touches "${repo:-}#${_bfn}" "$(ib_body "$_bfb")")" || _bft=""
      [ -n "$_bft" ] || _bft="*"
      busy_fps="${busy_fps}${_bft}
"
      busy_fp_rows="${busy_fp_rows}${_bfn}|${_bft}
"
    done <<EOF_BUSYFPS
$(ib_rows "$(printf '%s' "$inprog" | jq '[.[] | select(((.labels|map(.name))|index("task/goal"))|not)]' 2>/dev/null || echo '[]')")
EOF_BUSYFPS
    # <<<REPLAY:busy-fps<<<
    # >>>REPLAY:fu143-goal-child>>>
    # ── FU-143 (contract points 1+2): a goal child cannot self-close ──────────────────────────
    # An OPEN in-progress issue whose body declares `Base: goal/**` and whose referencing PR
    # MERGED into exactly that base is FINISHED work the closing keyword could not close
    # (keywords fire on default-branch merges only). Detected HERE, before C4/C5, because BOTH
    # clauses need the set: C6 emits its closeout unit, and C4/C5 must EXCLUDE it in the same
    # tick — the abandoned-probe reads OPEN PRs only, so merged-into-goal looks abandoned, and
    # c4c5-redispatch OUTRANKS merged-closeout (without the exclusion the closeout unit starves
    # while merged work gets re-ridden). Base:-keyed ON PURPOSE — goal/** only, never "any
    # non-default base": the mirror hazard is agent-runtime#32 (an ordinary stacked PR closing
    # too EARLY), and the goal/ prefix is the same key arming already trusts to carry the
    # ruleset. Design: issue-authoring.md FU-143 section. Probe failures skip LOUDLY (rule #6).
    c6g=""; c6g_nums=""; goalheld_nums=""
    # ⚠ Candidate set is DELIBERATELY wider than $inprog: a goal child that lands cleanly in ONE
    # round ends in `agent/review`, not `agent/in-progress` (the scan's review-flip belt moves it
    # at PR-open — MP-T14; historically the launcher performed no such flip). Keying the
    # goal-child leg off $inprog alone made the COMMON case invisible: only a
    # child dragged back to in-progress by a fix round could ever close. circles#32 auto-closed
    # (6 rounds, in-progress) while #40 — one clean round, `agent/review`, PR merged into the goal
    # base — sat open with nothing to claim it. C6's own CLOSED-issue leg has always accepted both
    # states; this leg was the odd one out. $inprog is left ALONE on purpose: it also feeds the
    # ADR-097 footprint holds, and widening those is a different decision.
    # ⚠ `agent/blocked` is the THIRD state (homelab#1720, the mirror defect): an arbitrate
    # escalation parks the ISSUE `agent/blocked` while its PR merges into the goal base, and the
    # closing keyword is inert off master — so the child is a terminal sink no clause can see
    # (live: #1781, theme #1768's last member, unparked by hand). The label is a HUMAN gate, so it
    # is NOT admitted on the label alone: the escalation's own `blocked-on:` predicate must be
    # RESOLVED first (the marker lives on the PR that implements the issue — the merged strong-link
    # PR into the goal base — and is read through the ONE `pr_blocked_on_check` reader below). An
    # unresolved predicate keeps the issue out, exactly as the C4/C5 selector excludes it.
    # homelab#2164: includes agent/review without agent-fix.
    # >>>REPLAY:goalcand-selector>>>
    goalcand_jq='[.[]|(.labels|map(.name)) as $L|select((($L|index("agent/in-progress")) or ($L|index("agent/review")) or ($L|index("agent/blocked"))))]'
    # <<<REPLAY:goalcand-selector<<<
    goalcand="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,body \
      --jq "$goalcand_jq" 2>/dev/null || echo '[]')"
    jq -e . >/dev/null 2>&1 <<<"${goalcand:-null}" || goalcand='[]'
    # ADR-122 (3): `Base:` via the ONE parser. The old capture was `goal/[^ \t\r\n]+` — it took
    # the value only when it STARTED with `goal/` and cut at the first blank; both halves are kept
    # here explicitly (trim at the first blank, then require the `goal/` prefix), so a `Base:` line
    # with internal prose still records nothing. A malformed block yields no goal base — the issue
    # falls through to the ordinary default-branch legs, which hold rather than close.
    goalbased=""
    while IFS='|' read -r _gcn _gcb; do
      [ -n "$_gcn" ] || continue
      _gcv="$(ib_get Base "${repo:-}#${_gcn}" "$(ib_body "$_gcb")")" || _gcv=""
      _gcv="${_gcv%%[[:space:]]*}"
      case "$_gcv" in goal/?*) goalbased="${goalbased}${_gcn}|${_gcv}
" ;; esac
    done <<EOF_GOALBASED
$(ib_rows "$(printf '%s' "$goalcand" | jq '[.[] | select(((.labels|map(.name))|index("agent/error"))|not)]' 2>/dev/null || echo '[]')")
EOF_GOALBASED
    # FU-143 SOAK FAILURE, 2026-08-06 — every goal-based in-progress issue, matched or not.
    # C6 below can only claim an issue whose merged PR CITES it; circles#36 merged into
    # goal/29-p0-complete citing only its sibling #31, so #30 fell out of c6g, C4/C5 read
    # "in-progress + no open PR" as abandoned, and re-rode already-merged work. On a goal base the
    # closing keyword is INERT, so nothing motivates the worker to write the reference and nothing
    # checks that it did (agent-runtime#32 — finalize should guarantee the issue link). Until that
    # lands, "no open PR" cannot distinguish MERGED-BUT-UNLINKED from ABANDONED for these issues.
    # So C4/C5 must not guess: holding costs a meta nudge, guessing costs a duplicate ARMED PR onto
    # a protected goal branch that auto-merges. Asymmetric — hold.
    goalbased_nums="$(printf '%s' "$goalbased" | sed 's/|.*//' | tr '\n' ' ')"
    # The `agent/blocked` subset of the candidates (homelab#1720): their admission is CONDITIONAL on
    # the escalation's `blocked-on:` predicate being resolved, checked per-candidate below. Kept as
    # a separate set so `goalbased` stays `number|base` (its two-field shape is read by the loop).
    goalblocked_nums="$(printf '%s' "$goalcand" | jq -r '[.[] | (.labels|map(.name)) as $L | select($L|index("agent/blocked")) | .number] | .[]' 2>/dev/null | tr '\n' ' ')"
    if [ -n "$goalbased" ]; then
      # ⚠ SCOPED TO EACH GOAL BASE, never the repo-wide merge stream (homelab#3309). `gh pr list`
      # orders by CREATION, newest first, so the old unscoped `--limit 40` saw only the 40
      # newest-CREATED merged PRs of the whole repo: a child PR that sat in review for two days
      # (#3590, opened 11-20, merged 11-22) was the 56th the moment it merged and never entered the
      # window — no closeout, no mention report, silent. One read per distinct goal base (the
      # #3507 dead-ride leg's own scoped form); a FULL page is an incomplete window and a child it
      # cannot find there is reported below, never dropped.
      gmerged='[]'; gfull=" "
      for gbb in $(printf '%s' "$goalbased" | sed -n 's/^[^|]*|//p' | sort -u); do
        gmb="$(gh pr list --repo "$slug" --state merged --base "$gbb" --limit 100 --json number,body,baseRefName,headRefName 2>/dev/null)" || { gmerged='X'; break; }
        jq -e 'type == "array"' >/dev/null 2>&1 <<<"${gmb:-null}" || { gmerged='X'; break; }
        [ "$(jq 'length' <<<"$gmb")" -lt 100 ] || gfull="${gfull}${gbb} "
        gmerged="$(jq -c --argjson a "$gmb" '. + $a' <<<"$gmerged")" || { gmerged='X'; break; }
      done
      gopen="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,body,baseRefName 2>/dev/null)" || gopen='X'
      if jq -e . >/dev/null 2>&1 <<<"${gmerged:-null}" && jq -e . >/dev/null 2>&1 <<<"${gopen:-null}"; then
        for gb in $goalbased; do
          gn="${gb%%|*}"; gbase="${gb#*|}"
          # ⚠ STRONG LINK REQUIRED, not a bare mention (incident 2026-08-06, the mirror of the
          # soak failure two paragraphs up). A bare `#<n>` cannot tell "the PR that IMPLEMENTS the
          # issue" from "a PR that NAMES it as a sibling seam" — and #29's decomposition RULES
          # REQUIRE seams pinned naming the producing/consuming sibling, so every child cites its
          # siblings by design. circles#36 said "that's the sibling issue (#31)" and one citation
          # did both halves of the damage: #30's closeout starved (ghit=0) AND #31 matched as
          # merged-and-done (ghit=1) while its ride was still RUNNING — a false close would have
          # flipped agent/done, closed the issue, fired goal-review and unblocked #32/#18/#19 on
          # work that does not exist. Asymmetry is the whole argument: a MISSED closeout costs a
          # meta nudge (and is reported below), a FALSE one corrupts the goal's completion state.
          # The keyword set is exactly what agent-runtime#32/#34 makes `finalize` guarantee, so
          # this predicate meets that fix rather than racing it. Until #34's image rolls out
          # nothing matches here — that is INTENDED (hand-close per meta-state), not a regression.
          # ⚠ MUST match what `finalize` accepts, or PRs strand. Found live 2026-08-06 on
          # circles#43: finalize logged "issue link already present (#40) — left alone" because the
          # recipe body carries a line-anchored `Issue: #40` TRAILER, while this guard demanded a
          # verb keyword — so finalize considered the PR linked and C6 refused to close it. A
          # trailer is a strong, structured ownership claim, unlike the prose sibling citation this
          # guard exists to reject ("that is the sibling issue (#31)"); anchoring to line start is
          # what keeps the two apart. Widen HERE rather than narrowing finalize: the authoring side
          # is already deployed fleet-wide and its trailer is the recipes own convention.
          ghit="$(strong_link_count "$gn" "$gmerged" "$gbase")" || ghit=0
          # Reported, never silent: a merged PR MENTIONS it but no strong link ⇒ ambiguous, held.
          gmention="$(jq -r --arg b "$gbase" --argjson n "$gn" \
            '[.[] | select(.baseRefName == $b) | select((.body // "") | test("#\($n)\\b"))] | length' <<<"$gmerged")" || gmention=0
          # ⚠ The open-PR hold is the SAME strong-link predicate, scoped to the goal base
          # (homelab#1720). The old test was a bare `#<n>` substring over EVERY open PR body,
          # unscoped by base — so a prose sibling citation in an unrelated master-lane PR held a
          # finished goal child open indefinitely (live: #1693 held ~38h by PR #1698's prose), and
          # the cross-repo spelling `homelab#<n>` matched too. A bare mention carries no ownership
          # claim in either direction: treating it as live work buys no safety and costs the whole
          # goal lane. An open PR on master is not live work on a goal child by construction.
          gref="$(strong_link_count "$gn" "$gopen" "$gbase")" || gref=0
          # merged PR into the declared base cites the issue AND no OPEN PR still references it
          # (an open follow-up round means live work — not closeable yet)
          if [ "${ghit:-0}" -gt 0 ] && [ "${gref:-0}" -eq 0 ]; then
            # ⚠ `agent/blocked` admission is CONDITIONAL (homelab#1720): the escalation's
            # `blocked-on:` predicate must be RESOLVED. The marker lives on the PR that implements
            # the issue — the merged strong-link PR into the goal base — and is read through the
            # ONE `pr_blocked_on_check` reader (never a second regex). An unresolved predicate
            # keeps the issue out and reports, exactly as the C4/C5 selector excludes it.
            # ⚠ NO MARKER = HELD, not "clear" (the goal-child twin of oracle-fleet#798, FU-290):
            # the widening admits a child whose escalation RECORDED a predicate that has since
            # resolved — #1720's "blocked-on predicate is resolved". A child parked `agent/blocked`
            # with NO marker (its own closeout ruled "outcome does not hold", or a human parked it)
            # has no predicate to resolve; `pr_blocked_on_check` reads that as "clear", and
            # admitting it re-dispatches the same closeout every tick, re-ruling the same human
            # gate. One fetch, read by the ONE marker grammar ($BLOCKED_ON_JQ) and handed to the
            # ONE reader; an unreadable PR (or no strong-link PR) yields no marker → held.
            if case " ${goalblocked_nums:-} " in *" ${gn} "*) true;; *) false;; esac; then
              gboc_pr="$(strong_link_pr "$gn" "$gmerged" "$gbase")" || gboc_pr=""
              gboc_json=""; gboc_mk=""
              if [ -n "$gboc_pr" ]; then
                gboc_json="$(gh pr view "$gboc_pr" --repo "$slug" --json comments,reviews 2>/dev/null)" || gboc_json=""
                gboc_mk="$(jq -r "$BLOCKED_ON_JQ" 2>/dev/null <<<"${gboc_json:-null}")" || gboc_mk=""
              fi
              if [ -z "$gboc_mk" ]; then
                orphans="${orphans}[$repo] ⏳ issue #${gn} — goal child parked \`agent/blocked\` with NO \`blocked-on:\` marker on its merged PR #${gboc_pr:-?} (a closeout/human ruling, not a predicate that can resolve): held — a human unparks it (FU-290).\n"
                continue
              fi
              gboc="$(pr_blocked_on_check "$slug" "$gboc_pr" "$gboc_json")"
              case "$gboc" in
                blocked|blocked\|*)
                  orphans="${orphans}[$repo] ⏳ issue #${gn} — goal child parked \`agent/blocked\` and its merged PR #${gboc_pr} still records \`blocked-on: ${gboc#blocked|}\` (unresolved): the closeout waits (homelab#1188).\n"
                  continue
                  ;;
              esac
            fi
            c6g="${c6g}${gn}|${gbase}\n"; c6g_nums="${c6g_nums}${gn} "
          elif [ "${gmention:-0}" -gt 0 ] && [ "${ghit:-0}" -eq 0 ]; then
            # Every HELD report below records the child in `goalheld_nums`, which the agent/review
            # phantom belt excludes: "held" in the report must be held in fact (#3770 review).
            goalheld_nums="${goalheld_nums}${gn} "
            orphans="${orphans}[$repo] ⛔ issue #${gn} — a merged PR into ${gbase} MENTIONS it but does not IMPLEMENT/CLOSE it (sibling-seam citation, not a closeout). Held: verify by hand, then hand-close. Auto-closeout resumes once agent-runtime#34's finalize ships the \`Implements #${gn}\` line.\n"
          elif [ "${ghit:-0}" -eq 0 ] && [ "${gref:-0}" -eq 0 ]; then
            # Not found — say so whenever the evidence is not conclusive (homelab#3309): its OWN
            # branch merged into the base without citing it, or the base's page was full.
            gown="$(jq -r --arg b "$gbase" --arg p "fix/issue-${gn}-" '[.[] | select(.baseRefName == $b) | select((.headRefName // "") | startswith($p)) | "#\(.number)"] | join(", ")' <<<"$gmerged")" || gown=""
            if [ -n "$gown" ]; then
              goalheld_nums="${goalheld_nums}${gn} "
              orphans="${orphans}[$repo] ⛔ goal child #${gn} — its OWN branch merged into ${gbase} (${gown}) but the PR does not cite it: finished work, not closed. HELD — close it by hand.\n"
            elif case "$gfull" in *" ${gbase} "*) true;; *) false;; esac; then
              goalheld_nums="${goalheld_nums}${gn} "
              orphans="${orphans}[$repo] ⚠ goal child #${gn} — no merged PR into ${gbase} links it, but that base has ≥100 merged PRs (one page): the closeout window is INCOMPLETE, so a merge older than the page is not seen. Verify by hand.\n"
            fi
          fi
        done
      else
        echo "  [$repo] PROBE_FAILED reading merged/open PRs — FU-143 goal closeout skipped this tick (rule #6)" >&2
      fi
    fi
    # <<<REPLAY:fu143-goal-child<<<
    # Default branch: a queued issue without a `Base:` body line counts against this.
    # Hoisted above IL-G06 detection block since it's used there.
    default_branch="$(gh repo view "$slug" --json defaultBranch --jq .defaultBranch 2>/dev/null || echo "master")"
    [ -n "$default_branch" ] || default_branch=master
    # >>>REPLAY:il-g06-detect>>>
    # IL-G06 revisit (homelab#1149): an OPEN issue on the default branch whose merged PR carries
    # a strong link (`implements|closes|fixes|resolves #N` or the `Issue:` trailer) is finished
    # work the closing keyword should have closed but did not — the PR used `Implements` instead
    # of `Fixes`, or the issue has no `Base:` line and the keyword was inert. Detected HERE,
    # before C4/C5, because the merged-closeout clause (C6) emits its unit and C4/C5 must EXCLUDE
    # it in the same tick — the abandoned-probe reads OPEN PRs only, so merged work looks
    # abandoned, and c4c5-redispatch OUTRANKS merged-closeout. Strong link only, never a bare
    # mention (the circles#36 asymmetry stands). Probe failures skip LOUDLY (rule #6).
    c6db=""; c6db_nums=""
    # Candidate set: OPEN issues with agent/in-progress or agent/review (never agent/blocked — the
    # ⚠ note below) that do NOT carry a `Base: goal/**` line (i.e., default-branch issues). Reuses
    # $goalcand which was already fetched above for the goal-child leg.
    # ADR-122 (3): the exact complement of $goalbased above, read through the ONE parser —
    # candidates are the open issues whose `Base:` is NOT a goal branch (default-branch issues).
    # ⚠ `agent/blocked` stays OUT of this leg. The goalcand widening (homelab#1720) is for GOAL
    # children only — its `blocked-on:` gate lives in the goal-child loop above, and its premise
    # (the keyword is inert off master) is a goal-base fact. As the complement, this leg inherited
    # the blocked set UNGATED: a default-branch issue the closeout itself parked `agent/blocked`
    # after the merge ("outcome does not fully hold") matched every tick, and the session ruled
    # "not actionable" each time — oracle-fleet#798, ~24 closeout rides/h from 2026-10-06 20:00Z,
    # the shared homelab-agents GraphQL pool drained to 0 (FU-290). Blocked = a human gate here.
    dbcand=""
    while IFS='|' read -r _dbn _dbb; do
      [ -n "$_dbn" ] || continue
      _dbv="$(ib_get Base "${repo:-}#${_dbn}" "$(ib_body "$_dbb")")" || _dbv=""
      _dbv="${_dbv%%[[:space:]]*}"
      case "$_dbv" in goal/?*) : ;; *) dbcand="${dbcand}${_dbn}
" ;; esac
    done <<EOF_DBCAND
$(ib_rows "$(printf '%s' "$goalcand" | jq '[.[] | (.labels|map(.name)) as $L | select(($L|index("agent/error"))|not) | select(($L|index("agent/blocked"))|not)]' 2>/dev/null || echo '[]')")
EOF_DBCAND
    if [ -n "$dbcand" ]; then
      dbmerged="$(gh pr list --repo "$slug" --state merged --base "$default_branch" --limit 200 --json number,body,baseRefName,mergedAt 2>/dev/null)" || dbmerged='X'
      dbopen="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json body --jq '[.[].body // ""]' 2>/dev/null)" || dbopen='X'
      if jq -e . >/dev/null 2>&1 <<<"${dbmerged:-null}" && jq -e . >/dev/null 2>&1 <<<"${dbopen:-null}"; then
        for dn in $dbcand; do
          # ⚠ STRONG LINK REQUIRED, not a bare mention (same reasoning as the goal-child leg above).
          # A bare `#<n>` cannot tell "the PR that IMPLEMENTS the issue" from "a PR that NAMES it
          # as a sibling seam". The keyword set is exactly what agent-runtime#32/#34 makes
          # `finalize` guarantee, so this predicate meets that fix rather than racing it.
          # ⚠ MUST match what `finalize` accepts, or PRs strand. Same grammar as the goal-child
          # leg: verb keywords OR the line-anchored `Issue:` trailer.
          dhit="$(jq -r --argjson n "$dn" --arg default_branch "$default_branch" \
            '[.[] | select(.baseRefName == $default_branch)
                  | select((((.body // "") | test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($n)\\b"; "i")))
                        or (((.body // "") | test("(?m)^[ \\t]*issue:[ \\t]*#\($n)\\b"; "i"))))] | length' <<<"$dbmerged")" || dhit=0
          # Reported, never silent: a merged PR MENTIONS it but no strong link ⇒ ambiguous, held.
          dmention="$(jq -r --argjson n "$dn" --arg default_branch "$default_branch" \
            '[.[] | select(.baseRefName == $default_branch) | select((.body // "") | test("#\($n)\\b"))] | length' <<<"$dbmerged")" || dmention=0
          dref="$(jq -r --argjson n "$dn" '[.[] | select(test("#\($n)\\b"))] | length' <<<"$dbopen")" || dref=0
          # merged PR into the default branch cites the issue AND no OPEN PR still references it
          # (an open follow-up round means live work — not closeable yet)
          if [ "${dhit:-0}" -gt 0 ] && [ "${dref:-0}" -eq 0 ]; then
            # homelab#1472: fire ONCE per merge, not once per tick. A multi-round tracking
            # issue (`Implements #N`, deliberately non-closing) stays OPEN and in-progress/review
            # for its whole life, so "merged strong link ∧ no open PR" is TRUE on every tick after
            # every merge — including while the NEXT round is already riding (no PR yet). The
            # oracle-fleet#397 night: 8 near-identical closeout sessions in 40 min against a live
            # r6 pod. The tell that somebody already acted on the merge is a CLAIM newer than it:
            # the newest `agent/in-progress` labeled event post-dates the newest strong-link
            # merge ⇒ the closeout play (or the human) already re-queued and a round re-claimed.
            # That state is the ride's / C4-C5's (IL-T29 resume on a strike), not C6's. Derived
            # from GitHub state per tick (the #829 aging shape) — no marker written, no reader
            # added to the authoring surface. Unreadable probe ⇒ HOLD + report (rule #6): a
            # legitimate closeout waits one tick; a redundant ride is the write we refuse.
            dmerged_at="$(jq -r --argjson n "$dn" --arg default_branch "$default_branch" \
              '[.[] | select(.baseRefName == $default_branch)
                    | select((((.body // "") | test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($n)\\b"; "i")))
                          or (((.body // "") | test("(?m)^[ \\t]*issue:[ \\t]*#\($n)\\b"; "i"))))
                    | .mergedAt // empty] | sort | last // ""' <<<"$dbmerged")" || dmerged_at=""
            dclaim_rc=0; dclaim_raw="$(gh api "repos/${slug}/issues/${dn}/events" --paginate 2>/dev/null)" || dclaim_rc=$?
            dclaim=""
            if [ "$dclaim_rc" -eq 0 ]; then
              dclaim="$(jq -r '[.[]? | select(.event == "labeled" and (.label.name // "") == "agent/in-progress") | .created_at] | sort | last // ""' <<<"${dclaim_raw:-null}" 2>/dev/null)" || dclaim_rc=1
            fi
            if [ "$dclaim_rc" -ne 0 ] || [ -z "$dmerged_at" ]; then
              orphans="${orphans}[$repo] ⏳ issue #${dn} — IL-G06 merged-closeout HELD this tick: the merge time or the issue's label events are unreadable (rule #6 — a closeout waits, a redundant ride is never dispatched blind; homelab#1472)\n"
            elif [ -n "$dclaim" ] && [ "$(jq -rn --arg a "$dclaim" --arg b "$dmerged_at" '$a > $b')" = "true" ]; then
              orphans="${orphans}[$repo] ⏳ issue #${dn} — merged strong-link PR already CLAIMED since the merge (agent/in-progress at ${dclaim} > merged ${dmerged_at}): the closeout for that merge is spent and the current round is the ride's / C4-C5's — no merged-closeout unit (homelab#1472)\n"
            else
              c6db="${c6db}${dn}\n"; c6db_nums="${c6db_nums}${dn} "
            fi
          elif [ "${dmention:-0}" -gt 0 ] && [ "${dhit:-0}" -eq 0 ]; then
            orphans="${orphans}[$repo] ⛔ issue #${dn} — a merged PR into ${default_branch} MENTIONS it but does not IMPLEMENT/CLOSE it (sibling-seam citation, not a closeout). Held: verify by hand, then hand-close.\n"
          fi
        done
      else
        echo "  [$repo] PROBE_FAILED reading merged/open PRs — IL-G06 default-branch closeout skipped this tick (rule #6)" >&2
      fi
    fi
    # <<<REPLAY:il-g06-detect<<<
    # TRACKS rule 1 (open-PR bound) needs the count BEFORE the queued loop; the merge-path
    # clauses below reuse this same fetch (moved up 2026-08-03, ADR-097 — do not re-fetch).
    # mergeStateStatus is REQUIRED here: the FU-124 nudge below selects on it, and gh returns a
    # field it was not asked for as absent -> jq reads null -> the selector matched nothing, ever
    # (found 2026-08-05; the nudge had been silently falling back to the GitHub cron it exists to
    # stop depending on). Adding a selector field without adding it to --json is the failure mode.
    # `reviewDecision` is the nudge's OTHER selector field since #1649 (the merge-ready half of
    # leg 1's predicate) — same rule: it is in this fetch, and a selector added without it here
    # would match nothing.
    # ⚠ It happened AGAIN the very next commit to touch a selector: 671a053 (2026-08-02) scoped
    # the changes-requested clause on .author.login WITHOUT adding author here — the clause
    # matched NOTHING for four days (fixed 2026-08-06, with headRefName added for the FU-143
    # goal exclusions in the same breath). When you touch a jq selector, read this fetch first.
    # `body` is fetched for the FU-146 per-item hold: it carries the `Implements #<n>` line that
    # agent-runtime#34 now guarantees, which is the only reliable PR-to-issue key (branch names
    # are not — circles#31 rode `fix/p0-bake-resolution`, #32 rode `fix/32-p0-page-sunburst`).
    # prsjson_fetch_rc (homelab#3048): 0 only when the list was read AND parsed. A failed read falls
    # back to '[]', which the fleet-fault un-latch would otherwise read as "no open PR" (a vacuous CI leg).
    # >>>REPLAY:scan-reads-pr>>>
    prsjson_fetch_rc=0
    prsjson="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,reviewDecision,autoMergeRequest,mergeStateStatus,author,headRefName,body,baseRefName,headRefOid 2>/dev/null)" || { prsjson_fetch_rc=1; prsjson='[]'; }
    jq -e . >/dev/null 2>&1 <<<"${prsjson:-null}" || { prsjson_fetch_rc=1; prsjson='[]'; }
    scan_reads_note "$openall_fetch_rc" "$prsjson_fetch_rc"   # the pass's read status (homelab#4768)
    # <<<REPLAY:scan-reads-pr<<<
    # TRACKS rule 1 counts ARMED PRs only. The bound exists because updater churn is
    # O(open PRs x merges) — and the updater only ever touches armed PRs (the nudge below selects
    # autoMergeRequest != null; un-armed PRs are "invisible to the merge path", FU-079). Counting
    # un-armed PRs charged the budget for work the updater never does: circles' twelve human-gated
    # research/comparison PRs held issue #17 out of dispatch indefinitely, silently, on 2026-08-05.
    # A parked PR awaiting a human is not churn — it is the human gate doing its job.
    # homelab#849: per-base count. Armed PRs against one base do not churn against another base's
    # issues — master merges never re-base a goal/** child, and goal/** merges never re-base a
    # master PR. Map baseRefName → count of armed PRs, as newline-separated "base|count" lines.
    # FU-199 / #1240 CAP SPLIT: only machine-flowing PRs (reviewDecision == "APPROVED") count
    # toward REPO_PR_CAP. Codeowner-parked PRs (reviewDecision == "REVIEW_REQUIRED" AND
    # mergeStateStatus == "BLOCKED") count toward REPO_BLOCKPARK_CAP instead.
    # A park is REVIEW_REQUIRED whether GitHub reports it BLOCKED (current) or BEHIND (master
    # moved and the updater left it — homelab#887's park-skip makes BEHIND the park's steady
    # state); either way it waits on the codeowner and counts here, never against REPO_PR_CAP.
    # >>>REPLAY:per-base-counts>>>
    per_base_armed="$(jq -r '[.[] | select(.autoMergeRequest != null) | select(.reviewDecision == "APPROVED")]
      | group_by(.baseRefName)
      | map("\(.[0].baseRefName)|\(length)")
      | .[]' <<<"$prsjson")"
    per_base_blockpark="$(jq -r '[.[] | select(.autoMergeRequest != null) | select(.reviewDecision == "REVIEW_REQUIRED") | select(.mergeStateStatus == "BLOCKED" or .mergeStateStatus == "BEHIND")]
      | group_by(.baseRefName)
      | map("\(.[0].baseRefName)|\(length)")
      | .[]' <<<"$prsjson")"
    # <<<REPLAY:per-base-counts<<<
    # ── the LANE MAP for this repo (ADR-125) ────────────────────────────────────────────────
    # Recorded HERE because this is the one point in the pass where both sources are already in
    # hand and cost nothing more: `openall` carries every open issue's body (the `Base:` line the
    # #849 cap reads) and `prsjson` carries every open PR's `baseRefName`. The dispatch loop runs
    # after this pass and only READS the map — see §LANES at the top of this file for the shape
    # and the fail-safe fallback chain. No new API call and no second `Base:` grammar: the read is
    # `agents/issue_body.py` (ADR-122 (3)), the same parser the queued clause runs on these bodies.
    # >>>REPLAY:unit-lane-record>>>
    unit_lane_default_record "$repo" "$default_branch"
    # A malformed block records NO lane for the issue — the map's documented fallback chain then
    # lands it on the repo default, exactly as an issue with no `Base:` line. Safe by construction:
    # the map is read-only routing, and the DISPATCH of that same issue is held outright by the
    # malformed gate in the queued clause below (rule #6 lives at the write, not here).
    _lane_rows=""
    while IFS='|' read -r _lin _lib; do
      [ -n "$_lin" ] || continue
      _liv="$(ib_get Base "${repo:-}#${_lin}" "$(ib_body "$_lib")")" || _liv=""
      _lane_rows="${_lane_rows}issue-${_lin}|${_liv}
"
    done <<EOF_LANEROWS
$(ib_rows "$openall")
EOF_LANEROWS
    while IFS='|' read -r _litem _lbase; do
      [ -n "$_litem" ] || continue
      unit_lane_record "$repo" "$_litem" "${_lbase:-$default_branch}"
    done <<EOF
${_lane_rows}
$(printf '%s' "$prsjson" | jq -r '.[] | "pr-\(.number)|\(.baseRefName // "")"' 2>/dev/null || true)
EOF
    # <<<REPLAY:unit-lane-record<<<
    # ADR-097 project-WIP predicate (was binary WIP=1; found live meta-8: two dispatchers raced
    # #52 inside one scan window; 2026-07-21 #55: two CRON ticks raced through the phase=Running
    # filter while a kata pod sat Pending — so the probe counts everything non-terminal): the
    # live-pod COUNT feeds the ceiling (hold everything at ≥ REPO_MAX_WIP) and the AGENT_WIP_LIMIT
    # the dispatch passes down (live+1 — the launcher pre-flight belt matches the raise, and a
    # stale count only ever DEFERS: the belt refuses, the next scan recomputes).
    # Probe-first: a FAILED pod probe leaves the units flowing at wip_allow=1 (belt-only — the
    # parallel raise NEVER rides a dead probe; rule #6).
    # Fixerless (context-only) repos never run workers and have no ns RBAC — probing them is a
    # guaranteed per-tick FAILED warning (snore-recorder, 2026-08-02), so skip, don't probe.
    # WIPPODS_JSON MUST reset with them (FU-146, 2026-08-06): it is only assigned inside the elif
    # below, so a repo with no dispatchable work leaves the PREVIOUS repo pods in scope. Nothing
    # read it across repos before the per-item hold did; resetting closes that hole at the source.
    # `wippods_ok` = the pod list was read AND parsed. The WIP ceiling keeps its fail-open
    # normalization below; the writer-less footprint release (`busy-fps-writerless`) needs a read
    # it can trust, so it keys off this flag and holds every footprint without it (rule #6).
    wip_busy=""; wip_allow=1; WIPPODS_JSON=""; wippods_ok=""
    if [ -z "$dispatchable" ]; then
      :
    elif WIPPODS_JSON="$("$KUBECTL" $KUBE -n "$repo" get pods -l app=agent-session,project="$repo" \
          --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json 2>/dev/null)"; then
      if jq -e '.items | type == "array"' >/dev/null 2>&1 <<<"${WIPPODS_JSON:-null}"; then wippods_ok=1; else WIPPODS_JSON='{"items":[]}'; fi
      # ZOMBIE REAP belt (2026-07-21 — the 3-day post-#56 stall): a pod whose agent container
      # terminated but whose sidecar lives (pre-native-sidecar dind) is phase=Running yet holds
      # no work — it wedges this hold AND the launcher WIP=1 forever. Reap when the agent
      # finished >30min ago (in-pod bookkeeping/stats/transcripts are long out by then; the
      # margin keeps a just-finished pod readable per the meta-2 rule), and never count it busy.
      for z in $(printf '%s' "$WIPPODS_JSON" | jq -r '.items[]
          | select([.status.containerStatuses[]? | select(.name == "agent") | .state.terminated
                    | select(. != null and (.finishedAt | fromdateiso8601) < (now - 1800))] | length > 0)
          | .metadata.name'); do
        echo "  [$repo] reaping zombie worker ${z} (agent terminated >30m ago; sidecar held the pod Running)"
        "$KUBECTL" $KUBE -n "$repo" delete pod "$z" --ignore-not-found >/dev/null 2>&1 || true
      done
      # NB the null-strip is LOAD-BEARING: a RUNNING agent container yields .state.terminated
      # = null, and [null] has length 1 — without select(.!=null) every Running ride was
      # invisible to this hold (only Pending pods held the queue), so each tick burned a
      # sonnet deferral session against the launcher belt (found 2026-08-02, issue-96 churn).
      live="$(live_worker_pod_count "$WIPPODS_JSON")"
      case "${live:-}" in ''|*[!0-9]*) live=0;; esac
      if [ "$live" -ge "$REPO_MAX_WIP" ]; then
        wip_busy=1
      else
        wip_allow=$((live + 1))
      fi
    else
      # Rule #6: a dead probe must not read as calm — the launcher belt still refuses, but say so.
      echo "  [$repo] ⚠ WIP pod probe FAILED (kubectl error) — units flow at wip=1, launcher belt only"
    fi
    # >>>REPLAY:session-belt>>>
    # FU-146 session-currency belt (homelab#153 five-dispatch storm): a RUNNING
    # `coordinator-<repo>-<item-key>` session pod in the LOOP ns means a coordinator ITEM session
    # is riding that unit — hold it everywhere the worker-per-item hold fires. A coordinator
    # session runs 6–10 min of triage before (or without ever) spawning a worker pod, so the
    # worker-only per-item hold is blind to it; that blindness let `queued-dispatch` re-fire while
    # `agent/queued` still stood and let `c4c5-redispatch` read the mid-triage footprint as
    # abandonment (five sessions, one issue, 11 minutes).
    # Probed ONCE per repo in the loop ns (the ns sessions actually run in — `agent-coordinator`
    # for the global scan, `<stack>-agents` under perStack, the same ns the scan pod itself lives
    # in). Probe-failure direction MATCHES the WIP belt: a dead probe does not read as calm, but
    # it must not invent a hold either — units flow and the launcher's atomic gate is the backstop
    # (rule #6, exactly what the wip_busy else-branch above does).
    # `sess_busy` = newline-joined item keys (issue-N / pr-N) with a live session pod; `sess_nums`
    # = space-joined ISSUE numbers only, for the c4c5 selector's `$sess` exclusion.
    # `sess_ok` = the session-pod list was read AND parsed (read by `busy-fps-writerless`, which
    # holds every footprint without it — a dead probe must not read as "no session riding it").
    sess_busy=""; sess_nums=""; sess_ok=""
    if [ -z "$dispatchable" ]; then
      :
    elif SESSPODS="$("$KUBECTL" $KUBE -n "${LOOP_NS:-agent-coordinator}" get pods -l app=agent-coordinator \
          --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json 2>/dev/null)"; then
      if jq -e . >/dev/null 2>&1 <<<"${SESSPODS:-null}"; then sess_ok=1; else SESSPODS='{"items":[]}'; fi
      # Full-name match, not a bare prefix: `coordinator-circles-` must not capture
      # `coordinator-circles-iac-…` (a repo name that is another's prefix).
      sess_busy="$(printf '%s' "$SESSPODS" | jq -r --arg repo "$repo" '
          [.items[]? | (.metadata.name // "")
           | select(test("^coordinator-" + $repo + "-(issue|pr)-[0-9]+$"))
           | sub("^coordinator-" + $repo + "-"; "")] | .[]' 2>/dev/null || true)"
      sess_nums="$(printf '%s\n' "$sess_busy" | sed -n 's/^issue-//p' | tr '\n' ' ')"
    else
      echo "  [$repo] ⚠ coordinator session-pod probe FAILED (kubectl error) — FU-146 session belt off this tick; the launcher atomic gate is the backstop" >&2
    fi
    sess_holds() {   # $1 = item key (issue-N / pr-N); 0 = a coordinator session is riding it
      [ -n "$sess_busy" ] || return 1
      grep -qx -- "$1" <<< "$sess_busy"
    }
    # <<<REPLAY:session-belt<<<
    # >>>REPLAY:busy-fps-writerless>>>
    # A WRITER-LESS in-progress issue holds no sibling (the dead-ride limbo, 2026-11-16: goal
    # children #3303/#3308 lost their worker pods ~25 min into the ride with no terminal record,
    # and #3308's footprint held the unrelated queued #3420 for 3.5 days). The ADR-097 hold exists
    # to keep two WRITERS off one surface; an issue with nobody writing has no write surface to
    # protect. The predicate is the scan's own no-live-writer test, ridden, not re-derived:
    #   • no live worker pod for the issue — `live_worker_pod_count` (agents/kube.sh) over the
    #     WIP probe's list narrowed to `issue-<n>-` pods (the C4/C5 selector's naming key);
    #   • no open PR strongly linking it — `strong_link_count` ($STRONG_LINK_JQ), any base;
    #   • no coordinator item session riding it — `sess_holds` (FU-146: the session applies the
    #     label, then triages for minutes before the worker pod exists);
    #   • quiet past C4C5_PERSIST_S (`updatedAt`) — the same transition-race guard the phantom
    #     belt uses, so the window between label write and pod create never releases;
    #   • not `agent/error` / `agent/blocked` — a human owns those, and an errored issue keeps
    #     its footprint by design (the inprog-selector comment above).
    # FAIL CLOSED: an unreadable pod list, session list or open-PR list, an unreadable timestamp,
    # or a jq error keeps EVERY footprint exactly as before. Only the sibling hold changes — the
    # issue's own C4/C5 report, belt, unit and class row are untouched (it stays in $inprog), and
    # the footprint is NOT scoped by base (a separate design call).
    if [ -n "${wippods_ok:-}" ] && [ -n "${sess_ok:-}" ] && [ "${prsjson_fetch_rc:-1}" -eq 0 ] && [ -n "${busy_fp_rows:-}" ]; then
      bw_now="$(date -u +%s)"; bw_fps=""
      while IFS='|' read -r _bwn _bwt; do
        [ -n "$_bwn" ] || continue
        _bwkeep=1
        _bwpods="$(jq -c --arg p "issue-${_bwn}-" '{items: [.items[]? | select((.metadata.name // "") | contains($p))]}' <<<"$WIPPODS_JSON" 2>/dev/null)" || _bwpods=""
        _bwlive=""; [ -n "$_bwpods" ] && _bwlive="$(live_worker_pod_count "$_bwpods")"
        _bwpr="$(strong_link_count "$_bwn" "$prsjson" "")" || _bwpr=""
        _bwst="$(jq -r --argjson n "$_bwn" --argjson now "$bw_now" '
            [.[] | select(.number == $n)] | first // {}
            | ((.labels // []) | map(.name)) as $L
            | ((.updatedAt // "") | fromdateiso8601? // null) as $s
            | "\(if $s == null then -1 else ($now - $s) end)|\(($L | index("agent/error")) != null or ($L | index("agent/blocked")) != null)"' <<<"$inprog" 2>/dev/null)" || _bwst=""
        _bwage="${_bwst%%|*}"; _bwhuman="${_bwst#*|}"
        case "$_bwage" in ''|*[!0-9-]*) _bwage=-1;; esac
        if [ "${_bwlive:-x}" = 0 ] && [ "${_bwpr:-x}" = 0 ] && [ "$_bwhuman" = false ] \
           && [ "$_bwage" -ge "$C4C5_PERSIST_S" ] && ! sess_holds "issue-${_bwn}"; then
          _bwkeep=""
        fi
        if [ -n "$_bwkeep" ]; then
          bw_fps="${bw_fps}${_bwt}
"
        else
          orphans="${orphans}[$repo] ⏳ footprint NOT holding siblings — in-progress issue #${_bwn} has no live writer (no worker pod, no item session, no open PR; untouched past the $(( C4C5_PERSIST_S / 60 ))m guard): its \`Touches:\` (${_bwt}) leaves the ADR-097 hold set this pass. Its own C4/C5 handling is unchanged.\n"
        fi
      done <<EOF_BUSYFPS_WL
${busy_fp_rows}
EOF_BUSYFPS_WL
      busy_fps="$bw_fps"
    fi
    # <<<REPLAY:busy-fps-writerless<<<
    # Per-repo AGENT_WIP_LIMIT for whatever unit the spawn block picks for this repo (units are
    # stack-pooled there, so carry the per-repo value out of the loop).
    wipmap="${wipmap}${repo} ${wip_allow}\n"
    # >>>REPLAY:dead-ride-record>>>
    # DEAD-RIDE RECORD (islands/launch/specs/outcome.md LAUNCH-OUTCOME-STRIKE-COMMENT): a ride whose
    # pod died hard (no AGENT_RUN_STATS — finalize never ran) after its launcher was already gone
    # left NO terminal record, so the issue sat `agent/in-progress` with nothing to decide on.
    # agents/ride-ended.sh runs the LAUNCHER's own classifier + comment blocks over every such pod —
    # one emitter, write-once by `session=<pod>`; it never races a live launcher (settle window).
    # Placed BEFORE the janitor, and the janitor below spares a Failed pod until its agent
    # container ended RIDE_ENDED_JANITOR_S ago (default 3600s, > the 600s settle window), so every
    # dead ride gets several passes of being read — a deadline kill included (the pod's Failed
    # moment is startTime + activeDeadlineSeconds, past any startTime-only grace). Fixer repos only
    # (a fixerless repo runs no rides and its ns grants no reads); writes only under --spawn.
    if [ -n "$dispatchable" ] && [ -n "$SPAWN" ]; then
      KUBECTL="$KUBECTL" KUBE="${KUBE:-}" bash "${HERE}/ride-ended.sh" "$repo" \
        || echo "  [$repo] ⚠ dead-ride record pass failed — the next pass retries" >&2
    fi
    # COMPLETED-POD JANITOR (2026-07-22 — the #41/#63 scratch-pool exhaustion): a Completed ride
    # pod pins its GENERIC EPHEMERAL docker-lib PVC (20Gi longhorn-scratch each) until the POD
    # object is deleted — 8 kept-for-reading pods held ~160Gi, the pool filled, and every new
    # ride's volume FAULTED at replica-scheduling ("insufficient storage"), wedging pods in Init
    # while both the WIP probe (fail-open) and the launcher belt let more spawn into the trap.
    # Transcripts/stats upload to S3 in-pod before exit. 30min grace (was 2h): on 2026-07-25
    # nine rides inside 2h held 9x20Gi scratch allocations and pushed BOTH bulk-tier disks past
    # the scheduling cap — new scratch PVCs faulted (ReplicaSchedulingFailure) and wedged every
    # subsequent ride+worker Init. The grace only protects log reads; stats/transcripts are in S3.
    # FU-116: Failed pods leak their ephemeral docker-lib PVCs exactly like Succeeded ones (one
    # r1 PVC sat Bound 18h, regressing the #41/#63 scratch-pool-exhaustion fix) — janitor BOTH
    # terminal phases. Failed gets a longer grace (2h vs 30min): a hard-died ride may not have
    # uploaded transcripts, so its pod log is briefly the only forensics. The Failed grace ALSO
    # counts from the agent container's end (no end recorded → startTime): the dead-ride pass above
    # reads a Failed pod only after its settle window, so a startTime-only grace deleted every ride
    # that died past ~1h50m — every deadline kill — before any pass could read it.
    for c in $("$KUBECTL" $KUBE -n "$repo" get pods -l app=agent-session,project="$repo" \
        -o json 2>/dev/null | jq -r --argjson fend "${RIDE_ENDED_JANITOR_S:-3600}" '.items[]
        | select(.status.phase == "Succeeded" or .status.phase == "Failed")
        | .status.phase as $p
        | (.status.startTime // "1970-01-01T00:00:00Z") as $st
        | select(($st | fromdateiso8601) < (now - (if $p == "Failed" then 7200 else 1800 end)))
        | select($p != "Failed"
                 or ((([.status.containerStatuses[]? | select(.name == "agent") | .state.terminated.finishedAt
                       | select(. != null)] | first) // $st) | fromdateiso8601? // 0) < (now - $fend))
        | .metadata.name' 2>/dev/null); do
      echo "  [$repo] janitor: deleting terminal ride pod ${c} (releases its ephemeral scratch PVC)"
      "$KUBECTL" $KUBE -n "$repo" delete pod "$c" --ignore-not-found >/dev/null 2>&1 || true
    done
    # <<<REPLAY:dead-ride-record<<<
    # FU-090 visibility slice: bot-authored issues without `agent-fix` are harvested/drafted work
    # awaiting HUMAN triage (TICK-LOG §Loop-safety breaker #1 keeps them inert) — surface them so
    # they never rot silently.
    # ⚠ A POST-LAUNCH BUCKET IS NOT A SPROUT (ADR-102, homelab#207). It is bot-authored and carries
    # no `agent-fix`, so it matches this slice exactly — and it is a CONTAINER, not work. Left in,
    # every goal would add a permanent line to a report whose whole purpose is "these are rotting,
    # triage them", and the report's own instruction (label agent/queued to adopt (ADR-122 (2), #1432)) would
    # dispatch a worker against an issue with nothing to build. Its children are the work, and they
    # appear here on their own when they land inert.
    # ── UNBLOCKED-UNLABELED rides the SAME fetch (homelab#226) ────────────────────────────────
    # ONE `gh issue list`, two derivations — the App's GraphQL pool is what this loop runs out of
    # (FU-084), and the two slices want the same page of issues. The sentinel spans BOTH because
    # the property worth pinning is that an issue lands in exactly ONE class: the sharper line
    # (its gate resolved) must not also appear as a generic 🌱 row, or the promotion buys nothing.
    #
    # WHAT IT CATCHES (the 2026-08-09 miss, homelab#226). oracle-fleet#225 + oracle-iac#322 were
    # filed unlabelled behind oracle-fleet#215 and sat 12h after #215 closed, because nothing
    # anywhere watches "the gate cleared and the issue is still inert": the needs-meta
    # `unlabeled >24h` clause covers PLATFORM repos only, and the 🌱 slice below shows an
    # unlabelled stack issue exactly the same before and after its blockers close.
    #
    # ⚖ REPORT-ONLY, never an auto-queue. The FU-090 human gate is the point (breaker #1); what
    # was missing is VISIBILITY of a resolved gate, not permission to walk through it.
    #
    # NOT AUTHOR-FILTERED, deliberately — and this is the whole lesson of the issue. The 🌱 slice
    # is bot-only, which is precisely why a JAIL-authored chain was invisible to it; an
    # author allowlist here (`is_bot or <the operator's login>`) would re-narrow the same way the
    # 2026-08-08 agent-runtime fix did, and would go silently blind the day a handle changes. The
    # author rides the LINE instead, where a reader can weigh it. The `blockedBy`-edge requirement
    # is what keeps this quiet: the permanent unlabelled residents (Renovate's Dependency
    # Dashboard, the responder's report-only `alert-fp:` records) carry no dependency edges and so
    # can never match, without this clause needing to know their names.
    #
    # `blockedBy` NODES CARRY THEIR OWN `state` on the list read (verified live 2026-08-09 against
    # this repo's #207/#208), so "all blockers closed" costs zero extra calls. The queued loop
    # above still probes each dep with `gh issue view` because it needs what the nodes do NOT
    # carry — `stateReason` (NOT_PLANNED ⇒ stale premise) and the dep's own edges (cycles).
    # >>>REPLAY:sprout-report>>>
    inert="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" \
      --json number,title,author,labels,createdAt,blockedBy 2>/dev/null)" || inert='[]'
    jq -e . >/dev/null 2>&1 <<<"${inert:-null}" || inert='[]'
    # Unlabelled = no `agent*` label at all, the same predicate meta-needs-attention.sh clause 3
    # uses on platform repos (no clause of any kind can reach such an issue). >24h so a chain
    # filed and labelled inside one working session never flickers through the report.
    unb="$(printf '%s' "$inert" | jq -c --arg cutoff "$(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%SZ)" \
      '[ .[]
         | select(([.labels[].name | select(startswith("agent"))] | length) == 0)
         | select((.createdAt // "") < $cutoff)
         | select((((.blockedBy.nodes // []) | length) > 0)
              and (([(.blockedBy.nodes // [])[] | select(.state != "CLOSED")] | length) == 0)) ]' 2>/dev/null)" || unb='[]'
    jq -e . >/dev/null 2>&1 <<<"${unb:-null}" || unb='[]'
    unblines="$(printf '%s' "$unb" | jq -r '.[]
      | "  issue #\(.number) — \(.title) (by \(.author.login // "?"); blockers all closed: \([(.blockedBy.nodes // [])[] | "#\(.number)"] | join(", ")))"' 2>/dev/null)" || unblines=""
    [ -n "$unblines" ] && orphans="${orphans}[$repo] 🔓 UNBLOCKED-UNLABELED — every blocked-by edge is closed and the issue is still unlabelled >24h (FU-090 gate stands: label agent/queued to adopt (ADR-122 (2), #1432), or close it):\n${unblines}\n"
    unbnums="$(printf '%s' "$unb" | jq -c '[.[].number]' 2>/dev/null)" || unbnums='[]'
    # The backlog inventory (homelab#405 → ADR-109): `agent-fix` without any `agent/*` state is
    # ORDINARY BACKLOG — suitable, deliberately unreleased — not an anomaly. The state's real
    # defect was having NO reader (#369 sat adopted-and-buried); the reader it needs is an
    # AGGREGATE (count + oldest), so standing items never re-scroll as per-issue nags (the
    # oracle-fleet track/* set is this state's designed use). Per-issue expansion is the
    # operator's `devbox run board -- <stack> --full`. The oldest is named by DATE, not age —
    # a replayed report must be byte-stable (fixtures pin this line).
    # Predicate unchanged: agent-fix ∧ ¬(any label starting with "agent/").
    # Disjoint from 🌱 by construction (sprout requires ¬agent-fix).
    adopted="$(printf '%s' "$inert" \
      | jq -r '[.[]|(.labels|map(.name)) as $L|select(($L|index("agent-fix")) and (($L|any(startswith("agent/")))|not))]
        | select(length > 0)
        | (sort_by(.createdAt)[0]) as $old
        | "\(length) suitable-unqueued (oldest #\($old.number) since \(($old.createdAt // "unknown")[0:10]))"' 2>/dev/null || true)"
    if [ -n "$adopted" ]; then
      orphans="${orphans}[$repo] ⏸ backlog: ${adopted} — agent-fix without a state label; ordinary backlog (ADR-109), expand: devbox run board -- <stack> --full\n"
      item_class_push "$repo" "aggregate" "backlog-aggregate" "operator" "${default_branch:-}"
    fi
    # FU-090 visibility slice: bot-authored issues without `agent-fix` are harvested/drafted work
    # awaiting HUMAN triage (TICK-LOG §Loop-safety breaker #1 keeps them inert) — surface them so
    # they never rot silently. Anything the clause above already named is EXCLUDED: same issue,
    # sharper line, reported once.
    # ⚠ A POST-LAUNCH BUCKET IS NOT A SPROUT (ADR-102, homelab#207). It is bot-authored and carries
    # no `agent-fix`, so it matches this slice exactly — and it is a CONTAINER, not work. Left in,
    # every goal would add a permanent line to a report whose whole purpose is "these are rotting,
    # triage them", and the report's own instruction (label agent/queued to adopt (ADR-122 (2), #1432)) would
    # dispatch a worker against an issue with nothing to build. Its children are the work, and they
    # appear here on their own when they land inert.
    sprouts="$(printf '%s' "$inert" \
      | jq -r --argjson skip "$unbnums" '[.[]|select((.author.is_bot == true) and (((.labels|map(.name))|index("agent-fix"))|not) and ((.title|startswith("post-launch:"))|not) and (.number as $n | ($skip|index($n)) == null))|"  issue #\(.number) — \(.title) (by \(.author.login))"]|.[]' 2>/dev/null || true)"
    [ -n "$sprouts" ] && orphans="${orphans}[$repo] 🌱 bot-authored, awaiting human triage (FU-090 gate — label agent/queued to adopt (ADR-122 (2), #1432)):\n${sprouts}\n"
    # ── UNBOUND SPROUT BELT (S6 child 4) ──────────────────────────────────────────────────────
    # Report-only class: an OPEN issue that (a) was authored by the loop identity OR carries a
    # line-anchored lineage cue at body head, AND (b) has NO native parent (issue.parent null).
    # Capped at 10 reports/scan. No label, no writes, never auto-link.
    if [ "${openall_fetch_rc:-0}" = 0 ] && jq -e . >/dev/null 2>&1 <<<"${openall:-null}" && jq -e . >/dev/null 2>&1 <<<"${inert:-null}"; then
      unbound="$(printf '%s' "$openall" | jq -r '
        [.[] | .number as $n
         | (.body // "") as $b
         | (.author.is_bot // false) as $is_bot
         | select(.parent == null)
         | (if $is_bot then "bot-authored"
            elif ($b | test("\\AHarvested from ")) then "Harvested from"
            elif ($b | test("\\ASplit off from ")) then "Split off from"
            elif ($b | test("\\ABelt for ")) then "Belt for"
            elif ($b | test("\\ACause: #")) then "Cause: #"
            else "" end) as $cue
         | select($cue != "")
         | "  🧬 UNBOUND SPROUT #\($n) (cue: \($cue)) — \(.title)"
        ] | .[:10] | .[]
      ' 2>/dev/null || true)"
      [ -n "$unbound" ] && orphans="${orphans}[$repo] 🧬 UNBOUND SPROUTS — no native parent; bind to origin or state standalone:\n${unbound}\n"
    else
      orphans="${orphans}[$repo] ⚠ PROBE-FAILED (openall / inert) — unbound-sprout belt skipped this tick (rule #6)\n"
    fi
    # <<<REPLAY:sprout-report<<<
    # ── RETIRED-FORMAT `Depends-on:` lint (homelab#226) ───────────────────────────────────────
    # FU-111 retired the body-line reader on 2026-08-07; the meta seat wrote one on 2026-08-08
    # (oracle-fleet#225) and the sequencing it encoded could never fire, because nothing reads that
    # line any more and nothing said so. Inert prose that LOOKS like a dependency is worse than no
    # dependency at all — the author stops looking. Report-only and level-triggered: it clears when
    # the body is rewritten as a native edge.
    # ⚠ The bullet form is matched on purpose: TICK-LOG 2026-07-30 recorded a markdown-bulleted
    # `- Depends-on:` slipping a `^[ \t]*depends-on:` regex while reading, to a human, exactly like
    # a dependency. A lint that misses the shape that already fooled someone is not a lint.
    # >>>REPLAY:depends-on-retired>>>
    depold="$(printf '%s' "$openall" | jq -r '[.[]
      | select((.body // "") | test("(?mi)^[ \\t]*(?:[-*+][ \\t]*)?depends-on:[ \\t]*\\S"))
      | "  issue #\(.number) — \(.title)"] | .[]' 2>/dev/null)" || depold=""
    [ -n "$depold" ] && orphans="${orphans}[$repo] ⚠ RETIRED FORMAT: a \`Depends-on:\` body line gates NOTHING (FU-111 retired the reader 2026-08-07 — native blocked-by edges are the only reader). Re-author it: gh api -X POST repos/${slug}/issues/<n>/dependencies/blocked_by -F issue_id=<the BLOCKER's numeric id>, then delete the line:\n${depold}\n"
    # <<<REPLAY:depends-on-retired<<<
    # ── BODY-TOUCHES MISMATCH (homelab#808) — report-only ──────────────────────────────────────
    # An issue body may mandate a deliverable path that its own `Touches:` footprint does not
    # reach — "add a shared helper `agents/foo.sh`" with a `Touches:` that names no plausible
    # target prefix. Nothing checks this today. Report-only, no label, no gate: an omitted
    # Touches already means exclusive, and the mismatch may be a deliberate re-scope a human
    # should read, not a machine block.
    # No false positive when a `Touches:` prefix covers the path by directory or glob (e.g.,
    # `agents/` covers `agents/foo.sh`).
    # >>>REPLAY:body-footprint-mismatch>>>
    if [ "${openall_fetch_rc:-0}" = 0 ] && jq -e . >/dev/null 2>&1 <<<"${openall:-null}"; then
      bfm_lines=""
      # Extract Touches footprint and backtick-quoted paths for each issue, then check coverage.
      # ADR-122 (3): the footprint comes from the ONE parser; jq keeps only what is NOT a body
      # grammar — the backtick-quoted paths this clause compares against. NOTE (behaviour, called
      # out deliberately): the old regex read the FIRST `Touches:` line, the parser returns the
      # legacy UNION (`flatten | join(",")`) — the same value the queued clause actually enforces.
      # A body with two `Touches:` lines therefore reports against its whole declaration now, which
      # is the enforcing reader's semantics; report-only either way.
      while IFS='|' read -r bfmn bfmb bfmp; do
        [ -n "$bfmn" ] || continue
        bfmt="$(ib_get Touches "${repo:-}#${bfmn}" "$(ib_body "$bfmb")")" || continue   # malformed → already reported+held
        [ -n "$bfmt" ] && [ "$bfmt" != "*" ] || continue
        uncovered=""; oldifs="$IFS"; IFS=','
        for path in $bfmp; do
          if ! fp_conflict_strict "$bfmt" "$path"; then
            uncovered="${uncovered} \`${path}\`"
          fi
        done
        IFS="$oldifs"
        [ -n "$uncovered" ] && bfm_lines="${bfm_lines}  issue #${bfmn} — body paths${uncovered} not covered by declared \`Touches:\` (${bfmt})\n"
      done <<< "$(printf '%s' "$openall" | jq -r '
        [.[] | .number as $n
         | (.body // "") as $b
         | select($b != "")
         | ([$b | scan("`([a-zA-Z0-9._/*-][a-zA-Z0-9._/*-]+)`") | .[0]] | unique) as $paths
         | select(($paths | length) > 0)
         | "\($n)|\($b | @base64)|\($paths | join(","))"
        ] | .[]
      ' 2>/dev/null || true)"
      [ -n "$bfm_lines" ] && orphans="${orphans}[$repo] 🏷 BODY-TOUCHES mismatch: issue body references paths outside declared footprint (homelab#808 report-only — may be a deliberate re-scope):\n${bfm_lines}\n"
    fi
    # <<<REPLAY:body-footprint-mismatch<<<
    # ── TOUCHES-MALFORMED (homelab#1294) — report-only ──────────────────────────────────────
    # An issue body may use a markdown-bolded `**Touches:**`, bulleted `- Touches:`, or heading
    # `### Touches:` form that the strict ADR-097 grammar (line-anchored `Touches:`) does not
    # parse. The parser sees nothing → the issue is treated as EXCLUSIVE → every queued sibling
    # whose footprint is actually disjoint serializes behind it. The failure is silent: the
    # author BELIEVES a footprint is declared, the scan enforces the opposite.
    #
    # Report-only, never a parse attempt of the malformed form (guessing a footprint is worse
    # than exclusive — the safe default stands). Same probe for `Base:`/`Depends-on:`-like
    # lines is NOT in scope per homelab#1294.
    # >>>REPLAY:touches-malformed>>>
    if [ "${openall_fetch_rc:-0}" = 0 ] && jq -e . >/dev/null 2>&1 <<<"${openall:-null}"; then
      tm_lines=""
      # The LOOSE probe stays in jq: it is not a body-grammar READ but a detector for lines the
      # grammar deliberately does not accept (ADR-122 (3) keeps `**Touches:**` out of the block on
      # purpose). What moved onto `agents/issue_body.py` is the STRICT half — "is a footprint
      # actually readable on this issue" — which is now the parser's answer (block `Touches:` or
      # the legacy line), so this probe can never disagree with the reader it warns about.
      while IFS='|' read -r tmn tmb tml; do
        [ -n "$tmn" ] || continue
        tmt="$(ib_get Touches "${repo:-}#${tmn}" "$(ib_body "$tmb")")" || continue   # malformed → already reported+held
        [ -z "$tmt" ] || continue
        tm_lines="${tm_lines}  ⚠ TOUCHES-MALFORMED: issue #${tmn} declares a footprint the parser cannot read (line: \"${tml}\") — un-bold/un-bullet it or the issue is treated as EXCLUSIVE\n"
      done <<< "$(printf '%s' "$openall" | jq -r '
        [.[] | .number as $n
         | (.body // "") as $b
         | select($b != "")
         # Loose probe: match Touches-like lines that are bolded, bulleted, heading, etc.
         | (([$b | scan("(?mi)^[ \\t]*(?:[*_#> -]+)?touches(?:[*_]+)?:[ \\t]*(.+)$")] | first // []) | first // "") as $loose_touches
         | select($loose_touches != "")
         # Find the exact malformed line for the verbatim quote
         | ([$b | scan("(?im)^[ \\t]*(?:[*_#> -]+)?touches(?:[*_]+)?:[^\\n]*")] | first // "") as $verbatim
         | select($verbatim != "")
         | "\($n)|\($b | @base64)|\($verbatim | gsub("[\\t]"; " ") | gsub("^[ ]+|[ ]+$"; ""))"
        ] | .[]
      ' 2>/dev/null || true)"
      [ -n "$tm_lines" ] && orphans="${orphans}[$repo] ⚠ TOUCHES-MALFORMED: issue body has a Touches-like line the parser cannot read (homelab#1294 report-only — un-bold/un-bullet it or the issue is treated as EXCLUSIVE):\n${tm_lines}\n"
    fi
    # <<<REPLAY:touches-malformed<<<
    # ── CLAUSE-REPLAY PAIRING (homelab#825) — report-only ────────────────────────────────────
    # The ADR-103 ratchet requires any PR changing a clause file must touch agents/replay/**.
    # An issue whose declared `Touches:` reaches any ratchet clause file but does not reach
    # agents/replay/** is structurally under-scoped: the resulting PR would red on the required
    # `ci` check. Report-only, no label, no gate: same rule as body-footprint-mismatch.
    # Clause list is canonical in .github/workflows/ci.yaml:118 (the ratchet definition; check
    # there for drift). Current list extracted from that regex:
    # >>>REPLAY:clause-replay-pairing>>>
    if [ "${openall_fetch_rc:-0}" = 0 ] && jq -e . >/dev/null 2>&1 <<<"${openall:-null}"; then
      crm_lines=""
      # `clause_files` is defined above (hoisted before the per-repo loop) — the
      # parity assertion against ci.yaml's ratchet regex runs once there, not per-repo. See
      # the >>>REPLAY:clause-replay-pairing>>> block before the for-name loop.
      # Emit the parity finding once (on the main repo) rather than repeating for every stack/repo.
      [ "$repo" = "homelab" ] && [ -n "$PARITY_ISSUES" ] && orphans="${orphans}[$repo] 🔗 CLAUSE-LIST PARITY: clause_files list does not match the ratchet regex in ci.yaml (homelab#853):\n${PARITY_ISSUES}\n"

      # ADR-122 (3): footprint via the ONE parser (same union semantics as the queued reader).
      while IFS='|' read -r crmn crmb; do
        [ -n "$crmn" ] || continue
        crmt="$(ib_get Touches "${repo:-}#${crmn}" "$(ib_body "$crmb")")" || continue   # malformed → already reported+held
        [ -n "$crmt" ] && [ "$crmt" != "*" ] || continue
        # Check if any clause file is covered by the touches footprint
        touched_clause=""
        while IFS= read -r cf; do
          [ -n "$cf" ] || continue
          if fp_conflict_strict "$crmt" "$cf"; then
            touched_clause="$cf"
            break
          fi
        done <<< "$clause_files"

        # If a clause file is touched, check if agents/replay/** is also touched
        if [ -n "$touched_clause" ]; then
          if ! fp_conflict_strict "$crmt" "agents/replay/**"; then
            crm_lines="${crm_lines}  issue #${crmn} — touches clause \`${touched_clause}\` but \`Touches:\` (\`${crmt}\`) does not reach \`agents/replay/**\`\n"
          fi
        fi
      done <<< "$(printf '%s' "$openall" | jq -r '
        [.[] | .number as $n
         | (.body // "") as $b
         | select($b != "")
         | "\($n)|\($b | @base64)"
        ] | .[]
      ' 2>/dev/null || true)"
      [ -n "$crm_lines" ] && orphans="${orphans}[$repo] ⚠️ CLAUSE-REPLAY pairing: issue touches a ratchet clause file but does not declare \`agents/replay/**\` (homelab#825 report-only — the PR would red on the ADR-103 ratchet):\n${crm_lines}\n"
    fi
    # <<<REPLAY:clause-replay-pairing<<<
    iss=""; qblocked=""; qcycles=""
    # ⚠ tab is IFS *whitespace*: POSIX read COLLAPSES consecutive tabs, so an empty middle
    # field shifts every later field left (live 2026-07-27: track-less sleep-iac#25's
    # Depends-on landed in qtracks, qdeps read empty → the FU-087 gate silently never ran and
    # the dep-blocked issue dispatched twice). The jq emits "-" placeholders for the four
    # optional fields (Touches, deps, parent, base — the last two joined via FU-114 L3 and
    # homelab#849); normalize them back to empty here. Repro: printf 'a\tb\t\td\n' | read.
    while IFS="$(printf '\t')" read -r qnum qtitle qtouches qdeps qpin qclass qparent qbase; do
      # FU-114 L3: the task class rides the unit (label task/* → .agents/<class>.yaml, default fix)
      [ -n "$qclass" ] || qclass="fix"
      [ -n "$qnum" ] || continue
      # ADR-122 (3) fail-CLOSED: `!` in the touches column = the parser REFUSED this body's machine
      # block. Never dispatch on a body that was not fully read (rule #6 — never fail INTO a
      # write). The BODY-BLOCK MALFORMED clause above already reported the issue by number with the
      # parser's own message, so this is a silent hold, not a second report.
      if [ "$qtouches" = "!" ]; then
        iss="${iss}  issue #${qnum} — ${qtitle} [⛔ malformed machine block — HELD, see BODY-BLOCK MALFORMED above]\n"
        item_class_push "$repo" "issue-${qnum}" "queued-held-malformed-block" "operator" "${default_branch:-}"
        continue
      fi
      # ADR-097: "-" = no Touches: line = exclusive footprint (`*` conflicts with everything —
      # legacy issues keep WIP=1 semantics without backfill).
      [ "$qtouches" = "-" ] && qtouches="*"
      [ "$qdeps" = "-" ] && qdeps=""
      [ "$qparent" = "-" ] && qparent=""
      qbase_raw="$qbase"  # save before defaulting: "-" means absent (homelab#1053)
      [ "$qbase" = "-" ] && qbase=""
      # TRACKS rule 1 per-base (homelab#849): absent `Base:` body line → default branch.
      [ -z "$qbase" ] && qbase="$default_branch"
      blocked=""; stale=""
      for dep in $(printf '%s' "$qdeps" | tr ',' ' '); do
        dnum="${dep##*#}"; dslug="$slug"
        case "$dep" in *"/"*"#"*) dslug="${dep%#*}";; esac
        case "$dnum" in ''|*[!0-9]*) continue;; esac  # not a #N token — ignore, don't guess
        # >>>REPLAY:deps-resolve>>>
        if depjson="$(gh issue view "$dnum" --repo "$dslug" --json state,stateReason,blockedBy 2>/dev/null </dev/null)"; then
          if [ "$(jq -r .state <<<"$depjson")" = "OPEN" ]; then
            blocked="${blocked} ${dslug}#${dnum}"
            # direct 2-cycle: the dependency's own native blockedBy points back at this issue.
            # GitHub may refuse creating such a pair; kept because that refusal is undocumented,
            # and rule #6 says never fail INTO a dispatch.
            if jq -e --arg u "https://github.com/${slug}/issues/${qnum}" \
                 '[((.blockedBy // {}).nodes // [])[] | .url] | index($u) != null' >/dev/null 2>&1 <<<"$depjson"; then
              qcycles="${qcycles}  issue #${qnum} ↔ ${dslug}#${dnum} — mutual blocked-by\n"
            fi
          elif [ "$(jq -r '.stateReason // ""' <<<"$depjson")" = "NOT_PLANNED" ]; then
            stale="${stale} ${dslug}#${dnum}"
          elif [ "$(jq -r '.stateReason // ""' <<<"$depjson")" = "DUPLICATE" ]; then
            # ADR-122: a blocker closed as DUPLICATE is not resolved — follow the canonical
            # issue (MarkedAsDuplicateEvent.canonical on its timeline) and gate on that
            # issue's state instead. If the canonical issue can't be read, hold and print
            # a loud line; never release (rule #6).
            if canonical="$(gh api "/repos/${dslug}/issues/${dnum}/timeline" \
              --jq '[.[] | select(.event == "marked_as_duplicate")] | last | .canonical' \
              2>/dev/null </dev/null)"; then
              if [ -n "$canonical" ] && [ "$canonical" != "null" ]; then
                c_repo="$(jq -r '.repository.full_name // ""' <<<"$canonical")"
                c_num="$(jq -r '.number // ""' <<<"$canonical")"
                if [ -n "$c_repo" ] && [ -n "$c_num" ]; then
                  if c_state="$(gh issue view "$c_num" --repo "$c_repo" --json state --jq '.state' 2>/dev/null)"; then
                    if [ "$c_state" = "OPEN" ]; then
                      blocked="${blocked} ${dslug}#${dnum}(→${c_repo}#${c_num})"
                    fi
                  else
                    blocked="${blocked} ${dslug}#${dnum}(→CANONICAL-UNREADABLE)"
                    orphans="${orphans}[$repo] ⚠ DUPLICATE blocker #${dnum} — canonical state unreadable, holding conservatively (rule #6)\n"
                  fi
                else
                  blocked="${blocked} ${dslug}#${dnum}(→CANONICAL-UNREADABLE)"
                  orphans="${orphans}[$repo] ⚠ DUPLICATE blocker #${dnum} — canonical issue unreadable, holding conservatively (rule #6)\n"
                fi
              else
                blocked="${blocked} ${dslug}#${dnum}(→CANONICAL-UNREADABLE)"
                orphans="${orphans}[$repo] ⚠ DUPLICATE blocker #${dnum} — canonical issue unreadable, holding conservatively (rule #6)\n"
              fi
            else
              blocked="${blocked} ${dslug}#${dnum}(→CANONICAL-UNREADABLE)"
              orphans="${orphans}[$repo] ⚠ DUPLICATE blocker #${dnum} — canonical timeline unreadable, holding conservatively (rule #6)\n"
            fi
          fi
        else
          blocked="${blocked} ${dslug}#${dnum}(PROBE-FAILED)"
        fi
        # <<<REPLAY:deps-resolve<<<
      done
      if [ -n "$blocked" ]; then
        qblocked="${qblocked}  issue #${qnum} — ${qtitle} (waiting${blocked})\n"
        item_class_push "$repo" "issue-${qnum}" "parked-blocked" "operator" "${qbase:-}"
        continue
      fi
      # ── HOLD-CHAIN PROPAGATION (queued-held-by-ghost, #833) ────────────────────────────────
      # A dependency that is CLOSED may itself have open blockers — the hold propagates through
      # the chain. This is the "ghost" hold: the direct dependency is gone, but its own blocker
      # still holds this issue transitively. Check each dependency's blockedBy for open nodes.
      ghost_held=""
      for dep in $(printf '%s' "$qdeps" | tr ',' ' '); do
        dnum="${dep##*#}"; dslug="$slug"
        case "$dep" in *"/"*"#"*) dslug="${dep%#*}";; esac
        case "$dnum" in ''|*[!0-9]*) continue;; esac
        if depjson="$(gh issue view "$dnum" --repo "$dslug" --json state,stateReason,blockedBy 2>/dev/null </dev/null)"; then
          if [ "$(jq -r .state <<<"$depjson")" = "CLOSED" ]; then
            ghost_open="$(printf '%s' "$depjson" | jq -r '[((.blockedBy // {}).nodes // [])[] | select(.state == "OPEN") | .number] | .[]' 2>/dev/null || true)"
            if [ -n "$ghost_open" ]; then
              ghost_held="${ghost_held} ${dslug}#${dnum}(ghost:${ghost_open})"
            fi
          fi
        fi
      done
      if [ -n "$ghost_held" ]; then
        orphans="${orphans}[$repo] ⏳ queued-held-by-ghost — dependency closed but its own blocker still open (hold-chain propagation, #833):\n  issue #${qnum} — ${qtitle} (${ghost_held})\n"
        item_class_push "$repo" "issue-${qnum}" "queued-held-by-ghost" "operator" "${qbase:-}"
        continue
      fi
      # ADR-094 scheduling predicates (deterministic — the LLM never picks):
      if [ -z "$dispatchable" ]; then
        orphans="${orphans}[$repo] ⚠ queued but NOT dispatchable (no fixer block — context-only repo; jail work):\n  issue #${qnum} — ${qtitle}\n"
        continue
      fi
      # ── PIN-ONLY GUARDED PATH (homelab#309) — report, never dispatch ────────────────────────
      # Tested BEFORE the transient holds (footprint / WIP / PR budget) on purpose: this one is
      # STRUCTURAL. A guarded issue must read as "route this to the operator" on every scan, not
      # as "come back later" whenever a sibling happens to be in flight.
      # REPORT-ONLY, NO LABEL WRITE. `agent/blocked` is a human gate, and the guarded overlap may
      # be only PART of the issue's scope (#299: one manifest was landable, one env line was not)
      # — so the line names the file and the route, and a human re-scopes or splits it.
      # >>>REPLAY:guarded-hold>>>
      # The set is per REPO, not per issue — read it once per repo and reuse it across the repo's
      # queue (the API read is not free). `_gp_rc`: 0 = read, 1 = unreadable (hold), 2 = none.
      if [ "${_gp_repo:-}" != "$repo" ]; then
        _gp_repo="$repo"; _gp_rc=0
        GUARDED_PATHS="$(guarded_paths "$repo")" || _gp_rc=$?
      fi
      if [ "$_gp_rc" = 1 ]; then
        # Rule #6: never fail INTO a dispatch. The repo declares a guarded set but it could not be
        # read (the file moved, its line changed shape, the API read failed), so "not guarded" is
        # unknown, not false. Loud and level-triggered — it clears itself on the scan after the
        # read works again.
        orphans="${orphans}[$repo] ⛔ GUARDED-SET PROBE-FAILED — ${repo}'s declared guarded set could not be read (homelab#309/#1855). Holding rather than dispatching blind:\n  issue #${qnum} — ${qtitle}\n"
        continue
      fi
      if [ "$_gp_rc" = 0 ]; then
        # The `*` sentinel (no `Touches:` line) conflicts with EVERYTHING by design
        # (agents/footprint.sh), as does any entry whose glob defeats prefix reasoning. Both
        # normalize to the empty prefix and are dropped here: reading them as guarded would stop
        # dispatching every unfootprinted issue in the repo — a far worse loop than the one round
        # this check exists to save. Dropping them costs nothing the ADR-097 hold does not already
        # cover, since an undeclared footprint is exclusive there anyway.
        qdecl=""; ghit=""
        while IFS= read -r fpe; do
          [ -n "$fpe" ] || continue
          if [ -n "$(fp_norm_entry "$fpe")" ]; then qdecl="${qdecl}${fpe},"; fi
        done <<EOF_QDECL
$(fp_split_entries "$qtouches")
EOF_QDECL
        if [ -n "$qdecl" ]; then
          # fp_conflict_strict, not a grep: the boundary reasoning is the whole point. THIS
          # issue's own `agents/coordinator-scan.sh` must NOT hit
          # `agents/coordinator/reflexes-argo.yaml`. STRICT (no replay exemption) on purpose:
          # this check's invariant is touch-a-guarded-FILE, and the exempting fp_conflict would
          # fail OPEN the day a guarded path lands under agents/replay/ (PR#557 reviewer catch).
          while IFS= read -r gpath; do
            [ -n "$gpath" ] || continue
            if fp_conflict_strict "$qdecl" "$gpath"; then ghit="${ghit} ${gpath}"; fi
          done <<EOF_GUARDED
$GUARDED_PATHS
EOF_GUARDED
        fi
        if [ -n "$ghit" ]; then
          orphans="${orphans}[$repo] ⛔ pin-only GUARDED path — NOT dispatched (a PR may write only a pin line there, so \`ci\` is structurally red; the route is an operator push to master — CODEOWNERS §Carve-outs). Re-scope or split the issue, or hand it to the operator:\n  issue #${qnum} — ${qtitle} (declared: ${qtouches} → guarded:${ghit})\n"
          item_class_push "$repo" "issue-${qnum}" "guarded-path" "operator" "${qbase:-}"
          continue
        fi
      fi
      # <<<REPLAY:guarded-hold<<<
      # ── OPERATOR-LANE PATH (homelab#1151) — report, never dispatch ──────────────────────────
      # Tested BEFORE the transient holds (footprint / WIP / PR budget) on purpose: this one is
      # STRUCTURAL. An operator-lane issue must read as "route this to the operator" on every
      # scan, not as "come back later" whenever a sibling happens to be in flight.
      # REPORT-ONLY, NO LABEL WRITE. Same precedent as the pin-only GUARDED check: the overlap
      # may be only PART of the issue's scope, so the line names the path and the route, and a
      # human re-scopes or splits it.
      # >>>REPLAY:operator-lane-hold>>>
      if [ "$repo" = "$GUARDED_REPO" ]; then
        # classify_touches() returns "codeowner-author" for the ❌ operator-author set
        # (paths that take effect BEFORE a human approves). The `*` sentinel (no Touches: line)
        # normalizes to the empty prefix and is dropped by classify_touches() — reading it as
        # operator-lane would stop dispatching every unfootprinted issue in the repo.
        # Dropping it costs nothing the ADR-097 hold does not already cover, since an undeclared
        # footprint is exclusive there anyway.
        case "$(classify_touches "$qtouches")" in
          codeowner-author)
            orphans="${orphans}[$repo] ⛔ operator-lane path — NOT dispatched (a worker-authored PR diff touching ❌ paths is structurally red — CI runs from the PR branch; the route is an operator push to master). Re-scope or split the issue, or hand it to the operator:\n  issue #${qnum} — ${qtitle} (declared: ${qtouches})\n"
            continue
            ;;
        esac
      fi
      # <<<REPLAY:operator-lane-hold<<<
      # ── GOVERNANCE PATH (homelab#993) — report, never dispatch ──────────────────────────────
      # Tested BEFORE the transient holds (footprint / WIP / PR budget) on purpose: this one is
      # STRUCTURAL. A governance issue must read as "route this to the operator" on every scan,
      # not as "come back later" whenever a sibling happens to be in flight.
      # REPORT-ONLY, NO LABEL WRITE. Same precedent as the pin-only GUARDED check: the overlap
      # may be only PART of the issue's scope, so the line names the file and the route, and a
      # human re-scopes or splits it.
      # >>>REPLAY:governance-hold>>>
      if [ "$repo" = "$GUARDED_REPO" ]; then
        if [ -z "$GOVERNANCE_PATHS" ]; then
          # Rule #6: never fail INTO a dispatch. The set could not be read (file moved, or its
          # `GOVERNANCE=` line changed shape), so "not governed" is unknown, not false. Loud and
          # level-triggered — it clears itself on the scan after the read works again.
          orphans="${orphans}[$repo] ⛔ GOVERNANCE-SET PROBE-FAILED — no \`GOVERNANCE=\` line readable at ${GOVERNANCE_LINT} (homelab#993). Holding rather than dispatching blind:\n  issue #${qnum} — ${qtitle}\n"
          continue
        fi
        # The `*` sentinel (no `Touches:` line) conflicts with EVERYTHING by design
        # (agents/footprint.sh), as does any entry whose glob defeats prefix reasoning. Both
        # normalize to the empty prefix and are dropped here: reading them as governed would stop
        # dispatching every unfootprinted issue in the repo — a far worse loop than the one round
        # this check exists to save. Dropping them costs nothing the ADR-097 hold does not already
        # cover, since an undeclared footprint is exclusive there anyway.
        qdecl=""; ghit=""
        while IFS= read -r fpe; do
          [ -n "$fpe" ] || continue
          if [ -n "$(fp_norm_entry "$fpe")" ]; then qdecl="${qdecl}${fpe},"; fi
        done <<EOF_QDECL
$(fp_split_entries "$qtouches")
EOF_QDECL
        if [ -n "$qdecl" ]; then
          # fp_conflict_strict, not a grep: the boundary reasoning is the whole point. THIS
          # issue's own `agents/coordinator-scan.sh` must NOT hit `.agents/` (the dot-prefix
          # distinguishes it). STRICT (no replay exemption) on purpose: this check's invariant
          # is touch-a-governance-FILE, and the exempting fp_conflict would fail OPEN the day
          # a governance path lands under agents/replay/.
          while IFS= read -r gpath; do
            [ -n "$gpath" ] || continue
            if fp_conflict_strict "$qdecl" "$gpath"; then ghit="${ghit} ${gpath}"; fi
          done <<EOF_GOVERNANCE
$GOVERNANCE_PATHS
EOF_GOVERNANCE
        fi
        if [ -n "$ghit" ]; then
          orphans="${orphans}[$repo] ⛔ GOVERNANCE path — NOT dispatched (a worker-authored PR diff touching governance paths is structurally red — CI runs from the PR branch; the route is a seat/operator push). Re-scope or split the issue, or hand it to the operator:\n  issue #${qnum} — ${qtitle} (declared: ${qtouches} → governance:${ghit})\n"
          continue
        fi
      fi
      # <<<REPLAY:governance-hold<<<
      # >>>REPLAY:footprint-hold>>>
      # ADR-097 goal exemption (homelab#822): a goal's decompose/checkpoint unit writes
      # no code (it authorises child issues via `gh` and toggles labels, never a PR diff),
      # so the ADR-097 footprint hold — which prevents write-surface conflicts between
      # concurrently dispatched units — is a category error. A goal is exempt in BOTH
      # directions: it is not held by in-progress issues' footprints and does not hold
      # sibling dispatches.
      if fp_goal_exempt "$qclass"; then
        : # skip the ADR-097 footprint hold for goal-class units
      # ADR-097 footprint hold (supersedes the track-label lane hold): a queued unit is held iff
      # its declared footprint intersects ANY in-progress issue's footprint. Undeclared (`*`)
      # conflicts with everything, so a repo with any in-progress work keeps WIP=1 for legacy
      # issues; disjoint declared footprints dispatch in parallel (launcher limit rides wipmap).
      elif fp_conflict_multi "$qtouches" "$(printf '%b' "$busy_fps")"; then
        orphans="${orphans}[$repo] ⏳ footprint held (ADR-097: overlaps an in-progress issue's Touches):\n  issue #${qnum} — ${qtitle} (declared: ${qtouches})\n"
        item_class_push "$repo" "issue-${qnum}" "footprint-held" "operator" "${qbase:-}"
        continue
      fi
      # <<<REPLAY:footprint-hold<<<
      if [ -n "$wip_busy" ]; then
        orphans="${orphans}[$repo] ⏳ project WIP at ceiling (${REPO_MAX_WIP} live workers in ${repo} — ADR-097 hard max):\n  issue #${qnum} — ${qtitle}\n"
        continue
      fi
      # >>>REPLAY:session-belt-queued>>>
      # FU-146 session-currency hold (the #153 storm, leg (a)): `agent/queued` persists through a
      # coordinator session's 6–10 min triage, so a plain label-based dispatch re-fires while the
      # first session is still riding. A RUNNING `coordinator-<repo>-issue-<n>` pod is the item's
      # in-flight work — hold the unit (same self-releasing shape as the worker per-item hold: it
      # clears when the session pod goes terminal).
      if sess_holds "issue-${qnum}"; then
        orphans="${orphans}[$repo] ⏳ held (item session in flight) — a coordinator session is riding issue #${qnum} (FU-146):\n  issue #${qnum} — ${qtitle}\n"
        continue
      fi
      # <<<REPLAY:session-belt-queued<<<
      # >>>REPLAY:pr-cap-per-base>>>
      # TRACKS rule 1: NEW work is held while the repo carries ≥ REPO_PR_CAP armed PRs against
      # the SAME base branch as the queued issue (homelab#849). Count per-base: master-based PRs
      # do not hold a goal/**-based issue and vice versa. In-flight recovery clauses (c4c5,
      # merge-conflict, …) are exempt: they REDUCE the count.
      # FU-199 / #1240 CAP SPLIT: per_base_armed counts only machine-flowing PRs
      # (reviewDecision == "APPROVED"). Codeowner-parked PRs count toward REPO_BLOCKPARK_CAP.
      qbase_armed="$(printf '%s' "$per_base_armed" | awk -F'|' -v b="$qbase" '$1 == b {print $2; exit}' || echo 0)"
      if [ "${qbase_armed:-0}" -ge "$REPO_PR_CAP" ]; then
        orphans="${orphans}[$repo] ⏳ PR budget (${qbase_armed} machine-flowing PRs against ${qbase} ≥ cap ${REPO_PR_CAP} — TRACKS rule 1, updater churn):\n  issue #${qnum} — ${qtitle}\n"
        item_class_push "$repo" "issue-${qnum}" "cap-held" "operator" "${qbase:-}"
        continue
      fi
      # FU-199 / #1240 CAP SPLIT: codeowner-parked PRs have their own larger bound.
      qbase_blockpark="$(printf '%s' "$per_base_blockpark" | awk -F'|' -v b="$qbase" '$1 == b {print $2; exit}' || echo 0)"
      if [ "${qbase_blockpark:-0}" -ge "$REPO_BLOCKPARK_CAP" ]; then
        orphans="${orphans}[$repo] ⏳ BLOCKPARK budget (${qbase_blockpark} codeowner-parked PRs against ${qbase} ≥ cap ${REPO_BLOCKPARK_CAP} — FU-199):\n  issue #${qnum} — ${qtitle}\n"
        item_class_push "$repo" "issue-${qnum}" "blockpark" "operator" "${qbase:-}"
        continue
      fi
      # <<<REPLAY:pr-cap-per-base<<<
      if [ -n "$stale" ]; then
        iss="${iss}  issue #${qnum} — ${qtitle} [⚠ dep${stale} closed as not-planned — premise may be dead]\n"
      else
        iss="${iss}  issue #${qnum} — ${qtitle}\n"
      fi
      # FU-110 operator priority = the GitHub issue PIN (`gh issue pin N`): pinned queued issues
      # dispatch before unpinned — board-native, max 3 pins/repo caps the ladder, zero platform
      # surface. A taxonomy label was REJECTED: the claim's IssueLabels set is authoritative
      # ("anything else gets deleted"), so an ad-hoc label self-destructs. All other predicates
      # (deps, lane, WIP) still apply — a pinned blocked issue stays blocked.
      # LEG (c), 2026-08-05 — a GOAL is not a task. `task/goal` routes to the coordinator's
      # DECOMPOSE play instead of a worker recipe, and this branch MUST come before the recipe
      # choice below: `--recipe` is launcher-owned (ADR-094), so a `goal` class would send the
      # launcher looking for `.agents/goal.yaml` and exit FATAL. There is deliberately no such
      # recipe — the item session authors child issues and NO worker pod is created.
      # Why it exists: circles#17 was a goal handed to a builder (nothing distinguished the two),
      # and produced "analysed everything, built nothing" twice with no cap near binding.
      # Design + the forest/trees rule: docs/agents/issue-authoring.md §Leg (c).
      # >>>REPLAY:goal-decompose>>>
      if [ "$qclass" = "goal" ]; then
        # BREAKER #1, moved UP not away (issue-authoring.md §Leg (c)): a goal's children are queued
        # by the coordinator, and the thing that authorises them is that a HUMAN queued the GOAL.
        # That was prose until 2026-08-05 — nothing checked it, so a bot-queued goal would have
        # self-authorised a whole subtree. Now checked, fail-CLOSED.
        # What the actor test can and cannot see: the loop's own writes are `homelab-agents-1234[bot]`
        # (type Bot) while both the operator AND the jail session are `RasmusSoot` (type User) — the
        # jail holds the operator's PAT. So this does NOT distinguish operator from jail, and is not
        # meant to: the jail is operator-delegated. It distinguishes THE LOOP from a person, which
        # is the actual risk — the loop authorising its own goal.
        #
        # ⚠ THIS IS DEFENCE IN DEPTH, NOT THE BOUNDARY (operator ruling 2026-08-05). Do not build on
        # it and do not let it grow. The App already holds issues:write for other reasons, so an
        # author==human check partway through the process is defeatable in principle — a coordinator
        # could have an -iac worker change the rule that constrains it. The REAL defence is
        # CODEOWNERS gating the MERGE: what lands decides what was allowed, and that check cannot be
        # routed around from inside the loop. Kept because it is one API call and fails closed;
        # retire it without hesitation the day it costs more than it buys.
        # Doctrine: docs/agents/issue-authoring.md §Gate the merge, not the launch.
        qactor="$(gh api "repos/${slug}/issues/${qnum}/events" --paginate \
          --jq '[.[] | select(.event=="labeled" and .label.name=="agent/queued")] | last | .actor.type // ""' 2>/dev/null || echo "")"
        if [ "$qactor" = "Bot" ]; then
          orphans="${orphans}[$repo] ⛔ goal #${qnum} was queued by a BOT — refusing to decompose (breaker #1: a human must authorise a goal; the loop may not authorise its own)\n"
          continue
        fi
        if [ -z "$qactor" ]; then
          orphans="${orphans}[$repo] ⛔ goal #${qnum}: could not read who applied agent/queued — refusing to decompose (fail-closed; an unreadable authorisation is not an authorisation)\n"
          continue
        fi
        # ADR-1053 / homelab#1053: Base: is mandatory on task/goal containers (consumer card
        # change 4). A task/goal with agent/queued and no Base: line never reaches a decompose
        # sitting. The refusal comment names the two legal values and links the consumer card.
        # Base: master PASSES (the choice being explicit is the point).
        if [ "$qbase_raw" = "-" ]; then
          orphans="${orphans}[$repo] ⛔ goal #${qnum} has no \`Base:\` body line — a \`task/goal\` container MUST declare a \`Base:\` line (\`Base: master\` or \`Base: goal/<branch>\`). See docs/agents/issue-authoring.md §Creating a Goal — the consumer card.\n"
          continue
        fi
        if [ "$qpin" = "P" ]; then
          punits="${punits}goal-decompose|${repo}|issue-${qnum}\n"
        else
          units="${units}goal-decompose|${repo}|issue-${qnum}\n"
        fi
        item_class_push "$repo" "issue-${qnum}" "container" "machine" "${default_branch:-}"
        continue
      fi
      # <<<REPLAY:goal-decompose<<<
      # FU-090 leg (c) forest/trees: a child's unit carries its GOAL, so the item session re-reads
      # the parent before acting instead of judging the child in isolation. Free — `parent` rides
      # the issue-list call above, no extra request against the App's GraphQL pool. Empty for the
      # ordinary case (no parent), which parses back to the 4-field shape unchanged.
      # >>>REPLAY:queued-classification>>>
      # Classify the queued issue based on blocker status (qdeps is normalized to empty if "-")
      if [ -z "$qdeps" ]; then
        qclass_item="queued-ready"
      else
        qclass_item="queued-held"
      fi
      if [ "$qpin" = "P" ]; then
        punits="${punits}queued-dispatch|${repo}|issue-${qnum}|${qclass}${qparent:+|${qparent}}\n"
      else
        units="${units}queued-dispatch|${repo}|issue-${qnum}|${qclass}${qparent:+|${qparent}}\n"
      fi
      item_class_push "$repo" "issue-${qnum}" "$qclass_item" "machine" "${qbase:-}"
      # <<<REPLAY:queued-classification<<<
    done < <(
            # >>>REPLAY:queued-body-tsv>>>
            # The queued lane's body READ, sentinelled (homelab#1460 leg 5). Everything the loop
            # above decides on — footprint, base, class — arrives through this one pipeline, and
            # until now it was checkable only by an isolated smoke: the `queued-*` fixtures pin
            # what the loop DOES with the TSV, never how the TSV came to say it. Extracted it is a
            # complete pipeline (`$queued` in, TSV out), so a body-authoring change is pinnable
            # here rather than inferred two blocks downstream.
            printf '%s' "$queued" | jq -r '.[] | [ .number, .title, ([((.blockedBy // {}).nodes // [])[] | .url | capture("github.com/(?<r>[^/]+/[^/]+)/issues/(?<n>[0-9]+)") | "\(.r)#\(.n)"]
            | unique | join(", ") | if . == "" then "-" else . end), (if .isPinned then "P" else "-" end), ([.labels[].name | select(startswith("task/"))] | first // "task/fix" | ltrimstr("task/")), (((.parent.number // "") | tostring) | if . == "" then "-" else . end), (.body // "" | @base64) ] | @tsv' \
            | while IFS="$(printf '\t')" read -r _qn _qt _qd _qp _qlabelclass _qpar _qb64; do
                # ADR-122 (3): the three body grammars this row carried — `Touches:`, `Base:` and
                # the class — are read HERE by `agents/issue_body.py`, never by a regex in the jq
                # above. The `-` placeholders survive: they are the tab-collapse guard the read
                # loop below undoes (an empty middle field shifts every later field left).
                # CLASS: the block's `Class` key WINS; the `task/*` label is the transition
                # fallback (`Class` has no legacy body form — a body parser cannot see a label).
                # A body the parser refuses emits `!` in the touches column: the loop below HOLDS
                # the issue on it (rule #6 — a malformed block never dispatches).
                _qbody="$(ib_body "$_qb64")"
                if _qtv="$(ib_get Touches "${repo:-}#${_qn}" "$_qbody")"; then
                  _qbv="$(ib_get Base "${repo:-}#${_qn}" "$_qbody")" || _qbv=""
                  _qcv="$(ib_get Class "${repo:-}#${_qn}" "$_qbody")" || _qcv=""
                  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$_qn" "$_qt" \
                    "${_qtv:--}" "$_qd" "$_qp" "${_qcv:-$_qlabelclass}" "$_qpar" "${_qbv:--}"
                else
                  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$_qn" "$_qt" \
                    "!" "$_qd" "$_qp" "$_qlabelclass" "$_qpar" "-"
                fi
              done
            # <<<REPLAY:queued-body-tsv<<<
            )
    iss="$(printf '%b' "$iss")"  # the emitters below expect newline-joined plain text
    # ── the goal lane (FU-090 leg (c) 2026-08-05; per-closure session DEMOTED by ADR-106 (3) 2026-08-12) ───────────────────────────────────────────────
    # The forest/trees rule's third leg: a goal must be RE-EVALUATED, not merely survive its
    # children. Fires when a child CLOSES — not only when the last one does (operator, 2026-08-05:
    # "there should be some kind of backstop on the goal also ... it will deadlock too much when
    # only child traffic causes the goal to move").
    # Predicate is stateless and level-triggered, the same shape as the reviewer's
    # newest_commit_at test: a child closed MORE RECENTLY than the newest bot comment on the goal.
    # Once the session comments, the goal falls out of the clause until the next child closes.
    # Scoped to repos that actually have an open task/goal — no goal, no extra API calls at all.
    #
    # THE SENTINEL SPANS THE WHOLE LANE (ADR-103 ratchet, homelab#208), selection included, because
    # the thing worth pinning is not any one leg but their INTERACTION: that a non-assembly merge
    # moves nothing, that a goal the lifecycle legs just acted on does not ALSO draw a goal-review
    # unit, and that a repo with no `task/goal` at all makes zero API calls. Extracting a leg on its
    # own would let each of those regress with every fixture still green.
    # >>>REPLAY:goal-lane>>>
    # ── ENTERING POST-LAUNCH — ONE writer, TWO KEYS (the ADR-102 midpoint) ──────────────────
    # The midpoint means "built as specified, shipping to production, awaiting a verdict", and
    # two different facts can establish it:
    #   • the ASSEMBLY-PR key (IL-T18 as shipped) — a merged PR with a `goal/**` HEAD carrying a
    #     line-anchored `Assembly-for: #<goal>` trailer. The ordinary Goal.
    #   • the TREE-EMPTY key (homelab#1450) — a THEMED Goal (`Base: master`, ADR-126) batches in
    #     its level-2 theme branches, so it has no assembly PR and deliberately no trailer: the
    #     first key can NEVER fire for it, `goal/post-launch` was never applied, and trigger (b)
    #     below re-summoned a reasoning session every tick after its tree emptied (13 rides on
    #     Goal #1162). For that shape the midpoint is true the moment the adopted-open descendant
    #     set empties with children closed — so the scan writes it, deterministically, instead of
    #     paying a session to re-derive a completion ruling already on record.
    # ONE function, because both keys write the SAME two acts in the SAME order and two copies
    # would drift: LABEL FIRST, COMMENT SECOND, and the comment only on a label that stuck. The
    # write is not atomic and both legs are level-triggered: a landed comment with a failed label
    # re-comments every tick (the duplicate-bot-comment anomaly the FU-069 breaker watches for),
    # while a landed label with a failed comment costs one audit line and stops. Same
    # ORDER-IS-LOAD-BEARING reasoning as the IL-T16 phantom belt.
    # Returns 0 when the LABEL stuck (the caller's state moves), 1 when it did not (reported —
    # the next scan retries). Appends to `orphans` and echoes in the caller's scope, as the
    # inline code did.
    goal_enter_post_launch() {   # <slug> <repo> <goal> <lede> <echo-tail> <hold-why> <comment-name>
      local _slug="$1" _repo="$2" _g="$3" _lede="$4" _tail="$5" _why="$6" _cname="$7" _buck _bucktxt
      # The bucket already exists in the ordinary case — `harvest-disposition` creates it at
      # the first closeout/review, deliberately earlier than this moment (IL-T17). Named here
      # so the comment tells a human where post-launch work goes; absence is not fatal.
      _buck="$(gh api "repos/${_slug}/issues/${_g}/sub_issues" 2>/dev/null \
        | jq -r '[.[] | select(.title | startswith("post-launch:")) | .number] | first // ""' 2>/dev/null || true)"
      case "$_buck" in ''|*[!0-9]*) _buck="" ;; esac
      # Rendered here, not inline in the body below: `${x:+A}${x:-B}` reads like an if/else
      # and is not one — when x is SET the second expansion yields x itself, so the sentence
      # came out "sub-issue #7777". Two branches, one variable.
      if [ -n "$_buck" ]; then
        _bucktxt="sub-issue #${_buck}"
      else
        _bucktxt="the \`post-launch:\` bucket, which the next closeout or review creates under this goal"
      fi
      if gh_label_add "$_slug" "$_g" "goal/post-launch"; then
        gh issue comment "$_g" --repo "$_slug" --body "$(printf '%s\n' \
          "$_lede" \
          "" \
          "**That is a MIDPOINT, not a verdict** (ADR-102). Assembly-complete measures \"built as specified\"; it says nothing about whether the idea works — circles#17 was machine-ruled met 100 minutes before the operator refuted it, which is why this transition no longer closes anything. The goal is now \`goal/post-launch\` and STAYS OPEN, shipping to production at its own pace against the same \`Budget:\` line." \
          "" \
          "**Where post-launch work goes:** ${_bucktxt}. Children there base \`master\` and carry NO \`Base:\` line — the goal branch dies at the assembly squash, and goal identity is this issue plus its budget, never the branch. Open descendants still carrying a \`Base: goal/**\` line need retargeting to master at the next \`goal-checkpoint\`." \
          "" \
          "**It closes only on a VERDICT**, applied here as a label by this goal's verdict authority (\`Verdict-authority:\`, default \`human\`):" \
          "" \
          "- \`goal/validated\` — production confirms the idea → closed met, and the close sweep lists every surviving descendant with a proposed disposition (report-first; a human confirms the batch)." \
          "- \`goal/reverted\` — production refutes it → closed successfully-refuted, every open descendant closed with it. Roll back FIRST (the assembly squash is the revert unit) and declare the pointer as a \`Revert:\` line on this issue, or the audit record lands incomplete." \
          "- \`goal/abandoned\` — budget out before a verdict → closed not-planned; open descendants stay open but go inert." \
          "" \
          "Written by \`agents/coordinator-scan.sh\` (deterministic — no session judged this, and none can: the judgment is production's, or yours)." )" >/dev/null 2>&1 \
          || orphans="${orphans}[$_repo] ⚠ goal #${_g}: labelled goal/post-launch but the ${_cname} comment did not land (gh write refused?) — the transition HELD, the audit line is missing; add it by hand\n"
        echo "  [$_repo] ADR-102 midpoint: goal #${_g} → ${_tail}, labelled goal/post-launch, left OPEN${_buck:+ (bucket #${_buck})}"
        return 0
      fi
      orphans="${orphans}[$_repo] ⚠ goal #${_g}: ${_why} but \`goal/post-launch\` could not be applied (label missing from the claim taxonomy? gh write refused?) — the goal is stuck pre-launch; the next scan retries\n"
      return 1
    }
    goals="$(printf '%s' "$openall" | jq -r '[.[] | select((.labels|map(.name)|index("task/goal")))] | .[].number' 2>/dev/null || true)"
    if [ -n "$goals" ]; then
      # #1451: the descendant walk needs the STACK's issues, not this repo's — native sub-issue edges
      # cross repos (agent-runtime#115 under homelab#1234), so a single-repo `kidsall` made every
      # cross-repo member (and its subtree) invisible to the burn-down AND the completion predicate.
      # Fetched once per stack by the first goal-carrying repo, memoized in `_kidsall_stack` for the
      # rest of the stack's repo loop (a stack with no open goals pays nothing — the reviewer's
      # per-tick-cost finding on PR#1513). Each issue gains `repo` and a repo-QUALIFIED `parentKey`
      # (`<repo>#<n>`, the parent's repo read off `.parent.url`) so the walk keys on (repo, number)
      # — bare numbers collide across repos. `title,labels` ride along for the ADR-102 terminal legs
      # (homelab#208). In replay the stack list is absent, so the loop degrades to this one repo.
      if [ -z "${_kidsall_stack+x}" ]; then
        _kidsall_stack='[]'
        for _kr in ${repos:-$repo}; do
          _kr_issues="$(gh issue list --repo "$ORG/$_kr" --state all --limit 300 --json number,title,state,closedAt,parent,labels 2>/dev/null || echo '[]')"
          jq -e . >/dev/null 2>&1 <<<"${_kr_issues:-null}" || _kr_issues='[]'
          _kr_issues="$(jq --arg r "$_kr" '[.[] | . + {repo: $r,
  parentKey: (if .parent == null then null
              else ((.parent.url // "" | split("/") | if length >= 7 then .[4] else $r end)
                    + "#" + (.parent.number | tostring)) end)}]' <<<"$_kr_issues")"
          _kidsall_stack="$(jq -s 'add' <<<"$_kidsall_stack"$'\n'"$_kr_issues")"
        done
        jq -e . >/dev/null 2>&1 <<<"${_kidsall_stack:-null}" || _kidsall_stack='[]'
      fi
      kidsall="$_kidsall_stack"
      for g in $goals; do
        # FU-143 point 6: DESCENDANTS, not direct children — a sprout harvested from a child sits
        # at depth 2 (sub-issue of the CHILD), so a direct-children read neither re-fires this
        # clause when a sprout closes nor lets "goal met" see open sprouts. Same bug-shape the
        # budget gate already fixed in agent-session.sh (direct children [14,15] vs actual
        # descendants [14,15,17,18,21]). Fixpoint over the ONE kidsall fetch; the seen-set makes
        # it cycle-safe; depth is bounded (~3) by the reviewer emitting no Follow-ups at ≥2.
        # FIX #1451: qualify the initial goal with its repo (e.g., "homelab#1234")
        gdesc=""; gfront="${repo}#${g}"
        while [ -n "$gfront" ]; do
          # FIX #1451: parse qualified frontier keys (e.g., "homelab#1234") and match cross-repo parents.
          # Frontier contains qualified keys from current repo (initial $g) or qualified keys from descendants.
          # For each issue in kidsall, check if its parent (by number) exists in the frontier (by number,
          # in any repo). Once found, emit the issue's qualified key (repo#number).
          gnext="$(printf '%s' "$kidsall" | jq -r --arg f "$gfront" \
            '(($f | split(" ") | map(select(. != "")))) as $F
             | [.[] | select(.parentKey != null and (.parentKey | IN($F[]))) | "\(.repo)#\(.number)"] | .[]' 2>/dev/null | tr '\n' ' ')" || gnext=""
          gnew=""
          for x in $gnext; do
            case " ${gdesc# } ${repo}#${g} " in *" $x "*) ;; *) gnew="$gnew $x";; esac
          done
          gfront="${gnew# }"; gdesc="$gdesc$gnew"
        done
        # ── ADR-102 goal lifecycle: the midpoint and the three terminals (homelab#208) ──────────
        # WHAT CHANGED. Until now the goal-review play ruled "goal met" and the assembly PR's
        # `Fixes #<goal>` closed the goal on merge — one machine act deciding both "built as
        # specified" and "the idea works". circles#17 was machine-ruled met 100 minutes before the
        # operator refuted it, and that is not a prompt bug: nothing at merge time can know whether
        # production agrees. So the verdict is renamed ASSEMBLY-COMPLETE and demoted to a MIDPOINT
        # (the goal enters `goal/post-launch` and STAYS OPEN), and the goal closes only on a later
        # VERDICT — `goal/validated`, `goal/reverted`, `goal/abandoned`.
        #
        # WHY DETERMINISTIC AND HERE, not a session play. These four transitions are pure state
        # machine: a label is present, therefore issues close and labels move. ADR-094 says the LLM
        # never picks what a predicate can decide, and ADR-103 says a clause ships with an executed
        # replay — both point at shell, in the one place that already walks a goal's descendant
        # tree. The JUDGMENT stays outside the loop entirely: a human (later the KPI unit) applies
        # the verdict label, and this block only reacts to it.
        #
        # RUNS BEFORE the empty-descendants skip below, on purpose: a goal with no descendants at
        # all is still terminable, and `goal-review` is the clause that must not see it afterwards.
        glab="$(printf '%s' "$openall" | jq -r --argjson n "$g" \
          '[.[] | select(.number == $n) | .labels[].name] | join(" ")' 2>/dev/null || echo "")"
        gbody="$(printf '%s' "$openall" | jq -r --argjson n "$g" \
          '[.[] | select(.number == $n) | (.body // "")] | first // ""' 2>/dev/null || echo "")"
        gverdict=""
        for gv in validated reverted abandoned; do
          case " $glab " in *" goal/$gv "*) gverdict="$gv"; break ;; esac
        done
        gpl=0; case " $glab " in *" goal/post-launch "*) gpl=1 ;; esac
        gacted=""
        if [ -n "$gverdict" ]; then
          # ── TWO FAIL-CLOSED GATES BEFORE ANY TERMINAL WRITE ───────────────────────────────────
          # (1) AUTHORITY. `Verdict-authority: human | kpi` is a per-goal template line (ADR-102).
          # Only `human` is implemented here; the KPI unit is a later oracle-side issue, so a goal
          # that declares anything else is REPORTED and left alone rather than quietly ruled by the
          # wrong authority. Absent line ⇒ `human`, which is the safe default (it demands a person).
          # (2) ACTOR. The same breaker-#1 shape as goal-decompose, for the same reason and with
          # more at stake: this transition CLOSES a goal and, on revert, its whole tree. The App
          # holds issues:write, so nothing but this test stops the loop labelling its own goal
          # `goal/validated` and closing it. Bot ⇒ refuse. UNREADABLE ⇒ refuse (an unreadable
          # authorisation is not an authorisation — rule #6, never fail INTO a write).
          # ⚠ pipe to a REAL jq: `gh --jq` takes only an expression, and behind `|| echo ""` a
          # rejected --arg would yield an empty actor that this test must then treat as refusal.
          # ADR-122 (3): the ONE parser. Its LEGACY entry for `Verdict-authority` restates this
          # clause's awk verbatim (first match, whitespace/CR deleted, lowercased) — see the
          # `_verdict_norm` citation in agents/issue_body.py. A malformed block reads as no
          # declaration, which defaults to `human`: the strictest value, and the only one this
          # clause actions (fail-closed).
          gauth="$(ib_get Verdict-authority "${repo:-}#${g}" "$gbody")" || gauth=""
          [ -n "$gauth" ] || gauth="human"
          gactor="$(gh api "repos/${slug}/issues/${g}/events" --paginate 2>/dev/null \
            | jq -r --arg L "goal/${gverdict}" \
               '[.[] | select(.event == "labeled" and .label.name == $L)] | last | .actor.type // ""' 2>/dev/null || echo "")"
          if [ "$gauth" != "human" ]; then
            orphans="${orphans}[$repo] ⛔ goal #${g} carries goal/${gverdict} but declares \`Verdict-authority: ${gauth}\` — only \`human\` is implemented (ADR-102, homelab#208; the KPI unit is a later oracle-side issue). NOT actioned.\n"
            gacted="held"
          elif [ "$gactor" != "User" ]; then
            orphans="${orphans}[$repo] ⛔ goal #${g}: goal/${gverdict} was applied by ${gactor:-an UNREADABLE actor} — refusing to terminate (fail-closed: the loop may not rule its own goal; a human applies the verdict).\n"
            gacted="held"
          else
            # ── DESCENDANTS FIRST, THE GOAL LAST — the resumability contract ────────────────────
            # A closed goal drops out of `openall` and this leg never fires for it again. So a pass
            # that died halfway through the descendants with the goal ALREADY closed would strand
            # the remainder forever, with nothing reporting it. Closing the goal last means a
            # partial pass is simply re-run by the next scan, which is also what makes the per-pass
            # cap below safe rather than a silent truncation.
            gcap="${GOAL_TERMINAL_MAX:-20}"; gdone=0; gleft=0; gswept=""; gbuck=0
            # TITLE LAST, and that is not cosmetic: `read` with IFS='|' puts every remaining field
            # into the final variable, so a title containing a pipe (they do) can only widen the
            # column that already absorbs the rest. Any other position would shift `dlabels` and
            # silently mis-read the `agent/queued` test one leg down.
            # #1451: `drepo` is the member's OWN repo — a cross-repo descendant is closed/de-queued
            # THERE, never against the goal's slug; `dref` renders `#n` for same-repo members (the
            # pinned fixture shape) and `<repo>#n` for cross-repo ones.
            while IFS='|' read -r drepo dn dstate dlabels dtitle; do
              [ -n "$dn" ] || continue
              [ "$dstate" = "OPEN" ] || continue
              dslug="$ORG/${drepo:-$repo}"; dref="#${dn}"; [ "${drepo:-$repo}" = "$repo" ] || dref="${drepo}#${dn}"
              # ── AN EMPTY BUCKET CLOSES WITH ITS GOAL (validated, abandoned) ───────────────────
              # The `post-launch:` container is machinery this scan minted, and it holds work only
              # through its sub-issues. With none open it is nobody's item, and a closed goal
              # leaves `openall`, so no later pass would ever come back for it (oracle-fleet#1069
              # sat ten days open under a validated goal). Closing it is not a disposition of
              # WORK — the report-first rule below still owns every descendant that is work.
              # TWO READS MUST AGREE before the write: the stack fetch (a 300-issue window, so
              # "no open child seen" is not yet "none") and the bucket's own live sub-issue list.
              # An unreadable list is not an empty one (rule #6) — the bucket then stays a report
              # line. `reverted` is not here: that leg closes every open descendant already.
              if [ "$gverdict" != "reverted" ]; then
                case "$dtitle" in
                  post-launch:*)
                    gbkids="$(printf '%s' "$kidsall" | jq -r --arg k "${drepo:-$repo}#${dn}" \
                      '[.[] | select(.parentKey == $k and .state == "OPEN")] | length' 2>/dev/null || echo "")"
                    gbsub=""
                    [ "$gbkids" = 0 ] && gbsub="$(gh api "repos/${dslug}/issues/${dn}/sub_issues?per_page=100" --paginate 2>/dev/null \
                      | jq -rs 'if length > 0 and all(.[]; type == "array") then [.[][] | select(.state == "open")] | length else "unread" end' 2>/dev/null || echo "")"
                    if [ "$gbsub" = 0 ]; then
                      if [ $((gdone + gbuck)) -lt "$gcap" ]; then
                        if gh issue close "$dn" --repo "$dslug" --reason completed --comment "🤖 empty post-launch bucket closed with goal #${g} (\`goal/${gverdict}\`, ADR-102 terminal). It has no open sub-issue, and a closed goal harvests nothing more into it. Work found later is a new issue or a new goal, not this container. Written by \`agents/coordinator-scan.sh\`." >/dev/null 2>&1; then
                          gbuck=$((gbuck+1))
                        else
                          gleft=$((gleft+1))
                          orphans="${orphans}[$repo] ⚠ goal #${g} goal/${gverdict}: could not close the empty post-launch bucket ${dref} (gh write refused?) — the goal stays OPEN so the next scan retries\n"
                        fi
                      else
                        gleft=$((gleft+1))
                      fi
                      continue
                    fi ;;
                esac
              fi
              case "$gverdict" in
                reverted)
                  # "the tree stays readable history" (ADR-102): CLOSE with an audit comment, never
                  # delete, and `not planned` because the work is not going to happen — the premise
                  # died with the goal. The scan's own stale-dep flag reads that reason downstream.
                  if [ "$gdone" -lt "$gcap" ]; then
                    if gh issue close "$dn" --repo "$dslug" --reason "not planned" --comment "🤖 closed with goal #${g}, which was REVERTED (ADR-102 terminal, applied by a human as \`goal/reverted\`). The idea this work served was refuted in production, so its descendants die with it — this is successful refutation, not failure, and the issue stays as readable history. Reopen only if a new goal adopts the premise. Written by \`agents/coordinator-scan.sh\`." >/dev/null 2>&1; then
                      gdone=$((gdone+1))
                    else
                      gleft=$((gleft+1))
                      orphans="${orphans}[$repo] ⚠ goal #${g} revert: could not close descendant ${dref} (gh write refused?) — the goal stays OPEN so the next scan retries\n"
                    fi
                  else
                    gleft=$((gleft+1))
                  fi ;;
                abandoned)
                  # "descendants inert" — NOT closed. An abandoned goal ran out of money before a
                  # verdict; its work may still be worth doing under a refill or another goal, so
                  # the issues survive. What must stop is DISPATCH: a queued descendant of a dead
                  # goal burns a coordinator ride per tick to be refused by the launcher pre-flight,
                  # which is exactly the goal-174 shape. Compare-then-write (label discipline).
                  case " $dlabels " in
                    *" agent/queued "*)
                      if [ "$gdone" -lt "$gcap" ]; then
                        if gh_label_rm "$dslug" "$dn" "agent/queued" \
                           && gh issue comment "$dn" --repo "$dslug" --body "🤖 de-queued: goal #${g} was ABANDONED (ADR-102 terminal — budget exhausted before a verdict). The issue is left OPEN and inert on purpose; the work may still be worth doing, but it may not spend a budget that is gone. Re-queue it under a refilled or different goal. Written by \`agents/coordinator-scan.sh\`." >/dev/null 2>&1; then
                          gdone=$((gdone+1))
                        else
                          gleft=$((gleft+1))
                          orphans="${orphans}[$repo] ⚠ goal #${g} abandon: could not de-queue descendant ${dref} (gh write refused?) — the goal stays OPEN so the next scan retries\n"
                        fi
                      else
                        gleft=$((gleft+1))
                      fi ;;
                  esac ;;
                validated)
                  # ── THE CLOSE SWEEP, REPORT-FIRST (⚖ pre-decided on homelab#208) ──────────────
                  # Batch disposition of the bucket's leftovers becomes LEGAL exactly here — and it
                  # stays a PROPOSAL until the goal registry panel exists, because "close 14 issues"
                  # is the one batch act nobody can undo by reading a diff. So: no write to any
                  # descendant that is WORK on this leg (the empty bucket above is a container, and
                  # it never reaches here). List what survives, propose a disposition per item from
                  # the labels already in hand, and let the operator confirm.
                  case "$dtitle" in
                    post-launch:*) gswept="${gswept}    ${dref} — ${dtitle} → CONTAINER: close with the goal\n" ;;
                    *) case " $dlabels " in
                         *" agent/queued "*|*" agent/in-progress "*|*" agent/review "*)
                           gswept="${gswept}    ${dref} — ${dtitle} → LIVE: let it finish, or re-home it into another goal (batch re-homing is legal at this sweep)\n" ;;
                         *) gswept="${gswept}    ${dref} — ${dtitle} → INERT: close as superseded, or re-home\n" ;;
                       esac ;;
                  esac ;;
              esac
            done <<<"$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" \
              '(($d | split(" ") | map(select(. != "")))) as $D
               | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null)] | sort_by((.repo, .number)) | .[]
               | [.repo, (.number | tostring), .state, ((.labels // []) | map(.name) | join(" ")), (.title // "")] | join("|")' 2>/dev/null || true)"
            if [ "$gleft" -gt 0 ]; then
              # The goal is NOT closed while work remains — see the resumability contract above.
              orphans="${orphans}[$repo] ⏳ goal #${g} goal/${gverdict}: ${gdone} descendant(s) actioned, ${gleft} still to go (cap ${gcap}/scan) — the goal stays OPEN until the tree is done; the next scan continues\n"
              gacted="partial"
            else
              case "$gverdict" in
                validated)
                  greason="completed"
                  gnote="**VALIDATED** — production (or the operator's verdict-in-lieu) confirms the idea. Closed met."
                  [ -n "$gswept" ] && orphans="${orphans}[$repo] 📋 close sweep for VALIDATED goal #${g} (ADR-102 — REPORT-first, the batch action stays operator-confirmed until the goal registry panel exists):\n${gswept}" ;;
                reverted)
                  # The revert POINTER is declared, never guessed. ADR-102 makes the assembly squash
                  # the revert unit, so the pointer is a pin-rollback or a revert commit — both
                  # facts only the person who rolled back holds. A missing line is said plainly.
                  # ADR-122 (3): the ONE parser; its LEGACY `Revert` entry restates this awk
                  # (first match, trailing trim only). Unread ⇒ empty ⇒ the "NONE DECLARED" note
                  # below fires, which is the honest audit record.
                  grev="$(ib_get Revert "${repo:-}#${g}" "$gbody")" || grev=""
                  greason="completed"
                  gnote="**REVERTED** — production refuted the idea, and a refuted goal is a SUCCESSFULLY closed experiment, not a failure (hence \`completed\`, not \`not planned\`). Revert pointer: ${grev:-⚠ NONE DECLARED — add a \`Revert:\` line naming the pin rollback or the revert commit of the assembly squash; this comment is the audit record and it is incomplete without one}. ${gdone} open descendant(s) closed with the goal." ;;
                abandoned)
                  greason="not planned"
                  gnote="**ABANDONED** — budget exhausted before a verdict. Descendants are left OPEN and inert (${gdone} de-queued); refill or re-home them under another goal." ;;
              esac
              if gh issue close "$g" --repo "$slug" --reason "$greason" --comment "$(printf '%s\n' \
                    "🤖 goal terminal: ${gnote}" \
                    "" \
                    "Applied deterministically by \`agents/coordinator-scan.sh\` in reaction to the \`goal/${gverdict}\` label a human placed here — the loop reacts to the verdict, it never rules one (ADR-102, homelab#208)." )" >/dev/null 2>&1; then
                echo "  [$repo] ADR-102 terminal: goal #${g} → ${gverdict}, closed (${greason}); ${gdone} descendant(s) actioned$([ "$gbuck" -gt 0 ] && printf '; %s empty bucket(s) closed' "$gbuck")"
                gacted="terminal"
              else
                orphans="${orphans}[$repo] ⚠ goal #${g}: descendants actioned for goal/${gverdict} but the goal itself could not be CLOSED (gh write refused?) — close it by hand; the next scan is idempotent on the descendants\n"
                gacted="partial"
              fi
            fi
          fi
        elif [ "$gpl" = 0 ]; then
          # ── ASSEMBLY-COMPLETE → POST-LAUNCH (the midpoint) ────────────────────────────────────
          # The assembly PR is the one with HEAD `goal/**` (its children have `fix/**` heads and a
          # `goal/**` BASE — the direction is what tells them apart). It is bound to THIS goal by a
          # line-anchored `Assembly-for: #<n>` trailer, the same strong-link shape `finalize` writes
          # as `Issue: #N` and for the identical reason (FU-143 / circles#36): a bare `#<n>` cannot
          # distinguish the PR that ASSEMBLES a goal from one that merely cites it, and here a false
          # match would announce a launch that never happened. No trailer, no transition — and a
          # merged goal/** PR that only MENTIONS the goal is reported rather than silently dropped.
          gmergedpr="$(gh pr list --repo "$slug" --state merged --search "\"#${g}\" in:body" --limit 100 --json number,headRefName,body,mergedAt 2>/dev/null || echo '[]')"
          jq -e . >/dev/null 2>&1 <<<"${gmergedpr:-null}" || gmergedpr='[]'
          gasm="$(printf '%s' "$gmergedpr" | jq -r --argjson n "$g" \
            '[.[] | select((.headRefName // "") | startswith("goal/"))
                  | select((.body // "") | test("(?mi)^[ \\t]*assembly-for:[ \\t]*#\($n)\\b"))]
             | sort_by(.mergedAt // "") | last // {} | (.number // "") | tostring' 2>/dev/null || echo "")"
          case "$gasm" in ''|*[!0-9]*) gasm="" ;; esac
          if [ -z "$gasm" ]; then
            gasm_m="$(printf '%s' "$gmergedpr" | jq -r --argjson n "$g" \
              '[.[] | select((.headRefName // "") | startswith("goal/")) | select((.body // "") | test("#\($n)\\b"))] | length' 2>/dev/null || echo 0)"
            case "$gasm_m" in ''|*[!0-9]*) gasm_m=0 ;; esac
            [ "$gasm_m" -gt 0 ] && orphans="${orphans}[$repo] ⛔ goal #${g}: a merged goal/** PR MENTIONS it but carries no line-anchored \`Assembly-for: #${g}\` trailer — the post-launch transition is HELD (a mention is not an assembly claim). Add the trailer to the PR body, or label the goal by hand.\n"
          else
            # The two acts, the bucket lookup and every failure line live in
            # `goal_enter_post_launch` above — this arm supplies only what is specific to the
            # ASSEMBLY-PR key: which PR merged.
            if goal_enter_post_launch "$slug" "$repo" "$g" \
                 "🤖 **assembly-complete** — assembly PR #${gasm} merged. This goal is built as specified." \
                 "assembly-complete via PR #${gasm}" \
                 "assembly PR #${gasm} merged" \
                 "assembly-complete"; then
              gacted="post-launch"
            fi
          fi
        fi
        # A goal this block moved is DONE for this pass: it is closed (terminal), just announced
        # (post-launch), or deliberately held for a human. Any of the three makes further goal
        # bookkeeping this pass noise at best.
        [ -n "$gacted" ] && continue
        [ -z "${gdesc# }" ] && continue
        # ── v1.2 (ADR-106 (3)): the per-closure goal-review SESSION is DEMOTED ──────────────────
        # Goal #278 drew 21 ruling sessions, 13 re-deriving the same "not complete" — so the
        # per-closure tick now costs ZERO tokens: a deterministic burn-down line inside the
        # FINDINGS STORE (agents/goal-findings.sh — ONE machine comment, edited in place). The
        # old `last_bot` debounce is deleted WITH the session it debounced, and it could not have
        # debounced this anyway: a comment PATCH keeps `createdAt`, so the debounce here is
        # compare-then-write (an unchanged burn-down writes nothing).
        # The REASONING tier now runs only where work is CREATED — a `goal-checkpoint` unit on:
        #   (a) ≥ GOAL_CHECKPOINT_N undispositioned store findings (count-keyed marker), or
        #   (b) the child-set completing PRE-launch — the operator's 2026-08-05 deadlock backstop
        #       ("it will deadlock too much when only child traffic causes the goal to move"),
        #       carried over from the retired clause and INDEPENDENT of store readability, or
        #   (c) ≥1 UNDISPOSITIONED tree member (ADR-122 (4), homelab#1419) — a member the
        #       container has never ruled. It WAKES the checkpoint and never counts toward the
        #       completion predicate, so it can never block (b): #1315 held G-G's assembly ~10.5h
        #       precisely because the old predicate counted it.
        # Budget-fraction + pre-verdict triggers are ADR-106's later legs, not built here.
        # An absent/unreadable store reads as counts 0 0 (the comments API swallows both shapes)
        # — trigger (a) simply cannot arm, which is rule #6's direction (never fail INTO a
        # dispatch), while (b) still fires; the next scan retries the read.
        # FIX #1451: parse qualified keys from gdesc (e.g., "homelab#1234")
        gopen_n="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" \
          '(($d | split(" ") | map(select(. != "")))) as $D
           | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "OPEN")] | length' 2>/dev/null || echo "")"
        gclosed_n="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" \
          '(($d | split(" ") | map(select(. != "")))) as $D
           | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "CLOSED")] | length' 2>/dev/null || echo "")"
        # Each count validated on its own — concatenation would let ("", "3") read as the
        # valid-looking "3" and fail later as a swallowed arithmetic error (bot review, PR#398).
        case "$gopen_n" in ''|*[!0-9]*) echo "  [$repo] ⚠ goal #${g}: descendant-count probe unreadable — burn-down/checkpoint skipped this pass" >&2; continue ;; esac
        case "$gclosed_n" in ''|*[!0-9]*) echo "  [$repo] ⚠ goal #${g}: descendant-count probe unreadable — burn-down/checkpoint skipped this pass" >&2; continue ;; esac
        # ── TREE-MEMBER DISPOSITIONS, read from the CONTAINER (ADR-122 (4), homelab#1419) ────
        # The completion predicate used to count every open descendant, so ONE inert member
        # bound into the tree held the whole assembly ruling — #1315 held G-G ~10.5h. Disposition
        # is the container's, never the filer's: the store is one machine comment on THIS issue
        # (agents/epic_dispositions.py, `<!-- epic-dispositions v1 -->`), written only by the
        # goal-checkpoint play, the stint closeout act and the bucket create below.
        # ⚠ FU-084 (API pool): both dispositions and findings stores live on the same issue.
        # They share one comments fetch, both take `--paginate --slurp`, and `_gf_find` receives
        # the pre-fetched payload as $3 (#1439). One GET per OPEN goal per tick.
        gcomments="$(_gf_comments "$slug" "$g" 2>/dev/null)" || gcomments=""
        if [ -z "$gcomments" ]; then
          # The PREFETCH failed — a goal with no comments serves "[]", which is non-empty, so
          # empty here means the GET (or its jq) failed, never "no comments". Both consumers
          # read an empty payload as "no cache given" and re-fetch live, which would turn one
          # failed GET into three against an endpoint that is already failing — the FU-084
          # metric this fold exists to cut, inverted exactly when it matters (bot review,
          # PR#1462). Report unreadable off the one failure instead of retrying twice.
          gdisp_rc=2; gdisp_json=""
        else
          # The pre-fetched comments travel on STDIN (`EPIC_DISPOSITIONS_COMMENTS=-`), never in the
          # environment: an env var is ONE execve argument, and Linux caps a single argument at
          # 128 KiB (MAX_ARG_STRLEN). Goal #1640's timeline crossed that at 175 KB on 2026-09-22
          # and every read answered E2BIG — "dispositions unreadable", trigger (c) held for good.
          gdisp_json="$(printf '%s' "$gcomments" | EPIC_DISPOSITIONS_COMMENTS=- python3 "${HERE}/epic_dispositions.py" read "$slug" "$g" 2>/dev/null)" && gdisp_rc=0 || gdisp_rc=$?
        fi
        if [ "${gdisp_rc:-2}" -ne 0 ] || [ -z "$gdisp_json" ]; then
          # rule #6, never fail INTO a dispatch: an unreadable store counts as "no rows" for the
          # COMPLETION predicate (which only ever shrinks the count, so it cannot invent a
          # completion), but trigger (c) below does NOT arm — waking a checkpoint off a blind
          # read is the one direction that costs a ride. The next scan retries.
          gdisp_json='{}'; gdisp_ok=0
          echo "  [$repo] ⚠ goal #${g}: dispositions unreadable — the undispositioned wake (trigger c) is HELD this pass"
        else
          gdisp_ok=1
        fi
        gdisp_ad="$(printf '%s' "$gdisp_json" | jq -r '[to_entries[] | select(.value.disposition == "adopted") | .key] | join(" ")' 2>/dev/null || echo "")"
        gdisp_df="$(printf '%s' "$gdisp_json" | jq -r '[to_entries[] | select(.value.disposition == "deferred") | .key] | join(" ")' 2>/dev/null || echo "")"
        # FU-069 / homelab#933: the post-launch bucket (title starts with "post-launch:") is
        # created at the first harvest/closeout while the goal is still pre-assembly (IL-T17).
        # It is an OPEN descendant, so trigger (b) below would never see gopen_n=0 and the
        # goal would wedge at originals-done forever. The bucket now carries a `deferred
        # by=bucket` ROW (written at its create, below), so the disposition test already
        # excludes it — the TITLE test stays as the belt for every bucket created before that
        # row existed (same convention the harvest-disposition site and the dispatch block use,
        # sprout-report-skips-buckets, IL-T17).
        # ADOPTED-OPEN = an open non-bucket descendant that carries an `adopted` row, OR carries
        # an `agent/*` LIFECYCLE label and no `deferred` row. The label half is deliberate: a
        # lifecycle label means an authoring moment or a human already released the member, so
        # pre-S8 goals need no backfill of rows to keep counting correctly.
        # rule #6 (bot review, PR#1437 r3): an unreadable store forces $AD=[] and $DF=[], which
        # collapses the ADOPTED-OPEN test below to "has a lifecycle label" — an open, unlabeled,
        # UNRULED member (the #1315 shape) would then read as excluded rather than open, turning
        # a transient read failure into a fabricated completion signal. Gate on $gdisp_ok instead:
        # only apply the disposition filter when the store actually read; otherwise fall back to
        # the pre-PR plain open-non-bucket count, so a blind read can only ever look MORE open,
        # never less.
        # FIX #1451: parse qualified keys from gdesc (e.g., "homelab#1234")
        if [ "$gdisp_ok" = 1 ]; then
          gopen_n_ckpt="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" --arg ad "$gdisp_ad" --arg df "$gdisp_df" --arg GREPO "$repo" \
            '(($d | split(" ") | map(select(. != "")))) as $D
             | ($ad | split(" ") | map(select(. != ""))) as $AD
             | ($df | split(" ") | map(select(. != ""))) as $DF
             | ["agent/queued","agent/in-progress","agent/review","agent/blocked","agent/arbitrate","agent/error","agent/done","agent/linked"] as $LC
             | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "OPEN") | select(.title | startswith("post-launch:") | not)
                    | select(("\(.repo)#\(.number)") as $qk
                             | (if .repo == $GREPO then (.number | tostring) else null end) as $bk
                             | ($AD | index($qk)) != null or ($bk != null and ($AD | index($bk)) != null)
                               or ((($DF | index($qk)) == null and ($bk == null or ($DF | index($bk)) == null))
                                   and (((.labels // []) | map(.name)) | any(. as $l | ($LC | index($l)) != null))))] | length' 2>/dev/null || echo "")"
        else
          gopen_n_ckpt="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" \
            '(($d | split(" ") | map(select(. != "")))) as $D
             | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "OPEN") | select(.title | startswith("post-launch:") | not)] | length' 2>/dev/null || echo "")"
        fi
        case "$gopen_n_ckpt" in ''|*[!0-9]*) gopen_n_ckpt="$gopen_n";; esac
        # UNDISPOSITIONED = open, not the bucket, no row, no `agent/*` lifecycle label — the
        # #1315 shape (an inert issue bound into the tree with nobody's judgment on it).
        # FIX #1451: parse qualified keys from gdesc (e.g., "homelab#1234")
        # The SET, not just the count (homelab#2565): trigger (c)'s debounce hashes the member
        # KEYS, so a member ruled, added or removed moves the fingerprint while a ride that rules
        # nothing leaves it unchanged. ONE predicate, two derivations — the count is the set's word
        # count, so the two can never disagree about WHICH members are undispositioned. Own-repo
        # members print bare `#n`, cross-repo ones `repo#n` (the `gadopt_unl` spelling below).
        gundisp_set="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" --arg ad "$gdisp_ad" --arg df "$gdisp_df" --arg GREPO "$repo" \
          '(($d | split(" ") | map(select(. != "")))) as $D
           | ($ad | split(" ") | map(select(. != ""))) as $AD
           | ($df | split(" ") | map(select(. != ""))) as $DF
           | ["agent/queued","agent/in-progress","agent/review","agent/blocked","agent/arbitrate","agent/error","agent/done","agent/linked"] as $LC
           | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "OPEN") | select(.title | startswith("post-launch:") | not)
                  | select(("\(.repo)#\(.number)") as $qk
                           | (if .repo == $GREPO then (.number | tostring) else null end) as $bk
                           | ($AD | index($qk)) == null and ($bk == null or ($AD | index($bk)) == null)
                             and (($DF | index($qk)) == null and ($bk == null or ($DF | index($bk)) == null)))
                  | select(((.labels // []) | map(.name)) | any(. as $l | ($LC | index($l)) != null) | not)]
           | sort_by(.repo, .number)
           | map(if .repo == $GREPO then "#\(.number)" else "\(.repo)#\(.number)" end) | join(" ")' 2>/dev/null || echo "")"
        gundisp_n=0
        for _gk in $gundisp_set; do gundisp_n=$(( gundisp_n + 1 )); done
        # ── ADOPTED-OPEN-UNLABELLED — the silent deadlock (homelab#2052; live: #1910 under theme
        # #1907 / Goal #1906). A member that is `adopted` on the store, OPEN, not a container, and
        # carrying NO `agent/*` lifecycle label is COUNTED by the completion predicate above (it
        # holds (b) and the tree-empty key) while no waker is its own: dispatch reads
        # `agent/queued` only (ADR-122 (2)), trigger (c) sees UNDISPOSITIONED members only, and
        # the report-only reader that would have named it was retired with the bare-tree-member
        # walk (ADR-122 (1)) because it QUEUED from shape. Visibility only: ONE report line, no
        # re-queue, no label write — a human queues it or rules it deferred on the store.
        # Containers by title (the theme-candidate regex, scripts/goal-lint.sh) are excluded: a
        # `theme:` container is adopted-open-unlabelled by construction and trigger (e) IS its
        # waker. rule #6: only from a store that READ (`gdisp_ok`) — a blind read has no
        # `adopted` rows to name and must not fabricate the class. Byte-stable on purpose: sorted
        # numbers, no ages/timestamps — `kidsall` carries no createdAt (widening its --json list
        # would re-pin every goal fixture's CALL line), and the replayed report must be
        # deterministic. Own-repo members print bare `#n`, cross-repo ones `repo#n` (the two
        # spellings `gopen_n_ckpt` matches against $AD).
        # No `item_class_push` row: a new board class has three homes (this enum, agents/board.sh,
        # the class table in docs/agents/observability-and-retro.md) and #2052 declares none of
        # them — the ORPHANS surface is the deliverable; the class is its own issue if wanted.
        gadopt_unl=""
        if [ "$gdisp_ok" = 1 ]; then
          gadopt_unl="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" --arg ad "$gdisp_ad" --arg GREPO "$repo" \
            '(($d | split(" ") | map(select(. != "")))) as $D
             | ($ad | split(" ") | map(select(. != ""))) as $AD
             | ["agent/queued","agent/in-progress","agent/review","agent/blocked","agent/arbitrate","agent/error","agent/done","agent/linked"] as $LC
             | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.state == "OPEN")
                    | select((.title // "") | test("^(post-launch|theme|stint|retro-batch):"; "i") | not)
                    | select(("\(.repo)#\(.number)") as $qk
                             | (if .repo == $GREPO then (.number | tostring) else null end) as $bk
                             | ($AD | index($qk)) != null or ($bk != null and ($AD | index($bk)) != null))
                    | select(((.labels // []) | map(.name)) | any(. as $l | ($LC | index($l)) != null) | not)]
             | sort_by(.repo, .number) | map(if .repo == $GREPO then "#\(.number)" else "\(.repo)#\(.number)" end) | join(" ")' 2>/dev/null || echo "")"
        fi
        if [ -n "$gadopt_unl" ]; then
          orphans="${orphans}[$repo] ⏸ goal #${g}: adopted-open member(s) ${gadopt_unl} carry NO agent/* state label — counted by the completion predicate (assembly held) but with no waker of their own (dispatch reads agent/queued only, ADR-122 (2); trigger (c) sees undispositioned only). Visibility only, nothing written: a human queues (agent/queued) or rules it deferred on the store (homelab#2052).\n"
        fi
        set -- $gdesc; gtotal_n=$#
        if [ -n "$gcomments" ]; then
          _gf_find "$slug" "$g" "$gcomments" && gf_rc=0 || gf_rc=$?
        else
          # Same failed prefetch as above — 2 = UNREADABLE, which the burn-down write below
          # already gates on. Clearing GF_ID/GF_BODY is load-bearing: they are globals and would
          # otherwise carry the PREVIOUS goal's store into this iteration.
          GF_ID=""; GF_BODY=""; gf_rc=2
        fi
        gfbody="$GF_BODY"
        gbd="${gopen_n} open / ${gclosed_n} closed of ${gtotal_n} descendants"
        gcur="$(printf '%s\n' "$gfbody" | awk '/^burn-down:/{sub(/^burn-down: /,""); print; exit}')"
        # gf_rc=2 (comments UNREADABLE) skips the write outright: the `-` sentinel means
        # CONFIRMED absent, and a blind create risks a second store comment (PR#398 r2).
        if [ "$gcur" != "$gbd" ] && [ "${gf_rc:-2}" != "2" ]; then
          gf_burndown "$slug" "$g" "$gbd" "${GF_ID:--}" "$gfbody" >/dev/null 2>&1 \
            || echo "  [$repo] ⚠ goal #${g}: burn-down write refused — store stale, checkpoint counting unaffected" >&2
        fi
        gcounts="$(printf '%s\n' "$gfbody" | gf_parse_counts)"
        gtot="${gcounts% *}"; gdisp="${gcounts#* }"
        gundisp=$(( gtot - gdisp ))
        # ── THE TREE-EMPTY KEY into post-launch — a `Base: master` GOAL (homelab#1450) ────────
        # Runs BEFORE trigger (b) below and is the RETIRING EDGE (b) never had for a themed Goal.
        # (b) is the operator's 2026-08-05 deadlock backstop and it must keep firing when a ruling
        # is genuinely due; what it lacked was a way to STOP. An ordinary Goal retires it through
        # `gpl` at assembly merge; a `Base: master` Goal (ADR-126 — batching lives in the level-2
        # theme branches, so there is no assembly PR and deliberately no `Assembly-for:` trailer)
        # had no such edge, and (b) re-summoned a reasoning session every tick from tree-empty
        # until a human applied the verdict — 13 rides on Goal #1162, 11 of them ruling nothing.
        # ADR-102's midpoint is TRUE at this moment ("shipping to production, awaiting a verdict"),
        # so the scan writes it deterministically instead of paying a session to re-derive it.
        # What this does NOT change: the goal stays OPEN, the three verdict terminals are
        # untouched (they are read above, before and independent of `gpl`), and triggers (a)/(c)
        # keep waking the checkpoint post-launch — a new store finding or a new undispositioned
        # sprout still gets its ride. The recommendation channel is the post-launch play's own
        # "say when a verdict looks due" leg, and `agents/board.sh` §VERDICT DUE now surfaces the
        # goal to the human, which the pre-launch state never did.
        # THE BASE READ IS THE ONE PARSER (ADR-122 (3), homelab#1431) via this file's own `ib_get`
        # — block first, legacy `Base:` line second, and the LEGACY-GRAMMAR meter on stderr is
        # deliberately not suppressed. Three outcomes, and the difference between them is the
        # whole safety story:
        #   • ib_get FAILED — exit 2, the body's machine block is MALFORMED (or the parser is
        #     unreachable) → HOLD and report. An unreadable Base is not "master": rule #6, never
        #     fail INTO a write, and this write is a state-machine transition on someone's Goal.
        #   • no `Base:` at all → NOT malformed, just a pre-#1053 body. Nothing is written and the
        #     behaviour is exactly what it was: (b) fires. The place that demands the line is the
        #     decompose gate (homelab#1053), which refuses at queue time; retro-fitting that
        #     refusal here would relabel every legacy goal's report surface for no new safety.
        #   • `Base:` = the repo's default branch → the themed shape. Transition.
        # Anything else (`goal/**`) keeps the assembly-PR key and is untouched, byte for byte.
        # The `-z "$gverdict"` conjunct is a BELT, not a live branch: every verdict path above
        # sets `gacted` and `continue`s, so it is already empty here. It is written anyway because
        # this leg WRITES, and a future edit to the terminal legs must not be able to make a
        # midpoint land on a goal a human has just ruled.
        # ONE read per goal (homelab#1423): the tree-empty key below and the theme nomination
        # after it both turn on this value, and each `ib_get` prints the LEGACY-GRAMMAR meter
        # once — two reads would double-count the migration meter for every legacy-line goal.
        if gbase_g="$(ib_get Base "${repo:-}#${g}" "$gbody")"; then
          gbase_ok=1
          # the unit_lane_record trim idiom: leading + trailing whitespace, nothing else.
          gbase_g="${gbase_g#"${gbase_g%%[![:space:]]*}"}"; gbase_g="${gbase_g%"${gbase_g##*[![:space:]]}"}"
        else
          gbase_ok=0; gbase_g=""
        fi
        if [ "$gopen_n_ckpt" -eq 0 ] && [ "$gclosed_n" -gt 0 ] && [ "$gpl" -eq 0 ] && [ -z "$gverdict" ]; then
          if [ "$gbase_ok" != 1 ]; then
            orphans="${orphans}[$repo] ⛔ goal #${g}: its \`Base:\` line is UNREADABLE (malformed machine block, or agents/issue_body.py is unreachable) — the tree-empty post-launch transition is HELD (rule #6: never fail INTO a write). Fix the block, or label the goal by hand.\n"
          else
            if [ -n "$gbase_g" ] && [ "$gbase_g" = "${default_branch:-master}" ]; then
              if goal_enter_post_launch "$slug" "$repo" "$g" \
                   "🤖 **assembly-complete** — every child of this goal is closed and its adopted-open descendant set is EMPTY. This goal declares \`Base: ${gbase_g}\`, so it is a THEMED goal (ADR-126): its batching value landed in the level-2 theme branches, there is no assembly PR and deliberately no \`Assembly-for:\` trailer. The tree emptying IS its assembly-complete moment, so this transition is written here rather than at a merge (homelab#1450)." \
                   "assembly-complete at tree-empty (Base: ${gbase_g} — themed goal, no assembly PR)" \
                   "the descendant tree completed with \`Base: ${gbase_g}\`" \
                   "post-launch"; then
                # `gpl` is what trigger (b) reads: setting it retires (b) in THIS pass too, so the
                # transition and the redundant summons never both happen on the same tick.
                # `gacted` is past its `continue` here and is set only as the pass's own record of
                # what the lane did — deliberately NOT a skip: (a)/(c) below still get to fire.
                gpl=1
                gacted="post-launch"
              fi
            fi
          fi
        fi
        # ── THEME NOMINATION + trigger (e), the deterministic half of ADR-126 v1.3.1 delta 4
        # (homelab#1423 leg A). ADR-094: the SHELL nominates, the goal-checkpoint session judges
        # membership (topic / live deliverable / servable lane / ¬hotfix) and mints the level-2 —
        # nothing here writes a label, a comment or an issue. Only a THEMED goal (`Base:` = the
        # repo default branch) nominates; a `goal/**` goal batches in its own assembly and is
        # untouched. NO trigger of its own: a nomination rides along on a checkpoint that fires
        # for (a)/(b)/(c) — a new sprout is undispositioned and wakes the checkpoint anyway, so a
        # declined nomination needs no marker and nothing re-fires forever (the #1450 class).
        # Everything reaches the session through the `--item` side value (`themes=`,
        # `theme-complete=`), carried by `goal_theme_side` exactly like `assembly_cr_prs`.
        gthemes=""; gtheme_done=""
        if [ "$gbase_ok" != 1 ]; then
          echo "  [$repo] ⚠ goal #${g}: \`Base:\` unreadable (malformed machine block, or agents/issue_body.py unreachable) — theme nomination skipped this pass"
        elif [ -n "$gbase_g" ] && [ "$gbase_g" = "${default_branch:-master}" ]; then
          # CANDIDATES = open descendants that are WORK items: not a container by title (the same
          # regex scripts/goal-lint.sh uses), carrying none of the in-flight/terminal lifecycle
          # labels (a queued-but-undispatched sprout IS a candidate — re-homing it is free), and
          # whose own body reads `Base:` absent or = the default branch (a member already on a
          # `goal/<g>-…` branch is themed; skip). The body read is ONE `gh issue view` per
          # candidate — `kidsall` carries no bodies and there are few candidates per goal.
          # #1451: `kidsall` is the STACK's list and `gdesc` holds `<repo>#<n>` keys. Candidates are
          # the GOAL's-repo members only: a footprint is a repo-relative path (the same path in two
          # repos is not a shared surface), the theme branch + its assembly PR live in the goal's
          # repo, and the `themes=` side value carries bare numbers — so a cross-repo member is
          # never nominated. `.repo` rides along so the body read names the candidate's own repo.
          # A `deferred` member is "not this Goal's" (ADR-122 (4)) — never a theme candidate either:
          # nominating it would re-home work the container already ruled out of scope.
          gcands="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" --arg df "$gdisp_df" --arg GREPO "$repo" \
            '(($d | split(" ") | map(select(. != "")))) as $D
             | ($df | split(" ") | map(select(. != ""))) as $DF
             | ["agent/in-progress","agent/review","agent/done","agent/error","agent/blocked"] as $LC
             | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.repo == $GREPO)
                    | select(.state == "OPEN")
                    | ("\(.repo)#\(.number)") as $qk | (.number | tostring) as $bk
                    | select(($DF | index($qk)) == null and ($DF | index($bk)) == null)
                    | select((.title // "") | test("^(post-launch|theme|stint|retro-batch):"; "i") | not)
                    | select(((.labels // []) | map(.name)) | any(. as $l | ($LC | index($l)) != null) | not)]
             | sort_by(.number) | .[] | "\(.repo) \(.number)"' 2>/dev/null || true)"
          gfeed=""
          while read -r crepo cn; do
            [ -n "$cn" ] || continue
            if ! cbody="$(gh issue view "$cn" --repo "${ORG}/${crepo}" --json body 2>/dev/null | jq -r '.body // ""' 2>/dev/null)"; then
              echo "  [$repo] ⚠ goal #${g}: body of #${cn} unreadable — not a theme candidate this pass"; continue
            fi
            if ! cbase="$(ib_get Base "${repo:-}#${cn}" "$cbody")"; then
              echo "  [$repo] ⚠ goal #${g}: #${cn} has a malformed machine block — not a theme candidate this pass"; continue
            fi
            cbase="${cbase#"${cbase%%[![:space:]]*}"}"; cbase="${cbase%"${cbase##*[![:space:]]}"}"
            [ -z "$cbase" ] || [ "$cbase" = "${default_branch:-master}" ] || continue
            ctouch="$(ib_get Touches "${repo:-}#${cn}" "$cbody")" || ctouch=""
            gfeed="${gfeed}${cn}|${ctouch}\n"
          done <<EOF_GCANDS
$gcands
EOF_GCANDS
          ggroups="$(printf '%b' "$gfeed" | fp_theme_groups)"
          while IFS='|' read -r gsurf gmem; do
            [ -n "$gsurf" ] && [ -n "$gmem" ] || continue
            echo "  [$repo] goal #${g}: THEME nominated ${gsurf} ← $(printf '%s' "$gmem" | sed 's/\([0-9][0-9]*\)/#\1/g')"
            gthemes="${gthemes:+${gthemes};}${gsurf}:$(printf '%s' "$gmem" | tr ' ' '+')"
          done <<EOF_GTHEMES
$ggroups
EOF_GTHEMES
          [ -n "$gthemes" ] && goal_theme_side="${goal_theme_side:-} ${repo}:issue-${g}:themes=${gthemes}"
          # ── trigger (e): a THEME whose tree is done and whose branch has no PR yet — the
          # assembly PR `goal/<g>-<slug> → master` (body `Fixes #<theme>`) is DUE, and opening it
          # is the checkpoint's act. The trigger retires by itself the moment ANY PR exists for
          # the branch (`--state all`: a closed one counts — re-opening is a human's call, not a
          # re-summons). rule #6: an unreadable body or PR probe HOLDS (no unit from (e), one ⚠).
          # Same repo scope as the candidates (#1451): a theme is a level-2 of the goal in the
          # goal's repo — its branch and assembly PR live there, and `theme-complete=` carries
          # bare numbers. The theme's OWN descendants may sit in any repo (`parentKey` walk).
          # The walk PRUNES a `deferred` subtree (ADR-122 (4): the completion predicate counts
          # ADOPTED-OPEN members only, and (e) is a completion predicate): a member the checkpoint
          # ruled "real work, not this Goal's — lineage kept, unqueued" stays OPEN by design and
          # must not hold the theme's assembly. Goal #1640's theme #1768 sat complete for a day
          # behind `agent-runtime#142` (deferred 2026-09-22T21:54Z, three levels down) because
          # the walk counted states, not rulings. rule #6: with the store unreadable the walk
          # cannot tell a deferred subtree from a live one — HOLD with one ⚠, never guess either way.
          if [ "${gdisp_ok:-0}" != 1 ]; then
            gthemes_open=""
            echo "  [$repo] ⚠ goal #${g}: dispositions unreadable — the theme-complete walk (trigger e) is HELD this pass"
          else
          gthemes_open="$(printf '%s' "$kidsall" | jq -r --arg d "$gdesc" --arg GREPO "$repo" \
            '(($d | split(" ") | map(select(. != "")))) as $D
             | [.[] | select(("\(.repo)#\(.number)") as $k | ($D | index($k)) != null) | select(.repo == $GREPO)
                    | select(.state == "OPEN") | select((.title // "") | test("^theme:"; "i"))]
             | sort_by(.number) | .[] | "\(.repo) \(.number)"' 2>/dev/null || true)"
          fi
          while read -r trepo tn; do
            [ -n "$tn" ] || continue
            # the theme's OWN descendants (walked by qualified parentKey, depth-bounded like gdesc): ≥ 1,
            # all closed — a `deferred` node is pruned WITH its subtree (the store keys a same-repo
            # member bare and a cross-repo member `repo#n`, the same two spellings gopen_n_ckpt reads)
            tstate="$(printf '%s' "$kidsall" | jq -r --arg p "${trepo}#${tn}" --arg df "$gdisp_df" --arg GREPO "$repo" '
              . as $all
              | ($df | split(" ") | map(select(. != ""))) as $DF
              | def deferred($n): (("\(.repo)#\(.number)") as $qk | (if .repo == $GREPO then (.number | tostring) else null end) as $bk
                                   | (($DF | index($qk)) != null) or ($bk != null and ($DF | index($bk)) != null));
                def kids($x): [$all[] | select(.parentKey == $x) | select(deferred(.) | not) | "\(.repo)#\(.number)"];
                def desc($x; $depth): if $depth > 6 then [] else (kids($x) as $k | $k + ([$k[] | desc(.; $depth + 1)] | add // [])) end;
              (desc($p; 0) | unique) as $T
              | [$all[] | select(("\(.repo)#\(.number)") as $k | ($T | index($k)) != null)]
              | if length == 0 then "none" elif all(.state == "CLOSED") then "closed" else "open" end' 2>/dev/null || echo "unreadable")"
            [ "$tstate" = "closed" ] || continue
            if ! tbody="$(gh issue view "$tn" --repo "${ORG}/${trepo}" --json body 2>/dev/null | jq -r '.body // ""' 2>/dev/null)"; then
              echo "  [$repo] ⚠ goal #${g}: theme #${tn} body unreadable — its assembly check is HELD this pass"; continue
            fi
            if ! tbase="$(ib_get Base "${repo:-}#${tn}" "$tbody")"; then
              echo "  [$repo] ⚠ goal #${g}: theme #${tn} has a malformed machine block — its assembly check is HELD this pass"; continue
            fi
            tbase="${tbase#"${tbase%%[![:space:]]*}"}"; tbase="${tbase%"${tbase##*[![:space:]]}"}"
            case "$tbase" in "goal/${g}-"?*) ;; *) continue ;; esac
            if ! tprs="$(gh pr list --repo "${ORG}/${trepo}" --head "$tbase" --state all --json number 2>/dev/null | jq -r 'length' 2>/dev/null)"; then
              echo "  [$repo] ⚠ goal #${g}: PR probe for theme #${tn} (${tbase}) unreadable — its assembly check is HELD this pass"; continue
            fi
            case "$tprs" in ''|*[!0-9]*) echo "  [$repo] ⚠ goal #${g}: PR probe for theme #${tn} (${tbase}) unreadable — its assembly check is HELD this pass"; continue ;; esac
            [ "$tprs" -eq 0 ] || continue
            echo "  [$repo] goal #${g}: THEME #${tn} complete (${tbase}) — assembly PR due"
            gtheme_done="${gtheme_done:+${gtheme_done}+}${tn}"
          done <<EOF_GTHEMES_OPEN
$gthemes_open
EOF_GTHEMES_OPEN
          [ -n "$gtheme_done" ] && goal_theme_side="${goal_theme_side:-} ${repo}:issue-${g}:theme-complete=${gtheme_done}"
        fi
        gck=""
        [ "$gundisp" -ge "${GOAL_CHECKPOINT_N:-5}" ] && gck="findings ${gundisp} undispositioned"
        if [ "$gopen_n_ckpt" -eq 0 ] && [ "$gclosed_n" -gt 0 ] && [ "$gpl" -eq 0 ]; then
          # ── (b) HOLD: the assembly PR is OPEN and awaiting a human (homelab#2477) ─────────────
          # (b) exists to get the assembly OPENED — the operator's 2026-08-05 deadlock backstop.
          # Once an OPEN `goal/**`-head PR carries THIS goal's line-anchored `Assembly-for: #<g>`
          # trailer (the same strong-link grammar the post-launch arm keys on), that job is DONE:
          # the next mover is a reviewer, a human or the merge. #1935 makes that wait long by
          # construction (BEHIND is terminal for a `goal/**` head), so without this hold the
          # predicate stays true every tick and re-summons a reasoning session that can only rule
          # "nothing to rule, waiting on the operator" — 29 rides / ~1 h on oracle-fleet#828
          # (PR#845), ~25/h, each ringing the doorbell into the next scan.
          # The hold is the state-fp idiom, clause-scoped (`state-fp:goal-checkpoint-b:<hash>`) and
          # written at DISPATCH time by the block at the bottom of this script — never at emission,
          # or a unit that lost the priority race would retire the clause without ever riding.
          # The fingerprint is the assembly PR's IDENTITY (STATE_FP_JQ_IDENTITY — its number, and
          # that it is open, which is this probe's own selection): ONE ride per assembly PR. The
          # hold releases only when that PR closes or is replaced by another; nothing that happens
          # ON the PR releases it — not a verdict, a content push, a check flip, a rebase or a
          # master-merge. Each of those has its own reader: CHANGES_REQUESTED is the `assembly-cr`
          # trigger's, a settled red check on machine-merged paths is the `assembly-ci-red` trigger's (the
          # ci-red clause's report line otherwise), and everything else is the
          # human's the PR is waiting on. Triggers (a), (c) and (e) are untouched by the hold.
          # rule #6, fail-OPEN: an unreadable PR probe or an unreadable fingerprint leaves (b)
          # firing exactly as it does today — the state-fp idiom's own direction.
          # The probe reads `prsjson` (the per-repo OPEN-PR fetch above), never a second fetch:
          # ONE fetch, two derivations, and the fixture inherits it the way it inherits `openall`.
          gb_pr="$(printf '%s' "${prsjson:-[]}" | jq -r --argjson n "$g" \
            '[.[] | select((.headRefName // "") | startswith("goal/"))
                  | select((.body // "") | test("(?mi)^[ \\t]*assembly-for:[ \\t]*#\($n)\\b"))
                  | .number] | sort | last // ""' 2>/dev/null || echo "")"
          case "$gb_pr" in ''|*[!0-9]*) gb_pr="" ;; esac
          gb_hold=0
          if [ -n "$gb_pr" ]; then
            # Unreadable probe → no fingerprint → (b) fires.
            gb_pair="$(pr_state_fp_pair "$slug" "$gb_pr" goal-checkpoint-b)"
            gb_cur="${gb_pair%%|*}"; gb_prev="${gb_pair#*|}"
            if [ -n "$gb_cur" ] && [ "$gb_cur" = "$gb_prev" ]; then
              gb_hold=1
              orphans="${orphans}[$repo] ⏳ goal #${g}: child-set complete pre-launch HELD — assembly PR #${gb_pr} is OPEN and awaiting a human (\`state-fp:goal-checkpoint-b:${gb_cur}\`, homelab#2477). Opening the assembly is all trigger (b) exists to do; the hold releases only when this PR closes or is replaced by another assembly PR.\n"
            else
              # Carry the PR to the dispatch site via a side map (the `assembly_cr_prs` shape):
              # the marker must gate on CONFIRMED selection, not on emission.
              goal_ckpt_b_prs="${goal_ckpt_b_prs} ${repo}:issue-${g}:${gb_pr}"
            fi
          fi
          [ "$gb_hold" = 1 ] || gck="${gck:+${gck} + }child-set complete pre-launch"
        fi
        # Trigger (c) — ADR-122 (4): an undispositioned member WAKES the checkpoint and never
        # blocks it. It is deliberately NOT part of gopen_n_ckpt, so (b) still fires alongside
        # it: the container is asked to RULE the member, not to wait on it.
        # ── (c) HOLD: one ride per undispositioned-member SET (homelab#2565, FU-281) ───────────
        # (c) is level-triggered on a COUNT, and a count is not a state: a member the container
        # has already ruled stays in the tree, so the predicate is true on every tick until the
        # member CLOSES — and each tick summons a reasoning session that can only rule "no
        # change". FU-281 measured 19 rulings on six Goals, 11 on #1640, four trigger-(c) fires
        # for ONE new member, each a sonnet session that stamped `no change`.
        # The hold is the state-fp idiom, clause-scoped (`state-fp:goal-checkpoint-c:<hash>`) and
        # written at DISPATCH time by the block at the bottom of this script — never at emission,
        # or a unit that lost the priority race would retire the clause without ever riding. The
        # fingerprint is the SET of undispositioned member keys, not their count: a member ruled,
        # added or removed moves it and the clause re-arms by itself, while a ride that rules
        # nothing leaves the set unchanged and earns no second ride.
        # The marker lives on the GOAL ISSUE (this clause's unit is issue-shaped — there is no PR
        # to annotate) and is read from `gcomments`, the comments payload the store read already
        # fetched: ONE fetch, two derivations (FU-084), never a second GET.
        # rule #6, fail-OPEN: an unreadable store keeps today's behaviour — (c) does not arm at
        # all (`gdisp_ok` gate below, unchanged) — and an unreadable fingerprint fires exactly as
        # it does today, the state-fp idiom's own direction.
        if [ "$gdisp_ok" = 1 ] && [ "$gundisp_n" -gt 0 ]; then
          gc_fp=""
          if [ -n "$gundisp_set" ]; then
            gc_fp="$(printf '%s' "$gundisp_set" | sha256sum 2>/dev/null | cut -c1-12)"
            case "$gc_fp" in *[!0-9a-f]*|'') gc_fp='';; esac
          fi
          gc_prev="$(issue_state_fp_for_clause goal-checkpoint-c "$gcomments")"
          if [ -n "$gc_fp" ] && [ "$gc_fp" = "$gc_prev" ]; then
            orphans="${orphans}[$repo] ⏳ goal #${g}: members ${gundisp_n} undispositioned HELD — the set is unchanged since the last goal-checkpoint dispatch (\`state-fp:goal-checkpoint-c:${gc_fp}\`, homelab#2565). The container already ruled this exact set; a member ruled, added or removed moves the fingerprint and the clause re-arms by itself, so a ride that rules nothing costs no second ride.\n"
          else
            gck="${gck:+${gck} + }members ${gundisp_n} undispositioned"
            # Carry the fingerprint to the dispatch site via a side map (the `assembly_cr_prs`
            # shape): the marker must gate on CONFIRMED selection, not on emission.
            if [ -n "$gc_fp" ]; then
              goal_ckpt_c_issues="${goal_ckpt_c_issues} ${repo}:issue-${g}:${gc_fp}"
            fi
          fi
        fi
        # Trigger (e) — ADR-126 v1.3.1: a theme's tree is done and its branch has no PR. Folded
        # into the ONE emit below, so a goal gets one unit per pass whatever fired.
        if [ -n "$gtheme_done" ]; then
          gck="${gck:+${gck} + }theme #$(printf '%s' "$gtheme_done" | sed 's/+/ #/g') complete"
        fi
        if [ -n "$gck" ]; then
          echo "  [$repo] goal #${g}: CHECKPOINT due (${gck}; store ${gtot} total / ${gdisp} dispositioned)"
          units="${units}goal-checkpoint|${repo}|issue-${g}\n"
          item_class_push "$repo" "issue-${g}" "container" "machine" "${default_branch:-}"
        fi
      done
    fi
    # ── BARE TREE MEMBERS OF OPEN GOALS — the walk RETIRED 2026-09-05 (ADR-122 (1)) ─────────
    # Filing is inert, no exceptions: no reader queues an issue from its SHAPE. A tree member
    # without `agent/queued` is the CONTAINER's to dispose (docs/agents/issue-authoring.md
    # §The lineage contract rule 9 — `undispositioned | adopted | deferred`, built in S8), never
    # the scan's to queue. History: homelab#1153 → PR#1242 → #1249 (three misfires in one tick).
    # <<<REPLAY:goal-lane<<<
    [ -n "$qblocked" ] && orphans="${orphans}[$repo] ⏳ queued-blocked (FU-087 native blocked-by; closure is seen next scan):\n${qblocked}"
    [ -n "$qcycles" ] && orphans="${orphans}[$repo] ⚠ blocked-by CYCLE (FU-087) — human-first, neither side dispatched:\n${qcycles}"
    swept="$(gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels \
      --jq '[.[]|(.labels|map(.name)) as $L|select($L|index("direction-change"))|"  issue #\(.number) — \(.title)"]|.[]' 2>/dev/null || true)"
    [ -n "$swept" ] && orphans="${orphans}[$repo] ⚠ direction-change — human sweep needed BEFORE dispatch:\n${swept}\n"
    # FU-069(a): `agent/error` = the anomaly circuit-breaker (merge-path.md §Runaway dispatch) —
    # HUMAN-FIRST, excluded from every actionable clause above/below. Reported so it never rots
    # silently, but a tick must not touch it (no dispatch, no relabel, no arbitration).
    errs="$( { gh issue list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels \
        --jq '[.[]|(.labels|map(.name)) as $L|select($L|index("agent/error"))|"  issue #\(.number) — \(.title)"]|.[]' 2>/dev/null || true; \
      gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels \
        --jq '[.[]|(.labels|map(.name)) as $L|select($L|index("agent/error"))|"  PR #\(.number) — \(.title)"]|.[]' 2>/dev/null || true; } )"
    [ -n "$errs" ] && orphans="${orphans}[$repo] ⚠ agent/error (anomaly breaker, FU-069) — human-first, NOT dispatched:\n${errs}\n"
    # `major` is now set on Renovate majors too (renovate-global.json), so gate the major clause on
    # UN-ARMED — an armed PR is the review reflex's, never the coordinator's (arming is the boundary).
    # (prsjson fetched ABOVE the queued loop since ADR-097 — the open-PR cap reads it first.)
    prs="$(printf '%s' "$prsjson" | jq -r '[.[]|(.labels|map(.name)) as $L|select((($L|index("major/awaiting-human"))|not) and (($L|index("agent/error"))|not) and ((($L|index("major")) and (.autoMergeRequest==null)) or ($L|index("merge-conflict")) or (.reviewDecision=="CHANGES_REQUESTED")))|"  PR #\(.number) — \(.title)"]|.[]')"
    # FU-124: an ARMED PR stuck BEHIND relies on GitHub's cron sweeper as its sole updater
    # trigger for the LAST open PR, and GitHub drops scheduled runs (sleep#100 hung ~1h).
    # DETERMINISTIC nudge: call the update-branch API directly — idempotent at GitHub (422 =
    # already current), self-limiting (a nudged PR stops being BEHIND), FAIL-LOUD on 403 (a
    # token-scope gap must be visible, not silent). No LLM, no unit, no session.
    # ⚠ MERGE-READY ONLY (#1649) — this loop is the THIRD call site of the update-branch mutation
    # (the other two are `agents/update-pr-branch.sh` legs 1 and 2) and it is a SIBLING of leg 1's
    # pick, so it carries leg 1's predicate or it bypasses the merge queue. It did bypass it: the
    # selector was armed ∧ BEHIND alone, so every armed+BEHIND PR was nudged on every master push —
    # including the codeowner parks leg 1 deliberately leaves BEHIND (measured #1649: PR#1576 ×87,
    # PR#1540 ×92, PR#1541 ×50 merge commits, each with its own `ci` run; the commits are authored
    # by THIS loop's identity, coordinator-git, not by the updater's homelab-merge — which is how
    # the churn was attributed to the updater for a week). The nudge now takes the half of leg 1's
    # predicate the snapshot can decide — `reviewDecision == APPROVED`, "nothing but currency + CI
    # left" — and leaves everything else to the updater, which owns the full predicate (the
    # `bot_approved_head` arm needs `reviews` + a per-candidate commits probe this fetch does not
    # carry, and duplicating it here would be a second reader of one predicate). A park
    # (REVIEW_REQUIRED) is therefore never nudged: it waits for its human, as leg 1 intends.
    # RENOVATE OWNS ITS OWN CURRENCY (ADR-153, 2026-10-12 — `rebaseWhen: behind-base-branch` is the org
    # default; it was ADR-141's two grouped Actions rules alone). The same predicate as
    # agents/update-pr-branch.sh leg 1, at this third call site: an UNTOUCHED Renovate PR (every
    # non-merge commit Renovate's) is Renovate's to rebase — a foreign merge flips it "Edited/Blocked"
    # and Renovate can then neither rebase nor autoclose it (sleep-tracking#185) — EXCEPT when it is
    # merge-ready: this loop's candidates are armed + BEHIND + APPROVED already, so GREEN is the one
    # test left, read from the shared per-PR probe (`renovate_probe`: commits + REST check-runs/status — the
    # fields are not listable, the 500k-node cap 2026-09-08), paid only for Renovate-authored candidates.
    # Green → nudge (currency is the only gap, the updater's); not green or no rollup → skip.
    # Unreadable probe = HOLD (rule #6), never a nudge on unknown authorship.
    # >>>REPLAY:fu124-nudge>>>
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|select((.autoMergeRequest!=null) and (.mergeStateStatus=="BEHIND") and (.reviewDecision=="APPROVED"))|.number'); do
      u_oid="$(printf '%s' "$prsjson" | jq -r --argjson u "$u" '.[]|select(.number==$u)|.headRefOid//""')"
      # Login shape (homelab#2007): `app/<slug>` from pr list, `<slug>[bot]` from the commits probe —
      # strip both before the prefix test (the update-pr-branch.sh RENOVATE_LOGIN_JQ def, inlined).
      # The predicate is agents/renovate-currency.sh's (shared with update-pr-branch.sh — one reader).
      if renovate_author "$(printf '%s' "$prsjson" | jq -c --argjson u "$u" '.[]|select(.number==$u)')"; then
        if ! u_cj="$(renovate_probe "$slug" "$u" "$u_oid")"; then
          echo "  [$repo] FU-124: #${u} commit/checks probe unreadable — HOLDING, not nudging (rule #6; the updater cron retries)"
          continue
        fi
        if renovate_untouched "$u_cj"; then
          if renovate_green "$u_cj"; then
            echo "  [$repo] FU-124: #${u} Renovate-authored, untouched and MERGE-READY (armed, APPROVED, green) — currency is the only gap, the updater's (ADR-153); nudging"
          elif renovate_merged_into "$u_cj"; then
            # A foreign merge commit is on it (an earlier nudge or updater pass whose update missed):
            # Renovate has disowned it, so skipping would leave a zombie — hand it back (2026-10-24).
            renovate_handback "$slug" "$u" "  [$repo] FU-124:"
            continue
          else
            echo "  [$repo] FU-124: #${u} Renovate-authored, untouched and not green — Renovate's to rebase (rebaseWhen behind-base-branch, ADR-153); skipping"
            continue
          fi
        fi
      fi
      if gh api -X PUT "repos/${slug}/pulls/${u}/update-branch" \
        ${u_oid:+-f expected_head_sha="$u_oid"} >/dev/null 2>&1; then
        echo "  [$repo] FU-124: nudged updater — update-branch on armed BEHIND PR #${u}"
      else
        echo "  [$repo] FU-124: update-branch on PR #${u} failed (422 = race safe; other = investigate) — updater cron remains the backstop"
      fi
    done
    # <<<REPLAY:fu124-nudge<<<
    # ADR-094 units: each predicate row IS an action class — (clause, repo, item), the LLM never picks.
    # AUTHOR-scoped (2026-08-02, found live on snore#15): the fix-round play only has a mandate
    # over WORKER-authored PRs (same WORKER_AUTHOR scope as the reflex's C9). A human/operator PR
    # with CHANGES_REQUESTED stays on the report surface above — before this filter, every tick
    # dispatched a session that re-concluded "human PR, no mandate" (a per-tick sonnet leak, the
    # same absorbing-belt class as the WIP-hold jq-null bug).
    # >>>REPLAY:changes-requested-gate>>>
    # FU-143: an ASSEMBLY PR (head goal/**) with changes-requested is EXCLUDED from fix-round
    # dispatch — a fix round pushes to the PR head, and the head IS the protected goal/**
    # integration branch (the push would be refused). Instead, emit a goal-checkpoint unit
    # for the goal referenced by the Assembly-for: #<n> trailer (trigger=assembly-cr).
    # Debounced with state-fp: marker (homelab#198). Excludes agent/error and agent/blocked
    # PRs as every clause does.
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|select(((.headRefName // "")|startswith("goal/")) and (.reviewDecision=="CHANGES_REQUESTED"))|.number'); do
      # Breaker labels: agent/error (FU-069 human-first) and agent/blocked (human-waiting).
      if printf '%s' "$prsjson" | jq -e --argjson n "$u" '[.[]|select(.number==$n)|.labels[].name] | index("agent/error") != null' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ ASSEMBLY PR #${u} has changes-requested but carries agent/error — human-first (FU-143)\n"
        continue
      fi
      if printf '%s' "$prsjson" | jq -e --argjson n "$u" '[.[]|select(.number==$n)|.labels[].name] | index("agent/blocked") != null' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ ASSEMBLY PR #${u} has changes-requested but carries agent/blocked — human-waiting (FU-143)\n"
        continue
      fi
      # Extract the line-anchored Assembly-for: #<n> trailer from the PR body (same strong-link
      # shape the goal-lane post-launch transition keys on — IL-T18).
      g="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)|(.body//"")|capture("(?mi)^[ \\t]*assembly-for:[ \\t]*#(?<g>[0-9]+)\\b")|.g' 2>/dev/null || echo "")"
      case "$g" in ''|*[!0-9]*)
        # v1.3 themed assembly discriminator (homelab#1229): a goal/** HEAD whose body carries
        # `Fixes #<level-2>` where the level-2 is a task/goal descendant routes to the goal
        # ancestor via goal_resolve_ancestor. The themed shape (Goal #1162) deliberately has
        # NO Assembly-for: trailer — the Fixes keyword closes the theme container on merge.
        g="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)|(.body//"")|capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)")|.i' 2>/dev/null || echo "")"
        case "$g" in ''|*[!0-9]*)
          orphans="${orphans}[$repo] ⚠ ASSEMBLY PR #${u} has changes-requested but no line-anchored \`Assembly-for: #<n>\` trailer — cannot route to a goal; report-only (FU-143)\n"
          continue
        ;; esac
        # Resolve the goal ancestor from the Fixes-referenced issue.
        command -v goal_resolve_ancestor >/dev/null 2>&1 || . "${HERE}/goal-budget.sh"
        goal_resolve_ancestor "$slug" "$g"
        if [ -z "$GB_GOAL" ]; then
          orphans="${orphans}[$repo] ⚠ ASSEMBLY PR #${u} has changes-requested and \`Fixes #${g}\` but #${g} is not a task/goal descendant — cannot route to a goal; report-only (FU-143)\n"
          continue
        fi
        g_fixes="$g"
        g="$GB_GOAL"
        echo "  [$repo] ASSEMBLY PR #${u} has changes-requested — resolved goal #${g} from v1.3 themed shape (\`Fixes #${g_fixes}\` → goal_resolve_ancestor, homelab#1229)"
      ;; esac
      # state-fp debounce: one ride per verdict state (homelab#198).
      afp="$(pr_state_fp_pair "$slug" "$u" assembly-cr)"; afp_prev="${afp#*|}"; afp_cur="${afp%%|*}"
      if [ -n "$afp_cur" ] && [ "$afp_cur" = "$afp_prev" ]; then
        orphans="${orphans}[$repo] ⏳ ASSEMBLY PR #${u} changes-requested DEBOUNCED — state unchanged since the last goal-checkpoint emit for goal #${g} (\`state-fp:assembly-cr:${afp_cur}\`, homelab#198). The assembly PR still has CHANGES_REQUESTED and the goal-checkpoint unit was already emitted; a human (or new content) is the next mover.\n"
        continue
      fi
      # Emit a goal-checkpoint unit for the goal (trigger=assembly-cr).
      echo "  [$repo] ASSEMBLY PR #${u} has changes-requested (FU-143) — emitting goal-checkpoint for goal #${g} (trigger=assembly-cr)"
      units="${units}goal-checkpoint|${repo}|issue-${g}\n"
      item_class_push "$repo" "issue-${g}" "container" "machine" "${default_branch:-}"
      # Carry the assembly PR number to the dispatch site via a side map (not the unit tuple,
      # whose 4th field is uclass and 5th is uparent). Written at emission, consumed at the
      # confirmed-dispatch site (>>>REPLAY:dispatch-marker>>>) where the state-fp marker is
      # recorded — the debounce write must gate on confirmed selection, not on emission, or a
      # higher-priority clause winning the same tick silently sinks the goal-checkpoint forever.
      assembly_cr_prs="${assembly_cr_prs} ${repo}:issue-${g}:${u}"
    done
    cr_le_prs=""   # per-repo cache of the lastEditedAt read (pr_last_edited_merge): ONE query per repo per tick, lazily
    for u in $(printf '%s' "$prsjson" | jq -r --arg wa "${WORKER_AUTHOR:-app/homelab-agents-1234}" '.[]|(.labels|map(.name)) as $L|select((($L|index("major/awaiting-human"))|not) and (($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and (($L|index("agent/blocked"))|not) and (.reviewDecision=="CHANGES_REQUESTED") and (.author.login==$wa) and (((.headRefName // "")|startswith("goal/"))|not))|.number'); do
      # ADR-094 project-WIP hold, same rationale as the queued gate above (meta-9, 2026-07-21:
      # while #60's fix round ran, every tick woke a redundant judge whose dispatch the launcher's
      # WIP=1 pre-flight would refuse — the Running worker IS this unit's in-flight work; C4/C5
      # re-emits if it dies, and the next bot verdict retires the clause).
      # FU-146 PER-ITEM hold (2026-08-06). The project-wide hold below was written when
      # REPO_MAX_WIP was 1, where "a worker is Running here" and "a worker is Running on THIS PR"
      # were the same sentence. ADR-097 raised the cap to 3 and silently made it a no-op for its
      # stated purpose: measured on circles PR#39, every tick AND doorbell re-emitted this unit
      # while its own fix round rode — ~59 of 71 coordinator sessions did nothing, and 13 of that
      # PR 22 comments were bot noise a human has to read past.
      # Key on the PR own linked issue vs the live ride pod names (agent-<stack>-issue-<n>-r<k>).
      # FAIL-SAFE BY CONSTRUCTION: no link found, or no pod probe this tick, falls through to the
      # project-wide behaviour unchanged — so this can only ADD holds, never remove one. And the
      # hold is conditioned on a LIVE pod, so it self-releases when that pod exits; it cannot wedge.
      pr_issue="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[] | select(.number == $n)
          | (.body // "")
          | (capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i) // ""' 2>/dev/null)" || pr_issue=""
      if [ -n "$pr_issue" ] && [ -n "$WIPPODS_JSON" ] \
         && printf '%s' "${WIPPODS_JSON:-null}" | jq -e --arg pat "issue-${pr_issue}-" \
              '[.items[]? | select((.metadata.name // "") | contains($pat))] | length > 0' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ changes-requested held — a worker is already riding issue #${pr_issue} (FU-146 per-item):\n  PR #${u}\n"
        continue
      fi
      # FU-146 session-currency (the #153 storm, leg (a) for the PR lanes): a coordinator session
      # riding the linked issue is that item's in-flight work — same self-releasing shape.
      if sess_holds "issue-${pr_issue}"; then
        orphans="${orphans}[$repo] ⏳ changes-requested held (item session in flight) — a coordinator session is riding issue #${pr_issue} (FU-146):\n  PR #${u}\n"
        continue
      fi
      # BLOCKED-SOURCE hold (2026-08-07): an `agent/blocked` source issue is a HUMAN gate (budget
      # refusal, design decision) — re-judging its PR cannot move it and burned one sonnet judge
      # per cycle on circles PR#58 (AGENT_BUDGET_REFUSED, two sessions in 25 min). Fail-safe like
      # the hold above: no link, or issue not in openall → falls through unchanged; self-releases
      # the tick after the human clears the label (openall is re-fetched every tick).
      if [ -n "$pr_issue" ] \
         && printf '%s' "${openall:-null}" | jq -e --argjson n "$pr_issue" \
              '[.[] | select(.number == $n) | .labels[].name] | index("agent/blocked") != null' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ changes-requested held — source issue #${pr_issue} is agent/blocked (human-gated):\n  PR #${u}\n"
        continue
      fi
      if [ -n "$wip_busy" ]; then
        orphans="${orphans}[$repo] ⏳ changes-requested trigger held (project WIP at ${REPO_MAX_WIP} in ${repo}):\n  PR #${u}\n"
        continue
      fi
      # FU-147: the SAME no-op detection FU-115b gives the ci-red path. A fix round that completes
      # without pushing is otherwise invisible here, and the clause simply re-dispatches an
      # identical round forever. Live case that motivated it: circles#32 r3 died on a
      # goose-32602 truncation, reported `exit_status: clean`, banked nothing, and only a human
      # asking "where is the commit?" caught it. Reached only with NO live worker (both holds
      # above ran first), so a running round is never mistaken for a finished one.
      # Also carries the reviewable_again probe (homelab#975): reviews added to the same fetch.
      cr_probe="$(gh pr view "$u" --repo "$slug" --json comments,commits,reviews 2>/dev/null)" || cr_probe=''
      # blocked-on predicate (homelab#1188): if a terminal ruling recorded a blocker and it is
      # still unresolved, report instead of dispatch (homelab#1427).
      cr_boc="$(pr_blocked_on_check "$slug" "$u" "$cr_probe")"
      case "$cr_boc" in
        blocked|blocked\|*)
          orphans="${orphans}[$repo] ⏳ changes-requested BLOCKED-ON — PR #${u}: a terminal ruling recorded \`blocked-on: ${cr_boc#blocked|}\` and the blocker is still unresolved (homelab#1188). No ride is spent to re-derive the same answer.\n"
          continue
          ;;
      esac
      # reviewable_again hold (homelab#975): a fix round that pushed a new commit is the
      # reviewer's work item, not the coordinator's — the next bot verdict retires the clause.
      # Same predicate as review-reflex.sh `reviewable_again` (newest non-merge commit OR the body's
      # lastEditedAt > newest APPROVED/CHANGES_REQUESTED review). Fail-safe: a failed or empty probe falls through.
      # BODY-EDIT LEG (homelab#2168): `gh pr view` has no lastEditedAt field (asking for it aborted
      # every review tick, 2026-10-06 — quickfix 914b2b3c), so it comes from GraphQL through the
      # reflex's ONE home, agents/pr-last-edited.sh — fetched lazily, once per repo per tick, for
      # every CHANGES_REQUESTED PR in prsjson, then merged into this PR's probe BY NUMBER. A failed
      # read degrades (WARN on stderr, no lastEditedAt) to the commit-time rule; it never aborts.
      cr_reviews=""
      if [ -n "$cr_probe" ]; then
        [ -n "$cr_le_prs" ] || cr_le_prs="$(pr_last_edited_merge "$slug" "$prsjson")"
        cr_le="$(printf '%s' "$cr_le_prs" | jq -r --argjson n "$u" '.[] | select(.number == $n) | .lastEditedAt // ""' 2>/dev/null)" || cr_le=""
        if [ -n "$cr_le" ]; then
          cr_probe="$(printf '%s' "$cr_probe" | jq -c --arg le "$cr_le" '.lastEditedAt = $le' 2>/dev/null)" || cr_probe=""
        fi
        cr_reviews="$(pr_reviewable_again "$cr_probe")"
      fi
      # Reviewable again AND `merge-conflict`: not held — the merge-conflict clause below takes it
      # (homelab#3846's rule: a hold never waits on a reviewer that skips the PR's current state;
      # the reflex does not pick a DIRTY PR, so "re-review pending" would wait forever — #4382 sat
      # 16 h). Silent here: that clause owns the PR's line (its unit or its own hold).
      if [ -n "$cr_reviews" ] \
         && printf '%s' "$prsjson" | jq -e --argjson n "$u" '[.[] | select(.number == $n) | .labels[].name] | index("merge-conflict") != null' >/dev/null 2>&1; then
        continue
      fi
      if [ "$cr_reviews" = held-body ]; then
        orphans="${orphans}[$repo] ⏳ changes-requested held (re-review pending — PR body edited ${cr_le} after the verdict):\n  PR #${u}\n"
        continue
      fi
      if [ -n "$cr_reviews" ]; then
        head8="$(printf '%s' "$cr_probe" | jq -r 'def is_merge: (.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request ")); ([.commits[]? | select(is_merge | not)] | sort_by(.committedDate) | last | .oid) // ""' 2>/dev/null | cut -c1-8)"
        orphans="${orphans}[$repo] ⏳ changes-requested held (re-review pending — round pushed ${head8}):\n  PR #${u}\n"
        continue
      fi
      cr_noop=""
      if [ -n "$cr_probe" ]; then
        cr_probe="$(arb_trust_enrich "$slug" "$u" "$cr_probe")"
        cr_noop="$(printf '%s' "$cr_probe" | jq -r "$NOOP_ROUND_JQ" 2>/dev/null)" || cr_noop=""
      fi
      if [ -n "$cr_noop" ]; then
        # homelab#1910: the first no-op after an ARBITRATE directive re-runs at the launcher; the
        # second (or one with no directive to re-run) escalates below exactly as before.
        cr_nr="$(noop_rerun_check "$slug" "$cr_probe" "$pr_issue")"
        cr_head="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[] | select(.number == $n) | .headRefName // ""' 2>/dev/null)" || cr_head=""
        if [ "${cr_nr%%|*}" = rerun ] && [ -n "$cr_head" ]; then
          noop_rerun_emit "$repo" "$slug" "$u" "$pr_issue" "${cr_nr#rerun|}" "$cr_head"
          continue
        fi
        orphans="${orphans}[$repo] changes-requested no-op on PR #${u} is not a re-run case — ${cr_nr#*|} (homelab#1910)\n"
        gh_label_add "$slug" "$u" agent/arbitrate \
          && mc_event "$slug" "$u" arbitrate "ARBITRATE (changes-requested no-op round, FU-147): the last completed fix round posted its run stats without pushing a commit, so the reviewer findings are untouched and another identical round cannot converge. The coordinator arbitrate unit rules per the escalation table." >/dev/null 2>&1 \
          && orphans="${orphans}[$repo] ⚠ changes-requested NO-OP round → agent/arbitrate: PR #${u} (a completed round pushed nothing)\n" \
          || orphans="${orphans}[$repo] ⚠ changes-requested no-op arbitrate FAILED to label PR #${u} — human check\n"
        continue
      fi
      units="${units}changes-requested|${repo}|pr-${u}\n"
      item_class_push "$repo" "pr-${u}" "riding" "machine"
    done
    # <<<REPLAY:changes-requested-gate<<<
    # merge-conflict (MP-T06, homelab#595): the updater labels a PR `merge-conflict` when its
    # update-branch API call 422s on a DIRTY head. WORKER_AUTHOR-scoped, mirroring the
    # changes-requested clause above (671a053): the fix-round play only has a mandate over
    # WORKER-authored PRs — a seat-authored (operator-lane) conflict is the author's own push to
    # resolve, and every re-dispatch is a session that re-concludes exactly that. Live 2026-08-19:
    # #585's wave→stint rename ran #586 DIRTY and burned one ride per tick (09:13:35Z, 09:36Z) on
    # byte-identical state, preempting queued work each time. The seat-authored case stays on the
    # report surface (orphans here + the board's §FIX) so scoping it out of the unit list makes it
    # visible rather than merely undispatched. The worker-authored case carries the #198 currency
    # check (same fingerprint pair as arbitrate/ci-red), so an unchanged conflict emits a report
    # line instead of a ride. A THIRD leg (homelab#602): a PR whose `.author` is `null` (deleted/
    # suspended GitHub account) matches NEITHER predicate and would otherwise vanish from both
    # surfaces. Report-only — the account's lane is unknowable, so dispatching would risk the #595
    # per-tick leak on a PR that might have been seat-authored; the catch-all line keeps it in a
    # human's sight instead of silent.
    # Renovate rebase-tick (2026-09-28, homelab#1977/#2037): a Renovate-authored DIRTY PR is NOT
    # "the author's own push" — Renovate rebases only what it still recognizes as its own, and ONE
    # foreign commit (the updater's update-branch merge on a non-grouped branch, a seat's) flips it
    # to "Edited/Blocked: will not automatically rebase" for good (#1977 sat DIRTY from 2026-09-27
    # "waiting for Renovate's rebase" that could never come). Renovate's own escape hatch is the
    # rebase/retry checkbox in the PR body: honoured on an edited PR too, cleared by Renovate after
    # the rebase (custom changes are lost — a dependency PR carries none worth keeping). Launcher-
    # owned and idempotent: a ticked box is left alone (Renovate's next run, ≤6h, is the mover), a
    # body without the box is a report line. The seat-authored report loop below excludes Renovate.
    # >>>REPLAY:renovate-rebase-tick>>>
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and ($L|index("merge-conflict")) and (((.author.login // "") | sub("^app/"; "") | sub("\\[bot\\]$"; "")) | startswith("homelab-renovate")))|.number'); do
      # FRESH body read right before the only full-body overwrite in this file: the per-repo
      # `prsjson` snapshot can be minutes old, and Renovate regenerates PR bodies on its runs — a
      # stale copy with one box flipped would clobber the newer text (review finding, #2055).
      # UNTOUCHED branches only (2026-09-28, #2046): a Renovate rebase REGENERATES the branch from
      # master + Renovate's own change — a worker's adaptation commit on an un-armed major would be
      # lost. The updater's definition (agents/update-pr-branch.sh renovate_untouched): every
      # non-merge commit is Renovate-authored. An adapted branch moves by merging master into it
      # — the unarmed-major ride's merge-conflict play — never by the box; report it and move on.
      rt_pr="$(gh pr view "$u" --repo "$slug" --json body,commits 2>/dev/null)" || rt_pr=''
      if ! printf '%s' "$rt_pr" | jq -e '.commits | type == "array"' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ merge-conflict Renovate PR #${u}: could not read body + commits (rule #6) — no write; next tick\n"
        continue
      fi
      if ! printf '%s' "$rt_pr" | jq -e '[ .commits[]? | select(((.messageHeadline // "") | startswith("Merge branch ")) | not) | .authors[]? | (.login // "") | sub("^app/"; "") | sub("\\[bot\\]$"; "") | startswith("homelab-renovate") ] | all' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ merge-conflict Renovate PR #${u} carries a non-Renovate commit (an adaptation) — a rebase would drop it; the branch moves by merging master (the unarmed-major ride's merge-conflict play), not by the rebase box\n"
        continue
      fi
      rt_body="$(printf '%s' "$rt_pr" | jq -r '.body // ""' 2>/dev/null)" || rt_body=''
      if grep -q -- '- \[x\] <!-- rebase-check -->' <<< "$rt_body"; then
        orphans="${orphans}[$repo] ⏳ merge-conflict Renovate PR #${u}: rebase already requested (box ticked) — Renovate's next run rebases it; the updater clears the label once it is clean\n"
        continue
      fi
      if ! grep -q -- '- \[ \] <!-- rebase-check -->' <<< "$rt_body"; then
        orphans="${orphans}[$repo] ⚠ merge-conflict Renovate PR #${u} has no rebase checkbox in its body — human check (close + delete the branch and let Renovate re-open, docs/renovate.md)\n"
        continue
      fi
      rt_new="$(printf '%s' "$rt_body" | sed 's/- \[ \] <!-- rebase-check -->/- [x] <!-- rebase-check -->/')"
      if gh pr edit "$u" --repo "$slug" --body "$rt_new" >/dev/null 2>&1; then
        mc_event "$slug" "$u" repair "**rebase requested** — DIRTY Renovate PR: ticked Renovate's rebase/retry checkbox (a foreign commit had flipped it to Edited/Blocked, so Renovate would never rebase on its own); its next run rebases, the updater clears \`merge-conflict\` (homelab#1977 class)." >/dev/null 2>&1 || true
        orphans="${orphans}[$repo] ✓ merge-conflict Renovate PR #${u}: rebase requested via the checkbox — Renovate's next run (≤6h) rebases it\n"
      else
        orphans="${orphans}[$repo] ⚠ merge-conflict Renovate PR #${u}: could not tick the rebase checkbox — human check\n"
      fi
    done
    # <<<REPLAY:renovate-rebase-tick<<<
    # >>>REPLAY:merge-conflict-gate>>>
    for u in $(printf '%s' "$prsjson" | jq -r --arg wa "${WORKER_AUTHOR:-app/homelab-agents-1234}" '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and ($L|index("merge-conflict")) and (.reviewDecision!="CHANGES_REQUESTED") and (.author != null) and (.author.login != $wa) and ((((.author.login // "") | sub("^app/"; "") | sub("\\[bot\\]$"; "")) | startswith("homelab-renovate")) | not))|.number'); do
      orphans="${orphans}[$repo] ⚠ merge-conflict PR #${u} is seat-authored (operator lane) — the author's own push is the next mover; no machine fix-round mandate (homelab#595)\n"
    done
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and ($L|index("merge-conflict")) and (.reviewDecision!="CHANGES_REQUESTED") and (.author == null))|.number'); do
      orphans="${orphans}[$repo] ⚠ merge-conflict PR #${u} has a NULL author (deleted/suspended GitHub account) — the account's lane is unknowable, so no machine fix-round is dispatched; a human owns the next mover (homelab#602)\n"
    done
    # CHANGES_REQUESTED × merge-conflict (stopgap, operator ruling 2026-12-13, until the scan
    # island's switch-over; the island's rule is homelab#3846 on SCAN-CLAUSE-PR): a CR worker PR is
    # admitted here ONLY when it is reviewable again (pr_reviewable_again — the changes-requested
    # hold's own predicate, one definition) and is excluded exactly as the changes-requested clause
    # excludes: the PR itself carrying `agent/blocked`, or a `goal/**` head (an assembly PR's CR is
    # assembly-cr's — its fix is a new child, never a round on the protected base, FU-143). Nothing newer than the verdict = the fix round is
    # still owed = changes-requested's alone, so it is skipped silently below. Without this, a fix
    # round pushed onto a stale base went DIRTY, CI never ran, the reflex never re-reviewed, the
    # changes-requested clause held it "re-review pending" and this clause skipped every CR PR:
    # nobody merged master in (#3841 2026-11-28, #4382 16 h on 2026-12-12).
    for u in $(printf '%s' "$prsjson" | jq -r --arg wa "${WORKER_AUTHOR:-app/homelab-agents-1234}" '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and ($L|index("merge-conflict")) and ((.reviewDecision!="CHANGES_REQUESTED") or ((($L|index("agent/blocked"))|not) and (((.headRefName // "")|startswith("goal/"))|not))) and (.author.login==$wa))|.number'); do
      # Fetch PR JSON for this specific PR with all needed fields for state-fp and blocked-on checks
      # (homelab#1211: ONE read shared by pr_blocked_on_check, pr_state_fp_pair and the CR admission).
      # `body` feeds mf_issue below (the FU-146 live-worker and BLOCKED-SOURCE holds); unrequested, gh
      # returns no body and both holds were dead live — the replay's projecting fake gh now pins it.
      pr_json_mf="$(gh pr view "$u" --repo "$slug" --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits,body 2>/dev/null)" || pr_json_mf=''
      if printf '%s' "$prsjson" | jq -e --argjson n "$u" '.[] | select(.number == $n) | .reviewDecision == "CHANGES_REQUESTED"' >/dev/null 2>&1; then
        # The body-edit leg reads lastEditedAt through the per-repo cache the changes-requested
        # clause fills (pr_last_edited_merge: one GraphQL read per repo per tick, CR PRs only).
        [ -n "${cr_le_prs:-}" ] || cr_le_prs="$(pr_last_edited_merge "$slug" "$prsjson")"
        mf_le="$(printf '%s' "$cr_le_prs" | jq -r --argjson n "$u" '.[] | select(.number == $n) | .lastEditedAt // ""' 2>/dev/null)" || mf_le=""
        mf_ra_probe="$pr_json_mf"
        if [ -n "$mf_le" ] && [ -n "$pr_json_mf" ]; then
          mf_ra_probe="$(printf '%s' "$pr_json_mf" | jq -c --arg le "$mf_le" '.lastEditedAt = $le' 2>/dev/null)" || mf_ra_probe=""
        fi
        [ -n "$(pr_reviewable_again "$mf_ra_probe")" ] || continue
      fi
      # FU-146 PER-ITEM hold: same as ci-red — check if a worker pod is already riding this PR's source issue
      mf_issue="$(printf '%s' "$pr_json_mf" | jq -r '(.body // "")
          | (capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i) // ""' 2>/dev/null)" || mf_issue=""
      if [ -n "$mf_issue" ] && [ -n "$WIPPODS_JSON" ] \
         && printf '%s' "${WIPPODS_JSON:-null}" | jq -e --arg pat "issue-${mf_issue}-" \
              '[.items[]? | select((.metadata.name // "") | contains($pat))] | length > 0' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ merge-conflict held — a worker is already riding issue #${mf_issue} (FU-146 per-item):\n  PR #${u}\n"
        continue
      fi
      # BLOCKED-SOURCE hold: check if the source issue is agent/blocked (human-gated)
      if [ -n "$mf_issue" ] \
         && printf '%s' "${openall:-null}" | jq -e --argjson n "$mf_issue" \
              '[.[] | select(.number == $n) | .labels[].name] | index("agent/blocked") != null' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ merge-conflict held — source issue #${mf_issue} is agent/blocked (human-gated):\n  PR #${u}\n"
        continue
      fi
      # BLOCKED-ON hold: check if the PR has a blocked-on marker
      mf_boc="$(pr_blocked_on_check "$slug" "$u" "$pr_json_mf")"
      case "$mf_boc" in
        blocked*)
          reason="${mf_boc#blocked|}"
          orphans="${orphans}[$repo] ⏳ merge-conflict held — PR #${u} is blocked-on: ${reason}\n"
          continue
          ;;
      esac
      mfp="$(pr_state_fp_pair "$slug" "$u" "merge-conflict" "$pr_json_mf")"; mfp_prev="${mfp#*|}"; mfp_cur="${mfp%%|*}"
      if [ -n "$mfp_cur" ] && [ "$mfp_cur" = "$mfp_prev" ]; then
        orphans="${orphans}[$repo] ⏳ merge-conflict DEBOUNCED — PR #${u}: head, checks, reviewDecision and newest verdict are all unchanged since the last merge-conflict dispatch (\`state-fp:merge-conflict:${mfp_cur}\`, homelab#198). The conflict stands and a round was already dispatched at this exact input — a human (or new content) is the next mover, so no ride is spent to re-derive it.\n"
        continue
      fi
      units="${units}merge-conflict|${repo}|pr-${u}\n"
      item_class_push "$repo" "pr-${u}" "parked-infeasible" "machine"
    done
    # <<<REPLAY:merge-conflict-gate<<<
    # stale-stamp repair (2026-09-28, homelab#2037/#2046/#2047 — cause on #1988): an UN-ARMED `major`
    # PR that wears the mechanical lane's `automerge` label, or carries the automerge stamp's
    # mechanical approval (MP-T15 — see ss_stamp_jq below) as a LIVE APPROVED of the
    # reviewer's OWN identity at head, is a contradiction the lanes cannot resolve on their own: the
    # label reached majors through a Renovate addLabels merge (fixed at the source the same day), the
    # reflex now refuses `major`, but a stamp that already landed shares the migration lens's identity
    # — reviewer-session.sh STEP 0(a) refuses on own-verdict-at-head, an update-branch RE-POINTS the
    # review instead of dismissing it (homelab#1422), and major-handoff.sh never sees the four
    # headings. Launcher-owned repair (ADR-094: shell ACTS on a deterministic contradiction, no LLM
    # judgment): strip the label, DISMISS the stamp (a DISMISSED review is an ended round the lens
    # does not count — STEP 0(a), homelab#556), one ADR-103 event line; the PR enters `unarmed-major`
    # below on its own. Only a stamp's own body qualifies — a real lens verdict (four headings) is
    # never touched. Rule #6 on every probe; `agent/error` PRs stay human-first (a human
    # un-latches, this clause repairs on the next tick); `major/awaiting-human` is already handed off.
    # >>>REPLAY:stale-stamp-repair>>>
    ss_bot="${REVIEWER_AUTHOR:-homelab-reviewer}"; ss_bot="${ss_bot%\[bot\]}"
    # A stamp = the in-cluster stamp's marker (agents/automerge-stamp.sh, ADR-170) OR the retired hosted
    # reusable's exact body (stamps it left on still-open PRs; drop this arm once none are open).
    ss_stamp_jq='((.body // "") | (contains("(in-cluster automerge stamp") or . == "Auto-approved: Renovate automerge dep bump — CI is the gate."))'
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("major/awaiting-human"))|not) and (($L|index("agent/error"))|not) and ($L|index("major")) and (.autoMergeRequest==null))|.number'); do
      ss_leaked=0
      printf '%s' "$prsjson" | jq -e --argjson n "$u" '.[]|select(.number==$n)|(.labels|map(.name))|index("automerge")' >/dev/null 2>&1 && ss_leaked=1
      # the REST list carries the numeric review id the dismissal endpoint needs (gh pr view's is a node id)
      ss_reviews="$(gh api "repos/$slug/pulls/$u/reviews?per_page=100" 2>/dev/null)" || ss_reviews=''
      if ! printf '%s' "$ss_reviews" | jq -e 'type == "array"' >/dev/null 2>&1; then
        orphans="${orphans}[$repo] ⏳ stale-stamp repair probe HOLD — PR #${u}: could not list reviews (rule #6). No write; next tick.\n"
        continue
      fi
      ss_cands="$(printf '%s' "$ss_reviews" | jq -c --arg bot "$ss_bot" '[.[] | select(((.user.login // "") | sub("\\[bot\\]$"; "")) == $bot and .state == "APPROVED" and '"$ss_stamp_jq"')]' 2>/dev/null)" || ss_cands='[]'
      ss_rid=''
      if [ "$(printf '%s' "$ss_cands" | jq 'length' 2>/dev/null || echo 0)" -gt 0 ]; then
        # "at head" is the reflex's own definition: submitted at or after the newest NON-merge commit
        # (an update-branch merge commit is not new content) — the exact predicate STEP 0(a) refuses on.
        ss_pr="$(gh pr view "$u" --repo "$slug" --json commits 2>/dev/null)" || ss_pr=''
        ss_since="$(printf '%s' "$ss_pr" | jq -r '([.commits[]? | select(((.messageHeadline // "") | startswith("Merge branch ")) | not) | .committedDate] | max) // ""' 2>/dev/null)" || ss_since=''
        if [ -z "$ss_since" ]; then
          orphans="${orphans}[$repo] ⏳ stale-stamp repair probe HOLD — PR #${u}: could not read commits (rule #6). No write; next tick.\n"
          continue
        fi
        ss_rid="$(printf '%s' "$ss_cands" | jq -r --arg since "$ss_since" '[.[] | select((.submitted_at // "") >= $since)] | last | .id // empty' 2>/dev/null)" || ss_rid=''
      fi
      [ "$ss_leaked" = 1 ] || [ -n "$ss_rid" ] || continue
      ss_ok=1; ss_what=''
      if [ -n "$ss_rid" ]; then
        gh api -X PUT "repos/$slug/pulls/$u/reviews/$ss_rid/dismissals" -f event=DISMISS -f message="stale-stamp repair: this APPROVED is the automerge stamp's mechanical approval on an UN-ARMED \`major\` PR — it shares the migration lens's identity and blocks the lens at STEP 0(a); dismissed by the coordinator scan so the lens can review (homelab#2037 class, cause #1988)." >/dev/null 2>&1 \
          && ss_what="dismissed the automerge stamp (review ${ss_rid})" || ss_ok=0
      fi
      if [ "$ss_leaked" = 1 ]; then
        gh_label_rm "$slug" "$u" automerge \
          && ss_what="${ss_what:+$ss_what; }stripped the leaked \`automerge\` label" || ss_ok=0
      fi
      if [ $ss_ok = 1 ]; then
        mc_event "$slug" "$u" repair "**stale-stamp repair** — un-armed \`major\` wearing the mechanical lane's marker: ${ss_what}. The migration lens can now review; \`unarmed-major\` picks this PR up on the next tick (homelab#2037 class, cause #1988)." >/dev/null 2>&1 || true
        orphans="${orphans}[$repo] ✓ stale-stamp repair: PR #${u} — ${ss_what}\n"
      else
        orphans="${orphans}[$repo] ⚠ stale-stamp repair FAILED on PR #${u} (${ss_what:-nothing written}) — human check\n"
      fi
    done
    # <<<REPLAY:stale-stamp-repair<<<
    # unarmed-major (the brief's §Dependency major bumps play) — EVERY state of an un-armed `major`
    # is this unit's (2026-09-28, homelab#2051 + the #2046/#2047 drill): red at birth (the lens
    # investigates the red — reviewer STEP 0's un-armed-major exception), CHANGES_REQUESTED (the
    # ride dispatches a worker on the PR branch; the changes-requested clause is WORKER_AUTHOR-
    # scoped and never sees a Renovate-authored PR — #2033 sat immobile after its adaptation was
    # pushed), pushed-not-re-reviewed (the ride re-dispatches the lens), APPROVED with the four
    # headings (major-handoff.sh). The old `reviewDecision != CHANGES_REQUESTED` guard closed the
    # only door after the first verdict. What bounds it: the homelab#198 state-fp debounce (the
    # dispatch-marker case below records `state-fp:unarmed-major:` — a byte-identical state never
    # buys a second ride; a verdict, a push, a check flip or a dismissal re-opens it) and the
    # blocked-on predicate (a ride that parks on a human/issue/PR is honoured, homelab#1188).
    # >>>REPLAY:unarmed-major>>>
    # Two guards against #2100's churn (seven rides on one Renovate major, one decision): the
    # fingerprint keys on the diff's content, not the head oid (STATE_FP_JQ_UNARMED + the
    # pr_state_fp_pair probe — a rebase onto a moved master re-creates the head with identical
    # content), and here, before the debounce, a SETTLING hold (`pr_rollup_settling`) — a ride dispatched while
    # the fresh head's rollup is still filling in reads a state that is not the one it will be
    # judged on (the fingerprint ignores an in-flight entry; a check that then settles red moves
    # it and buys a second ride). Held only while a pending entry is younger than
    # UM_SETTLE_S, so a wedged check never holds a ride that is otherwise owed; a pending entry whose age cannot be read
    # counts as settling (this file's `fromdateiso8601? // null` → recent idiom — holding is the safe
    # side of this guard). The content probe fails open to the old behaviour.
    UM_SETTLE_S="${UM_SETTLE_S:-1800}"
    # Two classes ride this unit (FU-046, operator ruling 2026-10-12 — "it should just work until it
    # cannot"): the UN-ARMED `major` (every state, below) and the ARMED `deps-review` bump in the two
    # states the reflex cannot own — RED (the reflex reviews green PRs only) and CHANGES_REQUESTED (the
    # changes-requested clause is WORKER_AUTHOR-scoped and never sees a Renovate author). Green = the
    # reflex's, decided per PR from the view below. `agent/arbitrate` = rides exhausted, a human's.
    # A third (G12b, S9 #1985, operator ruling 2026-10-28 — "S9 needs a new rule"): the ARMED `automerge`
    # (mechanical-lane) bump in ONE state, RED at a settled head. Green and pending are the auto-merge
    # lane's own (renovate-approve + GitHub auto-merge); CHANGES_REQUESTED is not its state (no LLM
    # reviewer reads it). #2919 (the weekly devbox-update PR) sat red and armed for two days, no actor.
    # …and since ADR-162 in a second: STALE — armed, open, and nothing has happened on it for
    # UM_STALE_S, red or not (#3237 sat green and armed a day behind a lost approve event).
    UM_MAX_RIDES="${UM_MAX_RIDES:-5}"
    UM_STALE_S="${UM_STALE_S:-86400}"   # an armed `automerge` bump with no activity for this long is stale, red or not (ADR-162)
    UM_NOOP_S="${UM_NOOP_S:-86400}"   # a ride older than this over an unchanged fingerprint changed nothing (the no-op terminal below)
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("major/awaiting-human"))|not) and (($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not) and (($L|index("merge-conflict"))|not) and (((($L|index("major"))) and (.autoMergeRequest==null)) or ((($L|index("deps-review")) or ($L|index("automerge"))) and (.autoMergeRequest!=null) and (($L|index("major"))|not))))|.number'); do
      um_lane="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)|(.labels|map(.name)) as $L|if ($L|index("major")) and (.autoMergeRequest==null) then "unarmed-major" elif ($L|index("deps-review")) then "deps-review" elif ($L|index("automerge")) then "automerge" else "unarmed-major" end' 2>/dev/null)" || um_lane="unarmed-major"
      pr_json_um="$(gh pr view "$u" --repo "$slug" --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits 2>/dev/null)" || pr_json_um=''
      um_boc="$(pr_blocked_on_check "$slug" "$u" "$pr_json_um")"
      case "$um_boc" in
        blocked*)
          reason="${um_boc#blocked|}"
          orphans="${orphans}[$repo] ⏳ unarmed-major held — PR #${u} is blocked-on: ${reason}\n"
          continue
          ;;
      esac
      # The deps-review class gate: only RED or CHANGES_REQUESTED is this unit's; anything else is the
      # reflex's track (a worker push lands it there) — silent, it is the normal state. A rollup that
      # cannot be read is NOT red (fail-open to the reflex: a ride is the expensive side here).
      # sleep-tracking#191 (2026-10-12): a lock refresh carrying ruff 0.17 went red at birth and every
      # lane stepped around it for days — this is the owner.
      if [ "$um_lane" = "deps-review" ]; then
        um_red="$(printf '%s' "$pr_json_um" | jq -r '
          ([ .statusCheckRollup[]? | ((.conclusion // .state) // "") | select(. == "FAILURE" or . == "TIMED_OUT" or . == "ERROR") ] | length > 0) as $red
          | if $red or (.reviewDecision == "CHANGES_REQUESTED") then "yes" else "no" end' 2>/dev/null)" || um_red="no"
        [ "$um_red" = "yes" ] || continue
      elif [ "$um_lane" = "automerge" ]; then
        # The automerge class gate: RED only (a concluded failure on the head); "settled" is the SETTLING
        # hold below — a red head whose rollup is still filling in waits for it like every other lane.
        # Unreadable = not red (fail-open to the auto-merge lane: a ride is the expensive side).
        um_red="$(printf '%s' "$pr_json_um" | jq -r '
          if ([ .statusCheckRollup[]? | ((.conclusion // .state) // "") | select(. == "FAILURE" or . == "TIMED_OUT" or . == "ERROR") ] | length > 0) then "yes" else "no" end' 2>/dev/null)" || um_red="no"
        # …or STALE (ADR-162): nothing has happened on it for UM_STALE_S and it is still open. The
        # mechanical lane merges within the hour when it works, so an armed bump nobody has touched
        # for a day looks abandoned, whatever the reason turns out to be — a lost approval, an
        # update nobody made, a check that never reported. "Touched" is the newest of what the two
        # reads already in hand carry: the arming, a commit, a comment, a review, a check starting
        # or finishing. A PR that is moving (an updater merge, a re-run, a ride's own note) is not
        # stale however long ago it was armed — #3233 bought two rides in minutes on arming age
        # alone. No readable timestamp at all is not stale (a ride is the expensive side).
        # (both documents go through pipes, never argv: a board's PR list outgrows one argument)
        um_armed_at="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)|.autoMergeRequest.enabledAt // ""' 2>/dev/null)" || um_armed_at=""
        um_idle_s="$(printf '%s' "${pr_json_um:-null}" | jq -r --argjson now "$(um_now)" --arg armed "$um_armed_at" '
            [ $armed, (.commits[]?.committedDate), (.comments[]?.createdAt), (.reviews[]?.submittedAt),
              (.statusCheckRollup[]? | .startedAt, .completedAt) ]
            | map(select(type == "string" and . != "" and (startswith("0001-") | not)) | fromdateiso8601?) | max
            | if . == null then "" else ($now - .) end' 2>/dev/null)" || um_idle_s=""
        case "$um_idle_s" in ''|*[!0-9]*) um_idle_s=0 ;; esac
        [ "$um_red" = "yes" ] || [ "$um_idle_s" -ge "$UM_STALE_S" ] || continue
      fi
      # Bounded rides (ADR-127's max-5 made deterministic, operator 2026-10-12): every dispatch leaves a
      # `state-fp:unarmed-major:` marker on the PR, so the marker count IS the ride count — the sixth is
      # churn, not progress. Escalate: `agent/arbitrate` (the rounds-exhausted vocabulary; no clause
      # re-dispatches a Renovate PR wearing it, and the selector above excludes it) + one event line.
      # The budget RE-OPENS on a ruling: only markers newer than the newest `kind=arbitrate` event line
      # count, so a human who removes the label (after adapting, re-proposing, or deciding the ride is
      # worth another five) gets five more — the markers are permanent, the window is not (#2521 review).
      # A failed write is reported and the PR skipped — never ridden past the bound.
      um_rides="$(printf '%s' "$pr_json_um" | jq -r '
          ([ .comments[]? | (.body // "") | scan("<!-- agent-event kind=arbitrate ts=([^ ]+) -->") | .[0] ] | max // "") as $since
          | [ .comments[]? | select((.body // "") | test("state-fp:unarmed-major:[0-9a-f]{6,64}")) | select($since == "" or ((.createdAt // "") > $since)) ] | length' 2>/dev/null)" || um_rides=0
      case "$um_rides" in ''|*[!0-9]*) um_rides=0 ;; esac
      if [ "$um_rides" -ge "$UM_MAX_RIDES" ]; then
        if gh_label_add "$slug" "$u" agent/arbitrate \
           && mc_event "$slug" "$u" arbitrate "ARBITRATE (rides exhausted, FU-046): ${um_rides} \`unarmed-major\` rides on this ${um_lane} PR and it is still not green + approved — the bound is ${UM_MAX_RIDES} (ADR-127). A human decides: adapt by hand, re-propose, or abandon via the Renovate config (docs/renovate.md §Coordinator × Renovate PRs); removing \`agent/arbitrate\` buys another ${UM_MAX_RIDES}."; then
          orphans="${orphans}[$repo] ⚠ unarmed-major RIDES EXHAUSTED → agent/arbitrate: PR #${u} (${um_rides} rides, ${um_lane}) — a human decides\n"
        else
          orphans="${orphans}[$repo] ⚠ unarmed-major rides exhausted on PR #${u} (${um_rides}) but the agent/arbitrate write FAILED — human check\n"
        fi
        continue
      fi
      um_pending="$(pr_rollup_settling "$pr_json_um")"
      if [ "$um_pending" -gt 0 ]; then
        orphans="${orphans}[$repo] ⏳ unarmed-major SETTLING — PR #${u}: ${um_pending} check(s) still pending on the head (<${UM_SETTLE_S}s) — the ride reads a settled rollup, next tick (#2100)\n"
        continue
      fi
      umfp="$(pr_state_fp_pair "$slug" "$u" "unarmed-major" "$pr_json_um")"; umfp_prev="${umfp#*|}"; umfp_cur="${umfp%%|*}"
      if [ -n "$umfp_cur" ] && [ "$umfp_cur" = "$umfp_prev" ]; then
        # NO-OP TERMINAL (ADR-162): the debounce assumes the ride CHANGES the state it read. A ride
        # that exits having touched nothing leaves the fingerprint where its own dispatch marker put
        # it — no second ride, and never the rides-exhausted bound either (one marker, not five). A
        # marker older than UM_NOOP_S over an unchanged fingerprint is that ride's verdict: it did
        # not move the PR, so the PR is a human's, visibly (`agent/arbitrate`), not a report line
        # nobody reads. An unreadable marker age holds (fail toward the debounce, not the label).
        um_marker_age="$(printf '%s' "$pr_json_um" | jq -r --arg fp "$umfp_cur" --argjson now "$(um_now)" '
            [ .comments[]? | select((.body // "") | contains("state-fp:unarmed-major:" + $fp)) | (.createdAt // "") | fromdateiso8601? ] | max
            | if . == null then "" else ($now - .) end' 2>/dev/null)" || um_marker_age=""
        case "$um_marker_age" in ''|*[!0-9]*) um_marker_age="" ;; esac
        if [ -n "$um_marker_age" ] && [ "$um_marker_age" -ge "$UM_NOOP_S" ]; then
          if gh_label_add "$slug" "$u" agent/arbitrate \
             && mc_event "$slug" "$u" arbitrate "ARBITRATE (ride changed nothing, ADR-162): the \`unarmed-major\` ride dispatched on this ${um_lane} PR left its state exactly as it found it (\`state-fp:unarmed-major:${umfp_cur}\`, $(( um_marker_age / 3600 ))h ago), so no further ride is owed and nothing else owns it. A human decides; removing \`agent/arbitrate\` re-opens the rides."; then
            orphans="${orphans}[$repo] ⚠ unarmed-major RIDE CHANGED NOTHING → agent/arbitrate: PR #${u} (${um_lane}, state unchanged $(( um_marker_age / 3600 ))h after its ride) — a human decides\n"
          else
            orphans="${orphans}[$repo] ⚠ unarmed-major ride changed nothing on PR #${u} but the agent/arbitrate write FAILED — human check\n"
          fi
          continue
        fi
        orphans="${orphans}[$repo] ⏳ unarmed-major DEBOUNCED — PR #${u}: content, checks, reviewDecision and newest verdict are all unchanged since the last unarmed-major dispatch (\`state-fp:unarmed-major:${umfp_cur}\`, homelab#198). The ride that read this state already ruled; a verdict, a push that changes the diff, a check flip or a dismissal re-opens it (a rebase does not, #2100).\n"
        continue
      fi
      units="${units}unarmed-major|${repo}|pr-${u}\n"
      # The ride is told WHICH class it holds (ADR-162): the unit's name says "un-armed major" for
      # three classes, two of which are armed by design — a session reading the name exits clean.
      [ "$um_lane" = "unarmed-major" ] || um_lane_side="${um_lane_side:-} ${repo}:pr-${u}:${um_lane}"
      item_class_push "$repo" "pr-${u}" "orphan-unarmed" "machine"
    done
    # <<<REPLAY:unarmed-major<<<
    # ARMED `major` with no actor (homelab#4362, operator ruling 2026-12-13): REPORT-ONLY, no new
    # dispatch class — a stopgap until the scan island decides the lane. The unarmed-major pick above
    # admits `major ∧ un-armed` or `(deps-review ∨ automerge) ∧ armed ∧ ¬major`; an ARMED `major`
    # (the lock lane's `lock-lane: arm`) that the migration lens answers CHANGES_REQUESTED, or whose
    # CI is red, matches neither, the changes-requested clause never sees a non-worker author, and
    # the reflex owns it only up to its verdict (agent-runtime#198 sat 11 days, no line anywhere).
    # This names it on the report surface and ends on a human. Same exclusions as the pick (a
    # human/parked label, a breaker, `merge-conflict` — the rebase tick's). CR is read from the list;
    # red needs the rollup, so ONE view per armed major that is not CR (few: the weekly lock bumps).
    # An unreadable rollup is not red (silent — the next tick reads it again).
    # >>>REPLAY:armed-major-report>>>
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("major"))) and (.autoMergeRequest!=null) and (([$L[]|select(.=="major/awaiting-human" or .=="agent/error" or .=="agent/arbitrate" or .=="merge-conflict")]|length)==0))|.number' 2>/dev/null || true); do
      am_why=""
      if printf '%s' "$prsjson" | jq -e --argjson n "$u" '.[] | select(.number == $n) | .reviewDecision == "CHANGES_REQUESTED"' >/dev/null 2>&1; then
        am_why="CHANGES_REQUESTED"
      else
        am_red="$(gh pr view "$u" --repo "$slug" --json statusCheckRollup 2>/dev/null | jq -r '
          if ([ .statusCheckRollup[]? | ((.conclusion // .state) // "") | select(. == "FAILURE" or . == "TIMED_OUT" or . == "ERROR") ] | length > 0) then "yes" else "no" end' 2>/dev/null)" || am_red="no"
        if [ "$am_red" = "yes" ]; then am_why="CI red"; fi
      fi
      [ -n "$am_why" ] || continue
      orphans="${orphans}[$repo] ⚠ ARMED major PR #${u} is ${am_why} and no lane rides it (unarmed-major takes un-armed majors only; homelab#4362, report-only until the scan island) — a human decides: adapt by hand (a pin the scheduled job keeps), re-propose, or abandon\n"
    done
    # <<<REPLAY:armed-major-report<<<
    # BACKSTOP (FU-079, generalizes the old dep-only clause): an un-armed open PR that no lane owns
    # is invisible to the ENTIRE merge path — the updater, review reflex, and auto-merge all key on
    # armed PRs (by design), so it stalls silently (live: oracle-fleet#16, a stacked PR born
    # un-armed, stuck at ci "Expected" then BEHIND). Owned lanes excluded: automerge/deps-review
    # (their reflexes arm — when they do; the second line below catches the ones they did not),
    # un-armed `major` + merge-conflict + CHANGES_REQUESTED (coordinator
    # actionable, above), major/awaiting-human (parked on a human by design), agent/error
    # (human-first). Report-only: the fix is `gh pr merge --auto` or an explicit parking label —
    # arm-at-open is operator discipline (merge-path.md).
    bk_now() { date -u +%s; }   # replay seam: the wall clock (the un-armed reviewable bump's grace below)
    # >>>REPLAY:unowned-pr-backstop>>>
    bk_prs="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,reviewDecision,autoMergeRequest,createdAt 2>/dev/null || true)"
    orph="$(printf '%s' "$bk_prs" | jq -r '[.[]|(.labels|map(.name)) as $L|select((.autoMergeRequest==null)
        and (([$L[]|select(.=="automerge" or .=="deps-review" or .=="major" or .=="major/awaiting-human" or .=="merge-conflict" or .=="agent/error")]|length)==0)
        and (.reviewDecision!="CHANGES_REQUESTED"))|"  PR #\(.number) — \(.title)"]|.[]' 2>/dev/null || true)"
    # The "their reflexes arm" premise above is FALSE in practice (2026-10-12): six Renovate PRs wearing
    # `deps-review` (allure-behavior-snippets#11/#12/#25/#26, oracle-fleet#758/#759) sat un-armed for
    # 15–17 days — the review reflex picks ARMED PRs only, the unarmed-major unit takes `deps-review`
    # only when it is armed, and the line above excludes the label by name — so no lane saw them and
    # nothing reported them. This second line reports an open `automerge`/`deps-review` PR that is
    # NOT armed, wears no human/parked label and is older than the arming grace. Report-only, no
    # label: the fix is `gh pr merge --auto` (or Renovate's own re-arm). Un-armed `major` stays the
    # unarmed-major unit's (above) whatever else it wears.
    BK_ARM_GRACE_S=86400   # 24 h: a freshly opened PR is still Renovate's to arm on its next run (platformAutomerge arms at creation or on the run after stability passes)
    for bk_n in $(printf '%s' "$bk_prs" | jq -r --argjson now "$(bk_now)" --argjson grace "$BK_ARM_GRACE_S" '.[]|(.labels|map(.name)) as $L|select((.autoMergeRequest==null)
        and (([$L[]|select(.=="automerge" or .=="deps-review")]|length)>0)
        and (([$L[]|select(.=="major" or .=="major/awaiting-human" or .=="agent/error" or .=="agent/arbitrate" or .=="merge-conflict")]|length)==0)
        and (((.createdAt // "")|fromdateiso8601? // $now) < ($now - $grace)))|.number' 2>/dev/null || true); do
      bk_t="$(printf '%s' "$bk_prs" | jq -r --argjson n "$bk_n" '.[]|select(.number==$n)|.title' 2>/dev/null)" || bk_t=''
      orphans="${orphans}[$repo] ⚠ un-armed reviewable bump — its reflex never armed it, no lane sees it (FU-079 premise false; allure-behavior-snippets#11 class, 2026-10-12): PR #${bk_n} — ${bk_t}\n"
    done
    # <<<REPLAY:unowned-pr-backstop<<<
    # CI INFRA-DEATH RETRY (ADR-162) — the floor under every per-state lane above. An armed PR was
    # declared ready to merge; a workflow run at its head that DIED rather than failed (a
    # `startup_failure`, a runner that lost its pod, a cancel nothing superseded — no step ever
    # concluded `failure`) is not a verdict on the diff, and no lane reads it: the approve reflex
    # and the checks are event-fired, so one lost event parks the PR for good (homelab#3237: three
    # `startup_failure`s, zero jobs, green CI, no approval, no actor; homelab#3233: the runner pod
    # killed mid-warm, red `ci` with no failed step). Deterministic, no session: re-run it (or, for
    # a startup failure GitHub will not re-run, re-fire its event), at most
    # SA_MAX_RETRIES times per head, one event line each. A run with a failed STEP is a real red
    # and stays its lane's (ci-red, unarmed-major) — a blind re-run there buys rides, not merges.
    # Per workflow at the head: any run still going = pending, any success/skipped/neutral =
    # satisfied; otherwise the newest dead run, once it has been dead for SA_GRACE_S (GitHub's own
    # retries and a superseding event get the first hour). Unreadable = held, never re-run.
    sa_now() { date -u +%s; }   # replay seam: the wall clock (the grace below)
    # >>>REPLAY:stale-armed-retry>>>
    SA_GRACE_S="${SA_GRACE_S:-3600}"
    SA_MAX_RETRIES="${SA_MAX_RETRIES:-3}"
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((.autoMergeRequest!=null)
        and (([$L[]|select(.=="major/awaiting-human" or .=="agent/error" or .=="agent/arbitrate" or .=="merge-conflict")]|length)==0))|.number' 2>/dev/null || true); do
      sa_head="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)|.headRefOid // ""' 2>/dev/null)" || sa_head=''
      [ -n "$sa_head" ] || continue
      if ! sa_runs="$(gh api "repos/${slug}/actions/runs?head_sha=${sa_head}&per_page=100" 2>/dev/null)"; then
        orphans="${orphans}[$repo] ⚠ ci-retry: workflow runs of PR #${u} unreadable — held this pass (ADR-162)\n"
        continue
      fi
      sa_cands="$(printf '%s' "$sa_runs" | jq -r --argjson now "$(sa_now)" --argjson grace "$SA_GRACE_S" '
          [ .workflow_runs[]? ] | group_by(.workflow_id)[]
          | select(all(.[]; .status == "completed"))
          | select(any(.[]; .conclusion == "success" or .conclusion == "skipped" or .conclusion == "neutral") | not)
          | (sort_by(.created_at, .id) | last) as $r
          | select($r.conclusion == "failure" or $r.conclusion == "startup_failure" or $r.conclusion == "timed_out" or $r.conclusion == "cancelled")
          | select((($r.updated_at // "") | fromdateiso8601? // $now) < ($now - $grace))
          | "\($r.id)\t\($r.conclusion)\t\($r.name)"' 2>/dev/null)" || sa_cands=''
      [ -n "$sa_cands" ] || continue
      sa_dead=""
      while IFS=$'\t' read -r sa_id sa_concl sa_name; do
        [ -n "$sa_id" ] || continue
        if [ "$sa_concl" != "startup_failure" ]; then
          # a failed STEP = the diff's red, not a death (unreadable jobs = not ours either: hold)
          sa_failed_steps="$(gh api "repos/${slug}/actions/runs/${sa_id}/jobs?per_page=100" 2>/dev/null \
            | jq -r '[ .jobs[]?.steps[]? | select(.conclusion == "failure") ] | length' 2>/dev/null)" || sa_failed_steps=''
          case "$sa_failed_steps" in 0) : ;; *) continue ;; esac
        fi
        sa_dead="${sa_dead}${sa_id}"$'\t'"${sa_concl}"$'\t'"${sa_name}"$'\n'
      done <<< "$sa_cands"
      [ -n "$sa_dead" ] || continue
      if ! sa_tries="$(gh api "repos/${slug}/issues/${u}/comments" --paginate 2>/dev/null \
            | jq -rs --arg h "${sa_head:0:12}" '[ .[][]? | (.body // "") | scan("at head `" + $h + "`[^\n]*<!-- agent-event kind=ci-retry ") ] | length' 2>/dev/null)"; then
        orphans="${orphans}[$repo] ⚠ ci-retry: comments of PR #${u} unreadable — the retry bound cannot be read, held this pass (ADR-162)\n"
        continue
      fi
      case "$sa_tries" in ''|*[!0-9]*) orphans="${orphans}[$repo] ⚠ ci-retry: retry count of PR #${u} unreadable — held this pass (ADR-162)\n"; continue ;; esac
      if [ "$sa_tries" -ge "$SA_MAX_RETRIES" ]; then
        orphans="${orphans}[$repo] ⚠ ci-retry EXHAUSTED — PR #${u}: ${sa_tries} re-runs at head ${sa_head:0:12} and a workflow run still dies without a failed step — not a flake; the runner or the workflow is the subject (ADR-162)\n"
        continue
      fi
      sa_done=""; sa_nudged=0; sa_nudge_rc=0
      while IFS=$'\t' read -r sa_id sa_concl sa_name; do
        [ -n "$sa_id" ] || continue
        # A startup_failure has no jobs and GitHub refuses to re-run it ("This workflow run cannot
        # be retried", proven on homelab#3237) — its EVENT is what was lost, so the event is what
        # gets re-fired: a transient `ci-retry` label, added and removed, is one `labeled` event,
        # which the merge-path reflexes subscribe to (renovate-approve) and `ci` does not. Once per
        # PR per pass however many workflows died at startup. A workflow that does not listen to
        # `labeled` stays dead and runs into the bound — the EXHAUSTED line is its report.
        if [ "$sa_concl" = "startup_failure" ]; then
          if [ "$sa_nudged" = 0 ]; then
            sa_rc=0; { gh_label_add "$slug" "$u" ci-retry && gh_label_rm "$slug" "$u" ci-retry; } 2>/dev/null || sa_rc=$?
            sa_nudged=1; sa_nudge_rc="$sa_rc"
          fi
          if [ "$sa_nudge_rc" = 0 ]; then sa_done="${sa_done}${sa_done:+, }\`${sa_name}\` (startup_failure, run ${sa_id} — \`labeled\` event re-fired)"
          else orphans="${orphans}[$repo] ⚠ ci-retry: re-firing \`labeled\` for ${sa_name} run ${sa_id} on PR #${u} REFUSED (rc=${sa_nudge_rc}) — human check\n"; fi
          continue
        fi
        # `--failed` re-runs the dead jobs only
        sa_rc=0; gh run rerun "$sa_id" --repo "$slug" --failed >/dev/null 2>&1 || sa_rc=$?
        if [ "$sa_rc" = 0 ]; then sa_done="${sa_done}${sa_done:+, }\`${sa_name}\` (${sa_concl}, run ${sa_id} re-run)"
        else orphans="${orphans}[$repo] ⚠ ci-retry: re-run of ${sa_name} run ${sa_id} on PR #${u} REFUSED (rc=${sa_rc}) — human check\n"; fi
      done <<< "$sa_dead"
      [ -n "$sa_done" ] || continue
      mc_event "$slug" "$u" ci-retry "CI-RETRY $(( sa_tries + 1 ))/${SA_MAX_RETRIES} at head \`${sa_head:0:12}\` — ${sa_done}: the run died with no failed step, which is not a verdict on this diff (ADR-162)." \
        || echo "  WARN: ci-retry event line on ${repo} PR #${u} not written — the retry bound undercounts this pass" >&2
      orphans="${orphans}[$repo] ↻ ci-retry $(( sa_tries + 1 ))/${SA_MAX_RETRIES} — PR #${u}: ${sa_done}\n"
    done
    # <<<REPLAY:stale-armed-retry<<<
    # v2 (FU-050, C4/C5): an `agent/in-progress` issue whose worker went TERMINAL is a silent stall
    # until someone re-ticks — this was meta-only work all through meta-session 2. actionable =
    # in-progress ∧ no Running worker pod in the project ns ∧ no OPEN PR referencing the issue (an
    # open PR means the merge-path reflexes own it; `agent/blocked` is excluded by the selector
    # below rather than assumed away — see the note on it there).
    # A kubectl probe failure is reported and SKIPS the clause — it never fails INTO a wake
    # (rule #6); the launcher pre-flight is the double-dispatch belt either way.
    v2=""
    if [ "$(printf '%s' "$inprog" | jq 'length')" -gt 0 ]; then
      # ── THE REVIEW-FLIP BELT (homelab#501 / MP-T14): in-progress → review at PR-open ──────────
      # Operator ruling 2026-08-18, direction (b): the footprint releases at PR-open BY DESIGN.
      # The ADR-097 hold's only job is preventing two LIVE workers in one file; once the PR is open
      # the worker is dead and the "occupation" is durable branch state, which the merge path is
      # DESIGNED to absorb (strict up-to-date, updater serialization, the merge-conflict judgment
      # lane; the ≤3-open-PR cap bounds the churn). The documented lifecycle moves an issue to
      # `agent/review` at PR-open, and nothing implemented that flip — the release was a coin-flip
      # on whether a coordinator session happened to visit the item (2026-08-18: #477/#450 held
      # 9-10h while every PR sat codeowner-parked; the unused half of #477's declaration held
      # #478/#479 out of dispatch). This belt makes the flip DETERMINISTIC; finalize is the CAUSE
      # half (agent-runtime, filed separately) and the belt covers finalize failures forever (the
      # IL-G07 pattern: belt and cause are separate items by design).
      # The predicate is the STRONG link, same grammar as C6's goal-child closeout: a bare mention
      # cannot tell "the PR that IMPLEMENTS the issue" from "a PR that NAMES it as a sibling seam"
      # (the 2026-08-06 circles#36 lesson), so a sibling citation must NOT flip the label. Closed
      # PRs are invisible here by construction (prsjson is the OPEN list) — a PR merged yesterday
      # cannot release today's footprint; the merged-closeout clause owns that state.
      # >>>REPLAY:review-flip-belt>>>
      # `busy_fps` above already read $inprog, so THIS tick still holds a flipped issue's footprint
      # (level-triggered: the next scan sees agent/review). C4/C5 below runs on the same stale
      # $inprog, but its selector already excludes any issue an open PR references (the bare-mention
      # test) — a strong link IS a bare mention, so a flipped issue falls out of every derivation
      # with no extra exclusion.
      # agent/error (human-first breaker) and agent/blocked (human gate) are excluded — a relabel
      # must never move an issue out of a HUMAN-OWNED state.
      # ⚠ The re-read proves the END STATE before the audit comment: `gh issue edit` is not atomic,
      # and with NEITHER label the issue is invisible to every clause (IL-T16's lesson, oracle#193).
      # `set -euo pipefail`: the `if` + `|| true` keep a refused write a REPORTED write.
      flip_done=""
      if printf '%s' "${prsjson:-null}" | jq -e 'type == "array"' >/dev/null 2>&1; then
        flip_cands="$(printf '%s' "$inprog" | jq -r --argjson prs "$prsjson" '
          [.[] | (.labels|map(.name)) as $L
                | select((($L|index("agent/error"))|not) and (($L|index("agent/blocked"))|not))
                | .number as $n
                | select([$prs[] | select(((.body // "") | test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($n)\\b"; "i"))
                                   or ((.body // "") | test("(?m)^[ \\t]*issue:[ \\t]*#\($n)\\b"; "i")))] | length > 0)
                | "\($n)"] | .[]')" 2>/dev/null || flip_cands=""
        for fcn in $flip_cands; do
          fok=""
          # IL-T16 write discipline: add agent/review FIRST, remove agent/in-progress SECOND,
          # then RE-READ and prove the end state — the audit comment is posted only against a
          # state we verified.
          if gh_label_add "$slug" "$fcn" agent/review; then
            gh_label_rm "$slug" "$fcn" agent/in-progress || true
          fi
          fend="$(gh issue view "$fcn" --repo "$slug" --json labels --jq '[.labels[].name]|join(",")' 2>/dev/null || echo "PROBE_FAILED")"
          case ",${fend}," in
            *",agent/review,"*) case ",${fend}," in *",agent/in-progress,"*) : ;; *) fok=1;; esac;;
          esac
          if [ -n "$fok" ]; then
            gh issue comment "$fcn" --repo "$slug" --body "$(printf '%s\n' \
              "🤖 **\`agent/in-progress\` → \`agent/review\` — footprint released at PR-open** (deterministic scan belt, homelab#501 / MP-T14)." \
              "" \
              "An OPEN PR strongly references \`#${fcn}\` (\`implements\`/\`closes\`/\`fixes\`/\`resolves\`, or the line-anchored \`Issue:\` trailer), so this issue's work has left the worker pod and become durable branch state. The issue-label lifecycle moves it to \`agent/review\` here, deterministically — it no longer depends on a coordinator session happening to visit the item." \
              "" \
              "This releases the issue's ADR-097 footprint and its WIP slot. Concurrent same-file PRs are a state the merge path is designed to absorb (strict up-to-date, updater serialization, the merge-conflict judgment lane) — the codeowner gate no longer freezes sibling dispatch." )" >/dev/null 2>&1 || true
            flip_done="${flip_done}${fcn} "
            orphans="${orphans}[$repo] ✓ issue #${fcn} flipped \`agent/in-progress\` → \`agent/review\` (open PR strongly references it — deterministic scan belt, homelab#501/MP-T14): footprint released at PR-open by design\n"
          else
            orphans="${orphans}[$repo] ⛔ review-flip FAILED or landed HALF-APPLIED on issue #${fcn} — labels are now [${fend}]. Fix by hand: it wants \`agent/review\` and NOT \`agent/in-progress\`.\n"
          fi
        done
      else
        orphans="${orphans}[$repo] ⚠ review-flip belt HELD — the open-PR read is unreadable this tick (rule #6: never fail INTO a write); no flips\n"
      fi
      # <<<REPLAY:review-flip-belt<<<
      # >>>REPLAY:c4c5-bodies-probe>>>
      bodies_ok=""
      if BODIES="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json body --jq '[.[].body]' 2>/dev/null)"; then bodies_ok=1; fi
      if [ -n "$bodies_ok" ] && PODS="$("$KUBECTL" $KUBE -n "$repo" get pods -l app=agent-session,project="$repo" \
            --field-selector=status.phase!=Succeeded,status.phase!=Failed --no-headers 2>/dev/null)"; then
            # The open-PR body probe is guarded the same way its kubectl sibling above is: a probe
            # failure is REPORTED (`⚠ PROBE_FAILED (open PRs)`) and the WHOLE clause is skipped for
            # this repo this tick — it must never fail INTO a wake (rule #6). An empty array is the
            # ONLY "no open PRs" signal, nothing else (homelab#488): `gh pr list` degraded to `[]` on
            # a transient 503 made every in-progress issue read as an abandoned ride, and the belt
            # re-queued work a live PR already owned (homelab#405, the 18:00:53Z tick).
            # ONE selector, THREE derivations (the belt, the report line, the unit) — this is
            # conditions (a)+(b) of the abandoned-ride predicate and the copies MUST NOT drift.
            # The infeasible terminal used to be the fourth; it has its OWN predicate now
            # (`INFEAS_SEL`, defined beside this one — homelab#1797).
            # FU-143 point 2: the merged-into-goal set is NOT abandoned — excluded here (and so in
            # every derivation) or c4c5-redispatch, which outranks merged-closeout, re-rides merged
            # work every tick while the closeout unit starves. Detection block above.
            # ⚠ Kept SINGLE-quoted, with the ONE strong-link predicate interpolated as
            # `'"$STRONG_LINK_JQ"'` — variable expansion copies the value VERBATIM, so the `\\b`
            # word boundary in the predicate survives. Writing that regex literally inside a
            # double-quoted jq program would eat one backslash and turn `\\b` into jq's `\b`
            # BACKSPACE — the reference test would then match nothing and every in-progress issue
            # would read as abandoned. (The selector is also concatenated as `jq "$C4C5_SEL"'|…'`
            # at every call site, which is the same verbatim-expansion property.)
            # `agent/blocked` is excluded for the same reason `agent/error` is, and the old comment
            # four lines up ("blocked issues never carry in-progress") is exactly the assumption that
            # made it unnecessary — an assumption, not a guard. A human (or the infeasible terminal
            # below, mid-write) can hold BOTH labels for a tick, and re-dispatching a human-gated
            # issue is the one thing C4/C5 must never do (retro r3 F4, homelab#257).
            # homelab#2305: per-issue liveness moved from repo-wide gate into selector — each
            # issue is evaluated independently. An in-progress issue WITH a live pod for that
            # issue is skipped (not phantom). Without, it may be phantom and eligible for belt.
            # >>>REPLAY:c4c5-selector>>>
            C4C5_SEL='.[] | (.labels|map(.name)) as $L
               | select((($L|index("agent/error"))|not) and (($L|index("agent/blocked"))|not))
               | .number as $n
               | select((($cg | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select((($gb | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select((($db | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select((($sess | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select(([$bodies[] | select('"$STRONG_LINK_JQ"')] | length) == 0)
               | select((($pods | split("\n") | map(select(. != "")) | map(select(contains("issue-\($n)-"))) | length) == 0))'
            # <<<REPLAY:c4c5-selector<<<
            # ── THE INFEASIBLE READ'S OWN PREDICATE (homelab#1797) ───────────────────────────────
            # NOT `C4C5_SEL`. That selector's first filter drops `agent/error`, which is right for
            # the C4/C5 redispatch belt (an errored ride is a human's to un-latch) and WRONG here:
            # a ride that declares infeasible and THEN dies on the way out is the COMMON shape —
            # the wall that made the task infeasible often kills the session too — and it is
            # exactly the case the marker exists for. oracle-fleet#637 is the worked case: a
            # well-formed marker at 13:34:50Z, an http-401-storm 31 s later, `agent/error` stamped
            # by the launcher, and the issue invisible to every clause since.
            # The predicate is the marker's own: in-progress ∧ NOT `agent/blocked` (already parked
            # — the one label that means a human owns it). The C4/C5-specific holds
            # (merged-into-goal, goal-based, debounced, live session, open PR) are NOT applied:
            # they answer "should this be RE-DISPATCHED", and this read is not a redispatch
            # decision — the marker is a VERDICT, and it wins over every hold. `agent/error` is
            # INCLUDED for the same reason, and the park CLEARS it (the verdict supersedes the
            # crash latch). The goal-based hold is the one that mattered most: a goal child whose
            # worker declared infeasible was held as "merged-but-unlinked or abandoned?" and then
            # re-ridden by the strike-driven resumable path below (oracle-fleet#636).
            # ⚠ Kept SINGLE-quoted and expanded as `jq -r "$INFEAS_SEL"` — the same discipline
            # `C4C5_SEL` carries, so a future edit cannot eat a backslash through double quotes.
            # >>>REPLAY:infeasible-selector>>>
            INFEAS_SEL='.[] | (.labels|map(.name)) as $L
               | select((($L|index("agent/blocked"))|not))
               | .number as $n
               | "\($n)"'
            # <<<REPLAY:infeasible-selector<<<
            # ── THE INFEASIBLE TERMINAL (retro r3 F4, homelab#257) ────────────────────────────────
            # A worker that correctly rules the deliverable NOT IMPLEMENTABLE AS WRITTEN — a path in
            # its recipe's ban list, a resource outside the pod (cluster, live API creds, a
            # sibling-repo checkout) — ends without pushing. That honest answer used to be
            # INDISTINGUISHABLE FROM A CRASH: no branch, no PR, `agent/in-progress` still on, so the
            # C4/C5 predicate below read it as an abandoned ride and either the belt re-queued it or
            # the unit spent an LLM tick to re-dispatch the same impossible task. oracle-fleet#66 is
            # the worked case: `AGENT_STRIKE … error_class=unknown`, and the coordinator had to
            # override the mechanical c4c5-redispatch clause BY HAND.
            # The marker makes it first-class: one comment whose FIRST characters are exactly
            # `AGENT_INFEASIBLE: <path/resource>` (the producer half is the recipe paragraph in each
            # repo's `.agents/fix.yaml`), and the scan parks the issue on `agent/blocked` — a human
            # gate — instead of re-riding it.
            # Four properties are load-bearing:
            #   • ANCHORED at the start of a comment body, never a substring. This issue's own title
            #     contains the marker, and a human quoting it writes `> AGENT_INFEASIBLE: …`; an
            #     unanchored read would make "talks about the terminal" mean "IS the terminal" — the
            #     same defect the fix-debounce lane's `alert-fp:` test was fixed for (homelab#244).
            #   • ISSUE COMMENTS ONLY, never the body: the body is written by the human who filed it.
            #   • THE MARKER COUNTS ONLY FOR THE RIDE THAT POSTED IT (homelab#3301/#3306). The park
            #     comment tells the human "do the named part by hand — then remove `agent/blocked`
            #     and re-queue"; a read that took the first marker EVER re-parked the issue the
            #     moment it was dispatched again, on the old marker, under the new ride — a latch
            #     with no release. "This ride's" = the marker comment was CREATED AFTER the issue's
            #     newest dispatch stamp, `<!-- agent-event kind=dispatch ts=<ISO> -->`, which the
            #     coordinator appends to the ONE `<!-- agent-summary -->` comment when it claims the
            #     issue (agents/machine-comment.sh, coordinator/README.md step 2). Read from the
            #     comment list already in hand — no new call, and nothing new for whoever re-queues
            #     to type. The stamp's `ts` is the anchor, never the summary comment's own
            #     timestamps (it is edited in place: created at round 1, updated at every event).
            #     NO stamp readable (a thread dispatched without one) → there is no anchor and the
            #     newest marker counts, as it always did.
            #   • A CURRENT MARKER ALONE SUPPRESSES THE REDISPATCH, whether or not the label write lands.
            #     A failed/half-applied write is reported loudly and the issue still leaves the unit
            #     list: re-riding a task a worker has already proven impossible costs a paid session
            #     to re-derive a known answer, which is strictly worse than a report line. An
            #     UNREADABLE probe is the other way round (rule #6, never fail INTO a write): the
            #     issue keeps today's behaviour, belt and unit included.
            # >>>REPLAY:infeasible-terminal>>>
            infeas_done=""
            for icand in $(printf '%s' "$inprog" | jq -r "$INFEAS_SEL"); do
              icmt="$(gh api "repos/${slug}/issues/${icand}/comments?per_page=100" 2>/dev/null)" || icmt=""
              # `type == "array"`, not a bare `jq -e .`: an error OBJECT is truthy, and `.[]` over it
              # feeds `(.body // "")` a string, which is a jq ERROR — inside `imark="$(…)"` under
              # `set -euo pipefail` that aborts the ENTIRE scan mid-repo, starving every later clause
              # and every other stack. The same shape the belt's `if`/`|| true` exist for.
              if ! jq -e 'type == "array"' >/dev/null 2>&1 <<<"${icmt:-null}"; then   # :-null, not :- — jq 1.6 exits 0 on EMPTY input, silencing this PROBE_FAILED line (homelab#377)
                orphans="${orphans}[$repo] ⚠ PROBE_FAILED reading issue #${icand}'s comments — the infeasible-terminal check was SKIPPED for it this tick; it keeps today's C4/C5 behaviour (rule #6)\n"
                continue
              fi
              # jq's `^` is string-start (no "m" flag), which IS the anchor this wants: the marker
              # opens the comment or it does not count. `$d` = the newest dispatch stamp, read ONLY
              # from a comment that OPENS with the summary marker (a human quoting a stamp line is
              # not a dispatch — the same anchor discipline) and only in the exact shape `mc_now`
              # writes, so the comparison with GitHub's `created_at` is one fixed-width UTC string
              # against another. A marker is this ride's when it was created after `$d`; with no
              # stamp at all (`$d == ""`) every marker qualifies. `last`: a worker posts the marker
              # once PER RIDE, so the newest qualifying one is the ride that just ended.
              imark="$(jq -r '
                ([ .[] | (.body // "") | select(startswith("<!-- agent-summary -->"))
                       | scan("<!-- agent-event kind=dispatch ts=([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) -->") | .[0] ]
                 | max // "") as $d
                | [ .[] | select((.body // "") | test("^AGENT_INFEASIBLE:"))
                        | select($d == "" or ((.created_at // "") > $d))
                        | .body ] | last // ""' <<<"$icmt")"
              if [ -z "$imark" ]; then
                # No marker, or only an EARLIER ride's (older than the newest dispatch): the issue
                # keeps its ordinary handling below — a re-queued issue rides again.
                # The read window is ONE page. A marker past comment 100 is invisible, and this
                # clause's whole value is that it is not guessed at — so the bound is REPORTED rather
                # than left to look like "no marker". Fall-through is today's behaviour, not a new
                # failure: the issue keeps its belt and its unit.
                if [ "$(jq -r 'length' <<<"$icmt" 2>/dev/null || echo 0)" -ge 100 ]; then
                  orphans="${orphans}[$repo] ⚠ issue #${icand} has ≥100 comments — the infeasible-terminal read is one page, so a marker beyond it was NOT seen. Unchanged C4/C5 handling below; check the thread's tail by hand before acting on it.\n"
                fi
                continue
              fi
              # The payload is the REST of the marker line. Empty is still a terminal — the worker
              # declared infeasibility and simply did not name the thing — so it parks and the
              # report says the name is missing, rather than falling through to a re-ride.
              ipay="$(jq -rn --arg m "$imark" '$m | split("\n")[0] | ltrimstr("AGENT_INFEASIBLE:")
                      | sub("^[ \t]+"; "") | .[0:200]')"
              [ -n "$ipay" ] || ipay="(no path/resource named — ask the worker's transcript)"
              # ── A CLAIM THE CLASSIFIER CAN CHECK IS CHECKED (homelab#3309) ───────────────────
              # The commonest infeasible reason is "that path is codeowner-author / never-touch",
              # and that is not the worker's to judge: `classify_touches` (agents/footprint.sh) IS
              # the definition. homelab#3309's worker named `gateway/devbox.json` (only the ROOT
              # devbox.json|lock is ❌; this one is machine-merge), the park took its word, and the
              # issue's PR (#3590) sat two days. So when the payload's FIRST token is a repo path,
              # it goes through the classifier before the park; any verdict but `codeowner-author`
              # REFUTES the claim: no park, one machine comment saying so, a report line, and the
              # issue falls through to the C4/C5 handling below exactly like a marker-less ended
              # ride (the redispatch predicate decides the re-ride — no parallel branch).
              # Everything else parks as before (fail closed toward the verdict):
              #   • another repo — classify_touches_repo drops the ❌ set for a non-GUARDED_REPO slug
              #     and knows nothing of that repo's recipe ban list, so it can refute nothing there
              #     (the operator-lane hold's and the assembly lane's same GUARDED_REPO scope);
              #   • a payload whose first token is not path-shaped, or names nothing in this
              #     checkout (neither the path nor its parent dir exists) — a resource, a sentence;
              #   • footprint.sh unsourceable, the classifier erroring or answering off-vocabulary;
              #   • ONE refutation per issue: a scan refutation OLDER than this marker means a ride
              #     was already refuted and the worker declared infeasible again — a human decides.
              # Idempotent: the refutation comment opens with `<!-- agent-infeasible-refuted -->`
              # (anchored, like the marker); one created AFTER this ride's marker is this ride's
              # refutation, so later ticks report but never re-post.
              ipath=""; iverdict=""; irefuted=""
              if [ "$repo" = "${GUARDED_REPO:-}" ]; then
                command -v classify_touches_repo >/dev/null 2>&1 || { . "${HERE:-/nonexistent}/footprint.sh"; } 2>/dev/null || true
                # CANONICAL before classifying: classify_touches matches literal case arms, so
                # `./devbox.json` or `scripts/./x.sh` would miss the ❌ arm and read machine-merge —
                # refuting a CORRECT claim (fail-open). Strip the markdown wrapping fully (`` `p`: ``,
                # `"p",` — leading `` `'"( ``, trailing `` `'":,;) `` and a sentence `.` that does not
                # end a `.`/`..` segment), drop leading `./`, collapse `//` and `/./`, drop a trailing
                # `/`; any `.`/`..` segment still left fails closed (no verdict → park).
                ipath="${ipay%%[[:space:]]*}"
                while :; do case "$ipath" in ['`'\'\"\(]*) ipath="${ipath#?}" ;; *) break ;; esac; done
                while :; do case "$ipath" in *['`'\'\":,\;\)]) ipath="${ipath%?}" ;; *[!./].) ipath="${ipath%?}" ;; *) break ;; esac; done
                while [[ "$ipath" == ./* ]]; do ipath="${ipath#./}"; done
                while [[ "$ipath" == *//* ]]; do ipath="${ipath//\/\//\/}"; done
                while [[ "$ipath" == */./* ]]; do ipath="${ipath//\/.\//\/}"; done
                ipath="${ipath%/}"
                if command -v classify_touches_repo >/dev/null 2>&1 && [ -n "${_FP_DIR:-}" ] \
                   && [[ "$ipath" =~ ^[A-Za-z0-9_.][A-Za-z0-9_./-]*$ ]] && [[ "/$ipath/" != */./* && "/$ipath/" != */../* ]] \
                   && { [ -e "${_FP_DIR}/../${ipath}" ] || { [ "${ipath%/*}" != "$ipath" ] && [ -d "${_FP_DIR}/../${ipath%/*}" ]; }; }; then
                  iverdict="$(classify_touches_repo "$slug" "$ipath" 2>/dev/null)" || iverdict=""
                  case "$iverdict" in machine-merge|codeowner-merge) ;; *) iverdict="" ;; esac
                fi
                if [ -n "$iverdict" ]; then
                  irefuted="$(jq -r --arg m "$imark" '
                    ([ .[] | select((.body // "") == $m) | (.created_at // "") ] | last // "") as $at
                    | [ .[] | select((.body // "") | startswith("<!-- agent-infeasible-refuted -->")) | (.created_at // "") ] as $r
                    | if ([ $r[] | select(. > $at) ] | length) > 0 then "posted"
                      elif ($r | length) > 0 then "earlier" else "none" end' <<<"$icmt" 2>/dev/null)" || irefuted=""
                fi
              fi
              if [ -n "$iverdict" ] && { [ "$irefuted" = none ] || [ "$irefuted" = posted ]; }; then
                if [ "$irefuted" = none ]; then
                  gh issue comment "$icand" --repo "$slug" --body "$(printf '%s\n' \
                    "<!-- agent-infeasible-refuted -->" \
                    "🤖 **\`AGENT_INFEASIBLE\` refuted by \`classify_touches\` — NOT parked** (deterministic scan, homelab#3309)." \
                    "" \
                    "The worker's marker names \`${ipath}\`, and \`classify_touches\` (agents/footprint.sh — the one lane classifier) rates that path **\`${iverdict}\`**, not \`codeowner-author\`: it is not a never-touch path, so a fix-class worker may author it. The claim is contradicted by the classifier, so the issue keeps \`agent/in-progress\` and goes back through the ordinary \`c4c5-redispatch\` handling — a re-ride proceeds." \
                    "" \
                    "**Next ride:** author \`${ipath}\` as the issue asks. If the task is infeasible for ANOTHER reason, say so in a new \`AGENT_INFEASIBLE:\` marker — a second marker after this refutation parks the issue \`agent/blocked\` for a human as usual." )" >/dev/null 2>&1 || true
                fi
                orphans="${orphans}[$repo] ↺ INFEASIBLE REFUTED — issue #${icand} declared \`AGENT_INFEASIBLE: ${ipath}\`, but classify_touches rates it \`${iverdict}\` (not codeowner-author). NOT parked; it keeps its C4/C5 handling below (homelab#3309).\n"
                continue
              fi
              infeas_done="${infeas_done}${icand} "
              # ── THE CLEARED LATCH IS NAMED, not erased (operator ruling 2026-10-15) ──────────
              # The clear below is unconditional (homelab#1797), but `agent/error` is not only the
              # launcher's crash stamp — an anomaly latch or a human's kill switch sets it too, and
              # the swap would erase that fact from the labels. So the park comment SAYS it cleared
              # one, and names the latch: the NEWEST comment that OPENS with `AGENT_ERROR:` (same
              # anchor discipline as the marker read above), else "no such comment — likely a
              # human". Read from the labels the loop already holds (`$inprog`, pre-write) and the
              # comments already fetched (`$icmt`) — no new API call.
              ierr_had="$(jq -r --arg n "$icand" '[.[] | select((.number|tostring) == $n) | .labels[].name] | index("agent/error") != null' <<<"$inprog" 2>/dev/null || echo false)"
              ierr_para=""
              if [ "$ierr_had" = "true" ]; then
                ierr_latch="$(jq -r '[.[] | (.body // "") | select(test("^AGENT_ERROR:"))] | last // "" | (split("\n")[0] // "") | .[0:200]' <<<"$icmt" 2>/dev/null || echo "")"
                [ -n "$ierr_latch" ] || ierr_latch="no AGENT_ERROR: comment on the thread — likely applied by a human (kill switch)"
                ierr_para="⚠ This issue also carried \`agent/error\`, which this park cleared (the verdict supersedes a crash latch — homelab#1797). Its latch: ${ierr_latch}. If that latch was NOT this ride's crash, read it before re-queueing."
              fi
              # ⚠ Same non-atomic write as the belt below, same order for the same reason: ADD the
              # new lifecycle label FIRST, remove `agent/in-progress` SECOND, then RE-READ and prove
              # the end state. With neither label the issue is invisible to every clause.
              # `agent/error` is cleared too (homelab#1797): the verdict SUPERSEDES the crash
              # latch, and an `agent/error` left on a parked issue reads as "a human must un-latch
              # this crash" — the wrong next-mover for a verdict. Best-effort like the in-progress
              # removal, and the re-read below proves it.
              if gh_label_add "$slug" "$icand" agent/blocked; then
                gh_label_rm "$slug" "$icand" agent/in-progress || true
                gh_label_rm "$slug" "$icand" agent/error || true
              fi
              iend="$(gh issue view "$icand" --repo "$slug" --json labels --jq '[.labels[].name]|join(",")' 2>/dev/null || echo "PROBE_FAILED")"
              iok=""
              case ",${iend}," in
                *",agent/blocked,"*) case ",${iend}," in *",agent/in-progress,"*|*",agent/error,"*) : ;; *) iok=1;; esac;;
              esac
              if [ -n "$iok" ]; then
                gh issue comment "$icand" --repo "$slug" --body "$(printf '%s\n' \
                  "🤖 **\`AGENT_INFEASIBLE\` — parked \`agent/blocked\` for a human** (deterministic scan, retro r3 F4 / homelab#257)." \
                  "" \
                  "The worker ruled this **not implementable as written** and ended without pushing, naming:" \
                  "" \
                  "> ${ipay}" \
                  "" \
                  "That is a VERDICT, not a crash, so it does not go back through \`c4c5-redispatch\`: re-riding it would spend another paid session to re-derive an answer the loop already has. Labels moved \`agent/in-progress\` → \`agent/blocked\`, which also frees the repo WIP slot and releases every sibling this issue's \`Touches:\` footprint was holding (ADR-097)." \
                  "" \
                  "**A human is the next mover.** Either re-scope the issue so the deliverable is inside a fix-class worker's reach (recipe path tiers + what the pod can actually see), or do the named part by hand — then remove \`agent/blocked\` and re-queue. Re-queueing it unchanged will simply reach the same verdict." \
                  ${ierr_para:+"" "$ierr_para"} )" >/dev/null 2>&1 || true
                orphans="${orphans}[$repo] ⛔ INFEASIBLE — issue #${icand} parked \`agent/blocked\` (worker: ${ipay}). NOT re-dispatched: a human must re-scope it or do that part by hand (retro r3 F4).${ierr_para:+ (agent/error cleared)}\n"
                # The board row (homelab#1797): the class the operator's todo view renders as
                # "AGENT_INFEASIBLE — re-scope needed" (agents/board.sh, who=operator — the same
                # `who` the parked-infeasible alert keys on). Pushed only on a PROVEN park: a
                # half-applied write is a broken state, reported loudly above, not a park.
                item_class_push "$repo" "issue-${icand}" "parked-infeasible" "operator"
              else
                orphans="${orphans}[$repo] ⛔ INFEASIBLE — issue #${icand} declared \`AGENT_INFEASIBLE: ${ipay}\`, but the label write FAILED or landed HALF-APPLIED — labels are now [${iend}]. Fix by hand: it wants \`agent/blocked\` and NOT \`agent/in-progress\` (nor \`agent/error\`). The redispatch is suppressed either way (a proven-impossible task is not re-ridden on the strength of a label write).\n"
              fi
            done
            # <<<REPLAY:infeasible-terminal<<<
            # ── THE BELT (homelab#155): RECONCILE the phantom label, do not only report it ────────
            # A phantom `agent/in-progress` starves far more than its own issue: it counts against
            # REPO_MAX_WIP and holds every SIBLING through the ADR-097 footprint intersection
            # ("overlaps an in-progress issue's Touches"). Six of them across two stacks idled
            # oracle+circles for ~3h on 2026-08-08 and were cleared BY HAND — found only because the
            # operator asked why nothing was running. agent-runtime#36 owns the CAUSE (finalize must
            # run on every exit path); this is the BELT, because causes recur in new shapes (deadline
            # reap, node loss, OOM) and a belt catches every shape.
            # Two more holds before it writes, both fail-SAFE — an unreadable probe HOLDS, it never
            # clears (rule #6: never fail INTO a write):
            #   (c) PERSISTENCE. Nothing in a dispatch is transactional: the coordinator applies
            #       `agent/in-progress` and THEN creates the pod, and finalize opens the PR from
            #       inside a pod that is still Running. So a scan can land mid-transition and see
            #       (a)+(b) on perfectly live work. Two anchors, BOTH must be older than
            #       C4C5_PERSIST_S: the issue has been quiet (`updatedAt` — the label write that
            #       starts a ride bumps it, so this covers the dispatch race), and no agent-session
            #       pod for THIS issue went terminal recently (covers the finalize race, where the
            #       pod exits a beat before its PR appears).
            #   (d) NO MERGED PR mentions the issue. `Fixes #N` closes on a master merge so the
            #       normal case never reaches here — but a PR merged with a NON-closing reference
            #       leaves exactly this state, and re-queueing it re-rides finished work (the
            #       FU-143 lesson, one lane over). A bare mention is enough to hold: holding costs a
            #       report line, guessing costs a duplicate ride.
            # Anything the belt HOLDS keeps today's behaviour exactly — reported, and the
            # c4c5-redispatch unit still rides, so the LLM tick stays the path for every case the
            # belt will not touch by itself. Anything it CLEARS leaves the unit list: the issue is an
            # ordinary `agent/queued` item again and the normal dispatch path (with its footprint,
            # WIP and PR-cap gates) owns it on the next pass — no LLM tick spent to say "re-run it".
            c4c5_cleared=""
            c4c5_cands=""
            # An issue the infeasible terminal already parked is NOT a phantom label: the belt would
            # re-queue it to `agent/queued` and hand it straight back to dispatch, undoing the human
            # gate it was just given. Excluded here, and from both derivations below, via the same
            # `$done` list the belt's own clears use.
            # >>>REPLAY:c4c5-selector-run>>>
            [ -n "$dispatchable" ] && c4c5_cands="$(printf '%s' "$inprog" \
              | jq -r --argjson bodies "$BODIES" --arg pods "${PODS-}" --arg cg "${c6g_nums:-}" --arg gb "${goalbased_nums:-}" --arg db "${c6db_nums:-}" --arg sess "${sess_nums:-}" \
                --arg done "${infeas_done:-}" \
                "$C4C5_SEL"' | select((($done | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
                 | "\($n)|\(.updatedAt // "")"')"
            # <<<REPLAY:c4c5-selector-run<<<
            if [ -n "$c4c5_cands" ]; then
              now_s="$(date -u +%s)"
              # A SECOND pod probe on purpose: the live one above is the tested condition-(a)
              # predicate and stays byte-for-byte what it was. This one wants the TERMINAL pods it
              # filters out, with their finish times. Both probes failing is the same story — hold.
              TPODS="$("$KUBECTL" $KUBE -n "$repo" get pods -l app=agent-session,project="$repo" -o json 2>/dev/null)" || TPODS=""
              if ! jq -e . >/dev/null 2>&1 <<<"${TPODS:-null}"; then
                orphans="${orphans}[$repo] ⚠ PROBE_FAILED (terminal pods) — the phantom-label belt held every candidate this tick; the C4/C5 report + unit below are unaffected (rule #6)\n"
              else
                for cand in $c4c5_cands; do
                  cn="${cand%%|*}"; cupd="${cand#*|}"
                  # jq parses the timestamps, not `date -d` — same reader the pod janitor at the top
                  # of this file uses, and it does not assume GNU date in the scan image. An
                  # UNPARSEABLE stamp yields -1, which is < the window, so it holds.
                  cage="$(jq -rn --arg t "$cupd" --argjson now "$now_s" \
                    '($t | fromdateiso8601? // null) as $s | if $s == null then -1 else ($now - $s) end' 2>/dev/null || echo -1)"
                  case "$cage" in ''|*[!0-9-]*) cage=-1;; esac
                  if [ "$cage" -lt "$C4C5_PERSIST_S" ]; then
                    orphans="${orphans}[$repo] ⏳ phantom-label belt HELD — issue #${cn} was touched $(( cage < 0 ? 0 : cage / 60 ))m ago (< the ${C4C5_PERSIST_S}s transition-race guard, or an unreadable timestamp); re-checked next scan\n"
                    continue
                  fi
                  # Pod-transition anchor. No matching terminal pod at all ⇒ nothing recent to race
                  # with (the big sentinel); a jq/read failure ⇒ 0 ⇒ held.
                  ctage="$(jq -r --arg pat "issue-${cn}-" --argjson now "$now_s" \
                    '[ .items[]? | select((.metadata.name // "") | contains($pat))
                       | .status.containerStatuses[]?.state.terminated.finishedAt // empty
                       | fromdateiso8601? // empty ] | max as $m
                     | if $m == null then 999999999 else ($now - $m) end' <<<"$TPODS" 2>/dev/null || echo 0)"
                  case "$ctage" in ''|*[!0-9-]*) ctage=0;; esac
                  if [ "$ctage" -lt "$C4C5_PERSIST_S" ]; then
                    orphans="${orphans}[$repo] ⏳ phantom-label belt HELD — issue #${cn}: a worker pod for it went terminal $(( ctage / 60 ))m ago (< the ${C4C5_PERSIST_S}s guard — finalize may still be landing its PR)\n"
                    continue
                  fi
                  c4c5_merged="$(gh pr list --repo "$slug" --state merged --search "\"#${cn}\" in:body" --limit 100 --json body --jq '[.[].body // ""]' 2>/dev/null)" || c4c5_merged=""
                  if ! jq -e . >/dev/null 2>&1 <<<"${c4c5_merged:-null}"; then
                    orphans="${orphans}[$repo] ⚠ PROBE_FAILED (merged PRs citing #${cn}) — the phantom-label belt held this candidate this tick (rule #6)\n"
                    continue
                  fi
                  if [ "$(jq -r --argjson nn "$cn" '[.[] | select(test("#\($nn)\\b"))] | length' <<<"$c4c5_merged" 2>/dev/null || echo 1)" -gt 0 ]; then
                    orphans="${orphans}[$repo] ⛔ phantom-label belt HELD — issue #${cn} is mentioned by a MERGED PR: this may be finished work whose reference did not close it, not an abandoned ride. Re-queueing it would re-ride merged work — verify by hand (the c4c5-redispatch unit still carries it to the tick).\n"
                    continue
                  fi
                  # ⚠ ORDER IS LOAD-BEARING, and `gh issue edit --add-label X --remove-label Y` is
                  # NOT atomic: if the add fails while the remove lands, the issue holds no lifecycle
                  # label at all and goes invisible to EVERY clause. That is precisely how the
                  # 2026-08-08 hand-clear lost oracle#193 a second time. Add `agent/queued` FIRST,
                  # remove `agent/in-progress` SECOND, then RE-READ and prove the end state — the
                  # audit comment is posted only against a state we verified.
                  # The re-read runs on BOTH legs: a half-applied write is exactly the state that
                  # needs reporting ACCURATELY, and "the edit returned non-zero" says nothing about
                  # which of the two landed.
                  # ⚠ `set -euo pipefail` is on: a bare `A && B` whose result is non-zero is NOT in a
                  # condition context and would ABORT THE WHOLE SCAN mid-write — every later clause
                  # and every other repo in the stack silently starved by one failed label edit.
                  # (Caught in the fixture harness, exit 1 right after the failing edit.) The `if`
                  # and the `|| true` are what keep a refused write a REPORTED write.
                  cok=""
                  if gh_label_add "$slug" "$cn" agent/queued; then
                    gh_label_rm "$slug" "$cn" agent/in-progress || true
                  fi
                  cend="$(gh issue view "$cn" --repo "$slug" --json labels --jq '[.labels[].name]|join(",")' 2>/dev/null || echo "PROBE_FAILED")"
                  case ",${cend}," in
                    *",agent/queued,"*) case ",${cend}," in *",agent/in-progress,"*) : ;; *) cok=1;; esac;;
                  esac
                  if [ -n "$cok" ]; then
                    gh issue comment "$cn" --repo "$slug" --body "$(printf '%s\n' \
                      "🤖 **Phantom \`agent/in-progress\` cleared — re-queued \`agent/queued\`** (deterministic scan belt, homelab#155)." \
                      "" \
                      "Audit, as of \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`:" \
                      "" \
                      "- **No worker pod.** \`kubectl -n ${repo} get pods -l app=agent-session,project=${repo} --field-selector=status.phase!=Succeeded,status.phase!=Failed\` returned nothing, and no \`agent-session\` pod named for this issue went terminal within the last $(( C4C5_PERSIST_S / 60 ))m." \
                      "- **No open PR** references \`#${cn}\` (every open PR body in \`${slug}\` was checked), and no merged PR mentions it either." \
                      "- **The state persisted.** The issue had been untouched for $(( cage / 60 ))m — past the $(( C4C5_PERSIST_S / 60 ))m guard, which is one full scan interval plus margin, so this is not a pod-transition race." \
                      "" \
                      "The label was starving more than this issue: it counted against the repo WIP ceiling and held every sibling whose \`Touches:\` intersect it (ADR-097). The cause of the missing finalize is agent-runtime#36; this belt only reconciles the state it left behind." \
                      "" \
                      "If a ride really is live, its pod is what proves it — the clause holds as soon as one is visible. Re-applying \`agent/in-progress\` by hand with no pod behind it will simply be cleared again after the guard window." )" >/dev/null 2>&1 || true
                    c4c5_cleared="${c4c5_cleared}${cn} "
                    orphans="${orphans}[$repo] ⚠ phantom \`agent/in-progress\` RECONCILED → \`agent/queued\`: issue #${cn} (no live pod, no open PR, state persisted $(( cage / 60 ))m — audit commented; homelab#155). Frees its ADR-097 footprint + a WIP slot; dispatch resumes on the next pass.\n"
                  else
                    orphans="${orphans}[$repo] ⛔ phantom-label reconcile FAILED or landed HALF-APPLIED on issue #${cn} — labels are now [${cend}]. Check by hand: with NEITHER label the issue is invisible to every clause; with BOTH it still holds its footprint. The issue keeps its c4c5-redispatch unit either way.\n"
                  fi
                done
              fi
            fi
            # >>>REPLAY:review-phantom-belt>>>
            # ── THE BELT (homelab#928): RECONCILE the phantom `agent/review` label ──────────────
            # A phantom `agent/review` is a terminal sink invisible to every scan class: the issue
            # holds `agent/review` but no open PR references it (the PR was closed/merged without
            # the label being cleaned up, or the review-flip belt flipped it and the PR was then
            # closed without merging). homelab#778 sat 18h56m in this state until a goal checkpoint
            # hand-corrected it — the stall held goal #775's flip criterion. IL-T16 reconciles the
            # identical phantom mode for `agent/in-progress`; this belt extends the same predicate
            # to `agent/review`, verbatim shape, restoring `agent/queued`.
            # Two holds before it writes, both fail-SAFE — an unreadable probe HOLDS, it never
            # clears (rule #6: never fail INTO a write):
            #   (c) PERSISTENCE. The issue must have been quiet (`updatedAt`) past C4C5_PERSIST_S
            #       to avoid racing with the review-flip belt or a PR that just landed.
            #   (d) NO MERGED PR mentions the issue. A PR merged with a NON-closing reference
            #       leaves exactly this state, and re-queueing it re-rides finished work (the
            #       FU-143 lesson, one lane over). A bare mention is enough to hold: holding costs a
            #       report line, guessing costs a duplicate ride.
            # Anything the belt HOLDS keeps today's behaviour exactly — reported, and the
            # merged-closeout unit (C6) still carries it. Anything it CLEARS becomes an ordinary
            # `agent/queued` item again and the normal dispatch path owns it on the next pass.
            review_phantom_cleared=""
            review_phantom_cands=""
            # review_only is queried above the C4/C5 clause (same as $inprog) and provided by the
            # bridge in replay. The jq validation is the same guard $inprog uses.
            jq -e . >/dev/null 2>&1 <<<"${review_only:-null}" || review_only='[]'
            # a human gate is never re-dispatched — agent/blocked and agent/error are never re-queued
            # by the belt (mirrors C4C5_SEL); a re-queue would hand a human-held issue back to dispatch.
            # The open-PR test is the SAME `$STRONG_LINK_JQ` predicate C4C5_SEL reads (homelab#2562,
            # FU-204): a bare `#N` mention is a sibling citation, not live work, and holding on one
            # stalls the issue in `agent/review` indefinitely — the expensive direction.
            # Also exclude issues with frozen open PRs (homelab#2281 — extended belt below).
            frozen_pr_fetch="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,reviewDecision,autoMergeRequest,mergeStateStatus,statusCheckRollup,updatedAt,body 2>/dev/null)" || frozen_pr_fetch=''
            jq -e . >/dev/null 2>&1 <<<"${frozen_pr_fetch:-null}" || frozen_pr_fetch='[]'
            # A goal child in `c6g` (its PR found merged into its goal base above) is finished work
            # with a closeout unit, never a phantom: this belt's merged probe below is the repo-wide
            # 40 newest-created, which a days-old merge is outside (homelab#3309 — held only while
            # a sibling PR's mention stayed in range, then exposed to a re-queue of merged work).
            # Same for `goalheld_nums`: a child whose OWN branch merged into its goal base uncited —
            # the goal-child leg reports it HELD, so the belt must not re-queue it.
            [ -n "$dispatchable" ] && review_phantom_cands="$(printf '%s' "$review_only" \
              | jq -r --argjson bodies "$BODIES" --arg done "${c4c5_cleared:-}${infeas_done:-} ${c6g_nums:-} ${goalheld_nums:-}" \
                '[.[] | (.labels|map(.name)) as $L
                       | select((($L|index("agent/error"))|not) and (($L|index("agent/blocked"))|not))
                       | (.number|tostring) as $n
                       | select((($done | split(" ") | map(select(. != ""))) | index($n)) | not)
                       | select(([$bodies[] | select('"$STRONG_LINK_JQ"')] | length) == 0)
                       | "\($n)|\(.updatedAt // "")"] | .[]')"
            if [ -n "$review_phantom_cands" ]; then
              [ -z "${now_s:-}" ] && now_s="$(date -u +%s)"
              for cand in $review_phantom_cands; do
                rcn="${cand%%|*}"; rcupd="${cand#*|}"
                # jq parses the timestamps — same reader the pod janitor uses. An UNPARSEABLE
                # stamp yields -1, which is < the window, so it holds.
                rcage="$(jq -rn --arg t "$rcupd" --argjson now "$now_s" \
                  '($t | fromdateiso8601? // null) as $s | if $s == null then -1 else ($now - $s) end' 2>/dev/null || echo -1)"
                case "$rcage" in ''|*[!0-9-]*) rcage=-1;; esac
                if [ "$rcage" -lt "$C4C5_PERSIST_S" ]; then
                  orphans="${orphans}[$repo] ⏳ agent/review phantom-label belt HELD — issue #${rcn} was touched $(( rcage < 0 ? 0 : rcage / 60 ))m ago (< the ${C4C5_PERSIST_S}s transition-race guard, or an unreadable timestamp); re-checked next scan\n"
                  continue
                fi
                review_merged="$(gh pr list --repo "$slug" --state merged --search "\"#${rcn}\" in:body" --limit 100 --json body --jq '[.[].body // ""]' 2>/dev/null)" || review_merged=""
                if ! jq -e . >/dev/null 2>&1 <<<"${review_merged:-null}"; then
                  orphans="${orphans}[$repo] ⚠ PROBE_FAILED (merged PRs citing #${rcn}) — the agent/review phantom-label belt held this candidate this tick (rule #6)\n"
                  continue
                fi
                if [ "$(jq -r --argjson nn "$rcn" '[.[] | select(test("#\($nn)\\b"))] | length' <<<"$review_merged" 2>/dev/null || echo 1)" -gt 0 ]; then
                  orphans="${orphans}[$repo] ⛔ agent/review phantom-label belt HELD — issue #${rcn} is mentioned by a MERGED PR: this may be finished work whose reference did not close it, not an abandoned review. Re-queueing it would re-ride merged work — verify by hand.\n"
                  continue
                fi
                # ⚠ ORDER IS LOAD-BEARING, and `gh issue edit --add-label X --remove-label Y` is
                # NOT atomic: if the add fails while the remove lands, the issue holds no lifecycle
                # label at all and goes invisible to EVERY clause. Add `agent/queued` FIRST,
                # remove `agent/review` SECOND, then RE-READ and prove the end state.
                # ⚠ `set -euo pipefail` is on: a bare `A && B` whose result is non-zero is NOT in a
                # condition context and would ABORT THE WHOLE SCAN mid-write. The `if` and the
                # `|| true` are what keep a refused write a REPORTED write.
                rok=""
                if gh_label_add "$slug" "$rcn" agent/queued; then
                  gh_label_rm "$slug" "$rcn" agent/review || true
                fi
                rend="$(gh issue view "$rcn" --repo "$slug" --json labels --jq '[.labels[].name]|join(",")' 2>/dev/null || echo "PROBE_FAILED")"
                case ",${rend}," in
                  *",agent/queued,"*) case ",${rend}," in *",agent/review,"*) : ;; *) rok=1;; esac;;
                esac
                if [ -n "$rok" ]; then
                  gh issue comment "$rcn" --repo "$slug" --body "$(printf '%s\n' \
                    "🤖 **Phantom \`agent/review\` cleared — re-queued \`agent/queued\`** (deterministic scan belt, homelab#928)." \
                    "" \
                    "Audit, as of \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`:" \
                    "" \
                    "- **No open PR** references \`#${rcn}\` (every open PR body in \`${slug}\` was checked), and no merged PR mentions it either." \
                    "- **The state persisted.** The issue had been untouched for $(( rcage / 60 ))m — past the $(( C4C5_PERSIST_S / 60 ))m guard, which is one full scan interval plus margin, so this is not a review-flip race." \
                    "" \
                    "The label was a terminal sink invisible to every scan class: the issue held \`agent/review\` but no open PR existed to review. Re-queueing it as \`agent/queued\` makes it visible to dispatch again." \
                    "" \
                    "If a PR really is open, its body is what proves it — the clause holds as soon as one references the issue. Re-applying \`agent/review\` by hand with no PR behind it will simply be cleared again after the guard window." )" >/dev/null 2>&1 || true
                  review_phantom_cleared="${review_phantom_cleared}${rcn} "
                  orphans="${orphans}[$repo] ⚠ phantom \`agent/review\` RECONCILED → \`agent/queued\`: issue #${rcn} (no open PR, state persisted $(( rcage / 60 ))m — audit commented; homelab#928). Frees its ADR-097 footprint; dispatch resumes on the next pass.\n"
                else
                  orphans="${orphans}[$repo] ⛔ agent/review phantom-label reconcile FAILED or landed HALF-APPLIED on issue #${rcn} — labels are now [${rend}]. Check by hand: with NEITHER label the issue is invisible to every clause; with BOTH it still holds its footprint.\n"
                fi
              done
            fi
            # >>>REPLAY:review-phantom-frozen-open-pr>>>
            # ── THE BELT (homelab#2281): DETECT frozen OPEN PRs with agent/review label ──────────
            # An open PR that is armed, bot-APPROVED at head, ci green, and BEHIND but unmoved
            # may match no scan clause: the `agent/review` phantom clause fires only when there is
            # NO open PR, so an open-but-frozen PR is a terminal sink. This belt detects issues
            # with `agent/review` that are mentioned by a frozen open PR (fetched above to feed
            # only this belt).
            #
            # CONDITION: a PR that is:
            #   - armed (autoMergeRequest != null)
            #   - bot-APPROVED (reviewDecision == "APPROVED")
            #   - ci green (every statusCheckRollup conclusion ∈ SUCCESS|NEUTRAL|SKIPPED; PENDING ≠ green)
            #   - BEHIND (mergeStateStatus)
            #   - unmoved (updatedAt unchanged past C4C5_PERSIST_S)
            # and references an issue with agent/review.
            # NOTE: PENDING must not read as green since a frozen PR is one that stopped moving.
            #
            # The belt REPORTS and HOLDS to avoid races with the review-flip belt or ongoing PRs.
            # A hold costs a report line, guessing (reconciling without the guard) costs a duplicate
            # review session on the same code.
            review_frozen_cands=""
            # A frozen armed PR is one that is APPROVED + ARMED + BEHIND + CI green + updatedAt unmoved.
            # Match it to an issue with agent/review via the PR's body.
            # >>>REPLAY:frozen-pr-selector>>>
            # The frozen-open-PR predicate, sentinelled (homelab#2280): the clause-coverage case
            # lifts it and runs it over its enumerated PR states, so a change to the r7 F1
            # detection (armed ∧ bot-APPROVED ∧ ci green ∧ BEHIND ∧ unmoved) moves that fixture.
            FROZEN_PR_SEL='[.[] | (.labels|map(.name)) as $L
                       | select((($L|index("agent/error"))|not) and (($L|index("agent/blocked"))|not))
                       | (.number|tostring) as $n
                       | select((($done | split(" ") | map(select(. != ""))) | index($n)) | not)
                       | ([$prs[] | select(.reviewDecision == "APPROVED" and .autoMergeRequest != null and .mergeStateStatus == "BEHIND" and ([ .statusCheckRollup[]? | select((.conclusion | IN("SUCCESS", "NEUTRAL", "SKIPPED")) | not) ] | length) == 0 and (.body // "" | test("#\($n)\\b")))] | .[0] // empty) as $frozen_pr
                       | if $frozen_pr then "\($n)|\($frozen_pr.updatedAt // "")" else empty end
                ] | .[]'
            # <<<REPLAY:frozen-pr-selector<<<
            [ -n "$dispatchable" ] && review_frozen_cands="$(printf '%s' "$review_only" \
              | jq -r --argjson prs "$frozen_pr_fetch" --arg done "${c4c5_cleared:-}${infeas_done:-}" \
                "$FROZEN_PR_SEL")"
            if [ -n "$review_frozen_cands" ]; then
              [ -z "${now_s:-}" ] && now_s="$(date -u +%s)"
              for fcand in $review_frozen_cands; do
                fcn="${fcand%%|*}"; fpr_upd="${fcand#*|}"
                fpr_age="$(jq -rn --arg t "$fpr_upd" --argjson now "$now_s" \
                  '($t | fromdateiso8601? // null) as $s | if $s == null then -1 else ($now - $s) end' 2>/dev/null || echo -1)"
                case "$fpr_age" in ''|*[!0-9-]*) fpr_age=-1;; esac
                if [ "$fpr_age" -lt "$C4C5_PERSIST_S" ]; then
                  orphans="${orphans}[$repo] ⏳ agent/review frozen-open-PR belt HELD — issue #${fcn} has an armed, approved, behind PR with CI green, touched $(( fpr_age < 0 ? 0 : fpr_age / 60 ))m ago (< the ${C4C5_PERSIST_S}s guard); re-checked next scan\n"
                  continue
                fi
                orphans="${orphans}[$repo] ⚠ agent/review with FROZEN OPEN PR detected — issue #${fcn} (armed ∧ approved ∧ ci green ∧ behind ∧ unmoved $(( fpr_age / 60 ))m). The scan detected this state matches no clause — operator review-dismissal may unblock it (homelab#2281).\n"
              done
            fi
            # <<<REPLAY:review-phantom-frozen-open-pr<<<
            # <<<REPLAY:review-phantom-belt<<<
            # >>>REPLAY:c4c5-derivations>>>
            v2="$(printf '%s' "$inprog" | jq -r --argjson bodies "$BODIES" --arg pods "${PODS-}" --arg cg "${c6g_nums:-}" --arg gb "${goalbased_nums:-}" --arg db "${c6db_nums:-}" --arg sess "${sess_nums:-}" \
              --arg done "${c4c5_cleared:-}${infeas_done:-}" \
              "$C4C5_SEL"' | select((($done | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | "  issue #\($n) — \(.title) [in-progress, worker terminal, no PR → C4/C5 re-tick]"')"
            # The held goal children get their OWN report line — silence here is what let the first
            # one through. This is a REPORT, never a unit: a human/meta decides merged-vs-abandoned.
            # >>>REPLAY:c4c5-ambig-decidable>>>
            # FU-199: a goal child whose newest AGENT_STRIKE: comment carries a Resumable branch
            # pushed: <branch> line IS DECIDABLE — emit an ordinary C4/C5 unit carrying the branch
            # so the session resumes with --work-branch <branch> (never a restart). Only an
            # AGENT_REPORT: with no resumable line holds as today. NO terminal comment, or an
            # AGENT_STRIKE: with no resumable branch ⇒ the goal base's merge
            # evidence decides (abandoned → redispatch, resuming an ahead `fix/issue-<n>-*` branch
            # when one exists; merged-from-its-own-branch or unreadable → hold) — the branch below
            # the strike parser. Loop guard: a resumed round that strikes
            # again with the same (model, error_class) pair follows the existing second-strike rule
            # (the agent/error STRIKE-channel path) — the narrowed hold must not create a
            # strike→resume→strike loop.
            # ⚠ `$done` (homelab#1797): an issue the INFEASIBLE terminal parked this tick is NOT
            # undecidable — the worker's verdict outranks the strike's resumable branch, and
            # re-riding it would spend a paid session to re-derive a known answer (oracle-fleet#636
            # is what a cheaper model does with the same wall). The marker is read in ONE place
            # (the terminal above); this derivation keys off its `infeas_done` set rather than
            # re-reading the grammar — no second regex.
            # ⚠ The open-PR test is the SAME `$STRONG_LINK_JQ` predicate C4C5_SEL reads
            # (homelab#2562, FU-204): a bare `#N` mention must not silence this report either —
            # a suppressed report is the same indefinite silent stall, one lane over.
            ambig="$(printf '%s' "$inprog" | jq -r --argjson bodies "$BODIES" --arg cg "${c6g_nums:-}" --arg gb "${goalbased_nums:-}" --arg db "${c6db_nums:-}" --arg sess "${sess_nums:-}" \
              --arg done "${infeas_done:-}" \
              '.[] | select(((.labels|map(.name))|index("agent/error"))|not) | .number as $n
               | select((($done | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select((($cg | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select((($gb | split(" ") | map(select(. != ""))) | index(($n|tostring))))
               | select((($sess | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
               | select(([$bodies[] | select('"$STRONG_LINK_JQ"')] | length) == 0)
               | "  issue #\($n) — \(.title) [goal child, worker terminal, no open PR, and NO merged PR cites it — merged-but-unlinked or abandoned? C4/C5 HELD (FU-143 / agent-runtime#32). Verify against the goal branch, then close it or re-queue it by hand.]"')"
            # For each ambiguous issue, check if the newest terminal comment (AGENT_STRIKE: or
            # AGENT_REPORT:) carries a Resumable branch pushed: line — if so, the state IS DECIDABLE.
            # The finalizer writes the same line into both comment channels (FU-199 / homelab#1797);
            # pick the newest terminal of either kind, as both producers use one parser below.
            ambig_decidable=""
            ambig_terminal_type=""
            if [ -n "$ambig" ]; then
              while IFS= read -r ambig_line; do
                ambig_n="$(printf '%s' "$ambig_line" | sed -n 's/^  issue #\([0-9]\+\).*/\1/p')"
                [ -n "$ambig_n" ] || continue
                icmt="$(gh api "repos/${slug}/issues/${ambig_n}/comments?per_page=100" 2>/dev/null)" || icmt=""
                if jq -e 'type == "array"' >/dev/null 2>&1 <<<"${icmt:-null}"; then
                  # Find the NEWEST terminal comment (AGENT_STRIKE: or AGENT_REPORT:) with
                  # Resumable branch pushed: (last in the array, which is oldest-first).
                  # Anchored at start-of-comment, never a substring — same discipline as
                  # AGENT_INFEASIBLE: (homelab#257). Both producers write the same line
                  # (one parser, ADR-103).
                  # A terminal record is the App's: only a comment by a Bot counts, so the newest App record
                  # rules whatever is written after it.
                  strike="$(jq -r '[.[] | select((.user.type // "") == "Bot") | (.body // "") | select(test("^AGENT_STRIKE:|^AGENT_REPORT:"))] | last // ""' <<<"$icmt")"
                  if [ -n "$strike" ]; then
                    # Determine which type of terminal comment this is
                    term_type="AGENT_STRIKE"
                    case "$strike" in
                      AGENT_REPORT:*) term_type="AGENT_REPORT" ;;
                    esac
                    # FU-199 (folded in, 2026-09-20): the finalizer writes the line in MARKDOWN —
                    # `**Resumable branch pushed:** \`<branch>\`` + trailing prose. The old
                    # `sub(".*Resumable branch pushed:[ \t]*"; "")` was greedy up to the opening
                    # `**`, so the extracted value was `** \`agent/<branch>\` — the next round can
                    # resume…`, which then word-split in the dispatch loop (the #1780 dispatch
                    # arrived carrying `work-branch=**`). Anchor the match, strip the backticks,
                    # and cut at the FIRST whitespace: the bare branch name and nothing else.
                    # A name outside the launcher's token alphabet (coordinator-session.sh --launch) is no
                    # branch: the record reads as one without the line.
                    branch="$(jq -rn --arg s "$strike" '
                      $s
                      | [ split("\n")[]
                          | select(test("^\\*{0,2}Resumable branch pushed:\\*{0,2}"))
                          | sub("^\\*{0,2}Resumable branch pushed:\\*{0,2}[ \t]*"; "")
                          | gsub("`"; "")
                          | sub("[ \t].*$"; "")
                          | select(. != "")
                        ] | first // "" | select(test("^[A-Za-z0-9._/=-]+$"))
                    ')"
                    if [ -n "$branch" ]; then
                      # repo-qualified key: issue numbers are only unique per repo
                      # space-separated (same format as bare issue numbers above)
                      ambig_decidable="${ambig_decidable}${repo}#${ambig_n} "
                      # Encode the terminal type with the repo-qualified issue number for later lookup
                      ambig_terminal_type="${ambig_terminal_type}${repo}#${ambig_n}=${term_type}"$'\n'
                      # repo-qualified key: issue numbers are only unique per repo
                      # NEWLINE-separated (not space): the dispatch loop reads this list with
                      # `IFS= read -r`, so a value carrying whitespace or a glob character can
                      # neither word-split nor expand (FU-199, folded in 2026-09-20).
                      resumable_branches="${resumable_branches}${repo}#${ambig_n}=${branch}"$'\n'
                    fi
                  fi
                  if [ -z "$strike" ] || { [ "$term_type" = "AGENT_STRIKE" ] && [ -z "$branch" ]; }; then
                    # ── NO TERMINAL RECORD AT ALL, or an AGENT_STRIKE with no resumable line (homelab#3774,
                    # #4095 on 2026-12-04): decide from the GIT evidence (the dead-ride limbo,
                    # 2026-11-16 — #3303/#3308's pods died mid-ride, no AGENT_STRIKE/AGENT_REPORT,
                    # held "undecidable" 3.5 days). The hold above exists because "no open PR"
                    # cannot tell ABANDONED from MERGED-BUT-UNLINKED (circles#36). The goal base
                    # itself can: merged-but-unlinked work arrived through a merged PR into the
                    # base, and abandoned work did not. ABANDONED when ALL hold —
                    #   • no live worker pod for it (the C4C5_SEL pod key `issue-<n>-` over $PODS,
                    #     which this block only runs with a successful pod read);
                    #   • quiet past C4C5_PERSIST_S (`updatedAt`; unreadable = -1 = held);
                    #   • the merged PRs into its `Base:` — read SCOPED TO THAT BASE, not the
                    #     repo-wide 40 above, whose window a days-old merge scrolls out of — carry no
                    #     head `fix/issue-<n>-*` (the issue's OWN branch merged = finished work, the
                    #     circles#36 asymmetry stays a hold), no strong link and no bare mention;
                    #     a full page (100) is an incomplete window and holds.
                    # Abandoned + an origin `fix/issue-<n>-*` AHEAD of the base → resume it
                    # (resumable_branches → the existing --work-branch path); no such branch →
                    # the plain c4c5-redispatch unit. Every probe failure HOLDS and says so (rule #6).
                    ge_base="$(sed -n "s/^${ambig_n}|//p" <<< "${goalbased:-}" | sed -n 1p)"
                    ge_upd="$(jq -r --argjson n "$ambig_n" '[.[] | select(.number == $n) | .updatedAt // ""] | first // ""' <<<"$inprog" 2>/dev/null)" || ge_upd=""
                    ge_age="$(jq -rn --arg t "$ge_upd" --argjson now "$(date -u +%s)" \
                      '($t | fromdateiso8601? // null) as $s | if $s == null then -1 else ($now - $s) end' 2>/dev/null || echo -1)"
                    case "$ge_age" in ''|*[!0-9-]*) ge_age=-1;; esac
                    ge_live="$(printf '%s\n' "${PODS-}" | grep -c -- "issue-${ambig_n}-" || true)"
                    if [ -n "$ge_base" ] && [ "${ge_live:-1}" = 0 ] && [ "$ge_age" -ge "$C4C5_PERSIST_S" ]; then
                      ge_merged="$(gh pr list --repo "$slug" --state merged --base "$ge_base" --limit 100 --json number,headRefName,body 2>/dev/null)" || ge_merged=""
                      if ! jq -e 'type == "array"' >/dev/null 2>&1 <<<"${ge_merged:-null}"; then
                        orphans="${orphans}[$repo] ⚠ PROBE_FAILED reading merged PRs into ${ge_base} — goal child #${ambig_n} stays HELD (its abandoned-vs-merged evidence is unreadable; rule #6)\n"
                      else
                        ge_own="$(jq -r --arg p "fix/issue-${ambig_n}-" '[.[] | select((.headRefName // "") | startswith($p)) | "#\(.number) (\(.headRefName))"] | join(", ")' <<<"$ge_merged" 2>/dev/null)" || ge_own="?"
                        ge_hit="$(strong_link_count "$ambig_n" "$ge_merged" "")" || ge_hit=1
                        ge_men="$(jq -r --argjson n "$ambig_n" '[.[] | select((.body // "") | test("#\($n)\\b"))] | length' <<<"$ge_merged" 2>/dev/null)" || ge_men=1
                        ge_cnt="$(jq -r 'length' <<<"$ge_merged" 2>/dev/null)" || ge_cnt=100
                        if [ -n "$ge_own" ]; then
                          orphans="${orphans}[$repo] ⛔ goal child #${ambig_n} — its OWN branch merged into ${ge_base}: ${ge_own}. Finished work whose PR did not cite it, not an abandoned ride — HELD; close it by hand.\n"
                        elif [ "${ge_hit:-1}" = 0 ] && [ "${ge_men:-1}" = 0 ] && [ "${ge_cnt:-100}" -lt 100 ]; then
                          ge_refs="$(gh api "repos/${slug}/git/matching-refs/heads/fix/issue-${ambig_n}-" 2>/dev/null)" || ge_refs=""
                          if ! jq -e 'type == "array"' >/dev/null 2>&1 <<<"${ge_refs:-null}"; then
                            orphans="${orphans}[$repo] ⚠ PROBE_FAILED reading origin branches fix/issue-${ambig_n}-* — goal child #${ambig_n} stays HELD (a resumable branch may exist; rule #6)\n"
                          else
                            ge_branch=""; ge_best=0; ge_fail=""
                            while IFS= read -r ge_br; do
                              [ -n "$ge_br" ] || continue
                              ge_cmp="$(gh api "repos/${slug}/compare/${ge_base}...${ge_br}" 2>/dev/null)" || ge_cmp=""
                              ge_ahead="$(jq -r '.ahead_by // empty' <<<"${ge_cmp:-null}" 2>/dev/null)" || ge_ahead=""
                              case "$ge_ahead" in ''|*[!0-9]*) ge_fail=1; break;; esac
                              if [ "$ge_ahead" -gt "$ge_best" ]; then ge_best="$ge_ahead"; ge_branch="$ge_br"; fi
                            done <<< "$(jq -r '.[].ref // empty | ltrimstr("refs/heads/")' <<<"$ge_refs" 2>/dev/null | sort)"
                            if [ -n "$ge_fail" ]; then
                              orphans="${orphans}[$repo] ⚠ PROBE_FAILED comparing fix/issue-${ambig_n}-* with ${ge_base} — goal child #${ambig_n} stays HELD (rule #6)\n"
                            elif [ -n "$ge_branch" ]; then
                              ambig_decidable="${ambig_decidable}${repo}#${ambig_n} "
                              ambig_terminal_type="${ambig_terminal_type}${repo}#${ambig_n}=ABANDONED-RESUMABLE"$'\n'
                              resumable_branches="${resumable_branches}${repo}#${ambig_n}=${ge_branch}"$'\n'
                            else
                              ambig_decidable="${ambig_decidable}${repo}#${ambig_n} "
                              ambig_terminal_type="${ambig_terminal_type}${repo}#${ambig_n}=ABANDONED"$'\n'
                            fi
                          fi
                        fi
                      fi
                    fi
                  fi
                fi
              done <<< "$ambig"
            fi
            # Rebuild ambig without the decidable issues
            if [ -n "$ambig_decidable" ]; then
              ambig_filtered=""
              while IFS= read -r ambig_line; do
                ambig_n="$(printf '%s' "$ambig_line" | sed -n 's/^  issue #\([0-9]\+\).*/\1/p')"
                # Check for repo-qualified keys: repo#N or repo#N=…
                case " $ambig_decidable " in
                  *" ${repo}#${ambig_n} "*) ;;
                  *) ambig_filtered="${ambig_filtered}${ambig_line}\n";;
                esac
              done <<< "$ambig"
              ambig="$(printf '%b' "$ambig_filtered")"
            fi
            # <<<REPLAY:c4c5-ambig-decidable<<<
            if [ -n "$ambig" ]; then
              orphans="${orphans}[$repo] ⛔ goal child in an undecidable state — C4/C5 held rather than guessing:\n${ambig}\n"
              # Push the weak-link class for each ambiguous issue (#833, who=operator)
              while IFS= read -r ambig_line; do
                ambig_n="$(printf '%s' "$ambig_line" | sed -n 's/^  issue #\([0-9]\+\).*/\1/p')"
                [ -n "$ambig_n" ] && item_class_push "$repo" "issue-${ambig_n}" "strike-held" "operator"
              done <<< "$ambig"
            fi
            if [ -n "$dispatchable" ]; then
              # An issue the belt RE-QUEUED is deliberately excluded: it is a plain queued item now,
              # and emitting the unit too would race the queued lane onto the same issue. An issue
              # the INFEASIBLE terminal parked is excluded for the opposite reason — it is human-
              # gated, and the whole point of the marker is that this unit must never carry it.
              # CLASS: the block's `Class` key WINS, the `task/*` label is the transition
              # fallback — the same precedence the queued lane applies (ADR-122 (3), homelab#1460).
              # The body is already in hand (`inprog` is listed with `body`), so this costs no
              # extra `gh` call: it rides out of the same jq row, base64'd like `ib_rows` does.
              # A body the parser REFUSES holds the issue (rule #6 — a malformed block never
              # dispatches), exactly as the queued lane's `!` column does.
              for u in $(printf '%s' "$inprog" | jq -r --argjson bodies "$BODIES" --arg pods "${PODS-}" --arg cg "${c6g_nums:-}" --arg gb "${goalbased_nums:-}" --arg db "${c6db_nums:-}" --arg sess "${sess_nums:-}" \
                  --arg done "${c4c5_cleared:-}${infeas_done:-}" \
                  "$C4C5_SEL"' | select((($done | split(" ") | map(select(. != ""))) | index(($n|tostring))) | not)
                   | "\($n)|\([.labels[].name | select(startswith("task/"))] | first // "task/fix" | ltrimstr("task/"))|\(.body // "" | @base64)"'); do
                u_n="${u%%|*}"; u_rest="${u#*|}"; u_label="${u_rest%%|*}"; u_b64="${u_rest#*|}"
                if u_class="$(ib_get Class "${repo:-}#${u_n}" "$(ib_body "$u_b64")")"; then
                  units="${units}c4c5-redispatch|${repo}|issue-${u_n}|${u_class:-$u_label}\n"
                  item_class_push "$repo" "issue-${u_n}" "phantom" "machine"
                else
                  orphans="${orphans}[$repo] ⛔ issue #${u_n} — machine block MALFORMED (issue_body.py exit 2); C4/C5 redispatch HELD (rule #6 — a body the parser refuses never dispatches).\n"
                  item_class_push "$repo" "issue-${u_n}" "strike-held" "machine"
                fi
              done
            fi
            # Add resumable (decidable) goal children to dispatchable units — they were excluded
            # from the C4C5_SEL above by the goal-based filter, so they need their own loop.
            if [ -n "$ambig_decidable" ]; then
              for ad_qualified in $ambig_decidable; do
                # ad_qualified is now repo#N; extract the bare issue number for jq queries
                ad_n="${ad_qualified#*#}"
                # Look up which type of terminal comment was found for this issue using the qualified key
                ad_term_type="$(printf '%s' "$ambig_terminal_type" | grep "^${ad_qualified}=" | cut -d= -f2)"
                ad_term_type="${ad_term_type:-AGENT_STRIKE}"
                ad_class="$(printf '%s' "$inprog" | jq -r --arg n "$ad_n" '
                  .[] | select(.number == ($n|tonumber))
                  | ([.labels[].name | select(startswith("task/"))] | first // "task/fix" | ltrimstr("task/"))
                ')"
                # Same precedence as the loop above: the block's `Class` wins over the label.
                ad_body="$(printf '%s' "$inprog" | jq -r --arg n "$ad_n" '
                  .[] | select(.number == ($n|tonumber)) | (.body // "")')"
                # A body the parser REFUSES holds here too (rule #6) — the decidable-resumable
                # path is a SIBLING of the loop above, not an exception to it (PR#1503 review).
                if ad_cv="$(ib_get Class "${repo:-}#${ad_n}" "$ad_body")"; then
                  [ -n "$ad_cv" ] && ad_class="$ad_cv"
                  units="${units}c4c5-redispatch|${repo}|issue-${ad_n}|${ad_class}\n"
                  item_class_push "$repo" "issue-${ad_n}" "phantom" "machine"
                  case "$ad_term_type" in
                    ABANDONED-RESUMABLE)
                      ad_br="$(sed -n "s|^${ad_qualified}=||p" <<< "$resumable_branches" | sed -n 1p)"
                      orphans="${orphans}[$repo] ✓ issue #${ad_n} — goal child ABANDONED (no resumable terminal record, no live pod, nothing merged into its base from or citing it); origin ${ad_br} is ahead of the base → C4/C5 redispatch with --work-branch\n" ;;
                    ABANDONED)
                      orphans="${orphans}[$repo] ✓ issue #${ad_n} — goal child ABANDONED (no resumable terminal record, no live pod, nothing merged into its base from or citing it, no fix/issue-${ad_n}-* branch ahead of it) → C4/C5 redispatch\n" ;;
                    *)
                      orphans="${orphans}[$repo] ✓ issue #${ad_n} — ${ad_term_type} + Resumable branch pushed → C4/C5 redispatch with --work-branch (FU-199)\n" ;;
                  esac
                else
                  orphans="${orphans}[$repo] ⛔ issue #${ad_n} — machine block MALFORMED (issue_body.py exit 2); C4/C5 resumable redispatch HELD (rule #6 — a body the parser refuses never dispatches, resumable branch or not).\n"
                  item_class_push "$repo" "issue-${ad_n}" "strike-held" "machine"
                fi
              done
            fi
            # <<<REPLAY:c4c5-derivations<<<
          else
            if [ -n "$bodies_ok" ]; then
              orphans="${orphans}[$repo] ⚠ PROBE_FAILED (kubectl pods) — the C4/C5 block held; no selector, no belt, no redispatch this tick (rule #6)\n"
            else
              orphans="${orphans}[$repo] ⚠ PROBE_FAILED (open PRs) — the C4/C5 open-PR predicate was SKIPPED for this repo this tick; no belt write, no c4c5-redispatch (rule #6)\n"
            fi
          fi
          # <<<REPLAY:c4c5-bodies-probe<<<
      fi
    # ── THE BELT (homelab#1106, homelab#1908): RECONCILE the phantom `agent/done` label ────────
    # A CLOSED issue with a strong-link merged PR, still wearing a stale lifecycle label
    # (`agent/blocked` | `agent/review` | `agent/in-progress`), gets `agent/done`. This is
    # bookkeeping on dead state: the issue is already CLOSED, so a wrong flip costs a mislabeled
    # closed issue, not a duplicate ride. The merged-closeout clause (C6) is the primary path;
    # this belt catches cases where C6 was skipped (e.g. the issue was closed by keyword before
    # C6 ran, or the merged PR's reference was non-closing and the issue was closed by hand).
    #
    # ⚠ DISPATCH EXCLUSION ≠ RECONCILIATION EXCLUSION (Goal #1906 acceptance 1, homelab#1908).
    # The C4/C5 dispatch selector EXCLUDES `agent/blocked` — a human gate is never re-dispatched
    # (IL-T06). That exclusion is correct for DISPATCH and must not leak into RECONCILIATION: a
    # CLOSED issue wearing `agent/blocked` whose PR merged is finished work, and leaving it
    # labelled holds every sibling through the ADR-097 footprint intersection. So this belt reads
    # CLOSED issues by ISSUE STATE + a strong-link merged PR, whatever lifecycle label they wear.
    # `agent/error` stays excluded (human-first breaker).
    #
    # ⚠ NO `agent-fix` TERM (homelab#2808). The lifecycle label is the selector, not the
    # admission label: carrier issues are authored label-free and gateway rides are queued with
    # `agent/queued` + `agent-budget/*` and no `agent-fix`, so an `agent-fix` requirement orphaned
    # exactly the population whose merge left `agent/review` behind. The strong-link hold (c)
    # is what ties a candidate to agent work.
    #
    # Two holds before it writes, both fail-SAFE — an unreadable probe HOLDS, it never clears
    # (rule #6: never fail INTO a write):
    #   (c) A STRONG LINK. A merged PR must STRONGLY link the issue (`implements|closes|fixes|
    #       resolves #N` — the C6 grammar). A bare mention is a sibling-seam citation, not a
    #       closeout (the circles#36 asymmetry): holding beats guessing.
    #   (d) PERSISTENCE — UNLESS closure-by-merge. The issue must have been quiet (`updatedAt`)
    #       past C4C5_PERSIST_S, to avoid racing the merged-closeout clause. The ONE exception is
    #       closure-by-merge: an issue CLOSED within ~60s of the strong-link PR's `mergedAt` is
    #       finished work — a merge proves no worker is racing, so the persist timer (which exists
    #       to avoid racing a live worker) does not apply. The persist timer still guards the
    #       OPEN/abandonment cases (the other belts).
    # Anything the belt HOLDS keeps today's behaviour exactly — reported, and the merged-closeout
    # unit (C6) still carries it. Anything it CLEARS becomes an ordinary `agent/done` issue.
    # >>>REPLAY:done-phantom-belt>>>
    done_phantom_cleared=""
    done_phantom_cands=""
    # Query CLOSED issues that still carry stale lifecycle labels. `gh issue list --state closed`
    # returns issues closed in the last ~30 days by default; the `--limit` bounds the window.
    # agent/error is excluded (human-first, never auto-relabel). `closedAt` is REQUIRED: the
    # closure-by-merge fast path compares it to the strong-link PR's `mergedAt`.
    done_closed="$(gh issue list --repo "$slug" --state closed --limit "$ISSUE_LIST_LIMIT" --json number,title,labels,updatedAt,closedAt \
      --jq '[.[]|(.labels|map(.name)) as $L|select((($L|index("agent/blocked")) or ($L|index("agent/review")) or ($L|index("agent/in-progress"))) and (($L|index("agent/error"))|not))]' 2>/dev/null || echo '[]')"
    jq -e . >/dev/null 2>&1 <<<"${done_closed:-null}" || done_closed='[]'
    [ -n "$dispatchable" ] && done_phantom_cands="$(printf '%s' "$done_closed" \
      | jq -r --arg done "${done_phantom_cleared:-}" \
        '[.[] | (.labels|map(.name)) as $L
               | select((($L|index("agent/error"))|not) and (($L|index("agent/blocked")) or ($L|index("agent/review")) or ($L|index("agent/in-progress"))))
               | (.number|tostring) as $n
               | select((($done | split(" ") | map(select(. != ""))) | index($n)) | not)
               | "\($n)|\(.updatedAt // "")|\(.closedAt // "")"] | .[]')"
    if [ -n "$done_phantom_cands" ]; then
      now_s="$(date -u +%s)"
      # `mergedAt` is REQUIRED: the closure-by-merge fast path compares it to the issue's
      # `closedAt`. A selector field added without adding it to --json is the silent-null failure
      # mode (see the mergeStateStatus note above) — the fast path would never fire.
      for cand in $done_phantom_cands; do
        dcn="${cand%%|*}"; dcrest="${cand#*|}"; dcupd="${dcrest%%|*}"; dcclosed="${dcrest#*|}"
        done_merged="$(gh pr list --repo "$slug" --state merged --search "\"#${dcn}\" in:body" --limit 100 --json body,mergedAt 2>/dev/null)" || done_merged=""
        if ! jq -e . >/dev/null 2>&1 <<<"${done_merged:-null}"; then
          orphans="${orphans}[$repo] ⚠ PROBE_FAILED (merged PRs citing #${dcn}) — the agent/done phantom-label belt held this candidate this tick (rule #6)\n"
          continue
        fi
        # STRONG LINK REQUIRED (the C6 grammar), never a bare mention: a `#<n>` alone cannot
        # tell "the PR that IMPLEMENTS the issue" from "a PR that NAMES it as a sibling seam"
        # (the circles#36 asymmetry). Same predicate the merged-closeout clause uses.
        dlink_n="$(jq -r --argjson nn "$dcn" \
          '[.[] | select((.body // "") | test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($nn)\\b"; "i"))] | length' <<<"$done_merged" 2>/dev/null || echo 0)"
        if [ "${dlink_n:-0}" -eq 0 ]; then
          # No strong link. Distinguish "mentioned but not linked" (the circles#36 asymmetry)
          # from "not mentioned at all" — both HOLD, but the report says which.
          if [ "$(jq -r --argjson nn "$dcn" '[.[] | select((.body // "") | test("#\($nn)\\b"))] | length' <<<"$done_merged" 2>/dev/null || echo 0)" -gt 0 ]; then
            orphans="${orphans}[$repo] ⏳ agent/done phantom-label belt HELD — issue #${dcn} is MENTIONED by a merged PR but NOT strongly linked (implements/closes/fixes/resolves): a sibling-seam citation, not a closeout. Holding beats guessing (the circles#36 asymmetry).\n"
          else
            orphans="${orphans}[$repo] ⏳ agent/done phantom-label belt HELD — issue #${dcn} is NOT mentioned by any merged PR: the close may be unrelated to agent work. Holding beats guessing.\n"
          fi
          continue
        fi
        # jq parses the timestamps — same reader the pod janitor uses. An UNPARSEABLE
        # stamp yields -1, which is < the window, so it holds.
        dcage="$(jq -rn --arg t "$dcupd" --argjson now "$now_s" \
          '($t | fromdateiso8601? // null) as $s | if $s == null then -1 else ($now - $s) end' 2>/dev/null || echo -1)"
        case "$dcage" in ''|*[!0-9-]*) dcage=-1;; esac
        # CLOSURE-BY-MERGE (Goal #1906 acceptance 1): the newest strong-link PR's `mergedAt`
        # vs the issue's `closedAt`. Within ~60s ⇒ finished work; a merge proves no worker is
        # racing, so the persist guard does not apply. Unparseable stamps ⇒ -1 ⇒ persist path.
        dlink_at="$(jq -r --argjson nn "$dcn" \
          '[.[] | select((.body // "") | test("(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \\t]+#\($nn)\\b"; "i")) | .mergedAt // empty] | sort | last // ""' <<<"$done_merged" 2>/dev/null || echo "")"
        dmerge_age="$(jq -rn --arg c "$dcclosed" --arg m "$dlink_at" \
          '($c | fromdateiso8601? // null) as $cs | ($m | fromdateiso8601? // null) as $ms
           | if $cs == null or $ms == null then -1 else (($cs - $ms) | if . < 0 then -. else . end) end' 2>/dev/null || echo -1)"
        case "$dmerge_age" in ''|*[!0-9-]*) dmerge_age=-1;; esac
        dpath=""
        if [ "$dmerge_age" -ge 0 ] && [ "$dmerge_age" -le 60 ]; then
          dpath="merge"
        elif [ "$dcage" -ge "$C4C5_PERSIST_S" ]; then
          dpath="persist"
        else
          orphans="${orphans}[$repo] ⏳ agent/done phantom-label belt HELD — issue #${dcn} was touched $(( dcage < 0 ? 0 : dcage / 60 ))m ago (< the ${C4C5_PERSIST_S}s transition-race guard, or an unreadable timestamp); re-checked next scan\n"
          continue
        fi
        # ⚠ ORDER IS LOAD-BEARING, and `gh issue edit --add-label X --remove-label Y` is
        # NOT atomic: if the add fails while the remove lands, the issue holds no lifecycle
        # label at all and goes invisible to EVERY clause. Add `agent/done` FIRST,
        # remove the stale label SECOND, then RE-READ and prove the end state.
        # ⚠ `set -euo pipefail` is on: a bare `A && B` whose result is non-zero is NOT in a
        # condition context and would ABORT THE WHOLE SCAN mid-write. The `if` and the
        # `|| true` are what keep a refused write a REPORTED write.
        # The jq filter already selected for agent/blocked, agent/review or agent/in-progress,
        # so we know one of them is present. Try removing all three; the ones that don't exist
        # fail harmlessly under `|| true`.
        dok=""
        if gh_label_add "$slug" "$dcn" agent/done; then
          gh_label_rm "$slug" "$dcn" agent/blocked || true
          gh_label_rm "$slug" "$dcn" agent/review || true
          gh_label_rm "$slug" "$dcn" agent/in-progress || true
        fi
        dend="$(gh issue view "$dcn" --repo "$slug" --json labels --jq '[.labels[].name]|join(",")' 2>/dev/null || echo "PROBE_FAILED")"
        case ",${dend}," in
          *",agent/done,"*) case ",${dend}," in *",agent/blocked,"*|*",agent/review,"*|*",agent/in-progress,"*) : ;; *) dok=1;; esac;;
        esac
        if [ -n "$dok" ]; then
          if [ "$dpath" = merge ]; then
            gh issue comment "$dcn" --repo "$slug" --body "$(printf '%s\n' \
              "🤖 **Stale label reconciled → \`agent/done\`** (deterministic scan belt, homelab#1106)." \
              "" \
              "Audit, as of \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`:" \
              "" \
              "- **Issue is CLOSED** and a merged PR strongly links \`#${dcn}\` (\`implements\`/\`closes\`/\`fixes\`/\`resolves\`)." \
              "- **Closure-by-merge.** The issue was closed within ${dmerge_age}s of the merge — a merge proves no worker is racing, so the ${C4C5_PERSIST_S}s persist guard does not apply." \
              "" \
              "The merged-closeout clause (C6) is the primary path for this transition; this belt catches cases where C6 was skipped. The issue is already closed, so this is bookkeeping on dead state — the label now reflects the merged terminal." \
              "" \
              "If the issue is genuinely not done (e.g. the merged PR was a partial fix), reopen it and re-apply the appropriate lifecycle label. Re-applying a stale label by hand on a closed issue will simply be cleared again after the guard window." )" >/dev/null 2>&1 || true
            done_phantom_cleared="${done_phantom_cleared}${dcn} "
            orphans="${orphans}[$repo] ⚠ stale label RECONCILED → \`agent/done\`: issue #${dcn} (closed, merged PR strongly links it, closure-by-merge ${dmerge_age}s — audit commented; homelab#1908).\n"
          else
            gh issue comment "$dcn" --repo "$slug" --body "$(printf '%s\n' \
              "🤖 **Stale label reconciled → \`agent/done\`** (deterministic scan belt, homelab#1106)." \
              "" \
              "Audit, as of \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`:" \
              "" \
              "- **Issue is CLOSED** and a merged PR mentions \`#${dcn}\`." \
              "- **The stale label persisted.** The issue had been untouched for $(( dcage / 60 ))m — past the $(( C4C5_PERSIST_S / 60 ))m guard." \
              "" \
              "The merged-closeout clause (C6) is the primary path for this transition; this belt catches cases where C6 was skipped. The issue is already closed, so this is bookkeeping on dead state — the label now reflects the merged terminal." \
              "" \
              "If the issue is genuinely not done (e.g. the merged PR was a partial fix), reopen it and re-apply the appropriate lifecycle label. Re-applying a stale label by hand on a closed issue will simply be cleared again after the guard window." )" >/dev/null 2>&1 || true
            done_phantom_cleared="${done_phantom_cleared}${dcn} "
            orphans="${orphans}[$repo] ⚠ stale label RECONCILED → \`agent/done\`: issue #${dcn} (closed, merged PR mentions it, state persisted $(( dcage / 60 ))m — audit commented; homelab#1106).\n"
          fi
        else
          orphans="${orphans}[$repo] ⛔ agent/done phantom-label reconcile FAILED or landed HALF-APPLIED on issue #${dcn} — labels are now [${dend}]. Check by hand.\n"
        fi
      done
    fi
    # <<<REPLAY:done-phantom-belt<<<
    # ── FLEET-STRIKE READER (FU-200 re-keyed, Goal #1640 acceptance 5) ─────────────────────────
    # The reader used to walk `AGENT_STRIKE:` comments to reconstruct CELL state the router already
    # owns, and its only verb was "label issues". It now keys on the strike's `(class, provider)`,
    # `(class, model)`, or NEITHER, and acts accordingly:
    #
    #   (class, provider) — a repeated serving strike on one provider LATCHES THE PROVIDER. The
    #       router's (model, provider) pair cooldown IS that state (`/router-status` →
    #       `pair_cooldowns`); the scan ASKS for it, it does not rebuild it from a timeline.
    #   (class, model)    — a repeated serving strike ACROSS providers NOMINATES THE MODEL for the
    #       ledger: a record, never a label.
    #   neither           — the "us" case: our recipe, our repo, our task. This, and ONLY this,
    #       puts `agent/error` on issues (the fleet-fault rule's ≥2-in-24h shape stays; its verb
    #       changes).
    #
    # A CLEAN RETRY REFUTES A COUNTED STRIKE: a cell that rode successfully after a strike is no
    # longer counted toward a latch or a nomination. The router's `pair_cooldowns` already excludes
    # clean-ride-refuted pairs; the scan additionally drops any strike whose (model, provider) cell
    # rode cleanly in the window (`/router-status` → `generations_24h`).
    #
    # RULE #6: an unreadable `/router-status` is FAIL-CLOSED and LOUD — no latch, no nomination, no
    # `agent/error`. The reader never fails INTO a write. The vocabulary (`serving_classes`) is read
    # from the endpoint, never a second copy.
    #
    # Match on the structured `error_class=`/`model=`/`provider=` fields only, never log excerpts.
    # Forward-compatible with the G2 key-class split: the reader counts strike-class rows only
    # (AGENT_STRIKE: comments), never key-class rows.
    #
    # DEDUP (us case): before filing, check for an existing OPEN issue in the repo whose title
    # starts with "fleet-strike:" and whose body names the same error_class. If one exists, extend
    # it (add a comment listing the new affected issues) instead of creating a new filing.
    # RESOLUTION SUBTRACTION (homelab#1712): a CLOSED filing for the same error_class whose
    # `issues=` marker covers the affected set, closed NEWER than the newest strike in the set,
    # means the class was resolved inside the window — the reader neither re-files nor re-applies
    # `agent/error`. Closing a filing is the resolution signal; it is not a licence to mint the next.
    # >>>REPLAY:fleet-strike-reader>>>
    fleet_strike_issues=""       # us-case: "error_class=issue_nums" → label + comment + file
    fleet_model_nominations=""   # model-case: "model=providers" → a record (filing), never a label
    fleet_provider_latches=""    # provider-case: "model|provider" → report only (the router owns it)
    if [ -n "$dispatchable" ]; then
      # ── ASK THE ROUTER FIRST (rule #6: fail-closed and loud) ────────────────────────────────
      router_status="$(curl -fsS --max-time 5 "${ROUTER_STATUS_URL}/router-status" 2>/dev/null)" || router_status=""
      if ! jq -e 'type == "object"' >/dev/null 2>&1 <<<"${router_status:-null}"; then
        orphans="${orphans}[$repo] ⛔ FLEET READER: /router-status unreadable — pair_cooldowns unknown; no latch, no nomination, no agent/error this tick (rule #6 — never fail INTO a write)\n"
      else
        serving_classes="$(jq -r '(.serving_classes // []) | join(" ")' <<<"$router_status" 2>/dev/null || true)"
        pair_cooldowns="$(jq -r '(.pair_cooldowns // [])[] | "\(.model)|\(.provider)"' <<<"$router_status" 2>/dev/null || true)"
        clean_cells="$(jq -r '(.generations_24h // [])[] | "\(.model)|\(.provider)"' <<<"$router_status" 2>/dev/null || true)"
        # Get all agent-fix issues (not just queued/in-progress — strikes can be on any state)
        all_fix="$(printf '%s' "$openall" | jq -r '[.[]|(.labels|map(.name)) as $L|select($L|index("agent-fix"))|.number] | unique | .[]' 2>/dev/null || true)"
        # Collect one record per (class, model, provider) per issue: `class|model|provider|issue|ts`.
        # Anchored at start-of-comment, same discipline as AGENT_INFEASIBLE: (homelab#257) and
        # AGENT_STRIKE: (FU-199). The newest such comment per cell wins.
        raw_records=""
        if [ -n "$all_fix" ]; then
          for fn in $all_fix; do
            icmt="$(gh api "repos/${slug}/issues/${fn}/comments?per_page=100" 2>/dev/null)" || icmt=""
            if jq -e 'type == "array"' >/dev/null 2>&1 <<<"${icmt:-null}"; then
              rows="$(jq -r --arg fn "$fn" '
                def f($k): [ capture("(?:^|[ \t])" + $k + "=(?<v>[^ \t\n]+)") | .v ] | first // "";
                [ .[] | select((.body // "") | test("^AGENT_STRIKE:"))
                  | (.body // "") as $b
                  | { ec: ($b | f("error_class")), model: ($b | f("model")),
                      provider: ($b | f("provider")), ts: (.created_at // "") } ]
                | group_by([.ec, .model, .provider])
                | .[] | (sort_by(.ts) | last)
                | select(.ec != "")
                | "\(.ec)|\(.model)|\(.provider)|\($fn)|\(.ts)"
              ' <<<"$icmt" 2>/dev/null || true)"
              [ -n "$rows" ] && raw_records="${raw_records}${rows}\n"
            fi
          done
        fi
        # CLEAN-RETRY REFUTATION: drop any strike whose (model, provider) cell rode cleanly in the
        # window. A cell that rides successfully after a strike is no longer counted.
        records="$(printf '%b' "$raw_records" | awk -F'|' -v clean="$clean_cells" '
          BEGIN { n = split(clean, c, "\n"); for (i = 1; i <= n; i++) if (c[i] != "") clean_set[c[i]] = 1 }
          NF >= 5 && $1 != "" {
            cell = $2 "|" $3
            if (cell in clean_set) next
            print
          }
        ' 2>/dev/null || true)"
        classes="$(printf '%s\n' "$records" | awk -F'|' 'NF >= 5 && $1 != "" { print $1 }' | sort -u 2>/dev/null || true)"
        if [ -n "$classes" ]; then
          now_s="$(date -u +%s)"
          while IFS= read -r ec; do
            [ -n "$ec" ] || continue
            # FU-202 belt: key-class error_class values (budget-exhausted-key, budget-403-key)
            # are MINT defects, not worker strikes. New rides post KEY-RETRY: (not AGENT_STRIKE:)
            # so the ^AGENT_STRIKE: anchor already excludes them going forward. But the 24h
            # window can span the #1233 merge, and historical corpus records key-class as
            # AGENT_STRIKE:. Explicitly exclude them here so the fleet reader never counts a mint
            # defect as a fleet strike — a key class is never a provider, model or "us" fault.
            # (Dropped by the re-key on 2026-09-20 and put back with the `key-class-excluded`
            # replay row that now pins it — the re-key's worlds carried no key-class strike, so
            # nothing noticed; PR#1792.)
            case "$ec" in
              budget-exhausted-key|budget-403-key) continue;;
            esac
            cls_records="$(printf '%s\n' "$records" | awk -F'|' -v ec="$ec" '$1 == ec' 2>/dev/null || true)"
            [ -n "$cls_records" ] || continue
            nums="$(printf '%s\n' "$cls_records" | awk -F'|' '{print $4}' | sort -u | tr '\n' ',' | sed 's/,$//')"
            count="$(printf '%s' "$nums" | tr ',' '\n' | grep -c . || true)"
            [ "$count" -ge 2 ] || continue
            # 24h window: the newest strike per issue, all within 24h of each other, and the newest
            # within 24h of now (a group that once clustered must not stay "detected" forever).
            per_issue_ts="$(printf '%s\n' "$cls_records" | awk -F'|' '{ if ($5 > m[$4]) m[$4] = $5 } END { for (i in m) print m[i] }')"
            min_ts=""; max_ts=""
            while IFS= read -r ts; do
              [ -n "$ts" ] || continue
              ts_s="$(jq -rn --arg t "$ts" '($t | fromdateiso8601? // null) // -1' 2>/dev/null || echo -1)"
              case "$ts_s" in ''|*[!0-9-]*) continue;; esac
              [ "$ts_s" -lt 0 ] && continue
              if [ -z "$min_ts" ] || [ "$ts_s" -lt "$min_ts" ]; then min_ts="$ts_s"; fi
              if [ -z "$max_ts" ] || [ "$ts_s" -gt "$max_ts" ]; then max_ts="$ts_s"; fi
            done <<< "$per_issue_ts"
            if [ -z "$min_ts" ] || [ -z "$max_ts" ]; then continue; fi
            [ "$(( max_ts - min_ts ))" -le 86400 ] || continue
            [ "$(( now_s - max_ts ))" -le 86400 ] || continue
            # ── CLASSIFY: (class, provider) / (class, model) / neither ────────────────────────
            serving_member=""
            case " ${serving_classes} " in *" ${ec} "*) serving_member=1;; esac
            branch="us"; hit=""
            if [ -n "$serving_member" ]; then
              # ── FAIL-CLOSED ON AN UNRESOLVED PROVIDER (rule #6: never fail INTO a write) ──────
              # Both keys below read the per-record provider column ($3): the pair cell is
              # `model|provider` and the model key counts DISTINCT providers. `agent-session.sh`
              # appends the `provider=` token only when `_strike_provider` resolved, so a class
              # every one of whose records has an empty provider yields only the cell `model|`
              # (never a real `pair_cooldowns` entry) and a collapsed distinct-provider count —
              # a genuinely serving-shaped strike would fall through to the "us" branch and write
              # `agent/error` (human-first) for state the ROUTER owns. Same defect class #1917
              # fixed one seam over. Skip the class this tick; report only, in the same shape as
              # the /router-status-unreadable branch above.
              if ! printf '%s\n' "$cls_records" | awk -F'|' 'NF >= 3 && $3 != "" { found = 1 } END { exit !found }'; then
                orphans="${orphans}[$repo] ⛔ FLEET READER: error_class=${ec} serving-shaped but no strike record carries a resolved provider — pair/model state unknown; no latch, no nomination, no agent/error this tick (rule #6 — never fail INTO a write)\n"
                continue
              fi
              # (class, provider): a pair in this class's records is COOLED by the router.
              while IFS= read -r cell; do
                [ -n "$cell" ] || continue
                case " ${pair_cooldowns} " in *" ${cell} "*) hit="$cell"; break;; esac
              done <<< "$(printf '%s\n' "$cls_records" | awk -F'|' '{print $2"|"$3}' | sort -u)"
              if [ -n "$hit" ]; then
                branch="provider"
              else
                # (class, model): a model struck across ≥2 distinct providers.
                while IFS= read -r m; do
                  [ -n "$m" ] || continue
                  pc="$(printf '%s\n' "$cls_records" | awk -F'|' -v m="$m" '$2 == m {print $3}' | sort -u | grep -c . || true)"
                  if [ "$pc" -ge 2 ]; then hit="$m"; break; fi
                done <<< "$(printf '%s\n' "$cls_records" | awk -F'|' '{print $2}' | sort -u)"
                if [ -n "$hit" ]; then branch="model"; fi
              fi
            fi
            case "$branch" in
              provider)
                fleet_provider_latches="${fleet_provider_latches}${hit} "
                orphans="${orphans}[$repo] ⚠ FLEET STRIKE (provider): error_class=${ec} — pair ${hit} is COOLED by the router (pair_cooldowns); the router holds the state, no issue labelled\n"
                ;;
              model)
                providers="$(printf '%s\n' "$cls_records" | awk -F'|' -v m="$hit" '$2 == m {print $3}' | sort -u | tr '\n' ',' | sed 's/,$//')"
                fleet_model_nominations="${fleet_model_nominations}${hit}=${providers} "
                orphans="${orphans}[$repo] ⚠ FLEET STRIKE (model): error_class=${ec} — model ${hit} struck across providers ${providers}; NOMINATED for the ledger (a record, no issue labelled)\n"
                ;;
              *)
                # RESOLUTION SUBTRACTION (homelab#1712) — the BACKWARD half of the dedup below.
                # Dedup looks only for an OPEN filing, so CLOSING a filing for this class minted the
                # next one on the following tick, and the `agent/error` apply loop undid a human's
                # strip on every tick the class stayed inside its 24h window. Subtraction, not
                # another rule: a CLOSED filing for this `error_class` whose `issues=` marker covers
                # this affected set, closed NEWER than the newest strike in the set, means the class
                # was RESOLVED inside the window — neither re-file nor re-apply. A strike newer than
                # the close re-arms it normally (max_ts > closed_s ⇒ this does not fire).
                fs_resolved=0
                closed_filings="$(gh issue list --repo "$slug" --state closed --limit 50 \
                  --json number,title,closedAt 2>/dev/null)" || closed_filings='[]'
                jq -e 'type == "array"' >/dev/null 2>&1 <<<"${closed_filings:-null}" || closed_filings='[]'
                while IFS= read -r cl_entry; do
                  [ -n "$cl_entry" ] || continue
                  cl_n="${cl_entry%%=*}"; cl_at="${cl_entry#*=}"
                  case "$cl_n" in ''|*[!0-9]*) continue;; esac
                  cl_s="$(jq -rn --arg t "$cl_at" '($t | fromdateiso8601? // null) // -1' 2>/dev/null || echo -1)"
                  case "$cl_s" in ''|*[!0-9-]*) continue;; esac
                  # The close must be NEWER than the newest strike in the set, or the class was
                  # re-armed after the resolution and the normal path below owns it.
                  [ "$cl_s" -gt "$max_ts" ] || continue
                  # The filing's covered set is its `fleet-strike-fp:` marker comment (the extend
                  # path writes one on the filing; the create path writes one on the first affected
                  # issue). No marker ⇒ no machine record of the set ⇒ not a resolution we honour.
                  cl_cmt="$(gh api "repos/${slug}/issues/${cl_n}/comments?per_page=100" 2>/dev/null)" || cl_cmt=''
                  jq -e 'type == "array"' >/dev/null 2>&1 <<<"${cl_cmt:-null}" || continue
                  # AUTHOR FILTER (review, homelab#1712). The marker is a MACHINE ruling, so only
                  # the loop's own bot may author it — same discipline as the arbitrate ruling read
                  # (L4568). Without this, this repo being public with issues enabled means any
                  # GitHub user can open a correctly-titled issue, post a wide `issues=` marker and
                  # close it, and suppress the circuit breaker for that class at zero cost. The
                  # REST comments response carries the App login with a `[bot]` suffix, so strip it
                  # before comparing (the GraphQL reads elsewhere see it without).
                  cl_set="$(jq -r --arg ec "$ec" '
                    [.[] | select(((.user.login // "") | sub("\\[bot\\]$"; "")) == "homelab-agents-1234")
                     | (.body // "") | select(startswith("fleet-strike-fp: error_class=\($ec)"))
                     | capture("issues=(?<s>[0-9,]+)") | .s] | last // ""
                  ' <<<"$cl_cmt" 2>/dev/null || true)"
                  [ -n "$cl_set" ] || continue
                  cl_covers=1
                  for fn in $(printf '%s' "$nums" | tr ',' '\n' | sort -u); do
                    [ -n "$fn" ] || continue
                    case ",${cl_set}," in *",${fn},"*) : ;; *) cl_covers=0;; esac
                  done
                  if [ "$cl_covers" = 1 ]; then fs_resolved=1; break; fi
                done <<< "$(printf '%s' "$closed_filings" | jq -r --arg ec "$ec" \
                  '[.[] | select(.title | startswith("fleet-strike: error_class=\($ec)"))] | .[] | "\(.number)=\(.closedAt // "")"' 2>/dev/null || true)"
                if [ "$fs_resolved" = 1 ]; then
                  orphans="${orphans}[$repo] ✓ FLEET STRIKE RESOLVED: error_class=${ec} on issues $(printf '%s' "$nums" | tr ',' '\n' | sed 's/^/#/' | tr '\n' ' ' | sed 's/ $//') — filing #${cl_n} closed ${cl_at} newer than the newest strike; no re-file, no agent/error re-apply\n"
                  continue
                fi
                fleet_strike_issues="${fleet_strike_issues}${ec}=${nums} "
                orphans="${orphans}[$repo] ⚠ FLEET STRIKE (us): error_class=${ec} on issues $(printf '%s' "$nums" | tr ',' '\n' | sed 's/^/#/' | tr '\n' ' ' | sed 's/ $//') — our recipe/repo/task; applying agent/error, commenting, filing\n"
                ;;
            esac
          done <<< "$classes"
        fi
      fi
    fi
    # ── MODEL NOMINATION (a RECORD, never a label) ─────────────────────────────────────────────
    # A repeated serving strike on one model across providers nominates the model for the ledger.
    # ONE deduped inert filing per model; no issue carries `agent/error` for a model-class repeat.
    if [ -n "$fleet_model_nominations" ]; then
      for mn_entry in $fleet_model_nominations; do
        mn_model="${mn_entry%%=*}"
        mn_providers="${mn_entry#*=}"
        [ -n "$mn_model" ] || continue
        mn_marker="model-nomination-fp: model=${mn_model}"
        mn_existing="$(gh issue list --repo "$slug" --state open --limit 50 --json number,title \
          --jq "[.[] | select(.title | startswith(\"model-nomination: ${mn_model}\"))] | first | .number // \"\"" 2>/dev/null || true)"
        case "$mn_existing" in ''|*[!0-9]*) mn_existing="";; esac
        if [ -n "$mn_existing" ]; then
          mn_cmt="$(gh api "repos/${slug}/issues/${mn_existing}/comments?per_page=100" 2>/dev/null || true)"
          mn_posted=0
          if jq -e 'type == "array"' >/dev/null 2>&1 <<<"${mn_cmt:-null}"; then
            if jq -e --arg m "$mn_marker" '[.[] | (.body // "") | startswith($m)] | any' \
              <<<"$mn_cmt" >/dev/null 2>&1; then mn_posted=1; fi
          fi
          if [ "$mn_posted" = 0 ]; then
            gh issue comment "$mn_existing" --repo "$slug" --body "$(printf '%s\n' \
              "${mn_marker}" \
              "" \
              "Additional providers observed: ${mn_providers}" \
              "" \
              "Updated \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`." )" >/dev/null 2>&1 || true
          fi
        else
          gh issue create --repo "$slug" \
            --title "model-nomination: ${mn_model}" \
            --label "agent-fix" \
            --body "$(printf '%s\n' \
              "${mn_marker}" \
              "" \
              "🤖 **Model nomination** — a repeated serving strike on \`${mn_model}\` across providers (${mn_providers}) (Goal #1640 acceptance 5)." \
              "" \
              "This is a RECORD, not a label: no issue carries \`agent/error\` for a model-class repeat. The model is a candidate for the router's ledger deny." \
              "" \
              "**Detected at:** \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`" )" >/dev/null 2>&1 || true
        fi
      done
    fi
    # ── US CASE: label + comment + file (the ONLY branch that writes `agent/error`) ────────────
    if [ -n "$fleet_strike_issues" ]; then
      for fs_entry in $fleet_strike_issues; do
        ec="${fs_entry%%=*}"
        nums="${fs_entry#*=}"
        # Dedup: check for an existing OPEN issue titled "fleet-strike: error_class=<ec>"
        existing_filing="$(gh issue list --repo "$slug" --state open --limit 50 --json number,title \
          --jq "[.[] | select(.title | startswith(\"fleet-strike: error_class=${ec}\"))] | first | .number // \"\"" 2>/dev/null || true)"
        case "$existing_filing" in ''|*[!0-9]*) existing_filing="";; esac
        # Apply agent/error to each affected issue
        for fn in $(printf '%s' "$nums" | tr ',' '\n' | sort -u); do
          [ -n "$fn" ] || continue
          # Check if already has agent/error
          has_error="$(printf '%s' "$openall" | jq -r --argjson n "$fn" \
            '[.[] | select(.number == $n) | (.labels|map(.name)) | index("agent/error")] | first // false' 2>/dev/null || false)"
          if [ "$has_error" = "false" ]; then
            gh_label_add "$slug" "$fn" agent/error || true
          fi
        done
        sorted_nums="$(printf '%s' "$nums" | tr ',' '\n' | sort -u | tr '\n' ',' | sed 's/,$//')"
        # Marker-based idempotency: the first line of the comment is a machine marker carrying
        # the group identity. A repeat tick against an already-actioned fleet strike finds the
        # identical marker and skips the post (same discipline as state-fp:, homelab#244/IL-T26).
        fleet_strike_marker="fleet-strike-fp: error_class=${ec} issues=${sorted_nums}"
        # ── THE CAUSE: resolve or create the ONE filing for this class (homelab#1714) ─────────
        # The filing is the marker's `cause=`: closing it is the resolution signal the un-latch
        # clause reads. Resolved BEFORE the marker comment so the comment can name it — a latch
        # whose diagnosis cannot name its cause is not machine-un-latchable (the #1692 shape:
        # labelled 16:47Z, silent, re-latched 18:18Z, wedged ~4.5h).
        filing_n=""
        if [ -n "$existing_filing" ]; then
          filing_n="$existing_filing"
          # Idempotency check: skip if the filing already has a comment with the identical marker
          filing_comments="$(gh api "repos/${slug}/issues/${existing_filing}/comments?per_page=100" 2>/dev/null || true)"
          filing_already_extended=0
          if jq -e 'type == "array"' >/dev/null 2>&1 <<<"${filing_comments:-null}"; then
            if jq -e --arg m "$fleet_strike_marker" \
              '[.[] | (.body // "") | startswith($m)] | any' \
              <<<"$filing_comments" >/dev/null 2>&1; then
              filing_already_extended=1
            fi
          fi
          if [ "$filing_already_extended" = 0 ]; then
            # Extend the existing filing with a comment; include the cause marker if available
            filing_fault_marker=""
            [ -n "$filing_n" ] && filing_fault_marker="<!-- fleet-fault cause=${slug}#${filing_n} prs=${sorted_nums} -->"
            gh issue comment "$existing_filing" --repo "$slug" --body "$(printf '%s\n' \
              "${fleet_strike_marker}" \
              "${filing_fault_marker:+$filing_fault_marker}" \
              "Additional affected issues detected: $(printf '%s' "$nums" | tr ',' '\n' | sort -u | tr '\n' ' ')" \
              "" \
              "Updated \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`." )" >/dev/null 2>&1 || true
          fi
        else
          # Create a new inert platform filing; its NUMBER is the marker's cause.
          filing_n="$(gh issue create --repo "$slug" \
            --title "fleet-strike: error_class=${ec}" \
            --label "agent-fix" \
            --body "$(printf '%s\n' \
              "🤖 **Fleet strike filing** — inert platform issue (FU-200)." \
              "" \
              "**error_class:** \`${ec}\`" \
              "" \
              "**Affected issues:** $(printf '%s' "$nums" | tr ',' '\n' | sort -u | tr '\n' ' ')" \
              "" \
              "**Detected at:** \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`" \
              "" \
              "This is a DEDUPED filing: one per error_class per 24h window. The affected issues carry \`agent/error\` and are human-first, report-only until the root cause is resolved." \
              "" \
              "**What to do.** Investigate the platform-level pattern behind \`${ec}\`. Each affected issue's ride transcript is in \`s3://agent-transcripts/\`. Once the root cause is fixed, strip \`agent/error\` from each affected issue to re-enable dispatch." )" 2>/dev/null \
            | sed -n 's#.*/\([0-9][0-9]*\)$#\1#p')" || filing_n=''
          case "$filing_n" in ''|*[!0-9]*) filing_n="";; esac
        fi
        # ── THE MARKER COMMENT, on EVERY affected issue (homelab#1714) ────────────────────────
        # The latch is per-item (the breaker is per-item), so its diagnosis is per-item too: an
        # issue that carries `agent/error` and no marker is undiagnosable AND un-clearable — the
        # un-latch clause keys on exactly this marker. The SAME text goes on every affected issue
        # (it lists the whole set), so the human ask still reads as one signal. The marker is
        # written ONLY when the cause resolved: a latch that cannot name its cause stays
        # human-first rather than carrying a marker the un-latch clause would misread.
        affected_list=""
        for fn in $(printf '%s' "$nums" | tr ',' '\n' | sort -u); do
          [ -n "$fn" ] || continue
          affected_list="${affected_list}- #${fn}\n"
        done
        fleet_fault_marker=""
        [ -n "$filing_n" ] && fleet_fault_marker="<!-- fleet-fault cause=${slug}#${filing_n} prs=${sorted_nums} -->"
        comment_body="$(printf '%s\n' \
          "${fleet_strike_marker}" \
          "${fleet_fault_marker:+$fleet_fault_marker}" \
          "AGENT_ERROR: infra-class strike on $(printf '%s' "$nums" | tr ',' '\n' | sort -u | wc -l | tr -d ' ') issues — error_class=${ec}" \
          "" \
          "🤖 **Fleet strike detected** — \`error_class=${ec}\` on ≥2 distinct issues within 24h (FU-200)." \
          "" \
          "Affected issues:" \
          "$(printf '%b' "$affected_list")" \
          "Each has been labelled \`agent/error\` (human-first, report-only)." \
          "" \
          "**What this means.** The same error class appeared across multiple independent rides. This is a platform-level pattern, not an isolated worker fault — a human should investigate the root cause before any of these issues are re-dispatched." \
          "" \
          "Audit, as of \`$(date -u +%Y-%m-%dT%H:%M:%SZ)\`:" \
          "" \
          "- \`error_class=${ec}\` on $(printf '%s' "$nums" | tr ',' '\n' | sort -u | wc -l | tr -d ' ') distinct issues." \
          "- All within a 24h window." \
          "" \
          "To re-enable dispatch on any issue, strip \`agent/error\` by hand after the root cause is resolved." )"
        for fn in $(printf '%s' "$nums" | tr ',' '\n' | sort -u); do
          [ -n "$fn" ] || continue
          # Idempotency check: skip if a comment already starts with the identical marker.
          # BUT: if the comment exists without a fleet-fault cause= marker and we now have a
          # filing_n, repost to include the cause marker (homelab#2327). The marker's presence
          # is part of the idempotency key, not an accident of the first post.
          existing_comments="$(gh api "repos/${slug}/issues/${fn}/comments?per_page=100" 2>/dev/null || true)"
          already_posted=0
          needs_cause_repost=0
          if jq -e 'type == "array"' >/dev/null 2>&1 <<<"${existing_comments:-null}"; then
            if jq -e --arg m "$fleet_strike_marker" \
              '[.[] | (.body // "") | startswith($m)] | any' \
              <<<"$existing_comments" >/dev/null 2>&1; then
              already_posted=1
              # Check if the existing marker comment lacks the fleet-fault cause= marker.
              # If so and filing_n is set, we need to repost with it.
              if [ -n "$filing_n" ]; then
                if ! jq -e --arg m "$fleet_strike_marker" \
                  '[.[] | select((.body // "") | startswith($m)) | (.body // "") | test("fleet-fault cause=")] | any' \
                  <<<"$existing_comments" >/dev/null 2>&1; then
                  needs_cause_repost=1
                  already_posted=0  # Force repost
                fi
              fi
            fi
          fi
          if [ "$already_posted" = 0 ]; then
            gh issue comment "$fn" --repo "$slug" --body "$comment_body" >/dev/null 2>&1 || true
          fi
        done
      done
    fi
    # <<<REPLAY:fleet-strike-reader<<<
    # arbitrate (FU-086 / MP-G04, built 2026-07-27): the review reflex labels a rounds-exhausted
    # PR `agent/arbitrate` (escalation, NOT anomaly — agent/error stays for impossible states).
    # The coordinator is the designed tie-breaker: one unit per labeled PR; the item session
    # rules per the escalation table (brief §arbitrate).
    # ⚠ The label is STICKY on two of the four rulings (escalate keeps it deliberately; a human is
    # the next mover), so selecting on the label ALONE re-emits the unit every scan forever — the
    # PR#234 churn. The unit is emitted only when the state a ride would read has MOVED since the
    # last arbitrate dispatch (homelab#198, fingerprint helper at the top of this file); unchanged
    # state is a REPORT line, which is what an escalation waiting on a human should look like.
    # >>>REPLAY:arbitrate-gate>>>
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and ($L|index("agent/arbitrate")) and ((.autoMergeRequest==null) or (.reviewDecision!="APPROVED")))|.number'); do
      # blocked-on predicate (homelab#1188): if a terminal ruling recorded a blocker and it is
      # still unresolved, report instead of dispatch — the same report-vs-dispatch shape the
      # state-fp debounce already has.
      # Fetch ONCE and share between pr_blocked_on_check and pr_state_fp_pair (homelab#1211).
      pr_json_ab="$(gh pr view "$u" --repo "$slug" \
          --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits 2>/dev/null)" || pr_json_ab=''
      boc="$(pr_blocked_on_check "$slug" "$u" "$pr_json_ab")"
      case "$boc" in
        blocked|blocked\|*)
          orphans="${orphans}[$repo] ⏳ arbitrate BLOCKED-ON — PR #${u}: a terminal ruling recorded \`blocked-on: ${boc#blocked|}\` and the blocker is still unresolved (homelab#1188). No ride is spent to re-derive the same answer.\n"
          continue
          ;;
      esac
      afp="$(pr_state_fp_pair "$slug" "$u" arbitrate "$pr_json_ab")"; afp_prev="${afp#*|}"; afp_cur="${afp%%|*}"
      if [ -n "$afp_cur" ] && [ "$afp_cur" = "$afp_prev" ]; then
        # FU-199: a completed no-op round (stats marker) newer than the newest state-fp marker
        # re-arms the gate — the fingerprint didn't change (STATE_FP_JQ_ARBITRATE drops stats),
        # but a round completed, so the state has effectively changed. The brief's "a second
        # consecutive no-op is a terminal-ride finding → escalate" must be able to fire.
        # Inline stats_ts jq (same shape as STATS_TS_DEF in the round-evidence block) so this
        # check works in extracted replay blocks that do not carry that variable.
        afp_marker_ts="$(printf '%s' "$pr_json_ab" | jq -r '[.comments[]? | select((.body // "") | test("state-fp:(?:[a-z-]+:)?[0-9a-f]{6,64}"))] | sort_by(.createdAt) | last | .createdAt // ""' 2>/dev/null)" || afp_marker_ts=''
        afp_stats_ts="$(printf '%s' "$pr_json_ab" | jq -r '
          def stats_ts: [ .comments[]? | (.body // "") as $b
            | if ($b | startswith("<!-- agent-summary -->"))
              then [ $b | scan("<!-- agent-event kind=stats ts=([^ ]+) -->")[0] ]
              elif ($b | test("Agent run stats")) then [ .createdAt ]
              else [] end | .[] ];
          stats_ts | max // ""' 2>/dev/null)" || afp_stats_ts=''
        if [ -n "$afp_marker_ts" ] && [ -n "$afp_stats_ts" ] && [[ "$afp_stats_ts" > "$afp_marker_ts" ]] 2>/dev/null; then
          # A round completed since the marker — re-arm the gate (don't debounce)
          :
        else
          # FU-199 rule 2, the arbitrate half (retro r8 F5 — #2305/PR#2319: marker 15:28Z, "Round
          # deferred (capacity)" 15:30Z, DEBOUNCED for 68 min until the seat applied the edit by
          # hand): a capacity deferral posted AFTER the marker means the dispatched round never ran,
          # so the marker is stale — re-arm, exactly as the ci-red gate does. The ci-red gate reads
          # "no stats since the marker" as the deferral; here that same silence is ALSO the genuine
          # standing escalation (escalate keeps the label, a human is the next mover), so the
          # deferral has to be read from the thread: the session's `Round deferred (capacity)`
          # comment (brief §Capacity gates) on the PR, or on the issue the round was dispatched
          # against — the #2305 note landed on the issue while the PR saw only the marker. The
          # issue read is one REST call, taken only on the would-debounce path; unreadable or no
          # issue derivable = no deferral seen = the debounce holds (fail-closed, no churn).
          afp_defer_def='def defer_ts: [ .[]? | select((.body // "") | test("^\\**Round deferred \\(capacity\\)")) | (.createdAt // .created_at // "") ] | max // "";'
          afp_defer_ts="$(printf '%s' "$pr_json_ab" | jq -r "${afp_defer_def} .comments | defer_ts" 2>/dev/null)" || afp_defer_ts=''
          if ! { [ -n "$afp_marker_ts" ] && [ -n "$afp_defer_ts" ] && [[ "$afp_defer_ts" > "$afp_marker_ts" ]]; } 2>/dev/null; then
            # The issue key: the PR body's closing keyword, else the fix/issue-<n>- branch convention
            # (the ci-red-rounds sibling rule, homelab#156).
            afp_issue="$(printf '%s' "$prsjson" | jq -r --argjson n "$u" '.[]|select(.number==$n)
              | (((.body // "") | capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i) // "") as $b
              | if $b != "" then $b else (((.headRefName // "") | capture("(^|[^0-9])issue-(?<i>[0-9]+)(-|$)") | .i) // "") end' 2>/dev/null)" || afp_issue=''
            case "$afp_issue" in ''|*[!0-9]*) afp_issue='';; esac
            if [ -n "$afp_issue" ]; then
              afp_issue_cmt="$(gh api "repos/${slug}/issues/${afp_issue}/comments?per_page=100" 2>/dev/null)" || afp_issue_cmt=''
              afp_defer_ts="$(printf '%s' "$afp_issue_cmt" | jq -r "${afp_defer_def} defer_ts" 2>/dev/null)" || afp_defer_ts=''
            fi
          fi
          if [ -n "$afp_marker_ts" ] && [ -n "$afp_defer_ts" ] && [[ "$afp_defer_ts" > "$afp_marker_ts" ]] 2>/dev/null; then
            # Deferred since the marker — the round never ran; re-arm the gate (don't debounce)
            :
          else
            # No round completed and no deferral since the marker — debounce holds, but report as
            # who=operator so the board shows it (FU-199)
            orphans="${orphans}[$repo] ⏳ arbitrate DEBOUNCED — PR #${u}: head, checks, reviewDecision and newest verdict are all unchanged since the last arbitrate dispatch (\`state-fp:arbitrate:${afp_cur}\`, homelab#198). The escalation STANDS and the ruling on the thread is still the current one — a human (or new content) is the next mover, so no ride is spent to re-derive it.\n"
            item_class_push "$repo" "pr-${u}" "arbitrate-standing" "operator"
            continue
          fi
        fi
      fi
      units="${units}arbitrate|${repo}|pr-${u}\n"
      item_class_push "$repo" "pr-${u}" "arbitrate-standing" "operator"
    done
    # <<<REPLAY:arbitrate-gate<<<

    # arbitrate belt: ordinary-path ruling removal (homelab#1507). When a PR armed + green
    # wears agent/arbitrate but the newest coordinator ruling has NO blocked-on marker (ordinary-path:
    # re-dispatch, follow-up-class after dismissal, or "nothing to do"), the label must be dropped so
    # the reflex picks it normally. Label-first-then-verify discipline (IL-T16).
    # >>>REPLAY:arbitrate-ordinary-path-belt>>>
    for u in $(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select((($L|index("agent/error"))|not) and ($L|index("agent/arbitrate")) and (.autoMergeRequest!=null) and (.reviewDecision=="APPROVED" or .reviewDecision=="CHANGES_REQUESTED"))|.number' 2>/dev/null); do
      # Fetch PR comments AND events to check ruling and labeled event timestamps
      pr_json_belt="$(gh pr view "$u" --repo "$slug" \
          --json comments,createdAt 2>/dev/null)" || pr_json_belt=''
      [ -z "$pr_json_belt" ] && {
        orphans="${orphans}[$repo] ⏳ arbitrate belt probe HOLD — PR #${u}: could not read PR comments (homelab#1507, rule #6). No label write; next tick.\n"
        continue
      }
      # Find newest agent/arbitrate labeled event
      events_json="$(gh api --paginate repos/"$slug"/issues/"$u"/events 2>/dev/null)" || events_json=''
      if [ -z "$events_json" ]; then
        orphans="${orphans}[$repo] ⏳ arbitrate belt probe HOLD — PR #${u}: could not read PR events (homelab#1507, rule #6). No label write; next tick.\n"
        continue
      fi
      label_event_ts="$(printf '%s' "$events_json" | jq -r '[.[] | select(.event=="labeled" and (.label.name // "") == "agent/arbitrate") | .created_at] | max // ""' 2>/dev/null)"
      # Find newest coordinator ruling comment (one carrying a line-anchored ci-cause: line)
      ruling_json="$(printf '%s' "$pr_json_belt" | jq -r '[.comments[]? | select(.author.login == "homelab-agents-1234" and ((.body // "") | split("\n") | any(startswith("ci-cause:"))))] | sort_by(.createdAt) | last // empty' 2>/dev/null)"
      ruling_body="$(printf '%s' "$ruling_json" | jq -r '.body // ""' 2>/dev/null)"
      ruling_ts="$(printf '%s' "$ruling_json" | jq -r '.createdAt // ""' 2>/dev/null)"
      # Require the ruling to post-date the labeled event
      if [ -z "$ruling_body" ] || [ -z "$ruling_ts" ] || [ -z "$label_event_ts" ]; then
        [ -z "$ruling_body" ] && orphans="${orphans}[$repo] ⏳ arbitrate belt — PR #${u}: no ruling comment found (homelab#1507). No label write.\n"
        continue
      fi
      if ! [[ "$ruling_ts" > "$label_event_ts" ]] 2>/dev/null; then
        orphans="${orphans}[$repo] ⏳ arbitrate belt — PR #${u}: ruling predates label event (homelab#1507). No label write.\n"
        continue
      fi
      # If the ruling has no blocked-on marker, it's ordinary-path — remove the label. The marker
      # is read through the SAME grammar as the suppression predicate (homelab#1566): one reader,
      # never a second regex.
      if [ -z "$(printf '%s' "$ruling_body" | jq -Rsr "$BLOCKED_ON_DEF"'blocked_on_kind' 2>/dev/null)" ]; then
        gh_label_rm "$slug" "$u" agent/arbitrate \
          && orphans="${orphans}[$repo] ✓ arbitrate ordinary-path: PR #${u} — removed agent/arbitrate (ruling returned to ordinary path, reflex will pick it)\n" \
          || orphans="${orphans}[$repo] ⚠ arbitrate ordinary-path label FAILED on PR #${u} — human check\n"
      fi
    done
    # <<<REPLAY:arbitrate-ordinary-path-belt<<<

    # fleet-fault un-latch (FU-069, homelab#1539; ISSUE side homelab#1714; vacuous CI leg
    # homelab#3048): when an item carries `agent/error` from a fleet fault, the cited cause issue is
    # CLOSED, and the item's CI leg is satisfied, remove the label and post one line. The CI leg is
    # satisfied either by GREEN CI at the item's PR head or by being VACUOUS — an item with no PR at
    # all has nothing that could be red (see the CI leg below). Rule #6 holds all unreadable
    # probes. Human-applied latches (no marker) and anomaly latches (STEP-0, verdict-count) are
    # untouched — those are human-first cases that stay human-first.
    #
    # ITEM-KIND-AGNOSTIC (homelab#1714). The latch is per-item, so its route out is per-item: a PR
    # and an ISSUE carrying `agent/error` are both latched items, and both carry the SAME marker —
    # the fleet reader's us-case writes it, this clause reads it (one grammar, one producer, one
    # reader; never a second regex). Before this, the clause read `prsjson` alone, so an issue-side
    # latch had no route out at all and the only exit was a human label write (#1692: labelled
    # 16:47Z, stripped by hand 18:15Z, re-latched 18:18Z, wedged ~4.5h).
    #
    # The CI leg reads the item's PR head: the PR itself for a PR, and for an issue the OPEN PR that
    # references it (the sibling-match rule the ci-red clause already uses — branch `issue-<n>-`,
    # else a body closing keyword, both boundary-anchored). An issue the open-PR list does NOT
    # reference has no CI to be red, so its CI leg is VACUOUS and the latch clears once the cause is
    # CLOSED (homelab#3048) — the un-latch comment says the leg was vacuous, never "CI is green".
    # "No referencing PR" is only a fact when the open-PR list was READ: an UNREADABLE list yields no
    # PR either, so it HOLDs (rule #6), as does an unreadable cause — never fail INTO a write.
    # The marker format: `<!-- fleet-fault cause=<owner/repo>#<n> prs=520,521,522,524 -->`
    # >>>REPLAY:fleet-fault-unlatch>>>
    ff_items="$(printf '%s' "$prsjson" | jq -r '.[]|(.labels|map(.name)) as $L|select($L|index("agent/error"))|"pr \(.number)"' 2>/dev/null || true)"
    ff_items="${ff_items}
$(printf '%s' "${openall:-[]}" | jq -r '.[]|(.labels|map(.name)) as $L|select($L|index("agent/error"))|"issue \(.number)"' 2>/dev/null || true)"
    while read -r ff_kind ff_n; do
      [ -n "$ff_kind" ] || continue
      # Fetch the item's comments (and, for a PR, its own CI rollup)
      if [ "$ff_kind" = "pr" ]; then
        pr_json_ff="$(gh pr view "$ff_n" --repo "$slug" --json comments,statusCheckRollup 2>/dev/null)" || pr_json_ff=''
      else
        pr_json_ff="$(gh issue view "$ff_n" --repo "$slug" --json comments 2>/dev/null)" || pr_json_ff=''
      fi
      if [ -z "$pr_json_ff" ]; then
        orphans="${orphans}[$repo] ⏳ fleet-fault un-latch probe HOLD — ${ff_kind} #${ff_n}: could not read item state (rule #6). No label write; next tick.\n"
        continue
      fi
      # Find the newest AGENT_ERROR: comment with fleet-fault marker
      ff_data="$(printf '%s' "$pr_json_ff" | jq -r '[.comments[]? | select((.body // "") | test("AGENT_ERROR:") and test("fleet-fault cause="))] | sort_by(.createdAt) | last | {body: (.body // ""), exists: true} // {exists: false}' 2>/dev/null || echo '{exists: false}')"
      if ! printf '%s' "$ff_data" | jq -e '.exists' >/dev/null 2>&1; then
        # No fleet-fault marker — this is a human-applied or anomaly latch, hold it
        continue
      fi
      # Extract cause repo and issue from fleet-fault marker
      cause_repo="$(printf '%s' "$ff_data" | jq -r '.body | match("fleet-fault cause=([^#]+)#([0-9]+)"; "g") | .captures[0].string' 2>/dev/null)" || cause_repo=''
      cause_issue="$(printf '%s' "$ff_data" | jq -r '.body | match("fleet-fault cause=([^#]+)#([0-9]+)"; "g") | .captures[1].string' 2>/dev/null)" || cause_issue=''
      if [ -z "$cause_repo" ] || [ -z "$cause_issue" ]; then
        # Marker format error — hold it
        continue
      fi
      # Check if the cause issue is CLOSED
      if ! cause_state="$(gh issue view "$cause_issue" --repo "$cause_repo" --json state 2>/dev/null | jq -r '.state' 2>/dev/null)"; then
        orphans="${orphans}[$repo] ⏳ fleet-fault un-latch probe HOLD — ${ff_kind} #${ff_n}: could not read cause issue ${cause_repo}#${cause_issue} (rule #6). No label write; next tick.\n"
        continue
      fi
      if [ "$cause_state" != "CLOSED" ]; then
        # Cause is still open — hold the latch
        continue
      fi
      # Check if CI is green at the item's PR head
      ff_vacuous=0
      if [ "$ff_kind" = "pr" ]; then
        ff_ci="$(printf '%s' "$pr_json_ff" | jq -r '[.statusCheckRollup[]? | select(.conclusion == "FAILURE" or .conclusion == "TIMED_OUT")] | length' 2>/dev/null)" || ff_ci=''
      else
        # The issue's PR head: the open PR that references it (sibling-match, boundary-anchored).
        ff_pr="$(printf '%s' "$prsjson" | jq -r --arg n "$ff_n" '[.[] | select((((.headRefName // "") | test("(^|[^0-9])issue-" + $n + "(-|$)")) or ((.body // "") | test("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#" + $n + "([^0-9]|$)"))))] | first | .number // ""' 2>/dev/null)" || ff_pr=''
        if [ -z "$ff_pr" ]; then
          # No referencing PR. An UNREADABLE open-PR list also gives no PR (the '[]' fallback above), so
          # only a READ list may vouch for "no PR": then there is no CI to be red and the leg is vacuous.
          if [ "${prsjson_fetch_rc:-1}" != 0 ]; then
            orphans="${orphans}[$repo] ⏳ fleet-fault un-latch probe HOLD — issue #${ff_n}: open-PR list unreadable, CI leg unverifiable (rule #6). No label write; next tick.\n"
            continue
          fi
          ff_vacuous=1
          ff_ci=0
        else
          ff_ci="$(gh pr view "$ff_pr" --repo "$slug" --json statusCheckRollup 2>/dev/null | jq -r '[.statusCheckRollup[]? | select(.conclusion == "FAILURE" or .conclusion == "TIMED_OUT")] | length' 2>/dev/null)" || ff_ci=''
        fi
      fi
      case "$ff_ci" in ''|*[!0-9]*)
        orphans="${orphans}[$repo] ⏳ fleet-fault un-latch probe HOLD — ${ff_kind} #${ff_n}: could not read CI state (rule #6). No label write; next tick.\n"
        continue
      ;;esac
      if [ "$ff_ci" -ne 0 ]; then
        # CI is still red — hold the latch
        continue
      fi
      # All conditions met: remove agent/error label and post a removal comment
      if [ "$ff_kind" = "pr" ]; then
        gh_label_rm "$slug" "$ff_n" agent/error \
          && gh pr comment "$ff_n" --repo "$slug" --body "un-latch (fleet-fault resolved, #1539): the cited fleet-fault cause (${cause_repo}#${cause_issue}) is now CLOSED and CI is green — \`agent/error\` cleared, dispatch re-enabled." >/dev/null 2>&1 \
          && orphans="${orphans}[$repo] ✓ fleet-fault un-latch: PR #${ff_n} — removed agent/error (cause ${cause_repo}#${cause_issue} resolved, ci green)\n" \
          || orphans="${orphans}[$repo] ⚠ fleet-fault un-latch FAILED on PR #${ff_n} — human check\n"
      else
        if [ "$ff_vacuous" = 1 ]; then
          ff_leg="no open PR references this issue, so the CI leg is vacuous"
          ff_tag="no PR, CI leg vacuous"
        else
          ff_leg="CI is green"
          ff_tag="ci green"
        fi
        gh_label_rm "$slug" "$ff_n" agent/error \
          && gh issue comment "$ff_n" --repo "$slug" --body "un-latch (fleet-fault resolved, #1539): the cited fleet-fault cause (${cause_repo}#${cause_issue}) is now CLOSED and ${ff_leg} — \`agent/error\` cleared, dispatch re-enabled." >/dev/null 2>&1 \
          && orphans="${orphans}[$repo] ✓ fleet-fault un-latch: issue #${ff_n} — removed agent/error (cause ${cause_repo}#${cause_issue} resolved, ${ff_tag})\n" \
          || orphans="${orphans}[$repo] ⚠ fleet-fault un-latch FAILED on issue #${ff_n} — human check\n"
      fi
    done <<< "$ff_items"
    # <<<REPLAY:fleet-fault-unlatch<<<

    # ci-red (FU-115 / MP-T12, CONTENT-BASED rewrite of the old ci-red-stale time-gate): an ARMED
    # red PR is invisible to the whole merge path (updater + reviewer both skip red). The OLD trigger
    # was "quiet > RED_STALE_HOURS(4h)" — a coarse LAST-ACTIVITY timer that a no-op fix round's OWN
    # run-stats comment reset, giving a 4h-spaced LIVELOCK with no exhaustion→escalation (the red
    # loop lacked the review loop's ROUNDS_MAX→arbitrate). NOW keyed on CONTENT + a cap, symmetric
    # with the review path (MP-T11), and woken near-instant by the exporter's red edge (github-exporter
    # maybe_dispatch_cired → /coordinate) instead of only the poll. Per red PR we read the fix-round
    # history from the durable run-stats evidence in EITHER channel (`stats_ts`, §ROUND EVIDENCE,
    # TWO CHANNELS) plus `headRefOid` (NOT from `🔴 ci-red round` markers — those were a design
    # that never shipped; stale prose caught by the #198 ride):
    #   attempts==0                    → DISPATCH (first red)
    #   attempts>=RED_ROUNDS_MAX(5)     → ARBITRATE (exhausted — MP-T11 tie-break). The count is
    #                                    keyed on the ISSUE, summed across every PR that references
    #                                    it (homelab#156) — per-PR is only the fast path, because
    #                                    close-and-re-PR would otherwise hand out a fresh budget.
    #   head8 != last dispatched head  → DISPATCH (a round pushed new-but-still-red content; re-attempt)
    #   else (same head, round done)   → ARBITRATE (NO-OP round: the worker produced nothing → escalate,
    #                                    never re-dispatch the same input — this is the anti-livelock)
    # Guarded probe: statusCheckRollup needs checks:read; a 403/bad read SKIPS loudly (rule #6). Held
    # while a worker Runs (the fix round owns it). Dispatch cap 2/repo/scan; arbitrate is uncapped
    # (labeling is cheap + idempotent).
    # `body` rides this list for the FU-146 per-item hold below — without it the hold's issue-link
    # capture is always empty and the hold silently never fires (fail-safe, but useless).
    red_probe="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,labels,author,autoMergeRequest,headRefOid,headRefName,statusCheckRollup,body 2>/dev/null)" || red_probe=''
    if [ -n "$red_probe" ] && jq -e . >/dev/null 2>&1 <<<"${red_probe:-null}"; then
      # MANDATE check (homelab#88, sleep-tracking#113 livelock 2026-08-03): red CI on a PR the
      # loop did NOT author is the author's to fix — the scan kept dispatching sessions at a
      # human's armed+red PR every tick until the coordinator breaker-labeled it. Same author
      # predicate as the changes-requested clause; out-of-mandate armed+red stays VISIBLE as a
      # report-only line (a human wants to know their armed PR is stuck red), never a unit.
      red_foreign="$(printf '%s' "$red_probe" | jq -r --arg wa "${WORKER_AUTHOR:-app/homelab-agents-1234}" '
          .[]|select(.author.login != $wa)
          | select(.autoMergeRequest != null)
          | select([.statusCheckRollup[]? | select(.conclusion == "FAILURE" or .conclusion == "TIMED_OUT")] | length > 0)
          | "  PR #\(.number) (author \(.author.login))"')"
      [ -n "$red_foreign" ] && orphans="${orphans}[$repo] ⚠ armed+red but NOT loop-authored (mandate: author fixes; no dispatch):\n${red_foreign}\n"
      # >>>REPLAY:ci-red-select>>>
      red_n=0
      for u in $(printf '%s' "$red_probe" | jq -r --arg wa "${WORKER_AUTHOR:-app/homelab-agents-1234}" '
          .[]|(.labels|map(.name)) as $L
          | select(.author.login == $wa)
          | select((($L|index("agent/error"))|not) and (($L|index("agent/arbitrate"))|not)
                   and (($L|index("major"))|not) and (($L|index("major/awaiting-human"))|not))
          | select(.autoMergeRequest != null)
          | select([.statusCheckRollup[]? | select(.conclusion == "FAILURE" or .conclusion == "TIMED_OUT")] | length > 0)
          | .number'); do
        # FU-146 PER-ITEM hold, ported here 2026-08-07 — the THIRD clause to need it (main scan
        # path `fc606e2`, doorbell fast path `277a73f`, now this one). The comment above claims
        # "Held while a worker Runs (the fix round owns it)", but `wip_busy` is the PROJECT-wide
        # cap: at ADR-097's REPO_MAX_WIP=3 it stays empty while ONE worker rides, so the clause
        # re-emitted the same unit every tick. Live 2026-08-07: tick `q66s7` dispatched pr-50 at
        # wip 2 while `agent-circles-issue-19-r3` had ridden 6 minutes, and each session correctly
        # exited clean — waste, on a subscription the loop needs for real dispatch.
        # Same predicate and fail-safes as the other two: no issue link or no pod probe → falls
        # through unchanged (can only ADD holds), and the hold needs a LIVE pod so it self-releases.
        red_issue="$(printf '%s' "$red_probe" | jq -r --argjson n "$u" '.[]|select(.number==$n)|(.body // "")
            | (capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i) // ""' 2>/dev/null)" || red_issue=""
        # <<<REPLAY:ci-red-select<<<
        if [ -n "$red_issue" ] && [ -n "$WIPPODS_JSON" ] \
           && printf '%s' "${WIPPODS_JSON:-null}" | jq -e --arg pat "issue-${red_issue}-" \
                '[.items[]? | select((.metadata.name // "") | contains($pat))] | length > 0' >/dev/null 2>&1; then
          orphans="${orphans}[$repo] ⏳ ci-red held — a worker is already riding issue #${red_issue} (FU-146 per-item):\n  PR #${u}\n"
          continue
        fi
        # FU-146 session-currency (the #153 storm, leg (a) for the ci-red lane): same self-releasing shape.
        if sess_holds "issue-${red_issue}"; then
          orphans="${orphans}[$repo] ⏳ ci-red held (item session in flight) — a coordinator session is riding issue #${red_issue} (FU-146):\n  PR #${u}\n"
          continue
        fi
        # BLOCKED-SOURCE hold (2026-08-07) — same as the changes-requested clause's, same
        # fail-safes; this clause is where the churn was actually measured (circles PR#58).
        if [ -n "$red_issue" ] \
           && printf '%s' "${openall:-null}" | jq -e --argjson n "$red_issue" \
                '[.[] | select(.number == $n) | .labels[].name] | index("agent/blocked") != null' >/dev/null 2>&1; then
          orphans="${orphans}[$repo] ⏳ ci-red held — source issue #${red_issue} is agent/blocked (human-gated):\n  PR #${u}\n"
          continue
        fi
        if [ -n "$wip_busy" ]; then
          orphans="${orphans}[$repo] ⏳ ci-red held (project WIP at ${REPO_MAX_WIP} in ${repo}):\n  PR #${u}\n"
          continue
        fi
        # >>>REPLAY:assembly-ci-red>>>
        head8="$(printf '%s' "$red_probe" | jq -r --argjson n "$u" '.[]|select(.number==$n)|.headRefOid[0:8]')"
        u_head="$(printf '%s' "$red_probe" | jq -r --argjson n "$u" '.[]|select(.number==$n)|.headRefName // ""')"
        # ASSEMBLY PR, settled red, MACHINE-MERGED paths → a goal-checkpoint ride (trigger=assembly-ci-red).
        # The exclusion below is right that no fix round can push to a protected goal/** head, but its
        # report line assumes a reader. An assembly whose paths carry a codeowner has one: it blocks on
        # the human, who sees the red (and some operator-path assemblies are red by design — pin-only
        # lint, ADR-100). An assembly whose every changed path classifies `machine-merge` has none: the
        # merge waits on a green check and nothing else, so a red one sits with no ride and no human.
        # That class takes the route the report line names — a NEW child on the goal — through the
        # machinery `assembly-cr` already rides: the same goal-checkpoint unit, the same dispatch-time
        # `state-fp:` marker on the PR, the same Goal resolution (trailer, else the themed `Fixes`).
        #   lane      — the PR's changed files through `classify_touches_repo` (agents/footprint.sh, the
        #               ONE lane classifier; it anchors CODEOWNERS to this checkout, which is why the
        #               trigger is scoped to GUARDED_REPO like the operator-lane hold). No path list here.
        #   settled   — `pr_rollup_settling` holds while any check is in flight, so a re-run buys no ride
        #               on the way in; the fingerprint is only ever judged against a settled rollup.
        #   one ride  — STATE_FP_JQ_ASSEMBLY_RED: head sha + the settled-red check-runs (this clause's
        #               own red predicate) with each one's startedAt. Same red, next tick → DEBOUNCED.
        # Everything that is not a positive match falls through to the report line unchanged: another
        # repo, a codeowner path, unreadable files, an unreadable probe, no resolvable Goal.
        if [[ "$u_head" == goal/* ]] && [ "$repo" = "${GUARDED_REPO:-}" ]; then
          ar_files="$(gh api "repos/${slug}/pulls/${u}/files" --paginate 2>/dev/null)" || ar_files=''
          ar_touches="$(printf '%s' "$ar_files" | jq -rs 'add // [] | [ .[] | .filename // empty ] | join(",")' 2>/dev/null)" || ar_touches=''
          ar_lane=""
          [ -z "$ar_touches" ] || ar_lane="$(classify_touches_repo "$slug" "$ar_touches")" || ar_lane=""
          # Goal: the line-anchored `Assembly-for: #<n>` trailer, else the themed shape's `Fixes #<level-2>`
          # walked to its goal ancestor (homelab#1229) — the two forms the assembly-cr trigger routes on.
          ar_goal=""
          if [ "$ar_lane" = "machine-merge" ]; then
            ar_body="$(printf '%s' "$red_probe" | jq -r --argjson n "$u" '.[]|select(.number==$n)|(.body // "")' 2>/dev/null)" || ar_body=""
            ar_goal="$(printf '%s' "$ar_body" | jq -Rrs 'capture("(?mi)^[ \\t]*assembly-for:[ \\t]*#(?<g>[0-9]+)\\b")|.g' 2>/dev/null)" || ar_goal=""
            case "$ar_goal" in ''|*[!0-9]*)
              ar_goal=""
              case "$red_issue" in ''|*[!0-9]*) : ;; *)
                command -v goal_resolve_ancestor >/dev/null 2>&1 || . "${HERE}/goal-budget.sh"
                goal_resolve_ancestor "$slug" "$red_issue"
                ar_goal="${GB_GOAL:-}"
              ;; esac
            ;; esac
          fi
          if [ -n "$ar_goal" ]; then
            ar_json="$(gh pr view "$u" --repo "$slug" --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits 2>/dev/null)" || ar_json=''
            ar_pending="$(pr_rollup_settling "$ar_json")"
            if [ "$ar_pending" -gt 0 ]; then
              orphans="${orphans}[$repo] ⏳ ASSEMBLY PR #${u} ci-red SETTLING — ${ar_pending} check(s) still in flight on the head (<${UM_SETTLE_S:-1800}s); the goal-checkpoint for goal #${ar_goal} reads a settled rollup, next tick (trigger=assembly-ci-red)\n"
              continue
            fi
            arfp="$(pr_state_fp_pair "$slug" "$u" assembly-ci-red "$ar_json")"; arfp_prev="${arfp#*|}"; arfp_cur="${arfp%%|*}"
            if [ -n "$arfp_cur" ] && [ "$arfp_cur" = "$arfp_prev" ]; then
              orphans="${orphans}[$repo] ⏳ ASSEMBLY PR #${u} ci-red DEBOUNCED — the same settled red since the last goal-checkpoint emit for goal #${ar_goal} (\`state-fp:assembly-ci-red:${arfp_cur}\`). That ride owns it (a fix child on the goal, or a re-run of an environmental red); a new head or a check settling red again re-arms the trigger.\n"
              continue
            fi
            if [ -n "$arfp_cur" ]; then
              echo "  [$repo] ASSEMBLY PR #${u} has a settled ci-red on machine-merged paths — emitting goal-checkpoint for goal #${ar_goal} (trigger=assembly-ci-red)"
              units="${units}goal-checkpoint|${repo}|issue-${ar_goal}\n"
              item_class_push "$repo" "issue-${ar_goal}" "container" "machine" "${default_branch:-}"
              # The marker gates on CONFIRMED selection, not emission (the `assembly_cr_prs` shape).
              assembly_red_prs="${assembly_red_prs:-} ${repo}:issue-${ar_goal}:${u}"
              continue
            fi
          fi
        fi
        # <<<REPLAY:assembly-ci-red<<<
        # >>>REPLAY:ci-red-goal-head-exclusion>>>
        # FU-143: an ASSEMBLY PR (head goal/**) with ci-red is EXCLUDED — a fix round
        # pushes to the PR head, and the head IS the protected goal/** integration branch
        # (the push would be refused; the mandate is a NEW child on the goal — coordinator
        # README goal-checkpoint play). Report-only line below so it never rots silently.
        if [[ "$u_head" == goal/* ]]; then
          orphans="${orphans}[$repo] ⚠ ASSEMBLY PR #${u} has ci-red (FU-143) — route as a NEW child on the goal; a fix round cannot push to the protected goal/** head\n"
          continue
        fi
        # <<<REPLAY:ci-red-goal-head-exclusion<<<
        # >>>REPLAY:ci-red-fleet-hold>>>
        # FLEET-CLASS HOLD (Goal #1906 acceptance 2, homelab#1909): a red the PR did not cause is
        # ONE fleet fact, read BEFORE the attempt counter. Retro r5 opus F2 measured the cost of
        # treating every armed red PR as its own fault: one master-origin red (#1565,
        # `ci/OpenTofu formatting`) drew the identical `ARBITRATE (ci-red, FU-115) … cap 3`
        # escalation on PR#1545/#1541/#1540 within 19 s, then a corrective ride each ("the red is
        # not this PR's"), and the whole sequence repeated two days later — 11 arbitrate rides on
        # 3 PRs from 2 reds, ~50 h × 3 PRs of held wall. The brief's "one fleet fault, not N
        # parks" play was PROSE a session executed only if it happened to see both PRs; this makes
        # it a deterministic HOLD.
        #
        # The identifier is the check-run's job + step name (`<job>/<step>` — the §ci-cause grammar
        # and the fleet-fault rule's stable identifier), NEVER a log excerpt: shas, timestamps and
        # paths make two instances of one fault look like two faults, and a false match freezes a
        # PR human-first whose red really is its own code.
        #
        # Two arms, each independently fail-open (rule #6: a hold is a WRITE on the loop's
        # throughput, so an unreadable probe HOLDS NOTHING and falls through to today's behaviour):
        #   master-red  — master's newest `ci` run fails the SAME <job>/<step> as this PR's red.
        #   fleet-class — a line-anchored `ci-cause: <job>/<step> class=infra|environment …` marker
        #                 naming the SAME <job>/<step> was posted on ANOTHER open PR of this repo
        #                 inside 24 h. Only `class=` is read; `basis=` is DATA and stays unread
        #                 (#1280 — no basis-keyed branching anywhere).
        # On a hit: NO unit, NO `state-fp:` marker, NO attempt counted — one report line naming the
        # fault and the arm, plus a `who=machine` board row. Release is LEVEL-TRIGGERED: the next
        # pass re-evaluates (master green / the 24 h window lapses → the ordinary ci-red flow
        # resumes), so nothing has to be un-done.
        #
        # This REMOVES the per-PR re-diagnosis of a shared red (11 arbitrate rides → 0 for the r5
        # instance) and the N-way `agent/blocked` park that the stale-label belt then inherits.
        #
        # The `<job>/<step>` reader: the first failed job's first failed step. BOTH halves are
        # required — a job name alone is not the fleet-fault rule's stable identifier, and a
        # job-only match would hold a PR whose red is a different step of the same job.
        # The identifier is VERBATIM, spaces included — the §ci-cause grammar writes it that way
        # (agents/coordinator/README.md §ci-cause; agents/ledger.py's CI_CAUSE_RE captures up to
        # ` class=`, homelab#1775): a real step name carries spaces (`OpenTofu formatting
        # (fmt -check, all roots)`), and a marker copies it straight from `gh run view --json jobs`.
        # Both sides of every comparison collapse whitespace runs to ONE space (this reader and the
        # marker capture below) — a marker differing from the run only in spacing names the same
        # fault; any real name, which has no runs, reads back verbatim.
        CI_FAILED_JOB_STEP_JQ='[ .jobs[]? | select((.conclusion // "") == "failure")
          | . as $j
          | ([ $j.steps[]? | select((.conclusion // "") == "failure") | .name ][0] // "") as $s
          | select($s != "") | "\($j.name)/\($s)" | gsub("\\s+"; " ") ][0] // ""'
        # The PR's own red identifier: the newest FAILED `ci` run on the PR head, its first failed
        # job's first failed step. `--status failure` (not `--limit 1` alone) is the homelab#1440
        # lesson — the newest run on a branch can be a skipped/success workflow while an older one
        # is the red. No failed step → no identifier → no hold (fail-open).
        ci_red_js=""
        if ci_red_run="$(gh run list --repo "$slug" --branch "$u_head" --workflow ci --status failure --limit 1 --json databaseId 2>/dev/null)"; then
          ci_red_run_id="$(printf '%s' "$ci_red_run" | jq -r '.[0].databaseId // ""' 2>/dev/null)" || ci_red_run_id=""
          if [ -n "$ci_red_run_id" ] \
             && ci_red_jobs="$(gh run view "$ci_red_run_id" --repo "$slug" --json jobs 2>/dev/null)"; then
            ci_red_js="$(printf '%s' "$ci_red_jobs" | jq -r "$CI_FAILED_JOB_STEP_JQ" 2>/dev/null)" || ci_red_js=""
          fi
        fi
        ci_hold_arm=""
        if [ -n "$ci_red_js" ]; then
          # master-red arm — ONE probe per repo per scan: the fault is repo-level, not per-PR.
          # Keyed on `$slug`, not a bare flag: this clause sits inside the per-repo loop, so a
          # flag would hand repo B the probe repo A took.
          if [ "${ci_master_probed_for:-}" != "$slug" ]; then
            ci_master_probed_for="$slug"; ci_master_js=""
            if ci_master_run="$(gh run list --repo "$slug" --branch "${default_branch:-master}" --workflow ci --limit 1 --json databaseId,conclusion 2>/dev/null)"; then
              if [ "$(printf '%s' "$ci_master_run" | jq -r '.[0].conclusion // ""' 2>/dev/null)" = "failure" ]; then
                ci_master_run_id="$(printf '%s' "$ci_master_run" | jq -r '.[0].databaseId // ""' 2>/dev/null)" || ci_master_run_id=""
                if [ -n "$ci_master_run_id" ] \
                   && ci_master_jobs="$(gh run view "$ci_master_run_id" --repo "$slug" --json jobs 2>/dev/null)"; then
                  ci_master_js="$(printf '%s' "$ci_master_jobs" | jq -r "$CI_FAILED_JOB_STEP_JQ" 2>/dev/null)" || ci_master_js=""
                fi
              fi
            fi
          fi
          if [ -n "${ci_master_js:-}" ] && [ "$ci_master_js" = "$ci_red_js" ]; then
            ci_hold_arm="master-red"
          else
            # fleet-class arm — a sibling open PR's ci-cause marker naming the same <job>/<step>.
            # ONE read per repo per scan (the sibling set is repo-level); the match is per-PR
            # because the identifier is.
            if [ "${ci_fleet_probed_for:-}" != "$slug" ]; then
              ci_fleet_probed_for="$slug"
              ci_fleet_probe="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json number,comments 2>/dev/null)" || ci_fleet_probe=""
            fi
            if [ -n "${ci_fleet_probe:-}" ]; then
              ci_hold_cutoff="${CI_HOLD_CUTOFF:-$(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%SZ)}"
              # `select(test(...))` BEFORE `capture`: a `ci-cause:` line that does not carry the
              # full grammar (the arbitrate lane's `ci-cause: policy-ambiguity` shape is live in
              # the tree) must be IGNORED, never allowed to abort the expression — one malformed
              # sibling marker would otherwise silently disable the arm for every other sibling.
              # The filter states that explicitly rather than resting on `capture`'s no-match
              # behaviour, which is a jq-version detail (devbox pins jq `latest`).
              # The shape is the ledger's reader (CI_CAUSE_RE, homelab#1775): `<job>/<step>` is
              # captured non-greedy up to ` class=`, and a `basis=` field must follow — so a step
              # name containing spaces parses, and one containing the text ` class=` cannot drag
              # the capture to a later field.
              ci_fleet_hit="$(printf '%s' "$ci_fleet_probe" | jq -r --arg js "$ci_red_js" --argjson self "$u" --arg cutoff "$ci_hold_cutoff" '
                [ .[] | select(.number != $self)
                  | (.comments // [])[]
                  | select((.createdAt // "") > $cutoff)
                  | [ (.body // "") | split("\n")[] | select(startswith("ci-cause:")) ][0] // empty
                  | select(test("^ci-cause: .+? class=\\S+ basis=\\S+"))
                  | capture("^ci-cause: (?<js>.+?) class=(?<cls>\\S+) basis=\\S+")
                  | select(.cls == "infra" or .cls == "environment")
                  | (.js | gsub("\\s+"; " ")) as $mjs
                  | select($mjs == $js)
                  | $mjs ][0] // ""' 2>/dev/null)" || ci_fleet_hit=""
              [ -n "$ci_fleet_hit" ] && ci_hold_arm="fleet-class"
            fi
          fi
        fi
        if [ -n "$ci_hold_arm" ]; then
          orphans="${orphans}[$repo] ⏳ ci-red HELD (${ci_hold_arm}) — PR #${u}: ${ci_red_js}\n"
          item_class_push "$repo" "pr-${u}" "ci-red-held" "machine"
          continue
        fi
        # <<<REPLAY:ci-red-fleet-hold<<<
        # attempts = durable count of completed fix rounds on THIS PR — the fast path under the
        # issue-keyed ceiling below, and still what the no-op detector needs. Restart-safe: it reads
        # GitHub, never launcher memory. Bounds the loop: a no-op round costs at most
        # RED_ROUNDS_MAX attempts before it escalates, never the old infinite 4h-spaced livelock.
        # (Immediate no-op detection — same head across a completed round → arbitrate NOW — is the
        # FU-115(b) refinement below; the cap is the v1 bound.)
        # ⚠ `stats_ts` — NOT a comment count. One round stopped meaning one comment when ADR-103
        # moved the table onto the check-run + the appended summary line; the def at the top of this
        # file reads both channels, and every round-counting site in here goes through it. See the
        # §ROUND EVIDENCE, TWO CHANNELS block.
        # >>>REPLAY:ci-red-rounds>>>
        round_probe="$(gh pr view "$u" --repo "$slug" --json comments,commits 2>/dev/null)" || round_probe=''
        attempts="$(printf '%s' "$round_probe" | jq -r "${STATS_TS_DEF}"'stats_ts | length' 2>/dev/null)" || attempts=0
        case "$attempts" in ''|*[!0-9]*) attempts=0;; esac
        # FU-115(b) immediate no-op detection (built 2026-08-02, marker-free): if the NEWEST
        # stats comment post-dates the newest NON-MERGE commit, the last completed round pushed
        # nothing — same head, still red → arbitrate NOW instead of burning the remaining cap.
        # Merge commits excluded (the updater's BEHIND merges are not round output — the
        # nine-review-loop lesson). ISO-8601 strings compare correctly as strings.
        noop_round=""
        if [ "$attempts" -ge 1 ]; then
          round_probe="$(arb_trust_enrich "$slug" "$u" "$round_probe")"
          noop_round="$(printf '%s' "$round_probe" | jq -r "$NOOP_ROUND_JQ" 2>/dev/null)" || noop_round=""
        fi
        RED_MAX="${RED_ROUNDS_MAX:-5}"   # 3→5 with the logic-round cap (ADR-127, 2026-09-11)
        # ISSUE-KEYED ROUNDS CEILING (homelab#156, FU-154). `attempts` above is PER-PR, and PR
        # identity is not the unit of the work: close-and-re-PR is a DESIGNED play as of 2026-08-08
        # (#210 re-landed as #221, #214 closed and its issue re-queued, #209 superseded by #218-v2),
        # so every re-creation handed the loop a fresh RED_MAX budget — circles#19 burned five rounds
        # across PR#50 (2) + a fresh #51 (1) plus earlier ones and never hit the cap. The ISSUE is the
        # stable key: sum the SAME run-stats evidence across every PR in this repo whose branch or
        # body references that issue id. Per-PR stays the FAST PATH (no extra API call when it already
        # trips); the issue-keyed sum is the CEILING and can only RAISE the count, never lower it.
        # FAIL-OPEN, matching this clause's guarded-probe posture: an unreadable list warns and leaves
        # the per-PR count standing — the window is the newest 100 PRs, so a miss only UNDER-counts.
        # ⚠ The sibling-match rule (branch `issue-<n>-`, else body closing keyword `#<n>`, both boundary-anchored) is
        # duplicated in review-reflex.sh's issue-keyed verdict ceiling. Change both or neither.
        # The key falls back to the fix/issue-<n>- branch convention when the body carries no closing
        # keyword; `red_issue` above stays body-only on purpose (it gates the per-item holds).
        red_key="$red_issue"
        if [ -z "$red_key" ]; then
          red_key="$(printf '%s' "$u_head" | sed -n 's/.*issue-\([0-9][0-9]*\)\(-.*\)\{0,1\}$/\1/p')"
        fi
        red_rounds="$attempts"; red_rounds_key="PR #${u}"
        if [ "$attempts" -lt "$RED_MAX" ] && [ -n "$red_key" ]; then
          if red_sib="$(gh pr list --repo "$slug" --state all --limit 100 \
                          --json number,headRefName,body,comments 2>/dev/null)"; then
            red_sum="$(printf '%s' "$red_sib" | jq -r --arg n "$red_key" "${STATS_TS_DEF}"'
              def refs($n): ((.headRefName // "") | test("(^|[^0-9])issue-" + $n + "(-|$)"))
                            or ((.body // "") | test("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#" + $n + "([^0-9]|$)"));
              [ .[] | select(refs($n)) ]
              | "\(length) \([ .[] | stats_ts[] ] | length)"
            ' 2>/dev/null)" || red_sum=""
            read -r red_sib_prs red_sib_n <<<"${red_sum:-}"
            case "${red_sib_n:-}" in ''|*[!0-9]*) red_sib_n=""; echo "  [$repo] WARN: issue-keyed round sum unreadable for issue #${red_key} — per-PR count stands for PR #${u}" >&2;; esac
            if [ -n "$red_sib_n" ] && [ "$red_sib_n" -gt "$red_rounds" ]; then
              red_rounds="$red_sib_n"; red_rounds_key="issue #${red_key} (${red_sib_prs} PRs)"
            fi
          else
            echo "  [$repo] WARN: issue-keyed round probe FAILED (gh pr list --state all) — per-PR count stands for PR #${u}" >&2
          fi
        fi
        # <<<REPLAY:ci-red-rounds<<<
        # >>>REPLAY:ci-red-stale-sha>>>
        # FU-1529 sub-defect 1: before applying agent/arbitrate, verify the red conclusion's
        # sha matches the current head (not a stale sha from a previous commit).
        # Computed only for cases where ARBITRATE might be applied (noop_round OR red_rounds >= MAX).
        ci_red_should_arbitrate=1
        # The reason a hold fired, for the report line the noop/exhausted branches emit. Unset =
        # the FU-1529 stale-sha default (their `${ci_red_hold_reason:-…}` fallback); the
        # human-ruling hold below overrides it.
        ci_red_hold_reason=""
        if [ -n "$noop_round" ] || [ "$red_rounds" -ge "$RED_MAX" ]; then
          # Sub-defect 1: verify red conclusion's sha matches current head. Query per-sha check runs.
          pr_head_oid="$(printf '%s' "$red_probe" | jq -r --argjson n "$u" '.[]|select(.number==$n)|.headRefOid // ""' 2>/dev/null)" || pr_head_oid=""
          if [ -n "$pr_head_oid" ]; then
            red_check_status="$(gh api repos/"${slug}"/commits/"${pr_head_oid}"/check-runs \
                --jq '[.check_runs[]? | select(.status == "completed") | select((.conclusion // "") | ascii_downcase | . == "failure" or . == "timed_out")] | length > 0' \
                2>/dev/null)" || red_check_status=""
            case "$red_check_status" in
              true) :;; # Red conclusion matches current head, proceed to arbitrate check
              *)    ci_red_should_arbitrate=0;; # No completed red run on current head, don't escalate
            esac
          else
            ci_red_should_arbitrate=0 # Can't verify sha, fail-safe to not escalate
          fi
          # HUMAN-RULING HOLD (homelab#1544, MP-T13 sub-defect 2). A non-loop actor removing
          # agent/arbitrate is a RULING, and without a representation in the state machine the next
          # tick re-derives the escalation from scratch. Hold escalation while no commit on the PR
          # is newer than that removal; release as soon as new work lands (the self-releasing key —
          # a permanent hold would be the terminal-sink shape #1529 was filed about). The actor
          # filter excludes the loop's own churn by `.actor.type == "Bot"` (verified live: the
          # issue-events endpoint populates it for App actors) AND by normalized login, because the
          # events endpoint reports the bare `homelab-agents-1234[bot]`, not `gh pr list`'s
          # `app/`-prefixed form. `--paginate` is mandatory: the endpoint is oldest-first and pages
          # at 30, so the newest label events on a long-lived PR are not on page 1.
          # Fail-safe: an unreadable events probe HOLDS with a report line and writes no label
          # (rule #6 — never fail into a write).
          if [ "$ci_red_should_arbitrate" = 1 ]; then
            cr_events="$(gh api --paginate repos/"${slug}"/issues/"${u}"/events 2>/dev/null)" || cr_events=''
            if [ -z "$cr_events" ] || ! printf '%s' "$cr_events" | jq -e 'type == "array"' >/dev/null 2>&1; then
              ci_red_should_arbitrate=0
              ci_red_hold_reason="could not read PR events (homelab#1544 human-ruling hold, rule #6)"
            else
              cr_wa="${WORKER_AUTHOR:-app/homelab-agents-1234}"; cr_wa="${cr_wa#app/}"; cr_wa="${cr_wa%\[bot\]}"
              cr_removal_ts="$(printf '%s' "$cr_events" | jq -r --arg wa "$cr_wa" '
                [ .[] | select(.event == "unlabeled" and (.label.name // "") == "agent/arbitrate")
                      | select((.actor.type // "") != "Bot")
                      | select(((.actor.login // "") | sub("^app/"; "") | sub("\\[bot\\]$"; "")) != $wa)
                      | .created_at ] | max // ""' 2>/dev/null)" || cr_removal_ts=''
              if [ -n "$cr_removal_ts" ]; then
                cr_commits="$(gh pr view "$u" --repo "$slug" --json commits 2>/dev/null)" || cr_commits=''
                cr_newest_commit="$(printf '%s' "$cr_commits" | jq -r '[.commits[]?.committedDate] | max // ""' 2>/dev/null)" || cr_newest_commit=''
                if [ -z "$cr_newest_commit" ]; then
                  ci_red_should_arbitrate=0
                  ci_red_hold_reason="could not read PR commits (homelab#1544 human-ruling hold, rule #6)"
                elif [[ "$cr_newest_commit" > "$cr_removal_ts" ]] 2>/dev/null; then
                  : # new work since the ruling — the hold self-releases, escalate
                else
                  ci_red_should_arbitrate=0
                  ci_red_hold_reason="a human removed agent/arbitrate at ${cr_removal_ts} and no commit is newer (homelab#1544 human-ruling hold)"
                fi
              fi
            fi
          fi
        fi
        # <<<REPLAY:ci-red-stale-sha<<<
        # >>>REPLAY:ci-red-arbitrate-belt>>>
        # FU-115 dispatch-gate belt (homelab#1627): the rounds-exhausted escalation fires on
        # (rounds >= cap AND red now) without asking whether the red is the PR's round to spend.
        # Two questions the state already answers, both FAIL-OPEN (an unreadable probe proceeds
        # to escalate — the belt can only ADD a skip, never suppress a real red on a bad read,
        # rule #6):
        #   (1) FOOTPRINT — is the failing job/step inside the PR's declared `Touches:` footprint?
        #       A red inherited from master in a file the PR does not touch is not the PR's round.
        #   (2) GREEN+APPROVED HEAD — does the red postdate a head that was green and approved?
        #       A converged, approved PR is not re-escalated by a later, unrelated red.
        # The footprint read is the ONE parser (`ib_get Touches`, ADR-122 (3)) and the ONE
        # intersection predicate (`fp_conflict_strict`, agents/footprint.sh) — no second regex
        # here. STRICT, not the exempting `fp_conflict`: that variant strips the ADR-097
        # replay-exempt classes from BOTH lists, so an annotation on `agents/replay/**` (the usual
        # ci red in this lane) became an empty list, read "no conflict", and HELD a red that IS in
        # the footprint. The exemption exists for dispatch disjointness, not for this question.
        ci_red_belt_skip=0
        ci_red_belt_reason=""
        if [ "$ci_red_should_arbitrate" = 1 ]; then
          # (2) green + approved head: the head was approved as-is and the red came after it.
          belt_pr="$(gh pr view "$u" --repo "$slug" \
              --json reviewDecision,reviews,commits,statusCheckRollup 2>/dev/null)" || belt_pr=''
          if [ -n "$belt_pr" ] && jq -e . >/dev/null 2>&1 <<<"$belt_pr"; then
            belt_appr="$(printf '%s' "$belt_pr" | jq -r '
              select((.reviewDecision // "") == "APPROVED")
              | ([.reviews[]? | select((.state // "") == "APPROVED") | (.submittedAt // "")] | max // "") as $a
              | ([.commits[]? | select(((.messageHeadline // "") | startswith("Merge ")) | not) | (.committedDate // "")] | max // "") as $p
              | select($a != "" and $p != "" and $a > $p) | $a')" || belt_appr=""
            if [ -n "$belt_appr" ]; then
              belt_red_ts="$(printf '%s' "$belt_pr" | jq -r '[.statusCheckRollup[]? | select((.conclusion // "") == "FAILURE" or (.conclusion // "") == "TIMED_OUT") | (.completedAt // "")] | max // ""')" || belt_red_ts=""
              if [ -n "$belt_red_ts" ] && [ "$belt_red_ts" \> "$belt_appr" ]; then
                ci_red_belt_skip=1
                ci_red_belt_reason="red ${belt_red_ts} postdates a green+approved head (approved ${belt_appr})"
              fi
            fi
          fi
          # (1) footprint: the failing check's annotated paths vs the issue's declared Touches.
          if [ "$ci_red_belt_skip" = 0 ] && [ -n "$red_issue" ]; then
            belt_body="$(gh issue view "$red_issue" --repo "$slug" --json body --jq .body 2>/dev/null)" || belt_body=''
            if [ -n "$belt_body" ]; then
              belt_touches="$(ib_get Touches "${slug}#${red_issue}" "$belt_body")" || belt_touches=""
              if [ -n "$belt_touches" ] && [ "$belt_touches" != "*" ]; then
                belt_ids="$(gh api repos/"${slug}"/commits/"${pr_head_oid}"/check-runs \
                    --jq '[.check_runs[]? | select(.status == "completed") | select((.conclusion // "") | ascii_downcase | . == "failure" or . == "timed_out") | .id] | .[]' 2>/dev/null)" || belt_ids=''
                belt_paths=""
                for _bid in $belt_ids; do
                  _bp="$(gh api repos/"${slug}"/check-runs/"${_bid}"/annotations \
                      --jq '[.[]? | (.path // "")] | .[]' 2>/dev/null)" || _bp=""
                  # Only FILE-LEVEL annotations are evidence. GitHub Actions attaches a generic
                  # failure annotation to every failed job (`Process completed with exit code 1`,
                  # `path: .github`) and the API also returns empty paths; neither names a file,
                  # so neither says which file failed. Counting them made `belt_paths` non-empty
                  # on nearly every red, `belt_in` 0, and the belt HELD a real in-footprint red —
                  # the fail-open contract inverted. Dropping them is what makes the "no evidence
                  # ⇒ fail open" branch below reachable.
                  #
                  # A path the PR does NOT change is deliberately KEPT: that IS the belt's signal
                  # (a red inherited from master in a file the PR does not touch is not the PR's
                  # round — the origin, PR#1543). Filtering on the PR's changed files would drop
                  # exactly that annotation and turn the hold into a fail-open escalate, so the
                  # test below stays the declared-`Touches:` intersection.
                  while IFS= read -r _bpp; do
                    case "$_bpp" in ''|.github) continue ;; esac
                    belt_paths="${belt_paths}${_bpp}
"
                  done <<EOF_BELT_ANN
$_bp
EOF_BELT_ANN
                done
                if [ -n "$belt_paths" ]; then
                  belt_in=0
                  while IFS= read -r _bp; do
                    [ -n "$_bp" ] || continue
                    if fp_conflict_strict "$belt_touches" "$_bp"; then belt_in=1; break; fi
                  done <<EOF_BELT
$belt_paths
EOF_BELT
                  if [ "$belt_in" = 0 ]; then
                    ci_red_belt_skip=1
                    ci_red_belt_reason="failing paths outside the declared Touches footprint (${belt_touches})"
                  fi
                fi
              fi
            fi
          fi
        fi
        # <<<REPLAY:ci-red-arbitrate-belt<<<
        # >>>REPLAY:ci-red-arbitrate>>>
        if [ -n "$noop_round" ]; then
          # homelab#1910: inside every gate the escalation itself passes (stale-sha, human-ruling
          # hold, footprint belt), the first no-op after an ARBITRATE directive re-runs at the
          # launcher instead; the second — or one with no directive — escalates as before.
          ci_nr=""
          if [ "$ci_red_should_arbitrate" = 1 ] && [ "${ci_red_belt_skip:-0}" = 0 ]; then
            ci_nr="$(noop_rerun_check "$slug" "$round_probe" "${red_issue:-${red_key:-}}")"
          fi
          if [ "${ci_nr%%|*}" = rerun ] && [ -n "$u_head" ]; then
            noop_rerun_emit "$repo" "$slug" "$u" "${red_issue:-${red_key:-}}" "${ci_nr#rerun|}" "$u_head"
          elif [ "$ci_red_should_arbitrate" = 1 ] && [ "${ci_red_belt_skip:-0}" = 0 ]; then
            orphans="${orphans}[$repo] ci-red no-op on PR #${u} is not a re-run case — ${ci_nr#*|} (homelab#1910)\n"
            gh_label_add "$slug" "$u" agent/arbitrate \
              && mc_event "$slug" "$u" arbitrate "ARBITRATE (ci-red no-op round, FU-115b): the last completed fix round left the head unchanged at ${head8} and CI is still red — dispatching more identical rounds cannot converge. The coordinator's arbitrate unit rules per the escalation table." >/dev/null 2>&1 \
              && orphans="${orphans}[$repo] ⚠ ci-red NO-OP round → agent/arbitrate NOW: PR #${u} (round ${attempts} pushed nothing, still red @ ${head8})\n" \
              || orphans="${orphans}[$repo] ⚠ ci-red no-op arbitrate FAILED to label PR #${u} — human check\n"
          elif [ "${ci_red_belt_skip:-0}" = 1 ]; then
            orphans="${orphans}[$repo] ⏳ ci-red NO-OP held — ${ci_red_belt_reason:-belt} (FU-115 belt, homelab#1627): PR #${u}\n"
          else
            orphans="${orphans}[$repo] ⏳ ci-red NO-OP held — ${ci_red_hold_reason:-no completed red run on current head ${head8} (FU-1529 stale-sha)}: PR #${u}\n"
          fi
        elif [ "$red_rounds" -lt "$RED_MAX" ]; then
          # CURRENCY (homelab#198) — the EXTENSION of this clause's existing content key, not a
          # second mechanism beside it. The markers above answer "did a round complete, and did it
          # push?"; they say nothing when a dispatched round never RAN (pod never started, session
          # died pre-finalize, the /coordinate doorbell re-rang on the same red edge): no stats
          # comment, so `attempts` never moves, no new commit, so `head8` never moves, and the
          # clause re-dispatches the identical input every scan. The fingerprint covers that hole
          # from the other side — the state a fix round would READ. Checked here, inside the
          # dispatch branch only: the no-op→arbitrate leg above must stay level-triggered (it is
          # the anti-livelock), and `continue` before the cap so a debounced PR never spends one of
          # the two dispatch slots a live red PR could use.
          # >>>REPLAY:ci-red-gate>>>
          # blocked-on predicate (homelab#1188): if a terminal ruling recorded a blocker and it is
          # still unresolved, report instead of dispatch.
          # Fetch ONCE and share between pr_blocked_on_check and pr_state_fp_pair (homelab#1211).
          pr_json_cr="$(gh pr view "$u" --repo "$slug" \
              --json headRefOid,reviewDecision,statusCheckRollup,reviews,comments,commits 2>/dev/null)" || pr_json_cr=''
          boc="$(pr_blocked_on_check "$slug" "$u" "$pr_json_cr")"
          case "$boc" in
            blocked|blocked\|*)
              orphans="${orphans}[$repo] ⏳ ci-red BLOCKED-ON — PR #${u}: a terminal ruling recorded \`blocked-on: ${boc#blocked|}\` and the blocker is still unresolved (homelab#1188). No ride is spent to re-derive the same answer.\n"
              continue
              ;;
          esac
          rfp="$(pr_state_fp_pair "$slug" "$u" ci-red "$pr_json_cr")"; rfp_prev="${rfp#*|}"; rfp_cur="${rfp%%|*}"
          if [ -n "$rfp_cur" ] && [ "$rfp_cur" = "$rfp_prev" ]; then
            # FU-199: a launcher pre-flight deferral must not leave the marker armed.
            # If no round completed (no stats comment) since the marker was written,
            # the marker is stale — re-arm the gate so the clause re-evaluates.
            # Inline stats_ts jq (same shape as STATS_TS_DEF in the round-evidence block) so this
            # check works in extracted replay blocks that do not carry that variable.
            rfp_marker_ts="$(printf '%s' "$pr_json_cr" | jq -r '[.comments[]? | select((.body // "") | test("state-fp:(?:[a-z-]+:)?[0-9a-f]{6,64}"))] | sort_by(.createdAt) | last | .createdAt // ""' 2>/dev/null)" || rfp_marker_ts=''
            rfp_stats_ts="$(printf '%s' "$pr_json_cr" | jq -r '
              def stats_ts: [ .comments[]? | (.body // "") as $b
                | if ($b | startswith("<!-- agent-summary -->"))
                  then [ $b | scan("<!-- agent-event kind=stats ts=([^ ]+) -->")[0] ]
                  elif ($b | test("Agent run stats")) then [ .createdAt ]
                  else [] end | .[] ];
              stats_ts | max // ""' 2>/dev/null)" || rfp_stats_ts=''
            if [ -n "$rfp_marker_ts" ] && [ -n "$rfp_stats_ts" ] && [[ "$rfp_stats_ts" > "$rfp_marker_ts" ]] 2>/dev/null; then
              # A round completed since the marker — debounce holds normally
              orphans="${orphans}[$repo] ⏳ ci-red DEBOUNCED — PR #${u}: still red at ${head8} with head, checks, reviewDecision and newest verdict all unchanged since the last ci-red dispatch (\`state-fp:ci-red:${rfp_cur}\`, homelab#198). A round was already dispatched at this exact input; re-dispatching it cannot read anything new. If no round ever completed here, the ride went terminal — that is the finding, not more dispatches.\n"
              continue
            fi
            # No round completed since the marker — re-arm the gate (don't debounce).
            # The marker is stale; fall through to re-evaluate dispatch.
          fi
          # <<<REPLAY:ci-red-gate<<<
          # >>>REPLAY:ci-red-dispatch>>>
          # DISPATCH a fix round (under the attempt cap — the ISSUE-keyed one, see above)
          if [ "$red_n" -lt 2 ]; then
            # FU-106 (c): a RED deploy/* bump PR in an -iac repo is the typed infra-delta — the
            # infra-enrich class (diff values.schema.json, enrich the bump PR), not the generic play.
            case "$repo:$u_head" in
              *-iac:deploy/*) units="${units}infra-enrich|${repo}|pr-${u}\n"; rclause="infra-enrich";;
              *)              units="${units}ci-red|${repo}|pr-${u}\n"; rclause="ci-red";;
            esac
            # units-only clauses were invisible to the `[ -z "$items" ]` gate (the meta-14 stall) —
            # every dispatchable unit MUST also add an items line.
            items="${items}[$repo] PR #${u} — ${rclause} (CI red, armed; attempt $((red_rounds+1))/${RED_MAX} on ${red_rounds_key} @ ${head8})\n"
            item_class_push "$repo" "pr-${u}" "riding" "machine"
            red_n=$((red_n+1))
          fi
          # <<<REPLAY:ci-red-dispatch<<<
        else
          # ARBITRATE: red rounds EXHAUSTED. Reuse the review path's MP-T11 machinery — label
          # agent/arbitrate + comment; the arbitrate scan clause + coordinator tie-break (re-dispatch
          # a stronger model / park / close) take over. This is the Red→arbitrate edge the FSM lacked.
# Apply the same sha check as the noop case (FU-1529).
          if [ "$ci_red_should_arbitrate" = 1 ] && [ "${ci_red_belt_skip:-0}" = 0 ]; then
            gh_label_add "$slug" "$u" agent/arbitrate \
              && mc_event "$slug" "$u" arbitrate "ARBITRATE (ci-red, FU-115): ${red_rounds} fix rounds counted on ${red_rounds_key} and CI still red at ${head8} (cap ${RED_MAX}). Rounds are counted against the ISSUE, not the PR (homelab#156), so closing this PR and opening a fresh one does not restore the budget. The CI-red fix-round loop is not converging on its own — review automation now skips it; the coordinator's arbitrate unit rules per the escalation table (re-dispatch with a stronger model / close as not-mergeable / escalate to a human)." >/dev/null 2>&1 \
              && orphans="${orphans}[$repo] ⚠ ci-red → agent/arbitrate: PR #${u} (${red_rounds} rounds on ${red_rounds_key}, still red — exhausted)\n" \
              || orphans="${orphans}[$repo] ⚠ ci-red arbitrate FAILED to label PR #${u} (gh write refused?) — human check\n"
          elif [ "${ci_red_belt_skip:-0}" = 1 ]; then
            orphans="${orphans}[$repo] ⏳ ci-red EXHAUSTED held — ${ci_red_belt_reason:-belt} (FU-115 belt, homelab#1627): PR #${u}\n"
          else
            orphans="${orphans}[$repo] ⏳ ci-red EXHAUSTED held — ${ci_red_hold_reason:-no completed red run on current head (FU-1529 stale-sha)}: PR #${u}\n"
          fi
        fi
        # <<<REPLAY:ci-red-arbitrate<<<
      done
    else
      echo "  [$repo] PROBE_FAILED reading check rollups — ci-red clause skipped this tick (needs checks:read; fail-loud rule #6)" >&2
    fi

    # >>>REPLAY:merged-closeout>>>
    # C6 merged-closeout (FU-090a / MP-G03, built 2026-07-27): an issue CLOSED by its merged PR
    # but still carrying a non-terminal `agent/*` state is a loop nobody closed — outcome
    # unverified, label stale, and the merged PR's review `Follow-ups:` bullets die in the comment.
    # BOTH pre-merge states qualify: `agent/in-progress` (auto-merge outran the review-flip) AND
    # `agent/review` (the happy-path pre-merge state per merge-path-fsm.md MP-T10 — nothing else
    # flips it to agent/done; #46/PR#63 sat stale here). Emit ONE unit per such issue (the item
    # session verifies, flips agent/done, harvests the bullets as INERT issues — breaker #1).
    # Level-triggered off closed-issue state; capped at 3/repo/scan (a housekeeping trickle — first
    # run meets history) with the overflow reported, 21-day window (older = archaeology).
    # The server-side filter is the LIFECYCLE label, never `agent-fix` (homelab#2808): carrier
    # issues are authored label-free and gateway rides are admitted with no `agent-fix`, so an
    # `agent-fix` pre-filter silently excluded the very closes that left `agent/review` behind.
    # `gh --label` ANDs, so the two pre-merge states are two reads, merged by issue number; a read
    # that fails or is not JSON contributes nothing (today's fail-quiet shape — C6 only emits units).
    # Newest-created first, as gh's own default order was — the 3/scan cap takes the newest.
    closed_ip='[]'
    for c6lbl in agent/in-progress agent/review; do
      c6part="$(gh issue list --repo "$slug" --state closed --label "$c6lbl" --limit 30 \
        --json number,title,labels,updatedAt 2>/dev/null)" || c6part='[]'
      jq -e 'type == "array"' >/dev/null 2>&1 <<<"${c6part:-null}" || c6part='[]'
      closed_ip="$(jq -c --argjson p "$c6part" '. + $p | unique_by(.number) | sort_by(.number) | reverse' <<<"$closed_ip")"
    done
    c6_all="$(printf '%s' "$closed_ip" | jq -r --arg cutoff "$(date -u -d '-21 days' +%Y-%m-%dT%H:%M:%SZ)" \
      '[.[] | (.labels|map(.name)) as $L
             | select(($L|index("agent/error"))|not)
             | select(($L|index("agent/done"))|not)
             | select(($L|index("agent/in-progress")) or ($L|index("agent/review")))
             | select(.updatedAt >= $cutoff) | .number] | .[]')"
    c6_n=0
    # FU-143 point 1: the goal children detected above (OPEN, merged into their declared goal/**
    # base, keyword inert) — same unit, same play, same cap; emitted FIRST because C4/C5 was told
    # to stand aside for exactly these, and the closeout moves the burn-down + unblocks
    # blocked-by siblings. The play closes the ISSUE too (README §merged-closeout, goal-child leg).
    for gb in $(printf '%b' "${c6g:-}"); do
      gn="${gb%%|*}"; gbase="${gb#*|}"
      if [ "$c6_n" -lt 3 ]; then
        units="${units}merged-closeout|${repo}|issue-${gn}\n"
        items="${items}[$repo] issue #${gn} — merged-closeout (FU-143: goal child merged into ${gbase}, keyword inert)\n"
        item_class_push "$repo" "issue-${gn}" "riding" "machine"
        c6_n=$((c6_n+1))
      else
        orphans="${orphans}[$repo] ⏳ merged-closeout backlog (cap 3/scan): issue #${gn} (goal child) waits for the next pass\n"
      fi
    done
    # IL-G06 (homelab#1149): OPEN issues on the default branch whose merged PR carries a strong
    # link — same unit, same play, same cap; emitted after goal children because the default-branch
    # keyword SHOULD have closed the issue (GitHub does this for default-branch merges), but the
    # PR used `Implements` instead of `Fixes`, or the issue has no `Base:` line.
    for dn in $(printf '%b' "${c6db:-}"); do
      if [ "$c6_n" -lt 3 ]; then
        units="${units}merged-closeout|${repo}|issue-${dn}\n"
        items="${items}[$repo] issue #${dn} — merged-closeout (IL-G06: default-branch PR merged with strong link, keyword inert)\n"
        item_class_push "$repo" "issue-${dn}" "riding" "machine"
        c6_n=$((c6_n+1))
      else
        orphans="${orphans}[$repo] ⏳ merged-closeout backlog (cap 3/scan): issue #${dn} (default-branch strong link) waits for the next pass\n"
      fi
    done
    for u in $c6_all; do
      if [ "$c6_n" -lt 3 ]; then
        units="${units}merged-closeout|${repo}|issue-${u}\n"
        # trip the actionability gate + surface in the report (see the ci-red note above) —
        # otherwise a merged issue's agent/done flip + Follow-ups harvest silently never dispatches.
        items="${items}[$repo] issue #${u} — merged-closeout (closed, still non-terminal agent/*)\n"
        item_class_push "$repo" "issue-${u}" "riding" "machine"
        c6_n=$((c6_n+1))
      else
        orphans="${orphans}[$repo] ⏳ merged-closeout backlog (cap 3/scan): issue #${u} waits for the next pass\n"
      fi
    done
    # <<<REPLAY:merged-closeout<<<

    # BACKSTOP (C10 leftover class): an agent-pattern branch (fix/*, feat/*, agent/*) with NO open
    # PR is a closed-PR leftover — a same-named future round dies non-fast-forward on it (live
    # 2026-07-09, defused by hand). Report-only; the fix is `gh pr close --delete-branch` hygiene.
    # NB the fallback must live OUTSIDE the $() — `gh api` prints the error BODY to stdout on a 404,
    # so `$(gh … || echo '[]')` concatenates body+[] (live crash 2026-07-12, a nonexistent claim repo).
    # Meta-5 probe rule: a failed probe's stdout is NOT a value — validate or zero it.
    heads="$(gh api "repos/$slug/branches?per_page=100" --jq '[.[].name | select(test("^(fix|feat|agent)/"))]' 2>/dev/null)" || heads='[]'
    prheads="$(gh pr list --repo "$slug" --state open --limit "$ISSUE_LIST_LIMIT" --json headRefName --jq '[.[].headRefName]' 2>/dev/null)" || prheads='[]'
    jq -e . >/dev/null 2>&1 <<<"${heads:-null}" || heads='[]'
    jq -e . >/dev/null 2>&1 <<<"${prheads:-null}" || prheads='[]'
    # A branch owned by a RUNNING ride is not stale — the worker pushes its branch before the PR
    # opens, and the flag fired on active rides' branches twice on 2026-07-26 (issues 129, 138).
    # Probe failure keeps run_iss empty → no exclusion → at worst the old (noisy) behavior.
    run_iss="$("$KUBECTL" $KUBE -n "$repo" get pods -l app=agent-session --no-headers 2>/dev/null | grep -oE 'issue-[0-9]+' | sort -u | paste -sd'|' -)" || run_iss=""
    if [ -n "$run_iss" ]; then
      heads="$(jq --arg re "(^|[^0-9])(${run_iss})([^0-9]|$)" '[.[] | select(test($re) | not)]' <<<"$heads")"
    fi
    stale="$(jq -rn --argjson h "$heads" --argjson p "$prheads" '$h - $p | .[] | "  branch \(.) — no open PR (stale; delete or resume)"')"
    [ -n "$stale" ] && orphans="${orphans}[$repo] ⚠ stale agent branches:\n${stale}\n"
    [ -n "$iss" ]  && items="${items}[$repo]\n${iss}\n"
    [ -n "$v2" ]   && items="${items}[$repo]\n${v2}\n"
    [ -n "$prs" ]  && items="${items}[$repo]\n${prs}\n"
    [ -n "$orph" ] && orphans="${orphans}[$repo] ⚠ un-armed open PRs (invisible to the merge path — arm or park, FU-079):\n${orph}\n"
  done

  [ -n "$orphans" ] && { echo "stack ${name}: ⚠ REPORT-ONLY items (human attention; the tick does not touch these):"; printf '%b' "$orphans"; }

  # FU-086(4): the daily JANITOR tick — the board-level judgment ADR-094 (4) retained, at its
  # own cadence (the janitor-<stack> CronWorkflow sets SCAN_JANITOR=1). Report-only by prompt
  # (coordinator README §The janitor tick): it dispatches nothing and the only writes allowed
  # are INERT spec-gap drafts (issue-authoring leg b). Runs BEFORE the quiet-stack skip on
  # purpose — a clause bug that starves an item class makes the stack LOOK quiet, and catching
  # exactly that is sweep #1.
  if [ -n "$SPAWN" ] && [ "${SCAN_JANITOR:-}" = "1" ]; then
    if [ "$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.coordinatorEnabled // false')" != "true" ]; then
      echo "  janitor: coordinator.enabled=false for ${name} — skipped."
      continue
    fi
    if ! JANITOR_RAIL="$(coordinator_rail)"; then
      echo "  janitor: capacity limited (FU-088, BOTH rails) — skipped this day (tomorrow's cron retries)."
      continue
    fi
    cmodel="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.coordinatorModel // "sonnet"')"
    cmodel="$(rail_model "$JANITOR_RAIL" "$cmodel")"
    echo "→ spawning janitor tick for ${name} (report-only, model ${cmodel})…"
    dispatch_phase "$mainrepo"   # FU-160
    scan_phase dispatch   # FU-145
    bash "${HERE}/coordinator-session.sh" --stack "$name" --repos "${repos% }" --main-repo "$mainrepo" \
      --model "$cmodel" ${LOOP_NS:+--loop-ns "$LOOP_NS"} --janitor --detach
    scan_phase deterministic
    continue
  fi

  # ⚠ `units` is NOT derivable from `items`, and gating on `items` alone silently starves a whole
  # clause. Every OTHER unit happens to feed both — its subject is a queued/in-progress issue or an
  # open PR, which also lands in a report list — but `goal-checkpoint`'s subject is a goal parked in
  # `agent/blocked`, deliberately in no report list at all. So the backstop was unreachable in
  # EXACTLY the state it was built for: every child closed and nothing else going on, which is the
  # deadlock the operator asked to be backstopped ("it will deadlock too much when only child
  # traffic causes the goal to move"). It read as working for hours because it only ever ran while
  # OTHER work kept `items` non-empty — 16:30 and 17:00 fired, 18:00 went quiet with the predicate
  # TRUE (2026-08-05, circles#17 with both children closed). Gate on the union, not on the report.
  if [ -z "$items" ] && [ -z "$units" ]; then
    echo "stack ${name}: nothing actionable"
    continue
  fi
  any_work=1
  echo "stack ${name}: ACTIONABLE —"
  if [ -n "$items" ]; then
    printf '%b' "$items"
  else
    # Say it out loud: a dispatchable unit with no report line is the case that hid the bug.
    echo "  (no report items — a units-only clause is dispatchable; see the unit line below)"
  fi

  # FU-080 coordinator knob: default-off, opt in per stack via the claim's spec.coordinator.enabled.
  coord_enabled="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.coordinatorEnabled // false')"
  if [ -n "$SPAWN" ] && [ "$coord_enabled" != "true" ]; then
    echo "  coordinator.enabled=false for stack ${name} — NOT spawning (report-only; enable in the AgentStack claim)."
    continue
  fi
  # >>>REPLAY:noop-rerun-exec>>>
  # homelab#1910 (Goal #1906 pin 3): the DETERMINISTIC pass executes every `noop-rerun` unit itself
  # — a launcher call, never a coordinator session, and outside the per-lane unit walk below (it is
  # the re-run of a dispatch already ruled, not new work competing for a lane). The call is
  # `agent-session.sh <project> --task --round --work-branch --recipe`, VERBATIM the brief's fix-round
  # line; it rides a detached item-keyed pod (`coordinator-session.sh --launch`, which runs the
  # launcher instead of claude) because the launcher follows its ride for up to 30 min and needs
  # the loop pod's SA, gateway token and AGENT_GATEWAY knob — none of which this scan pod may hold
  # for that long. Every gate stays the launcher's: the FU-088 latch / credit floor, AGENT_WIP_LIMIT
  # (scan-computed, `--wip` as for every unit), the pre-flight (the open agent PR is this one — the
  # fix-round exception; a running pod refuses), Base and arming. The pod name is the item key, so a
  # live holder refuses a double emit (exit 3). A refusal is a report line, never a second unit.
  # The `kind=noop-rerun` event is what spends the directive's one re-run (NOOP_RERUN_JQ).
  if [ -n "${noop_units:-}" ]; then
    while IFS='|' read -r _nr_u nr_repo nr_pr nr_slug nr_key nr_round nr_branch nr_class; do
      [ "$_nr_u" = noop-rerun ] || continue
      nr_n="${nr_pr#pr-}"
      nr_launch="${nr_repo} --task ${nr_key} --round ${nr_round} --work-branch ${nr_branch} --recipe /work/${nr_repo}/.agents/${nr_class}.yaml"
      if [ -z "$SPAWN" ]; then
        echo "  [${nr_repo}] noop-rerun PR #${nr_n} (report-only, no --spawn): would launch agent-session.sh ${nr_launch}"
        continue
      fi
      nr_wip="$(printf '%b' "$wipmap" | awk -v r="$nr_repo" '$1==r{print $2}' | sed -n 1p)"
      echo "→ noop-rerun ${nr_repo} PR #${nr_n}: launcher-direct re-run (no coordinator session) — agent-session.sh ${nr_launch}"
      scan_phase dispatch
      nr_rc=0
      bash "${HERE}/coordinator-session.sh" --stack "$name" --repos "${repos% }" --main-repo "$mainrepo" \
        ${LOOP_NS:+--loop-ns "$LOOP_NS"} --wip "${nr_wip:-1}" --detach \
        --item "repo=${nr_repo} item=${nr_key} clause=noop-rerun" --launch "$nr_launch" || nr_rc=$?
      scan_phase deterministic
      if [ "$nr_rc" = 0 ]; then
        mc_event "$nr_slug" "$nr_n" noop-rerun "**no-op re-run** (homelab#1910): round ${nr_round} completed without a push after an ARBITRATE directive, so the launcher re-runs it once at the same round on \`${nr_branch}\` with the directive in context — no coordinator session. A second consecutive no-op escalates to \`agent/arbitrate\`." >/dev/null 2>&1 \
          || echo "  [${nr_repo}] ⚠ noop-rerun PR #${nr_n}: launched, but the kind=noop-rerun event write FAILED — the next no-op may re-run once more"
      else
        echo "  [${nr_repo}] ⏳ noop-rerun PR #${nr_n} REFUSED (launch rc ${nr_rc} — a live holder of ${nr_key}, or the launch pod failed); level-triggered, the next pass re-reads"
      fi
    done <<EOF_NOOP_RERUN
$(printf '%b' "$noop_units")
EOF_NOOP_RERUN
  fi
  # <<<REPLAY:noop-rerun-exec<<<
  if [ -n "$SPAWN" ]; then
    # ADR-094/FU-086 item dispatch: the scan SCHEDULES (one highest-priority unit — WIP=1; the
    # FU-088 gates are the belt), the session JUDGES one item. Priority finishes in-flight work
    # before starting new: c4c5 > changes-requested > merge-conflict > unarmed-major > queued.
    # SCAN_ITEM_MODE=0 = rollback to the whole-stack tick (also the janitor/manual path).
    if ! DISPATCH_RAIL="$(coordinator_rail)"; then
      echo "  capacity: BOTH rails limited (FU-088) — no dispatch this pass (level-triggered; next scan re-checks)."
      continue
    fi
    case "$DISPATCH_RAIL" in
      opencode-go/*) echo "  capacity: Anthropic latched — this pass dispatches on the Go rail (${DISPATCH_RAIL})";;
    esac
    if [ "${SCAN_ITEM_MODE:-1}" = "0" ]; then
      echo "→ spawning headless coordinator tick for ${name} (SCAN_ITEM_MODE=0 whole-stack mode)…"
      dispatch_phase "$mainrepo"   # FU-160
      scan_phase dispatch   # FU-145
      bash "${HERE}/coordinator-session.sh" --stack "$name" --repos "${repos% }" --main-repo "$mainrepo" --run-tick --detach
      scan_phase deterministic
      continue
    fi
    # ── FU-146 dispatch retry loop: absorb exit-3 racing refusals ────────────────────────────
    # A racing dispatcher can win the (repo, item) key even after the scan's atomic gate passes.
    # Retry from the priority loop until a dispatch succeeds, no units remain, or a real error
    # occurs. Exit code 3 is NORMAL at-least-once delivery; other non-zero codes propagate.
    # >>>REPLAY:fu146-dispatch-loop>>>
    tried_units=""
    dispatch_succeeded=""
    # FU-110: pinned queued-dispatch units go FIRST WITHIN their clause — prepending is safe
    # because the clause loop below greps by clause name, so higher-priority clauses (in-flight
    # recovery etc.) still win regardless of position.
    units="${punits}${units}"
    # ── ADR-125 (3): THE CLAUSE WALK RUNS ONCE PER LANE ───────────────────────────────────────
    # Before this, ONE unit left this block per stack per pass: the first clause with an untried
    # unit won across the whole stack, so a self-regenerating `changes-requested` stream on master
    # could hold every goal-lane unit out indefinitely (#829; #818's decompose lost ~45 min on
    # 2026-08-23). A lane is (repo, base) and lanes cannot invalidate each other's merges, so the
    # walk is per lane and up to ONE unit per lane dispatches per pass.
    #
    # WHAT STAYS PER DISPATCH, deliberately: the subscription latch probe before each spawn (the
    # latch is the FLEET ceiling — per-lane slots were rejected in ADR-125's Considered, because
    # the semaphore protects the subscription pool, not a lane), the FU-146 exit-3 retry, the
    # FU-121 fresh-close probe, `tried_units`, and every WIP/footprint/cap hold (those are
    # computed upstream per unit and are untouched by this change).
    lane_keys="$(unit_lane_keys "$units")"
    if [ -z "$lane_keys" ]; then
      echo "  actionable items but no dispatchable unit (context-only repos / gated) — report-only."
      dispatch_succeeded=1
    fi
    dispatches_done=0
    latch_limited=""
    for lane in $lane_keys; do
      lrepo="${lane%%|*}"; lbase="${lane#*|}"
      lane_units="$(unit_lane_units "$units" "$lrepo" "$lbase")"
      lane_n="$(printf '%s\n' "$lane_units" | grep -c . || true)"
      if [ -n "$latch_limited" ]; then
        echo "  lane ${lrepo}@${lbase}: not walked — the subscription latch ended this pass (fleet ceiling, FU-088)"
        continue
      fi
      # ── WITHIN-LANE AGING (#829, ADR-125 (3)) ───────────────────────────────────────────────
      # Priority is a PREFERENCE, not an absolute: a NEW-WORK unit that has lost N consecutive lane
      # dispatches goes to the FRONT of this lane's walk. STRAIGHT to the front, not one step up —
      # after N honoured preferences the ordering has had its say, and a per-step ladder would need
      # per-step state, which is exactly the in-process state #829 forbids.
      #
      # DERIVED, READ-ONLY, NOTHING NEW WRITTEN (#829's first design question):
      #   queued_at  = the newest `labeled` event for `agent/queued` on the issue — the moment the
      #                unit became eligible, already on the issue's own timeline.
      #   lost       = how many dispatch markers newer than queued_at sit on the lane's OTHER
      #                in-flight items: the `<!-- agent-event kind=… ts=… -->` lines inside each
      #                item's single `<!-- agent-summary -->` comment (grammar owned by
      #                agents/machine-comment.sh). One marker = one ride this lane spent while the
      #                candidate waited.
      # ⚠ Today the only kind mc_event emits is `stats` (agent-session.sh, one per completed fix
      # round); `kind=dispatch` does not exist yet. The count is kind-AGNOSTIC on purpose so it
      # reads what the timeline actually carries and picks up a future dispatch marker for free.
      # The consequence is UNDER-counting, never over: a ride that finishes without posting a
      # marker is invisible here, so aging fires later than the ideal, never earlier. That is the
      # safe direction — the failure mode of over-counting is preempting live recovery work.
      #
      # RULE #6, both probes: unreadable events or unreadable comments ⇒ NO aging, ordinary walk,
      # one report line. A probe that cannot be read is never allowed to become a dispatch.
      #
      # COST BOUND: evaluated once per lane, and only when the lane actually holds a
      # higher-priority unit — with nothing above it the candidate wins the walk anyway and the
      # probes would buy nothing.
      aging_front=""
      if grep -qE '^(c4c5-redispatch|arbitrate|changes-requested|merge-conflict|unarmed-major|infra-enrich|ci-red|merged-closeout|goal-checkpoint)\|' <<< "$lane_units"; then
        while IFS= read -r acand; do
          [ -n "$acand" ] || continue
          case " $tried_units " in *" $acand "*) continue;; esac
          aclause="${acand%%|*}"; arest="${acand#*|}"; arepo="${arest%%|*}"; arest="${arest#*|}"; aitem="${arest%%|*}"
          case "$aitem" in issue-*) :;; *) continue;; esac
          aq="$(gh api "repos/${ORG}/${arepo}/issues/${aitem#issue-}/events" --paginate \
                  --jq '.[] | select(.event == "labeled" and .label.name == "agent/queued") | .created_at' 2>/dev/null | tail -1)" || aq=""
          if [ -z "$aq" ]; then
            echo "  aging: ${aclause}|${aitem} — no readable \`agent/queued\` labeled event; ordinary walk this pass (rule #6, no aging)"
            continue
          fi
          alost=0; aprobe_ok=1
          while IFS= read -r aother; do
            [ -n "$aother" ] || continue
            orest="${aother#*|}"; orepo="${orest%%|*}"; orest="${orest#*|}"; oitem="${orest%%|*}"
            [ "$oitem" = "$aitem" ] && continue
            if ! omarks="$(gh api "repos/${ORG}/${orepo}/issues/${oitem#*-}/comments" --paginate \
                  --jq '.[] | select((.body // "") | startswith("<!-- agent-summary -->")) | .body | scan("<!-- agent-event kind=[^ ]+ ts=([^ ]+) -->") | .[0]' 2>/dev/null)"; then
              aprobe_ok=""; break
            fi
            alost=$(( alost + $(printf '%s\n' "$omarks" | awk -v q="$aq" 'NF && $0 > q' | grep -c . || true) ))
          done <<EOF
$(printf '%s\n' "$lane_units")
EOF
          if [ -z "$aprobe_ok" ]; then
            echo "  aging: ${aclause}|${aitem} — dispatch markers unreadable on a lane sibling; ordinary walk this pass (rule #6, no aging)"
            continue
          fi
          if [ "$alost" -ge "$SCAN_AGING_N" ]; then
            aging_front="$acand"
            echo "  aging: ${aclause}|${aitem} lost ${alost} lane dispatches since ${aq} — escalated to front (N=${SCAN_AGING_N})"
            break
          fi
        done <<EOF
$(printf '%s\n' "$lane_units" | grep -E '^(goal-decompose|queued-dispatch)\|' || true)
EOF
      fi
      lane_done=""
      while [ -z "$lane_done" ]; do
      unit=""
      # An aged unit jumps the whole walk — including the recovery classes — exactly once, while it
      # is still untried this pass.
      if [ -n "$aging_front" ]; then
        case " $tried_units " in
          *" $aging_front "*) : ;;
          *) unit="$aging_front" ;;
        esac
      fi
      # Priority: in-flight recovery first, then merge-path exceptions, then CLOSE loops on merged
      # work (C6 — cheap bookkeeping that keeps state honest), and only then open NEW work.
      # goal-decompose sits just BEFORE queued-dispatch: it opens new work like a queued issue does,
      # but it must win over it when a repo has both, because a goal left undecomposed is what makes
      # its children exist at all (leg (c), 2026-08-05). It stays BELOW every recovery and merge-path
      # clause — an in-flight failure is always more urgent than planning the next thing.
      [ -n "$unit" ] || \
      for clause in c4c5-redispatch arbitrate changes-requested merge-conflict unarmed-major infra-enrich ci-red merged-closeout goal-checkpoint goal-decompose queued-dispatch; do
        # First candidate of THIS clause not yet tried this pass (PR#631 r1: `grep -m1` against
        # the unmodified $units re-found the same skipped line forever, so a clause with two
        # units never drained past its first — the loop fell through to lower-priority clauses
        # while same-clause work sat dispatchable). The subshell only READS tried_units.
        # Scoped to THIS LANE's units (ADR-125): the walk is per lane, so a higher-priority unit
        # in another lane no longer suppresses this one.
        unit="$(printf '%s\n' "$lane_units" | grep "^${clause}|" | while IFS= read -r cand; do
          case " $tried_units " in *" $cand "*) continue;; esac
          printf '%s\n' "$cand"; break
        done || true)"
        [ -n "$unit" ] && break
      done
      if [ -z "$unit" ]; then
        echo "  lane ${lrepo}@${lbase}: nothing dispatchable"
        lane_done=1
        continue
      fi
    uclause="${unit%%|*}"; rest="${unit#*|}"; urepo="${rest%%|*}"; rest2="${rest#*|}"
    # FU-114 L3: 4-field units (queued-dispatch, c4c5-redispatch) carry the task class from the
    # issue's task/* label — the recipe choice is DETERMINISTIC (never the session "figuring it
    # out"; ADR-094). 3-field units (merge-path clauses) have no class — the session derives it
    # from the issue labels per its brief.
    case "$rest2" in
      *"|"*) uitem="${rest2%%|*}"; uclass="${rest2#*|}";;
      *)     uitem="$rest2"; uclass="";;
    esac
    # FU-090 leg (c): a 5th field is the GOAL this item is a child of. Split it back off the class
    # so the coordinator's brief can name it — the whole point of the forest/trees rule is that a
    # child unit never arrives without its goal attached.
    case "$uclass" in
      *"|"*) uparent="${uclass#*|}"; uclass="${uclass%%|*}";;
      *)     uparent="";;
    esac
    # The lane's walk verdict, one line per selection (ADR-125). `n units` is the lane's whole
    # unit count, so a lane that retries after an FU-121 skip or an exit-3 prints the same count
    # beside a different pick — which is exactly the trace needed to read a starved lane.
    echo "  lane ${lrepo}@${lbase}: ${lane_n} units, walk → ${uclause}|${uitem}"
    # FU-121: a c4c5 redispatch can race a closing issue (the #71 r9 spurious round — the scan's
    # list snapshot predated the close). Re-probe the ISSUE fresh immediately before spending a
    # session: closed → skip this unit (the next scan's list won't carry it). Probe failure
    # dispatches anyway (level-triggered permissive — the session's own re-read is the belt).
    if [ "$uclause" = "c4c5-redispatch" ]; then
      fresh_state="$(gh issue view "${uitem#issue-}" --repo "${ORG}/${urepo}" --json state --jq .state 2>/dev/null || echo PROBE-FAILED)"
      if [ "$fresh_state" = "CLOSED" ]; then
        # PR#631 r2: inside the FU-146 retry loop this `continue` targets the NEW `while`, no
        # longer the outer stacks loop — unmarked, it would re-select this same closed unit
        # forever (an unbounded tight loop of live probes). Mark it tried: the skip becomes a
        # bounded drain to the next unit, which is strictly better than master's whole-stack
        # abort — a raced close should not cost the pass its dispatch.
        tried_units="${tried_units} ${unit}"
        echo "  FU-121: ${urepo} ${uitem} closed since the list snapshot — redispatch skipped; trying next unit"
        continue
      fi
    fi
    case "${DISPATCH_RAIL:-anthropic}" in
      opencode-go/*)
        if goal_lane_defers "$uclause" "${DISPATCH_RAIL:-anthropic}" "$name"; then
          echo "  goal lane: ${urepo} ${uitem} (${uclause}) NOT dispatched on the Go rail — its class pins claude/fable (model-classes.json goal-decompose); deferring on capacity until the subscription clears"
          item_class_push "$urepo" "$uitem" "deferred-capacity" "machine"
          tried_units="${tried_units} ${unit}"
          continue
        fi
        ;;
    esac
    cmodel="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.coordinatorModel // "sonnet"')"
    cmodel="$(dispatch_model "$uclause" "${DISPATCH_RAIL:-anthropic}" "$name" "$cmodel")"
    # The stack's WORKER model — not this session's model. It is the sizing input the goal-budget
    # estimator needs (a cap is per-ride, and the rides a goal funds are worker rides), read here
    # beside cmodel so the harvest-disposition block below stays free of claim lookups.
    wmodel="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.workerModel // "claude/haiku"')"
    # ── goal-decompose runs a REASONING tier (operator ruling, 2026-08-05) ─────────────────────
    # The axis is AUTHORING vs CHECKING, not goal vs routine. `goal-decompose` CREATES the work —
    # a mis-scoped child burns rides, mis-narrows `Touches:`, and is expensive to undo once its
    # ride opens a PR. Everything else in the lane checks work that is already framed.
    # ⚠ `goal-review` was in this list for ~90 minutes and was REMOVED (operator challenge, same
    # day): it is mostly verification against an acceptance list the goal already carries, and both
    # of its live runs on 2026-08-05 were SONNET and both were right — the 16:32 one ruled "not yet
    # met", correctly told branch-2 (a child covers the gap) from branch-3 (author the missing
    # child), authored no redundant child, and caught stale `Base:` prose the meta session missed;
    # the 18:15 one verified against the goal branch + post-merge CI rather than labels and left
    # the human-reserved PRs alone. It also contradicted standing doctrine — reviewer-session.sh:
    # "Sonnet is sufficient here; opus is available for a genuinely high-stakes PR via --model, but
    # it is not the default." A review is a review. Escalate a SPECIFIC hard goal with GOAL_MODEL,
    # do not raise the floor for the whole clause.
    # G-A 8 (#781): this case map is DEAD — replaced by the goal-decompose class policy in
    # model-classes.json. coordinator-session.sh now calls resolve-model.sh with --role coordinator
    # and the clause-derived class (goal-decompose for goal-decompose/goal-checkpoint, dispatch
    # for everything else via role_defaults). GOAL_MODEL survives as the env escape hatch in
    # coordinator-session.sh. The comment above is left as a historical marker (ADR-094).
    # ADR-097: the launcher-owned AGENT_WIP_LIMIT for this repo (live workers + 1, ceiling-capped;
    # 1 on probe failure). Computed by the scan, carried as pod env — never LLM-assembled.
    uwip="$(printf '%b' "$wipmap" | awk -v r="$urepo" '$1==r{print $2}' | sed -n 1p)"
    case "${uwip:-}" in ''|*[!0-9]*) uwip=1;; esac
    # homelab#198: RECORD the fingerprint of the state this ride is about to read, for the clauses
    # whose emission is gated on it (arbitrate, ci-red, merge-conflict since homelab#595, and
    # unarmed-major since 2026-09-28 — its play needs several rides per PR, one per STATE).
    # Here and not at emission because this is the one place a unit is known to be THE dispatched
    # one; and BEFORE the spawn because the session's own work (a pushed fix round, a dismissal, a
    # rerun) is exactly the state change that must re-open the gate — recording afterwards would
    # fingerprint the outcome and debounce the follow-up ride. A refused write only costs the
    # debounce (the clause re-emits next scan, i.e. today's behaviour), so it WARNs and dispatches;
    # it never blocks the ride it is annotating.
    # >>>REPLAY:dispatch-marker>>>
    case "${uclause}:${uitem}" in
      arbitrate:pr-*|ci-red:pr-*|infra-enrich:pr-*|merge-conflict:pr-*|unarmed-major:pr-*)
        dfp="$(pr_state_fp_pair "${ORG}/${urepo}" "${uitem#pr-}" "${uclause}")"; dfp="${dfp%%|*}"
        if [ -z "$dfp" ]; then
          echo "  WARN: state fingerprint unreadable for ${urepo} ${uitem} — dispatching anyway; the ${uclause} debounce cannot arm this pass (homelab#198)" >&2
        elif ! gh pr comment "${uitem#pr-}" --repo "${ORG}/${urepo}" --body "$(printf '%s\n' \
              "🤖 \`state-fp:${uclause}:${dfp}\` — deterministic scan dispatching a \`${uclause}\` unit at $(date -u +%Y-%m-%dT%H:%M:%SZ)." \
              "" \
              "Machine-readable debounce marker (homelab#198), written by \`agents/coordinator-scan.sh\`, not by the session that follows. It hashes the state that ride reads — head sha, every check's conclusion, \`reviewDecision\`, and the newest verdict's timestamp. For ci-red clauses (homelab#1108) each check's \`startedAt\` is also folded in, so a CI rerun changes the hash and re-arms the gate. For arbitrate clauses (homelab#1011) per-check conclusions are dropped and head narrows to the newest non-merge commit, so CI churn and updater merges do not re-arm arbitration. For unarmed-major clauses (#2100) head sha becomes the diff's content and only non-passing checks count, so a Renovate rebase or a green check arriving does not re-arm it. While the hash is unchanged this clause emits a report line instead of another unit, so an escalation waiting on a human costs no further rides; any real movement on this PR changes it and the clause re-arms by itself." )" >/dev/null 2>&1; then
          echo "  WARN: could not record state-fp on ${urepo} ${uitem} (gh write refused?) — dispatching anyway; the ${uclause} clause will re-emit on unchanged state (homelab#198)" >&2
        fi
        ;;
      goal-checkpoint:issue-*)
        # homelab#1150: an assembly-cr goal-checkpoint unit carries a PR number in the side map
        # (assembly_cr_prs). Look up the dispatched unit's (repo, item) pair; when found, write
        # the state-fp marker on the assembly PR (not the goal issue). No lookup hit ⇒ do nothing
        # (an ordinary threshold-fired goal-checkpoint has no assembly PR and must not get a
        # marker). Match the existing arm's failure semantics: empty fingerprint or refused write
        # WARNS to stderr and dispatches anyway — a refused write only costs the debounce, and
        # it must never block the ride it annotates.
        apr=""
        for entry in $assembly_cr_prs; do
          if [[ "$entry" == "${urepo}:${uitem}:"* ]]; then
            apr="${entry##*:}"
            break
          fi
        done
        if [ -n "$apr" ]; then
          dfp="$(pr_state_fp_pair "${ORG}/${urepo}" "$apr" assembly-cr)"; dfp="${dfp%%|*}"
          if [ -z "$dfp" ]; then
            echo "  WARN: state fingerprint unreadable for ${urepo} PR #${apr} — dispatching anyway; the assembly-cr debounce cannot arm this pass (homelab#198)" >&2
          elif ! gh pr comment "$apr" --repo "${ORG}/${urepo}" --body "$(printf '%s\n' \
                "🤖 \`state-fp:assembly-cr:${dfp}\` — deterministic scan dispatching a \`goal-checkpoint\` unit (trigger=assembly-cr) for goal ${uitem#issue-} at $(date -u +%Y-%m-%dT%H:%M:%SZ)." \
                "" \
                "Machine-readable debounce marker (homelab#198), written by \`agents/coordinator-scan.sh\`, not by the session that follows. It hashes the PR state — head sha, \`reviewDecision\`, and the newest verdict's timestamp. While the hash is unchanged this clause emits a report line instead of another unit, so an assembly PR waiting on a human costs no further rides; any real movement on this PR changes it and the clause re-arms by itself." )" >/dev/null 2>&1; then
            echo "  WARN: could not record state-fp on ${urepo} PR #${apr} (gh write refused?) — dispatching anyway; the assembly-cr clause will re-emit on unchanged state (homelab#198)" >&2
          fi
        fi
        # trigger=assembly-ci-red: the same marker on the same surface (the assembly PR), under its
        # own clause key and side map. Written here, at CONFIRMED dispatch and before the spawn, so
        # the ride's own act (a re-run, a child) is what re-opens the gate — never at emission.
        rpr=""
        for entry in ${assembly_red_prs:-}; do
          if [[ "$entry" == "${urepo}:${uitem}:"* ]]; then
            rpr="${entry##*:}"
            break
          fi
        done
        if [ -n "$rpr" ]; then
          dfp="$(pr_state_fp_pair "${ORG}/${urepo}" "$rpr" assembly-ci-red)"; dfp="${dfp%%|*}"
          if [ -z "$dfp" ]; then
            echo "  WARN: state fingerprint unreadable for ${urepo} PR #${rpr} — dispatching anyway; the assembly-ci-red debounce cannot arm this pass" >&2
          elif ! gh pr comment "$rpr" --repo "${ORG}/${urepo}" --body "$(printf '%s\n' \
                "🤖 \`state-fp:assembly-ci-red:${dfp}\` — deterministic scan dispatching a \`goal-checkpoint\` unit (trigger=assembly-ci-red) for goal ${uitem#issue-} at $(date -u +%Y-%m-%dT%H:%M:%SZ)." \
                "" \
                "Machine-readable debounce marker, written by \`agents/coordinator-scan.sh\`, not by the session that follows. This assembly PR changes only machine-merged paths and has a check that settled red, so nothing but a fix can move it: the ride routes the red as a child on the goal (or re-runs an environmental red once). The marker hashes the head sha and the settled-red checks with their start times. While the hash is unchanged the scan emits a report line instead of another unit; a new head, or a check settling red again after a re-run, changes it and the trigger re-arms by itself." )" >/dev/null 2>&1; then
            echo "  WARN: could not record state-fp on ${urepo} PR #${rpr} (gh write refused?) — dispatching anyway; the assembly-ci-red trigger will re-emit on unchanged state" >&2
          fi
        fi
        # homelab#2477: the (b) HOLD's marker. Same shape, different clause key and a different
        # side map: this unit was emitted because the child set completed pre-launch while an OPEN
        # assembly PR awaits a human, so the marker goes on THAT PR under
        # `state-fp:goal-checkpoint-b:`. Both lookups may hit on the same unit (an assembly PR that
        # is BOTH changes-requested and the (b) hold's PR) — two markers, two clauses, no conflict.
        bpr=""
        for entry in ${goal_ckpt_b_prs:-}; do
          if [[ "$entry" == "${urepo}:${uitem}:"* ]]; then
            bpr="${entry##*:}"
            break
          fi
        done
        if [ -n "$bpr" ]; then
          dfp="$(pr_state_fp_pair "${ORG}/${urepo}" "$bpr" goal-checkpoint-b)"; dfp="${dfp%%|*}"
          if [ -z "$dfp" ]; then
            echo "  WARN: state fingerprint unreadable for ${urepo} PR #${bpr} — dispatching anyway; the goal-checkpoint-b hold cannot arm this pass (homelab#2477)" >&2
          elif ! gh pr comment "$bpr" --repo "${ORG}/${urepo}" --body "$(printf '%s\n' \
                "🤖 \`state-fp:goal-checkpoint-b:${dfp}\` — deterministic scan dispatching a \`goal-checkpoint\` unit (trigger=b, child-set complete pre-launch) for goal ${uitem#issue-} at $(date -u +%Y-%m-%dT%H:%M:%SZ)." \
                "" \
                "Machine-readable hold marker (homelab#2477), written by \`agents/coordinator-scan.sh\`, not by the session that follows. It hashes this PR's identity (its number) and nothing that happens on it, so trigger (b) rides once per assembly PR: while this PR stays open the clause emits a report line instead of another unit, whatever verdicts, pushes or check results arrive. The hold releases only when this PR closes or is replaced by another assembly PR." )" >/dev/null 2>&1; then
            echo "  WARN: could not record state-fp on ${urepo} PR #${bpr} (gh write refused?) — dispatching anyway; the goal-checkpoint-b hold will not arm (homelab#2477)" >&2
          fi
        fi
        # homelab#2565: the (c) HOLD's marker. Same shape, a third side map, and a different
        # SURFACE: this clause's unit is issue-shaped, so the marker goes on the GOAL ISSUE under
        # `state-fp:goal-checkpoint-c:` (the goal lane reads it back from the comments payload it
        # already fetches). The fingerprint is the undispositioned-member SET, computed at
        # emission and carried here — the marker must gate on CONFIRMED selection, not emission.
        # An empty fingerprint (hasher missing) writes nothing: the clause then fires every tick,
        # which is exactly today's behaviour.
        cfp=""
        for entry in ${goal_ckpt_c_issues:-}; do
          if [[ "$entry" == "${urepo}:${uitem}:"* ]]; then
            cfp="${entry##*:}"
            break
          fi
        done
        if [ -n "$cfp" ]; then
          if ! gh issue comment "${uitem#issue-}" --repo "${ORG}/${urepo}" --body "$(printf '%s\n' \
                "🤖 \`state-fp:goal-checkpoint-c:${cfp}\` — deterministic scan dispatching a \`goal-checkpoint\` unit (trigger=c, undispositioned members) for goal ${uitem#issue-} at $(date -u +%Y-%m-%dT%H:%M:%SZ)." \
                "" \
                "Machine-readable hold marker (homelab#2565), written by \`agents/coordinator-scan.sh\`, not by the session that follows. It hashes the SET of undispositioned tree members this ride was summoned to rule — the member keys, not their count — so a member ruled, added or removed moves it and the clause re-arms by itself, while a ride that rules nothing leaves the set unchanged and earns no second ride. While the hash is unchanged this clause emits a report line instead of another unit." )" >/dev/null 2>&1; then
            echo "  WARN: could not record state-fp on ${urepo} ${uitem} (gh write refused?) — dispatching anyway; the goal-checkpoint-c hold will not arm (homelab#2565)" >&2
          fi
        fi
        ;;
    esac
    # <<<REPLAY:dispatch-marker<<<
    # ── HARVEST DISPOSITION (ADR-102 goal container, homelab#207) ─────────────────────────────
    # WHAT THIS DECIDES, AND WHY HERE. Until ADR-102 the harvest step of the merged-closeout play
    # judged two things in prose: where a sprout hangs (under the issue that produced it) and
    # whether it may self-apply `agent-fix`+`agent/queued` (unconditionally, whenever the
    # originating issue carried `Base: goal/**`). Both outlive the thing that authorises them —
    # the 2026-08-09 census caught #195/#211-shaped sprouts self-queueing with no budget left and
    # the goal already closed, and oracle-fleet goal-174 grew three generations 34h post-close
    # with nothing owning the tree. Under ADR-102 a sprout belongs to its goal's POST-LAUNCH
    # bucket and the self-queue right dies with the goal, so both answers are now DETERMINISTIC
    # and computed here — the session is told, never asked (ADR-094).
    #
    # AT DISPATCH, not at emission: exactly one unit is known to be THE dispatched one here (the
    # same reason the state-fp marker sits directly above), so the ancestry probe + budget read
    # cost one unit's worth of calls per scan instead of the emission cap's three.
    #
    # BUCKET CREATION IS IDEMPOTENT and fires at the goal-checkpoint/closeout site, which is where
    # ADR-102 puts it. It fires EARLIER than "at assembly merge" on purpose: deliverable 2 files
    # open-goal sprouts into the bucket, so the container must exist while the goal is still
    # pre-launch. One container per goal either way — the search below is what makes a second call
    # a no-op, not a second bucket.
    #
    # FAIL-CLOSED, EVERY EDGE. No goal ancestor → nothing is emitted and the master-lane harvest
    # stays inert exactly as breaker #1 has always required. Goal closed, budget exhausted, no
    # machine-parsed `Budget:` line, unreadable probe, or a bucket that could not be resolved →
    # `selfqueue=no`. The right to queue is a GRANT from an open funded goal; an unreadable grant
    # is not a grant, and the cost asymmetry is stark (a missed queue costs one human triage, a
    # wrong one costs rides against money that is gone).
    # >>>REPLAY:harvest-disposition>>>
    uharvest=""
    case "$uclause" in
      merged-closeout|goal-checkpoint|arbitrate|changes-requested)
        hslug="${ORG}/${urepo}"; hgoal=""; hbucket=""; hsq=""; hwhy=""
        case "$uclause" in
          # A goal-checkpoint unit IS the goal. Nothing to walk.
          goal-checkpoint) hgoal="${uitem#issue-}" ;;
          # A closeout item is the GOAL itself (the assembly PR's own closeout), a goal CHILD
          # (depth 1), or a sprout of one (depth 2+). Test the item, then climb the native
          # sub-issue chain — `goal_resolve_ancestor` (agents/goal-budget.sh). Testing the ITEM
          # first is what puts the bucket under a goal whose own closeout is the unit; a walk that
          # only looks upward would miss exactly the assembly-merge case ADR-102 names, so this
          # caller passes the item and the launcher pre-flight passes the PARENT (stated there).
          #
          # THE WALK MOVED into the helper (homelab#367): same order, same two reads per hop, same
          # bound of 6, all of it argued where it now lives — beside the sum it feeds. One thing
          # widened: the per-hop read is `--json labels,body` and a machine-readable `Budget:` line
          # ALSO stops the walk, so a funded-but-unlabelled ancestor resolves here too (the reason
          # is at the helper). It moved because agent-session.sh was answering the same question
          # with ONE hop, so this block resolved `goal=278 bucket=295` for rides the launcher was
          # gating against #295 — a bucket with no `Budget:` line, i.e. no gate at all.
          merged-closeout)
            command -v goal_resolve_ancestor >/dev/null 2>&1 || . "${HERE}/goal-budget.sh"
            goal_resolve_ancestor "$hslug" "${uitem#issue-}"
            hgoal="$GB_GOAL" ;;
          # arbitrate and changes-requested are PR-shaped items (pr-<N>). Extract the PR's
          # linked issue from the body (Fixes/Closes/Implements #N), then walk the goal
          # ancestor chain from that issue — same goal_resolve_ancestor call the closeout
          # path uses, one walk (homelab#1381).
          arbitrate|changes-requested)
            hpr="${uitem#pr-}"
            hprjson="$(gh pr view "$hpr" --repo "$hslug" --json body 2>/dev/null || echo '{}')"
            hpr_issue="$(printf '%s' "$hprjson" | jq -r '(.body // "") | capture("(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?<i>[0-9]+)") | .i // ""' 2>/dev/null)" || hpr_issue=""
            if [ -n "$hpr_issue" ]; then
              command -v goal_resolve_ancestor >/dev/null 2>&1 || . "${HERE}/goal-budget.sh"
              goal_resolve_ancestor "$hslug" "$hpr_issue"
              hgoal="$GB_GOAL"
            fi
            ;;
        esac
        if [ -n "$hgoal" ]; then
          hgj="$(gh issue view "$hgoal" --repo "$hslug" --json title,state 2>/dev/null || echo '{}')"
          jq -e . >/dev/null 2>&1 <<<"${hgj:-null}" || hgj='{}'
          hgtitle="$(printf '%s' "$hgj" | jq -r '.title // ""')"
          hgstate="$(printf '%s' "$hgj" | jq -r '.state // "PROBE-FAILED"')"
          # ONE bucket, found by title under the goal's own sub-issue list — the container is a
          # SUB-ISSUE and not a label (operator ruling 2026-08-09: one container, one burn-down
          # anchor), so the sub-issue tree is also where you look it up.
          hbucket="$(gh api "repos/${hslug}/issues/${hgoal}/sub_issues" 2>/dev/null \
            | jq -r '[.[] | select(.title | startswith("post-launch:")) | .number] | first // ""' 2>/dev/null || true)"
          case "$hbucket" in ''|*[!0-9]*) hbucket="";; esac
          if [ -z "$hbucket" ] && [ -n "$hgtitle" ]; then
            # ADR-122 (3) / homelab#1460 leg 4: this is an AUTHORING surface, so it follows the
            # in-pod writer recipe (agents/coordinator/README.md §Authoring an issue body) rather
            # than hand-typing machine lines into prose — PROSE to a file, the machine block
            # stamped by the ONE parser's writer, the writer's own re-read as the gate, then
            # `--body-file`. `Origin` is the goal this container was cut from (block-only, no
            # reader today); no other key is honest for a container the scan mints itself.
            hbbody="${TMPDIR:-/tmp}/post-launch-bucket-${urepo}-${hgoal}.md"
            printf '%s\n' \
              "Post-launch bucket for goal #${hgoal} — created by \`agents/coordinator-scan.sh\`, not by a session (ADR-102, homelab#207)." \
              "" \
              "**What lands here.** Every sprout harvested from a review of a PR descended from this goal. Assembly merge is a MIDPOINT, not the end: the goal keeps shipping to production at its own pace, and this issue is the one container that work hangs off — so the burn-down is a query, not archaeology." \
              "" \
              "**Children base \`master\`.** The goal branch dies at the assembly squash; goal identity is this issue plus its \`Budget:\` line, never the branch. Children here therefore carry NO \`Base:\` line." \
              "" \
              "**They spend the goal's money.** This bucket is a sub-issue of the goal, so its children are goal DESCENDANTS and the launcher pre-flight already counts them against the goal's \`Budget:\` (\`agents/goal-budget.sh\`). A sprout self-queues only while the goal is OPEN and that sum still fits; otherwise it lands here inert for human triage." \
              "" \
              "Closing this issue does not close the goal, and closing the goal kills this tree with it (ADR-102 terminals)." \
              > "${hbbody}.prose" 2>/dev/null || true
            hburl=""
            # THE GATE (README step 3): a body the writer cannot re-read is NEVER posted. `set`
            # exit 2 or `json` exit 2 ⇒ no create — rule #6, never fail INTO a write; the goal is
            # simply bucket-less for this tick and the next scan retries.
            if python3 "$IB_PY" set "Origin=${hslug}#${hgoal}" < "${hbbody}.prose" > "$hbbody" 2>/dev/null \
               && python3 "$IB_PY" json < "$hbbody" >/dev/null 2>&1; then
              hburl="$(gh issue create --repo "$hslug" --title "post-launch: ${hgtitle}" --body-file "$hbbody" 2>/dev/null || true)"
            else
              echo "  ⚠ harvest: the post-launch bucket body for goal #${hgoal} (${hslug}) does not survive its own re-read (agents/issue_body.py) — NOT posted; the next scan retries" >&2
            fi
            hbucket="${hburl##*/}"
            case "$hbucket" in ''|*[!0-9]*) hbucket="";; esac
            if [ -n "$hbucket" ]; then
              # Native sub-issue edge, the same call the harvest and decompose plays make — the
              # lineage is read by machinery (the budget walk above all), so prose will not do.
              hbid="$(gh api "repos/${hslug}/issues/${hbucket}" 2>/dev/null \
                       | jq -r '.id // ""' 2>/dev/null || true)"
              if [ -z "$hbid" ] || ! gh api -X POST "repos/${hslug}/issues/${hgoal}/sub_issues" \
                   -F sub_issue_id="$hbid" >/dev/null 2>&1; then
                # An UNPARENTED bucket is worse than none: its children would sit outside the
                # goal's descendant walk and spend money the budget gate cannot see.
                echo "  ⚠ harvest: bucket #${hbucket} created but NOT linked under goal #${hgoal} (${hslug}) — its children would escape the budget walk; link it by hand" >&2
                hbucket=""
              else
                # ADR-122 (4): the bucket is a CONTAINER, permanently out of the goal's
                # completion scope — so it is dispositioned `deferred` at birth, by the only
                # non-session writer of the store (`by=bucket`). This is what dissolves #933's
                # `post-launch:` TITLE exception into an ordinary disposition; the title test in
                # the goal lane survives only as the belt for buckets created before this line.
                python3 "${HERE}/epic_dispositions.py" set "$hslug" "$hgoal" "$hbucket" deferred --by bucket >/dev/null 2>&1 \
                  || echo "  ⚠ harvest: bucket #${hbucket} could not be dispositioned on goal #${hgoal} (${hslug}) — the goal lane's post-launch: title belt still excludes it; the next checkpoint can rule it" >&2
              fi
            fi
          fi
          # ── v1.2 (ADR-106 (2)+(3)) — harvest APPENDS, never mints ─────────────────────────
          # The selfqueue GRANT is retired: 52 of 52 goal-#278 inflow edges were worker/ride-
          # authored issues minted per-event, which is the debt the store exists to batch. A
          # closeout's findings now APPEND to the goal's findings store (agents/goal-findings.sh)
          # and the CHECKPOINT is the one minting moment — budget-gated THERE (goal_budget_read
          # moved into that play; children parent to their ORIGINATING issue, the bucket back to
          # post-assembly strays only). A dead goal's findings land inert, as ever.
          # homelab#1381: arbitrate and changes-requested units also carry harvest=store|inert
          # so a follow-up-class finding on a goal child routes through the findings store
          # instead of landing inert with no reader.
          if [ "$uclause" = "merged-closeout" ] || [ "$uclause" = "arbitrate" ] || [ "$uclause" = "changes-requested" ]; then
            if [ "$hgstate" != "OPEN" ]; then
              hsq="inert"; hwhy="goal #${hgoal} is ${hgstate} — findings from a dead goal land inert (ADR-102 terminals)"
            else
              hsq="store"; hwhy="v1.2: findings APPEND to the store; minting is the checkpoint's, budget-gated there (ADR-106 (3))"
            fi
          fi
          uharvest=" goal=${hgoal}${hbucket:+ bucket=${hbucket}}${hsq:+ harvest=${hsq}}"
          echo "  harvest disposition (ADR-106): ${urepo} ${uitem} → goal #${hgoal}, bucket ${hbucket:-UNRESOLVED}${hsq:+, harvest ${hsq}}${hwhy:+ — ${hwhy}}"
        fi
        ;;
    esac
    # <<<REPLAY:harvest-disposition<<<
      # ADR-125 per-dispatch latch probe. The pass-level probe above this block covers the FIRST
      # spawn; every SUBSEQUENT one must re-ask, because the latch is the fleet ceiling and a
      # `limited` verdict between two lanes must stop the pass rather than let the walk keep
      # spending. A limited verdict ends the pass for every remaining lane, and says so.
      # `dispatches_done` counts pods this pass actually CREATED, so an FU-146 exit-3 does not
      # arm it: that refusal means a racing dispatcher's pod already exists and OUR pass spent
      # nothing, so charging it a latch probe would defer real work on someone else's spend.
      if [ "$dispatches_done" -gt 0 ]; then
        # #439 leg 3: re-ASK the ladder, not the Anthropic boolean — a pass that started on the
        # subscription may continue on Go (or vice versa), and only BOTH-latched ends it. The
        # re-pick re-derives cmodel, so a rail change between lanes reaches the dispatch below.
        if ! DISPATCH_RAIL="$(coordinator_rail)"; then
          echo "  capacity: BOTH rails limited (FU-088) — the fleet ceiling ends this pass; remaining lanes are not walked (level-triggered; next scan re-checks)."
          latch_limited=1; lane_done=1
          continue
        fi
        cmodel="$(stacks_json | jq -r --arg n "$name" '.stacks[]|select(.name==$n)|.coordinatorModel // "sonnet"')"
        cmodel="$(dispatch_model "$uclause" "$DISPATCH_RAIL" "$name" "$cmodel")"
        case "$DISPATCH_RAIL" in
          opencode-go/*)
            if goal_lane_defers "$uclause" "$DISPATCH_RAIL" "$name"; then
              echo "  goal lane: ${urepo} ${uitem} (${uclause}) NOT dispatched on the Go rail — its class pins claude/fable; deferring on capacity"
              item_class_push "$urepo" "$uitem" "deferred-capacity" "machine"
              tried_units="${tried_units} ${unit}"
              continue
            fi
            ;;
        esac
      fi
      echo "→ dispatching item unit for ${name}: ${urepo} ${uitem} (${uclause}${uclass:+, class ${uclass}}${uparent:+, child of goal #${uparent}}, model ${cmodel}, wip ${uwip})…"
      # FU-080 perStack: under a stack-scoped instance the item session runs in the loop home
      # (<stack>-agents, SA agentstack-loop, broker git creds) instead of agent-coordinator.
      # FU-145/ADR-106 (5): the launcher DETACHES at pod-Ready — the dispatch phase below is pod
      # spin-up, not the streamed ride, and the `coordinator-scan` mutex now spans only the
      # deterministic pass (the pod uploads, pushes its own session row, rings the doorbell itself).
      dispatch_phase "$mainrepo" "$uclause" "${uclass:-}" "$lbase"   # FU-160: the ring→scan and scan rows close on the same boundary; ADR-125: the lane keys the wake series
      scan_phase dispatch
      # ── FU-146 exit-3 dispatch gate (racing dispatcher won): report, retry next unit ─────────
      # When `coordinator-session.sh` exits with 3, the item pod exists and a racing dispatcher
      # won the (repo, item) key. The refusal is CORRECT; its rendering as a red workflow is
      # the problem — 34 red workflows in 16h bury 4 real failures. Retry the next unit (or
      # exit 0 if none); never propagate exit 3 as the scan's exit code.
      # FU-199: if this c4c5-redispatch unit has a resumable branch from an AGENT_STRIKE: +
      # Resumable branch pushed: comment, carry it so the coordinator session resumes with
      # --work-branch <branch> (never a restart).
      # >>>REPLAY:fu146-resumable-match>>>
      uworkbranch=""
      if [ "$uclause" = "c4c5-redispatch" ] && [ -n "${resumable_branches:-}" ]; then
        # FU-199 (folded in, 2026-09-20): the list is NEWLINE-separated and read with
        # `IFS= read -r`, so a value carrying whitespace or a glob character can neither
        # word-split nor expand — the old `for rb_entry in $resumable_branches` did both, which is
        # how the #1780 dispatch arrived carrying `work-branch=**`. The assignment below is quoted.
        while IFS= read -r rb_entry; do
          [ -n "$rb_entry" ] || continue
          rb_n="${rb_entry%%=*}"
          rb_branch="${rb_entry#*=}"
          # match on repo#number — the bare-number match was the cross-repo collision
          if [ "${urepo}#${uitem#issue-}" = "$rb_n" ]; then
            uworkbranch=" work-branch=${rb_branch}"
            break
          fi
        done <<< "$resumable_branches"
      fi
      # <<<REPLAY:fu146-resumable-match<<<
      # ADR-126 v1.3.1 (homelab#1423): a goal-checkpoint unit carries the goal lane's theme
      # nominations (`themes=<surface>:a+b;…`) and completed themes (`theme-complete=n+m`) from
      # the `goal_theme_side` map, the way `uharvest` carries the harvest disposition — read at
      # the confirmed-dispatch site, keyed on (repo, item), appended to the `--item` string.
      uthemes=""
      if [ "$uclause" = "goal-checkpoint" ]; then
        for entry in ${goal_theme_side:-}; do
          case "$entry" in "${urepo}:${uitem}:"*) uthemes="${uthemes} ${entry#"${urepo}:${uitem}:"}" ;; esac
        done
      fi
      # ADR-162: an `unarmed-major` unit names its class (`bump-class=automerge|deps-review`) from the
      # `um_lane_side` map, the way `uthemes` rides above — same (repo, item) key, same site.
      # >>>REPLAY:unarmed-major-lane-item>>>
      ulane=""
      if [ "$uclause" = "unarmed-major" ]; then
        for entry in ${um_lane_side:-}; do
          case "$entry" in "${urepo}:${uitem}:"*) ulane=" bump-class=${entry#"${urepo}:${uitem}:"}" ;; esac
        done
      fi
      # <<<REPLAY:unarmed-major-lane-item<<<
      dispatch_rc=0
      bash "${HERE}/coordinator-session.sh" --stack "$name" --repos "${repos% }" --main-repo "$mainrepo" \
        --model "$cmodel" ${LOOP_NS:+--loop-ns "$LOOP_NS"} --wip "$uwip" --detach \
        --item "repo=${urepo} item=${uitem} clause=${uclause}${uclass:+ class=${uclass}}${uparent:+ parent=${uparent}}${uworkbranch}${uharvest}${uthemes}${ulane}" \
        || dispatch_rc=$?
      if [ $dispatch_rc -eq 3 ]; then
        echo "  FU-146: exit 3 — ${name}/${urepo}/${uitem} taken by racing dispatcher; trying next unit"
        tried_units="${tried_units} ${unit}"
        # Continue the retry loop (stay in THIS LANE's while, re-find a unit). A racing dispatcher
        # took this unit, not the lane's turn — the lane keeps its dispatch if another unit in it
        # is dispatchable, and falls to "nothing dispatchable" if none is.
      elif [ $dispatch_rc -ne 0 ]; then
        # PR#915 review (2026-08-26 07:45Z finding): the batch accumulator dies with the process —
        # flush the tick's classified rows BEFORE the hard exit, or every stack already scanned
        # this pass loses its agent_item_class series whenever one dispatch hard-fails (the
        # pre-batch behavior was push-per-item and never had this window). Idempotent: the flush
        # clears the accumulator, so the ordinary end-of-pass flush becomes a no-op.
        # >>>REPLAY:scan-early-flush>>>
        item_class_flush
        exit $dispatch_rc
        # <<<REPLAY:scan-early-flush<<<
      else
        # Success — ONE unit per lane per pass (ADR-125). `dispatch_succeeded` now means "this pass
        # dispatched at least once"; the walk moves on to the NEXT LANE rather than ending the pass.
        dispatch_succeeded=1
        dispatches_done=$((dispatches_done + 1))
        lane_done=1
      fi
      scan_phase deterministic
      done
    done
    # <<<REPLAY:fu146-dispatch-loop<<<
  else
    echo "  run it (interactive, supervised):"
    echo "    devbox run coordinator-session -- --stack ${name} --repos \"${repos% }\" --main-repo ${mainrepo} --tick"
  fi
done

# >>>REPLAY:clause-coverage>>>
# ── CLAUSE COVERAGE (Goal #2273 acceptance row 1, homelab#2280) ────────────────────────────────
# Every admissible issue state is owned by EXACTLY ONE scan clause. This block runs the REAL
# clause selectors — lifted from this file by sentinel, never a retyped copy — over each
# enumerated state and exits 1 when a state matches zero clauses or more than one.
#
# THE CLAUSE SET (issue-level; each entry names the sentinel its predicate is lifted from):
#   queued-dispatch  ← >>>REPLAY:queued-derivation>>>     agent/queued ∧ ¬direction-change ∧ ¬agent/error
#   c4c5-redispatch  ← >>>REPLAY:c4c5-selector>>>         agent/in-progress (abandoned), over >>>REPLAY:inprog-selector>>>
#   review-phantom   ← >>>REPLAY:review-only-selector>>> ∧ ¬frozen   (the IL-T27 belt's candidate)
#   frozen-open-pr   ← >>>REPLAY:frozen-pr-selector>>>    armed ∧ bot-APPROVED ∧ ci green ∧ BEHIND ∧ unmoved (IL-T28/#2281)
#
# ENUMERATED STATES (one issue each in the fixture world; the row names the clause that owns it):
#   queued / queued-goal / in-progress / review / review-no-fix (#2164) / review-frozen (r7 F1)
# LISTED STATES (no clause owns them BY DESIGN — terminal or human gate; not enumerated):
#   blocked (human gate) / error (FU-069 breaker) / done (terminal)
#
# The assertion is the exit code: 0 iff every enumerated state matched exactly one clause.
if [ "${CC_RUN:-}" = "1" ]; then
  cc_world="${REPLAY_WORLD:?clause-coverage needs REPLAY_WORLD}"
  cc_issues="$(cat "$cc_world/gh/issue-list.json")"
  cc_prs="$(cat "$cc_world/gh/pr-list.json")"
  cc_bodies="$(jq -c '[.[].body // ""]' <<<"$cc_prs")"
  # ── run the REAL selectors (lifted blocks; no retyped copy) ──
  cc_queued="$(jq -r '.[].number' <<<"${queued:-[]}")"
  cc_inprog="$(jq -c "$inprog_jq" <<<"$cc_issues")"
  cc_review="$(jq -r '.[].number' <<<"$(jq -c "$review_only_jq" <<<"$cc_issues")")"
  # `pods` = "" — the enumerated in-progress state is the ABANDONED one (no live pod for the
  # issue); a live-pod in-progress issue is skipped by the merged #2305 per-issue liveness and is
  # not a phantom state, so it is not enumerated here (c4c5-pod-liveness pins that axis).
  cc_c4c5="$(jq -r --argjson bodies "$cc_bodies" --arg cg "" --arg gb "" --arg db "" --arg sess "" \
    --arg pods "" "$C4C5_SEL"' | .number' <<<"$cc_inprog")"
  cc_frozen="$(jq -r --argjson prs "$cc_prs" --arg done "" "$FROZEN_PR_SEL" \
    <<<"$(jq -c "$review_only_jq" <<<"$cc_issues")" | cut -d'|' -f1)"
  # ── ownership: which clauses select this issue number ──
  cc_has() { case " $(printf '%s' "$1" | tr '\n' ' ') " in *" $2 "*) return 0;; *) return 1;; esac; }
  cc_owners() {
    local n="$1" out=""
    if cc_has "$cc_queued" "$n"; then out="$out queued-dispatch"; fi
    if cc_has "$cc_c4c5"   "$n"; then out="$out c4c5-redispatch"; fi
    if cc_has "$cc_frozen" "$n"; then out="$out frozen-open-pr"; fi
    if cc_has "$cc_review" "$n" && ! cc_has "$cc_frozen" "$n"; then out="$out review-phantom"; fi
    printf '%s' "${out# }"
  }
  cc_fail=0
  for cc_row in "queued:80" "queued-goal:81" "in-progress:82" "review:83" "review-no-fix:84" "review-frozen:85"; do
    cc_name="${cc_row%%:*}"; cc_num="${cc_row#*:}"
    cc_own="$(cc_owners "$cc_num")"
    cc_n=0; [ -n "$cc_own" ] && cc_n="$(printf '%s\n' $cc_own | wc -l | tr -d ' ')"
    printf 'STATE %s (#%s): %s clause(s) — %s\n' "$cc_name" "$cc_num" "$cc_n" "${cc_own:-none}"
    [ "$cc_n" = 1 ] || cc_fail=1
  done
  for cc_row in "blocked:86" "error:87" "done:88"; do
    cc_name="${cc_row%%:*}"; cc_num="${cc_row#*:}"
    cc_own="$(cc_owners "$cc_num")"
    printf 'LISTED %s (#%s): no clause owns this by design — %s\n' "$cc_name" "$cc_num" "${cc_own:-none}"
    [ -z "$cc_own" ] || cc_fail=1
  done
  if [ "$cc_fail" = 0 ]; then
    printf 'CLAUSE-COVERAGE: OK — every enumerated state matches exactly one clause\n'
  else
    printf 'CLAUSE-COVERAGE: FAIL — a state matched zero clauses or more than one\n'
    exit 1
  fi
fi
# <<<REPLAY:clause-coverage<<<

# FU-176, one scope level up (PR #915 review): SCAN_PHASE_NS is process-fixed at the top of this
# file, so a per-stack flush would POST every stack to the SAME job=agent_board,namespace=<ns>
# group and pushgateway's replace-by-metric-name semantics would leave only the last stack's rows.
# Accumulate across the whole pass and flush ONCE, here, after the stacks loop.
item_class_flush --pass-complete

[ -n "$any_work" ] || echo "no stack has actionable work — nothing to spawn (no LLM woken)."
