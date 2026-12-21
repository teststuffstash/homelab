#!/usr/bin/env bash
# reviewer-session — review a project PR with Claude Code (subscription) in a scoped pod.
#
# The GATE between "worker opened a PR" and "GitHub auto-merges it". Shape-wise it's the worker's
# sibling (agent-session.sh): clone the PROJECT repo, check out the PR branch, run a headless pass,
# pod self-terminates. It renders a VERDICT as a native GitHub PR review (approve / request-changes) —
# not a homegrown flag — so branch protection ("require 1 approving review + CI green") turns that
# verdict into a mechanical merge gate, and GitHub's auto-merge completes the PR. Nobody clicks merge.
#
# Two distinct identities, on purpose:
#   • LLM auth = the operator SUBSCRIPTION via the ADR-087 ref rail (the pod holds only
#     ref:agent-coordinator/coordinator-claude; the egress proxy injects the token — FU-066d): free at
#     margin, a strong model, deliberately DECORRELATED from the cheap OpenRouter model that wrote the
#     PR. Reviewer must be at least as capable as the author; same model = same blind spots. Review +
#     coordination are the SAFETY NET, so they run on the SUBSCRIPTION with a capable model — NOT the cheap
#     OpenRouter models the workers use. Don't cheap out on the reviewer. On the PLATFORM stack the gateway
#     picks the model (policy.json roles.reviewer = tier `heavy` → anthropic `[opus, fable]`, so opus); the
#     `sonnet` default below is the old-proxy path's (every other stack, and the gateway's fallback).
#     (Proven live: on sleep-tracking#9 a *sonnet* reviewer caught the *coordinator's* own misjudgment —
#     dispatching a review on a DIRTY, superseded PR — and recommended close. Sonnet is sufficient here;
#     opus is available for a genuinely high-stakes PR via --model, but it is not the default.)
#   • VISIBILITY — the reviewer must see enough to reason about MESSY situations, not just the diff: it
#     does a FULL `gh repo clone` (master present) + `gh pr checkout`, so it can diff the PR against
#     current master and spot conflicts/supersession (that's how it found master's ced837d superseded #9).
#     Don't reduce it to a shallow/diff-only clone — visibility into master + history is load-bearing.
#   • GitHub identity = a SEPARATE review-bot App (reviewer-git → GH_TOKEN, e.g. homelab-reviewer[bot]).
#     GitHub blocks self-approval, so the reviewer MUST be a different bot than the worker that opened
#     the PR (homelab-agents[bot]) — reusing coordinator-git/agent-git-token would fail with
#     "Can not approve your own pull request". The review App needs only pull_requests:write +
#     contents:read — NO merge/contents:write (auto-merge does the merge).
# Both Secrets live in ns agent-coordinator; a Pod can't cross-mount a Secret, so the reviewer runs
# there. The reviewer only READS the diff + submits a review — it never executes project code (CI does
# that), so it needs neither the project's egress/budget sandbox nor merge rights.
#
#   bash agents/reviewer-session.sh sleep-tracking 8
#       → clone teststuffstash/sleep-tracking, `gh pr checkout 8`, /code-review, submit verdict, exit.
#
# The project-specific review rubric lives IN THE PROJECT REPO at .agents/review.md (versioned with
# the code, visible to PR authors) and is appended as Claude's system prompt — the same mechanism the
# coordinator uses for its own brief. The GENERIC "how to review" behavior is the PROMPT below: a code
# PR runs /code-review (built into the image's Claude Code); a DEPENDENCY/MAJOR bump (label major /
# deps-review, or a lockfile-only diff crossing a major) instead triggers a MIGRATION INVESTIGATION —
# read the tool's upstream breaking-changes, map them onto this repo's usage, comment concretely, and
# leave the merge to a human. Absent .agents/review.md, we just run the generic reviewer.
#
# Operator-side, ONCE (see docs/github-setup.md §2/§5):
#   • homelab-reviewer App + reviewer-git Secret:  scripts/github-app-bootstrap.sh homelab-reviewer
#       (check|manifest|convert|secrets|verify) → then apply agents/coordinator/reviewer-git.yaml
#   • merge gate = tofu/github/ (rulesets, NOT a shell script): the reviewer-approval gate is a per-repo
#       `pull_request` rule in repo_rulesets.tf → `tofu -chdir=tofu/github apply` (outside the jail).
#   • per-repo auto-merge + auto-delete-branch (not in tofu yet): `gh api -X PATCH /repos/<org>/<repo>`
#   • the worker arms it per PR:  gh pr merge <N> --auto --squash
# No new in-cluster RBAC (the pod spawns nothing and mints nothing; default SA is enough).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

# ── the ONE body parser (ADR-122 (3), homelab#1430/#1431) ───────────────────────────────────────
# The reviewer's two body-grammar reads (`alert-fp:` here, `Touches:` in the pod-side TOUCHESPART
# below) go through agents/issue_body.py: machine block first, the legacy line-anchored form as
# the transition-window fallback, one `LEGACY-GRAMMAR <key> <repo>#<n>` line to stderr per
# fall-through (the migration meter — never suppressed). Fail-soft, unlike the launcher's
# pre-flight: this session REVIEWS, it does not gate dispatch, and its stated degrade for every
# unreadable input is already "no signal" rather than "clean".
# >>>REPLAY:reviewer-body-parser>>>
rv_ib_get() {   # <key> <ref>  — body on stdin
  if ! command -v python3 >/dev/null 2>&1 || [ ! -f "$HERE/issue_body.py" ]; then
    echo "WARN reviewer: cannot reach the ONE body parser (python3 + $HERE/issue_body.py) — \`$1:\` reads as absent" >&2
    cat >/dev/null
    return 0
  fi
  # The parser's exit code is the caller's to read: 2 = MALFORMED block, which is NO SIGNAL,
  # never "absent" (bot review, PR#1459 — the TOUCHES-ESCAPES site below already does this).
  python3 "$HERE/issue_body.py" get "$1" --ref "$2"
}
# <<<REPLAY:reviewer-body-parser<<<
if [ -f "${HERE}/../tofu/kubeconfig" ]; then KUBE="--kubeconfig ${HERE}/../tofu/kubeconfig"; else KUBE=""; fi
KUBECTL="$(command -v kubectl || true)"
[ -n "$KUBECTL" ] || KUBECTL="${HERE}/../.devbox/nix/profile/default/bin/kubectl"
[ -x "$KUBECTL" ] || KUBECTL="kubectl"

ORIG_ARGS=("$@")   # the gateway-outcome re-admission re-enters with the SAME argv (reviewer-gateway-outcome)
PROJECT="${1:?usage: reviewer-session <project> <pr-number> [--repo owner/name] [--model m] [--rubric path]}"
PR="${2:?usage: reviewer-session <project> <pr-number> ...}"
shift 2 || true
# Stack for the telemetry attrs (cost attribution): derived from the claims mirror, tolerant of
# both repo-entry shapes (plain string and {name:} object). Env override wins; unknown → none.
STACK_LABEL="${STACK_LABEL:-$(jq -r --arg r "$PROJECT" \
  '.stacks[] | select([.repos[] | if type=="object" then .name else . end] | index($r)) | .name' \
  "$(dirname "$0")/stacks.json" 2>/dev/null | head -1)}"
STACK_LABEL="${STACK_LABEL:-none}"

# Pro/Max subscription ⇒ sonnet (a strong reviewer, free at margin). Override for a high-stakes PR
# (e.g. --model opus) or a metered run. Rubric path is relative to the project repo root.
REPO_SLUG=""; MODEL="sonnet"; RUBRIC=".agents/review.md"; PERM_MODE="bypassPermissions"; ROUND="1"; GO_SERVED=0; MODEL_RAIL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --repo)            REPO_SLUG="$2"; shift 2;;   # owner/name or full URL; default teststuffstash/<project>
    --model)           MODEL="$2"; MODEL_SET_EXPLICIT=1; shift 2;;
    --rubric)          RUBRIC="$2"; shift 2;;      # project-relative path to the review system prompt
    --permission-mode) PERM_MODE="$2"; shift 2;;
    --round)           ROUND="$2"; shift 2;;       # review iteration on this PR (transcript prefix reviewer-r<N>)
    --loop-ns)         LOOP_NS_ARG="$2"; shift 2;;  # FU-080 perStack: run the reviewer pod in <stack>-agents as agentstack-loop; the review-bot token is fetched per-run from the proxy's TokenReview-gated /loop-git-token?role=reviewer (no Secret in that ns)
    --decorrelate-from) DECORRELATE_FROM="$2"; shift 2;;  # model family to decorrelate from (M5 evidence row — the served model, never the requested id)
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done

# ── THE OPT-OUT GATE (homelab#204) ──────────────────────────────────────────────────────────────
# Honor the stack's `reviewer.enabled` knob HERE, at the one point ALL THREE dispatch sites pass
# through: the reflex tick, the `review-perstack` Sensor trigger, and the global `review`
# WorkflowTemplate (the latter two in agents/coordinator/review-argo.yaml, both `exec bash
# .../reviewer-session.sh`). The knob shipped inside the reflex tick alone, so on 2026-08-09 08:00Z
# the Sensor path reviewed, APPROVED and auto-merged agent-runtime#57 for a stack that had opted
# out — in the same minute the tick logged the correct skip. reviewer-optout.sh is the single read
# and the single (fail-CLOSED) posture; it prints its own reason to stderr.
# FIRST, deliberately: before the head-sha probe, before the latch, before the pod. A disabled
# stack must cost neither a GitHub call nor a subscription session.
# ⚠ The prompt's STEP 0 cannot stand in for this. That self-guard runs INSIDE the reviewer pod —
# by then the review the operator disabled has already been dispatched and paid for. This is the
# shell-level backstop the two Argo comments already claim exists.
# >>>REPLAY:optout-gate>>>
if ! bash "$HERE/reviewer-optout.sh" "$PROJECT"; then
  echo "→ review of ${PROJECT}#${PR} NOT dispatched — reviewer disabled for this stack (homelab#204)"
  exit 0
fi
# <<<REPLAY:optout-gate<<<

# ── THE SLO TEETH GATE (homelab#831, FU-104) ──────────────────────────────────────────────────
# Honor the stack's error budget burn state HERE, at the one point ALL dispatch sites pass
# through: the reflex tick AND the primary edge path (github-exporter → Sensor → review
# WorkflowTemplate). The teeth shipped inside the reflex tick alone, so on a burnt stack the
# edge path still dispatched a review, approved it, and auto-merge still fired — exactly the
# homelab#204 shape one lane over. slo-teeth.sh is the single read and the single (FAIL-OPEN)
# posture; it prints its own reason to stderr.
# FIRST, deliberately: before the head-sha probe, before the latch, before the pod. A burnt
# stack must cost neither a GitHub call nor a subscription session.
# FAIL-OPEN: a dead Prometheus must never freeze every merge lane (rule #6 in reverse —
# availability of the gate < the gate). An unreachable metric is NOT evidence of a burnt budget.
# >>>REPLAY:slo-teeth-gate>>>
if ! bash "$HERE/slo-teeth.sh" "$PROJECT"; then
  echo "→ review of ${PROJECT}#${PR} NOT dispatched — stack error budget burnt (auto-merge lane demoted to human, FU-104)"
  exit 0
fi
# <<<REPLAY:slo-teeth-gate<<<


# ── MCP knob read (#1041) ──────────────────────────────────────────────────────────────────────
# Read from reviewer-optout.sh's mcp_knob() — the ONE claims read for reviewer dispatch
# (homelab#204 two-readers-one-mirror class). The MCP endpoint is stack-wide (spec.mcp), not
# per-repo. Absent = no MCP config rendered.
MCP_ENDPOINT=""; MCP_TOOLS=""
_mcp_knob="$(bash "$HERE/reviewer-optout.sh" --mcp-knob "$PROJECT" 2>/dev/null)" || _mcp_knob=""
if [ -n "$_mcp_knob" ]; then
  MCP_ENDPOINT="${_mcp_knob%%|*}"
  MCP_TOOLS="${_mcp_knob#*|}"
fi
# >>>REPLAY:reviewer-mcp-prep>>>
# Build the MCP config at launcher level (not inside the PREP heredoc) so the pod's env does not
# need MCP_ENDPOINT/MCP_TOOLS. The base64 encoding is shell-safe for the unquoted <<PREP heredoc.
# Knob absent → MCP_PREP is empty → nothing rendered. Unparseable tools → loud degrade, no attach.
# The file is claude's OWN --mcp-config shape ({"mcpServers":{<name>:{type:"http",url}}}) and
# reaches the CLI through the MCP_FLAG shell var the RUNPART's `claude -p` line expands — PREP
# and RUNPART are one `bash -lc` script in the pod. The first cut exported a
# CLAUDE_CODE_MCP_CONFIG env var instead; no such var exists, so the file was written and never
# loaded (oracle-fleet#330 r2, 2026-09-01 — the worker arm's sibling defect). spec.mcp.tools is
# the env card's line, not a CLI input: bypassPermissions admits every attached tool.
MCP_PREP=""
if [ -n "${MCP_ENDPOINT:-}" ]; then
  MCP_CONFIG_JSON="$(jq -cn --arg url "$MCP_ENDPOINT" --argjson tools "${MCP_TOOLS:-[]}" \
    '{mcpServers: {"stack-mcp": {type: "http", url: $url}}}' 2>/dev/null)" || MCP_CONFIG_JSON=""
  if [ -n "$MCP_CONFIG_JSON" ]; then
    MCP_CONFIG_B64="$(printf '%s' "$MCP_CONFIG_JSON" | base64 -w0)"
    MCP_PREP="printf '%s' '${MCP_CONFIG_B64}' | base64 -d > /tmp/mcp-config.json
MCP_FLAG='--mcp-config /tmp/mcp-config.json'
echo '→ MCP config written'"
  else
    echo "→ MCP knob unreadable for ${PROJECT} — no MCP attached (fail-closed, #1041)" >&2
  fi
fi
# <<<REPLAY:reviewer-mcp-prep<<<
# >>>REPLAY:reviewer-verdict-pin>>>
# THE VERDICT PIN (homelab#3444): a verdict is filed on the commit that was REVIEWED. The session
# submits with `gh pr review`, which attaches to whatever head exists at SUBMIT time — on #3444 a
# push landed mid-review (536ed6a0 read, 75aaa056 pushed 19 s before the submit) and the approval
# was filed on the unread head; dismiss_stale_reviews_on_push only dismisses reviews submitted
# BEFORE a push. The pod puts this shim first on PATH as `gh`: every other subcommand passes
# through untouched; an --approve/--request-changes is re-read against the head checked out in
# PREP and goes through the REST reviews endpoint with commit_id = that head — the specs
# reviewer's review_submit contract (specs-reviewer-session.sh), same two belts plus a third:
#   head unchanged, or moved by MERGE commits only (the shared merge-shape grammar —
#     review-reflex.sh's is_merge: an updater merge brings no PR-authored content) → submit pinned;
#   content moved (a non-merge commit after the reviewed one, or the reviewed commit gone from the
#     PR — a force-push) → NO verdict; the drop is recorded for the exit contract and the
#     level-triggered review path re-dispatches on the new head;
#   content moved between the pre-read and the POST → the just-filed review is DISMISSED (an
#     undismissed one would still count — it postdates the push).
# A COMMENT review, a non-review call, and a review of another PR pass through unchanged.
# VP_REAL_GH = the real gh (captured before the PATH prepend), VP_REVIEWED_HEAD_FILE = the head
# PREP checked out, VP_DROP_RECORD = the exit contract's drop terminal; PR_NUMBER/REPO_SLUG = pod env.
verdict_pin_gh() {
  local g="${VP_REAL_GH:-gh}" kind="" num="" repo="${REPO_SLUG:-}" body="" bodyfile="" have_body=0 unknown=""
  if [ "${1:-}" != pr ] || [ "${2:-}" != review ]; then "$g" "$@"; return; fi
  local -a orig=("$@"); shift 2
  while [ $# -gt 0 ]; do
    case "$1" in
      -a|--approve) kind=APPROVE ;;
      -r|--request-changes) kind=REQUEST_CHANGES ;;
      -c|--comment) kind=COMMENT ;;
      -b|--body) body="${2:-}"; have_body=1; shift ;;
      --body=*) body="${1#--body=}"; have_body=1 ;;
      -F|--body-file) bodyfile="${2:-}"; shift ;;
      --body-file=*) bodyfile="${1#--body-file=}" ;;
      -R|--repo) repo="${2:-}"; shift ;;
      --repo=*) repo="${1#--repo=}" ;;
      -*) unknown="$1" ;;
      *) num="$1" ;;
    esac
    shift
  done
  case "$kind" in APPROVE|REQUEST_CHANGES) ;; *) "$g" "${orig[@]}"; return ;; esac
  num="${num:-${PR_NUMBER:-}}"; repo="${repo#https://github.com/}"
  if [ -n "$unknown" ] || [ "$num" != "${PR_NUMBER:-}" ] || [ -z "$repo" ]; then
    echo "verdict-pin: refused — use exactly: gh pr review ${PR_NUMBER:-<n>} --approve|--request-changes --body-file <file> (got flag '${unknown}', pr '${num}'); nothing submitted" >&2
    return 2
  fi
  local reviewed; reviewed="$(cat "${VP_REVIEWED_HEAD_FILE:-/tmp/reviewed-head}" 2>/dev/null)" || reviewed=""
  [ -n "$reviewed" ] || { echo "verdict-pin: no reviewed head recorded — nothing submitted" >&2; return 1; }
  local bf; bf="$(mktemp)"
  if [ -n "$bodyfile" ]; then
    if [ "$bodyfile" = - ]; then cat > "$bf"; else cat "$bodyfile" > "$bf" || { echo "verdict-pin: body file unreadable: $bodyfile — nothing submitted" >&2; rm -f "$bf"; return 1; }; fi
  elif [ "$have_body" = 1 ]; then printf '%s' "$body" > "$bf"
  fi
  # content_moved: same | merge-only | moved — one read of the PR (headRefOid + commits in PR order).
  vp_moved() {
    "$g" pr view "$num" --repo "$repo" --json headRefOid,commits 2>/dev/null | jq -r --arg r "$reviewed" '
      def is_merge: (.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "));
      (.commits // []) as $cs
      | ([ $cs | to_entries[] | select(.value.oid == $r) | .key ] | first) as $i
      | if (.headRefOid // "") == "" then "unreadable"
        elif .headRefOid == $r then "same"
        elif $i == null then "moved"
        elif ([ $cs[($i + 1):][] | select(is_merge | not) ] | length) == 0 then "merge-only"
        else "moved" end' 2>/dev/null
  }
  local pre; pre="$(vp_moved)" || pre=""
  case "$pre" in
    same|merge-only) ;;
    moved)
      printf 'VERDICT_DROPPED: content moved past %s before submit (%s)\n' "${reviewed:0:8}" "$kind" > "${VP_DROP_RECORD:-/tmp/verdict-dropped}"
      echo "verdict-pin: NOT submitted — the PR's content moved past the reviewed head ${reviewed:0:8} while you reviewed. Do not resubmit and post nothing: the review path re-dispatches on the new head. Stop here."
      rm -f "$bf"; return 0 ;;
    *) echo "verdict-pin: head re-read FAILED — nothing submitted; re-run the same command" >&2; rm -f "$bf"; return 1 ;;
  esac
  local rid
  rid="$("$g" api -X POST "repos/${repo}/pulls/${num}/reviews" -f "commit_id=${reviewed}" -f "event=${kind}" -F "body=@${bf}" --jq .id)" \
    || { echo "verdict-pin: review POST failed — nothing submitted" >&2; rm -f "$bf"; return 1; }
  rm -f "$bf"
  local post; post="$(vp_moved)" || post=""
  if [ "$post" = moved ]; then
    "$g" api -X PUT "repos/${repo}/pulls/${num}/reviews/${rid}/dismissals" -f event=DISMISS \
      -f "message=verdict-pin: the PR's content moved past the reviewed head ${reviewed:0:8} during submit — this verdict is about an older head (homelab#3444)" >/dev/null \
      || echo "verdict-pin: WARN — dismissal of review ${rid} FAILED; it is filed on ${reviewed:0:8} (stale by commit)" >&2
    printf 'VERDICT_DROPPED: content moved past %s during submit; review %s dismissed (%s)\n' "${reviewed:0:8}" "$rid" "$kind" > "${VP_DROP_RECORD:-/tmp/verdict-dropped}"
    echo "verdict-pin: submitted then DISMISSED — the content moved during submit. Do not resubmit; stop here."
    return 0
  fi
  echo "verdict-pin: ${kind} submitted on ${reviewed:0:8} (review ${rid})"
}
# The pod-side install, injected into PREP right after `gh pr checkout` (the reviewer-mcp-prep
# shape: base64 keeps the unquoted <<PREP heredoc from expanding anything in the shim).
VERDICT_PIN_B64="$(printf '#!/bin/bash\n%s\nverdict_pin_gh "$@"\n' "$(declare -f verdict_pin_gh)" | base64 -w0)"
VERDICT_PIN_PREP="git rev-parse HEAD > /tmp/reviewed-head
export VP_REAL_GH=\"\$(command -v gh)\" VP_REVIEWED_HEAD_FILE=/tmp/reviewed-head VP_DROP_RECORD=/tmp/verdict-dropped
rm -f /tmp/verdict-dropped; mkdir -p /tmp/verdict-pin
printf '%s' '${VERDICT_PIN_B64}' | base64 -d > /tmp/verdict-pin/gh; chmod +x /tmp/verdict-pin/gh
export PATH=\"/tmp/verdict-pin:\$PATH\"
echo \"→ verdict pin: reviews file on \$(cut -c1-8 /tmp/reviewed-head)\""
# <<<REPLAY:reviewer-verdict-pin<<<
# FU-080 perStack (mirror of coordinator-session.sh): --loop-ns runs the reviewer pod in the stack's
# loop home as agentstack-loop, fetching the review-bot token (loop-reviewer-git-<stack>) per-run
# from the broker. The reviewer-git secretKeyRef/volume below stay optional:true — inert in that ns;
# GH_TOKEN_FILE won't exist so the gh wrapper falls back to the env LOOP_FETCH exports.
NS="${LOOP_NS_ARG:-agent-coordinator}"
POD_SA="default"
LOOP_FETCH=""
# >>>REPLAY:loop-fetch-guard>>>
if [ -n "${LOOP_NS_ARG:-}" ]; then
  POD_SA="agentstack-loop"
  # Assignment THEN export (homelab#617): `export X="$(…)" || …` reports export's status, so a
  # failed fetch never fired this guard and the review ran blind — the reviewer twin of the
  # coordinator bug, caught by replay loop-fetch-guard/reviewer-fetch-retry (2026-09-23).
  LOOP_FETCH="GH_TOKEN=\"\$(curl -fsS --retry 3 --retry-delay 2 --retry-connrefused -H \"Authorization: Bearer \$(cat /var/run/secrets/kubernetes.io/serviceaccount/token)\" \"http://openrouter-proxy.agent-egress.svc.cluster.local:8080/loop-git-token?ns=${NS}&role=reviewer\")\" || { echo 'FATAL: loop-reviewer token fetch refused/failed — not reviewing blind'; exit 1; }; export GH_TOKEN; "
