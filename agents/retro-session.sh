#!/usr/bin/env bash
# retro-session — assemble a retro (or cross-review) brief and launch one CELL of it.
#
# A retro run (FU-058 run-3 shape) = two cells off the SAME brief, then cross-review swapped. A
# CELL is a harness; the MODEL is the agent-gateway's (operator ruling 2026-11-01, FU-270):
#   bash agents/retro-session.sh platform --cell claude --ledger /tmp/ledger.json
#   bash agents/retro-session.sh platform --cell goose  --ledger /tmp/ledger.json
#   # harvest both reports into docs/agents/retros/, then:
#   bash agents/retro-session.sh platform --cell goose --review docs/agents/retros/<date>-platform-r3-opus.md
#
# EVERY stack `retro_project` maps: each cell is ONE `POST /sessions` admission for role `retro`
# (agent-session.sh under AGENT_GATEWAY=sessions; the harness narrows the walk to its dialect — the
# brief's --run command is harness-literal), and the ride log carries the model the gateway SERVED
# (the helper's `→ gateway(sessions): dispatch <model> [...]` line), which is what the harvest names
# the report after. Two cells = two independent admissions: if the policy serves the same model
# twice, the report names say so — nothing here forces them apart. The controlled two-model
# comparison is given up (operator ruling 2026-11-01). `<harness>:<model>` is refused: the gateway
# owns the model. A cell the gateway does not admit does not run: it ends with the hand-off's status.
#
# The caller is this pod's projected gateway token. Where none is readable (a jail run) the launcher
# mints `agent-coordinator:agent-coordinator` (AGENT_GATEWAY_CALLER_SA overrides it), and
# AGENT_GATEWAY_URL must point at a port-forward to svc/agent-gateway in ns agent-egress.
#
# Templates: docs/agents/retros/BRIEF.md + CROSS-REVIEW.md (committed, versioned — the brief
# IS the retro's spec; edit it there, never inline). This script only substitutes
# placeholders and delegates the pod to agents/agent-session.sh (--harness/--model do the
# axis composition; ADR-094 — the launcher owns dispatch, the LLM never assembles it).
#
# Hand-supervised by design (first runs doctrine). A cell holds no key and rides the gateway's
# admission. Guardrails the OPERATOR still owns:
#   - WIP: the pod runs in the stack's fixer namespace and MAY hold its WIP slot
#     (FU-058 P3 wants retro outside the fixer ns — not built yet): launch when the queue
#     is idle, or accept delaying a queued fix.
#   - a deferred or refused admission is by design — re-launch later; never bypass.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RETROS="$HERE/../docs/agents/retros"
# The 128KiB per-argv-element ceiling (homelab#242). THIS script is where it was first hit live
# (8rvhd, 2026-08-11): the brief travels base64'd inside the single `--run` string handed to
# agent-session.sh, so the exec below is the first execve() big enough to fail.
. "$HERE/argv-guard.sh"
# The stack→(PROJECT, MAIN_REPO) map — shared with retro-argo.yaml's guard (homelab#588),
# so it has one home instead of two copies.
. "$HERE/retro-project.sh"

STACK="${1:?usage: retro-session <stack> --cell <harness> (--ledger <json> | --review <report.md>) [--deep-dive-k N]}"
shift
CELL="" LEDGER="" REVIEW="" K=8
while [ $# -gt 0 ]; do case "$1" in
  --cell)        CELL="$2"; shift 2;;
  --ledger)      LEDGER="$2"; shift 2;;
  --review)      REVIEW="$2"; shift 2;;
  --deep-dive-k) K="$2"; shift 2;;
  --series)      SERIES="$2"; shift 2;;
  *) echo "unknown flag $1" >&2; exit 2;;
