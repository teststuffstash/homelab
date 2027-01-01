#!/usr/bin/env bash
# coordinator-session — run Claude Code as the coordinator in a scoped pod, and attach.
#
# The coordinator is the cockpit's brain (brief: agents/coordinator/README.md). This launcher is the
# sibling of agent-session.sh: where that spawns a per-PROJECT *worker* pod, this spawns the single
# *coordinator* pod — Claude Code, the homelab repo cloned in, subscription auth, and a ServiceAccount
# scoped (rbac.yaml) to spawn workers + mint per-session budget keys. A coordinator session is headless
# and admitted by the agent-gateway per stack; the interactive modes (bare, --tick, --seed), a session
# with no --stack and a --stack outside the gateway's set are refused before a pod exists.
#
#   bash agents/coordinator-session.sh --stack <s> --run "Do one reconcile pass over open agent-fix issues."
#       → headless: `claude -p` runs one pass and the pod self-terminates.
#   bash agents/coordinator-session.sh --stack <s> --run-tick
#       → headless one tick with the canonical prompt — what the eventual reflex CronJob calls.
#   bash agents/coordinator-session.sh --item "repo=<r> item=<k> clause=noop-rerun" --detach \
#       --launch "<project> --task <k> --round <r> --work-branch <b> --recipe <path>"
#       → NO claude: the item pod runs `agents/agent-session.sh <that argv>` and nothing else — the
#         scan's deterministic re-run of a no-op round (homelab#1910). Same SA, gateway token, knob
#         env, WIP limit and item-keyed atomic gate as an item session; no model, no rail, no latch.
#
# Bootstrap once (see agents/coordinator/README.md §Bootstrap):
#   kubectl --kubeconfig tofu/kubeconfig apply -f agents/coordinator/rbac.yaml
#   kubectl --kubeconfig tofu/kubeconfig apply -f agents/coordinator/claude-token.yaml   # ESO → coordinator-claude
#   kubectl --kubeconfig tofu/kubeconfig apply -f agents/coordinator/git-token.yaml      # ESO → coordinator-git
#   # the image is built+pushed by CI in the teststuffstash/agent-coordinator repo — no manual build.
#   # LLM auth: the session's address, token and model come from the agent-gateway's admission, made
#   # in-pod (FU-270; the coordinator-gateway-session block). It waits when it cannot be admitted.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# Jail (cockpit) uses tofu/kubeconfig; inside the reflex pod the file doesn't exist (gitignored,
# absent from the clone) — fall back to the pod ServiceAccount, same pattern as agent-session.sh.
# First exercised by the first autonomous C4/C5 spawn (meta-7): the hardcoded path killed the tick.
if [ -f "${HERE}/../tofu/kubeconfig" ]; then KUBE="--kubeconfig ${HERE}/../tofu/kubeconfig"; else KUBE=""; fi
# kubectl isn't on the bare jail PATH (devbox/nix tool); fall back to the devbox profile.
KUBECTL="$(command -v kubectl || true)"
[ -n "$KUBECTL" ] || KUBECTL="${HERE}/../.devbox/nix/profile/default/bin/kubectl"

# The canonical reconcile-TICK prompt — the exact instruction a future coordinator reflex (a CronJob,
# the LLM sibling of review-reflex.sh) would inject each tick. Kept here as ONE source of truth so an
# interactive first-run (--tick) and the eventual headless reflex (--run-tick) use identical wording.
# Level-triggered, covers BOTH lanes (agent-fix issues + the coordinator-owned `major` devbox PRs).
TICK_PROMPT="You are running IN the coordinator pod: tools (gh/kubectl/python3/jq) are on PATH and called directly — there is NO devbox and NO tofu/kubeconfig here (kubectl auths via the pod ServiceAccount). Do ONE reconcile pass as the coordinator, per your brief (agents/coordinator/README.md). Re-list the world level-triggered, holding no state: open agent-fix issues across the stack repos (actionable = labelled agent/queued) and open PRs labelled major that are not yet major/awaiting-human (the coordinator-owned devbox-bump lane). Pick the single highest-priority actionable item; CLAIM it first (relabel + a one-line plan comment) before investigating; then take exactly the next action its state calls for per the brief. Keep every bit of state in GitHub labels and comments. Never merge by hand and never touch the review reflex armed PRs. If nothing is actionable, say so and stop."

RUN_CMD=""; LAUNCH=""; SEED=""; STACK=""; STACK_REPOS=""; MAIN_REPO="homelab"; BASE_REF="master"; MODEL="opus"; PERM_MODE="bypassPermissions"; NO_ATTACH=""; ITEM=""; WIP_LIMIT="1"; JANITOR=""; DETACH=""
REPO_URL="${REPO_URL:-https://github.com/teststuffstash/homelab.git}"
ORG="${ORG:-teststuffstash}"   # org the stack repos live under (for `gh repo clone <org>/<repo>`)
# >>>REPLAY:coordinator-argv>>>
while [ $# -gt 0 ]; do
  case "$1" in
    --run)             RUN_CMD="$2"; shift 2;;
    --run-tick)        RUN_CMD="$TICK_PROMPT"; shift;;   # headless one tick (the reflex's call)
    --item)            ITEM="$2"; shift 2;;               # ADR-094/FU-086: reconcile ONE unit — "<repo> <issue-N|pr-N> <clause>"
    --wip)             WIP_LIMIT="$2"; shift 2;;          # ADR-097: launcher-owned AGENT_WIP_LIMIT for this item's repo (scan-computed, never LLM-assembled)
    --janitor)         JANITOR=1; shift;;                 # FU-086(4): the daily report-only judgment tick (README §The janitor tick)
    --loop-ns)         LOOP_NS_ARG="$2"; shift 2;;        # FU-080 perStack: run the tick pod in <stack>-agents as agentstack-loop; git creds fetched per-op from the proxy's TokenReview-gated /loop-git-token (no Secrets in that ns)
    --tick)            SEED="$TICK_PROMPT"; shift;;       # interactive, seeded with the canonical prompt
    --seed)            SEED="$2"; shift 2;;               # interactive, seeded with your prompt
    --stack)           STACK="$2"; shift 2;;              # scope this session to a stack (agents/stacks.json)
    --repos)           STACK_REPOS="$2"; shift 2;;        # the stack's repos, space-separated
    --main-repo)       MAIN_REPO="$2"; shift 2;;          # the stack's MAIN repo — cwd + its CLAUDE.md/specs (default homelab)
    --ref)             BASE_REF="$2"; shift 2;;
    --repo)            REPO_URL="$2"; shift 2;;
    --model)           MODEL="$2"; MODEL_SET_EXPLICIT=1; shift 2;;       # sonnet|opus|haiku|fable|<full-id>. Default opus (needs Max); --model sonnet to save.
    --permission-mode) PERM_MODE="$2"; shift 2;;   # default|acceptEdits|plan|auto|dontAsk|bypassPermissions
    --no-attach)       NO_ATTACH=1; shift;;
    --detach)          DETACH=1; shift;;
    --launch)          LAUNCH="$2"; shift 2;;   # homelab#1910: run agent-session.sh with THIS argv instead of claude (item + detach only)      # ADR-106 (5): headless only — exit at pod-Ready; the POD uploads, pushes its session row, and rings the completion doorbell itself (the caller's mutex must not span the ride)
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
# <<<REPLAY:coordinator-argv<<<

# ── LAUNCH mode (homelab#1910): a deterministic launcher call riding an item pod ─────────────────
# The scan's noop-rerun unit needs the loop pod's identity (SA, gateway token, knob env) for the
# length of a ride follow, which its own Workflow pod cannot give; nothing about it needs a model.
# The argv is scan-built from repo/branch/round/class only (ADR-094) and baked into the pod command
# verbatim, so every token must be shell-inert — refuse anything else rather than quote it.
if [ -n "$LAUNCH" ]; then
  [ -n "$ITEM" ] && [ -n "$DETACH" ] || { echo "--launch requires --item and --detach" >&2; exit 2; }
  [ -z "$RUN_CMD" ] && [ -z "$JANITOR" ] || { echo "--launch and --run/--run-tick/--janitor are mutually exclusive" >&2; exit 2; }
  # Tested whole, before any split: a glob character in a word loop would expand first.
  case "$LAUNCH" in *[!A-Za-z0-9._/=\ -]*) echo "PREFLIGHT REFUSED: --launch '${LAUNCH}' holds a character that is not shell-inert — no pod" >&2; exit 2;; esac
fi
# ── admission refusal + the launcher's MODEL ──────────────────────────────────────────────
# A coordinator session runs on the model the agent-gateway serves (the in-pod coord_gw_claude) or
# not at all. So one the coordinator-gateway-session block would not admit is refused HERE, before
# anything is created: it needs a stack in the /sessions set (gw_stack_in_set) and a headless mode
# (--item/--janitor/--run/--run-tick — RUN_CMD is not set yet here for the first two). --launch
# runs no LLM and is exempt. --model is no way past the refusal.
# MODEL is only the launcher's own variable (pod env, rail label): an explicit --model or the scan's
# coordinatorModel, normalised by the adopt block below; else opus, or GOAL_MODEL's goal-decompose
# default.
# >>>REPLAY:coordinator-route-skip>>>
. "${HERE:-${REPLAY_ROOT:+$REPLAY_ROOT/agents}}/gateway-admit.sh"
if [ -z "${LAUNCH:-}" ]; then
  _refuse=""
  if [ -z "${STACK:-}" ]; then
    _refuse="no --stack: a coordinator session is admitted by the agent-gateway per stack"
  elif ! gw_stack_in_set "$STACK"; then
    _refuse="stack '${STACK}' is not in the agent-gateway's set"
  elif [ -z "${ITEM}${JANITOR}${RUN_CMD}" ]; then
    _refuse="an interactive coordinator session has no agent-gateway admission (use --item, --janitor, --run or --run-tick)"
  fi
  [ -z "$_refuse" ] || { echo "PREFLIGHT REFUSED: ${_refuse} — no pod" >&2; exit 2; }
fi
RESOLVE_CLASS=""
if [ -n "$ITEM" ]; then
  # Parse the clause from --item: goal-decompose/goal-checkpoint ask the gateway for the heavy tier.
  #   "repo=<r> item=<i> clause=goal-decompose ..." → class=goal-decompose
  _item_clause=""
  for _itf in $ITEM; do
    case "$_itf" in
      clause=*) _item_clause="${_itf#clause=}"; break;;
    esac
  done
  case "$_item_clause" in
    goal-decompose|goal-checkpoint) RESOLVE_CLASS="goal-decompose";;
  esac
fi
RESOLVED=""
if [ -z "${LAUNCH:-}" ]; then
  if [ -n "${MODEL_SET_EXPLICIT:-}" ]; then
    RESOLVED="$MODEL"
  elif [ "$RESOLVE_CLASS" = "goal-decompose" ]; then
    MODEL="${GOAL_MODEL:-opus}"
  fi
fi
# <<<REPLAY:coordinator-route-skip<<<
# >>>REPLAY:coordinator-adopt-model>>>
if [ -n "$RESOLVED" ]; then
  echo "→ coordinator model: role=coordinator class=${RESOLVE_CLASS:-dispatch} → ${RESOLVED}" >&2
  # --model may carry a FULL rail-prefixed id (claude/fable) — the claude CLI takes the BARE
  # alias. Parse through the ONE parser (FU-127, the worker launcher's exact move at its
  # model-id-resolution block); a subscription-rail answer yields MODEL_MODEL=<alias>. Found
  # live 2026-08-23 on goal #818's decompose: PR#801 shipped this adoption un-parsed and the
  # class DEFERRED until PR#813 gave it a chain_head, so the first genuinely-routed session was
  # the first to pass claude/fable verbatim to --model and die at model selection.
  eval "$(python3 "${HERE}/model_id.py" --shell "$RESOLVED")"
  MODEL="${MODEL_MODEL:-$RESOLVED}"