fi
# <<<REPLAY:loop-fetch-guard<<<
[ -f "$HERE/../argocd/components/agent-images/images.env" ] && . "$HERE/../argocd/components/agent-images/images.env" # pinned agent image versions (no :latest)
IMAGE="${COORDINATOR_IMAGE:-${AGENT_COORDINATOR_IMAGE:-registry.teststuff.net/agent-coordinator:latest}}"   # ships Claude Code + gh wrapper
REPO_SLUG="${REPO_SLUG:-teststuffstash/${PROJECT}}"
REVIEWER_GIT="${REVIEWER_GIT:-reviewer-git}"   # Secret w/ the review-bot App token — MUST differ from the PR author's App
# STEP 0 resolves its own identity from THIS literal, substituted into the prompt below — never at
# runtime (#126): `gh api user` is a user-to-server call and 403s for an App INSTALLATION token, so
# every self-guard branch that compares against "my own verdict" was unexecutable. Injecting it also
# works on the ADR-096 loop-home path, where the reviewer-git Secret is absent entirely.
# ⚠ NO `[bot]` suffix: REST reports the App as homelab-reviewer[bot], but `gh pr view --json reviews`
# is GraphQL-backed and returns `homelab-reviewer` — the suffixed form NEVER appears in
# reviews[].author.login, and matching it would silently stop the guard recognising its own verdicts
# (worse than the loud 403). Same value + same default as review-reflex.sh's REVIEWER_LOGIN.
REVIEWER_LOGIN="${REVIEWER_LOGIN:-homelab-reviewer}"   # the reviewer App's bot identity, as it appears in reviews[].author.login
# The silent-dedup record (homelab#1438) is SESSION-scoped and starts absent: a fixed shared path
# leaked across sessions and false-greened the exit contract (the round-2 ruling on PR#1453).
SILENT_DEDUP_RECORD="${SILENT_DEDUP_RECORD:-${TMPDIR:-/tmp}/silent_dedup_record.$$}"
export SILENT_DEDUP_RECORD
rm -f "$SILENT_DEDUP_RECORD"
# FU-092 (merge-path MP-G02): the pod name IS the (repo, pr, head-sha8) idempotency key — the
# same atomic-create test-and-set workers got 2026-07-21. A new push mints a new name (a
# legitimate re-review); event redelivery / edge+backstop races collide on the SAME name and the
# API server arbitrates. Head-sha probe failure degrades to the old timestamp name, loudly —
# the pod-label check + STEP-0 remain the belts on that path.
# >>>REPLAY:reviewer-currency-gate>>>
# CURRENCY GATE (2026-08-17): a launcher-side re-probe of the dispatch premise, the LAST check
# before pod creation — the FU-092 probe already fetches the PR head right here, so piggybacking
# state+mergeStateStatus costs ZERO extra API calls. 9 reviewer sessions burned as STANDING-ASIDE
# today: each dispatched at a green+current head, BEHIND by pod-execution — the pod and its
# subscription semaphore slot were already spent. The in-pod STEP-0 stays the belt behind this
# gate; probe FAILURE is fail-OPEN (a GitHub blip must not block every review).
# NARROWED to DIRTY (2026-09-05, homelab#1422): BEHIND is no longer a skip anywhere on the review
# path. The reflex admits a BEHIND-but-green PR to its FIRST review because an update-branch merge
# does NOT dismiss a verdict (GitHub re-points the review commit_id — PR#1386 survived four of
# them), while the skip starved PR#1437 through 7 master moves; keeping the skip HERE would have
# turned every such pick into a dispatch that dies at spawn. DIRTY stays: a conflicted head belongs
# to the merge-conflict lane, and STEP-0 stands aside on it in-pod anyway. What a BEHIND head can
# still cost is a STEP-0 checks-pending aside when the updater's merge lands mid-flight — an
# ordinary, self-healing outcome on a level-triggered path, and the price of ending the
# starvation.
# The probe also carries reviews+commits for the OWN-VERDICT GATE below (same call, no extra read).
PR_JSON="$(gh pr view "$PR" --repo "$REPO_SLUG" --json headRefOid,state,mergeStateStatus,reviews,commits 2>/dev/null)" || PR_JSON=""
PR_STATE="$(printf '%s' "$PR_JSON" | jq -r '.state // empty' 2>/dev/null)" || PR_STATE=""
PR_MERGE_STATE="$(printf '%s' "$PR_JSON" | jq -r '.mergeStateStatus // empty' 2>/dev/null)" || PR_MERGE_STATE=""
HEADSHA8="$(printf '%s' "$PR_JSON" | jq -r '.headRefOid // empty' 2>/dev/null | cut -c1-8)" || HEADSHA8=""
if [ -n "$PR_STATE" ] && [ "$PR_STATE" != "OPEN" ]; then
  echo "→ review of ${REPO_SLUG}#${PR} skipped — PR is ${PR_STATE} (currency gate; nothing to review)"
  exit 0
fi
if [ "$PR_MERGE_STATE" = "DIRTY" ]; then
  echo "→ review of ${REPO_SLUG}#${PR} skipped — head is ${PR_MERGE_STATE} at spawn time (currency gate: the level-triggered path re-picks when current; was a STANDING-ASIDE pod burn before)"
  exit 0
fi
if [ -n "$HEADSHA8" ]; then
  POD="reviewer-${PROJECT}-${PR}-${HEADSHA8}"
else
  echo "WARN: head-sha probe failed — timestamp pod name (idempotency belts: pod-label check + STEP-0 only)" >&2
  POD="reviewer-${PROJECT}-${PR}-$(date -u +%H%M%S)"
fi
# <<<REPLAY:reviewer-currency-gate<<<

