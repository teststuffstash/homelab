# Agent observability & the retro loop — see every session, improve the process from evidence

**This doc owns seeing what the agents did, and improving the process from that evidence** —
session capture, the durable store and browser, the facts ledger, and the retro loop.

**Where the machinery lives:** OTLP collector (`argocd/resources/otel-collector/`), the
`agent-transcripts` bucket (`agents/coordinator/garage-workspace.yaml`), three capture hooks
(worker `agent-finalize` + reviewer/coordinator launcher traps + the nightly `transcripts-sync`
CronJob), the viewer (`transcripts.local.teststuff.net`,
`agents/coordinator/transcripts-viewer.yaml`), the exit_status/error_class classifier +
pushgateway `agent_run_*` metrics + dashboards, and the `ledger-reflex` Argo CronWorkflow
(30-min cadence, `agents/coordinator/reflexes-argo.yaml`). The retro session itself is a
CronWorkflow that self-fires Mondays 05:00 UTC (unsuspended 2026-08-03; first END-TO-END run
2026-08-11 — see Part B). Companion to
[`workflow.md`](workflow.md) (control flow) and
[`../../agents/README.md`](../../agents/README.md) (launcher + stats).

Two needs, one substrate:

1. **Visibility** — browse any session (coordinator, reviewer, worker) per task, human GUI + LLM
   access, without hunting through three storage systems.
