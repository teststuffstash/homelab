# worlds/ — named fixture states

A **world** is a named, human-readable fixture state: expected behaviour is a function of
(system, world), so a row that does not name its world is lying by omission. For the gateway a
world has two halves — a **policy document** and an **upstream behaviour** — and a row names
both when a requirement's evidence spans more than one of either (`"policy-default · upstream-429: …"`);
a single-world module declares it once in its docstring and omits it from row ids.

## Policy worlds

| world | file | what it is |
|---|---|---|
| `policy-default` | [policy-default.json](policy-default.json) | the test policy (plan `go` on the opencode rail — [GW-CATALOG-GO](../endpoints/catalog.md#gw-catalog-go)): two stacks (`platform`, `oracle`), all seven roles, three rails with the model ids the old proxy's model table ran in 2026-10 (the opencode rail's from the world's Go catalog — below; its store holds no benched set, so no family has a version there unless a row adds one — [GW-MODEL-VERSION](../endpoints/catalog-anthropic.md#gw-model-version)) — two tiers name ordered LISTS (anthropic heavy `[claude/sonnet, claude/opus]`, openrouter light `[deepseek/deepseek-v4-flash, deepseek/deepseek-v4.1-flash]`, the `coding` chain_head order), the rest bare strings; caps small enough to fill in a test (`anthropic` 5, `opencode` 3, `openrouter` 20); the anthropic rail's `side_models` = `claude/haiku` (claude-code's side-call family, [GW-MODEL-RESOLVE](../endpoints/anthropic-messages.md#gw-model-resolve) ⚖); `control_plane_auth: observe` with three fixture `callers` (the platform loop, the specs reviewer — [GW-SESSIONS-AUTH](../endpoints/sessions.md#gw-sessions-auth) — and a judge, `outcome: any`, [GW-SESSIONS-OUTCOME](../endpoints/sessions.md#gw-sessions-outcome)), so a row that sends no caller token is admitted; `outcome_window_s` 86400; the per-rail header and recovery keys: `user_agent` (`forward` on anthropic and openrouter, `fixed` on opencode) and `credential_probe` (opencode: `POST /v1/chat/completions`, 1 token on its light model; openrouter: `GET /v1/key`; anthropic none, so `credential_hold_s` defaults to 900) — [§Capacity](../endpoints/sessions.md#gw-sessions-capacity) |
| `policy-enforce` | [policy-enforce.json](policy-enforce.json) | `policy-default` with `control_plane_auth: enforce` and nothing else changed — for the GW-SESSIONS-AUTH enforce rows only |
| `policy-codex` | [policy-codex.json](policy-codex.json) | `policy-default` plus the codex rail (`max_sessions` 2, the fixture model `codex/fixture-model`, `headroom` 120 s / 0.95 / the 300- and 10080-minute windows, `oauth.refresh_margin_s` 30), its roles shaped as the 2026-10-23 ruling (every role lists `anthropic`, `opencode` and `codex`; `prober` = `anthropic`, `codex`) — the codex rows and the GW-SESSIONS-ADMIT §The harness follows the cell rows (its opencode `standard` list is `[deepseek-v4.1-flash, claude-haiku-5-5]`: both dialect shapes, so a cell row can skip the openai one and take the anthropic; its anthropic `heavy` list is `[claude/sonnet, claude/opus, claude/fable]` — three models, so a [§The preferred end of the list](../endpoints/sessions.md#the-preferred-end-of-the-list) row can tell the next-strongest from the list's head); its anthropic rail's ids are the known set of [GW-MODEL-RESOLVE](../endpoints/anthropic-messages.md#gw-model-resolve)'s deployed-policy row; the deployed policy's lists are its own |
| `policy-go` | [policy-go.json](policy-go.json) | `policy-default` plus `rails.opencode.headroom` (120 s freshness, 0.95 ceiling, the named windows `rolling` / `weekly` / `monthly`, 30 s poll — ⚖ fixture values, not production policy), for the GW-SESSIONS-CAPACITY [Go account headroom](../endpoints/sessions.md#go-account-headroom) rows and the two Go-reading rows of GW-METRICS §Store-derived gauges come from the leader, ONLY; the usage URL is the test's, the Go key is the fixture's |
| `wire-codex` | [wire-codex.json](wire-codex.json) | not a policy: the **declarations world** of [GW-WIRE-PROBE](../endpoints/wire.md#gw-wire-probe), read from the path `GATEWAY_WIRE` names beside `policy-codex` — one probe, `codex-models` (rail `codex`, path `/models`, `client_version=0.155.0`, every 21600 s), no allowlisted key; fixture hosts only (byte-identical twin: `../../tests/fixtures/wire-codex.json`). The deployed declarations are `argocd/resources/agent-gateway/wire.json`, the codeowner's |
| `codex-canary` | [codex-canary.json](codex-canary.json) | not a policy: the **codex entry-canary declaration world** of [GW-CATALOG-CODEX-CANARY](../endpoints/catalog-codex.md#gw-catalog-codex-canary), read from the path `GATEWAY_CODEX_CANARY` names beside `policy-codex` and `wire-codex` — `role` `prober`, `harness` `codex`, `max_per_refresh` 1 (a fixture value; the deployed declaration is 3), `cooldown_s` 86400, `backoff_s` 3600, `backoff_max_s` 14400, no `usd_per_day` (the rail is unpriced) ⚖; a row that says `none` under `declaration` loads no file (byte-identical twin: `../../tests/fixtures/codex-canary.json`). The deployed declaration is `argocd/resources/agent-gateway/codex-canary.json`, the codeowner's |

Names in the test policy (namespaces, Secret names) are **fixture names**, not production
ones; the production policy is the ConfigMap in `argocd/resources/agent-gateway/`. Model ids
are the exception: they were copied verbatim in 2026-10 from the old proxy's model table (its ids per
rail, the `coding` class's `chain_head` order), so the fixture named only models the fleet ran then.
That table retires with the old proxy (homelab#4822); the worlds' ids are their own since. The
exceptions to the exception: `policy-codex`'s `codex/fixture-model` — the fleet runs no codex model
yet, and choosing a representative one is the design session's call, not a fixture's ⚖ — and the
**opencode rail's** ids, which are ids the world's Go catalog lists (the deployed policy's Go ids
are checked against the vendor's catalog too — #2694):
`opencode-go/deepseek-v4.1-flash` (light, standard — the deployed choice) and
`opencode-go/claude-haiku-5-5` (heavy), so the tier rows and the claude-on-Go rows stay
distinguishable ⚖ — except `policy-codex`'s `standard`, which names both in one ordered list
(`[deepseek-v4.1-flash, claude-haiku-5-5]`, the mixed-dialect tier §The harness follows the cell
skips and takes).

Every policy world also carries a `tiers` block of its own in the deployed policy's shape (`score: intelligence`,
bands 0.9 / 0.75 / 0.5, cap 3 — [GW-MODEL-TIERS](../endpoints/catalog.md#gw-model-tiers); the deployed
heavy band is 0.87, a stopgap until #2977) so one
loader shape holds everywhere, but its LISTS stay the fixture ids above and order nothing on the priced
rails: each policy world's store starts with the derivation the fixture seeds — the fixture ids above, stood in
for the gateway's derivation on every rail (`opencode`, `openrouter`, and the ids the `anthropic` / `codex`
lists name) — and a row's `derivation` / `store_state` cell overrides it ⚖.

## Where worlds come from

A wire shape in a fixture is **mined from a recorded answer**, never hand-copied and never invented
(Goal #3300). The gateway records what its vendors answered ([GW-WIRE-RECORD](../endpoints/wire.md#gw-wire-record))
and serves it read-only ([GW-WIRE-VIEW](../endpoints/wire.md#gw-wire-view)); a fixture is cut from that
answer with `devbox run wire-quarry -- cut <source> --path <a.b.c> --out tests/fixtures/<name>.json`
([GW-WIRE-QUARRY](../endpoints/wire.md#gw-wire-quarry)). The sidecar it writes beside the fixture
(`<name>.provenance.json`: source, class, url, sha256, fetched_at, path) is committed with it. A shape no source
has recorded is not written: a missing record is the finding (the tool exits `4`), and the fixture waits for the
gateway to record it. A fixture with no sidecar has a line in `scripts/fixture-provenance-baseline.json` — `world` for a file that is the gateway's own and no vendor shape (the policy and declarations worlds above), `gap` for a vendor shape with no sidecar (the gap in the [index](../README.md#index), #5091) — and `wire-quarry.py lint` refuses any other ([GW-WIRE-QUARRY](../endpoints/wire.md#gw-wire-quarry)).

Recorded fixtures cut with the tool: `tests/fixtures/codex-catalog/models.json` is the `models` list of the
`codex-models` record (wire source `codex-models`, class `account`: the sanitised structure the door serves, the
three kept strings `slug`, `visibility` and `minimal_client_version` verbatim), with its sidecar
`tests/fixtures/codex-catalog/models.provenance.json` beside it — the input of the
[GW-CATALOG-CODEX](../endpoints/catalog-codex.md#gw-catalog-codex) parser row that reads the whole recorded answer. `tests/fixtures/anthropic-usage-scopes/claimed.json` is the `claimed` member of the `anthropic-usage-scopes-fable` record (class `account`: `usage_scope` is a length, not an id), with its sidecar `claimed.provenance.json` beside it — the header's member keys for the [GW-METRICS](../endpoints/metrics.md#gw-metrics) usage-scope rows.

## Upstream behaviours (fake upstreams)

Each rail's upstream is an in-process fake mounted per test — offline, deterministic, no network.
A behaviour is what the fake does with the next request; tests assert on the **request the fake
received** (URL, headers, body) as much as on the response the gateway returned.

| behaviour | the fake answers | exercised by |
|---|---|---|
| `upstream-ok` | 200, a complete JSON body with `usage` (`input_tokens`/`output_tokens` on the anthropic dialect, `prompt_tokens`/`completion_tokens` on openai); on the `anthropic` rail every answer also carries the live `anthropic-ratelimit-unified-{5h,7d}-{status,utilization,reset}` set (5h 0.13, 7d 0.67, resets 1792172400 / 1792274400, captured 2026-10-16) | the happy rows on every rail; usage accounting; the subscription-window gauges |
| `upstream-ok-cached` | `upstream-ok` with a cache split: anthropic `usage {input_tokens: 12, cache_read_input_tokens: 300, cache_creation_input_tokens: 40, output_tokens: 7}`; openai `usage {prompt_tokens: 312, completion_tokens: 7, prompt_tokens_details: {cached_tokens: 300}}` | the four token classes; the openai-dialect normalisation |
| `upstream-ok-usage` | `upstream-ok` whose anthropic-dialect `usage` is the row's (`FakeUpstream.usage`); on the anthropic rail `FakeUpstream.rate_headers` likewise replaces the `anthropic-ratelimit-unified-*` set with the row's reading, and `FakeUpstream.scopes_header` sets the `anthropic-ratelimit-unified-usage-scopes` header to the row's (no such header unless the row gives one) | the capacity rows (window utilization, Go window draw); the usage-scope rows (GW-METRICS, GW-SESSIONS-CAPACITY) |
| `upstream-stream` | 200, `text/event-stream`, a final usage event (anthropic: `message_delta` with `usage`; openai: a last chunk with `usage`) | byte-unchanged SSE passthrough; streaming usage best-effort |
| `upstream-stream-gzip` | `upstream-stream`'s anthropic events, `content-encoding: gzip`, flushed per event — the live shape (2026-10-16) | usage parsed from the decoded capture while the bytes pass through encoded |
| `upstream-429` | 429 with `retry-after: 30` | 429 passthrough with `retry-after`; the subscription latch rows |
| `upstream-429-no-header` | 429 with no reset header at all | the hold / `defer_retry_s` fallbacks |
| `upstream-429-shared-pool` | OpenRouter's shared-pool 429 (the 2026-10-22 tap on `kimi-k3@baseten`, homelab#2775): `retry-after: 30`, body `{error: {message: "Provider returned error", code: 429, metadata: {raw, provider_name, is_byok: false, limit_source: upstream_provider_shared_pool, retry_after_seconds: 30, …}}}` — the PINNED provider throttles OpenRouter's shared upstream account; a per-provider behaviour | the 429'd-canary rows ([GW-CATALOG-OR §The entry canary](../endpoints/catalog.md#the-entry-canary)) |
| `upstream-429-reset` | OpenRouter's 429 shape (the 2026-10-17 tap): `x-ratelimit-limit: 20`, `-remaining: 0`, `-reset` = the row's epoch **milliseconds**, no `retry-after` (a row may add one), body `limit_source: openrouter_free_tier_per_minute` | the cell-cooldown rows ([§Capacity](../endpoints/sessions.md#gw-sessions-capacity)) |
| `upstream-400-missing-session` | 400 with the Go vendor's `MissingSessionID` refusal (`{type: MissingSessionID, message: …}`) | the relayed-400 row ([GW-RAIL-OPENCODE](../endpoints/anthropic-messages.md#gw-rail-opencode)) |
| `upstream-401` | 401 with a body mentioning the key | 424 `upstream-auth`, body never forwarded; the credential rejected |
| `upstream-401-key-expired` | 401 `{type: authentication_error, code: api_key_expired}` — the Go vendor's live answer to an expired key (the 2026-10-17 tap) | 424 `upstream-auth` on the opencode rail |
| `upstream-404` | 404 with a JSON error body on the `anthropic` rail (`{type: error, error: {type: not_found_error, message}}`); no row reads the body, and the recorded status is the seat's measurement of 2026-12-23 on homelab#2977 (`api_error_status: 404` for an id that does not exist) | the refused-version rows ([GW-MODEL-REFUSAL](../endpoints/catalog-anthropic.md#gw-model-refusal)) |
| `upstream-500` | 500 `{error: {message, code: 500, metadata: {provider_name}}}` — OpenRouter's wrap of a provider's 5xx (the `metadata.provider_name` names the pinned provider when the request carried a pin) | the relayed-5xx rows; the failover rows |
| `upstream-html` | 200 `text/html` (an edge's page behind a 200 — not a body the dialect reads) | the `content-type` failover rows (GW-RAIL-OPENROUTER §Failover) |
| `upstream-provider-400` | 400 `{error: {message: "Provider returned error", code: 400, metadata: {raw, provider_name}}}` — OpenRouter's wrap of the PROVIDER's own refusal (a tool call it cannot serve) | the `provider-error` failover row |
| per-provider behaviours (`FakeUpstream.provider_behaviours[slug]`) | a request PINNED to `slug` (`provider.order[0]`) is answered as that slug's behaviour says, every other request as the fake's `behaviour`; every 200 of a pinned request names the serving provider (`provider_names[slug]`, the snapshot's display name) at the top level / in the first SSE chunk; an unpinned 200 names `provider_display` (None = unnamed) | the openrouter-endpoints world below |
| `upstream-403` | 403 `{type: permission_error}` — a credential reason | 424 `upstream-auth` |
| `upstream-403-edge` | 403 `text/plain` `error code: 1010` — Cloudflare's client-signature refusal (the 2026-10-17 self-latch) | 403 `upstream-edge-refused`; nothing marked |
| `upstream-403-html` | 403 with an HTML block page (what opencode.ai's edge answered `Python-urllib`, probed live 2026-10-17) | 403 `upstream-edge-refused`; nothing marked |
| `upstream-403-refused` | 403 with OpenRouter's harness-gate body (`… only available on agentic harnesses`, `failed_routing_step`) — no credential reason | 403 `upstream-refused`; the credential untouched |
| `upstream-slow` | the read passes the read timeout, clock-faked: the shared transport raises the read timeout before the request reaches the fake backend, which receives none | timeout rows (connect 10 s / read 600 s) — 🚧 WIP, clock-faked only |
| `upstream-down` | the connection fails before any byte is sent (refused / DNS / reset — not a timeout) | 502 `upstream-unreachable` rows on every rail |
| `upstream-stream-truncated` | `upstream-stream` cut after its first event: no usage, no terminal event (`data: [DONE]` / `message_stop`) | the stream-completeness rows (`no-terminal`) |
| `upstream-stream-cut` | the status and a first chunk arrive, then the read fails (`RailTransport.cut[rail]` = `timeout` → `ReadTimeout`, `transport-error` → `RemoteProtocolError`) | the `timeout` / `transport-error` completeness rows |
| `upstream-stream-held` | `upstream-stream` (openai dialect) whose FIRST answer sends its first chunk, then holds the rest until the row releases them (or never); later answers are sent at once (`tests/test_health_drain.py` `HeldGo`) | the drain rows ([GW-HEALTH §What a drain lets finish](../endpoints/health.md#what-a-drain-lets-finish)) |

## The codex rail's fakes (`tests/_codex_world.py`)

The codex upstream is a fake `POST /responses` whose behaviours are the stream shapes of
[GW-RAIL-CODEX](../endpoints/openai-responses.md#gw-rail-codex): `upstream-ok` (the native CLI's
accepted shape, usage 7 in / 3 out), `upstream-ok-cached` (312 in incl. 300 cached, 7 out),
`upstream-stream-{failed,incomplete,truncated,invalid,duplicate}`, `upstream-{401,403,429,500,302}`,
`upstream-wrong-type`; `upstream-down` / `upstream-slow` ride the shared transport. The credential
is held by **`MemoryStore`**, the FAKE persistence backend (process memory, injectable save
failures) with dummy `DUMMY-SECRET-…` values; a counting fake `exchange` returns the rotation.
`native-refresh` (`tests/test_codex_refresh.py`) replaces the counting exchange with the native
HTTP adapter and a MockTransport endpoint: fabricated JWTs, rotation/rejection responses and
request capture. No network or vendor account is involved.
Headroom reports enter through the in-process seam (`app.state.codex.headroom.observe`).

## The Go catalog's fakes

`tests/_catalog_world.py`'s `FakeVendor` answers the four reads of
[GW-CATALOG-GO](../endpoints/catalog.md#gw-catalog-go) in process, on fixture hosts
(`models.dev.test`, `console.opencode.test`, `raw.vendor.test`, and `inference.opencode.test` for the limits read). `tests/fixtures/go-catalog/models-dev.json`
is models.dev's `api.json` cut to the `opencode-go` provider and six of its models — the five
listed (`claude-haiku-5-5`, `deepseek-v4-pro`, `deepseek-v4.1-flash`, `longcat-2.5-preview-free`,
`step-5-preview`) plus `step-5-preview-free`, a live `status: deprecated` row — from the **live
answer of 2026-10-20**. `tests/fixtures/go-catalog/config.json` is `GET /console/api/v2/config` as
the same day's live answer carries it: the workspace's OVERRIDES on a default catalog (the
pay-as-you-go `opencode` provider's `disabled: true` rows, cut to five; `opencode-go` with
`models: {}`), the account's org-id header dropped — every `config-*` variant adds one override to
the Go provider in memory. `tests/fixtures/go-catalog/go.mdx` is the vendor's Go page whole, as the gateway recorded it (wire source `go-docs`; `wire: source=go-docs class=public sha256=2401b190fb4c883ff71752c63349cdcb4d853e020c080fa6228c361195b7183e fetched_at=2026-11-23T00:05:53Z`): its Plan table (the three plans' monthly fees — the [Go price](../glossary.md#go-price) divides the policy plan's) and the two share bullets, no model table. `tests/fixtures/go-catalog/limits.json` is the `data[]` list of the recorded limits answer (wire source `go-limits`; its provenance is `limits.provenance.json` beside it). `models-dev.json`'s `anthropic` and `openai` providers (ids `claude-opus-5-6`, `claude-fable-5-2`; `gpt-6.3-astra`) are cut from the gateway's wire record `go-models-dev` (`GET /wire/go-models-dev`: `complete: true`, 7408498 bytes, `wire: source=go-models-dev class=public sha256=5ace3a707c69b4cf26f7d9e01d1c2390c13588ee296653b9064c350686eeb940 fetched_at=2026-12-22T12:25:22Z`; `models-dev.provenance.json` beside it) with `wire-quarry cut`, trimmed to those ids — they carry the subscription list prices ([GW-CATALOG-GO](../endpoints/catalog.md#gw-catalog-go)), never a Go model. Every variant below is derived from those files in memory. **Every world's gateway starts from this catalog**:
`conftest.seed_go_catalog` stores the `catalog-ok` + `config-ok` (merged) and `docs-ok` + `limits-ok` snapshots
(parsed by the leg's own parsers, fetched at T0) before the gateway is built, as a production gateway starts from its
persisted last good snapshot — so the opencode rail's admission rows price from it. A row that
needs another catalog refreshes against the fake vendor first (`catalog-retired`, `docs-retired`); a row whose `refresh` cell says `none (a fresh store)` starts from an unseeded store, with no snapshot.

| behaviour | the fake answers |
|---|---|
| `catalog-ok` | 200, the models.dev fixture (six rows, one deprecated; and the two subscription providers: `anthropic` with `claude-opus-5-6` 4 / 20 and `claude-fable-5-2` 8 / 40, `openai` with `gpt-6.3-astra` 8 / 40 — $ per 1M in / out) |
| `catalog-no-anthropic` / `catalog-bad-price` | the fixture without the `anthropic` object / with `anthropic.models.claude-opus-5-6.cost.output` = `"20"` |
| `catalog-trimmed` / `catalog-shrunk` | the fixture with 3 (`claude-haiku-5-5`, `deepseek-v4-pro`, `deepseek-v4.1-flash`) / 2 (`deepseek-v4-pro`, `deepseek-v4.1-flash`) models |
| `catalog-retired` | the fixture without `deepseek-v4.1-flash` (the policy's model leaves the catalog — the spike's §F3, replayed) |
| `catalog-malformed` | the fixture with `deepseek-v4-pro`'s `cost` removed |
| `catalog-legacy-tier` | `deepseek-v4-pro`'s cost carrying `context_over_200k` with no `tiers` (the legacy spelling alone) |
| `catalog-no-provider` | the fixture's provider under the key `opencode` instead of `opencode-go` |
| `catalog-empty` | the fixture with `models: {}` |
| `catalog-503` / `catalog-down` | 503 / a connect failure on the models.dev read |
| `config-ok` | 200, the console fixture — overrides only, `opencode-go.models: {}` |
| `config-disables` | + `deepseek-v4-pro: {disabled: true}` |
| `config-reprices` | + `claude-haiku-5-5` with two `cost` rows (0.20/1.00, above 200000 tokens 1.00/5.00) and `limit.context` 200000 |
| `config-adds` / `config-adds-bare` | + `deepseek-v4-flash` (no catalog row) as a full row (cost, both limits, family, tools) / as `{disabled: false}` alone |
| `config-adds-gemini` | + `gemini-4-argon` (the id `catalog-google`'s read DROPPED) as a full row (cost, both limits, name, family) — the overlay still never re-lists a dropped id (#2933) |
| `config-malformed` | + `deepseek-v4-pro: {cost: "free"}` |
| `config-no-provider` | the console answer without its `opencode-go` provider |
| `config-503` / `config-down` | 503 / a connect failure on the console read |
| `config-401-echo` | 401 whose body names the test Go key (the redaction row) |
| `catalog-google` | the models.dev fixture + `gemini-4-argon` on `npm @ai-sdk/google` — a dialect the parser does not know, DROPPED (drop-and-count, #2933); the other five land |
| `docs-ok` | 200, the recorded page (`go.mdx`; it carries the **Go Teams** Plan row and the share bullets, no model table) |
| `docs-404` | 404 (the page moved) |
| `docs-no-shares` | the page without its two share bullets |
| `docs-no-plan-table` | the page without its Plan table (the fee's home) |
| `docs-no-go-plus` | the Plan table without its **Go Plus** row — the fees cannot price both plans (a whole-source parse failure beside `docs-no-plan-table`) |
| `docs-retired` | the limits answer without `claude-haiku-5-5`'s row (the page is `docs-ok`; still listed by the console: no monthly limit) |
| `limits-ok` | 200, `{"object": "list", "data": [five rows]}` derived in memory from `limits.json`: the fixture's rows of `claude-haiku-5-5`, `deepseek-v4-pro`, `deepseek-v4.1-flash` and `step-5-preview`, plus its first `monthly_usage: null` row (`beam-free`) under the id `longcat-2.5-preview-free`, with the world's limits written into `go.monthly_usage` (`go` / `go-plus`: `deepseek-v4.1-flash` 80 / 160, `step-5-preview` 60 / 240, `deepseek-v4-pro` 15 / 60, `claude-haiku-5-5` 15 / 60) and, on the two DeepSeek rows, the peak inputs (`cost.text` 0.15 / 0.6 / 0.003 and 0.66 / 1.98 / 0.022; `input.cache.write` = `null` on `deepseek-v4.1-flash`) and one `cost.multipliers` peak window (mon–fri, 01:00–04:00 and 06:00–10:00 UTC, factor 2) — the limits read's answer (the `limits` knob; fixture host `inference.opencode.test`) |
| `limits-recorded` | 200, the fixture's `data[]` whole and untouched |
| `limits-503` / `limits-down` | the limits read answers 503 / a connect failure on it |
| `limits-shrunk` | `limits-ok` cut to the two DeepSeek rows |
| `limits-no-data` | `{"object": "list"}` |
| `limits-no-go-plus` | `limits-ok` with `go-plus` removed from `deepseek-v4-pro`'s `monthly_usage` |
| `limits-odd-when` | `limits-ok` with `deepseek-v4-pro`'s multiplier `when` replaced by `{"region": {"in": ["eu"]}}` |
| `limits-two-windows` | `limits-ok` with `deepseek-v4-pro`'s second hour range moved to 07:00–10:00 |
| `limits-no-peak` | `limits-ok` with `cost.multipliers` removed from both DeepSeek rows |
| `limits-dated` | `limits-ok` plus a sixth row, `step-5-preview`'s under the id `gemini-4-argon`, with `cost.multipliers` = `[{"when": {"date": {"gte": "2026-12-01"}}, "factor": 2}]` |

## The openrouter-endpoints world

The openrouter rail's provider axis ([GW-RAIL-OPENROUTER §Selection](../endpoints/openai-chat.md#selection--the-gateways-own-evidence-never-exacto),
homelab#2741) reads the [endpoint snapshot](../glossary.md#endpoint-snapshot) from the store.
`conftest.seed_openrouter_endpoints` stores it the way the catalog leg (homelab#2742) will: the raw
`GET /api/v1/models/<id>/endpoints` fixture in `tests/fixtures/openrouter-endpoints/`, parsed by the
leg's own `parse_endpoints`. The one fixture, `deepseek-v4.1-flash.json`, is the live answer of
**2026-10-19** trimmed to ten of its 34 endpoints — every case the floors distinguish:

| tag (slug) | quantization | tool_choice none/auto/required/function | uptime_1d | out $/M | why it is in the fixture |
|---|---|---|---|---|---|
| `open-inference/fp4` | fp4 | ✓✓✓✓ | 100 | 0.08 | the headline price: cheapest, excluded by the fp8 floor |
| `morph/fp8` | fp8 | ✓✓✗✗ | 99.5 | 0.60 | eligible for a harness that uses `auto` only; dropped for claude |
| `inference-net/fp8` | fp8 | ✓✓✓✓ | 100 | 0.715 | eligible, 4th by price |
| `deepinfra/fp8/flex` · `deepinfra/fp8` · `deepinfra/fp8/priority` | fp8 | ✓✓✓✓ | 84.5 · 100 · 100 | 0.336 · 0.42 · 0.63 | three service tiers of ONE provider: `provider.order` names `deepinfra`, the no-tier row represents |
| `atlas-cloud/fp8` | fp8 | ✓✓✓✓ | 100 | 0.54 | eligible, 2nd by price — the failover target |
| `alibaba` | unknown | ✓✓✓✓ | 100 | 0.66 | excluded: `unknown` is off the ladder |
| `baidu/fp8` | fp8 | ✓✓✗✓ | 100 | 1.20 | eligible for `auto`; dropped for claude (no `required`) |
| `parasail/fp8` | fp8 | ✗✓✗✗ | 77.4 | 1.20 | excluded by the uptime floor |

Unless a row seeds it, a world's store holds NO endpoint snapshot (every openrouter request rides
unpinned, as before this leg); `deepseek/deepseek-v4-flash` never has an entry, so the standard
tier is the unpinned control inside the world. `openrouter-endpoints-ineligible` = the same
snapshot trimmed to `open-inference/fp4`, `alibaba` and `parasail/fp8` (`seed_openrouter_endpoints(only=…)`).

## The openrouter-catalog world

[GW-CATALOG-OR](../endpoints/catalog.md#gw-catalog-or)'s sources, faked in process
(`tests/_orcatalog_world.py`): the OpenRouter MCP on `mcp.openrouter.test/mcp` (JSON-RPC
`initialize` + `tools/call`), and the endpoints route on the openrouter rail's fake
(`/v1/models/<id>/endpoints`). Fixtures in `tests/fixtures/openrouter-catalog/`, trimmed from the
**live MCP answers of 2026-10-19**: `rankings-programming.json` / `rankings-tool_calling.json`
(`list-daily-model-rankings`, period week — the latest week's top rows of each slice, 14 and 12
dated permaslugs plus `other`, and one older-week row), `benchmarks-aa.json` (`list-benchmarks`,
source artificial-analysis — seven of the 350 rows of the 2026-10-19 answer, plus one row built by hand:
the `nvidia/nemotron-3-ultra-550b-a55b` family, whose three indices are the wire's observed values of
2026-11-11 (`display_name` and `pricing` are placeholders the leg does not read; the row is not
checked against the MCP's own answer, which a worker pod cannot call — verify when a refresh next runs
against it); every row also carries the feed's `coding_agent_index` and `coding_agent_name`: the two keys and their value types are the recorded answer's (wire source `openrouter-mcp-benchmarks`, class `account`; one recorded row is `benchmark-row-observed.json`, cut with its sidecar: its `coding_agent_index` is a number and its `coding_agent_name` a `{"len": n}` object), and the values are synthetic, because an `account` record keeps a name as its length: `xiaomi/mimo-v2.5-20260422` carries 37 and `Fixture Agent`, the other seven rows null and null, `deepseek-v4.1-flash.json` (the ten-endpoint fixture of the openrouter-endpoints world)
and `glm-5.3-flash.json` (seven of `z-ai/glm-5.3-flash`'s 34 endpoints). Ranked ∩ benched = eight
candidates (the `:free` id joins the family row); two have endpoint fixtures, the other six 404
(unreadable, absent from the refresh).
Unlike the openrouter-endpoints world, nothing is seeded: a refresh (`app.state.orcatalog.refresh()`)
builds the snapshot, and every cell enters as `candidate`.

| behaviour | the fake answers | exercised by |
|---|---|---|
| `mcp` ok | the fixtures per tool and slice | the refresh rows |
| `mcp` 503 / down | 503 / a connect failure on the MCP host | fetch-failed |
| `mcp` malformed | a tool result whose text is not JSON | parse-failed |
| `rankings-undated` | ranking rows without `date` | parse-failed |
| `benchmarks-empty` | an empty AA list | implausible (no candidate) |
| `benchmarks-no-family` | the AA list without the `nvidia/nemotron-3-ultra-550b-a55b` family row | a `:free` id whose family does not bench is no candidate |
| `ranking-without-one` | both rankings without the `xiaomi/mimo-v2.5` rows (`UNRANKED_ID`): a benched id outside the ranking — the fixtures are not edited, the fake filters | the benched-set rows (7 candidates of 12 ranked, 8 benched) |
| `benchmarks-malformed` | the AA answer with `data` an object, not a list (rankings as usual) | the benched set stands on a parse failure |
| `benchmarks-no-agent-keys` | the AA answer with `coding_agent_index` and `coding_agent_name` removed from every row (the answer's shape of 2026-10-19; the fixture is not edited, the fake filters) | a feed row without the two keys is kept with both null |
| `benchmarks-no-agent-name` | the AA answer with `coding_agent_name` removed from every row, `coding_agent_index` left as it is | each key is decided on its own: the index is kept, the name is null |
| `benchmarks-agent-keys-mistyped` | the AA answer whose `xiaomi/mimo-v2.5-20260422` row carries `coding_agent_index` `"37"` (a string) and `coding_agent_name` 37 (a number) | a key of the wrong type is kept as null and the refresh lands |
| `endpoints_behaviour[model]` = `endpoints-503` / `endpoints-malformed` | 503 / a row without the fields the parser reads, for that model | the unreadable-candidate rows |
| `endpoints_behaviour[model]` = `endpoints-null-uptime` | the fixture with its first endpoint's `uptime_last_1d` set to `null` (what the vendor answers for a fresh or idle endpoint — read live 2026-10-20 under `anthropic/claude-opus-5`) | the no-uptime row |
| `endpoints_behaviour[model]` = `endpoints-null-uptime@<tag>` | the same, on the endpoint whose `tag` is named (`endpoints-null-uptime@inference-net/fp8`: the one M endpoint every harness could otherwise pin) | the floors-verdict rows (`pinnable` / `floor`) |

## The tier derivation world

[GW-MODEL-TIERS §The derivation at a refresh](../endpoints/catalog.md#the-derivation-at-a-refresh) runs
over the store's evidence. No existing world carries both the Go catalog's snapshots and the benched rows
a ⚖ choice, so the world is composed two ways, and each row says which:

- **Real legs** — the `policy-default` world's seeded Go catalog (`catalog-ok` + `docs-ok`, T0 =
  Fri 2027-01-15 08:00:00Z) plus the [openrouter-catalog world](#the-openrouter-catalog-world)'s fake MCP
  and endpoints, refreshed through `app.state.orcatalog.refresh()` / `app.state.catalog.refresh_source()`:
  the trigger, the failed-input and the restart rows. With the fixtures' benched rows only `claude/opus`
  and `opencode-go/deepseek-v4.1-flash` have a score on a rail the policy declares, and no cell has passed
  the canary (every openrouter price null).
- **A hand-written openrouter view** — the derivation's `or_view` input replaced by a fixed document,
  the Go catalog still the real seeded snapshots: benched set `deepseek/deepseek-v4-flash` 50,
  `deepseek/deepseek-v4.1-flash` 40, `z-ai/glm-5.3-flash` 30, the aliases `claude/fxa` … `claude/fxd`
  20 / 40 / 60 / 80 (`anthropic/claude-fx<a-d>-1.0`) — no row for `claude/fxe` — and one selected
  endpoint per openrouter model (`deepseek/deepseek-v4-flash` out $0.3/M, `deepseek/deepseek-v4.1-flash`
  $0.2, `z-ai/glm-5.3-flash` $0.1; uptime 100, no rides). The legs' own refresh hook is the call under
  test (`on_refresh`), the leg's fetch is not. The derivation rows' policy lists are edits to
  `policy-default`: `rails.openrouter.models` heavy `deepseek/deepseek-v4.1-flash`, standard
  `deepseek/deepseek-v4.1-flash, deepseek/deepseek-v4-flash`, light `deepseek/deepseek-v4-flash,
  deepseek/deepseek-v4.1-flash`; for the subscription row and the manual rows `rails.anthropic.models`
  light `claude/fxa, claude/fxb`, standard `claude/fxc`, heavy `claude/fxd` (the manual rows add
  `claude/fxe`). The hand-written view's subscription list prices ([GW-MODEL-TIERS §The list price](../endpoints/catalog.md#the-list-price)) are the aliases' at models.dev's dashed spelling, `claude-fx<a-e>-1-0`: out $1 / 2 / 3 / 4 / 5 per 1M, in $0.2 … $1 — dearer with the score, so the aliases' lists keep their order.

No version is held unless a row says so. The two rows of [§The derivation at a refresh](../endpoints/catalog.md#the-derivation-at-a-refresh) that hold a version add one row to the hand-written view: `anthropic/claude-fxd-0.9` (intelligence 50, list price out $2.5 / in $0.5 per 1M).

The manual file is a tmp file the settings' `benchmarks_manual_path` names (`GATEWAY_BENCHMARKS_MANUAL`).

The rulings rows ([GW-MODEL-TIERS §The rulings](../endpoints/catalog.md#the-rulings)) run one good refresh
of the hand-written view with `rails.anthropic.models` naming the four aliases and three more openrouter
models beside the three above: `z-ai/glm-5.2` (benched, coding 70, no `intelligence`; out $0.05/M),
`fx/unbenched` (no benched row; out $0.01/M) and `fx/unpriced` (benched, intelligence 49; no selected
endpoint). The evidence-age rows ([§The evidence age](../endpoints/catalog.md#the-evidence-age)) set the
view's `sources.benchmarks.as_of` (or drop it) and its `fetched_at`; their failing refresh is the real
OpenRouter leg against the fake MCP answering 503.

The codex rows ([GW-MODEL-TIERS §The codex candidates](../endpoints/catalog.md#the-codex-candidates)) run in
`policy-codex` with `wire-codex` and `codex-canary`. Their hand-written view also holds five `openai/` rows, as
intelligence · list price out / in per 1M: `m-a` 60 · $40 / $8; `m-b` 54 · $10 / $2; `m-c` 47 · $5 / $1; `m-o`
none · $12 / $2.4; `fixture-model` 80 · $1 / $0.2. The view's rows are arranged through the `codex-models` record
and the outcome store.

## The fake TokenReview (`StaticTokenReviews`)

The kube TokenReview API is a seam (`TokenReviewer` protocol). `StaticTokenReviews` maps a
presented token to the review status the API would answer (authenticated, username, audiences,
the pod-name extra); any other token reviews as unauthenticated, and `transient` makes every
review raise. One fake serves both readers of a projected token: the env pull
([GW-SESSIONS-PULL](../endpoints/sessions.md#gw-sessions-pull)) and the control plane's caller
([GW-SESSIONS-AUTH](../endpoints/sessions.md#gw-sessions-auth)). Fixture tokens are plain
`fake-…` strings, never JWT-shaped (the one JWT-shaped literal is the presented ServiceAccount token in [GW-REDACT](../endpoints/sessions.md#gw-redact)'s pull rows).

## The credential source (`FakeSecrets`)

The kube API is a seam (`CredentialSource` protocol). `FakeSecrets` holds `namespace/name →
{labels, data}` and can be told to answer any ref with a definitive miss (404/403), an
unlabeled Secret, or a transient fault (5xx / unreachable) — the three verdict classes of
[GW-CRED-RESOLVE](../endpoints/sessions.md#gw-cred-resolve). Values in fixtures are
obviously-fake strings that still match the redaction patterns (`sk-ant-oat-FAKE…`,
`sk-or-v1-FAKE…`) so [GW-REDACT](../endpoints/sessions.md#gw-redact) rows have something to catch.

## The git broker's Secrets and callers

`git-broker` ([git-broker.json](git-broker.json)) is not a policy: it is what the kube API answers the [git broker](../glossary.md#git-broker). In namespace `agent-coordinator` it holds `agent-git-homelab` (key `token`, labels `homelab.teststuff.net/agent-git-token: "true"` and `platform.teststuff.net/worker-ns: homelab`) and `loop-git-platform`, `loop-reviewer-git-platform`, `loop-intake-git-platform` (key `GH_TOKEN`, labels `homelab.teststuff.net/loop-git-token: "true"` and `platform.teststuff.net/loop-ns: platform-agents`). Each value is `fake-` followed by the Secret's name. Its callers are fixture bearers, one per ServiceAccount a row names, which the fake TokenReview answers with that username when the review names no audience, and as not authenticated when it names one. Labels and keys are the production ones (read 2026-12-23); no value was copied. A row that changes one Secret says so in its `secret` cell. (Byte-identical twin: `../../tests/fixtures/git-broker.json`.)