fi
# <<<REPLAY:coordinator-adopt-model<<<
# >>>REPLAY:coordinator-goal-model>>>
# GOAL_MODEL env escape hatch: if set and this is a goal-decompose item, it wins unconditionally.
if [ -n "${GOAL_MODEL:-}" ] && [ "$RESOLVE_CLASS" = "goal-decompose" ]; then
  echo "→ coordinator model: GOAL_MODEL=${GOAL_MODEL} wins (env escape hatch, goal-decompose)" >&2
  MODEL="$GOAL_MODEL"
fi
# <<<REPLAY:coordinator-goal-model<<<

# Per-stack scope: prepend the stack context to the prompt so the coordinator knows exactly
# which repos are its world this session, and expose it as pod env for forward-compat. Policy will move
# to a Crossplane AgentStack claim in the stack's -iac repo (docs/agents/platform-and-stacks.md); for
# now coordinator-scan.sh passes --stack/--repos from agents/stacks.json.
# ADR-094/FU-086 item mode: the deterministic scan already DECIDED what and when (clause,
# lane-free, deps-closed, dispatchable, capacity) — this session judges HOW for exactly one unit.
# Doorbell semantics: at-least-once delivery means the unit may be stale on arrival; re-read first
# and exit clean when it is. The whole-stack TICK_PROMPT survives as the janitor/manual path.
# homelab#158: the prompt ends with the RAIL RULE. The key mint is the one dispatch step still made by
# LLM judgment (the brief's steps 3-4), which is exactly why it failed the way it did on
# 2026-08-08 — a claudeTier claim's rides deferred on an OpenRouter mint they never needed. The
# launcher enforces the same invariant deterministically for anything it is handed
# (agent-session.sh, homelab#158 leg 1); this sentence is what stops the session from never getting
# there. Launcher-owned text, per ADR-094 — not something the session is expected to remember.
if [ -n "$LAUNCH" ]; then
  RUN_CMD="launch: agent-session.sh ${LAUNCH}"   # headless marker only — the pod runs the launcher, not this text
elif [ -n "$ITEM" ]; then
  [ -n "$RUN_CMD" ] && { echo "--item and --run/--run-tick are mutually exclusive" >&2; exit 2; }
  RUN_CMD="You are running IN the coordinator pod: tools (gh/kubectl/python3/jq) are on PATH and called directly — there is NO devbox and NO tofu/kubeconfig here (kubectl auths via the pod ServiceAccount). Reconcile EXACTLY ONE work unit as the coordinator, per your brief (agents/coordinator/README.md): ${ITEM} (format: repo, item, clause — the clause is WHY the deterministic scan dispatched you — and OPTIONALLY parent=<n>, meaning this item is one child of GOAL issue #<n>. When parent= is present, re-read that goal BEFORE acting and judge this item against the GOAL's acceptance, not only its own: the goal is what the work is finally measured against, and nothing else in the loop will reconnect the two. If finishing this child would leave the goal's acceptance unreachable, say so on the parent — do not silently widen this item. And OPTIONALLY bump-class=<automerge|deps-review> on an unarmed-major unit: the PR's class per the brief's Dependency major bumps play — such a PR is ARMED BY DESIGN and is yours in exactly the state the scan brought it, so being armed, or not wearing \`major\`, is never the reason to exit clean; ADR-162.) FIRST re-read the item's live state (labels, PR/issue state, worker pods): dispatch is at-least-once and level-triggered, so if the unit is no longer actionable — already claimed with a live worker, already armed/approved/merged, labels moved on — say so and EXIT CLEAN having touched nothing. Otherwise CLAIM it (relabel + a one-line plan comment) and take exactly the next action its state calls for per the brief; the judgment calls (triage completeness, budget sizing, arbitration per the meta-4 doctrine) are yours, inside this one item. Do NOT go looking for other work — scheduling (which item, lanes, capacity) is the scan's job, not yours. Keep every bit of state in GitHub labels and comments. Never merge by hand and never touch the review reflex's armed PRs. RAIL RULE (homelab#158, launcher-owned — it overrides any recollection of the brief's dispatch steps): if this repo's claim is claudeTier — its \`workerModel\` is a \`claude/*\` id — the OpenRouter key mint is that ride's FALLBACK rail, not its prerequisite. SKIP the estimate/mint steps entirely and dispatch on the subscription (no \`--openrouter-secret\`; agent-session.sh derives \`--harness claude\` from the model prefix). A failed, rate-limited or deferred key mint must NEVER defer a claude-tier dispatch: on 2026-08-08 four of them deferred on a mint they did not need while the subscription rail sat at 2 of 5 slots. The ONE capacity condition that defers a claude-tier ride is the FU-088 subscription latch, and the launcher probes that itself — so dispatch and let it decide. GATEWAY RULE (FU-270 (c), overrides the RAIL RULE): if AGENT_GATEWAY=sessions is in your env (the stacks in the /sessions set, agents/gateway-admit.sh), SKIP the estimate/mint steps for EVERY ride and dispatch with NO \`--model\`, NO \`--harness\`, NO \`--openrouter-secret\` — the gateway admits, owns the model and resolves the credential; the launcher refuses \`--model\` there (brief step 5 §Gateway)."
fi
# FU-086(4) janitor mode: the ~daily REPORT-ONLY judgment tick (ADR-094 (4) — board-level
# breadth the clause code can't have). Its entire write surface is INERT spec-gap drafts
# (issue-authoring leg b, breaker #1); everything else is read + report.
# >>>REPLAY:janitor-run-cmd>>>
if [ -n "$JANITOR" ]; then
  [ -n "$RUN_CMD" ] && { echo "--janitor and --item/--run/--run-tick are mutually exclusive" >&2; exit 2; }
  # Sweep 6's TOOL_GAP surface set is declared ONCE, on the `TOOL_GAP_SURFACES:` line of the brief
  # (agents/coordinator/README.md §The janitor tick) — the same line agents/reviewer-session.sh
  # interpolates into the emitter contract. This prompt POINTS AT that declaration instead of
  # restating it: the restatement here ("issue comments + PR bodies") was the blind spot
  # homelab#1776 removed from the brief, one layer down, and a janitor following its own prompt
  # still missed the reviewer lane's review-body filings (homelab#2286). One declaration, no second
  # copy — and no second reader of the line in this launcher (the brief is the reader's source).
  RUN_CMD="You are running IN the coordinator pod: tools (gh/kubectl/python3/jq) are on PATH and called directly — there is NO devbox and NO tofu/kubeconfig here (kubectl auths via the pod ServiceAccount). Run the DAILY JANITOR TICK for this stack, per your brief (§'The janitor tick' in agents/coordinator/README.md): REPORT-ONLY board-level judgment. You dispatch NOTHING, claim nothing, and change NO labels or merge state; your one permitted write is filing INERT draft issues for genuine spec/TRACKS gaps (never agent-fix or agent/queued — loop-safety breaker #1). Work the six sweeps in order — (1) STARVATION: re-list queued/actionable state and compare against recent activity; anything queued or reported for days with zero movement is the headline finding, because a scan-clause bug makes starved work look quiet; (2) ORPHAN AGING: judge the scan's report-only classes (bot-authored 🌱 drafts, queued-blocked, un-armed PRs, footprint-held) for staleness — still valid, or rotting?; (3) DIRECTION-CHANGE: read issues labelled direction-change and summarize what they imply for queued work; (4) CROSS-PR SMELLS: open PRs colliding on files, stale branches, and diffs that escaped their issue's declared Touches: footprint (ADR-097); (5) SPEC GAPS: MAY file inert drafts for real spec/TRACKS gaps, deduped against open issues; (6) TOOL-GAP INVENTORY: aggregate the TOOL_GAP: marker lines across this stack's repos (the surfaces declared on the brief's TOOL_GAP_SURFACES: line, trailing ~30d) as tool × count × sample-need, seeded from the ruled gaps in the brief (README §The janitor tick) — a gap already RULED stays listed with its ruling; the point is visibility, not re-litigation. END with one structured report to stdout: per sweep, findings or explicitly 'clean' — silence is not success; the report is the product. If a finding needs a human, say so loudly in the report — do not act on it."
fi
# <<<REPLAY:janitor-run-cmd<<<
if [ -n "$STACK" ]; then
  SCOPE="You are the coordinator for the ${STACK} stack; its repos are: ${STACK_REPOS:-see agents/stacks.json}, cloned at /work/<repo>; your cwd is the stack main repo ${MAIN_REPO}. Clones are READ-ONLY reference — your writes remain labels, comments, and merge state via gh. "
  [ -n "$RUN_CMD" ] && RUN_CMD="${SCOPE}${RUN_CMD}"
  [ -n "$SEED" ]    && SEED="${SCOPE}${SEED}"
fi

# ADR-106 (5): detach is a headless-only contract — an interactive pod has a human attached and
# nothing in-pod to hand the follow-through to.
if [ -n "$DETACH" ] && [ -z "$RUN_CMD" ]; then
  echo "--detach requires a headless mode (--run/--run-tick/--item/--janitor)" >&2; exit 2
fi
# The unit-completion doorbell payload (2026-08-05 block below), computed AT LAUNCH for the detach
# path: the pod can't run this launcher's stacks.json lookup after the fact, so the launcher bakes
# the resolved JSON into pod env (CS_DOORBELL_JSON) and the pod rings it after claude exits —
# latch-guarded in-pod exactly like the launcher-side block. ITEM MODE ONLY, unchanged: a janitor
# is report-only and must not chain; `unit: "-"` = "something moved, re-scan" (the scan owns
# scheduling, ADR-094).
# >>>REPLAY:coordinator-ring-door-launch>>>
DOOR_JSON=""
if [ -n "$DETACH" ] && [ -n "$ITEM" ]; then
  _dstack="$(jq -r --arg s "$STACK" '.stacks[]|select(.name==$s)|.name' "${HERE}/stacks.json" 2>/dev/null | head -1)"
  if [ -n "$_dstack" ] && [ "$_dstack" != "null" ]; then
    DOOR_JSON="{\"stack\":\"${_dstack}\",\"loop_ns\":\"${_dstack}-agents\",\"unit\":\"-\"}"
  else
    DOOR_JSON="{\"repo\":\"${MAIN_REPO}\",\"unit\":\"-\"}"
  fi
fi
# <<<REPLAY:coordinator-ring-door-launch<<<

