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
[wire record](../glossary.md#wire-record) ([GW-WIRE-RECORD](wire.md#gw-wire-record)). This page owns only the
parse of that record into a view; like `/catalog/opencode` it takes no credential and returns none.

## Interface — the machine half

**[`catalog-codex.schema.json`](catalog-codex.schema.json)** holds the view's shape (`output`), a model row
(`$defs.model_row`) and the `source` block (`$defs.source_state`). No error codes: the view always answers 200
(no snapshot = empty rows, never an error).

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-CATALOG-CODEX](#gw-catalog-codex) | `output`, `$defs.model_row`, `$defs.source_state` | — | v0 — `⚑ gap`, see the index |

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
  click R href "#gw-catalog-codex" "GW-CATALOG-CODEX" _self
  click Q href "#a-record-the-parser-refuses-keeps-the-last-good" "A record the parser refuses keeps the last good" _self
  click V href "#the-views-shape-codex" "The view's shape" _self
```

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-CATALOG-CODEX](#gw-catalog-codex) | the codex catalog | `⚑ gap (2026-11-29, issue #3296 → work: `gateway_codex_catalog_*` metric families, not yet filed)`: the leg has no metric family; a refused record shows on the view's `last_outcome` only |

### GW-CATALOG-CODEX

`GET /catalog/codex` always answers 200, asks for no credential and returns none. The leg makes no upstream
read and holds no credential ⚖: its only input is the `codex-models` wire record as the store holds it, so the
view shows no string that the allowlist in force at the record's read did not keep.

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

A model row is `id` (the entry's `slug`), `visibility` and `minimal_client_version`, each verbatim, rows in the
record's order. `visibility` is not an enumeration: a value never seen before is shown as recorded ⚖. A hidden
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
`id · visibility · minimal_client_version`; `tests/fixtures/codex-catalog/models.json` = the recorded account
answer's `models` list, cut from the door.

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