2. **Self-improvement** — what has been done by hand (reading transcripts where an agent got stuck
   or burned tokens, then editing recipes/briefs — e.g. fix.yaml's "read the issue FIRST" and the
   coordinator's "learned live on #18" notes) becomes a scheduled, evidence-based loop that
   *proposes* process changes through the existing human gates.

## Persistence per role (the 2026-07-08 gap table, current since §A1 shipped)

| Role | Transcript today | Survives pod? |
|---|---|---|
| coordinator | Claude Code JSONL on the `coordinator-transcripts` RWX PVC, mirrored to `agent-transcripts` by the exit trap + nightly sync (§A1) | **yes** (PVC + bucket) — 2026-07-08: PVC only |
| worker (goose/opencode/claude) | `run.log` + the harness session store, uploaded by `agent-finalize` (§A1) | **yes** (bucket) — 2026-07-08: **no**, Loki kept stdout only |
| reviewer | result JSON + `~/.claude/projects`, uploaded by the `reviewer-session.sh` trap (§A1) | **yes** (bucket) — 2026-07-08: **no** |
| responder (2026-09-17) | per firing alert: `alert.json` + `triage.log` + the `*.jsonl` + an A1 manifest + a typed `finding.json`, under `homelab/alert-<fp>/responder-r1-<ts>/` (FU-210 / FU-231, `agents/coordinator/responder-argo.yaml`) | **yes** (bucket) — before 2026-09-17 it was the one role with NO capture at all, and a triage that filed no issue therefore left nothing: the 2026-09-03 forgejo-pg-1 session marked the subject triaged, filed nothing, and the probe lane deferred to it as COVERED while the alert stood 8 h |
| deep dig (2026-10-04) | per daily run: `digest.json` + `brief.md` + `dig.log` + the `*.jsonl` + an A1 manifest + one `finding-N.json` (`dig-finding/v1`) PER GROUP, under `homelab/dig-<date>/dig-r1-<ts>/` (ADR-148, `agents/coordinator/deep-dig-argo.yaml`) | **yes** (bucket) — and, unlike the responder, the pod READS the bucket back with the reader key: a finding for the same (alert, subject) within 7 d is what stops a daily re-dig |
| jail seat (2026-08-19) | Claude Code JSONL on the host bind-mount (`.claude-data/`), pushed by `scripts/jail-transcripts-sync.sh` (heartbeat + wind-down) to the **separate `jail-transcripts` bucket** | host + bucket — and the bucket is deliberately OUTSIDE the viewer/retro read set: jail transcripts can carry wallet VALUES, so no cluster role reads them (`agents/coordinator/jail-transcripts-workspace.yaml`) |

The responder, deep-dig and contract-probe records are joined hourly into what each finding became
(intake ruling → issue → merged PR) by [`triage-outcomes-argo.yaml`](../../agents/coordinator/triage-outcomes-argo.yaml)
— the Responder dashboard (uid `responder-budget`, folder `agent-loop`). The bucket stays the store; the
Pushgateway job `triage_outcomes` is only its view, re-derived whole every run.

The irreplaceable artifact is the transcript. Everything else (dashboards, retros) can be built
*later* over captured data — **capture is the only blocker before firing more coordinators.**

## Prior art (searched 2026-07-08) — what the field converged on

The survey is history; the four decisions it produced are not:

- **OTel GenAI semantic conventions are the industry rail** — Claude Code exports metrics/logs
  over OTLP natively, so standard spans land in the existing Grafana stack for free. That is why
  A0 below is "turn on the standard rail", not "build one".
- **Session replay is a product category, and we deliberately did not adopt one.** Langfuse is
  the leading MIT self-hosted option, but it needs Postgres **+ ClickHouse + Redis** — two new
  stateful platform services for a one-person fleet — and transcripts' durable home should stay
  git + S3 (ADR-080). Bucket + viewer + Grafana covers the need; revisit only if analysis
  outgrows Grafana.
- **Turnstone** (self-hosted orchestration, Apache-2.0) contributed three adopted ideas:
  **graduated autonomy** (advisory verdicts with auto-action only above a confidence threshold —
  which is what makes the autonomous-merge flip a *dial* rather than a switch), **verdicts as
  persisted structured objects** stamped with the final human decision (the FU-057 ledger schema,
  including "a failed judge still emits a marked verdict"), and a critical/high **heuristic rule
  pack** as a PreToolUse hook for bypassPermissions contexts — coordinator and meta-sessions
  only, never workers, because the pod scope is the boundary. Rejected from it:
  judge-is-the-session-model self-consistency (weaker than a decorrelated reviewer) and
  workstream routing (track labels already assign deterministically, with semantics).
- **Devin productized exactly Part B** — Session Insights, org-wide Knowledge that is
  user-approved before it persists (our PR gate), and Playbooks distilled from successful
  sessions (adopted below as B2.5).

## Part A — one durable session store + a browser

### A0. Turn on the standard rail (cheap, do with P0)

Claude-code roles (coordinator, reviewer, jail sessions) get **OTLP export enabled** →
an in-cluster collector → Loki/Prometheus now (Tempo when traces GA). This gives cross-run
token/cost/latency metrics on the standard schema for free and feeds the B1 ledger; it does NOT
replace transcripts (replay + LLM root-cause need the raw JSONL). Goose workers stay
manifest-only until goose grows OTel.

Since ADR-093 the loop reflexes run as **Argo CronWorkflows**, so Argo also emits
`argo_workflows_*` orchestration metrics to Prometheus (workflow/step duration, phase, retries) and
every run shows in the argo-server UI — orchestration visibility "for free." This is an *additional*
layer alongside the agent-domain rails (pushgateway `agent_run_*`, the github-exporter, OTLP); Argo
adds orchestration observability, it does not replace the domain layer, and the transcripts/ledger
machinery is unchanged.

### A1. Capture (P0 — the blocker)

Extend ADR-080's "durable = git + S3": **every agent session persists, before pod exit, to the
Garage bucket `agent-transcripts`** under

```
<project>/<task>/<role>-r<round>-<ts>/     task = issue-<n> | pr-<n> | tick-<ts>
  manifest.json     role, project, issue/PR, round, model, session-key name, AGENT_RUN_STATS,
                    exit status, links (PR, Grafana query, transcript files)
  <native transcript(s)>                   claude-code *.jsonl | goose session file + run.log
```

Hook points (all existing seams, small diffs):
- **worker**: `agent-finalize` (agent-runtime) already parses `/tmp/run.log` for stats — add
  "write manifest + upload run.log + goose session dir to S3" (S3 creds: a write-only key for this
  bucket, injected like the stats context; worker's data-cred story stays "none" — this bucket is
  its own exhaust, not platform data).
- **reviewer**: `reviewer-session.sh` uploads the result JSON + `~/.claude/projects` at exit
  (trap, so failures upload too).
- **coordinator**: PVC stays as the live/interactive cache; an exit trap in
  `coordinator-session.sh` (+ a nightly sync CronJob for crashed sessions) mirrors new session
  files to the bucket with a manifest per tick.
- **responder** (FU-210, 2026-09-17): the respond WorkflowTemplate uploads PER ALERT, inline in
  the loop rather than from an exit trap — its alert loop runs in a `while read` SUBSHELL, so a
  parent trap could not see which alert was in flight. Two calls: `_ts_session` immediately after
  the model returns (input + transcript + manifest, so a failure in the reopen/verdict belts
  cannot cost the record) and `_ts_finding` at the end of the iteration, when the verdict and the
  filed issue are known. The key is the same WRITE-ONLY bucket key the worker holds, which is
  also the ceiling on what the record may become — the pod cannot read its own findings back, so
  the lane's dedup state stays in GitHub + the `responder-seen` ConfigMap (FU-231).
- **deep dig** (ADR-148, 2026-10-04): the CronWorkflow uploads once per run from launcher-owned
  shell — the digest and brief BEFORE the session, the transcript + manifest + per-group
  `dig-finding/v1` records straight after it (`agents/deep-dig-select.sh harvest` extracts the
  `BEGIN-DIG-FINDING`/`END-DIG-FINDING` blocks and validates each one; an invalid block is
  dropped loudly, never uploaded as a record). This is FU-231's consumer leg: findings are the
  deliverable, issues are not written at all, and the bucket is READ by the next run (reader
  key, `agent-transcripts-s3`) for the "already dug" gate — the one lane whose state may live
  in the bucket, because its key can read.

### A2. Browse (P1)

- **GUI**: [claude-code-history-viewer](https://github.com/jhlee0409/claude-code-history-viewer)
  **server-mode WebUI** as one in-cluster Deployment behind internal ingress
  (`transcripts.local.teststuff.net` — transcripts contain repo content; never public). A small
  sync container mirrors the bucket's *claude-format* JSONL into the directory layout it expects.
  Coordinator + reviewer sessions render natively. **Goose workers ARE renderable (corrected
  2026-07-09)** — the viewer natively reads Goose's
  `~/.local/share/goose/sessions/sessions.db` (SQLite sessions+messages) and OpenCode's
  `~/.local/share/opencode/`. The earlier "converter needed" caveat was wrong: the fix is to
  **upload the goose `sessions.db` alongside run.log** (agent-finalize) and register the goose
  source in the viewer sync — then worker sessions render turn-by-turn like the rest. This is the
  direct answer to "the loop was hard to follow" (the #1 pain from the first hand-driven runs).
- **Task-centric entry**: the bucket prefix *is* the "all sessions for issue #N" view; add the
  prefix URL to the existing PR stats comment (one line next to the Grafana link).
- **LLM access (not built)**: a transcript MCP toolset —
  `list_sessions(project, task)` · `get_manifest(session)` · `grep_transcript(session, pattern)` ·
  `fetch_segment(session, from, to)` — so an analysis session pulls *slices*, never whole
  transcripts into context. This is the retro's (FU-058) standing want and the **only** concrete
  consumer that would justify standing up an in-cluster MCP server at all; the retro runs without
  it today by reading the ledger.

## Part A′ — what actually took time (measured from the first oracle runs, 2026-07-09)

**One-line takeaway: the loop wasn't slow because of infrastructure — it was slow because it was
*invisible* (stalls) and *dispatched to a weak model*.** Measuring issue #1's ~4 wall-clock hours
put the assumed bottleneck last: `/nix` is bind-mounted and warm on the node, so clone +
`devbox install` was **~6 s** every round after the first, and cold-start contributed ~0. The
ranking was **broken reflexes stalling invisibly ~2h23m** (nothing visibly happened — which is why
monitoring IS the speed fix, and why FU-057 outranked caching), **orchestration latency ~50 min**
(now near-instant on the ADR-093 edge, `*/15` backstop — machinery home: [`roles.md`](roles.md)
§reviewer), and **~48 min of pod compute on a cheap-but-slow model** that died to
truncation/retry-storms in 2 of 4 rounds.

**Both measurements were ARCHAEOLOGY**, reconstructed from Loki timestamps and pod lifetimes, and
the second ([`spikes/ride-latency-breakdown.md`](../spikes/ride-latency-breakdown.md), 2026-08-09)
hit the wall that shape always hits: its most useful question — was that pod's image node-cached?
— was unanswerable, because the events had aged out. **So the phases are emitted now, not
reconstructed:** the launcher pushes `agent_run_phase_seconds{phase=dispatch-gates|pod-spinup}`
per ride (FU-160, homelab#287) and `agent-finalize` adds the ride's interior under
`source="in-pod"`, with a breakdown panel on the `agent-issue` dashboard and the
`AgentRunPhaseSlow` deviation alert behind it. The launcher's list ends at pod-Ready because the
launcher usually does not outlive the ride (homelab#324). The phase list and its deliberate
omissions live in the spike; this paragraph is the pointer.

## Part A″ — the goal-lane ledger: WORK vs PLATFORM WAIT (circles#29, 2026-08-06)

Operator direction, 2026-08-06: *"keep a log of work vs platform wait time … ring doorbells if the
platform is missing one, don't let the process wait 30 minutes — meta-coordination context is also
a cost that the waiting burns."* Part A′ measured a WORKER's issue; this measures the **goal
lane**, where the hops multiply (decompose → child → merge → closeout → re-judge → next child) and
each missing edge costs a full `*/30` cron.

Two costs, not one. Wall-clock is the obvious one; the second is that a meta session **holds
context while it waits**, and that context is billed against a 1-hour cache TTL. A 30-minute
platform wait is not free even when nothing is being ridden.

**Accounting rule:** ⚙ WORK = a pod is executing (scan, session, ride, CI). ⏳ WAIT = the platform
knows something happened and nothing is running. Every ⏳ row names the missing edge, and a ⏳ row
that a doorbell could have collapsed is a **defect with an FU id**, not a fact of life.

| span (UTC) | what | dur | class |
|---|---|---|---|
| 07:51:25 → 08:00:00 | `agent/queued` applied → first scan sees it | **8m35s** | ⏳ no emitter on the label transition — FU-144 |
| 08:00:00 → 08:18:03 | scan + `goal-decompose` (opus; session 17m32s) | 18m03s | ⚙ |
| 08:18:03 → 08:18:14 | decompose done → next scan | **11s** | ✅ doorbell (session rings on completion) |
| 08:18:14 → 08:18:41 | scan → first child dispatched | 27s | ⚙ |
| 08:18:41 → 08:21:32 | item session → ride pod `issue-30-r1` up | 2m51s | ⚙ |
| 08:21:32 → 08:52:48 | #30's ride → PR #36 open, **armed into `goal/**`** | 31m16s | ⚙ |
| 08:36:44 → 08:37 | session completes → its doorbell → scan | ~20s | ✅ doorbell |
| 08:52:48 → 08:59:37 | reviewer reads #36, posts CHANGES_REQUESTED, rings | 6m49s | ⚙ |
| 08:59:37 → 08:59:42 | scan → `changes-requested` fix round dispatched | 5s | ✅ |

Through the first child, **⏳ 8m35s against ~68m of ⚙** — and only the very first row is wait. The
edge-triggered hops (session→scan 20s, verdict→scan 5s) are effectively free; `ci` on the goal
branch passed in 1m42s.

**Second child (#31), and a third wait class the ledger did not have: CAPACITY.**

| span (UTC) | what | dur | class |
|---|---|---|---|
| 09:39 → 09:47 | deferred item session re-rings `/coordinate` → scan re-dispatches #31 → defers again, ×3 | ~8m | 🔥 SPIN — the ring-while-latched defect, guard `8740767` |
| 09:47 → 10:43:03 | #31 PARKED (`agent/queued` removed); 5h subscription window draining 0.82 → reset | **56m** | 🧊 CAPACITY — not a missing edge |
| 10:43:03 → 10:43:20 | `agent/queued` re-added → stack doorbell rung → scan | ~17s | ✅ doorbell (`scripts/reflex-now.sh coordinate-circles circles-agents`) |
| 10:43:20 → 10:44 | scan → `issue-31 (queued-dispatch, class build, child of goal #29, sonnet, wip 1)` | ~40s | ⚙ |

⚠ **🧊 CAPACITY is a THIRD class and must not be logged as ⏳.** ⏳ means the platform knew and
nothing ran — a defect with an FU id. Here the platform knew, correctly refused, and the only
honest fix is more capacity or less demand. Filing an FU against it would be filing one against
arithmetic. What IS a defect is the 🔥 row above it: the loop spent the very capacity it was
waiting for, because a deferred session still rang the doorbell. Guard shipped; the park was belt.

⚠ **The park had no owner but a human.** Removing `agent/queued` stops the spin and also removes
the only thing that would ever re-queue the issue — so the containment silently became a
human-blocking step, and the whole lane sat behind it (#32 waits #31; #18/#19 wait #32). It was
restored from `meta-state.md`'s explicit RESTORE STEP, which is the only reason it did not sit
overnight. **A park is not complete until its un-park is written down with a trigger**, and a
latch-clear waiter that probes the real endpoint beats an estimated wall-clock deadline: the
estimate said ~10:40Z, the probe said 10:43:03, and the alert (`SubscriptionDispatchLimited`
clearing) fired before the utilization header caught up — the header was 57m stale and still read
0.82 after release. Trust the reset epoch, not the utilization number.

⚠ **A measured gap is not a missing edge — check what filled it.** The probe flagged 6m33s between
PR-open and scan-wake as a candidate ⏳ and the hypothesis under test was that
`agent-session.sh`'s end-of-run doorbell had been orphaned (its launcher runs inside the item-session
pod, which exited at 08:36:44 with the ride still Running). **Both halves were wrong**: the session
DOES ring on completion (`→ coordinator doorbell rung (/coordinate …)` is the last line of
`coordinator-081840`), and the 6m33s was the REVIEWER working, then ringing. Time attributable to a
worker or a reviewer is ⚙ no matter how quiet the logs are — the ⏳ column is for *nothing running*.

**Findings from the first two hops:**

- **The edges that exist are excellent (11s); the edges that are missing cost ~8–30 min each.**
  This is the same shape as Part A′ finding #1 — the sink is never compute, it is a transition
  nobody emits on. The goal lane just has more transitions.
- **`devbox run coordinate-now` does not wake a graduated stack** (FU-144, third dead edge). The
  documented mono-jail remedy for exactly this transition was stale. Use
  `bash scripts/reflex-now.sh coordinate-<stack> <stack>-agents`.
- **`AgentCoordinateScanWedged` measured the wrong thing** (FU-145). It keyed on scan-pod
  LIFETIME, but the pod blocks on the item session it dispatched, which **streams the ride
  synchronously** — so it fired on any dispatch whose ride ran >15 min, on every stack (seen twice
  in one hour, both healthy, both self-resolving; scan pod 18m32s vs an 18m03s session against a
  15m alert). The generalization is Part A′ finding #1's class again: **a pod-lifetime probe
  cannot measure a phase that blocks on downstream work — an alert whose subject is not the thing
  it names.** ⚠ Say "streams the ride", not "waits for the whole ride": the scan pod exits with
  the ride still Running, and the session rings its own doorbell on ITS completion, so nothing is
  orphaned — but the alert's duration tracked the stream, not the ride, and the two differ.
  **Fixed by keying on the deterministic scan phase** (SHIPPED 2026-08-11, homelab#283): the scan
  publishes the phase it is in as two pushgateway gauges, and the alert branches — no marker → pod
  lifetime (still exactly right, and the branch that catches a wedge dying before the script runs);
  marker saying deterministic → the clock restarts at the phase. The threshold stayed 900s: **the
  subject moved, not the calibration.** Mechanism + the metric/group keying live in
  `agents/coordinator-scan.sh`; the behaviour is pinned by
  `agents/replay/fixtures/scan-{wedge-alert,phase-marker}`, which red on the pre-#283 expr. Both
  tempting remedies stayed ruled out: ⚠ raising the threshold blinds ordinary ticks, and ⚠
  special-casing `goal-decompose` is wrong because the cause is lane-independent (that was the
  first diagnosis, made from the pod's lifetime before the blocking `logs -f` was found).
  ⚠ The p99 calibration behind the original threshold measured lifetimes from before the alert
  existed; it is not evidence that long scans are rare.
  **Second symptom of the SAME cause, still open and the more consequential one:** the
  `coordinate-<stack>` CronWorkflow is `concurrencyPolicy: Forbid`, so a long-lived scan pod
  SUPPRESSES the cron tick (measured: a `lastScheduled` that produced no pod because the previous
  scan was still Running). **The level-triggered backstop is therefore disabled exactly while a
  ride is in flight** — i.e. whenever a doorbell failing would actually cost something. Edges have
  been reliable, so nothing is broken today; but this is what turns ONE missed doorbell into an
  indefinite stall instead of a ≤30-minute one. Fixing the alert's key does NOT fix this half —
  the pod really is alive; either the dispatch stops holding the scan pod open, or the cron stops
  being `Forbid`.
- ⚠ **Do not "optimise" the 18m decompose.** It read 15 spec pages, a 52-entry ⚖ register and 91
  requirement ids, and produced a coverage map with three explicit deferrals. That is the work.
  The measurable waste is in the ⏳ rows.

**Note — planned `∥`, actual serial, and why that is FINE here** (operator, 2026-08-06: *"I don't
expect the first issues on the project to be parallel — not enough exists to work in parallel
yet"*). #29 plans *bake → page → (evidence ∥ kind gate)*; #18/#19 both declare `tests/**`,
`scripts/**`, `devbox.*`, so the ADR-097 prefix-overlap hold serializes them. **This is not a
decomposition defect and wants no fix.** A greenfield repo has one small surface, so nearly any
two children intersect — the honest declaration and the serialization are both correct, and the
`∥` in the plan costs nothing when it does not materialise.

The measurement only becomes interesting **once the surface is large enough that disjoint
footprints are achievable**. Until then, do not read serialization as lost parallelism, and do not
add a rule forcing decomposers to declare disjoint `Touches:` — on a young repo that pressures
them into declaring footprints narrower than the truth, which is far worse than running one child
at a time. Revisit if a LATER goal, on a populated tree, plans `∥` and still serializes.

## Part A‴ — the goal registry & convergence panel (ADR-102, homelab#209)

ADR-102's *"convergence is a number"*, built. Supersedes IL-G04's unbuilt gauge. Where Part A′/A″
measure one ride and one goal's hops, this measures **whether a goal is converging at all** — and
doubles as the goal REGISTRY, the answer to "what goals ran, with what verdicts, at what cost"
(the operator could not find circles#17 by search; the panel is a query, not archaeology).

**Series** — emitted by `github-exporter` (`collect_goals`), which is the ONE GitHub poller; the
goal fields ride the existing `collect_open_prs` GraphQL walk, so the whole family costs **zero
extra API calls** against the pool that drained on 2026-07-17.

| series | what |
|---|---|
| `goal_budget_usd` | the goal's machine-parsed `Budget:` line, parsed exactly as the launcher gate parses it. **Absent** when no line parses — unfunded-unknown is not funded-zero |
| `goal_descendants_open` / `_closed` | the native sub-issue tree at ANY depth (post-launch bucket included). Never label-derived |
| `goal_sprouts_filed_total` | descendants at **depth ≥ 2** — review harvests and post-launch children, the inflow that makes a goal diverge |
| `goal_descendant_info` | one series per (goal, descendant, depth), goal itself at depth 0 — the membership the money joins against |
| `goal_verdict` | state enum: `open`, ADR-102's `validated`/`reverted`/`abandoned` when a `goal/*` label carries one, else the GitHub-native close reason |
| `goal_tree_truncated`, `goal_query_supported` | the read-honesty pair (below) |

**Spend is a join, not a poll.** The exporter holds GitHub tokens only — it has no bucket
credentials and must not grow an S3 read of `_ledger.jsonl` to restate a series Prometheus already
has. Worker spend is already pushed per run as `agent_run_cost_usd{project,issue,…}`, so
`goal_spent_usd` is a **recording rule** (`argocd/resources/github-exporter/prometheusrule.yaml`,
group `agent-goals`) joining cost to membership on `(project, issue)`. The membership side is
deliberately the "many" side of the match, so a goal nested under another goal attributes its spend
to **both** ancestors instead of failing the rule.

`goal_budget_ratio` and `goal_budget_remaining_usd` follow from it — **but only across an explicit
join, and that is not a detail**. `goal_spent_usd` is the aggregate above and carries exactly
`(owner, project, stack, goal)`; `goal_budget_usd` is *scraped*, so it also carries the seven
target labels (`pod`, `instance`, `job`, …). A plain binary operator matches on the FULL label set
of both sides, so the two never paired: both derived rules evaluated to **nothing, for every goal,
from #209 until homelab#348** — while the registry table beside the gauge, which reads the two
families separately, looked healthy. Silent in the #312/#330 way, because an expr that evaluates
to nothing is indistinguishable from a condition that is not happening. Both rules now collapse the
scraped side with `max by (owner, project, stack, goal) (goal_budget_usd)` — preferred over an
explicit `group_left ()` because a single-replica rollout **surges** to two Ready pods, and two
series in one match group would be a duplicate-match error that records nothing at all. Behaviour
is pinned in `agent-goals.promtool-test` (with the pre-#348 exprs kept runnable as a regression
witness and asserted empty), and the fixture's copy of the three rules is drift-pinned by
`devbox run exporter-self-test`.

**A budgeted goal with no ledgered spend stays ABSENT from both derived series** — decided in
#348, not inherited. homelab#278 is the live case: a `$60` budget and no `goal_spent_usd` at all,
because every one of its rides was `claude/haiku` on the subscription rail, which pushes
`agent_run_total` but no `agent_run_cost_usd`. An `or vector(0)` default would render that as 0%
burn, and this rule cannot tell a subscription-rail goal from one whose cost pushes were **lost**
(the FU-131 harvest gap) — while [`agents/goal-budget.sh`](../../agents/goal-budget.sh), the
arithmetic that actually gates a dispatch, prices the LOST-push state *fail-conservatively* at
the child's full cap. (Since retro r8 F2, 2026-10-12, the gate itself does tell the two apart:
a ride that pushed `agent_run_turns`/`agent_run_tokens_in` and no cost series is a subscription
ride, settled at $0; only a ridden child with nothing in the ledger is cap-charged.) A panel
printing 0% for a state the gate may price at maximum would put the two in contradiction on one
screen. The goal still appears in the registry **table** (that reads `goal_budget_usd`
directly); it is only the derived gauge that has nothing to say.

**Panel:** `agent-goals` (Grafana uid `agent-goals`), shipped as an ArgoCD ConfigMap with the
other agent-loop dashboards in [`agents/coordinator/`](../../agents/coordinator/kustomization.yaml)
(Grafana folder `agent-loop`; grouped by owner 2026-12-14, it began beside the collector). Registry table → the goal issue; tree table → the
existing per-issue `$` drill-down.

**Two honesty signals, on the panel by design.** `goal_tree_truncated=1` means that repo has more
issues than the exporter's `GOAL_ISSUE_WINDOW`, so a long-untouched descendant can be missing from
the counts; `goal_query_supported=0` means GraphQL rejected the goal walk and the exporter latched it
off for the process, so the goal series are **absent rather than wrong**. The goal walk is its own
request, separate from the load-bearing PR walk (split 2026-09-25 after the combined query hit
GitHub's per-query resource ceiling and took the PR series down), so a goal-side failure costs the
panel, never review dispatch. A page that hid either would report a partial tree as a whole one, which is the
FU-125/FU-108 failure class this platform keeps paying for.

**The gate:** `python3 argocd/resources/github-exporter/github-exporter.py --self-test` — the
descendant walk, budget parse, verdict precedence and membership emission against a recorded tree
(goal-174's 3-generation shape + circles#17), inside the shipped module, the `router-self-test`
pattern.

## Part A⁗ — channel separation: what belongs on a timeline (ADR-103 rule 2, homelab#210)

The 2026-08-09 census found **~2/3 of issue-timeline comments on oracle-fleet/circles were machine
residue**, and the two biggest per-PR offenders were the run-stats table and the "picking this up"
dispatch notice — each posting a *new* comment every round. The bar ADR-103 sets: **a new PR shows
the review verdict plus at most ONE machine comment.**

Three channels, and which one a fact belongs on is decided by **who reads it**:

| channel | carries | why there |
|---|---|---|
| `agent-ride` **check-run** (`neutral`, on the PR head SHA) | the run-stats table, the cost line, the Grafana logs link, the transcripts pointer | markdown output, the checks tab a reviewer already opens, and nothing competing with human conversation. Chosen over a commit status: a status carries no body |
| ONE `<!-- agent-summary -->` **comment** per issue/PR, edited in place | one appended line per machine event — dispatch, stats, deferral | the index. History is append-only *inside* one comment, so round 2 edits what round 1 wrote |
| **stores** — `AGENT_STRIKE:` comments, the `state-fp:` debounce marker | load-bearing state other clauses grep | explicitly NOT residue. They move later, replay-first; a line a reader would break on is not residue |
| ONE `<!-- agent-budget-refusal -->` **comment** per GOAL, edited in place | the launcher pre-flight's goal-budget refusal — Σ(spend + reservations) vs `Budget:`, and the per-child cap table under it | it fits neither channel above: the index takes one appended LINE per event and this refusal is level-triggered (a line per scan), and the check-run needs a head SHA that does not exist yet — the pre-flight refuses before any branch. So: its own marker, re-edited as the numbers move, and **no write at all** when they have not (homelab#361, `fixtures/goal-budget-refusal-*`) |

One implementation for the first two: **`agents/machine-comment.sh`** (`mc_event`, `mc_check_run`),
called by `agent-session.sh`'s fallback bookkeeping and by the coordinator brief's claim step. Two
copies would drift, and drift here is silent.

**The appended entry carries a machine marker** — `<!-- agent-event kind=<kind> ts=<iso> -->`,
invisible in rendered markdown. It exists because *"one completed round = one more comment"* was
load-bearing for three readers in `coordinator-scan.sh` (the no-op predicate, the per-PR `attempts`
counter, the issue-keyed ceiling) and one in `meta-throughput.sh`. Moving the table without moving
them would have counted **zero rounds**: the ci-red clause would never reach `RED_ROUNDS_MAX`, never
escalate to arbitrate, and re-dispatch the same red input forever — the FU-115 livelock, re-opened
from three files away. That is the standing trap: **enumerate the readers before you move a shape,
and state the negative for the ones you checked and cleared.**

The scan's `stats_ts` def reads **both** channels — a union, not a replacement — because the
primary emitter (`agent-finalize`, in-pod) converts in agent-runtime#62 while only the launcher
fallback converts here, so one PR can legitimately carry rounds in both shapes. Same reason
`meta-throughput.sh` matches both signature eras, and reads `updated_at`: an edited summary
comment's `created_at` is frozen at the first machine touch, so the old field would peg every later
round to the age of round 1 and manufacture a `THROUGHPUT-STALL` on a fleet that is riding fine.

**The gates:** `agents/replay/fixtures/summary-comment` (rows first-touch, append) pin the create-vs-edit
split and the append-only body; `fixtures/ci-red-rounds-two-channels` pins the mixed-channel round
count (one old-shape comment + two new-shape markers → `attempts=3`, not 1).

## Part B — the retro loop (reflex + judgment, per the standing doctrine)

### B1. retro-facts reflex (deterministic, every 30 minutes — P2)

No LLM turn. Collect new activity every 30 minutes, including ongoing issues and their linked
PRs, reviews, check runs and dated machine-summary entries (`agents/retro_activity.py`). Issue creation or closure is not the selection
boundary: an issue can contribute new activity to multiple periods. Preserve stable event IDs,
event time and collection time so retries deduplicate and late observations remain visible.
The activity state lives at `agent-transcripts/_retro/activity.json`. The task ledger
(`agent-transcripts/_ledger.jsonl`, emitted by `agents/ledger.py`) is **windowed, never ranked
all-time**: the bundle's `ledger` section carries only the rows *emitted* inside the window (the
latest emit per task supersedes a mid-flight snapshot), population counters (exit statuses, error
classes, first-touch model) computed before its worst-K sample — the per-round facts the activity
feed cannot see. The all-time pain rank was the r4–r6 failure: the same August tasks (#913,
#625, #778…) filled every deep-dive set while a 9-round task emitted that week never ranked. The
guard's `minWindowTasks` floor counts these window tasks; a refused window is not published, so it
rolls into the next. Its intended statistics include:
cost vs estimator band (**calibration error**), rounds used, retry storms (the 812×-403 class),
CI red/green sequence, review flip-flops, wall time, cache-hit %, requests, tokens/request.
Grafana dashboard over the ledger = the long-promised stats v2 (**FU-057**). Its first slice is the **CI Health**
dashboard (`argocd/resources/github-exporter/dashboard-ci-health.json`, uid `ci-health`): every
ledger-reflex run republishes the WHOLE ledger as windowed gauges (`agent_ledger_tasks`,
`agent_ledger_rounds{ci}`, `agent_ledger_ci_causes{class,basis,job_step}`, each with
`window=7d|30d|all`; `ledger.py` `ledger_metrics`) to the pushgateway group
`job/agent_ledger/bucket/agent-transcripts`, under the GitHub Actions run panels. The push is
best-effort, so its freshness gauge (`agent_ledger_generated_timestamp_seconds`) is the belt:
`AgentLedgerStale` / `AgentLedgerAbsent` (github-exporter `prometheusrule.yaml`, group `agent-ledger`). These numbers are also
the KPI set the retro measures itself against: cost/issue, rounds/issue, blocked rate, estimator
error.

**Row schema (r4 F4/F5, homelab PR#454 — `agents/ledger.py`):** `rounds` is the per-round ARRAY
`[{model, exit_status, error_class, ci}]`, round-ordered and strike-only entries included; the flat
`models` / `worker_exit_statuses` / `ci_sequence` fields are DERIVED from it order-preservingly
(older rows carried `models` as a de-duplicated set, which made `zip(models, exit_statuses)`
unsound — do not re-derive a set from the array). A row stamped while the issue was still OPEN
carries `snapshot: true`; this describes its observation time, not a reason to exclude ongoing
work. Neither snapshot status nor a later merge excludes activity within the coverage window.
The legacy ranker still excludes snapshots for its historical callers; the new activity selector
does not use that ranker. Historical rows lack both fields; never silently treat undated
historical rounds as new events.

**Two additions from the 2026-07-09 runs (extend the AGENT_RUN_STATS schema, feed FU-057):**
- **`exit_status` + `error_class`** per run — clean / ci-failed / **harness-death** (goose
  `-32602` truncation) / **auth-storm** (401/403) / budget-403 / timeout. Without this the ledger
  sees cost+duration but not *why a run failed*, and the model-blacklist call is blind.
- **The model-health dashboard** is then a pivot over the ledger: **rows = model, columns =
  {success-rate, harness-death-rate, avg-duration, $/successful-issue}**. deepseek-v4-flash's 2/4
  death rate becomes one red cell — the blacklist signal, evidence not vibes. Pair with the
  live **running-agents** panel (pods by role×phase, from kube-state-metrics — already scraped) so
  "what's active + is anything stalled" is one screen.
- Worker **`cost_usd` must reach Prometheus** (today only in the Loki stats line) — cheapest path:
  agent-finalize pushes a labelled metric to the pushgateway, or the collector scrapes a textfile.
  Coordinator/reviewer cost is already in Prometheus via A0's OTLP `claude_code_cost` metrics.

### B2. retro session (LLM, batched async — P3; NOT per-tick)

A budget-capped full session runs Monday at **05:00 UTC**, with a seeded brief:

1. Freeze one evidence bundle for both model cells. Its half-open activity window is
   `[previous covered cutoff, Monday 00:00 UTC)`. Advance coverage only after successful report
   publication; a missed run therefore extends the next window. Compute population KPIs over
   all eligible activity, then select bounded worst-K deep dives by cost/harm incurred within
   the window (and one *good* run as contrast). Historical trails explain the selected events;
   their older rounds never enter the period totals.
2. Read the selected GitHub trails (transcript MCP remains unbuilt, §A2); root-cause each: where did the agent loop, misread,
   lack a fact the issue should have carried, fight a tool, retry into a wall?
3. Emit ONLY through existing seams:
   - a dated **retro report in git** (`docs/agents/retros/<date>.md`) — durable, reviewable;
   - **PRs editing the process files** — `fix.yaml` instructions, `review.md`, the coordinator
     `TICK_PROMPT`, `estimate_budget.py` bands, issue templates. These paths are human-gated, so
     the system proposing changes to its own process stays behind a human read — the "spec is
     grown" principle applied to the process itself;
   - follow-up issues for platform gaps.
4. **Score the previous retro first**: each report opens by checking the ledger KPIs across its
   predecessor's deployed changes (did rounds/issue actually drop?). Score post-deployment
   opportunities; a merge alone is not evidence of effectiveness. Say "insufficient evidence"
   when no suitable opportunities occurred.
5. **Distill wins, not just failures (the Devin-playbook move).** When a run lands notably under
   estimate / first-round-approved, the retro may extract the reusable procedure into the recipe
   or a skill file — same PR gate. Codifying what worked compounds faster than only patching what
   broke.

**Coverage and freshness.** Persist the cutoff and source revision with the immutable bundle;
issue numbers, report merge dates and “eight new tasks” are not time filters. An inbound
reference to an old issue is new reference activity, not a replay of that issue's worker rounds.
Late-collected events appear as labelled corrections to their original period and are not
counted twice. Carry standing stalls separately, accruing only their overlap with this window;
quiet waiting must not disappear merely because nobody commented. Missing timestamps or
incomplete sources reduce confidence explicitly instead of manufacturing weekly totals.

**Findings disposition (FU-058).** Each report emits structured candidate findings using the
[brief's output contract](retros/BRIEF.md); [cross-review](retros/CROSS-REVIEW.md) checks their
evidence and combines duplicates across cells by mechanism and affected surface. Preserve the
historical occurrence separately from current action status. Reconcile at human acceptance,
immediately before queueing, and in a lightweight daily pass: a Tuesday fix can satisfy a
Monday recommendation without erasing last week's failure. Compare the substance of linked
fixes, not just issue titles or closure labels. Dispositions distinguish new work needed,
existing work, implemented, disproved and insufficient evidence. A recurrence after deployment
extends the existing finding and reassesses that fix.

Report publication does not approve a finding or authorize queueing. Human acceptance remains
explicit under [issue-authoring's launch policy](issue-authoring.md); separate authorized
execution queues accepted work through the existing lanes. Daily reconciliation updates
pending findings without dispatching another full-model retro or silently accepting them.
The round container remains a `retro-batch` stint (below), never an automatically launched Goal.
Report publication, findings disposition and execution are separate completion signals.

**Operating the cadence.** `agents/retro_pipeline.py` owns bucket persistence and the cutoff, except
for two actions the retro island runs: `publish` (the publication and the checkpoint) and `reconcile`
([switch-over.md](../../islands/retro/specs/switch-over.md)).
`agents/coordinator/retro-activity-argo.yaml` collects at `*/30` and reconciles daily at
07:30 UTC; `retro-argo.yaml` prepares one artifact at 05:00 Monday, passes it to both cells,
and advances the checkpoint after publishing the report PR. A retry reuses the same bundle.
State and reports persist below `_retro/<series>/`; the shared activity state is `_retro/activity.json`.
The new collector reads live claims over the committed mirror and reports when that read failed.

The initial bootstrap covers the preceding complete week. Subsequent windows start at the
published checkpoint, even after missed runs. Collection failures leave state unchanged and
prevent a new bundle claiming incomplete coverage. The bundle exposes all-population counts,
its sampled event/task counts, and late-arrival counts. The current collector does not join S3
session manifests or legacy commit statuses: unknown run/cost coverage stays unknown, and
machine stats records on an issue and PR are not assumed to be distinct worker attempts.
Ranking uses observed CI/review failures, direct activity and standing idle exposure; total
role-cost ranking awaits the existing FU-058 emitter work. Old undated ledger totals are never
substituted for missing weekly measurements.

**Accepting work.** After cross-review, supply a separate JSON decisions file keyed by finding
ID. A decision carries `disposition`, evidence URLs and `matched_work` URLs for substantively
matched fixes. `accepted_by` and `accepted_at` explicitly record the seat's acceptance;
model candidate JSON cannot carry these fields. Use `canonical_issue` for existing work, or an
`issue` object with `repo`, `title`, a machine-block `body` (`Touches`, `Base: master`) and
`labels` (a `task/*` classification) for new work. New standalone work needs an existing open
`retro-batch` passed as `--batch`; origin-derived findings use `origin_issue` instead.

```bash
# Bucket credentials as for the collector; default only reads and prints the action plan.
python3 agents/retro_pipeline.py accept --decisions /tmp/accepted.json --batch https://github.com/OWNER/REPO/issues/N
# Explicit acceptance act: persist decisions, recheck current work, file/bind, then queue.
python3 agents/retro_pipeline.py accept --decisions /tmp/accepted.json --batch https://github.com/OWNER/REPO/issues/N --apply
```

The standalone `agents/retro_queue.py` takes `--state`, `--decisions`, `--receipts` and the
same `--batch`/`--apply` options for a local rehearsal. Scheduled reconciliation performs
GETs only against GitHub and never calls acceptance. A related PR merged after acceptance
requires renewed substance checking; a closed issue does not prove a fix. Receipts and exact
finding markers prevent retry duplicates. Existing lifecycle holds are preserved.


Guardrails: own budget-capped OpenRouterKey; read-only everywhere + PR-only writes; max-K
transcripts per run; may touch **process files only** — never product repos' `specs/` (spec
evolution belongs to the fixer/human loop, not the retro).

Why not per-tick: the tick must stay cheap and decision-free (level-triggered reconciler);
retro insight has no latency requirement; batching amortizes the context cost of reading
transcripts. The per-task hook is only the deterministic B1 reflex.

**Ownership (ruled 2026-07-25, operator): the retro is a PLATFORM capability, initially
homelab-resident, graduating per-stack like the rest of AgentStack.** Mechanism = platform:
the brief template (`docs/agents/retros/BRIEF.md`), the cross-review contract
(`CROSS-REVIEW.md`), the launcher (`agents/retro-session.sh`), and the output/report
conventions are homelab-owned; reports land in `docs/agents/retros/` via PR. Policy = stack:
which ledger slice, cadence, and model cells. Today running (or skipping) a stack's retro is
an operator/platform decision; the graduation target is an AgentStack claim knob (e.g.
`retro.enabled` + cadence), at which point a stack opts in/out in its own `-iac` repo and its
reports move stack-side — the standard mechanism/policy split (platform-and-stacks.md).
teststuff (Forgejo) is NOT in the retro's access set — no Forgejo key minting exists and none
is needed for this.

**⚖ THE SPLIT (operator ruling, 2026-08-17, from the r4 evidence): the retro divides into the
PLATFORM retro and per-stack retros — built in that order.**

1. **The platform retro FIRST — BUILT 2026-08-19 (the #587 [stint](chainless-redesign.md), legs on #588/#589/#590/#591).**
   r4 ("oracle r4", PR#454) proved the shape: the pain-rank reads the WHOLE `_ledger.jsonl` with
   no stack filter, the worst-K landed on circles/homelab/openrouter-operator/sleep rows while
   oracle sat quiet, and every finding targets a PLATFORM artifact. That is correct, not a bug —
   **structural problems require looking into the stack repos; no way around it** (operator).
   As built: the workflow's `stack` param defaults `platform` (series `platform-rN`, ride ns =
   [the platform stack](agentstack.md)'s fixer ns via `agents/retro-project.sh` — the ONE stack→ns map, shared
   with the guard, whose busy-probe now checks only the ride namespace: WIP-slot locality);
   ACCESS tracks the questions — a fleet-wide READ-ONLY `retro-git` token (App-minted, delivered
   by the FU-080 (a) mirror pattern, never as manifest text — PR#619) reaches the ride as
   `RETRO_GH_TOKEN`; the jail-$/day KPI LEFT the brief (route-or-drop ruled DROP — its home is
   the operator's Grafana subscription/gometer dashboards, and the query was dark from the pod
   on every run).
2. **Stack retros SECOND, their briefs authored AGAINST the platform retro's coverage** —
   deliberately non-overlapping: stack-local concerns only (recipe quality, spec adherence,
   the stack's own model cells); the cross-cutting classes the platform retro owns are
   ESCALATED from a stack retro (ADR-146), never fixed there. ADR-146 makes it default-on for every
   stack (the claim knob is an opt-out, not a graduation gate) — unbuilt: only the platform series
   runs (homelab#3715); the escalation contract
   is authored INTO the stack brief template with the platform reports in hand.
   **Stack series (ADR-146, accepted 2026-10-04).** The same workflow with `stack=<name>`:
   ride ns = the stack's fixer ns (`agents/retro-project.sh`), git identity = the stack's own
   worker token (its repos + the public platform repos — the platform series alone mounts
   `retro-git`, #2215; a NAMED series (#3140) holds only the stack repo's worker token, since it writes its
   rules PR and issues there — `retro-session.sh` `retro-series-identity`), bundle + ledger guard scoped to the claim's repos, its own weekly slot
   (platform Mon 05:00Z; stacks on later days — the subscription semaphore and the ride-ns
   busy-probe serialize them); the guard's event floor gates every fire, which is what makes
   default-on safe. Context = `BRIEF.md` rendered for the stack + whatever the stack repo gives
   every ride (its CLAUDE.md, `.agents/`); a stack may replace the brief wholesale with its own
   `.agents/retro.md` — the placeholders and the report markers the harvest self-check reads
   stay the platform's. The brief asks for attribution with evidence (platform cause vs the
   stack's own; unseen-from-the-stack = platform), not a rubric. Platform-attributed findings
   target homelab with `Origin:` = the stack item and ride the acceptance act (`retro_queue.py`
   takes a per-finding repo; the seat adds the cross-repo `blockedBy` edge; board intake, or
   INTO a covering platform Goal per ADR-122 (4)). The platform series keeps the bundle's
   fleet-wide population counters and narrows its deep-dive set to the platform claim's repos.
   Build = homelab#3715 (the retro island; FU-058 archived 2026-11-23 — only the platform series runs).
   **Named series (homelab#3140, operator ruling 2026-11-02).** A stack may run MORE than its
   loop retro on this mechanism: `retro-argo.yaml` is one WorkflowTemplate and one CronWorkflow
   per *(stack, series)* — the platform series (`retro-session`, Mondays) and the first named
   series, oracle's `feedback-triage` (`retro-feedback-triage`, Wednesdays; born suspended, unsuspended 2026-11-07, homelab#3140): the
   batched read of the `give_feedback` rows no FB-RULES rule decides, ending in one rules PR on
   oracle-fleet. What a named series owns and what it reuses: its **brief** is the stack repo's
   `.agents/<series>.md`, reached through the platform's pointer
   [`retros/SERIES-BRIEF.md`](retros/SERIES-BRIEF.md) (which fixes the run's coordinates and the
   report contract — markers, content floor, one `retro-findings-json` block, usually empty); its
   **guard** is a PromQL instant query (`guardExpr`, parsed by `agents/retro_guard_expr.py`: > 0
   fires, 0 is a quiet week, an EMPTY result or a dead Prometheus FAILS the run — an absent gauge
   is a broken exporter, never a quiet week), with `retro_pipeline.py prepare --no-ledger`
   freezing the run's coordinates and no ledger read; its **state** is `_retro/<series>/`, its
   reports `<date>-<series>-rN-<model>.md` filed by the harvest as a PR in the series' STACK repo
   (`reportRepo`/`reportDir` — oracle's land in oracle-fleet `docs/retros/`, where the stack reads
   them; numbering continues from the `_retro/<series>/` checkpoint), its belt group
   `series=<series>` (RetroReportOverdue reads `max by (series)`, so a fresh platform push never
   hides a stale sibling); its **cell** is ONE (`harnessB` empty — two cells would open two PRs),
   carries `pr-open` on PATH (ADR-157; agent-session.sh's `AGENT_PR_OPEN`) and, when the brief
   reads a database, the basic-auth Secret `cellPgSecret` as `PGUSER`/`PGPASSWORD` — a NAME
   rendered to in-namespace secretKeyRefs, the RETRO_GH_SECRET shape; reach is the stack's
   (`fixer.egress.ownServices`). Data a series reads is caller text: counts and rule predicates
   travel, row text never does — not into the report, the PR or an issue.
   **⚖ PRIORITY FLIPPED (operator, 2026-09-01): stack retros are wanted MORE than further
   platform rounds** — stack goals carry the deeper business logic and kind-e2e testing
   complexity, and their dynamic differs from the platform's machinery-defect stream. The
   platform series continues on its cron as the baseline; build effort goes to the first
   stack graduation. Same-ruling cost note: reviews cost more than worker rounds
   (chainless-redesign.md cost-rethink direction 4's ROI sequencing), so retro attention
   ranks by the cost model (PR#1127), not by worker-round counts.
   **Seeded headline for the first stack brief (same sitting):** does the cheap-worker tier
   create more CHURN on stack work than on platform work — review rounds + seat-fix
   interventions per merged issue, total-cost ranked? The hypothesis's shape, stated for the
   brief to test rather than assume: platform work is mostly jail-built on strong
   pre-existing context (argo/k8s — mainstream, well-documented); stack workers do custom
   NEW development, wiring components without the big picture in their build context — and
   the seat has already fixed defects neither worker nor reviewer caught (unmeasured;
   teething-era instructions). Second seeded question, from the riigiteataja sighting
   (research-and-specs.md §Research precedes the Goal): how much of the ranked pain is
   UPSTREAM of the workers entirely — contract-unknowns a recon mission would have removed?

The two r4 lane defects shipped with the same wave (PR#620): the cell report-marker self-check
now runs a ≥20-content-line floor via `agents/retro-report-floor.sh` (ONE helper, three callers
— self-check, harvest, `--review`; caller-declared `log|report` mode so a marker-less raw
transcript can never pass as a report), and the swapped-cell cross-review refuses an
under-floor report before dispatching a paid ride at it.

**A retro process change with a platform half and a per-repo half files as one issue PER
repo, never as a clause delegated to "the next recipe touch" (r4 F3).** The contrast is
measured: every r3 change that got its own per-repo issue landed within a day (circles#77/
#78); the one delegated to "the next recipe touch" was missed by that very touch (#257's
recipe half — commit 8bc4ecb edited the exact file and did not carry it).

**A round's process-change batch binds under ONE round container — stint-kind (operator
ruling 2026-08-26, homelab#949 is the shape).** A retro round is epic-shaped: a bounded
original set (the report's batch), a possible defect tail, and a natural closeout moment.
Whoever files the batch (the seat today; the harvest shell if the lane ever self-files)
mints a label-inert parent (`retro-batch: <series>-rN` — never `task/goal`, never `agent/*`)
and binds each filed issue as a native sub-issue; the children still ride their own lanes
individually. The lineage contract's rules apply unchanged
([issue-authoring.md](issue-authoring.md) §The lineage contract) — a defect in a batch fix
binds to the round, and close = tree-empty at a sweep. The closeout READ is free by
construction: the next report's predecessor-scoring (step 4 above) already judges the batch,
so the sweep after it is the earliest close. r1's batch was bound retroactively (#949);
"standalone (retro process-change batch)" body lines are superseded by the container from r2 on.

**Cadence status (corrected 2026-08-11):** unsuspended 2026-08-03 — but the lane had NEVER run
end-to-end until 2026-08-11: five latent bugs (guard busy-probe read kubectl's stderr as pods;
missing `AWS_REGION` in tsenv; harvest artifacts root-owned; a whole-ledger 146KB brief blew the
128KiB per-argv cap; `tee` ate cell death), each one step deeper, each invisible until the prior
one fell — the "unsuspended ≠ ever ran" class, caught by the FU-058 belt's first firing. Run 3
delivered 2026-08-11 (hand-fired, SINGLE cell — cell-b died pre-ride misclassified clean,
homelab#248; report merged: `retros/2026-08-11-oracle-r3-context.md`; its process-change batch
filed+queued: homelab#256-259, circles#77/#78, oracle-fleet#258). **2026-08-17 = the first
unattended fire, and it FIRED** (PR#454: the opus cell delivered a full report — predecessor
scoring, three new ledger blind spots, a proposed replay gate; the deepseek cell delivered an
empty template, the self-check gap in §The split); the swapped-cell cross-review is still
unrun and must skip the empty report. Standing lane bounds from the
first real pass: the brief is a bounded worst-K ledger slice (never the whole ledger), and the
cell pipeline runs `pipefail`. **The platform-series build wave landed 2026-08-19** (the #587
stint: rename + ride-ns guard #623, fleet read token + KPI drop #619, content floor #620,
RetroReportOverdue restart-gap hardening #623). The first unattended platform fire (Mon
2026-08-24) FAILED (the 529 storm + the #861 cell-model collapse, fixed PR#864); the re-fire
DELIVERED platform r1 2026-08-25 (PR#918; batch #927–#932); the series has run weekly since —
r2 2026-08-31 through r15 2026-12-07, both cells each round ([`retros/`](retros/)). FU-058 was
archived 2026-11-23; the per-stack series is homelab#3715. Its other legs (ledger emitter gaps —
brief-v2(b) + r4's three blind spots — and MCP transcript slices) have no tracker home now.

#### The multi-model pilot — what runs 1–3 taught

The retro was chosen as the **first multi-large-model tryout** (operator direction 2026-07-25): N
models over the SAME worst-K ledger slice in parallel, then a **cross-review** round where each
critiques the others' reports and the human reads the critiques. It is the safest arena for it —
read-only inputs, human-gated outputs — and the task shape is the FU-095 reasoning/audit tier.
Runs 1+2 are in [`retros/`](retros/); the brief they produced is
[`retros/BRIEF.md`](retros/BRIEF.md) + [`retros/CROSS-REVIEW.md`](retros/CROSS-REVIEW.md), driven
by `agents/retro-session.sh`. The routing evidence harvested for FU-095:

| Cell | Verdict |
|---|---|
| deepseek-v4-pro, hy3 | the **audit tier** — opus-adjacent grounding at $0.02–0.08 |
| kimi | useful **wide-net second reader** |
| gpt-oss-120b, nemotron-super | **fabricators** on evidence work — do not use for audit |

Three lessons that still bind the brief:

- **Fix the emitter before adding tools.** The cross-run "could not verify" items were mostly
  **ledger gaps, not access gaps** (`reviewer_rounds=0` despite real rounds, `wall_time_s` not
  decomposed active/idle, an undefined `retry_storms` taxonomy, $0.00-vs-untracked cost
  ambiguity). Prometheus/Grafana access was never the blocker — no report was blocked on metrics.
- **Give the retro read access to the harness source it is asked to improve.** 6/9 models flagged
  naming targets they could not read, and the fabricators invented APIs exactly there.
- **Ask about task GRANULARITY** — which worst-K tasks should have been ONE bigger-model task (or
  a subagent fan-out) instead of chunks, and which chunks needed rework at integration.

**The run-3 shape is the standing design** (composition-axes frame; as-run 2026-08-11 only cell A
executed, homelab#248): two rides off the SAME agent-base image and the SAME committed `BRIEF.md`
— one claude-harness subscription cell, one goose-harness OpenRouter cell — then cross-review with
the **cells swapped**, so rotating them run-over-run separates **harness effect from model effect**
on the FU-057 ledger axes (which doubles as FU-095(b) evidence). Tooling parity is structural:
agent-base ships every harness plus the full toolkit, so retro-er and reviewer are freely mixable.
Standing guardrails: outside the fixer namespace and WIP slot, bounded output tokens, reports land
in `docs/agents/retros/` via PR, the retro token is the stack jail's read-only REPOS boundary, and
**each OpenRouter cell rides an ephemeral key it mints itself** — `retro-session.sh` applies an
`xs`/$0.50 `OpenRouterKey` per (run, cell) and refuses the ride if the operator does not stamp it
(homelab#270). The cap is the lane's own measurement (an audit cell costs $0.02–0.08) × the
estimator's ×2.0 buffer, NOT `estimate_budget.py`'s band — that band models a fixer round and would
cap nothing at ~$0.54. Before #270 the key was an operator step with a warning behind it, and the
ride fell back to the stack FIXER's standing budget key — which is what run 3's dead cell-b spent
a provider retry against.

**On the gateway (FU-270, operator ruling 2026-11-01): the cells stop naming models.** A cell is a
harness (`retro-argo.yaml` `harnessA=claude`, `harnessB=goose` — the ride command is
harness-literal, so the harness narrows each admission to its dialect); on the platform stack each
is ONE `POST /sessions` admission for role `retro` (caller `agent-coordinator:agent-coordinator`,
bound into the ride namespace), and the gateway picks the model per role/tier. The harvest names
each report after the model its session was SERVED — read off the cell's ride log, from the
admission's dispatch line — so the report filename and the published ledger key carry it. The
controlled two-model comparison above is given up: two admissions may be served one model, and the
report names record that instead of forcing them apart. Off-platform stacks, and a platform
admission refused before any request or failed closed (FU-270: transition fallback), ride the old
proxy on the harness's transition model (claude → opus, goose → deepseek-v4-pro;
`agents/retro-session.sh`).

## Part C — the attention layer v1: derived-class export, board --machine, standing belt (#892)

**Leg 5 of container #628.** The scan classifies every issue/PR it sees; that classification was
consumed only as ephemeral report lines in workflow logs. This leg makes it consumable state.

### C1. Item class series (emitter)

`coordinator-scan.sh` now includes `item_class_push()` — a function that pushes
`agent_item_class{repo,item,class,who} = 1` and
`agent_item_class_since_timestamp_seconds{...}` to the pushgateway (job `agent_board`),
grouped per namespace exactly like `agent_scan_phase_*` (homelab#283). Group-replace per
tick: closed items drop off at the next tick, and a quiet tick emptying the group is not a
health signal.

**Class taxonomy (v1, low-cardinality enum):**

| class | who | meaning |
|---|---|---|
| `riding` | machine | A worker pod is actively riding this issue |
| `phantom` | machine or operator | `agent/in-progress` with no live ride (`machine`: the scan sends it again), or `agent/review` with no open pull request (`operator`) |
| `strike-held` | machine or operator | C4/C5 goal-child held: on strike evidence, undecidable state (`operator`), or because its machine block does not parse (`machine`, the old script only) |
| `parked-blocked` | machine or operator | `agent/queued`, held by an open native blocker. `machine`: the scan's reads show that the loop moves every blocker next, its open pull requests included; `operator`: anything else (SCAN-SIGNAL-CLASS, `islands/scan/specs/signals.md`). A stack the old script scans gets `operator` for every wait |
| `parked-infeasible` | machine or operator | `AGENT_INFEASIBLE` — re-scope needed (`operator`), or a pull request with a merge conflict the scan queued a session for (`machine`) |
| `arbitrate-standing` | operator | Escalated to human — `agent/arbitrate` |
| `queued-held` | machine | Held by in-progress footprint |
| `queued-held-by-ghost` | operator | Held by a phantom/infeasible blocker — the blocker's liveness is the question |
| `queued-held-malformed-block` | operator | Queued issue whose machine block does not parse — repair the body |
| `queued-ready` | machine | Dispatchable — next tick |
| `deferred-capacity` | machine | Held by WIP ceiling |
| `footprint-held` | operator | Queued issue held by an in-progress issue's `Touches` (ADR-097 intersection) |
| `cap-held` | operator | Queued issue held by the per-base PR budget cap (`REPO_PR_CAP`, machine-flowing PRs only) |
| `blockpark` | operator | Queued issue held by the codeowner-parked PR budget (`REPO_BLOCKPARK_CAP`) |
| `ci-red-held` | machine | Armed red PR held by the ci-red clause's fleet-class hold — the red is master's or a sibling-ruled infra/environment fault (homelab#1909); releases when master greens / the 24 h window lapses |
| `guarded-path` | operator | Pin-only guarded path — operator push needed |
| `orphan-unarmed` | machine or operator | Open PR that does not move by itself: the scan queued a session (`machine`: an un-armed major, or an armed one of the `deps-review` and `automerge` lanes), or arm or park it (`operator`; no writer gives this today) |
| `container` | machine | Goal container: its decomposition or a checkpoint is due |
| `backlog-aggregate` | operator | Suitable-unqueued backlog (ADR-109: count + oldest, never per-issue) |

**Hold-chain propagation rule:** a `queued-held` item whose blocking item is itself
`who=operator` (ghost / merged-held / parked) becomes `queued-held-by-ghost`,
`who=operator`. A hold is only as legitimate as its blocker's liveness.

### C2. board.sh --machine mode

`board.sh --machine` renders the key=value line grammar from the derived classes in
Prometheus (never re-derives them board-side — the one-computer rule):

```
board v1 scope=stack:platform ts=<iso> sources=labels:live pods:live derived:tick@<iso>
who=operator class=strike-held id=homelab#833 pod=none since=7h30m next="verify goal branch, then close or re-queue"
who=operator class=queued-held-by-ghost id=homelab#834 since=7h30m note="held by phantom/infeasible blocker"
who=machine  class=riding id=homelab#889 age=6m
who=operator class=phantom id=homelab#issue-835 since=7h30m note="agent/review with no open pull request — check for a merged one, then close or re-queue"
who=machine  class=phantom id=homelab#issue-836 since=7h30m note="agent/in-progress with no live ride — the scan sends it again"
who=operator class=parked-blocked id=homelab#issue-837 since=7h30m note="agent/queued, waits on an open blocker the loop is not seen moving — look at the blocker"
who=machine  class=parked-blocked id=homelab#issue-838 since=7h30m note="agent/queued, waits on an open blocker the loop is moving — nothing to do"
who=machine  class=container id=homelab#issue-840 note="goal container — its decomposition or a checkpoint is due"
who=operator class=backlog-aggregate id=homelab/aggregate note="suitable-unqueued backlog"
```

**Rules:**
- One line per item; anchored key=value tokens (the `AGENT_STRIKE:` culture)
- Rows carry the join verdict + next action so no follow-up query is needed
- Every row prints the `who` its series carries: the scan decides whose move an item is, the board
  never decides it a second time. The note belongs to the class and its `who` (the one `case` in
  `agents/board.sh`); a pair the table there does not know prints with no note
- Stable sort: who, class, repo, item
- Freshness header is line 1
- `--scope goal:<n>` resolves tree membership from the exporter's `goal_descendant_info`
  series — never a fresh recursive API walk. It lists the issues of the goal's own
  repository only: the series holds no pull request and no member in another repository; both are
  on the stack's board, and the output says so. A query that failed, or a scan that has pushed
  nothing, is named, never shown as a goal with nothing waiting

**Prometheus endpoint:** in-cluster `http://kube-prometheus-stack-prometheus.monitoring.svc:9090`;
from the jail `https://prometheus.teststuff.net` — the script must work in both (env-picked,
the responder-runbook pattern).

### C3. The belt: AgentAttentionStanding

PrometheusRule `AgentAttentionStanding` — `who="operator"` rows standing > **4h**. Slow by
design: an active seat drains the board long before it fires; this exists only for the no-seat
case. The annotation links to the BIG PICTURE (the Grafana attention table, or
`board.teststuff.net` once leg 6 lands) — **never an individual issue**. Description is a
symptom, not a guessed cause. The `for: 1h` window is reset by deployments (pushgateway
redeploy silences the timer), accepted because the design is slow enough that a reset window
is tolerable.

### C4. Replay-pinned fixtures

Two fixtures commit the behaviour:

- **`item-class`** (actions mode): pins the `item_class_push()` function — the curl call,
  the metric names and labels, the group-replace URL, and the three degenerate paths (no
  gateway, no pod identity, gateway refuses). The fixture's bridge exercises the #833
  counterfactual (`held-merged-unlinked who=operator`), the #834 scenario
  (`queued-held-by-ghost`), a riding row, a container row, and a backlog-aggregate row.
- **`board-machine`** (suite mode): pins the `--machine` output grammar against a synthetic
  Prometheus response carrying the same five classes. Asserts the stable sort, the header
  line, and the absence of human board sections.

## Part D — the loop's own KPIs (homelab#3728)

The loop's own numbers, each with a target. Each is a recorded series in the `agent-loop-kpi`
group of `argocd/resources/pushgateway/prometheusrule.yaml`, one sample per project (the
repo a ride works on). An alert (`triage: dig`) fires when a series has missed its target for
the alert's hold time; the [deep dig](roles.md) reads it, and a `cause-found` finding that
names the alert is an input of the agent-loop island's intake sitting (the alert names match
the island's pattern `Agent[A-Z]` in `islands/intake/scripts/intake-select.sh`).

| KPI | series | target | when named (7 d to 2026-11-24T06:39Z) | alert |
|---|---|---|---|---|
| worker rides that ended without a run record | `agent_loop:rides_unrecorded:count_7d` | at most 1 | homelab 0 of 57, oracle-fleet 0 of 23 | `AgentRidesUnrecorded` |
| issues done within two worker rounds | `agent_loop:issues_within_two_rounds:ratio_7d` | at least 0.60 | homelab 0.838 (31 of 37), oracle-fleet 0.833 (10 of 12) | `AgentLoopRoundsBelowTarget` |
| queued issues that left the queue within 4 hours | `agent_loop:queued_within_4h:ratio_7d` | at least 0.60 | homelab 0.907 (39 of 43); oracle-fleet under the floor (7 of 9) | `AgentLoopQueueWaitBelowTarget` |

`agent_loop:rides_ended:count_7d` is the denominator of the first row. A share has no sample
while its floor is not met (10 issues in the 7 d). A target moves in the rule and in this
table in one PR.

What the series do not see:
- A round is a worker round. A round after the first is a PR that came back — changes
  requested, or a red check — so the share is the closest series to "review rounds per PR"
  that exists: reviewer runs push no `agent_run_total`.
- The rounds share does not ask whether an issue is done. Every issue with a worker run
  pushed in the 7 d counts, and one still on its first or second round reads as within two
  rounds until a third is pushed.
- The rounds share has no sample for an hourly evaluation that lands on a Pushgateway roll
  (one scrape without `agent_run_total`), and `AgentLoopRoundsBelowTarget` then starts its
  6 hours again. The unrecorded count is bridged over that scrape; the share is not.
- An issue still queued and under 4 hours counts as within target: the numerator checks how long
  it has carried `agent/queued` so far (`<= 48` five-minute steps), not whether the label has
  gone, so `agent_loop:queued_within_4h:ratio_7d` reads optimistic for the trailing 4 hours.
- A ride is matched to its record by project, issue and round. A round that is dispatched
  twice (a strike, then a re-dispatch) shares one pod name and one record key, so a second
  death behind a first record is not counted.
- Queue time is every 5 minutes an issue carries `agent/queued`, whatever holds it (the WIP
  cap, a footprint hold, a `blockedBy` edge). A poll of the exporter that fails leaves those
  minutes uncounted.
- The exporter lists the first 50 open issues per repo that carry an `agent/*` lifecycle
  label (`argocd/resources/github-exporter/github-exporter.py`, `agentIssues`). A queued issue
  past that page has no `github_agent_issue` series and its wait is not counted (open at
  naming: homelab 37, oracle-fleet 2).

## Rollout

- **P0 (blocker)**: bucket + manifests + the three capture hooks. Fire coordinators after this —
  everything later can analyze retroactively *because* P0 captured the raw material.
- **P1**: viewer Deployment + PR-comment task link. **P2**: facts reflex + dashboard (FU-057).
- **P3**: retro brief + first hand-supervised run, then a CronWorkflow sibling of the review reflex (FU-058).
