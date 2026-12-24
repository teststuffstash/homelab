# agent-gateway specs — the contract, and how it is worked

> Browsable, with the evidence joined into the decision tables: **[gateway-specs.homelab.teststuff.net](https://gateway-specs.homelab.teststuff.net)**
> (a PR's preview lives at `/pr-<N>/` while it is open) — `../mkdocs.yml`, published by homelab CI;
> the run's Allure report the rows link into is at [`report/index.html`](https://gateway-specs.homelab.teststuff.net/report/index.html).

The spec system for this island, in the oracle-fleet shape: **the reviewer reviews the
result, not the diff.** Every endpoint has a contract page in [endpoints/](endpoints/) with a
sibling `<name>.schema.json`; rows are decision tables of key examples; tests prove the rows
and stamp the commit they ran at (rule 5 below). What the gateway *is* lives one level up
([../README.md](../README.md)); this directory is only the contract.

## Rules — the pinned process, and what this island adds

The numbered rules 1–11, the test & evidence conventions and the reviewer briefs are NOT kept here:
they live ONCE in [allure-behavior-snippets](https://github.com/teststuffstash/allure-behavior-snippets)
([ADR-156](../../docs/adr.md#adr-156--one-portable-specevidence-process-homed-in-allure-behavior-snippets-one-reviewer-runs-two-briefs-2026-10-16)),
pinned by version: **[RULES.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)**,
**[CONVENTIONS.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/CONVENTIONS.md)**.
"Rule N" anywhere in this island means rule N there. The pins: `../scripts/lib/snippets.sh` (CI
evidence) and `agents/specs-reviewer-session.sh` (the reviewer's context pack); bump them together.

What this island adds, by rule:

- **Rule 1 (gate):** reviewer-gated, not codeowner-gated (operator ruling,
  [context-and-autonomy.md §Direction 2](../../docs/spikes/context-and-autonomy.md)): the specs
  reviewer ([docs/agents/specs-reviewer.md](../../docs/agents/specs-reviewer.md)) is the island's
  second required approval; ⚖ rows reach the operator as a digest, never as a blocker.
- **Rule 3 (IDs):** the prefix is `GW-`; tests label rows with `rule("GW-…")`.
- **Rule 5 (evidence):** the suite runs in-process against the PR head's source (fake upstreams),
  so `environment.properties` carries `git.commit` and `artifact=pr-head`, never `image.digest`.
  This is PR-head evidence; built-image evidence is an open question
  ([specs-reviewer.md §Open questions](../../docs/agents/specs-reviewer.md#open-questions) 2).
- **Rule 7 (coupling):** enforced by `../scripts/spec_gate.py` inside `devbox run ci` (orphans both
  ways, error codes the page never mentions, a rule with no evidence and no `🚧`/`⚑` mark, a ghost
  rule, a policy world ≠ its fixture twin).
- **The lint gate (CONVENTIONS § The lint gate), this island's commands — all inside `devbox run ci`:**
  the **join ratchet** `../scripts/spec-join-ratchet.py` (item 6 — per rule, `row-unkeyed`,
  `header-unthreaded`, `cell-mismatch`, `case-unspecified` and `row-unproven` — ⚖ the half-join
  hazard, a `∅` row inside a table that joins — held against `../scripts/spec-join-baseline.json`:
  exceeding is red, equal passes, lower prints "lowered"; the fixing PR re-records with
  `devbox run join-ratchet -- --write-baseline` from a FULL run; the join is the pinned tool's own,
  through `allure_snippets_python` in `../scripts/lib/snippets.sh`); the **hygiene ratchet**
  `../scripts/spec-hygiene-ratchet.py` (the digest's hygiene codes as the SET of
  (rule · world · case · code) identities against `../scripts/spec-hygiene-baseline.json` — a new
  identity is red with the case named, fix-one-break-one is red, a renamed case is a new identity;
  `devbox run hygiene-ratchet -- --write-baseline` re-records; declaring it here is what lets the
  evidence brief's repeat belt stop at the cases a PR added or changed, v0.6.9); **lychee** over the
  built site (item 3 — every link and `#anchor` resolves, the joined rows' links into
  `report/index.html` included); the **flowchart gates** — `../tests/test_specs_site_links.py`
  (static: every Mermaid `click … href "#anchor" … _self` lands on an anchor of its page, every
  flowchart on an endpoint page carries one) and `devbox run specs-site-e2e`
  (`../scripts/e2e-specs-site.sh`: the rendered site in the pinned playwright image — every
  diagram renders, every node link navigates to its heading; the repo-root diff-ci row
  `gateway-specs-site-e2e`). Checks 1, 2, 4 and 5 of the gate are `rule()` (a label with no
  heading fails collection), `spec_gate.py` and the `ids=` discipline of every row module.
- **Rule 9 (external facts):** the wire facts this island rests on are read in
  `docs/agents/chainless-redesign.md §Proved on the wire` and OpenRouter's `openapi.json`.
- **Rule 10 (incompleteness):** everything OUT of v0 is a `⚑ gap` row on the requirement it would
  belong to — the ADR-096 ladder past its capacity half, the FU-088 latches the admission rows do
  not cover, the capacity doorbell, `/route`
  compatibility, the Zen rail, the codex rail's upstream profile /
  report ingress / reservation, the cost ledger, HA (FU-271).
- **Worlds:** every row names its world ([worlds/README.md](worlds/README.md)) — a policy state
  plus a fake-upstream behaviour; tests carry it as the `world` label.
- **Table shape:** the rows brief's checklist is a CANDIDATE under the operator's iteration and
  advisory only; `spec_gate.py` reports split candidates and never fails on them. **Expected
  columns end in `?`** (CONVENTIONS § The intent column, v0.6.3): `decision?` is the argname
  `expected_decision`; inputs first, expected last, every input a cell (the world names what the
  world already fixes; a prose "Inputs:" line is a cell that was not written). The older `||`
  divider is still read by the pinned join and remains on the pages not yet migrated; a page that
  migrates drops it — the join ratchet's lines are what mark the migration's progress per rule.
- **Page shape (the oracle-fleet ingestion pages, 2026-11):** a contract page opens with a
  **flow overview** (one Mermaid flowchart whose every node `click`s into the requirement that owns
  it — the page's navigation, gated above), then a **requirement index** table (Requirement ·
  section · Status — the `🚧 WIP` / `⚑ gap` marks of rule 10 live in its Status cell, where the
  gates read them), then one section per step with its own flowchart, then the rules. A rule that
  outgrows one question (the split candidates `spec_gate.py` prints) is split, the old anchor kept
  as `<a id="…"></a>` on the line above the new heading (rule 3's alias — never an attribute on the
  heading, which the gates read bare).

## Endpoint contract page template

```markdown
---
id: EP-<NAME>
use-cases: [UC-1]
schema: <name>.schema.json
---
# <METHOD> <path> — one-line purpose

## Interface — the machine half
<coupling table: requirement → schema paths → error codes → status (🚧 WIP / ⚑ gap marks here)>

## Flow overview
<one mermaid flowchart; every node: click <node> href "#gw-<req>" "<tooltip>" _self>

## <step> — one-line purpose (`GW-<STEP>-*`)
<the step's own flowchart, nodes linking into its rules>

### GW-<REQ>
<prose constraint — the system, never its tests (rule 11); unproven facts marked in place>
**World: [<world>](worlds/README.md#<world>)** (from endpoints/: `../worlds/…`) — what the world fixes for every row below.
#### <one question per table>
Legend: `<col>` = …; `<col>?` = … (short literals decoded once, here).
<decision table: description | world | inputs… | expected?… — header == the proving test's argnames>
<details markdown="1"><summary>Evidence — latest run</summary> --8<-- "GW-<REQ>.md" </details>
```

## Index

Start here: **[use-cases/uc-1-worker-ride.md](use-cases/uc-1-worker-ride.md)** (the spine) →
[endpoints/sessions.md](endpoints/sessions.md) (the control plane) →
[endpoints/anthropic-messages.md](endpoints/anthropic-messages.md) +
[endpoints/openai-chat.md](endpoints/openai-chat.md) +
[endpoints/openai-responses.md](endpoints/openai-responses.md) (the data plane; the last is the codex rail, lit 2026-10-22) →
[endpoints/metrics.md](endpoints/metrics.md) · [endpoints/health.md](endpoints/health.md) ·
[endpoints/catalog.md](endpoints/catalog.md) (the two rails' vendor facts; the entry canary; the tier evidence and the rail choice) ·
[endpoints/catalog-codex.md](endpoints/catalog-codex.md) (the codex account's model list) ·
[endpoints/catalog-anthropic.md](endpoints/catalog-anthropic.md) (the Claude version each family is dispatched as) ·
[endpoints/wire.md](endpoints/wire.md) (what the vendors actually answered — the recorded wire) ·
[endpoints/git-broker.md](endpoints/git-broker.md) (the git tokens of loop pods and rides, from a process of its own) ·
[access.md](access.md) (the role × stack × service inventory) ·
[glossary.md](glossary.md) · [worlds/](worlds/README.md).

| Requirement | Page | What it pins |
|---|---|---|
| [GW-SESSIONS-ADMIT](endpoints/sessions.md#gw-sessions-admit) | sessions | may this unit run now, on which cell — the walk's order, the explicit overrides, the harness taken from the cell, the preferred end of a tier's list (`prefer`) · `⚑ gap`: `/route` not served, the ladder's labels / urgency / budget unread |
| [GW-SESSIONS-RETRY](endpoints/sessions.md#gw-sessions-retry) | sessions | the retry contract — ordered tier lists, the task's strikes (cell / model / harness scope), `cells-exhausted`, `attempt` and the superseded re-run |
| [GW-SESSIONS-CAPACITY](endpoints/sessions.md#gw-sessions-capacity) | sessions | the ladder's capacity half — window utilization, the 429 latch, the cell cooldown, the rejected credential and its recovery, the Go window draw and catalog, the Go account headroom, the marks and readings shared across replicas and kept across a restart, the openrouter provider axis · `⚑ gap`: FU-109 tier thresholds, the OpenRouter account latch, the free-tier key budget, a Go 402, the capacity doorbell |
| [GW-SESSIONS-ENV](endpoints/sessions.md#gw-sessions-env) | sessions | the pod's complete LLM env per harness |
| [GW-SESSIONS-TOKEN](endpoints/sessions.md#gw-sessions-token) | sessions | the session token's shape, storage, lifetime |
| [GW-SESSIONS-RELEASE](endpoints/sessions.md#gw-sessions-release) | sessions | release and expiry refuse the token |
| [GW-SESSIONS-PULL](endpoints/sessions.md#gw-sessions-pull) | sessions | a bound dispatch carries no credential; the bound pod pulls its env once, TokenReview'd |
| [GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth) | sessions | the control plane's caller: its projected token, its `callers` entry, the observe/enforce knob |
| [GW-SESSIONS-OUTCOME](endpoints/sessions.md#gw-sessions-outcome) | sessions | the consumer's outcome, the one vocabulary, the strike store |
| [GW-SESSIONS-LIVENESS](endpoints/sessions.md#gw-sessions-liveness) | sessions | a session whose pod is gone is reaped; GET's `state` / `release_reason` |
| [GW-CRED-RESOLVE](endpoints/sessions.md#gw-cred-resolve) | sessions | credential ref → Secret read, caches, verdict classes |
| [GW-REDACT](endpoints/sessions.md#gw-redact) | sessions | no credential value in any log line |
| [GW-RAIL-ANTHROPIC](endpoints/anthropic-messages.md#gw-rail-anthropic) | anthropic-messages | the subscription OAuth rail's wire |
| [GW-RAIL-OPENCODE](endpoints/anthropic-messages.md#gw-rail-opencode) | anthropic-messages | the Go rail's wire, both dialects |
| [GW-MODEL-RESOLVE](endpoints/anthropic-messages.md#gw-model-resolve) | anthropic-messages | the body's model is the session's model |
| [GW-CRED-BOUNDARY](endpoints/anthropic-messages.md#gw-cred-boundary) | anthropic-messages | inbound auth stops here; the upstream credential starts here |
| [GW-STORE-OUTAGE](endpoints/anthropic-messages.md#gw-store-outage) | anthropic-messages | a store outage does not end an admitted ride — the per-pod session cache, the bounded request buffer flushed in order, `503 store-unavailable` for a token the cache lacks; all three data-plane dialects, the codex rail on its last acquired credential while beyond the refresh margin; the control plane's store readers answer `503 store-unavailable` |
| [GW-RAIL-OPENROUTER](endpoints/openai-chat.md#gw-rail-openrouter) | openai-chat | the per-stack OpenRouter rail's wire; the provider axis — every answer attributed to its provider, the provider selected from the endpoint snapshot and the gateway's own clean-ride evidence, a failed provider relaunched before the first byte |
| [GW-RAIL-CODEX](endpoints/openai-responses.md#gw-rail-codex) | openai-responses | the ChatGPT-subscription rail's Responses wire |
| [GW-CODEX-HEADROOM](endpoints/openai-responses.md#gw-codex-headroom) | openai-responses | the codex account's headroom snapshot — a strictly newer, valid report replaces it; its verdict; the subscription gauges |
| [GW-CODEX-ADMISSION](endpoints/openai-responses.md#gw-codex-admission) | openai-responses | the headroom verdict in the POST /sessions walk: `admit` dispatches, the `quota-*` verdicts defer with `retry_after_s` |
| [GW-CODEX-USAGE-POLL](endpoints/openai-responses.md#gw-codex-usage-poll) | openai-responses | the gateway's own account usage poll — the first headroom report producer, its outcomes counted |
| [GW-CODEX-UPSTREAM-HEADERS](endpoints/openai-responses.md#gw-codex-upstream-headers) | openai-responses | a relayed 200's `x-codex-*` window headers — the second headroom report producer, read on the relayed 200 only |
| [GW-CODEX-OAUTH](endpoints/openai-responses.md#gw-codex-oauth) | openai-responses | the OAuth lifecycle behind the persistence interface (the record in the store `GATEWAY_DB` selects — SQLite behind a `flock`, Postgres behind an advisory lock — in production, a FAKE store in tests); two processes never both refresh |
| [GW-METRICS](endpoints/metrics.md#gw-metrics) | metrics | the `gateway_*` families and their bounded labels |
| [GW-HEALTH](endpoints/health.md#gw-health) | health | readiness and the store mode (`/healthz`), liveness (`/livez`), the drain on SIGTERM |
| [GW-STORE](endpoints/health.md#gw-store) | health | one store interface, two backends (SQLite, Postgres), selected by `GATEWAY_DB`; the rail cap counted once across processes |
| [GW-LEADER](endpoints/health.md#gw-leader) | health | one leader runs the background loops — the Postgres advisory-lock holder on a connection of its own, retried every `GATEWAY_LEADER_RETRY_S`; under SQLite the process; followers read the loops' results from the store |
| [GW-CATALOG-GO](endpoints/catalog.md#gw-catalog-go) | catalog | the Go catalog's refresh: the two vendor sources read on a schedule, the strict parse, the last good snapshot kept across a restart, what a fetch sends, the families |
| [GW-CATALOG-GO-PARSE](endpoints/catalog.md#gw-catalog-go-parse) | catalog | what the Go catalog's two reads say — the model's dialect, the page's limits, fees, peak hours and shares, the cost rows, the view's shape — and the policy's plan (no vendor fact in the policy) |
| [GW-CATALOG-OR](endpoints/catalog.md#gw-catalog-or) | catalog | the OpenRouter rail's registry — the weekly ranking ∩ AA-benched, each candidate's endpoints, the persisted snapshot, the view's `pinnable` / `floor` verdict per harness |
| [GW-CATALOG-OR-CANARY](endpoints/catalog.md#gw-catalog-or-canary) | catalog | the entry canary: a cell enters the order only after a clean, budget-capped canary ride pinned to it; a 429'd canary is no verdict (the cell backs off); the launcher's walk |
| [GW-CATALOG-CODEX](endpoints/catalog-codex.md#gw-catalog-codex) | catalog-codex | the codex account's model list as the `codex-models` wire record holds it — id, visibility and minimal client version per model; a refused record keeps the last good; no upstream read of its own · `⚑ gap`: no metric family |
| [GW-CATALOG-CODEX-CANARY](endpoints/catalog-codex.md#gw-catalog-codex-canary) | catalog-codex | the codex rail's entry canary: a codex id the view lists starts as `candidate` and becomes `eligible` once ONE canary session completes a clean turn through the gateway, under a declaration read from a file of its own; a weekly launcher rides the listed ids that are due, those never tried first |
| [GW-MODEL-VERSION](endpoints/catalog-anthropic.md#gw-model-version) | catalog-anthropic | the Claude version a session runs: an admission on the anthropic rail dispatches the family's newest benched version by its exact id (`claude/sonnet` → `claude-sonnet-5-6`), `GET /catalog/anthropic` shows each family's versions and the one dispatched, and `not_run` names who ran another |
| [GW-MODEL-REFUSAL](endpoints/catalog-anthropic.md#gw-model-refusal) | catalog-anthropic | a refused Claude version is held alone: the vendor's 404 on the dispatched id holds that version, the family's next session gets the version before it (the bare alias when all are held), the hold ends when the rail sees another Claude Code and the refusing one is gone for `session_ttl_s`, and a ride that ended on the refusal counts no strike |
| [GW-WIRE-RECORD](endpoints/wire.md#gw-wire-record) | wire | the recorder — each vendor read's latest answer per source, kept before its parser: `public` verbatim, `account` structure-only; a failed read, the bound, a restart; no credential in a record |
| [GW-WIRE-VIEW](endpoints/wire.md#gw-wire-view) | wire | the read-only door — `GET /wire` (provenance only) and `GET /wire/<source>` (the stored bytes, provenance in headers) |
| [GW-WIRE-PROBE](endpoints/wire.md#gw-wire-probe) | wire | the declared probe — a GET of a vendor endpoint the gateway does not call yet, read through the rail's credential lifecycle and recorded as an `account` source; the declarations file (`GATEWAY_WIRE`) is its one home, and the account class's key allowlist |
| [GW-WIRE-QUARRY](endpoints/wire.md#gw-wire-quarry) | wire | the quarry tool — `wire-quarry.py list / show / find / cut` reads the door and cuts a fixture with its provenance sidecar, no credential; `lint` refuses a fixture with neither a sidecar nor a baseline line · `⚑ gap`: ten vendor-shaped fixtures still have no sidecar (the baseline's `gap` lines, #5091) |
| [GW-MODEL-TIERS](endpoints/catalog.md#gw-model-tiers) | catalog | the deployed per-(rail, tier) model lists are derived from benchmark evidence (AA intelligence bands of the rail's best, cheapest per CLEAN ride first, capped) — a committed snapshot, its staleness alert, an equality check with undecided tiers; the Go price |
| [GW-RAIL-CHOICE](endpoints/catalog.md#gw-rail-choice) | catalog | the twin rule and the admission's rail choice between a model's twin cells on two rails, by cost per clean ride |
| [GW-ACCESS](access.md#gw-access) | access | role × rail: `dispatch` or `defer: role-rail-denied` per `roles.<role>.rails`; the inventory's other columns unenforced |
| [GW-CODEX-REFRESH](endpoints/openai-responses.md#gw-codex-refresh) | openai-responses | native Codex OAuth HTTP refresh transport (injectable; production wires it beside the SQLite store) |
| [GW-CODEX-CAPTURE](endpoints/openai-responses.md#gw-codex-capture) | openai-responses | the scoped four-boundary capture of a codex ride and its bundle, `GET /sessions/{id}/capture` |
| [GW-GIT-BROKER](endpoints/git-broker.md#gw-git-broker) | git-broker | the git tokens of loop pods and rides, from a process of its own: who may ask for which namespace, what the Secret must say, a blip (503) told apart from an absent token (404), the cache, the log and the counter |
