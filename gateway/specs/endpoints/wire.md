---
id: EP-WIRE
use-cases: [UC-1]
schema: wire.schema.json
---
# GET /wire — what the gateway's vendors actually answered

The gateway parses every vendor answer into a normalised snapshot and used to drop the bytes. The
[wire record](../glossary.md#wire-record) keeps each vendor read's **latest** answer, per
[wire source](../glossary.md#wire-source), in the gateway's own store, so a wire shape is mined from a
recorded answer — never hand-copied, never invented. `GET /wire` and `GET /wire/<source>` are the
read-only door, like `/catalog/*`: they take no credential and return none.

## Interface — the machine half

**[`wire.schema.json`](wire.schema.json)** holds the index's shape, a record's provenance, the declarations file's shape (`$defs.wire_declarations`) and the one
error code; the service **imports it**. A member's body is the stored bytes, not JSON of that schema.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-WIRE-RECORD](#gw-wire-record) | `$defs.provenance` | — | v0 — the account class's allowlist is in [GW-WIRE-PROBE](#gw-wire-probe) |
| [GW-WIRE-VIEW](#gw-wire-view) | `index_output`, `member_headers` | `wire-not-recorded` (404) | v0 |
| [GW-WIRE-PROBE](#gw-wire-probe) | `$defs.wire_declarations` | — | v0 |
| [GW-WIRE-QUARRY](#gw-wire-quarry) | — (a client of the two reads above) | — | v0 — `⚑ gap`, see the index |

## Flow overview

```mermaid
flowchart LR
  R["a vendor read\n(Go catalog · OpenRouter catalog · codex usage poll)"] --> W["the recorder\n(before the parser)"]
  W --> C{"class"}
  C -->|public: no credential, no account header| V["bytes kept verbatim"]
  C -->|account: anything else| S["structure kept,\nevery string → its length"]
  V --> T[("wire_records\nlatest per source")]
  S --> T
  R --> P["the parser (unchanged)"]
  F[("declarations file\nGATEWAY_WIRE")] --> Q["a declared probe\n(the rail's credential lifecycle)"]
  Q --> W
  F -. keep_keys .-> S
  T --> D["GET /wire · GET /wire/‹source›"]
  click W href "#gw-wire-record" "GW-WIRE-RECORD" _self
  D --> K["wire-quarry.py\n(list · show · find · cut)"]
  K --> X["a fixture + its provenance sidecar"]
  click D href "#gw-wire-view" "GW-WIRE-VIEW" _self
  click Q href "#gw-wire-probe" "GW-WIRE-PROBE" _self
  click K href "#gw-wire-quarry" "GW-WIRE-QUARRY" _self
```

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-WIRE-RECORD](#gw-wire-record) | the recorder | v0 |
| [GW-WIRE-VIEW](#gw-wire-view) | the door | v0 |
| [GW-WIRE-PROBE](#gw-wire-probe) | the declared probe | — |
| [GW-WIRE-QUARRY](#gw-wire-quarry) | the quarry tool | ⚑ gap (2026-12-23, PR #5147 → work #5091): ten vendor-shaped fixtures carry no provenance sidecar — the `gap` lines of `scripts/fixture-provenance-baseline.json`; `lint` refuses a fixture with neither a sidecar nor a baseline line |

## GW-WIRE-RECORD

Every vendor read the gateway makes registers a [wire source](../glossary.md#wire-source) and a class,
and hands its answer to the recorder before its parser reads it; the parser, the snapshots and the
views read exactly what they read before. The registered sources are `go-models-dev`, `go-console-config`,
`go-docs` and `go-limits` (the Go catalog's four reads), `openrouter-endpoints`, `openrouter-mcp-rankings` and
`openrouter-mcp-benchmarks` (the OpenRouter catalog's reads — `openrouter-endpoints` is one read per
candidate model, so it keeps the last model's answer) and `codex-usage` (the usage poll).

A source is `public` when the read sent no credential and no account header: the answer's bytes are
kept verbatim. Every other read is `account`: the answer is sanitised structurally before it is
persisted — keys, numbers, booleans and nulls stay, every string not under an allowlisted key ([GW-WIRE-PROBE](#gw-wire-probe)'s `keep_keys`; a credential-shaped value stays a length, and so does a value equal to the rail's account id) becomes `{"len": n}` — or `{"json": …}` when it is itself a JSON object or array (below) ⚖ (an unseen
payload can carry identity nobody listed, so a scrub of known values is rejected).

⚖ A string that is itself a JSON object or array (the whole string parses as one JSON document of that type) is not kept as its length. It becomes `{"json": <that document>}`, and the document is sanitised by the same rule at every depth: its keys, numbers, booleans and nulls stay; its strings become `{"len": n}`, or `{"json": …}` when they are JSON objects or arrays in turn. Inside it, a string under an allowlisted key is kept as it would be anywhere, and a credential-shaped value, or one equal to the rail's account id, stays a length. A string under an allowlisted key is kept verbatim, whatever it holds, unless it is credential-shaped or equal to the rail's account id: such a string stays a length, as it does under an allowlisted key anywhere ([GW-WIRE-PROBE](#gw-wire-probe)). A string that parses only as a JSON scalar (a number, `true`, a quoted string) stays its length. Two alternatives were not taken. Keeping every such string as its length keeps nothing of a payload a vendor sends as one text value (the OpenRouter MCP's tool result), so its row keys can never be mined. An allowlist of that text key would keep the payload's strings too, and it lives in the codeowner's file. The class is
decided by what the read sent, not by the caller's declaration: a read that carried a credential is
never `public`. Only the latest answer is kept, one row per source; a failed read (a non-200, an
unreachable vendor) leaves the last good answer in place and records the failure beside it ⚖. A recorded failure carries the time of the read that failed (one source family is excepted: a relayed answer's header, below). An
answer is bounded (`GATEWAY_WIRE_MAX_BYTES`, default 1048576): a `public` answer over the bound is
cut and marked `complete: false`; an `account` answer over it keeps no structure (a cut document has
none) and records `over-bound`. An answer that echoes a credential the gateway holds is withheld whole. No log line the recorder writes carries a credential the gateway holds, whatever the read answered.
The record is in the gateway's store (SQLite or Postgres — [GW-STORE](health.md#gw-store)) and survives a restart on the same store. A recorder fault never takes a read down.
The `sha256` is the answer's digest as the vendor sent it.

⚖ **One header of a relayed answer is a wire source too.** A call the gateway relays on the `anthropic` rail is a vendor read it makes with the rail's credential, so its class is `account`. When the upstream's answer has status 200, carries the header `anthropic-ratelimit-unified-usage-scopes` and the header's value parses as a JSON object, the recorder keeps that object under the source `anthropic-usage-scopes-<m>`, where `<m>` is the policy model the call was relayed as — the session's model, or the side model its body named ([GW-MODEL-RESOLVE](anthropic-messages.md#gw-model-resolve)) — after its `claude/` prefix (`anthropic-usage-scopes-sonnet`) — sanitised as every `account` answer is: keys, numbers, booleans and nulls stay, every string becomes `{"len": n}` — or `{"json": …}` when it is itself a JSON object or array (above). The record's `url` is the upstream URL the call was relayed to, its `status` 200, its `sha256` the header value's digest. The alternative not taken is one source for the rail: the header differs by the model that answered, and the latest answer of one model would replace another's. ⚖ An upstream answer of any other status — a 429 the rail passes through, a 401 it answers as 424 — records nothing and changes nothing on file, with the header or without it: the failed-read rule above (`status <n>` beside the last good answer) does not apply to this source (the alternative, that rule, writes a failure for every throttled call, and a relayed call is no read the recorder asked for). ⚖ A source is written at most once per `GATEWAY_WIRE_RELAY_MIN_S` (default 300), counted by each gateway process in its own memory from its last write to that source, a kept answer or a recorded failure alike: a later answer inside that span is not recorded, whatever its header, so a busy rail costs the store at most one write per model per span per process, not one per call. ⚖ The span ends `GATEWAY_WIRE_RELAY_MIN_S` seconds after the last write; an answer at exactly that age is written (the alternative, an exclusive boundary at that age, would make the effective span one tick longer than the setting). A process that has just started, or a second replica, has no span yet and writes the first answer it relays, whatever the stored record's age (the alternatives: every answer, which puts a store write on every relayed call; a span counted from the stored record's time, which puts a store read on every relayed call). An answer without the header records nothing, changes nothing on file and starts no span. ⚖ A header value that is not a JSON object keeps no bytes and records the failure `unparsable` beside the last good answer (the alternative, keeping it as one string's length, would replace a mined shape with a number); that write starts a span like any other, so a good header that follows it inside the span is not recorded (the alternative, a span that only a kept answer starts, lets a header that is never a JSON object cost a write per call). ⚖ The names `anthropic-usage-scopes-*` are the recorder's own and count among the registered sources: a declarations file may name none of them — as a probe ([GW-WIRE-PROBE](#gw-wire-probe): a probe may not take a registered source's name) or under `keep_keys` — and the load is refused naming that source, so no string of the header is ever kept (the alternative, an allowlist as a declared probe's source has, could keep an account-bound scope id). The relayed answer itself — status, headers, body — is what it was before; a recorder fault never changes it. No other header and no body of a relayed answer is recorded.

Unverified — expected to hold, no row yet: an `account` answer over the bound records `over-bound`;
a recorder fault never takes a read down; the parsers, snapshots and views are unchanged; the sources
`go-docs`, `openrouter-endpoints` and `openrouter-mcp-rankings` (its `mcp` ok answer) record as
described; inside an embedded document (`{"json": …}`), a credential-shaped value or one equal to the rail's account id stays a length, a string that is a JSON object or array is kept as `{"json": …}` in turn, and booleans stay; a relayed header's string that is a JSON object or array is kept as `{"json": …}`; a failed `go-limits` read records the failure as any source's does; a restart on a Postgres store keeps the record as a restart on the SQLite file does ([GW-STORE](health.md#gw-store)); a restart onto the `memory` [store mode](../glossary.md#store-mode) forgets the record, as that store forgets the sessions ([GW-HEALTH](health.md#gw-health)); of the relayed header: an upstream answer whose status is not 200 records nothing, with the header or without it; a process that has just started, and a second replica, write the first answer they relay whatever the stored record's age; a declarations file that names an `anthropic-usage-scopes-*` source, as a probe or under `keep_keys`, is refused naming it.

**World: [policy-codex](../worlds/README.md#policy-worlds)** — every world's gateway starts from the Go
catalog's fakes; the codex usage fake answers the observed shape (synthetic values, dummy identity — the codex credential's account id is `dummy-account`; none of its strings is itself a JSON object or array). The `openrouter-mcp-benchmarks` and `openrouter-mcp-rankings` rows read the [openrouter-catalog world](../worlds/README.md#the-openrouter-catalog-world)'s fake MCP, refreshed once at T0. Behaviour `mcp` ok: `list-benchmarks` answers `tests/fixtures/openrouter-catalog/benchmarks-aa.json` as its tool result's text. Behaviour `mcp` malformed: every tool result's text is not JSON, so the refresh records the first `list-daily-model-rankings` answer (`openrouter-mcp-rankings`) and stops there, before `list-benchmarks`. Every call carries the openrouter account key as a bearer, so the source is `account`. The relayed-header rows name their world in a `world` column: `policy-codex` with, after the `·`, the anthropic fake's behaviour ([worlds/README.md §Upstream behaviours](../worlds/README.md#upstream-behaviours-fake-upstreams)) — under `upstream-ok-usage` the fake's `anthropic-ratelimit-unified-*` header set is the row's, under `upstream-ok` it is the 5h / 7d set alone. In `policy-codex` a reviewer's heavy list on `anthropic` is `claude/sonnet`, `claude/opus`, `claude/fable`: its call rides `claude/sonnet`, and with `prefer: strongest` `claude/fable`; every call's body names its session's model. The `catalog-ok` bytes are longer than 600 bytes, and every fake's answer is shorter than the default bound.

#### A read's answer is kept

Legend: `read` = the answer the fake gives at the stated time (`no allowlist (GATEWAY_WIRE unset)` = no declarations file is read, so no key is allowlisted); `credential_sent` = the credential the
read carries; `source_class?` = the class the source is recorded under; `stored?` = the record's bytes; `sha256?` = the record's digest; `fetched_at?` =
the record's time.

| description | source | read | credential_sent | source_class? | stored? | sha256? | fetched_at? |
|---|---|---|---|---|---|---|---|
| a public read's bytes are kept verbatim | `go-models-dev` | `catalog-ok at T0` | none (no credential, no account header) | `public` | the fake's bytes, byte-identical | the bytes' sha256 | `T0` |
| a later answer replaces it | `go-models-dev` | `catalog-ok at T0, then catalog-trimmed at T0 + 21600 s` | none (no credential, no account header) | `public` | the later bytes | the later bytes' sha256 | `T0 + 21600 s` |
| a shape the parser refuses is still recorded ⚖ | `go-models-dev` | `catalog-malformed at T0` | none (no credential, no account header) | `public` | the malformed bytes | their sha256 | `T0` |
| the Go limits read's bytes are kept verbatim | `go-limits` | `limits-ok at T0` | none (no credential, no account header) | `public` | the fake's bytes, byte-identical | the bytes' sha256 | `T0` |
| an account read keeps its structure and no string value ⚖ | `codex-usage` | `the observed usage shape at T0, no allowlist (GATEWAY_WIRE unset)` | the codex bearer and account header | `account` | every key, number and boolean; every string `{"len": n}` | the raw bytes' sha256 | `T0` |
| a payload sent as one text value is kept as its structure ⚖ | `openrouter-mcp-benchmarks` | `mcp ok at T0, no allowlist (GATEWAY_WIRE unset)` | the openrouter account key as a bearer | `account` | the JSON-RPC envelope's keys, numbers, booleans and nulls, its strings `{"len": n}`; `result.content[0].text` = `{"json": …}` holding every key, number and null of `benchmarks-aa.json` (`intelligence_index`, `coding_index`, `agentic_index` included) and each of its strings as `{"len": n}` | the raw bytes' sha256 | `T0` |
| a text value that is not JSON stays its length | `openrouter-mcp-rankings` | `mcp malformed at T0, no allowlist (GATEWAY_WIRE unset)` | the openrouter account key as a bearer | `account` | the JSON-RPC envelope's keys, numbers, booleans and nulls, its strings `{"len": n}`; `result.content[0].text` = `{"len": n}` | the raw bytes' sha256 | `T0` |

#### A failed read, a bound, a restart

Legend: `max_bytes` = the recorder's bound; `last_ok?` = the kept answer's bytes; `last_error?` = the
failure recorded beside it; `complete?` = whether the kept answer is whole (a source with no kept
answer is whole). `none` under `last_ok?` = no answer is kept; `none` under `last_error?` = no failure is recorded. `restart at <time> on the same store (a SQLite file)` = the gateway is closed and a new one starts at that time on the same `GATEWAY_DB` file — the `pvc` store mode's shape. A `last_error?` cell names the failure's time where its row makes more than one read or call.

| description | source | read | max_bytes | last_ok? | last_error? | complete? |
|---|---|---|---|---|---|---|
| a failed read keeps the last good answer and records the failure beside it ⚖ | `go-models-dev` | `catalog-ok at T0, then catalog-503 at T0 + 60 s` | `1048576` | T0's bytes | status 503 at the later time | `true` |
| an unreachable vendor records no bytes | `go-models-dev` | `catalog-down at T0` | `1048576` | none | unreachable | `true` |
| an answer over the bound is cut and says so ⚖ | `go-models-dev` | `catalog-ok at T0` | `600` | the first 600 bytes | none | `false` |
| a record survives a restart | `go-models-dev` | `catalog-ok at T0, restart at T0 + 3600 s on the same store (a SQLite file)` | `1048576` | T0's bytes | none | `true` |

#### The credential never lands in a record

Legend: `read` = what the console answers the read: `config-401-echo` = a 401 whose body names the Go key;
`config-200-echo` = a 200 whose body names the Go key; `config-ok` = the 200 console answer, no key in it;
`credential_sent` = the credential the read carries; `source_class?` = the class the source is
recorded under; `last_error?` = the failure the recorder notes beside the source (`none` = no failure noted; `status <n>` = a non-200
answer, of which no byte is kept; `withheld` = a 200 answer that echoed a credential the gateway holds, no part of it kept); `record_fields_with_key?` =
the number of the stored record's fields (body included) that contain the Go key;
`log_lines_with_key?` = the log lines that do.

| description | source | read | credential_sent | source_class? | last_error? | record_fields_with_key? | log_lines_with_key? |
|---|---|---|---|---|---|---|---|
| a vendor answer that echoes the key is withheld ⚖ | `go-console-config` | `config-401-echo` | `the Go key as a bearer` | `account` | `status 401` | `0` | `0` |
| a good answer that echoes the key is withheld whole ⚖ | `go-console-config` | `config-200-echo` | `the Go key as a bearer` | `account` | `withheld` | `0` | `0` |
| a read that carried a credential is never class public ⚖ | `go-console-config` | `config-ok` | `the Go key as a bearer` | `account` | `none` | `0` | `0` |

#### The account class's allowlist

Legend: `keep_keys` = the source's allowlist in the declarations file; `answer` = what the fake upstream
answers (a parenthesis after the JSON says what the row needs known about a value: `credential-shaped,
held by no rail` = it matches a [GW-REDACT](sessions.md#gw-redact) credential pattern and is no
credential of the world's); `stored?` = the record's bytes; `load?` = whether the declarations load (`—` = no file is read). Every row's answer is read on the `codex` rail, whose account id is `dummy-account`: by the declared `codex-models` probe ([GW-WIRE-PROBE](#gw-wire-probe)), whose allowlist `keep_keys` is — except the row whose `keep_keys` cell names source `codex-usage`, where no declarations file is read and the answer is the codex usage poll's.

| description | keep_keys | answer | stored? | load? |
|---|---|---|---|---|
| an allowlisted key keeps its string, every other string its length ⚖ | `[slug]` | `{"slug": "fixture-model", "note": "hello"}` | `"slug": "fixture-model"`, `"note": {"len": 5}` | loads |
| no allowlist keeps no string | `[]` | `{"slug": "fixture-model", "note": "hello"}` | both strings as lengths | loads |
| an allowlisted key is kept at any depth and in a list | `[slug]` | `{"a": {"slug": "x"}, "slug": ["p", 3], "other": ["q"]}` | `{"a": {"slug": "x"}, "slug": ["p", 3], "other": [{"len": 1}]}` | loads |
| no declarations file keeps no string ⚖ | `GATEWAY_WIRE` unset, source `codex-usage` | the observed usage shape | every string as its length | — |
| an allowlisted value that matches a credential pattern is still withheld ⚖ | `[slug]` | `{"slug": "sk-ant-oat-FAKE0123456789"}` (credential-shaped, held by no rail) | the value as its length | loads |
| an allowlisted value equal to the account id is kept as its length ⚖ | `[slug]` | `{"slug": "dummy-account"}` | the account id as its length | loads |
| a string that is a JSON object is kept as its structure ⚖ | `[]` | `{"note": "{\"n\": 3, \"s\": \"ab\"}"}` | `"note": {"json": {"n": 3, "s": {"len": 2}}}` | loads |
| a string that is a JSON array is kept as its structure | `[]` | `{"note": "[1, \"ab\"]"}` | `"note": {"json": [1, {"len": 2}]}` | loads |
| a string that is a JSON scalar stays its length ⚖ | `[]` | `{"note": "3"}` | `"note": {"len": 1}` | loads |
| an allowlisted key keeps its JSON string verbatim ⚖ | `[slug]` | `{"slug": "{\"n\": 3}"}` | `"slug": "{\"n\": 3}"` | loads |
| the allowlist applies inside an embedded document ⚖ | `[slug]` | `{"note": "{\"slug\": \"x\"}"}` | `"note": {"json": {"slug": "x"}}` | loads |

#### A relayed answer's header is kept

Legend: `calls` = the reviewer's `POST /anthropic/v1/messages` calls, in order, each as `<time>: <the usage-scopes header the fake answers with>` (`no such header` = the fake's set has none; `H1` = `{"a": {"name": "abcde", "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}`; `H2` = `{"a": {"name": "xyz", "used": 0.41, "full": false}}`; `not-json` = the header's value is the text `not-json`; `(strongest)` = that call's session was admitted with `prefer: strongest`); the values are synthetic — the recorder reads no key of the header; `source` = the source read after the last call; `source_class?` = its class (`—` = the source has no record); `stored?` = the record's bytes (`—` = no answer is kept); `last_error?` = the failure recorded beside it (`none` = no failure; `—` = the source has no record); `fetched_at?` = the record's time (`—` = none). A `last_error?` cell names the failure's time where its row makes more than one read or call.

| description | world | calls | source | source_class? | stored? | last_error? | fetched_at? |
|---|---|---|---|---|---|---|---|
| a relayed answer's usage-scopes header is kept as structure ⚖ | policy-codex · upstream-ok-usage | `T0: H1` | `anthropic-usage-scopes-sonnet` | `account` | `{"a": {"name": {"len": 5}, "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}` | none | `T0` |
| an answer without the header records nothing | policy-codex · upstream-ok | `T0: no such header` | `anthropic-usage-scopes-sonnet` | — | — | — | — |
| a second answer inside the span is not recorded ⚖ | policy-codex · upstream-ok-usage | `T0: H1`, `T0 + 299 s: H2` | `anthropic-usage-scopes-sonnet` | `account` | `{"a": {"name": {"len": 5}, "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}` | none | `T0` |
| an answer after the span replaces the record | policy-codex · upstream-ok-usage | `T0: H1`, `T0 + 300 s: H2` | `anthropic-usage-scopes-sonnet` | `account` | `{"a": {"name": {"len": 3}, "used": 0.41, "full": false}}` | none | `T0 + 300 s` |
| each model has its own source ⚖ | policy-codex · upstream-ok-usage | `T0: H1`, `T0 + 10 s (strongest): H2` | `anthropic-usage-scopes-fable` | `account` | `{"a": {"name": {"len": 3}, "used": 0.41, "full": false}}` | none | `T0 + 10 s` |
| a header that is no JSON object keeps the last good answer ⚖ | policy-codex · upstream-ok-usage | `T0: H1`, `T0 + 300 s: not-json` | `anthropic-usage-scopes-sonnet` | `account` | `{"a": {"name": {"len": 5}, "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}` | unparsable at `T0 + 300 s` | `T0` |
| a header that is no JSON object, inside the span, is not recorded ⚖ | policy-codex · upstream-ok-usage | `T0: H1`, `T0 + 10 s: not-json` | `anthropic-usage-scopes-sonnet` | `account` | `{"a": {"name": {"len": 5}, "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}` | none | `T0` |
| a recorded failure starts a span too ⚖ | policy-codex · upstream-ok-usage | `T0: not-json`, `T0 + 10 s: H1` | `anthropic-usage-scopes-sonnet` | `account` | — | unparsable at `T0` | — |

#### What an allowlist may not name

Legend: `keep_keys` = the allowlist in the declarations file; `load?` = whether the declarations load. The
floor is the observed identity fields (`email`, `account_id`, `user_id`) and anything token-, cookie-, secret-, password-, credential-,
authorization- or email-named ⚖. A `keep_keys` entry on the floor refuses the load; a key is on the floor when, lower-cased, it is one of the identity fields or contains one of the words `token`, `cookie`, `secret`, `password`, `credential`, `authorization`, `email`. `refused, naming X` = the load is refused and its error names the key `X`.

| description | keep_keys | load? |
|---|---|---|
| an identity key can never be allowlisted ⚖ | `[email]` | refused, naming email |
| an account id is an identity key | `[account_id]` | refused, naming account_id |
| a user id is an identity key | `[user_id]` | refused, naming user_id |
| a token-named key is never allowlisted | `[access_token]` | refused, naming access_token |
| a cookie-named key is never allowlisted | `[Set-Cookie]` | refused, naming Set-Cookie |
| a secret-named key is never allowlisted | `[client_secret]` | refused, naming client_secret |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-WIRE-RECORD.md"

</details>

## GW-WIRE-VIEW

`GET /wire` answers the index: for every source with a record, one entry under the key `sources` holding exactly `source`, `class`, `url`, `status`, `bytes`, `sha256`, `fetched_at`, `age_s`, `complete`, `last_error` and `last_error_at` (the last failure and its time) and no body. `GET /wire/<source>` answers one
member: the stored bytes as the body, the provenance in `x-wire-source`, `x-wire-class`,
`x-wire-sha256`, `x-wire-fetched-at` and `x-wire-complete`. A source with no good answer is not an
empty answer: `404 wire-not-recorded`. The door asks for no credential ⚖ (like `/catalog/*`, it
is reachable by whoever reaches the gateway's port, so it may carry nothing a credential would
protect — which is what the `account` class's sanitising is for), and returns none: every
`account` body is structure and lengths.

Unverified — expected to hold, no row yet: an `account` body served through the door is its sanitised
structure; a source whose every read failed answers 404.

**World: [policy-codex](../worlds/README.md#policy-worlds)** — as GW-WIRE-RECORD.

#### The door

Legend: `recorded` = the answers on file at T0; `call` = the request made; `answer?` = the response's body (a JSON shape, or the stored bytes) and the headers it names.

| description | recorded | call | status? | answer? |
|---|---|---|---|---|
| the index lists every source with its provenance and no body | `go-models-dev and go-console-config at T0` | `GET /wire` | `200` | `sources` = one entry per source on file, each exactly source, class, url, status, bytes, sha256, fetched_at, age_s, complete, last_error, last_error_at; no body |
| one member is its stored bytes, the provenance in headers ⚖ | `go-models-dev at T0` | `GET /wire/go-models-dev` | `200` | body = the stored bytes; headers x-wire-source, x-wire-class, x-wire-sha256, x-wire-fetched-at, x-wire-complete |
| a source never read is not an empty answer | `nothing for go-docs` | `GET /wire/go-docs` | `404` | `wire-not-recorded` |
| the door asks for no credential ⚖ | `go-models-dev at T0` | `GET /wire/go-models-dev`, no token | `200` | body = the stored bytes, `x-wire-class` = `public` |
| the view's shape is the schema's | `go-models-dev at T0` | `GET /wire` | `200` | the one top-level key `sources`; its entry exactly source, class, url, status, bytes, sha256, fetched_at, age_s, complete, last_error, last_error_at |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-WIRE-VIEW.md"

</details>

## GW-WIRE-PROBE

A [wire source](../glossary.md#wire-source) the gateway has no call for yet is **declared**, in the
declarations file the path `GATEWAY_WIRE` names — one file of its own, never the machine-merged
`policy.json` and never code (the operator's read ⚖: a probe widens what the deployed gateway reads
upstream, and an allowlisted key widens what a record keeps). A declaration names a source, a declared
rail, a GET path on that rail's upstream, an optional query and an interval. The read goes through the
rail's own credential lifecycle — the bearer and the account header the rail's data plane would send,
never a refresh of its own — and is recorded as an `account` source, so its answer is structure and
lengths. The bytes are opaque to the probe: it assumes no shape. GET only, never an inference path, never
a host the rail does not already reach: the loader refuses a rail the policy does not declare, an absolute
URL, a scheme-relative `path` (`//host/…`), a `path` with a `..` segment, an inference path (`/responses`, `/chat/completions`, `/messages`, …), a `path` that carries a query (`?`), an `interval_s` under 60 (seconds), a `query` whose values are not strings, and any key that is not
`rail`, `path`, `query` or `interval_s` — a method is not a key ⚖. The file is a JSON object whose top-level keys are `probes` and `keep_keys`; a top-level key beginning with `_` (and a `_`-prefixed key inside a probe) is a comment and is ignored, any other key is refused ⚖: a file that is not an object refuses the load naming `object`, any other top-level key refuses it naming the key. No file (unset, or a path that does not exist), or an empty one, means no
probe goes out and no account string is kept ⚖. A probe reads at start unless its record is younger than
its interval (then at the record's time + the interval), so a restart inside the interval reads nothing; a
read with no usable credential fetches nothing and counts `no-credential` ⚖. A no-credential attempt writes no record, and the probe's next read is due at that attempt's time + the interval, not at the next tick ⚖.
`gateway_wire_probe_total{source, outcome}`
counts each probe (`ok`, `no-credential`, `fetch-failed`); `source` only takes names the file declares. A
`wire` key in the policy refuses the load ⚖. A probe may not take the name of a source the gateway already registers ([GW-WIRE-RECORD](#gw-wire-record)'s list), and the loader refuses it naming that name ⚖. A malformed declarations file refuses to start, like a
malformed policy ⚖. The same file holds the account class's allowlist (`keep_keys`): the string values
under those keys are kept verbatim ⚖, every other string stays its length — or, when it is itself a JSON object or array, its sanitised structure ([GW-WIRE-RECORD](#gw-wire-record)) — and a value that matches a
credential pattern ([GW-REDACT](sessions.md#gw-redact)'s) stays a length even under an allowlisted key, and so does a value equal to the rail's account id ⚖. An allowlist
can never name an identity key (`email`, `account_id`, `user_id`, anything token-, cookie-, secret-,
password-, credential- or authorization-named — the floor ⚖).

Unverified — expected to hold, no row yet: the identity-key set beyond the floor — the usage payload's
identity fields are the one observed case; whether `chatgpt-account-id` is needed on `/models` (the
2026-10-29 hand probe went through the data plane's headers, so the probe sends it); the real `/models` shape is not asserted here — it is what the
deployed probe will record. Only the `codex` rail has a credential lifecycle a probe can ride; the loader
refuses another rail naming it.

**World: [policy-codex](../worlds/README.md#policy-worlds)** with the declarations world
[wire-codex](../worlds/README.md#policy-worlds) — probe `codex-models` = rail `codex`, path `/models`,
query `client_version=0.155.0`, interval 21600 s; the fake `/models` answer is an obviously synthetic body.

#### A declared probe is read

Legend: `declarations` = the file `GATEWAY_WIRE` names; `lifecycle` = the rail's credential at the
read; `at` = the clock when the schedule runs; `request?` = what the fake upstream received;
`outcome?` = the probe counter's outcome(s) counted by the ticks of the row, after the last tick; `—` when none; `recorded_class?` = the class the source is recorded under.

| description | declarations | lifecycle | at | request? | outcome? | recorded_class? |
|---|---|---|---|---|---|---|
| a declared probe goes out through the rail's lifecycle | wire-codex | a valid credential | T0 | `GET {CODEX_UPSTREAM}/models?client_version=0.155.0`, `Bearer <the lifecycle's access token>`, `chatgpt-account-id` | ok | account |
| no file, nothing read ⚖ | `GATEWAY_WIRE` unset | a valid credential | T0 | none | — | — |
| an empty file, nothing read | `{}` | a valid credential | T0 | none | — | — |
| no usable credential, no fetch ⚖ | wire-codex | the lifecycle refuses | T0 | none | no-credential | — |
| an upstream error is counted and recorded as the failure | wire-codex, the fake answers 503 | a valid credential | T0 | as the first row | fetch-failed | account |
| a missing path, nothing read ⚖ | `GATEWAY_WIRE` names a path that does not exist | a valid credential | T0 | none | — | — |
| no credential is not retried inside the interval ⚖ | wire-codex, a no-credential tick at T0 | refuses at T0, a valid credential at T0 + 60 s | a second tick at T0 + 60 s | none | no-credential ×1 (the T0 attempt only; the second tick counts nothing) | — |
| a restart inside the interval probes nothing at start | wire-codex, a record at T0 | a valid credential | restart at T0 + 3600 s | none | — | account |

#### What a probe may be

Legend: `probe` = the declaration under test; `load?` = whether the declarations load. Every field the `probe` cell does not state is a loadable one: rail `codex`, path `/models`, interval 21600 s, no query. `refused, naming X` = the load is refused and its error names X: the key at fault (a probe's `path`, `method`, `interval_s` or `query`; a top-level key of the file, as `surprise`; the policy key `wire`); `the rail` = the undeclared rail's name; the registered source's name a probe took (`go-docs`); `object` for a file that is not a JSON object; `JSON` for a file that does not parse.

| description | probe | load? |
|---|---|---|
| a probe is a GET on a declared rail's upstream ⚖ | rail `codex`, path `/models` | loads |
| a rail the policy does not declare refuses the load | rail `zen`, path `/models` | refused, naming the rail |
| an absolute URL refuses the load ⚖ | path `https://elsewhere.test/models` | refused, naming path |
| an inference path refuses the load ⚖ | path `/responses` | refused, naming path |
| a chat path is an inference path too | path `/chat/completions` | refused, naming path |
| a method is not a key | `method: POST` | refused, naming method |
| a query rides `query`, not the path | path `/models?x=1` | refused, naming path |
| a scheme-relative path is a host | path `//elsewhere.test/models` | refused, naming path |
| a dot-dot segment is refused | path `/../responses` | refused, naming path |
| an interval under a minute is refused ⚖ | `interval_s: 5` | refused, naming interval_s |
| a query value is a string | `query: {a: 1}` | refused, naming query |
| a name the gateway already reads is refused ⚖ | probe named `go-docs` (a source the gateway already registers) | refused, naming go-docs |
| an unknown key of the file is refused | top-level `surprise` | refused, naming surprise |
| a file that is not an object is refused | `[]` | refused, naming object |

#### The declarations have one home

Legend: `declared_in` = where the probe is declared; `load?` = whether the gateway starts. `refused, naming X` = the load is refused and its error names X: the key at fault (a probe's `path`, `method`, `interval_s` or `query`; a top-level key of the file, as `surprise`; the policy key `wire`); `the rail` = the undeclared rail's name; the registered source's name a probe took (`go-docs`); `object` for a file that is not a JSON object; `JSON` for a file that does not parse.

| description | declared_in | load? |
|---|---|---|
| a probe in the declarations file loads | the file `GATEWAY_WIRE` names | loads |
| a `wire` key in the policy refuses the load ⚖ | `policy.json`, key `wire` | refused, naming wire |
| a declarations file that is not JSON refuses to start ⚖ | the file `GATEWAY_WIRE` names, not JSON | refused, naming JSON |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-WIRE-PROBE.md"

</details>

## GW-WIRE-QUARRY

`gateway/scripts/wire-quarry.py` is the loop's hand on the door: a standard-library tool whose door verbs (`list`, `show`, `find`, `cut`) read
`GET /wire` and `GET /wire/<source>` and nothing else, so a fixture is mined from a recorded answer, never
hand-copied. It takes the door's base URL from `WIRE_DOOR_URL` (default: the cluster Service,
`http://agent-gateway.agent-egress.svc.cluster.local:8080`) and holds and sends no credential. `show <source>`
prints the stored bytes unchanged on stdout and one provenance line on stderr; `list` prints the index, one
line per source (name, class, status, age); `find --key <name>` prints each JSON member's source and the
path of every occurrence of that key; `cut <source> --path <a.b.c> --out <file>` writes that subtree of the
recorded answer (values and key order as recorded — no wrapper key ⚖) to `<file>` and a sidecar
`<file stem>.provenance.json` beside it (source, class, url, sha256 of the whole answer, fetched_at, path). A
key containing a dot (`deepseek-v4.1-flash`) is matched whole. Exit codes ⚖: `3` the door is silent — nothing answers, or `GET /wire` answers anything but 200 (the
door always answers its index, so a 404 there means no door at that URL, never an empty index ⚖), `4` the
source is not recorded, `5` the path is not in the answer or the member is not JSON, `6` the record is
truncated (`complete: false`). Whatever the exit, a failed `cut` writes no file: the door not answering is
never an empty or invented fixture. A door verb that exits `3` or `4` writes one line to stderr: `wire: <source> not recorded` for a source that is not recorded (`4`); `wire: door unreachable: <url>` when nothing answers (`3`); `wire: door unreachable: <url> (GET /wire answered <status>)` when a server answers `GET /wire` with anything but 200 (`3`). A verb whose first read fails writes nothing to stdout. The provenance line of `show` is `wire: source=<source> class=<class> sha256=<sha256> fetched_at=<fetched_at>`. `6` is decided before the member is parsed: a truncated member is `6`, never `5`.

`lint` reads no door. It reads the files under a directory (`--dir`, default `tests/fixtures`, every depth) and a baseline (`--baseline`, default `scripts/fixture-provenance-baseline.json`): one JSON object, a file's path relative to the directory → its reason. A file's sidecar is the file `cut` writes beside it, `<file stem>.provenance.json`; a sidecar is well-formed when it is a JSON object whose `source`, `class`, `url`, `sha256`, `fetched_at` and `path` are non-empty strings (other keys are allowed). Every file that is not itself a sidecar has a sidecar or a baseline line, never both, and every sidecar is well-formed.

⚖ A baseline line's reason is `world` — the file is the gateway's own (a policy or a declarations world), no vendor shape, and never gets a sidecar — or `gap` — a vendor shape with no sidecar, the flag in the index. The alternative not taken is a rule that tells a world from a vendor shape by its path or content: the fixtures directory mixes both at one depth, and a guessed rule passes a hand-copied shape silently, where a baseline line is an edit a reviewer reads.

⚖ The baseline only shrinks by itself: a line whose file has gained a sidecar, or is no longer there, is a fault, so a stale line can never excuse a later file of the same name. The alternative not taken is the two ratchets' "lowered" notice, which passes.

Each fault is one stderr line, and any fault is exit `7` ⚖ (the next free code of the tool, not the generic `1`): `wire-lint: <path> has no provenance sidecar and no baseline line` (no sidecar file is beside it); `wire-lint: <sidecar path> is not a JSON object`; `wire-lint: <sidecar path> lacks <key>` (a missing, empty or non-string key — one line per key, in the order the keys are listed above); `wire-lint: <sidecar path> has no fixture beside it`; `wire-lint: baseline names <path>, which has a sidecar` (a sidecar file is beside it, well-formed or not); `wire-lint: baseline names <path>, which is not there`; `wire-lint: baseline reason <reason> for <path>` (a reason that is neither `world` nor `gap`). The lines are ordered by the path each names, compared as text (`a.json` before `a.provenance.json`); lines that name the same path keep the order of this list. With no fault it exits `0` and writes nothing to stderr. `scripts/ci.sh` runs it.

⚖ A file whose sidecar is there but not well-formed raises the sidecar's line only: `has no provenance sidecar and no baseline line` is for a file with no sidecar file beside it. The alternative not taken is both lines, two faults for one mistake. Such a file that also has a baseline line raises the sidecar's line and `baseline names <path>, which has a sidecar`.

⚖ A baseline that cannot be read as one JSON object (the file is not there, is not JSON, or is not an object) is the one line `wire-lint: baseline <file> is not a JSON object`, and a `--dir` that is not a directory is the one line `wire-lint: <dir> is not a directory`; either is exit `7` and nothing else is checked. The alternatives not taken: a missing baseline read as `{}` (a mistyped `--baseline` would then fail on every baselined file, or pass an empty tree), and the usage exit `2` (the gate's fault would read as a typing mistake).

`devbox run wire-quarry -- <verb>` runs it from `gateway/`.

Unverified — expected to hold, no row yet: the tool sends no credential and imports the standard library
only; `--path` is JSON-only (the Go page, `go-docs`, is read with `show`); `cut` on an `account` source
cuts its sanitised structure; the stderr lines of exits `5` and `6`, of a member read the door answers with a status other than 200 or 404, and of an index that is not JSON; of `lint`: a sidecar with no fixture, a sidecar that is not an object, an empty or non-string key, two lacking keys, an unknown reason, two faults in path order, a malformed sidecar beside a baseline line, a baseline or a directory that cannot be read, the defaults of `--dir` and `--baseline`.

**World: [policy-codex](../worlds/README.md#policy-worlds)** — the door holds `go-models-dev`, the
`catalog-ok` bytes at T0.

#### Reading the door

Legend: `door` = what the door holds (`unreachable` = nothing listens at its URL; `no wire door` = an HTTP
server listens there but answers 404 on every path, `/wire` included); `command` = the tool's
arguments; `exit?`, `stdout?`, `stderr?` = what the process returns (`nothing` = the process writes nothing to that stream).

| description | door | command | exit? | stdout? | stderr? |
|---|---|---|---|---|---|
| `show` prints one member verbatim and one provenance line | `go-models-dev at T0` | `show go-models-dev` | `0` | the stored bytes, byte-identical | `wire: source=go-models-dev class=public sha256=<…> fetched_at=T0` |
| `list` prints the index | `go-models-dev at T0` | `list` | `0` | one line per source: name, class, status, age | nothing |
| `find` names the sources that have a key, with its path ⚖ | `go-models-dev at T0` | `find --key cost` | `0` | `go-models-dev` and each JSON path ending in `cost` | nothing |
| a key no source has is an empty answer, not an error ⚖ | `go-models-dev at T0` | `find --key nothing-has-this` | `0` | nothing | nothing |
| a door with no record lists nothing | `nothing recorded` | `list` | `0` | nothing | nothing |
| a source nobody recorded is an error, never an empty answer | `go-models-dev at T0` | `show codex-models` | `4` | nothing | `wire: codex-models not recorded` |
| a silent door is an error that names the door ⚖ | `unreachable` | `show go-models-dev` | `3` | nothing | `wire: door unreachable: <url>` |
| a server with no wire door is a silent door, never an empty index ⚖ | `no wire door` | `list` | `3` | nothing | `wire: door unreachable: <url> (GET /wire answered 404)` |

#### Cutting a fixture

Legend: `door` and `command` as above (`<dir>` = a fresh directory); `fixture?` = the file the command
was told to write; `sidecar?` = the file beside it.

| description | door | command | exit? | fixture? | sidecar? |
|---|---|---|---|---|---|
| `cut` writes the fragment's values unchanged and a sidecar ⚖ | `go-models-dev at T0` | `cut go-models-dev --path opencode-go.models.deepseek-v4-pro --out <dir>/m.json` | `0` | that subtree, values and key order as recorded | `<dir>/m.provenance.json`: source, class, url, sha256 of the whole answer, fetched_at, path |
| a path the answer does not have writes nothing | `go-models-dev at T0` | `cut go-models-dev --path opencode-go.models.nope --out <dir>/m.json` | `5` | no file | no file |
| a truncated record is never cut | `go-models-dev, complete: false` | `cut go-models-dev --path opencode-go --out <dir>/m.json` | `6` | no file | no file |
| a silent door writes nothing | `unreachable` | `cut go-models-dev --path opencode-go --out <dir>/m.json` | `3` | no file | no file |

#### Linting the fixtures

Legend: `tree` = the files under the linted directory `<dir>`, paths relative to it (`+ sidecar` = with a well-formed `<stem>.provenance.json` beside it; `none` = the directory is empty); `baseline` = the lines of the baseline file `<file>`, as `<path>: <reason>` (`empty` = `{}`); `command` = the tool's arguments; `exit?`, `stderr?` = what the process returns (`nothing` = it writes nothing to stderr).

| description | tree | baseline | command | exit? | stderr? |
|---|---|---|---|---|---|
| a fixture with its sidecar passes | `a.json` + sidecar | empty | `lint --dir <dir> --baseline <file>` | `0` | nothing |
| a world named in the baseline needs no sidecar ⚖ | `policy.json` | `policy.json: world` | `lint --dir <dir> --baseline <file>` | `0` | nothing |
| a vendor shape named as the gap passes ⚖ | `sub/old.json` | `sub/old.json: gap` | `lint --dir <dir> --baseline <file>` | `0` | nothing |
| a fixture with neither is refused by name | `new.json` | empty | `lint --dir <dir> --baseline <file>` | `7` | `wire-lint: new.json has no provenance sidecar and no baseline line` |
| a sidecar that lacks a key is refused | `a.json`, `a.provenance.json` without `sha256` | empty | `lint --dir <dir> --baseline <file>` | `7` | `wire-lint: a.provenance.json lacks sha256` |
| a baseline line whose file has a sidecar is refused ⚖ | `a.json` + sidecar | `a.json: gap` | `lint --dir <dir> --baseline <file>` | `7` | `wire-lint: baseline names a.json, which has a sidecar` |
| a baseline line whose file is gone is refused ⚖ | none | `gone.json: gap` | `lint --dir <dir> --baseline <file>` | `7` | `wire-lint: baseline names gone.json, which is not there` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-WIRE-QUARRY.md"

</details>