NS="${LOOP_NS_ARG:-agent-coordinator}"
POD_SA="agent-coordinator"
if [ -n "${LOOP_NS_ARG:-}" ]; then
  # FU-080 perStack: the loop home holds NO git Secret — the pod fetches its stack-scoped token
  # per-run from the proxy (TokenReview against its own SA). coordinator-git secretKeyRef/volume
  # below are optional:true, so their absence in this ns is inert; GH_TOKEN_FILE won't exist, so
  # the gh wrapper renews the token from the git broker (FU-171; the LOOP_GIT_* this prep exports)
  # and uses the start token only when the broker does not answer.
  POD_SA="agentstack-loop"
  # >>>REPLAY:loop-fetch-guard>>>
  # homelab#617: split assignment from export so the curl status reaches the || guard. If `export`
  # masks the curl's exit (the old form), a blind coordinator starts. The assignment propagates
  # the failure, triggering the abort.
  LOOP_FETCH="GH_TOKEN=\"\$(curl -fsS --retry 3 --retry-delay 2 --retry-connrefused -H \"Authorization: Bearer \$(cat /var/run/secrets/kubernetes.io/serviceaccount/token)\" \"http://git-broker.agent-egress.svc.cluster.local:8080/loop-git-token?ns=${NS}&role=coordinator\")\" || { echo 'FATAL: loop-git token fetch refused/failed — not running blind'; exit 1; }; export GH_TOKEN; export LOOP_GIT_ROLE=coordinator LOOP_GIT_START_TOKEN=\"\$GH_TOKEN\"; "
  # homelab#1095/ADR-119: the issues-only homelab INTAKE token (dedup-and-extend on the platform
  # repo). NON-FATAL by design — absent/refused degrades to the old create-only behavior, never a
  # new hard dependency (the #1136 clone-token precedent).
  LOOP_FETCH="${LOOP_FETCH}GH_TOKEN_INTAKE=\"\$(curl -fsS --retry 3 --retry-delay 2 --retry-connrefused -H \"Authorization: Bearer \$(cat /var/run/secrets/kubernetes.io/serviceaccount/token)\" \"http://git-broker.agent-egress.svc.cluster.local:8080/loop-git-token?ns=${NS}&role=intake\")\" || { echo 'WARN: intake token fetch failed — homelab issue mutations degrade to create-only (homelab#1095)'; GH_TOKEN_INTAKE=\"\"; }; export GH_TOKEN_INTAKE; "
  # <<<REPLAY:loop-fetch-guard<<<
else
  LOOP_FETCH=""
fi
[ -f "$HERE/../argocd/components/agent-images/images.env" ] && . "$HERE/../argocd/components/agent-images/images.env" # pinned agent image versions (no :latest)
IMAGE="${COORDINATOR_IMAGE:-${AGENT_COORDINATOR_IMAGE:-registry.teststuff.net/agent-coordinator:latest}}"
POD="coordinator-$(date -u +%H%M%S)"
# Janitor pods are date-keyed: a second run the same day collides on create — natural daily dedup.
[ -n "$JANITOR" ] && POD="coordinator-janitor-$(date -u +%Y%m%d)"
# FU-146 (homelab#153 five-dispatch storm): an ITEM session gets a DETERMINISTIC pod name keyed on
# (repo, item) — the atomic dispatch gate below and the scan's session-currency belt both key on it
# (the worker gate's `agent-<project>-issue-<n>-r<k>` shape, transposed to
# `coordinator-<repo>-<item-key>`). Tick/janitor/ad-hoc sessions stay timestamp-shaped above — they
# are not item-keyed and must not collide with each other or with a real item session.
if [ -n "$ITEM" ]; then
  ITEM_REPO=""; ITEM_KEY=""
  for _itf in $ITEM; do
    case "$_itf" in
      repo=*) ITEM_REPO="${_itf#repo=}";;
      item=*) ITEM_KEY="${_itf#item=}";;
    esac
  done
  [ -n "$ITEM_REPO" ] || { echo "--item requires a repo= field (got: ${ITEM})" >&2; exit 2; }
  [ -n "$ITEM_KEY" ]  || { echo "--item requires an item= field (got: ${ITEM})" >&2; exit 2; }
  # Sanitize [^a-z0-9-] → '-' on both halves (repo names and item keys are already that shape; the
  # belt keeps a DNS-1123-safe pod name a hard guarantee, not a convention).
  POD="coordinator-$(printf '%s' "$ITEM_REPO" | tr -c 'a-z0-9-' '-')-$(printf '%s' "$ITEM_KEY" | tr -c 'a-z0-9-' '-')"
fi
BRIEF="agents/coordinator/README.md"           # relative to /work/homelab (the poll waits on it there)
BRIEF_PATH="/work/homelab/${BRIEF}"            # ABSOLUTE: the cwd is now the stack main repo, not
                                               # necessarily /work/homelab, so the brief (platform
                                               # MECHANISM) must be referenced by full path.

# The model/permission flags shared by both modes. The pod IS the isolation boundary (scoped
# SA/RBAC, per-session OpenRouter/git tokens, NO secret-value access) — security lives there, not in
# per-command approval — so the agent runs with permissions skipped by default, like the jail. The
# `--permission-mode bypassPermissions` FLAG form suppresses the one-time bypass dialog (settings'
# defaultMode does NOT — anthropics/claude-code#52501). Pass `--permission-mode default` for a
# supervised session. (rm -rf / and ~ still trip hard circuit breakers; deny rules + hooks still
# apply, regardless of mode.)
# opencode-go/* ids are UNKNOWN to the claude CLI: it assumes a 200k context window and
# auto-compacts a 1M-window model ~5x early (warning observed on a Go-rail coordinator tick,
# oracle-fleet PR#632 pod, 2026-09-18 — the same #523 class agent-session.sh fixed for worker
# rides on 2026-08-18, never carried to this launcher). Emit the harness's own remedy for unknown
# ids — CLAUDE_CODE_MAX_CONTEXT_TOKENS — as a command prefix. The `[1m]`-suffix alternative the
# warning itself suggests is RULED OUT here: the shim strips only the `opencode-go/` prefix and
# forwards the REST verbatim as the upstream model id (scripts/claude-model-shim.py), so a
# suffixed id would 400 at the rail. An unmapped Go model emits NOTHING — the harness's
# conservative default, never another model's window (qwen3.7-plus's real window is unprobed,
# docs/spikes/opencode-model-matrix.md §Cross-cutting quirks).
# ⚠ Window table DUPLICATED from agents/agent-session.sh (rationale for the copies at its
# harness-run-cmd clause: replay clauses run self-contained).
case "${MODEL:-}" in opencode-go/deepseek-v4-flash) GO_CTX_ENV="CLAUDE_CODE_MAX_CONTEXT_TOKENS=1000000 ";; *) GO_CTX_ENV="";; esac

REST_FLAGS="--append-system-prompt-file ${BRIEF_PATH} --permission-mode ${PERM_MODE}"   # everything but the model (a gateway session names its own)
COMMON_FLAGS="--model ${MODEL} ${REST_FLAGS}"

# Clone the current homelab (public) so the coordinator runs the live brief + launchers + estimator.
# The /work/session-start marker is the "what did THIS session write" baseline the exit-trap upload
# diffs the transcripts PVC against (the PVC accumulates across sessions).
# homelab#1136 pattern, applied here 2026-09-02: AUTHENTICATED clone when GH_TOKEN is present
# (LOOP_FETCH exports it just before). This was the ONE clone site #1136 missed — item pods died
# anonymous for ~4h when GitHub 401-throttled anonymous git from the WAN IP (345/347/348/362,
# the same class as #1136's 47 failed workflows). Absent token = the old anonymous behavior.
PREP="set -e; ${LOOP_FETCH}touch /work/session-start; _ah=\"http.extraHeader=\"; [ -n \"\${GH_TOKEN:-}\" ] && _ah=\"http.extraHeader=Authorization: Basic \$(printf 'x-access-token:%s' \"\$GH_TOKEN\" | base64 | tr -d '\\n')\"; timeout 120 git clone -c \"\$_ah\" --depth 1 -b ${BASE_REF} ${REPO_URL} /work/homelab"

# A coordinator is scoped to a STACK, so clone ALL its repos (--repos) shallow into /work/<repo>
# and run from the stack's MAIN repo (--main-repo, default homelab) — so that repo's CLAUDE.md + specs
# load naturally as cwd context. homelab is already cloned above (skip it). Private repos (oracle-*)
# authenticate via the pod's GH_TOKEN, which `gh repo clone` inherits — so use gh, not bare git. Each
# clone is guarded `|| echo …`: a failed/optional repo is logged LOUDLY but is NON-FATAL (it must not
# kill the tick), and the coordinator falls back to the repo's GitHub URL. Repo names are baked in
# literally (like ${REPO_URL}/${BASE_REF} above), so nothing relies on pod-side var expansion.
CLONE_STEPS=""
for repo in $STACK_REPOS; do
  [ "$repo" = "homelab" ] && continue
  CLONE_STEPS="${CLONE_STEPS}; if [ -d /work/${repo} ]; then echo \"→ ${repo} already present\"; else echo \"→ cloning ${repo}…\"; timeout 120 gh repo clone ${ORG}/${repo} /work/${repo} -- --depth 1 || echo \"⚠ clone of ${repo} FAILED (non-fatal) — coordinator uses its GitHub URL instead\"; fi"
done
# Only surface gh auth (and clone) when there's actually a private/extra repo to fetch. `gh repo clone`
# needs the pod's GH_TOKEN (coordinator-git) to reach the private oracle-* repos — verify it's wired
# before relying on it (non-fatal: public repos clone anonymously anyway).
if [ -n "$CLONE_STEPS" ]; then
  PREP="${PREP}; echo '→ gh auth (for private stack repos):'; gh auth status 2>&1 | head -3 || echo '⚠ gh not authed — private stack repos may fail to clone'${CLONE_STEPS}"
fi
# cd into the stack's main repo — but if its clone FAILED (private repo the token can't reach yet),
# fall back to /work/homelab rather than dying under `set -e`: a missing repo must never kill the tick.
PREP="${PREP}; cd /work/${MAIN_REPO} 2>/dev/null || { echo \"⚠ main repo ${MAIN_REPO} not cloned — falling back to cwd /work/homelab\"; cd /work/homelab; }"

# Interactive seed (--tick/--seed): drop the prompt into a pod file at clone time, then attach with it
# as claude's initial positional arg (`claude … "$(cat /work/coord-seed)"` = interactive, seeded). The
# file indirection keeps the (possibly long, quote-bearing) prompt out of the exec command line — the
# value is base64'd through PREP so ANY prompt is quote-safe. RUN_CMD (headless) ignores SEED.
SEED_SUFFIX=""
if [ -z "$RUN_CMD" ] && [ -n "$SEED" ]; then
  SEED_B64="$(printf '%s' "$SEED" | base64 | tr -d '\n')"
  PREP="${PREP}; printf %s '${SEED_B64}' | base64 -d > /work/coord-seed"
  SEED_SUFFIX=' "$(cat /work/coord-seed)"'
fi

