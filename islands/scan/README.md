# scan — the agent loop's deterministic scheduler (island)

The scan island is built new under `islands/scan/`, beside the old scripts
it replaces — the way [`gateway/`](../../gateway/README.md) replaced the old router — against the
pages in [specs/](specs/README.md). The location is **provisional** (the final home is the
operator's call). The scripts listed under [What this replaces](#what-this-replaces--still-live)
are the running loop and stay authoritative, except the members that run from here through an [entry point](specs/glossary.md#entry-point) under `bin/` — the updater and the major handoff since Goal #3874, and each member [specs/switch-over.md](specs/switch-over.md) names with its caller; the old code stays as the fallback. Carved from the spike PR #3147
(`agents/islands/scan/`, 2026-11-07/08); index: [islands/README.md](../README.md).

The scan island is the loop's **cheap, deterministic half**: per stack, it re-lists the open
issues and PRs on every wake, decides which items a coordinator session would act on, holds or
reports everything else, and dispatches **at most one unit per (repo, base) lane** to an
item-scoped coordinator session — so no LLM is ever woken to discover "nothing to do"
([ADR-094](../../docs/adr.md#adr-094--item-scoped-coordinator-dispatch-the-scan-schedules-the-llm-judges)).
Beside the scan sit its three merge-path reflexes — the **updater** (keep one merge-ready PR per
lane current), the **review reflex** (dispatch one reviewer per lane for an armed, green,
reviewable PR) and the **major handoff** (the only writer of `major/awaiting-human`) — plus the
phase and class signals the wedge alert and the board read. It is one of the pieces of the
agent-loop cut measured on the PR #3147 branch (C8 of its `context-and-autonomy.md`, not on master:
83 commits in October, 47 % cross-component, top partner review). Terms: [specs/glossary.md](specs/glossary.md) (island-coined) and
[docs/glossary.md](../../docs/glossary.md) (platform-wide).

The [checkpoint specification pilot](world-model-pilot.md) tests how to mine a sequence of wakes and generate several readable views from one decision model.

## What this replaces — still live

The old members — the running scan family. A build reads them to explain a difference, never as its source
([Built from the specs](../README.md#built-from-the-specs-never-copied); their replay fixtures are the comparison); this directory edits none of them:

| File | Role |
|---|---|
| [`agents/coordinator-scan.sh`](../../agents/coordinator-scan.sh) | the scan — report, `--spawn` (per stack), `--switchboard` (global resolver, [ADR-120](../../docs/adr.md#adr-120--the-global-coordinate-surface-is-the-switchboard-a-sensor-edge-resolver-its-cron-retired-2026-08-31)), the unit fast path, every clause, every hold, the lane walk, the signals — its three signal blocks (`scan-phase`, `item-class`, `dispatch-phase`) call [`bin/signals.sh`](bin/signals.sh) since Goal #4141, the old bodies kept behind `SCAN_ISLAND_FALLBACK`; the scan of each stack on `SCAN_ISLAND_STACKS` ([`bin/member.sh`](bin/member.sh)) is the island's, through [`bin/scan.sh`](bin/scan.sh) since Goal #4944, and starts no process of this script; a stack that is not on the list, the janitor and `SCAN_ISLAND_FALLBACK` run this script; `--switchboard` runs from [`bin/switchboard.sh`](bin/switchboard.sh) since Goal #5799, this script's kept behind `SCAN_ISLAND_FALLBACK` |
| [`agents/coordinator-session.sh`](../../agents/coordinator-session.sh) | the scan's dispatch arm: renders the item-keyed coordinator pod (`--item … --detach`), the atomic `(repo, item)` gate, and the `--launch` no-LLM re-run pod — for an item session in a pod its gate and create run [`bin/dispatch.sh`](bin/dispatch.sh) since Goal #4305, the old lines kept behind `SCAN_ISLAND_FALLBACK` |
| [`agents/update-pr-branch.sh`](../../agents/update-pr-branch.sh) | the updater (legs 1–3 + the Renovate carve-out) — the fallback since Goal #3874; production runs [`bin/update-pr-branch.sh`](bin/update-pr-branch.sh) |
| [`agents/review-reflex.sh`](../../agents/review-reflex.sh) | the review reflex backstop (pick, breakers, C9 re-arm) — the fallback for the platform stack since Goal #4140, which runs [`bin/review-reflex.sh`](bin/review-reflex.sh); every other stack still runs it |
| [`agents/major-handoff.sh`](../../agents/major-handoff.sh) | the `major` handoff gate — the fallback since Goal #3874; production runs [`bin/major-handoff.sh`](bin/major-handoff.sh) |
| [`agents/goal-findings.sh`](../../agents/goal-findings.sh) | the goal lane's findings-store helpers (sourced by the scan, CLI verbs for the session) |
| [`agents/renovate-currency.sh`](../../agents/renovate-currency.sh), [`agents/pr-last-edited.sh`](../../agents/pr-last-edited.sh) | predicates shared by the scan and the updater / the reflex only |
| [`agents/footprint.sh`](../../agents/footprint.sh) + [`footprint-test.sh`](../../agents/footprint-test.sh), [`agents/touches-check.sh`](../../agents/touches-check.sh) + [`touches-check-test.sh`](../../agents/touches-check-test.sh) | the ADR-097 footprint predicate — homed here, read by five other components (a seam, see Open) |
| [`agents/state-fp-replay.sh`](../../agents/state-fp-replay.sh), [`agents/scan-wedge-alert-test.sh`](../../agents/scan-wedge-alert-test.sh) | the state-fingerprint and wedge-alert belts |
| [`agents/coordinator/coordinate-argo.yaml`](../../agents/coordinator/coordinate-argo.yaml) | `/coordinate` Sensor → per-stack scan / switchboard |
| [`agents/coordinator/reflexes-argo.yaml`](../../agents/coordinator/reflexes-argo.yaml) | the `*/15` review-reflex backstop + the `subscription-capacity` semaphore (the ledger CronWorkflow in the same file is not the scan's) |
| [`agents/coordinator/update-pr-argo.yaml`](../../agents/coordinator/update-pr-argo.yaml) | `/update-pr` Sensor + WorkflowTemplate + `*/15` sweep |
| [`agents/coordinator/README.md`](../../agents/coordinator/README.md) | **the coordinator brief — runtime-read, never moved.** The specs cite its clauses: §State machine, §The `merged-closeout` clause, §The `goal-decompose` / `goal-checkpoint` clauses, §The `arbitrate` / `merge-conflict` / `ci-red` clauses, §Dependency major bumps, §Blocked-on marker |
| [`docs/agents/issue-lifecycle-fsm.yaml`](../../docs/agents/issue-lifecycle-fsm.yaml) → generated [`.md`](../../docs/agents/issue-lifecycle-fsm.md) | the issue machine the clauses implement (IL-T*; read by `scripts/merge-path-lint.py` — stays in place) |
| [`docs/agents/merge-path.md`](../../docs/agents/merge-path.md) + [`merge-path-fsm.yaml`](../../docs/agents/merge-path-fsm.yaml) | the PR machine (MP-T*) — the updater/reflex mechanism is its §Reflexes vs judgment and §Updater decision logic |

Replay fixtures (`agents/replay/fixtures/<dir>/`, read-only — the comparison for the new build): the dirs whose
`fixture.yaml` sources a member above — about 95, listed per requirement in
[specs/README.md](specs/README.md#index). Families: `clause-coverage`, `queued-*`, `scan-*`,
`c4c5-*`, `ci-red-*`, `changes-requested*`, `merge-conflict`, `unarmed-major`, `arbitrate`,
`fleet-*`, `goal*`, `harvest`, `doorbell`, `dispatch-phase`, `fu146-*`, `session-*`,
`coordinator-*`, `updater`, `review-pick`, `reflex-*`, `c9-rearm`,
`major-handoff`, `item-class*`, `scan-phase-marker`, `scan-wedge-alert`, `state-fp`.

**Not members** (read for the decision, owned elsewhere): `agents/coordinator/fix-debounce-argo.yaml`
(admission — the responder/intake piece; it writes the `agent/queued` the scan reads),
`agents/coordinator/deploy-revert-argo.yaml` (the revert guard), `corpus-dispatch-argo.yaml`
(oracle's doorbell to GitHub), `agents/goal-budget.sh` (the launcher enforces; the scan reads
advisorily), `agents/goal_graph.py` (seat tooling), the per-stack `coordinate-<stack>`
CronWorkflows (rendered by the AgentStack Composition — the claim island).

## Consumer contracts

The contracts the new build must honour — today's consumers of the old members, which must not
notice the switch-over:

**Exposes:**

| Interface | Consumer | Page |
|---|---|---|
| `POST /coordinate` doorbell (`{repo, unit, loop_ns, stack, source, rail}`) — at-least-once, never a work item | `agent-session.sh`, `reviewer-session.sh`, devbox-update, stack jails, `scripts/coordinate-ring.sh` | [specs/scan-decision.md](specs/scan-decision.md) |
| The item dispatch: `coordinator-session.sh --item "repo= item= clause= …" --wip N --detach` → one coordinator pod per `(repo, item)` | the coordinator brief (the session reads its `--item`), the launch island (the pod's LLM admits via `gateway-admit.sh` → gateway `POST /sessions`) | [specs/dispatch.md](specs/dispatch.md) |
| The GitHub grammar the scan family writes: lifecycle labels it reconciles, `merge-conflict`, `agent/arbitrate`, `agent/error`, `major/awaiting-human`, `state-fp:` and `agent-event` markers | the coordinator brief, the board, the review island, humans | [specs/github-grammar.md](specs/github-grammar.md) |
| PR currency (`update-branch`) and reviewer dispatch | GitHub auto-merge; the review island (`reviewer-session.sh <repo> <pr>`) | [specs/updater.md](specs/updater.md), [specs/review-reflex.md](specs/review-reflex.md) |
| `major-handoff.sh <slug> <pr>` exit codes 0/3/4/5 | the coordinator session (brief §Dependency major bumps step 5) | [specs/major-handoff.md](specs/major-handoff.md) |
| `agent_scan_phase_*`, `agent_dispatch_*`, `agent_item_class*` on the pushgateway | `AgentCoordinateScanWedged`, `AgentDispatchCronWoken`, `board.sh --machine` | [specs/signals.md](specs/signals.md) |

**Consumes:** the machine block parser `agents/issue_body.py` and the REST label transport
`agents/machine-comment.sh` (shared libraries, P3 of §The plan); the claim mirror
`agents/stacks.json`; the gateway island's `POST /sessions` **through the launch island's**
`agents/gateway-admit.sh` (never `/route` in the redrawn contract; the old scan
itself still probes `subscription-latch.sh --pick-rail`: ⚑ gaps on
[specs/dispatch.md](specs/dispatch.md)); `slo-teeth.sh` + `reviewer-optout.sh` (the review island's
knobs); `scripts/pin-only-lint.sh` / `scripts/governance-lint.sh` declarations (read, never
re-declared).

## Read set

A session building this island loads, in order: this README → [specs/README.md](specs/README.md)
→ the one contract page its change touches (+ its schema) → the fixture dir(s) the requirement
names (`agents/replay/fixtures/**`, read-only — the comparison) → the old clause block in
`coordinator-scan.sh` (or the reflex script) that the requirement replaces, read to explain a
difference → the brief clause the page cites. Only when the change crosses a consumer contract: the
consumer's page ([gateway/specs/endpoints/sessions.md](../../gateway/specs/endpoints/sessions.md)
for admission; `agents/agent-session.sh`'s header for the launch). The design narrative of the
merge path, if the change is to the updater or the reflex:
[docs/agents/merge-path.md](../../docs/agents/merge-path.md) §Reflexes vs judgment, §Updater
decision logic. Never `docs/agents/` wholesale.

## Revert class

**The members [specs/switch-over.md](specs/switch-over.md) names with a caller run from this directory** in every pod that clones master (that page names each member's caller), with the image's own `python3` and no install. A bad change to them is reverted by a revert pull request, or at once by `SCAN_ISLAND_FALLBACK`: the default line in `bin/member.sh` for every member, or the variable where a member's caller sets it (that page names each). The detector is `ScanIslandMemberErred`. **Everything else here** deploys nothing and is read by nothing live; its detector and drill are unbuilt (⚑ [SCAN-SIGNAL-REVERT](specs/signals.md#scan-signal-revert)).

## Open

- **The spec root has a rows review, no evidence.** homelab's claim lists `islands/scan/specs`
  under `extraSpecs` (#3379): the specs reviewer reviews these pages' rows, with no tests root declared and
  no evidence, so an unproven row needs its `🚧 WIP` / `⚑ gap` mark.
- **Evidence is local and partial.** `tests/` (run by `scripts/ci.sh` at `pr-open` via `diff-ci` and
  in required `ci`, #3391) carries `rule()`-labelled cases over recorded worlds (the specs index's Status column names
  each requirement's test file); the specs site renders them for browsing, and
  nothing reaches the specs reviewer, so every requirement stays `🚧 WIP` / `⚑ gap`
  ([specs/README.md](specs/README.md) §Rule 5).
- **Self-routing in the old scan** (`coordinator_rail`, `rail_model`, the goal-lane Go deferral,
  the reflex's tick gate via `subscription-latch.sh`): each is a ⚑ gap on its page. The old scan's
  `/router-status` read has no caller in production since homelab#5564: the old script names no
  router address. The new build admits through the gateway and carries none of them.
- **`coordinator-session.sh` is in neither row of the spike's cut by name** — it is the scan's dispatch arm here;
  its LLM admission is the launch island's helper.
- **The footprint predicate is a seam, not scan code**: `footprint.sh` is read by the launcher,
  the reviewer, the responder, fix-debounce and `scripts/goal-lint.sh`; the new build consumes it,
  it does not fork it.
- **The spike carried a Python port of the updater** (PR #3147 `agents/islands/scan/pilot/`, 43/43
  against the `updater` replay family; not carried here). It is prior art for
  [SCAN-UPDATER-*](specs/updater.md) under [ADR-113](../../docs/adr.md#adr-113--bash-is-glue-logic-is-python-shellcheck-gates-the-glue-no-wholesale-rewrite).
- **The per-stack scan's runtime manifest lives in the claim's Composition** (a mirror of
  `coordinate-argo.yaml`'s template), so the switch-over is a claim-island change too.
