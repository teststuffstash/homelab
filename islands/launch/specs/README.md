# launch specs — the contract, and how it is worked

The spec system for the [launch island](../README.md), in the gateway island's shape
([`gateway/specs/README.md`](../../../gateway/specs/README.md) is the template): **the reviewer
reviews the result, not the diff.** Every interface the launcher exposes has a contract page here
with a sibling `<name>.schema.json`; rows are decision tables of key examples. What the launcher
*is* lives one level up; this directory is only the contract, written from the redrawn interface
([context-and-autonomy.md §Interfaces are redrawn at the cut](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05)):
the launcher asks the gateway one question and names no model. Where the code still answers that
question itself, the row is a `⚑ gap`, never the contract.

> **Contract for a fresh build** ([../README.md](../README.md)): these pages specify the component
> to be written under `islands/launch/`; the "code" a row cites is the OLD member it replaces, read
> to explain a difference, never as the source ([Built from the specs](../../README.md#built-from-the-specs-never-copied)). Line citations (`file:<n>`) are against the spike's base `c34535a5`
> (2026-11-07) and have drifted on master — the `REPLAY:` sentinels and fixture dirs are the stable
> anchors. Nothing live reads this directory; the code built from
> [switch-over.md](switch-over.md) and [admission.md](admission.md) answers every bound launch the old launcher makes, with the old admission as the fallback; the [launch run](launch-run.md) makes the worker rides the [launcher switch](launcher-switch.md) gives it (#5021).

## Rules — the pinned process, and what this island adds

The numbered rules 1–11, the test & evidence conventions and the reviewer briefs live ONCE in
allure-behavior-snippets, pinned by version:
**[RULES.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)**,
**[CONVENTIONS.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/CONVENTIONS.md)**
([ADR-156](../../../docs/adr.md)). "Rule N" anywhere in this island means rule N there.

What this island adds, by rule:

- **Rule 1 (gate):** reviewer-gated, not codeowner-gated
  ([§Direction 2](../../../docs/spikes/context-and-autonomy.md#direction-operator-2026-10-05--recorded-not-decided-here)).
  The specs reviewer reads this root: homelab's claim lists it under `extraSpecs` (#3379), a rows
  review with no tests root declared and no evidence — an unproven row carries its `🚧 WIP` / `⚑ gap` mark.
- **Rule 3 (IDs):** the prefix is `LAUNCH-`; areas are `DISPATCH`, `PREFLIGHT`, `ADMIT`, `POD`,
  `BUNDLE`, `CARD`, `OUTCOME`, `BUDGET`, `SWITCH`, `PLACE`, `SETUP`, `MANIFEST`.
- **Rule 5 (evidence):** raw Allure results are generated locally by `islands/launch/tests/` (run by
  `islands/launch/scripts/ci.sh`, gated at the worker's `pr-open` through `diff-ci` and in required
  `ci` (#3391)). A labelled case is one row of a page's table, run over the
  worlds under `specs/worlds/` against the Python component under `src/`. The replay harness
  ([`agents/replay/`](../../../agents/replay/README.md)) is the comparison (rule 4 of
  [`islands/README.md`](../README.md#built-from-the-specs-never-copied)), not the gate: a family runs
  through it unlabelled against the old member and against the component, and every difference it
  prints is ruled `spec`, `old` or `new`, the remaining ones ledgered with their ruling beside the
  comparison (`tests/compare/`), the gate failing on an unledgered difference. Nothing is published, so every row stays unproven to the specs reviewer. The Status-cell
  forms (rule 10) are the only two: a requirement an OPEN issue builds or proves says
  `🚧 WIP → #<issue>`, with what runs locally and against which target in parentheses; a gap says
  `⚑ gap (<date>, PR #<n> → work #<m>): <line>`. Every requirement carries the
  evidence shell under its tables (the fragment it would transclude).
  The replay is PR-head evidence by construction (the clause at head, stubbed `gh`/`kubectl`/`curl`)
  — there is no built artifact; the pod image is agent-runtime's.
- **Rule 7 (coupling):** each page's schema annotates its paths with `x-requirements`; no
  `spec_gate.py` runs over this root yet (⚑ gap — the gateway's gate reads `gateway/specs/` only).
- **The join (CONVENTIONS § The intent column):** a case's id is the row's description cell (a
  trailing ` ⚖` dropped); its inputs are the row's cells, read from the page's table at collection —
  `world` names a file under `specs/worlds/`, the other input cells are the case's arguments, and a
  prose cell is asserted in the case that carries the id. A table row with no case, or a case with
  no row, fails the gate.
- **Rule 9 (external facts):** GitHub REST behaviour (pagination, `author_association`,
  `user.type`, check-run conclusions, the run-list `--status failure` semantics) — each marked on
  the requirement that rests on it, read from the recorded worlds' provenance or "verify during
  implementation".
- **Rule 10 (incompleteness):** the old self-routing contract — `/route`, `/router-status`,
  `/opencode-limit`, `/anthropic-limit`, `/report`, the model literals — is a `⚑ gap` row on the requirement that replaces it, with counts from the code.
- **Worlds:** every row names its world ([worlds/README.md](worlds/README.md)) — a recorded GitHub
  state, a launcher-variable state, or the gateway seam's reply.
- **Supplier contract:** the gateway's pages are cited by ID
  (`GW-SESSIONS-ADMIT`, `-PULL`, `-OUTCOME`, `-RELEASE`, `-AUTH`, `-RETRY`, `-ENV`), never restated.
  A launcher row pins what the launcher DOES with an answer; what the gateway answers is theirs.

## Contract page template

```markdown
---
id: IF-<NAME>
use-cases: [UC-1]
schema: <name>.schema.json
---
# <interface> — one-line purpose

## Interface — the machine half
<coupling table: requirement → schema paths → exit codes / error lines>

## Requirement index
<Requirement · section · Status — 🚧 WIP / ⚑ gap live here, never on a heading>

### LAUNCH-<AREA>-<NAME>
<prose: the system, never its tests (rule 11); clause cited as `file:line` / `REPLAY:<name>`>
**World:** <world> — what it fixes for every row.
#### <one question per table>
Legend: …
| description | world | inputs… | expected?… |
<details markdown="1"><summary>Evidence — latest run</summary> --8<-- "LAUNCH-<AREA>-<NAME>.md" </details>
```

## Index

Start here: **[use-cases/uc-1-platform-fix-round.md](use-cases/uc-1-platform-fix-round.md)** (the
spine) → [dispatch.md](dispatch.md) (what the scan calls) · [preflight.md](preflight.md) (the guards in a row) · [preflight-run.md](preflight-run.md) (the process that runs them) · [ledger.md](ledger.md) (what a goal's rides have cost) → [admission.md](admission.md) (what the
launcher asks the gateway) → [pod.md](pod.md) (what it writes) → [pod-place.md](pod-place.md) (where it runs) → [pod-setup.md](pod-setup.md) (what it is given) → [bundle-run.md](bundle-run.md) (its bundle's calls) → [pod-manifest.md](pod-manifest.md) (the whole manifest) → [dispatch-run.md](dispatch-run.md) (the process that goes through all of it) · [launch-run.md](launch-run.md) (the launcher: that process, then the one that follows the ride) · [plan-run.md](plan-run.md) (the same steps with nothing written) → [context.md](context.md) (what
the worker reads) → [outcome.md](outcome.md) (what it reports) · [follow-run.md](follow-run.md) (the process that stays with the ride) · [budget.md](budget.md) · [switch-over.md](switch-over.md) (which admission a launcher runs) · [card-run.md](card-run.md) (who writes the card) · [card-switch.md](card-switch.md) (whose card a ride gets) · [launcher-switch.md](launcher-switch.md) (whose launcher a ride gets) ·
[glossary.md](glossary.md) · [worlds/](worlds/README.md).

| Requirement | Page | What it pins |
|---|---|---|
| [LAUNCH-DISPATCH-ARGV](dispatch.md#launch-dispatch-argv) | dispatch | the argv grammar the scan writes; an unknown flag is a usage refusal |
| [LAUNCH-DISPATCH-EXIT](dispatch.md#launch-dispatch-exit) | dispatch | the exit-code vocabulary · ⚖ two defer conventions (0 and 1) |
| [LAUNCH-PREFLIGHT-BODY](dispatch.md#launch-preflight-body) | dispatch | a malformed machine block refuses before any pod; `Base:` read through the one parser |
| [LAUNCH-PREFLIGHT-ARM](dispatch.md#launch-preflight-arm) | dispatch | auto-merge arming is derived, never passed: base, research recipe, un-armed `major` PR |
| [LAUNCH-PREFLIGHT-DUPLICATE](dispatch.md#launch-preflight-duplicate) | dispatch | one ride per (issue, round): duplicate PRs, the WIP cap, an existing pod |
| [LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget) | dispatch | the goal-ancestor walk and the `Budget:` gate; one refusal comment, edited in place |
| [LAUNCH-PREFLIGHT-LEDGER](ledger.md#launch-preflight-ledger) | ledger | what the spend ledger holds for a goal's descendants, and when its read fails |
| [LAUNCH-PREFLIGHT-ORDER](preflight.md#launch-preflight-order) | pre-flight | the guards in a row: their order, which dispatch meets which, one answer |
| [LAUNCH-PREFLIGHT-RUN](preflight-run.md#launch-preflight-run) | pre-flight run | one process runs a dispatch's pre-flight from the launcher's argv, making its own reads and keeping the goal's refusal comment |
| [LAUNCH-DISPATCH-RECIPE](dispatch.md#launch-dispatch-recipe) | dispatch | `task/<class>` selects the recipe; the recipe must parse; the card is spliced at its marker |
| [LAUNCH-ADMIT-HELPER](admission.md#launch-admit-helper) | admission | `gw_admit` / `gw_admit_lane`: the return-code vocabulary and the `GW_*` outputs |
| [LAUNCH-ADMIT-BOUND](admission.md#launch-admit-bound) | admission | a bound dispatch is checked before use; an unusable one is released, never dispatched |
| [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher) | admission | the launcher's admission: the knob, the bind, the refusals, the refusal of a held key, the fallback exit · ⚑ gap: the /sessions set only |
| [LAUNCH-ADMIT-NO-MODEL](admission.md#launch-admit-no-model) | admission | the launcher names no model and holds no latch · ⚑ gap: the old self-routing path, counted |
| [LAUNCH-SWITCH-SELECT](switch-over.md#launch-switch-select) | switch-over | which admission a launcher runs, and what it hands back |
| [LAUNCH-SWITCH-SHADOW](switch-over.md#launch-switch-shadow) | switch-over | the island's admission run beside the old one, sending nothing |
| [LAUNCH-SWITCH-REPORT](switch-over.md#launch-switch-report) | switch-over | the three Pushgateway groups |
| [LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity) | pod | the pod's name is the bind's name; (task, round) is the idempotency key |
| [LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull) | pod | a gateway ride's pod carries a pull URL, the keys and a projected token — no credential |
| [LAUNCH-POD-CRED](pod.md#launch-pod-cred) | pod | which credential (or reference) each ride shape carries |
| [LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd) | pod | the harness command per harness, the model and window it runs |
| [LAUNCH-PLACE-SIZE](pod-place.md#launch-place-size) | pod place | the ride's size class and what its containers ask for |
| [LAUNCH-PLACE-NODES](pod-place.md#launch-place-nodes) | pod place | which nodes take the pod, which names stay home, and whom it runs as |
| [LAUNCH-PLACE-DOCKER](pod-place.md#launch-place-docker) | pod place | the Docker ride's runtime, its daemon sidecar and what the agent gets |
| [LAUNCH-SETUP-TOOLS](pod-setup.md#launch-setup-tools) | pod setup | the tools' variables: no call home, copies inside the network |
| [LAUNCH-SETUP-REPORT](pod-setup.md#launch-setup-report) | pod setup | what the ride reports about itself, and where |
| [LAUNCH-SETUP-DISK](pod-setup.md#launch-setup-disk) | pod setup | the caches, image volumes, the bundle's volume and the clones |
| [LAUNCH-MANIFEST-WHOLE](pod-manifest.md#launch-manifest-whole) | pod manifest | every part joined into one manifest; a command too long to start is refused |
| [LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run) | dispatch run | one process takes a dispatch from the argv to a created pod, each read made once, and gives back session and ConfigMap when it ends without one |
| [LAUNCH-DISPATCH-WHOLE](launch-run.md#launch-dispatch-whole) | launch run | one process is the launcher of a ride: the dispatch run, the follow run, the round again, one exit code |
| [LAUNCH-DISPATCH-PLAN](plan-run.md#launch-dispatch-plan) | plan run | the pod a dispatch would have got, by the dispatch run's steps and reads, with nothing written anywhere |
| [LAUNCH-SWITCH-RIDE-SELECT](launcher-switch.md#launch-switch-ride-select) | launcher switch | whose launcher a ride gets: one flag, and only for a launch the island's can make |
| [LAUNCH-SWITCH-RIDE-SHADOW](launcher-switch.md#launch-switch-ride-shadow) | launcher switch | the island's planned pod against the old launcher's, by fact, with nothing written |
| [LAUNCH-SWITCH-RIDE-REPORT](launcher-switch.md#launch-switch-ride-report) | launcher switch | who launched, and what the comparison found, on the Pushgateway |
| [LAUNCH-BUNDLE-DIRECTIVE](context.md#launch-bundle-directive) | context | the issue and its comments are required; unreadable defers |
| [LAUNCH-BUNDLE-TRUST](context.md#launch-bundle-trust) | context | only loop identities and collaborators reach the worker; the rest is withheld and counted |
| [LAUNCH-BUNDLE-FIX-ROUND](context.md#launch-bundle-fix-round) | context | a fix round adds the PR, its reviews and the ARBITRATE ruling |
| [LAUNCH-BUNDLE-CI-RED](context.md#launch-bundle-ci-red) | context | a ci-red round adds the failing checks and the failing run's log tail |
| [LAUNCH-BUNDLE-DELIVERY](context.md#launch-bundle-delivery) | context | the bundle rides a ConfigMap off argv; the argv fallback degrades loudly |
| [LAUNCH-BUNDLE-RUN](bundle-run.md#launch-bundle-run) | bundle run | the bundle's ConfigMap: made, cleared when stale, given to the pod, removed |
| [LAUNCH-CARD-GROUND-RULES](context.md#launch-card-ground-rules) | context | the ground rules are injected verbatim; missing or empty degrades loudly |
| [LAUNCH-CARD-FACTS](context.md#launch-card-facts) | context | the card's per-ride facts come from the same knobs that built the ride |
| [LAUNCH-CARD-SPECS-PROCESS](context.md#launch-card-specs-process) | context | the pinned spec process is mounted when the footprint reaches the claim's specs roots |
| [LAUNCH-CARD-RUN](card-run.md#launch-card-run) | card run | one process writes a ride's card from the launcher's argv, making its own reads |
| [LAUNCH-CARD-SWITCH-SELECT](card-switch.md#launch-card-switch-select) | card switch-over | whose card a ride gets, and what the island's run hands back |
| [LAUNCH-CARD-SWITCH-SHADOW](card-switch.md#launch-card-switch-shadow) | card switch-over | the island's card written beside the old one and compared by fact, the base line by the old arming · ⚖ two ruled differences |
| [LAUNCH-CARD-SWITCH-REPORT](card-switch.md#launch-card-switch-report) | card switch-over | the three Pushgateway groups of the card |
| [LAUNCH-OUTCOME-CLASSIFY](outcome.md#launch-outcome-classify) | outcome | how a ride's end becomes one class |
| [LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway) | outcome | the class reported to the gateway before release; the re-admission at the same round |
| [LAUNCH-OUTCOME-DOORBELL](outcome.md#launch-outcome-doorbell) | outcome | a tasked ride's end rings its stack's doorbell |
| [LAUNCH-OUTCOME-PHASES](outcome.md#launch-outcome-phases) | outcome | `agent_run_phase_seconds{phase}` — the two phases the launcher owns |
| [LAUNCH-OUTCOME-FOLLOW](follow-run.md#launch-outcome-follow) | follow run | one process follows a ride's pod to its end, reports it, releases the session and says whether the round runs again |
| [LAUNCH-BUDGET-ESTIMATE](budget.md#launch-budget-estimate) | budget | the estimate and the tier |
