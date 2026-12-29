---
id: EP-CATALOG-CODEX
use-cases: [UC-1]
schema: catalog-codex.schema.json
---
# GET /catalog/codex — the enrolled codex account's model list, read from the wire record

*What models the enrolled ChatGPT account offers.* The [Go](catalog.md#gw-catalog-go) and
[OpenRouter](catalog.md#gw-catalog-or) rails have a `/catalog/<rail>` view of their vendor facts; the codex
rail's list is the account's own `GET /models` answer, which the gateway already reads as the declared
`codex-models` probe ([GW-WIRE-PROBE](wire.md#gw-wire-probe)) and keeps as a
[wire record](../glossary.md#wire-record) ([GW-WIRE-RECORD](wire.md#gw-wire-record)). This page owns the parse of that record into a view ([GW-CATALOG-CODEX](#gw-catalog-codex)) and the codex rail's entry canary, whose states the view shows ([GW-CATALOG-CODEX-CANARY](#gw-catalog-codex-canary)); like `/catalog/opencode` it takes no credential and returns none.

## Interface — the machine half

**[`catalog-codex.schema.json`](catalog-codex.schema.json)** holds the view's shape (`output`), a model row
(`$defs.model_row`) and the `source` block (`$defs.source_state`). No error codes: the view always answers 200
(no snapshot = empty rows, never an error).

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-CATALOG-CODEX](#gw-catalog-codex) | `output`, `$defs.model_row`, `$defs.source_state` | — | v0 — `⚑ gap`, see the index |
| [GW-CATALOG-CODEX-CANARY](#gw-catalog-codex-canary) | `$defs.model_row` (`state`, `class`, `retry_at`, `last_tried_at`), `output.canary`; sessions.schema.json `post.input.canary` (unchanged and not annotated for this requirement: its `x-requirements` stay `GW-SESSIONS-ADMIT`, `GW-CATALOG-OR-CANARY`; `provider: codex` names this rail) + the defer reasons `canary-budget`, `canary-not-due`, `not-in-catalog` | `malformed-body` (a canary from another role) | v0 |

## Flow overview

```mermaid
flowchart LR
  P["the codex-models probe\n(the declarations file)"] --> R[("wire record\ncodex-models")]
  R --> C{"record's fetched_at\n≠ the snapshot's?"}
  C -->|yes| Q{"parses?"}
  Q -->|yes| S[("parsed snapshot\n(the store)")]
  Q -->|no| K["snapshot kept\nlast_outcome parse-failed"]
  C -->|no| S
  S --> V["GET /catalog/codex"]
  S --> A{"POST /sessions\ncanary: {codex/id, codex}"}
  A -->|admitted, clean turn| E[("id eligible")]
  A -->|struck| X[("id excluded\nuntil retry_at")]
  A -->|last request a 429| B[("id backs off\nstays candidate")]
  E --> V
  X --> V
  B --> V
  click A href "#gw-catalog-codex-canary" "GW-CATALOG-CODEX-CANARY" _self
  click R href "#gw-catalog-codex" "GW-CATALOG-CODEX" _self
  click Q href "#a-record-the-parser-refuses-keeps-the-last-good" "A record the parser refuses keeps the last good" _self
  click V href "#the-views-shape-codex" "The view's shape" _self
```

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-CATALOG-CODEX](#gw-catalog-codex) | the codex catalog | `⚑ gap (2026-11-29, PR #3867 → work #4041)`: the leg has no metric family; a refused record shows on the view's `last_outcome` only |
| [GW-CATALOG-CODEX-CANARY](#gw-catalog-codex-canary) | the codex catalog | — |

### GW-CATALOG-CODEX

`GET /catalog/codex` always answers 200, asks for no credential and returns none. The leg makes no upstream
read and holds no credential ⚖: its only vendor input is the `codex-models` wire record as the store holds it, so the view shows no vendor string that the allowlist in force at the record's read did not keep; the canary fields (each row's `state`, `class`, `retry_at`, `last_tried_at` and the view's `canary` block) are the gateway's own ([GW-CATALOG-CODEX-CANARY](#gw-catalog-codex-canary)).

The leg keeps a parsed snapshot in the store: the model rows and the `fetched_at` of the record they were
parsed from. On every read it compares the record's `fetched_at` with the snapshot's (the time changes whenever
the stored answer does; the record's `sha256` is the vendor's raw digest and does not change when only the
allowlist does). Different, or no snapshot yet: it parses the record — a record that parses replaces the
snapshot and sets `last_outcome` `ok`; a record the parser refuses leaves the snapshot as it was and sets
`last_outcome` `parse-failed`. Equal: nothing is parsed and `last_outcome` is `ok`. No kept answer on file — no
`codex-models` row at all, or a row that holds only a recorded failure (the state the door answers
`404 wire-not-recorded`) — the snapshot stays and `last_outcome` is `not-recorded`. The snapshot survives a
restart.

The parser is strict on what it reads and blind to the rest: the record is an object whose `models` is a
non-empty list; every entry is an object whose `slug`, `visibility` and `minimal_client_version` are non-empty
strings; every other key is ignored. One entry that fails refuses the whole record. A `{"len": n}` in place of
one of the three strings is a refused shape. An empty `models` list is refused ⚖.

A model row is `id` (the entry's `slug`), `visibility` and `minimal_client_version`, each verbatim, plus the canary's `state`, `class`, `retry_at` and `last_tried_at` ([GW-CATALOG-CODEX-CANARY](#gw-catalog-codex-canary)), rows in the record's order; the view also carries the `canary` block. `visibility` is not an enumeration: a value never seen before is shown as recorded ⚖. A hidden
model is a row like any other ⚖. `source` is `source` (`codex-models`), `fetched_at` (the snapshot's; `null`
with no snapshot), `age_s` (the clock minus `fetched_at`; `null` with no snapshot), `models` (the snapshot's
row count) and `last_outcome`.

Unverified — expected to hold, no row yet: an equal `fetched_at` parses nothing; a snapshot stays when the
record's row is gone; the view shows no string the allowlist did not keep.

**World: [policy-codex](../worlds/README.md#policy-worlds)** — the codex rail declared, the `codex-models` record
on file as each row says.

#### The record becomes the view

Legend: `snapshot` = the parsed snapshot in the store before the call (`none`, or its rows and the `fetched_at` of
the record they were parsed from); `record` = the `codex-models` wire record on file, its body and its
`fetched_at`; `at` = the clock at `GET /catalog/codex`; `models?` = the view's rows in order, each
`id · visibility · minimal_client_version`; `tests/fixtures/codex-catalog/models.json` = the recorded account answer's `models` list, cut from the door, eight entries in this order, as slug · visibility · minimal_client_version: gpt-reserve · hide · 0.144.0, gpt-6-astra · list · 0.153.0, gpt-6-sol · list · 0.155.0, gpt-6-luna · list · 0.155.0, gpt-5.6-sol · list · 0.144.0, gpt-5.6-terra · list · 0.144.0, gpt-5.6-luna · list · 0.144.0, codex-auto-review · hide · 0.98.0.

| description | snapshot | record | at | last_outcome? | fetched_at? | age_s? | models? |
|---|---|---|---|---|---|---|---|
| a recorded answer becomes the view | none | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0", "priority": 1, "display_name": {"len": 5}}, {"slug": "m-b", "visibility": "list", "minimal_client_version": "0.155.0", "priority": 2, "display_name": {"len": 7}}]}`, fetched T0 | T0 + 60 s | `ok` | T0 | 60 | `m-a · list · 0.144.0`, `m-b · list · 0.155.0` |
| a hidden model is kept and marked, never dropped ⚖ | none | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}, {"slug": "m-h", "visibility": "hide", "minimal_client_version": "0.98.0"}]}`, fetched T0 | T0 + 60 s | `ok` | T0 | 60 | `m-a · list · 0.144.0`, `m-h · hide · 0.98.0` |
| a visibility never seen before is shown as recorded ⚖ | none | `{"models": [{"slug": "m-a", "visibility": "preview", "minimal_client_version": "0.144.0"}]}`, fetched T0 | T0 + 60 s | `ok` | T0 | 60 | `m-a · preview · 0.144.0` |
| a newer record replaces the snapshot | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-c", "visibility": "list", "minimal_client_version": "0.155.0"}]}`, fetched T0 + 21600 s | T0 + 21660 s | `ok` | T0 + 21600 s | 60 | `m-c · list · 0.155.0` |
| an unchanged record shows the same rows at a later read | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}]}`, fetched T0 | T0 + 3600 s | `ok` | T0 | 3600 | `m-a · list · 0.144.0` |
| the recorded account answer parses | none | `{"models": <tests/fixtures/codex-catalog/models.json>}`, fetched T0 | T0 + 60 s | `ok` | T0 | 60 | `gpt-reserve · hide · 0.144.0`, `gpt-6-astra · list · 0.153.0`, `gpt-6-sol · list · 0.155.0`, `gpt-6-luna · list · 0.155.0`, `gpt-5.6-sol · list · 0.144.0`, `gpt-5.6-terra · list · 0.144.0`, `gpt-5.6-luna · list · 0.144.0`, `codex-auto-review · hide · 0.98.0` |

#### A record the parser refuses keeps the last good

Legend: `snapshot` and `record` as above; `none` under `record` = no `codex-models` row on file;
`no kept answer; last_error …` = a `codex-models` row that holds a failure and no answer; `models?` as above,
`none` = no row.

| description | snapshot | record | last_outcome? | fetched_at? | models? |
|---|---|---|---|---|---|
| a kept string that became a length is a parse failure ⚖ | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": {"len": 3}, "visibility": "list", "minimal_client_version": "0.144.0"}]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a length under the visibility is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-a", "visibility": {"len": 4}, "minimal_client_version": "0.144.0"}]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a length under the minimal client version is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": {"len": 6}}]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| an empty string is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-a", "visibility": "", "minimal_client_version": "0.144.0"}]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a model without its visibility refuses the whole record | `m-a · list · 0.144.0`, fetched T0 | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}, {"slug": "m-b", "minimal_client_version": "0.155.0"}]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| an entry that is no object is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"models": ["m-a"]}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a models that is no list is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"models": {"m-a": "list"}}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a record that is no object is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `["m-a"]`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| an answer without `models` is a parse failure | `m-a · list · 0.144.0`, fetched T0 | `{"data": []}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| an empty list is refused, the last good stands ⚖ | `m-a · list · 0.144.0`, fetched T0 | `{"models": []}`, fetched T0 + 21600 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |
| a refused first record leaves an empty view | none | `{"data": []}`, fetched T0 | `parse-failed` | `null` | none |
| no record is not an error ⚖ | none | none | `not-recorded` | `null` | none |
| a source with only a recorded failure is not recorded ⚖ | none | no kept answer; `last_error` `status 503` at T0 | `not-recorded` | `null` | none |

#### Kept across a restart (codex)

Legend: `stored` = what the store holds when gateway #2 starts — the parsed snapshot and the wire record;
`restart_at` = when #2 starts, and the clock at its first `GET /catalog/codex`.

| description | stored | restart_at | last_outcome? | fetched_at? | models? |
|---|---|---|---|---|---|
| after a restart an unchanged record shows the same rows | snapshot `m-a · list · 0.144.0`, fetched T0; the record on file is `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}]}`, fetched T0 | T0 + 3600 s | `ok` | T0 | `m-a · list · 0.144.0` |
| after a restart a refused record still shows the last good | snapshot `m-a · list · 0.144.0`, fetched T0; the record on file is `{"data": []}`, fetched T0 + 21600 s | T0 + 21700 s | `parse-failed` | T0 | `m-a · list · 0.144.0` |

#### No read of its own

Legend: `record` as above; `calls` = the requests made, and the credential they carry; `status?` = each call's
status; `models_requests?` = the `GET {CODEX_UPSTREAM}/models` requests the fake codex upstream received during
the row.

| description | record | calls | status? | models_requests? |
|---|---|---|---|---|
| the view reads the store, never the vendor ⚖ | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}]}`, fetched T0 | `GET /catalog/codex` twice, no token | `200`, `200` | `0` |
| no record, no credential, still 200 | none | `GET /catalog/codex`, no token | `200` | `0` |

#### The view's shape (codex)

Legend (the wording of [catalog.md §The view's shape (Go)](catalog.md#the-views-shape-go)): `shape?` = `exactly the
schema's required keys` when the view's keys, each model row's and `source`'s equal the `required` sets of
`catalog-codex.schema.json` `output`; else the difference.

| description | record | shape? |
|---|---|---|
| the view's shape is the schema's | `{"models": [{"slug": "m-a", "visibility": "list", "minimal_client_version": "0.144.0"}]}`, fetched T0 | exactly the schema's required keys |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-CODEX.md"

</details>

### GW-CATALOG-CODEX-CANARY

*A codex id enters the candidates on one clean turn through the gateway.* The codex rail's twin of
[GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary), copied where this rail does not differ; ⚖ marks each
place it does. [GW-MODEL-TIERS §The rulings](catalog.md#gw-model-tiers) makes the codex candidates the enrolled
account's model evidence: its catalog ([GW-CATALOG-CODEX](#gw-catalog-codex)) plus one completed turn per id; this
requirement is the turn half.

**The declaration** is a file of its own, the one `GATEWAY_CODEX_CANARY` names (never `policy.json`, never code ⚖; the
world is [codex-canary](../worlds/README.md#policy-worlds)): `role`, `harness`, `max_per_refresh`, `cooldown_s`,
`backoff_s` and `backoff_max_s`. The cap is a count per catalog refresh, and the declaration owns it (the world's is 1; the deployed one is 3, so that one weekly run can catch up on a vendor release of several ids: operator ruling 2026-12-23, homelab#4054); the rail is unpriced, so there is no `usd_per_day` ⚖. No file, a missing path or an empty file means no
declaration is loaded: every codex canary then defers `canary-budget`, so a gateway deployed without one sends upstream
exactly what it sent before. A malformed file refuses to start.

**The cell** ⚖ is the id alone. A session is admitted by `POST /sessions` with `canary: {model, provider}`; the literal
`provider: "codex"` is what makes it a codex canary and its `model` must be `codex/<view id>`. Any other provider is an
openrouter canary, as before.

**The state** of an id is `candidate`, `eligible` or `excluded`. An id new to the view is `candidate`. An id is
`eligible` without a canary ⚖ when the outcome store holds at least one `clean` judged ride on rail `codex` for it (the
store keys a ride by its session's rail and model, and a codex session's model is `codex/<id>`, so view id `m-e` is
looked up as rail `codex`, model `codex/m-e`): these are the ids that already ride. A hidden id with no clean judged ride is shown `candidate` like
any other ⚖; the fourth check below never admits its canary, so it stays `candidate`. One that rode clean before the vendor hid it is `eligible`, and its visibility alone keeps it out of the candidates ([GW-MODEL-TIERS §The codex candidates](catalog.md#the-codex-candidates)). A canary session's own `clean` counts here only when it counts as a verdict below.

**The verdict** is the canary session's outcome, checked against how the ride ended: a strike on any other ride never excludes an id ⚖. How it ended is the session's LAST request as the gateway recorded it ([GW-RAIL-CODEX](openai-responses.md#gw-rail-codex) says how a request ends). A ride makes several requests, and an early success says nothing about a later failure. ⚖ The reporter is a launcher that reads an exit status, so its `clean` is not enough alone.

- The last request `completed`, outcome `clean`: the id is `eligible`.
- The last request was answered 429: no verdict, whatever is reported ⚖. The id stays `candidate` with `retry_at` the 429's time plus `backoff_s`, the step doubling per consecutive 429'd canary up to `backoff_max_s`, and that session is not counted in the window. This holds after an earlier completed request too: the ride was cut short, so it proved nothing (the alternative, `eligible` on any completed request, is the fault this rule removes).
- The last request ended any other way, or none is recorded, and the outcome is `clean`: no verdict ⚖. The id stays `candidate`, `retry_at` `null`, the session counted. The report and the record disagree; the alternative, `excluded`, would punish an id for a request that was recorded late, after a store outage.
- A strike, unless the last request was a 429: `excluded`, `class` the strike's class and `retry_at` the outcome's time plus `cooldown_s`; at `retry_at` itself the id is `candidate` again, `class` and `retry_at` back to `null` ⚖.

The check is made when the outcome is reported, on the requests recorded by then (a failed last request still waiting in another replica's buffer after a store outage is missed: unverified — accepted, the window is seconds). ⚖ A canary judged before the gateway recorded how requests end keeps its verdict (the alternative, judging it again without the fact, would drop ids that work). Any verdict clears `retry_at` and the step. The states, how each request ended, `last_tried_at` and the window's count are kept in the store and survive a restart (the two in the middle: unverified — no row restarts between the ride and the report).

**The snapshot an admission reads.** Before the fourth check, a codex canary admission makes
[GW-CATALOG-CODEX](#gw-catalog-codex)'s own read of the record — the record's `fetched_at` against the snapshot's, a newer
record that parses replacing the snapshot — leaving the snapshot and `last_outcome` as a `GET /catalog/codex` at that
instant would leave them. So the ids and the window never wait for someone to read the view.

**The admission checks, in this order:**

1. The policy declares no codex rail → defer `not-in-catalog` ⚖ (no codex cell exists; so in `policy-default` a
   well-formed canary still defers `not-in-catalog`, as [GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit) says).
2. No declaration loaded → defer `canary-budget`, whatever the role ⚖.
3. A role other than the declaration's → 400 `malformed-body`.
4. An id the view lacks, or one whose visibility is not `list` → defer `not-in-catalog` ⚖.
5. An id that is not a candidate, or a candidate before its `retry_at` → defer `canary-not-due`.
6. The window already holds `max_per_refresh` admissions → defer `canary-budget`.
7. Then the headroom verdict ([GW-CODEX-ADMISSION](openai-responses.md#gw-codex-admission)), the credential and
   `max_sessions`, as for any codex admission.

**`retry_after_s`.** For checks 2, 4 and 6, and for an `eligible` id at check 5, it is the seconds from the ask to the next
refresh, where the next refresh is the snapshot's `fetched_at` plus the `codex-models` probe's `interval_s`
([GW-WIRE-PROBE](wire.md#gw-wire-probe); 21600 in `wire-codex`); when that instant has already passed (the probe is
late) it is the policy's `defer_retry_s` (60, the loader's default) ⚖. For check 1 it is `defer_retry_s`. For an excluded
or backed-off id at check 5 it is the seconds to its `retry_at`. Check 7's defers carry their own: GW-CODEX-ADMISSION's
for headroom, `defer_retry_s` for `credential-unresolved` and `rail-capacity`.

**The window** ⚖ starts at the snapshot's `fetched_at`, so each parsed record opens the next one. `admitted_this_refresh`
is the canary sessions on rail `codex` admitted since then, minus the ones whose 429 was the last word. It lives in the
store, as on openrouter.

**The dispatched session** has rail `codex`, model `codex/<id>`, wire id `<id>`, and the declaration's harness.

**The view.** Each model row carries `state`, `class` (the excluding strike's class, else `null`), `retry_at` (the cooldown's or the backoff's end, else `null`) and `last_tried_at` (when the id's latest canary was admitted, whatever came of it; `null` for an id never tried). A `candidate` with a `last_tried_at` was tried and has not passed. The view's `canary` block is `declared` (a declaration is loaded),
`max_per_refresh` (the declaration's; `null` with none) and `admitted_this_refresh` (the window's count; 0 with no
declaration, since nothing is admitted).

**World: [policy-codex](../worlds/README.md#policy-worlds) · [wire-codex](../worlds/README.md#policy-worlds) ·
[codex-canary](../worlds/README.md#policy-worlds)** (the one row that says `policy-default` runs in that world instead).

Legend, every table: T0 = the `codex-models` record's `fetched_at`. The record lists `m-n`, `m-g`, `m-e` and `m-f`, each
with visibility `list`, and `m-h` with visibility `hide`. The outcome store holds `codex/m-e`: 3 clean of 3 judged, and
`codex/m-f`: 0 clean of 2 judged (both `harness-gave-up`). No canary session has been admitted since T0 unless a row says
otherwise. Asks are at T0 + 60 s unless a row says otherwise. Headroom is `20 % / 64 %` (admit) unless a row says
otherwise. The codex credential resolves and no other session is active unless a row says otherwise. `decision?` / `reason?` / `retry_after_s?` are the admission answer's fields (`none` = absent).

#### Admitting a codex canary

| description | declaration | role | canary | headroom | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|
| a candidate id on the view is admitted though no policy list names it | codex-canary | prober | {codex/m-n, codex} | 20 % / 64 % | dispatch | none | none |
| the canary role is the declaration's | codex-canary | worker | {codex/m-n, codex} | 20 % / 64 % | 400 | malformed-body | none |
| an id the view does not list | codex-canary | prober | {codex/m-x, codex} | 20 % / 64 % | defer | not-in-catalog | 21540 |
| a hidden id is never canaried ⚖ | codex-canary | prober | {codex/m-h, codex} | 20 % / 64 % | defer | not-in-catalog | 21540 |
| an id that already rides clean is not due ⚖ | codex-canary | prober | {codex/m-e, codex} | 20 % / 64 % | defer | canary-not-due | 21540 |
| the account's headroom outranks the canary ⚖ | codex-canary | prober | {codex/m-n, codex} | 96 % / 64 %, the 5h window resetting 1000 s after the ask | defer | quota-limited | 1000 |
| no declaration, no canary ⚖ | none | prober | {codex/m-n, codex} | 20 % / 64 % | defer | canary-budget | 21540 |

#### Not due, or held by the rail

Legend: the canary is `{codex/m-n, codex}` from role `prober`; `arranged` = what else the row sets up; `at` = when the ask comes; a `revoked` credential record does not resolve (`credential-unresolved`).

| description | arranged | at | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|
| an excluded id is not due inside its cooldown | a canary on m-n admitted at T0 + 60 s, outcome strike `harness-gave-up` at T0 + 60 s | T0 + 3600 s | defer | canary-not-due | 82860 |
| a backed-off id is not due until its retry_at | a canary on m-n admitted at T0 + 60 s, its turn answered 429 at T0 + 60 s, no outcome | T0 + 1860 s | defer | canary-not-due | 1800 |
| the rail's session cap still applies to a canary | 2 codex sessions from role `worker` active, neither a canary (`max_sessions` 2) | T0 + 60 s | defer | rail-capacity | 60 |
| a canary needs the rail's credential | the codex credential record `revoked` | T0 + 60 s | defer | credential-unresolved | 60 |
| with no codex rail a codex canary names no cell ⚖ | world `policy-default` (no codex rail), no declaration | T0 + 60 s | defer | not-in-catalog | 60 |

#### What a codex canary session is

| description | canary | rail? | model? | harness? |
|---|---|---|---|---|
| the session rides the catalog id on the codex rail with the declared harness | {codex/m-n, codex} | codex | codex/m-n | codex |

#### The verdict (codex)

Legend: `rides` = what happens on the canary session for `m-n`, which was admitted at T0 + 60 s. Its turn and its outcome
both come at T0 + 60 s unless the cell says otherwise. `state?` / `class?` / `retry_at?` = `m-n`'s view row after the
rides. `admitted?` = `canary.admitted_this_refresh` after the rides.

| description | rides | state? | class? | retry_at? | admitted? |
|---|---|---|---|---|---|
| a clean canary makes the id eligible | its one request ends completed; outcome `clean` | eligible | null | null | 1 |
| a struck canary excludes it, with the class ⚖ | its turn answers 200; outcome strike `harness-gave-up` | excluded | harness-gave-up | T0 + 86460 s | 1 |
| an excluded id is a candidate again at its retry_at ⚖ | struck as above; the view read at T0 + 86460 s | candidate | null | null | 1 |
| a 429'd canary is no verdict: the id backs off ⚖ | its turn answers 429; no outcome | candidate | null | T0 + 3660 s | 0 |
| a verdict resets the backoff | a 429'd canary at T0 + 60 s, then a canary at T0 + 3660 s whose one request ends completed and whose outcome is `clean` | eligible | null | null | 1 |

#### How the ride ended

Legend: `requests` = how each request of `m-n`'s canary ended, in order (`completed`, `failed`, `incomplete` = answered 200, the stream's terminal event `response.completed`, `response.failed`, `response.incomplete`; `429` = answered 429; `none` = it made no request). `outcome` = what is reported after them (`none` = nothing). The canary is admitted at T0 + 60 s and all of it happens at that instant; `state?`, `class?`, `retry_at?`, `admitted?` as in §The verdict (codex); `last_tried?` = `m-n`'s `last_tried_at`.

| description | requests | outcome | state? | class? | retry_at? | last_tried? | admitted? |
|---|---|---|---|---|---|---|---|
| every request completed: eligible | completed, completed | clean | eligible | null | null | T0 + 60 s | 1 |
| the first completes and the last fails: a reported clean is no pass ⚖ | completed, failed | clean | candidate | null | null | T0 + 60 s | 1 |
| none completes: a reported clean is no pass | failed | clean | candidate | null | null | T0 + 60 s | 1 |
| an incomplete last answer is no pass | completed, incomplete | clean | candidate | null | null | T0 + 60 s | 1 |
| a failure the ride recovered from does not count ⚖ | failed, completed | clean | eligible | null | null | T0 + 60 s | 1 |
| a clean with no request recorded is no pass ⚖ | none | clean | candidate | null | null | T0 + 60 s | 1 |
| a 429 last is no verdict, though an earlier request completed ⚖ | completed, 429 | clean | candidate | null | T0 + 3660 s | T0 + 60 s | 0 |
| a 429 the ride got past does not count | 429, completed | clean | eligible | null | null | T0 + 60 s | 1 |
| a strike after a 429 last is no verdict either ⚖ | 429 | harness-gave-up | candidate | null | T0 + 3660 s | T0 + 60 s | 0 |
| a strike on a ride that got past its 429 excludes ⚖ | 429, completed | harness-gave-up | excluded | harness-gave-up | T0 + 86460 s | T0 + 60 s | 1 |
| a ride nobody reports is a try without a verdict | completed, failed | none | candidate | null | null | T0 + 60 s | 1 |

And one table for the ids around it. Legend: `before` = what the store holds for `m-n`, and no canary is admitted in the row.

| description | before | state? | last_tried? |
|---|---|---|---|
| an id never tried | nothing | candidate | null |
| a verdict from before the gateway recorded how requests end stands ⚖ | a canary admitted at T0 − 86400 s, reported `clean`, its requests on file without how they ended | eligible | T0 − 86400 s |

#### An id that already rides

| description | id | state? |
|---|---|---|
| an id with a clean judged ride is eligible without a canary ⚖ | m-e (3 clean of 3 judged) | eligible |
| an id with judged rides and none clean stays a candidate ⚖ | m-f (0 clean of 2 judged) | candidate |

#### The cap (codex)

Legend: `before` = the canary sessions admitted since T0 when the ask for `m-n` comes. `then` = what happens between those
sessions and the ask; no `GET /catalog/codex` is made in any row. `at` = when the ask comes. `admitted?` =
`canary.admitted_this_refresh` after the ask. `—` under `then` = nothing.

| description | before | then | at | decision? | reason? | retry_after_s? | admitted? |
|---|---|---|---|---|---|---|---|
| the cap is a count per refresh, never a price ⚖ | 1 (on m-g, still riding) | — | T0 + 60 s | defer | canary-budget | 21540 | 1 |
| a 429'd canary consumes no admission ⚖ | 1 (on m-g: its turn answered 429, no outcome) | — | T0 + 60 s | dispatch | none | none | 1 |
| a restart inside the window keeps the count ⚖ | 1 (on m-g, still riding) | a pod roll at T0 + 3600 s | T0 + 3660 s | defer | canary-budget | 17940 | 1 |
| the next record opens the next window, with no view read between ⚖ | 1 (on m-g, still riding) | a record fetched at T0 + 21600 s, listing the same five ids, is on file | T0 + 21660 s | dispatch | none | none | 1 |
| a late probe keeps the window closed and the retry short ⚖ | 1 (on m-g, still riding) | no record newer than T0 | T0 + 21700 s | defer | canary-budget | 60 | 1 |

#### The launcher (codex)

`scripts/canary-codex.sh` reads the view and rides the ids that are due until the window's cap is reached. Due = visibility `list`, state `candidate`, and `retry_at` null or past (a past one: unverified — expected to be due). ⚖ Ids never tried (`last_tried_at` null) go first, newest first; ids tried before follow, the one tried longest ago first. Ids tried at the same time keep the view's order. So a failing id never keeps a new one waiting, and every due id is reached: with `n` ids never tried and a cap of 3, the last of them in run `n ÷ 3`, rounded up, unless newer ones arrive. The alternative, newest first alone, would give the same three failing ids every run. ⚖ Newest = the highest version number in the id (`gpt-6.2-sol` → 6.2), compared by number; ids of one version keep the view's order, and an id with no number comes last. The view carries no release date; the alternative, the record's order alone, is the vendor's to change. It asks for at most `max_per_refresh` − `admitted_this_refresh` rides.

The gateway stays the judge. Its own defer is printed and ends the run (unverified — expected; the rows ride nothing). ⚖ A busy rail is such a defer: the week's remaining ids wait for the next run, since nothing is lost but time.

⚖ The exit code says whether the question was asked. 0: nothing was due, the gateway deferred, or every ride got under way, whatever its verdict, because the view keeps the answer. Not 0: the view cannot be read, it shows `declared: false`, an admission was refused or got no answer, or a ride's pod never started (the last two: unverified — expected; the rows ride nothing).

⚖ A CronWorkflow (`argocd/resources/agent-gateway/`) runs it once a week (operator ruling 2026-12-23, homelab#4054), on Tuesday, after Monday's weekly image rebuild, so that a new id meets the newest codex client. A week with no due id spends nothing. An id that failed is due again after its cooldown, so it is tried again in a later run when no new id takes the slot: at most three small rides a week in all. (Unverified: no row reads the manifest.)

Legend: `scripts/canary-codex.sh --dry-run < /dev/null` against a fake HTTP server that hands it the row's own view; the page's worlds and shared legend do not apply here. It rides nothing. `models` = the view's rows as `id · visibility · state · retry_at · last_tried_at`; `later` = one hour after the run; `1 w` / `2 w` = one / two weeks before it. `canary` = the view's block as `declared / max_per_refresh / admitted_this_refresh`. `walk?` = the ids of its `== canary n/N: <id>` lines, in order (`none` = no such line). `exit?` = its exit code.

| description | models | canary | walk? | exit? |
|---|---|---|---|---|
| ids never tried are ridden newest first, up to the cap ⚖ | gpt-6-sol · list · candidate · null · null, gpt-6.3-astra · list · eligible · null · null, gpt-6.2-astra · list · candidate · null · null, gpt-6.2-sol · list · candidate · null · null, gpt-5.6-luna · list · candidate · null · null | true / 3 / 0 | gpt-6.2-astra, gpt-6.2-sol, gpt-6-sol | 0 |
| an id that failed before waits behind the ones never tried ⚖ | gpt-6.2-astra · list · candidate · null · 1 w, gpt-6.2-sol · list · candidate · null · 1 w, gpt-6-sol · list · candidate · null · 1 w, gpt-6-luna · list · candidate · null · null, gpt-5.6-luna · list · candidate · null · null | true / 3 / 0 | gpt-6-luna, gpt-5.6-luna, gpt-6.2-astra | 0 |
| among tried ids the one tried longest ago is first ⚖ | gpt-6.2-astra · list · candidate · null · 1 w, gpt-6-sol · list · candidate · null · 2 w | true / 3 / 0 | gpt-6-sol, gpt-6.2-astra | 0 |
| versions compare by number, not as text | gpt-6.9-sol · list · candidate · null · null, gpt-6.10-sol · list · candidate · null · null | true / 3 / 0 | gpt-6.10-sol, gpt-6.9-sol | 0 |
| an id with no number comes last ⚖ | codex-next · list · candidate · null · null, gpt-6-sol · list · candidate · null · null | true / 3 / 0 | gpt-6-sol, codex-next | 0 |
| a hidden id is not ridden | gpt-reserve · hide · candidate · null · null, gpt-6-sol · list · candidate · null · null | true / 3 / 0 | gpt-6-sol | 0 |
| an excluded id and one still backing off are not due | gpt-6-sol · list · excluded · later · 1 w, gpt-6-luna · list · candidate · later · 1 w, gpt-5.6-luna · list · candidate · null · null | true / 3 / 0 | gpt-5.6-luna | 0 |
| what the window already admitted counts | gpt-6.2-astra · list · candidate · null · null, gpt-6.2-sol · list · candidate · null · null | true / 3 / 2 | gpt-6.2-astra | 0 |
| nothing due: nothing is ridden | gpt-6.3-astra · list · eligible · null · null | true / 3 / 0 | none | 0 |
| no declaration is an error, not an empty week ⚖ | gpt-6-sol · list · candidate · null · null | false / null / 0 | none | 1 |
| an unreadable view is an error | the server answers 503 | — | none | 1 |

(`—` under `canary` = no view was served.)

#### The view (codex canary)

Legend: `models?` = each row's `id · state · class · retry_at`, in the record's order. `canary?` = the view's `canary`
block.

| description | declaration | rides | models? | canary? |
|---|---|---|---|---|
| the view shows each id's state and the window's count | codex-canary | one canary on m-n: its one request ends completed, outcome `clean` | `m-n · eligible · null · null`, `m-g · candidate · null · null`, `m-e · eligible · null · null`, `m-f · candidate · null · null`, `m-h · candidate · null · null` | declared true, max_per_refresh 1, admitted_this_refresh 1 |
| no declaration: the block says so | none | none | `m-n · candidate · null · null`, `m-g · candidate · null · null`, `m-e · eligible · null · null`, `m-f · candidate · null · null`, `m-h · candidate · null · null` | declared false, max_per_refresh null, admitted_this_refresh 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-CODEX-CANARY.md"

</details>
