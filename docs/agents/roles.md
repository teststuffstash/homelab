# Roles — the role axis, inventoried

**This doc owns the role axis** from [`platform-and-stacks.md`](platform-and-stacks.md)
§Composition axes — one page for the three questions that axis raises: *what does a role consist
of, which exist, and what does a new one cost?* Written out of the FU-100 build and the meta-11
prod-outage role-gap analysis. The platform map (which role runs where) is
[`README.md`](README.md); per-role status is coarse here on purpose — the tracker and the cluster
are the authorities.

## What a role is

```
role = brief (recipe/rubric/skill)
     + boundary (ns, credentials, egress, write scope)
     + activation machinery:
         1. dispatch predicate   — WHEN does it fire (scan clause, reviewable check, schedule, alert)
         2. edge trigger         — emitter arm → Sensor dep → submit Workflow (near-instant path)
         3. backstop             — level-triggered cron that re-derives the edge's work
         4. idempotency keys     — atomic dispatch key + in-session self-guard
         5. capacity gates       — gateway admission / Argo semaphore, budget-capped keys
         6. breaker hooks        — agent/error exclusion, rounds-max, rate caps
```

The machinery outweighs the brief ~10:1 (count the reviewer below). Consequences, both proven:
standing up a new role is machinery design, not prompt-writing; and N "roles" that share
machinery are really **one machinery family × N briefs** — see §Lenses. Rendering a role
per-stack means the AgentStack Composition renders the *whole* machinery set (FU-080's
coordinate leg, FU-100's review leg — both changed zero prompts, zero images).

Four platform-wide design rules bound every brief (operator, 2026-07-27; the third
2026-09-01; the fourth 2026-11-23):

- **Elicit, don't inject.** Judgment roles get question-shaped briefs ("what breaks when this
  ships?"), not opinion checklists — keeps worker context lean and the model comparison
  (FU-095) uncontaminated. Opinions that must exist live in versioned lens sources (§Lenses),
  never inline in briefs.
- **Mechanism > advice > nothing.** A practice the platform can render (topology spread, probe
  scaffolds, chart defaults) becomes a Composition/chart-template default; the lens reviews
  only what can't be defaulted.
- **Prefetch, don't fetch — "grep > tool call."** Every deterministic read a ride would make as
  an LLM tool call (the issue + its comments, the review thread, the failing CI log, the branch
  log) is gathered by the LAUNCHER with cheap machinery before the pod exists and materialized
  into the ride (`/work/context/`, homelab#1175, #1205); a tool call costs prompt tokens, wall-clock,
  and — when it fails — an error-recovery turn, and a REQUIRED read that fails is a deferral
  before dispatch, never a ride that starts on half its directive (the #969 no-op, homelab#1069).
  A recipe's "first read X" line names a file, not a command.
- **The boundary is the permission; a brief's rule binds; silence forbids nothing** (ADR-172).
  The source, the operator verbatim (2026-11-23): *"read-only means you dont push. What you do in
  your own pod is your own business - if the platform has given you a writable disk then it is
  meant for writing. if devbox add works through a proxy then it is allowed because anything not
  allowed is forbidden. It should be in the platform principles."* Three statements:
  - **An explicit rule in a brief binds, even where no mechanism enforces it.** GitHub and
    Kubernetes permissions are too coarse to express every rule, and a proxy per rule is not
    wanted; the brief carries the rest, and a role obeys it.
  - **What neither a mechanism nor an explicit brief rule forbids is allowed.** The platform
    blocks what it does not allow, so a step the role's boundary lets through is an allowed
    step. A narrow word ("read-only", "GET") is read as narrow as it is written; a brief that
    says nothing about a thing has not forbidden it.
  - **"Read-only" on a role means it writes to no shared system** — no push, merge, label or
    other write to a repo, a cluster, a bucket or a tracker. It says nothing about the role's own
    pod: a writable disk there is for writing, and an install or a fetch that the pod's egress
    lets through is an allowed one. A step the boundary refuses is the answer; the role reports
    the step and does not route around it.

## Machinery families

| family | fires on | members (live) | members (planned) |
|---|---|---|---|
| dispatch-on-work | scan-emitted work unit (issue/PR state) | fixer; infra-fixer (FU-106 — detector + infra-enrich 2026-07-27, oracle-iac twin 2026-08-02; both -iac repos have merged rides) | |
| dispatch-on-event | reviewable transition (exporter edge) | reviewer + [lenses](#lenses-fu-101) | |
| dispatch-on-schedule | cron (level-triggered) | retro; prober (FU-102 — `probe-<stack>` since 2026-08-24) | audit-pass (FU-101 e-ITS) |
| dispatch-on-alert | Alertmanager firing | responder v2 (triage-first, GitOps-verbs) | remediation whitelist; selfQueue |
| dispatch-on-goal | a human-queued mission (research) / Goal issue | researcher (first mode proven E2E 2026-07-27 — sleep spec PR #38) | FU-090(c) auto-dispatch; meta-coordinator machinery (FU-086/FU-090) |

## Live roles

### fixer (worker)

- **brief**: per-repo `.agents/<class>.yaml` recipe (launcher-owned `--recipe`, never LLM-assembled — ADR-094).
  The brief is THREE layers — a platform-generated **environment card** (from the claim knobs) + a stack-owned
  **task-type brief** (`fix`/`build`/…) + **deterministic selection** (a `task/*` label). Design + division of
  labor: [`fixer-context.md`](fixer-context.md) (FU-114, born from the #48 no-docker autopsy, where a `fix`-only recipe and an unadvertised
  environment primed a `fixer.docker:true` ride to assume "no docker" — all three layers built since)
- **boundary**: fixer ns == repo; branch-scoped ~1h git token, budget-capped OpenRouterKey; per-stack egress CNP
- **machinery**: predicate = the scan's clauses (the [scan island](../../islands/scan/specs/switch-over.md); the old `coordinator-scan.sh` is the fallback) (queued-dispatch, c4c5, changes-requested,
  merge-conflict, unarmed-major; deps-closed FU-087, footprint-free (ADR-097 Touches: intersection)
  + REPO_MAX_WIP/REPO_PR_CAP ceilings, repo-dispatchable, capacity);
  edge = `/coordinate` doorbell (item units shipped — ADR-094/FU-086, archived; reviewer verdicts
  ride a Sensor fast-path); backstop = `coordinate-<stack>`
  cron; key = pod name `agent-<project>-<task>-r<round>` (atomic create, 2026-07-21); capacity =
  the gateway's admission + per-key budget; breakers = agent/error excluded everywhere, ROUNDS_MAX

### coordinator

- **brief**: `agents/coordinator/README.md` (loaded by absolute path; cwd = stack `mainRepo`)
- **boundary**: `<stack>-agents` ns as `agentstack-loop`, broker `role=coordinator` token;
  writes = labels/comments/merge via `gh` (+ W1 ⚑ gap-flags, ADR-086; W2+ = FU-059)
- **machinery**: predicate = the scan, as above (deterministic gate — no LLM on empty wakes);
  edge = `/coordinate` doorbell → `coordinate-perstack` routing (coordinate-argo.yaml); backstop =
  `coordinate-<stack>` */30 cron; key = `coordinator-scan` mutex + item-scoped dispatch (ADR-094);
  capacity = subscription semaphore (global) / gateway admission (per-stack); breakers = per TICK-LOG §Loop-safety

### reviewer

- **brief**: per-repo `.agents/review.md` rubric (+ lens attachments — §Lenses)
- **boundary**: distinct `homelab-reviewer` App (GitHub refuses the PR author's own approval —
  that blocks the worker approving itself, not other paths to an approval: the identity also posts
  the automerge stamp, which approves only on author + content, merge-path.md §The automerge
  stamp), broker `role=reviewer` token per-run; full-repo read
- **machinery**: inventoried guard-by-guard in [`merge-path-fsm.md`](merge-path-fsm.md)
  (MP-T03/T04/T08). predicate = reviewable (`review-reflex.sh`, on the platform stack the scan island's reflex: armed ∧ green ∧ (review_required
  ∧ ¬bot_approved_head ∨ reviewable_again)); edge = exporter POST → `review` Sensor → global +
  `review-perstack` triggers (FU-100, 2026-07-27); backstop = global */15 + `review-<stack>` crons;
  key = pod-label check + STEP-0 self-guard (deterministic-name key (repo, pr, head-sha8) —
  shipped 2026-07-27, MP-G02 closed);
  capacity = semaphore + gateway admission; breakers = verdict-count trip, agent/error, merge-commit staleness guard

### retro

- **brief**: retro brief (observability-and-retro.md Part B; cross-review cell contract)
- **boundary**: admitted by the gateway, no key of its own; must not hold the fixer WIP slot (FU-058 P3)
- **machinery**: backstop = `retro-session` CronWorkflow (retro-argo.yaml) — self-fires Mondays
  05:00 UTC (unsuspended 2026-08-03; ⚠ the lane's FIRST end-to-end pass was 2026-08-11, hand-fired
  after five latent bugs — FU-058; the PLATFORM series since 2026-08-19, the #587 [stint](chainless-redesign.md): stack
  param `platform`, ride ns from `agents/retro-project.sh`, fleet read token, report content
  floor); predicate = `minWindowTasks` level-trigger on the ledger rows emitted in the unpublished
  weekly window (FU-058 activity windows; a refused window rolls forward); no edge;
  keys/breakers inherit launcher defaults. Planned duty: harvests the local rules delta (§Lenses maintenance).

### scout (model-scout) — RETIRED

**Retired 2026-11-01**, superseded by the agent-gateway's entry canary + tier evidence
(`GW-CATALOG-OR` / `GW-MODEL-TIERS`, `gateway/scripts/canary-entrants.sh` —
[`gateway/README.md`](../../gateway/README.md)): new candidate models now enter through the
gateway's catalog, canaried per (model, provider) cell before they join a provider order. The
weekly `model-scout` cron, `agents/model-scout.sh`, its `scout-account` key and its replay family
are gone; design history stays in [`model-routing-history.md`](../spikes/model-routing-history.md) §M7.

### meta-coordinator

- **brief/state**: `agents/coordinator/TICK-LOG.md` (practice) + `meta-state.md` (in-flight chains)
- **boundary**: the operator's jail sessions — full context, human-gated
- **watch machinery**: the `agents/meta-*.sh` Monitor probes — jail tooling, not platform
  mechanism (operator ruling 2026-08-10); inventory + duties in
  [`../runbook.md`](../runbook.md) §Meta-session watch scripts, arming in
  [`meta-state.md`](meta-state.md) §Re-arm
- **machinery**: two of the three tracked pieces SHIPPED 2026-07-27 — the `arbitrate` scan
  clause (FU-086) and close-the-loop C6 + Follow-ups harvest (`merged-closeout`, MP-T10 /
  FU-090a) are loop-owned now; the incident lane grew machine belts the same day (blackbox →
  responder triage → FU-044 deterministic revert). Remaining meta-manual: FU-090 (b)
  spec-driven authoring + (c) goal decomposition, and everything the belts escalate.

## Lenses (FU-101)

A **lens** = the reviewer/advisor machinery + a different brief sourced from an **externally
maintained standard**, selected by a deterministic artifact-class predicate, advisory-first.
Staleness is outsourced (OWASP/RIA maintain content; we pin versions and treat a standard's new
release like a dep bump); the local delta (platform-specific lessons, e.g. paired rolls) stays
incident-evidenced in merge-path-fsm.yaml style — the retro role maintains it.

| lens | source (pinned) | selection predicate | first mode | status |
|---|---|---|---|---|
| k8s-prod | k8s production checklist class | `chart*/templates/` or manifest dirs touched, or diff adds a workload `kind:` | advisory | **LIVE 2026-07-27** (`agents/lenses/k8s-prod.md`) |
| helm | helm-best-practices | `chart*/` touched | advisory | **LIVE 2026-07-27** (`agents/lenses/helm.md`) |
| ASVS | OWASP ASVS v5.0 (May 2025, [asvs.dev](https://asvs.dev/)) | `gh pr diff` grep for auth/input/session/signature code and new route registrations (Go/Python/TS) | advisory | **LIVE 2026-08-24** (`agents/lenses/asvs.md`) — code-class predicate via diff grep, not paths; prefers quiet miss over false alarm. ⚠ Its chapter numbers are 4.0.3's, not 5.0's; it retires when the security reviewer exists ([spike](../spikes/security-review-in-the-loop.md)) |
| e-ITS | RIA e-ITS baseline | stack-level, scheduled audit-pass | audit report | banked, no owner (FU-101/FU-105 expired from the tracker; revisit with the IdP stack — 2026-10-14 ruling) |
| migration | upstream release notes + known issues (ADR-141) | label `major`/`deps-review`, or a lockfile-only diff crossing a major | **blocking by construction** | **LIVE 2026-09-27** (`agents/lenses/migration.md`, S9 homelab#1989) |
| gate-change | the gate-drift report (ADR-142 trial) | diff touches `scripts/` and the repo carries `scripts/gate-drift.sh` on its default branch | **blocking by construction** | **LIVE 2026-09-28** (`agents/lenses/gate-change.md`) |
| specs | the island's spec rows + CI evidence (ADR-155) | the SECOND identity's own tick ([`specs-reviewer.md`](specs-reviewer.md)), not `reviewer-session.sh` | **blocking by construction** | **LIVE 2026-10-16** (`agents/lenses/specs.md`) |

Mechanism (built with FU-101's first two lenses): `reviewer-session.sh` computes the diff class
in-pod (deterministic — changed paths + `gh pr diff` grep), fetches matching
`agents/lenses/<lens>.md` from the public homelab repo raw (platform-owned, no image rebuild),
and appends them to the system prompt after the project rubric. The advisory contract lives
INSIDE each lens file (`LENS(<name>):` findings are Follow-ups, never the verdict); fetch
failure skips the lens loudly. The per-stack advisory→blocking knob is rendered on the
AgentStack claim as `spec.lenses.<name>: advisory|blocking` (FU-101), sourced through
the same fail-closed claim read as the reviewer optout — zero extra cluster calls.
A lens marked blocking appends a `POSTURE: blocking` line to its fetched text so the
reviewer knows its findings MAY determine the verdict. Absent = every lens stays advisory — except
`migration` and `gate-change`, whose blocking posture `reviewer-session.sh` pins regardless of the claim.

Per-stack claim knob graduates a lens advisory → blocking. Audit-lane model rules (reasoning
tier allowed, dual-model worth it) were FU-095's (archived 2026-11-23 unbuilt; tiers are the gateway's GW-MODEL-TIERS).

**Posture ruling (operator, 2026-09-02 — the #818 verdict sitting): advisory is the designed
steady state for practice lenses.** Critical findings block regardless of lens posture — through
the rubric's blocking classes (lens-independent) and the deterministic belts (Gate-A
scan-secrets, the enforcing IAC-G04 sentinel) that own the security-critical classes outright.
`blocking` is reserved for lens classes the belts cannot reach (ASVS-shaped app-code findings),
graduated only after advisory signal exists. Growth direction: MORE lenses that trigger often,
never harder posture on quiet ones.

## Role machinery checklists (built + planned)

- **prober** (FU-102) — the **contract probe** role (glossary ruling: *canary* unqualified is
  a rail probe — the retired scout's, now the gateway's entry canary; the early "agentic canary" name is retired). Product-contract probes (oracle UC-1 probe-e2e is
  the proven brief); prod-read + report-only. **Scheduled leg BUILT 2026-08-07; FIRST FLIP 2026-08-24
  (platform stack, homelab#835)**: claim knob `spec.prober {enabled, schedule, model}` renders `probe-<stack>`
  (CronWorkflow, loop ns) running `<mainRepo>/.agents/probe.md` on the SUBSCRIPTION
  (operator direction 2026-08-07, platform roles ride the subscription). Every stack's prober parent
  is admitted by the agent-gateway (FU-270; homelab#5323), through the shared helper
  `agents/gateway-admit.sh` (one unbound prober session, harness claude, the gateway's model): a defer
  ends the tick, a refusal or fail-closed fails it with no probe run. The claim's `prober.gateway` and
  `prober.model` have no effect. `spec.prober.childRail: codex` (FU-270, operator ruling 2026-10-24)
  puts the brief's NESTED client on the gateway's codex rail — the pod (agent-base image) admits one
  more unbound prober session as its loop SA and hands the child its env; the outer session stays
  claude. The
  brief's artifacts (`PROBE_ARTIFACTS`) upload beside the report. no git/cluster writes by construction (operator ruling 2026-08-30). A feedback row filed through a stack's own MCP is a report into that stack's product sink — not a write to git or the cluster. Still
  missing: the post-deploy sync-succeeded edge, 🌱 issue filing (interim reader: the seat's
  [`/probe-read`](../../.claude/skills/probe-read/SKILL.md), scored in [`spikes/probe-read.md`](../spikes/probe-read.md)), (endpoint, digest) keying —
  and every stack brief but the platform's (`homelab/.agents/probe.md`, #835 — belt-gap
  framing: report what is broken AND unalerted; content shape still awaits the ≥2-projects
  rule). Detection belts stack: FU-099 blackbox (seconds, dumb) → prober (minutes,
  contract-deep) → responder; until a claim flips `enabled` (platform: 2026-08-24), a stack remains
  blackbox → *nothing* → responder and the alert lane carries the prober's load.

  **⚖ SUGGESTED IDEAS — operator thinking in progress (2026-08-08), NOT decisions. Do not build
  from this block; it exists so the flip-time design starts from the whole option space. The
  operator's framing question comes first: what is a PROBE vs an E2E TEST — what should run ONCE
  as a smoke gate on a change, and what deserves a cron? "The simplistic probe is not the
  solution to all problems" — don't reach for the probe hammer on every nail-shaped problem.**
  - **Sanctioned class: two MCP-attachment modes for an agentic probe** (Goal #1039). The
    probe session has two wiring modes, sequenced deliberately:
    **Class 1 — raw-HTTP** (zero machinery, tests the wire contract first). The brief carries
    everything; the session probes with raw streamable-HTTP JSON-RPC via curl — the meta-11
    shape. No MCP config, no client-library smoothing; arguably the stronger canary.
    **Class 2 — harness-attached** (behind the AgentStack MCP knob, tests what a real consumer
    experiences including client-side schema conformance). Rendered from the claim's MCP
    endpoint; the knob is referenced by issue (Goal #1039), not by field path — the field
    path's home is the XRD + `docs/agents/agentstack.md`.
    **Cell doctrine:** KPI cells are the census-derived consumer-assistant set, with pinned
    experiment arms per ADR-104 (deterministic slot draws on curated pools): explicit
    overrides, never routed.
  - *Probe vs e2e-test split (undecided):* oracle's `probe-e2e.sh` in kind mode is closer to an
    E2E TEST (deterministic serve leg, fixture corpus, asserts on transcripts) — a per-change,
    run-once artifact; the prober's cron probe is a CANARY against the LIVE contract (drift,
    corpus rot, cert/route breakage — things a merge gate cannot catch because they happen
    later). The boundary question: which assertions belong to the change (smoke, once, gate-ish
    but never merge-blocking per the 2026-07-24 ruling) vs to time (cron, report-only).
  - *Progressive delivery (operator sketch):* deploy a goal branch's serving artifact as
    `mcp-goal<N>.oracle.teststuff.net` — or main URL + a feature-flag header — and run the
    probe/e2e AGAINST THAT before the assembly merge, so acceptance bullet-4-style "live half"
    checks stop being post-merge operator chores. The specs-preview machinery
    (`specs-<pr>.oracle.teststuff.net`, torn down on PR close) is the existing precedent/donor
    shape. Open: per-goal endpoint vs header-based flag routing, teardown, and whether the
    probe that runs there is the smoke (once) or the canary (cron) flavor.
- **responder** (FU-103) — alert-triggered triage, **the ACUTE half since 2026-10-04 (ADR-148)**:
  the per-fingerprint lane takes `triage: now` alerts only; `dig` alerts belong to the
  **deep dig** bullet below, `none` to nobody. (Paused 2026-09-16 → 10-04 by a never-matching
  Sensor filter — FU-249 — and REPLACED rather than un-paused: the 2026-10-03 replay showed the
  old lane's 12/day budget binding either way and its sessions going to standing conditions it
  could only restate, [`../spikes/responder-week-audit.md`](../spikes/responder-week-audit.md)
  §2026-10-03.) **v2 LIVE + full-E2E-proven 2026-07-27 (triage-first —
  operator ruled issues must be triage-gated and stack-routed, never one-per-alert):**
  predicate = Alertmanager firing (fan-out route `continue: true` in
  `argocd/platform/values/kube-prometheus-stack.yaml` — was `tofu/monitoring.tf` before FU-136),
  **filtered in THREE TIERS, cheapest first (2026-09-17; `now`-only 2026-10-04)**: tier 0 = the
  route's one matcher `triage = "now"` — a `dig`/`none` alert costs no Sensor trigger, no
  workflow, no clone, and still reaches Home Assistant and Grafana; tier 1 = the in-pod
  `triage: none|dig` belt (ledger marker, no session, no daily-cap spend) which is the belt
  UNDER tier 0 rather than the mechanism; tier 2 = a session. **The test for `now` is `could a
  bounded in-cluster investigation, started within minutes, change what anyone does about
  this?`** ([`../patterns/observability.md`](../patterns/observability.md) §3 has the three
  values) — `triage: none` is the rule AUTHOR asserting that nothing can, where they know it,
  exactly as `platform_machinery` is declared at the rule site (the two compose: `triage: none`
  = *do not investigate*, `platform_machinery` = *investigate, but a human merges the fix*);
  the old `severity != "info"` matcher is subsumed (severity says how bad, triage says whether
  looking can help). The OPERATOR-QUEUE class is what the 2026-09-17 pass added — an alert
  whose remedy is an act only the operator can take by construction, so a session can only
  re-state the annotation: `CodeownerParkWaiting` (ruled 2026-08-12),
  `BlockingCodeownerParkWaiting`, `AgentAttentionStanding` (every class it counts is
  `who=operator` by definition), and the three GitHub spend/quota rules. ⚠ Two readers of the
  tier-0 predicate exist and must agree — the route and `agents/meta-alert-crosscheck.sh`,
  which would otherwise report every denied alert as stuck machinery; the pairing is asserted
  in `responder-behaviour-test.sh` §routing (which also asserts the Sensor carries no pause
  filter), and the same section pins two counterexamples so `triage: none` stays a judgment
  rather than a habit. A STOCK
  kube-prometheus-stack rule gets its label from the alert-relabel map
  (`argocd/platform/values/kube-prometheus-stack-triage.yaml`, 2026-10-03 — the chart has no
  per-alert label hook), and `prometheus-rules-lint` holds every rule to `none|now|dig`; the
  standing preference to scope or replace a misleading rule stands. **`KubeJobFailed` is the worked example, and it ended in a replacement**
  (`argocd/resources/job-health/`, 2026-09-17): 48 firing series in the 7 d to that date read like
  the loudest thing on the board, and the volume was name churn — a CronJob mints a new `job_name`
  per run, so one broken schedule bills one series per tick. The real defect was worse than volume:
  `kube_job_failed > 0` reads a Job OBJECT, not a schedule, so on a CronJob it clears only when the
  job fails ENOUGH MORE TIMES to age the object out of `failedJobsHistoryLimit` — or when a human
  deletes it. `garage-write-probe` runs every minute, failed twice, succeeded 776 times, and was
  still firing 13.5 h later. A routing deny would have hidden that from the lane while leaving the
  operator the same broken detector and the same hand-cleanup; replacing the rule fixed it for every
  reader. **The lesson is the order: read arrivals per SUBJECT before per series, then ask whether
  the rule says anything true — a deny is the last resort, not the first;**
  edge = Sensor `/alert` → `respond` WorkflowTemplate (`agents/coordinator/responder-argo.yaml`)
  — per NEW fingerprint one INLINE sonnet triage session — or, when one webhook payload carries
  several alerts with the same onset hour + host (the [deep dig](../glossary.md)'s key,
  `agents/deep-dig-select.sh group-keys`), ONE session for that group whose brief lists the
  siblings, each recorded `<date>|grouped:<leader>` (2026-10-20: one dead node's 15 pod alerts drew
  15 sessions) — whose cheapest-sufficient outcome is
  report-only → GitOps quick fix on the stack's -iac (revert/pin PR, CI-only lane auto-merges)
  → ONE inert issue on the stack's -iac/app repo → homelab only for platform namespaces or
  needs-platform (routing = alert namespace → stacks.json); backstop = none (alerts refire
  ≤3h); key = 24h fp ledger (`responder-seen` cm, namespaced RBAC) + fp-issue search belt
  + **DECIDED-ONCE** (2026-09-16, homelab#1733): an OPEN issue whose title names THIS alert and
  whose body carries a `fix-verdict:` line means the condition is already judged, so the re-fire
  lands as one rewritten `still-firing:` body line and spawns NO session. The ledger keys are
  per-UTC-day and so re-armed every midnight, which made a standing condition cost a judgment
  session daily — ~40% of the 2026-09-11→16 window's sessions, while 32 other alerts were dropped
  unread at the daily cap. Title-anchored, so a DIFFERENT alert class on one subject still triages.
  Two siblings in the same change: the REOPEN belt no longer undoes a HUMAN's close (#103 had been
  operator-closed and lane-reopened five times since 08-05), and the resolve leg's engagement test
  moved to REST `.user.type` — it had been testing the `[bot]` suffix against GraphQL, which omits
  it, so the bots-only auto-close could never fire on a thread carrying any comment (13 of 24 open
  🚨 issues were held open by it). Evidence + the build:
  [`../spikes/responder-week-audit.md`](../spikes/responder-week-audit.md) §The 2026-09-16 pass;
  capacity = Sensor rateLimit 6/min + subscription semaphore + the agent-gateway's admission
  (every triage; a stack outside its set as `platform`; anything but a dispatch is a WAIT that Argo
  retries — no other path) + a 12-sessions/day budget (`agents/responder-budget.sh`): a slot is taken
  before the gateway is asked, kept when it admits and given back when it does not, so a wait costs
  none of the day (#5328); breakers = one-issue-max, no kubectl mutations (one exception: starting a stack's fixed
  WorkflowTemplate the alert names, admitted by the start guard — [ADR-165](../adr.md)), no agent labels
  (inert, breaker #1), loop-smell → report-only stop.
  **Dispatch SPLIT from triage 2026-08-07 (FU-133 dispatch half):** the session's issue carries
  `fix-verdict: fix|report-only` (a diagnosis); the shell applies `agent-fix` (inert — the scan's
  dispatch precondition is `agent/queued` alone, ADR-122 (2), S8 #1432) and rings `/fix-verdict`;
  the `fix-debounce` machinery
  (`fix-debounce-argo.yaml`) judges the whole pending SET before any `agent/queued` lands —
  mechanism in [`iac-lane.md`](iac-lane.md) §"one root cause, N alert issues". This replaced
  the per-issue `selfQueue` knob (cb4ae5a, which dispatched same-cause issues in parallel).
  **Graduation dial BUILT 2026-08-24 (goal#818):** a claim-gated `responder:` block on the
  AgentStack XRD renders a scoped Role + RoleBinding per stack namespace, granting exactly the
  declared verb/resource pairs to the responder identity. **Default OFF, and enabling it does not
  by itself make the responder mutate anything** — a consumer must be wired to read the grant;
  report-only remains the posture, with every breaker intact. Escalation-check mirror:
  `argocd/resources/agentstack/rbac.yaml`. **Shadow answers typed + scored (2026-10-09):** the
  session's `REMEDIATION-WOULD:` line (leg 1, homelab#1274) is harvested by the shell into
  `finding.json`'s `remediation_would` field (leg 2), and `/board-sweep` scores every entry
  `right | wrong | unsafe` in [`remediation-would-scoreboard.md`](remediation-would-scoreboard.md)
  — stack alerts only count (#818 clause 3); the graduation criterion lives on #818.
  **Three lane gaps, all evidenced by the 27-issue corpus (2026-08-04 audit, FU-133):** the lane
  files one issue per *fingerprint* and correlates nothing (~19 of 27 issues were 5 root causes;
  one PVC produced 8 across 8 days); it has no state after "issue filed" (`send_resolved = false`,
  so a cleared alert leaves an open issue); and **ownership vs the -iac observation window is
  undefined** (IAC-G10 — [`iac-lane.md`](iac-lane.md) §Who owns a symptom).
  **Self-referential gate BUILT 2026-08-04** (`responder-argo.yaml`, deterministic — the alert
  label `platform_machinery: "true"` ∨ a platform namespace ∨ alertname `Agent*`): those alerts
  are capped on MERGING, not on working — the session may author a fix PR and have it reviewed, and
  must never arm auto-merge on it (refined 2026-08-04; the brief string in `responder-argo.yaml` is
  the binding rule) — and stamp `self-referential: true` on the issue, **because the
  alerts most likely to want a fixer are the ones that disable it** — the pod, the pull, the PVC
  attach, the git token or the CI runners it needs are the broken thing. Verified against 11 alert
  shapes from the corpus (7 self, 4 dispatchable).
  ⚠ **The LABEL key is the primary one** (homelab#239, 2026-08-11): the other two *infer*
  machinery from something else, so an alert derived from a **pushgateway** metric matches
  neither — `RetroReportOverdue` (no meaningful namespace, name not `Agent*`) passed the gate,
  took a `fix` verdict, was debounce-queued, and put a worker on the retro belt, which only the
  jail/operator lane can act on. **A rule AUTHOR knows the machinery fact and declares it at the
  rule site**, exactly as with `triage: none` — and the two compose: `triage: none` means *do not
  investigate*, `platform_machinery` means *investigate, but a human merges the fix*. Stamped only
  where load-bearing (an alert the namespace/`Agent*` belt already catches gains nothing and would
  change its own Alertmanager fingerprint); the pairing is asserted in
  `agents/coordinator/responder-behaviour-test.sh` §#239 against the real `PrometheusRule`s — the
  only place a dropped stamp can fail, since `manifest-lint` SKIPs both kinds involved.

  **POLICY_DENIED runbook — BUILT 2026-08-08 (homelab#125).** Before this, the lane faulted
  sessions for not following a runbook written down nowhere, whose only named tool
  (`devbox run hubble`) is a *jail* recipe — the `agent-coordinator` image carries no `hubble`,
  and `agent-read-infra` grants no `pods/portforward`. So a triage reported "cannot name the FQDN"
  three hours after a sibling session had named it. The two reads that actually work from the
  responder pod, both verified there under the enforced egress profile, cheapest first:

  1. **Prometheus, and it is usually the whole answer.** The drop metric already resolves names
     (`tofu/cilium.tf` sets `drop:sourceContext=namespace;destinationContext=dns|ip`), so
     `destination` *is* the FQDN whenever the DNS proxy knew it — hubble was never needed to
     answer "which destination was denied".
     `curl -sG http://kube-prometheus-stack-prometheus.monitoring.svc:9090/api/v1/query --data-urlencode 'query=topk(10, sum by (source,destination,protocol) (increase(hubble_drop_total{reason="POLICY_DENIED",source="<ns>"}[6h])) > 0)'`
     — in-cluster service DNS, **not** the LAN VIP (an LB IP is a `world` destination and only
     reaches Prometheus because pod→VIP is DNAT'd before policy evaluation,
     [`agentstack.md`](agentstack.md) §egress). Widen `[6h]`→`[24h]`/`[7d]` before concluding
     nothing is there; a bare-IP `destination` means the DNS proxy saw no name for it, which is a
     finding, not a dead end.
  2. **Hubble, for per-flow detail only** (port, timing, the exact pod) — exec it in a cilium
     agent, which carries the binary:
     `kubectl exec -n kube-system ds/cilium -- hubble observe --namespace <ns> --verdict DROPPED`
     (`pods/exec` is already granted). ⚠ That is **one node's ring buffer** — an absence is not
     evidence of no drops. Add `--server <hubble-relay clusterIP>:80` for the fleet, or name the
     node you sampled.

  RBAC moved once, narrowly: `cilium.io` `ciliumnetworkpolicies` +
  `ciliumclusterwidenetworkpolicies` get/list on `agent-read-infra` — the lane was asked to
  diagnose a deny without reading the policy that produced it. `pods/portforward` and
  `services/proxy` were asked for and **declined** (rationale in `agent-read-rbac.yaml`): the
  first is useless without shipping the CLI, the second buys a route that already exists.
  Two brief rules landed with it, both from the same night: **on a subject/fingerprint dedup hit,
  read the prior thread before re-deriving** (a predecessor's triage is evidence — cite its
  verdict or say why it is wrong), and **compose issue bodies with `--body-file`, never an
  interpolated `"$(…)"`** — that authoring bug spliced 360 lines of flow logs into #125's own body
  and ate every inline code span, deleting exactly the identifiers a fixer needs.
  **THE DECLARED WINDOW (FU-230 leg b, 2026-09-17)** — the [glossary](../glossary.md) term, and
  this section is its home. Leg (a)'s Alertmanager silences (`scripts/node-maintenance.sh`) match
  `node`, `instance`, the node's pod names and, on a zone node, the Garage health set. One class is
  beyond all four **structurally**: a rollout alert labelled by namespace + daemonset carries
  neither `node` nor `instance`, and the pod that goes Pending is minted AFTER the silence, so the
  pod-name arm holds only its predecessors. Live twice on 2026-09-16 — an `nx-01` reinstall leaked
  `KubeDaemonSetRolloutStuck` with all four arms armed, and wk-03's shutdown leaked
  `CiliumUnreachableNodes` ×11, DaemonSet rollout/misschedule ×8, `KubeNodeUnreachable`,
  `KubeletInstanceUnreachable` and `KubePodNotReady` ×4, silenced by hand for 8 h. Enumerating
  `daemonset=~…` arms per alert name is the losing game that sighting demonstrates, so the seat
  DECLARES the names instead (`agents/seat-window.sh` → the `responder-window` ConfigMap, opened and
  closed by `node-maintenance.sh settle/down` and `up`). It scopes by alert NAME and never by
  namespace, because a namespace-wide mute would have hidden the rf=3 rollout's REAL findings
  (garage-2 flapping, the write-probe 400s), and it silences nothing by itself — the alert still
  fires, still notifies, still shows in Grafana. An alert OUTSIDE the declared set triages at once,
  with the live window named in its brief, which is the other half of FU-230: 7 of the 9
  confidently-wrong writes in the 09-04→11 audit had a cause the seat made outside the cluster's view.
  **OWNERSHIP BY SILENCE (operator ruling 2026-10-09).** The name used to SKIP the triage outright,
  and three defects followed (2026-10-08/09): the record lapsed mid-window (`maintenance-window.sh
  open` declared a fixed 2 h; window 2 opened 18:59Z, lapsed ~20:59Z, ran to 05:21Z — the 04:57Z
  KubePodNotReady burst drew ~8 sessions); `close` deleted it at Ready, one `for:` too early (nx-01
  closed 13:44Z, KubePodNotReady on its DaemonSet pods fired 13:45–13:47Z → 4 sessions); and a NEW
  `now` alert inside a window was owned by nobody (the name muted the responder cluster-wide, the
  seat called it "not my lane"). Now a named `now` alert gets a **grace**: the respond workflow's
  `window-grace` step (no subscription semaphore — the semaphore moved from the workflow to the
  `respond` step for this) defers it ONCE for 10 min through its own exit-1 retry, and in that time
  the seat either takes it with a [window claim](../glossary.md) — an Alertmanager silence on its
  labels under the window's id (`maintenance-window.sh claim`; durable since FU-195's PVC), so it
  never reaches this lane again — or leaves it, and `respond` re-reads Alertmanager and triages it
  with the window (id, reason) in the brief. Only alerts a window NAMES wait (the narrower scope):
  an unnamed one is by the seat's own declaration not expected fallout. Under ADR-148 every `now`
  alert carries pod/node/instance labels, so a silence can match it; the label-less class above is
  `dig`. The record is a **lease**: the seat's watch (`maintenance-window.sh renew`, and `check`)
  pushes `until` and the claims' `endsAt` forward, so a dead seat lets both lapse; `close` sets
  `until` = now (the reconciler/apply-loop mutex releases at once), stamps `closed_at` and keeps a
  triage-only **tail** (`tail_until`, 20 min ≥ the longest `for:` of the `now` alerts a window
  produces) during which names still grace and claims stay up; node/host-maintenance tail their
  silences the same way and re-silence the node's current pod names. Closed and lapsed records stay
  ≥ 4 days as history (the deep dig reads them as onset context). Mechanism: `agents/seat-window.sh`
  header; skill side: `.claude/skills/maintenance-window/SKILL.md` §Arm the watch.
  **A PERSON'S CLOSE DECIDES TOO (2026-09-17).** DECIDED-ONCE (#1733) keyed only on an OPEN issue,
  which left the worst hole of the pair: the operator closes a standing condition's issue — the
  strongest possible *I have decided, stop* — and the next UTC day finds no open record, runs a
  full session and files a NEW issue against that close, daily, for as long as the condition stands.
  The reopen belt does not help; it stops the closed thread being REOPENED, so the session files a
  fresh one instead. The 7-day-lookback reboot rules are the shape (`NodeRebootingRepeatedly`,
  `changes(node_boot_time_seconds[7d]) >= 3` — it fires for a week after two reboots and nothing
  about it changes). So the same title-anchored + `fix-verdict:` predicate runs over CLOSED threads,
  a close by a **User** (REST `.actor.type`) decides the condition, and NOTHING is written — the
  thread is the human's and it ends closed. Shelf life `RESPONDER_HUMAN_CLOSE_DAYS` (14): past the
  longest lookback any rule here uses, short enough that a re-emergence buys its session back.
  **CAPTURE (FU-210/FU-231, 2026-09-17):** the lane was the one role outside §A1 — a triage that
  filed no issue left NOTHING, and the 2026-09-03 forgejo-pg-1 session is the measured cost (subject
  marked triaged, nothing filed, the probe lane deferring to it as COVERED, the alert standing 8 h).
  Every session now writes `homelab/alert-<fp>/responder-r1-<ts>/` — input alert, `triage.log`,
  the transcript, an A1 manifest and a typed `finding.json` — with the write-only bucket key, before
  the post-session belts, degrading loudly rather than failing. **A recurring report-only class is
  consumed:** findings that filed nothing but carry a `remediation_would`, on an island's alert or a
  ride of an island's issue, reach that island's intake sitting as one input per alert + namespace
  once they recur — the rule and its floor live in
  [`intake-select.sh`](../../islands/intake/scripts/intake-select.sh)'s header (`--source dig`, FU-320);
  the responder itself still files nothing for them.
  Gate for all of it: `bash agents/coordinator/responder-behaviour-test.sh` (kubeconform SKIPs both
  resources in `responder-argo.yaml` — `argoproj.io` has no schema, so `manifest-lint` validates
  none of this shell).
- **deep dig** (ADR-148, FU-249 step 4) — **BUILT 2026-10-04**: the SCHEDULED, GROUPED half of
  alert triage, taking every `triage: dig` alert the responder no longer sees.
  predicate = the digest `agents/deep-dig-select.sh select` builds (deterministic shell, replayed
  by `agents/deep-dig-test.sh`): a `dig` alert that has STOOD ≥ 6 h on Alertmanager or RECURRED on
  ≥ 3 of the last 7 days (Prometheus's `ALERTS` series, one instant read per day — a stock-chart
  name carries no `triage` there, so it is resolved from the relabel map as Alertmanager would;
  recurrence is counted per (alert, subject), never per alert name, and a name recurring only across
  subjects is not dug: the digest lists it in `spread`), and
  that NOTHING already explains — a declared window naming it, an OPEN issue anywhere in the org
  whose title names it, an explicit `dig-explained: <Alert> — <reason>` line inside an open follow-up
  item or in the seat's meta-state (a bare mention explains nothing in either — a wind-down's
  standing-alerts list, 2026-10-12; a follow-up's passing "Next: read <Alert>", 2026-12-29), or a dig finding
  for the same (alert, subject) within 7 d (keyed on the `members` the harvest stamps on each
  finding from the run's own digest — never on the session's free-text `alerts`). The explained set is RECORDED in the digest with its
  reason, so the session reads the record instead of re-deriving it; each selected alert also
  carries its newest earlier findings (`prior`, header step 5), which the session confirms or
  refutes rather than rebuilds. An issue, follow-up or
  meta-state explanation is not permanent: when the alert has stood through the whole lookback, or
  is quiet now but recurred on most of it, and no dig has looked at it for a hold period, it is
  selected as a **re-test** group carrying
  the record, which the session tests against live evidence (rule and constants: the selector's
  header, step 3b; FU-249). Fresh groups rank ahead of re-tests under the group cap. The subject is the responder's
  own cascade, extracted from `responder-argo.yaml` at run time (one home, pinned by the responder's
  fixtures), and an alert, firing or quiet, whose subject is `alert:<name>` also carries the series'
  identity labels (`alert:<name>{k=v,…}` — one key for both candidate sources); grouping is by ONSET (hour bucket) and HOST — the two correlation keys the 2026-10-03
  audit named ([`../spikes/responder-week-audit.md`](../spikes/responder-week-audit.md)
  §2026-10-03: every real win of the paused week was a standing alert the seat had seen for days,
  each needing 20–50 tool calls); at most 4 groups per run, the rest deferred by name.
  edge = the `deep-dig` CronWorkflow (`agents/coordinator/deep-dig-argo.yaml`), daily 03:30Z, ONE
  session per run on the subscription semaphore, the responder's model route (`role: responder`,
  `lane=dig` in telemetry). key = the prior findings, read back from the bucket with the READER key —
  the one lane whose state may live in the bucket, because its key can read (the responder's cannot,
  FU-231). outcome = a `dig-finding/v1` record PER GROUP (verdict `explained | unexplained |
  cause-found | fix-proposed`, cause, evidence with the reads named, recommendation, `TOOL_GAP`
  lines) uploaded beside the digest, brief, transcript and manifest under
  `homelab/dig-<date>/dig-r1-<ts>/` ([`observability-and-retro.md`](observability-and-retro.md)
  §A1) — FU-231's consumer leg: NO issues, NO comments; a PR ONLY where the fix is mechanical,
  in-diff and on a file the bot reviewer can merge. reads = Prometheus + Alertmanager in-cluster,
  Loki in-cluster with the tenant header (the in-cluster agent read that
  [`../loki-tenancy.md`](../loki-tenancy.md) §Tightening says must land its three moves together —
  open on FU-249), kubectl READS under the coordinator SA (the brief names no
  permission: [`agents/kube-reads.sh`](../../agents/kube-reads.sh) lists the SA's reads when the brief is
  rendered, with the `kubectl auth can-i` check for anything else, and after them every CHANGE RBAC
  grants the SA — any verb other than get/list/watch, cluster-wide and per namespace, read from
  `auth can-i --list` in every namespace, with the sentence that a listed grant is not permission to
  act; the same output is the responder's and island intake's kube paragraph; a read it cannot make that
  mattered is a `TOOL_GAP` line), gh, the fresh clone. belt =
  `deep_dig_*` gauges (job `deep_dig`) + `DeepDigStale` (2 d, restart-gap hardened like
  `RetroReportOverdue`); `meta-alert-crosscheck.sh` names the firing `dig` set once per sweep as
  `routing-dig`, never as untriaged machinery. What the seat reads: the findings in the bucket
  (`devbox run garage-s3 s3 ls s3://agent-transcripts/homelab/` for the `dig-<date>/` prefixes); what
  each finding BECAME — intake's ruling, the issue, its merged PR — is the Responder dashboard (uid
  `responder-budget`), fed hourly by [`triage-outcomes-argo.yaml`](../../agents/coordinator/triage-outcomes-argo.yaml)
  (fate vocabulary: `agents/triage_outcomes.py`), the responder's and the probe's records beside it. **Island findings are consumed:**
  a `cause-found` finding whose text names an island (`gateway/`) is a `text:` input to that
  island's intake sitting — [`island-intake-argo.yaml`](../../agents/coordinator/island-intake-argo.yaml),
  daily 05:00Z, brief [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md) — which folds, files and queues
  it (FU-320); the dig itself still files nothing.
- **researcher/planner** (FU-105) — **LIVE** (first mode) — spec/requirements research. dispatch-on-goal (a human-queued
  MISSION issue, FU-090(c) shape); reasoning tier + dual-model review (FU-095 rules); output =
  spec PRs through the codeowner gate. **Boundary is the new piece: open-web egress** — a
  `research` egress profile (proxy-logged) or claude-harness server-side WebSearch; safe because
  the pod holds no cluster creds and a spec-branch-only git token. Consumers in order: sleep
  spec retrofit (FU-095 prerequisite), IdP greenfield (whose EITS output seeds the e-ITS lens).
  **First mode BUILT 2026-07-27:** sleep-tracking `.agents/research.yaml` (recipe: specs/-only
  boundary, un-armed PR = the human gate until a CODEOWNERS ruleset exists, FU-069 breaker),
  the then-`goal` label (retired, FU-163) + mission issue sleep-tracking#36, claim `claudeTier: true` (sleep-iac#21), egress =
  claude server-side WebSearch (no dial change — WebFetch stays blocked and the brief says so).
  Dispatch is operator-manual until FU-090(c) graduates; git token is the standing per-repo
  broker token (branch-scope narrowing = an open hardening dial). **Proven E2E 2026-07-27**
  (sleep spec PR #38: 17 ⚖ + 9 suspected bugs, dual-model reviewed, human-gated). The un-armed
  gate is now launcher-owned: `--no-arm` auto-derives from a `research*` recipe →
  `AGENT_ARM_PR=0` (agent-runtime), and the C9 re-arm belt skips `research/*` branches — **into
  the default branch only** (2026-09-04): a research ride whose `Base:` is `goal/**` ARMS, because
  its human read is the goal's assembly, not the fix→goal hop
  ([issue-authoring.md](issue-authoring.md) Goal card rule 10).
  Vocabulary (FU-163, rename executed 2026-08-23): a research MISSION is not an ADR-102 Goal —
  research PRECEDES the Goal (it prepares the contract the Goal then implements). The historical
  bare `goal` dispatch label no longer exists and never had a machine reader; `mission` is the
  reserved future label. Process home: [`research-and-specs.md`](research-and-specs.md).
- **infra-fixer** (FU-106) — **LIVE** — the -iac devops role. Works the **-iac wrapper layer** (charts stay
  target-agnostic); input = `values.schema.json` diff (the typed infra delta), fulfillment =
  enriched **bump PR** (chart pin + claim change in ONE -iac commit — atomic at the deploy
  boundary, the meta-11 paired-rolls rule generalized); mechanical (schema-valid, within the
  FU-093 quota) rides the ADR-084 CI-only lane, judgment stays codeowner-gated. Hard boundary:
  wires secret *references*, never values. Detector + `infra-enrich` dispatch class built
  2026-07-27, first live dispatch merged the same day; oracle-iac twin live 2026-08-02 — both
  -iac repos have merged rides. **Full rollout matrix (a)–(f), the lane
  doctrine and the IAC-G01..G06 gap register:** [`iac-lane.md`](iac-lane.md).
- **audit-pass** — not a role: reviewer machinery × e-ITS lens × schedule predicate (dissolved
  the planned "auditor").

## Context delivery — role × context × source (FU-117)

Operator 2026-07-28: *"context management is starting to spread — which role requires what
context."* The section grew as a deliberate pile-up (grow organically, then analyse and refactor
— not BDUF); **the refactor began with stint S4 (#762, 2026-08-23)** — the operator's own
work-map scheduling is what lifted the let-it-pile-up gate. The map, as now built:

| Context class | One source | Delivered by | Reaches |
|---|---|---|---|
| **1 — environment** (dynamic per-ride facts: docker, egress, mounted data volumes — ADR-135, proxies, round, write scope, base, goal card) | AgentStack claim knobs + launch state | `render_env_card()` (launcher, ADR-094) | every ride, both harnesses |
| **2 — task + service facts** | the ISSUE (author-injected — the worker clones only `/work/repo`) | issue body — DELIVERY via the launcher's prefetch bundle (`/work/context/` with index, homelab#1175, #1205; the "prefetch, don't fetch" rule above) | every ride |
| **3 — universal ground rules** (devbox-only installs, prior-art, machine markers) | [`agents/ground-rules.md`](../../agents/ground-rules.md) — **built #763**: the env card's static sibling, injected verbatim by the launcher; a missing file degrades LOUDLY (replay `env-card-ground-rules/missing`) | `render_env_card()` prepends the file | every ride, both harnesses |
| task rules (how to approach this class) | stack repo `.agents/<class>.yaml` | launcher `--recipe` (L2/L3, [fixer-context.md](fixer-context.md)) | the ride |
| definition of done (what a merged PR must show before its issue closes) | stack MAIN repo `.agents/closeout.md` (ADR-134; absent → the brief alone) | the coordinator pod's default-branch clone, read by the `merged-closeout` play ([brief](../../agents/coordinator/README.md) §merged-closeout step 1) | the closeout session |
| jail seat procedure | [`agents/jail-seat-card.md`](../../agents/jail-seat-card.md) — **built #764/PR#773**: composed by the mono jail's entrypoint (container card + seat card → `/workspace/homelab/CLAUDE.local.md`, container-start snapshot; claude-jail#1) | Claude-Code auto-load of the composed `CLAUDE.local.md` | the homelab seat ONLY — stack jails get the facts-only `CLAUDE.md` via their clone, deliberately no seat card |
| jail container ground rules | claude-jail `tools/jail-card.md` (that repo's own; stack jails add a `STACK_*`-rendered env card) | the jail entrypoint/init composition | every jail session, both jail classes |

The `render_env_card()` interim duplication (accepted 2026-07-28) is REMOVED — the card keeps
only dynamic facts and `cat`s the ground-rules file. Every FU-117 leg is BUILT (2026-08-23:
#763 ground rules, #764 the jail third context — both jail compositions live, #765 the
meta-state eviction); the residual is the fleet CLAUDE.md slim-down, inventoried + tiered on
the claude-jail#1 thread.

**The findings the map was built from** (2026-07-28 → 2026-08-07; the refactor that resolved them
is the closing paragraph of this section):

- **Two delivery channels carry different context, and one harness sees only one of them.**
  Claude-Code auto-load (CLAUDE.md + skills + memory) reaches the meta-coordinator and every
  claude-harness ride; the recipe + launcher-spliced env card reaches the **goose** rides. **Goose
  is not Claude Code, so it never loads CLAUDE.md** — the universal ground rules that lived there
  never reached the goose worker, and the cost was already paid (a ride downloading a kind binary
  into a read-only nix profile; rounds that never configured the registry mirror). The env card
  became the smuggling route, which *is* the spread. `agents/ground-rules.md` is the answer: one
  authored source, launcher-injected, no restatement.
- **The JAIL is a third context** (2026-08-07), and it had no env-card mechanism at all — which is
  why the map has THREE (jail meta-session / claude-harness ride / goose ride) rather than two.
  ⚠ The lesson that outlives the fix: **wrong-context instructions are READ AS APPLICABLE.**
  homelab has a live fixer lane, so agents ride this repo — and a section telling the reader to
  push to master was the opposite of a worker's contract. The ruleset rejects such a push, so the
  cost was confusion rather than damage; **relying on branch protection to correct a doc is not a
  design.**
- **A boundary the model must respect:** the ride clones ONLY `/work/repo`, never homelab — so a
  worker **cannot** grep SERVICES.md, and it shouldn't. **Service context (endpoints, buckets,
  existing-secret refs) is the issue author's / coordinator's job to inject into the issue**; the
  worker executes with it. An env-card bullet saying "grep SERVICES.md" was added once and removed
  — exactly the flip-flop-to-worker that started this section.
- **Recipes were squatting on class-1 context** (circles FU-126 A/B, 2026-08-03): recipe text
  carried egress FOLKLORE ("WebFetch will mostly be blocked") while the truth is per-HARNESS
  capability — claude rides have server-side WebSearch, unaffected by pod egress; goose rides had
  no web tool at all. Capability truth belongs in the env card; recipes assert none of it.

**Web research is a harness property, stated honestly — not a platform capability.** The env card
names it per harness: claude rides have server-side WebSearch; every other harness gets "Web
research: NO", and a claim that needs the web is marked unverified. A platform floor was tried
(FU-134: a `POST /search` endpoint on the old egress proxy, 2026-08-05) and **dropped 2026-11-30**
by operator ruling — zero calls in 7 days, never ported to the gateway, and gateway rides hold no
key that could reach it.

**The refactor (executed as designed, S4 #763):** the role × context × source map at the top of
this section — dynamic per-ride facts (env card) / universal ground rules (authored once in
`agents/ground-rules.md`, launcher-injected as the env card's static sibling) / task rules (the
recipe). One source per concern, delivered to the roles that need it.

## SLO machinery (not a role — stack policy)

The stack declares `slo: {endpoint, probe, availability, errorBudget}` on its AgentStack claim;
the platform renders the FU-099 blackbox probe, burn-rate alerts, the responder's alert edge,
and the teeth: **on a burnt stack, reviewer dispatch is parked at every dispatch site — no new bot
approval is minted, so every unapproved PR is codeowner-gated in effect** (FU-104). A PR already
approved-at-head with auto-merge armed still merges: the teeth withdraw no approval and disarm no
PR. Zero opinions in any brief; "harder to ship something that breaks" enforced by contract.