# ── THE OWN-VERDICT GATE (2026-12-18, PR#4673) ──────────────────────────────────────────────────
# STEP 0(a)'s `own-verdict-at-head` precondition, executed HERE in the shell instead of only inside
# the paid session. On 2026-12-18 #4673 carried this identity's CHANGES_REQUESTED at its content
# head, and the review reflex re-dispatched it every 15 minutes (07:15→09:00Z, 8 sessions, ~40–90k
# input tokens each): each was admitted at the gateway, booted a pod, and stood aside in STEP 0.
# The reflex picked it through its body-edit leg (homelab#2168: a PR body edit newer than the
# newest verdict is "reviewable again"), a leg STEP 0 did not honour then — so every such pick was
# a burn, level-triggered forever (since homelab#4679 both honour it: THE BODY-EDIT LEG, below).
# This gate is the single choke point every dispatch site passes.
# THE SAME RULE AS STEP 0(a), by construction — the gate refuses exactly what STEP 0 would refuse,
# never more: a review whose author is ${REVIEWER_LOGIN} ([bot] suffix tolerated), state APPROVED or
# CHANGES_REQUESTED only (DISMISSED is an ended round, never a verdict — homelab#556), submittedAt at
# or after the committedDate of the newest NON-MERGE commit (an update-branch merge re-points a
# review and is not new content, homelab#1422; the merge grammar is the verdict pin's).
# THE BODY-EDIT LEG (homelab#2168, learned here and in STEP 0 together — homelab#4679; the shape is
# the specs reviewer's own_reopened/own_unanswered, agents/specs-reviewer-session.sh): when the
# NEWEST such verdict is CHANGES_REQUESTED and the PR body was edited after it, the dispatch goes
# through and the session re-reviews. lastEditedAt is read by agents/pr-last-edited.sh — ONE
# one-point GraphQL query, made only when an own CHANGES_REQUESTED is live at the content commit or
# the probe is unreadable (the FAIL-OPEN dispatch below, homelab#4703) — and handed to STEP 0 as
# PR_BODY_EDITED_AT (a timestamp, "never", or "unread" when the read failed or was not made: then
# nothing re-opens and the commit-time rule stands alone).
# THE ANOMALY still dispatches: an EARLIER live own verdict at the content commit left unanswered —
# an earlier APPROVED, or an earlier CHANGES_REQUESTED the body was not edited after (judged only
# when lastEditedAt was read) — is STEP 0(b)'s GENUINE ANOMALY (agent/error + one AGENT_ERROR:
# comment — the oracle-fleet#57 loop breaker), so that case reaches the session and trips the
# breaker; a skip here would hide it and leave the PR re-pickable forever. An earlier
# CHANGES_REQUESTED answered by a body edit is the ordinary body-edit round, never the anomaly.
# #2182 (a verdict filed during a push lands on the NEW head): the timestamp rule is STEP 0's, so
# this gate skips only what STEP 0 already refused there — it cannot widen the wedge; the verdict
# pin (homelab#3444) is what stops new verdicts from landing on an unread head.
# Placement: after the currency gate (it reads that probe's JSON — no extra API call unless an own
# CHANGES_REQUESTED is live at the content commit, then the one lastEditedAt read), BEFORE
# gateway admission, the latch and the pod. FAIL-OPEN: an unreadable/odd probe (no reviews or
# commits array, no non-merge commit) dispatches as before; STEP 0 stays the backstop. The one
# lastEditedAt read is still attempted on that dispatch, so STEP 0 is handed the body-edit time and
# not "unread" (homelab#4703); REVIEW_VERDICT_FLOOR stays empty.
# THE SAME-PATCH CASE (2026-12-21, #4687): a rebase is not new content, the update-branch merge
# tolerance's sibling. Renovate (rebaseWhen: behind-base-branch) re-makes its non-merge commit on
# every run with the SAME patch, so the commit-time rule above re-opened #4687 three times in 29 h
# (three full reads of one diff; only REVIEW_ROUNDS_MAX stopped it). When no own verdict is live
# by time, the commit the NEWEST own verdict was filed on (its commit.oid) is compared with the
# content commit: `git patch-id --stable` over the PR's WHOLE diff at each (compare
# <base>...<commit>, i.e. against its own merge base) — never a per-commit id, which on a rebased
# multi-commit branch reads an unchanged newest commit as "same" while an earlier one changed, and a
# squash of an unchanged series as "different". Equal ids ⇒ the verdicts filed on that commit count
# as live at the content commit, through the SAME predicate (skip, body-edit leg, anomaly) — no new
# guard. Three REST reads (base ref, two diffs), made only in that case; any failed read, an empty
# or oversized diff ⇒ no match ⇒ dispatch as today. The match is handed to STEP 0 as
# REVIEW_SAME_PATCH ("<content sha8> <verdict-commit sha8>", or "none").
. "${HERE}/pr-last-edited.sh"   # pr_last_edited_merge — the body-edit leg of the own-verdict gate
# >>>REPLAY:reviewer-own-verdict-gate>>>
OWN_LIVE_JQ='
  def is_merge: (.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "));
  def own_verdicts($me):
    [ .reviews[]
      | select(((.author.login // "") | sub("\\[bot\\]$"; "")) == $me)
      | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED") ];
  def content_commit:
    [ .commits[] | select(is_merge | not) | select((.committedDate // "") != "") ] | sort_by(.committedDate) | last;
  def own_live($me; $sv; $sc):
    if ((.reviews | type) != "array") or ((.commits | type) != "array") then null else
      content_commit as $c
      | if $c == null then null else
          { sha: (($c.oid // "")[0:8]),
            live: ((own_verdicts($me) | map(select((.submittedAt // "") >= $c.committedDate)))
                   + (if $sv != "" and ($c.oid // "") == $sc
                      then own_verdicts($me) | map(select((.commit.oid // "") == $sv and (.submittedAt // "") < $c.committedDate))
                      else [] end)
                   | sort_by(.submittedAt)) }
        end
    end;
  def same_patch_candidate($me):
    own_live($me; ""; "") as $o
    | if $o == null or ($o.live | length) > 0 then empty else
        content_commit as $c
        | (own_verdicts($me) | sort_by(.submittedAt) | last) as $v
        | if $v == null or (($v.commit.oid // "") == "") or (($c.oid // "") == "") or ($v.commit.oid == $c.oid) then empty
          else "\($v.commit.oid) \($c.oid)" end
      end;'
# The stable patch-id of the PR's whole diff at commit $2 against its merge base with base ref $1
# (GitHub's three-dot compare); empty on any failure — the caller reads empty as "no match".
review_patch_id() {
  local _d
  _d="$(gh api -H "Accept: application/vnd.github.diff" "repos/${REPO_SLUG}/compare/${1}...${2}" 2>/dev/null)" || return 0
  printf '%s\n' "$_d" | git patch-id --stable 2>/dev/null | awk 'NR == 1 { print $1 }'
}
PR_BODY_EDITED_AT="unread"
REVIEW_VERDICT_FLOOR=""
REVIEW_SAME_PATCH="none"
SAME_PATCH_V="" SAME_PATCH_C=""
_sp_cand="$(printf '%s' "$PR_JSON" | jq -r --arg me "$REVIEWER_LOGIN" "$OWN_LIVE_JQ"' same_patch_candidate($me)' 2>/dev/null)" || _sp_cand=""
if [ -n "$_sp_cand" ]; then
  read -r _sp_v _sp_c <<<"$_sp_cand"
  _sp_base="$(gh api "repos/${REPO_SLUG}/pulls/${PR}" 2>/dev/null | jq -r '.base.ref // empty' 2>/dev/null)" || _sp_base=""
  if [ -n "$_sp_base" ]; then
    _sp_pv="$(review_patch_id "$_sp_base" "$_sp_v")"
    _sp_pc="$(review_patch_id "$_sp_base" "$_sp_c")"
    if [ -n "$_sp_pv" ] && [ "$_sp_pv" = "$_sp_pc" ]; then
      SAME_PATCH_V="$_sp_v" SAME_PATCH_C="$_sp_c"
      REVIEW_SAME_PATCH="${_sp_c:0:8} ${_sp_v:0:8}"
    fi
  fi
fi
OWN_HAS_CR="$(printf '%s' "$PR_JSON" | jq -r --arg me "$REVIEWER_LOGIN" --arg sv "$SAME_PATCH_V" --arg sc "$SAME_PATCH_C" "$OWN_LIVE_JQ"'
  own_live($me; $sv; $sc) | if . == null then "unreadable" elif ([ .live[] | select(.state == "CHANGES_REQUESTED") ] | length) > 0 then "yes" else "no" end' 2>/dev/null)" || OWN_HAS_CR="unreadable"
if [ "$OWN_HAS_CR" != "no" ]; then
  PR_BODY_EDITED_AT="$(pr_last_edited_merge "$REPO_SLUG" "[{\"number\":${PR}}]" "$PR" | jq -r '.[0] | if has("lastEditedAt") then (if .lastEditedAt == "" then "never" else .lastEditedAt end) else "unread" end' 2>/dev/null)" || PR_BODY_EDITED_AT="unread"
  [ -n "$PR_BODY_EDITED_AT" ] || PR_BODY_EDITED_AT="unread"
fi
OWN_VERDICT="$(printf '%s' "$PR_JSON" | jq -r --arg me "$REVIEWER_LOGIN" --arg le "$PR_BODY_EDITED_AT" --arg sv "$SAME_PATCH_V" --arg sc "$SAME_PATCH_C" "$OWN_LIVE_JQ"'
  own_live($me; $sv; $sc) as $o
  | if $o == null or ($o.live | length) == 0 then empty else
      ($le != "unread") as $known
      | (if $le == "never" or $le == "unread" then "" else $le end) as $e
      | ($o.live | last) as $n
      | if ([ $o.live[0:-1][] | select(.state == "APPROVED" or ($known and $e <= .submittedAt)) ] | length) > 0 then empty
        elif $n.state == "CHANGES_REQUESTED" and $known and $e > $n.submittedAt then "REOPENED \($n.submittedAt) \($o.sha)"
        else "\($n.state) \($n.submittedAt) \($o.sha)" end
    end' 2>/dev/null)" || OWN_VERDICT=""
case "$OWN_VERDICT" in
  "") : ;;
  "REOPENED "*)
    read -r _ _ov_at _ov_sha <<<"$OWN_VERDICT"
    echo "→ review of ${REPO_SLUG}#${PR}: PR body edited ${PR_BODY_EDITED_AT} after own CHANGES_REQUESTED (${REVIEWER_LOGIN}, ${_ov_at}) at content commit ${_ov_sha} — re-review (own-verdict gate, the body-edit leg, homelab#2168)"
    REVIEW_VERDICT_FLOOR="$PR_BODY_EDITED_AT"
    ;;
  *)
    read -r _ov_state _ov_at _ov_sha <<<"$OWN_VERDICT"
    _ov_sp=""
    [ "$REVIEW_SAME_PATCH" = none ] || _ov_sp=", same patch as ${REVIEW_SAME_PATCH#* } where the verdict was filed (a rebase is not new content)"
    echo "→ review of ${REPO_SLUG}#${PR} skipped — own live ${_ov_state} (${REVIEWER_LOGIN}, ${_ov_at}) at content commit ${_ov_sha}${_ov_sp} (own-verdict gate: STEP 0 would stand aside with own-verdict-at-head; a new non-merge commit, a dismissal, or a PR-body edit after an own CHANGES_REQUESTED re-opens it)"
    exit 0
    ;;
esac
# <<<REPLAY:reviewer-own-verdict-gate<<<

# ── FU-270: admission through the agent-gateway's POST /sessions (PLATFORM stack only) ──────────
# The worker's shape (agents/agent-session.sh, the gateway-sessions block) through the ONE shared
# helper (agents/gateway-admit.sh): AGENT_GATEWAY=sessions is an env knob its dispatchers set for
# the platform stack only (the review-<stack> cron in the agentstack Composition, the review-perstack
# Sensor in review-argo.yaml), and this launcher guards on the same stack name. Under it the /route
# consult, the FU-188 shadow pin, the FU-088 latch and the Go failover ladder are all SKIPPED — the
# gateway's admission walk IS the capacity answer and owns the model (GW-SESSIONS-ADMIT).
#   • The FU-188 pin's CONSTRAINT is the gateway's to hold: the request names NO harness, so the
#     walk follows the role's rail order and the harness follows the picked cell (gateway/specs/
#     endpoints/sessions.md §The harness follows the cell): an anthropic or Go cell → `claude`, a
#     codex cell → `codex`. `--harnesses claude,codex` is what this pod runs — any other answer (an
#     openai-only cell → opencode) fails closed in the helper. Policy roles.reviewer.rails lists no
#     openrouter (never an openrouter-rail model this pod cannot ride, the 2026-08-26 class).
#     REVIEW_HARNESS carries the answer into the pod, whose RUNPART runs `claude -p` or `agent-codex`.
#   • Decorrelation from the author: the gateway has no family-exclusion input. Nothing regresses —
#     the pin held /route at shadow, so decorrelate_from was computed and discarded (Goal #1769) —
#     and the evidence stays: the author's served model is logged beside the admitted one.
#   • An explicit --model is a model pin the gateway cannot take: that review keeps the old-proxy
#     path, loudly. No dispatcher passes one (the assembly review is unpinned, FU-270) — it is the
#     hand-run override (`--model opus` for a high-stakes PR) only.
# Transition safety (seat ruling 2026-11-01): defer (rc 1) defers as the FU-088 latch does today
# (exit 0 — the level-triggered reflex re-picks); refused-before-request (rc 2) or fail-closed (rc 3)
# falls back to the old-proxy path below with one loud line, so a gateway outage never stops review.
# >>>REPLAY:reviewer-gateway-admit>>>
. "${HERE}/gateway-admit.sh"
GW_SESSIONS=""; REVIEW_GW_LABEL=""; GW_TOKEN_MOUNT=""; GW_TOKEN_VOLUME=""
# The pod's harness: claude everywhere but a gateway dispatch that names codex (never read off a
# refused admission — gw_admit sets GW_HARNESS before its usability check).
REVIEW_HARNESS="claude"
REVIEW_LLM_ENV='        - name: ANTHROPIC_BASE_URL
          value: "http://openrouter-proxy.agent-egress.svc.cluster.local:8080/anthropic"
        - name: ANTHROPIC_AUTH_TOKEN
          value: "ref:agent-coordinator/coordinator-claude"'
if [ "${AGENT_GATEWAY:-}" = "sessions" ]; then
  _gw_stack="$(jq -r --arg r "$PROJECT" \
    '[.stacks[] | select([.repos[]? | if type=="object" then .name else . end] | index($r)) | .name][0] // ""' \
    "$HERE/stacks.json" 2>/dev/null)" || _gw_stack=""
  if [ "$_gw_stack" != "platform" ]; then
    echo "WARN gateway(sessions): AGENT_GATEWAY=sessions IGNORED for stack '${_gw_stack:-unresolved}' — reviewer admission is platform-only (FU-270); this review takes the old-proxy path" >&2
  elif [ -n "${MODEL_SET_EXPLICIT:-}" ]; then
    echo "WARN gateway(sessions): explicit --model ${MODEL} — the gateway owns the model, so this review keeps the old-proxy path (FU-270: transition fallback)" >&2
  else
    _gw_rc=0
    gw_preflight_caller || _gw_rc=$?
    if [ "$_gw_rc" = 0 ]; then
      # The same-key gate, BEFORE the request (homelab#4541; the worker's twin is agent-session.sh,
      # homelab#3713/#4142): a re-admission of the same (stack, task, round, attempt, bind)
      # supersedes the active session (GW-SESSIONS-RETRY), so a second dispatcher admitting over a
      # live review cut that review's token and was then refused at the FU-092 gate below, whose
      # exit released the second session too — the running pod was left with no session (PR#4525,
      # 2026-12-14: the exporter edge and the cron reflex, 12 s apart). Pod half: a live pod of
      # this key refuses here, with the FU-092 line and its exit 3, and no request is sent.
      # Terminal → the request goes out (the FU-092 gate reaps it at create); absent or
      # unreadable → the session-list half decides.
      _gw_holder=""
      # shellcheck disable=SC2086  # $KUBE is deliberately unquoted: empty must expand to no argument (kube.sh)
      _gw_holder="$("$KUBECTL" $KUBE -n "$NS" get pod "$POD" --ignore-not-found -o jsonpath='{.status.phase}' 2>/dev/null)" || _gw_holder=""
      case "$_gw_holder" in
        ""|Succeeded|Failed) ;;
        *) echo "REVIEW REFUSED: pod ${POD} already ${_gw_holder} — this (pr, head) is under review (FU-092 key); no gateway request." >&2; exit 3;;
      esac
      # Session-list half: with no pod of the key, an active gateway session of this (stack, task,
      # round, attempt, bind) admitted under 300 s ago is a dispatcher that has not reached its pod
      # create yet. Refused, exit 3, no request. Older than 300 s with no pod is a leak, and the
      # request goes out. A list read that fails (curl error, non-200, a body that does not parse)
      # names no holder: fail-open.
      if [ -z "$_gw_holder" ]; then
        _gw_lsf="$(mktemp)"; _gw_lhttp=""; _gw_lhit=""
        _gw_ltask="${TASK_KEY:-review-${PROJECT}-${PR}}"
        _gw_lhttp="$(curl -sS --max-time 10 -o "$_gw_lsf" -w '%{http_code}' -H @<(gw_auth_header) \
            -X GET "${GW_URL}/sessions?task=${_gw_ltask}" 2>/dev/null)" || _gw_lhttp="000"
        if [ "$_gw_lhttp" = "200" ]; then
          _gw_lhit="$(jq -r --arg task "$_gw_ltask" --argjson round "$ROUND" --argjson attempt "${AGENT_GATEWAY_ATTEMPT:-1}" \
              --arg ns "$NS" --arg sa "$POD_SA" --arg pod "$POD" --argjson now "$(date -u +%s)" '
            first(.sessions[]? | objects
              | select(.state == "active" and .stack == "platform" and .task == $task
                       and .round == $round and .attempt == $attempt and (.id | type) == "string"
                       and .bind == {namespace: $ns, serviceaccount: $sa, pod: $pod})
              | ((.created_at | try fromdateiso8601 catch null) as $c | select($c != null)
                 | ($now - $c) | floor) as $age
              | select($age < 300)
              | "\(.id) \($age)")' "$_gw_lsf" 2>/dev/null)" || _gw_lhit=""
        fi
        rm -f "$_gw_lsf"
        if [ -n "$_gw_lhit" ]; then
          echo "REVIEW REFUSED: session ${_gw_lhit%% *} admitted ${_gw_lhit##* }s ago for pod ${POD} — this (pr, head) is being dispatched (FU-092 key); no gateway request." >&2; exit 3
        fi
      fi
      # --attempt: this launcher's own re-admission counter at the SAME round (GW-SESSIONS-RETRY),
      # set only by its strike re-entry (reviewer-gateway-outcome); unset = attempt 1.
      gw_admit --stack platform --role reviewer --task "${TASK_KEY:-review-${PROJECT}-${PR}}" --round "$ROUND" \
        --attempt "${AGENT_GATEWAY_ATTEMPT:-1}" --harnesses claude,codex --bind "${NS}/${POD_SA}/${POD}" || _gw_rc=$?
    fi
    case "$_gw_rc" in
      0)
        GW_SESSIONS=1; trap 'gw_release' EXIT
        REVIEW_HARNESS="$GW_HARNESS"
        echo "→ gateway(sessions): reviewer served ${GW_MODEL}; author's served model ${DECORRELATE_FROM:-unknown} (evidence only — no family exclusion at the gateway; FU-188)"
        # The pod's harness invocation model is the gateway's, rail prefix stripped (GW-MODEL-RESOLVE);
        # a codex ride reads CODEX_MODEL from its pulled env (agent-codex) — MODEL is then a label.
        MODEL="$GW_WIRE_MODEL"; MODEL_RAIL="$GW_RAIL"; GO_SERVED=0
        [ "$GW_RAIL" = "opencode" ] && GO_SERVED=1
        # The skipped region: no /route consult (AGENT_ROUTER=off) and no FU-088 latch / Go ladder
        # (the go-failover gate's adopted arm — the gateway decided the model and the capacity).
        AGENT_ROUTER="off"; _router_adopted="gateway"
        # The pod pulls its own LLM env (GW-SESSIONS-PULL): the URL + key NAMES as plain values, a
        # projected token (audience agent-gateway) to authenticate the pull — no credential in the
        # launcher or the manifest, the old /anthropic ref included.
        REVIEW_LLM_ENV="        - name: AGENT_GATEWAY_PULL_URL
          value: \"${GW_PULL_URL}\"
        - name: AGENT_GATEWAY_ENV_KEYS
          value: \"${GW_ENV_KEYS}\""
        GW_TOKEN_MOUNT=$'\n        - { name: gateway-token, mountPath: /var/run/secrets/agent-gateway, readOnly: true }'
        GW_TOKEN_VOLUME=$'\n    - name: gateway-token\n      projected:\n        sources:\n          - serviceAccountToken: { audience: agent-gateway, expirationSeconds: 600, path: token }'
        REVIEW_GW_LABEL=", \"homelab.teststuff.net/gateway-session\": \"${GW_SESSION_ID}\"";;
      1)
        echo "→ review of ${PROJECT}#${PR} deferred — gateway ${GW_DEFER_REASON} (retry_after=${GW_RETRY_AFTER}s)"
        exit 0;;
      *)
        # FU-270: transition fallback — deleted when the old proxy retires.
        echo "WARN gateway admission refused rc=${_gw_rc} — old-proxy fallback" >&2;;
    esac
  fi
fi
# <<<REPLAY:reviewer-gateway-admit<<<

# ── ADR-096: consult the router at the model-decision seam (POST /route) ──
# role: reviewer → class review; the class policy orders the subscription rail first, so behaviour
# is unchanged while capacity is ok — the routed pick replaces the literal, not the doctrine.
# AGENT_ROUTER=shadow (default): consult + log the divergence, dispatch unchanged.
# =authoritative: the decision REPLACES the model — but an explicit --model always wins.
# =off: today's behavior exactly.
# decorrelate_from is the M5 evidence row (the newest round's SERVED model, never the requested
# id) — the router excludes that FAMILY across rails (#516's primitive).
# Fail-open: unreachable proxy → static behavior, one loud line.
_srow="$(jq -c --arg p "$PROJECT" '[.stacks[] | select(.repos[]? == $p)][0] // {}' "$HERE/stacks.json" 2>/dev/null)" || _srow="{}"
[ -n "$_srow" ] || _srow='{}'
_stack_rmode="$(printf '%s' "$_srow" | jq -r '.routerMode // ""')"
if [ -z "${AGENT_ROUTER:-}" ] && [ -n "$_stack_rmode" ]; then AGENT_ROUTER="$_stack_rmode"; fi
AGENT_ROUTER="${AGENT_ROUTER:-shadow}"
# FU-188 INCIDENT PIN (2026-08-26): the review-class route can return an openrouter-rail model
# (the ADR-115 market basis), which this subscription-only session cannot ride — the pod is
# hardwired to the /anthropic surface, so the ride 404s with no verdict AND no strike
# (oracle-fleet#277: 72 dead dispatches/24h, zero generations, router re-picks forever). Until
# FU-188 legs (a)+(b) land, the reviewer consults in shadow at most; workers are untouched
# (chainless stacks REQUIRE authoritative — agent-session.sh chainless-guard).
if [ "$AGENT_ROUTER" = "authoritative" ]; then
  echo "→ router: authoritative DOWNGRADED to shadow for the reviewer (FU-188 incident pin)"
  AGENT_ROUTER="shadow"
fi
if [ "$AGENT_ROUTER" != "off" ]; then
  ROUTER_URL="${AGENT_EGRESS_PROXY:-${AGENT_OPENROUTER_PROXY:-http://openrouter-proxy.agent-egress.svc.cluster.local:8080}}"
  # No chain sent for reviewer — the class policy (class review) orders the rails server-side.
  # No key_ref — the reviewer uses the subscription rail exclusively (ref:coordinator-claude).
  # >>>REPLAY:route-request>>>
  _route_labels="[]"
  _route_urgency=""
  _task="${TASK_KEY:-review-${PROJECT}-${PR}}"
  _req="$(jq -nc --arg stack "$(printf '%s' "$_srow" | jq -r '.name // ""')" \
      --arg task "$_task" --arg session "reviewer-${PROJECT}-${PR}-r${ROUND}" \
      --arg urgency "$_route_urgency" \
      --argjson labels "$_route_labels" \
      --arg decorrelate_from "${DECORRELATE_FROM:-}" \
      '{stack: $stack, task: $task, role: "reviewer", session: $session,
        decorrelate_from: (if $decorrelate_from == "" then null else $decorrelate_from end),
        labels: $labels, urgency: (if $urgency == "" then null else $urgency end)}')"
  _decision="$(curl -fsS --max-time 5 -H "Content-Type: application/json" \
      -d "$_req" "$ROUTER_URL/route" 2>/dev/null)" || _decision=""
  if [ -z "$_decision" ]; then
    echo "→ router: $ROUTER_URL unreachable — static model chain (fail-open, AGENT_ROUTER=$AGENT_ROUTER)"
  else
    _verdict="$(printf '%s' "$_decision" | jq -r '.decision // "?"')"
    _rmodel="$(printf '%s' "$_decision" | jq -r '.model // ""')"
    _rwhy="$(printf '%s' "$_decision" | jq -r '[.reason, .basis, (if .half_open then "half-open" else empty end)] | map(select(. != null and . != "")) | join(",")')"
    echo "→ router(${AGENT_ROUTER}): ${_verdict} ${_rmodel:-—} [${_rwhy}] (static would be: ${MODEL})"
    if [ "$AGENT_ROUTER" = "authoritative" ]; then
      if [ -n "${MODEL_SET_EXPLICIT:-}" ]; then
        echo "→ router: explicit --model ${MODEL} wins over the routed decision (ADR-096 override rule)"
      elif [ "$_verdict" = "dispatch" ] && [ -n "$_rmodel" ]; then
        MODEL="$_rmodel"; _router_adopted=1
        # Consume the structured carrier when available
        _resolved="$(printf '%s' "${_decision:-}" | jq -r '.resolved // empty' 2>/dev/null)"
        if [ -n "$_resolved" ] && [ "$_resolved" != "null" ]; then
          MODEL_RAIL="$(printf '%s' "$_resolved" | jq -r '.rail // ""')"
          MODEL_HARNESS="$(printf '%s' "$_resolved" | jq -r '.harness // ""')"
          MODEL_MODEL="$(printf '%s' "$_resolved" | jq -r '.model // ""')"
          if [ -n "$MODEL_MODEL" ]; then
            eval "$(python3 "$HERE/model_id.py" --shell "$MODEL")"
          fi
        fi
        GO_SERVED=0
        [ "${MODEL_RAIL:-}" = "opencode-go" ] && GO_SERVED=1
      elif [ "$_verdict" = "defer" ]; then
        _router_defer=1
      fi
    fi
  fi
  # <<<REPLAY:route-request<<<
fi

# In-pod prep, run under `bash -lc` so the image's gh-wrapper (reads the LIVE ~1h token from
# GH_TOKEN_FILE) is on PATH. gh repo clone → a full clone (master present) so /code-review can diff
# the PR branch against the base; gh pr checkout fetches the PR head + sets the branch /code-review
# and `--comment` resolve the PR from. Append the rubric only if the project ships one (an absent
# --append-system-prompt-file path is a hard error — the coordinator hit exactly that).
# FU-090 rung 2 + S6 child 1: depth-rule-append applies the lane-split depth guard.
# Defined at TOP LEVEL (genuinely outside the PREP heredoc — the first cut sat INSIDE it after
# a quote that was heredoc TEXT, so every unescaped $ expanded at generation time and the pod
# got a corrupted function; seat gate-read catch, 2026-08-20). The definition stays unescaped
# here so the replay extraction runs it verbatim; the pod script receives it via the
# $(declare -f) injection inside the heredoc below — command-substitution results are not
# re-expanded, so $1/$PROMPT survive to pod-time.
# >>>REPLAY:s6-child-1-depth-rule>>>
depth-rule-append() {
  # Args: SPROUT_DEPTH PR_BASE ISSUE_TITLE ISSUE_BODY ISSUE REPO_SLUG
  # Mutates: PROMPT
  # Returns: 0 if rule was appended, 1 otherwise
  local sprout_depth="$1" pr_base="$2" issue_title="$3" issue_body="$4" issue="$5" repo_slug="$6"

  if [ "${sprout_depth:-0}" -lt 2 ]; then
    return 1
  fi

  local is_goal_lane=false
  case "$pr_base" in
    goal/*) is_goal_lane=true;;
  esac

  if [ "$is_goal_lane" = true ]; then
    # Goal-lane (code-first): suppress Follow-ups at depth ≥2
    PROMPT="$PROMPT
DEPTH RULE (this PR closes issue #$issue, which sits at follow-up depth $sprout_depth — a follow-up of a follow-up). You are near the end of a sprout chain, where each extra deferral costs another issue, another dispatch and another review for steadily smaller returns. So DO NOT emit a Follow-ups: section at all in this review. Each finding gets exactly one of two fates: if it genuinely must not ship, make it a BLOCKING finding and request changes so it is fixed in THIS PR; otherwise drop it, or leave it as a plain review comment that no one will file. Collapse the tail — that judgement is yours to make here and nobody else gets the chance."
    return 0
  fi

  if [ "${sprout_depth:-0}" -lt 4 ]; then
    return 1
  fi

  # Organic lane, depth ≥4: check hotfix status
  local issue_is_hotfix=false
  case "$issue_title" in
    🚨*) issue_is_hotfix=true;;
  esac
  # ⚠ ONE deliberate narrowing, called out rather than hidden: the old test was `grep -qE
  # '^alert-fp:'`, a PRESENCE test that a bare `alert-fp:` with no fingerprint satisfied. The
  # parser (like every other reader in the platform) treats an empty value as absent, so an empty
  # marker no longer classifies a depth-≥4 issue as hotfix. That is the direction ADR-122 collapses
  # toward — a fingerprint nobody wrote is not a fingerprint — and the responder only ever writes
  # the line WITH one (responder-argo.yaml).
  local _afp _afp_rc=0
  _afp="$(printf '%s' "$issue_body" | rv_ib_get alert-fp "${REPO_SLUG:-?}#${issue}")" || _afp_rc=$?
  if [ "$_afp_rc" -ne 0 ]; then
    # A MALFORMED block is NO SIGNAL, not "not hotfix": narrowing a depth-≥4 issue to
    # Container-findings on an unreadable body would silence a genuine hotfix's Follow-ups
    # (rule #6 — never fail INTO a write). Same degrade as the TOUCHES-ESCAPES site: say so,
    # append no rule, keep the ordinary Follow-ups channel.
    echo "WARN reviewer: issue #${issue} carries a MALFORMED machine block (rc=${_afp_rc}) — hotfix class unreadable, depth rule NOT applied (ADR-122 (3))" >&2
    return 1
  fi
  if [ -n "$_afp" ]; then
    issue_is_hotfix=true
  fi

  if [ "$issue_is_hotfix" = false ]; then
    # Non-hotfix: emit Container-findings instead of Follow-ups
    PROMPT="$PROMPT
DEPTH RULE (this PR closes issue #$issue, which sits at follow-up depth $sprout_depth — a follow-up of a follow-up). You are near the end of a sprout chain. Since this is not a hotfix-class issue (no alert-fp: line or 🚨 title marker), emit findings ONLY under a 'Container-findings:' heading instead of 'Follow-ups:', one concrete bullet each, written so it can become a backlog issue verbatim. Container-findings get merged into the ancestor issue as a comment post-deploy rather than minting new issues — that is how deep chains converge. Classify findings as before: BLOCKING if it makes master worse, otherwise drop it or leave a plain review comment. A Container-findings finding that is BLOCKING still requests changes so it gets fixed in THIS PR."
    return 0
  fi

  return 1
}
# <<<REPLAY:s6-child-1-depth-rule<<<

# S8 #1423 leg B (ADR-126 themes): the sprout-depth WALK, extracted from the PREP heredoc on the
# depth-rule-append precedent — defined here unescaped so the replay extracts and runs it verbatim,
# injected into the pod script via $(declare -f) below. The re-key: a hop whose PARENT is a theme
# container (title `theme:`, case-insensitive, leading whitespace tolerated) does NOT count, so a
# level-3 work item under `Goal → theme:` reads depth 1 exactly like `Goal → child` and keeps its
# Follow-ups: channel — the guard was calibrated for sprout tails, not deliberate trees
# (docs/agents/issue-authoring.md §Theme-branch decomposition). Only `theme:` is subtracted:
# post-launch:/stint:/retro-batch: children base master and already ride the organic lane.
# >>>REPLAY:sprout-depth-walk>>>
sprout-depth-walk() {
  # Args: ISSUE REPO_SLUG
  # Prints: the sprout depth — parent hops (≤6) minus the hops whose parent is a `theme:`
  #         container; 0 = not a sprout. Advisory, never blocking: an unreadable parent ends the
  #         walk, an unreadable parent TITLE counts the hop (today's behaviour) with one WARN.
  local issue="$1" repo_slug="$2" _cur _par _title _depth=0 _hop
  _cur="$issue"
  for _hop in 1 2 3 4 5 6; do
    _par=$(gh api "repos/${repo_slug}/issues/${_cur}/parent" --jq '.number' 2>/dev/null || true)
    case "$_par" in ''|*[!0-9]*) break;; esac
    if _title=$(gh api "repos/${repo_slug}/issues/${_par}" --jq '.title' 2>/dev/null) && [ -n "$_title" ]; then
      _title="${_title#"${_title%%[![:space:]]*}"}"   # tolerate leading whitespace
      case "$_title" in
        [Tt][Hh][Ee][Mm][Ee]:*) ;;                     # theme container: the hop does not count
        *) _depth=$((_depth + 1));;
      esac
    else
      echo "WARN reviewer: sprout-depth walk could not read the title of parent #${_par} (${repo_slug}) — counting the hop (theme containers are not subtracted without a title)" >&2
      _depth=$((_depth + 1))
    fi
    _cur="$_par"
  done
  printf '%s\n' "$_depth"
}
# <<<REPLAY:sprout-depth-walk<<<

# ADR-127 (2026-09-11): the EPIC-CONTAINER walk — is there an OPEN container to absorb this
# review's deferrals? The Follow-ups: channel only exists where a harvest has somewhere to land: a
# goal-lane PR (base goal/**) or an OPEN epic ancestor — a Goal (`task/goal` label, or a `Goal:`
# title), a `stint:`, `theme:`, `post-launch:` or `retro-batch:` container. With none, a deferred
# finding is harvested into a standalone inert issue no container adopts and no human triages
# (ADR-122 (1): standalone maintenance work has no decider by construction — the lever is a
# container, not a reader; homelab#1451 sat three days), while the codeowner reads a PR with the
# defect still in it (docs/spikes/codeowner-queue-audit.md: 7 of the 10 latent follow-ups on the
# parked queue were in-diff). Same chain reads as sprout-depth-walk, one field set per hop; a
# CLOSED container is no container (the walk continues past it). Advisory: an unreadable hop
# prints `unknown` and the channel stays OPEN (rule #6 — never fail INTO the narrower verdict).
# >>>REPLAY:epic-container-walk>>>
epic-container-walk() {
  # Args: ISSUE REPO_SLUG PR_BASE
  # Prints: `goal-lane` (base goal/**, no walk) · `<kind>#<n>` for the nearest OPEN container
  #         ancestor (kind: goal | stint | theme | post-launch | retro-batch) · `none` · `unknown`.
  local issue="$1" repo_slug="$2" pr_base="$3" _cur _par _row _state _title _labels _hop
  case "$pr_base" in goal/*) printf '%s\n' "goal-lane"; return 0;; esac
  _cur="$issue"
  for _hop in 1 2 3 4 5 6; do
    _par=$(gh api "repos/${repo_slug}/issues/${_cur}/parent" --jq '.number' 2>/dev/null || true)
    case "$_par" in ''|*[!0-9]*) break;; esac
    if ! _row=$(gh api "repos/${repo_slug}/issues/${_par}" --jq '[(.state // ""), (.title // ""), ([.labels[]?.name] | join(","))] | @tsv' 2>/dev/null) \
       || [ -z "$_row" ]; then
      echo "WARN reviewer: epic-container walk could not read parent #${_par} (${repo_slug}) — container unknown, the Follow-ups: channel stays open (ADR-127)" >&2
      printf '%s\n' "unknown"
      return 0
    fi
    IFS=$'\t' read -r _state _title _labels <<<"$_row"
    _title="${_title#"${_title%%[![:space:]]*}"}"   # tolerate leading whitespace
    if [ "$_state" = "open" ]; then
      case ",${_labels}," in *,task/goal,*) printf '%s\n' "goal#${_par}"; return 0;; esac
      case "$_title" in
        [Gg][Oo][Aa][Ll]:*)                              printf '%s\n' "goal#${_par}"; return 0;;
        [Ss][Tt][Ii][Nn][Tt]:*)                          printf '%s\n' "stint#${_par}"; return 0;;
        [Tt][Hh][Ee][Mm][Ee]:*)                          printf '%s\n' "theme#${_par}"; return 0;;
        [Pp][Oo][Ss][Tt]-[Ll][Aa][Uu][Nn][Cc][Hh]:*)     printf '%s\n' "post-launch#${_par}"; return 0;;
        [Rr][Ee][Tt][Rr][Oo]-[Bb][Aa][Tt][Cc][Hh]:*)     printf '%s\n' "retro-batch#${_par}"; return 0;;
      esac
    fi
    _cur="$_par"
  done
  printf '%s\n' "none"
}
# <<<REPLAY:epic-container-walk<<<

# ADR-127: the container-conditional half of the harvest bar — the depth rule filters by
# POSITION, this filters by DESTINATION. Appended as a MECHANISM like depth-rule-append (top-level
# definition, injected by declare -f), only when the walk printed `none`: a container (or an
# unreadable walk) leaves the base prompt's FOLLOW-UP class untouched.
# >>>REPLAY:no-container-rule>>>
container-rule-append() {
  # Args: EPIC_CONTAINER (the walk's output)
  # Mutates: PROMPT
  # Returns: 0 if the NO CONTAINER rule was appended, 1 otherwise (a container exists, or unknown)
  local container="$1"
  [ "$container" = "none" ] || return 1
  PROMPT="$PROMPT
NO CONTAINER RULE (ADR-127 — the epic-container line above reads none: this PR closes no issue under an OPEN epic container, and its base is not a goal/** branch). A deferred finding would have nowhere to go, so in THIS review the FOLLOW-UP class does NOT exist, and the project rubric maturity bias (pre-prod merge-forward, approve-with-follow-ups) does not create one — that bias decides what is BLOCKING only inside a container. Classify every finding as exactly one of: BLOCKING (--request-changes: every in-diff finding that passes the harvest bar — correctness, robustness, an unhandled input the diff itself introduces, a weak or vacuous pin, a doc line that contradicts what the diff ships); a plain review COMMENT (the harvest-bar classes: inert, not-a-gap, wont-fix, style); or OUT-OF-DIFF (genuinely new work outside this diff and its declared Touches footprint) — ALSO BLOCKING whenever a worker may author the paths it needs: name those paths in the finding, the coordinator widens the issue footprint to them before the fix round, and the same PR absorbs the work (no follow-up issue exists). Only a finding on OPERATOR-ONLY paths stays a plain comment — and operator-only is READ, never assumed: open THIS repo's CODEOWNERS in your checkout (its master copy), a path with a named owner is operator-only, an un-owned path is NOT (a devbox.json or pyproject.toml whose owner was REPLACED by a guard in the required ci is a worker's to author, exactly like src/), plus the files pin-only-lint guards (.github/workflows/**) — the list differs per repo and changes as the operator carves lanes, so a hard-coded list (this rule carried one until 2026-09-27) was wrong for every repo but one; such a finding goes under one line reading exactly Operator-lane (no container): — the codeowner lands those directly — and NEVER under a Follow-ups: heading. Follow-ups listed in EARLIER reviews of this same PR were never harvested (the harvest runs at merged-closeout and this PR is unmerged): re-classify them under this rule, they are not settled deferrals. Do NOT emit a Follow-ups: section at all."
  return 0
}
# <<<REPLAY:no-container-rule<<<

# FU-101 lens posture: read the per-stack lenses→posture map from the SAME single claim read
# that feeds the optout gate (reviewer-optout.sh). This costs zero extra cluster calls and
# cannot straddle a claim edit the way two reads can. Fail-closed: unreadable → empty map
# (every lens stays advisory, consistent with the optout gate's posture).
# >>>REPLAY:lens-posture-gate>>>
LENS_MAP="$(bash "$HERE/reviewer-optout.sh" --lens-map "$PROJECT" 2>/dev/null || echo "{}")"
# <<<REPLAY:lens-posture-gate<<<

# ── TOOL_GAP CHANNEL SET (homelab#1776) ─────────────────────────────────────────────────────────
# The TOOL_GAP marker's channel set is declared ONCE — on the `TOOL_GAP_SURFACES:` line of the
# janitor's brief (agents/coordinator/README.md §The janitor tick, sweep 6), which is the READER.
# The emitter contract in the PROMPT below interpolates that declaration instead of restating it,
# so the two surfaces can never disagree again (the ADR-122 (3) class one layer down: one grammar,
# two surfaces, an emitter and a reader that never agreed which surface counts). Before this the
# emitter said "your review body or a PR comment" while the reader read "issue comments + PR
# bodies" — 13 real filings per ~30d landed in review bodies and were never read.
# >>>REPLAY:tool-gap-surfaces>>>
tool_gap_surfaces() {
  # Args: <janitor brief path>  → stdout: the declared surfaces, one per line
  # Returns: 0 when the brief declares the set; 1 when it does not (the caller fails LOUD)
  local brief="$1" line
  line="$(sed -n 's/^[[:space:]]*TOOL_GAP_SURFACES:[[:space:]]*//p' "$brief" 2>/dev/null | head -1)"
  [ -n "$line" ] || return 1
  printf '%s\n' "$line" | tr ',' '\n' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' | grep -v '^$'
}
# <<<REPLAY:tool-gap-surfaces<<<
# A brief that lost the line is a broken contract, not an empty surface set: fail LOUD at dispatch
# rather than ship a reviewer whose declared channel is nothing.
TOOL_GAP_BRIEF="${HERE}/coordinator/README.md"
TOOL_GAP_SURFACES="$(tool_gap_surfaces "$TOOL_GAP_BRIEF" | tr '\n' ',' | sed 's/,$//; s/,/, /g')" || {
  echo "FATAL: ${TOOL_GAP_BRIEF} declares no TOOL_GAP_SURFACES line — the emitter/reader channel contract is broken (homelab#1776)" >&2
  exit 1
}

# ── CAPABILITY CARD (homelab#1055) ──────────────────────────────────────────
# Generate the reviewer's capability card from the mint sources, prepended to
# the system prompt so the LLM knows its own identity, permissions, and failure
# signatures. Accurate by construction (FU-049 generate-from-sources rule);
# NEVER a hand-authored index file.
CAPABILITY_CARD=""
if [ -f "${HERE}/coordinator/reviewer-git.yaml" ]; then
  _PERMS=$(sed -n '/permissions:/,/^[a-z]/p' "${HERE}/coordinator/reviewer-git.yaml" | grep '^    [a-z]' | sed 's/^    //;s/  *#.*//')
  CAPABILITY_CARD="── CAPABILITY CARD (generated from mint sources) ──
Identity: homelab-reviewer[bot] (reviewer-git)
Minted permissions (from agents/coordinator/reviewer-git.yaml):
${_PERMS}

Declared permissions: docs/github-apps.yaml (homelab-reviewer entry)
Live view: github-exporter.monitoring.svc:9504/apps.md

Failure signatures:
  REST 403 \"Resource not accessible by integration\" → the response header
    \`x-accepted-github-permissions\` NAMES the needed permission — re-run with \`gh api -i\`.
  GraphQL NOT_FOUND/null under an App token → NOT evidence of nonexistence;
    cross-check REST, which fails honestly and names the permission.
────────────────────────────────────────────────────────────────────────────────"
fi

PREP=$(cat <<PREP
set -e
${LOOP_FETCH}gh repo clone ${REPO_SLUG} /work/repo -- --quiet
# The platform facts the migration lens needs live in homelab, not the project repo (S9
# homelab#1989: the ARC runner image + Actions Runner version, the fleet versions, the org
# Renovate policy). A shallow master clone beside the project — the coordinator's shape
# (coordinator-session.sh PREP), authenticated so the cluster NAT never clones anonymously
# (homelab#1136). Best-effort: a missing clone is a TOOL_GAP the review names, not a red pod.
_ah="http.extraHeader="; [ -n "\${GH_TOKEN:-}" ] && _ah="http.extraHeader=Authorization: Basic \$(printf 'x-access-token:%s' "\$GH_TOKEN" | base64 | tr -d '\n')"
timeout 120 git clone -q -c "\$_ah" --depth 1 -b master https://github.com/teststuffstash/homelab.git /work/homelab || echo "→ WARN: homelab clone failed — platform facts unavailable to the lens (TOOL_GAP)"
cd /work/repo
gh pr checkout ${PR}
# The verdict pin (homelab#3444): record the head just checked out and put the review-submit shim
# first on PATH — built launcher-side in the reviewer-verdict-pin block above.
${VERDICT_PIN_PREP}
# MCP config (#1041): injected from the launcher-side MCP_PREP (built above the replay region).
# Knob absent → MCP_PREP is empty → blank line, nothing attached.
${MCP_PREP}
# >>>REPLAY:issue-derivation>>>
# FU-061: key the transcript by the ISSUE the PR fixes (not the PR), so a PR's reviews land beside
# the worker rounds + coordinator ticks for the same issue. Resolve via GitHub's closing-issue
# reference ("Fixes #N"); fall back to parsing the PR body for a closing keyword when
# closingIssuesReferences is empty (e.g. PR base != default branch — #1189); then a "Refs #N"
# line (the pr-open.sh form for an unfinished issue); then pr-<N>.
_PR_META=\$(gh pr view ${PR} --json closingIssuesReferences,baseRefName,body 2>/dev/null || true)
ISSUE=\$(printf '%s' "\$_PR_META" | jq -r '.closingIssuesReferences[0].number // empty' 2>/dev/null || true)
PR_BASE=\$(printf '%s' "\$_PR_META" | jq -r '.baseRefName // empty' 2>/dev/null || true)
# Fallback (#1189): when closingIssuesReferences is empty (GitHub omits it for non-default-base
# PRs), parse the PR body for a closing keyword (close|closes|closed|fix|fixes|fixed|
# resolve|resolves|resolved) followed by #<n>, case-insensitive.
if [ -z "\$ISSUE" ] || [ "\$ISSUE" = "null" ]; then
  _PR_BODY=\$(printf '%s' "\$_PR_META" | jq -r '.body // ""' 2>/dev/null || true)
  _BODY_ISSUE=\$(printf '%s' "\$_PR_BODY" | grep -ioE '\b(close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved)\s+#([0-9]+)\b' | sed -n 1p | grep -oE '[0-9]+' || true)
  if [ -n "\$_BODY_ISSUE" ]; then
    ISSUE="\$_BODY_ISSUE"
    echo "→ ISSUE derived from PR body closing keyword: #\$_BODY_ISSUE"
  else
    # Last resort: "Refs #N" — the form agents/pr-open.sh prescribes for an issue the PR does not
    # finish (or a non-master base). It names the issue the PR SERVES, which is all this derivation
    # keys (context, footprint, transcript); finishing is the coordinator's strong-link question.
    _REFS_ISSUE=\$(printf '%s' "\$_PR_BODY" | grep -ioE '\brefs\s+#([0-9]+)\b' | sed -n 1p | grep -oE '[0-9]+' || true)
    if [ -n "\$_REFS_ISSUE" ]; then
      ISSUE="\$_REFS_ISSUE"
      echo "→ ISSUE derived from PR body Refs line: #\$_REFS_ISSUE (served, not closed)"
    fi
  fi
fi
# <<<REPLAY:issue-derivation<<<
ISSUE_TITLE=""
ISSUE_BODY=""
ISSUE_UNREADABLE=0
if [ -n "\$ISSUE" ] && [ "\$ISSUE" != "null" ]; then
  _ISSUE_JSON=\$(gh api "repos/\${REPO_SLUG}/issues/\${ISSUE}" 2>/dev/null || true)
  if [ -z "\$_ISSUE_JSON" ] || [ "\$_ISSUE_JSON" = "null" ]; then
    ISSUE_UNREADABLE=1
    echo "→ ISSUE_UNREADABLE: issue #\$ISSUE read failed (403/NOT_FOUND) — cannot verify Touches: footprint; no verdict will be emitted (homelab#1055)"
  else
    ISSUE_TITLE=\$(printf '%s' "\$_ISSUE_JSON" | jq -r '.title // ""' 2>/dev/null || true)
    ISSUE_BODY=\$(printf '%s' "\$_ISSUE_JSON" | jq -r '.body // ""' 2>/dev/null || true)
  fi
fi
if [ -n "\$ISSUE" ] && [ "\$ISSUE" != "null" ]; then TASK_KEY="issue-\$ISSUE"; else TASK_KEY="pr-${PR}"; ISSUE=""; fi
export TASK_KEY ISSUE PR_BASE ISSUE_TITLE ISSUE_BODY ISSUE_UNREADABLE
echo "→ transcript task key: \$TASK_KEY (fixes issue \${ISSUE:-none})"
# ── SPROUT DEPTH (FU-090 rung 2, 2026-08-05) ───────────────────────────────────────────────────
# How deep in the follow-up tree is the issue this PR closes? The harvest already flags depth ≥2
# AFTER the fact — which is too late by construction: by then the PR has merged and "fix it in
# this PR" is no longer an option. Rung 2's rule ("deep → fix-in-PR and collapse the tail") is a
# REVIEWER decision, so the depth has to arrive here, before the Follow-ups: bullets are written.
# Walks the native parent chain; 0 = not a sprout. Failure leaves it 0 (advisory, never blocking).
# The walk itself is sprout-depth-walk (S8 #1423 leg B: theme hops do not count), defined at top
# level beside depth-rule-append and injected here at generation time (declare -f).
$(declare -f sprout-depth-walk)
SPROUT_DEPTH=0
if [ -n "\$ISSUE" ]; then
  SPROUT_DEPTH=\$(sprout-depth-walk "\$ISSUE" "\${REPO_SLUG}") || SPROUT_DEPTH=0
  case "\$SPROUT_DEPTH" in ''|*[!0-9]*) SPROUT_DEPTH=0;; esac
fi
export SPROUT_DEPTH
echo "→ sprout depth: \$SPROUT_DEPTH (0 = not a follow-up of a follow-up)"
# ── EPIC CONTAINER (ADR-127, 2026-09-11) ─────────────────────────────────────────────────────────
# Is there an OPEN container to absorb this review's deferrals? Same chain as the depth walk, read
# for state + title + labels; a goal/** base short-circuits to goal-lane. Injected like the depth
# walk (declare -f, top-level definition beside it). The prompt consumes the value through the
# NO CONTAINER rule appended below when it reads none; unknown keeps the channel open (rule #6).
# A PR that closes NO issue has no container either — its deferrals would be issue-less sprouts.
$(declare -f epic-container-walk)
EPIC_CONTAINER=none
if [ -n "\$ISSUE" ]; then
  EPIC_CONTAINER=\$(epic-container-walk "\$ISSUE" "\${REPO_SLUG}" "\${PR_BASE}") || EPIC_CONTAINER=unknown
  case "\$EPIC_CONTAINER" in ''|*[[:space:]]*) EPIC_CONTAINER=unknown;; esac
elif [ "\${PR_BASE#goal/}" != "\${PR_BASE}" ]; then
  EPIC_CONTAINER=goal-lane
fi
export EPIC_CONTAINER
echo "→ epic container: \$EPIC_CONTAINER (none = the Follow-ups: channel is closed for this review, ADR-127)"
# FU-101 review lenses: a DETERMINISTIC diff-class predicate selects externally-sourced ADVISORY
# lens briefs (agents/lenses/*.md, platform-owned), fetched from the public homelab repo at review
# time (no image rebuild, always current-pinned) and appended to the system prompt AFTER the
# project rubric. Advisory framing lives inside each lens file (findings = Follow-ups, never the
# verdict); a fetch failure skips the lens loudly — lenses must never block a review.
LENS_BASE="\${LENS_BASE:-https://raw.githubusercontent.com/teststuffstash/homelab/master/agents/lenses}"
CHANGED="\$(gh pr view ${PR} --json files -q '.files[].path' 2>/dev/null || true)"
LENSES=""
# The MIGRATION lens (S9 homelab#1989, ADR-141): a dependency major — label major / deps-review —
# gets the three-half procedure (upstream, known issues, platform compatibility) with the four
# headings agents/major-handoff.sh matches. BLOCKING by construction (the migration judgment IS
# the verdict), so its posture is pinned below, not read from the claim map.
gh pr view ${PR} --json labels -q '.labels[].name' 2>/dev/null | grep -qxE 'major|deps-review' && LENSES="migration"
# The GATE-CHANGE lens (ADR-142, the scripts/ un-gating trial, 2026-09-28): scripts/** has no
# human codeowner and workers may author it, so a PR editing a check gets the weakening read
# (agents/lenses/gate-change.md). BLOCKING by construction, pinned below like migration. A repo
# opts in by carrying the report step's script on its DEFAULT branch (read there, never from the
# PR — a PR deleting it must not deselect the lens); no repo is named here.
if grep -qE '^scripts/' <<< "\$CHANGED" && git cat-file -e origin/HEAD:scripts/gate-drift.sh 2>/dev/null; then
  LENSES="\$LENSES gate-change"
fi
grep -qE '^charts?/' <<< "\$CHANGED" && LENSES="\$LENSES helm"
if grep -qE '^charts?/templates/|^(argocd|k8s|manifests|deploy)/.*\.ya?ml\$' <<< "\$CHANGED" \
   || gh pr diff ${PR} 2>/dev/null | grep -qE '^\+.*kind: *(Deployment|StatefulSet|DaemonSet|CronJob)\b'; then
  LENSES="\$LENSES k8s-prod"
fi
# >>>REPLAY:asvs-predicate>>>
# ASVS lens: code-class predicate for auth/input/session code (issue#833).
# Prefers quiet miss — see agents/lenses/asvs.md for false-positive analysis.
# Signals: auth imports, auth function definitions, session management, input parsing,
# new public endpoint route registrations across Go/Python/TypeScript.
if gh pr diff ${PR} 2>/dev/null | grep -qE \
  '^\+.*(import|from|using|require)\s+.*(auth|jwt|oauth|saml|oidc|csrf|cors|bcrypt|argon2|passport)' \
  || gh pr diff ${PR} 2>/dev/null | grep -qE \
  '^\+.*(func.*[^A-Z](Login|Logout|Auth|Authenticate|Authorize|Register|Signup|Token|Session|Refresh|Middleware|Guard)|def.*[^a-z](login|logout|auth|authenticate|authorize|register|signup|session|token|refresh|middleware|guard))' \
  || gh pr diff ${PR} 2>/dev/null | grep -qE \
  '^\+.*(session\.(Save|Get|Set|Delete|Destroy|Regenerate|Start|Create)[^a-z]|csrf\.(Protect|Token|Middleware)|cors\.(New|Allow|Handle)|ParseForm|ParseMultipartForm|\.Bind\(|\.Validate\(|\.Sanitize\(|\.Escape\()' \
  || gh pr diff ${PR} 2>/dev/null | grep -qE \
  '^\+.*(http\.(Handle|HandleFunc|ServeMux)|HandleFunc\(|mux\.(NewRouter|Handle|Methods|Headers)|gin\.(Default|New|Group|RouterGroup)|echo\.(New|Group|Route)|chi\.(NewRouter|Route|Group|Mux))' \
  || gh pr diff ${PR} 2>/dev/null | grep -qE \
  '^\+.*(router\.(get|post|put|delete|patch|GET|POST|PUT|DELETE|PATCH)\(|@(Get|Post|Put|Delete|Patch)\(|app\.(get|post|put|delete|patch|route|router)|@app\.route\(|@router\.(get|post|put|delete|patch)\(|\.add_url_rule\()'; then
  LENSES="\$LENSES asvs"
fi
# <<<REPLAY:asvs-predicate<<<
SYSFILE=/tmp/review-system.md
if [ -f "${RUBRIC}" ]; then cp "${RUBRIC}" "\$SYSFILE"; else : > "\$SYSFILE"; fi
# Lens posture map from the single claim read (FU-101): absent lenses → advisory
LENS_MAP='$LENS_MAP'
# migration and gate-change are blocking by construction (agents/lenses/{migration,gate-change}.md)
# — pinned here, outside the claim map, so no stack can downgrade them to advisory.
LENS_MAP=\$(printf '%s' "\$LENS_MAP" | jq -c '. + {migration: "blocking", "gate-change": "blocking"}' 2>/dev/null || printf '{"migration":"blocking","gate-change":"blocking"}')
# >>>REPLAY:lens-posture-handling>>>
for l in \$LENSES; do
  _posture=\$(printf '%s' "\$LENS_MAP" | jq -r --arg l "\$l" '.[\$l] // "advisory"' 2>/dev/null || echo "advisory")
  if { printf '\n\n---\n\n'; curl -fsS --max-time 10 "\$LENS_BASE/\$l.md"; } >> "\$SYSFILE"; then
    if [ "\$_posture" = "blocking" ]; then
      printf '\n**POSTURE: blocking** — findings from this lens MAY determine the verdict.\n' >> "\$SYSFILE"
      echo "→ lens attached: \$l (BLOCKING — \$_posture)"
    else
      echo "→ lens attached: \$l (advisory — FU-101)"
    fi
  else
    if [ "\$_posture" = "blocking" ]; then
      echo "WARN: lens \$l fetch FAILED — lens is BLOCKING for this stack, but review proceeds without it (a blocking lens that cannot be fetched must NOT silently become advisory)"
    else
      echo "WARN: lens \$l fetch failed — review proceeds without it (advisory-only, never blocks)"
    fi
  fi
done
# <<<REPLAY:lens-posture-handling<<<
RUBRIC_FLAG=""
[ -s "\$SYSFILE" ] && RUBRIC_FLAG="--append-system-prompt-file \$SYSFILE"
echo "→ reviewing ${REPO_SLUG}#${PR} on \$(git rev-parse --abbrev-ref HEAD) (model: \${MODEL}); rubric: \${RUBRIC_FLAG:-<none>}"
PROMPT='
${CAPABILITY_CARD}

Review pull request #${PR} on the checked-out branch.

STEP 0 — SELF-GUARD (you are the LAST line of defense against automation loops): run  gh pr view ${PR} --json reviews,comments,commits,labels,mergeStateStatus,statusCheckRollup,headRefOid,autoMergeRequest  and check the review history against your OWN bot identity, which is the literal login  ${REVIEWER_LOGIN}  — use that string, do NOT look it up at runtime (you authenticate with an App INSTALLATION token, for which  gh api user  returns 403, and note the login carries no [bot] suffix here). Your own verdicts, and your own asides below, are exactly the entries whose author.login is  ${REVIEWER_LOGIN} . The guard REFUSES in every case it refused before, bar the ONE exception named in (a), the body-edit re-review — what changed (homelab#122, 2026-08-08) is only WHICH terminal a refusal picks. Sort what you see into one of two classes; you submit NO review in either (the body-edit re-review is in neither class: there you review).
  (a) PRECONDITION FAILURE — the dispatch premise was true when you were QUEUED and stopped being true before you EXECUTED. Under semaphore queueing that gap routinely reaches ~10 minutes, so this is ordinary contention, not a malfunction, and the machinery resolves it without a human: the review path is LEVEL-TRIGGERED (an Argo Events edge plus a */15 CronWorkflow backstop), so the state settling IS the re-dispatch. Post ONE short standing-aside comment (gh pr comment ${PR} --body ...) naming the precondition and the head sha, add NO label, submit NO review, do not re-litigate the diff, and stop. Exactly these states are preconditions:
    • mergeStateStatus is DIRTY or UNKNOWN. DIRTY belongs to the merge-conflict lane (the coordinator dispatches a worker to rebase); UNKNOWN means GitHub is still computing mergeability and clears in seconds. Latching agent/error here would wedge the PR out of the very lane that owns its state, because agent/error excludes it from EVERY clause.
    • the checks on the CURRENT head have not concluded — some check is QUEUED/PENDING/IN_PROGRESS, or nothing has reported yet (gh pr checks ${PR}). Your dispatch premise was green-at-head; a push or a re-run since then belongs to the next pass, not to you. (A check that concluded FAILURE is not this case and is not yours either — the coordinator ci-red clause owns it. Stand aside the same way and name what you saw.)
      EXCEPTION — UN-ARMED MAJOR (label  major  present AND  autoMergeRequest  is null): the coordinator dispatched you, not the reflex, and a concluded FAILURE is the SUBJECT, not a precondition (coordinator README §Dependency major bumps; the 2026-09-28 #2046/#2047 drill). Run the migration lens on the red head. Explain the red under  ## Evidence  from the record the check itself left (the  management-sentinel  comment names the plan error and, since 2026-09-28, its  on <file> line N  position; the  ci  log names the failing step). If the red is an adaptation THIS repo needs (a provider block that became an attribute, a removed flag, a lockfile pin), --request-changes naming the exact edit — the coordinator dispatches a worker on the PR branch. If the red is environmental (an init failure on the box, a runner outage) or the record is unreadable, say so in the review body and stand aside with pre=checks-red-unattributed instead. Checks still RUNNING remain a precondition in both lanes.
    • a LIVE verdict of YOUR OWN identity already exists for THIS EXACT COMMIT, i.e. submitted at or after the newest non-merge commit — OR filed on a commit whose patch equals the patch of this commit: a rebase is not new content (Renovate re-makes its commit with the same patch on every behind-base run). The launcher compared the patches for you (git patch-id --stable over the PR diff against its merge base):  ${REVIEW_SAME_PATCH}  ( none , or two short shas: the content commit, then the commit your newest verdict was filed on). When it is two shas and the first is the newest non-merge commit you see, your verdicts whose commit oid starts with the second count as live verdicts at this commit, in this rule and in (b) alike; otherwise only the time rule applies. Count ONLY reviews whose state field is APPROVED or CHANGES_REQUESTED in the reviews JSON — exactly the filter the reflex breaker count uses. A review shown DISMISSED is an ENDED round (someone dismissed it — a coordinator arbitration ruling or a human), NOT a verdict: never count it and never reconstruct its original state, because the dismissal is the point — the PR is reviewable again and the level-triggered path re-dispatches it. Counting a dismissed review as your own verdict refuses that re-review forever (homelab#556). A live verdict at head means another pass got there first; the work is done and its record is already on the PR. EXCEPTION — THE BODY-EDIT RE-REVIEW: the launcher read the time of the last edit of the PR body for you:  ${PR_BODY_EDITED_AT}  (a timestamp,  never , or  unread ). When your NEWEST live verdict at this commit is CHANGES_REQUESTED and that value is a timestamp LATER than the submittedAt of that verdict, the author answered your verdict in the PR body: this is NOT a precondition failure — go on and review, and the verdict you submit is the next round (your earlier verdict stays on the PR). An APPROVED never re-opens on a body edit, and  never  or  unread  re-opens nothing. ORDER: test (b) FIRST — when an EARLIER live verdict of yours at this commit is left unanswered as (b) defines it, the state is the anomaly of (b) and this exception does not apply.
    • the linked issue could not be read (403/NOT_FOUND) — ISSUE_UNREADABLE. When the OWN credential of the reviewer cannot read the issue this PR claims to fix, the session must NOT emit a content verdict from that premise. The Touches: footprint, sprout depth, and issue body are all unavailable; a verdict built without them is unreliable (homelab#1038: four false CHANGES_REQUESTED on sleep-tracking#137). Post a standing-aside comment with pre=issue-unreadable, emit a TOOL_GAP line naming the issue read failure, and stop. On reproduction (a second session hitting the same unreadable issue), escalate via the platform-intake filing contract (coordinator README, "Cross-boundary filing") — do NOT keep standing aside.
  IDEMPOTENT ASIDE — the aside is keyed by (content commit, precondition), NOT by pass and NOT by the branch tip. Before posting, read the existing comments — the  comments  field of the STEP 0 call above already have them, no second call needed: if one of YOUR asides (author.login  ${REVIEWER_LOGIN} ) already carries a marker naming the newest NON-MERGE commit AND this same precondition, post NOTHING, emit a SILENT_DEDUP_ASIDE record to a marker file, and exit silently. Several passes can hit one precondition while the queue drains, and a pile of near-identical bot comments is itself an anomaly signal — never manufacture the thing this guard watches for. The dedup key is a MACHINE MARKER (ADR-103 channel-separation precedent: match on the marker, never on prose — two asides for the same precondition whose only difference is the prose tail never match; the PR#547 asides landed at efc90c5a and at fd2efc80 for one content commit), first line exactly:
    STANDING ASIDE: <precondition> at <content-commit-sha8> — no verdict; the level-triggered review path re-dispatches when this settles. <!-- standing-aside head=<content-commit-sha8> pre=<precondition-slug> -->
  When silently exiting due to idempotent dedup, emit a record with  echo "SILENT_DEDUP_ASIDE: <precondition> at <content-commit-sha8>" > ${SILENT_DEDUP_RECORD}  so the exit contract can count the dispatches that reused an existing aside rather than posting a new one (homelab#1438).
  The marker  head  field is the newest NON-MERGE commit — the content the review is about — NOT the branch tip, which moves on every  Merge branch master  no-op (an update-branch push is not new content). The  pre  slug is exactly one of  merge-state | checks-pending | own-verdict-at-head | issue-unreadable | checks-red-unattributed  (the last one only on an un-armed major whose red the record cannot attribute). A later pass must produce the SAME marker for the same content commit + same precondition, or the dedup never matches and the guard manufactures the pile it watches for.
  (b) GENUINE ANOMALY — a state the machinery CANNOT resolve by dispatching again later. Trip the breaker: run  gh api -X POST repos/{owner}/{repo}/issues/${PR}/labels -f "labels[]=agent/error"  (REST on purpose — the porcelain label edit is a GraphQL mutation that fails when the App installation GraphQL pool drains, FU-290; your token has issues:write since 2026-07-16 — homelab FU-069 b) and post exactly ONE comment starting with AGENT_ERROR: stating what you saw, then stop. This terminal keeps every state it already owned: MORE THAN ONE LIVE (non-DISMISSED) verdict from your identity at the current head with an EARLIER one left unanswered — an earlier APPROVED, or an earlier CHANGES_REQUESTED that the PR body was not edited after (the body-edit time named in (a) is  never , or a timestamp not later than the submittedAt of that verdict; when it reads  unread  an earlier CHANGES_REQUESTED is not judged) — whereas an earlier CHANGES_REQUESTED, then a body edit, then your re-review is the ordinary body-edit round and is never this state; or a pile of near-identical bot reviews or comments (that is the dispatcher loop this breaker was built for — oracle-fleet#57 burned nine sessions before it tripped); a review naming a commit that is NOT an ancestor of the head, or contradictory labels; a PR that plainly should not have reached you. Unchanged too: an agent/error label ALREADY present means someone tripped it before you — add nothing, touch nothing, stop silently (no aside either). NOTE on update-branch re-points: GitHub re-points the commit_id of a review to the new head when the branch is updated via update-branch (merging master into the PR). This re-pointed review will show a commit_id resolving to a 2-parent merge commit, and the committer_date of that commit will post-date the submitted_at of the review — this is NOT anomalous, it is the ordinary signature of a parked PR kept current. When checking review history against commit history, use the newest NON-MERGE commit as the anchor for "submitted at or after the content" filtering; a review whose commit_id resolves to a merge commit or whose timestamp pattern matches an update-branch re-point is never anomalous. NOTE on inline comments: a review comment posted on its own (the pulls/<n>/comments API, which is how /code-review posts a finding) is wrapped by GitHub in its OWN review — state COMMENTED, empty body, carrying exactly that one inline comment. A run of those followed by one verdict is a single pass posting its findings one by one (PR#2130: six, PR#2147: four, both in under a minute), not a loop, and is never the pile. The pile is a REPEATED VERDICT that no PR-body edit separates from the one before it, or a repeated aside/AGENT_ERROR comment across passes; count only APPROVED / CHANGES_REQUESTED reviews and your own top-level comments, never the empty COMMENTED carriers (PR#2147 2026-09-30 tripped on exactly them).
  THE TEST, when you cannot tell which class you are in: will this state look different if the reflex dispatches me again in fifteen minutes? Yes → precondition: aside, no label, stop. No → anomaly: label, one AGENT_ERROR: comment, stop. A burned session that stands aside is a GOOD outcome, and so is one that files a single anomaly report; a duplicate verdict is neither (the body-edit re-review of (a) is the next round, not a duplicate).

STEP 1 — classify the PR: run  gh pr view ${PR} --json labels,title,files  and decide which kind it is.

If it is a DEPENDENCY / TOOLCHAIN bump — it carries a label of major or deps-review, or it changes only devbox.lock / devbox.json / a lockfile AND crosses a MAJOR version — a diff skim is NOT enough: the MIGRATION lens attached to your system prompt (agents/lenses/migration.md, BLOCKING by construction) is the procedure — upstream notes for every major crossed, the upstream issue tracker read for the target version, platform compatibility against what the fleet runs in /work/homelab — and its four headings (Upstream, Known issues, Platform compatibility, Evidence) are the shape of your review body. The LANE depends on whether the PR is ARMED: an ARMED major (the CI-exercised blast class, S9 homelab#1985) merges on your --approve, so approve only what the evidence supports; an UN-ARMED major is human-gated — your review documents the migration for the handoff gate. Renovate is not a fixer: --request-changes only for an adaptation THIS repo needs (the coordinator then dispatches a worker), never for a call site Renovate bumps on its next rebase, and read the PR as a member of its Renovate batch (the lens says how).

THE REQUIRED CHECKS ARE ALREADY GREEN — NEVER ASK A HUMAN TO RE-RUN THE GATE. You were dispatched by review-reflex.sh, whose pick predicate includes  select(green)  — every check on this head reported SUCCESS/NEUTRAL/SKIPPED and at least one check existed. A red PR CANNOT reach you (the coordinator routes those to the worker via its ci-red clause) — that held when you were DISPATCHED, and STEP 0 is where you re-check it at EXECUTION time: a head that is red or still running when YOU look is a STEP 0 precondition (stand aside, no label), never a finding and never a reason to ask for a re-run. The ONE exception is the un-armed major (STEP 0 above): the coordinator dispatched you AT a red head so the migration lens explains it — never ask for a re-run there either; the cause of the red is what your review documents. Your sandbox deliberately has no devbox and no network — you READ the diff, you never execute project code (CI does). That is the design, not a limitation of your run, so do not report it as one, and never close a review with "someone with a working devbox should confirm the tests pass": that is the gate re-litigating itself through you.
  ⚠ PRECISION: what is guaranteed is that the checks PASSED — NOT what they COVER. Most stacks make CI run  devbox run ci  (the same gate you would run locally), but a repo whose .github/workflows/ defines CI as something narrower makes "green" a weaker statement. You have the repo CHECKED OUT: if a finding of yours turns on whether CI actually exercises something, READ  .github/workflows/  and say what you found — no API call, no permission needed. For check-level detail your token also carries checks/statuses/actions:read (operator grant 2026-07-10):  gh pr checks ${PR} . The project rubric (.agents/review*.md) is what says how much the local gate is worth in THIS repo; it wins over this paragraph.
  What you must still state plainly is which of YOUR OWN judgments are unverified — "I did not trace this caller", "I could not tell whether X regresses under concurrency". Those are honest limits. "Please run the tests" is not.

  TOOL GAPS (homelab#536) — when a NAMED diagnostic or tool is unavailable and its absence changed what you could verify (an egress-blocked WebFetch, a gh verb your token 403s on, a read you could not take), emit ONE line in any surface the tool-gap inventory reads (${TOOL_GAP_SURFACES}) whose first characters are exactly "TOOL_GAP: <tool-or-verb> — <what it was needed for, one clause>", once per session per tool. Evidence, not lobbying — never a request for the grant, and never the deliberate devbox/network absence in this sandbox (that is the design above, not a gap): name one only where the absence actually changed your verdict.

Otherwise (a normal code PR): run /code-review to find correctness bugs and post them as inline PR comments — then apply the MERGE-FORWARD VERDICT DOCTRINE:
  The verdict question is NOT "is this perfect?" — it is "is master better off WITH this PR than without it?" Classify every finding you made:
    BLOCKING (--request-changes): the diff makes master WORSE or lands something unrecoverable — leaked secrets/credentials, committed binary blobs, CI red, breaking/deleting behavior that already worked on master, or (only in a repo whose rubric declares it PROD-SERVING) violating a pinned invariant in a way real consumers would ingest, OR the diff is an INCOMPLETE version of its OWN fix — a defect of the SAME CLASS this PR is fixing that the fix demonstrably missed (it guards N of N+1 sibling cases: e.g. a COALESCE guard applied to 13 of 14 band columns with the 14th left to clobber). Requesting the missed sibling COMPLETES the job this PR set out to do, on this branch — that is finishing the fix, NOT piling a new round, so it is exempt from the merge-forward backlog bias below (do not defer a finding that makes the PR self-inconsistent with its own stated fix). The project rubric (.agents/review.md) may tighten or relax this set — the rubric wins. COMPREHENSIVE, in ONE review: before you submit --request-changes, re-scan the WHOLE diff against every rubric rule and list EVERY blocking finding you can see — a later CHANGES_REQUESTED naming a defect that was already present costs a worker ride, a reviewer ride and a coordinator ride. A HUMAN review that requested changes on this PR is a directive, not a finding to weigh: verify at head that each of its asks is addressed, and an unaddressed ask is BLOCKING even when the diff otherwise moves master forward.
    FOLLOW-UP (approve anyway) — a channel that exists ONLY where a CONTAINER absorbs it (the epic-container line printed at prep reads goal-lane, or a Goal / stint / theme / post-launch / retro-batch ancestor; when it reads none, the NO CONTAINER RULE appended below REPLACES this class): everything else — correctness edges in NEW code, unhandled input shapes you constructed, spec ambiguities you uncovered, dead code, style, missing tests. List each under a "Follow-ups:" heading in the review body, one concrete bullet each, written so it can become a backlog issue verbatim. HARVEST BAR — a Follow-up must be worth a human opening the issue: if you would yourself qualify the finding as inert (no caller reaches it), not-a-gap (existing coverage already exercises it), wont-fix (not worth guarding unless actually seen), or pure style-preference (the current code is clear as-is), it is a review COMMENT at most, NEVER a Follow-ups bullet — filing it as a tracked issue is noise that sprouts across runs without ever converging. A spec ambiguity is a proposed AMBIGUITY row for specs/, never a blocker.
  A greenfield / pre-prod repo (the rubric says which) biases HARD toward approve-with-follow-ups: with no consumers there is no "good enough" judgment to fail — forward progress merges NOW, and each residual finding becomes its own issue with its own round budget (which is cheaper and converges faster than piling rounds onto one PR). This is what a human author would negotiate: "better than master, merge it, backlog the nits." — inside a container only: with no container there is no backlog to negotiate into (the NO CONTAINER RULE). Do NOT re-litigate follow-ups already filed from earlier reviews of this same PR.

STEP FINAL — submit exactly ONE native GitHub review as your verdict: run gh pr review ${PR} --approve --body with the Follow-ups: section (when non-empty) if the diff moves master forward, otherwise gh pr review ${PR} --request-changes --body with a one-paragraph summary of the BLOCKING findings only (for a dependency bump, summarise the required adaptations). Do NOT merge and do NOT push.'
# the depth-rule-append definition is injected here at generation time (declare -f;
# see the top-level definition + rationale above the PREP heredoc)
$(declare -f depth-rule-append)

# FU-090 rung 2: the depth-conditional half of the harvest bar. The bar above filters follow-ups by
# QUALITY; this filters by POSITION. A finding on a sprout-of-a-sprout is not less true, it is less
# worth another issue — the tail has to collapse somewhere, and the only actor who can collapse it
# is the one deciding whether to defer or block. Appended as a MECHANISM so no recipe has to
# remember it, and only when it applies: a depth-0 review is untouched.
if [ "\${SPROUT_DEPTH:-0}" -ge 2 ] && [ "\${EPIC_CONTAINER:-unknown}" != "none" ]; then
  depth-rule-append "\${SPROUT_DEPTH}" "\${PR_BASE}" "\${ISSUE_TITLE}" "\${ISSUE_BODY}" "\${ISSUE}" "\${REPO_SLUG}" || true
fi
# ADR-127: the DESTINATION half — with no container the FOLLOW-UP class does not exist for this
# review (the depth rule above is skipped on none: its Container-findings arm names an ancestor
# that does not exist, and the no-container rule is the stronger statement of the same collapse).
$(declare -f container-rule-append)
container-rule-append "\${EPIC_CONTAINER:-unknown}" || true
PREP
)
# Dispatch-time syntax guard (homelab#1113): verify each assembled heredoc parses before
# spawning a pod. The defect class lives in the ASSEMBLED pod script, not in the source file,
# so it is invisible to `bash -n` on this file and invisible to replay.
# An apostrophe in an interpolated variable (e.g. CAPABILITY_CARD from reviewer-git.yaml)
# would break the single-quoted PROMPT='...' assembly — this catches it host-side.
if ! printf '%s\n' "$PREP" | bash -n /dev/stdin 2>/dev/null; then
  echo "FATAL: PREP heredoc has a syntax error — review dispatch aborted before pod creation (homelab#1113)" >&2
  exit 1
fi

# ── TOUCHES: FOOTPRINT CHECK (ADR-097, homelab#379) — a POD-SIDE part, quoted heredoc ──────────
# Runs in the pod AFTER $PREP (so $ISSUE, $CHANGED and $PROMPT already exist there), which is why
# it is a separate quoted part and not more PREP: inside the unquoted <<PREP heredoc every one of
# these references would need backslash-escaping to survive to the pod, and round 5 of PR#473
# proved that class of defect is invisible to CI and replay alike (the block compiled to dead code
# in the launcher). The helper pair is fetched master-pinned from the public homelab repo — the
# FU-101 lens pattern — because the review pod only holds the PROJECT's clone; a launcher path
# like $HERE does not exist here. A safety belt must FAIL OPEN: $PREP's `set -e` is still live in
# this shell, so every fallible command is guarded, and any fetch/source/compute failure degrades
# to TOUCHES-ESCAPES: unavailable plus a WARN — never a dead review lane.
TOUCHESPART=$(cat <<'SNIP'
# >>>REPLAY:reviewer-touches-check>>>
TOUCHES_ESCAPES="unavailable"
if [ -z "${ISSUE:-}" ]; then
  TOUCHES_ESCAPES="undeclared"
  echo "→ TOUCHES: undeclared (PR closes no issue)"
else
  TOUCHES_BASE="${TOUCHES_BASE:-https://raw.githubusercontent.com/teststuffstash/homelab/master/agents}"
  _tc_ok=1
  _tc_dir="$(mktemp -d)" || _tc_ok=0
  if [ "$_tc_ok" = "1" ]; then
    # issue_body.py rides the SAME fetch as the touches helpers (ADR-122 (3)): the declared
    # footprint is read by the ONE parser, so the module has to be here. If any of the three
    # cannot be fetched the whole belt degrades to `unavailable` — which the prompt below already
    # defines as NO SIGNAL, not clean.
    for _tc_f in touches-check.sh footprint.sh issue_body.py; do
      curl -fsS --max-time 10 "$TOUCHES_BASE/$_tc_f" -o "$_tc_dir/$_tc_f" || { _tc_ok=0; break; }
    done
  fi
  if [ "$_tc_ok" = "1" ]; then
    . "$_tc_dir/touches-check.sh" 2>/dev/null || _tc_ok=0
  fi
  if [ "$_tc_ok" = "1" ]; then
    ISSUE_BODY=$(gh api "repos/$REPO_SLUG/issues/$ISSUE" --jq '.body // ""' 2>/dev/null || true)
    # UNION of every Touches: line (S6 sprout, #716: a later line supersedes/widens the original
    # footprint — head -1 ran the check against the stale first line and self-reported false
    # escapes on PR#759; the scan's jq `scan(...) | join(",")` has always been the union).
    # The UNION is the parser's (LEGACY["Touches"] is `all_matches` joined with "," — the same
    # union this line hand-rolled, restated once beside the twelve other grammars), and the
    # machine block wins over it. A MALFORMED block is not an empty footprint: it degrades the
    # belt to `unavailable` (NO SIGNAL) rather than reporting `none`, which would read as clean.
    _ib_rc=0
    if ! command -v python3 >/dev/null 2>&1; then
      echo "WARN: python3 unavailable in the review pod — the ONE body parser cannot run (ADR-122 (3))"
      _tc_ok=0
    else
      DECLARED_TOUCHES=$(printf '%s' "$ISSUE_BODY" | python3 "$_tc_dir/issue_body.py" get Touches --ref "$REPO_SLUG#$ISSUE") || _ib_rc=$?
      if [ "$_ib_rc" -ne 0 ]; then
        echo "WARN: issue #$ISSUE carries a MALFORMED machine block — the declared footprint is unreadable (ADR-122 (3)); TOUCHES-ESCAPES degrades to unavailable"
        _tc_ok=0
      fi
    fi
  fi
  if [ "$_tc_ok" = "1" ]; then
    # #944 / ADR-097 addendum 3: files whose whole delta is REPLAY sentinel markers are a
    # compelled counterpart (extract() cannot pin a block without them) — CONTENT-verified from
    # the diff, never path-keyed. An unavailable diff yields the empty set: the exemption just
    # doesn't engage and the check stays strict (fail-conservative, not fail-open).
    _TC_DIFF=$(gh pr diff "${PR_NUMBER:-}" 2>/dev/null) || _TC_DIFF=""
    _TC_SENTINEL=$(sentinel_only_paths "$_TC_DIFF" 2>/dev/null) || _TC_SENTINEL=""
    ESCAPES_RAW=$(touches_check "$DECLARED_TOUCHES" "${CHANGED:-}" "$_TC_SENTINEL" 2>/dev/null) || { _tc_ok=0; ESCAPES_RAW=""; }
  fi
  if [ "$_tc_ok" = "1" ]; then
    if [ -n "$ESCAPES_RAW" ]; then
      TOUCHES_ESCAPES=$(printf '%s\n' "$ESCAPES_RAW" | while read -r line; do
        path="${line%%|*}"; marker="${line#*|}"
        if [ "$marker" = "governance" ]; then
          printf '[GOVERNANCE] %s\n' "$path"
        else
          printf '%s\n' "$path"
        fi
      done | sort)
      echo "→ TOUCHES: escapes detected (ADR-097 footprint check — homelab#379):"
      printf '%s\n' "$TOUCHES_ESCAPES" | sed 's/^/  /'
    else
      TOUCHES_ESCAPES="none"
      echo "→ TOUCHES: no escapes (all paths covered by declared footprint)"
    fi
  else
    echo "WARN: touches-check helpers unavailable (fetch/source/compute failed) — TOUCHES-ESCAPES: unavailable; the review proceeds (the belt fails open)"
  fi
fi
export TOUCHES_ESCAPES
PROMPT="${PROMPT:-}

TOUCHES: FOOTPRINT CHECK (ADR-097, homelab#379) — declared \`Touches:\` footprint against the changed paths:
  TOUCHES-ESCAPES: $TOUCHES_ESCAPES
Semantics: \`none\` = every changed path is covered by the closing issue's declared footprint; \`undeclared\` = this PR closes no issue, so there is no footprint to check; \`unavailable\` = the checker could not run — treat it as NO SIGNAL, not as clean; otherwise each listed path fell OUTSIDE the declared footprint. Files whose ENTIRE diff is REPLAY sentinel marker comments are already excluded (ADR-097 addendum 3, homelab#944 — a compelled edit, content-verified); do not re-derive an escape for them from the raw diff. When escapes land in governance paths (\`agents/**\`, \`.agents/**\`, \`mgmt/scripts/**\`, the box verbs \`scripts/{node-maintenance,maintenance-window,controlplane-upgrade}.sh\`, \`policy/**\`, \`.github/**\`, \`tofu/github/**\`, \`tofu/cloudflare/**\`) — marked [GOVERNANCE] — apply .agents/review.md §BLOCKING's governance rule INCLUDING its author test (worker-authored PR = BLOCKING; any other author = context, not a block — homelab#1794). This is computed fact for your rubric check, not a verdict.

ISSUE_UNREADABLE: ${ISSUE_UNREADABLE:-0}
If set (1), the linked issue could not be read (403/NOT_FOUND) by the reviewer's own credential. Do NOT emit a content verdict from this premise. Instead, emit a TOOL_GAP line naming the issue read failure and post a standing-aside comment with pre=issue-unreadable. The exit-contract terminal handling applies (homelab#1055)."
# <<<REPLAY:reviewer-touches-check<<<
SNIP
)
if ! printf '%s\n' "$TOUCHESPART" | bash -n /dev/stdin 2>/dev/null; then
  echo "FATAL: TOUCHESPART heredoc has a syntax error — review dispatch aborted before pod creation (homelab#1113)" >&2
  exit 1
fi

# §A1 transcript capture: the upload function + an EXIT trap are installed BEFORE the prep — so a
# failed clone/checkout (set -e) still uploads a manifest recording the attempt (the design's
# "trap, so failures upload too"). Single-quoted heredoc: pure pod-side — values arrive via pod env
# (PROJECT/PR_NUMBER/REVIEW_ROUND/MODEL/…), the S3 key via same-ns secretKeyRef
# (agents/coordinator/garage-workspace.yaml). Upload failures are loud but never fail the review.
UPLOADER=$(cat <<'SNIP'
# record_review_state — snapshot the PR's exact input state for Go-served reviews (homelab#424).
# Ruled 2026-08-13: a Go-served review's exact input state is re-reviewable later by sonnet
# (time-travel re-review); this snapshot is that contract. Uploaded to s3://<bucket>/<project>/<TASK_KEY>/review-state-<headsha8>-<ts>/.
# MUST be called BEFORE the claude invocation — the snapshot is the review's INPUT, not output.
# Upload failures are loud but never fail the review (same discipline as upload_transcripts).
record_review_state() {
  [ "${GO_SERVED:-0}" = "1" ] || { echo "review-state: GO_SERVED!=1 — snapshot skipped (only for Go-served reviews)"; return 0; }
  [ -n "${AGENT_TS_ACCESS_KEY_ID:-}" ] || { echo "review-state: no S3 key in pod — snapshot skipped"; return 0; }
  command -v s5cmd >/dev/null 2>&1 || { echo "review-state: s5cmd not in this image — snapshot skipped"; return 0; }
  command -v gh >/dev/null 2>&1 || { echo "review-state: gh not found — snapshot skipped"; return 0; }
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  TASK_KEY="${TASK_KEY:-pr-${PR_NUMBER}}"
  HEADSHA="$(gh pr view "${PR_NUMBER}" --repo "${REPO_SLUG}" --json headRefOid -q '.headRefOid' 2>/dev/null | cut -c1-8)" || true
  [ -n "${HEADSHA}" ] || HEADSHA="unknown"
  P="s3://${AGENT_TS_BUCKET}/${PROJECT}/${TASK_KEY}/review-state-${HEADSHA}-${TS}"
  export AWS_ACCESS_KEY_ID="$AGENT_TS_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$AGENT_TS_SECRET_ACCESS_KEY" AWS_REGION=garage
  # pr.json — the PR state (no statusCheckRollup — 403s on App token, and CI is already green by dispatch predicate)
  gh pr view "${PR_NUMBER}" --json number,title,body,headRefOid,baseRefName,state,reviews,comments,files > /tmp/pr.json 2>/dev/null \
    || { echo "review-state: pr.json capture FAILED (non-fatal)"; : > /tmp/pr.json; }
  # diff.patch — the full PR diff
  gh pr diff "${PR_NUMBER}" > /tmp/diff.patch 2>/dev/null \
    || { echo "review-state: diff.patch capture FAILED (non-fatal)"; : > /tmp/diff.patch; }
  # head-sha.txt — the head sha
  printf '%s\n' "${HEADSHA}" > /tmp/head-sha.txt
  # rubric.sha.txt — hash of the rubric file as checked out in the pod
  if [ -f "${RUBRIC:-}" ]; then
    git hash-object "${RUBRIC}" > /tmp/rubric.sha.txt 2>/dev/null || printf 'hash-failed\n' > /tmp/rubric.sha.txt
  else
    printf 'no-rubric-file\n' > /tmp/rubric.sha.txt
  fi
  # snapshot-manifest.json — same style as upload_transcripts manifest
  jq -n --arg project "$PROJECT" --arg task "$TASK_KEY" --arg pr "${PR_NUMBER}" \
        --arg round "${REVIEW_ROUND}" --arg model "${MODEL}" --arg headsha "${HEADSHA}" --arg ts "$TS" \
        '{project:$project, task:$task, pr:$pr, round:($round|tonumber), model:$model, headsha8:$headsha, timestamp:$ts,
          files:["pr.json","diff.patch","head-sha.txt","rubric.sha.txt","snapshot-manifest.json"]}' > /tmp/snapshot-manifest.json
  # Upload all files
  for f in pr.json diff.patch head-sha.txt rubric.sha.txt snapshot-manifest.json; do
    [ -s "/tmp/$f" ] && { s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp "/tmp/$f" "$P/$f" || echo "review-state: $f upload FAILED (non-fatal)"; }
  done
  echo "review-state: uploaded → $P"
}

upload_transcripts() {
  [ -n "${AGENT_TS_ACCESS_KEY_ID:-}" ] || { echo "transcripts: no S3 key in pod (agent-transcripts-s3 Secret absent?) — upload skipped"; return 0; }
  command -v s5cmd >/dev/null 2>&1 || { echo "transcripts: s5cmd not in this image — upload skipped (bump AGENT_COORDINATOR_IMAGE)"; return 0; }
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  # FU-061: TASK_KEY = issue-<N> (PR→issue resolved in PREP), falling back to pr-<N> if the clone
  # failed before it was set. Bucket key is <project>/<TASK_KEY>/reviewer-r<round>-<ts>/.
  TASK_KEY="${TASK_KEY:-pr-${PR_NUMBER}}"
  P="s3://${AGENT_TS_BUCKET}/${PROJECT}/${TASK_KEY}/reviewer-r${REVIEW_ROUND}-${TS}"
  RC_VAL="$(cat /tmp/rc 2>/dev/null || true)"
  export AWS_ACCESS_KEY_ID="$AGENT_TS_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$AGENT_TS_SECRET_ACCESS_KEY" AWS_REGION=garage
  jq -n --arg role reviewer --arg project "$PROJECT" --arg task "$TASK_KEY" --arg issue "${ISSUE:-}" \
        --arg pr "$PR_NUMBER" --arg round "$REVIEW_ROUND" \
        --arg model "${MODEL:-}" --arg key coordinator-claude --arg pod "${HOSTNAME:-}" --arg rc "${RC_VAL}" \
        --arg harness "${REVIEW_HARNESS:-claude}" \
        '{role:$role, project:$project, issue:$issue, pr:$pr, task:$task, round:($round|tonumber), model:$model,
          session_key:$key, pod:$pod, exit_status:($rc|tonumber? // $rc),
          files:["result.json"], grafana_query:("{pod=\""+$pod+"\"}")}
         + (if $harness == "codex" then {harness:$harness} else {} end)' > /tmp/manifest.json
  [ -s /tmp/result.json ] && { s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp /tmp/result.json "$P/result.json" || echo "transcripts: result.json upload FAILED (non-fatal)"; }
  find "$HOME/.claude/projects" -name '*.jsonl' 2>/dev/null | while read -r f; do
    s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp "$f" "$P/$(basename "$f")" || echo "transcripts: upload FAILED for $f (non-fatal)"
  done
  # A codex ride's transcript: the `exec --json` event stream (agent-codex's RUN_LOG) and the CLI's
  # own rollout files ($CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl).
  if [ "${REVIEW_HARNESS:-claude}" = "codex" ]; then
    { [ -s /tmp/codex-run.jsonl ] && echo /tmp/codex-run.jsonl
      find "${CODEX_HOME:-$HOME/.codex}/sessions" -name 'rollout-*.jsonl*' 2>/dev/null; } | while read -r f; do
      s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp "$f" "$P/$(basename "$f")" || echo "transcripts: upload FAILED for $f (non-fatal)"
    done
  fi
  s5cmd --endpoint-url "$AGENT_TS_ENDPOINT" cp /tmp/manifest.json "$P/manifest.json" || echo "transcripts: manifest upload FAILED (non-fatal)"
  echo "transcripts: uploaded → $P"
}
# homelab#560 (upload-always, exit-honest): preserve the ORIGINAL exit code across the trap. A
# plain `trap fn EXIT` hands the shell's final status to whatever fn's last command did, so a run
# that aborts before RUNPART (e.g. a PREP syntax error — the 2026-08-18 class) could surface a
# clean pod exit after a failed session. Capture $? FIRST, upload, then re-exit the captured code
# so the launcher's pod-exit read (the same contract, launcher leg) has a truthful number to
# propagate to the Argo workflow.
trap 'rc=$?; upload_transcripts; exit $rc' EXIT
SNIP
)
if ! printf '%s\n' "$UPLOADER" | bash -n /dev/stdin 2>/dev/null; then
  echo "FATAL: UPLOADER heredoc has a syntax error — review dispatch aborted before pod creation (homelab#1113)" >&2
  exit 1
fi

# The run tail: the harness's result JSON goes to a file (not the live stream), the upload runs (its
# log lines join the "preamble" the launcher passes through), and the result is cat'ed LAST so the
# launcher's "JSON = from the first ^{ line" parse stays intact. Exit code stays the harness's.
# REVIEW_HARNESS (the gateway's answer, claude everywhere else) picks the arm: claude writes its own
# result object; the codex arm (review_codex) keeps codex's JSONL event stream OFF the pod log (a
# `{` line there would end the launcher's preamble) and synthesizes a claude-shaped result object
# from it (codex_result_json), so every reader below and in the launcher stays harness-blind.
RUNPART=$(cat <<'SNIP'
set +e
# >>>REPLAY:reviewer-codex-result>>>
# codex_result_json <codex exec --json log> <codex rc> <model> → ONE line: the fields the readers of
# claude's `--output-format json` object take (subtype, is_error, result, num_turns, usage,
# total_cost_usd), from codex's event stream (codex-rs exec_events.rs: thread.started, turn.completed
# {usage}, turn.failed {error}, error, item.completed {item: {type: agent_message, text}}). The log
# also carries agent-codex's stderr lines — anything not a JSON object is skipped. usage maps to
# claude's split: codex's input_tokens INCLUDES cached_input_tokens, claude's excludes cache reads.
# num_turns counts completed items (messages, commands, tool calls) — codex exec runs ONE turn.
# total_cost_usd is null: codex computes no cost (a subscription rail). The raw sums ride codex_usage.
codex_result_json() {
  [ -r "${1:-}" ] && jq -cRn --argjson rc "${2:-1}" --arg model "${3:-}" '
    [inputs | fromjson? | objects | select(.type | type == "string")] as $ev
    | [$ev[] | select(.type == "turn.completed") | .usage // {}] as $u
    | ($u | map(.input_tokens // 0) | add // 0) as $in
    | ($u | map(.cached_input_tokens // 0) | add // 0) as $cached
    | ($u | map(.output_tokens // 0) | add // 0) as $out
    | ($u | map(.reasoning_output_tokens // 0) | add // 0) as $reason
    | [$ev[] | if .type == "turn.failed" then (.error.message // "turn failed")
               elif .type == "error" then (.message // "error") else empty end] as $fail
    | ([$ev[] | select(.type == "item.completed" and .item.type == "agent_message") | .item.text // ""] | last // "") as $msg
    | (($rc != 0) or ($fail | length > 0)) as $err
    | {type: "result", subtype: (if $err then "error_during_execution" else "success" end), is_error: $err,
       harness: "codex", model: $model,
       session_id: ([$ev[] | select(.type == "thread.started") | .thread_id] | first // null),
       result: (if $msg != "" then $msg else ($fail | join("; ")) end),
       num_turns: ([$ev[] | select(.type == "item.completed")] | length),
       total_cost_usd: null,
       usage: {input_tokens: ([$in - $cached, 0] | max), output_tokens: $out, cache_read_input_tokens: $cached},
       codex_usage: {input_tokens: $in, cached_input_tokens: $cached, output_tokens: $out, reasoning_output_tokens: $reason}}' \
    "$1" 2>/dev/null \
    || jq -cn --arg model "${3:-}" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "codex",
       model: $model, result: "codex run log unreadable", num_turns: 0, total_cost_usd: null, usage: {}}'
}
# <<<REPLAY:reviewer-codex-result<<<
# >>>REPLAY:reviewer-codex-invoke>>>
# review_codex — the codex arm. agent-codex (the image's seam, agent-runtime agent-base/agent-codex)
# renders $CODEX_HOME/config.toml from the pulled OPENAI_BASE_URL/CODEX_MODEL (+ CODEX_MCP_URL),
# runs `codex exec --json` in $WORKDIR and tees the stream to $RUN_LOG. codex has no
# --append-system-prompt-file: the rubric ($SYSFILE — the project rubric + lenses) is PREPENDED to
# the prompt. /code-review is a claude skill codex lacks: that one instruction is rewritten to the
# gh-API equivalent for this arm only (the claude prompt is untouched).
review_codex() {
  if ! command -v agent-codex >/dev/null 2>&1; then
    echo "FATAL: the gateway admitted this review on the codex rail, but agent-codex is not on PATH in this image — no review runs (bump AGENT_COORDINATOR_IMAGE)" >&2
    jq -cn --arg model "${MODEL:-}" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "codex",
       model: $model, result: "agent-codex not on PATH", num_turns: 0, total_cost_usd: null, usage: {}}' > /tmp/result.json
    return 127
  fi
  local p="$PROMPT" mcp="" pat rep rc
  pat='run /code-review to find correctness bugs and post them as inline PR comments'
  rep="read the whole diff (gh pr diff ${PR_NUMBER}) and the code around each change to find correctness bugs, and post each one as an inline PR comment (gh api repos/${REPO_SLUG}/pulls/${PR_NUMBER}/comments -f commit_id=\"\$(cat /tmp/reviewed-head)\" -f path=<file> -F line=<line> -f side=RIGHT -f body=<finding>)"
  case "$p" in *"$pat"*) p="${p//"$pat"/"$rep"}";; *) echo "WARN: codex arm — the /code-review instruction was not found in the prompt; it rides unrewritten" >&2;; esac
  if [ -s "${SYSFILE:-}" ]; then
    p="SYSTEM INSTRUCTIONS — the project review rubric and the attached lenses. Follow them as system-level rules for this whole session.

$(cat "$SYSFILE")

---

$p"
  fi
  [ -n "${MCP_FLAG:-}" ] && mcp="$(jq -r '.mcpServers["stack-mcp"].url // empty' /tmp/mcp-config.json 2>/dev/null)"
  rm -f /tmp/codex-run.jsonl
  echo "→ codex arm: agent-codex in $(git rev-parse --show-toplevel 2>/dev/null || echo /work/repo) (model ${MODEL:-?}${mcp:+; mcp $mcp})"
  # The JSONL stays in RUN_LOG; only agent-codex's non-JSON lines (its banner, codex's stderr) reach
  # the pod log. stdin is /dev/null: codex exec appends a piped stdin to the prompt.
  ( export WORKDIR="$(git rev-parse --show-toplevel 2>/dev/null || echo /work/repo)" RUN_LOG=/tmp/codex-run.jsonl
    [ -z "$mcp" ] || export CODEX_MCP_URL="$mcp"
    # allow_login_shell=false: codex runs the model's commands in a LOGIN shell by default
    # (codex-rs config `allow_login_shell`, default true @ rust-v0.175.0), and Debian's /etc/profile
    # re-assigns PATH for uid 1000 — which would drop /tmp/verdict-pin from the front and let
    # `gh pr review` file on whatever head exists at submit time (the homelab#3444 class). A non-login
    # shell inherits this process's PATH, shim first.
    # model_reasoning_effort=medium (operator, 2026-12-17): unset, the model's own advertised default
    # applies — the first codex review (#4656, gpt-6.1-sol) spent 76 reasoning tokens on 363k input.
    # Medium is the starting point; raise it from evidence (seat-review comparisons), per model.
    agent-codex -c allow_login_shell=false -c model_reasoning_effort=medium --dangerously-bypass-approvals-and-sandbox "$p" </dev/null | grep -v '^{'
    exit "${PIPESTATUS[0]}" )
  rc=$?
  codex_result_json /tmp/codex-run.jsonl "$rc" "${MODEL:-}" > /tmp/result.json
  return "$rc"
}
# <<<REPLAY:reviewer-codex-invoke<<<
# Go-served review: capture the input state snapshot BEFORE the review runs (homelab#424).
[ "${GO_SERVED:-0}" = "1" ] && record_review_state
if [ "${REVIEW_HARNESS:-claude}" = "codex" ]; then
  review_codex
  RC=$?
else
  claude -p "$PROMPT" --model "$MODEL" $RUBRIC_FLAG ${MCP_FLAG:-} --permission-mode "$PERM_MODE" --output-format json > /tmp/result.json
  RC=$?
fi
# >>>REPLAY:reviewer-exit-contract>>>
# EXIT CONTRACT (homelab#560): a session that ends with NO verdict, NO standing-aside comment, and
# NO agent/error label is a FAILURE — the 2026-08-18 outage class was a pod that died on a PREP
# syntax error (the #547 apostrophe), uploaded its transcript via the trap, and still reported
# Succeeded (the workflow container exits 0 because the launcher never propagated the pod's exit).
# After claude returns, re-read the PR's OWN review state and assert one of the three terminals
# exists with ${REVIEWER_LOGIN} at this head. Fail-CLOSED: an unreadable state is no-terminal (a
# GitHub blip reds one run; a silent green would mask the next outage). The three legitimate quiet
# exits — standing-aside posted / agent/error already present / opt-out skip before pod creation
# (which never reaches here) — stay exit 0: the assert is "one terminal exists", not "a verdict
# exists".
assert_review_terminal() {
  local state newest_commit newest_sha8 head_ts verdict aside error_label silent_dedup verdict_dropped
  [ -n "${REVIEWER_LOGIN:-}" ] || { echo "exit-contract: REVIEWER_LOGIN unset — cannot verify a terminal; failing closed" >&2; return 1; }
  state="$(gh pr view "${PR_NUMBER}" --repo "${REPO_SLUG}" --json reviews,comments,labels,commits,headRefOid 2>/dev/null)" || {
    echo "exit-contract: review-state re-read FAILED — cannot prove a terminal exists; failing closed" >&2; return 1; }
  # The newest NON-MERGE commit — the content this review was about; matches the STEP-0 aside
  # marker's head= field and review-reflex.sh's at-head filter. A MERGE is skipped by its GitHub
  # default message shape (homelab#560 round 2): the update-branch "Merge branch 'x'", the
  # agent-authored conflict-resolution "Merge remote-tracking branch 'origin/x' into y" (this
  # PR's own newest commit was exactly that — the old startswith("Merge branch ") filter resolved
  # newest_sha8 to the MERGE sha and hid a legitimately-posted aside), and "Merge pull request #N".
  # gh pr view --json commits does not expose .parents[], so the message-shape match is the
  # structural test available on this call (coordinator probe, round-2 dispatch).
  newest_commit="$(printf '%s' "$state" | jq -r '[.commits[]? | select(((.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "))) | not) | .committedDate] | max // ""' 2>/dev/null)" || newest_commit=""
  newest_sha8="$(printf '%s' "$state" | jq -r '[.commits[]? | select(((.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "))) | not)] | sort_by(.committedDate) | last | .oid // ""' 2>/dev/null | cut -c1-8)" || newest_sha8=""
  head_ts="${newest_commit:-0000-00-00T00:00:00Z}"
  # A BODY-EDIT RE-REVIEW (homelab#4679): the launcher's own-verdict gate re-opened this dispatch
  # on a PR body edited after our own CHANGES_REQUESTED, and that earlier verdict is still live at
  # this head. It is not this session's terminal: REVIEW_VERDICT_FLOOR (pod env, the body-edit
  # time; empty on every other dispatch) raises the floor, so only a verdict submitted after the
  # edit counts. A re-review that posts nothing is NO TERMINAL, never a green.
  if [ -n "${REVIEW_VERDICT_FLOOR:-}" ] && [ "${REVIEW_VERDICT_FLOOR}" \> "$head_ts" ]; then head_ts="$REVIEW_VERDICT_FLOOR"; fi
  # TERMINAL 1 — a LIVE (non-DISMISSED, APPROVED/CHANGES_REQUESTED) verdict from our identity
  # submitted at or after the newest non-merge commit (the STEP-0 self-guard's own filter).
  verdict="$(printf '%s' "$state" | jq -r --arg bot "$REVIEWER_LOGIN" --arg h "$head_ts" '
    [ .reviews[]? | select(.author.login == $bot and (.state == "APPROVED" or .state == "CHANGES_REQUESTED")) | select(.submittedAt >= $h) ] | length' 2>/dev/null)" || verdict=""
  # TERMINAL 2 — a standing-aside comment from our identity carrying the machine marker at THIS
  # content head (head=<sha8>): `pre` may vary; the head field is what makes it this head's aside.
  # Under REVIEW_VERDICT_FLOOR (a body-edit re-review) an aside counts only when created at or
  # after the floor: an aside from before the edit belongs to an earlier session and is no terminal of this one.
  aside="$(printf '%s' "$state" | jq -r --arg bot "$REVIEWER_LOGIN" --arg h "${newest_sha8:-}" --arg f "${REVIEW_VERDICT_FLOOR:-}" '
    [ .comments[]? | select(.author.login == $bot and (.body | contains("<!-- standing-aside head="))) | select(.body | contains("head=" + $h)) | select($f == "" or (.createdAt // "") >= $f) ] | length' 2>/dev/null)" || aside=""
  # TERMINAL 3 — an agent/error label already present: someone tripped the breaker before us, and
  # the silent stop IS the terminal (the STEP-0 GENUINE-ANOMALY branch).
  error_label="$(printf '%s' "$state" | jq -r '[ .labels[]? | select(.name == "agent/error") ] | length' 2>/dev/null)" || error_label=""
  # TERMINAL 4 — a silent dedup record from this session indicating an idempotent aside was
  # silently reused rather than posting a new comment (homelab#1438). This makes the consumed
  # dispatch visible instead of invisible in the exit contract.
  silent_dedup="0"
  [ -f "${SILENT_DEDUP_RECORD:-${TMPDIR:-/tmp}/silent_dedup_record.$$}" ] && silent_dedup="1"
  # TERMINAL 5 — the verdict pin dropped this session's verdict because the PR's content moved
  # past the reviewed head (homelab#3444, the reviewer-verdict-pin shim): the session did its job,
  # no verdict is the correct record, and the level-triggered review path re-dispatches on the new
  # head. Never rings the specs doorbell — nothing changed for the specs gate.
  verdict_dropped="0"
  [ -s "${VP_DROP_RECORD:-/tmp/verdict-dropped}" ] && verdict_dropped="1"
  if [ "${verdict:-0}" -gt 0 ]; then
    echo "exit-contract: terminal OK — live ${REVIEWER_LOGIN} verdict at this head"
    RING_SPECS=1   # the one terminal that changes the specs gate's premise (its doorbell, below)
    return 0
  fi
  # TERMINAL 4 is tested BEFORE the standing-aside terminal: the #1438 scenario has an aside at the
  # content commit BY CONSTRUCTION (that is the bug being made visible), so an aside-first order
  # made this terminal unreachable — a record written by THIS session is the more specific fact.
  if [ "${silent_dedup}" = "1" ]; then
    echo "exit-contract: terminal OK — ${REVIEWER_LOGIN} silent-dedup-aside recorded (idempotent aside reused, homelab#1438)"
    return 0
  fi
  if [ "${verdict_dropped}" = "1" ]; then
    echo "exit-contract: terminal OK — verdict dropped by the verdict pin ($(cat "${VP_DROP_RECORD:-/tmp/verdict-dropped}")); the new head gets its own review"
    return 0
  fi
  if [ "${aside:-0}" -gt 0 ]; then
    echo "exit-contract: terminal OK — ${REVIEWER_LOGIN} standing-aside at this head"
    return 0
  fi
  if [ "${error_label:-0}" -gt 0 ]; then
    echo "exit-contract: terminal OK — agent/error already present (breaker tripped; silent stop is the terminal)"
    return 0
  fi
  echo "exit-contract: NO TERMINAL — no ${REVIEWER_LOGIN} verdict, no standing-aside, no agent/error, no silent-dedup at head ${newest_sha8:-unknown} (verdict=$verdict aside=$aside error=$error_label silent_dedup=$silent_dedup); a green here would mask a dead review plane" >&2
  return 1
}
TERMINAL_OK=0; RING_SPECS=0
if assert_review_terminal; then TERMINAL_OK=1; fi
# Exit policy: a terminal exists → 0 (even if claude crashed right after posting it — the review
# landed and its record is on the PR); claude failed with no terminal → claude's own RC (honest);
# claude "succeeded" with no terminal → 10, the silent-green class this contract exists to kill.
if [ "${TERMINAL_OK:-0}" = "1" ]; then FINAL=0
elif [ "${RC:-0}" -ne 0 ]; then FINAL="${RC:-1}"
else FINAL=10; fi
# The specs reviewer's doorbell (agent-loop EventSource /specs-review → the `specs-review` Sensor,
# specs-review-argo.yaml): its dispatch premise is THIS identity's live verdict, so on that
# terminal — and only that one; an aside or an agent/error moves nothing for the specs gate — the
# second approval follows in seconds instead of on the */5 cron (operator, 2026-10-27). Best
# effort, never a FINAL change: a missed ring is the cron's case (the doorbell doctrine,
# coordinate-argo.yaml). Inside the replayed block on purpose: the fixture pins WHICH terminal rings
# (bridge.sh shadows curl the way it shadows gh).
if [ "${RING_SPECS:-0}" = "1" ]; then
  _bell="${AGENT_LOOP_WEBHOOK:-http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000}/specs-review"
  if curl -fsS --max-time 5 -X POST -H 'Content-Type: application/json' \
       -d "{\"repo\":\"${REPO_SLUG##*/}\",\"number\":${PR_NUMBER}}" "$_bell" >/dev/null 2>&1; then
    echo "specs-review doorbell rung for ${REPO_SLUG}#${PR_NUMBER}"
  else
    echo "specs-review doorbell NOT rung (${_bell} unreachable) — the */5 cron picks it up"
  fi
fi
# <<<REPLAY:reviewer-exit-contract<<<
echo "$FINAL" > /tmp/rc
trap - EXIT
upload_transcripts
cat /tmp/result.json
exit "$FINAL"
SNIP
)
if ! printf '%s\n' "$RUNPART" | bash -n /dev/stdin 2>/dev/null; then
  echo "FATAL: RUNPART heredoc has a syntax error — review dispatch aborted before pod creation (homelab#1113)" >&2
  exit 1
fi
# Combined syntax guard: verify the full assembled pod script parses before spawning a pod.
# This catches cross-part issues (e.g. a function defined in UPLOADER called in RUNPART that
# would be syntactically valid in isolation but malformed in combination).
_COMBINED="$(printf '%s\n%s\n%s\n%s' "$UPLOADER" "$PREP" "$TOUCHESPART" "$RUNPART")"
if ! printf '%s\n' "$_COMBINED" | bash -n /dev/stdin 2>/dev/null; then
  echo "FATAL: combined pod script has a syntax error — review dispatch aborted before pod creation (homelab#1113)" >&2
  exit 1
fi
# FU-270: a gateway-admitted review's FIRST step is the in-pod env pull (GW_PULL_PRELUDE, empty on
# the old-proxy path) — ahead of the transcript trap: a failed pull exits 97 before claude starts.
ARGS="[\"bash\",\"-lc\",$(printf '%s%s\n%s\n%s\n%s' "${GW_PULL_PRELUDE:-}" "$UPLOADER" "$PREP" "$TOUCHESPART" "$RUNPART" | jq -Rs .)]"

# >>>REPLAY:reviewer-go-failover-gate>>>
# FU-088(a): defer while the subscription is 429-latched (covers the Sensor path too, which
# dispatches this script directly without the reflex tick's guard). Level-triggered upstream —
# the backstop tick re-picks this PR once the latch clears, so a skip loses nothing.
# FAIL-OVER LADDER (homelab#424, ADR-096 shadow): when the subscription is latched, probe the Go rail
# (/opencode-limit). If Go is available (limited=false), serve the review from the Go rail
# instead of deferring. An explicit --model always wins — the failover only kicks in when
# the operator didn't pin a model.
# The /route consult above may have already resolved the model (authoritative mode). In that case
# only the deferral arm applies. In shadow/off/unreachable mode the routed verdict did NOT replace
# the model, so the legacy ladder remains the dispatch's only capacity gate — identical to the
# pattern agent-session.sh uses downstream of a shadow consult.
if [ -n "${_router_defer:-}" ]; then
  echo "→ review of ${PROJECT}#${PR} deferred — ${_rwhy:-router deferral}"
  exit 0
elif [ -z "${_router_adopted:-}" ]; then
  # shadow/off, or the router was unreachable/declined: the routed verdict did NOT replace the
  # model, so this dispatch's ONLY capacity gate is the legacy ladder — exactly as agent-session.sh
  # keeps its static chain + FU-088 gates intact downstream of the consult in shadow mode.
  if ! bash "$HERE/subscription-latch.sh"; then
    # Subscription is latched — probe the Go rail before deferring.
    # Reuse the same proxy base URL that subscription-latch.sh uses (AGENT_EGRESS_PROXY env).
    PROXY="${AGENT_EGRESS_PROXY:-http://openrouter-proxy.agent-egress.svc.cluster.local:8080}"
    go_reply="$(curl -fsS --max-time 5 "$PROXY/opencode-limit" 2>/dev/null)" || go_reply=""
    go_limited="true"
    if [ -n "$go_reply" ]; then
      go_limited="$(printf '%s' "$go_reply" | jq -r '.limited // false' 2>/dev/null)" || go_limited="true"
    fi
    if [ "$go_limited" = "false" ]; then
      # Go rail is available — use it for this review (only when no explicit --model was passed).
      if [ -z "${MODEL_SET_EXPLICIT:-}" ]; then
        # 2026-09-17: qwen3.5-plus is DEAD — the vendor still lists it in /v1/models but every
        # call returns `400 … Model is unavailable` (3/3 probes), and it left the published
        # pricing table. Its listing is not a liveness signal. The replacement is its own lane's
        # successor, qwen3.7-plus: tool_use round-trip probed the same day (4.3s,
        # thinking+tool_use), $0.40/$1.60/cR $0.04 and a **$60/mo** pool — where the first pick
        # (qwen3.8-max, also tool-verified) carried only $15, i.e. ~22 rounds at the measured ≈$1
        # draw. Failover duty wants POOL, not tier: a max-tier reviewer that runs out mid-latch
        # reviews nothing. qwen3.6-plus is the same pool at a higher output price (0.50/3.00).
        MODEL="opencode-go/qwen3.7-plus"
        GO_SERVED=1
        echo "→ Anthropic latched — serving review of ${PROJECT}#${PR} from the Go rail (opencode-go/qwen3.7-plus)"
      else
        echo "→ review of ${PROJECT}#${PR} deferred — subscription rate-limited (explicit --model=${MODEL} pinned, cannot failover to Go)"
        exit 0
      fi
    else
      echo "→ review of ${PROJECT}#${PR} deferred — subscription rate-limited (FU-088 latch)"
      exit 0
    fi
  fi
fi
# <<<REPLAY:reviewer-go-failover-gate<<<

# FU-092 atomic gate (the worker pattern): a TERMINAL same-key holder is reaped — the dispatch
# predicate (reflex/Sensor: bot_review_at_head=none) already guarantees this head has no verdict
# — or only an own CHANGES_REQUESTED the PR body was edited after (the body-edit re-review,
# homelab#4679) — so the dead pod is a failed/refused attempt whose record lives in GitHub. A LIVE holder refuses
# — that IS the double-dispatch this key exists to kill. `create` (never `apply` — apply silently
# ADOPTS an existing pod and the idempotency story dies) is the test-and-set.
EXISTING_PHASE="$("$KUBECTL" $KUBE -n "$NS" get pod "$POD" -o jsonpath='{.status.phase}' 2>/dev/null || true)"
case "$EXISTING_PHASE" in
  Succeeded|Failed)
    echo "→ reaping terminal same-key reviewer pod ${POD} (${EXISTING_PHASE}) before re-dispatch"
    "$KUBECTL" $KUBE -n "$NS" delete pod "$POD" --ignore-not-found >/dev/null 2>&1 || true;;
  "") :;;
  *)
    echo "REVIEW REFUSED: pod ${POD} already ${EXISTING_PHASE} — this (pr, head) is under review (FU-092 key)." >&2
    exit 3;;
esac
# >>>REPLAY:reviewer-rail-label>>>
# A review served from the Go rail draws the OPENCODE windows, not the Anthropic subscription —
# so it must not carry the FU-088 semaphore's label (that selector counts Anthropic slots) and
# must carry the rail label the Go semaphore counts (OPENCODE_MAX_RUNNING). The worker launcher
# has decided this since 2026-08-17 (agent-session.sh, the `opencode-go/*` case); the reviewer's
# pod template hardcoded the subscription label, so every Go-rail failover ride took an Anthropic
# slot it could not use and was invisible to the Go bound. Found live 2026-09-17 on the two
# qwen3.7-plus reviews: both labelled subscription-session=claude, neither labelled rail.
# The inversion is what makes it worth a guard: failover fires precisely BECAUSE the Anthropic
# window is latched, so the rides routing around it were consuming the slots they were meant to
# free — five of them would have blocked subscription dispatch outright.
# A gateway-admitted review (GW_SESSIONS): GW_MODEL keeps the rail prefix the stripped invocation
# MODEL lost. Never GW_MODEL alone — a refused admission (the old-proxy fallback) leaves it set.
_label_model="${MODEL:-}"; [ -z "${GW_SESSIONS:-}" ] || _label_model="${GW_MODEL:-}"
case "$_label_model" in
  opencode-go/*) REVIEW_RAIL_LABEL=', "homelab.teststuff.net/rail": opencode-go';;
  # A codex-rail ride draws the ChatGPT subscription, never the Anthropic one: no FU-088 semaphore
  # label, the rail label instead (the gateway holds the codex rail's own slot count).
  codex/*)       REVIEW_RAIL_LABEL=', "homelab.teststuff.net/rail": codex';;
  *)             REVIEW_RAIL_LABEL=', "homelab.teststuff.net/subscription-session": claude';;
esac
# <<<REPLAY:reviewer-rail-label<<<
# The create's stderr is captured so a refusal can name its cause: a Forbidden is RBAC (this SA cannot
# write the namespace it was pointed at), not a lost race or a bad manifest.
CREATE_ERR="$(mktemp)"
# >>>REPLAY:reviewer-create-refusal>>>
create_refusal() {
  cat "$CREATE_ERR" >&2
  if grep -q 'Forbidden' "$CREATE_ERR"; then
    echo "REVIEW REFUSED (atomic): create of ${POD} in ns ${NS} is Forbidden — this SA cannot create pods there. The flagless default ns agent-coordinator is the legacy single-tenant one; a per-stack coordinator passes --loop-ns <stack>-agents." >&2
  else
    echo "REVIEW REFUSED (atomic): create of ${POD} failed — a racing dispatcher won the (pr, head) key, or the manifest is invalid (see kubectl error above)." >&2
  fi
  rm -f "$CREATE_ERR"; exit 3
}
# <<<REPLAY:reviewer-create-refusal<<<
# The ride's start, for the gateway-outcome block's "this ride posted nothing" read (GitHub's own
# timestamps are UTC ISO-8601, so the comparison is a string one).
REVIEW_RIDE_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
cat <<EOF | "$KUBECTL" $KUBE -n "$NS" create -f - 2>"$CREATE_ERR" || create_refusal
apiVersion: v1
kind: Pod
metadata:
  name: ${POD}
  labels: { app: agent-reviewer, project: ${PROJECT}, pr: "${PR}"${REVIEW_RAIL_LABEL}${REVIEW_GW_LABEL:-} }
spec:
  serviceAccountName: ${POD_SA}
  restartPolicy: Never
  terminationGracePeriodSeconds: 5
  containers:
    - name: reviewer
      image: ${IMAGE}
      args: ${ARGS}
      env:
        - name: HOME
          value: "/home/node"
        # Run context consumed by the in-pod RUNPART (claude flags + the transcript manifest).
        - name: PROJECT
          value: "${PROJECT}"
        - name: PR_NUMBER
          value: "${PR}"
        - name: REPO_SLUG
          value: "${REPO_SLUG}"
        - name: REVIEW_ROUND
          value: "${ROUND}"
        - name: MODEL
          value: "${MODEL}"
        - name: RUBRIC
          value: "${RUBRIC}"
        - name: GO_SERVED
          value: "${GO_SERVED:-0}"
        - name: REVIEW_HARNESS
          value: "${REVIEW_HARNESS:-claude}"
        - name: PERM_MODE
          value: "${PERM_MODE}"
        # homelab#560: the pod's exit contract asserts on its OWN review-bot identity — re-reading
        # the PR's reviews/comments/labels and matching reviews[].author.login / aside marker
        # against this literal (same value the prompt's STEP-0 is injected with; no [bot] suffix).
        - name: REVIEWER_LOGIN
          value: "${REVIEWER_LOGIN}"
        # homelab#4679: set only on a body-edit re-review (the own-verdict gate printed its
        # re-review line) — the time of the PR-body edit that re-opened the round. The exit
        # contract counts a verdict as this session's terminal only when submitted at or after it.
        - name: REVIEW_VERDICT_FLOOR
          value: "${REVIEW_VERDICT_FLOOR:-}"
        # A0 standard rail: OTLP metrics+logs → the in-cluster collector (Loki/Prometheus).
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
          # stack derived from the claims mirror (2026-08-08): the reviewer was the ONE role
          # without it — USD 103.74 of 7d subscription-equiv sat unattributable as stack="" on
          # the cost dashboard until the label audit caught it.
          # ⚠ NO DOLLAR-PREFIXED NUMBERS in this heredoc: it EXPANDS, so "\$103.74" parsed as
          # positional \${1}03.74 and, under set -u, killed EVERY reviewer dispatch at the pod
          # create from c377da9 (2026-08-08 ~19:00Z) until 2026-08-09 00:30Z — oracle PR#234/#235
          # sat unreviewed ~2h. The apostrophe-outage class: prose inside executing code.
          value: "service.name=claude-code,role=reviewer,stack=${STACK_LABEL:-none},project=${PROJECT},pr=${PR}"
        # §A1 transcript capture: write-only key for the agent-transcripts bucket (same-ns Secret,
        # written by the Crossplane Workspace). optional:true → reviews run before it exists.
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
        # Subscription auth rides the ADR-087 ref rail (FU-066d) — the reviewer checks out
        # LLM-authored PR code, so it of all roles must not hold the raw ~1y token. The pod carries
        # only the opaque ref; the proxy resolves + injects (token + oauth beta). Do NOT also set
        # ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN — they take auth precedence over this path.
        # FU-270: a gateway-admitted review carries the pull URL + env key names instead (the
        # reviewer-gateway-admit block) and pulls its LLM env in-pod — no ref, no token.
${REVIEW_LLM_ENV}
        # gh clone / pr checkout / pr review: the REVIEW-BOT App token (distinct identity from the PR
        # author, or Approve self-rejects). Env is the frozen fallback; the image's gh-wrapper prefers
        # the LIVE token file (ESO re-mints it ~hourly).
        - name: GH_TOKEN
          valueFrom:
            secretKeyRef: { name: ${REVIEWER_GIT}, key: GH_TOKEN, optional: true }
        - name: GH_TOKEN_FILE
          value: "/var/run/reviewer-git/GH_TOKEN"
      volumeMounts:
        - { name: reviewer-git, mountPath: /var/run/reviewer-git, readOnly: true }${GW_TOKEN_MOUNT:-}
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
  volumes:
    - name: reviewer-git
      secret: { secretName: ${REVIEWER_GIT}, optional: true }${GW_TOKEN_VOLUME:-}
EOF
rm -f "$CREATE_ERR"

echo "→ waiting for ${POD} (clone + checkout + review)…"
"$KUBECTL" $KUBE -n "$NS" wait --for=condition=Ready pod/"${POD}" --timeout=120s || true
# `claude -p --output-format json` is silent until it finishes, then prints ONE result object (not the
# turn-by-turn transcript — use --output-format json, NOT stream-json/--verbose, which would stream every
# tool call). `logs -f` blocks until the container exits, so we capture the whole run: pass the pre-claude
# preamble (clone/checkout/banner) through, then reduce claude's JSON to a single usage/cost line + the
# verdict text. A caller that ingests this (the coordinator) gets a couple of lines, not the full run, and
# we record exact tokens+cost — Claude Code computes total_cost_usd itself (subscription-equivalent).
raw=$("$KUBECTL" $KUBE -n "$NS" logs -f "${POD}" 2>/dev/null || true)
printf '%s\n' "$raw" | awk '/^\{/{exit} NF'                       # preamble before claude's JSON
json=$(printf '%s\n' "$raw" | awk '/^\{/{f=1} f')                 # claude's JSON result (from first {)
if [ -n "$json" ]; then
  printf '%s' "$json" | jq -r '"→ reviewer \(.subtype // "done"): in=\(.usage.input_tokens // 0) out=\(.usage.output_tokens // 0) cache_read=\(.usage.cache_read_input_tokens // 0) turns=\(.num_turns // 0) cost=$\(.total_cost_usd // 0)", (.result // "")' 2>/dev/null \
    || printf '%s\n' "$json"
else
  echo "  (no JSON result — reviewer likely errored; kubectl --kubeconfig tofu/kubeconfig -n ${NS} logs ${POD})"
fi
echo "→ review submitted on ${REPO_SLUG}#${PR}. verdict:"
_verdict="$(gh pr view "${PR}" --repo "${REPO_SLUG}" --json reviewDecision -q .reviewDecision 2>/dev/null || true)"
echo "    reviewDecision=${_verdict:-unknown}"
echo "  (APPROVED + CI green ⇒ auto-merge completes the PR; CHANGES_REQUESTED ⇒ back to the worker.)"
echo "  remove the pod:  kubectl --kubeconfig tofu/kubeconfig -n ${NS} delete pod ${POD}"
# ── EXIT CONTRACT (homelab#560), launcher leg ───────────────────────────────────────────────────
# `logs -f` above returned only after the reviewer container terminated, so the pod's terminated
# exitCode IS the honest verdict on the run — and the workflow container exits with THIS script's
# code, which is what Argo reads as Succeeded/Failed. Before this, every pod — including the
# 2026-08-18 apostrophe aborts, whose transcripts uploaded and whose exit was swallowed by the
# `logs -f ... || true` above — reported Succeeded. Propagate the pod's code: a session that died
# on prep, or produced no terminal (the pod-side exit-contract assert), must red the workflow so
# argo_workflows_* metrics and the UI carry it.
_pod_rc="$("$KUBECTL" $KUBE -n "$NS" get pod "$POD" -o jsonpath='{.status.containerStatuses[0].state.terminated.exitCode}' 2>/dev/null || true)"
_pod_phase="$("$KUBECTL" $KUBE -n "$NS" get pod "$POD" -o jsonpath='{.status.phase}' 2>/dev/null || true)"
case "${_pod_phase:-}" in
  Succeeded) _pod_rc=0;;
  Failed)    [ -n "${_pod_rc:-}" ] || _pod_rc=1;;
  *)
    echo "WARN: cannot confirm ${POD} terminal state (phase=${_pod_phase:-unknown}) — failing closed" >&2
    [ -n "${_pod_rc:-}" ] || _pod_rc=1;;
esac
echo "→ pod exit code: ${_pod_rc}"
# >>>REPLAY:reviewer-gateway-outcome>>>
# FU-270 — the failure-ownership contract (gateway/specs/endpoints/sessions.md GW-SESSIONS-OUTCOME +
# GW-SESSIONS-RETRY's consumer side), in specs-reviewer-session.sh's shape (outcome_class /
# gw_outcome / the attempt loop), read off THIS launcher's evidence: the pod's terminal phase, its
# exit code and the pod-side exit contract's line (reviewer-exit-contract). The class, in the
# gateway's one vocabulary (sessions.schema.json outcome.class):
#   • exit 0 = a terminal exists → `clean`, the terminal as `subclass`: a verdict (APPROVE and
#     CHANGES_REQUESTED alike — rounds are not strikes) and every deliberate stop (a standing aside,
#     a reused aside, a pin-dropped verdict, the agent/error breaker): the reviewer DECIDED, the
#     cell did not fail (agent-session.sh's worker-stop-report precedent);
#   • exit 10 = claude ended clean with no terminal → `no-verdict`;
#   • any other exit → `harness-death`, its rc as `subclass` (the specs reviewer's rule);
#   • NO report when the end is not the ride's to answer for: a pod not confirmed terminal, exit 97
#     (the in-pod env pull failed — the harness never started), or an exit contract that could not
#     read the PR (the ride may well have posted; a GitHub blip is no verdict on the model).
# Reported BEFORE the release; a failed report is a WARN, never fatal (no strike counted, no retry).
# On a counted strike the launcher re-enters itself with the SAME argv (same --round: an infra
# failure consumes no round) and AGENT_GATEWAY_ATTEMPT + 1 — at most REVIEW_AUTO_ATTEMPTS automatic
# re-admissions, and only when BOTH hold:
#   • the failed ride POSTED NOTHING — no review and no comment by REVIEWER_LOGIN since the ride
#     started, no agent/error label: a re-admission never posts a second verdict or re-posts
#     findings (the next pod's STEP-0 self-guard is the second belt). An unreadable PR = posted.
#   • a whole pass still fits the workflow's activeDeadlineSeconds (1800 s on both platform review
#     paths, the review-<stack> cron and the review-perstack Sensor): elapsed since the workflow pod
#     started (several reviews share one reflex tick) + REVIEW_PASS_S ≤ REVIEW_BUDGET_S. A deadline
#     kill skips the EXIT trap, and the session would hold its rail slot until the gateway reaps it.
REVIEW_AUTO_ATTEMPTS="${REVIEW_AUTO_ATTEMPTS:-2}"
REVIEW_BUDGET_S="${REVIEW_BUDGET_S:-1740}"   # < the 1800 s activeDeadlineSeconds
REVIEW_PASS_S="${REVIEW_PASS_S:-900}"        # one reviewer ride, generously (a review runs ~4–8 min; the pod has no cap)
# review_outcome_class <pod phase> <pod exit code> <pod log> → "<class> <subclass>", or nothing (no report)
review_outcome_class() {
  case "$1" in Succeeded|Failed) ;; *) return 0;; esac
  case "$2" in
    0)
      case "$3" in
        *"exit-contract: terminal OK — live "*)            echo "clean verdict";;
        *"exit-contract: terminal OK"*"silent-dedup-aside"*) echo "clean aside-reused";;
        *"exit-contract: terminal OK — verdict dropped"*)  echo "clean verdict-dropped";;
        *"exit-contract: terminal OK"*"standing-aside"*)    echo "clean standing-aside";;
        *"exit-contract: terminal OK — agent/error"*)      echo "clean agent-error";;
        *)                                                  echo "clean terminal";;
      esac;;
    97) return 0;;
    *)
      case "$3" in *"exit-contract: review-state re-read FAILED"*|*"exit-contract: REVIEWER_LOGIN unset"*) return 0;; esac
      if [ "$2" = 10 ]; then echo "no-verdict rc=10"; else echo "harness-death rc=$2"; fi;;
  esac
}
if [ -n "${GW_SESSIONS:-}" ] && [ -n "${GW_SESSION_ID:-}" ]; then
  GW_OUTCOME=""; GW_OUTCOME_SUB=""; GW_STRUCK=""
  read -r GW_OUTCOME GW_OUTCOME_SUB <<< "$(review_outcome_class "${_pod_phase:-}" "${_pod_rc}" "${raw:-}")" || true
  if [ -n "$GW_OUTCOME" ]; then
    _gw_ores="$(curl -fsS --max-time 10 -H 'Content-Type: application/json' -H @<(gw_auth_header) -X POST \
        "${GW_URL}/sessions/${GW_SESSION_ID}/outcome" \
        -d "$(jq -nc --arg c "$GW_OUTCOME" --arg s "$GW_OUTCOME_SUB" '{class: $c} + (if $s != "" then {subclass: $s} else {} end)')" 2>/dev/null)" \
      && GW_STRUCK="$(printf '%s' "$_gw_ores" | jq -r '.strike.class // empty' 2>/dev/null || true)" \
      && echo "→ gateway(sessions): outcome ${GW_OUTCOME} (${GW_OUTCOME_SUB}) reported for ${GW_SESSION_ID} (attempt ${AGENT_GATEWAY_ATTEMPT:-1})${GW_STRUCK:+ — strike ${GW_STRUCK} counted}" \
      || echo "WARN gateway(sessions): outcome ${GW_OUTCOME} for ${GW_SESSION_ID} NOT reported — no strike counted from this ride" >&2
  else
    echo "→ gateway(sessions): no outcome reported for ${GW_SESSION_ID} (pod ${_pod_phase:-unknown}, exit ${_pod_rc}) — this end is no verdict on the ride"
  fi
  gw_release
  if [ -n "$GW_STRUCK" ]; then
    _gw_attempt="${AGENT_GATEWAY_ATTEMPT:-1}"; _gw_why=""
    if [ "$_gw_attempt" -gt "$REVIEW_AUTO_ATTEMPTS" ]; then
      _gw_why="cap ${REVIEW_AUTO_ATTEMPTS} reached"
    else
      if [ -z "${REVIEW_T0:-}" ]; then
        # the workflow pod's start (in a pod, HOSTNAME is its name; kubectl defaults to its ns);
        # elsewhere (a hand run) this launcher's own start
        _gw_st=""
        # shellcheck disable=SC2086  # $KUBE is deliberately unquoted: empty must expand to no argument
        [ -z "${HOSTNAME:-}" ] || _gw_st="$("$KUBECTL" $KUBE get pod "$HOSTNAME" -o jsonpath='{.status.startTime}' 2>/dev/null || true)"
        [ -z "$_gw_st" ] || REVIEW_T0="$(date -u -d "$_gw_st" +%s 2>/dev/null || true)"
        [ -n "${REVIEW_T0:-}" ] || REVIEW_T0="$(( $(date -u +%s) - SECONDS ))"
      fi
      if [ $(( $(date -u +%s) - REVIEW_T0 + REVIEW_PASS_S )) -gt "$REVIEW_BUDGET_S" ]; then
        _gw_why="a whole ${REVIEW_PASS_S}s pass no longer fits the ${REVIEW_BUDGET_S}s budget"
      else
        _gw_posted="$(gh pr view "$PR" --repo "$REPO_SLUG" --json reviews,comments,labels 2>/dev/null \
          | jq -r --arg bot "$REVIEWER_LOGIN" --arg t "${REVIEW_RIDE_AT:-}" '
              ([.reviews[]? | select(.author.login == $bot and (.submittedAt // "") >= $t)] | length)
              + ([.comments[]? | select(.author.login == $bot and (.createdAt // "") >= $t)] | length)
              + ([.labels[]? | select(.name == "agent/error")] | length)' 2>/dev/null || true)"
        case "$_gw_posted" in
          0) ;;
          ''|*[!0-9]*) _gw_why="the PR's posts are unreadable — a re-admission could post a second verdict";;
          *) _gw_why="this ride posted on the PR (${_gw_posted}) — a re-admission never posts twice";;
        esac
      fi
    fi
    if [ -z "$_gw_why" ]; then
      echo "→ gateway(sessions): strike ${GW_STRUCK} — re-admitting review round ${ROUND} at attempt $(( _gw_attempt + 1 )) (the gateway excludes the struck cell; this ride posted nothing)"
      export REVIEW_T0
      _gw_rc=0
      AGENT_GATEWAY_ATTEMPT="$(( _gw_attempt + 1 ))" bash "$0" "${ORIG_ARGS[@]}" || _gw_rc=$?
      exit "$_gw_rc"
    fi
    echo "→ gateway(sessions): strike ${GW_STRUCK} at attempt ${_gw_attempt} — no automatic re-admission (${_gw_why}); the level-triggered review path re-dispatches"
  fi
fi
# <<<REPLAY:reviewer-gateway-outcome<<<
if [ "${_pod_rc}" = "0" ]; then
  # FU-085: a verdict is scan-actionable (CHANGES_REQUESTED → round N+1 is the coordinator's move) —
  # ring the doorbell instead of waiting out the */10 cron. Cheap over-approximation: ring on every
  # verdict, the scan re-applies the full predicate. Fail-open off-cluster.
  # homelab#560: gated on a successful run. A failed/terminal-less session rings NOTHING — the red
  # workflow IS the signal, and the level-triggered backstops re-pick at their natural cadence; a
  # ring→fail→ring loop on a persistent failure is its own anomaly signal, not an accelerator.
  # FU-080 doorbell routing: carry {stack,loop_ns} for a GRADUATED stack so the coordinator Sensor's
  # per-stack trigger inlines into <loop_ns>; else plain {repo}. Best-effort (miss → */10 cron covers).
  _grad="$(jq -r --arg r "$PROJECT" '.stacks[]|select((.graduated // false)==true)|select([.repos[]]|index($r))|.name' "${HERE}/stacks.json" 2>/dev/null | head -1)"
  # FU-085 compound: a CHANGES_REQUESTED verdict IS item-shaped — carry the unit so the Sensor's
  # workflow runs the scan's fast-path (scoped re-validation + dispatch) instead of a full sweep.
  # Computed HERE in script code (never the LLM); any other verdict rings the plain doorbell and
  # the full scan/cron decide. The fast-path re-validates, so a stale unit costs a few gh calls.
  _unit=""
  [ "${_verdict:-}" = "CHANGES_REQUESTED" ] && _unit=",\"unit\":\"changes-requested|${PROJECT}|pr-${PR}\""
  if [ -n "$_grad" ] && [ "$_grad" != "null" ]; then
    _door="{\"repo\":\"${PROJECT}\",\"stack\":\"${_grad}\",\"loop_ns\":\"${_grad}-agents\"${_unit}}"
  else
    _door="{\"repo\":\"${PROJECT}\"${_unit}}"
  fi
  curl -m 5 -s -X POST -H "Content-Type: application/json" -d "$_door" \
    "${AGENT_LOOP_WEBHOOK:-http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000}/coordinate" \
    >/dev/null 2>&1 && echo "→ coordinator doorbell rung (/coordinate ${_door})" || true
fi
exit "${_pod_rc}"