# §A1 transcript capture (docs/agents/observability-and-retro.md): mirror the session's NEW
# transcript JSONL (vs the /work/session-start marker) from the transcripts PVC to the
# agent-transcripts bucket. Defined as a FUNCTION snippet used two ways: headless pods run it
# in-pod after claude (the pod runs to completion — an exec from outside can't reach it anymore);
# interactive pods stay up (sleep infinity), so the launcher's exit trap execs it. Best-effort by
# design: a failed upload never fails the session; the nightly transcripts-sync CronJob is the
# crash net. Single-quoted heredoc: everything resolves from POD env at upload time.
UPLOAD_FN=$(cat <<'SNIP'
upload_transcripts() {
  [ -n "${AGENT_TS_ACCESS_KEY_ID:-}" ] || { echo "transcripts: no S3 key in pod (agent-transcripts-s3 Secret absent?) — upload skipped"; return 0; }
  command -v s5cmd >/dev/null 2>&1 || { echo "transcripts: s5cmd not in this image — upload skipped (bump AGENT_COORDINATOR_IMAGE)"; return 0; }
  # cwd-agnostic: Claude's project dir slug tracks the cwd (e.g. -work-oracle-fleet vs
  # -work-homelab), but discovery is by mtime vs the session-start marker, so the slug never matters.
  FILES=$(find /home/node/.claude/projects -name '*.jsonl' -newer /work/session-start 2>/dev/null)
  # A codex ride (the shared codex arm): its `exec --json` run log + the CLI's own rollout files.
  if [ "${CS_HARNESS:-claude}" = "codex" ]; then
    FILES=$(printf '%s\n' "$FILES"; f="${TMPDIR:-/tmp}/codex-run.jsonl"; [ -s "$f" ] && echo "$f"
            find "${CODEX_HOME:-/home/node/.codex}/sessions" -name 'rollout-*.jsonl*' -newer /work/session-start 2>/dev/null)
    FILES=$(printf '%s\n' "$FILES" | sed '/^$/d')
  fi
  # An opencode or goose ride (the shared arms): its JSON event stream.
  if [ "${CS_HARNESS:-claude}" = "opencode" ] || [ "${CS_HARNESS:-claude}" = "goose" ]; then
    FILES=""; f="${TMPDIR:-/tmp}/${CS_HARNESS}-run.jsonl"; [ -s "$f" ] && FILES="$f"
  fi
  [ -n "$FILES" ] || { echo "transcripts: no new session files — nothing to upload"; return 0; }
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  # FU-061: project = the stack's MAIN repo (not the STACK name — the old oracle/tick-* split
  # scattered one issue's work across "oracle" vs "oracle-fleet"); task = _ticks (a coordinator tick
  # is a reconcile pass, not tied to one issue). Bucket key <project>/_ticks/coordinator-r1-<ts>/.
  PREFIX="s3://${AGENT_TS_BUCKET}/${MAIN_REPO:-homelab}/_ticks/coordinator-r1-${TS}"
  export AWS_ACCESS_KEY_ID="$AGENT_TS_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$AGENT_TS_SECRET_ACCESS_KEY" AWS_REGION=garage
  jq -n --arg role coordinator --arg project "${MAIN_REPO:-homelab}" --arg task "_ticks" --arg stack "${STACK:-}" \
        --arg model "${MODEL:-}" --arg key coordinator-claude --arg pod "${HOSTNAME:-}" --arg files "$FILES" \
        --arg harness "${CS_HARNESS:-claude}" \
        '{role:$role, project:$project, task:$task, stack:$stack, round:1, model:$model, session_key:$key, pod:$pod,
          files:($files|split("\n")|map(sub(".*/";""))), grafana_query:("{pod=\""+$pod+"\"}")}
         + (if $harness != "claude" then {harness:$harness} else {} end)' > /tmp/manifest.json
  for f in $FILES; do
    s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp "$f" "${PREFIX}/$(basename "$f")" || echo "transcripts: upload FAILED for $f (non-fatal)"
  done
  s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp /tmp/manifest.json "${PREFIX}/manifest.json" || echo "transcripts: manifest upload FAILED (non-fatal)"
  echo "transcripts: uploaded → ${PREFIX}"
}
SNIP
)

# ── FU-270: the coordinator SESSION admits through the agent-gateway (the stacks in the /sessions set) ───────
# The rollout's coordinator row (every stack in the /sessions set, agents/gateway-admit.sh): the claude session this pod runs is admitted
# through POST /sessions, through the ONE shared helper (agents/gateway-admit.sh,
# whose header is the interface). ADMISSION IS IN-POD AND UNBOUND — the specs-reviewer shape, not
# the worker's bound pull: the scan Workflow pod that runs this launcher mounts no gateway caller
# token, while this pod does (the gateway-token volume, SA ${POD_SA}, a `callers` entry with role
# coordinator) and is both the caller and the harness. Its projected token is pod-bound, so
# GW-SESSIONS-LIVENESS reaps the session when the pod ends (a deadline kill included); the in-pod
# release after the harness is the fast path.
# The harness follows the cell (gateway/specs/endpoints/sessions.md §The harness follows the cell):
# the request names NO harness, so the walk follows roles.coordinator.rails, and `--harnesses
# claude,codex,opencode,goose` is what this pod runs. An opencode cell (an openai-dialect Go model) runs the
# shared opencode arm: the brief is its AGENTS.md, the run prompt its message. Where opencode is struck for
# the task the same cell names goose: the brief is its `--system` text, the run prompt its instructions file. A codex cell runs the shared codex arm (harness-run.sh): the brief is
# PREPENDED to the prompt in a file argv points at (codex has no --append-system-prompt-file), approvals/sandbox bypassed
# (the claude arm's bypassPermissions), commands in a non-login shell, reasoning effort medium; its
# JSONL stays in the run log, the pod log gets the final message.
# THE LABEL: the launcher sets the pod's rail label from the scan's --model, before this in-pod
# admission, so the pod corrects it to the admitted rail (coord_gw_label). That needs `patch` on pods
# (both coordinator identities hold it, homelab#5602); a relabel that fails warns, and a pod the
# launcher did not label Go keeps `subscription-session: claude` (over-counts that semaphore by one).
# THE OUTCOME (GW-SESSIONS-OUTCOME): each session reports how it ended before the release, for every
# harness: exit 0 = clean, 124 = timeout, else harness-death. An end that says nothing about the
# model reports nothing: the harness never ran (2, 126, 127) or was signalled from outside (130, 143).
# 137 is counted on purpose (an OOM kill). An opencode session the arm marked (harness-run.sh
# harness_fault_sig) is harness-fault whatever its exit code: the retry takes another harness.
# Gated like the worker's knob (GW_KNOB_ENV below — the same set test, gw_stack_in_set): a STACK in the /sessions set and
# a HEADLESS claude session (an interactive exec has no pod command to admit in; a --launch pod runs
# no LLM, unchanged). The model is the gateway's (role coordinator; a goal-decompose / -checkpoint
# item asks for the heavy tier, the router's reasoning class); the scan's --model is not used.
# Verdicts: dispatch → claude on the dispatch env; defer (rc 1) → the tick defers (no claude, exit 0,
# no doorbell); refused before any request (rc 2) or fail closed (rc 3) → the same, with one line
# naming the reason. There is no other path: the scan is level-triggered, so a later tick finds the
# item again, and a gateway that is down is the GatewayAbsent alert's to report.
# >>>REPLAY:coordinator-gateway-session>>>
# The set (GW_SESSIONS_STACKS) is the helper's; a replay composition has no $HERE (agent-session.sh's idiom).
. "${HERE:-${REPLAY_ROOT:+$REPLAY_ROOT/agents}}/gateway-admit.sh"
GW_COORD=""
if gw_stack_in_set "${STACK:-}" && [ -n "${RUN_CMD:-}" ] && [ -z "${LAUNCH:-}" ]; then GW_COORD=1; fi
COORD_GW_FN=""
if [ -n "$GW_COORD" ]; then
  _gw_tier=""
  case "${RESOLVE_CLASS:-}" in goal-decompose) _gw_tier="heavy";; esac
  _hrun_file="${HERE:-${REPLAY_ROOT:+$REPLAY_ROOT/agents}}/harness-run.sh"
  if [ ! -r "$_hrun_file" ]; then
    echo "FATAL: agents/harness-run.sh not readable at ${_hrun_file}" >&2
    exit 1
  fi
  # Launcher-expanded (shell-inert by construction: a DNS-1123 pod name, a tier word, the flags),
  # then the shared harness arms (agents/harness-run.sh) and the in-pod function as static text.
  COORD_GW_FN="CS_GW_STACK='${STACK}'; CS_GW_TASK='${POD}'; CS_GW_TIER='${_gw_tier}'; CS_REST_FLAGS='${REST_FLAGS}'; CS_BRIEF='${BRIEF_PATH}'
