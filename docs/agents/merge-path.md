# Deterministic merge path — serialized auto-update + auto-merge (FU-041)

**This doc owns how a PR gets from open to merged** — the deterministic reflexes, who owns which
transition, and the worked scenarios. The lint-checked state machine is
[`merge-path-fsm.md`](merge-path-fsm.md) / `merge-path-fsm.yaml`; the `-iac` variant is
[`iac-lane.md`](iac-lane.md).

**Where the machinery lives:** the updater is **in-cluster** (ADR-111, cutover executed
2026-08-26/homelab#745) — the exporter's `maybe_dispatch_behind` edge + a `*/15` Argo CronWorkflow
([`../../agents/coordinator/update-pr-argo.yaml`](../../agents/coordinator/update-pr-argo.yaml))
running [`islands/scan/bin/update-pr-branch.sh`](../../islands/scan/bin/update-pr-branch.sh) (the scan island's
updater; `SCAN_ISLAND_FALLBACK=1` runs the old [`agents/update-pr-branch.sh`](../../agents/update-pr-branch.sh)) as the
`homelab-merge` App via ESO ([`updater-git.yaml`](../../agents/coordinator/updater-git.yaml));
the mechanical lane's approval is the in-cluster **automerge stamp**
([§The automerge stamp](#the-automerge-stamp-mp-t15-adr-170) — an exporter edge + a `*/15`
CronWorkflow running [`../../agents/automerge-stamp.sh`](../../agents/automerge-stamp.sh) as
`homelab-reviewer` via ESO); its hosted predecessor, the `renovate-approve` reusable org workflow,
was retired in phase 2 (2026-12-05); auto-merge arming (`gh pr merge --auto --squash`) is in
[`../../agents/agent-session.sh`](../../agents/agent-session.sh); Renovate's shared classification
is [`../../.github/renovate-global.json`](../../.github/renovate-global.json).

> **Update (2026-07-17, ADR-093 — Argo Workflows + Events as the platform orchestration engine):** the
> review path is now **event-driven** and the reflexes run as **Argo CronWorkflows**, not k8s CronJobs.
> The github-exporter (the ONE poller) POSTs each reviewable PR (green ∧ unapproved ∧ armed — the same
> predicate `review-reflex.sh` uses, incl. `changes_requested` re-review rounds **with the full
> `reviewable_again` arm since 2026-07-21**: newest NON-MERGE commit must post-date the newest verdict.
> The first cut delegated that check to the reviewer's STEP-0 guard — and an exporter restart during
> #60's changes-requested window re-POSTed a just-verdicted head, whose "correct" STEP-0 refusal
> latched `agent/error` and froze the PR's own fix round for 5 h. MP-T04 in the FSM carries the
> guard; private repos null commit dates → the edge stays off there, the backstop owns re-reviews) to an Argo Events
> **webhook EventSource** → a **Sensor** submits a `review` **WorkflowTemplate** → `reviewer-session.sh
> <repo> <pr>` for that exact PR (near-instant, no GraphQL poll; generalizes the ADR-084 `sync.yaml`
> webhook). The old `*/5` review-reflex survives only as a **`*/15` CronWorkflow BACKSTOP** for anything
> the edge-trigger missed. Manifests: [`../../agents/coordinator/review-argo.yaml`](../../agents/coordinator/review-argo.yaml)
> + [`../../agents/coordinator/reflexes-argo.yaml`](../../agents/coordinator/reflexes-argo.yaml) (proven
> E2E on oracle-fleet#37, merged). The `CronJob`/polling framing throughout the rest of this doc is the
> original design; the mechanics below now read as: **edge-trigger primary, `*/15` backstop.**

> **Update (ADR-111 — the updater is IN-CLUSTER; build = [stint](chainless-redesign.md) S7,
> homelab#741; CUTOVER EXECUTED 2026-08-26, homelab#745):** the reusable workflow, its per-repo
> callers and their GitHub cron are RETIRED for the ADR-093 shape the review path already uses,
> and the `MERGE_GH_APP_*` org Actions secrets went with them. The evidence (91–96 % of updater
> runs were the GitHub cron backstop; ~4,800 hosted min/mo at the 1-min billing floor, #698) is
> in ADR-111; the current anchors are the FSM's **MP-T02** (update) and **MP-T06** (conflict).
>
> _Tracked by: homelab#3775 (FU-221 as handed to the scan island) — the updater still burns a CI cycle per pass on a RELATIONAL red (MP-T02); build on a second sighting._
> Where prose below still says *action* or *reusable workflow*, read it as design-era narrative.

> **The machine itself is MODELED, not just described:** [`merge-path-fsm.yaml`](merge-path-fsm.yaml)
> is the machine-readable state/event/guard model — every guard anchored to code (grep-checked by
> `devbox run merge-path-lint`, drift fails CI), every known-missing guard a dispositioned entry in
> the gap register. The generated view: [`merge-path-fsm.md`](merge-path-fsm.md). THIS doc is the
> design narrative (why); the FSM files are the current-state truth (what/where).

The last leg of the NL→auto-merged pipeline ([`workflow.md`](workflow.md)): how an approved, green
agent PR actually lands on master — **without an LLM making any merge decision**. LLMs author code
(worker) and author the review verdict (reviewer); everything that *sequences* — when to update a
branch, when to dispatch the reviewer, when to merge — is GitHub events plus boolean conditions.

## The problem

The rulesets ([`tofu/github/repo_rulesets.tf`](../../tofu/github/repo_rulesets.tf)) require an
**up-to-date branch** (`strict_required_status_checks_policy = true`) before merge, but nothing
updates PR branches (`allow_update_branch = false` — and that flag only controls the UI
*suggestion*; the REST update-branch endpoint works regardless). A PR that falls behind master
stalls silently: auto-merge is armed, approval given, CI green — and nothing happens, forever.

Two interacting rules shape every option below:

- `strict_required_status_checks_policy = true` — the branch must contain master's tip to merge.
  This is what guarantees **tested tree == landed tree** (no semantic-conflict skew). We keep it.
- `dismiss_stale_reviews_on_push = true` — *any* push to the PR branch (including an update-branch
  merge commit that doesn't change the diff) dismisses the reviewer's approval. Each dismissed
  approval costs a reviewer re-run. We keep it (it's the "new commits re-open the gate" security
  property) and design the ordering so it never fires on a live approval.

## Constraints

1. **Deterministic** — no LLM in the merge mechanics. (The reviewer's *verdict* stays an LLM by
   design — that's Gate B in `workflow.md`. Its *scheduling* must not be.)
2. **Private repos on GitHub Team** — both agent-target repos are private
   (`tofu/github/repos.tf`); GitHub's native merge queue needs Enterprise Cloud for private repos.
3. **Unified** — one process that behaves identically if a repo later goes public (or a future
   private repo joins). No public/private split.
4. **Sized for the platform, not for today.** Today's traffic (2 repos, mostly one fixer PR at a
   time) makes every option look cheap — that's not the design target. The target is **multiple
   IDP-sized stacks** (see `/workspace/idp-bootstrap/ARCHITECTURE.md` §Repos: `idp-login`, our own login
   app with passkeys and the identity store inside; `idp-system`, the composition + specs, with an
   unmodified TARA-Login as a test-only reference; later `idp-self-service`; + an `idp-iac` repo per
   the FU-025 per-stack model — ≈4 repos, Ory Hydra being an upstream image, not a repo —
   with the ADR-082 full-stack gate in CI), each generating agent PRs and Renovate PRs. The scarce
   units at that scale: **reviewer runs** (one operator subscription, shared globally with the
   coordinator) and **ARC runner pool time** (self-hosted wall clock — gates merge latency, and
   the full-stack gate is ~20 min, not ~8). See §Scaling model.

## Options considered

| | Blanket auto-update (action on every master push) | **Head-of-line serializer (chosen)** | No-strict + auto-revert | Native merge queue | Coordinator-LLM merges |
|---|---|---|---|---|---|
| Works on private/Team | ✓ | ✓ | ✓ | ✗ (Enterprise Cloud) | ✓ |
| Deterministic | ✓ | ✓ | ✓ | ✓ | ✗ |
| Tested tree == landed tree | ✓ | ✓ | ✗ (red-master windows) | ✓ | ✓ |
| CI cycles for N concurrent PRs | ~N + N(N−1)/2 | **~2N−1** | ~N (+revert churn) | ~2N | ~2N−1 |
| Reviewer runs for N PRs | up to N(N+1)/2 | **N** | N | N | N |
| Post-incident forensics | ok | ok (landed SHA has its check run) | poor (breakage lands first) | best | ok |
| Notes | The O(N²) storm; also the surveyed action (`allonsy-studio/actions-pr-auto-update`) hard-skips bot PRs → useless for `homelab-agents[bot]` | | Philosophically fits breaker/fixer, but agents branch from red master | Rejected also for the split process (constraint 3) | Rejected by constraint 1 |

## Chosen design

Four deterministic pieces around the existing gates:

1. **Worker arms auto-merge** at PR creation: `gh pr merge <N> --auto --squash` (already documented
   in `agents/reviewer-session.sh`'s header; becomes a mandatory step in `agent-session.sh`).
2. **Updater** — in-cluster since the ADR-111 cutover (2026-08-26, homelab#745):
   [`islands/scan/bin/update-pr-branch.sh`](../../islands/scan/bin/update-pr-branch.sh) (old member
   [`agents/update-pr-branch.sh`](../../agents/update-pr-branch.sh) behind `SCAN_ISLAND_FALLBACK`), dispatched by the exporter's
   `maybe_dispatch_behind` edge (repo-scoped, near-instant) with a `*/15` Argo CronWorkflow
   sweeping the whole stacks.json universe
   ([`update-pr-argo.yaml`](../../agents/coordinator/update-pr-argo.yaml)). Semantics carried over
   from the adRise-action era unchanged: update *before* review (see ordering, below), FIFO
   (oldest first), armed-only, and **exactly one PR per (repo, base) lane per pass** (ADR-125) —
   the oldest open PR in that lane that is green,
   auto-merge-armed, conflict-free, and behind — via the update-branch API (merge commit; the
   endpoint cannot rebase, which is what we want — no history rewrite, no force-push, a stale
   worker clone can still `git pull`).
   **Stacked PRs are excluded by arming** (2026-08-05, the `Base:` line): a PR based on an
   unmerged branch is never armed, and the pick is armed-only — the action-era `base: master`
   configuration did the same job by a second route. The conflict labeler (leg 3) is armed-only
   too, so it stays quiet on them.
3. **Review reflex** — the *coordinator subsystem's* deterministic half, in ns `agent-coordinator`
   (it holds both reviewer secrets), pure bash + `gh`. **Now edge-triggered (ADR-093):** the
   github-exporter POSTs a reviewable PR to an Argo Events webhook EventSource → Sensor → `review`
   WorkflowTemplate → `reviewer-session.sh <repo> <pr>` for that exact PR, near-instant. A `*/15`
   **CronWorkflow backstop** (the old `*/5` reflex, generalized) re-lists as a level-triggered
   catch-all for anything the edge missed: across the agent repos, list open PRs; filter
   **green AND auto-merge-armed AND
   unapproved AND no changes-requested** (up-to-date is NOT a precondition since ADR-125 —
   BEHIND-but-green is admitted for a first review, DIRTY still skips; §Why update-before-review) (*unapproved* = the reviewer bot has no approval at the
   current head — NOT GitHub's `reviewDecision`, which on code-owner-gated repos stays
   `REVIEW_REQUIRED` until the human owner approves; see the edge case below); pick the oldest
   **one per (repo, base) lane** (ADR-125 — within a lane, reviews
   must serialize — see below); run `agents/reviewer-session.sh <repo> <pr>` for each, **capped at
   K concurrent reviewer pods globally** (start K=2). Reviews in different lanes can't invalidate
   each other (their bases move independently), so the per-lane serialization that protects review
   economics costs nothing across lanes; K exists only to protect the shared subscription quota.
   Anything it *can't* mechanically progress (conflict, round limit, flip-flop — see the
   escalation table) it **labels for the coordinator** rather than acting on. Edge-triggered by the
   exporter POST with the `*/15` backstop (ADR-093) — the edge+level pattern from
   [`workflow.md`](workflow.md) §Triggers, now live; double-dispatch is safe (see §Concurrent
   triggers). This collapsed the reflex's separate PR-list GraphQL poll (a rate-limit burn).
3b. **Automerge stamp** — the mechanical lane's approval (`automerge`-labelled PRs, which the
   review reflex skips): a deterministic pass that approves only what it can prove came from a
   trusted producer — [§The automerge stamp](#the-automerge-stamp-mp-t15-adr-170), FSM MP-T15.
4. **GitHub auto-merge** completes the PR the moment approval lands (the PR is already green and
   current — the reflex only reviews PRs in that state). Nobody — human or LLM — clicks merge.

### Reflexes vs judgment — where the coordinator sits

These reflexes are **not a second controller beside the coordinator** — they are the mechanical
transitions of the same level-triggered reconciler described in [`workflow.md`](workflow.md),
extracted so they never cost an LLM turn. [`README.md`](README.md) already states the rule:
*"don't put an agent where a status check will do."*

The coordinator **keeps start-to-finish ownership of every issue** as an overseer:

- **It reads freely** — discovery is not mutation: `gh pr view`, `kubectl get`, Grafana/MCP,
  transcripts, whatever it needs to judge a situation.
- **It writes only coordination state** — labels, comments, issue/PR lifecycle. Code, branches,
  approvals, and merges are never its verbs; those go through delegated worker/reviewer sessions
  and the deterministic gates (ADR-079: agents propose, GitOps applies).
- **It is never woken for a decision-free transition** — those run as the reflexes below.
- **It is the tie-breaker** — when worker and reviewer disagree (approve↔changes flip-flop, or a
  fix round that argues the review is wrong), the coordinator reads both sides and rules.

| event | who acts | what happens |
|---|---|---|
| PR green + behind | reflex (updater workflow) | update-branch API call — EXCEPT an untouched Renovate PR on a grouped Actions branch (`renovate/github-actions`, `renovate/github-actions-major`): those ride `rebaseWhen: behind-base-branch` and Renovate rebases them itself; an updater push would mark the PR edited and stop Renovate maintaining it (ADR-141, PR#2004) |
| PR green + current + unapproved | reflex (exporter POST → Argo Events → review WorkflowTemplate; `*/15` CronWorkflow backstop) | dispatch reviewer session |
| PR in the `automerge` lane, new head | reflex (exporter POST → Argo Events → `automerge-stamp` WorkflowTemplate; `*/15` CronWorkflow backstop) | the automerge stamp approves it iff a trust arm holds (MP-T15) — CI stays the gate |
| approval lands | reflex (GitHub auto-merge) | merge, delete branch |
| update-branch returns 422 (conflict) | reflex labels → **coordinator decides** | the brief's §The `merge-conflict` clause: resume on the branch (a merge-only fix round; the push dismisses approvals, so the codeowner re-reads the resolution only) when the conflict is confined to the PR's own files or append-only surfaces; close + re-queue when it reaches the diff's substance, the PR was never approved, or a resume already failed; escalate when the conflicting master change is the seat's |
| reviewer requests changes, rounds left | reflex (the reconciler's `changes-requested → round N+1` transition, `workflow.md`) | spawn a fresh worker with PR + review thread; PR re-enters the queue mechanically |
| rounds exhausted (`workflow.md` §Hazards: bounded rounds) or worker↔reviewer flip-flop | reflex labels → **coordinator tie-breaks** | reads the diff + review thread (discovery), rules: re-dispatch with clarified instructions, close as not-mergeable, or escalate to the human |
| CI red beyond T hours | reflex labels → **coordinator decides** | re-dispatch, park, or escalate |
| PR merged (issue auto-closed via `Fixes #N`) | **coordinator closes the loop** | next tick: verify the outcome actually holds; comment; reopen + re-dispatch if it doesn't |
| ARMED `major` PR opens (a GRADUATED GitHub Actions major — ADR-141 as amended 2026-09-27; un-graduated Actions majors ride the grouped `automerge` lane and never reach the lens) | **reflex** (armed = its world) | reviewer runs the migration lens as a batch member (Renovate has no fixer behind it — a missed-on-master call site is its next rebase, never a finding); APPROVED is the merge gate (distinct identity, one-review rule); a post-merge master failure rolls back via the FU-1990 chain (`deploy-revert-argo.yaml`, PR#2002), the re-proposal is refused by `pin-only-lint` check (e) in `ci` until a newer release |
| ARMED `major` devbox lock bump PR opens (a lock major, 2026-10-07 — [`dependency-upgrades.md`](../dependency-upgrades.md) §2 Review; `lock-lane: arm`) | **reflex** (armed = its world; the lens's APPROVED completes the merge, the `workflow-pin-revert` lock shape is the rollback) |
| un-armed `major` devbox bump PR opens (a `HUMAN_PACKAGES` major — opentofu; `lock-lane: human`) | **coordinator owns end-to-end** (never the reflex — it's un-armed) | investigate (dispatch reviewer *even while red* — the review explains the break) → worker fixes breakage if within budget → green + approved → relabel `major/awaiting-human`; a **human** merges. See `agents/coordinator/README.md` §"Dependency major bumps". |

Two properties fall out. First, the merge path stays fully deterministic (constraint 1): every
box on the mechanical rows is a GitHub workflow, an Argo Events Sensor, or an Argo CronWorkflow.
Second, nothing ever leaves the
coordinator's authority: the reflexes are *its* machinery (they live in its namespace, they report
into its label vocabulary), so from the issue's point of view there is one owner from triage to
close — the coordinator just isn't billed an LLM turn for the trivial 90 %. Its brief loses the
*mechanical* "trigger the reviewer" step and gains the exception plays in the table.

**Arming is the boundary between the two.** The review reflex only ever selects auto-merge-**armed**
PRs; everything un-armed is outside its world. The devbox lock gate leans on exactly this: a **`major`**
bump whose HUMAN_PACKAGES member crossed (opentofu — the one move a lock revert cannot undo) is
deliberately left **un-armed** (a human merges that crossing, not the bot), so it is invisible to the
reflex and falls to the **coordinator**, which owns it end-to-end (investigate → fix-if-in-budget →
`major/awaiting-human` → human merge — the escalation-table row); every other lock major is ARMED at
creation and the reflex's (2026-10-07). This keeps the
split collision-free *by construction*: **the arm, never the label, decides the owner** — an un-armed
`major` is the coordinator's, an armed `major` is the reflex's (ADR-141: a GitHub Actions major is the
CI-exercised blast class, so Renovate arms it and the reflex's reviewer runs the migration lens as the
merge gate; `coordinator-scan.sh` keys its major clause on `autoMergeRequest == null`, and the reflex's
selector on the arm) — so the reflex and the coordinator can never contend for the same PR. Crucially the coordinator dispatches the major's
investigation review **directly, while the PR is still red** — the review's job there is to *explain* the
break — which is precisely why a major can't ride the reflex (green-only, decision-free) path. Non-major
devbox bumps stay armed and ride the reflex like any other PR. **Proven E2E (2026-07-05):** an opus
coordinator drove sleep-tracking#18 (helm 3→4) through this exact lane — investigate-while-red → worker
applied `--verify=false` → green → `major/awaiting-human` → human merged (2026-07-05).

The corollary is **arm-at-open discipline (FU-079)**: any PR opened by an operator or a stacked
workflow must either be armed immediately (`gh pr merge <N> --auto --squash`) or carry an owning
lane label — an un-armed, unlabeled PR is invisible to the updater, the reflex, AND auto-merge, and
stalls silently (live: oracle-fleet#16 stuck at ci "Expected" after a stacked-base retarget, then
BEHIND). `coordinator-scan` reports every such PR as a report-only orphan.

### Why update-before-review, and why reviews serialize per (repo, base) lane

Two orderings were on the table:

- *Review first, then update* (the adRise default, `required_approval_count ≥ 1`): approval lands →
  PR is behind → updater pushes → **`dismiss_stale_reviews_on_push` eats the approval** → re-review.
  Every behind-PR costs 2+ reviewer runs.
- *Update first, review last* (`required_approval_count: 0`): the PR is brought current and green
  **before** the reviewer ever runs; approval is the final event and auto-merge fires immediately.
  One reviewer run per PR.

But update-before-review only holds if reviews are **serialized within a lane**: if the reflex
eagerly dispatched reviews for *all* current+green PRs sharing one base (say 3 PRs opened against
the same master tip — none is "behind"), the first merge makes the other two stale, their updates dismiss their fresh
approvals, and we're back to double reviews. Hence: the review reflex dispatches **one review at a time per
lane**, exactly like the updater updates one at a time per lane. PRs in *different* lanes
parallelize freely (a merge in repo X can't stale a PR in repo Y, and a master merge can't stale a
`goal/**`-based PR). The cost is within-lane review
latency (they queue); at ~4–8 min per review on an autonomous pipeline, that's irrelevant.

**The serialization unit is the (repo, BASE) LANE, not the repo** (ADR-125, homelab#1422): the
staling chain above only ever runs between PRs sharing a base, so the reflex picks one PR per lane
and the updater's main leg updates one per lane — the default branch is one lane, every `goal/**`
base is another, and a master merge cannot dismiss a goal-lane approval. `REVIEW_CONCURRENCY` and
the gateway's admission are the fleet-wide ceiling; lanes buy parallelism
inside it. The same currency reading retired **BEHIND as a first-review precondition**: an
update-branch merge does NOT dismiss a review (GitHub re-points the review's `commit_id` —
approvals survived 4 updater merges on PR#1386, 2026-09-05), while the skip starved real work
(PR#1437 sat BEHIND through 7 master moves and 3 updater merges without a first review). So a
BEHIND-but-green, never-reviewed PR is admitted and the update + CI follow the verdict; DIRTY still
skips on both the reflex predicate and the launcher's spawn-time gate, and a changes-requested PR
with no new content is still not reviewable.

The only remaining double-review window: master moves in the seconds between "approval submitted"
and "auto-merge executes" (e.g. an operator direct-push, which bypasses the gates as OrgAdmin).
Then that PR is updated and re-reviewed once. Rare, self-healing, counted in scenario L below.

### Sequence — one PR, quiet master (scenario S)

```mermaid
sequenceDiagram
    participant K as coordinator (LLM, ticks)
    participant W as worker pod (LLM)
    participant GH as GitHub
    participant CI as ci (ARC runner)
    participant U as updater workflow
    participant D as review reflex (Argo Events edge + */15 backstop)
    participant R as reviewer pod (LLM)

    K->>W: tick: issue triaged → spawn worker
    Note over K: tick ends — no open session,<br/>no waiting, state is in GitHub
    W->>GH: open PR #35 (Fixes #12) + gh pr merge --auto --squash
    Note over W: pod dies
    GH->>CI: pull_request → ci
    CI-->>GH: ✓ green
    Note over U: runs on CI completion:<br/>PR current → nothing to do
    Note over D: exporter POSTs green ∧ current ∧ armed ∧ unapproved<br/>→ Argo Events (backstop re-lists on */15)
    D->>R: reviewer-session.sh sleep-tracking 35
    R->>GH: native review: APPROVE
    GH->>GH: auto-merge → squash onto master
    Note over GH: branch auto-deleted<br/>Fixes #12 auto-closes the issue
    K->>GH: next tick: re-list → PR merged, issue closed
    Note over K: verify outcome, close the loop<br/>(the escalation table's last row)
```

Totals: **1 CI cycle, 1 reviewer run, 0 updates.** Identical to today's happy path — the machinery
only wakes when PRs stack up or master moves.

**Timing: nobody waits on anybody.** Between its ticks the coordinator isn't running at all — it
holds *state, never a call stack* (`workflow.md`). It learns "issue fixed" the same way it learns
every other fact: by re-listing on the next tick and finding the merged PR + auto-closed issue.
It does not need to have *spawned* the review to know the outcome, any more than it needs to spawn
CI to read CI results — the verdict is a native PR review, durable state. (If the LLM-coordinator
were the review spawner, it would have to be awake at the right moment — i.e. LLM-polling a
boolean every few minutes, a billed turn per poll for a decision with zero content.) The review is
now edge-triggered (ADR-093): the github-exporter POSTs the reviewable PR to Argo Events the moment
it goes green ∧ armed ∧ unapproved, so dispatch is near-instant against the 8–20 min CI cycle; the
`*/15` CronWorkflow backstop only covers a missed event. For tasks predicted small, the
coordinator may also stay hot through the whole cycle and verify in-session — the "hot tick"
micro-opt in `workflow.md` §Worker = a pure function (watch and nudge, never dispatch).

### Updater decision logic

```mermaid
flowchart TD
    T[trigger: push to master /<br/>ci completed / cron] --> L[list open PRs, oldest first]
    L --> F{auto-merge armed?<br/>checks green?<br/>no conflicts?<br/>BEHIND master?}
    F -- no PR qualifies --> X[exit — nothing to do]
    F -- first match --> U[POST /pulls/N/update-branch<br/>merge commit, App token]
    U --> C[push retriggers ci on PR]
    C --> X2[exit — next trigger continues the chain]
```

One update per lane per invocation, oldest first (ADR-125). A red or conflicted PR is *skipped,
not blocking*: the next qualifying PR in that lane gets the slot, and the skipped PR just sits
(red → worker/human fixes it;
conflicted → can't be auto-updated, needs a coordinator decision — the review reflex never
reviews it because it can never become "current").

### PR lifecycle

The state machine lives in ONE maintained place: **[`merge-path-fsm.md`](merge-path-fsm.md)**
(generated from `merge-path-fsm.yaml`, guard-anchored, lint-checked — the hand-drawn copy that
used to sit here drifted against it and was removed 2026-07-27, FU-107). Design-narrative
reading of it: conflicted PRs stall at Behind by design (flagged, never forced), and the
approval→merge window can bounce a PR back to Behind (rare, self-healing — scenario L).

## Worked examples

Assumptions (design-time numbers, 2026-07): `ci` ≈ **8 min** on ARC (~5 min cold start — FU-015's
warm runner image, shipped 2026-07-27, cut homelab `ci` to ~38 s and fleet's to ~2 min);
reviewer session ≈ **4 min**; review dispatch now edge-triggered (near-instant, `*/15` backstop);
updates are API calls (free) that each induce
one CI cycle.

### S — one agent PR, quiet master

Covered by the sequence diagram above. **1 CI, 1 review, 0 updates**, merged ~15 min after open.
This is ~90 % of real traffic (the coordinator mostly runs one fixer at a time today).

### M — three concurrent fixer PRs (a coordinator batch)

PRs **A, B, C** open within minutes of each other, all branched from the same master tip, all go
green. None is "behind" yet, so the updater is idle; the review reflex serializes the reviews —
review A → merge → updater brings B current → CI → review B → merge → same for C.

| | CI cycles | reviewer runs |
|---|---|---|
| 3 initial runs + 2 head-of-line updates | 5 | |
| 3 serialized reviews | | 3 |

Elapsed ≈ 45 min, fully unattended. Blanket-update + eager review for the same batch: 6 CI cycles
and up to 6 reviewer runs (every merge dismisses every sibling's approval) — modest at N=3 and
quadratic from there.

### L — Renovate Monday: 10 dep PRs + 1 agent PR + one operator direct-push

08:00 Renovate opens 10 dep-bump PRs (ungrouped worst case). 09:00 the coordinator's worker opens
an agent PR (position 11). 09:30 the operator direct-pushes a hotfix to master (OrgAdmin bypass) —
it lands in the seconds between PR-6's approval and its auto-merge, forcing one re-cycle.

| | CI cycles | reviewer runs |
|---|---|---|
| 11 initial runs | 11 | |
| 10 head-of-line updates (every PR after the first) | 10 | |
| 11 serialized reviews | | 11 |
| hotfix hits the approval→merge window of PR-6: +1 update, +1 re-review | 1 | 1 |
| **totals** | **22** | **12** |

Elapsed: each post-merge cycle is update→CI→review ≈ 13 min → **~2.5–3 h** to drain, unattended.
Blanket-update for the same morning: 11 + 55 = **66 CI cycles** and a comparable review count —
roughly a full day of runner wall time and 5× the subscription quota, for the same 11 merges.

Levers that shrink L before it ever hurts (see [`../renovate.md`](../renovate.md)):

- **Grouping** — Renovate group presets (e.g. all non-major weekly) collapse 10 PRs into 1–2.
  The single biggest lever; turns L into M.
- `rebaseWhen` — **one writer per branch.** The org default stays `conflicted` for every
  dependency class but one: Renovate must NOT self-rebase those for freshness (its default `auto`
  detects strict mode and would race our updater; two writers, one branch), so the updater owns
  their freshness and Renovate only rebases its own conflicts. The two `github-actions` rules in
  `.github/renovate-global.json` (`groupName` `github-actions` / `github-actions (major)`) ride
  `behind-base-branch` instead: Renovate rebases those itself and re-extracts master on every
  rebase (a call site added on master after the PR opened gets bumped — the agent-coordinator#14
  defect), and `agents/update-pr-branch.sh` (the only mover of a BEHIND PR since the scan's nudge was retired, #5100)
  skips them while untouched — an updater push would mark the PR edited and Renovate would stop
  maintaining it (ADR-141, minted in homelab PR#2003 — GitHub Actions majors merge on their own;
  this carve-out is one of its consequences).
- **Dep-bump review** — decided: split by class (FU-046), see §Decisions below.

## Scaling model

Stack economics (per-lane O(N) invariant, IDP-sized platform extrapolation, what saturates
first) MOVED to [`platform-and-stacks.md`](platform-and-stacks.md) §Stack economics
(2026-07-27, FU-107) — it is stack-axis sizing, not merge mechanics. The merge-path-relevant
conclusion stays here: the serializer pins reviews to the theoretical floor (1/PR); past that
floor only policy and scheduling help, which is why the O(N²) options above are disqualified.

## Failure modes & edge cases

- **Red PR** — skipped by updater and review reflex; blocks nothing until the reflex's staleness
  timer (red beyond T hours) labels it for the coordinator, which decides: re-dispatch, park, or
  escalate.
- **Conflicted PR** — update-branch API returns 422; the action skips it. It can never become
  current → never reviewed → never merged. Needs a worker re-run or human rebase. The updater
  labels it `merge-conflict` (armed ∧ DIRTY, `agents/update-pr-branch.sh` leg 3) and the scan's
  merge-conflict clause routes it to the coordinator (MP-T06).
- **Renovate PR — `close` is NOT terminal.** The escalation table's "close the PR" plays assume an
  *agent* PR; for a `renovate[bot]` PR, Renovate owns whether the update exists — a bare close is at best
  a one-version skip that churns on the next version, and vulnerability PRs are recreated even when closed.
  Abandon an upgrade via a **Renovate config change** (`ignoreDeps` / pin), and handle changes-requested by
  dispatching a **worker to fix on the `renovate/*` branch**, never a close. See [`../renovate.md`](../renovate.md)
  §"Coordinator × Renovate PRs" (FU-046).
- **Orphaned dep PR — owned by nobody.** A dep PR that ends up **un-armed AND unclassified** (no
  `automerge`/`deps-review`/`major` label) matches no owner: not the automerge stamp (needs
  `automerge`), not the review reflex (needs armed), not the coordinator (needs `major`). Causes: a
  disabled Renovate manager's leftover PRs (disabling a manager doesn't close them), or a PR created before
  a classification rule existed (Renovate arms via `platformAutomerge` at *creation* and won't retroactively
  arm). Both seen live (sleep-tracking#15 = a devbox-manager gitleaks *downgrade*; #14 = stale digest never
  re-armed). **`coordinator-scan` surfaces these** (report-only ⚠). Remediation: classify+arm (→ the
  mechanical/review track picks it up) or close if bogus. Discipline: **close a manager's open PRs when you
  disable it.**
- **Reviewer requests changes** — auto-merge stays blocked (changes-requested is a hard block
  independent of approvals). Worker pushes a fix → that push dismisses nothing (there's no
  approval) but re-triggers CI → PR re-enters the queue. The *request-changes review itself*
  survives new pushes; the reviewer must re-review and approve — the reflex must treat
  "changes-requested by reviewer-bot + new commits since" as reviewable again. A **PR body edit**
  since the verdict counts too (homelab#2168): `lastEditedAt` is read from GraphQL by
  `agents/pr-last-edited.sh` — gh has no such `--json` field — and only the `*/15` backstop
  carries that leg, not the exporter edge (MP-T04).
- **Code-owner-gated repo — bot approval never flips `reviewDecision`** (found live:
  oracle-fleet#13, 2026-07-12). With `require_code_owner_review` (oracle-fleet then gated `/specs/` +
  `/.agents/` on Rasmus; `/specs/` left its CODEOWNERS 2026-10-26, oracle-fleet#925), `reviewDecision` stays `REVIEW_REQUIRED` after the reviewer approves —
  it waits for the human. Reading `reviewDecision != APPROVED` as "unreviewed" re-dispatched a
  reviewer every tick: 12 duplicate approvals in 90 min until the subscription session limit cut
  it off. The reflex therefore tests "reviewer-bot approval newer than the newest commit"
  directly: the bot approves once, then the PR parks awaiting the code owner (auto-merge fires on
  their approval). Dismissing the bot's review forces a re-review; a new push does too.
  ⚠ MP-T08 carve-out (2026-07-24, fleet#104): when the PR **author is the sole codeowner**,
  GitHub waives the required codeowner review — such PRs never park, so on meta-authored
  spec-touching PRs the delegated gate read must land BEFORE the bot verdict.
- **Runaway dispatch — the layered breakers** (hardening after the oracle-fleet#13 loop;
  propagation to workers/coordinator = FU-069). A stateless, level-triggered reflex turns ANY
  predicate bug into an infinite dispatcher, and nothing was watching for that — so **no single
  check is trusted**: three independent layers, in escalating distance from the bug. (1) an
  in-band circuit breaker in the reflex (`agent/error` / `agent/arbitrate` filtered before the
  pick, so a trip fires once and cannot re-trip on itself); (2) the reviewer's own **STEP-0
  self-guard**, which re-checks its dispatch premise at EXECUTION time and picks its terminal by
  whether re-dispatching would resolve the state — a precondition failure is ordinary semaphore
  contention (one standing-aside comment, no label, the level-triggered path re-dispatches),
  only a genuine anomaly trips the breaker; (3) out-of-band exporter metrics feeding the
  **AgentReviewLoop** / **AgentErrorFlagged** alerts — different code and different token than
  the reflex, so they fire even when layer 1 is the buggy layer. **The guards, arm by arm, live
  in the FSM** ([`merge-path-fsm.md`](merge-path-fsm.md) **MP-T03**, with MP-T11 for the
  arbitrate escalation); three design rules stand here:
  - **The counting UNIT is part of the predicate.** The two at-head signatures (a bot approval at
    head; ≥2 bot verdicts at head) are counted **per PR** — the state they catch is a
    worker↔reviewer flip-flop on one head, which has no meaning summed across PRs. The rounds
    ceiling (≥`REVIEW_ROUNDS_MAX`) is counted **per ISSUE** (homelab#156, FU-154), summing verdict
    evidence across every PR referencing that issue, so close-and-re-PR — a *designed* play on the
    conflict/supersede lanes — cannot launder a fresh budget. That sum **fails open** on a bad read
    (loud WARN, per-PR count stands): availability of the gate < the gate, so it can only
    under-count.
  - **Rounds-exhausted escalates; the at-head signatures error.** Rounds-exhausted means the
    *work* did not converge → `agent/arbitrate` + a coordinator tie-break; the at-head signatures
    mean the *machinery* misbehaved and are human-first.
  - **Recompute from raw fields, never the pick predicate's definitions** — shared code is a
    shared bug. Orthogonal to the counting unit, and the pairing is deliberate.
  `agent/error` is also the HUMAN kill switch: anyone can add it to halt agent automation on that
  PR; removing it resumes. Budget framing: workers are cost-capped by their per-round OpenRouter
  keys, but reviewer/coordinator sessions ride the flat-rate subscription where no $-cap exists —
  there the budget IS a dispatch bound, which is what the breakers enforce.
- **Subscription/OpenRouter capacity — the FU-088 dispatch gates.** Orthogonal to the breakers
  above: those bound *how often* a buggy predicate can dispatch, these bound dispatch against
  the *shared account's headroom*. A session's capacity is the agent-gateway's admission answer
  (`POST /sessions`, GW-SESSIONS-ADMIT); `agents/subscription-latch.sh` answers clear to the callers
  that still ask and probes nothing. The ONE home of the full story (admission, semaphore layering,
  credit floor, alerts) is [`workflow.md`](workflow.md) §Capacity gates.
- **Flaky CI** — a flaky red steals the PR's queue slot (next PR gets updated first). Acceptable:
  FIFO is a fairness preference, not a correctness requirement.
- **Concurrent triggers / locking** — cron tick + wake-up ping firing together must never
  double-dispatch. Under ADR-093 the live case is the **edge-trigger (exporter POST) and the `*/15`
  backstop both firing for one PR**; that's safe via three guards: the reviewer **pod-label
  idempotency** (`app=agent-reviewer,project,pr`), the reviewer's **STEP-0 self-guard**, and the
  **review WorkflowTemplate's pre-dispatch pod check**. The shape the CronJob era established and
  the Argo era kept: *serialize the reconciler* for throughput (best-effort — a missed wake loses
  nothing, because a wake carries urgency and never information; the level-triggered backstop
  re-lists), and *deterministic child names* for correctness — the reviewer pod is
  `(repo, pr, head-sha8)`, the worker pod `(task, round)`, and create-with-deterministic-name **is**
  an atomic test-and-set at the API server: two racing dispatchers cannot both spawn it, while a
  new push legitimately mints a new name and an event re-delivery does not (MP-T03/MP-T07).
  The in-cluster updater serializes on **one Argo mutex across both submission paths** (a Cron
  `Forbid` policy cannot see Sensor submissions, so the hosted era's `cancel-in-progress: false`
  is carried by the mutex now — MP-T02), and update-branch carries `expected_head_sha`
  (homelab#986), so a concurrent push causes 422 ("head branch was modified") instead of
  clobbering the commit — the race is safe, the next pass re-lists the new head. Without
  `expected_head_sha` the race could silently overwrite a concurrent author push (seen live on
  PR#963). The automerge stamp serializes the same way (one mutex across edge + cron) and keys
  on "homelab-reviewer APPROVED at this head sha", fail-closed on an unreadable review list — the
  lessons its hosted predecessor learned under Actions `concurrency` (homelab#114, 2026-08-11).
- **Updater token** — must be an App token, not a workflow `GITHUB_TOKEN` (a `GITHUB_TOKEN` push
  doesn't re-trigger `ci`, so a strict branch never sees green). The identity is the dedicated,
  minimal **`homelab-merge` App**; the grant is contents:write **+ pull_requests:write**
  (update-branch is a `/pulls/` mutation — an App needs BOTH or it 403s "Resource not accessible
  by integration") + checks:read + statuses:read + metadata:read, and deliberately **no Issues**
  — *a leaked merge key must not grant issue writes*, which is why the merge-conflict LABEL write
  rides `coordinator-git` as `UPDATER_LABEL_TOKEN` in the WorkflowTemplate. A dedicated App rather
  than reusing `homelab-agents` (which also mints the coordinator's issues:write multi-repo token):
  blast-radius + audit legibility, not a hard GitHub constraint — the updater only pushes and
  reads, never approves. **Delivery is ESO since the ADR-111 cutover**
  ([`updater-git.yaml`](../../agents/coordinator/updater-git.yaml), homelab#744) — the org
  Actions secret readable by the semi-trusted CI plane, which is what the dedicated App existed to
  contain, is gone. The App key is already in Infisical, so no operator bootstrap step remains.
- **Review reflex dies** — PRs accumulate approved=0; nothing merges; nothing breaks. The `*/15`
  CronWorkflow backstop re-lists next tick and resumes (and covers a missed exporter POST too).
  Same level-triggered posture as the coordinator doctrine.
- **Worker still pushing while updater updates** — the ordering claim is refuted (homelab#986,
  seen live on PR#963): a fix round pushed at an armed+BEHIND PR can race with the updater's
  update-branch call. The fix is `expected_head_sha` (passed from the picker's `headRefOid` field):
  a concurrent push causes 422 instead of clobbering the commit. The updater skips the 422 and
  the next pass re-lists the new head (level-triggered; the commit is preserved).

## The automerge stamp (MP-T15, ADR-170)

The `automerge` lane (Renovate's trivial bumps, the deploy-pin bumps, the revert chain's PRs) is
CI-only by design, but the repos' rulesets still require an approving review from a distinct
identity. The **automerge stamp** posts it:
[`agents/automerge-stamp.sh`](../../agents/automerge-stamp.sh), woken per new head by the
exporter's `maybe_dispatch_stamp` edge and swept by a `*/15` CronWorkflow
([`automerge-stamp-argo.yaml`](../../agents/coordinator/automerge-stamp-argo.yaml)), running from
a fresh homelab-master clone as `homelab-reviewer` with the token ESO already mints for the reviewer
pods ([`reviewer-git.yaml`](../../agents/coordinator/reviewer-git.yaml)). No GitHub Actions secret
is involved, and no PR can edit the code that judges it.

**The labels select the lane; they never earn the approval** (any agent token can add a label). A
PR labelled `automerge` + `dependencies`, not a draft, never `major` (the migration lens runs under
the same identity — a stamp at head would read to it as already-reviewed, homelab#2037), never
`agent/error`, with no `homelab-reviewer` APPROVED at its current head sha, is stamped when ONE
trust arm holds:

| arm | author | proof |
|---|---|---|
| bump | the Renovate App or the deploy App | the author is the trust anchor (their PRs are version moves) |
| restore | the agents App (the revert chain, `deploy-revert-argo.yaml`, `chart-revert`) | head `revert-<wf\|lock\|img\|prov\|chart\|coord>-<sha8>` AND every changed file is in that kind's file set (workflows / devbox + flake locks / `tofu/*.tf` / provider locks + `versions.tf` / `argocd/platform/*.yaml` / the coordinator image-pin files, which must include its kustomization) AND the PR's files are exactly `<sha8>`'s AND, for chart / coord / prov (which deploy on merge and no other gate holds to pins), `<sha8>` was pin-only in its producer's grammar (`chart_revert.py`, `mgmt_provider_pin_shape`; a missing patch declines) AND each is byte-for-byte its `<sha8>^` blob, `<sha8>` is merged on the default branch, and the default branch still carries `<sha8>`'s blob — a revert restores reviewed history, it never invents; a worker names its own branch, so the prefix alone proves nothing |
| lease | the sentinel App (the [management box](../management-box.md)) | head `revert-chart-lease-<sha8>` (the ADR-150 upgrade lease) |

The approval carries `commit_id` = the head it judged, so a push in between leaves it on a stale
commit (dismissed on push), never on unjudged content. Why the restore arm proves content instead
of reading the `iac-sentinel` status: that status exists in four repos only and is green for any
head that touches no CI-gate path, so it says nothing about whether a branch is a revert. The
restore proof is the one `scripts/iac-sentinel.sh` and `scripts/governance-lint.sh` apply to their
revert arms (with their per-kind file sets), applied here to every changed file. A shape it cannot prove (a removed file, more
than one page of files, a failed read) is declined, logged, and left for a human. Replay:
[`agents/replay/fixtures/automerge-stamp`](../../agents/replay/fixtures/automerge-stamp) (23 rows).

**Phases.** Phase 1 (ADR-170's landing): the in-cluster stamp runs beside the hosted
`renovate-approve` reusable; both key on "approved at this head", so whichever posts first wins and
the other skips. Phase 2 (done 2026-12-05, after the stamp approved a real deploy PR in a repo
with no hosted caller): `agents-registration-lint` and `new-stack.sh` no longer require or scaffold
a per-repo caller (the stamp serves the whole stacks.json universe); the callers, the hosted
reusable and the `REVIEWER_APP_*` org Actions secrets are deleted. `coordinator-scan.sh`'s
stale-stamp repair recognizes a stamp by the body's `(in-cluster automerge stamp` marker, plus the
hosted reusable's exact body for stamps it left on PRs that are still open.

## Rollout — COMPLETE

All four phases shipped by 2026-07-17 (ADR-093), per-stack extension FU-080/FU-100 (2026-07-27),
and the updater's hosted→in-cluster cutover 2026-08-26 (ADR-111, homelab#745). The phased plan,
the CronJob-era wake mechanics and the reusable-workflow era: git history + TICK-LOG meta-7.

## Decisions (formerly open questions — all resolved)

- **Dep-bump review = split by class (FU-046):** `automerge`-labelled bumps get mechanical
  CI-only approval (the reflex SKIPS them; the automerge stamp approves them — MP-T15); `deps-review` bumps and ARMED `major` bumps ride the LLM
  review path (the migration lens); an UN-ARMED `major` is the coordinator's human lane. A `deps-review`
  bump that is RED or CHANGES_REQUESTED rides the coordinator's `unarmed-major` unit (2026-10-12: the
  reflex is green-only, so the worker adapts on the Renovate branch; five rides, then a human); so does an
  ARMED `automerge` bump that is RED at a settled head (2026-10-28, G12b — #2919) or untouched for a day
  (ADR-162, §Dead runs and no-op rides). The lane is
  the BLAST CLASS's, not semver's (ADR-141, amended 2026-09-27: GitHub Actions bumps of every type
  ride the grouped `automerge` lane until a dependency graduates on evidence; terraform providers
  are the human-plan lane). See [`../renovate.md`](../renovate.md).
- **Squash** for auto-merge (linear master; what the worker arms).
- **Reflex runs in-cluster** (reviewer secrets stay in ns `agent-coordinator`, never GitHub org
  secrets; realized as Argo CronWorkflow + Events edge, ADR-093). The automerge stamp joined it
  2026-12 (ADR-170); the reviewer org secrets the hosted stamp needed retire in its phase 2.
- **Staleness timer T**: red-beyond-T is owned by the ci-red clause (content-based attempts +
  arbitrate cap — MP-T12/T13, shipped 2026-07-28/08-02; **MP-G01** closed); the fix-round bound
  stays the single knob in [`workflow.md`](workflow.md) §Hazards.

## Dead runs and no-op rides (ADR-162)

Every lane above maps a PR *state* to an owner. Two things fall through any such map, and the scan
holds a floor under each (`agents/coordinator-scan.sh`, replay families `stale-armed-retry` and
`unarmed-major`):

- **CI infra-death retry** (block `stale-armed-retry`). For every armed PR that is not parked
  (`major/awaiting-human`, `agent/error`, `agent/arbitrate`, `merge-conflict`), the scan reads the
  workflow runs at the head. Per workflow: a run still going is pending; a `success`, `skipped` or
  `neutral` run satisfies it; otherwise the newest run is a candidate once it has been concluded for
  `SA_GRACE_S` (1 h). A candidate is **dead** when it is a `startup_failure`, or when none of its
  jobs has a step concluded `failure` (a runner that lost its pod, a cancel nothing superseded). Dead
  runs with jobs are re-run (`gh run rerun --failed`). A `startup_failure` cannot be re-run (GitHub
  refuses), so its lost event is re-fired instead: a transient `ci-retry` label, added and removed,
  is one `labeled` event, which `renovate-approve` subscribes to and `ci` does not. One `ci-retry`
  event line per pass, at most `SA_MAX_RETRIES` (3) per head; after that the scan reports `ci-retry EXHAUSTED` and
  stops. A run with a failed step is never re-run here: it is a verdict on the diff and stays with
  `ci-red` / `unarmed-major`. Every unreadable read holds.
- **No-op terminal** (inside block `unarmed-major`). The state-fp debounce assumes a ride changes
  the state it read. When the dispatch marker for the current fingerprint is older than `UM_NOOP_S`
  (24 h), the ride changed nothing: the PR gets `agent/arbitrate` and one event line. Removing the
  label re-opens the rides, as for rides-exhausted.
- **The unit names its class.** An `unarmed-major` unit for an armed `deps-review` or `automerge`
  PR carries `bump-class=<class>` on the launcher's `--item` string; the launcher prompt and the brief
  both say that such a PR is armed by design.

- **Stale mechanical bump** (inside block `unarmed-major`). An armed `automerge` PR on which
  nothing has happened for `UM_STALE_S` (24 h) rides the `unarmed-major` unit whether or not it is
  red. Activity is the newest of the arming, a commit, a comment, a review, and a check starting or
  finishing, all read from the two calls the clause already makes; a PR that is moving is never
  stale. The lane merges within the hour when it works, so the ride's job is to find what never came. The
  retry above has had its three tries by then, and its event lines are on the PR for the ride to read.

- **A moot item is closed, by the ride.** A ride that judges its issue's purpose gone closes the
  issue with the evidence; it never ends by stripping the lifecycle label, because an open issue
  with no `agent/*` label is read by no scan class. The rule lives in the brief
  (`agents/coordinator/README.md`, the label-discipline callouts). Seen on homelab#3247: a
  fix-round issue for #3246 lost its `Fixes` link when the deploy job rewrote the PR body, the
  phantom-review belt re-queued it, and the ride that found it stale left it open and unlabelled.
  There is deliberately no scan closer keyed on `Origin:`: inert follow-up issues are open,
  unlabelled and name a merged PR as their origin by design.

What this floor does not cover: a stale armed `deps-review`, worker or seat PR. Each has a lane
that owns it (the reflex, `ci-red`, `changes-requested`, a codeowner park), and a second ride there
is a collision; ADR-162 widens the stale class per lane, on evidence.

It also does not cover a head with **no run at all**: when GitHub never processes the
`pull_request` event (its 2026-12-02 incident), there is nothing to re-run and no red to read. That
state is detected, not yet retried: `PrHeadWithoutCiRun`
(`argocd/resources/github-exporter/prometheusrule.yaml`) fires after an hour on any open, undrafted
PR in a repo whose PRs normally get a run.

Ruled 2026-12-10 (operator), on that incident's evidence: the retry for a no-run head (close and
reopen, bounded) is built only after `PrHeadWithoutCiRun` has fired on a real event; no belt,
strike or responder is gated on GitHub's own status (`GithubVendorOutage` stays report-only context —
on 2026-12-02 the status page showed the dropped-event components as merely degraded and went green
100 minutes before the incident closed); a detector for a dropped `push` on a default branch waits
for one sighting on the platform.

## Post-merge-push hazard (homelab#1212)

**Auto-merge can land a PR while that PR's own worker pod is still running.** A push the pod makes
afterwards then strands the remainder of the round's directed work on a branch forked off a
pre-round parent, and it lands nowhere.

Nothing in the loop notices. From every angle the outcome reads clean:

- the PR is **merged**, **green**, and **reviewer-approved**;
- the issue closes out through the ordinary merged-closeout path;
- the run stats post normally, and the strike/no-op detectors see nothing (a round that ran and
  pushed is not a no-op round).

Proven live on PR #1206 / issue #1203 (2026-09-01): auto-merge squashed two commits at 18:33:52Z;
the r3 worker force-pushed a third at 18:37:34Z, ~4 minutes later. The cross-repo regression row
directed in round 3 was therefore never on `goal/1162-scan`, and the repo-qualified
`resumable_branches` fix shipped with no replay row pinning it. Only a by-hand diff of merged
files against the round-3 directive found it.

### Guards

Two independent guards were designed, one in each repo; only the homelab half is built:

1. **Launcher-side post-merge-push detector** (`agents/agent-session.sh`, homelab half): after the
   harness exits, if this ride's PR merged during the run and its head branch received commits
   after `mergedAt`, emit ONE loud marker (log line + issue comment) naming the branch so the
   stranded work is salvageable by `--work-branch`. This is the **detection** half — it makes the
   strand visible.

2. **Finalize-side refusal guard** (`agent-finalize`) — **NOT BUILT** (re-checked 2026-10-31:
   agent-runtime master's `agent-base/agent-finalize` has no merged-PR refusal, and
   agent-runtime#66, cited here before, is the unrelated `agent_run_phase_seconds` issue). The
   design: refuse to push when the PR is already merged and park loudly instead of pushing into
   the void — the **prevention** half that would stop the strand from happening.

The detector names the branch so the stranded work is recoverable via `--work-branch` without a
by-hand diff (the resume path already works: #1210 resumes `agent/20260901-165514`).
