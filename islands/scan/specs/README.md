# scan specs — the contract, and how it is worked

The spec system for the scan island, in the shape of the gateway island's
([gateway/specs/README.md](../../../gateway/specs/README.md)): **the reviewer reviews the
result, not the diff.** Every interface has a contract page here with a sibling
`<name>.schema.json`; rows are decision tables of key examples; the replay fixtures are the tests
that would prove them. What the island *is* lives one level up ([../README.md](../README.md));
this directory is only the contract. Written from the point of view of the **redrawn** contracts
([context-and-autonomy.md §Interfaces are redrawn at the cut](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05)):
the item session admits through the gateway's `POST /sessions`, never `/route`; the GitHub
grammar converges on ADR-122 (3)'s one machine block for the body keys, with admission, state and the Goal verdict kept as labels ([SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block)). Where the code has not got there, the row
says so (`⚑ gap`, `🚧 WIP`, "unverified — expected …"). Terms: [glossary.md](glossary.md) and
the platform's [docs/glossary.md](../../../docs/glossary.md).

> Browsable, with the suite's evidence joined into the decision tables of the rules that have tests:
> **[scan-specs.homelab.teststuff.net](https://scan-specs.homelab.teststuff.net)** (LAN/VPN;
> built by [`islands/scripts/specs-site.sh`](../../scripts/specs-site.sh)); the run's Allure report
> is at [`report/index.html`](https://scan-specs.homelab.teststuff.net/report/index.html).

> **Contract for a fresh build** ([../README.md](../README.md)): these pages specify the component
> to be written under `islands/scan/`; the "code" a row cites is the OLD member it replaces, read
> to explain a difference, never as the source ([Built from the specs](../../README.md#built-from-the-specs-never-copied)). Line citations (`file:<n>`) are against the spike's base `c34535a5`
> (2026-11-07) and have drifted on master — the `REPLAY:` sentinels and fixture dirs are the stable
> anchors. Nothing live reads this directory.

## Rules — the pinned process, and what this island adds

The numbered rules 1–11, the test & evidence conventions and the reviewer briefs live ONCE in
allure-behavior-snippets ([ADR-156](../../../docs/adr.md#adr-156--one-portable-specevidence-process-homed-in-allure-behavior-snippets-one-reviewer-runs-two-briefs-2026-10-16)),
pinned by version: **[RULES.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)**,
**[CONVENTIONS.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/CONVENTIONS.md)**.
"Rule N" anywhere in this island means rule N there.

What this island adds, by rule:

- **Rule 1 (gate):** reviewer-gated, not codeowner-gated
  ([§Direction 2](../../../docs/spikes/context-and-autonomy.md#direction-operator-2026-10-05--recorded-not-decided-here)).
  The specs reviewer reads this root: homelab's claim lists it under `extraSpecs` (#3379;
  `agents/specs-reviewer-session.sh` `pack_root_pairs`), a rows review with no tests root declared and no
  evidence — an unproven row carries its `🚧 WIP` / `⚑ gap` mark.
- **Rule 3 (IDs):** the prefix is `SCAN-`; areas `WAKE`, `CLAUSE`, `HOLD`, `LANE`, `DISPATCH`,
  `GH`, `UPDATER`, `REFLEX`, `HANDOFF`, `SIGNAL`, `SWITCH`.
- **Rule 5 (evidence):** The tests root is `islands/scan/tests/`, run by
  `islands/scan/scripts/ci.sh` at the worker's `pr-open` through `diff-ci` and in required `ci`
  (#3391).
  A case drives the island's code through one replay row of the fixture the requirement names,
  carries `rule("SCAN-…")` and the row id, and writes raw Allure results locally. The specs site above renders them for
  browsing; nothing reaches the specs reviewer (an `extraSpecs` root carries no evidence), and no
  `git.commit` stamp is attached.
  A requirement with rule-labelled tests says `🚧 WIP → #3389 — rule-labelled tests in <file>;
  no evidence publisher for this root (fixture: <dir>)` in its Status. A requirement whose
  rule-labelled cases are sourced from its page over a recorded world says `🚧 WIP → #3448 —
  rule-labelled tests in <file> over recorded world <world>; no evidence publisher for this root
  (comparison: <dir>)`. A cell of another page that still names #3490 (a Goal closed validated on
  2026-12-08) is owned by #3448 from that day and is re-pointed with its own page's Status sweep.
  A requirement whose fixture exists but has no tests yet keeps `🚧 WIP — no evidence pipeline yet (fixture: <dir>)`.
  A requirement with no fixture keeps the unverified marker.
  Verified-ness is derived, never declared: nothing on these pages is verified in rule 5's sense
  until an evidence publisher exists for this root.
- **Rule 7 (coupling):** each page's sibling schema annotates paths with `x-requirements`. ⚑ gap:
  no spec gate reads them (the gateway's `gateway/scripts/spec_gate.py` is scoped to `gateway/`).
- **Rows ⇄ fixtures (CONVENTIONS § The intent column):** a table's `description` cell is the
  proving fixture's row id **verbatim** (table-mode `rows.psv` id, or the actions-mode case dir
  name), `world` is the fixture's world, input columns name the `patch` / `env` condition, and the
  expected column is the fixture's `expect?` template (the row's action stream,
  `expected/<expect>.txt`). That is the header-is-the-parameter-list rule mapped onto the
  harness's own argnames (`id · world · patch · env · expect · params`); the join itself is
  unbuilt. That binding stays for a requirement not yet re-sourced. A row that no fixture holds yet is the exception: its section's World line says so, its description is the page's own, and the requirement's Status carries the ⚑ gap that names it. A row that is one pull request of an actions-mode case whose list holds several states is the other exception: its section's World line says so, and its description is the page's own. For a re-sourced requirement
  the header is the parameter list (CONVENTIONS § The intent column), the world is a recorded
  world, no cell names a patch file or a stub variable, and the description stays the replay row
  id where a replay row exists.
- **Rule 9 (external facts):** GitHub REST/GraphQL behaviour (update-branch merge commits,
  `reviewDecision`, review `commit_id` re-pointing, label endpoints, the 500k-node cap) and Argo
  Events/Workflows semantics (Sensor parameter defaults, mutex, CronWorkflow labels) are linked
  with `> **External:**` lines at the requirement that rests on them; a fact read only off the wire
  names where it was observed, a fact nobody read says "verify during implementation".
- **Rule 10 (incompleteness):** the `⚑ gap` rows: self-routing in the scan and the reflex
  (`coordinator_rail`, `rail_model`, the goal-lane Go deferral, the reflex's rail tick gate);
  `/router-status` and `/report/latest` reads against the old proxy; the non-platform stacks'
  coordinator still on `resolve-model.sh` → `/route`; the legacy line-anchored body reads still
  served; no detector + revert drill (P4 (c)).
- **Worlds:** every row names its world ([worlds/README.md](worlds/README.md)). For a requirement
  whose cases are sourced from its page the world is a recorded world (`worlds/<name>/`, the whole
  answers of the surface). Until a requirement is re-sourced its world is a replay world of the
  harness. A row adds its condition in its own cells.
- **Table shape:** expected columns end in `?`; one question per table; the rows brief's
  checklist is advisory. A table between generated-marker comments is rendered from the model file the
  markers name, and the suite fails when the page and a fresh render differ. Mermaid flow overviews are
  omitted (no site build).

## Contract page template

```markdown
---
id: IF-<NAME>
use-cases: [UC-1]
schema: <name>.schema.json
---
# <interface> — one-line purpose

## Interface — the machine half
<coupling table: Requirement · governs (schema) · status (🚧 WIP / ⚑ gap)>

## SCAN-<AREA>-<NAME>
<prose: the system, never its tests (rule 11); code cited as file:line or clause sentinel>
**World:** [<world>](worlds/README.md#<world>)
#### <one question per table>
| description | world | <inputs…> | expect? |
<details markdown="1"><summary>Evidence — latest run</summary> --8<-- "SCAN-<AREA>-<NAME>.md" </details>
```

## Index

Start here: **[use-cases/uc-1-queued-issue.md](use-cases/uc-1-queued-issue.md)** (the spine) →
[scan-decision.md](scan-decision.md) (which items act, which park) →
[dispatch.md](dispatch.md) (what goes to launch) →
[github-grammar.md](github-grammar.md) (what is read and written on GitHub) →
[updater.md](updater.md) · [review-reflex.md](review-reflex.md) · [major-handoff.md](major-handoff.md)
(the merge-path reflexes) → [signals.md](signals.md) (wedge and class signals) → [switch-over.md](switch-over.md) (which member runs in production) ·
[glossary.md](glossary.md) · [worlds/](worlds/README.md).

| Requirement | Page | What it pins | Status |
|---|---|---|---|
| [SCAN-WAKE-DOORBELL](scan-decision.md#scan-wake-doorbell) | scan-decision | a ring is a doorbell, never a work item: collapse, per-stack routing, switchboard fan-out | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_wake_doorbell.py` over recorded world `kube-workflows` (the switchboard rows over the stack file their `stacks` cell states); no evidence publisher for this root (comparison: `doorbell`) |
| [SCAN-WAKE-FASTPATH](scan-decision.md#scan-wake-fastpath) | scan-decision | a unit-carrying ring re-validates the one item, any doubt falls through to the full scan | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_wake_fast_path.py` over recorded worlds `pr-board`, `kube-workers` and `kube-sessions`; no evidence publisher for this root (comparison: `unit-fast-path-author`, `unit-fast-path-blocked-on`, `fu143-fast-path-goal-head`, the two `fast-path` cases of `session-belt`) · the goal clauses on the fast path (`doorbell/goal-fast-path`, ruled `new`) → #3448 |
| [SCAN-CLAUSE-OWNERSHIP](scan-decision.md#scan-clause-ownership) | scan-decision | every admissible issue state is owned by exactly one clause; the human gates by none | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_ownership.py` over recorded world `issue-board`; no evidence publisher for this root (comparison: `clause-coverage`) · the "unmoved" half of the frozen-PR predicate → #3448 |
| [SCAN-CLAUSE-QUEUED](scan-decision.md#scan-clause-queued) | scan-decision | `agent/queued` is the one dispatch precondition; dependencies gate it | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_queued.py` over recorded world `issue-board`; no evidence publisher for this root (comparison: `queued-body-tsv`, `queued-derivation`; fixture: `queued-classification`, `review-only-label-combinations`, `unblocked-unlabeled`, `blocked-by-duplicate`, not compared yet) · the report-only lines, the context-only report, a blocker closed as not planned or as a duplicate, a queued issue of class `goal` (built, no row), and the rows its `🚧 WIP — no row yet` sentence lists → #3448 |
| [SCAN-HOLD-STRUCTURAL](scan-decision.md#scan-hold-structural) | scan-decision | guarded / operator-lane / governance footprints are reported, never dispatched, never labelled | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_hold_structural.py` over recorded worlds `issue-board` and `remote-guard`; no evidence publisher for this root (fixture: `scan-guarded`, `scan-governance`, `classify-touches-repo`, not compared yet) · the tables `#### Is this footprint dispatchable?` and `#### Who may author this path? (the operator-lane classification)` → #3448 |
| [SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient) | scan-decision | footprint, WIP ceiling, item session in flight, per-base PR cap hold new work | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_hold_footprint.py`, `islands/scan/tests/test_scan_hold_item_session.py`, `islands/scan/tests/test_scan_hold_wip.py` and `islands/scan/tests/test_scan_hold_pr_cap.py` over recorded world `issue-board`, and in `islands/scan/tests/test_scan_facts.py` over recorded worlds `kube-workers` and `kube-sessions`; no evidence publisher for this root (comparison: `scan-touches-footprint-hold`, `footprint-hold-goal-exempt`, `footprint-hold-writerless`, `pr-cap-per-base`, `session-belt`, `live-worker-pod`) · the tables `#### Does the footprint entry hold?` and `#### Is a worker live?`, a `goal-decompose` unit under the cap (built, no row), and the codeowner-park cap → #3448 (fixture: `footprint-entry-split`, `footprint-conflict-predicate`) |
| [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr) | scan-decision | the PR clauses own the un-armed and the escalated; the armed track is the reflex's | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_pr_changes_requested.py`, `…_merge_conflict.py`, `…_blocked_on.py`, `…_currency.py`, `…_noop_round.py`, `…_escalate.py`, `…_escalate_rides.py`, `…_escalate_noop_ride.py`, `…_escalate_ci_red.py`, `…_escalate_arbitrate.py`, `…_renovate_tick.py`, `…_unarmed_major.py`, `…_unarmed_major_armed.py`, `…_unarmed_major_currency.py`, `…_unarmed_major_settle.py`, `…_unarmed_major_noop_ride.py`, `…_unarmed_major_marker.py`, `…_ci_red.py`, `…_ci_red_holds.py`, `…_ci_red_rounds.py`, `…_ci_red_gates.py` and `…_arbitrate.py` (each `islands/scan/tests/test_scan_pr…`) over recorded world `pr-board`; no evidence publisher for this root (comparison: `changes-requested`, `merge-conflict`, `cr-merge-conflict-deadlock`, `unarmed-major`, `arbitrate`, the `ci-red-*` families, the four `renovate-rebase-tick-*` families; fixture: `unowned-pr-backstop`, `fu124-nudge`, not compared yet) · the report-only orphan and the un-armed reviewable bump (`unowned-pr-backstop`), and the update-branch nudge (`fu124-nudge`) → #3448 |
| [SCAN-CLAUSE-DEBOUNCE](scan-decision.md#scan-clause-debounce) | scan-decision | a condition over unchanged PR state is a report line, not a fresh unit (the state fingerprint) | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_assembly.py` and `islands/scan/tests/test_scan_goal_marker.py` over recorded worlds `goal-checkpoint` and `goal-tree`; no evidence publisher for this root (comparison: `assembly-cr-debounced`, `assembly-cr-merge-debounced`, `assembly-cr-dispatch-marker`, `assembly-ci-red/debounced`, `assembly-ci-red/dispatch-marker`; `merge-conflict/debounced`, `unarmed-major/debounced`, `unarmed-major/content-push-rearms` and `ci-red-rerun-wake-dispatch` are compared with their families, and their entries' gates and marker writes are [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)'s rows; fixture: `state-fp`, `goal-checkpoint-b-dispatch-marker`, `goal-checkpoint-c-dispatch-marker`, not compared yet) · the gate and marker of `infra-enrich` → #3448 |
| [SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom) | scan-decision | a lifecycle label no live pod or PR backs is reconciled after it persists | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_c4c5.py` over recorded world `issue-board`, and in `islands/scan/tests/test_scan_relabel.py` and `islands/scan/tests/test_scan_closeout.py` over recorded world `closeout`; no evidence publisher for this root (comparison: `c4c5-open-pr-link`, `c4c5-pod-liveness`; fixture: `c4c5-bodies-probe-fail`, `c4c5-infeasible`, `c4c5-ambig-decidable`, `c4c5-ambig-decidable-cross-repo`, `review-phantom-belt`, `done-phantom-belt`, `review-flip-belt`, not compared yet) · the comparison of the relabel stage with `c4c5-infeasible`, `review-phantom-belt`, `done-phantom-belt` and `review-flip-belt`, and a row with several abandoned issues → #3448 |
| [SCAN-CLAUSE-FLEET](scan-decision.md#scan-clause-fleet) | scan-decision | one fleet fault is one latch, not N parks; it unlatches when its cause closes green · `⚑ gap`: the old script's fleet reader still runs once a day | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_fleet_strike.py`, `islands/scan/tests/test_scan_fleet_unlatch.py` and `islands/scan/tests/test_scan_fleet_lists.py` over the family worlds of `fleet-reader-rekey`, `fleet-strike-reader` (`world-resolved`, `world-spoofed`) and `fleet-fault-unlatch-*` (no recorded world); no evidence publisher for this root (comparison: `fleet-reader-rekey`, `fleet-fault-unlatch-*`; fixture: `fleet-strike-reader`, not compared yet; `ci-red-fleet-hold` is compared with the `ci-red` entry, [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)'s) · ⚑ gap (2026-12-23, PR #5006 → work #3448): the old script's fleet reader, which reads the old proxy's `/router-status`, still runs for this stack once a day, in the `janitor-platform` run |
| [SCAN-CLAUSE-GOAL](scan-decision.md#scan-clause-goal) | scan-decision | the goal lane: decompose, checkpoint, merged-closeout, harvest disposition | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_checkpoint_b.py`, `islands/scan/tests/test_scan_goal_lane.py`, `islands/scan/tests/test_scan_assembly.py` and `islands/scan/tests/test_scan_harvest.py` over recorded worlds `goal-checkpoint`, `goal-tree` and `issue-board`, and in `islands/scan/tests/test_scan_closeout.py` and `islands/scan/tests/test_scan_closeout_goal.py` over recorded world `closeout`; no evidence publisher for this root (comparison: `goal`, `assembly-cr-*`, `assembly-ci-red`, `merged-closeout-label-free`, `merged-closeout-ilg06-detect`, `merged-closeout-ilg06-detect-beyond-window`, `merged-closeout-default-branch`, `fu143-goal-child-closeout`, `harvest`, `goal-ancestor`; fixture: `goal-budget-gate`, not compared yet) · the themed route of an assembly pull request, the orphan line of an `adopted` open member, the `Budget:` stop of the ancestor walk, leg 3's claim-after-merge check (homelab#1472), the `epic_dispositions` write, and the rows its `🚧 WIP — no row yet` sentences list → #3448 |
| [SCAN-LANE-WALK](scan-decision.md#scan-lane-walk) | scan-decision | one unit per (repo, base) lane per pass, fixed clause priority, aging after N lost dispatches | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_walk.py` and `islands/scan/tests/test_scan_run.py` over recorded world `issue-board`, the seven pass tables with `pr-board` and the stage table on stand-in processes, and in `islands/scan/tests/test_scan_stack.py` on stand-in processes (no recorded world); no evidence publisher for this root (comparison: `scan-lane-walk`) · the units of `infra-enrich` → #3448 |
| [SCAN-DISPATCH-ITEM](dispatch.md#scan-dispatch-item) | dispatch | the item argv the launch side receives — `repo item clause [class parent work-branch goal bucket harvest themes bump-class]`, `--wip`, `--detach` · `⚑ gap`: `--model` still sent | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch.py` over recorded world `kube-workers`; no evidence publisher for this root (comparison: `fu146-resumable-quoted`; fixture: `coordinator-pod-manifest`, not compared yet) · the rendered pod and the theme tokens → #3890 · ⚑ gap (2026-11-30, PR #3968 → work #3890): `--model` still sent |
| [SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic) | dispatch | one coordinator pod per (repo, item); exit 3 = a racing dispatcher won, the walk moves on | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch.py` over recorded world `kube-sessions`; no evidence publisher for this root (comparison: `session-atomic-gate`; fixture: `fu146-dispatch-loop-scan`, `fu146-dispatch-loop-exit1`, not compared yet) · the `create` entry runs in production since Goal #4305 ([switch-over.md](switch-over.md#scan-switch-select)) · the scan's two exit rows → #3890 |
| [SCAN-DISPATCH-ADMISSION](dispatch.md#scan-dispatch-admission) | dispatch | the item session's LLM is admitted by the gateway (`POST /sessions`, role coordinator) · `⚑ gap`: platform stack only; scan-side rail probe | 🚧 WIP → #3890 — no evidence pipeline yet (fixture: `coordinator-gateway-session`, `coordinator-pick-rail`, `coordinator-adopt-model`) · ⚑ gap (2026-11-30, PR #3968 → work #3890): platform stack only; scan-side rail probe |
| [SCAN-DISPATCH-RERUN](dispatch.md#scan-dispatch-rerun) | dispatch | a no-op round after an ARBITRATE directive is re-run by a launch pod, no session | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch_rerun.py` over recorded world `kube-workers` (the `launch` entry reads none); no evidence publisher for this root (fixture: `coordinator-launch-mode`, `arbitrate/no-op-after-directive*`, not compared yet) · the `--launch` pod and the emit side → #3890 |
| [SCAN-GH-LABELS](github-grammar.md#scan-gh-labels) | github-grammar | the label vocabulary the island reads and writes; writes ride REST, add before remove | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_gh_labels.py` over recorded worlds `pr-board` and `pr-handoff`; no evidence publisher for this root (comparison: the `*-graphql-drained` rows of `updater`, `major-handoff`, `reflex-breaker` and `fleet-reader-rekey`; fixture: `parks-graphql-drained` of `c4c5-infeasible`, not compared yet) · the four rows whose world is `—` (the two reflex breakers', the park's, the fleet latch's) → #3448 |
| [SCAN-GH-BODY](github-grammar.md#scan-gh-body) | github-grammar | every body read goes through the one parser; a malformed block holds the issue | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_grammar.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (comparison: `queued-body-tsv`, through the queued clause's entry; fixture: `body-block-malformed`, `touches-malformed`, `issue-body`, `depends-on-retired-format`, not compared yet) |
| [SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers) | github-grammar | the machine comments the scan writes or reads: `state-fp:`, `agent-event`, `blocked-on`, `AGENT_*` lines | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_grammar.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (fixture: `blocked-on-anchor`, `c4c5-infeasible`, `state-fp`, not compared yet) · the `AGENT_INFEASIBLE:` read and the phantom audits' `agent-event` lines → #3448 |
| [SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block) | github-grammar | the five facts of an issue from one read: class and budget in the machine block; admission, state and Goal verdict as labels | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_item_facts.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (comparison: none — no replay family holds this requirement) |
| [SCAN-UPDATER-PICK](updater.md#scan-updater-pick) | updater | leg 1: one merge-ready, armed, BEHIND PR per lane, oldest first, a wedged oldest skipped · a PR whose red is inherited from its base is updated too · a lane with a pull request in flight is not updated | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-UNSTRAND](updater.md#scan-updater-unstrand) | updater | leg 2: a CHANGES_REQUESTED ∧ BEHIND PR with new content is brought current · not while its head's `ci` is in flight, and not a green head before its verdict | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-CONFLICT](updater.md#scan-updater-conflict) | updater | leg 3: armed ∧ DIRTY carries `merge-conflict`, and only while it is | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-RENOVATE](updater.md#scan-updater-renovate) | updater | Renovate owns its own currency; the merge-ready exception; the hand-back | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; the `fu124-nudge` half is the scan clause's, not built (comparison: `updater`, `fu124-nudge`) |
| [SCAN-UPDATER-DEADRUN](updater.md#scan-updater-deadrun) | updater | leg 4: a workflow run that died at an armed PR's head with no failed step is started again, at most three times a head; the cancelled twin of a green run at once | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater_deadrun.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `stale-armed-retry`) |
| [SCAN-REFLEX-GATE](review-reflex.md#scan-reflex-gate) | review-reflex | the tick runs only when a rail is clear and only over repos not parked by slo-teeth or opt-out · `⚑ gap`: the rail probe is self-routing | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `reflex-tick`, `slo-teeth`, `reviewer-optout`) · ⚑ gap (2026-11-15, PR #3418 → work #3448): the rail probe is self-routing |
| [SCAN-REFLEX-PICK](review-reflex.md#scan-reflex-pick) | review-reflex | armed ∧ green ∧ ¬DIRTY ∧ reviewable, one per lane, oldest; ARMED PRs only | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `review-pick`, `assembly-review-dispatch`) · ⚑ gap (2026-11-23, PR #3698 → work #3448): the old reflex (`agents/review-reflex.sh`) and its review-pick fixtures tell a merge commit by its headline, not its parents |
| [SCAN-REFLEX-BREAKER](review-reflex.md#scan-reflex-breaker) | review-reflex | a bot APPROVED at head, or a bot verdict at head that no body edit answers before the next one, trips `agent/error`; the round cap escalates to `agent/arbitrate` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `reflex-breaker`) · appending the `arbitrate` event to an `agent-summary` comment the PR already has → #3448 · ⚑ gap (2026-11-30, PR #3897 → work #4709): the sum of verdicts across every PR of one issue is not read |
| [SCAN-REFLEX-REARM](review-reflex.md#scan-reflex-rearm) | review-reflex | a worker PR that arrived un-armed is armed (C9), never a major or a stacked PR | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `c9-rearm`) |
| [SCAN-REFLEX-DECORRELATE](review-reflex.md#scan-reflex-decorrelate) | review-reflex | the reviewer is told the model the fix rode on · `⚑ gap`: read from the old proxy's `/report/latest` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `decorrelate-resolution`) · ⚑ gap (2026-11-15, PR #3418 → work #3448): reads the old proxy's `/report/latest` |
| [SCAN-REFLEX-RUN](review-reflex.md#scan-reflex-run) | review-reflex | one run over a stack's repos: the gate's helpers, the reap of finished reviewer pods, one read of the live ones, the decision per repo, the launches capped at `REVIEW_CONCURRENCY` | 🚧 WIP → #4140 — rule-labelled tests in islands/scan/tests/test_review_tick.py over recorded worlds pr-board and kube-reviewers; no evidence publisher for this root |
| [SCAN-HANDOFF-GATE](major-handoff.md#scan-handoff-gate) | major-handoff | `major/awaiting-human` only with the bot's APPROVED at head carrying the four headings; exit 0/3/4/5 | 🚧 WIP → #3490 — rule-labelled tests in islands/scan/tests/test_major_handoff.py over recorded world `pr-handoff`; no evidence publisher for this root (comparison: `major-handoff`) |
| [SCAN-HANDOFF-ARM](major-handoff.md#scan-handoff-arm) | major-handoff | a packaging-only chart major arms instead of parking | 🚧 WIP → #3490 — rule-labelled tests in islands/scan/tests/test_major_handoff.py over recorded world `pr-handoff`; no evidence publisher for this root (comparison: `major-handoff`) |
| [SCAN-SIGNAL-PHASE](signals.md#scan-signal-phase) | signals | the scan's phase marker, and the wedge alert's two branches | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded world `push-scan`; the wedge alert's rows are proven by `agents/scan-wedge-alert-test.sh`; no evidence publisher for this root (comparison: `scan-phase-marker`) |
| [SCAN-SIGNAL-DISPATCH](signals.md#scan-signal-dispatch) | signals | dispatch latency rows and the edge/cron wake gauges | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded worlds `kube-workflows` and `push-scan`; no evidence publisher for this root (comparison: `dispatch-phase`) · the launcher half → #3890 |
| [SCAN-SIGNAL-CLASS](signals.md#scan-signal-class) | signals | one `agent_item_class` row per item per pass, its since-timestamp carried | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded world `push-scan`, and in `islands/scan/tests/test_scan_classes.py` over `issue-board`; no evidence publisher for this root (comparison: `item-class`, `item-class-batch`) |
| [SCAN-SIGNAL-REVERT](signals.md#scan-signal-revert) | signals | the island's own detector, revert path and drill (P4 (c)) | ⚑ gap (2026-11-30, PR #3900 → work #3891): no detector of a scan that dispatches the wrong unit, no drill |
| [SCAN-SWITCH-SELECT](switch-over.md#scan-switch-select) | switch-over | an entry point runs the island's member, or the old script when `SCAN_ISLAND_FALLBACK` selects it; arguments, output and exit code pass through | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_switch.py; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded world — the selected member is a stand-in process |
| [SCAN-SWITCH-REPORT](switch-over.md#scan-switch-report) | switch-over | each run is pushed to the Pushgateway — which member ran, its exit code, whether it erred; `ScanIslandMemberErred` fires on a new member that errs for 45 minutes; `ScanIslandDispatchRefusing` and `ScanIslandUpdaterSilent` read the same report | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_switch.py; the alerts' rows are proven by argocd/resources/pushgateway/scan-island-member.promtool-test; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded Pushgateway world — its answer is a stand-in status |
| [SCAN-SWITCH-SHADOW](switch-over.md#scan-switch-shadow) | switch-over | the island's pass and the old member's report mode run on one live board behind a write guard; each item they decide differently is one line | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_shadow.py; no evidence publisher for this root · ⚑ gap (2026-12-22 → work #3448): no recorded world — both members are stand-in processes |
