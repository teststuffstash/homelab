---
id: IF-SCAN-DECISION
use-cases: [UC-1]
schema: scan-decision.schema.json
---
# `coordinator-scan.sh` — which items act, which park, which unit each lane dispatches

*Is there anything a coordinator session would act on — and if so, which one unit per lane?* The
scan is woken by a [doorbell](glossary.md#doorbell) (`POST /coordinate`) or its per-stack cron,
re-lists every open issue and PR of the stack's repos, runs each [clause](glossary.md#clause)
over that snapshot, reports every [hold](glossary.md#hold), and hands at most one
[unit](glossary.md#unit) per (repo, base) lane to [dispatch.md](dispatch.md). It never writes a
code change, a branch, an approval or a merge; its writes are the lifecycle reconciliations of
[github-grammar.md](github-grammar.md) and the markers that debounce it
([ADR-094](../../../docs/adr.md#adr-094--item-scoped-coordinator-dispatch-the-scan-schedules-the-llm-judges)).
The predicate it implements is the brief's §State machine
([agents/coordinator/README.md](../../../agents/coordinator/README.md)) and the issue machine
[issue-lifecycle-fsm.md](../../../docs/agents/issue-lifecycle-fsm.md) (IL-T*); the scan's header
comment (`coordinator-scan.sh:7-30`) states the actionability predicate in one place and must
track the brief. Terms: [glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`scan-decision.schema.json`](scan-decision.schema.json)** holds the doorbell payload, the unit
grammar, the hold report line and the clause enum.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-WAKE-DOORBELL](#scan-wake-doorbell) | `doorbell`, `env.SCAN_*` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `doorbell`) |
| [SCAN-WAKE-FASTPATH](#scan-wake-fastpath) | `doorbell.unit`, `unit` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `unit-fast-path-author`, `unit-fast-path-blocked-on`, `fu143-fast-path-goal-head`, `session-belt`) |
| [SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership) | `clause` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_ownership.py` over recorded world `issue-board`; no evidence publisher for this root (comparison: `clause-coverage`) · the "unmoved" half of the frozen-PR predicate → #3448 |
| [SCAN-CLAUSE-QUEUED](#scan-clause-queued) | `unit` (4/5-field) | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_queued.py` over recorded world `issue-board`; no evidence publisher for this root (comparison: `queued-body-tsv`, `queued-derivation`) · the report-only lines, the context-only report, a queued issue of class `goal`, a blocker closed as not planned or as a duplicate, and the rows its `🚧 WIP — no row yet` sentence lists → #3448 (fixture: `queued-classification`, `review-only-label-combinations`, `unblocked-unlabeled`, `blocked-by-duplicate`) |
| [SCAN-HOLD-STRUCTURAL](#scan-hold-structural) | `hold.kind = structural` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_hold_structural.py` over recorded world `issue-board`; no evidence publisher for this root (fixture: `scan-guarded`, `scan-governance`, `classify-touches-repo`, not compared yet) · another repository's guarded set, and the tables `#### Is this footprint dispatchable?` and `#### Who may author this path? (the operator-lane classification)` → #3448 |
| [SCAN-HOLD-TRANSIENT](#scan-hold-transient) | `hold.kind = transient` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_hold_footprint.py`, `islands/scan/tests/test_scan_hold_item_session.py`, `islands/scan/tests/test_scan_hold_wip.py` and `islands/scan/tests/test_scan_hold_pr_cap.py` over recorded world `issue-board`, and in `islands/scan/tests/test_scan_facts.py` over recorded worlds `kube-workers` and `kube-sessions`; no evidence publisher for this root (comparison: `scan-touches-footprint-hold`, `footprint-hold-goal-exempt`, `footprint-hold-writerless`, `pr-cap-per-base`, `session-belt`, `live-worker-pod`) · the tables `#### Does the footprint entry hold?` and `#### Is a worker live?`, a `goal-decompose` unit under the cap, and the codeowner-park cap → #3448 (fixture: `footprint-entry-split`, `footprint-conflict-predicate`) |
| [SCAN-CLAUSE-PR](#scan-clause-pr) | `unit` (3-field), `clause` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_pr_changes_requested.py`, `islands/scan/tests/test_scan_pr_merge_conflict.py`, `islands/scan/tests/test_scan_pr_blocked_on.py` and `islands/scan/tests/test_scan_pr_currency.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `changes-requested`, `merge-conflict`; fixture: `unarmed-major`, `arbitrate`, `ci-red-*`, `unowned-pr-backstop`, `fu124-nudge`, not compared yet) · the WIP ceiling and the no-op-round check of `changes-requested`, an item session of the pull request's own item, the write of the `state-fp:merge-conflict:` marker at dispatch, the Renovate rebase tick, and the `unarmed-major`, `ci-red` and `arbitrate` entries → #3448 · ⚑ gap (2026-11-29, PR #3859 → work #3448): the old scan's `merge-conflict` filter leaves every CHANGES_REQUESTED PR to `changes-requested`, and no replay row holds the four `merge-conflict-cr-*` rows |
| [SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce) | (marker — [github-grammar.schema.json](github-grammar.schema.json) `markers.state_fp`) | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `state-fp`, `assembly-cr-debounced`, `unarmed-major/debounced`, not compared yet; `merge-conflict/debounced` is compared with the `merge-conflict` family against the clause's entry and is equal: the currency gate of that entry is built, and its rows and rule-labelled tests are [SCAN-CLAUSE-PR](#scan-clause-pr)'s) · the write of the marker at dispatch, and the gates of `arbitrate`, `ci-red`, `infra-enrich`, `unarmed-major` and `assembly-cr` → #3448 |
| [SCAN-CLAUSE-PHANTOM](#scan-clause-phantom) | `clause` (`c4c5-redispatch`) | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_c4c5.py` over recorded world `issue-board`; no evidence publisher for this root (comparison: `c4c5-open-pr-link`, `c4c5-pod-liveness`; fixture: `c4c5-bodies-probe-fail`, `c4c5-infeasible`, `c4c5-ambig-decidable`, `c4c5-ambig-decidable-cross-repo`, `review-phantom-belt`, `done-phantom-belt`, `review-flip-belt`, not compared yet) · a goal child's decidability, the reconciles that write, and the `strike-held` class row → #3448 |
| [SCAN-CLAUSE-FLEET](#scan-clause-fleet) | — | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `fleet-reader-rekey`, `fleet-strike-reader`, `fleet-fault-unlatch-*`, `ci-red-fleet-hold`) · ⚑ gap (2026-11-15, PR #3450 → work #3448): reads the old proxy's `/router-status` |
| [SCAN-CLAUSE-GOAL](#scan-clause-goal) | `unit` (`goal-*`, `merged-closeout`) | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `goal`, `goal-ancestor`, `harvest`, `merged-closeout-*`, `fu143-goal-child-closeout`, `assembly-cr-*`, `goal-budget-gate`) · trigger (b) hold → #3448 — rule-labelled tests in `islands/scan/tests/test_checkpoint_b.py` over recorded world `goal-checkpoint` (comparison: `goal`, the trigger (b) rows) ⚖ |
| [SCAN-LANE-WALK](#scan-lane-walk) | `clause` (priority order), `lane` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_scan_walk.py` and `islands/scan/tests/test_scan_run.py` over recorded world `issue-board`, the three pass tables with `pr-board`; no evidence publisher for this root (comparison: `scan-lane-walk`) · the units of every clause but the queued clause, `c4c5-redispatch`, `changes-requested` and `merge-conflict` → #3448 |

## The wake

### SCAN-WAKE-DOORBELL

A ring is a doorbell, never a work item: the `/coordinate` payload
(`{repo, unit, loop_ns, stack, source, rail}`, every field optional) only scopes the pass, and
the scan re-applies the full predicate (`coordinate-argo.yaml:10-16`). A ring that carries a
`loop_ns` submits the per-stack scan into that namespace (`--spawn`, `SCAN_STACK`, `LOOP_NS`);
every other ring submits the [switchboard](../../../docs/glossary.md) (`--switchboard`,
ADR-120), which lists no GitHub state and spawns no LLM: a capacity ring — a ring whose `source` is `capacity` and that carries no `loop_ns`; it is not a full ring, whatever else it carries — fans out to every
graduated stack, each ring carrying the capacity ring's `source` and `rail` and the stack's `loop_ns`, a repo-dumb full ring (no `unit`, no `loop_ns`) rings each graduated stack with
its resolved `{stack, loop_ns}` and `unit: -`, a repo-dumb unit ring resolves its repo to its graduated stack and rings it with the same `unit`, a
ring already routed per-stack exits, and a stack that is not graduated is reported as served by
no scan path, a warning that fires on every switchboard pass that reaches the fan-out of a full
ring, not on a capacity ring (`coordinator-scan.sh` `switchboard` block, :1456). A starting full scan absorbs (deletes)
every pending sibling `coordinate*` workflow in its namespace before listing GitHub (the
`doorbell-collapse` block, ADR-106 (5)), so a burst of rings is one pass.

> **External:** MUST — [Argo Events · Sensor trigger parameters § `dataKey` with a static `value` fallback](https://argoproj.github.io/argo-events/tutorials/02-parameterization/) (page and anchor not read this session — verify during implementation) — a missing body key keeps the static default (`repo: all`, `unit: -`) — verify during implementation.

**World:** the `doorbell` family's per-case worlds, `doorbell/<case>` ([worlds/README.md](worlds/README.md#family-worlds-fixture-local-worldsname-named-in-rowspsv)): the pending workflow list and the `stacks.json` mirror are as the row's `ring` and `stacks` cells state them.

#### What does a ring cause?

Legend: `—` in `stacks` means the row's outcome does not read the stack list.

| description | world | ring | stacks | expect? |
|---|---|---|---|---|
| collapse | doorbell/collapse | full scan starting with pending sibling `coordinate*` workflows | — | the siblings deleted before the GitHub list |
| switchboard-capacity | doorbell/switchboard-capacity | `source: capacity`, `rail: go`, no `unit`, no `loop_ns` | `circles` graduated, `newborn` not | every graduated stack rung (`circles` only, with `source`, `rail`, `loop_ns`), no board scan, no no-scan-path warning |
| ⚖ switchboard-fanout | doorbell/switchboard-fanout | repo-dumb full ring | `circles` graduated, `newborn` not | `circles` (the one graduated stack) rung into its namespace; a no-scan-path warning names `newborn` |
| switchboard-routed | doorbell/switchboard-routed | a ring already carrying `loop_ns`, reaching a switchboard pass | — | exit, nothing rung |
| switchboard-unit | doorbell/switchboard-unit | `unit: changes-requested\|<repo>\|pr-N`, no `loop_ns` | the ring's repo belongs to a graduated stack | the repo's stack rung with that unit |
| fanout | doorbell/fanout | repo-dumb ring from a stack emitter: `{"repo": "all"}`, no `unit`, no `loop_ns`, edge-woken | `circles`, `sleep` graduated | each graduated stack rung with its resolved `{stack, loop_ns}` and `unit: -` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-WAKE-DOORBELL.md"

</details>

### SCAN-WAKE-FASTPATH

A ring whose emitter already knows its unit (a reviewer verdict computes
`changes-requested|<repo>|pr-N` in script code) skips the multi-repo sweep: the scan re-validates
that one item — breaker label, capacity, WIP, the item session belt, a goal-head PR's FU-143
exclusion, a `blocked-on:` marker — and any doubt returns to the full scan without a fast-path dispatch, so the compound is
only ever cheaper, never weaker. A `coordinator-<repo>-pr-<n>` session pod already Running for the
item is not doubt but the item's in-flight work: the fast path holds the unit, dispatching nothing
and not falling through to the full scan (FU-146) (`fast_unit_dispatch`, the `unit-fast-path` block, :1497). A session-pod probe that fails is doubt: the unit returns to the full scan. The
v1 whitelist is `changes-requested`, plus the goal clauses (`doorbell/goal-fast-path`). A whitelisted unit whose re-validation finds no doubt dispatches on the fast path; in the table below, every re-validated condition a row's state does not name passes.

**World:** per-case recorded PR views, one family world per row ([worlds/README.md](worlds/README.md#family-worlds-fixture-local-worldsname-named-in-rowspsv)); the two `session-belt` rows add the answer of the item session pod probe. Each is as the row's `unit ring state` cell states it.

#### When does a unit ring dispatch without the full scan?

| description | world | unit ring state | expect? |
|---|---|---|---|
| unit-fast-path-author | unit-fast-path-author | `changes-requested` on a worker-authored PR | fast-path dispatch |
| unit-fast-path-blocked-on | unit-fast-path-blocked-on | `changes-requested` on a worker-authored PR; the PR's newest ruling carries `blocked-on:` still unresolved | falls through, no dispatch |
| fu143-fast-path-goal-head | fu143-fast-path-goal-head | `changes-requested` on the assembly PR; the PR's head is `goal/**` | falls through (FU-143 exclusion) |
| fast-path | session-belt/fast-path | `changes-requested` on a worker-authored PR; a `coordinator-<repo>-pr-<n>` pod is Running | held (item session in flight) |
| fast-path-probe-fail | session-belt/fast-path-probe-fail | `changes-requested` on a worker-authored PR; the session-pod probe fails | falls through to the full scan |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-WAKE-FASTPATH.md"

</details>

## The clauses

### SCAN-CLAUSE-OWNERSHIP

Every admissible issue state is owned by exactly one issue-level clause, and the human gates and
terminals by none: `queued-dispatch` owns `agent/queued`, `c4c5-redispatch` an abandoned
`agent/in-progress`, `review-phantom` an `agent/review` with no frozen PR, `frozen-open-pr` an
`agent/review` whose PR is armed ∧ bot-APPROVED ∧ green ∧ BEHIND ∧ unmoved; `agent/blocked`,
`agent/error` (the FU-069 breaker) and `agent/done` match none, and neither does an `agent/in-progress`
issue that still has a writer. The PR-level clauses key on PR
state and are not in this table ([SCAN-CLAUSE-PR](#scan-clause-pr)).

An `agent/in-progress` issue is abandoned when it has no live worker pod, no item session pod and no open PR that strongly links it.

An open PR strongly links an issue when its body holds `implements`, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` or `resolved` (any letter case, not directly after a letter), then spaces or tabs, then `#<n>` with no digit after it; or when a line of its body starts, after any leading spaces or tabs, with `issue:` (any letter case), then any spaces or tabs, then `#<n>` with no digit after it — the `Issue: #<n>` trailer. ⚖ The trailer is a strong link, as in the old member's one predicate (`STRONG_LINK_JQ`, `coordinator-scan.sh:1141`, #2562); the alternative, link words only, calls an issue abandoned while an open pull request that carries only the trailer owns it. ⚖ `close`, `fix` and `resolve` are link words, as GitHub's closing keywords and the old member's pattern have them; the alternative keeps the seven longer words. A body that names `#<n>` with no link word before it and no trailer does not link it. Unverified, no row: `close` and `resolve` (the row holds `fix`); a link word directly after a letter (`prefix #<n>`); `fixe`, which the old member's pattern takes and this one does not; a trailer that does not start its line; `#<n>` with a digit after it; `#<n>` with a letter or `_` directly after it (`Fixes #<n>a`), which this pattern links and the old member's, a word boundary after the number, does not.

A frozen PR names the issue in its body (`#<n>` at a word boundary), is armed, has `reviewDecision` APPROVED, merge state BEHIND, and every check of its roll-up concluded SUCCESS, NEUTRAL or SKIPPED; an issue wearing `agent/error` or `agent/blocked` has no frozen PR. 🚧 WIP → #3448: "unmoved" — the PR's `updatedAt` unchanged since the pass before — is a comparison across two passes and is not built; one pass reads the four conditions above.

Ownership does not read the class or `agent-fix`: a queued Goal and a queued fix have the same owner. An `agent/review` issue whose PR is not frozen — no PR, or an open PR that is moving — is `review-phantom`'s.

**World:** `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)). The `live worker or session pod` cell is the facts file the row gives the entry (`python -m scan_island.scan <owner/repo> --facts <file>`): `a live worker pod` lists the issue in `live_workers`, `no` gives an empty `live_workers` and an empty `session_pods` — an input of the row, not something the world holds.

#### Which clause owns this issue state?

| description | world | labels | `Class:` in the body's block | live worker or session pod | the issue's open PR | owners? |
|---|---|---|---|---|---|---|
| queued | issue-board | `agent/queued` | fix | no | none | `queued-dispatch` |
| queued-goal | issue-board | `agent/queued` | goal | no | none | `queued-dispatch` |
| in-progress | issue-board | `agent/in-progress` | fix | no | none | `c4c5-redispatch` |
| review | issue-board | `agent/review`, `agent-fix` | fix | no | none | `review-phantom` |
| review-no-fix | issue-board | `agent/review` | fix | no | none | `review-phantom` |
| review-frozen | issue-board | `agent/review` | fix | no | body `Implements #<the issue>`; armed; `reviewDecision` APPROVED; BEHIND; every check SUCCESS | `frozen-open-pr` |
| blocked | issue-board | `agent/blocked` | fix | no | none | none |
| error | issue-board | `agent/error` | fix | no | none | none |
| done | issue-board | `agent/done` | fix | no | none | none |
| in-progress-live | issue-board | `agent/in-progress` | fix | a live worker pod | none | none |
| in-progress-open-pr | issue-board | `agent/in-progress` | fix | no | body `Implements #<the issue>`; not armed; CLEAN | none |
| ⚖ in-progress-open-pr-trailer | issue-board | `agent/in-progress` | fix | no | body `Issue: #<the issue>`; not armed; CLEAN | none |
| ⚖ in-progress-open-pr-fix | issue-board | `agent/in-progress` | fix | no | body `fix #<the issue>`; not armed; CLEAN | none |
| in-progress-open-pr-mention | issue-board | `agent/in-progress` | fix | no | body `Coverage map: #<the issue> is the scan clause`; not armed; CLEAN | `c4c5-redispatch` |
| review-open-pr-not-frozen | issue-board | `agent/review` | fix | no | body `Implements #<the issue>`; armed; `reviewDecision` empty; CLEAN; every check SUCCESS | `review-phantom` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-OWNERSHIP.md"

</details>

### SCAN-CLAUSE-QUEUED

`agent/queued` is the ONE dispatch precondition (ADR-122 (2)); `agent-fix` is never re-tested.
A queued issue is one the ownership pass gives to `queued-dispatch`
([SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership): it carries `agent/queued` and neither
`agent/error` nor `agent/blocked`) and that does not carry `direction-change`. A
queued issue whose native `blockedBy` edge points at an open issue is held `queued-blocked` and
not dispatched; a closed dependency whose own blocker is still open holds it as
`queued-held-by-ghost` (#833). An issue with both an open blocker and a ghost is `queued-blocked`,
and its line names the open blockers only (the old member reports the open blockers and goes to
the next issue before it looks for a ghost, `coordinator-scan.sh:2996-2999`, the ghost check at
`:3001`). 🚧 WIP → #3448: a repo with no fixer block is reported as context-only — not built: the
read of the stack's claim is not part of the scan pass yet, and no recorded world holds it.
The emitted unit carries the class from the machine block's `Class:` (legacy: the `task/*` label)
and, for a Goal child, the parent number. The class is the block's `Class:` value; without one,
the name after `task/` of the first `task/*` label on the issue's entry in the open issue list;
with neither, `fix` (the old member's default, `coordinator-scan.sh:3303`:
`first // "task/fix"`). The parent number is the number that ends the issue read's
`parent_issue_url`; when that is `null` the unit has four fields. Any native parent counts, a Goal
or not (the old member takes `.parent.number` whatever the parent is, `:3303`). ⚖ The alternative —
Goal parents only — would cost one more read per child to tell a Goal from another parent.
🚧 WIP → #3448 — the two report-only lines below are not built, and no recorded world holds the
dependency read of an un-labelled issue (the build that adds the belt adds that read with
`scripts/record_world.py --add`): an open, un-labelled issue (no `agent*` label) whose native
`blockedBy` edges are all closed and
that is older than 24 h is surfaced as its own `🔓 UNBLOCKED-UNLABELED` report line — report-only,
no label is written (the human gate stands: label `agent/queued` to adopt, or close it). An issue
with an open blocker, or with no edges, never gets that line. A bot-authored open issue without
`agent-fix` that no sharper line already names (a `post-launch:` bucket excepted) is reported on the
generic `🌱` awaiting-triage line instead — report-only, the same human gate.

The clause's entry is `python -m scan_island.scan.clauses.queued_dispatch <owner/repo> --facts
<file>`. It prints, per queued issue in number order, one line on standard output:
`unit <unit> <base>` — `<unit>` the [unit](glossary.md#unit) string
`queued-dispatch|<repo>|issue-<n>|<class>` (`<repo>` the name after the `/` of `<owner/repo>`) with `|<parent>` after it when the issue has a parent,
`<base>` the block's `Base:` value, `-` when it has none — or one `hold` line. It writes nothing.

Each queued issue is read once through the island's one body reader
(`gh api repos/<owner/repo>/issues/<n>`): the block's keys, `parent_issue_url` and
`issue_dependencies_summary`. Only when `issue_dependencies_summary.total_blocked_by` is above 0
the clause reads `gh api repos/<owner/repo>/issues/<n>/dependencies/blocked_by?per_page=100`. A
blocker is open when its `state` is `open`; a closed blocker is a ghost when its own
`issue_dependencies_summary.blocked_by` is above 0.

> **External:** MUST — GitHub REST · issue dependencies (`GET
> /repos/{owner}/{repo}/issues/{n}/dependencies/blocked_by`; docs page and anchor not read this
> session — verify during implementation) — read off the wire 2026-11-30 on
> `teststuffstash/homelab#3887`: the issue read carries `parent_issue_url` and
> `issue_dependencies_summary` `{"blocked_by": 0, "total_blocked_by": 1, …}` with one `closed`
> blocker (#3886); each element of the dependency read is an issue object with its own
> `issue_dependencies_summary`.

The hold lines are `hold transient queued-blocked <owner/repo>#<n> waiting=#<a>[,#<b>…]`, naming
every open blocker in number order, and `hold transient queued-held-by-ghost <owner/repo>#<n>
ghost=#<a>[,#<b>…]`, naming every ghost in number order. `queued-blocked` is `transient`
([hold](glossary.md#hold): open dependency). ⚖ `queued-held-by-ghost` is `transient` too: it
clears when the ghost's own blocker closes, and the old member reports both under the same `⏳`
mark (`coordinator-scan.sh:3020`, `:4134`); the alternative is `structural`, a human re-links the
edge. A block the parser refuses ([SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block)) — a block that repeats a key among them — holds the issue: `hold fail-closed body-block-malformed
<owner/repo>#<n>`. In a hold line `<owner/repo>#<n>` is the schema's `hold.item` `issue-<n>`, and
the fields after it are the line's own, not the schema's (the schema sweep is #3448's).

An issue read or a dependency read that fails, or that answers without a field named above, prints
no line for that issue on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on
standard error; every other issue's line prints as usual, and the exit is 4 at the end. Otherwise
the exit is 0.

🚧 WIP — no row yet (→ #3448): the order of the lines when two issues are queued, and the other
issues' lines when one is unreadable (the rows hold one queued issue); two ghosts on one line;
`Class:` together with a `task/*` label, and two `task/*` labels; an answer without
`parent_issue_url`, or a blocker without `state` or without its own summary; that nothing is
written. Also not built, no row: a queued issue whose class is `goal` — the goal lane decides it
([SCAN-CLAUSE-GOAL](#scan-clause-goal)); a blocker closed as not planned or as a duplicate (the old
member reports the first as a stale premise and follows the second to its canonical issue,
`coordinator-scan.sh:2956-2990`).

**World:** `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)):
the queued issue is #3887, and the world holds its issue read and its dependency read (added by #3918).

#### Does a queued issue become a dispatchable unit?

Legend: every row is issue #3887 of `teststuffstash/homelab`, the only issue of the list that carries `agent/queued`.
`labels` are those of its entry in the open issue list; `block` and `parent_issue_url` are those of
its issue read, whose `issue_dependencies_summary.total_blocked_by` is 0. `line?` is the one line
standard output holds for #3887; `none` means it holds no line for it.

| description | world | labels | block | `parent_issue_url` | line? | exit? |
|---|---|---|---|---|---|---|
| ready | issue-board | `agent/queued`, `agent-fix` | `Class: build`, `Base: goal/x` | `null` | `unit queued-dispatch\|homelab\|issue-3887\|build goal/x` | 0 |
| no-agent-fix | issue-board | `agent/queued` | `Class: build`, `Base: goal/x` | `null` | `unit queued-dispatch\|homelab\|issue-3887\|build goal/x` | 0 |
| no-base | issue-board | `agent/queued` | `Class: fix` | `null` | `unit queued-dispatch\|homelab\|issue-3887\|fix -` | 0 |
| child-carries-parent | issue-board | `agent/queued` | `Class: build`, `Base: goal/x` | `https://api.github.com/repos/teststuffstash/homelab/issues/3879` | `unit queued-dispatch\|homelab\|issue-3887\|build\|3879 goal/x` | 0 |
| class-from-label | issue-board | `agent/queued`, `task/build` | `Base: goal/x` | `null` | `unit queued-dispatch\|homelab\|issue-3887\|build goal/x` | 0 |
| no-class | issue-board | `agent/queued` | `Base: goal/x` | `null` | `unit queued-dispatch\|homelab\|issue-3887\|fix goal/x` | 0 |
| direction-change | issue-board | `agent/queued`, `direction-change` | `Class: build`, `Base: goal/x` | `null` | none | 0 |
| error-label | issue-board | `agent/queued`, `agent/error` | `Class: build`, `Base: goal/x` | `null` | none | 0 |
| blocked-label | issue-board | `agent/queued`, `agent/blocked` | `Class: build`, `Base: goal/x` | `null` | none | 0 |
| block-refused | issue-board | `agent/queued` | `Touches: a.md`, `Touches: a.md` (the key twice) | `null` | `hold fail-closed body-block-malformed teststuffstash/homelab#3887` | 0 |

#### Is a queued issue held by its dependencies?

Legend: every row is #3887 as in the table above, with the labels `agent/queued`, the block
`Class: build`, `Base: goal/x`, and no parent. `total` is
`issue_dependencies_summary.total_blocked_by` of its issue read. `blockers` are the elements of its
dependency read, each given as its number, its `state` and its own
`issue_dependencies_summary.blocked_by`. `not read` in `total` or `blockers` means the clause is left without that answer: by the row's fault, or, in `blockers` where `total` is 0, because the clause does not make the dependency read. `dependency read?` says whether the clause made that read.
In `line?`, `the unit` is `unit queued-dispatch|homelab|issue-3887|build goal/x`, and `unreadable`
means standard output holds no line for #3887 and standard error holds one line starting
`UNREADABLE: teststuffstash/homelab#3887 `.

| description | world | total | blockers | fault | dependency read? | line? | exit? |
|---|---|---|---|---|---|---|---|
| no-blockers | issue-board | 0 | not read | none | no | the unit | 0 |
| blockers-closed | issue-board | 1 | #3886 `closed` 0 | none | yes | the unit | 0 |
| held | issue-board | 1 | #3886 `open` 0 | none | yes | `hold transient queued-blocked teststuffstash/homelab#3887 waiting=#3886` | 0 |
| held-one-of-two | issue-board | 2 | #3884 `open` 0; #3886 `closed` 0 | none | yes | `hold transient queued-blocked teststuffstash/homelab#3887 waiting=#3884` | 0 |
| held-two-open | issue-board | 2 | #3886 `open` 0; #3884 `open` 0 | none | yes | `hold transient queued-blocked teststuffstash/homelab#3887 waiting=#3884,#3886` | 0 |
| ghost ⚖ | issue-board | 1 | #3886 `closed` 1 | none | yes | `hold transient queued-held-by-ghost teststuffstash/homelab#3887 ghost=#3886` | 0 |
| open-outranks-ghost | issue-board | 2 | #3884 `open` 0; #3886 `closed` 1 | none | yes | `hold transient queued-blocked teststuffstash/homelab#3887 waiting=#3884` | 0 |
| dependency-read-fails | issue-board | 1 | not read | the dependency read fails | yes | unreadable | 4 |
| issue-read-fails | issue-board | not read | not read | the issue read fails | no | unreadable | 4 |
| summary-absent | issue-board | not read | not read | the issue read answers without `issue_dependencies_summary` | no | unreadable | 4 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-QUEUED.md"

</details>

### SCAN-HOLD-STRUCTURAL

A queued issue whose declared `Touches:` footprint lands on a path no worker PR can deliver is
reported every pass and never dispatched, with **no label written** — the overlap may be only
part of the issue's scope, so a human re-scopes or splits it (`coordinator-scan.sh:2796-2890`).
Three sets, tested before every transient hold so the line reads "route to the operator", never
"come back later": the repo's **pin-only GUARDED** set (homelab: the `GUARDED=` line of
`scripts/pin-only-lint.sh`; another repo: the `GUARD_SET:` env of its `ci.yaml`, read through the
API — the set is read, never re-declared, #1855); homelab's **operator-lane** paths
(`classify_touches` → `codeowner-author`); homelab's **GOVERNANCE** set (`scripts/governance-lint.sh`).
An unreadable set HOLDS the issue (rule #6 — never fail into a dispatch), with the report line `⛔ GUARDED-SET PROBE-FAILED`; a footprint of which the pin-only GUARDED set holds paths is held with the report line `⛔ pin-only GUARDED path`, naming as guarded each path of the footprint, or under a directory of it, that the set holds. The `*` sentinel (no
`Touches:`) matches none of the three sets. The operator-lane classification is `classify_touches`'
tier for the footprint, the highest across its paths: `machine-merge` (CI gate only),
`codeowner-merge` (a worker may author, a human merges) or `codeowner-author` (only the codeowner
may author — homelab's ❌ set, applied to a homelab slug only; a homelab path outside the ❌ set, and every path of any other repo, is classified by the repo's own `CODEOWNERS`: a path whose last matching entry names an owner is `codeowner-merge`, and a path with no matching entry, or whose last matching entry names no owner, is `machine-merge`).

The structural hold's entry is `python -m scan_island.scan.holds.structural <owner/repo>`. It reads `unit <unit> <base>` lines on standard input ([SCAN-CLAUSE-QUEUED](#scan-clause-queued)) and prints each one unchanged, or in its place one line `hold structural <reason> <owner/repo>#<n>`, with ` <detail>` after it where the reason has one. Only a `queued-dispatch` unit is tested, of every class (a unit of class `goal`: unverified, no row). A unit of an in-flight recovery clause is printed unchanged; so is a line that is not a `unit` line, and a unit whose issue the open issue list does not hold — both unverified, no row. The unit's footprint is the `Touches` value the one parser ([SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block)) answers for its issue's `body` as the open issue list holds it; a body with no `Touches`, or with an empty or whitespace-only `Touches` value, has the footprint `*`. The entry makes no issue read and writes nothing.

The entry is built for `teststuffstash/homelab`, the repository of the checkout it runs from. ⚖ For any other `<owner/repo>` it prints nothing on standard output and one line starting `UNREADABLE: ` on standard error, and exits 4, before any read: another repository's guarded set is read through the API (above), and that read is not built (🚧 WIP → #3448); the alternative, printing the units unchanged, dispatches without the test. The checkout's root is the parent of the directory that holds the `agents/footprint.sh` the entry calls (below) — under `SCAN_FOOTPRINT_SH`, the parent of that script's directory, which is where `classify_touches` looks for its own default. The pin-only GUARDED set is read from the first line starting `GUARDED=` of `scripts/pin-only-lint.sh` under the checkout's root, or of the file `SCAN_PIN_ONLY_LINT` names: the text between that line's single quotes, split at each `|`, gives one guarded path per part, each with every `\` that stands before a character removed. The GOVERNANCE set is read from the first line starting `GOVERNANCE=` of `scripts/governance-lint.sh` under the checkout's root, or of the file `CLASSIFY_GOVERNANCE_LINT` names (the variable `classify_touches` reads, and unset both read the file under the checkout's root, so the entry and the classification never read different files): the text between that line's single quotes, without its leading `^(` and its trailing `)`, split at each `|`, gives one governance path per part, each without a trailing `$` and with every `\` that stands before a character removed. A set is unreadable when its file is missing, holds no such line, or the line gives no path; a line that holds no single-quoted text gives none — unverified, no row.

For each tested unit the first of five tests that applies gives its line, in this order: the GUARDED set is unreadable — `hold structural guarded-set-unreadable <owner/repo>#<n>`; the GOVERNANCE set is unreadable — `hold structural governance-set-unreadable <owner/repo>#<n>` (⚖ before the operator-lane test, which answers `codeowner-author` for every path of an unreadable set and would hide the cause; the old member reports it after); a guarded path overlaps the footprint — `hold structural pin-only-guarded <owner/repo>#<n> guarded=<path>[,<path>…]`, the overlapping guarded paths in the set's order; the operator-lane classification of the footprint is `codeowner-author` — `hold structural operator-lane <owner/repo>#<n>`; a governance path overlaps the footprint — `hold structural governance <owner/repo>#<n> governance=<path>[,<path>…]`, the overlapping governance paths in the set's order. When none applies the unit is printed unchanged. A footprint is split at each `,` into entries, and an entry is trimmed of surrounding whitespace. A path of a set overlaps the footprint when, with a trailing `/` dropped from both, it equals an entry of the footprint, or one of the two lies under the other as a directory; an entry of the footprint that is empty once it is cut at its first `*`, as `*` is, is left out first, so it overlaps nothing. That is `fp_conflict_strict` of `agents/footprint.sh`, and the classification is `classify_touches_repo <owner/repo> <footprint>` of the same file (the checkout's file, or the path in `SCAN_FOOTPRINT_SH`): the entry calls both and copies neither. A call of that file that fails and a tested unit that names no `issue-<n>` — both unverified, no row — and an open issue list that cannot be read print nothing on standard output and one line starting `UNREADABLE: ` on standard error, and exit 4. Otherwise the exit is 0.

**World:** the `scan-guarded` family, in which the old member (`agents/coordinator-scan.sh`) runs, not the entry above — the rows of `#### Is this footprint dispatchable?`, a row of another repository among them, state what the old member does; homelab rows read the real `scripts/pin-only-lint.sh` from the checkout. The table `#### Who may author this path? (the operator-lane classification)` runs in the `classify-touches-repo` family, whose world `oracle-fleet` serves the repository's `CODEOWNERS` as the row's `ownership` cell states it. A row of that table whose `world` is `—` is a homelab row: it is served no family world and reads the `CODEOWNERS` of the checkout. The table `#### Does a structural set hold a queued unit?` runs on the recorded world `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)): a row's state is the recorded answer with the row's cells and the table's legend applied as value overrides, and the two declaration files are inputs of the row, not something the world holds.

#### Does a structural set hold a queued unit?

Legend: every row runs `python -m scan_island.scan.holds.structural <repo>` with the row's `repo`. The row's state gives #3887's entry of the open issue list a `body` whose block holds `Touches: <#3887 Touches>`; `no key` is a block without `Touches:`. Standard input holds the one line `unit <the unit's clause>|homelab|issue-3887|build goal/x`. `GUARDED set` and `GOVERNANCE set` are the paths the two declaration files hold, in order: `the four` is `argocd/platform/arc-runners.yaml`, `agents/coordinator/reflexes-argo.yaml`, `agents/coordinator/sentinel-argo.yaml`, `argocd/platform/openrouter-operator.yaml`; `the three` is `.agents/`, `scripts/node-maintenance.sh`, `policy/`; `no line` is a file without its `GUARDED=` or `GOVERNANCE=` line. `operator-lane` is what `classify_touches_repo` answers for the row's footprint: `author` is `codeowner-author`, `lower` is `machine-merge` or `codeowner-merge`, and `—` is a row on which the entry does not ask (an earlier test gives the line, the unit is not tested, or the entry stops). `fault` is the read that fails, `none` when none does. `lines?` are the lines of standard output: `the unit` is the input line unchanged; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `; any other cell is the line itself, with `<r>` standing for `teststuffstash/homelab#3887`.

| description | world | repo | #3887 `Touches` | the unit's clause | GUARDED set | GOVERNANCE set | operator-lane | fault | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|
| guarded-file-holds | issue-board | teststuffstash/homelab | `argocd/platform/openrouter-operator.yaml, docs/intake/scan.md` | `queued-dispatch` | the four | the three | — | none | `hold structural pin-only-guarded <r> guarded=argocd/platform/openrouter-operator.yaml` | 0 |
| guarded-dir-holds | issue-board | teststuffstash/homelab | `agents/coordinator/` | `queued-dispatch` | the four | the three | — | none | `hold structural pin-only-guarded <r> guarded=agents/coordinator/reflexes-argo.yaml,agents/coordinator/sentinel-argo.yaml` | 0 |
| sibling-prefix-passes | issue-board | teststuffstash/homelab | `agents/coordinator-scan.sh, agents/replay/` | `queued-dispatch` | the four | the three | lower | none | the unit | 0 |
| sentinel-passes | issue-board | teststuffstash/homelab | no key | `queued-dispatch` | the four | the three | lower | none | the unit | 0 |
| guarded-set-unreadable-holds | issue-board | teststuffstash/homelab | `docs/intake/scan.md` | `queued-dispatch` | no line | the three | — | none | `hold structural guarded-set-unreadable <r>` | 0 |
| ⚖ governance-set-unreadable-holds | issue-board | teststuffstash/homelab | `docs/intake/scan.md` | `queued-dispatch` | the four | no line | — | none | `hold structural governance-set-unreadable <r>` | 0 |
| operator-lane-holds | issue-board | teststuffstash/homelab | `.agents/probe.md` | `queued-dispatch` | the four | the three | author | none | `hold structural operator-lane <r>` | 0 |
| governance-dir-holds | issue-board | teststuffstash/homelab | `scripts/` | `queued-dispatch` | the four | the three | lower | none | `hold structural governance <r> governance=scripts/node-maintenance.sh` | 0 |
| recovery-passes | issue-board | teststuffstash/homelab | `argocd/platform/openrouter-operator.yaml` | `c4c5-redispatch` | the four | the three | — | none | the unit | 0 |
| ⚖ other-repo-stops | issue-board | teststuffstash/oracle-fleet | `docs/intake/scan.md` | `queued-dispatch` | the four | the three | — | none | unreadable | 4 |
| issue-list-unreadable-stops | issue-board | teststuffstash/homelab | `docs/intake/scan.md` | `queued-dispatch` | the four | the three | — | the open issue list read | unreadable | 4 |

#### Is this footprint dispatchable?

Legend: `CASE_TOUCHES` = the issue's declared footprint; `guarded set` = whether the repo's
declaration of its guarded set can be read, what it holds of the row's footprint, and, where it holds none of it, whether a path of the footprint is operator-lane or in the GOVERNANCE set; `expect?` = held or dispatched, and the report line. In a homelab row the GOVERNANCE set is readable: the row reads the checkout's `scripts/governance-lint.sh`, as it reads `scripts/pin-only-lint.sh`. A homelab row whose `guarded set` is `unreadable` is given a path for `scripts/pin-only-lint.sh` at which no file exists. A row whose `world` is `—` is served no family world: a homelab row reads the checkout's files, and a row of another repository is given no answer for the read of its declaration, which is what leaves its guarded set `unreadable`. A row of another repository states neither of the two: the operator-lane hold and the GOVERNANCE set are homelab's alone, and neither is read for another repository.

| description | world | CASE_REPO | CASE_TOUCHES | guarded set | expect? |
|---|---|---|---|---|---|
| homelab-guarded-dir | — | homelab | `agents/coordinator/` | readable; under `agents/coordinator/` it holds `reflexes-argo.yaml` and `sentinel-argo.yaml` | held: `⛔ pin-only GUARDED path`, guarded `agents/coordinator/reflexes-argo.yaml`, `agents/coordinator/sentinel-argo.yaml` |
| homelab-guarded-file | — | homelab | `argocd/platform/openrouter-operator.yaml` | readable; it holds `argocd/platform/openrouter-operator.yaml` | held: `⛔ pin-only GUARDED path`, guarded `argocd/platform/openrouter-operator.yaml` |
| homelab-unguarded-self | — | homelab | `agents/coordinator-scan.sh,agents/replay/` | readable; it holds neither path and nothing under `agents/replay/`; neither path is operator-lane or in the GOVERNANCE set | dispatched |
| homelab-sentinel | — | homelab | `*` | readable | dispatched |
| homelab-set-unreadable | — | homelab | `argocd/resources/loki/` | unreadable | held: `⛔ GUARDED-SET PROBE-FAILED` |
| remote-guarded | agent-runtime-guarded | agent-runtime | `agent-base/devbox.json,agent-base/devbox.lock,agent-base/Dockerfile` | readable; it holds `agent-base/devbox.json` and `agent-base/devbox.lock`, not `agent-base/Dockerfile` | held: `⛔ pin-only GUARDED path`, guarded `agent-base/devbox.json`, `agent-base/devbox.lock` |
| remote-unguarded | oracle-fleet-none | oracle-fleet | `agents/coordinator/` | readable, none declared | dispatched |
| remote-unreadable | — | agent-runtime | `argocd/resources/loki/` | unreadable | held: `⛔ GUARDED-SET PROBE-FAILED` |

#### Who may author this path? (the operator-lane classification)

| description | world | SLUG | FOOTPRINT | ownership | expect? |
|---|---|---|---|---|---|
| homelab-dotagents-author | — | teststuffstash/homelab | `.agents/probe.md` | in homelab's ❌ set (`.agents/`) | `codeowner-author` |
| homelab-scripts-unowned | — | teststuffstash/homelab | `scripts/x.sh` | outside homelab's ❌ set; no entry of homelab's `CODEOWNERS` matches it | `machine-merge` |
| stack-dotagents-codeowner-merge | oracle-fleet | teststuffstash/oracle-fleet | `.agents/probe.md` | the repo's `CODEOWNERS` owns `.agents/` only | `codeowner-merge` |
| stack-scripts-unowned | oracle-fleet | teststuffstash/oracle-fleet | `scripts/x.sh` | the repo's `CODEOWNERS` owns `.agents/` only | `machine-merge` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-HOLD-STRUCTURAL.md"

</details>

### SCAN-HOLD-TRANSIENT

New work is held, one report line each and no label, while: its footprint overlaps an
in-progress issue's (`fp_conflict_multi`, ADR-097 — Goal-class units exempt, they write no diff)
that still has a writer;
the repo has `REPO_MAX_WIP` (10) live workers; a `coordinator-<repo>-issue-<n>` session pod is
Running for it (FU-146); or the repo carries `REPO_PR_CAP` (3) armed PRs whose `reviewDecision` is `APPROVED` on the **same base** as
the issue's `Base:` (#849 — a master pile never holds a `goal/**` issue; no `Base:` line means the default branch). In-flight recovery
clauses are exempt from all four (`coordinator-scan.sh:2923-2995`). A footprint is split at each `,` into
entries, and each entry is normalized by `fp_split_entries` / `fp_norm_entry` (`footprint.sh`): an annotation
`path (why)` is the path; an entry with internal whitespace is read whole, never split or
guessed, so a path that is only a prefix of it is not covered. Normalizing an entry trims surrounding whitespace, cuts it at its first `*` and drops a trailing `/`; an entry covers a changed path that equals the result or lies under it as a directory. A declared entry that covers a
changed path is a *hold* on that path; a changed path no entry covers is an *escape*. A "live
worker" is a pod (`live_worker_pod_count`, `kube.sh`) whose phase is not `Succeeded`/`Failed`,
whose `agent` container has not terminated, and — when it is `Pending` — that is schedulable or
younger than 30 s.

The hold keeps two writers off one surface, so an in-progress issue with **no live writer** holds
nothing: no live worker pod for it (the `issue-<n>-` pods, counted as above), no
`coordinator-<repo>-issue-<n>` session pod, no open PR strongly linking it (the one strong-link
predicate, any base), untouched past `C4C5_PERSIST_S` (900 s — the window between the dispatch's
label write and its pod never releases), and neither `agent/error` nor `agent/blocked` (a human
owns those). Its footprint leaves the hold set for that pass with one report line naming it; its
own phantom handling ([SCAN-CLAUSE-PHANTOM](#scan-clause-phantom)) is unchanged. ⚖ Releasing is
the judgment: a writer-less label otherwise holds every overlapping sibling for as long as the
label stands (two goal children held a master sibling 3.5 days, 2026-11-16), while a wrong release
costs at worst two concurrent PRs on one path, which the merge path already absorbs. In the old member an unreadable
pod, session-pod or open-PR read keeps every footprint; the island's entry stops instead (below). The footprint is not scoped by `Base:` — unverified, no row: no row's in-progress issue carries a `Base:`.

The footprint hold's entry is `python -m scan_island.scan.holds.footprint <owner/repo> --facts <file>`. It reads `unit <unit> <base>` lines on standard input ([SCAN-CLAUSE-QUEUED](#scan-clause-queued)) and prints each one unchanged, or in its place `hold transient footprint <owner/repo>#<n> overlaps=#<a>[,#<b>…]`, naming in number order every in-progress issue whose footprint holds and overlaps the unit's (the order of several: unverified, no row — every row has one in-progress issue). Only a `queued-dispatch` unit whose class is not `goal` is tested. A unit of an in-flight recovery clause and a `queued-dispatch` unit of class `goal` are printed unchanged, and so is a line that is not a `unit` line — the last unverified, no row. A unit whose issue the open issue list does not hold is printed unchanged — unverified, no row.

A footprint is the `Touches` value the one parser ([SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block)) answers for an issue's `body` as the open issue list holds it; a body with no `Touches`, or with an empty or whitespace-only `Touches` value, has the footprint `*` (the old member's `[ -n "$_bft" ] || _bft="*"`). ⚖ Both footprints are read from the list, as the old member reads them (`coordinator-scan.sh:2110-2117`), and the entry makes no issue read; the alternative, one issue read per in-progress issue, costs a read per issue for a body the list already holds. An in-progress issue is an open issue that carries `agent/in-progress` and not `task/goal` (a Goal writes no diff and holds nothing, `:2098-2101`); `agent-fix` is not read, as [SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership) does not read it (the old member's selector asks for it, `:2081`). Two footprints overlap when an entry of one, normalized, equals a normalized entry of the other (equal entries: unverified, no row) or one of the two lies under the other as a directory; an entry that normalizes to the empty text, as `*` does, overlaps every entry. That is `fp_conflict` of `agents/footprint.sh` (the checkout's file, or the path in `SCAN_FOOTPRINT_SH` — unverified, no row), which the entry calls and does not copy; the entries that function leaves out of the comparison (the replay tree, the test suites, the FSM files) have no row — unverified. A body the parser refuses has the footprint `*` (`:2105-2106`) — unverified, no row.

The facts file is one JSON object with `live_workers` and `session_pods`, each a list of issue numbers: the issues that have a live worker pod, and the issues a Running `coordinator-<repo>-issue-<n>` session pod rides. An in-progress issue has a writer when its number is in `live_workers` or in `session_pods`, or an open pull request strongly links it. Its footprint holds when it has a writer, or its `updatedAt` in the open issue list lies less than `C4C5_PERSIST_S` seconds (900 when unset; a value from the environment: unverified, no row) before the wall clock at the call, or it carries `agent/error` or `agent/blocked`. ⚖ For each in-progress issue whose footprint does not hold the entry prints one line `report footprint-released <owner/repo>#<n>` on standard output, in number order (several: unverified, no row) and before every other line; the alternative prints it on standard error, where a pass that reads the lines does not see it. A facts file that is missing, is not JSON or lacks one of the two lists, and an open issue list or open pull request list that cannot be read, print nothing on standard output and one line starting `UNREADABLE: ` on standard error, and exit 4 (the rows hold a file without `session_pods` and a failing pull request list; a missing file, a file that is not JSON, a file without `live_workers` and a failing issue list: unverified, no row). On every exit 4 standard output is empty: the entry prints its first line only after every read and every comparison has succeeded. ⚖ The old member keeps every footprint on an unreadable read and goes on; the entry stops, because a facts file has no way to say that one probe failed. An in-progress entry of the list without `body` or `updatedAt`, a tested unit's entry without `body`, a parser that cannot run and an `fp_conflict` run that exits with neither 0 nor 1 are unreadable in the same way — unverified, no row. Otherwise the exit is 0.

The facts file is written by `python -m scan_island.scan.facts <owner/repo>`, which prints it on standard output as one JSON object with a third key, `live_worker_pods`, a number. It makes two reads, `<repo>` being the name after the `/`: the worker pods, `kubectl -n <repo> get pods -l app=agent-session,project=<repo> --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json`, and the session pods, `kubectl -n platform-agents get pods -l app=agent-coordinator --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json`. `live_worker_pods` is the number of worker pods that are live workers (the first paragraph); `live_workers` is, in ascending order and once each, the `<n>` of every live worker pod named `agent-<repo>-issue-<n>-r<k>` (a live pod with another name counts in `live_worker_pods` only — unverified, no row). ⚖ The count and the list are kept apart because two pods of one issue are two workers against the ceiling and one writer for the footprint; the alternative, one list with a number per pod, makes every reader of `live_workers` deduplicate. `session_pods` is, in ascending order and once each, the `<n>` of every session pod named `coordinator-<repo>-issue-<n>` whose phase is `Running`; a `coordinator-<repo>-pr-<n>` pod and a pod of any other name add nothing. A read that fails, or whose answer is not an object with an `items` list, prints nothing on standard output and one line starting `UNREADABLE: ` on standard error, and exits 4 (the rows hold a failing read; an answer without an `items` list: unverified, no row). It writes nothing — unverified, no row. Otherwise the exit is 0. The entries of this page read `live_workers` and `session_pods` of the file and do not refuse a key they do not read. A worker pod whose `agent` container has terminated, and a `Pending` worker pod that cannot be scheduled and is 30 s old or older, are not live workers and count nowhere — unverified, no row: the recorded world holds no field a row could override to state either (as on [dispatch.md](dispatch.md#scan-dispatch-item)).

The item-session hold's entry is `python -m scan_island.scan.holds.item_session <owner/repo> --facts <file>`. It reads `unit` lines on standard input and prints each one unchanged, or in its place `hold transient item-session-in-flight <owner/repo>#<n>` when the unit is a `queued-dispatch` unit and `<n>` is in the facts file's `session_pods`. It tests a `queued-dispatch` unit of every class (the old member holds a queued Goal the same way, `coordinator-scan.sh:3185`), prints a unit of an in-flight recovery clause unchanged, and prints a line that is not a `unit` line unchanged — the last unverified, no row. It makes no GitHub read. An unreadable facts file is the case above: nothing on standard output, one `UNREADABLE: ` line, exit 4 (the row holds a file without `session_pods`; the other kinds: unverified, no row). Otherwise the exit is 0.

The per-base PR cap's entry is `python -m scan_island.scan.holds.pr_cap <owner/repo>
--default-branch <name>`. It reads `unit <unit> <base>` lines on standard input
([SCAN-CLAUSE-QUEUED](#scan-clause-queued)) and prints each one unchanged, or in its place `hold
transient pr-cap-per-base <owner/repo>#<n> base=<base> armed=<k> cap=<c>`. A base of `-` is the
default branch, and the line names it by its name. `<k>` is the number of open pull requests whose `baseRefName` is that base, whose
`autoMergeRequest` is set and whose `reviewDecision` is `APPROVED`; the unit is held when `<k>` is
at least the cap. ⚖ The alternative — count every armed PR, as the base text did — is not taken: the old member counts only machine-flowing PRs, i.e. armed PRs not parked on a codeowner (`reviewDecision` `REVIEW_REQUIRED` waits on the codeowner and never counts against the cap; `coordinator-scan.sh:2427-2431`, cap held at `:3191-3198`). The cap is `REPO_PR_CAP` from the environment, 3 when unset. Only a
`queued-dispatch` unit is held; a unit of an in-flight recovery clause is printed unchanged (the
exemption of the first paragraph). A line that is not a `unit` line is printed unchanged —
unverified, no row. An open pull request list that cannot be read prints nothing on standard
output, one line starting `UNREADABLE: ` on standard error, and exits 4. Otherwise the exit is 0.

The WIP ceiling's entry is `python -m scan_island.scan.holds.wip <owner/repo> --facts <file>`. It reads `unit` lines on standard input and prints each one unchanged, or in its place `hold transient wip-ceiling <owner/repo>#<n> live=<k> ceiling=<c>` when the unit is a `queued-dispatch` unit and `<k>`, the facts file's `live_worker_pods`, is at least `<c>`. ⚖ `<k>` counts pods, not issues (the old member's live-pod count feeds its ceiling, `coordinator-scan.sh:2475`, held at `:3175`); the alternative counts the issues of `live_workers`. `<c>` is `REPO_MAX_WIP` when that is a whole number of 1 or more, and 10 when it is unset; ⚖ a value that is empty, not a whole number, or less than 1 is read as unset (empty: unverified, no row), as the launcher reads the knob ([SCAN-DISPATCH-ITEM](dispatch.md#scan-dispatch-item)). It tests a `queued-dispatch` unit of every class (the old member tests the ceiling in the same queued loop as the item session, which holds a queued Goal, `:3175-3187`), prints a unit of an in-flight recovery clause unchanged, and prints a line that is not a `unit` line unchanged — the last unverified, no row. It makes no GitHub read. A facts file that is unreadable as above, or that lacks `live_worker_pods` or holds anything but a whole number there, prints nothing on standard output, one `UNREADABLE: ` line on standard error, and exits 4 (the row holds a file without `live_worker_pods`; the other kinds: unverified, no row). Otherwise the exit is 0.

🚧 WIP → #3448: a `goal-decompose` unit is printed unchanged for now — unverified, no row; whether
the cap holds it is ruled with the goal lane.

🚧 WIP → #3448: the codeowner-park cap is not built and has no row — the old member also holds new
work while its base carries `REPO_BLOCKPARK_CAP` (10) armed pull requests that are
`REVIEW_REQUIRED` and BLOCKED or BEHIND (`coordinator-scan.sh:701`, `:2437`, `:3205`).

**World:** `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)) for the footprint overlap, the item session, the WIP ceiling and the per-base PR cap; a row's state is the recorded answer with the row's cells and its table's legend applied as value overrides. The facts writer runs on the worlds kube-workers and kube-sessions together, one run serving both; a row's state is the recorded answer with the row's cells applied, and a pod a row adds is a copy of a recorded pod of the same read with its name and phase changed. The tables `#### Does the footprint entry hold?` and `#### Is a worker live?` keep per-row constructed state.

#### Does an in-progress issue's footprint hold an overlapping queued issue?

Legend: every row runs `python -m scan_island.scan.holds.footprint teststuffstash/homelab --facts <file>`. The row's state makes #3448 the only open issue carrying `agent/in-progress` (the recorded #3884 and #3886 carry `agent/blocked` instead), `C4C5_PERSIST_S` is unset in every row, and standard input holds the one line `unit <clause>|homelab|issue-3887|<class> goal/x` with the row's clause and class. `#3448 Touches` and `#3887 Touches` are the `Touches:` value of the block of each issue's `body` in the open issue list; `no key` is a block without `Touches:`. `#3448 labels` are the labels of its list entry. `#3448 updated` is how long before the call its `updatedAt` lies. `open PR` is the body of the one open pull request that names #3448 (`Implements #3448` strongly links it), `none` when no open pull request names it. `live_workers` and `session_pods` are the facts file's lists; `absent` is a facts file without that key. `lines?` are the lines of standard output in order, separated by `;`: `the unit` is the input line unchanged, `released` is `report footprint-released teststuffstash/homelab#3448`, `held` is `hold transient footprint teststuffstash/homelab#3887 overlaps=#3448`, and `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | #3448 `Touches` | #3887 `Touches` | the unit's clause | the unit's class | #3448 labels | #3448 updated | open PR | `live_workers` | `session_pods` | fault | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| running-worker-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | held | 0 |
| open-pr-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | `Implements #3448` | empty | empty | none | held | 0 |
| session-pod-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | empty | 3448 | none | held | 0 |
| ⚖ no-writer-releases | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | empty | empty | none | released; the unit | 0 |
| recent-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 100 s | none | empty | empty | none | held | 0 |
| ⚖ error-label-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress`, `agent/error` | 2000 s | none | empty | empty | none | held | 0 |
| ⚖ blocked-label-holds | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress`, `agent/blocked` | 2000 s | none | empty | empty | none | held | 0 |
| disjoint-passes | issue-board | `docs/intake/scan.md` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | the unit | 0 |
| no-touches-overlaps-everything | issue-board | no key | `docs/intake/scan.md` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | held | 0 |
| unit-without-touches-overlaps-everything | issue-board | `docs/intake/scan.md` | no key | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | held | 0 |
| goal-class-exempt | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `goal` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | the unit | 0 |
| in-progress-goal-holds-nothing | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress`, `task/goal` | 2000 s | none | 3448 | empty | none | the unit | 0 |
| recovery-passes-the-footprint | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `c4c5-redispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | none | the unit | 0 |
| ⚖ session-pods-absent-stops | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | empty | absent | none | unreadable | 4 |
| ⚖ pr-list-unreadable-stops | issue-board | `islands/scan/src/scan_island/scan/` | `islands/scan/specs/glossary.md, islands/scan/src/scan_island/scan/walk.py` | `queued-dispatch` | `build` | `agent/in-progress` | 2000 s | none | 3448 | empty | the open pull request list read fails | unreadable | 4 |

#### Does an item session in flight hold?

Legend: every row runs `python -m scan_island.scan.holds.item_session teststuffstash/homelab --facts <file>`, and standard input holds the one line `unit <clause>|homelab|issue-3887|<class> goal/x` with the row's clause and class. `session_pods` and `live_workers` are the facts file's lists; `absent` is a facts file without that key. `gh calls?` is the number of `gh` calls the entry made. In `line?`, `the unit` is the input line unchanged, `held` is `hold transient item-session-in-flight teststuffstash/homelab#3887`, and `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | the unit's clause | the unit's class | `session_pods` | `live_workers` | line? | gh calls? | exit? |
|---|---|---|---|---|---|---|---|---|
| session-in-flight | issue-board | `queued-dispatch` | `build` | 3887 | empty | held | 0 | 0 |
| no-session | issue-board | `queued-dispatch` | `build` | empty | empty | the unit | 0 | 0 |
| another-items-session | issue-board | `queued-dispatch` | `build` | 3448 | empty | the unit | 0 | 0 |
| worker-is-not-a-session | issue-board | `queued-dispatch` | `build` | empty | 3887 | the unit | 0 | 0 |
| goal-class-held | issue-board | `queued-dispatch` | `goal` | 3887 | empty | held | 0 | 0 |
| recovery-passes-the-session | issue-board | `c4c5-redispatch` | `build` | 3887 | empty | the unit | 0 | 0 |
| ⚖ facts-without-sessions | issue-board | `queued-dispatch` | `build` | absent | empty | unreadable | 0 | 4 |

#### What does the facts file hold?

Legend: every row runs `python -m scan_island.scan.facts teststuffstash/homelab`, the worlds `kube-workers` and `kube-sessions` served to the one process. `worker pods` and `session pods` are the answers of the two reads: `as recorded` is the world's answer — the worker pods `agent-homelab-issue-3461-r2` and `agent-homelab-issue-3888-r1`, both `Running` with the `agent` container running, and the session pod `coordinator-homelab-pr-3911`, `Running`; `plus <name> <phase>` adds one pod of that name and phase, otherwise a copy of the read's first recorded pod. `fault` names the read that fails (exits non-zero). `live_workers?`, `session_pods?` and `live_worker_pods?` are the keys of the object on standard output; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | worker pods | session pods | fault | live_workers? | session_pods? | live_worker_pods? | exit? |
|---|---|---|---|---|---|---|---|---|
| recorded | kube-workers + kube-sessions | as recorded | as recorded | none | 3461, 3888 | empty | 2 | 0 |
| issue-session-running | kube-workers + kube-sessions | as recorded | as recorded, plus `coordinator-homelab-issue-3887` `Running` | none | 3461, 3888 | 3887 | 2 | 0 |
| issue-session-pending | kube-workers + kube-sessions | as recorded | as recorded, plus `coordinator-homelab-issue-3887` `Pending` | none | 3461, 3888 | empty | 2 | 0 |
| janitor-is-not-a-session | kube-workers + kube-sessions | as recorded | as recorded, plus `coordinator-janitor-20261129` `Running` | none | 3461, 3888 | empty | 2 | 0 |
| ⚖ two-pods-one-issue | kube-workers + kube-sessions | as recorded, plus `agent-homelab-issue-3461-r3` `Running` | as recorded | none | 3461, 3888 | empty | 3 | 0 |
| worker-read-fails | kube-workers + kube-sessions | as recorded | as recorded | the worker pod read | unreadable | unreadable | unreadable | 4 |
| session-read-fails | kube-workers + kube-sessions | as recorded | as recorded | the session pod read | unreadable | unreadable | unreadable | 4 |

#### Does the WIP ceiling hold?

Legend: every row runs `python -m scan_island.scan.holds.wip teststuffstash/homelab --facts <file>`; the facts file holds `live_workers` and `session_pods` empty and `live_worker_pods` as the row's cell (`absent` is a file without that key), and standard input holds the one line `unit <clause>|homelab|issue-3887|<class> goal/x` with the row's clause and class. `REPO_MAX_WIP` is the variable's value in the entry's environment, `unset` when it is not there. `gh calls?` is the number of `gh` calls the entry made. In `line?`, `the unit` is the input line unchanged, and `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | the unit's clause | the unit's class | `live_worker_pods` | `REPO_MAX_WIP` | line? | gh calls? | exit? |
|---|---|---|---|---|---|---|---|---|
| ⚖ at-the-ceiling | issue-board | `queued-dispatch` | `build` | 10 | unset | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | 0 | 0 |
| under-the-ceiling | issue-board | `queued-dispatch` | `build` | 9 | unset | the unit | 0 | 0 |
| over-the-ceiling | issue-board | `queued-dispatch` | `build` | 12 | unset | `hold transient wip-ceiling teststuffstash/homelab#3887 live=12 ceiling=10` | 0 | 0 |
| ceiling-from-environment | issue-board | `queued-dispatch` | `build` | 2 | `2` | `hold transient wip-ceiling teststuffstash/homelab#3887 live=2 ceiling=2` | 0 | 0 |
| ⚖ ceiling-not-a-number | issue-board | `queued-dispatch` | `build` | 10 | `ten` | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | 0 | 0 |
| ⚖ ceiling-below-one | issue-board | `queued-dispatch` | `build` | 10 | `0` | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | 0 | 0 |
| goal-class-held | issue-board | `queued-dispatch` | `goal` | 10 | unset | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | 0 | 0 |
| recovery-passes-the-ceiling | issue-board | `c4c5-redispatch` | `build` | 10 | unset | the unit | 0 | 0 |
| ⚖ facts-without-count | issue-board | `queued-dispatch` | `build` | absent | unset | unreadable | 0 | 4 |

#### Does the footprint entry hold?

| description | world | declared `Touches:` entry | changed path | expect? |
|---|---|---|---|---|
| plain-entry | — | `mcps/riigiteataja/ingest/delta.py` | `mcps/riigiteataja/ingest/delta.py` | hold |
| annotated-exact | — | `mcps/riigiteataja/ingest/delta.py (log fields only)` | `mcps/riigiteataja/ingest/delta.py` | hold |
| annotated-among-many | — | `chassis/build.py, mcps/riigiteataja/ingest/delta.py (log fields only), tests/test_build.py` | `mcps/riigiteataja/ingest/delta.py` | hold |
| annotated-glob | — | `mcps/riigiteataja/ingest/** (ingest only)` | `mcps/riigiteataja/ingest/delta.py` | hold |
| whitespace-padded | — | `  chassis/build.py  ,  tests/test_build.py  ` | `chassis/build.py` | hold |
| internal-whitespace-prefix | — | `docs/a b.md` | `docs/a` | escape |
| annotated-escape-still-reported | — | `mcps/riigiteataja/ingest/delta.py (log fields only)` | `mcps/riigiteataja/ingest/other.py` | escape |

#### Is a worker live?

| description | world | pod phase / state | expect? |
|---|---|---|---|
| running-agent-alive | — | Running, agent container running | live |
| running-agent-terminated-sidecar-held | — | Running, agent terminated, sidecar holding | not live |
| pending-schedulable | — | Pending, schedulable | live |
| pending-unschedulable | — | Pending, Unschedulable, older than 30 s | not live |
| succeeded-phase | — | Succeeded | not live |

#### Does the per-base PR cap hold?

Legend: the pull requests a row names are the only open ones on their base, and every other open pull request is on a base no row names; each is armed
(`autoMergeRequest` set) and `APPROVED` unless the cell says otherwise. The entry runs as `python -m
scan_island.scan.holds.pr_cap teststuffstash/homelab --default-branch master`, and standard input
holds the one line `unit <clause>|homelab|issue-3887|build <base>` with the row's clause and base.
`REPO_PR_CAP` is unset unless the row sets it. `not read` in `open PRs` means the row's fault
leaves the entry without the list. In `line?`, `the unit` is the input line printed unchanged, and
`unreadable` means standard output is empty and standard error holds one line starting
`UNREADABLE: `.

| description | world | open PRs | the unit's clause | the unit's base | `REPO_PR_CAP` | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|
| pr-cap-per-base (case 1) | issue-board | 3 on `master` | `queued-dispatch` | `goal/x` | unset | none | the unit | 0 |
| pr-cap-per-base (case 2) | issue-board | 3 on `master` | `queued-dispatch` | `master` | unset | none | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=master armed=3 cap=3` | 0 |
| pr-cap-per-base (case 3) | issue-board | 3 on `master` | `queued-dispatch` | `-` | unset | none | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=master armed=3 cap=3` | 0 |
| cap-on-a-goal-base | issue-board | 3 on `goal/x` | `queued-dispatch` | `goal/x` | unset | none | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=goal/x armed=3 cap=3` | 0 |
| under-the-cap | issue-board | 2 on `master` | `queued-dispatch` | `master` | unset | none | the unit | 0 |
| over-the-cap | issue-board | 4 on `master` | `queued-dispatch` | `master` | unset | none | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=master armed=4 cap=3` | 0 |
| unarmed-not-counted | issue-board | 2 on `master`; 1 on `master` `APPROVED`, not armed | `queued-dispatch` | `master` | unset | none | the unit | 0 |
| ⚖ armed-unapproved-not-counted | issue-board | 2 on `master`; 1 on `master` armed, `REVIEW_REQUIRED` | `queued-dispatch` | `master` | unset | none | the unit | 0 |
| cap-from-environment | issue-board | 1 on `master` | `queued-dispatch` | `master` | 1 | none | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=master armed=1 cap=1` | 0 |
| recovery-exempt | issue-board | 3 on `master` | `c4c5-redispatch` | `master` | unset | none | the unit | 0 |
| pr-list-unreadable | issue-board | not read | `queued-dispatch` | `master` | unset | the open pull request list read fails | unreadable | 4 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-HOLD-TRANSIENT.md"

</details>

### SCAN-CLAUSE-PR

The PR clauses own what the [armed track](glossary.md#armed-track) cannot progress: a PR is
actionable when it is open ∧ ¬`major/awaiting-human` ∧ (`major` ∨ `merge-conflict` ∨
`CHANGES_REQUESTED` ∨ (`deps-review` ∧ armed ∧ (red ∨ CHANGES_REQUESTED)) ∨ (`automerge` ∧ armed ∧
¬`major` ∧ red at a settled head)) (`coordinator-scan.sh:7-15`). The `major` clause keys on
`autoMergeRequest == null` — an armed major is the reflex's, an un-armed one the coordinator's
(ADR-141). `changes-requested` holds while the PR's source issue is open and carries `agent/blocked`, while the PR carries `agent/blocked` or an unresolved
`blocked-on:` marker, and once the PR is reviewable again and carries no `merge-conflict` label — a content commit or a body edit newer
than the newest verdict means the worker has answered and re-review is the reviewer's, so no fix
round is spent (the mirror of the reflex's `reviewable_again`). Which reviewer filed the newest
CHANGES_REQUESTED does not matter: the code reviewer and the specs reviewer both re-open their own
verdict on a newer body edit. With nothing newer than the verdict it dispatches a fix round.

⚖ A hold never waits on a reviewer that skips the PR's current state; this page applies that rule to one skipped state, the `merge-conflict`-labelled one. The review reflex does not pick a DIRTY PR ([SCAN-REFLEX-PICK](review-reflex.md#scan-reflex-pick)), and the updater labels an armed ∧ DIRTY PR `merge-conflict` ([SCAN-UPDATER-CONFLICT](updater.md#scan-updater-conflict)). So a CHANGES_REQUESTED PR that is reviewable again and carries `merge-conflict` is not held for a re-review: it is the `merge-conflict` clause's, by a content commit and by a body edit alike, and the re-review follows once the conflict is resolved and the label is gone. A CHANGES_REQUESTED PR that carries `merge-conflict` with nothing newer than the verdict is `changes-requested`'s alone: the fix round is dispatched, and `merge-conflict` emits no unit for it. The alternative leaves every CHANGES_REQUESTED PR to `changes-requested`; it holds a reviewable-again PR for a re-review that cannot start while the PR is DIRTY (homelab PR #3841, 2026-11-28: no lane acted from 07:30Z until master was merged into the branch by hand). A reviewable-again PR without the `merge-conflict` label is still held (re-review pending), also in a state the reflex skips (un-armed, red, or DIRTY before the updater has labelled it): this page does not decide whether the rule reaches those states. ⚖ A PR that itself carries `agent/blocked` or an unresolved `blocked-on:` marker is held whichever of the two clauses would take it: a `merge-conflict` ∧ CHANGES_REQUESTED PR that is reviewable again and blocked emits no unit. The alternative lets `merge-conflict` take it and spends a ride on a PR a human or another item gates.

⚖ `changes-requested` admits only the worker App's PRs, so an un-armed `major` PR authored by Renovate and carrying CHANGES_REQUESTED is `unarmed-major`'s alone; the lane-walk order ranks clauses only for a PR both admit, which this one is not. `merge-conflict` scopes
to worker-authored PRs that are not CHANGES_REQUESTED, or are CHANGES_REQUESTED and reviewable again; a PR whose author is null is scoped out without a failure; and it holds when the source issue is open and carries `agent/blocked`, or when the PR itself carries `agent/blocked` or an unresolved `blocked-on:` marker; a
Renovate-authored DIRTY PR is rebased by ticking Renovate's own checkbox instead
(`renovate-rebase-tick`). `ci-red` (FU-115) and `arbitrate` (rounds exhausted) are
currency-gated too ([SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce)); an un-armed PR carrying none of the lane labels is
a report-only orphan, and an un-armed `automerge` or `deps-review` PR older than 24 h is reported as
an un-armed reviewable bump (`unowned-pr-backstop`). ⚖ The `deps-review` and red-`automerge` rows ride the
`unarmed-major` unit, five rides then a human (FU-046, G12b): once five rides are recorded the scan
emits no unit, adds `agent/arbitrate` to the PR and reports one `RIDES EXHAUSTED` line.

The `changes-requested` clause's entry is `python -m scan_island.scan.prs.changes_requested <owner/repo> --facts <file>`. It reads the facts file (the paragraph after the next), then the open pull request list once, as the updater and the review reflex read it, and decides in number order each pull request in the clause's scope: its review decision is CHANGES_REQUESTED, its author is the worker App (`WORKER_AUTHOR`, `app/homelab-agents-1234` without it), its head does not start with `goal/`, and it carries none of the labels `major/awaiting-human`, `agent/error` and `agent/arbitrate`. Every other pull request gets no line and no further read. ⚖ A pull request labelled `agent/error` or `agent/arbitrate` is left out whatever else it carries, `agent/blocked` included: `agent/error` is the breaker a human clears, and a pull request whose rounds are exhausted is the `arbitrate` clause's; that clause's entry is not built, so until it is such a pull request gets no line from any entry. The alternative prints its fix-round unit, or its `changes-requested-blocked` report, on every run. ⚖ A head that starts with `goal/` is an assembly pull request, whose CHANGES_REQUESTED is `goal-checkpoint`'s ([SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce)); the alternative spends a fix round on it. A pull request in scope that carries `agent/blocked` gets the line `report changes-requested-blocked <owner/repo>#<n>` and no further read. For any other, the entry reads the commit and review probe (the PR view of `commits,reviews`, then the pull-commits read, as the review reflex does) and compares the newest content commit — a commit that is not a [merge commit](glossary.md#merge-commit) — with the newest verdict, the newest APPROVED or CHANGES_REQUESTED review of any reviewer; only when no content commit is newer does it read the body's last edit. The pull request is reviewable again when either is newer than the verdict. Reviewable again without the `merge-conflict` label: the line `report changes-requested-rereview-pending <owner/repo>#<n>`. Reviewable again with it: no line — it is the `merge-conflict` clause's (the ⚖ above; that clause's entry, below, prints its unit). With nothing newer than the verdict the line is `unit <unit> <base>`, or the `report` line that replaces it (the two paragraphs after the next): `<unit>` is the [unit](glossary.md#unit) string `changes-requested|<repo>|pr-<n>`, `<repo>` the name after the `/` of `<owner/repo>`, and `<base>` the pull request's base branch. ⚖ The two held states are `report` lines on standard output, as the `c4c5-redispatch` entry's are ([SCAN-CLAUSE-PHANTOM](#scan-clause-phantom)); the alternative is a `hold` line, and a [hold](glossary.md#hold) is a queued unit. ⚖ A commit and review probe or a last-edited read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error; every other pull request's line prints as usual (unverified, no row: the rows hold one pull request in scope), and the exit is 4 at the end. The alternative for the last-edited read is the review reflex's — a warning, the body read as not edited — which here would spend a fix round on a body the worker may have edited. An open list that cannot be read stops the entry before any line: nothing on standard output, one line starting `UNREADABLE: ` on standard error, exit 4. Otherwise the exit is 0. The entry writes nothing. Not built, no row (🚧 WIP → #3448): the no-op-round check. The pass runs the entry as a stage ([SCAN-LANE-WALK](#scan-lane-walk)). Unverified, no row: a merge commit newer than the verdict (it is not content); a COMMENTED review newer than the verdict (it is no verdict; `pr-board` records no review newer than #3557's verdict); a pull request with no verdict review; a call without exactly one `<owner/repo>` argument (a usage error, exit 2); an open list of 100 entries; the number order of several lines; `WORKER_AUTHOR` set.

The `merge-conflict` clause's entry is `python -m scan_island.scan.prs.merge_conflict <owner/repo> --facts <file>`. It reads the facts file (the next paragraph), then the open pull request list once, as the `changes-requested` entry does, and decides in number order each pull request in the clause's scope: it carries the `merge-conflict` label, its author is the worker App (`WORKER_AUTHOR`, `app/homelab-agents-1234` without it), and it carries none of the labels `major/awaiting-human`, `agent/error` and `agent/arbitrate`. A pull request that carries the `merge-conflict` label and none of those three labels, and whose author is not the worker App, is out of scope and gets no unit; it is reported by its author, with no further read and whatever its other labels: the line `report merge-conflict-null-author <owner/repo>#<n>` when its author is null; the line `report merge-conflict-seat-authored <owner/repo>#<n>` when its author is neither null nor Renovate — its author's own push is the next mover; and no line when its author is Renovate (the login, with a leading `app/` and a trailing `[bot]` dropped, starts with `homelab-renovate`): that pull request is the Renovate rebase tick's (not built, below). Every other pull request out of scope gets no line and no further read. ⚖ The two report lines are printed whatever the review decision. The alternative is the old member's: it reports such a pull request only when its review decision is not CHANGES_REQUESTED (`coordinator-scan.sh:4516-4521`), and a seat-authored CHANGES_REQUESTED pull request in conflict then gets no line from any clause. ⚖ A pull request labelled `agent/error` or `agent/arbitrate` gets no line whoever its author is, as the `changes-requested` entry leaves it out (the ⚖ of that entry's paragraph); the alternative prints its unit, or its author's report line, on every run. ⚖ A pull request not of the worker App that carries `major/awaiting-human` gets no line either: the one set of three labels leaves a pull request out whoever its author is, as this entry left it out before it reported any author. The alternative is the old member's, whose seat-authored and null-author selectors do not read that label (`coordinator-scan.sh:4516-4521`) and report such a pull request. A pull request in scope whose review decision is not CHANGES_REQUESTED gets the line `report merge-conflict-blocked <owner/repo>#<n>`, with no further read, when it carries `agent/blocked`, and otherwise the line `unit <unit> <base>` or the `report` line that replaces it (the next three paragraphs): `<unit>` is the [unit](glossary.md#unit) string `merge-conflict|<repo>|pr-<n>`, `<repo>` the name after the `/` of `<owner/repo>`, and `<base>` the pull request's base branch. ⚖ A pull request in scope whose review decision is CHANGES_REQUESTED and that carries `agent/blocked` gets no line from this entry and no further read: where its head does not start with `goal/`, the `changes-requested` entry reports it blocked, and one pull request gets one report line; the alternative prints `report merge-conflict-blocked` beside that line. For any other pull request in scope whose review decision is CHANGES_REQUESTED the entry makes the `changes-requested` entry's reads — the commit and review probe, and, only when no content commit is newer than the newest verdict, the body's last edit — and compares as that entry does: reviewable again, the line `unit <unit> <base>` (the ⚖ of the second paragraph) or the `report` line that replaces it (the next three paragraphs); nothing newer than the verdict, no line — the pull request is `changes-requested`'s alone or, where its head starts with `goal/`, `goal-checkpoint`'s ([SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce)). ⚖ A commit and review probe or a last-edited read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error, and the exit is 4 at the end; an open list that cannot be read stops the entry before any line: nothing on standard output, one line starting `UNREADABLE: ` on standard error, exit 4. Otherwise the exit is 0. The entry writes nothing. Not built, no row (🚧 WIP → #3448): the write of the `state-fp:merge-conflict:` marker at the dispatch of the unit ([SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce); no island component writes it, so the currency gate of the third paragraph after this one holds only on a marker another writer left on the pull request); a report line for a CHANGES_REQUESTED pull request in scope that carries `agent/blocked` and whose head starts with `goal/` (the `changes-requested` entry scopes that head out, so no entry reports it blocked); the Renovate rebase tick. The pass runs the entry as a stage ([SCAN-LANE-WALK](#scan-lane-walk)). Unverified, no row: a pull request whose author is null (it gets the `report merge-conflict-null-author` line; `pr-board` records no pull request with a null author, and an override replaces a recorded value, never an object by null — the comparison of the `merge-conflict` family runs the case `null-author/603`); a pull request not of the worker App that carries `major/awaiting-human` (it gets no line) or `agent/blocked` (it gets the line its author gives it); a Renovate login in its `[bot]` form; a pull request whose head starts with `goal/` (it is in scope, the entry reads no head, and it gets the lines above: CHANGES_REQUESTED with `agent/blocked`, no line; CHANGES_REQUESTED with nothing newer than the verdict, no line); the `<owner/repo>#<n>` after `UNREADABLE: ` in a failed per-pull-request read's line; that the entry makes no further read where the paragraph says so, reads the body's last edit only when no content commit is newer than the verdict, reads the open list once and writes nothing (no row has a column for the reads made); the number order of several lines; a call without exactly one `<owner/repo>` argument (a usage error, exit 2); `WORKER_AUTHOR` set.

Before either entry prints a `unit` line it tests three holds on the pull request's source issue, and a hold's `report` line is printed in the unit's place. Each entry is called with `--facts <file>`, the facts file as [SCAN-HOLD-TRANSIENT](#scan-hold-transient) writes it, and reads that file before the open pull request list; the two keys it reads are `live_workers` and `session_pods`. For a pull request whose line would be the `unit` line, and for no other, the entry makes the pull read (`gh api repos/<owner/repo>/pulls/<n>`) after its reads of the pull request's state and takes the source issue `<i>` from the body: reading the body from its start, the number of the first strong link — one of the words `implements`, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` or `resolved` (any letter case, not directly after a letter), then spaces or tabs, then `#<i>`, or a line that starts, after any leading spaces or tabs, with `issue:` (any letter case), then any spaces or tabs, then `#<i>` — the link [SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership) defines, and `<i>` is every digit after the `#`. When `live_workers` lists `<i>` the line is `report <clause>-worker-live <owner/repo>#<n> source=#<i>`; when it does not and `session_pods` lists `<i>`, the line is `report <clause>-session-in-flight <owner/repo>#<n> source=#<i>`. When neither list holds `<i>`, the entry makes the source issue read (`gh api repos/<owner/repo>/issues/<i>`): when that issue is open (its `state` is `open`) and carries the label `agent/blocked`, the line is `report <clause>-source-blocked <owner/repo>#<n> source=#<i>`; otherwise no hold on the source issue replaces the `unit` line, and the marker of the next paragraph is tested. `<clause>` is the entry's own, `changes-requested` or `merge-conflict`. ⚖ All three are `report` lines on standard output, as the entries' other held states are (the ⚖ of the `changes-requested` entry's paragraph); the alternative is a `hold` line, and a [hold](glossary.md#hold) is a queued unit. The worker riding the source issue, or the item session riding it, is the pull request's work in flight, and the hold ends when that pod does. An open source issue that carries `agent/blocked` is a human's gate (a refused budget, a design decision) that a round on its pull request cannot move, and that hold ends when the label is gone or the issue is closed. ⚖ A hold replaces a `unit` line only: a pull request whose line is a `report` line, or that gets no line, makes no pull read and no source issue read and gets none of the three lines, so one pull request still gets at most one line from one entry. The alternative is the old member's order, which tests a live worker and an item session before the pull request's other states (`coordinator-scan.sh:4345-4359`) and reports a reviewable-again pull request as held by its worker. ⚖ A body with no strong link, or a null body, names no source issue: none of the three holds is tested, and the `unit` line is printed unless the marker of the next paragraph or, in the `merge-conflict` entry, the currency gate of the paragraph after it replaces it. The alternative reports such a pull request and dispatches nothing for it; the old member falls through to the unit as this entry does. ⚖ When both lists hold `<i>` the one line is the `worker-live` line; the alternative prints both. ⚖ The `merge-conflict` entry tests the item session as the `changes-requested` entry does; the alternative is the old member's, which holds a `merge-conflict` unit for a live worker only (`coordinator-scan.sh:4527-4535`). ⚖ The source issue is read by the island's one strong link, the `Issue: #<n>` trailer and the bare words `close`, `fix` and `resolve` included; the alternative is the word list of the old member's per-item hold (`coordinator-scan.sh:4345-4347`), which has none of the four. ⚖ A pull read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error, and the exit is 4 at the end; the alternative is the old member's, which prints the unit when it cannot read the body. ⚖ The two holds the facts file decides are tested first, and a pull request either of them holds makes no source issue read: a live worker or an item session for a blocked source issue gets the `worker-live` or the `session-in-flight` line. The alternative makes the source issue read first and prints the `source-blocked` line for it; the old member tests in this entry's order (`coordinator-scan.sh:4348-4370`). ⚖ The source issue is read by one read of that issue, made for a pull request whose `unit` line would otherwise print; the alternative is the old member's, which looks `<i>` up in the open issue list its pass already holds (`coordinator-scan.sh:4365-4367`, `:4537-4539`), a list neither entry reads. ⚖ A closed source issue holds nothing, whatever its labels; the alternative holds on the label alone, and the old member's open issue list holds no closed issue, so it does not hold either. ⚖ A source issue read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error, and the exit is 4 at the end, as an unreadable pull read does; the alternative is the old member's, which prints the unit when its list does not hold the issue. A facts file that cannot be read, or that lacks `live_workers` or `session_pods`, stops the entry before any GitHub read: nothing on standard output, one line starting `UNREADABLE: ` on standard error, exit 4. Not built, no row (🚧 WIP → #3448): an item session of the pull request's own item (`coordinator-<repo>-pr-<n>`; the facts file lists issue sessions only). Unverified, no row: a null body; a strong link by each of the other words; a link inside a longer word (`prefix #1` is none); two pull requests of one source issue; a call without `--facts` (a usage error, exit 2); that the pull read and then the source issue read follow the entry's reads of the pull request's state, in that order; a strong link whose number is a pull request's, or no issue's (the read of a number no issue has fails, and the pull request is unreadable on every run until its body is edited).

After the three holds on the source issue, and for a pull request whose `unit` line would still print — one whose body names no source issue included — either entry tests the `blocked-on:` marker on the pull request itself, and prints the `report` line of an unresolved marker in the unit's place. It makes the comments read (`gh api repos/<owner/repo>/issues/<n>/comments?per_page=100`, the read of the marker reader, [SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers)) and takes the marker as that reader does: of the comments that have a line starting `blocked-on: `, the last one in the read, and of that comment the last such line; a value outside `human`, `issue=<i>` and `pr=<p>` is no marker. With no marker the `unit` line is printed. With a marker that is unresolved the line is `report <clause>-blocked-on <owner/repo>#<n> <marker>` — `<marker>` is `human`, `issue=<i>` or `pr=<p>`, `<clause>` the entry's own — and with a marker that is resolved the `unit` line is printed. Where this paragraph prints the `unit` line, the `merge-conflict` entry first tests its currency gate (the next paragraph), whose `report` line replaces it. A `human` marker is resolved when the read holds a comment whose `created_at` is later than that of the comment with the marker and whose author (`user`) has the `type` `User`; no further read is made for it. An `issue=<i>` marker is unresolved while the issue read of `<i>` (`gh api repos/<owner/repo>/issues/<i>`) answers the `state` `open`, and a `pr=<p>` marker while the pull read of `<p>` (`gh api repos/<owner/repo>/pulls/<p>`) answers the `state` `open`. ⚖ The marker is tested after the holds on the source issue: a pull request one of those holds makes no comments read and gets that hold's line. The alternative tests the marker first and prints the `blocked-on` line for it; the old member tests in this entry's order (`coordinator-scan.sh:4348-4391`, `:4530-4551`). ⚖ As the three holds do, the marker replaces a `unit` line only: a `changes-requested` pull request that is reviewable again gets its `rereview-pending` line and makes no comments read. The alternative is the old member's `changes-requested` clause, which tests the marker before the re-review hold (`coordinator-scan.sh:4385-4391`) and reports such a pull request as blocked. ⚖ A human is an author whose `type` is `User`: a comment of an App — the worker, the reviewer, Renovate — answers nothing. The alternative is the old member's, which counts every author but the worker App and the reviewer (`coordinator-scan.sh:1066-1083`), so that any other App's comment releases a human's gate. ⚖ Only a comment answers a `human` marker: a review newer than the marker, a human's included, answers nothing. The alternative is the old member's, which also counts a review newer than the marker by any author but the worker App and the reviewer (`coordinator-scan.sh:1077-1081`), and the brief's (`agents/coordinator/README.md` §Resolution: a human-authored "review or non-marker comment"); it needs the reviews of a pull request whose review decision is not CHANGES_REQUESTED, which the `merge-conflict` entry does not read. ⚖ A later comment that has a `blocked-on: ` line of its own is the newest marker, not an answer to the older one: it is tested by its own kind, whoever wrote it. The alternative reads a human's second marker as the answer to the first and prints the unit. ⚖ An issue read or a pull read of a marker's target that cannot be read leaves the marker unresolved: the `blocked-on` line is printed, standard error holds no `UNREADABLE: ` line for it and the exit is not changed by it. The alternative is the entries' rule for their other reads (no line, one `UNREADABLE: ` line, exit 4), under which a marker that names a number no issue or pull request has stops every pass until the comment is edited; the old member holds as this entry does (`coordinator-scan.sh:1088-1108`). ⚖ A comments read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error, and the exit is 4 at the end, as an unreadable pull read does; the alternative is the old member's, which reads a failed probe as no marker and prints the unit (`coordinator-scan.sh:1051`). ⚖ The comments read is one page, the oldest 100, as the reader's is: a marker or an answer after them is not seen (the unit is printed, or the `blocked-on` line stays). The alternative reads every page, as the old member's `gh pr view --json comments` does (`coordinator-scan.sh:1050`); it stays open with #3448, for the reader and the entries together. Unverified, no row: a marker below other lines of its comment, a quoted marker and a marker inside a line (the rows of [SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers) hold them for the reader, and the entries call the reader's own function); a comment whose author is null (it answers nothing); a comment created in the same second as the comment with the marker (it answers nothing); a pull request with more than 100 comments; a `pr=<p>` marker that names the pull request itself; a marker on a pull request that a `session-in-flight` or a `source-blocked` hold replaces; that no comments read is made where this paragraph says so, and no target read for a `human` marker (no row has a column for the reads made).

After the marker, and for a pull request whose `unit` line would still print, the `merge-conflict` entry tests the currency gate of [SCAN-CLAUSE-DEBOUNCE](#scan-clause-debounce): while the pull request's [state fingerprint](glossary.md#state-fingerprint) is the one the last `merge-conflict` dispatch recorded on it, the line is `report merge-conflict-debounced <owner/repo>#<n> <hash>` in the unit's place. The recorded fingerprint is taken from the comments read the entry made for the marker, and no second comments read is made: of the lines of its comments that start with ``🤖 `state-fp:merge-conflict:`` and go on with 6 to 64 of the characters `0`–`9` and `a`–`f` and a closing backtick, the last one in the read, and of that line those characters, as the reader of [SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers) reads a `state-fp` marker. With no such line the `unit` line is printed, and neither read of the next sentence is made. With one, the entry makes the check runs read (`gh api repos/<owner/repo>/commits/<oid>/check-runs?per_page=100`) and then the status read (`gh api repos/<owner/repo>/commits/<oid>/status`) of the pull request's head — `<oid>` is the `headRefOid` of its entry in the open pull request list — and computes the fingerprint: the first 12 hexadecimal characters, in lower case, of the SHA-256 of the UTF-8 text `head=<oid>|review=<review decision>|checks=<checks>|verdict=<verdict>`. `<review decision>` is the `reviewDecision` of the pull request's entry in the open list, as the list gives it. `<checks>` is one `<name>=<state>` for each check run of the check runs read — `<name>` its `name`, `<state>` its `conclusion` in upper case, or `PENDING` while its `conclusion` is null — and one for each status of the status read's `statuses` — `<name>` its `context`, `<state>` its `state` in upper case — all of them sorted as text and joined by `,`. `<verdict>` is the latest `submittedAt` among the APPROVED and CHANGES_REQUESTED reviews of the entry's `reviews` in the open list, and empty when it holds none. When the fingerprint equals the recorded one the line is `report merge-conflict-debounced <owner/repo>#<n> <hash>`, `<hash>` being that fingerprint; when it differs the `unit` line is printed. The line is a `report` line on standard output, as the entry's other held states are. ⚖ The gate is tested last and replaces a `unit` line only: a pull request that a hold on its source issue or an unresolved `blocked-on:` marker holds gets that line and makes neither check read. The alternative tests the fingerprint first; the old member tests in this entry's order (`coordinator-scan.sh:4530-4557`). ⚖ The gate is tested for every pull request whose `unit` line would print, a CHANGES_REQUESTED one that is reviewable again included: its head and its newest verdict are in the text. The alternative is the old member's, whose `merge-conflict` clause takes no CHANGES_REQUESTED pull request (the ⚑ gap of the Interface table) and so gates none. ⚖ The text is the old member's (`STATE_FP_JQ`, `coordinator-scan.sh:743-751`), field for field, so that a marker the old member's dispatch wrote holds this entry. The alternative is a narrower text, as the old member's `arbitrate` clause has (no checks): a check that settles would then not print the unit again. ⚖ The checks are read by the check runs read and the status read of the head, the two reads the updater makes ([SCAN-UPDATER-PICK](updater.md#scan-updater-pick)); the alternative is the old member's read, the pull request view's `statusCheckRollup`, which no recorded world holds. ⚖ The verdict is read from the `reviews` of the open list entry, which both sides of a pull request's review decision have; the alternative is the commit and review probe, two more reads for a pull request that is not CHANGES_REQUESTED. An open list with an entry that lacks `reviews`, or whose review lacks `state` or `submittedAt`, is an open list that cannot be read: the `merge-conflict` entry stops before any line, as its paragraph says. ⚖ With no recorded fingerprint the entry makes neither check read, so a check read that would fail stops nothing; the alternative computes the fingerprint first. ⚖ A check runs read or a status read that cannot be read gives no line for that pull request on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error, and the exit is 4 at the end, as an unreadable comments read does. The alternative is the old member's, which reads a failed probe as no fingerprint and prints the unit (`coordinator-scan.sh:734-736`), on every pass while the read fails. ⚖ Only a marker of the form above is read: a line ``🤖 `state-fp:<hash>` `` without a clause is none, and a `state-fp:` text inside a line is none. The alternative is the old member's reader, which falls back to a marker without a clause when the pull request has none of the clause's own and finds a marker anywhere in a comment's body (`coordinator-scan.sh:852-871`). The `changes-requested` entry has no currency gate, as the old member's clause has none. Not built, no row (🚧 WIP → #3448): the write of the marker (the `merge-conflict` entry's paragraph). Unverified, no row: a marker without a clause, a quoted marker and a marker inside a line (the rows of [SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers) hold the last two for the reader, and the entry calls the reader's own function); two markers in one comment; a marker of another length than 12 (it equals no fingerprint); two check runs of one name; a head with no check run and no status (`checks=` is then empty) or with more than 100 check runs (the read is one page); an empty `reviewDecision`; an APPROVED review as the newest verdict; an open list entry without `reviews`; that the fingerprint equals the old member's on a live pull request (no recorded world holds a view's `statusCheckRollup` beside the two reads of its head); that no check read is made where this paragraph says so, and the order of the two (no row has a column for the reads made).

**World:** for `#### Does this PR state emit a unit?`, the replay family worlds `changes-requested/<case>`, `merge-conflict/<case>`, `unarmed-major/<case>` and `unowned-pr-backstop/<case>`, each a per-case recorded PR list named by its row's `world` cell; the old member (`agents/coordinator-scan.sh`) runs in them. A `PR state` cell that names no author describes a pull request of the worker App. A `PR state` cell that names no head describes a pull request whose head does not start with `goal/`. A `PR state` cell describes an open pull request without `major/awaiting-human` and, unless the cell names one of them, without `agent/error` and `agent/arbitrate`; unless the cell says otherwise, neither the pull request nor its source issue carries `agent/blocked` or an unresolved `blocked-on:` marker. A row whose world is — has no replay row: its state is the row's own cell, and no fixture holds it (⚑ gap, the Interface table). The tables `#### What does the changes-requested entry print for a pull request?`, `#### What does the merge-conflict entry print for a pull request?`, `#### Does a live worker or an item session hold a pull request's unit?`, `#### Does a blocked source issue hold a pull request's unit?`, `#### Does a blocked-on marker hold a pull request's unit?` and `#### Does an unchanged state hold a merge-conflict unit?` run on the recorded world `pr-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)): a row's state is the recorded answer with the row's cells and its table's legend applied as value overrides, and its facts file is an input of the row (the legend, or the cells `live_workers` and `session_pods`), not something the world holds.

#### Does this PR state emit a unit?

| description | world | PR state | expect? |
|---|---|---|---|
| ⚖ dispatched | changes-requested/dispatched | CHANGES_REQUESTED, nothing newer than the verdict; no `agent/error` or `agent/arbitrate` label, no live worker and no item session in flight for it, and its last round was not a no-op | `changes-requested` unit |
| blocked-held | changes-requested/blocked-held | CHANGES_REQUESTED + `agent/blocked` | held |
| ⚖ reviewable-again-held | changes-requested/reviewable-again-held | CHANGES_REQUESTED, a content commit newer than the verdict, no `merge-conflict` label | held (re-review pending) |
| body-edit-held | changes-requested/body-edit-held | CHANGES_REQUESTED, only the body edited since the verdict, no `merge-conflict` label | held (re-review pending) |
| ⚖ body-edit-specs-reviewer-held | changes-requested/body-edit-specs-reviewer-held | CHANGES_REQUESTED, only the body edited since the verdict, which is the specs reviewer's, no `merge-conflict` label | held (re-review pending) |
| clause | merge-conflict/clause | worker PR labelled `merge-conflict` and carrying no other label, not CHANGES_REQUESTED; no live worker and no item session in flight for it, and no earlier `merge-conflict` dispatch recorded on it | `merge-conflict` unit |
| null-author | merge-conflict/null-author | PR labelled `merge-conflict` and carrying no other label, not CHANGES_REQUESTED, `author: null` | no crash, scoped out: no unit, a null-author report line |
| source-issue-blocked | merge-conflict/source-issue-blocked | worker PR labelled `merge-conflict`, not CHANGES_REQUESTED; the PR's source issue is open and carries `agent/blocked` | held |
| ⚖ merge-conflict-cr-round-pushed | — | worker PR labelled `merge-conflict` and carrying no other label, CHANGES_REQUESTED, a content commit newer than the verdict; no live worker and no item session in flight for it, and no earlier `merge-conflict` dispatch recorded on it | `merge-conflict` unit |
| ⚖ merge-conflict-cr-body-edited | — | worker PR labelled `merge-conflict` and carrying no other label, CHANGES_REQUESTED, only the body edited since the verdict; no live worker and no item session in flight for it, and no earlier `merge-conflict` dispatch recorded on it | `merge-conflict` unit |
| ⚖ merge-conflict-cr-nothing-newer | — | worker PR labelled `merge-conflict` and carrying no other label, CHANGES_REQUESTED, nothing newer than the verdict; no live worker and no item session in flight for it, and its last round was not a no-op | `changes-requested` unit; no `merge-conflict` unit |
| ⚖ merge-conflict-cr-pr-blocked | — | worker PR labelled `merge-conflict`, CHANGES_REQUESTED, a content commit newer than the verdict; the PR carries an unresolved `blocked-on:` marker | held |
| ⚖ cr-emits | unarmed-major/cr-emits | un-armed `major` authored by Renovate, CHANGES_REQUESTED | `unarmed-major` unit |
| automerge-red-emits | unarmed-major/automerge-red-emits | `automerge` ∧ armed, no `major` label, red at a settled head; no `unarmed-major` ride recorded | `unarmed-major` unit |
| automerge-green-skips | unarmed-major/automerge-green-skips | `automerge` ∧ armed ∧ green, not CHANGES_REQUESTED, no `major` or `merge-conflict` label | no unit (the reflex's) |
| ⚖ deps-review-rides-exhausted | unarmed-major/deps-review-rides-exhausted | `deps-review`, armed, red; five `unarmed-major` rides already recorded | no unit; `agent/arbitrate` written, a `RIDES EXHAUSTED` report line |
| ⚖ deps-review-unarmed-old | unowned-pr-backstop/deps-review-unarmed-old | labels `dependencies`, `deps-review`; un-armed; open 17 days (> 24 h) | an `un-armed reviewable bump` report line |

#### What does the changes-requested entry print for a pull request?

Legend: every row runs `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>` on the recorded world `pr-board`. On every row the facts file is `{"live_workers": [], "session_pods": [], "live_worker_pods": 0}`, #3557's pull read is as recorded — the first strong link of its body is `Closes #3491` — #3491's issue read is as recorded, a closed issue, and #3557's comments read is as recorded, an empty list, so no hold and no marker replaces a `unit` line. Every row is pull request #3557, recorded with review decision CHANGES_REQUESTED, base `goal/3490-scan-island-worlds`, and its newest verdict, a CHANGES_REQUESTED review, at `2026-11-19T22:25:54Z`; the other three recorded pull requests are REVIEW_REQUIRED and stay as recorded. `author`: `worker` is the author `app/homelab-agents-1234`; `as recorded` is `RasmusSoot`. `head`: `as recorded` is `build/3491-recorded-worlds`; a quoted value is the head branch. `labels`: `as recorded` is the one label `enhancement`; quoted names are the pull request's labels in its place. `newest content commit`: `as recorded` is `2026-11-19T22:19:28Z`, before the verdict; `after the verdict` is `2026-11-19T22:27:00Z`. `body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`; `never` is a body never edited. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `none` means standard output is empty and standard error holds no `UNREADABLE: ` line; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | author | head | labels | newest content commit | body last edited | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| fix-round | pr-board | worker | as recorded | as recorded | as recorded | before the verdict | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| never-edited-fix-round | pr-board | worker | as recorded | as recorded | as recorded | never | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ body-edit-held | pr-board | worker | as recorded | as recorded | as recorded | after the verdict | none | `report changes-requested-rereview-pending teststuffstash/homelab#3557` | 0 |
| ⚖ round-pushed-held | pr-board | worker | as recorded | as recorded | after the verdict | before the verdict | none | `report changes-requested-rereview-pending teststuffstash/homelab#3557` | 0 |
| ⚖ blocked-label | pr-board | worker | as recorded | `agent/blocked` | as recorded | before the verdict | none | `report changes-requested-blocked teststuffstash/homelab#3557` | 0 |
| ⚖ conflict-reviewable-again | pr-board | worker | as recorded | `merge-conflict` | as recorded | after the verdict | none | none | 0 |
| ⚖ conflict-nothing-newer | pr-board | worker | as recorded | `merge-conflict` | as recorded | before the verdict | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| not-the-workers | pr-board | as recorded | as recorded | as recorded | as recorded | before the verdict | none | none | 0 |
| ⚖ assembly-head | pr-board | worker | `goal/3490-scan-island-worlds` | as recorded | as recorded | before the verdict | none | none | 0 |
| awaiting-human | pr-board | worker | as recorded | `major/awaiting-human` | as recorded | before the verdict | none | none | 0 |
| ⚖ error-label | pr-board | worker | as recorded | `agent/error` | as recorded | before the verdict | none | none | 0 |
| ⚖ arbitrate-label | pr-board | worker | as recorded | `agent/arbitrate` | as recorded | before the verdict | none | none | 0 |
| ⚖ error-and-blocked | pr-board | worker | as recorded | `agent/error`, `agent/blocked` | as recorded | before the verdict | none | none | 0 |
| list-unreadable | pr-board | worker | as recorded | as recorded | as recorded | before the verdict | the open list read fails | unreadable | 4 |
| ⚖ probe-unreadable | pr-board | worker | as recorded | as recorded | as recorded | before the verdict | the commit and review probe fails | unreadable | 4 |
| ⚖ last-edited-unreadable | pr-board | worker | as recorded | as recorded | as recorded | before the verdict | the last-edited read fails | unreadable | 4 |

#### What does the merge-conflict entry print for a pull request?

Legend: every row runs `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>` on the recorded world `pr-board`. On every row the facts file is `{"live_workers": [], "session_pods": [], "live_worker_pods": 0}`, #3557's pull read is as recorded — the first strong link of its body is `Closes #3491` — #3491's issue read is as recorded, a closed issue, and #3557's comments read is as recorded, an empty list, so no hold, no marker and no recorded fingerprint replaces a `unit` line. Every row is pull request #3557, recorded with review decision CHANGES_REQUESTED, base `goal/3490-scan-island-worlds`, and its newest verdict, a CHANGES_REQUESTED review, at `2026-11-19T22:25:54Z`; the other three recorded pull requests are REVIEW_REQUIRED, carry no label and stay as recorded. `author`: `worker` is the author `app/homelab-agents-1234`; `as recorded` is `RasmusSoot`, who is neither the worker App nor Renovate; a quoted value is the author's login. `labels`: `as recorded` is the one label `enhancement`; quoted names are the pull request's labels in its place. `review decision`: `as recorded` is CHANGES_REQUESTED; a quoted value is the review decision. `newest content commit`: `as recorded` is `2026-11-19T22:19:28Z`, before the verdict; `after the verdict` is `2026-11-19T22:27:00Z`. `body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`; `never` is a body never edited. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `none` means standard output is empty and standard error holds no `UNREADABLE: ` line; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | author | labels | review decision | newest content commit | body last edited | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| conflict-unit | pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ cr-round-pushed | pr-board | worker | `merge-conflict` | as recorded | after the verdict | before the verdict | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ cr-body-edited | pr-board | worker | `merge-conflict` | as recorded | as recorded | after the verdict | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ cr-nothing-newer | pr-board | worker | `merge-conflict` | as recorded | as recorded | before the verdict | none | none | 0 |
| cr-never-edited | pr-board | worker | `merge-conflict` | as recorded | as recorded | never | none | none | 0 |
| ⚖ blocked-label | pr-board | worker | `merge-conflict`, `agent/blocked` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | `report merge-conflict-blocked teststuffstash/homelab#3557` | 0 |
| ⚖ cr-blocked-label | pr-board | worker | `merge-conflict`, `agent/blocked` | as recorded | after the verdict | before the verdict | none | none | 0 |
| no-conflict-label | pr-board | worker | as recorded | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| not-the-workers | pr-board | as recorded | `merge-conflict` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | `report merge-conflict-seat-authored teststuffstash/homelab#3557` | 0 |
| ⚖ cr-seat-authored | pr-board | as recorded | `merge-conflict` | as recorded | as recorded | before the verdict | none | `report merge-conflict-seat-authored teststuffstash/homelab#3557` | 0 |
| renovate-authored | pr-board | `app/homelab-renovate-1234` | `merge-conflict` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| ⚖ error-label | pr-board | worker | `merge-conflict`, `agent/error` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| ⚖ arbitrate-label | pr-board | worker | `merge-conflict`, `agent/arbitrate` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| ⚖ seat-authored-error-label | pr-board | as recorded | `merge-conflict`, `agent/error` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| awaiting-human | pr-board | worker | `merge-conflict`, `major/awaiting-human` | `REVIEW_REQUIRED` | as recorded | before the verdict | none | none | 0 |
| list-unreadable | pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | as recorded | before the verdict | the open list read fails | unreadable | 4 |
| ⚖ probe-unreadable | pr-board | worker | `merge-conflict` | as recorded | as recorded | before the verdict | the commit and review probe fails | unreadable | 4 |
| ⚖ last-edited-unreadable | pr-board | worker | `merge-conflict` | as recorded | as recorded | before the verdict | the last-edited read fails | unreadable | 4 |

#### Does a live worker or an item session hold a pull request's unit?

Legend: every row runs the entry its `entry` cell names on the recorded world `pr-board`: `changes-requested` is `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>`, `merge-conflict` is `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>`. Every row is pull request #3557 with the author `app/homelab-agents-1234`, the worker App (`WORKER_AUTHOR` is unset), recorded with review decision CHANGES_REQUESTED, head `build/3491-recorded-worlds`, base `goal/3490-scan-island-worlds`, its newest content commit (`2026-11-19T22:19:28Z`) before its newest verdict, a CHANGES_REQUESTED review at `2026-11-19T22:25:54Z`; the other three recorded pull requests are REVIEW_REQUIRED, carry no label and stay as recorded. `labels`: `as recorded` is the one label `enhancement`; quoted names are the pull request's labels in its place. `review decision`: `as recorded` is CHANGES_REQUESTED; a quoted value is the review decision. `body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`. `body` is the `body` of #3557's pull read: `as recorded` is the recorded body, whose first strong link is `Closes #3491`; a quoted value is the whole body in its place. `live_workers` and `session_pods` are the facts file's keys of those names: `empty` is an empty list, a number is a list of that one issue, and `absent` is a facts file without that key; the file's third key, `live_worker_pods`, is 0 on every row. On every row #3491's issue read is as recorded, a closed issue, so where the entry makes that read the source issue holds nothing, and #3557's comments read is as recorded, an empty list, so where the entry makes that read no marker and no recorded fingerprint replaces the unit. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `none` means standard output is empty and standard error holds no `UNREADABLE: ` line; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | entry | labels | review decision | body last edited | body | `live_workers` | `session_pods` | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| worker-live | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3491 | empty | none | `report changes-requested-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| session-in-flight | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | 3491 | none | `report changes-requested-session-in-flight teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ worker-before-session | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3491 | 3491 | none | `report changes-requested-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| another-issue-live | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3448 | 3448 | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ no-link | pr-board | changes-requested | as recorded | as recorded | before the verdict | `No issue is named here.` | 3491 | 3491 | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ trailer-link | pr-board | changes-requested | as recorded | as recorded | before the verdict | `Issue: #3491` | 3491 | empty | none | `report changes-requested-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| first-link | pr-board | changes-requested | as recorded | as recorded | before the verdict | `Fixes #3491 and closes #3448` | 3448 | empty | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ rereview-not-held | pr-board | changes-requested | as recorded | as recorded | after the verdict | as recorded | 3491 | empty | none | `report changes-requested-rereview-pending teststuffstash/homelab#3557` | 0 |
| ⚖ blocked-not-held | pr-board | changes-requested | `agent/blocked` | as recorded | before the verdict | as recorded | 3491 | empty | none | `report changes-requested-blocked teststuffstash/homelab#3557` | 0 |
| ⚖ pull-unreadable | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3491 | empty | the pull read fails | unreadable | 4 |
| facts-unreadable | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3491 | absent | none | unreadable | 4 |
| conflict-worker-live | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | 3491 | empty | none | `report merge-conflict-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ conflict-session-in-flight | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | empty | 3491 | none | `report merge-conflict-session-in-flight teststuffstash/homelab#3557 source=#3491` | 0 |
| conflict-another-issue-live | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | 3448 | empty | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| cr-conflict-worker-live | pr-board | merge-conflict | `merge-conflict` | as recorded | after the verdict | as recorded | 3491 | empty | none | `report merge-conflict-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ cr-conflict-one-line | pr-board | changes-requested | `merge-conflict` | as recorded | after the verdict | as recorded | 3491 | empty | none | none | 0 |
| ⚖ conflict-blocked-not-held | pr-board | merge-conflict | `merge-conflict`, `agent/blocked` | `REVIEW_REQUIRED` | before the verdict | as recorded | 3491 | empty | none | `report merge-conflict-blocked teststuffstash/homelab#3557` | 0 |
| ⚖ conflict-pull-unreadable | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | 3491 | empty | the pull read fails | unreadable | 4 |
| conflict-facts-unreadable | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | absent | empty | none | unreadable | 4 |

#### Does a blocked source issue hold a pull request's unit?

Legend: every row runs the entry its `entry` cell names on the recorded world `pr-board`: `changes-requested` is `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>`, `merge-conflict` is `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>`. Every row is pull request #3557 with the author `app/homelab-agents-1234`, the worker App (`WORKER_AUTHOR` is unset), recorded with review decision CHANGES_REQUESTED, head `build/3491-recorded-worlds`, base `goal/3490-scan-island-worlds`, its newest content commit (`2026-11-19T22:19:28Z`) before its newest verdict, a CHANGES_REQUESTED review at `2026-11-19T22:25:54Z`; the other three recorded pull requests are REVIEW_REQUIRED, carry no label and stay as recorded. `labels`: `as recorded` is the one label `enhancement`; quoted names are the pull request's labels in its place. `review decision`: `as recorded` is CHANGES_REQUESTED; a quoted value is the review decision. `body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`. `body` is the `body` of #3557's pull read: `as recorded` is the recorded body, whose first strong link is `Closes #3491`; a quoted value is the whole body in its place. `live_workers` and `session_pods` are the facts file's keys of those names: `empty` is an empty list and a number is a list of that one issue; the file's third key, `live_worker_pods`, is 0 on every row. `source issue` is the `state` of #3491's issue read (`gh api repos/teststuffstash/homelab/issues/3491`): `as recorded` is `closed`; `open` is the state `open`. `source issue labels` is the labels of that read: `as recorded` is the three labels `agent-fix`, `agent/done` and `task/build`; quoted names are the issue's labels in their place. On every row #3557's comments read is as recorded, an empty list, so where the entry makes that read no marker and no recorded fingerprint replaces the unit. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | entry | labels | review decision | body last edited | body | `live_workers` | `session_pods` | source issue | source issue labels | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| source-blocked | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | empty | open | `agent/blocked` | none | `report changes-requested-source-blocked teststuffstash/homelab#3557 source=#3491` | 0 |
| blocked-among-labels | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | empty | open | `agent-fix`, `agent/blocked`, `task/build` | none | `report changes-requested-source-blocked teststuffstash/homelab#3557 source=#3491` | 0 |
| open-not-blocked | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | empty | open | as recorded | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ closed-not-held | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | empty | as recorded | `agent/blocked` | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ worker-before-blocked | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | 3491 | empty | open | `agent/blocked` | none | `report changes-requested-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ session-before-blocked | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | 3491 | open | `agent/blocked` | none | `report changes-requested-session-in-flight teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ no-link-not-held | pr-board | changes-requested | as recorded | as recorded | before the verdict | `No issue is named here.` | empty | empty | open | `agent/blocked` | none | `unit changes-requested\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ rereview-not-held | pr-board | changes-requested | as recorded | as recorded | after the verdict | as recorded | empty | empty | open | `agent/blocked` | none | `report changes-requested-rereview-pending teststuffstash/homelab#3557` | 0 |
| ⚖ issue-unreadable | pr-board | changes-requested | as recorded | as recorded | before the verdict | as recorded | empty | empty | open | `agent/blocked` | the source issue read fails | unreadable | 4 |
| conflict-source-blocked | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | empty | empty | open | `agent/blocked` | none | `report merge-conflict-source-blocked teststuffstash/homelab#3557 source=#3491` | 0 |
| cr-conflict-source-blocked | pr-board | merge-conflict | `merge-conflict` | as recorded | after the verdict | as recorded | empty | empty | open | `agent/blocked` | none | `report merge-conflict-source-blocked teststuffstash/homelab#3557 source=#3491` | 0 |
| conflict-open-not-blocked | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | empty | empty | open | as recorded | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ conflict-closed-not-held | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | empty | empty | as recorded | `agent/blocked` | none | `unit merge-conflict\|homelab\|pr-3557 goal/3490-scan-island-worlds` | 0 |
| ⚖ conflict-worker-before-blocked | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | 3491 | empty | open | `agent/blocked` | none | `report merge-conflict-worker-live teststuffstash/homelab#3557 source=#3491` | 0 |
| ⚖ conflict-issue-unreadable | pr-board | merge-conflict | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | as recorded | empty | empty | open | `agent/blocked` | the source issue read fails | unreadable | 4 |

#### Does a blocked-on marker hold a pull request's unit?

Legend: every row runs the entry its `entry` cell names on the recorded world `pr-board`: `changes-requested` is `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>`, `merge-conflict` is `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>`. Every row is pull request #3147, the one pull request of `pr-board` whose comments read holds a comment. It is recorded with the author `RasmusSoot`, no label, review decision REVIEW_REQUIRED, head `spike/agent-loop-subcut`, base `master`, no review, its newest content commit at `2026-11-08T19:23:34Z` and its body last edited at `2026-11-07T22:01:59Z`. On every row its author is `app/homelab-agents-1234`, the worker App (`WORKER_AUTHOR` is unset); on a row of the `merge-conflict` entry it carries the one label `merge-conflict` (a copy of #3557's one recorded label, `enhancement`, with the name `merge-conflict` in its place), on a row of the `changes-requested` entry no label. The other three recorded pull requests stay as recorded and get no line: #3557 is `RasmusSoot`'s and carries no `merge-conflict` label, and the other two are REVIEW_REQUIRED and carry no label. `review decision`: `as recorded` is REVIEW_REQUIRED; a quoted value is the review decision, and with `CHANGES_REQUESTED` the commit and review probe of #3147 holds copies of #3557's four recorded reviews: a COMMENTED review by `RasmusSoot` at `2026-11-19T22:16:35Z`, two COMMENTED reviews by `homelab-reviewer`, and a CHANGES_REQUESTED review by `homelab-reviewer` at `2026-11-19T22:25:54Z` — its newest verdict, later than the recorded content commit and the recorded body edit. All four are later than every comment of a row. `newest content commit`: `as recorded` is `2026-11-08T19:23:34Z`; `after the verdict` is `2026-11-19T22:27:00Z`. `body` is the `body` of #3147's pull read: `as recorded` is the recorded body, which has no strong link, so the pull request names no source issue; a quoted value is the whole body in its place, and with `Closes #3491` the source issue is #3491, whose issue read is as recorded, a closed issue, on every row with that body. `live_workers` is the facts file's key of that name: `empty` is an empty list and a number is a list of that one issue; `session_pods` is an empty list and `live_worker_pods` is 0 on every row. `marker comment` is the `body` of the one comment #3147's comments read records — its author `RasmusSoot`, whose `type` is `User`, created at `2026-11-08T10:20:17Z`: `as recorded` is the recorded body, which has no line starting `blocked-on: `; a quoted value is the whole body in its place. `later comment`: `none` means the read holds that one comment; otherwise it holds a second, after the first, a copy of it created at `2026-11-08T11:00:00Z`, whose author's `type` is `User` (`by a User`) or `Bot` (`by a Bot`) and whose body is the quoted value, or `An answer.` where the cell quotes none. No comment of a row has a line starting ``🤖 `state-fp:``, so on no row does the `merge-conflict` entry's currency gate replace a `unit` line. `target` is the `state` of a read a marker names — #3491's issue read for `issue=3491`, #3557's pull read for `pr=3557`: `as recorded` is `closed` for #3491 and `open` for #3557; `open` and `closed` are that state in its place; `—` means that no comment of the row names either and both reads are as recorded. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | entry | review decision | newest content commit | body | `live_workers` | marker comment | later comment | target | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| marker-human | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | none | — | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| no-marker | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | as recorded | none | — | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| human-answered | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | by a User | — | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ app-comment-does-not-answer | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | by a Bot | — | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| ⚖ second-marker-is-no-answer | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | by a User, `blocked-on: human` | — | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| ⚖ newest-marker-rules | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | by a Bot, `blocked-on: issue=3491` | as recorded | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| outside-the-grammar | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: someday` | none | — | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| issue-open | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: issue=3491` | none | open | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 issue=3491` | 0 |
| issue-closed | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: issue=3491` | none | as recorded | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| comment-does-not-answer-an-issue | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: issue=3491` | by a User | open | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 issue=3491` | 0 |
| pr-open | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: pr=3557` | none | as recorded | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 pr=3557` | 0 |
| pr-closed | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: pr=3557` | none | closed | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ target-unreadable-holds | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: issue=3491` | none | as recorded | the issue read of #3491 fails | `report merge-conflict-blocked-on teststuffstash/homelab#3147 issue=3491` | 0 |
| ⚖ pr-target-unreadable-holds | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: pr=3557` | none | closed | the pull read of #3557 fails | `report merge-conflict-blocked-on teststuffstash/homelab#3147 pr=3557` | 0 |
| ⚖ comments-unreadable | pr-board | merge-conflict | as recorded | as recorded | as recorded | empty | `blocked-on: human` | none | — | the comments read fails | unreadable | 4 |
| ⚖ worker-before-marker | pr-board | merge-conflict | as recorded | as recorded | `Closes #3491` | 3491 | `blocked-on: human` | none | — | none | `report merge-conflict-worker-live teststuffstash/homelab#3147 source=#3491` | 0 |
| linked-not-held-then-marker | pr-board | merge-conflict | as recorded | as recorded | `Closes #3491` | empty | `blocked-on: human` | none | — | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| ⚖ cr-conflict-reviewable-again-held | pr-board | merge-conflict | `CHANGES_REQUESTED` | after the verdict | as recorded | empty | `blocked-on: human` | none | — | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| ⚖ cr-marker-human | pr-board | changes-requested | `CHANGES_REQUESTED` | as recorded | as recorded | empty | `blocked-on: human` | none | — | none | `report changes-requested-blocked-on teststuffstash/homelab#3147 human` | 0 |
| cr-no-marker | pr-board | changes-requested | `CHANGES_REQUESTED` | as recorded | as recorded | empty | as recorded | none | — | none | `unit changes-requested\|homelab\|pr-3147 master` | 0 |
| cr-human-answered | pr-board | changes-requested | `CHANGES_REQUESTED` | as recorded | as recorded | empty | `blocked-on: human` | by a User | — | none | `unit changes-requested\|homelab\|pr-3147 master` | 0 |
| cr-issue-open | pr-board | changes-requested | `CHANGES_REQUESTED` | as recorded | as recorded | empty | `blocked-on: issue=3491` | none | open | none | `report changes-requested-blocked-on teststuffstash/homelab#3147 issue=3491` | 0 |
| ⚖ cr-rereview-not-held | pr-board | changes-requested | `CHANGES_REQUESTED` | after the verdict | as recorded | empty | `blocked-on: human` | none | — | none | `report changes-requested-rereview-pending teststuffstash/homelab#3147` | 0 |

#### Does an unchanged state hold a merge-conflict unit?

Legend: every row runs `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>` on the recorded world `pr-board`, with the facts file `{"live_workers": [], "session_pods": [], "live_worker_pods": 0}`. Every row is pull request #3147, the one pull request of `pr-board` whose comments read holds a comment. It is recorded with the author `RasmusSoot`, no label, review decision REVIEW_REQUIRED, base `master`, no review, its newest content commit at `2026-11-08T19:23:34Z` and its body last edited at `2026-11-07T22:01:59Z`. On every row its author is `app/homelab-agents-1234`, the worker App (`WORKER_AUTHOR` is unset), and it carries the one label `merge-conflict` (a copy of #3557's one recorded label, `enhancement`, with the name `merge-conflict` in its place). Its pull read is as recorded: the body has no strong link, so the pull request names no source issue and no hold on a source issue is tested. The other three recorded pull requests stay as recorded and get no line: #3557 is `RasmusSoot`'s and carries no `merge-conflict` label, and the other two are REVIEW_REQUIRED and carry no label. #3147's entry in the open list is recorded with the `headRefOid` `dd452d85dc02f12d0fbfd5c794eeec51bbe96770` and an empty `reviews` list. The check runs read of that head records two check runs — `ci` with the `conclusion` `failure`, and `approve / approve` with the `conclusion` `skipped` — and its status read three statuses, `opnsense-test-vm`, `iac-sentinel` and `management-sentinel`, each with the `state` `success`. `review decision`: `as recorded` is REVIEW_REQUIRED; with `CHANGES_REQUESTED` the entry's `reviewDecision` is that value, its `reviews` in the open list hold copies of the four #3557's entry records there, and the commit and review probe of #3147 holds copies of #3557's four recorded reviews — on both reads three COMMENTED reviews and a CHANGES_REQUESTED review at `2026-11-19T22:25:54Z`, the newest verdict, later than the recorded content commit and the recorded body edit. `newest content commit`: `as recorded` is `2026-11-08T19:23:34Z`; `after the verdict` is `2026-11-19T22:27:00Z`, with which a CHANGES_REQUESTED pull request is reviewable again. `` `ci` check run ``: `as recorded` is the `conclusion` `failure`; a quoted value is its `conclusion` in that place; `in flight` is the `status` `in_progress` and a null `conclusion`. `first comment` is the `body` of the one comment #3147's comments read records — its author `RasmusSoot`, whose `type` is `User`, created at `2026-11-08T10:20:17Z`: `as recorded` is the recorded body, which has no line starting `blocked-on: ` and none starting ``🤖 `state-fp:``; a quoted value `<clause>:<hash>` is, in its place, the body of the one line ``🤖 `state-fp:<clause>:<hash>` ``. `later comment`: `none` means the read holds that one comment; otherwise it holds a second, after the first, a copy of it created at `2026-11-08T11:00:00Z`, whose author's `type` is `User` (`by a User`) or `Bot` (`by a Bot`) and whose body is `An answer.` where the cell quotes none, the quoted value where that starts with `blocked-on: `, and otherwise, for a quoted value `<clause>:<hash>`, the one line ``🤖 `state-fp:<clause>:<hash>` ``. The fingerprint of a row is that of the text `head=dd452d85dc02f12d0fbfd5c794eeec51bbe96770|review=<review decision>|checks=approve / approve=SKIPPED,ci=<state>,iac-sentinel=SUCCESS,management-sentinel=SUCCESS,opnsense-test-vm=SUCCESS|verdict=<verdict>`: it is `6fe254f288fc` with every cell as recorded (`review=REVIEW_REQUIRED`, `ci=FAILURE`, an empty verdict); `e1aeb3a983aa` with the `ci` check run `success` (`ci=SUCCESS`); `06b77672705c` with it in flight (`ci=PENDING`); and `60b8dd8c3404` with the review decision `CHANGES_REQUESTED` (`review=CHANGES_REQUESTED`, `ci=FAILURE`, `verdict=2026-11-19T22:25:54Z`). `000000000000` is the fingerprint of no row. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | review decision | newest content commit | `ci` check run | first comment | later comment | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| ⚖ debounced | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | none | none | `report merge-conflict-debounced teststuffstash/homelab#3147 6fe254f288fc` | 0 |
| never-dispatched | pr-board | as recorded | as recorded | as recorded | as recorded | none | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| another-state-recorded | pr-board | as recorded | as recorded | as recorded | `merge-conflict:000000000000` | none | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ check-settled-rearms | pr-board | as recorded | as recorded | `success` | `merge-conflict:6fe254f288fc` | none | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ check-settled-debounced | pr-board | as recorded | as recorded | `success` | `merge-conflict:e1aeb3a983aa` | none | none | `report merge-conflict-debounced teststuffstash/homelab#3147 e1aeb3a983aa` | 0 |
| ⚖ in-flight-is-pending | pr-board | as recorded | as recorded | in flight | `merge-conflict:06b77672705c` | none | none | `report merge-conflict-debounced teststuffstash/homelab#3147 06b77672705c` | 0 |
| another-clause-marker | pr-board | as recorded | as recorded | as recorded | `arbitrate:6fe254f288fc` | none | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| newest-fingerprint-differs | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | by a Bot, `merge-conflict:000000000000` | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ newest-fingerprint-equal | pr-board | as recorded | as recorded | as recorded | `merge-conflict:000000000000` | by a Bot, `merge-conflict:6fe254f288fc` | none | `report merge-conflict-debounced teststuffstash/homelab#3147 6fe254f288fc` | 0 |
| ⚖ comment-does-not-rearm | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | by a User | none | `report merge-conflict-debounced teststuffstash/homelab#3147 6fe254f288fc` | 0 |
| ⚖ marker-before-currency | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | by a Bot, `blocked-on: human` | none | `report merge-conflict-blocked-on teststuffstash/homelab#3147 human` | 0 |
| ⚖ cr-reviewable-again-debounced | pr-board | `CHANGES_REQUESTED` | after the verdict | as recorded | `merge-conflict:60b8dd8c3404` | none | none | `report merge-conflict-debounced teststuffstash/homelab#3147 60b8dd8c3404` | 0 |
| ⚖ cr-reviewable-again-rearmed | pr-board | `CHANGES_REQUESTED` | after the verdict | as recorded | `merge-conflict:6fe254f288fc` | none | none | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |
| ⚖ check-runs-unreadable | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | none | the check runs read fails | unreadable | 4 |
| ⚖ status-unreadable | pr-board | as recorded | as recorded | as recorded | `merge-conflict:6fe254f288fc` | none | the status read fails | unreadable | 4 |
| ⚖ no-marker-no-check-read | pr-board | as recorded | as recorded | as recorded | as recorded | none | the check runs read fails | `unit merge-conflict\|homelab\|pr-3147 master` | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-PR.md"

</details>

### SCAN-CLAUSE-DEBOUNCE

A condition that holds over unchanged PR state is a report line, not a fresh unit (homelab#198):
immediately **before** spawning an `arbitrate`, `ci-red`, `infra-enrich`, `merge-conflict` or
`unarmed-major` unit the scan writes a `state-fp:<clause>:<hash>` comment
([state fingerprint](glossary.md#state-fingerprint), the `dispatch-marker` block, :6947), and the
clause emits again only once the fingerprint differs. Recording before the spawn is deliberate:
the ride's own push, dismissal or rerun is the state change that re-opens the gate. A refused
marker write WARNs and dispatches anyway — it costs the debounce, never the ride. ⚖ `ci-red`
folds each check's `startedAt` (a rerun re-opens it); `arbitrate` does not (per-check churn
re-armed it as noise, homelab#1011). The goal-checkpoint units carry their own marker on the Goal
issue (`goal-checkpoint-b/c-dispatch-marker`). An assembly PR's (head `goal/**`) CHANGES_REQUESTED
wakes `goal-checkpoint` for its Goal instead of a fix round, and is debounced by the same
mechanism under its own clause, `state-fp:assembly-cr:<hash>`: while the marker equals the current
fingerprint the scan reports `DEBOUNCED` and emits no unit. The scan that writes the marker is the old member (the World line). Of this section the island builds the read side of one clause: the `merge-conflict` entry tests the marker ([SCAN-CLAUSE-PR](#scan-clause-pr)); no island component writes a marker yet, and the other clauses' gates are not built (🚧 WIP → #3448).

**World:** per-case recorded PR views and comment timelines, one family world per row, named by its `world` cell ([worlds/README.md](worlds/README.md#family-worlds-fixture-local-worldsname-named-in-rowspsv)); the old member (`agents/coordinator-scan.sh`) runs in them. In every row the condition of the clause whose marker is the last one still holds.

#### Does an unchanged condition re-emit?

| description | world | state since last marker | expect? |
|---|---|---|---|
| state-fp | state-fp | `arbitrate`, fingerprint equal | report line, no unit |
| debounced | merge-conflict/debounced | `merge-conflict`, fingerprint equal | report line, no unit |
| debounced | unarmed-major/debounced | `unarmed-major`, fingerprint equal | report line, no unit |
| content-push-rearms | unarmed-major/content-push-rearms | a content commit since the marker | unit |
| ci-red-rerun-wake-dispatch | ci-red-rounds-two-channels/ci-red-rerun-wake-dispatch | `ci-red`, same head, a rerun's new `startedAt` | `ci-red` unit |
| assembly-cr-debounced | assembly-cr-debounced | goal assembly PR, CHANGES_REQUESTED, `state-fp:assembly-cr` marker equal | a `DEBOUNCED` report line, no `goal-checkpoint` unit |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-DEBOUNCE.md"

</details>

### SCAN-CLAUSE-PHANTOM

A [phantom](glossary.md#phantom) label is reconciled by the scan itself, because the stale label
holds every sibling through the footprint intersection: an `agent/in-progress` issue with no
Running worker pod (the per-issue liveness probe, #2305) and no open PR referencing it (the one
strong-link predicate, #2562) emits `c4c5-redispatch`; once that has persisted past
`C4C5_PERSIST_S` (900 s) with no merged PR mentioning it, the scan puts `agent/queued` back,
removes `agent/in-progress` and comments the audit (homelab#155, IL-T16). The same shape
reconciles `agent/review` (IL-T27) and a closed issue's stale `agent/blocked`/`agent/review` →
`agent/done` once a merged PR mentions it and the label has persisted past `C4C5_PERSIST_S` (`done-phantom-belt`). A worker's `AGENT_INFEASIBLE:` line — first characters of a
comment, never a quote — parks the issue `agent/blocked` and writes a park comment (IL-T26). Any unreadable probe but the read of an issue's comments (the World line says what that one does) skips the
clause instead of waking.

A **goal child** (`Base: goal/**`) is not reconciled that way, because "no open PR" cannot tell
abandoned work from work merged into the goal branch by a PR that did not cite it (the closing
keyword is inert off the default branch — circles#36). It is held, with one `undecidable` report
line and a `strike-held` class row, unless it is decidable:
(a) its newest `AGENT_STRIKE:`/`AGENT_REPORT:` comment names a `Resumable branch pushed:` branch —
`c4c5-redispatch` resuming that branch (FU-199); an `AGENT_REPORT:` without one stays held; or
(b) it has **no terminal comment at all**, or its newest terminal comment is an `AGENT_STRIKE:` that names no resumable branch (⚖ a strike is a wall the ride hit, not a stop it chose, so the merge evidence decides it as it decides a child with no terminal comment; the alternative holds it, as the old member did until pull request #4325), no non-terminal worker pod, has been untouched past
`C4C5_PERSIST_S`, and the merged PRs into its own `Base:` (read for that base, up to 100 — a full
page holds) carry none of: a head `fix/issue-<n>-*`, a strong link, a bare `#<n>` mention. It is
then abandoned: `c4c5-redispatch` resuming the origin `fix/issue-<n>-*` branch with the most
commits ahead of the base, or a plain `c4c5-redispatch` when none is ahead. ⚖ The issue's own
head merged into the base holds, with a line naming that PR: it is finished work whose link is
missing, and re-riding it would put a duplicate armed PR on a protected goal branch; every other
merged PR into the base is a sibling's and says nothing about this issue. An unreadable merged-PR,
branch or compare read holds with a `PROBE_FAILED` line; that line, and the line naming the issue's own merged head, come before the `undecidable` line.

The clause's entry is `python -m scan_island.scan.clauses.c4c5_redispatch <owner/repo> --facts <file>`, the facts file as [SCAN-HOLD-TRANSIENT](#scan-hold-transient) writes it. It decides each abandoned issue, in number order, and prints one line per issue on standard output; every other issue gets no line. An issue is abandoned when it carries `agent/in-progress` and neither `agent/error` nor `agent/blocked`, its number is in neither `live_workers` nor `session_pods` of the facts file, and no pull request of the open list strongly links it — the pull request's body holds `implements`, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` or `resolved` (any letter case, not directly after a letter), then spaces or tabs, then `#<n>` with no digit after it, or a line of the body starts, after any leading spaces or tabs, with `issue:` (any letter case), then any spaces or tabs, then `#<n>` with no digit after it ([SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership) states the link with its pins, and gives such an issue to `c4c5-redispatch`). ⚖ The entry reads each abandoned issue once through the island's one body reader (`gh api repos/<owner/repo>/issues/<n>`), for the block's keys and `parent_issue_url`, as the queued clause reads a queued issue; the alternative, the old member's, takes the block from the open issue list's `body`, makes no issue read and never carries a parent. The line is `unit <unit> <base>`. `<unit>` is the [unit](glossary.md#unit) string `c4c5-redispatch|<repo>|issue-<n>|<class>`, with `|<parent>` after it when `parent_issue_url` is not `null`: `<repo>` is the name after the `/` of `<owner/repo>`; `<class>` is the block's `Class:` value, without one the name after `task/` of the first `task/*` label on the issue's entry in the open issue list, with neither `fix`; `<parent>` is the number that ends `parent_issue_url`. `<base>` is the block's `Base:` value, `-` when it has none. ⚖ A block the parser refuses ([SCAN-GH-ONE-BLOCK](github-grammar.md#scan-gh-one-block)) — a block that repeats a key among them — gets no unit: in the unit's place the entry prints `report c4c5-block-malformed <owner/repo>#<n>`; the alternative is the queued clause's `hold fail-closed body-block-malformed` line, and a [hold](glossary.md#hold) is a queued unit, which an `agent/in-progress` issue is not. The entry writes nothing.

⚖ An abandoned goal child — its block's `Base:` value starts with `goal/` and names a branch after it — gets no unit from the entry. In the unit's place the entry prints `report c4c5-undecidable <owner/repo>#<n>`, for every goal child, the decidable ones included: the reads that decide one (above: its comments, the merged pull requests into its base, its origin branches) are not built (🚧 WIP → #3448). The alternative, a plain unit, re-rides work that may be merged into the goal branch. ⚖ It is a `report` line on standard output, as the footprint hold's `report footprint-released` is ([SCAN-HOLD-TRANSIENT](#scan-hold-transient)); the alternative is a `hold` line, and a [hold](glossary.md#hold) is a queued unit. Not built either, no row (🚧 WIP → #3448): the reconcile after `C4C5_PERSIST_S` with its audit comment — so the entry prints an abandoned issue's unit on every pass, however long the label has stood; the `AGENT_INFEASIBLE:` park; the `agent/review` and closed-issue reconciles; the `strike-held` class row. An issue read that fails, or that answers without `parent_issue_url` (unverified, no row), prints no line for that issue on standard output and one line starting `UNREADABLE: <owner/repo>#<n> ` on standard error (the `<owner/repo>#<n> ` after `UNREADABLE: `: unverified, no row); every other issue's line prints as usual (unverified, no row: the rows hold one abandoned issue — 🚧 WIP → #3448), and the exit is 4 at the end. A facts file that cannot be read, or that lacks one of its two lists, and an open issue list or open pull request list that cannot be read, stop the entry before any line: nothing on standard output, one line starting `UNREADABLE: ` on standard error, exit 4. Otherwise the exit is 0. Unverified, no row: `agent/error` on an in-progress issue; a strong-link word other than `implements` (the rows of [SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership) hold `fix`); a `Base:` value of `goal/` alone; a facts file that cannot be read, or one without `live_workers`; an open issue list that cannot be read; that the entry writes nothing; the number order of several lines.

**World:** `verdict` / `inert` (`c4c5-infeasible`), `done-phantom-belt`, the `c4c5-pod-liveness` cases (`both-issues`, `probe-fail`), the `c4c5-ambig-decidable` cases (`strike-resumable`, `strike-no-resumable`, `no-strike`, `goal-abandoned-branch`, `goal-own-head-merged`), recorded pod lists. A probe that cannot read
an issue's comments skips the park for that issue: nothing is written, one `PROBE_FAILED` report
line names it, and the issue keeps its ordinary `c4c5-redispatch` unit. No issue in the table `#### What does an abandoned in-progress issue become?` has an open PR referencing it, and none is a goal child. In the table `#### Is a goal child with no open PR decidable?` #329 has no non-terminal worker pod, a dated `#329 updated` lies more than `C4C5_PERSIST_S` before the pass, and a merged PR carries only the head and body text its cell quotes. The table `#### What does the clause's entry print for an in-progress issue?` runs on the recorded world `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)): a row's state is the recorded answer with the row's cells and the table's legend applied as value overrides, and the facts file is an input of the row, not something the world holds. The other two tables run in their replay worlds, on the old member (`agents/coordinator-scan.sh`): of what they state, the entry builds the unit of an abandoned issue and nothing else yet.

#### What does the clause's entry print for an in-progress issue?

Legend: every row runs `python -m scan_island.scan.clauses.c4c5_redispatch teststuffstash/homelab --facts <file>`. Every row is issue #3887. The row's state gives #3887's entry of the open issue list the row's `labels`; the recorded #3884 and #3886 carry `agent/blocked` in place of `agent/in-progress`, so no other open issue carries `agent/in-progress`. `block` and `parent_issue_url` are those of #3887's issue read. `live_workers` and `session_pods` are the facts file's lists: `empty` is a list with no number, a number is a list of that one issue, `absent` is a facts file without that key. In `open PR linking #3887`, `none` means no pull request of the open list strongly links #3887, as recorded; `one` means the open list holds one more pull request, a copy of a recorded one, whose body is `Implements #3887`; `trailer` means the same with the body `Issue: #3887`. `fault` is the read that fails, `none` when none does. `line?` is the one line standard output holds: `none` means standard output is empty and standard error holds no `UNREADABLE: ` line; `unreadable` means standard output is empty and standard error holds one line starting `UNREADABLE: `.

| description | world | labels | block | `parent_issue_url` | `live_workers` | `session_pods` | open PR linking #3887 | fault | line? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|
| abandoned | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | empty | none | none | `unit c4c5-redispatch\|homelab\|issue-3887\|build -` | 0 |
| base-kept | issue-board | `agent/in-progress` | `Class: build`, `Base: master` | `null` | empty | empty | none | none | `unit c4c5-redispatch\|homelab\|issue-3887\|build master` | 0 |
| ⚖ child-carries-parent | issue-board | `agent/in-progress` | `Class: build` | `https://api.github.com/repos/teststuffstash/homelab/issues/3879` | empty | empty | none | none | `unit c4c5-redispatch\|homelab\|issue-3887\|build\|3879 -` | 0 |
| class-from-label | issue-board | `agent/in-progress`, `task/build` | `Touches: a.md` | `null` | empty | empty | none | none | `unit c4c5-redispatch\|homelab\|issue-3887\|build -` | 0 |
| no-class | issue-board | `agent/in-progress` | `Touches: a.md` | `null` | empty | empty | none | none | `unit c4c5-redispatch\|homelab\|issue-3887\|fix -` | 0 |
| ⚖ goal-child-reported | issue-board | `agent/in-progress` | `Class: build`, `Base: goal/x` | `null` | empty | empty | none | none | `report c4c5-undecidable teststuffstash/homelab#3887` | 0 |
| live-worker | issue-board | `agent/in-progress` | `Class: build` | `null` | 3887 | empty | none | none | none | 0 |
| session-pod | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | 3887 | none | none | none | 0 |
| open-pr-links | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | empty | one | none | none | 0 |
| ⚖ open-pr-trailer | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | empty | trailer | none | none | 0 |
| blocked-label | issue-board | `agent/in-progress`, `agent/blocked` | `Class: build` | `null` | empty | empty | none | none | none | 0 |
| ⚖ block-refused | issue-board | `agent/in-progress` | `Touches: a.md`, `Touches: a.md` (the key twice) | `null` | empty | empty | none | none | `report c4c5-block-malformed teststuffstash/homelab#3887` | 0 |
| ⚖ issue-read-fails | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | empty | none | the issue read fails | unreadable | 4 |
| pr-list-unreadable | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | empty | none | the open pull request list read fails | unreadable | 4 |
| facts-unreadable | issue-board | `agent/in-progress` | `Class: build` | `null` | empty | absent | none | none | unreadable | 4 |

#### What does an abandoned in-progress issue become?

| description | world | condition | expect? |
|---|---|---|---|
| both-issues | c4c5-pod-liveness/both-issues | two in-progress issues, one with a live pod | only the pod-less one redispatched |
| probe-fail | c4c5-pod-liveness/probe-fail | the pod read fails (`STUB_KUBECTL=fail`) | clause skipped |
| parks | verdict | `AGENT_INFEASIBLE: <path>` as a comment's first line | `agent/blocked` + park comment |
| quoted-inert | inert | the same text quoted mid-body | no park |
| probe-fail | inert | #66 is in-progress with no pod and no PR; the read of its comments fails (`STUB_GH=fail`) | no write; a `PROBE_FAILED` report line, #66 keeps its `c4c5-redispatch` unit |
| done-phantom-belt | done-phantom-belt | closed issue, stale `agent/review`, merged PR mentions it, persisted | `agent/done` |

#### Is a goal child with no open PR decidable?

| description | world | terminal comment | #329 updated | merged PRs into the base | origin `fix/issue-329-*` branches | expect? |
|---|---|---|---|---|---|---|
| strike-resumable | c4c5-ambig-decidable/strike-resumable | `AGENT_STRIKE:` + `Resumable branch pushed: fix/issue-329-loop` | 2026-09-01 | not read | not read | `c4c5-redispatch` with work-branch `fix/issue-329-loop` |
| ⚖ strike-no-resumable | c4c5-ambig-decidable/strike-no-resumable | `AGENT_STRIKE:`, no resumable line | 2026-09-01 | none | none | plain `c4c5-redispatch`, no work-branch |
| strike-no-resumable-recent | c4c5-ambig-decidable/strike-no-resumable | `AGENT_STRIKE:`, no resumable line | inside the 900 s guard | not read | not read | held: `undecidable` line, `strike-held` row |
| report-no-resumable | c4c5-ambig-decidable/strike-no-resumable | `AGENT_REPORT:`, no resumable line | 2026-09-01 | not read | not read | held: `undecidable` line, `strike-held` row |
| ⚖ no-strike | c4c5-ambig-decidable/no-strike | none | 2026-09-01 | none | none | plain `c4c5-redispatch`, no work-branch |
| goal-abandoned-branch | c4c5-ambig-decidable/goal-abandoned-branch | none | 2026-09-01 | #341 (`fix/issue-327-seam`, `Implements #327`), #340 (`fix/issue-328-probe`) | `fix/issue-329-x`, 1 ahead | `c4c5-redispatch` with work-branch `fix/issue-329-x` |
| ⚖ goal-own-head-merged | c4c5-ambig-decidable/goal-own-head-merged | none | 2026-09-01 | #342 from `fix/issue-329-loop`, body not citing #329 | not read | held: a line naming #342, then `undecidable` |
| goal-merged-probe-fail | c4c5-ambig-decidable/no-strike | none | 2026-09-01 | the read fails | not read | held: `PROBE_FAILED` line, then `undecidable` |
| goal-refs-probe-fail | c4c5-ambig-decidable/no-strike | none | 2026-09-01 | none | the read fails | held: `PROBE_FAILED` line, then `undecidable` |
| goal-child-recent | c4c5-ambig-decidable/no-strike | none | inside the 900 s guard | not read | not read | held: `undecidable` line, `strike-held` row |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-PHANTOM.md"

</details>

### SCAN-CLAUSE-FLEET

One fleet fault is one latch, not N parks (brief §One fleet fault): the scan counts
`AGENT_STRIKE` `error_class` lines across issues in a 24 h window; the same class on ≥ 2 issues
attributed to neither a provider nor a model is the "us" case and latches `agent/error` with a
fleet-fault marker (IL-T30), while a class attributed to a cell (a provider latched, a model
nominated) writes no label. A serving class whose strikes all sit on one (model, provider) pair that the router reports cooled is the provider's (provider-latch); one whose strikes sit on one model across providers nominates the model (model-nomination); one spread over distinct models and providers is attributed to neither. A latched issue unlatches only when the marker's cause is closed and
the PR's CI is green (an issue with no PR: cause closed and the open-PR list read); an unreadable
cause, PR or list holds the label (rule #6). On the latch side, a strike whose class is not a
serving class (`unknown`) is attributed to neither a provider nor a model, so it counts as "us";
an unreadable `/router-status` (its `curl` exits non-zero, e.g. `CURL_RC=1`) writes no label, files nothing and reports one `⛔` line (rule #6 —
never fail into a write); and the `agent/error` label write and the fleet-fault marker ride REST, so a drained GraphQL quota
does not stop it (`gh_label_add`). The `ci-red` clause holds instead of dispatching when
master shows the same failing step on several PRs (`ci-red-fleet-hold`).

⚑ gap: the attribution reads the old proxy's `GET /router-status` (`ROUTER_STATUS_URL`,
`coordinator-scan.sh:88`; `pair_cooldowns`, `serving_classes`, `generations_24h`). In the redrawn
contract the attribution is the gateway's — the strike store behind
[`POST /sessions/{id}/outcome`](../../../gateway/specs/endpoints/sessions.md#gw-sessions-outcome)
— unverified — expected to replace the `/router-status` read one-for-one.

**World:** the `fleet-reader-rekey` strike populations; every strike a row lists lies inside the 24 h window. The rows of `#### When does a fleet latch release?` run in the per-case worlds `fleet-fault-unlatch-cause-closed-green`, `fleet-fault-unlatch-cause-open`, `fleet-fault-unlatch-no-marker`, `fleet-fault-unlatch-probe-fail` and `fleet-fault-unlatch-issue-no-pr-list-unreadable`: the issue's `agent/error` label, its fleet-fault marker and the cause's state are as the row's cell states them.

#### Whose fault is this strike pattern?

| description | world | strikes | ROUTER_STATUS / env | expect? |
|---|---|---|---|---|
| provider-latch | pair | a serving class (`timeout`): 2 strikes on 2 issues, both on one (model, provider) pair | the pair cooled in the router | provider-latch (no label) |
| model-nomination | across | a serving class (`timeout`): 2 strikes on 2 issues, one model on two providers | readable, no pair cooled | model-nomination (no label) |
| us-case-labels | spread | a serving class (`timeout`): 4 strikes on 4 issues, four distinct models on four distinct providers | readable, no pair cooled | `agent/error` + fleet-fault marker |
| us-case-unknown | unknown | class `unknown`, not a serving class: 2 strikes on 2 issues, two distinct models on two distinct providers | readable, no pair cooled | `agent/error` + fleet-fault marker, on a non-serving class (`unknown`) |
| router-unreadable | pair | a serving class (`timeout`): 2 strikes on 2 issues, both on one (model, provider) pair | `CURL_RC=1` | no label, no marker; one `⛔` report line |
| us-case-labels-graphql-drained | spread | a serving class (`timeout`): 4 strikes on 4 issues, four distinct models on four distinct providers | readable, no pair cooled; `STUB_GH_GRAPHQL=drained` | `agent/error` + fleet-fault marker, written over REST |

#### When does a fleet latch release?

| description | world | marker · cause · CI | expect? |
|---|---|---|---|
| fleet-fault-unlatch-cause-closed-green | fleet-fault-unlatch-cause-closed-green | marker · closed · green | `agent/error` removed |
| fleet-fault-unlatch-cause-open | fleet-fault-unlatch-cause-open | marker · open · — | held |
| fleet-fault-unlatch-no-marker | fleet-fault-unlatch-no-marker | none | held (human-first) |
| fleet-fault-unlatch-probe-fail | fleet-fault-unlatch-probe-fail | marker · cause unread · PR view unreadable | held |
| fleet-fault-unlatch-issue-no-pr-list-unreadable | fleet-fault-unlatch-issue-no-pr-list-unreadable | marker · closed · PR list unreadable | held, no write |

Legend: `held` means `agent/error` stays and nothing is written; `held, no write` means the same, the second half said in the cell; `(human-first)` marks the row with no fleet-fault marker — the latch did not set that label, so a human clears it.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-FLEET.md"

</details>

### SCAN-CLAUSE-GOAL

The goal lane: an `agent/queued` Goal emits `goal-decompose` (the session authors its children;
`Base:` is mandatory on a Goal, brief §Goal decompose); an open Goal whose tree holds an
undispositioned member, or whose members are all closed, emits `goal-checkpoint` — bare members
are counted, never queued (ADR-122 (1)), `deferred` members are excluded and `adopted` ones counted
(ADR-122 (4)).

The "child set is complete pre-launch" reason is held while the Goal's assembly pull request is
open and carries the (b) marker for its own number. The assembly pull request of Goal `<g>` is an
open pull request whose head is a `goal/**` branch and whose body carries the line-anchored
trailer `Assembly-for: #<g>`. The marker is a comment on that pull request whose first characters
are `` 🤖 `state-fp:goal-checkpoint-b:<hash>` ``, `<hash>` being the first 12 hex characters of the
SHA-256 of `pr=<number>`. Nothing that happens on the pull request releases the hold: it ends when
the pull request closes or another one replaces it. A marker of another clause on the pull request
(`state-fp:assembly-cr:`) is not the (b) marker and neither holds nor releases (b). The marker is written at dispatch, never at
evaluation, so a Goal that lost its lane is still eligible on the next wake. A `goal-checkpoint` dispatch whose (b) reason is already held — the marker for the open assembly pull request is already on it — issues no marker write, because the marker is written only when (b) is the reason that releases the unit. A refused marker
write is one warning and the dispatch goes on. The marker read follows every page of the pull request's
comments, so a marker past the hundredth comment still holds; there is no comment-count bound. A marker read that fails leaves the reason eligible
with one warning ⚖; this is an exception to "an unreadable probe never becomes a write" below. An open-list read that fails gives no
decision: exit 4, nothing written.

A checkpoint is due for any of three reasons, and the unit names them in the order below, joined by ` + ` (`findings <k> undispositioned`, `child-set complete pre-launch`, `members <k> undispositioned`): the
[findings store](../../../docs/glossary.md) holds at least `GOAL_CHECKPOINT_N` (default 5) undispositioned findings (fewer wake nothing) (total minus
dispositioned, e.g. `findings 5 undispositioned` for 6 total / 1 dispositioned); the child set
is complete pre-launch; a member is undispositioned. The child set is complete pre-launch when the
Goal has no `goal/post-launch` label, at least one member is closed, and no counted member is open. The `post-launch:` bucket is neither counted nor undispositioned.
A counted member is one ruled `adopted`, or one carrying an `agent/*` state label and not ruled
`deferred`. An open member that is unruled and unlabelled is undispositioned: it wakes the checkpoint
and is not counted, so it does not stop the set being complete. When the disposition read fails,
every open member (except the `post-launch:` bucket) is counted. Dispositions are read from the store comment
on the Goal; when that read fails the undispositioned-member wake is held this pass, with one
warning (an unreadable probe never becomes a write). An `adopted` member that is open and carries
no `agent/*` state label is counted but has no waker of its own, so one orphan line names it
(visibility only, nothing written). A queued Goal with no `Base:` line is refused (no decompose
unit) and the refusal names both legal values, `Base: master` and `Base: goal/<branch>`. A merged
PR's issue is closed out by `merged-closeout` (C6, keyed on the pre-merge
lifecycle label, #2808). At dispatch, `merged-closeout`, `goal-checkpoint`, `arbitrate` and
`changes-requested` units carry a **harvest disposition**: the Goal ancestor
(`goal_resolve_ancestor`, `goal-budget.sh`, which reports `walked <k> hop(s) up to goal #<g>`, `<k>` counting parent links from the item's parent to the Goal), its `post-launch:` bucket (created and linked by the
scan when missing, its body written through the parser), and `harvest=store|inert` — findings
from an open Goal append to the [findings store](../../../docs/glossary.md), from a dead one land
inert (ADR-102, ADR-106 (3); the `harvest-disposition` block, :7061). A unit whose item has no Goal ancestor resolves no Goal and carries none of the three fields. ⚖ The goal clauses defer
rather than take the Go rail ([SCAN-DISPATCH-ADMISSION](dispatch.md#scan-dispatch-admission)).

**World:** `open-pre` (an open Goal without the `goal/post-launch` label; its tree is two closed members and the `post-launch:` bucket), `terminal` (`goal`); `homelab-278-tree` (Goal #278 and its `post-launch:` bucket #295), `circles-constructed-parents` (`goal-ancestor`); `circles-29-tree`, `deep-sprout` (a sprout several levels below circles Goal #29), `master-inert` (`harvest`); [`goal-checkpoint`](worlds/README.md#recorded-worlds-worldsname--here) (the trigger (b) table).
Every row of the (b) table starts from Goal #3118 with its pre-launch child set complete (a case
input); `A` is the derived open element for pull request #3270, `B` a second derived element with
another number.

#### Does the Goal's tree wake its checkpoint?

| description | world | members | findings store | queued | expect? |
|---|---|---|---|---|---|
| ⚖ bare-members-inert | open-pre | the world's tree (two closed members, the `post-launch:` bucket) plus three bare members, none open in the issue list | 6 total, 1 dispositioned | — | `goal-checkpoint` emitted: yes — the same reason as the world without the members (`checkpoint-due` template: `findings 5 undispositioned + child-set complete pre-launch`); the members add nothing to it and none is queued |
| ⚖ undispositioned-wakes | open-pre | the world's tree (two closed members, the `post-launch:` bucket) plus one open member, undispositioned | 6 total, 6 dispositioned | — | `goal-checkpoint` emitted: yes — reasons `child-set complete pre-launch` + `members 1 undispositioned` |
| ⚖ deferred-excluded | open-pre | the world's tree (two closed members, the `post-launch:` bucket) plus one open member, `deferred` | 6 total, 6 dispositioned | — | `goal-checkpoint` emitted: yes — child set complete, no undispositioned-member text |
| ⚖ adopted-open-unlabelled | open-pre | the world's tree (two closed members, the `post-launch:` bucket) plus one open member, `adopted`, no `agent/*` label | 6 total, 6 dispositioned | — | `goal-checkpoint` emitted: no — the member is counted open; one orphan line names it |
| ⚖ dispositions-unreadable | open-pre | the world's tree (two closed members, the `post-launch:` bucket) plus one open member, the disposition read fails | 6 total, 6 dispositioned | — | `goal-checkpoint` emitted: no — the undispositioned wake is held this pass, one warning |
| ⚖ base-required | open-pre | (the world's tree) | 6 total, 1 dispositioned | a second Goal `agent/queued`, no `Base:` line | `goal-decompose` refused: no decompose unit, the refusal names `Base: master` and `Base: goal/<branch>` |

#### Does trigger (b) fire while an assembly pull request is open?

`(b) this wake?` — what `evaluate` prints; the case compares the whole line.
`(b) next wake?` — what `evaluate` prints on the following wake, which reads the world plus the writes this wake issued, with no `fault`.
`since the marker` — what happened on the pull request after the marker was written; `—` where nothing did.
`fault` — the read or write that fails in this wake; `—` where none does. `(b) markers on it` is `—` where no assembly pull request is open. `lane winner` — the unit the wake's one dispatch goes to in the Goal's lane: `this Goal` means `dispatch` runs for this Goal's `goal-checkpoint` unit in this wake; `another unit` means the Goal lost its lane, no `dispatch` runs for it and the wake issues no (b) marker write.

| literal | stdout, one line | stderr | exit |
|---|---|---|---|
| fires-no-pr | `goal-checkpoint-b <g> fires: no open assembly PR` | — | 0 |
| fires-unmarked | `goal-checkpoint-b <g> fires: pr=<n> carries no marker for pr=<n>` | — | 0 |
| fires-unreadable | `goal-checkpoint-b <g> fires: pr=<n> marker read failed` | one warning line | 0 |
| held | `goal-checkpoint-b <g> HELD: pr=<n>` | — | 0 |
| no-decision | nothing | one warning line | 4 |

`marker write?` — the writes of the (b) marker issued in the wake, `evaluate` and `dispatch` together; the same wake's `state-fp:assembly-cr:` write belongs to SCAN-CLAUSE-DEBOUNCE and is not counted here:

| literal | (b) marker writes issued |
|---|---|
| none | none |
| on A / on B | exactly one, by `dispatch`, on that pull request; its body's first characters are the marker for that pull request's number; answered 201 |
| refused | exactly one, by `dispatch`, answered 403; one warning line; `dispatch` exits 0 |

The table below is generated from [`models/scan-clause-goal-b.yaml`](models/scan-clause-goal-b.yaml); an edit is made in the model.

<!-- generated from specs/models/scan-clause-goal-b.yaml by scripts/render_model.py — edit the model, not this table -->

| description | world | open assembly PR | (b) markers on it | since the marker | fault | lane winner | (b) this wake? | marker write? | (b) next wake? |
|---|---|---|---|---|---|---|---|---|---|
| child-set-complete | goal-checkpoint | none | — | — | — | this Goal | fires-no-pr | none | fires-no-pr |
| lane-lost-stays-eligible ⚖ | goal-checkpoint | A | none | — | — | another unit | fires-unmarked | none | fires-unmarked |
| selected-marks ⚖ | goal-checkpoint | A | none | — | — | this Goal | fires-unmarked | on A | held |
| goal-checkpoint-b-held | goal-checkpoint | A | the marker for A | — | — | this Goal | held | none | held |
| old-fold-markers-not-identity ⚖ | goal-checkpoint | A | the ten recorded on #3270, none of them the marker for A | — | — | this Goal | fires-unmarked | on A | held |
| marker-write-refused ⚖ | goal-checkpoint | A | none | — | the comment write answers 403 | this Goal | fires-unmarked | refused | fires-unmarked |
| marker-read-fails ⚖ | goal-checkpoint | A | the marker for A | — | the read of A's comments fails | another unit | fires-unreadable | none | held |
| pr-list-unreadable ⚖ | goal-checkpoint | A | none | — | the open-list read fails | this Goal | no-decision | none | fires-unmarked |
| goal-checkpoint-b-replaced-releases | goal-checkpoint | B (A is closed: not in the open list) | none on B; the marker for A stays on A | — | — | this Goal | fires-unmarked | on B | held |
| quoted-marker-is-inert ⚖ | goal-checkpoint | A | the marker for A, quoted (each line starts `> `) | — | — | this Goal | fires-unmarked | on A | held |
| head-not-goal-branch-is-no-assembly-pr ⚖ | goal-checkpoint | A, its head branch is not a `goal/**` branch | none | — | — | this Goal | fires-no-pr | none | fires-no-pr |
| goal-checkpoint-b-verdict-held ⚖ | goal-checkpoint | A | the marker for A | the reviewer bot's APPROVED, newer than the marker | — | another unit | held | none | held |
| goal-checkpoint-b-content-push-held ⚖ | goal-checkpoint | A | the marker for A | a new head commit id and a second, non-merge commit | — | another unit | held | none | held |
| goal-checkpoint-b-check-flip-held ⚖ | goal-checkpoint | A | the marker for A | `ci` settled on FAILURE | — | another unit | held | none | held |
| goal-checkpoint-b-inflight-check-held ⚖ | goal-checkpoint | A | the marker for A | a new head commit id, `ci` with no conclusion yet | — | another unit | held | none | held |
| goal-checkpoint-b-red-rerun-held ⚖ | goal-checkpoint | A | the marker for A | `ci` re-run after FAILURE, no conclusion yet | — | another unit | held | none | held |
| goal-checkpoint-b-c-armed | goal-checkpoint | A | the marker for A | one open member of the Goal is undispositioned | — | this Goal | held | none | held |
| assembly-cr-wake-b-silent ⚖ | goal-checkpoint | A | the marker for A, and the three `state-fp:assembly-cr:` markers recorded on #3270 | CHANGES_REQUESTED on A | — | this Goal | held | none | held |

<!-- end generated: specs/models/scan-clause-goal-b.yaml -->

`child-set-complete`, `goal-checkpoint-b-held` and `goal-checkpoint-b-replaced-releases` are row
ids of the replay family `goal`, kept verbatim so the replay comparison finds them. The other rows
are new. The marker for A is `92c59fe63be7` (`printf 'pr=3270' | sha256sum | cut -c1-12`); none of
the ten markers recorded on #3270 carries it. #3270 also carries three recorded `state-fp:assembly-cr:` markers.

#### Which Goal does a merged PR's finding belong to?

| description | world | lineage | expect? |
|---|---|---|---|
| goal-open-funded | circles-29-tree | open Goal, budget left | the resolved Goal is #29 (open, budget left), `harvest=store` |
| goal-closed | circles-29-tree | closed Goal | the resolved Goal is #29 (closed), `harvest=inert` |
| ⚖ deep-sprout | deep-sprout | several levels below the Goal, which is closed | the resolved Goal is #29, `harvest=inert` (that Goal is closed) |
| ⚖ master-inert | master-inert | no Goal ancestor | no Goal resolved; the unit carries no `goal=`, `bucket=` or `harvest=` field (master-lane harvest, inert by breaker #1) |
| ⚖ bucket-child | homelab-278-tree | under the `post-launch:` bucket | the resolved Goal is #278, the bucket's parent (one hop above the bucket #295; `walked 1 hop(s) up to goal #278`) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-CLAUSE-GOAL.md"

</details>

## The walk

### SCAN-LANE-WALK

The units are walked **once per (repo, base) lane** ([lane](../../../docs/glossary.md), ADR-125
(3)) and at most one unit per lane dispatches per pass. A unit's base is the issue's `Base:` (or
the PR's `baseRefName`), recorded verbatim at emission, defaulting to the repo's default branch,
then `master`; a `Base:` with internal whitespace is prose and folds into the default lane
(`unit_lane_record`, :363). Lanes are ordered by repo emission, then by their oldest item number
(unverified — the island's walk takes one repo per pass, so only the second half applies; ⚖ a
lane's oldest item number is the lowest item number among its units — the alternative is the
items' creation time).
Within a lane the clause priority is fixed — `c4c5-redispatch`, `arbitrate`, `changes-requested`,
`merge-conflict`, `unarmed-major`, `infra-enrich`, `ci-red`, `merged-closeout`, `goal-checkpoint`,
`goal-decompose`, `queued-dispatch` — recovery first, then merge-path exceptions, then closing
loops, and only then new work (`coordinator-scan.sh:6844`). Of two units of one clause in a lane,
the one emitted first is taken. [Aging](glossary.md#aging): a `goal-decompose` /
`queued-dispatch` unit that has lost `SCAN_AGING_N` (3) lane dispatches since its newest
`agent/queued` label event jumps the walk once; the loss count is the `agent-event` markers on the
lane siblings' `agent-summary` comments, read-only — every `agent-event` line, whatever its kind,
newer than the unit's newest `agent/queued` label event; counted only when the lane holds a unit
above `goal-decompose`, since with nothing above it the candidate wins anyway. An unreadable probe never ages: when the
unit's `agent/queued` label event cannot be read, the scan reports one ``aging: <unit> — no readable `agent/queued` labeled event; ordinary
walk this pass`` line and walks the lane in clause order. The
subscription probe before each spawn after the first is the fleet ceiling: when it fails, the
remaining lanes are not walked this pass (⚑ gap — [SCAN-DISPATCH-ADMISSION](dispatch.md#scan-dispatch-admission)).
The island's walk makes no such probe: every lane is walked.

One pass is `python -m scan_island.scan.run <owner/repo> --default-branch <name> --facts <file>`, the facts file as [SCAN-HOLD-TRANSIENT](#scan-hold-transient) writes it. It runs, each as its own process: the ownership entry (`python -m scan_island.scan`, [SCAN-CLAUSE-OWNERSHIP](#scan-clause-ownership)), whose lines it does not print; the `c4c5-redispatch` clause's entry ([SCAN-CLAUSE-PHANTOM](#scan-clause-phantom)); the `changes-requested` clause's entry (`python -m scan_island.scan.prs.changes_requested <owner/repo> --facts <file>`, [SCAN-CLAUSE-PR](#scan-clause-pr)); the `merge-conflict` clause's entry (`python -m scan_island.scan.prs.merge_conflict <owner/repo> --facts <file>`, [SCAN-CLAUSE-PR](#scan-clause-pr)), each given the pass's own facts file; the queued clause ([SCAN-CLAUSE-QUEUED](#scan-clause-queued)) — none of the five reads its standard input; the structural hold ([SCAN-HOLD-STRUCTURAL](#scan-hold-structural)), before every transient hold as that section says, called with `<owner/repo>` alone and fed the lines the `c4c5-redispatch` entry printed, then the lines the `changes-requested` entry printed, then the lines the `merge-conflict` entry printed, then the lines the queued clause printed; the footprint hold, the WIP ceiling, the item-session hold and the per-base PR cap, in that order (the old member's, `coordinator-scan.sh:3160-3205`), each fed the standard output of the stage before it; then the walk, fed one line `<clause> <item> <base>` per `unit` line the per-base PR cap printed, `<item>` the third `|` field of the unit: `issue-<n>`, or `pr-<n>` for a `changes-requested` or a `merge-conflict` unit. ⚖ The recovery clause's lines go through the hold stages, ahead of the queued clause's, and every hold stage prints them unchanged: a hold tests a `queued-dispatch` unit only (in-flight recovery is exempt from the transient holds, [SCAN-HOLD-TRANSIENT](#scan-hold-transient)), so an abandoned issue is redispatched while the WIP ceiling or the per-base PR cap holds new work. The alternative joins the recovery lines to the per-base PR cap's output: it prints a goal child's `report` line after the hold lines, and makes the pass, not the stages, the place where the exemption lives. ⚖ The `changes-requested` entry's lines go the same way, after the recovery clause's and ahead of the queued clause's, and every hold stage prints them unchanged, its `unit` line and its six `report` lines alike: a fix round answers a review of work already in flight, so a worker pull request with CHANGES_REQUESTED gets its fix round while the WIP ceiling or the per-base PR cap holds new work. The alternative is the old member's: it holds the `changes-requested` unit while the repository is at its WIP ceiling (`coordinator-scan.sh:4371`). No hold stage tests a `changes-requested` unit: while a worker is live or an item session is in flight for the pull request's source issue, or that issue is open and blocked, or the pull request carries an unresolved `blocked-on:` marker, the entry itself prints a `report` line in the unit's place ([SCAN-CLAUSE-PR](#scan-clause-pr)), and the WIP-ceiling hold is not built (🚧 WIP → #3448). The entry's `report changes-requested-blocked`, `report changes-requested-rereview-pending`, `report changes-requested-worker-live`, `report changes-requested-session-in-flight`, `report changes-requested-source-blocked` and `report changes-requested-blocked-on` lines are printed with the lines that are not `unit` lines. ⚖ The `merge-conflict` entry's lines go the same way, after the `changes-requested` entry's and ahead of the queued clause's — the walk's clause order — and every hold stage prints them unchanged, its `unit` line and its eight `report` lines alike: resolving a conflict is work on a pull request already in flight, so a worker pull request in conflict gets its ride while the WIP ceiling or the per-base PR cap holds new work. The alternative holds a `merge-conflict` unit at the WIP ceiling and the per-base PR cap as it holds a queued issue. The old member has neither hold for it; it holds a `merge-conflict` unit while a worker is live for the pull request's source issue (`coordinator-scan.sh:4529-4535`), while that issue is blocked (`:4537-4542`), while the pull request carries an unresolved `blocked-on:` marker (`:4544-4551`) and while its state fingerprint is unchanged (`:4553-4557`). No hold stage tests a `merge-conflict` unit: while a worker is live or an item session is in flight for the pull request's source issue, or that issue is open and blocked, or the pull request carries an unresolved `blocked-on:` marker, or its state fingerprint is the one its newest `state-fp:merge-conflict:` marker records, the entry itself prints a `report` line in the unit's place ([SCAN-CLAUSE-PR](#scan-clause-pr)). The entry's `report merge-conflict-blocked`, `report merge-conflict-seat-authored`, `report merge-conflict-null-author`, `report merge-conflict-worker-live`, `report merge-conflict-session-in-flight`, `report merge-conflict-source-blocked`, `report merge-conflict-blocked-on` and `report merge-conflict-debounced` lines are printed with the lines that are not `unit` lines. ⚖ Each stage is its own process and makes its own reads; the alternative, one snapshot shared in process, saves list reads and edits every entry. Standard output is every line the per-base PR cap printed that is not a `unit` line, in its order, then one `spawn <unit> <lane>` line per lane winner in the walk's order — `<unit>` the winner's unit string as its clause's entry printed it, `<lane>` the walk's lane (the default branch for `-`). ⚖ A spawn line carries the whole unit because the dispatch argv takes the class and the parent from it ([SCAN-DISPATCH-ITEM](dispatch.md#scan-dispatch-item)); the alternative prints the walk's own line. ⚖ A stage that exits other than 0 stops the pass: standard output is empty, the stage's standard error is passed on, and the exit is the stage's (4 for an unreadable read; 3 for an ownership conflict and 2 for a line the walk refuses — unverified, no row); the alternative dispatches from the issues that could be read, which a pass that never fails into a dispatch does not do ([SCAN-HOLD-STRUCTURAL](#scan-hold-structural), rule #6). A stage that meets an unreadable read prints one line starting `UNREADABLE: ` on its standard error and exits 4. An unreadable GUARDED or GOVERNANCE set is not such a read: the structural hold holds the issue and exits 0 ([SCAN-HOLD-STRUCTURAL](#scan-hold-structural)), and the pass prints that `hold` line and exits 0 — unverified, no row. ⚖ The structural hold exits 4 for every repository but `teststuffstash/homelab` (its section), so one pass runs for that repository only — unverified, no row; the alternative, a pass that skips the stage for another repository, dispatches without the test. Four clauses emit a unit into the pass, `c4c5-redispatch`, `changes-requested`, `merge-conflict` and the queued clause; no other does yet. ⚖ The `c4c5-redispatch` entry's `report c4c5-undecidable` and `report c4c5-block-malformed` lines are printed with the lines that are not `unit` lines; the alternative drops them, and a goal child the entry does not decide then leaves no line. ⚖ The pass redispatches an abandoned issue on every pass, inside the persistence window too and whether or not the footprint hold has released it, because the reconcile after `C4C5_PERSIST_S` is not built ([SCAN-CLAUSE-PHANTOM](#scan-clause-phantom)); inside the window its footprint still holds an overlapping queued issue. The alternative withholds the unit until the persistence has passed. Unverified, no row: a recovery unit and a queued unit in one lane through the pass (the row `recovery-first` of #### What does a pass dispatch? holds the order; the world records no events read for #3887, which the walk's aging read would make); a `report c4c5-block-malformed` line through the pass; a recovery unit that carries a parent, or a class other than `fix`; two abandoned issues in one pass; a recovery unit through the structural hold, the item-session hold and a per-base PR cap that is full on its own base (on the row `⚖ recovery-exempt` the WIP ceiling has already taken the queued unit's place, and the armed count is on `goal/x`, not on the recovery unit's lane); the order and the count of the two issue reads; a `changes-requested` unit in one lane with a recovery unit or with a queued unit (the walk's clause order decides, and a queued unit below it makes the walk's aging read, for which the world records no events read of #3887); two pull requests in the clause's scope in one pass; a last-edited read that fails in the pass; a `merge-conflict` unit in one lane with a recovery unit, with a `changes-requested` unit of another pull request or with a queued unit (the walk's clause order decides, and a queued unit below it makes the walk's aging read, for which the world records no events read of #3887); a line of the `changes-requested` entry and a line of the `merge-conflict` entry in one pass (it takes two pull requests, and the rows hold one); a last-edited read of the `merge-conflict` entry that fails in the pass; a `report merge-conflict-null-author` line through the pass; a `report changes-requested-source-blocked` or a `report merge-conflict-source-blocked` line through the pass (on every row of the three pass tables #3491's issue read is as `pr-board` records it, a closed issue); a `report changes-requested-session-in-flight` or a `report merge-conflict-session-in-flight` line through the pass; a `report changes-requested-blocked-on` or a `report merge-conflict-blocked-on` line through the pass, and a `report merge-conflict-debounced` line through the pass (on every row of the three pass tables #3557's comments read is as `pr-board` records it, an empty list). When every stage exits 0, each stage's standard error is passed on unchanged (the walk's `aging:` lines among it) — unverified, no row. It writes nothing — unverified, no row. Otherwise the exit is 0.

**World:** `issue-board`: the units are the row's own cells; `lost dispatches` is the count of sibling `agent-event` markers the row supplies to the comments read — an input of the row, not something the world holds. The table #### What does one pass print? is the exception: its units are what the `c4c5-redispatch` entry and the queued clause print on the row's state, the recorded answer with the row's cells and its legend applied as value overrides. ⚖ That table and the tables #### What does one pass print for a worker pull request with CHANGES_REQUESTED? and #### What does one pass print for a worker pull request in conflict? run on `issue-board` and `pr-board` together, one run serving both ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)): the reads of the `changes-requested` entry and of the `merge-conflict` entry — the open pull request list, which each of the two reads with the same call, and the commit and review probe, the last-edited read, the pull read and the comments read of #3557, and the issue read of #3491, its source issue — are `pr-board`'s, every other read is `issue-board`'s, and the two open pull request lists are two reads, each answered as its world recorded it. The alternative records the entry's reads into `issue-board`, where the two lists would be one recording; it needs a pull request of the worker App with CHANGES_REQUESTED open on the day of the recording, and `pr-board` already holds #3557's. Its facts file and the structural hold's two declaration files and `CODEOWNERS` are inputs of the row (the cells `live_workers`, `session_pods` and `live_worker_pods`, and the legend), not something the world holds.

#### What does a pass dispatch?

In `lost dispatches`, `—` means the lane holds nothing above the candidate and no aging read is made; a number is the count of `agent-event` lines the row supplies in one `agent-summary` comment of #3448, each newer than #3461's newest `agent/queued` label event, which the world's events read holds (2026-11-29T22:30:14Z). In `fault`, `—` means no read fails; a row whose events read fails supplies its lines all the same, and they are never read, because the events read fails first. In `aging reads`, `none` means the walk reads no events and no comments. In `report?`, `—` means the walk reports no `aging:` line. The walk never reads whether an item is an issue or a pull request.

| description | world | units, in input order (clause item → base) | lost dispatches | fault | aging reads | spawns? | report? |
|---|---|---|---|---|---|---|---|
| two-lanes | issue-board | `changes-requested` pr-3448 → master; `queued-dispatch` issue-3461 → `goal/x` | — | — | none | #3448, then #3461 | — |
| aged | issue-board | `changes-requested` pr-3448 → master; `goal-decompose` issue-3461 → master | 3 | — | #3461's events, #3448's comments | #3461 | — |
| not-yet | issue-board | `changes-requested` pr-3448 → master; `goal-decompose` issue-3461 → master | 2 | — | #3461's events, #3448's comments | #3448 | — |
| probe-unreadable | issue-board | `changes-requested` pr-3448 → master; `goal-decompose` issue-3461 → master | 3 | the events read for #3461 fails | #3461's events | #3448 | one `aging:` line for #3461 |
| one-per-lane | issue-board | `queued-dispatch` issue-3448 → master; `queued-dispatch` issue-3461 → master | — | — | none | #3448 | — |
| recovery-first | issue-board | `queued-dispatch` issue-3461 → master; `c4c5-redispatch` issue-3448 → master | 0 | — | #3461's events, #3448's comments | #3448 | — |
| base-with-whitespace ⚖ | issue-board | `queued-dispatch` issue-3448 → `goal/x and more` (default lane: master); `queued-dispatch` issue-3461 → master | — | — | none | #3448 | — |

`base-with-whitespace ⚖`: a base with internal whitespace is prose and folds into the default lane (the page's sentence), so both units are one lane and the first in input order wins; the alternative is to refuse the line.

#### What does one pass print?

Legend: every row runs `python -m scan_island.scan.run teststuffstash/homelab --default-branch master --facts <file>`. The row's state makes #3887 the only open issue carrying `agent/queued` — labels `agent/queued`, no parent, `issue_dependencies_summary.total_blocked_by` 0, and the block `Class: build`, `Base: goal/x`, `Touches: <#3887 Touches>` in its issue read and in the `body` of its open issue list entry — and #3448 the only open issue carrying `agent/in-progress`, labels `agent/in-progress` only, with no open pull request naming it; #3448's block is `Touches: <#3448 Touches>`, with `Base: <#3448 Base>` after it when that cell is not `none`, in its issue read and in the `body` of its open issue list entry, and its issue read's `parent_issue_url` is `null`. Pull request #3557 is as `pr-board` records it: its review decision is CHANGES_REQUESTED and its author `RasmusSoot`, not the worker App, and no other pull request `pr-board` records has that review decision; so on every row the `changes-requested` entry, which prints a line only for a pull request of the worker App (`WORKER_AUTHOR` is unset: the worker App is `app/homelab-agents-1234`), prints nothing. No pull request `pr-board` records carries the `merge-conflict` label, so on every row the `merge-conflict` entry, which prints a line only for a pull request that carries it, prints nothing either. No open pull request on `goal/x` is armed and `APPROVED` but the ones `armed on goal/x` counts. `#3448 Touches` is the `Touches:` value of its block; `#3448 Base` is the `Base:` value of its block, `none` a block without that key; `#3448 updated` is how long before the call its `updatedAt` lies. `live_workers`, `session_pods` and `live_worker_pods` are the facts file's keys; in the first two `empty` is an empty list and a number a list of that one issue, and `absent` is a file without that key. `REPO_MAX_WIP`, `REPO_PR_CAP` and `C4C5_PERSIST_S` are unset: the ceiling is 10, the cap 3, the persistence 900 s. The structural hold reads the GUARDED set `argocd/platform/arc-runners.yaml`, `agents/coordinator/reflexes-argo.yaml`, `agents/coordinator/sentinel-argo.yaml`, `argocd/platform/openrouter-operator.yaml` and the GOVERNANCE set `.agents/`, `scripts/node-maintenance.sh`, `policy/` from the two declaration files the row's state names, and a `CODEOWNERS` with no entry; on every row no path of #3887's footprint is operator-lane or overlaps the GOVERNANCE set. It holds #3887 when a path of the GUARDED set equals an entry of #3887's footprint (the `Touches` value split at each `,`, each entry trimmed) or lies under one as a directory, and prints `structural` in place of the `unit` line. #3448 is abandoned when it is in neither `live_workers` nor `session_pods`. For an abandoned #3448 the `c4c5-redispatch` entry prints one line: `unit c4c5-redispatch|homelab|issue-3448|fix -` — the class is `fix` because its block has no `Class:` and its labels no `task/*`, the base `-` because its block has no `Base:` — or, when `#3448 Base` is `goal/x`, the line `undecidable` in the unit's place; on the row whose `fault` is `#3448's issue read fails` it prints no line and exits 4; for a #3448 that is not abandoned it prints nothing. The queued clause prints one `unit` line, #3887's, on every row whose `session_pods` is not `absent` and whose `fault` is `none`. The structural hold is fed the `c4c5-redispatch` entry's line, then the queued clause's. Each hold stage prints every line it is fed that is not a `queued-dispatch` `unit` line — a `report` line, a hold line, the `c4c5-redispatch` `unit` line — unchanged and in order, and for the `queued-dispatch` `unit` line either that line or, when it holds the unit, its hold line in its place. The walk has one winner per lane: #3448's unit is alone in the lane `master` (the default branch, for the base `-`), #3887's alone in the lane `goal/x`, and the lane with the lower item number is printed first. The footprint hold holds #3887 when a path of one footprint equals a path of the other or lies under it as a directory, and #3448 is not released; #3448 is released (`released`) when it is in neither `live_workers` nor `session_pods` and `#3448 updated` exceeds the persistence. The footprint hold prints the `released` line when #3448 is released, before every other line it prints. The WIP ceiling holds when `live_worker_pods` (`live=`) is at least the ceiling; the item-session hold holds when `session_pods` lists 3887; the per-base PR cap holds when `armed on goal/x` is at least the cap. A facts file without one of `live_workers`, `session_pods` and `live_worker_pods` is an unreadable read. `fault` is the read that fails, `none` when none does; the `c4c5-redispatch` entry reads an abandoned #3448's issue once, before the queued clause reads #3887's. `lines?` are the lines of standard output in order, separated by `;`: `spawn` is `spawn queued-dispatch|homelab|issue-3887|build goal/x`, `redispatch` is `spawn c4c5-redispatch|homelab|issue-3448|fix master`, `undecidable` is `report c4c5-undecidable teststuffstash/homelab#3448`, `footprint` is `hold transient footprint teststuffstash/homelab#3887 overlaps=#3448`, `released` is `report footprint-released teststuffstash/homelab#3448`, `wip` is `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10`, `session` is `hold transient item-session-in-flight teststuffstash/homelab#3887`, `cap` is `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=goal/x armed=3 cap=3`, `structural` is `hold structural pin-only-guarded teststuffstash/homelab#3887 guarded=agents/coordinator/reflexes-argo.yaml,agents/coordinator/sentinel-argo.yaml`, and `unreadable` means standard output is empty and standard error holds a line starting `UNREADABLE: `.

| description | world | #3887 `Touches` | #3448 `Touches` | #3448 `Base` | #3448 updated | `live_workers` | `session_pods` | `live_worker_pods` | armed on `goal/x` | fault | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ⚖ dispatches | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | empty | 1 | 0 | none | spawn | 0 |
| footprint-held | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `islands/scan/src/scan_island/scan/` | none | 2000 s | 3448 | empty | 1 | 0 | none | footprint | 0 |
| released-then-dispatched | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `islands/scan/src/scan_island/scan/` | none | 2000 s | empty | empty | 0 | 0 | none | released; redispatch; spawn | 0 |
| wip-held | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | empty | 10 | 0 | none | wip | 0 |
| session-held | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | 3887 | 1 | 0 | none | session | 0 |
| cap-held | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | empty | 1 | 3 | none | cap | 0 |
| ⚖ first-hold-wins | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `islands/scan/src/scan_island/scan/` | none | 2000 s | 3448 | 3887 | 10 | 3 | none | footprint | 0 |
| structural-held | issue-board, pr-board | `agents/coordinator/, islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | empty | 1 | 0 | none | structural | 0 |
| structural-first | issue-board, pr-board | `agents/coordinator/, islands/scan/src/scan_island/scan/walk.py` | `islands/scan/src/scan_island/scan/` | none | 2000 s | 3448 | 3887 | 10 | 3 | none | structural | 0 |
| ⚖ facts-unreadable-stops | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | 3448 | absent | 1 | 0 | none | unreadable | 4 |
| ⚖ issue-read-fails-stops | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | empty | empty | 0 | 0 | #3887's issue read fails | unreadable | 4 |
| ⚖ abandoned-in-window | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `islands/scan/src/scan_island/scan/` | none | 100 s | empty | empty | 0 | 0 | none | footprint; redispatch | 0 |
| ⚖ recovery-exempt | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | empty | empty | 10 | 3 | none | released; wip; redispatch | 0 |
| ⚖ goal-child-reported | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | goal/x | 2000 s | empty | empty | 10 | 0 | none | released; undecidable; wip | 0 |
| holder-session-pod | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | empty | 3448 | 1 | 0 | none | spawn | 0 |
| ⚖ abandoned-read-fails-stops | issue-board, pr-board | `islands/scan/src/scan_island/scan/walk.py` | `docs/intake/scan.md` | none | 2000 s | empty | empty | 0 | 0 | #3448's issue read fails | unreadable | 4 |

#### What does one pass print for a worker pull request with CHANGES_REQUESTED?

Legend: every row runs the command of #### What does one pass print? on `issue-board` and `pr-board` together, and `live_workers`, `live_worker_pods`, `#3448 Touches`, `fault`, `lines?` and the words `spawn`, `redispatch`, `released`, `wip` and `unreadable` mean what that table's legend says. A row's state is that legend's state for #3887 and #3448 with `#3887 Touches` `islands/scan/src/scan_island/scan/walk.py`, `#3448 Base` `none`, `#3448 updated` 2000 s, `session_pods` empty and no pull request armed on `goal/x`, and with the row's cells: #3448 is abandoned, and released, when `live_workers` is `empty`, and the WIP ceiling holds #3887 when `live_worker_pods` is 10. Pull request #3557 is `pr-board`'s: recorded with review decision CHANGES_REQUESTED, base `goal/3490-scan-island-worlds`, its newest content commit (`2026-11-19T22:19:28Z`) before its newest verdict, a CHANGES_REQUESTED review at `2026-11-19T22:25:54Z`; no other pull request `pr-board` records has that review decision. `WORKER_AUTHOR` is unset, so the worker App is `app/homelab-agents-1234`. `#3557 author`: `worker` is that author; `as recorded` is `RasmusSoot`. `#3557 labels`: `as recorded` is the one label `enhancement`; a quoted name is the pull request's one label in its place. `#3557 body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`. For #3557 the `changes-requested` entry prints no line when its author is not the worker App; the line `blocked` when it carries `agent/blocked`; the line `rereview` when its body was last edited after the verdict; the line `worker-live`, in its unit's place, when `live_workers` lists 3491 — #3557's pull read is as `pr-board` records it, and the first strong link of its body is `Closes #3491`, so its source issue is #3491; and otherwise `unit changes-requested|homelab|pr-3557 goal/3490-scan-island-worlds`: #3491's issue read is as `pr-board` records it, a closed issue, so on no row is the line `report changes-requested-source-blocked`, and #3557's comments read is as `pr-board` records it, an empty list, so on no row is the line `report changes-requested-blocked-on`. Every hold stage prints each of those four lines unchanged. In `live_workers`, `3448, 3491` is a list of the two issues, with which #3448 is not abandoned. On no row does #3557 carry `agent/error` or `agent/arbitrate`. On no row does #3557 carry the `merge-conflict` label, and no other pull request `pr-board` records carries it, so on every row the `merge-conflict` entry prints nothing. The walk has one winner per lane — #3448's unit in the lane `master`, #3557's in the lane `goal/3490-scan-island-worlds`, #3887's in the lane `goal/x` — and the lane with the lower item number is printed first. `fault`: `#3557's commit and review probe fails` and `the changes-requested entry's open list read fails` are reads of the `changes-requested` entry, which then exits 4. In `lines?`, `fix-round` is `spawn changes-requested|homelab|pr-3557 goal/3490-scan-island-worlds`, `rereview` is `report changes-requested-rereview-pending teststuffstash/homelab#3557`, `blocked` is `report changes-requested-blocked teststuffstash/homelab#3557`, and `worker-live` is `report changes-requested-worker-live teststuffstash/homelab#3557 source=#3491`. The lines that are not `spawn` lines stand before the `spawn` lines, in the order the stages printed them: the footprint hold's `released` line, then the `changes-requested` entry's `report` line, then the hold line of #3887's unit.

| description | world | #3557 author | #3557 labels | #3557 body last edited | #3448 `Touches` | `live_workers` | `live_worker_pods` | fault | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|
| fix-round-spawned | issue-board, pr-board | worker | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | fix-round; spawn | 0 |
| fix-round-exempt ⚖ | issue-board, pr-board | worker | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 10 | none | wip; fix-round | 0 |
| rereview-reported | issue-board, pr-board | worker | as recorded | after the verdict | `docs/intake/scan.md` | 3448 | 1 | none | rereview; spawn | 0 |
| blocked-reported | issue-board, pr-board | worker | `agent/blocked` | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | blocked; spawn | 0 |
| not-the-workers | issue-board, pr-board | as recorded | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | spawn | 0 |
| three-lanes | issue-board, pr-board | worker | as recorded | before the verdict | `islands/scan/src/scan_island/scan/` | empty | 0 | none | released; redispatch; fix-round; spawn | 0 |
| report-before-hold ⚖ | issue-board, pr-board | worker | as recorded | after the verdict | `docs/intake/scan.md` | 3448 | 10 | none | rereview; wip | 0 |
| report-beside-recovery | issue-board, pr-board | worker | as recorded | after the verdict | `islands/scan/src/scan_island/scan/` | empty | 0 | none | released; rereview; redispatch; spawn | 0 |
| probe-unreadable-stops ⚖ | issue-board, pr-board | worker | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | #3557's commit and review probe fails | unreadable | 4 |
| list-unreadable-stops ⚖ | issue-board, pr-board | worker | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | the changes-requested entry's open list read fails | unreadable | 4 |
| worker-live-reported | issue-board, pr-board | worker | as recorded | before the verdict | `docs/intake/scan.md` | 3448, 3491 | 2 | none | worker-live; spawn | 0 |

#### What does one pass print for a worker pull request in conflict?

Legend: every row runs the command of #### What does one pass print? on `issue-board` and `pr-board` together, and `live_workers`, `live_worker_pods`, `#3448 Touches`, `lines?` and the words `spawn`, `redispatch`, `released`, `wip` and `unreadable` mean what that table's legend says. A row's state is that legend's state for #3887 and #3448 with `#3887 Touches` `islands/scan/src/scan_island/scan/walk.py`, `#3448 Base` `none`, `#3448 updated` 2000 s, `session_pods` empty and no pull request armed on `goal/x`, and with the row's cells: #3448 is abandoned, and released, when `live_workers` is `empty`, and the WIP ceiling holds #3887 when `live_worker_pods` is 10. Pull request #3557 is `pr-board`'s: recorded with review decision CHANGES_REQUESTED, base `goal/3490-scan-island-worlds`, its newest content commit (`2026-11-19T22:19:28Z`) before its newest verdict, a CHANGES_REQUESTED review at `2026-11-19T22:25:54Z`; the other three pull requests `pr-board` records are REVIEW_REQUIRED, carry no label and stay as recorded. `WORKER_AUTHOR` is unset, so the worker App is `app/homelab-agents-1234`. `#3557 author`: `worker` is that author; `as recorded` is `RasmusSoot`. `#3557 labels`: quoted names are the pull request's labels, in the place of the one recorded label `enhancement`. `#3557 review decision`: `as recorded` is CHANGES_REQUESTED; a quoted value is the review decision. `#3557 body last edited`: `after the verdict` is the recorded `2026-11-19T22:30:08Z`; `before the verdict` is `2026-11-19T22:20:00Z`. #3557 is reviewable again when its body was last edited after the verdict, and on no other row. For #3557 the `changes-requested` entry prints no line when its author is not the worker App, when its review decision is not CHANGES_REQUESTED, and when it carries `merge-conflict`, does not carry `agent/blocked` and is reviewable again; the line `blocked` when its author is the worker App, its review decision is CHANGES_REQUESTED and it carries `agent/blocked`, reviewable again or not; and otherwise `unit changes-requested|homelab|pr-3557 goal/3490-scan-island-worlds`, which no hold replaces on any row: on the one row whose `live_workers` lists 3491 its review decision is not CHANGES_REQUESTED, and #3491's issue read is as `pr-board` records it, a closed issue. For #3557 the `merge-conflict` entry prints no line when it does not carry `merge-conflict`, and when its author is the worker App, its review decision is CHANGES_REQUESTED and it carries `agent/blocked` or is not reviewable again; the line `seat-authored` when it carries `merge-conflict` and its author is the recorded `RasmusSoot`, who is neither the worker App nor Renovate; the line `conflict-blocked` when its author is the worker App, it carries `merge-conflict` and `agent/blocked` and its review decision is not CHANGES_REQUESTED; the line `conflict-worker-live`, in its unit's place, when `live_workers` lists 3491 — #3557's pull read is as `pr-board` records it, and the first strong link of its body is `Closes #3491`, so its source issue is #3491; and otherwise `unit merge-conflict|homelab|pr-3557 goal/3490-scan-island-worlds`, which a closed #3491 does not hold: on no row is the line `report merge-conflict-source-blocked`. #3557's comments read is as `pr-board` records it, an empty list, so on no row is the line `report changes-requested-blocked-on`, `report merge-conflict-blocked-on` or `report merge-conflict-debounced`. Every hold stage prints each of those six lines unchanged. In `live_workers`, `3448, 3491` is a list of the two issues, with which #3448 is not abandoned. On no row does #3557 carry `agent/error` or `agent/arbitrate`. The walk has one winner per lane — #3448's unit in the lane `master`, #3557's in the lane `goal/3490-scan-island-worlds`, #3887's in the lane `goal/x` — and the lane with the lower item number is printed first. `fault` is the call that fails, `none` when none does. Both entries read `pr-board`'s open pull request list with the same call, the `changes-requested` entry first, and for a #3557 of the worker App whose review decision is CHANGES_REQUESTED and that carries no `agent/blocked` both make the commit and review probe, the `changes-requested` entry first: `the merge-conflict entry's open list read fails` and `the merge-conflict entry's commit and review probe fails` mean that the first call of that read is answered as recorded and the second, the `merge-conflict` entry's, fails; that entry then exits 4. In `lines?`, `conflict` is `spawn merge-conflict|homelab|pr-3557 goal/3490-scan-island-worlds`, `fix-round` is `spawn changes-requested|homelab|pr-3557 goal/3490-scan-island-worlds`, `conflict-blocked` is `report merge-conflict-blocked teststuffstash/homelab#3557`, `seat-authored` is `report merge-conflict-seat-authored teststuffstash/homelab#3557`, `conflict-worker-live` is `report merge-conflict-worker-live teststuffstash/homelab#3557 source=#3491`, and `blocked` is `report changes-requested-blocked teststuffstash/homelab#3557`. The lines that are not `spawn` lines stand before the `spawn` lines, in the order the stages printed them: the footprint hold's `released` line, then the `changes-requested` entry's `report` line or the `merge-conflict` entry's, then the hold line of #3887's unit.

| description | world | #3557 author | #3557 labels | #3557 review decision | #3557 body last edited | #3448 `Touches` | `live_workers` | `live_worker_pods` | fault | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| conflict-spawned | issue-board, pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | conflict; spawn | 0 |
| conflict-exempt ⚖ | issue-board, pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 10 | none | wip; conflict | 0 |
| cr-nothing-newer-fix-round ⚖ | issue-board, pr-board | worker | `merge-conflict` | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | fix-round; spawn | 0 |
| cr-reviewable-again-conflict ⚖ | issue-board, pr-board | worker | `merge-conflict` | as recorded | after the verdict | `docs/intake/scan.md` | 3448 | 1 | none | conflict; spawn | 0 |
| conflict-blocked-reported | issue-board, pr-board | worker | `merge-conflict`, `agent/blocked` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | conflict-blocked; spawn | 0 |
| cr-blocked-one-report ⚖ | issue-board, pr-board | worker | `merge-conflict`, `agent/blocked` | as recorded | after the verdict | `docs/intake/scan.md` | 3448 | 1 | none | blocked; spawn | 0 |
| not-the-workers | issue-board, pr-board | as recorded | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 1 | none | seat-authored; spawn | 0 |
| three-lanes | issue-board, pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `islands/scan/src/scan_island/scan/` | empty | 0 | none | released; redispatch; conflict; spawn | 0 |
| report-before-hold ⚖ | issue-board, pr-board | worker | `merge-conflict`, `agent/blocked` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 10 | none | conflict-blocked; wip | 0 |
| list-unreadable-stops ⚖ | issue-board, pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448 | 1 | the merge-conflict entry's open list read fails | unreadable | 4 |
| probe-unreadable-stops ⚖ | issue-board, pr-board | worker | `merge-conflict` | as recorded | before the verdict | `docs/intake/scan.md` | 3448 | 1 | the merge-conflict entry's commit and review probe fails | unreadable | 4 |
| conflict-worker-live-reported | issue-board, pr-board | worker | `merge-conflict` | `REVIEW_REQUIRED` | before the verdict | `docs/intake/scan.md` | 3448, 3491 | 2 | none | conflict-worker-live; spawn | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-LANE-WALK.md"

</details>