esac; done
[ -n "$CELL" ] || { echo "FATAL: --cell <harness> required (e.g. claude, goose)" >&2; exit 2; }
# The SERIES (homelab#3140): unset = the stack's own loop retro (series name == stack; BRIEF.md,
# `<stack>-rN` numbering). A named series rides the stack repo's `.agents/<series>.md` through the
# SERIES-BRIEF.md pointer and numbers its reports `<series>-rN`. Validated as the pipeline does
# (retro_pipeline.py --series) — it becomes a filename, a branch and a pushgateway label.
SERIES="${SERIES:-$STACK}"
[[ "$SERIES" =~ ^[a-z0-9-]+$ ]] || { echo "FATAL: --series '${SERIES}' must match [a-z0-9-]+" >&2; exit 2; }
SERIES_BRIEF=""; [ "$SERIES" = "$STACK" ] || SERIES_BRIEF=1
# A series' brief ends in a PR on the stack repo, so its ride carries `pr-open` on PATH (ADR-157:
# the one way a ride opens a PR; agent-session.sh renders it for a --run ride on this flag).
# >>>REPLAY:retro-series-identity>>>
[ -z "$SERIES_BRIEF" ] || export AGENT_PR_OPEN=1
# ...and that PR, plus the issues its brief files, need WRITE on the stack repo. The fleet-wide
# read-only retro token (RETRO_GH_SECRET, retro-git.yaml) exists for the loop retro's cross-stack
# deep-dives. A series reads only its own stack repo, so it drops that mount and keeps the broker:
# the stack repo's worker token (agent-git-<repo>: contents/pull_requests/issues write), the same
# identity the namespace's fixer rides hold (operator ruling 2026-11-07, homelab#3140).
[ -z "$SERIES_BRIEF" ] || unset RETRO_GH_SECRET
# <<<REPLAY:retro-series-identity<<<
# >>>REPLAY:retro-cell-path>>>
HARNESS="${CELL%%:*}"
# The gateway owns the model (FU-270), so a cell that names one is a contradiction, refused before
# anything is assembled.
case "$CELL" in *:*)
  echo "FATAL: --cell ${CELL} names a model — the gateway serves the model for role retro (FU-270); pass the harness only (--cell ${HARNESS})" >&2
  exit 2;;
esac
# <<<REPLAY:retro-cell-path<<<
retro_project "$STACK" || exit 2

# Next run id from the harvested reports (rN numbering is per-SERIES; series == stack by default).
LAST=$(ls "$RETROS" 2>/dev/null | grep -oE "${SERIES}-r[0-9]+" | grep -oE '[0-9]+$' | sort -n | tail -1 || true)
RUN_ID="r$(( ${LAST:-0} + 1 ))"
# The transcript/task key: `retro-rN` for the stack's own retro (unchanged), `retro-<series>-rN`
# for a named series, so two series on one stack never share a capture prefix (homelab#3140).
TASK_KEY="retro-${SERIES_BRIEF:+${SERIES}-}${RUN_ID}"
# >>>REPLAY:retro-window-run-id>>>
# Published coverage advances independently of report-PR merge; the frozen run id wins.
if [ -n "${LEDGER:-}" ]; then
  [ -f "$LEDGER" ] || { echo "FATAL: --ledger $LEDGER: no such file (the frozen evidence bundle)" >&2; exit 2; }
  FROZEN_RUN=$(python3 - "$LEDGER" <<'PYRUN'
import json, re, sys
value = json.load(open(sys.argv[1]))
run_id = value.get("run_id", "") if isinstance(value, dict) else ""
if run_id and not re.fullmatch(r"r[1-9][0-9]*", run_id):
    raise SystemExit("invalid frozen run id")
print(run_id)
PYRUN
)
  [ -z "$FROZEN_RUN" ] || RUN_ID="$FROZEN_RUN"
fi
# <<<REPLAY:retro-window-run-id<<<


# Harness-source excerpts: the artifacts findings may target. Fabricators invent APIs exactly
# where they can't read the target (run-2 evidence) — feed the real text.
HARNESS_SRC=$(mktemp)
for f in "$HERE/coordinator/README.md" "$HERE/estimate_budget.py"; do
  [ -f "$f" ] && { printf '### %s (excerpt)\n```\n' "$(basename "$f")"; sed -n '1,60p' "$f"; printf '```\n\n'; } >> "$HARNESS_SRC"
done