$(cat "$_hrun_file")
$(cat <<'SNIP'
coord_gw_label() {   # the pod's rail label follows the admitted rail (header: THE LABEL)
  local -a _l=()
  case "${GW_RAIL:-}" in
    opencode) _l=(homelab.teststuff.net/subscription-session- homelab.teststuff.net/rail=opencode-go);;
    codex)    _l=(homelab.teststuff.net/subscription-session- homelab.teststuff.net/rail=codex);;
    *) case "${MODEL:-}" in opencode-go/*) _l=(homelab.teststuff.net/subscription-session=claude homelab.teststuff.net/rail-);; *) return 0;; esac;;
  esac
  kubectl label pod "$CS_GW_TASK" --overwrite "${_l[@]}" >/dev/null 2>&1 \
    || echo "WARN gateway(sessions): could not relabel pod ${CS_GW_TASK} for rail ${GW_RAIL} — its semaphore label stays the launcher's" >&2
}
coord_gw_end() {   # <harness rc> — report the outcome, release the session, return that rc
  local _c="" _s="" _res=""
  case "$1" in
    0) _c=clean; _s=tick;;
    2|126|127|130|143) ;;
    124) _c=timeout;;
    *) _c=harness-death; _s="rc=$1";;
  esac
  if [ "${CS_HARNESS:-}" = "opencode" ] && harness_fault_seen; then _c=harness-fault; _s="rc=$1"; fi
  if [ -z "$_c" ]; then
    echo "→ gateway(sessions): no outcome reported for ${GW_SESSION_ID} (exit $1) — this end is no verdict on the ride"
  elif _res="$(curl -fsS --max-time 10 -H 'Content-Type: application/json' -H @<(gw_auth_header) -X POST \
        "${GW_URL}/sessions/${GW_SESSION_ID}/outcome" \
        -d "$(jq -nc --arg c "$_c" --arg s "$_s" '{class: $c} + (if $s != "" then {subclass: $s} else {} end)')" 2>/dev/null)"; then
    echo "→ gateway(sessions): outcome ${_c}${_s:+ (${_s})} reported for ${GW_SESSION_ID}"
  else
    echo "WARN gateway(sessions): outcome ${_c} for ${GW_SESSION_ID} NOT reported — no strike counted from this ride" >&2
  fi
  gw_release
  return "$1"
}
coord_gw_claude() {   # the gateway session, on whichever harness the admission names
  local _rc=0 _envf="${TMPDIR:-/tmp}/coord-gw.env" _e=() _why=""
  if ! . "${COORD_HOMELAB:-/work/homelab}/agents/gateway-admit.sh"; then _rc=2; _why="agents/gateway-admit.sh did not load"
  elif ! gw_preflight_caller; then _rc=2; _why="no usable gateway caller token"
  else
    gw_admit --stack "$CS_GW_STACK" --role coordinator --task "$CS_GW_TASK" --tier "$CS_GW_TIER" \
      --harnesses claude,codex,opencode,goose --env-file "$_envf" || _rc=$?
  fi
  case "$_rc" in
    0)
      mapfile -t _e < "$_envf"; rm -f "$_envf"
      coord_gw_label
      MODEL="$GW_MODEL"; CS_HARNESS="$GW_HARNESS"   # the transcript manifest's provenance
      if [ "$GW_HARNESS" = "codex" ]; then
        HRUN_CALLER=coordinator HRUN_SYSFILE="${CS_BRIEF:-}" HRUN_PROMPT_FILE=/work/coord-run \
          HRUN_RESULT_FILE="" harness_run codex "${_e[@]}"
        coord_gw_end $?; return
      fi
      if [ "$GW_HARNESS" = "opencode" ]; then
        HRUN_CALLER=coordinator HRUN_MODEL="$GW_WIRE_MODEL" HRUN_SYSFILE="${CS_BRIEF:-}" HRUN_PROMPT_FILE=/work/coord-run \
          HRUN_RESULT_FILE="" harness_run opencode "${_e[@]}"
        coord_gw_end $?; return
      fi
      if [ "$GW_HARNESS" = "goose" ]; then
        HRUN_CALLER=coordinator HRUN_MODEL="$GW_WIRE_MODEL" HRUN_SYSFILE="${CS_BRIEF:-}" HRUN_PROMPT_FILE=/work/coord-run \
          HRUN_RESULT_FILE="" harness_run goose "${_e[@]}"
        coord_gw_end $?; return
      fi
      [ -z "${GW_CONTEXT_TOKENS:-}" ] || _e+=("CLAUDE_CODE_MAX_CONTEXT_TOKENS=${GW_CONTEXT_TOKENS}")
      HRUN_CALLER=coordinator HRUN_MODEL="$GW_WIRE_MODEL" HRUN_CLAUDE_FLAGS="$CS_REST_FLAGS" \
        HRUN_PROMPT_FILE=/work/coord-run HRUN_RESULT_FILE="" harness_run claude "${_e[@]}"
      coord_gw_end $?; return;;
    1)
      CS_DEFERRED=1
      echo "→ coordinator tick deferred — gateway: ${GW_DEFER_REASON} (retry_after=${GW_RETRY_AFTER}s)"
      return 0;;
  esac
  CS_DEFERRED=1   # refused or fail closed: the same wait as a defer
  echo "→ coordinator tick deferred — gateway admission failed rc=${_rc}: ${_why:-${GW_DEFER_REASON:-the request was refused}}"
  return 0
}
SNIP
)"
fi
# <<<REPLAY:coordinator-gateway-session<<<

if [ -n "$RUN_CMD" ]; then
  # Headless: claude runs to completion, then the pod itself uploads (no exec window afterwards).
  # ⚠ RUN_CMD rides the SAME base64-file transport as SEED — never inline it. The old
  # `$(… | jq -Rs .)` pasted a JSON-DOUBLE-QUOTED string into the pod's `bash -lc` line, where
  # bash re-expands: every BACKTICK in the prompt became command substitution IN THE POD
  # (the #162 RAIL RULE's \`workerModel\`/\`--harness\` fragments executed as commands and were
  # STRIPPED from the delivered prompt — caught on the 02:25Z 08-09 heartbeat reading an oracle
  # arbitrate tick; every headless unit since 2026-08-08 20:30Z ran with those holes). jq escapes
  # for JSON, not for shell: backticks and $ are not JSON-special and stay live. The
  # prose-inside-executing-code class, fourth instance.
  RUN_B64="$(printf '%s' "$RUN_CMD" | base64 | tr -d '\n')"
  PREP="${PREP}; printf %s '${RUN_B64}' | base64 -d > /work/coord-run"
  if [ -n "$DETACH" ]; then
    # ADR-106 (5): the launcher leaves at pod-Ready, so everything it used to do after `logs -f`
    # moves IN-POD: the session-duration row and the completion doorbell. Single-quoted heredoc
    # like UPLOAD_FN — everything resolves from POD env at run time.
    DETACH_FN=$(cat <<'SNIP'
detach_post() {
  # FU-160 session row, pushed by the POD into its OWN pushgateway group (role/coordinator-pod):
  # a POST replaces per metric name within a group, so pushing into the launcher's
  # role/coordinator group would delete the coordinator-spinup row the launcher just wrote there.
  if [ -n "${AGENT_PUSHGATEWAY_URL:-}" ] && [ -n "${CS_SESSION_START:-}" ]; then
    printf '%s\n%s\n%s\n' \
      "# TYPE agent_dispatch_phase_seconds gauge" \
      "# HELP agent_dispatch_phase_seconds Seconds one dispatch spent in a COORDINATOR-owned phase above the launcher (FU-160)." \
      "agent_dispatch_phase_seconds{phase=\"coordinator-session\"} $(( $(date -u +%s) - CS_SESSION_START ))" \
      | curl -fsS --max-time 5 --data-binary @- \
          "${AGENT_PUSHGATEWAY_URL}/metrics/job/agent_dispatch_phase/project/${MAIN_REPO:-homelab}/role/coordinator-pod" >/dev/null 2>&1 \
      || echo "detach_post: pushgateway unreachable — session row lost (observability only, never the pass)"
  fi
  # The unit-completion doorbell (payload launcher-resolved, rationale at the launcher-side block
  # below). ⚠ DO NOT ring while the subscription is latched — the doorbell feeds the constraint
  # it waits on (circles#31 spin, 2026-08-06). Fail-open: an unreachable latch rings as before.
  if [ -n "${CS_DOORBELL_JSON:-}" ]; then
    if [ -n "${CS_DEFERRED:-}" ]; then
      # FU-270: the session deferred IN-POD (the gateway deferred, refused or failed closed) —
      # the same no-ring rule as a latched tick: ringing would re-dispatch work that defers again.
      echo "→ coordinator doorbell SKIPPED — this session deferred; cron backstop owns it"
    elif ! SUBSCRIPTION_TIER=dispatch bash /work/homelab/agents/subscription-latch.sh 2>/dev/null; then
      echo "→ coordinator doorbell SKIPPED — subscription latched; cron backstop owns it"
    else
      curl -m 5 -s -X POST -H "Content-Type: application/json" -d "${CS_DOORBELL_JSON}" \
        "${AGENT_LOOP_WEBHOOK:-http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000}/coordinate" \
        >/dev/null 2>&1 && echo "→ coordinator doorbell rung (/coordinate ${CS_DOORBELL_JSON})" || true
    fi
  fi
  return 0
}
SNIP
)
    # CS_SESSION_START opens at the FIRST in-pod instruction, not at claude launch: the streamed
    # path's `coordinator-session` row measured Ready → log-stream-end, which INCLUDES the prep
    # (clone, gh auth). Capturing after ${PREP} silently redefined the metric for every detached
    # dispatch and broke its before/after baseline (bot review, PR#393).
    # homelab#1910 LAUNCH mode: the ride's launcher in place of claude (no transcripts to upload).
    # >>>REPLAY:coordinator-launch-runner>>>
    RUNNER="${GO_CTX_ENV}claude -p ${COMMON_FLAGS} \"\$(cat /work/coord-run)\"; RC=\$?; upload_transcripts"
    [ -z "${GW_COORD:-}" ] || RUNNER="coord_gw_claude; RC=\$?; upload_transcripts"   # FU-270: the gateway session
    if [ -n "${LAUNCH:-}" ]; then RUNNER="bash /work/homelab/agents/agent-session.sh ${LAUNCH}; RC=\$?"; fi
    # <<<REPLAY:coordinator-launch-runner<<<
    # ADR-181 — the handed-over launch. An item session that dispatches a ride it need not wait for
    # runs `bash "$COORD_LAUNCH" <the launcher's arguments>`: the pod, not the session, starts the
    # launcher, the session follows it through its pre-flight and admission (a refusal or a defer
    # is the session's to act on, as ever) and ends once the worker pod exists. The pod then lives
    # until the ride ends, with no model session alive. The launcher's outcome report, its
    # re-admission and its doorbell need a launcher that outlives the ride, and a session never did
    # (homelab#3895, #3967). Item sessions only: a --launch pod already is its launcher, and a
    # janitor dispatches nothing. Single-quoted heredoc — everything resolves in the pod.
    HANDOVER_FN=""
    if [ -n "$ITEM" ] && [ -z "${LAUNCH:-}" ]; then
      HANDOVER_FN=$(cat <<'SNIP'
# >>>REPLAY:coordinator-handover>>>
coord_descendants() {   # <pid> <skip…> — every live descendant of <pid>, parents first; each <skip> and its own tree are left out
  local _root="$1" _st _p _pp _s _hit
  shift
  for _st in /proc/[0-9]*/status; do
    _p="${_st#/proc/}"; _p="${_p%/status}"
    _pp="$(sed -n 's/^PPid:[[:space:]]*//p' "$_st" 2>/dev/null)"
    [ "$_pp" = "$_root" ] || continue
    _hit=""; for _s in "$@"; do [ "$_p" != "$_s" ] || _hit=1; done
    [ -z "$_hit" ] || continue
    printf '%s\n' "$_p"
    coord_descendants "$_p" "$@"
  done
}
coord_session_watch() {   # the session's own time limit: the pod's deadline now covers rides (ADR-181)
  local _me="$$" _lim="${COORD_SESSION_LIMIT_S:-3600}" _grace="${COORD_SESSION_KILL_GRACE_S:-10}" _sup="${CS_SUP_PID:-}"
  ( _self="$BASHPID"
    sleep "$_lim"
    # From here the watch finishes what it started: the session's runner returns as soon as its arm
    # dies on TERM, and coord_session_disarm then signals this watch inside the grace sleep below.
    trap '' TERM
    echo "→ session limit ${_lim}s reached — ending every process of the session (ADR-181)" >&2
    # The model is a grandchild (harness_run's arms are subshells), so the whole tree is signalled —
    # all of it but this watch and the launch supervisor, whose launcher outlives the session.
    _tree="$(coord_descendants "$_me" "$_self" $_sup)"
    for _p in $_tree; do kill -TERM "$_p" 2>/dev/null || true; done
    sleep "$_grace"
    for _p in $_tree; do kill -KILL "$_p" 2>/dev/null || true; done ) &
  CS_WATCH_PID=$!
}
coord_session_disarm() {   # the session's runner has returned: stop a watch that still waits, wait out one that fired
  [ -n "${CS_WATCH_PID:-}" ] || return 0
  kill "$CS_WATCH_PID" 2>/dev/null || true
  wait "$CS_WATCH_PID" 2>/dev/null || true
  return 0
}
# The handed-over launch has two sides. The SESSION's is coord_launch (written to $COORD_LAUNCH as a
# script): it leaves the launcher's arguments in $COORD_HANDOVER_DIR/request, one per line, and
# follows the launcher's output until the launcher ends or its worker pod exists. The POD's is
# coord_supervisor, a child of the pod shell started before the session: it runs the launcher, so
# the launcher is never the session's process and lives on when the session ends.
coord_supervisor() {   # at most one launch per pod; ends when that launch ends, or on `stop` with no request
  local _d="${COORD_HANDOVER_DIR:-}" _rc=0
  local -a _a=()
  [ -n "$_d" ] || return 0
  while :; do
    if [ -e "$_d/request" ]; then
      mapfile -t _a < "$_d/request"
      # tee: the session reads the file, `kubectl logs` the pod's own output.
      # The code is written inside the pipe: under `set -e -o pipefail` a pipeline that fails would
      # end this function before it recorded the launcher's exit.
      { _rc=0; bash "${COORD_HOMELAB:-/work/homelab}/agents/agent-session.sh" "${_a[@]}" 2>&1 || _rc=$?
        printf '%s\n' "$_rc" > "$_d/rc.tmp"; } | tee "$_d/log" || true
      _rc="$(cat "$_d/rc.tmp" 2>/dev/null || echo 1)"
      mv "$_d/rc.tmp" "$_d/rc" 2>/dev/null || printf '%s\n' "$_rc" > "$_d/rc"
      echo "→ handover: the launcher ended rc=${_rc}"
      return 0
    fi
    [ ! -e "$_d/stop" ] || return 0
    sleep "${COORD_SUPERVISOR_POLL_S:-1}"
  done
}
coord_launch_riding() {   # 0 while a handed-over launch has not ended
  local _d="${COORD_HANDOVER_DIR:-}"
  [ -n "$_d" ] && [ -e "$_d/request" ] && [ ! -e "$_d/rc" ]
}
coord_launch_worker_pod() {   # <project> <task> <since, RFC3339> — prints the ride's worker pod once it exists
  kubectl -n "$1" get pods -l "app=agent-session,project=$1" -o json 2>/dev/null \
    | jq -r --arg p "agent-$1-$2-r" --arg s "$3" \
        '[.items[]? | select((.metadata.name // "") | startswith($p)) | select((.metadata.creationTimestamp // "") >= $s)
          | select(.status.phase == "Pending" or .status.phase == "Running") | .metadata.name] | first // empty' 2>/dev/null
}
coord_launch() {   # the session's side: hand the launch over and follow it until it ends or its worker pod exists
  local _d="${COORD_HANDOVER_DIR:-}" _a _task="" _prev="" _since _seen=0 _n _rc _pod="" _t=0
  local _lim="${COORD_HANDOVER_WATCH_S:-300}" _step="${COORD_HANDOVER_STEP_S:-2}"
  if [ -z "$_d" ] || [ ! -d "$_d" ]; then
    echo "coord-launch: this is not a detached item pod — hold: run the launcher itself, in the foreground" >&2; return 2
  fi
  [ $# -gt 0 ] || { echo "usage: coord-launch <the arguments of agents/agent-session.sh>" >&2; return 2; }
  for _a in "$@"; do
    case "$_a" in *$'\n'*) echo "coord-launch REFUSED: an argument holds a line break — nothing launched" >&2; return 2;; esac
    [ "$_prev" != "--task" ] || _task="$_a"
    _prev="$_a"
  done
  if [ -e "$_d/request" ] || [ -e "$_d/request.tmp" ]; then
    echo "coord-launch REFUSED: this session has already handed a launch over — one per session" >&2; return 3
  fi
  _since="$(date -u -d '-120 seconds' +%Y-%m-%dT%H:%M:%SZ)"
  printf '%s\n' "$@" > "$_d/request.tmp" && mv "$_d/request.tmp" "$_d/request"
  echo "→ handed to the pod: agent-session.sh $*"
  while :; do
    if [ -e "$_d/rc" ]; then _rc="$(cat "$_d/rc")"; else _rc=""; fi   # read before the log, so the last lines are not missed
    if [ -e "$_d/log" ]; then
      _n="$(wc -c < "$_d/log")"
      if [ "$_n" -gt "$_seen" ]; then tail -c "+$(( _seen + 1 ))" "$_d/log" | head -c "$(( _n - _seen ))"; _seen="$_n"; fi
    fi
    if [ -n "$_rc" ]; then
      echo "→ the launcher ended rc=${_rc} while you watched — act on its lines above as on any launcher exit"
      return "$_rc"
    fi
    if [ -n "$_task" ]; then _pod="$(coord_launch_worker_pod "$1" "$_task" "$_since")"; fi
    if [ -n "$_pod" ]; then
      echo "→ handed over: worker pod ${_pod} exists and its launcher lives on in this pod. Finish your labels and comments and END your session — do not wait for the ride."
      return 0
    fi
    if [ "$_t" -ge "$_lim" ]; then
      echo "→ handed over: after ${_lim}s the launcher still runs and no worker pod is seen. It lives on in this pod; END your session. What it prints from here on is not yours to read."
      return 0
    fi
    sleep "$_step"; _t=$(( _t + _step ))
  done
}
coord_handover_end() {   # the session has ended: let a handed-over launch finish, as a launch pod
  local _d="${COORD_HANDOVER_DIR:-}" _pod="${CS_GW_TASK:-${HOSTNAME:-}}"
  [ -n "$_d" ] || return 0
  : > "$_d/stop"
  if [ -e "$_d/request" ] && [ ! -e "$_d/rc" ]; then
    # A launch pod's labels (the coordinator-rail-label block): it draws no LLM window from here on.
    kubectl label pod "$_pod" --overwrite homelab.teststuff.net/subscription-session- \
      homelab.teststuff.net/rail- homelab.teststuff.net/launch=agent-session >/dev/null 2>&1 \
      || echo "WARN handover: could not relabel pod ${_pod} as a launch pod — it keeps its session's semaphore label for the ride" >&2
    echo "→ handover: the session has ended; this pod hosts the launcher until the ride ends"
  fi
  [ -z "${CS_SUP_PID:-}" ] || wait "$CS_SUP_PID" 2>/dev/null || true
  return 0
}
# <<<REPLAY:coordinator-handover<<<
SNIP
)
    fi
    # The pod command around the session. The supervisor starts first, so it is no child of the
    # session; the session's ring is left to the launcher while a handed-over launch still rides
    # (the scan counts work in progress from worker pods, and the launcher rings at the ride's end).
    # >>>REPLAY:coordinator-handover-compose>>>
    HANDOVER_PRE=""; HANDOVER_MID=""; HANDOVER_POST=""
    if [ -n "$ITEM" ] && [ -z "${LAUNCH:-}" ]; then
      HANDOVER_PRE="export COORD_HANDOVER_DIR=/work/coord-handover COORD_LAUNCH=/work/coord-launch.sh; rm -rf \"\$COORD_HANDOVER_DIR\"; mkdir -p \"\$COORD_HANDOVER_DIR\"; { declare -f coord_launch coord_launch_worker_pod; echo 'coord_launch \"\$@\"'; } > \"\$COORD_LAUNCH\"; coord_supervisor & CS_SUP_PID=\$!; coord_session_watch; "
      HANDOVER_MID="coord_session_disarm; if coord_launch_riding; then CS_DOORBELL_JSON=''; echo '→ coordinator doorbell left to the handed-over launcher — it rings when the ride ends'; fi; "
      HANDOVER_POST="coord_handover_end; "
    fi
    CS_RUN_LINE="set +e; ${HANDOVER_PRE}${RUNNER}; ${HANDOVER_MID}detach_post; ${HANDOVER_POST}exit \$RC"
    # <<<REPLAY:coordinator-handover-compose<<<
    WRAPPED="CS_SESSION_START=\$(date -u +%s); ${PREP}
