---
id: IF-BUDGET
use-cases: [UC-1]
schema: budget.schema.json
---
# What a ride may cost, and what is reserved for it

The gateway holds the credential of every rail, so the launcher mints no key. It reserves an amount
for a child of a funded Goal ([LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget)),
and this page sizes that amount. [`agents/estimate_budget.py`](../../../agents/estimate_budget.py) stays
the tool of the lanes that still mint a key (`retro-session.sh`, `research-fanout.sh`, the coordinator brief).

## What bounds a gateway ride

<a id="launch-budget-cr"></a>~~LAUNCH-BUDGET-CR~~, the per-session key of the old path, removed by
this item's pull request.

- **Time:** the pod's deadline, 14 400 s by default ([pod.md](pod.md) owns it).
- **Turns:** `--max-turns`, 200 by default, on the harnesses `goose` and `claude`, but for claude on a [command ride](glossary.md#command-ride), whose own text names it
  ([LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd) owns it); `opencode` and `codex` have no
  turn cap (unverified, no row).
- **Money, on the openrouter rail:** the stack's own key, which the gateway resolves
  ([GW-CRED-RESOLVE](../../../gateway/specs/endpoints/sessions.md#gw-cred-resolve)) and OpenRouter
  refuses past its weekly limit (`budgetUSD` on the project's `OpenRouterKey`). It is shared by all
  rides of the stack.
- **Capacity, on the subscription rails:** the rail's windows
  ([GW-SESSIONS-CAPACITY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-capacity)). Such a
  ride costs $0 against a Goal's `Budget:`.

No row of this page proves these bounds; each belongs to the page or claim named.

⚖ There is no money cap per ride. So one ride on the openrouter rail can spend what is left of its
stack's weekly limit. Not taken: a cap at the gateway, as an input of the admission; no gateway page
has one, and the per-session key that capped a ride on the old path goes with that path (#4822). No
operator ruling names a per-ride cap. The nearest one (2026-09-01,
[chainless-redesign.md §The cost rethink](../../../docs/agents/chainless-redesign.md#the-cost-rethink--subscription-fair-scheduling-operator-direction-2026-08-13))
is about counting cost and about the loop's control, and it is conditional: "tokens spent on finer
worker-side counting have no ROI — do not build there. Until Goals meter coordination + review cost …
the count caps (ROUNDS_MAX and siblings) therefore REMAIN the loop control". Budgets on the
subscriptions are FU-180's.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-BUDGET-ESTIMATE](#launch-budget-estimate) | `input`, `estimate`, `child_item` | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-BUDGET-ESTIMATE](#launch-budget-estimate) | the estimate | 🚧 WIP → #5124 (every row of "Estimate and tier" and "What a launcher reserves for a child" runs locally as a case against islands/launch/src/launch/budget_estimate.py and is compared with agents/estimate_budget.py, every difference ruled in islands/launch/tests/compare/estimate-budget.rulings.tsv; nothing published; the 8 rows of "What a child's item gives" are cases sourced from this page, passing locally against islands/launch/src/launch/budget_estimate.py; the goal step of [LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget) takes each child's cap from it) |

## The estimate

### LAUNCH-BUDGET-ESTIMATE

`estimate = rounds × requests per round × context tokens × price × (1 − cache hit) / 1 000 000`, in
dollars, with the price in dollars per million input tokens. The issue's size in tokens is its
characters divided by 4, rounded down: below 500 tokens a round is 50 requests, below 2 000 it is 90,
else 160. ⚖ `rounds` is 3, `context tokens` 50 000 (sized from measured worker transcripts) and
`cache hit` 0 unless the caller gives one, the worst case.

The tier is the first of `xs`, `sm`, `md`, `lg` whose ceiling is not below twice the estimate (⚖ 2.0:
too large a reservation is given back when the ride settles, too small a one lets a Goal overspend).
The ceilings are $0.25, $0.50, $1.00 and $2.00, and the caps, which are what is reserved, $0.50,
$1.00, $2.00 and $4.00. Above the last ceiling the tier is `lg`, the cap $4.00, and `escalate` is
true. An `agent-budget/<tier>` label sets the tier whatever the estimate, and never escalates; a label
that names no tier is an error, and no estimate is given — what a launcher then reserves for a child is in "A child's size and label".

⚖ **The launcher names no model, so it reserves at one price: $0.025 per million.** That is what the
old launcher's default model costs in its price registry ($0.0252 on 2026-12-23), so a child's
reservation stays what it is today. Not taken: the $1.0 the old estimator assumes for an unknown
model, which reserves $4 for the smallest issue; $0, since a worker may still ride the paid rail; and
asking the gateway, which decides the rail only at the admission, after the Goal gate.

**A child's size and label.** For a child of a funded Goal the launcher takes both inputs from the child's item in the sub-issue read that gave it ([LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget), "The walk of the goal's descendants"). `issue_chars` is the number of characters of the item's `body`. ⚖ It is 0 when the `body` is `null` or the item has none: GitHub gives `null` for an issue with an empty body. Not taken: such a child as one that cannot be sized. The label is the first name in the item's `labels` list that starts `agent-budget/`, and none when no name does. ⚖ The first wins where an item carries two. Not taken: the larger tier of the two; the old `goal-budget.sh` takes the first too.

⚖ **A child that cannot be sized is reserved the largest cap, $4.00**: an item whose `body` is neither a text nor `null`, for which no estimate is asked, and an item whose label names no tier, the error of "Estimate and tier". Not taken: $0 for such a label, what the old `goal-budget.sh` charges — it reads its estimator's refusal as no cap —, which lets a mistyped label take a child out of the sum; the estimate without the label, which sets aside a label somebody wrote to change the reservation; and a refusal of the dispatch, which stops a Goal's work for one label.

No price registry, model table or model id is read here.

**World:** `launcher-vars`, the row's cells are the whole input.

#### Estimate and tier

Legend: `issue_chars` / `price` = the inputs; `rpr?` = requests per round; `estimate?` = USD;
`tier?` / `cap?` / `escalate?` = the pick; `error` in every expected cell = the label is refused and
no estimate is given. `rounds` 3 and `context_tokens` 50 000 throughout. `cache_hit` = the cache hit the caller gives; `label` = the issue's `agent-budget/*` label (`—` = it has none).

| description | world | issue_chars | price | cache_hit | label | rpr? | estimate? | tier? | cap? | escalate? |
|---|---|---|---|---|---|---|---|---|---|---|
| a one-liner on a cheap model | launcher-vars | 400 | 0.01 | 0 | — | 50 | 0.075 | xs | 0.50 | false |
| a one-liner at $0.02/M | launcher-vars | 400 | 0.02 | 0 | — | 50 | 0.15 | sm | 1.00 | false |
| a one-liner at $0.10/M | launcher-vars | 400 | 0.10 | 0 | — | 50 | 0.75 | lg | 4.00 | false |
| a normal fix past the top ceiling | launcher-vars | 4000 | 0.10 | 0 | — | 90 | 1.35 | lg | 4.00 | true |
| a multi-file change at $1.0/M | launcher-vars | 12000 | 1.0 | 0 | — | 160 | 24.0 | lg | 4.00 | true |
| a label forces the tier | launcher-vars | 400 | 0.10 | 0 | `agent-budget/sm` | 50 | 0.75 | sm | 1.00 | false |
| a measured cache hit ⚖ | launcher-vars | 400 | 0.10 | 0.9 | — | 50 | 0.075 | xs | 0.50 | false |
| a label that names no tier | launcher-vars | 400 | 0.10 | 0 | `agent-budget/huge` | error | error | error | error | error |

#### What a launcher reserves for a child

Legend: `issue_chars` = the size of the child's body; the price is the launcher's, $0.025, `cache_hit` 0;
`label` = the child's `agent-budget/*` label (`—` = none); expected cells as in "Estimate and tier";
`cap?` is what the Goal gate reserves.

| description | world | issue_chars | label | rpr? | estimate? | tier? | cap? | escalate? |
|---|---|---|---|---|---|---|---|---|
| the largest one-liner ⚖ | launcher-vars | 1999 | — | 50 | 0.1875 | sm | 1.00 | false |
| the smallest normal fix ⚖ | launcher-vars | 2000 | — | 90 | 0.3375 | md | 2.00 | false |
| the largest normal fix ⚖ | launcher-vars | 7999 | — | 90 | 0.3375 | md | 2.00 | false |
| the smallest multi-file change ⚖ | launcher-vars | 8000 | — | 160 | 0.6 | lg | 4.00 | false |
| a labelled child is reserved its tier's cap | launcher-vars | 12000 | `agent-budget/xs` | 160 | 0.6 | xs | 0.50 | false |

#### What a child's item gives

Legend: `body` = the `body` of the child's item (`a text of <n> characters`; `null`; `absent` = the item has no `body`; `the number 7` = a JSON number); `labels` = the names in the item's `labels` list, in the list's order, joined by `, ` (`none` = an empty list); `issue_chars?` and `label?` = what the estimate is asked with (`none` in `label?` = no label; `—` in both = no estimate is asked); `cap?` = what the Goal gate reserves for the child, in dollars. The price is the launcher's, $0.025, and `cache_hit` 0.

| description | world | body | labels | issue_chars? | label? | cap? |
|---|---|---|---|---|---|---|
| a child is sized by its body | launcher-vars | a text of 1 999 characters | `agent-fix`, `agent/queued` | 1999 | none | 1.00 |
| a longer body reserves more | launcher-vars | a text of 8 000 characters | none | 8000 | none | 4.00 |
| a null body is an empty one ⚖ | launcher-vars | `null` | none | 0 | none | 1.00 |
| an item with no body ⚖ | launcher-vars | absent | none | 0 | none | 1.00 |
| the budget label among the others | launcher-vars | a text of 12 000 characters | `agent-fix`, `agent-budget/xs`, `agent/queued` | 12000 | `agent-budget/xs` | 0.50 |
| the first of two budget labels ⚖ | launcher-vars | a text of 400 characters | `agent-budget/xs`, `agent-budget/lg` | 400 | `agent-budget/xs` | 0.50 |
| a label that names no tier reserves the largest cap ⚖ | launcher-vars | a text of 400 characters | `agent-budget/huge` | 400 | `agent-budget/huge` | 4.00 |
| a body that is no text reserves the largest cap ⚖ | launcher-vars | the number 7 | none | — | — | 4.00 |