BRIEF=$(mktemp /tmp/retro-brief-XXXX.md)
if [ -n "$REVIEW" ]; then
  [ -f "$REVIEW" ] || { echo "FATAL: --review $REVIEW not found" >&2; exit 2; }
  # Content floor (homelab#590, shared with retro-argo.yaml's self-check + harvest — ONE helper,
  # three callers): a cross-review dispatched against a content-free report reviews nothing, and
  # the empty-skeleton shape (a landed report that is only the template's headings) would sail
  # straight past a bare `[ -f ]` check and spend a paid ride reviewing nine lines of nothing.
  REVIEW_FLOOR_OUT="$(mktemp)"; REVIEW_FLOOR_REASON="$(mktemp)"
  if ! bash "$HERE/retro-report-floor.sh" "$REVIEW" "$REVIEW_FLOOR_OUT" report 2>"$REVIEW_FLOOR_REASON"; then
    echo "FATAL: --review $REVIEW does not meet the content floor ($(cat "$REVIEW_FLOOR_REASON")) — a cross-review of it would review nothing." >&2
    rm -f "$REVIEW_FLOOR_OUT" "$REVIEW_FLOOR_REASON"
    exit 1
  fi
  rm -f "$REVIEW_FLOOR_OUT" "$REVIEW_FLOOR_REASON"
  python3 - "$RETROS/CROSS-REVIEW.md" "$BRIEF" "$STACK" "$RUN_ID" "$MAIN_REPO" "$REVIEW" <<'PY'
import sys
tpl, out, stack, run_id, repo, report = sys.argv[1:]
t = open(tpl).read()
t = t.replace("{{STACK}}", stack).replace("{{RUN_ID}}", run_id).replace("{{MAIN_REPO}}", repo)
t = t.replace("{{REPORT}}", open(report).read())
open(out, "w").write(t)
PY
  FIRST_MSG="Read /tmp/retro-brief.md and execute it exactly. Your final message must contain the complete review between the markers it specifies."
elif [ -n "$SERIES_BRIEF" ]; then
  # A named series (homelab#3140): the brief is the STACK repo's `.agents/<series>.md`, read by the
  # ride in its own checkout; what travels is SERIES-BRIEF.md — the pointer plus the report
  # contract the harvest reads. No ledger text, no harness excerpts: the series reads its own data.
  [ -f "${LEDGER:-}" ] || { echo "FATAL: --ledger <frozen bundle> required (it freezes the run id; retro-argo.yaml's guard writes it)" >&2; exit 2; }
  python3 - "$RETROS/SERIES-BRIEF.md" "$BRIEF" "$STACK" "$SERIES" "$RUN_ID" "$MAIN_REPO" <<'PY'
import sys
tpl, out, stack, series, run_id, repo = sys.argv[1:]
t = open(tpl).read()
t = t.split("-->", 1)[1].lstrip()  # strip the template header comment
for a, b in [("{{STACK}}", stack), ("{{SERIES}}", series), ("{{RUN_ID}}", run_id), ("{{MAIN_REPO}}", repo)]:
    t = t.replace(a, b)
open(out, "w").write(t)
PY
  FIRST_MSG="Read /tmp/retro-brief.md and execute it exactly. Your final message must contain the complete report between the markers it specifies."
else
  [ -f "${LEDGER:-}" ] || { echo "FATAL: --ledger <pain-ranked json> required for the retro leg (assemble from the FU-057 ledger)" >&2; exit 2; }
  python3 - "$RETROS/BRIEF.md" "$BRIEF" "$STACK" "$RUN_ID" "$MAIN_REPO" "$LEDGER" "$K" "$HARNESS_SRC" <<'PY'
import sys
tpl, out, stack, run_id, repo, ledger, k, src = sys.argv[1:]
t = open(tpl).read()
t = t.split("-->", 1)[1].lstrip()  # strip the template header comment
for a, b in [("{{STACK}}", stack), ("{{RUN_ID}}", run_id), ("{{MAIN_REPO}}", repo),
             ("{{DEEP_DIVE_K}}", k), ("{{LEDGER_JSON}}", open(ledger).read().strip()),
             ("{{HARNESS_SRC}}", open(src).read())]:
    t = t.replace(a, b)
open(out, "w").write(t)
PY
  FIRST_MSG="Read /tmp/retro-brief.md and execute it exactly. Your final message must contain the complete report between the markers it specifies."