${UPLOAD_FN}
${DETACH_FN}
${COORD_GW_FN}
${HANDOVER_FN}
${CS_RUN_LINE}"
  else
    _claude="${GO_CTX_ENV}claude -p ${COMMON_FLAGS} \"\$(cat /work/coord-run)\""
    [ -z "$GW_COORD" ] || _claude="coord_gw_claude"   # FU-270: the gateway session (block above)
    WRAPPED="${PREP}
${UPLOAD_FN}
${COORD_GW_FN}
set +e; ${_claude}; RC=\$?; upload_transcripts; exit \$RC"
  fi
  ARGS="[\"bash\",\"-lc\",$(printf '%s' "$WRAPPED" | jq -Rs .)]"
else
  ARGS="[\"bash\",\"-lc\",$(printf '%s' "${PREP}; sleep infinity" | jq -Rs .)]"
fi

# >>>REPLAY:coordinator-rail-gate>>>
# FU-088(a): defer the tick while the subscription is 429-latched — the cron re-fires; a spawn
# now would just die on the same limit. Fail-open from the jail (proxy unreachable = proceed).
# homelab#439 leg 3 (2026-09-18): a GO-RAIL session is not gated by the Anthropic latch — it does
# not draw that window at all, and gating it there is what kept the coordinator deferring while
# every other role had already failed over. The scan picked the rail seconds ago
# (coordinator-scan.sh `coordinator_rail`) and handed it down as --model, so re-probing here would
# only re-ask a question already answered. A manual/jail run with an explicit Go --model takes the
# same branch, deliberately.
# FU-270: a GATEWAY session (the coordinator-gateway-session block) is not gated here either — the
# gateway's admission walk IS its capacity answer (as for a worker ride under the knob), asked
# in-pod, and the FU-088 latch is not consulted there.
case "${LAUNCH:+launch}${GW_COORD:+gateway}:${MODEL:-}" in
  launch:*)
    echo "→ launch pod (homelab#1910): no LLM session — the worker launcher probes its own FU-088 gates"
    ;;
  gateway:*)
    echo "→ coordinator session admits through the agent-gateway in-pod (FU-270) — the FU-088 latch does not gate it"
    ;;
  :opencode-go/*)
    echo "→ coordinator tick on the Go rail (${MODEL}) — the Anthropic FU-088 latch does not gate it"
    ;;
  *)
    if ! SUBSCRIPTION_TIER=dispatch bash "$HERE/subscription-latch.sh"; then
      echo "→ coordinator tick deferred — subscription rate-limited (FU-088 latch)"
      exit 0
    fi
    ;;
esac
# <<<REPLAY:coordinator-rail-gate<<<

# ── DISPATCH PHASE TIMINGS — the coordinator's own two rows (FU-160, homelab#319) ───────────────
# The other half of `agent_dispatch_phase_seconds`; the design note (own metric name, per-stack
# (project, role) group, why NOT the launcher's family) is in agents/coordinator-scan.sh beside its
# `>>>REPLAY:dispatch-phase>>>` block and is not restated here. What is specific to this side:
#
#   coordinator-spinup    `apply` → `condition=Ready`: schedule + image pull + container start.
#                         51s in the spike's specimen — the single biggest line in the dispatch
#                         chain, and the one nobody could attribute after the fact.
#   coordinator-session   Ready → the log stream ends: the whole headless tick as ONE number.
#
# THE FAMILY IS RE-PUSHED WHOLE, for the launcher's reason (homelab#287): the pushgateway replaces
# per metric NAME within a group, so a push carrying only `coordinator-session` would DELETE the
# `coordinator-spinup` series pushed a minute earlier and every dispatch would end holding exactly
# one number. Accumulating also means a tick that dies mid-flight leaves the phase it did complete.
#
# A SEPARATE GROUP from the scan's (`role=coordinator` vs `role=coordinator-scan`) — same reason:
# two processes pushing one metric name into one group means one of them silently wins.
# >>>REPLAY:dispatch-phase-session>>>
CS_PHASE_PGW="${AGENT_PUSHGATEWAY_URL-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
CS_PHASE_FAMILY=""      # every phase closed so far, in exposition format — re-pushed as one family
CS_PHASE_WARNED=""
cs_now() { date -u +%s; }     # replay seam: the wall clock
CS_PHASE_MARK="$(cs_now)"
cs_phase_arm() { CS_PHASE_MARK="$(cs_now)"; }   # open the first phase where the pod is asked for
cs_phase() {   # $1 = coordinator-spinup | coordinator-session — close the open phase and publish
  local phase="${1:-}" now
  case "$phase" in
    coordinator-spinup|coordinator-session) ;;
    *) echo "cs_phase: unknown phase '${phase}' — nothing pushed" >&2; return 0 ;;
  esac
  now="$(cs_now)"
  CS_PHASE_FAMILY="${CS_PHASE_FAMILY}agent_dispatch_phase_seconds{phase=\"${phase}\"} $(( now - CS_PHASE_MARK ))
"
  CS_PHASE_MARK="$now"
  # No gateway (explicitly disabled) or no project to key on → the clock still advances, nothing is
  # published. Best-effort by construction: a tick that deferred because a metrics sink was down
  # would be a strictly worse bug than the invisibility this metric exists to fix.
  [ -n "$CS_PHASE_PGW" ] && [ -n "$MAIN_REPO" ] || return 0
  printf '%s\n%s\n%s' \
    "# TYPE agent_dispatch_phase_seconds gauge" \
    "# HELP agent_dispatch_phase_seconds Seconds one dispatch spent in a COORDINATOR-owned phase above the launcher (FU-160)." \
    "$CS_PHASE_FAMILY" \
    | curl -fsS --max-time 5 --data-binary @- \
        "${CS_PHASE_PGW}/metrics/job/agent_dispatch_phase/project/${MAIN_REPO}/role/coordinator" >/dev/null 2>&1 \
    || { [ -n "$CS_PHASE_WARNED" ] \
           || echo "cs_phase: pushgateway unreachable (${CS_PHASE_PGW}) — the tick is unaffected; this dispatch contributes no agent_dispatch_phase_seconds (a jail run lands here: the ClusterIP does not cross the BGP boundary)" >&2
         CS_PHASE_WARNED=1; }
  return 0
}
# <<<REPLAY:dispatch-phase-session<<<
cs_phase_arm   # spin-up opens HERE: the FU-088 latch above may exit without a pod ever existing

# FU-146 atomic gate (item sessions): reap a TERMINAL same-key holder, refuse a LIVE one, then
# `create` (NOT apply — apply would silently adopt/patch an existing pod and the whole idempotency
# story dies). Same donor shape as agent-session.sh's issue/pr gate (line ~1459); transposed to the
# deterministic `coordinator-<repo>-<item-key>` pod name. Tick/janitor/interactive sessions keep
# timestamp names and are untouched by the gate (nothing to test-and-set on).
# >>>REPLAY:session-atomic-gate>>>
# The scan island's switch for the item create (Goal #4305; islands/scan/specs/switch-over.md): scan_island_impl,
# scan_island_dispatch. A checkout without the island, or a composition without HERE, keeps both undefined, and the
# old gate and the old create run.
if [ -n "${HERE:-}" ] && [ -f "$HERE/../islands/scan/bin/member.sh" ]; then . "$HERE/../islands/scan/bin/member.sh"; fi
# The island's entry takes an item create in a pod: it calls kubectl from PATH, so a launcher that carries a
# kubeconfig flag (the jail) keeps the old code.
session_island_create() { [ -n "${ITEM:-}" ] && [ -z "${KUBE:-}" ] && [ "$(scan_island_impl 2>/dev/null)" = new ]; }
session_island_pipe() {   # stdin = the rendered manifest; returns the entry's exit code (0 created, 3 refused, 4 read failed)
  local m rc=0
  m="$(mktemp)"
  if ! "$KUBECTL" -n "$NS" create --dry-run=client -o json -f - > "$m"; then
    rm -f "$m"
    echo "PREFLIGHT REFUSED (atomic): the manifest of ${POD} did not render to JSON (see kubectl error above)." >&2
    return 3
  fi
  scan_island_dispatch create --item "$ITEM" --loop-ns "$NS" --manifest "$m" || rc=$?
  rm -f "$m"
  return "$rc"
}
session_atomic_gate() {
  # The scan island's member (Goal #4305): its create entry reads the same-key pod, reaps and refuses; the body below is the fallback.
  if session_island_create; then return 0; fi
  EXISTING_PHASE="$("$KUBECTL" $KUBE -n "$NS" get pod "$POD" -o jsonpath='{.status.phase}' 2>/dev/null || true)"
  case "$EXISTING_PHASE" in
    Succeeded|Failed)
      echo "→ reaping terminal same-key pod ${POD} (${EXISTING_PHASE}) before re-dispatch"
      "$KUBECTL" $KUBE -n "$NS" delete pod "$POD" --ignore-not-found >/dev/null 2>&1 || true;;
    "") :;;  # no holder — create proceeds
    *)
      echo "PREFLIGHT REFUSED: coordinator session pod ${POD} already ${EXISTING_PHASE} — this item is being ridden (FU-146); resume/wait, don't fork." >&2
      exit 3;;
  esac
}
# <<<REPLAY:session-atomic-gate<<<
# The item-mode create is the atomic test-and-set: `create` fails with AlreadyExists if a racing
# dispatcher won the (repo, item) key between the gate's read and the create. `session_atomic_gate`
# EXITS 3 on a live holder (not `return`), so the launcher aborts — never falls through to an apply.
if [ -n "$ITEM" ]; then
  session_atomic_gate
  CREATE_CMD="create"
else
  CREATE_CMD="apply"
fi
# >>>REPLAY:coordinator-rail-label>>>
# A coordinator served from the Go rail draws the OPENCODE windows, not the Anthropic
# subscription — so it must NOT carry the FU-088 semaphore's label (that selector counts
# Anthropic slots) and MUST carry the rail label the Go
# semaphore counts (OPENCODE_MAX_RUNNING, openrouter-proxy.py GO_SESSION_SELECTOR). Same
# inversion the reviewer's pod template shipped until 2026-09-17 (reviewer-rail-label): the
# failover fires precisely BECAUSE the Anthropic window is latched, so a mislabelled ride
# consumes the slot it was meant to free — and is invisible to the Go bound.
# A LAUNCH pod (homelab#1910) runs no LLM at all: it draws neither window, so it carries neither
# semaphore label — its ride's own pod is what the semaphores count.
case "${LAUNCH:+launch}:${MODEL:-}" in
  launch:*)        COORD_RAIL_LABEL=', "homelab.teststuff.net/launch": agent-session';;
  :opencode-go/*)  COORD_RAIL_LABEL=', "homelab.teststuff.net/rail": opencode-go';;
  *)               COORD_RAIL_LABEL=', "homelab.teststuff.net/subscription-session": claude';;
esac
# <<<REPLAY:coordinator-rail-label<<<
# ADR-181: a detached item pod may host a launcher for as long as it rides — a handed-over launch,
# or a --launch pod. The launcher re-admits up to two more rides after a counted strike, so the
# deadline is the session's hour + three rides at the ride's own bound (agent-session.sh
# AGENT_POD_DEADLINE_S, 4 h each) + 30 min for prep and gates = 48600 s. It is a last bound only:
# the session is bound by coord_session_watch in the pod, a pod that never starts by the scan's
# pod stage (a session pod Pending for over an hour is deleted — islands/scan, SCAN-LANE-WALK;
# the hour this pod's own deadline gave it before), and each ride by its own pod's deadline.
# Every other pod keeps the hour.
# >>>REPLAY:coordinator-pod-deadline>>>
CS_POD_DEADLINE_DEFAULT=3600
if [ -n "${ITEM:-}" ] && [ -n "${DETACH:-}" ]; then CS_POD_DEADLINE_DEFAULT=48600; fi
# <<<REPLAY:coordinator-pod-deadline<<<
# >>>REPLAY:coordinator-pod-manifest>>>
# The rendered Pod IS the dispatch (agents/replay/fixtures/coordinator-pod-manifest pins it whole,
# the kubectl stub's STDIN capture): the SA the gateway's TokenReview sees, the mounts the in-pod
# launchers read, the env the session inherits.
# FU-270 (c), the loop flip (2026-10-21): a session pod of a stack in the /sessions set carries
# AGENT_GATEWAY=sessions, so the worker launcher that runs IN it (agents/agent-session.sh) admits
# every ride through the agent-gateway's POST /sessions (gateway/specs/use-cases/uc-1-worker-ride.md)
# (none of them consults a route). Gated on STACK here — the same set test the launcher's own
# guard makes (gw_stack_in_set) — so no stack outside the set has a coordinator brief ever sees the knob (PR#2788
# review: an unconditional env line told oracle/circles/sleep to skip the mint their rides still
# need). The knob is env-only, no claim field, by design.
. "${HERE:-${REPLAY_ROOT:+$REPLAY_ROOT/agents}}/gateway-admit.sh"
GW_KNOB_ENV=""
if gw_stack_in_set "${STACK:-}"; then
  GW_KNOB_ENV='        - name: AGENT_GATEWAY
          value: "sessions"'
fi
cat <<EOF | if session_island_create 2>/dev/null; then session_island_pipe; else "$KUBECTL" $KUBE -n "$NS" "$CREATE_CMD" -f -; fi \
  || { _crc=$?; if session_island_create 2>/dev/null; then exit "$_crc"; fi; echo "PREFLIGHT REFUSED (atomic): ${CREATE_CMD} of ${POD} failed — a racing dispatcher won the (repo, item) key, or the manifest is invalid (see kubectl error above)." >&2; exit 3; }
apiVersion: v1
kind: Pod
metadata:
  name: ${POD}
  labels: { app: agent-coordinator${COORD_RAIL_LABEL} }
spec:
  restartPolicy: Never
  # This is a BARE pod — no Job, no controller, no owner. Without a deadline a wedge at any phase
  # hangs forever and only surfaces via KubePodNotReady 15+ min later (homelab#94: the janitor sat
  # 40min in ContainerCreating on a volume that could not attach, while its two sibling namespaces
  # completed in seconds). activeDeadlineSeconds counts from pod START. For a detached item pod it
  # is the last bound only (ADR-181, set above this manifest): the scan's pod stage ends a Pending
  # wedge at one hour and the session has its own limit. Every other pod keeps one hour here.
  activeDeadlineSeconds: ${COORDINATOR_POD_DEADLINE_S:-${CS_POD_DEADLINE_DEFAULT:-3600}}
  terminationGracePeriodSeconds: 5
  serviceAccountName: ${POD_SA}
  containers:
    - name: coordinator
      image: ${IMAGE}
      args: ${ARGS}
      env:
        - name: HOME
          value: "/home/node"
        # Per-stack scope: which stack + repos this coordinator owns this session, and the
        # stack's main repo (the cwd). Exposed as env for forward-compat with the AgentStack claim.
        - name: STACK
          value: "${STACK}"
        - name: AGENT_REPOS
          value: "${STACK_REPOS}"
        - name: MAIN_REPO
          value: "${MAIN_REPO}"
        # ADR-097: the scan-computed worker-parallelism allowance for this item's repo. The
        # session's agent-session.sh invocations inherit it (its WIP pre-flight reads this env),
        # so the raise stays launcher-owned end-to-end — the LLM never assembles the number.
        - name: AGENT_WIP_LIMIT
          value: "${WIP_LIMIT}"
        # ADR-181: a hand-over is one foreground shell call of up to five minutes, and a HELD
        # launcher one of up to the session's hour. The harness's own limits (2 min by default,
        # 10 min at most) would kill both: the default covers the hand-over, the most a held ride.
        - name: BASH_DEFAULT_TIMEOUT_MS
          value: "600000"
        - name: BASH_MAX_TIMEOUT_MS
          value: "3600000"
        # FU-270 (c), the loop flip: AGENT_GATEWAY=sessions for the stacks in the /sessions set (empty
        # elsewhere — the GW_KNOB_ENV gate above; the launcher guards on the same set).
${GW_KNOB_ENV}
        # Provenance for the transcript manifest (docs/agents/observability-and-retro.md §A1).
        - name: MODEL
          value: "${MODEL}"
        # ADR-106 (5) detach: the pod pushes its own session row and rings the launcher-resolved
        # completion doorbell (detach_post). CS_DOORBELL_JSON is empty on streamed/non-item runs,
        # which no-ops the in-pod block. The gateway var mirrors the scan's '-' default (an
        # explicitly EMPTY value stays a disable, only unset gets the cluster default).
        - name: AGENT_PUSHGATEWAY_URL
          value: "${AGENT_PUSHGATEWAY_URL-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
        - name: CS_DOORBELL_JSON
          value: '${DOOR_JSON}'
        # A0 standard rail: Claude Code exports OTLP metrics+logs (GenAI conventions) to the
        # in-cluster collector (argocd/resources/otel-collector/) → Loki + Prometheus. Telemetry
        # only — transcripts stay the durable record. Override endpoint with OTLP_ENDPOINT.
        - name: CLAUDE_CODE_ENABLE_TELEMETRY
          value: "1"
        - name: OTEL_METRICS_EXPORTER
          value: "otlp"
        - name: OTEL_LOGS_EXPORTER
          value: "otlp"
        - name: OTEL_EXPORTER_OTLP_PROTOCOL
          value: "http/protobuf"
        - name: OTEL_EXPORTER_OTLP_ENDPOINT
          value: "${OTLP_ENDPOINT:-http://otel-collector.monitoring.svc.cluster.local:4318}"
        - name: OTEL_RESOURCE_ATTRIBUTES
          value: "service.name=claude-code,role=coordinator,stack=${STACK:-none}"
        # Transcript capture (§A1): the WRITE-ONLY key for the agent-transcripts bucket, same-ns
        # Secret written by the Crossplane Workspace (agents/coordinator/garage-workspace.yaml).
        # optional:true → sessions still run before the Workspace has reconciled (upload skips).
        - name: AGENT_TS_ENDPOINT
          value: "http://garage.garage.svc.cluster.local:3900"
        - name: AGENT_TS_BUCKET
          value: "agent-transcripts"
        - name: AGENT_TS_ACCESS_KEY_ID
          valueFrom:
            secretKeyRef: { name: agent-transcripts-s3, key: writer_access_key_id, optional: true }
        - name: AGENT_TS_SECRET_ACCESS_KEY
          valueFrom:
            secretKeyRef: { name: agent-transcripts-s3, key: writer_secret_access_key, optional: true }
        # gh/git ops: read+label issues, open/merge PRs across the project repos. The coordinator-git
        # token is a ~1h GitHub App token that ESO re-mints ~hourly — too short for a long session if
        # frozen as an env var. So ALSO mount it as a file (below) and point the image's gh-wrapper at
        # it via GH_TOKEN_FILE; the wrapper reads the LIVE token per call. The env stays as a fallback
        # for the pre-wrapper image.
        - name: GH_TOKEN
          valueFrom:
            secretKeyRef: { name: coordinator-git, key: GH_TOKEN, optional: true }
        - name: GH_TOKEN_FILE
          value: "/var/run/coordinator-git/GH_TOKEN"
      volumeMounts:
        - { name: coordinator-git, mountPath: /var/run/coordinator-git, readOnly: true }
        # GW-SESSIONS-AUTH (FU-270): the gateway caller token at the worker launcher's DEFAULT
        # AGENT_GATEWAY_CALLER_TOKEN_FILE path (agents/agent-session.sh, which runs IN this pod —
        # the scan Workflow pod only spawns this one). LIVE for a stack in the /sessions set since the loop
        # flip (AGENT_GATEWAY=sessions in the env above, FU-270 (c)); inert in any other stack's pod.
        - { name: gateway-token, mountPath: /var/run/secrets/agent-gateway, readOnly: true }
        # Persist Claude Code session transcripts (the interactive session's only "log"). Mounts a
        # subdir of ~/.claude so the image-baked settings.json / .claude.json are untouched.
        - { name: transcripts, mountPath: /home/node/.claude/projects }
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        runAsGroup: 1000
        allowPrivilegeEscalation: false
        capabilities: { drop: ["ALL"] }
        seccompProfile: { type: RuntimeDefault }
      resources:
        requests: { cpu: "250m", memory: "512Mi" }
        limits:   { cpu: "2",    memory: "2Gi" }
  securityContext:
    fsGroup: 1000          # make the RWX transcripts volume writable for the non-root (1000) user
  volumes:
    # kubelet keeps a mounted Secret current as ESO re-mints it (~1min lag) — the gh-wrapper reads the
    # live token from here so a multi-hour session never uses a stale 1h token.
    - name: coordinator-git
      secret: { secretName: coordinator-git, optional: true }
    # Durable, shared transcript store (RWX) — survives pod deletion, accumulates across sessions.
    # optional via a claim that must exist; if absent, the pod won't start, so it's part of bootstrap.
    - name: transcripts
      persistentVolumeClaim: { claimName: coordinator-transcripts }
    # GW-SESSIONS-AUTH (FU-270): this pod's projected ServiceAccount token (${POD_SA}; the loop's
    # agentstack-loop is a callers entry in the gateway policy), audience agent-gateway, the
    # shortest expiry the API allows; kubelet rotates the file and the launcher re-reads it per
    # call. Same shape as the gateway-token volume in agents/coordinator/specs-review-argo.yaml.
    # Pod spec only: the gateway's TokenReview is its own RBAC. Live where the env above carries
    # AGENT_GATEWAY=sessions (the /sessions set, FU-270 (c)). (No backticks in this heredoc: it is UNQUOTED, they execute.)
    - name: gateway-token
      projected:
        sources:
          - serviceAccountToken: { audience: agent-gateway, expirationSeconds: 600, path: token }
EOF
# <<<REPLAY:coordinator-pod-manifest<<<

echo "→ waiting for ${POD} (clone)…"
"$KUBECTL" $KUBE -n "$NS" wait --for=condition=Ready pod/"${POD}" --timeout=180s || true
# FU-160: `|| true` above is load-bearing for this row too — a pod that never went Ready still
# spent that time, and a timed-out wait must publish the number rather than lose it.
cs_phase coordinator-spinup

# Interactive sessions: the pod stays up (sleep infinity), so when THIS launcher exits (user left
# claude / detached), exec the upload function in the pod. Headless pods upload in-pod instead —
# their container has already run to completion by the time the launcher exits.
if [ -z "$RUN_CMD" ]; then
  upload_transcripts_via_exec() {
    "$KUBECTL" $KUBE -n "$NS" exec "${POD}" -- bash -lc "${UPLOAD_FN}
upload_transcripts" \
      || echo "→ transcript upload skipped (pod gone or upload failed — the nightly sync covers it)"
  }
  trap 'exit 130' INT TERM   # convert signals to a normal exit so the EXIT trap below still runs
  trap upload_transcripts_via_exec EXIT
fi

if [ -n "$RUN_CMD" ]; then
  if [ -n "$DETACH" ]; then
    # ADR-106 (5): stop at pod-Ready. The pod owns the transcript upload, its own session row
    # (role/coordinator-pod group) and the completion doorbell (detach_post) — so the caller's
    # `coordinator-scan` mutex is held for spin-up minutes, never for a streamed session.
    echo "→ detached: ${NS}/${POD} runs the session in-pod; delete with: kubectl -n ${NS} delete pod ${POD}"
    exit 0
  fi
  "$KUBECTL" $KUBE -n "$NS" logs -f "${POD}" || true
  # FU-160: the headless tick as one number. Only this branch closes it — an interactive session is
  # driven by a human at a terminal, so "how long did it take" is not a platform latency at all.
  cs_phase coordinator-session
  echo "→ pass finished. delete with: kubectl -n ${NS} delete pod ${POD}"
  # ── Doorbell on unit completion (2026-08-05) ────────────────────────────────────────────────
  # A finishing RIDE has rung /coordinate since FU-085; a finishing COORDINATOR never did, so every
  # hop of a multi-step chain waited for the next */30 cron. The goal lane (FU-090 leg (c)) is the
  # worst case because its chain is long and each step is seconds of work:
  #   child PR merges -> close the child -> goal-review -> sibling dispatches
  # Three cron waits = up to 90 minutes of dead time. Measured live: circles#24 merged 16:09,
  # goal-review fired 16:30.
  # ITEM MODE ONLY. A janitor tick is report-only and must not chain; an interactive session has a
  # human driving it. `unit: "-"` = "something moved, re-scan" rather than naming the next unit —
  # the scan owns scheduling (ADR-094), and it is the thing that knows what became actionable.
  # Termination: the scan emits "nothing actionable" and stops when the board drains, and the
  # coordinator-scan MUTEX serialises ticks, so this speeds the loop up rather than multiplying it.
  # ⚠ If a scan bug ever made work look permanently actionable this would spin — that is the FU-069
  # anomaly-breaker's job, not this doorbell's. Fail-open: a doorbell that cannot be rung must never
  # fail the pass that already succeeded.
  if [ -n "${ITEM:-}" ]; then
    # >>>REPLAY:coordinator-ring-door-exit>>>
    _cstack="$(jq -r --arg s "$STACK" '.stacks[]|select(.name==$s)|.name' "${HERE}/stacks.json" 2>/dev/null | head -1)"
    if [ -n "$_cstack" ] && [ "$_cstack" != "null" ]; then
      _cdoor="{\"stack\":\"${_cstack}\",\"loop_ns\":\"${_cstack}-agents\",\"unit\":\"-\"}"
    else
      _cdoor="{\"repo\":\"${MAIN_REPO}\",\"unit\":\"-\"}"
    fi
    # <<<REPLAY:coordinator-ring-door-exit<<<
    # ⚠ DO NOT ring while the subscription is latched — the doorbell feeds the constraint it is
    # waiting on (2026-08-06, circles#31). Observed spin, three cycles in eight minutes:
    #   scan → item session → FU-088 defers the dispatch → session ends → RINGS → scan → …
    # The deferral is correct; the retry shape is not. Coordinator sessions are themselves
    # labelled `subscription-session: claude`, so each lap of that loop SPENDS the very capacity
    # it is spinning for, and nothing bounds it but session duration (~2-3 min). With the 7d
    # window binding (0.80 vs the heavy tier's 0.8) that is days of self-sustaining burn.
    # A woken scan can only dispatch work that will defer for the same reason, so the ring buys
    # nothing here. The `*/30` cron backstop still covers any non-subscription work — this trades
    # ≤30 min of edge latency, while limited, against an unbounded loop. Level-triggered wins.
    # Fail-open exactly like the tick gate above: an unreachable proxy rings as before.
    if ! SUBSCRIPTION_TIER=dispatch bash "$HERE/subscription-latch.sh" 2>/dev/null; then
      echo "→ coordinator doorbell SKIPPED — subscription latched; ringing would re-dispatch work that defers again (cron backstop owns it)"
    else
      curl -m 5 -s -X POST -H "Content-Type: application/json" -d "$_cdoor" \
        "${AGENT_LOOP_WEBHOOK:-http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000}/coordinate" \
        >/dev/null 2>&1 && echo "→ coordinator doorbell rung (/coordinate ${_cdoor})" || true
    fi
  fi
