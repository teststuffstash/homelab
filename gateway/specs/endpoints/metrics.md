---
id: EP-METRICS
use-cases: [UC-1]
schema: metrics.schema.json
---
# GET /metrics — the `gateway_*` families, with bounded labels only

The evidence surface the alert belts read. Fifty families in the schema (the codex rail's
two render only while the policy declares that rail, the Go usage poll's one only while the policy carries `rails.opencode.headroom`), Prometheus text format, no auth (in-cluster,
scraped by the ServiceMonitor). **Every label value is drawn from a bounded set** declared in the
schema — a [bounded label](../glossary.md#bounded-label): never a task key, a session id, or a model
string outside the policy's set and the stored tier derivation's lists — so cardinality is a property of the policy and the catalogs, not of traffic. One
exception is `release`, the one label whose value comes from the deploy: one value per process, bounded by
the pattern `^[A-Za-z0-9._-]{1,64}$`, never by traffic. A second exception is `scope`, the vendor's id of a subscription [usage scope](../glossary.md#usage-scope): bounded by the same pattern, by eight scopes to a header and by the scope's reset — never by a task or a session ([GW-METRICS](#gw-metrics)).

## Interface — the machine half

**[`metrics.schema.json`](metrics.schema.json)** declares each family (name, type, labels and
the bounded value set per label); the service **imports it** to register the families, so a
label the schema does not declare cannot be emitted. No error codes: `/metrics` answers 200 or
the process is down.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-METRICS](#gw-metrics) | `families.*` | — | v0 — the cost ledger / `/generation` USD harvest and the capacity-doorbell signal are `⚑ gap` (rows below) |
| [GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit) (owned there) | `families.gateway_sessions_active` | — | linked — the gauge IS the admission counter |
| [GW-CRED-RESOLVE](sessions.md#gw-cred-resolve) (owned there) | `families.gateway_credential_resolve_total` | — | linked — the `outcome` label is that requirement's verdict class |
| [GW-SESSIONS-AUTH](sessions.md#gw-sessions-auth) (owned there) | `families.gateway_control_plane_unauthenticated_total` | — | linked — the rollout knob's soak signal; its increments are rows there |
| [GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit) §Capacity (owned there) | `families.gateway_cells_cooled`, `families.gateway_credentials_rejected` | — | linked — the admission's transport facts as gauges |
| [GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity) (owned there) | `families.gateway_cell_cooled_until_seconds` | — | linked — which cells are cooled and until when; the cooldown rule is rows there, the series' shape is rows below |
| [GW-MODEL-TIERS](catalog.md#gw-model-tiers) (owned there) | `families.gateway_tier_cell` | — | linked — the stored derivation as series; its values are rows there |
| [GW-RAIL-ANTHROPIC](anthropic-messages.md#gw-rail-anthropic) / [GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter) (owned there) | `families.gateway_requests_incomplete_total` | — | linked — the stream-completeness rule |
| [GW-CATALOG-GO](catalog.md#gw-catalog-go) (owned there) | `families.gateway_go_catalog_*` | — | linked — the Go catalog's freshness, size and refresh outcomes; their values are rows there |
| [GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter) (owned there) | `families.gateway_provider_requests_total`, `families.gateway_provider_failovers_total` | — | linked — the provider axis: attempts per cell and failovers; their values are rows there and below |
| [GW-CATALOG-OR](catalog.md#gw-catalog-or) (owned there) | `families.gateway_openrouter_catalog_*`, `families.gateway_openrouter_cells`, `families.gateway_canary_*` | — | linked — the OpenRouter catalog's freshness and refresh outcomes, the cells by entry state, the canary meter and verdicts; their values are rows there |
| [GW-CODEX-HEADROOM §Gauges](openai-responses.md#gauges) (owned there) | `families.gateway_subscription_utilization`, `families.gateway_subscription_reset_seconds` | — | linked — on the codex rail the two gauges come from an ACCEPTED headroom report, not from headers; their values are rows there |
| [GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom) (owned there) | `families.gateway_subscription_utilization`, `families.gateway_subscription_reset_seconds` | — | linked — on the opencode rail the two gauges come from an ACCEPTED Go usage reading; their values are rows there |
| [GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom) (owned there) | `families.gateway_opencode_usage_poll_total` | — | linked — the gateway's own Go usage poll by outcome, every outcome from 0 under a policy with the headroom block; its values are rows there |
| [GW-CODEX-HEADROOM §Poll](openai-responses.md#poll) (owned there) | `families.gateway_codex_usage_poll_total` | — | linked — the gateway's own usage poll by outcome, every outcome from 0; its values are rows there |
| [GW-CODEX-HEADROOM §Upstream headers](openai-responses.md#upstream-headers) (owned there) | `families.gateway_codex_upstream_headroom_total` | — | linked — the relayed answers' headroom-header reads by outcome, every outcome from 0; its values are rows there |
| [GW-WIRE-PROBE](wire.md#gw-wire-probe) (owned there) | `families.gateway_wire_probe_total` | — | linked — the declared probes by source and outcome; `source` only takes names the declarations file declares; its values are rows there |
| [GW-LEADER](health.md#gw-leader) (owned there) | `families.gateway_leader`; every family's `x-scope` | — | linked — whether this pod leads, and which families only the leader renders ([below](#store-derived-gauges-come-from-the-leader)) |

## Flow overview

```mermaid
flowchart LR
  A["POST /sessions"] --> S["sessions_active · sessions_total\nstrikes_total · sessions_reaped_total"]
  Q["a data-plane request"] --> R["requests_total by status\nupstream_seconds · tokens_total"]
  Q --> W["the subscription windows\n(utilization · reset)"]
  Q --> C["credential verdicts ·\ntransport facts"]
  Q --> P["the provider families\n(openrouter cells, failovers)"]
  S & R & W & C & P --> L{"every label value\nin its bounded set?"}
  L -->|yes| E["the exposition: HELP + TYPE,\nevery rail from 0"]
  L -->|no| O["rendered as other —\nnever a task, session or token"]
  click A href "#sessions-and-outcomes-are-counted" "Sessions and outcomes are counted" _self
  click S href "#sessions-and-outcomes-are-counted" "Sessions and outcomes are counted" _self
  click Q href "#requests-are-counted-by-status" "Requests are counted by status" _self
  click R href "#tokens-and-upstream-time-are-observed-per-rail" "Tokens and upstream time" _self
  click W href "#the-subscription-windows-are-read" "The subscription windows are read" _self
  click C href "#credential-verdicts-and-transport-facts" "Credential verdicts and transport facts" _self
  click P href "#the-provider-families" "The provider families" _self
  click L href "#labels-are-bounded-sessions-and-requests" "Labels are bounded" _self
  click E href "#every-family-is-declared" "Every family is declared" _self
  click O href "#no-unbounded-label-ever" "No unbounded label, ever" _self
  E --> G["store-derived gauges:\nthe leader's only"]
  click G href "#store-derived-gauges-come-from-the-leader" "Store-derived gauges come from the leader" _self
```

An admission answer increments the [session families](#sessions-and-outcomes-are-counted); a
data-plane request increments the [request families](#requests-are-counted-by-status), observes
[tokens and upstream time](#tokens-and-upstream-time-are-observed-per-rail), reads the
[subscription windows](#the-subscription-windows-are-read), records
[credential verdicts and transport facts](#credential-verdicts-and-transport-facts) and, on the
openrouter rail, the [provider families](#the-provider-families). Every label value passes the
bounded sets ([labels](#labels-are-bounded-sessions-and-requests), [no unbounded
label](#no-unbounded-label-ever)); the alert-read families render
[every rail from 0](#every-rail-renders-from-0) and [every family is declared](#every-family-is-declared).
Of several pods, only the [leader](health.md#gw-leader) renders the gauges it reads from the store
([store-derived gauges](#store-derived-gauges-come-from-the-leader)).

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-METRICS](#gw-metrics) | the families | v0 — the cost ledger / `/generation` USD harvest and the capacity-doorbell signal are `⚑ gap` (rows below) |

## GW-METRICS

The gateway renders one Prometheus text exposition from in-process counters and gauges, no
registry library in between. A counter increments at the moment its event happens — an admission
answer, a data-plane answer, a strike written, a session reaped, a credential verdict, a probe —
and a gauge reads its source at render time (active sessions, cooled cells, rejected credentials,
the subscription windows the store holds). A gauge whose source is the store renders on the
[leader](../glossary.md#leader) only ([§Store-derived gauges come from the leader](#store-derived-gauges-come-from-the-leader)). Every label value is checked against its family's declared set
before it becomes a series: a value outside the set renders as `other`, so a task key, a session
id, a token or a model that neither the policy nor the stored tier derivation names can never create a series. No family carries a label named `task`, `session`, `id` or `token`, and `model` is a label on the two provider families, the rail choice, the two routing-state gauges and `gateway_subscription_scope_claimed` only.

⚖ The routing state is two leader-rendered gauges, read from the store at render time. `gateway_cell_cooled_until_seconds` has one series per cooled (rail, model, provider) cell — the cells [GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity) cools on a 429, whichever task's ride cooled them — whose value is the unix second the cooldown ends, and no series for a cell that is not cooled (the alternative, a series at 0 per known cell, would render every cell of every rail forever). `gateway_tier_cell` has one series at 1 per model of the stored derivation's list for a (rail, tier) — the list the admission walks ([GW-MODEL-TIERS](catalog.md#gw-model-tiers)) — `position` counting from 1. ⚖ A rail with no stored derivation has no series, as the admission holds that rail (`tiers-underived`); the alternative, a series per model of the policy's `rails.<rail>.models`, would show lists that order nothing. Both families render their `# HELP` and `# TYPE` lines on the leader whatever the store holds; a fresh leader carries no sample line of either. Neither carries a `state` label ⚖: a label whose value changes makes two series of one cell across the change, so "cooled" is read by joining the two gauges on `(rail, model)` (the alternative, `state` on `gateway_tier_cell`, was not taken). On both, `model` is an id the stored derivation lists or the policy names on that rail, and `provider` is the cooled cell's provider slug. On `gateway_rail_choice_total`, `model` is the twin's openrouter spelling, an id of `rails.openrouter.models`.

Unverified — expected to hold, no row yet: a cell a 2xx clears early ([GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity)) has no series at the next render; a model that leaves a derived list at a later refresh leaves no series; a `model` outside both sets renders `other`; a cooled cell that names no provider renders `provider="none"`.

⚖ **The usage scopes are four leader-rendered gauges, read from the store at render time.** An answer the gateway relays on the `anthropic` rail may carry the header `anthropic-ratelimit-unified-usage-scopes`, a JSON object: under `claimed`, the [usage scope](../glossary.md#usage-scope) the answering model draws on — `usage_scope` (the vendor's id for it), `utilization`, `resets_at`, `at_limit`; under `others`, every other scope of the account, keyed by its id, each with the same three readings. From every relayed answer that carries the header, whatever its status, the pod that served it stores one reading per scope the header names — utilization (0–1), reset (unix seconds), at_limit — in place of that scope's earlier reading, and stores for the policy model the call was relayed as ([GW-MODEL-RESOLVE](anthropic-messages.md#gw-model-resolve)) the scope its answer claimed, in place of that model's earlier claim; an answer whose header has no `claimed` leaves the model's claim as it was. The scope a model draws on is the one its own answer claims: a rule, never a model → scope table (the alternative, a table in the policy, is a vendor fact copied by hand). `gateway_subscription_scope_utilization`, `gateway_subscription_scope_reset_seconds` and `gateway_subscription_scope_at_limit` (1 or 0) have one series per stored scope, labelled `rail` and `scope`; `gateway_subscription_scope_claimed` has one series at 1 per model with a stored claim, labelled `rail`, `model` and `scope`. ⚖ `at_limit` is served although the design's list names the utilization, the reset and the claim only: the admission is to stand on it, and a stored value no series shows could be proven by no row (the alternative, storing it unseen). ⚖ `scope` is the second exception to the bounded-label rule, after `release`: its value is the vendor's opaque id, a value a response invented, shown as the vendor sends it (the alternative, a series per claiming model with no id, cannot show a scope no model has claimed, nor two models drawing on one scope). It is bounded three ways instead: an id outside `^[A-Za-z0-9._-]{1,64}$` is never stored, so `other` never appears on it; a header naming more than eight scopes is not read; and a scope whose reset has passed has no series, nor has a claim on it. ⚖ No ceiling is set on the scopes stored across headers: an id comes only from the vendor's answer on the rail's own credential, never from a caller's request, and each lapses at its reset (the alternative, a cap on the stored scopes, needs a rule for which reading to drop). ⚖ Nothing is guessed: an answer without the header stores nothing, and so does one whose header is not what the first sentence describes — not a JSON object, a `claimed` or an `others` that is not an object, a `claimed` whose `usage_scope` is missing or is not a string, an entry lacking a numeric `utilization`, a numeric `resets_at` or a boolean `at_limit`, an id outside the pattern, one id under both `claimed` and `others`, more than eight scopes — the whole header, not the faulty entry alone, and what the store held stands (the alternative, reading the entries that parse, keeps half of an answer the gateway did not understand). On `gateway_subscription_scope_claimed`, `model` is an id the policy names on that rail, else `other`. The four families render their `# HELP` and `# TYPE` lines on the leader whatever the store holds; a fresh leader carries no sample line of any.

Unverified — expected to hold, no row yet: a scope reading stored through a follower renders on the leader; a header on an answer that is not a 200 is read as one on a 200 is; a header naming more than eight scopes stores nothing; a later answer of the same model that claims another scope replaces the model's claim; a `claimed` or an `others` that is not an object stores nothing; a stored scope whose reset passes after it was stored has no series at the next render, nor has a claim on it; an answer whose header has no `claimed` leaves standing the claim an earlier answer of that model stored; a `claimed` with no `usage_scope`, or with one that is not a string, stores nothing; one id under both `claimed` and `others` stores nothing.

`release` is one of the two exceptions (`scope`, above, is the other) ⚖:
it is fixed once at start by [GW-HEALTH's clause](health.md#gw-health), where anything not tag-shaped is
already `unknown` (which itself matches the pattern), so no out-of-pattern `release` reaches the renderer
and `other` never appears on it — `other` on the series and `unknown` on `/healthz` would give one fact
two values. The families an alert
reads with `increase()` or `== 0` render every label value from `0` on a fresh process (`rail` on
the credential and session families and on `gateway_cells_cooled`, every `(route, reason)` on the control-plane family), so a
flat series reads as "no such event" and an absent one as "never scraped"; the codex rail's two
families render only while the policy declares that rail, and the Go usage poll's one only while the policy carries `rails.opencode.headroom`
([GW-CODEX-HEADROOM](openai-responses.md#gw-codex-headroom); [GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom)). The codex rail's `gateway_sessions_active{rail="codex"}`
renders `0` even where no policy declares it — the rail ships dark ⚖. Values owned by another
requirement (the Go and OpenRouter catalogs, the canary, the codex headroom, the rail choice) are
rows there; this page proves the families' shape and the counters the gateway alone drives. On a fresh gateway that leads, every family of the schema renders its `# HELP` and `# TYPE` lines, with or without a sample line — except the codex rail's two and the Go usage poll's one, as above.

The four request-grain families (`gateway_requests_total`, `gateway_tokens_total`,
`gateway_requests_incomplete_total`, `gateway_upstream_seconds` — all three sample kinds) carry
`traffic`, so one selector (`{traffic="real"}`) returns real-traffic-only numbers. It is read from
the session the request rides on: `synthetic` when that session was admitted with role `prober` (the
role the probe ticks and the entry canary ride as), `real` for every other role, and `none` on a
request no live session owns — exactly the answers whose `rail` is `none`, an expired or released
token included, whatever role its session had (an expired `prober` token is `none`, not
`synthetic`). Three values, not `role` itself, on the latency histogram and the incomplete counter: `role` would multiply the buckets by seven ⚖.
The two plain counters, `gateway_requests_total` and `gateway_tokens_total`, also carry the session's `role` and `stack` ⚖ — spend and traffic by who rode are then a `sum by`, at the cost of at most (8 roles × the policy's stacks + 2) times their series, and no bucket (the alternative, a second pair of families with the identity labels, would count every request twice). Both are read from the session like `traffic`: its role and its stack (a policy key, else `other`), and `none` for both on a request no live session owns.

⚖ `gateway_sessions_total` and `gateway_tokens_total` render from `0` on a fresh process, on every pod, one series for each label set the policy can produce. For every role of the policy and every stack key of the policy: `gateway_sessions_total` with `decision="dispatch"` for each rail of `roles.<role>.rails` that the policy declares, and with `rail="none"`, `decision="defer"`; `gateway_tokens_total` for the same (role, stack, rail) sets in each of the four classes, with the `traffic` the role decides (`synthetic` for `prober`, `real` for every other role). `increase()` never counts a series' first sample, so a series born at its first event loses that event at every process start (read on the live Prometheus 2026-12-20: 709 sessions by `increase()` over 7 d against 816 in the raw samples). The alternative, a correction in each query, is a rule every panel and alert would have to remember. ⚖ No other set is rendered from `0`. Three that a reader could expect are ruled out: the stack `other` (an unknown stack is an error, not a population the policy names), every set of `gateway_requests_total` (its `status` is open-ended, so its sets cannot be listed before the event), and a token series with `rail="none"` (no session, no usage).

Unverified — expected to hold, no row yet: a token series with `rail="none"` has no line on a fresh gateway; `gateway_tokens_total` renders the same sets from `0` on a follower as on the leader; a rail a role lists that the policy does not declare has no series.

**World: [policy-default](../worlds/README.md#policy-worlds)** with the upstream behaviour the
`world` cell names ([worlds](../worlds/README.md#upstream-behaviours-fake-upstreams)); the provider
rows ride the [openrouter-endpoints](../worlds/README.md#the-openrouter-endpoints-world) snapshot. The two Go-reading rows of [§Store-derived gauges come from the leader](#store-derived-gauges-come-from-the-leader) ride [policy-go](../worlds/README.md#policy-worlds) instead.
Legend, shared by the tables below: `event` = what happened before the read (`none` = a fresh
gateway; `a worker dispatched on opencode` = one `POST /sessions` for stack `platform`, role
`worker`, admitted on the Go rail; `one openai call on <rail>` = a worker session of stack `platform` on that rail,
harness `goose`, then one `POST /openai/v1/chat/completions`, `streamed` = with `stream: true`;
`one call on anthropic` = a reviewer session of stack `platform`, harness `claude`, then one `POST /anthropic/v1/messages`;
`every family driven` = a dispatch and a served openai call, a reviewer session and a served
anthropic call, a truncated stream (the Go fake set to `upstream-stream-truncated` for that one call, then back), a `no-verdict` outcome, an unknown stack, an unknown token and a
transient credential); `series` = the sample line read from `GET /metrics`; `value?` = its value; every table reads one gateway that is the leader, unless its own legend names two.

#### The families — counters

| family | labels | what it counts |
|---|---|---|
| `gateway_sessions_total` | `rail`, `role`, `stack`, `decision` | every `POST /sessions` answer; `rail` = `none` on a defer ⚖ |
| `gateway_requests_total` | `rail`, `dialect`, `status`, `traffic`, `role`, `stack` | every data-plane request, by the status the gateway returned |
| `gateway_tokens_total` | `rail`, `class`, `traffic`, `role`, `stack` | usage recorded from upstream bodies in four classes: `in` (UNCACHED input — the openai dialect's `prompt_tokens` minus `cached_tokens`), `cache_read`, `cache_write`, `out` — the split the window draw and the cost ledger price from ⚖ |
| `gateway_credential_resolve_total` | `rail`, `outcome` | every ref resolution verdict |
| `gateway_upstream_auth_rejected_total` | `rail` | every upstream 401/403 the gateway reads as a CREDENTIAL verdict — the request answered 424 `upstream-auth` ([GW-CRED-BOUNDARY](anthropic-messages.md#gw-cred-boundary); a policy refusal, 403 `upstream-refused`, is not counted here): the event series the dead-key alert reads; `gateway_credentials_rejected` below is the state. Every rail renders from 0 ⚖ |
| `gateway_strikes_total` | `class`, `source` | strikes written to the store ([GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome)): `class` a strike class of the one vocabulary, `source` `outcome` (the consumer) or `gateway` (a transport fact) |
| `gateway_sessions_reaped_total` | `rail` | sessions released because their pod was gone ([GW-SESSIONS-LIVENESS](sessions.md#gw-sessions-liveness)); every rail renders from 0 |
| `gateway_codex_usage_poll_total` | `outcome` | the codex rail's usage polls by outcome ([GW-CODEX-HEADROOM §Poll](openai-responses.md#poll)): `accepted` = the headroom took the report; the rest name why it did not. The family exists only while the policy declares the codex rail, then every outcome renders from 0 ⚖ — the alerts read `increase()` (an undeclared rail has no series, so `CodexUsagePollSilent` cannot fire on it) |
| `gateway_opencode_usage_poll_total` | `outcome` | the Go rail's usage polls by outcome ([GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom)): `accepted` = the headroom took the reading; the rest name why it did not. The family exists only while the policy carries `rails.opencode.headroom`, then every outcome renders from 0 ⚖ |
| `gateway_codex_upstream_headroom_total` | `outcome` | the codex rail's relayed answers read for their `x-codex-*` headroom headers ([GW-CODEX-HEADROOM §Upstream headers](openai-responses.md#upstream-headers)): `accepted` = the headroom took the report, `absent` = no window header on the answer, the rest name the refusal. Declared-gated and rendered from 0 exactly like the poll family ⚖ |
| `gateway_wire_probe_total` | `source`, `outcome` | the declared wire probes ([GW-WIRE-PROBE](wire.md#gw-wire-probe)): `ok` = an answer recorded, `no-credential` = the rail's lifecycle gave none so nothing was fetched, `fetch-failed` = a non-200 or an unreachable upstream; `source` is a name the declarations file declares. With no declarations the family has HELP and TYPE and no series ⚖ |
| `gateway_store_buffer_dropped_total` | — | request rows dropped from the full request buffer during a store outage — the oldest, past the bound ([GW-STORE-OUTAGE](anthropic-messages.md#gw-store-outage)); renders from 0 |
| `gateway_credential_probes_total` | `rail`, `outcome` | re-verifications of a rejected credential ([§Capacity](sessions.md#gw-sessions-capacity)): `cleared` (a 2xx), `rejected` (a credential verdict again), `inconclusive` (no verdict) |
| `gateway_requests_incomplete_total` | `rail`, `dialect`, `reason`, `traffic` | 2xx answers whose body stopped before its end — `no-terminal`, `timeout`, `transport-error`, `client-closed` ([GW-RAIL-ANTHROPIC](anthropic-messages.md#gw-rail-anthropic)) |
| `gateway_go_catalog_refresh_total` | `source`, `outcome` | refresh attempts by outcome; every pair renders from 0 ([GW-CATALOG-GO](catalog.md#gw-catalog-go)) |
| `gateway_go_catalog_models_dropped_total` | `source`, `reason` | listed models a refresh dropped, by reason — a wire dialect the parser does not know (drop-and-count, #2933) |
| `gateway_control_plane_unauthenticated_total` | `route`, `reason` | every control-plane call with no valid caller token — admitted under `control_plane_auth: observe`, refused under `enforce`; every (`route`, `reason`) pair renders from 0, so a flat series reads as "no such call" ⚖ |
| `gateway_provider_requests_total` | `rail`, `model`, `provider`, `outcome` | every ATTEMPT on a (rail, model, provider) cell of the openrouter rail by how it ended ([GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)): `ok`, `incomplete`, the pre-byte failures the gateway fails over on (`5xx`, `429`, `unreachable`, `timeout`, `content-type`, `provider-error`) and the request-scoped answers it never does (`refused`, `auth`, `edge`). ⚖ `model` is bounded to the POLICY's openrouter ids, `provider` to the endpoint SNAPSHOT's slugs plus `unattributed` — never a value a response invented (one slugged by rule renders `other`) |
| `gateway_provider_failovers_total` | `model`, `from`, `to` | requests reissued to the next provider before the first byte; the same bounds |
| `gateway_openrouter_catalog_refresh_total` | `outcome` | OpenRouter catalog refresh attempts by outcome; every outcome renders from 0 ([GW-CATALOG-OR](catalog.md#gw-catalog-or)) |
| `gateway_canary_rides_total` | `outcome` | canary verdicts: `eligible` (a clean ride), `excluded` (a struck one) — and `no-verdict` (a 429'd one: the cell backs off, nothing is judged); every outcome renders from 0 on a fresh process ⚖ |
| `gateway_canary_admissions_total` | `outcome` | canary admissions by answer: `dispatch`, `budget`, `not-due`, `not-in-catalog`; every outcome renders from 0 on a fresh process ⚖ |
| `gateway_rail_choice_total` | `model`, `rail`, `reason` | admissions where the tier named one model on two allowed rails ([GW-MODEL-TIERS §The rail choice](catalog.md#the-rail-choice)), by the rail that walked first and why — `price`, `clean-rate`, `headroom`, `not-in-catalog`, `no-eligible-endpoint`, `order`; ⚖ `model` is the twin's openrouter spelling, the provider families' bound |

#### The families — gauges and the histogram

| family | type | labels | what it reads |
|---|---|---|---|
| `gateway_store_outage` | gauge | — | 1 while this pod's store does not answer (its store-outage flag is set), else 0 ([GW-STORE-OUTAGE §Readiness through an outage](anthropic-messages.md#readiness-through-an-outage)): readiness stays green through an outage, so this is the series an alert reads — `GatewayStoreUnreachable` (2 m, per pod) |
| `gateway_sessions_active` | gauge | `rail` | sessions neither released nor expired, per rail — the admission counter |
| `gateway_upstream_seconds` | histogram | `rail`, `traffic` | upstream round-trip, first byte to last |
| `gateway_subscription_utilization` | gauge | `rail`, `window` | the store's latest `anthropic-ratelimit-unified-<window>-utilization` (0–1) seen on the subscription rail, by whichever pod — capacity, not dollars ⚖; on the codex rail the last ACCEPTED headroom report's `used_percent` / 100 ([GW-CODEX-HEADROOM §Gauges](openai-responses.md#gauges)); on the opencode rail the last ACCEPTED Go usage reading's `percent` / 100, on the windows `rolling`, `weekly`, `monthly` ([GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom)) |
| `gateway_subscription_reset_seconds` | gauge | `rail`, `window` | the store's latest `anthropic-ratelimit-unified-<window>-reset` (unix seconds) seen on the subscription rail, by whichever pod; on the codex rail the accepted report's `resets_at`; on the opencode rail the accepted reading's `resetsAt` |
| `gateway_subscription_scope_utilization` | gauge | `rail`, `scope` | the store's latest utilization (0–1) of a [usage scope](../glossary.md#usage-scope), read from a relayed answer's `anthropic-ratelimit-unified-usage-scopes` header by whichever pod — a series only while the scope's reset is ahead |
| `gateway_subscription_scope_reset_seconds` | gauge | `rail`, `scope` | that scope's `resets_at` (unix seconds) |
| `gateway_subscription_scope_at_limit` | gauge | `rail`, `scope` | 1 while that scope's latest reading says `at_limit`, else 0 |
| `gateway_subscription_scope_claimed` | gauge | `rail`, `model`, `scope` | 1 for the scope the model's latest answer claimed — the scope that model draws on; a series only while that scope has one |
| `gateway_cells_cooled` | gauge | `rail` | (rail, model, provider) cells an upstream 429 cooled, until their reset — admission skips them ([§Capacity](sessions.md#gw-sessions-capacity)); counted per rail (`model` is no label on this gauge); every rail renders from 0 |
| `gateway_cell_cooled_until_seconds` | gauge | `rail`, `model`, `provider` | the unix second each cooled (rail, model, provider) cell's cooldown ends ([§Capacity](sessions.md#gw-sessions-capacity)) — a series only while the cell is cooled; `gateway_cells_cooled` is its count per rail |
| `gateway_tier_cell` | gauge | `rail`, `tier`, `model`, `position` | 1 for each model of the list the admission walks for the (rail, tier) ([GW-MODEL-TIERS](catalog.md#gw-model-tiers)), `position` from 1 in walk order |
| `gateway_credentials_rejected` | gauge | `rail` | rail credentials an upstream 401/403 rejected, until a 2xx on them or a new value — the alert hook for a dead key; every rail renders from 0 ⚖ |
| `gateway_go_catalog_age_seconds` | gauge | `source` | seconds since the source's last good snapshot was fetched — absent until one exists ([GW-CATALOG-GO](catalog.md#gw-catalog-go)) |
| `gateway_go_catalog_models` | gauge | `source` | models in the source's last good snapshot; 0 = none yet |
| `gateway_go_catalog_last_outcome` | gauge | `source`, `outcome` | 1 for the outcome of the source's latest attempt (the leader's, as the store records it — so it survives a restart), 0 for the others |
| `gateway_go_catalog_policy_models_missing` | gauge | `source` | policy Go models the source's snapshot does not cover — a count, so no `model` label |
| `gateway_openrouter_catalog_age_seconds` | gauge | — | seconds since the last good OpenRouter catalog refresh ([GW-CATALOG-OR](catalog.md#gw-catalog-or)) — absent until one exists; `OpenRouterCatalogStale` reads it |
| `gateway_openrouter_catalog_models` | gauge | — | models in the last good snapshot; 0 = none yet |
| `gateway_openrouter_catalog_last_outcome` | gauge | `outcome` | 1 for the latest attempt's outcome, 0 for the others — `OpenRouterCatalogParseFailed` reads it |
| `gateway_openrouter_cells` | gauge | `state` | (model, provider) cells of the catalog by entry state — `candidate`, `eligible`, `excluded`; a provider's service tiers are one cell; every state renders from 0 on a fresh process ⚖ |
| `gateway_canary_spend_usd` | gauge | — | metered canary spend over the trailing day at the cell's endpoint price |
| `gateway_canary_budget_exhausted` | gauge | — | 1 while the canary cap (per refresh or per day) is spent and candidate cells wait — `GatewayCanaryBudgetExhausted` reads it |
| `gateway_tier_evidence_age_seconds` | gauge | — | seconds since the benched set's `as_of` behind the walked tier derivation ([GW-MODEL-TIERS §The evidence age](catalog.md#the-evidence-age)) — absent while there is no derivation; `TierEvidenceStale` reads it |
| `gateway_build_info` | gauge | `release` | 1 for the release the process started as (the value [`/healthz`](health.md#gw-health) answers) — set once, for the process's life |
| `gateway_leader` | gauge | — | 1 while this process is the [leader](../glossary.md#leader) — it runs the background loops and renders the store-derived gauges — 0 otherwise ([GW-LEADER](health.md#gw-leader)); every pod renders it |
| `gateway_db_mode` | gauge | `mode` | 1 for the [store mode](../glossary.md#store-mode) the gateway opened at start (`pvc`, `memory`, `postgres`), 0 for the others — set once, for the process's life; `GatewayStoreMemoryMode` reads it |

#### Sessions and outcomes are counted

Legend (above); `a worker dispatched on opencode, then released` = the same, then `DELETE /sessions/{id}`;
`every worker rail full, a worker deferred` = the Go and OpenRouter caps filled with worker
sessions, then one more `POST /sessions` (deferred `rail-capacity`); `a worker session reports
no-verdict` = `POST /sessions/{id}/outcome {class: no-verdict}` on a dispatched worker; `a bound
opencode session whose pod is gone, one reaper pass` = a session bound to pod `fixer-1`, its env
pulled, the pod gone, then the reaper runs once ([GW-SESSIONS-LIVENESS](sessions.md#gw-sessions-liveness)).

| description | world | event | series | value? |
|---|---|---|---|---|
| a dispatch raises the active gauge | `policy-default · upstream-ok` | `a worker dispatched on opencode` | `gateway_sessions_active{rail="opencode"}` | `1` |
| a release lowers it | `policy-default · upstream-ok` | `a worker dispatched on opencode, then released` | `gateway_sessions_active{rail="opencode"}` | `0` |
| a dispatch is counted with its identity | `policy-default · upstream-ok` | `a worker dispatched on opencode` | `gateway_sessions_total{rail="opencode",role="worker",stack="platform",decision="dispatch"}` | `1` |
| a defer is counted with no rail ⚖ | `policy-default · upstream-ok` | `every worker rail full, a worker deferred` | `gateway_sessions_total{rail="none",role="worker",stack="platform",decision="defer"}` | `1` |
| a strike is counted by class and source | `policy-default` | `a worker session reports no-verdict` | `gateway_strikes_total{class="no-verdict",source="outcome"}` | `1` |
| a reaped session is counted on its rail | `policy-default` | `a bound opencode session whose pod is gone, one reaper pass` | `gateway_sessions_reaped_total{rail="opencode"}` | `1` |

#### Requests are counted by status

Legend (above); `an expired token on /anthropic/v1/messages` = a reviewer session on the
subscription rail whose `session_ttl_s` has passed, then one `POST /anthropic/v1/messages` with
its token, answered 401.

| description | world | event | series | value? |
|---|---|---|---|---|
| a served request is counted by status | `policy-default · upstream-ok` | `one openai call on opencode` | `gateway_requests_total{rail="opencode",dialect="openai",status="200",traffic="real",role="worker",stack="platform"}` | `1` |
| a refused request is counted by its status ⚖ | `policy-default · upstream-ok` | `an expired token on /anthropic/v1/messages` | `gateway_requests_total{rail="none",dialect="anthropic",status="401",traffic="none",role="none",stack="none"}` | `1` |
| an upstream 429 keeps its status | `policy-default · upstream-429` | `one openai call on openrouter` | `gateway_requests_total{rail="openrouter",dialect="openai",status="429",traffic="real",role="worker",stack="platform"}` | `1` |
| an upstream auth rejection is answered 424 and counted at it | `policy-default · upstream-401` | `one openai call on opencode` | `gateway_requests_total{rail="opencode",dialect="openai",status="424",traffic="real",role="worker",stack="platform"}` | `1` |
| an unreachable upstream is answered 502 and counted at it | `policy-default · upstream-down` | `one openai call on opencode` | `gateway_requests_total{rail="opencode",dialect="openai",status="502",traffic="real",role="worker",stack="platform"}` | `1` |

#### Tokens and upstream time are observed per rail

Legend (above); `upstream-ok-cached` = the anthropic fake answers `usage {input_tokens: 12,
cache_read_input_tokens: 300, cache_creation_input_tokens: 40, output_tokens: 7}`.

| description | world | event | series | value? |
|---|---|---|---|---|
| uncached input tokens are counted as in | `policy-default · upstream-ok-cached` | `one call on anthropic` | `gateway_tokens_total{rail="anthropic",class="in",traffic="real",role="reviewer",stack="platform"}` | `12` |
| cache reads are counted as cache_read | `policy-default · upstream-ok-cached` | `one call on anthropic` | `gateway_tokens_total{rail="anthropic",class="cache_read",traffic="real",role="reviewer",stack="platform"}` | `300` |
| cache writes are counted as cache_write | `policy-default · upstream-ok-cached` | `one call on anthropic` | `gateway_tokens_total{rail="anthropic",class="cache_write",traffic="real",role="reviewer",stack="platform"}` | `40` |
| output tokens are counted as out | `policy-default · upstream-ok-cached` | `one call on anthropic` | `gateway_tokens_total{rail="anthropic",class="out",traffic="real",role="reviewer",stack="platform"}` | `7` |
| upstream time is observed per rail | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_upstream_seconds_count{rail="anthropic",traffic="real"}` | `1` |

#### Real and synthetic traffic are told apart

Legend (above); `one call on anthropic by a prober` = a `prober` session for stack `platform`,
harness `claude`, then one `POST /anthropic/v1/messages` (the subscription rail is the prober's only
rail in this world); `an expired prober token on /anthropic/v1/messages` = a `prober` session on the
subscription rail whose `session_ttl_s` has passed, then one `POST /anthropic/v1/messages` with its token, answered 401.

| description | world | event | series | value? |
|---|---|---|---|---|
| a reviewer's request is real traffic | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_requests_total{rail="anthropic",dialect="anthropic",status="200",traffic="real",role="reviewer",stack="platform"}` | `1` |
| a prober's request is synthetic traffic ⚖ | `policy-default · upstream-ok` | `one call on anthropic by a prober` | `gateway_requests_total{rail="anthropic",dialect="anthropic",status="200",traffic="synthetic",role="prober",stack="platform"}` | `1` |
| a prober's tokens are synthetic | `policy-default · upstream-ok-cached` | `one call on anthropic by a prober` | `gateway_tokens_total{rail="anthropic",class="in",traffic="synthetic",role="prober",stack="platform"}` | `12` |
| an expired prober token is none, not synthetic ⚖ | `policy-default · upstream-ok` | `an expired prober token on /anthropic/v1/messages` | `gateway_requests_total{rail="none",dialect="anthropic",status="401",traffic="none",role="none",stack="none"}` | `1` |
| a prober's upstream time is synthetic | `policy-default · upstream-ok` | `one call on anthropic by a prober` | `gateway_upstream_seconds_count{rail="anthropic",traffic="synthetic"}` | `1` |
| a prober's upstream buckets are synthetic | `policy-default · upstream-ok` | `one call on anthropic by a prober` | `gateway_upstream_seconds_bucket{rail="anthropic",traffic="synthetic",le="+Inf"}` | `1` |

#### The subscription windows are read

Legend (above); the anthropic fake answers every call with the live header set of 2026-10-16:
`anthropic-ratelimit-unified-{5h,7d}-utilization` = `0.13` / `0.67`,
`anthropic-ratelimit-unified-{5h,7d}-reset` = `1792172400` / `1792274400`.

| description | world | event | series | value? |
|---|---|---|---|---|
| the 5h utilization is the header's | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_subscription_utilization{rail="anthropic",window="5h"}` | `0.13` |
| the 7d utilization is the header's | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_subscription_utilization{rail="anthropic",window="7d"}` | `0.67` |
| the 5h reset is the header's epoch | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_subscription_reset_seconds{rail="anthropic",window="5h"}` | `1792172400` |
| the 7d reset is the header's epoch | `policy-default · upstream-ok` | `one call on anthropic` | `gateway_subscription_reset_seconds{rail="anthropic",window="7d"}` | `1792274400` |

#### The usage scopes are read

Legend (above); the anthropic fake answers the call with the 5h / 7d set of [§The subscription windows are read](#the-subscription-windows-are-read) and the `anthropic-ratelimit-unified-usage-scopes` header the `scopes` cell gives (`no such header` = its set has none; `not-json` = the header's value is the text `not-json`; `—` = no call is made); `T` = the gateway's clock when the call is answered; in `policy-default` the reviewer's call rides `claude/sonnet`; `S1` = `{"claimed": {"usage_scope": "scope-a", "utilization": 0.39, "resets_at": T + 3600, "at_limit": false}, "others": {"scope-b": {"utilization": 1.0, "resets_at": T + 7200, "at_limit": true}}}`; `S2` = `{"others": {"scope-a": {"utilization": 0.41, "resets_at": T + 3600, "at_limit": false}}}`; `S-past` = `S1` with `scope-a`'s `resets_at` = `T − 1`; `S-bad-id` = `S1` with the key `scope b/2` in place of `scope-b`; `S-no-reset` = `S1` without `scope-b`'s `resets_at`; every `resets_at` is a unix second and the ids are synthetic; `value?` = the sample's value, `absent` = no such line.

| description | world | event | scopes | series | value? |
|---|---|---|---|---|---|
| a claimed scope's utilization is served under the vendor's id ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `0.39` |
| its reset is the header's second | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_reset_seconds{rail="anthropic",scope="scope-a"}` | `T + 3600` |
| a scope the answer lists under others is read too | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-b"}` | `1` |
| a scope at its limit serves 1 ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_at_limit{rail="anthropic",scope="scope-b"}` | `1` |
| a scope under its limit serves 0 | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_at_limit{rail="anthropic",scope="scope-a"}` | `0` |
| the model whose answer claimed the scope is named ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_claimed{rail="anthropic",model="claude/sonnet",scope="scope-a"}` | `1` |
| a scope listed under others is claimed by no model | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S1` | `gateway_subscription_scope_claimed{rail="anthropic",model="claude/sonnet",scope="scope-b"}` | `absent` |
| an answer that claims nothing names no model | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S2` | `gateway_subscription_scope_claimed{rail="anthropic",model="claude/sonnet",scope="scope-a"}` | `absent` |
| an answer without the header reads nothing | `policy-default · upstream-ok` | `one call on anthropic` | `no such header` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |
| a header that is no JSON object reads nothing | `policy-default · upstream-ok-usage` | `one call on anthropic` | `not-json` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |
| a scope whose reset has passed has no series ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S-past` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |
| a passed reset is not a fault of the header: its other scope is read ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S-past` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-b"}` | `1` |
| an id outside the pattern: nothing of the header is read ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S-bad-id` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |
| an entry lacking a reading: nothing of the header is read ⚖ | `policy-default · upstream-ok-usage` | `one call on anthropic` | `S-no-reset` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |
| a fresh gateway names no scope | `policy-default` | `none` | `—` | `gateway_subscription_scope_utilization{rail="anthropic",scope="scope-a"}` | `absent` |

#### Credential verdicts and transport facts

Legend (above); `the anthropic ref is a definitive miss, a prober asks` = the stack's
`claude-session` Secret is gone (404), then one `POST /sessions` for role `prober` (whose only rail
is the subscription — deferred `credential-unresolved`); `one openai call on opencode answered 401,
60 s, the re-probe answered upstream-ok` = a worker ride answered `upstream-401-key-expired`, the
fake set back to `upstream-ok`, the clock advanced 60 s, then the re-probe pass runs
([§Capacity](sessions.md#gw-sessions-capacity)).

| description | world | event | series | value? |
|---|---|---|---|---|
| a resolution verdict is counted | `policy-default · upstream-ok` | `the anthropic ref is a definitive miss, a prober asks` | `gateway_credential_resolve_total{rail="anthropic",outcome="definitive"}` | `1` |
| an upstream auth rejection is counted apart | `policy-default · upstream-401` | `one openai call on opencode` | `gateway_upstream_auth_rejected_total{rail="opencode"}` | `1` |
| an unreachable upstream is not an auth rejection | `policy-default · upstream-down` | `one openai call on opencode` | `gateway_upstream_auth_rejected_total{rail="opencode"}` | `0` |
| a cooled cell is counted on its rail | `policy-default · upstream-429` | `one openai call on openrouter` | `gateway_cells_cooled{rail="openrouter"}` | `1` |
| a rejected credential is counted on its rail | `policy-default · upstream-401` | `one openai call on openrouter` | `gateway_credentials_rejected{rail="openrouter"}` | `1` |
| an incomplete stream is counted by reason | `policy-default · upstream-stream-truncated` | `one streamed openai call on opencode` | `gateway_requests_incomplete_total{rail="opencode",dialect="openai",reason="no-terminal",traffic="real"}` | `1` |
| a credential re-probe is counted by outcome | `policy-default · upstream-401-key-expired` | `one openai call on opencode answered 401, 60 s, the re-probe answered upstream-ok` | `gateway_credential_probes_total{rail="opencode",outcome="cleared"}` | `1` |

#### The cooled cells are named

Legend (above); T = the gateway's clock when the 429 is answered; deepinfra answers 429, atlas-cloud serves = a worker ride on the heavy tier of the openrouter-endpoints snapshot, pinned to deepinfra first, whose 429 (upstream-429: retry-after: 30) cools the deepinfra cell until T + 30 and fails over to atlas-cloud; value? = the sample's value, absent = no such line.

| description | world | event | series | value? |
|---|---|---|---|---|
| a cooled cell is named with the second its cooldown ends | `policy-default · openrouter-endpoints` | `deepinfra answers 429, atlas-cloud serves` | `gateway_cell_cooled_until_seconds{rail="openrouter",model="deepseek/deepseek-v4.1-flash",provider="deepinfra"}` | `T + 30` |
| the provider that served is not cooled ⚖ | `policy-default · openrouter-endpoints` | `deepinfra answers 429, atlas-cloud serves` | `gateway_cell_cooled_until_seconds{rail="openrouter",model="deepseek/deepseek-v4.1-flash",provider="atlas-cloud"}` | `absent` |
| a fresh gateway names no cooled cell | `policy-default` | `none` | `gateway_cell_cooled_until_seconds{rail="openrouter",model="deepseek/deepseek-v4.1-flash",provider="deepinfra"}` | `absent` |

#### Every rail renders from 0

A fresh gateway, no request yet. Legend: `family` = the family read; `value?` = the sample of
`<family>{rail="<r>"}` for every rail `anthropic`, `openrouter`, `opencode`, `codex` — the series
exists and holds this value for each.

| description | world | family | value? |
|---|---|---|---|
| every rail's rejection count renders from 0 ⚖ | `policy-default` | `gateway_upstream_auth_rejected_total` | `0` |
| the cooled-cell gauge renders every rail from 0 | `policy-default` | `gateway_cells_cooled` | `0` |
| the rejected-credential gauge renders every rail from 0 ⚖ | `policy-default` | `gateway_credentials_rejected` | `0` |
| the active gauge renders every rail from 0, codex included ⚖ | `policy-default` | `gateway_sessions_active` | `0` |
| the reaped counter renders every rail from 0 | `policy-default` | `gateway_sessions_reaped_total` | `0` |

#### The session and token counters render from 0

Legend: `event` as in the shared legend (`none` = a fresh gateway); in `policy-default`, `roles.worker.rails` = `opencode`, `openrouter`; `roles.reviewer.rails` = `anthropic`, `opencode`; `roles.prober.rails` = `anthropic`; the stack keys are `platform` and `oracle`; `series` = the sample line read from `GET /metrics`; `value?` = its value, `absent` = no such line.

| description | world | event | series | value? |
|---|---|---|---|---|
| a role's dispatch on one of its rails renders from 0 ⚖ | `policy-default` | `none` | `gateway_sessions_total{rail="opencode",role="worker",stack="platform",decision="dispatch"}` | `0` |
| a defer renders from 0 for a role and a stack ⚖ | `policy-default` | `none` | `gateway_sessions_total{rail="none",role="reviewer",stack="oracle",decision="defer"}` | `0` |
| a rail outside the role's list has no dispatch series | `policy-default` | `none` | `gateway_sessions_total{rail="anthropic",role="worker",stack="platform",decision="dispatch"}` | `absent` |
| the stack other is not rendered from 0 ⚖ | `policy-default` | `none` | `gateway_sessions_total{rail="none",role="worker",stack="other",decision="defer"}` | `absent` |
| a token class renders from 0 on a role's rail | `policy-default` | `none` | `gateway_tokens_total{rail="anthropic",class="out",traffic="real",role="reviewer",stack="platform"}` | `0` |
| a prober's token series is synthetic from 0 | `policy-default` | `none` | `gateway_tokens_total{rail="anthropic",class="in",traffic="synthetic",role="prober",stack="platform"}` | `0` |
| a prober has no real token series | `policy-default` | `none` | `gateway_tokens_total{rail="anthropic",class="in",traffic="real",role="prober",stack="platform"}` | `absent` |
| a request series is not rendered from 0 ⚖ | `policy-default` | `none` | `gateway_requests_total{rail="opencode",dialect="openai",status="200",traffic="real",role="worker",stack="platform"}` | `absent` |

#### The provider families

The [openrouter-endpoints](../worlds/README.md#the-openrouter-endpoints-world) world — the snapshot
of `deepseek/deepseek-v4.1-flash`, the openrouter heavy tier; `deepseek/deepseek-v4-flash` (the
standard tier) has no entry and rides unpinned ([GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)). An attempt whose answer names no provider is counted with `provider="unattributed"`; a named provider the snapshot lacks is outside the set and renders `other`.
Legend: `deepinfra answers 500, atlas-cloud serves` = a worker ride on the heavy tier, pinned to
`deepinfra` first, whose 500 fails over to `atlas-cloud`; `a ride on deepseek/deepseek-v4-flash, …`
= a worker ride on the standard tier, the answer naming no provider (`the answer unnamed`) or a
display name the snapshot lacks (`the answer names Sail Research`).

| description | world | event | series | value? |
|---|---|---|---|---|
| a failed attempt is counted on its cell by how it ended | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_requests_total{rail="openrouter",model="deepseek/deepseek-v4.1-flash",provider="deepinfra",outcome="5xx"}` | `1` |
| the serving attempt is counted ok on its cell | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_requests_total{rail="openrouter",model="deepseek/deepseek-v4.1-flash",provider="atlas-cloud",outcome="ok"}` | `1` |
| a failover is counted from and to | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_failovers_total{model="deepseek/deepseek-v4.1-flash",from="deepinfra",to="atlas-cloud"}` | `1` |
| an unpinned attempt that names no provider is unattributed ⚖ | `policy-default · openrouter-endpoints` | `a ride on deepseek/deepseek-v4-flash, the answer unnamed` | `gateway_provider_requests_total{rail="openrouter",model="deepseek/deepseek-v4-flash",provider="unattributed",outcome="ok"}` | `1` |
| a provider the snapshot lacks renders as other ⚖ | `policy-default · openrouter-endpoints` | `a ride on deepseek/deepseek-v4-flash, the answer names Sail Research` | `gateway_provider_requests_total{rail="openrouter",model="deepseek/deepseek-v4-flash",provider="other",outcome="ok"}` | `1` |

#### Labels are bounded: sessions and requests

Legend (above); `family` = the family whose series are read (`any` = every family); `label` = the
label read on them; `values_within?` = the set every value seen lies within (⊆, and at least one
value is seen) — a regular expression where the set is a pattern; the `window` vocabulary is `5h`, `7d` (the header rails and the codex profile), `rolling`, `weekly`, `monthly` (the Go usage reading's names) and `other`.

| description | world | event | family | label | values_within? |
|---|---|---|---|---|---|
| rail is the rail enum plus none | `policy-default · upstream-ok` | `every family driven` | `any` | `rail` | `anthropic, opencode, openrouter, codex, none` |
| role is the role enum | `policy-default · upstream-ok` | `every family driven` | `gateway_sessions_total` | `role` | `worker, reviewer, coordinator, responder, retro, prober, researcher` |
| stack is a policy key, else other ⚖ | `policy-default · upstream-ok` | `every family driven` | `gateway_sessions_total` | `stack` | `platform, oracle, other` |
| decision is the answer enum | `policy-default · upstream-ok` | `every family driven` | `gateway_sessions_total` | `decision` | `dispatch, defer` |
| dialect is the three paths | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_total` | `dialect` | `anthropic, openai, responses` |
| status is a numeric HTTP status | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_total` | `status` | `^[1-5][0-9][0-9]$` |
| class is one of the four usage classes | `policy-default · upstream-ok` | `every family driven` | `gateway_tokens_total` | `class` | `in, cache_read, cache_write, out` |
| traffic is real, synthetic or none | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_total` | `traffic` | `real, synthetic, none` |
| a request's role is the role enum plus none ⚖ | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_total` | `role` | `worker, reviewer, coordinator, responder, retro, prober, researcher, none` |
| a request's stack is a policy key, other or none ⚖ | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_total` | `stack` | `platform, oracle, other, none` |
| tokens carry the same role set | `policy-default · upstream-ok` | `every family driven` | `gateway_tokens_total` | `role` | `worker, reviewer, coordinator, responder, retro, prober, researcher, none` |
| window is a subscription window name | `policy-default · upstream-ok` | `every family driven` | `gateway_subscription_utilization` | `window` | `5h, 7d, rolling, weekly, monthly, other` |

#### Labels are bounded: credentials, the control plane, the catalog

Legend (above); `the strike classes` = the keys of the one vocabulary
([GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome)) that write a strike.

| description | world | event | family | label | values_within? |
|---|---|---|---|---|---|
| outcome is the verdict class | `policy-default · upstream-ok` | `every family driven` | `gateway_credential_resolve_total` | `outcome` | `resolved, definitive, transient` |
| route is the control-plane route | `policy-default · upstream-ok` | `every family driven` | `gateway_control_plane_unauthenticated_total` | `route` | `admit, lookup, release, outcome, list` |
| reason is why no caller identity was read | `policy-default · upstream-ok` | `every family driven` | `gateway_control_plane_unauthenticated_total` | `reason` | `absent, invalid, review-transient` |
| class is a strike class of the one vocabulary | `policy-default · upstream-ok` | `every family driven` | `gateway_strikes_total` | `class` | `the strike classes` |
| source is the strike's writer | `policy-default · upstream-ok` | `every family driven` | `gateway_strikes_total` | `source` | `outcome, gateway` |
| reason is why a 2xx body stopped before its end | `policy-default · upstream-ok` | `every family driven` | `gateway_requests_incomplete_total` | `reason` | `no-terminal, timeout, transport-error, client-closed` |
| release is one tag-shaped value ⚖ | `policy-default · upstream-ok` | `every family driven` | `gateway_build_info` | `release` | `^[A-Za-z0-9._-]{1,64}$` |
| mode is the store mode the gateway opened at start | `policy-default · upstream-ok` | `every family driven` | `gateway_db_mode` | `mode` | `pvc, memory, postgres` |
| source is the catalog source | `policy-default · upstream-ok` | `every family driven` | `gateway_go_catalog_refresh_total` | `source` | `config, docs` |
| the catalog outcome is the refresh outcome | `policy-default · upstream-ok` | `every family driven` | `gateway_go_catalog_refresh_total` | `outcome` | `ok, fetch-failed, parse-failed, implausible` |

#### Labels are bounded: the OpenRouter catalog, the canary, the providers

Legend (above); `a worker admitted at tier light, a twin on both rails` = one `POST /sessions`
for a worker, harness `opencode`, tier `light`, where the tier names one model on both the Go and
the OpenRouter rail ([GW-MODEL-TIERS §The rail choice](catalog.md#the-rail-choice)); `the
openrouter rail's policy models` = every id of `rails.openrouter.models`; `the endpoint snapshot's
slugs, unattributed` = the snapshot's tag-base slugs plus `unattributed`; a `family` cell naming two families reads the series of both, and a `label` cell naming two
labels reads both.

| description | world | event | family | label | values_within? |
|---|---|---|---|---|---|
| state is a cell's entry state ⚖ | `policy-default` | `none` | `gateway_openrouter_cells` | `state` | `candidate, eligible, excluded` |
| a canary ride's outcome is a verdict | `policy-default` | `none` | `gateway_canary_rides_total` | `outcome` | `eligible, excluded, no-verdict` |
| a canary admission's outcome is an answer | `policy-default` | `none` | `gateway_canary_admissions_total` | `outcome` | `dispatch, budget, not-due, not-in-catalog` |
| model is a policy openrouter id ⚖ | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_requests_total, gateway_provider_failovers_total` | `model` | `the openrouter rail's policy models` |
| provider is a snapshot slug or unattributed ⚖ | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_requests_total` | `provider` | `the endpoint snapshot's slugs, unattributed` |
| a failover's from and to are snapshot slugs too ⚖ | `policy-default · openrouter-endpoints` | `deepinfra answers 500, atlas-cloud serves` | `gateway_provider_failovers_total` | `from, to` | `the endpoint snapshot's slugs, unattributed` |
| reason is why the rail choice fell ⚖ | `policy-default · openrouter-endpoints` | `a worker admitted at tier light, a twin on both rails` | `gateway_rail_choice_total` | `reason` | `price, clean-rate, headroom, not-in-catalog, no-eligible-endpoint, order` |
| the rail choice's model is the twin's openrouter spelling ⚖ | `policy-default · openrouter-endpoints` | `a worker admitted at tier light, a twin on both rails` | `gateway_rail_choice_total` | `model` | `the openrouter rail's policy models` |

#### No unbounded label, ever

Legend (above); `absent` = what no series may carry: `the forbidden label names` = the schema's
`forbidden_labels` (`task`, `session`, `id`, `token`) on any family, and `model` on every family but
`gateway_provider_requests_total`, `gateway_provider_failovers_total`, `gateway_rail_choice_total`, `gateway_cell_cooled_until_seconds`, `gateway_tier_cell` and `gateway_subscription_scope_claimed`;
`the ride's identifiers` = the task key, the session id, the session token, the model and the
unknown stack name the drive used, as substrings of the exposition; `found?` = the ones found
(`none`); `the model` = the `model` of the drive's worker dispatch, in the opencode rail's spelling — no `model` label carries it: the drive stores no tier derivation and cools no cell, so neither routing-state gauge has a sample line, and the provider families and the rail choice spell a model as the openrouter rail does.

| description | world | event | absent | found? |
|---|---|---|---|---|
| no task label, ever | `policy-default · upstream-ok` | `every family driven` | `the forbidden label names` | `none` |
| no task key, session id, token, model or unknown stack in the text | `policy-default · upstream-ok` | `every family driven` | `the ride's identifiers` | `none` |

#### Every family is declared

Legend: `families` = the families to find — `the schema's, less the codex rail's and the Go usage poll's` = every key of
`metrics.schema.json` `families` except `gateway_codex_*` (rendered only for a declared codex rail) and `gateway_opencode_usage_poll_total` (rendered only under a policy with `rails.opencode.headroom`);
`undeclared?` = those with no `# HELP` or no `# TYPE` line on a fresh gateway (`none`).

| description | world | families | undeclared? |
|---|---|---|---|
| every family renders HELP and TYPE, zeros included | `policy-default` | `the schema's, less the codex rail's and the Go usage poll's` | `none` |

> Tombstones (removed by PR #3184; one cycle): ~~tokens are counted by class~~ → the four class rows
> of [Tokens and upstream time](#tokens-and-upstream-time-are-observed-per-rail); ~~the subscription
> windows are read~~ → the four rows of [The subscription windows are read](#the-subscription-windows-are-read);
> ~~an upstream auth rejection is counted apart~~ (two series) → "… is counted apart" + "… is
> answered 424 and counted at it"; ~~an unreachable upstream is not an auth rejection~~ (two series)
> → "… is not an auth rejection" + "… is answered 502 and counted at it"; ~~the transport-fact
> gauges render every rail from 0~~ → the cooled-cell and rejected-credential rows of
> [Every rail renders from 0](#every-rail-renders-from-0); ~~an attempt is counted on its cell by
> how it ended~~ (two series) → "a failed attempt …" + "the serving attempt …"; ~~a canary outcome is
> a verdict, an admission an answer~~ → the two canary rows; ~~class is a strike class, source the
> writer~~ → the `class` and `source` rows; ~~no task label, ever~~ (one row, two claims) → the two
> rows above.

> Tombstone (removed by PR #3819; one cycle): ~~window is 5h or 7d~~ → window is a subscription window name
> (the bound widened by the Go usage reading's `rolling` / `weekly` / `monthly`).

#### The running release is an info series

The release is read once at start ([GW-HEALTH](health.md#gw-health)) and rendered as an info series, so
a query can join any family on it (`... * on (pod) group_left (release) gateway_build_info`) and select
the samples since a release started serving. Legend: `GATEWAY_RELEASE` = the environment variable the release is read from at start, as on the
[health page](health.md#the-answer-names-the-running-release) (`unset` = the variable is not set; an unset value and a value that is not tag-shaped both read `unknown`); `series` = the sample line read from
`GET /metrics` on a fresh gateway; `value?` = its value.

| description | world | GATEWAY_RELEASE | series | value? |
|---|---|---|---|---|
| the running release is an info series | `policy-default` | `2026.11.16-g3446cf3bba98` | `gateway_build_info{release="2026.11.16-g3446cf3bba98"}` | `1` |
| no release declared renders unknown ⚖ | `policy-default` | `unset` | `gateway_build_info{release="unknown"}` | `1` |
| a value that is not tag-shaped never becomes a label ⚖ | `policy-default` | `v1 {"x"}` | `gateway_build_info{release="unknown"}` | `1` |

#### The store mode is a gauge

The store mode is decided once, at start, and it decides what a restart keeps: a gateway that fell
open to `memory` admits as normal and forgets every session at the next restart. So the mode is a
gauge for the process's life — all three modes (`pvc`, `memory`, `postgres`) render on every gateway,
the active one at 1. A `postgres` gateway whose store has not answered since start serves no
`/metrics` at all (503 `db-unavailable` — the code is `health.schema.json`'s, which owns it for every path but `/livez`;
[GW-HEALTH](health.md#a-postgres-store-is-waited-for-never-failed-open)), so it renders no series. The alert
that reads it is `GatewayStoreMemoryMode` (group `agent-gateway-db-mode`, `severity: warning`,
`triage: now`): it fires when `gateway_db_mode{mode="memory"}` has been 1 for 5 minutes. A PVC store
is silent, a Postgres store is silent (it never falls open to memory), and so is an image that predates
the family — the alert has no `absent()` leg ⚖.
The alert's four behaviours are unverified here — proven by scenarios S1–S4 of the promtool fixture
`db-mode.promtool-test` beside the rule (`argocd/resources/agent-gateway/prometheusrule.yaml`).

Legend: `store_state` = how `GATEWAY_DB` looks when the gateway starts — `file` = the directory exists
and the database opens writable; `missing-dir` = the directory is absent, so the store falls open;
`postgres` = a `postgresql://` URI whose database answers.
`pvc?` / `memory?` / `postgres?` = the value of `gateway_db_mode{mode="pvc"}` / `{mode="memory"}` /
`{mode="postgres"}` on `GET /metrics` after start.

| description | store_state | pvc? | memory? | postgres? |
|---|---|---|---|---|
| a mounted, writable PVC reads pvc | `file` | `1` | `0` | `0` |
| a fail-open store reads memory | `missing-dir` | `0` | `1` | `0` |
| a postgresql:// store reads postgres | `postgres` | `0` | `0` | `1` |

> Tombstone (removed by PR #3264; one cycle): ~~both modes render on every gateway, the inactive one
> at 0~~ ⚖ → the three rows above: each reads all three series, the inactive ones at `0`.

#### Store-derived gauges come from the leader

A gauge computed from store reads — the session count, the capacity marks, the subscription windows, the usage scopes,
the catalogs' ages, sizes, outcomes and cells, the canary meter, the evidence age; `x-scope: leader` in
[`metrics.schema.json`](metrics.schema.json) — renders on the [leader](health.md#gw-leader) only ⚖: two
pods reading one store would otherwise render one value twice, so `sum()` over pods would double it
(and the alternative, `max()` in every query, is a rule each new panel must remember). A follower
renders those families not at all — no HELP, no TYPE, no series — never a zero, which `max()` would
read as a value. Everything a pod counts itself renders on every pod: every counter (the requests and
admissions it answered, the loops' attempts — a follower's stay at 0) — `gateway_sessions_total` and `gateway_tokens_total` render the policy's label sets from 0 on every pod ([§The session and token counters render from 0](#the-session-and-token-counters-render-from-0)), while a `gateway_requests_total` series whose `(rail, dialect, status, traffic, role, stack)` set names a request this pod never answered has no line on it — the store mode, the build, and
`gateway_leader` itself. The subscription windows are the store's ⚖: an anthropic answer's window headers
are written as a reading by whichever pod served it, a codex or Go headroom report is stored by whichever
pod accepted it ([GW-SESSIONS-CAPACITY §Shared across replicas](sessions.md#shared-across-replicas)), and
the leader renders the stored rows at every scrape — so a report accepted on a follower is on the
leader's exposition (the alternative, a gauge set by the accepting pod, shows it only there, and two
pods' last-seen values disagree). The alerts and dashboard panels over these gauges read `max()`, which
one series answers; `TierEvidenceStale`'s "absent while the gateway serves" leg witnesses with
`gateway_sessions_active`, itself the leader's, so a follower alone never fires it; the poll alerts read
`sum(increase(...))` over per-pod counters that only the leader moves. `GatewayNoLeader` fires when the
pods of the job all render `gateway_leader 0` for 10 minutes — no loop runs (unverified here — proven by the
promtool fixtures `requests.promtool-test`, `tier-evidence.promtool-test`, `go-catalog.promtool-test` and
`codex-headroom.promtool-test`, each with a two-pod scenario, beside
`argocd/resources/agent-gateway/prometheusrule.yaml`).

Two gateways on one Postgres database: A leads, B follows (one attempt each; A's loops are cancelled before
they run, so nothing but the arrange writes), at T0 = 1800000000. Legend: `arrange` = what happens before
both expositions are read — `through B: a worker session on opencode, then one reviewer call on anthropic
(upstream-ok: 5h 0.13)` = B admits a worker on the Go rail, then a reviewer session and one
`POST /anthropic/v1/messages` answered with the live header set above (5h utilization `0.13`); `series` =
the sample line; `on_leader?` / `on_follower?` = its value on A's / B's `GET /metrics` (`absent` = no such
line). The Go catalog snapshot was stored at T0, so its age is `0`.

| description | world | arrange | series | on_leader? | on_follower? |
|---|---|---|---|---|---|
| each pod says whether it leads | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_leader` | 1 | 0 |
| the session count comes from the leader, which counts the follower's admission | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_sessions_active{rail="opencode"}` | 1 | absent |
| a window reading seen on the follower renders on the leader ⚖ | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_subscription_utilization{rail="anthropic",window="5h"}` | 0.13 | absent |
| a capacity-mark gauge comes from the leader alone | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_cells_cooled{rail="openrouter"}` | 0 | absent |
| a catalog age comes from the leader alone | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_go_catalog_age_seconds{source="config"}` | 0 | absent |
| an admission is counted by the pod that answered it | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_sessions_total{rail="opencode",role="worker",stack="platform",decision="dispatch"}` | 0 | 1 |
| a request is counted by the pod that served it | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_requests_total{rail="anthropic",dialect="anthropic",status="200",traffic="real",role="reviewer",stack="platform"}` | absent | 1 |
| a loop's counter renders on every pod | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_go_catalog_refresh_total{source="config",outcome="ok"}` | 0 | 0 |
| the store mode renders on every pod | policy-default · upstream-ok | through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13) | `gateway_db_mode{mode="postgres"}` | 1 | 1 |

Legend: `families` = the families read, from [`metrics.schema.json`](metrics.schema.json) — `the schema's
x-scope leader families` = every family marked `x-scope: leader`; `every other family, less the codex
rail's and the Go usage poll's` = the rest, except `gateway_codex_*` (rendered only for a declared codex
rail) and `gateway_opencode_usage_poll_total` (only under `rails.opencode.headroom`); `on_leader?` /
`on_follower?` = which of them carry a `# TYPE` line on A's / B's `GET /metrics`, nothing arranged
(`all`, `none`, or the names that do).

| description | world | families | on_leader? | on_follower? |
|---|---|---|---|---|
| a leader-scoped family renders on the leader only ⚖ | policy-default | the schema's x-scope leader families | all | none |
| every other family renders on every pod | policy-default | every other family, less the codex rail's and the Go usage poll's | all | all |

The Go account reading in the [policy-go](../worlds/README.md#policy-worlds) world, both gateways pointed at the
fake Go usage endpoint. Legend: `poll_on_b` = B's own usage poll before the reads, its report spelled as in
[GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom) (`fresh` = rolling 20 % resetting
at T0 + 18000, weekly 46 %, monthly 36 %; `@ T0 − 10` = the reading's observation time, inside the world's 120 s freshness; `→ accepted` = the poll's outcome, the headroom took the reading); `series`, `on_leader?`, `on_follower?` as above.

| description | world | poll_on_b | series | on_leader? | on_follower? |
|---|---|---|---|---|---|
| a Go reading accepted on the follower renders on the leader ⚖ | policy-go · upstream-ok | fresh @ T0 − 10 → accepted | `gateway_subscription_utilization{rail="opencode",window="rolling"}` | 0.2 | absent |
| its reset renders on the leader too | policy-go · upstream-ok | fresh @ T0 − 10 → accepted | `gateway_subscription_reset_seconds{rail="opencode",window="rolling"}` | 1800018000 | absent |

Through a [store outage](../glossary.md#store-outage) the two kinds keep apart. `gateway_store_outage` and
`gateway_store_buffer_dropped_total` are each pod's own (its outage flag, its request buffer) and render on every
pod. A follower's exposition reads no store-derived source, so it answers through the outage as it does
otherwise; a leader's store-derived sources answer their last good value ([GW-STORE-OUTAGE](anthropic-messages.md#gw-store-outage)), kept per role, so a pod never replays as follower the gauges it rendered as leader. The outage ends the
leader's lock connection with every other one, so at its next attempt it leads no more and renders no
store-derived gauge until it takes the lock again ([GW-LEADER](health.md#gw-leader)).

Legend: `event` = what happens after A leads and B follows (A's loops cancelled) — `the database refuses
connections (its open ones ended); each pod probes GET /healthz, then makes one leadership attempt` = the
database stops taking connections and ends the open ones (the store connections and A's lock connection), each
pod's readiness probe meets the outage (its outage flag set), and each makes one attempt; `series` = the sample
line read (`the /metrics status` = the HTTP status of `GET /metrics`); `on_a?` / `on_b?` = its value on A / B.

| description | world | event | series | on_a? | on_b? |
|---|---|---|---|---|---|
| through a store outage /metrics answers on the leader and the follower | policy-default | the database refuses connections (its open ones ended); each pod probes GET /healthz, then makes one leadership attempt | the /metrics status | 200 | 200 |
| the outage gauge is each pod's own | policy-default | the database refuses connections (its open ones ended); each pod probes GET /healthz, then makes one leadership attempt | `gateway_store_outage` | 1 | 1 |
| the leader whose lock connection the outage ended leads no more | policy-default | the database refuses connections (its open ones ended); each pod probes GET /healthz, then makes one leadership attempt | `gateway_leader` | 0 | 0 |
| with no leader no pod renders a store-derived gauge | policy-default | the database refuses connections (its open ones ended); each pod probes GET /healthz, then makes one leadership attempt | `gateway_sessions_active{rail="opencode"}` | absent | absent |

#### Gaps

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: USD per request | upstream-ok on openrouter | tokens only | the `/generation` harvest, the cost ledger |
| ⚑ gap: a slot freed is not announced | a release on a full rail | the gauge drops; nothing is pushed | the capacity doorbell |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-METRICS.md"

</details>