fi
rm -f "$HARNESS_SRC"
grep -q '{{' "$BRIEF" && { echo "FATAL: unsubstituted placeholder in $BRIEF" >&2; exit 1; }

# The brief travels the proven in-pod materialization path (agent-session.sh's own recipe
# pattern): base64 into the run command, decoded to /tmp/retro-brief.md inside the pod.
BRIEF_B64=$(base64 -w0 <"$BRIEF")
DECODE="printf '%s' '${BRIEF_B64}' | base64 -d > /tmp/retro-brief.md"
# GOOSE_MAX_TOKENS as a command-prefix env — it must exist in the POD, not this shell
# (cures the -32602 truncation, run-2 ops lesson).
case "$HARNESS" in
  goose)  RUN="${DECODE}; GOOSE_MAX_TOKENS=16384 goose run --text '${FIRST_MSG}'";;
  claude) RUN="${DECODE}; claude -p --dangerously-skip-permissions --max-turns \${CLAUDE_MAX_TURNS:-200} '${FIRST_MSG}'";;
  *) echo "FATAL: harness '$HARNESS' not wired here (opencode: add when its retro cell is first used)" >&2; exit 2;;
esac

# The hand-off below passes $RUN as ONE argv element, so it is the execve() that fails first — and
# it fails with `Argument list too long` from the exec'ing shell, which names neither the brief nor
# the limit (homelab#242; that is verbatim what 8rvhd's operator saw).
# >>>REPLAY:retro-payload-ceiling>>>
if ! argv_guard "the retro --run payload for ${STACK} ${RUN_ID} (brief ${BRIEF})" "$RUN"; then
  printf '  REFUSED before the hand-off to agent-session.sh — no pod was created.\n' >&2
  printf '  Shrink the brief: the ledger slice is bounded worst-K (retro-argo.yaml), so the growable inputs are\n' >&2
  printf '  --deep-dive-k, the HARNESS_SRC excerpts, and (on a cross-review leg) the report being reviewed.\n' >&2
  exit 1
fi
# <<<REPLAY:retro-payload-ceiling<<<

# ── The gateway cell (FU-270) ────────────────────────────────────────────────────────────────────
# ONE admission for role `retro` through agent-session.sh's gateway-sessions block (the shared
# helper agents/gateway-admit.sh — no second copy of admission here): no --model (the gateway's),
# --harness explicit (the --run above is harness-literal, so the walk is narrowed to its dialect),
# no key (the gateway holds the credentials). The ride log's `→ gateway(sessions): dispatch <model>`
# line is the served-model record the harvest names the report after. The caller is THIS pod's
# projected ServiceAccount token (retro-argo.yaml's gateway-token volume; agent-coordinator); with no
# readable token file (a jail run) that same account is named for agent-session.sh to mint.
# The cell ends with the hand-off's exit status, whatever it is: a defer or a refusal fails the cell
# (its sibling + harvest still run) and nothing runs after it.
# >>>REPLAY:retro-gateway-cell>>>
echo "→ ${STACK} ${RUN_ID} cell ${HARNESS} (role retro — the gateway serves the model) — brief $BRIEF ($(wc -c <"$BRIEF") bytes)"
echo "→ harvest: report goes to $(date +%F)-${SERIES}-${RUN_ID}-<served model>.md via PR (retro-argo.yaml reportRepo/reportDir)"
[ -r "${AGENT_GATEWAY_CALLER_TOKEN_FILE:-/var/run/secrets/agent-gateway/token}" ] \
  || export AGENT_GATEWAY_CALLER_SA="${AGENT_GATEWAY_CALLER_SA:-agent-coordinator/agent-coordinator}"
_gw_rc=0
AGENT_GATEWAY=sessions AGENT_GATEWAY_ROLE=retro \
  bash "$HERE/agent-session.sh" "$PROJECT" \
    --harness "$HARNESS" \
    --task "${TASK_KEY}${REVIEW:+-xrev}" \
    --run "$RUN" || _gw_rc=$?
exit "$_gw_rc"
# <<<REPLAY:retro-gateway-cell<<<