else
  # `wait --for=condition=Ready` fires the instant the container process starts — it does NOT gate on
  # the in-container `git clone` (headless sequences clone→claude in one command, but the interactive
  # attach is a separate exec that can outrun the clone). Poll for the brief file so we never attach
  # `claude --append-system-prompt-file ${BRIEF}` before the clone has written it.
  "$KUBECTL" $KUBE -n "$NS" exec "${POD}" -- bash -lc "until [ -f ${BRIEF_PATH} ]; do sleep 0.5; done" 2>/dev/null || true
  ATTACH="kubectl --kubeconfig tofu/kubeconfig -n ${NS} exec -it ${POD} -- bash -lc 'cd /work/${MAIN_REPO} 2>/dev/null || cd /work/homelab; exec ${GO_CTX_ENV:+env ${GO_CTX_ENV}}claude ${COMMON_FLAGS}${SEED_SUFFIX}'"
  echo "→ coordinator pod ${POD} ready (brief: ${BRIEF}; model: ${MODEL}${SEED:+; seeded})."
  if [ -n "$NO_ATTACH" ]; then
    echo "→ attach the interactive coordinator from a real terminal:"
    echo "    ${ATTACH}"
    echo "  remove when done:  kubectl --kubeconfig tofu/kubeconfig -n ${NS} delete pod ${POD}"
  else
    echo "  exit leaves the pod up; remove with:  kubectl -n ${NS} delete pod ${POD}"
    "$KUBECTL" $KUBE -n "$NS" exec -it "${POD}" -- bash -lc 'cd /work/'"${MAIN_REPO}"' 2>/dev/null || cd /work/homelab; exec '"${GO_CTX_ENV:+env ${GO_CTX_ENV}}"'claude '"${COMMON_FLAGS}${SEED_SUFFIX}"
  fi
fi
