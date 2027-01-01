---
id: EP-CATALOG
use-cases: [UC-1]
schema: catalog.schema.json
---
# GET /catalog/opencode · GET /catalog/openrouter — the two rails' vendor facts, read from the vendor

*What the gateway knows about models, and where it comes from.* The [Go rail](../../../docs/agents/chainless-redesign.md)'s
models, prices and plan limits — the [Go catalog](../glossary.md#go-catalog) — were once copied by
hand into `policy.json` and `gometer.py`, and the copy went stale: the gateway's only Go model left
the Go catalog on 2026-10-14 and nothing noticed
([opencode-go-catalog.md](../../../docs/spikes/opencode-go-catalog.md) §F3). The gateway now reads
its vendor facts on a schedule, keeps the last good snapshot of each source in its store, and shows
them on the two views here and on `/metrics`. Admission reads the snapshots — the Go window draw's
prices, each model's own windows, `not-in-catalog`
([GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity)); this page owns
only the reading. The design input and the operator's rulings are the spike's §Rulings.

Three legs, two rules each: **the Go catalog** — the refresh ([GW-CATALOG-GO](#gw-catalog-go)) and
what its two reads say ([GW-CATALOG-GO-PARSE](#gw-catalog-go-parse)); **the OpenRouter catalog** —
the registry the [endpoint snapshot](../glossary.md#endpoint-snapshot) is read into
([GW-CATALOG-OR](#gw-catalog-or)) and the budget-capped entry [canary](../glossary.md#canary) a cell
passes to enter the order ([GW-CATALOG-OR-CANARY](#gw-catalog-or-canary); operator rulings
2026-10-19, homelab#2742); **the tier evidence** — the per-(rail, tier) model lists the admission
walks, derived by the gateway from the benchmark evidence in its own store and never hand-picked
([GW-MODEL-TIERS](#gw-model-tiers), the [tier evidence](../glossary.md#tier-evidence)), and the
admission's choice between a model's [twin](../glossary.md#twin) cells on two rails
([GW-RAIL-CHOICE](#gw-rail-choice)).

## Interface — the machine half

**[`catalog.schema.json`](catalog.schema.json)** holds the two views' shapes (`output`,
`openrouter_output`), the normalised snapshots the store keeps (`$defs.config_snapshot`,
`$defs.docs_snapshot`, `$defs.openrouter_snapshot`), the tier evidence's
candidate row (`$defs.candidate_row`) and the policy blocks the legs read (`$defs.tiers_block`,
`$defs.catalog_block`, `$defs.canary_block`). The metric families are declared in
[metrics.schema.json](metrics.schema.json) with the other families. No error codes: both views
answer 200 (no snapshot = empty rows, never an error) and carry no credential, like `/metrics`.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-CATALOG-GO](#gw-catalog-go) | `$defs.config_snapshot`, `$defs.docs_snapshot`, `output.sources`; metrics `families.gateway_go_catalog_*` | — | v0 — the read leg; admission reads it ([GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit) §Capacity owns those rows); since 2026-10-20 the `config` source is models.dev's catalog under the console's overlay (the console answer became override-only that day); `⚑ gap (2026-10-20, PR #2766 → work #3293)`: listed is not a liveness signal (the "⚑ gap" row below) |
| [GW-CATALOG-GO-PARSE](#gw-catalog-go-parse) | `output` (the view, its model rows), `$defs.config_snapshot.models[].dialect`, `$defs.docs_snapshot` (`plans`, `plan_fees`, `peak_*`, `window_shares`); the policy's `rails.opencode.plan` and the vendor facts a policy may no longer hold | — (the loader refuses a policy without a plan, or carrying a vendor fact) | v0 — split from GW-CATALOG-GO 2026-11-06 ⚖: what the two reads SAY (the dialect, the limits, the fees, the cost rows, the view's shape) and the policy's plan declaration |
| [GW-CATALOG-OR](#gw-catalog-or) | `openrouter_output`, `$defs.openrouter_snapshot`, `$defs.catalog_block`; metrics `families.gateway_openrouter_catalog_*` | — | v0 — the registry (ranking ∩ benched → endpoints per candidate, the persisted snapshot, the view with its `pinnable` / `floor` verdict per harness — homelab#2791, the families, the stale alert); `⚑ gap (2026-12-25, PR #5421 → work #5423)`: a `:variant` row in the benched answer is kept under its own key, not its family's, and no world input carries one |
| [GW-CATALOG-OR-CANARY](#gw-catalog-or-canary) | `$defs.canary_block`, `$defs.cell_state`, `openrouter_output.canary`, `openrouter_output.models[].endpoints[].state`; sessions.schema.json `post.input.canary` + the defer reasons `canary-budget`, `canary-not-due`; metrics `families.gateway_openrouter_cells`, `gateway_canary_*` | — (`not-in-catalog` / `canary-not-due` / `canary-budget` are defers, never HTTP errors) | v0 — split from GW-CATALOG-OR 2026-11-06 ⚖: the entry canary and its cap; the canary RIDE's launcher is the jail's `gateway/scripts/canary-entrants.sh` (`⚑ gap` rows below: no in-cluster trigger, the Go rail's canary); a 429'd canary is NO verdict — the cell backs off exponentially, the admission is not consumed, the walk moves on (operator ruling 2026-10-22, homelab#2775 closed) |
| [GW-MODEL-TIERS](#gw-model-tiers) | `tiers_output` (`GET /catalog/tiers`, the runtime derivation — [§The derivation at a refresh](#the-derivation-at-a-refresh)), `$defs.derived_tier`, `$defs.candidate_row` (the evidence the derivation assembles from the store), `$defs.tiers_block` (the policy's `tiers`, incl. `cost` — the only numbers git keeps), `$defs.manual_benchmarks` (the optional `GATEWAY_BENCHMARKS_MANUAL` file), `$defs.price_basis`, `$defs.rides`; `output.pricing` (the Go price on `GET /catalog/opencode`); metrics `families.gateway_tier_evidence_age_seconds` | — (the loader refuses a malformed `tiers` block; the derivation refuses a malformed manual benchmark file whole and runs without it) | v0 — the derivation by COST PER CLEAN RIDE, run by the gateway at each good catalog refresh over its own store and shown on `GET /catalog/tiers` (homelab#3307), the lists the admission walks (homelab#3308) (the openrouter model's selected endpoint, the Go plan's discounted price, the cell's clean-ride rate), the evidence age and its staleness alert, undecided tiers keeping their last derived list; no committed snapshot (homelab#3309); `⚑ gap (2026-10-18, PR #2716 → work #2977)`: a list dollar is not a window dollar on the subscription rails, the coding/agentic axes unused, Go-only id spellings unbenched; `⚑ gap (2026-10-20, homelab#2743 → work #5416)`: the strike overhead unmeasured (the "⚑ gap" rows below) |
| [GW-RAIL-CHOICE](#gw-rail-choice) | sessions.schema.json `$defs.rail_choice` (the dispatch answer's `rail_choice`); metrics `families.gateway_rail_choice_total`; `$defs.rides` (the cell's clean-ride evidence the choice reads) | — | v0 — split from GW-MODEL-TIERS 2026-11-06 ⚖: the admission's rail choice between a model's twin cells on two rails (homelab#2743); `⚑ gap (2026-10-20, homelab#2743 → work #5416)`: the Go rail's quantization undeclared, the Go cell's clean-rate prior (the "⚑ gap" row below) |

## Flow overview

```mermaid
flowchart LR
  MD["models.dev api.json\n+ the console's overrides"] --> CS["config snapshot\n(listed models, cost, dialect)"]
  GP["the Go page go.mdx"] --> DS["docs snapshot\n(limits per plan, fees, shares)"]
  CS --> GV["GET /catalog/opencode\n(+ the Go price)"]
  DS --> GV
  RK["MCP: weekly ranking\n∩ AA-benched"] --> EP["GET /v1/models/‹id›/endpoints\nper candidate"]
  EP --> OS["openrouter snapshot\n(cells: candidate)"]
  OS --> CN["entry canary\n(one pinned ride per cell)"]
  CN --> EL["eligible / excluded\n(429: backs off)"]
  EL --> OV["GET /catalog/openrouter\n(pinnable, selected)"]
  GV --> DV["derive at each good refresh:\nbands of the rail's best,\ncheapest per clean ride"]
  OV --> DV
  DV --> PL["the derivation (the store)\nGET /catalog/tiers"]
  PL --> AD["admission: a twin on two rails\n→ the rail choice"]
  click MD href "#gw-catalog-go" "GW-CATALOG-GO — the config source" _self
  click GP href "#gw-catalog-go" "GW-CATALOG-GO — the docs source" _self
  click CS href "#the-models-dialect" "GW-CATALOG-GO-PARSE — the dialect" _self
  click DS href "#what-the-limits-answer-says-per-model" "GW-CATALOG-GO-PARSE — the limits" _self
  click GV href "#the-views-shape-go" "GW-CATALOG-GO-PARSE — the view" _self
  click RK href "#a-refresh-builds-the-snapshot" "GW-CATALOG-OR — ranked ∩ benched" _self
  click EP href "#a-refresh-builds-the-snapshot" "GW-CATALOG-OR — the endpoints per candidate" _self
  click OS href "#gw-catalog-or" "GW-CATALOG-OR — the registry" _self
  click CN href "#gw-catalog-or-canary" "GW-CATALOG-OR-CANARY — the entry canary" _self
  click EL href "#a-429d-canary-is-no-verdict" "GW-CATALOG-OR-CANARY — the verdict and the backoff" _self
  click OV href "#the-floors-verdict-on-the-view" "GW-CATALOG-OR — pinnable and selected" _self
  click DV href "#the-bands-on-a-hand-written-rail" "GW-MODEL-TIERS — the derivation" _self
  click PL href "#the-derivation-at-a-refresh" "GW-MODEL-TIERS — the derivation at a refresh" _self
  click AD href "#gw-rail-choice" "GW-RAIL-CHOICE — the rail choice" _self
```

The two Go reads land as the config and docs snapshots the Go view serves
([GW-CATALOG-GO](#gw-catalog-go), [GW-CATALOG-GO-PARSE](#gw-catalog-go-parse)); the OpenRouter
registry is built from the weekly ranking ∩ the AA-benched set, each candidate's endpoints read into
the snapshot as `candidate` cells ([GW-CATALOG-OR](#gw-catalog-or)), which the entry canary admits
to `eligible` one clean ride at a time ([GW-CATALOG-OR-CANARY](#gw-catalog-or-canary)); at each good
refresh the gateway derives the tier lists from the two views and the benched rows in its own store
([GW-MODEL-TIERS](#gw-model-tiers)), and when a tier names one model on two rails the admission
chooses the rail by cost per clean ride ([GW-RAIL-CHOICE](#gw-rail-choice)).

## Requirement index

Every requirement of this page, in reading order; the section flowcharts below link into it.

| Requirement | Section | Status |
|---|---|---|
| [GW-CATALOG-GO](#gw-catalog-go) | the Go catalog | `⚑ gap (2026-10-20, PR #2766 → work #3293)`: listed is not a liveness signal — no vendor source the leg reads is one; the shadow cells and the 4xx/5xx belts are |
| [GW-CATALOG-GO-PARSE](#gw-catalog-go-parse) | the Go catalog | |
| [GW-CATALOG-OR](#gw-catalog-or) | the OpenRouter catalog | `⚑ gap (2026-12-25, PR #5421 → work #5423)`: a `:variant` row in the benched answer is kept under its own key, not its family's, and no world input carries one |
| [GW-CATALOG-OR-CANARY](#gw-catalog-or-canary) | the OpenRouter catalog | `⚑ gap` rows below: no in-cluster canary trigger, the Go rail's canary |
| [GW-MODEL-TIERS](#gw-model-tiers) | the tier evidence | `⚑ gap (2026-10-18, PR #2716 → work #2977)`: a list dollar is not a window dollar on the subscription rails, the coding/agentic axes unused, Go-only id spellings unbenched; `⚑ gap (2026-10-20, homelab#2743 → work #5416)`: the strike overhead unmeasured |
| [GW-RAIL-CHOICE](#gw-rail-choice) | the tier evidence | `⚑ gap (2026-10-20, homelab#2743 → work #5416)`: the Go rail's quantization undeclared, the Go cell's clean-rate prior |

## The Go catalog — the opencode rail's vendor facts (`GW-CATALOG-GO`, `GW-CATALOG-GO-PARSE`)

The first leg: the Go rail's models, prices and per-model plan limits, read from the vendor's two
sources on a schedule, each kept as a last good snapshot.

```mermaid
flowchart LR
  A["models.dev api.json\n(the catalog read)"] --> B["merge under the console's\noverrides (the overlay)"]
  A2["console v2/config\n(the console read)"] --> B
  B --> C{"parses? ≥ half the\nlast good's models?"}
  C -->|no| K["keep the last good\n(fetch-failed / parse-failed / implausible)"]
  C -->|yes| S["config snapshot\n→ the store"]
  D["go.mdx\n(the docs read)"] --> E{"the page's Plan table + shares,\nthe limits answer parse?"}
  D2["inference/go/v1/models\n(the limits read)"] --> E
  E -->|no| K
  E -->|yes| T["docs snapshot\n→ the store"]
  S --> V["GET /catalog/opencode\n+ /metrics"]
  T --> V
  S --> DI["the model's dialect\n(the admission's harness)"]
  click A href "#a-good-fetch-lands" "A good fetch lands" _self
  click A2 href "#which-rows-the-merged-listing-holds" "Which rows the merged listing holds" _self
  click B href "#which-rows-the-merged-listing-holds" "Which rows the merged listing holds" _self
  click C href "#the-half-rule" "The half rule" _self
  click K href "#a-failed-read-keeps-the-last-good" "A failed read keeps the last good" _self
  click S href "#kept-across-a-restart" "Kept across a restart" _self
  click D href "#the-go-page-lands-or-the-last-good-stands" "The Go page lands or the last good stands" _self
  click E href "#a-page-shape-the-parser-does-not-know" "A page shape the parser does not know" _self
  click T href "#the-pages-promotion-and-plan-rows" "The page's promotion and plan rows" _self
  click V href "#gw-catalog-go-parse" "GW-CATALOG-GO-PARSE — what the view says" _self
  click DI href "#the-models-dialect" "The model's dialect" _self
```

### GW-CATALOG-GO

Two **sources**, each refreshed every **21600 s** ⚖ (6 h; the first refresh runs at start — unless
the stored snapshots are younger than the interval, then at the oldest one's `fetched_at` + 21600 s:
⚖ a pod roll re-reads nothing, [#2775](https://github.com/teststuffstash/homelab/issues/2775)) and
each with its own snapshot:

- **`config`** — two reads, merged the way the vendor's own client merges them
  (`packages/core/src/plugin/provider/opencode.ts`; ⚖ 2026-10-20). The **catalog read**:
  `https://models.dev/api.json`, the vendor's own public registry (the spike's §F4) — the leg
  keeps its `opencode-go.models`: per model the `name`, `family`, `tool_call`, `limit.context` /
  `limit.output`, and `cost` (`input` / `output` / `cache_read` / `cache_write`, then each
  `tiers[]` row with its `tier: {type: context, size}` as the rate above that many tokens; the
  legacy `context_over_200k` spelling is not read, and alone it is a shape the parser does not
  know) and the **dialect** — the wire the model is served on, read from the per-model `provider`
  override ([GW-CATALOG-GO-PARSE §The model's dialect](#the-models-dialect): `npm: "@ai-sdk/anthropic"` is the anthropic dialect, no `npm` the openai one, any other `npm` a dialect the parser does not know). From the same answer the leg keeps the **subscription list prices**: per id of `anthropic.models` and `openai.models`, `cost.input` and `cost.output` ($ per 1M tokens), into the config snapshot's `list_prices` ([GW-MODEL-TIERS](#gw-model-tiers) prices the subscription rails' candidates from them). ⚖ They are not the Go listing. They are never listed, never a Go model, and count toward neither the source's model count nor the half rule. A provider object that is absent, or a row whose `input` or `output` is not a number, keeps no price for that provider or that id, and the refresh's outcome is the Go listing's alone. ⚖ A row's `status` is not read for a price: the registry names no subscription candidate ([GW-MODEL-TIERS](#gw-model-tiers) does). A row whose `status`
  is `deprecated` is not listed — the vendor's loader (`plugin/models-dev.ts`) drops it before any
  overlay. Then the **console read**: `GET https://opencode.ai/console/api/v2/config`, the
  console's V2 config, which any Go key can read — since 2026-10-20 it carries the WORKSPACE'S
  OVERRIDES on that catalog, not the catalog (`providers["opencode-go"].models` is `{}` for this
  account; until that day it carried every row, which the 10-17 build read as the catalog):
  `"disabled": true` unlists the row; a `cost` (the vendor's list-or-one-row spelling), a `limit`
  field, a `name`, `family` or `capabilities.tools` present on a row wins over the catalog's; an
  override naming no catalog row is listed only when it is a complete row of its own (a cost and
  both limits) — and an id the catalog read DROPPED this refresh names no row and is never
  re-listed (#2933: the complete-row branch would list it with a guessed `openai` dialect, which
  the ruling forbids). The console request carries the Go key as a bearer and a `User-Agent`
  (`agent-gateway/<version> (go-catalog)`, the one every read sends) — Cloudflare answers 1010 to a
  bare client — and no `x-opencode-session` ⚖: the console answers this key 403
  `{"_tag":"Forbidden"}` when the header is present and 200 without it (the operator's probe of
  2026-11-25, homelab#3538); the catalog read carries no credential. With no Go key (`OPENCODE_GO_API_KEY` unset) the source sends no request at all
  and its refresh is `fetch-failed`. The key is never written to a `gateway.catalog` log line, raw or formatted, whatever the vendor answers — a body that echoes it included. The two reads are one source: the first that fails ends the refresh with its
  outcome (the log line names the read: unverified — expected, no row), and the merged listing is
  the one snapshot admission reads.
- **`docs`** — the vendor's Go page source, `go.mdx` on the vendor repo's default branch
  (`raw.githubusercontent.com/anomalyco/opencode/dev/services/site/src/docs/content/console/go.mdx`),
  fetched with no credential. The source is two reads, sent at every refresh whatever the other's outcome. The **page read** gives each plan's **monthly fee** (the page's Plan table — `| **Go** | **$10/month** | … |`; the [Go price](../glossary.md#go-price) divides the policy plan's) and the 5-hour / weekly share of the monthly allowance (the bullets "The **5-hour limit** is 20% of your monthly allowance." and "The **weekly limit** is 50% of your monthly allowance."; the monthly share is 1). The fees are read from the Plan table's `**Go**` / `**Go Plus**` rows only; a Plan-table row naming any other plan (the vendor's **Go Teams**, #3011) is passed over with one log line naming the row. The **limits read** — `GET https://opencode.ai/inference/go/v1/models`, the endpoint the page's own §Models names, sent with no credential and recorded ([GW-WIRE-RECORD](wire.md#gw-wire-record), source `go-limits`) — gives, per row of `data[]` keyed by its `id`: the **monthly limit** under each plan (`go.monthly_usage.go`, `go.monthly_usage["go-plus"]`, USD; `monthly_usage: null` is `unlimited` ⚖; any other key of `monthly_usage` — the vendor's `go-teams` — is passed over without a log line ⚖), and the **peak facts** from `cost.multipliers[]`: a multiplier whose `when` holds `utc_days.in` and an `any` list of `all: [{utc_hours: {gte}}, {utc_hours: {lt}}]` pairs is the model's peak — the weekdays, the hour ranges, and the `(Peak)` price row = the row's own `cost.text` prices (`input.price`, `output.price`, `input.cache.read`, and `input.cache.write` when it is a number) × `factor`. Every peak multiplier of an answer names the same weekdays and hours — the snapshot keeps one window; an answer whose peak multipliers differ is a parse failure ⚖. A multiplier whose `when` holds only `date` is a dated price change, not a peak: passed over with one log line naming the model ⚖. The answer carries no usage `bonus` and no `(N% off)` promotion, so the snapshot's `bonus` and `promotion` maps are empty ⚖. The source's model count is the number of `data[]` rows. The two reads are one source: the page read's failure is the refresh's outcome, else the limits read's (the log line names the read: unverified — expected, no row). ⚖ `go-models.ts` is not read (it keys rows by family; limits are per model, ruling 3).

The parse is **strict**: a shape the parser does not know is a parse failure, never a guess —
whatever the parser raises on it is counted `parse-failed`, and one source's failure never skips
the other source's refresh (unverified — expected, no row). An answer of either `config` read — the
catalog's or the console's — without its `opencode-go` provider object is such a shape: a parse
failure whole, never zero models under the half rule and never an empty overlay. ⚖ **One listed-model exception
(drop-and-count, #2933, ruling 2026-10-26)**: a row whose DIALECT the parser does not know *(config
source)* is dropped from that refresh — counted and logged, the rest of the source lands; the
dialect is still never guessed, and a model the gateway cannot speak cannot be admitted, so dropping
loses nothing that worked. A dropped id is **not re-listed by the console overlay**: the overlay's
complete-row branch (the override naming no catalog row) skips it — a complete override for a
dropped id cannot bring it back with a guessed `openai` dialect. ⚖ **A second exception, the docs
source's unmodelled Plan row (#3011)**: a Plan-table row whose plan name the leg does not model
(neither `**Go**` nor `**Go Plus**` — the vendor's new **Go Teams** row) is **passed over** with one
log line naming the row — not a model, so not the drop counter (#2933); a plan the policy cannot
name (`rails.opencode.plan` is `go` | `go-plus`) buys admission nothing, so passing it over loses
nothing that worked. A row of another shape (a wrong cell count) is still a parse failure, and a
Plan table missing `**Go**` or `**Go Plus**` stays a whole-source parse failure — the fees cannot
price both plans. A refresh whose fetch fails, whose parse fails, or whose model count drops below
**half** ⚖ of the last good snapshot's (zero models always) keeps the last good snapshot. The
snapshot is written to the gateway's store (`catalog_snapshots`, one row per source), so a
restarted gateway starts from it — ⚖ a stored row that does not parse is ignored, never a refused
start: the gateway starts as with no snapshot of that source (no age, the first refresh at start).

⚖ **The rail serving an id is not an allowance** ([#2768's ruling](https://github.com/teststuffstash/homelab/issues/2768#issuecomment-6829957677)). *Listed* is the
vendor's client view — models.dev minus its deprecated rows, under the workspace's overrides —
never the Go rail's own model list. The leg never lists from that list (`/zen/go/v1/models`, the same answer the limits read fetches at `/inference/go/v1/models`): its
reads are the four under [§What a fetch sends](#what-a-fetch-sends), and the view carries no
`served` flag and no reference price (unverified — expected, no row). An id the rail serves and the catalog does not list — a
deprecated row the vendor still serves, a pay-as-you-go model with no Go row, an id with no vendor
row at all (the kinds: unverified — expected, no row) — is unlisted like any other: an admission naming it defers `not-in-catalog`
([GW-SESSIONS-CAPACITY §Not in the catalog](sessions.md#not-in-the-catalog), "a Go model the
catalog no longer lists defers not-in-catalog"), never priced at a fallback (ruling 4) — a
pay-as-you-go row is not a Go price.

**World: [`policy-default`](../worlds/README.md#policy-worlds) · the fake vendor**
([worlds/README.md §The Go catalog's fakes](../worlds/README.md#the-go-catalogs-fakes)): the
`catalog` knob is what models.dev answers (`catalog-ok` = `tests/fixtures/go-catalog/models-dev.json`,
models.dev's `opencode-go` — five listed models and one `status: deprecated` row), the `config` knob
what the console answers (`config-ok` = the override-only answer, `opencode-go.models: {}`), the
`docs` knob the Go page (`docs-ok` = `go.mdx`, the recorded page: the Plan table and the share bullets, no model table), the `limits` knob what the limits read answers (`limits-ok` = five rows derived from `limits.json`, the same five models); the first two trimmed from the live answers of 2026-10-20, the page and the limits fixture cut from the gateway's wire record (their provenance: worlds/README.md §The Go catalog's fakes). T0 = 2027-01-15T08:00:00Z; a refresh runs at
T0 unless an `at` cell says otherwise. `OPENCODE_GO_API_KEY` is set (the fixture's Go key) unless a `key` cell says otherwise; a knob a table has no column for answers its `-ok` behaviour (`catalog-ok`, `config-ok`, `docs-ok`, `limits-ok`). Legend, every table below: `last_good` = the snapshot before
the refresh (`none`; `5, fetched T0` = one good refresh at T0, five models); `outcome?` = the
refresh's outcome; `fetched_at?` = the snapshot's `fetched_at` after it; `models?` = the snapshot's
model count; `listed?` = the listed ids (`the five` = the fixture's five; `the five minus X` / `the
five + X`); `unlisted?` = `opencode-go` ids either read carries that the listing lacks (the console's other providers are not read); with no snapshot after the refresh, `fetched_at?` and `listed?` are `none` and `models?` is 0; `outcome?` is `ok` when the refresh landed, else `fetch-failed` / `parse-failed` / `implausible`; `outcome?`, `fetched_at?` and `models?` are the `config` source's refresh and snapshot, and in a table whose knob columns are `docs` / `limits` the `docs` source's.

#### A good fetch lands

| description | last_good | catalog | config | at | outcome? | fetched_at? | models? | listed? |
|---|---|---|---|---|---|---|---|---|
| a first good fetch becomes the snapshot | none | catalog-ok | config-ok | T0 | ok | T0 | 5 | the five |
| an override-only console answer lists the catalog as is ⚖ | 5, fetched T0 | catalog-ok | config-ok | T0 | ok | T0 | 5 | the five |
| a later good fetch replaces it | 5, fetched T0 | catalog-ok | config-ok | T0 + 21600 s | ok | T0 + 21600 s | 5 | the five |

#### Which rows the merged listing holds

Rows run with no last good snapshot. Legend: `config-disables` = `deepseek-v4-pro: {disabled: true}`;
`config-adds` = a console-only `deepseek-v4-flash` whose override carries `family` `deepseek-flash`,
`capabilities.tools` true, a cost row 0.14 / 0.28 / 0.028 / — (input / output / cache read / cache write),
`limit.context` 1000000 and `limit.output` 384000; `config-adds-bare` =
`deepseek-v4-flash: {disabled: false}`; `catalog-google` = models.dev lists `gemini-4-argon` on
`@ai-sdk/google`; `config-adds-gemini` = a complete console override for that dropped id.

| description | catalog | config | models? | listed? | unlisted? |
|---|---|---|---|---|---|
| a deprecated catalog row is not listed | catalog-ok | config-ok | 5 | the five | step-5-preview-free |
| a disabled override unlists the row | catalog-ok | config-disables | 4 | the five minus deepseek-v4-pro | deepseek-v4-pro, step-5-preview-free |
| a console-only row with a cost and both limits is listed ⚖ | catalog-ok | config-adds | 6 | the five + deepseek-v4-flash | step-5-preview-free |
| a console-only row without them lists nothing ⚖ | catalog-ok | config-adds-bare | 5 | the five | deepseek-v4-flash, step-5-preview-free |
| the unknown dialect drops that model, the refresh keeps the others ⚖ | catalog-google | config-ok | 5 | the five | gemini-4-argon, step-5-preview-free |
| a dropped id is not re-listed by the console overlay ⚖ | catalog-google | config-adds-gemini | 5 | the five | gemini-4-argon, step-5-preview-free |

#### An override's fields win

Legend: `cost?` = the row's cost rows as `in / out / cache_read / cache_write` per 1M tokens (`—` =
none), `; above N:` the tier above N tokens; `config-reprices` = for `claude-haiku-5-5` two `cost` rows (0.2 / 1 / 0.02 / 0.25, and above 200000 tokens 1 / 5 / 0.1 / 1.25) and `limit.context` 200000; the catalog's row for that model carries `family` `claude-haiku`, `tool_call` true and `limit.output` 128000, which no override replaces; `config-adds` = as in §Which rows the merged listing holds.

| description | config | model | family? | tools? | cost? | context? | output? |
|---|---|---|---|---|---|---|---|
| a cost or limit override wins | config-reprices | claude-haiku-5-5 | claude-haiku | true | 0.2 / 1 / 0.02 / 0.25; above 200000: 1 / 5 / 0.1 / 1.25 | 200000 | 128000 |
| a console-only row's fields are the override's ⚖ | config-adds | deepseek-v4-flash | deepseek-flash | true | 0.14 / 0.28 / 0.028 / — | 1000000 | 384000 |

#### The subscription list prices

Legend: `catalog` = what models.dev answers: `catalog-ok`, or an edit to it (`anthropic dropped` = no `anthropic` object; `x = v` sets a field of `anthropic.models.claude-opus-5-6`); `list_price?` = the config snapshot's `list_prices` entry for the id the cell names, as `in / out` (`none` = no entry); `outcome?` / `models?` as above.

| description | catalog | outcome? | models? | list_price? |
|---|---|---|---|---|
| a good fetch keeps a subscription model's list price ⚖ | catalog-ok | ok | 5 | anthropic claude-opus-5-6: 4 / 20 |
| a codex model's list price is the openai provider's | catalog-ok | ok | 5 | openai gpt-6.3-astra: 8 / 40 |
| no anthropic provider: the Go listing lands, no anthropic price is kept ⚖ | anthropic dropped | ok | 5 | anthropic claude-opus-5-6: none |
| a price that is not a number keeps no price for that id, the Go listing lands ⚖ | cost.output = "20" | ok | 5 | anthropic claude-opus-5-6: none |

#### A failed read keeps the last good

Legend: `catalog-503` / `config-503` = that read answers 503; `catalog-down` / `config-down` = a
connect failure on that read.

| description | last_good | catalog | config | outcome? | fetched_at? | models? |
|---|---|---|---|---|---|---|
| an upstream error on the catalog read keeps the last good | 5, fetched T0 | catalog-503 | config-ok | fetch-failed | T0 | 5 |
| an upstream error on the console read keeps the last good | 5, fetched T0 | catalog-ok | config-503 | fetch-failed | T0 | 5 |
| an unreachable catalog host keeps the last good | 5, fetched T0 | catalog-down | config-ok | fetch-failed | T0 | 5 |
| an unreachable console keeps the last good | 5, fetched T0 | catalog-ok | config-down | fetch-failed | T0 | 5 |

#### A shape the parser does not know

Legend: `catalog-malformed` = `deepseek-v4-pro` without its `cost`; `catalog-legacy-tier` = the
legacy `context_over_200k` spelling alone, no `tiers`; `config-malformed` = `deepseek-v4-pro: {cost:
"free"}`; `*-no-provider` = the answer without an `opencode-go` provider object.

| description | last_good | catalog | config | outcome? | models? |
|---|---|---|---|---|---|
| a catalog row without its cost is a parse failure | 5, fetched T0 | catalog-malformed | config-ok | parse-failed | 5 |
| a legacy context_over_200k row with no tiers is a parse failure ⚖ | 5, fetched T0 | catalog-legacy-tier | config-ok | parse-failed | 5 |
| an override whose cost is not a cost is a parse failure | 5, fetched T0 | catalog-ok | config-malformed | parse-failed | 5 |
| a catalog without the Go provider is a parse failure | 5, fetched T0 | catalog-no-provider | config-ok | parse-failed | 5 |
| a console answer without the Go provider is a parse failure | 5, fetched T0 | catalog-ok | config-no-provider | parse-failed | 5 |

#### The half rule

Legend: `catalog-shrunk` = two listed models; `catalog-trimmed` = three; `catalog-empty` = none.

| description | last_good | catalog | outcome? | fetched_at? | models? | listed? |
|---|---|---|---|---|---|---|
| a drop below half the models is implausible ⚖ | 5, fetched T0 | catalog-shrunk | implausible | T0 | 5 | the five |
| a drop to half or more is taken ⚖ | 5, fetched T0 | catalog-trimmed | ok | T0 | 3 | claude-haiku-5-5, deepseek-v4-pro, deepseek-v4.1-flash |
| zero models is implausible with no last good | none | catalog-empty | implausible | none | 0 | none |

#### The Go page lands or the last good stands

The `docs` source keeps its snapshot by the same rules; its model count is the number of rows the limits answer holds. Legend, the docs tables: `last_good` = `none` or `5` (one good refresh at T0, five models); the refresh runs at T0 + 60 s; `docs` = what the fake answers on the page read (`docs-ok` = the recorded page (`tests/fixtures/go-catalog/go.mdx`; it carries the **Go Teams** Plan row and the share bullets, no model table); `docs-404` = 404; `docs-no-shares` = the page without its two share bullets; `docs-no-plan-table` = the page without its Plan table; `docs-no-go-plus` = the Plan table without its Go Plus row); `limits` = what it answers on the limits read (`limits-ok` = 200, `{"object": "list", "data": [five rows]}` derived in memory from the recorded fixture `limits.json` as the other knobs derive from theirs: the fixture's rows of `claude-haiku-5-5`, `deepseek-v4-pro`, `deepseek-v4.1-flash` and `step-5-preview`, plus the fixture's row of `beam-free` (a `monthly_usage: null` row) under the id `longcat-2.5-preview-free`, with the world's limits written into `go.monthly_usage` (`go` / `go-plus`): `deepseek-v4.1-flash` 80 / 160, `step-5-preview` 60 / 240, `deepseek-v4-pro` 15 / 60, `claude-haiku-5-5` 15 / 60 — and, on the two DeepSeek rows, the peak inputs written in as the record of 2026-11-23T00:05:52Z holds them: `cost.text` `input.price` / `output.price` / `input.cache.read` = 0.15 / 0.6 / 0.003 on `deepseek-v4.1-flash` (whose `input.cache.write` is written as `null`) and 0.66 / 1.98 / 0.022 on `deepseek-v4-pro`, and on both `cost.multipliers` = `[{"when": {"utc_days": {"in": ["mon", "tue", "wed", "thu", "fri"]}, "any": [{"all": [{"utc_hours": {"gte": "01:00"}}, {"utc_hours": {"lt": "04:00"}}]}, {"all": [{"utc_hours": {"gte": "06:00"}}, {"utc_hours": {"lt": "10:00"}}]}]}, "factor": 2}]`; the other three rows carry no `cost.multipliers`; every other field as recorded; `limits-recorded` = 200, the fixture's `data[]` whole and untouched under `{"object": "list", "data": …}` (its length is the row's `models?`: 30 in the record of 2026-11-23T00:05:52Z; its only peak multipliers are the two DeepSeek rows', on `limits-ok`'s one window, `gemini-4-argon`'s is date-only, and every `monthly_usage` holds `go` and `go-plus` or is `null` — it parses); `limits-503` / `limits-down` = 503 / a connect failure on that read; `limits-shrunk` = `limits-ok` cut to the two DeepSeek rows; `limits-no-data` = `{"object": "list"}`; `limits-no-go-plus` = `limits-ok` with `go-plus` removed from `deepseek-v4-pro`'s `monthly_usage`; `limits-odd-when` = `limits-ok` with `deepseek-v4-pro`'s multiplier `when` replaced by `{"region": {"in": ["eu"]}}`; `limits-two-windows` = `limits-ok` with `deepseek-v4-pro`'s second hour range moved to 07:00–10:00; `limits-no-peak` = `limits-ok` with `cost.multipliers` removed from both DeepSeek rows; `limits-dated` = `limits-ok` plus a sixth row, `limits-ok`'s `step-5-preview` row under the id `gemini-4-argon` with `cost.multipliers` = `[{"when": {"date": {"gte": "2026-12-01"}}, "factor": 2}]` (the shape the vendor's own `gemini-4-argon` row carries in the record of 2026-11-23T00:05:52Z, written here so the knob does not depend on the record at the cut); `docs-retired` = `limits-ok` without `claude-haiku-5-5`'s row).

| description | last_good | docs | limits | outcome? | models? |
|---|---|---|---|---|---|
| the page and the limits answer parse | none | docs-ok | limits-ok | ok | 5 |
| a 404 keeps the last good — the page moved | 5 | docs-404 | limits-ok | fetch-failed | 5 |
| a drop below half the models is implausible | 5 | docs-ok | limits-shrunk | implausible | 5 |
| the recorded answer lands whole ⚖ | none | docs-ok | limits-recorded | ok | 30 |

#### A page shape the parser does not know

| description | last_good | docs | limits | outcome? | models? |
|---|---|---|---|---|---|
| no share bullets is a parse failure ⚖ | 5 | docs-no-shares | limits-ok | parse-failed | 5 |
| no plan table is a parse failure ⚖ | 5 | docs-no-plan-table | limits-ok | parse-failed | 5 |
| a Plan table without the Go Plus row is a parse failure | 5 | docs-no-go-plus | limits-ok | parse-failed | 5 |

#### A limits answer the parser does not know

| description | last_good | docs | limits | outcome? | models? |
|---|---|---|---|---|---|
| an answer with no `data` list is a parse failure | 5 | docs-ok | limits-no-data | parse-failed | 5 |
| a `monthly_usage` without `go-plus` is a parse failure | 5 | docs-ok | limits-no-go-plus | parse-failed | 5 |
| a multiplier condition the parser does not know is a parse failure ⚖ | 5 | docs-ok | limits-odd-when | parse-failed | 5 |
| two peak windows in one answer are a parse failure ⚖ | 5 | docs-ok | limits-two-windows | parse-failed | 5 |

#### The page's promotion and plan rows

Legend: `promotion?` = the snapshot's `promotion` map and `plan_fees?` = the snapshot's plan fees, read from the recorded page's Plan table (`**Go**` $10/month, `**Go Plus**` $40/month); `passed_over?` = what the refresh's log names as passed over (Plan-table rows and model ids) — a `go-teams` key of `monthly_usage` is not logged, so it is never in the cell; `peak_models?` = the model ids the snapshot's `peak` map holds.

| description | docs | limits | outcome? | models? | promotion? | peak_models? | plan_fees? | passed_over? |
|---|---|---|---|---|---|---|---|---|
| a dated multiplier is passed over: no promotion, no peak row ⚖ | docs-ok | limits-dated | ok | 6 | none | deepseek-v4-pro, deepseek-v4.1-flash | go 10 / go-plus 40 | `**Go Teams**`, `gemini-4-argon` |
| a Plan-table row naming a plan the leg does not model is passed over ⚖ | docs-ok | limits-ok | ok | 5 | none | deepseek-v4-pro, deepseek-v4.1-flash | go 10 / go-plus 40 | `**Go Teams**` |

#### What a fetch sends

Legend: `read` = which of the four reads (`config` = the console, `catalog` = models.dev, `docs` =
the page, `limits` = the Go models list); `x_opencode_session?` = the `x-opencode-session` header over two fetches (no read sends one: the console read carries none, and the catalog, docs and limits reads carry none either).

| description | read | authorization? | user_agent? | x_opencode_session? |
|---|---|---|---|---|
| the console read carries the key and a client identity, and no session header ⚖ | config | `Bearer <the Go key>` | `agent-gateway/<version> (go-catalog)` | absent |
| the catalog read carries no credential | catalog | absent | `agent-gateway/<version> (go-catalog)` | absent |
| the docs fetch carries no credential | docs | absent | `agent-gateway/<version> (go-catalog)` | absent |
| the limits read carries no credential ⚖ | limits | absent | `agent-gateway/<version> (go-catalog)` | absent |

#### The two docs reads are one refresh

Legend: `limits_requests?` = the limits reads the gateway attempted during the refresh, as the fake counts them (a request it answered and a connection it refused each count one); `last_good`, `docs`, `limits`, `outcome?`, `models?` as in the docs tables above (the refresh runs at T0 + 60 s).

| description | last_good | docs | limits | outcome? | models? | limits_requests? |
|---|---|---|---|---|---|---|
| the limits read goes out with the page read | none | docs-ok | limits-ok | ok | 5 | 1 |
| a failed limits read keeps the last good ⚖ | 5 | docs-ok | limits-503 | fetch-failed | 5 | 1 |
| an unreachable limits host keeps the last good | 5 | docs-ok | limits-down | fetch-failed | 5 | 1 |
| a page the parser refuses still sends the limits read ⚖ | 5 | docs-no-shares | limits-ok | parse-failed | 5 | 1 |
| a page that cannot be fetched still sends the limits read | 5 | docs-404 | limits-ok | fetch-failed | 5 | 1 |
| the page's failure names the outcome when both fail ⚖ | 5 | docs-no-shares | limits-503 | parse-failed | 5 | 1 |

#### No key, no fetch; the key never logged

Legend: `key` = `OPENCODE_GO_API_KEY` set or unset; `config-401-echo` = the console answers 401
with the key in its body; `requests?` = the requests the vendor saw on the config source's two
reads; `log_lines_with_key?` = `gateway.catalog` lines carrying the key, raw or formatted.

| description | config | key | outcome? | requests? | log_lines_with_key? |
|---|---|---|---|---|---|
| no key, no config fetch | config-ok | unset | fetch-failed | 0 | 0 |
| the key never reaches a log line | config-401-echo | set | fetch-failed | 2 | 0 |

#### Kept across a restart

Legend: `stored` = what the store holds when gateway #2 starts (`both snapshots at T0` = gateway #1
refreshed both sources at T0; `a config row that is not JSON, no docs row` = that one row and nothing else: no gateway #1 ran, so no attempt is recorded and no refresh is scheduled); `restart_at` = when #2 starts;
`age_s?` = the view's `age_s`, config · docs, and `models?` = the view's model count, both read on #2 before any refresh; `startup_delay?` = the seconds the loop waits before
its first refresh; `retry_after_s?` = a `not-in-catalog` defer's `retry_after_s` on #2 before any
refresh ([sessions.md §Not in the catalog](sessions.md#not-in-the-catalog): the next scheduled
refresh — the latest recorded attempt (#1's, at T0: the store keeps the [leader](health.md#gw-leader)'s
attempt, so a restart and a follower read the same) + 21600 — or `defer_retry_s` (60) when none is
scheduled or the scheduled one is already due).

| description | stored | restart_at | age_s? | models? | startup_delay? | retry_after_s? |
|---|---|---|---|---|---|---|
| a PVC store keeps the snapshot | both snapshots at T0 | T0 + 600 s | 600 · 600 | 5 | 21000 | 21000 |
| a corrupt stored snapshot is ignored ⚖ | a config row that is not JSON, no docs row | T0 | none · none | 0 | 0 | 60 |
| a restart inside the interval refreshes nothing at start ⚖ | both snapshots at T0 | T0 + 3600 s | 3600 · 3600 | 5 | 18000 | 18000 |
| a restart after the interval refreshes at start ⚖ | both snapshots at T0 | T0 + 21600 s | 21600 · 21600 | 5 | 0 | 60 |

#### What /metrics says about the Go catalog

No family carries a `model` label ([GW-METRICS](metrics.md#gw-metrics)): the missing ids are named
in the refresh's log line and in the view's `policy_models`. The alert rules on these families —
`GoCatalogStale` (a source's last good snapshot older than 24 h ⚖, or none), `GoCatalogParseFailed`
(the last refresh parse-failed or was implausible) and `GoCatalogPolicyModelMissing` (a policy Go
model uncovered) — live in `argocd/resources/agent-gateway/prometheusrule.yaml`, with their
promtool fixture `go-catalog.promtool-test` beside it. The **drop counter**
`gateway_go_catalog_models_dropped_total` (#2933) carries no alert of its own: a drop is not a
fault (the rest of the source landed) — it is the visible trace of a dialect the parser cannot
speak, read when a model wanted on a new wire goes missing.

Legend: `refreshes` = the config source's refreshes before the read, in order (`none` = no refresh and no stored snapshot: the world's seeded catalog is not loaded); `read_at` = when
`/metrics` is read; `series` = the series sampled (two, `/`-separated, give two values); `gateway_go_catalog_models{source}` = models in the source's last good snapshot (0 = none yet); `gateway_go_catalog_last_outcome{source,outcome}` = 1 for the outcome of the source's latest refresh, 0 for the others. `gateway_go_catalog_age_seconds{source}` = seconds since the source's last good snapshot's `fetched_at` (`absent` = no snapshot); `gateway_go_catalog_refresh_total{source,outcome}` = the source's refreshes with that outcome (`ok` = landed); `gateway_go_catalog_models_dropped_total{source,reason}` = the rows the source's refreshes dropped for that reason (`unknown-dialect` = a dialect the parser does not know), 0 on a source that dropped none.

| description | refreshes | read_at | series | value? |
|---|---|---|---|---|
| age is seconds since the last good fetch | catalog-ok | T0 + 600 s | gateway_go_catalog_age_seconds{source="config"} | 600 |
| no snapshot, no age | none | T0 | gateway_go_catalog_age_seconds{source="config"} | absent |
| the model count of the last good snapshot | catalog-ok, then catalog-shrunk | T0 | gateway_go_catalog_models{source="config"} | 5 |
| every refresh is counted by outcome | catalog-ok, then catalog-malformed | T0 | gateway_go_catalog_refresh_total{source="config",outcome="ok"} / gateway_go_catalog_refresh_total{source="config",outcome="parse-failed"} | 1 / 1 |
| the last outcome is 1, the others 0 | catalog-ok, then catalog-malformed | T0 | gateway_go_catalog_last_outcome{source="config",outcome="parse-failed"} / gateway_go_catalog_last_outcome{source="config",outcome="ok"} | 1 / 0 |
| a model the source cannot speak is counted dropped ⚖ | catalog-google | T0 | gateway_go_catalog_models_dropped_total{source="config",reason="unknown-dialect"} / gateway_go_catalog_models_dropped_total{source="docs",reason="unknown-dialect"} | 1 / 0 |

#### The missing policy models are counted and named

`policy-default` names the Go ids `deepseek-v4.1-flash` and `claude-haiku-5-5`. Legend: `missing?` =
`gateway_go_catalog_policy_models_missing{source=…}`; `uncovered?` = the policy Go models the view's
`policy_models` shows without a listing (config) or without a limit row under the plan (docs);
`last_good` = the source's snapshot before the refresh (`none` = the refresh is the first, so no
plausibility floor holds it). For a `docs` row the `behaviour` cell names the limits knob (the page is `docs-ok`).

| description | last_good | source | behaviour | missing? | uncovered? |
|---|---|---|---|---|---|
| every policy Go model listed: none missing | none | config | catalog-ok | 0 | none |
| policy Go models the config does not list are counted | none | config | catalog-shrunk | 1 | claude-haiku-5-5 |
| policy Go models without a limit row under the plan are counted | none | docs | limits-shrunk | 1 | claude-haiku-5-5 |

#### Named gaps — the Go catalog

⚖ This leg reads no Go usage and carries no reset time. The account's windows and their `resetsAt` are read by the Go usage poll of [GW-SESSIONS-CAPACITY §Go account headroom](sessions.md#go-account-headroom), which owns those rows; the alternative, a second row here for the same reading, was not taken (one home per fact).

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: listed is not alive | a listed id that answers 400 `Model is unavailable` | listed | the spike's §F3 / gap 4: no vendor source is a liveness signal; the shadow cells and the 4xx/5xx belts are ([#3293](https://github.com/teststuffstash/homelab/issues/3293)); the rail's own `/models` answer is never a listing source |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-GO.md"

</details>

### GW-CATALOG-GO-PARSE

What the two reads SAY, once landed — the facts admission and the Go price consume — and how the
policy names the plan. Split from [GW-CATALOG-GO](#gw-catalog-go) (the refresh) 2026-11-06 ⚖.

**The model's dialect.** Each listed model's wire dialect is kept from the models.dev per-model
`provider` override the catalog read carries (the vendor serves a Go model on one of its two
endpoints): `npm: "@ai-sdk/anthropic"` is the anthropic one, no `npm` the openai one — any other
`npm` value is a dialect this parser does not know, and its row is **dropped** from the refresh
(#2933 ruling 2026-10-26: counted, logged, the rest lands — the dialect is still never guessed, and
a catalog-level fault like a missing provider object is a parse failure whole,
[GW-CATALOG-GO](#gw-catalog-go)). The snapshot carries it per model (a console-only row, which has
no override, is `openai`: unverified — expected, no row), and the admission walk takes the harness
from it ([GW-SESSIONS-ADMIT §The harness follows the cell](sessions.md#the-harness-follows-the-cell)).

**The docs source's facts.** The view `GET /catalog/opencode` shows, per model, the monthly limit under
the policy's plan, the `bonus` multiplier, the `(Peak)` price row and the model's windows (its
monthly limit × the page's 5-hour / weekly / monthly shares); the docs snapshot keeps both plans' limits, the fees of the two plans the policy can name (`go`, `go-plus`; the page's **Go Teams** row is not kept), the peak hours and weekdays and the shares; the config snapshot keeps each
model's cost rows (the base rate and each context tier above N tokens). A model the limits answer holds
that the config does not list is shown with `listed: false` and its limit — the limit is the
page's fact, the listing the catalog's.

**The plan.** The policy names the plan (`rails.opencode.plan`: `go` | `go-plus`, required) because
no vendor API says which plan a key is on (ruling 4); `plan` is the opencode rail's key only, so one
under any other rail refuses the load, naming `rails.<rail>.plan`. What the policy no longer holds (ruling 5):
the vendor facts live in the snapshot, so a policy that still carries one refuses to load — a
stale hand copy can never shadow the catalog. Two entries of `rails.<rail>.admission` are closed
sets, and a value outside one refuses the load: a window under `window_draw.windows` is one the
page gives a share — `5h`, `7d`, `30d`, the snapshot's `window_shares` — and `latch_scope` is
`account` (the default) or `model` ([GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity)). The same rule holds a Go model's harness window:
the dispatch answer's `context_tokens` is the snapshot's `context`, and a policy `context_tokens`
entry for an `opencode-go/*` model refuses the load — the rows live on
[GW-SESSIONS-ENV](sessions.md#gw-sessions-env). A refused load names the key it refuses (the `load?` cell gives the tail of its path); the vendor facts are `window_draw.prices`, `window_draw.fallback` and a window's `budget_usd`.

**World: [`policy-default`](../worlds/README.md#policy-worlds) · the fake vendor** as above:
`catalog-ok` + `config-ok` + `docs-ok` + `limits-ok` unless a cell names another knob; a `$` cell is a monthly
limit in USD, `unlimited` = a `monthly_usage` of `null`; in `catalog-ok`, `claude-haiku-5-5`'s `provider` carries `npm: "@ai-sdk/anthropic"` and `deepseek-v4.1-flash`'s no `npm`; in `limits-ok` only the two DeepSeek rows carry `cost.multipliers`; `docs-ok`'s Plan table prices `**Go**` $10/month and `**Go Plus**` $40/month, and its share bullets give the 5-hour limit 20 % and the weekly 50 % of the monthly allowance (the monthly share is 1).

#### The model's dialect

| description | catalog | model | dialect? |
|---|---|---|---|
| a provider override of @ai-sdk/anthropic is the anthropic dialect | catalog-ok | claude-haiku-5-5 | anthropic |
| a model with no provider override is the openai dialect | catalog-ok | deepseek-v4.1-flash | openai |
| an npm the parser does not know drops the row ⚖ | catalog-google | gemini-4-argon | absent |

#### What the limits answer says, per model

Legend: `go?` = the view's `monthly_limit_usd` (plan `go`); `go_plus?` = the docs snapshot's
`go-plus` row; `bonus?` = the Nx multiplier (`—` = none; the limits answer carries no usage bonus, so no model has one); `peak?` = the `(Peak)` row as `in / out / cache_read / cache_write` (`—` = none): the model's `cost.text` prices and its `input.cache.write`, each times the factor of its `cost.multipliers` peak window; a null price has no peak price, and a model with no multiplier has no row. In `limits-ok`, `deepseek-v4.1-flash` is the row whose `cost.text` is 0.15 / 0.6 / 0.003.

| description | model | go? | go_plus? | bonus? | peak? |
|---|---|---|---|---|---|
| a plain row gives the monthly limit per plan, and its peak row is its prices times the factor ⚖ | deepseek-v4.1-flash | $80 | $160 | — | 0.3 / 1.2 / 0.006 / — |
| the answer carries no bonus ⚖ | step-5-preview | $60 | $240 | — | — |
| a null monthly_usage is unlimited ⚖ | longcat-2.5-preview-free | unlimited | unlimited | — | — |

#### The docs source's constants

Legend: `field` = the view's key (`plan_fees` = the docs snapshot's); `peak_hours_utc` as
`HH-HH` ranges; `window_shares` / `windows_usd` as `window value`.

| description | docs | limits | field | value? |
|---|---|---|---|---|
| the plan fees come from the page ⚖ | docs-ok | limits-ok | plan_fees | go 10 / go-plus 40 |
| the peak hours come from the multipliers' hour ranges ⚖ | docs-ok | limits-ok | peak_hours_utc | 01-04, 06-10 |
| the peak weekdays come from the multipliers' days | docs-ok | limits-ok | peak_weekdays | mon, tue, wed, thu, fri |
| the window shares come from the page's bullets ⚖ | docs-ok | limits-ok | window_shares | 5h 0.2 · 7d 0.5 · 30d 1 |
| a model's windows are its monthly limit times the shares | docs-ok | limits-ok | models.deepseek-v4.1-flash.windows_usd | 5h 16 · 7d 40 · 30d 80 |
| an answer with no peak multiplier has no peak hours ⚖ | docs-ok | limits-no-peak | peak_hours_utc | none |
| an answer with no peak multiplier has no peak weekdays | docs-ok | limits-no-peak | peak_weekdays | none |

#### The model's cost rows

Legend: `cost?` = the view's cost rows as `in / out / cache_read / cache_write` per 1M tokens, `;
above N:` the tier above N tokens (models.dev's `cost` + its `tiers[0]`); `catalog-ok`'s `claude-haiku-5-5` costs 0.1 / 0.5 / 0.01 / 0.125, and above 100000 tokens (`tiers[0]`) 0.5 / 2.5 / 0.05 / 0.625.

| description | catalog | model | cost? |
|---|---|---|---|
| the config's prices are the model's cost rows | catalog-ok | claude-haiku-5-5 | 0.1 / 0.5 / 0.01 / 0.125; above 100000: 0.5 / 2.5 / 0.05 / 0.625 |

#### A model the limits answer holds but the config does not list

Legend: `catalog-trimmed` = three listed models, no `step-5-preview`.

| description | catalog | docs | limits | model | listed? | monthly_limit_usd? |
|---|---|---|---|---|---|---|
| a model the limits answer holds but the config does not list is shown unlisted | catalog-trimmed | docs-ok | limits-ok | step-5-preview | false | $60 |

#### The view's shape (Go)

The view carries exactly the keys `catalog.schema.json` requires: `output`'s, its model row's and `$defs.source_state`'s `required` sets, no key more and none fewer.

Legend: `shape?` = `exactly the schema's required keys` when the view's keys, each model row's and
each source state's equal the `required` sets of `output`, of its model row and of
`$defs.source_state`; else the difference.

| description | catalog | docs | shape? |
|---|---|---|---|
| the view's shape is the schema's | catalog-ok | docs-ok | exactly the schema's required keys |

#### The plan

Legend: `rail` / `plan` = `rails.<rail>.plan` in an otherwise `policy-default` document (`absent` =
the key removed); `load?` = the policy load's answer.

| description | rail | plan | load? |
|---|---|---|---|
| the declared plan picks the limits' tab | opencode | go | loads; the view's plan is go |
| no plan refuses the load | opencode | absent | refused, naming rails.opencode.plan |
| an unknown plan refuses the load | opencode | pro | refused, naming rails.opencode.plan |
| a plan on another rail refuses the load | openrouter | go | refused, naming rails.openrouter.plan |

#### What the policy no longer holds

Legend: `path` / `value` = the entry set under `rails.opencode.admission` in an otherwise
`policy-default` document (`the old deepseek-v4.1-flash price row` = `{in 0.15, out 0.60,
cache_read 0.003}`; `9.00 / 9.00` = a fallback `{in, out}`).

| description | path | value | load? |
|---|---|---|---|
| a price row in the policy refuses the load | window_draw.prices | the old deepseek-v4.1-flash price row | refused, naming prices |
| a fallback price refuses the load | window_draw.fallback | 9.00 / 9.00 | refused, naming fallback |
| a window budget refuses the load | window_draw.windows.5h.budget_usd | 12 | refused, naming budget_usd |
| a window the vendor gives no share refuses the load | window_draw.windows.1d | threshold 0.8, anchor weekly, weekday mon | refused, naming windows.1d |
| an unknown latch scope refuses the load | latch_scope | rail | refused, naming latch_scope |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-GO-PARSE.md"

</details>

## The OpenRouter catalog — the registry and its entry canary (`GW-CATALOG-OR`, `GW-CATALOG-OR-CANARY`)

The second leg: the openrouter rail's registry is read from the vendor, and a provider enters the
order only after a clean canary through our stack (operator rulings 2026-10-19: the candidate set
is never a hand table; vendor numbers alone do not whitelist — laguna read 100 % up while we saw
81 % 429s; the canary is ON DEMAND, part of this catalog's update, and CAPPED by a budget).

```mermaid
flowchart LR
  R["MCP list-daily-model-rankings\n(week, per slice)"] --> I["ranked ∩ benched\n= candidates"]
  B["MCP list-benchmarks\n(artificial-analysis)"] --> I
  I --> E["GET /v1/models/‹id›/endpoints\nper candidate"]
  E --> P{"≥ 1 model, ≥ half\nthe last good?"}
  P -->|no| K["keep the last good"]
  P -->|yes| S["openrouter snapshot\n(new cells: candidate)"]
  S --> V["GET /catalog/openrouter\n(pinnable / floor per harness)"]
  V --> L["canary-entrants.sh\n(pinnable candidates, cheapest first)"]
  L --> A{"budget: max_per_refresh,\nusd_per_day?"}
  A -->|over| D["defer canary-budget"]
  A -->|under| C["one canary ride,\npinned, no failover"]
  C -->|clean| G["eligible → selection pins it"]
  C -->|strike| X["excluded (cooldown_s)\n→ candidate again"]
  C -->|429| H["no verdict: retry_at,\nbackoff doubles"]
  click R href "#a-refresh-builds-the-snapshot" "A refresh builds the snapshot" _self
  click B href "#a-refresh-builds-the-snapshot" "A refresh builds the snapshot" _self
  click I href "#a-dated-permaslug-joins-its-id" "A dated permaslug joins its id" _self
  click E href "#a-refresh-builds-the-snapshot" "A refresh builds the snapshot" _self
  click P href "#a-failed-read-keeps-the-last-good-openrouter" "A failed read keeps the last good" _self
  click K href "#a-failed-read-keeps-the-last-good-openrouter" "A failed read keeps the last good" _self
  click S href "#kept-across-a-restart-openrouter" "Kept across a restart" _self
  click V href "#the-floors-verdict-on-the-view" "The floors' verdict on the view" _self
  click L href "#the-launcher" "The launcher" _self
  click A href "#the-budget-cap" "The budget cap" _self
  click D href "#the-spend-cap" "The spend cap" _self
  click C href "#what-a-sessions-ride-pins" "What a session's ride pins" _self
  click G href "#is-the-cell-due" "Is the cell due" _self
  click X href "#a-struck-canary" "A struck canary" _self
  click H href "#a-429d-canary-is-no-verdict" "A 429'd canary is no verdict" _self
```

### GW-CATALOG-OR

*The openrouter rail's registry is read from the vendor.* The leg mirrors
[GW-CATALOG-GO](#gw-catalog-go): read on a schedule (⚖ `GATEWAY_OR_CATALOG_REFRESH_S`, 21600 s —
6 h, the Go catalog's interval; the first refresh at start — unless the stored snapshot is younger
than the interval, then at its `fetched_at` + 21600 s, the Go leg's rule), parsed strictly, the last
good snapshot kept on any failure and persisted in the store, shown on `/metrics` and on
`GET /catalog/openrouter`. What it reads:

- **The ranked set** — the vendor's weekly ranking, the MCP `list-daily-model-rankings` with
  `period: week`, one call per policy slice (`rails.openrouter.catalog.ranking_slices`: ⚖
  `programming`, a category, and `tool_calling`, a modality — the two slices the MCP gained by
  2026-10-19), the latest week's rows, the top N by tokens (⚖ `ranking_top_n` 30, the old proxy's
  `RANKINGS_TOP_N`). Rows are DATED permaslugs (`deepseek/deepseek-v4.1-flash-20260910`); the id is
  the stamp stripped (the old proxy's `_CAP_ID_RE`), so two stamps of one model are one candidate
  (⚖ their tokens summed — both are the model's traffic).
- **The benched set** — the MCP `list-benchmarks`, source `artificial-analysis`, keyed the same
  way; ⚖ a `:variant` id joins its family's row, as [GW-MODEL-TIERS](#gw-model-tiers)'s join does (`⚑ gap (2026-12-25, PR #5421 → work #5423)`: a `:variant` row in the benched answer is kept under its own key, not its family's, and no world input carries one).
  Both MCP calls ride the openrouter ACCOUNT key (`Authorization: Bearer <key>`) (`catalog.account_ref`, a labelled Secret — the
  old proxy's `ROUTER_ACCOUNT_REF`; the gateway's own namespace gains the one get-secrets Role,
  `argocd/resources/agent-gateway/rbac.yaml`) over the MCP's JSON-RPC (the rankings calls first, one per slice in the order `ranking_slices` lists them, then `list-benchmarks`; `initialize` before each `tools/call`, each answer parsed as it arrives — the first call that fails or cannot be read ends the refresh, no later call is sent; a real User-Agent, `agent-gateway/<version> (openrouter-catalog)` — Cloudflare 403s a bare client).
- **Candidates** = ranked ∩ benched. Per candidate, `GET <openrouter>/v1/models/<id>/endpoints`
  (public, unauthenticated), parsed by GW-RAIL-OPENROUTER's `parse_endpoints` into the
  [endpoint snapshot](../glossary.md#endpoint-snapshot) (`$defs.openrouter_snapshot`: the rows plus
  the model's ranking tokens and AA indices — what [#2743](https://github.com/teststuffstash/homelab/issues/2743)'s
  comparison needs on equal terms). ⚖ A candidate whose endpoints cannot be read is absent from
  this refresh (counted, never guessed); an account key that does not resolve is `fetch-failed` with no MCP call; an MCP source that
  fails is `fetch-failed`, one that
  answers a shape the leg cannot read is `parse-failed`; a fresh snapshot with no model, or fewer
  than half the last good one's, is `implausible` — the last good snapshot stands.
- **The whole benched set is kept** ⚖ (the runtime-tiers Goal, [#3305](https://github.com/teststuffstash/homelab/issues/3305)):
  the snapshot carries every benched row the answer holds — ranked or not, the candidates' or not —
  as `benchmarks`, per id its `intelligence`, `coding`, `agentic` and `coding_agent` (the feed's `intelligence_index`, `coding_index`, `agentic_index` and `coding_agent_index`) and its `coding_agent_name` (the feed's string of that name: the feed's own name for the harness the coding-agent index was measured in, kept as the feed spells it; it is not one of this gateway's [harness](../glossary.md#harness) ids, and no rule matches the two yet). An index the feed does not give stays `null`, never 0. A name the feed does not give stays `null`, never an empty string. Each of the two coding-agent keys is decided on its own: a feed row that lacks `coding_agent_index`, or carries one that is not a number, is kept with `coding_agent` `null`, and a feed row that lacks `coding_agent_name`, or carries one that is not a string, is kept with `coding_agent_name` `null`. The rows are keyed as the candidates are; `GET /catalog/openrouter` serves it. The
  candidate set (ranked ∩ benched) is unchanged by it. ⚖ On the existing view, not a view of its
  own (`GET /catalog/benchmarks` rejected): one snapshot, one refresh, one failure rule — the set
  rides the last good snapshot and survives a restart with it. It is the evidence the tier
  derivation of the next children reads for all rails (the `anthropic/…` and `openai/…` ids their
  candidates join).

  ⚖ The index is kept as `coding_agent`, the feed's name without `_index`, as the three indices beside it are named. The alternative, the feed's own `coding_agent_index`, was not taken: one set would then spell its indices two ways.

  ⚖ `coding_agent` and `coding_agent_name` are kept as evidence, and no rule reads them yet: the score axes of [GW-MODEL-TIERS](#gw-model-tiers) stay `intelligence`, `coding` and `agentic`, a model row's `aa` keeps its three indices, and no list moves. Two alternatives were not taken. Keeping the index without the name loses what the number means, because the feed scores a model inside one named harness. Keeping the feed's other indices as well (`engineering_index` and the rest) keeps numbers no design names.

  ⚖ A feed row without the two coding-agent keys is kept with both `null` and the refresh lands. The alternative, a parse failure, was not taken: the feed gained these keys between 2026-10-19 and the record of 2026-12-23 with no notice, and a feed that drops them again would otherwise hold the whole benched set at its last good answer. ⚖ A set stored before the keys existed (three indices per row) is served with both `null` until the next good refresh. The alternative, discarding the stored set at start, was not taken: the derivation would lose its evidence until the MCP next answers.

  ⚖ A `coding_agent_index` that is not a number, or a `coding_agent_name` that is not a string, is kept as `null` and the refresh lands, as a missing key is. Two alternatives were not taken. A parse failure would hold the whole benched set at its last good answer for a field no rule reads. Keeping the value as the feed gives it would serve a row the view's schema forbids.

  ⚖ The name is served on the credential-free view as the feed spells it. It is a column of the vendor's benchmark table, as the model ids of the same answer are, and the view already serves those ids as the keys of `benchmarks`. The alternative, the rule of [GW-WIRE-RECORD](wire.md#gw-wire-record) (a string of an `account` answer is kept as its length unless `keep_keys` names its key), was not taken: that rule covers a payload no parser has read, and this is one field the leg reads by name.

**The floors' verdict on the view** ⚖ (operator ruling 2026-10-21, homelab#2775 — a bug, not a
design question: the first canary admission of 2026-10-20 went to `deepseek-v4.1-flash@open-inference`,
quantization fp4, below the fp8 floor — `eligible` after its clean ride, never pinnable, because the
launcher walked candidate cells alphabetically with the floors unknown to it). Every endpoint row
carries **`pinnable`** — per harness the policy's `providers.tool_choice` names (never a code list),
the floors' verdict of [§Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto)
evaluated by the data plane's own predicate (`providers.eligible()`: quantization at or above the
floor, every tool-choice mode the harness uses, `uptime_last_1d` at or above the floor — a `null`
clears none — status 0; a provider's service tiers carry the representative's verdict) — and
**`floor`**, the reason per harness that fails (`{}` when every harness passes). The deployed
policy's floors decide, so the flag follows the policy, not the data; `selected` is always a cell
that is both `eligible` and pinnable for the canary harness — an eligible cell the floors reject is
passed over whatever its price.

The alert rules — `OpenRouterCatalogStale` (no good refresh for 24 h, or no snapshot) and
`OpenRouterCatalogParseFailed` — live in `argocd/resources/agent-gateway/prometheusrule.yaml`, with
their promtool fixture `openrouter-catalog.promtool-test`. ⚖ The per-process counter
`gateway_openrouter_catalog_refresh_total` restarts at 0 with the process, as any Prometheus
counter — `increase()` absorbs it; it gates nothing.

**World: [`policy-default` · `openrouter-catalog`](../worlds/README.md#the-openrouter-catalog-world)**:
the fake MCP answers the two slices and the AA benchmarks from the live MCP answers of 2026-10-19,
trimmed (13 ranked ids across the latest week, 8 benched, 8 candidates); the openrouter rail's fake
serves `/v1/models/<id>/endpoints` for `deepseek/deepseek-v4.1-flash` (**M**) and
`z-ai/glm-5.3-flash` (**G**) and 404 for the other six. T0 = the test clock. The account key is
the fixture Secret `agent-egress/router-account-key`. Legend, every table below: `mcp_answer` = what the
fake MCP answers (`ok`, `503`, `down` = a connect failure, `malformed` = a tool result that is not
JSON, `rankings-undated`, `benchmarks-empty`, `benchmarks-no-family`, `ranking-without-one` = the
ranking served without one benched id, `benchmarks-malformed` = a benchmarks answer whose `data` is not a list, `benchmarks-no-agent-keys` = the benchmarks answer with `coding_agent_index` and `coding_agent_name` removed from every row, the answer's shape of 2026-10-19, `benchmarks-no-agent-name` = the benchmarks answer with `coding_agent_name` removed from every row and `coding_agent_index` left as it is, `benchmarks-agent-keys-mistyped` = the benchmarks answer whose `xiaomi/mimo-v2.5` row carries `coding_agent_index` as the string `"37"` and `coding_agent_name` as the number 37); `endpoints` = the endpoints route's behaviour per
model (`ok`; `endpoints-503 for G` / `endpoints-503 for M and G`; `endpoints-null-uptime for G` = G's first endpoint's
`uptime_last_1d` null; `endpoints-null-uptime@<provider>/<quantization> for M` = M's endpoint on
that provider at that quantization, `uptime_last_1d` null); `last_good` = the models in the snapshot before the refresh (`none`, `2 (M, G)`);
`outcome?` = the refresh's outcome (`ok` = the snapshot landed; `fetch-failed`, `parse-failed`, `implausible` as the prose above says them);
`models?` = the snapshot's models after it; `cells?` = its candidate cells.

#### A refresh builds the snapshot

Legend: `candidates?` = ranked ∩ benched, with the slices' ranked ids and the benched rows;
`unreadable?` = candidates whose endpoints could not be read; `uptime_null?` = endpoint rows in the
snapshot whose `uptime_1d` is null; G's fixture = seven endpoints, one per provider (open-inference fp4, reka unknown, near-ai fp8, inceptron fp8, atlas-cloud fp8, z-ai fp8, morph fp8), every `uptime_last_1d` a number; M's fixture = ten endpoints on eight providers (DeepInfra serves three — `deepinfra/fp8`, `deepinfra/fp8/flex`, `deepinfra/fp8/priority` — as one provider cell), so M has 8 cells and the snapshot 15.

| description | mcp_answer | endpoints | outcome? | models? | candidates? | unreadable? | cells? | uptime_null? |
|---|---|---|---|---|---|---|---|---|
| a first refresh: ranked ∩ benched, then the endpoints per candidate | ok | ok | ok | M, G | 8 (13 ranked, 8 benched) | 6 | 15 (M 8 providers + G 7 providers) | 0 |
| a candidate whose endpoints read fails is absent; the refresh still lands ⚖ | ok | endpoints-503 for G | ok | M | 8 (13 ranked, 8 benched) | 7 | 8 | 0 |
| an endpoint without an uptime figure does not fail its model's parse ⚖ | ok | endpoints-null-uptime for G | ok | M, G | 8 (13 ranked, 8 benched) | 6 | 15 (M 8 providers + G 7 providers) | 1 |

#### A dated permaslug joins its id

Legend: `rankings` = the stamps of M the latest week's rows carry (their `total_tokens`, programming · tool_calling: M-20260910 8550881819200 · 32832415061947; M-20261017 1354041462400 · 3723484472816); `programming_tokens?` /
`tool_calling_tokens?` = M's `ranking` tokens per slice in the snapshot.

| description | rankings | models? | programming_tokens? | tool_calling_tokens? |
|---|---|---|---|---|
| a dated permaslug joins its id: two stamps of one model are one candidate ⚖ | M-20260910 and M-20261017, both slices | M, G | 9904923281600 (M-20260910 8550881819200 + M-20261017 1354041462400) | 36555899534763 (M-20260910 32832415061947 + M-20261017 3723484472816) |

#### A `:free` id joins its family's AA row

Legend: `rankings` = the ranking row the case carries: **the `:free` row** is
`nvidia/nemotron-3-ultra-550b-a55b-20260604:free` in the latest week's `programming` slice (its
stamp stripped, `:free` kept: it is a candidate under that id when its family benches); `benchmarks`
= the AA answer (`ok`: the fixture, with the family's row; `benchmarks-no-family`: the fixture
without it). `candidates?` = as in §A. `free_read?` = whether the refresh asked the rail for the
`:free` id's endpoints (`requested`: the id is a candidate; `absent`: it is not). The rail answers
404 for the `:free` id's endpoints in this world, so the id holds no snapshot row and the view
carries none of the family row's indices.

| description | rankings | benchmarks | candidates? | free_read? |
|---|---|---|---|---|
| a `:free` id joins its family's AA row and is a candidate under its own id ⚖ | the `:free` row in programming | ok | 8 (13 ranked, 8 benched) | requested |
| a `:free` id whose family AA does not bench is no candidate | the `:free` row in programming | benchmarks-no-family | 7 (13 ranked, 7 benched) | absent |

#### The `other` bucket is never ranked

Legend: **the `other` row** is the rankings' `other` permaslug in both slices' latest week.
`candidates?` = as in §A (`other` is not one of the 13 ranked).
`benchmarks` = the AA answer, as in the table above (`ok`: the fixture). `other_read?` = whether the refresh asked the rail for an `other` id's endpoints (`requested` / `absent`, as `free_read?` above).

| description | rankings | benchmarks | candidates? | other_read? |
|---|---|---|---|---|
| the `other` bucket is never ranked and never a candidate ⚖ | the `other` row in both slices | ok | 8 (13 ranked, 8 benched) | absent |

#### The benched set is kept whole

Legend: `candidates?` = as in §A; `benchmarks?` = the view's `benchmarks` object. The unranked id is
`xiaomi/mimo-v2.5` (its fixture row: `intelligence` 21.8, `coding` 56.8, `agentic` 15.8, `coding_agent` 37, `coding_agent_name` `Fixture Agent`), which `ranking-without-one` leaves out of both slices (it has no endpoint
fixture, so no model row changes). The null row is a recorded one: `deepseek/deepseek-v4.1-flash`
carries `intelligence` 24.7 and `coding` and `agentic` as null in the fixture; its `coding_agent` and `coding_agent_name` are null too, and those two are the world's synthetic values, not recorded ones. Under `benchmarks-no-agent-keys` no row of the answer has the two coding-agent keys, and under `benchmarks-no-agent-name` no row of the answer has `coding_agent_name`. The `ok` answer's ids are all dated, e.g. `xiaomi/mimo-v2.5-20260422`, served under the key `xiaomi/mimo-v2.5`; the answer holds no `:variant` row.

| description | mcp_answer | candidates? | benchmarks? |
|---|---|---|---|
| every benched row is kept, ranked or not ⚖ | ranking-without-one | 7 (12 ranked, 8 benched) | 8 ids, the unranked one among them |
| a benched row outside the ranking is served with its indices and its harness name ⚖ | ranking-without-one | 7 (12 ranked, 8 benched) | `xiaomi/mimo-v2.5`: `intelligence` 21.8, `coding` 56.8, `agentic` 15.8, `coding_agent` 37, `coding_agent_name` `Fixture Agent` |
| an index or a name the feed does not give stays null, never 0 ⚖ | ok | 8 (13 ranked, 8 benched) | `deepseek/deepseek-v4.1-flash`: `intelligence` 24.7, `coding` null, `agentic` null, `coding_agent` null, `coding_agent_name` null |
| a row is keyed as the candidates are — the stamp stripped ⚖ | ok | 8 (13 ranked, 8 benched) | no dated permaslug among the keys |
| a feed row without the coding-agent keys is kept with both null ⚖ | benchmarks-no-agent-keys | 8 (13 ranked, 8 benched) | `xiaomi/mimo-v2.5`: `intelligence` 21.8, `coding` 56.8, `agentic` 15.8, `coding_agent` null, `coding_agent_name` null |
| a feed row with the index and without the name keeps the index, the name null ⚖ | benchmarks-no-agent-name | 8 (13 ranked, 8 benched) | `xiaomi/mimo-v2.5`: `intelligence` 21.8, `coding` 56.8, `agentic` 15.8, `coding_agent` 37, `coding_agent_name` null |
| a coding-agent key of the wrong type is kept as null and the refresh lands ⚖ | benchmarks-agent-keys-mistyped | 8 (13 ranked, 8 benched) | `xiaomi/mimo-v2.5`: `intelligence` 21.8, `coding` 56.8, `agentic` 15.8, `coding_agent` null, `coding_agent_name` null |

#### A failed read keeps the last good benched set

Legend: `last_good` here = `fetched T0, 8 ids`: one good refresh at T0 (`mcp_answer` `ok`) whose snapshot's `benchmarks` holds the fixture's 8 benched ids; `benchmarks?` as in the table above (`the 8 ids of T0` = those same ids, unchanged).

| description | last_good | mcp_answer | outcome? | benchmarks? |
|---|---|---|---|---|
| an MCP error keeps the last good set | fetched T0, 8 ids | 503 | fetch-failed | the 8 ids of T0 |
| a benchmarks answer the leg cannot read is a parse failure, the set stands | fetched T0, 8 ids | benchmarks-malformed | parse-failed | the 8 ids of T0 |

#### The benched set is kept across a restart

Legend: `last_good` as in the table above; `mcp_answer` `none (restart at T0 + 3600 s)` = gateway #2 starts on the same store at T0 + 3600 s and the view is read before any refresh, so the MCP is not asked. `last_good` `stored before the coding-agent keys, 8 ids` = the T0 snapshot with each `benchmarks` row holding `intelligence`, `coding` and `agentic` only. `the 8 ids of T0, each with coding_agent null and coding_agent_name null` = the same ids, their three indices unchanged, and the two keys served as null.

| description | last_good | mcp_answer | benchmarks? |
|---|---|---|---|
| the set survives a restart | fetched T0, 8 ids | none (restart at T0 + 3600 s) | the 8 ids of T0 |
| a set stored with three indices per row is served with the two keys null ⚖ | stored before the coding-agent keys, 8 ids | none (restart at T0 + 3600 s) | the 8 ids of T0, each with coding_agent null and coding_agent_name null |

#### A failed read keeps the last good (OpenRouter)

Legend: `account_key` = the labelled Secret `catalog.account_ref` names is `present` / `absent`;
`mcp_calls?` = the MCP requests that reached the MCP during the refresh (`down` = the connection
fails before any request reaches it, so none is counted).

| description | last_good | mcp_answer | endpoints | account_key | outcome? | models? | mcp_calls? |
|---|---|---|---|---|---|---|---|
| the MCP answers an error: fetch-failed, the last good kept | 2 (M, G) | 503 | ok | present | fetch-failed | 2 | 1 (the first initialize, which ends the refresh) |
| the MCP is unreachable: fetch-failed | 2 (M, G) | down | ok | present | fetch-failed | 2 | 0 |
| a tool result that is not JSON is a parse failure ⚖ | 2 (M, G) | malformed | ok | present | parse-failed | 2 | 2 (initialize + the first tools/call, whose result ends the refresh) |
| rankings without dates are a parse failure | 2 (M, G) | rankings-undated | ok | present | parse-failed | 2 | 2 (initialize + the first list-daily-model-rankings, parsed as it arrives) |
| every endpoints read failing keeps the last good | 2 (M, G) | ok | endpoints-503 for M and G | present | implausible | 2 | 6 (3 × initialize + tools/call: two rankings slices, one benchmarks) |
| no benched candidate: implausible, nothing taken ⚖ | none | benchmarks-empty | ok | present | implausible | 0 | 6 (3 × initialize + tools/call: two rankings slices, one benchmarks) |
| no account key: fetch-failed, no MCP call | none | ok | ok | absent | fetch-failed | 0 | 0 |

#### What a fetch sends (OpenRouter)

Legend: `calls?` = the MCP requests in order (`initialize` before each tool call);
`ranking_arguments?` = the two `list-daily-model-rankings` requests' arguments.

| description | mcp_answer | calls? | authorization? | user_agent? | ranking_arguments? |
|---|---|---|---|---|---|
| the MCP calls carry the account key and a client identity ⚖ | ok | initialize, list-daily-model-rankings, initialize, list-daily-model-rankings, initialize, list-benchmarks | `Bearer <the account key>` | `agent-gateway/<version> (openrouter-catalog)` | period week · category programming; period week · modality tool_calling |

#### Kept across a restart (OpenRouter)

A good refresh at T0 on gateway #1; gateway #2 starts on the same DB at `restart_at`. Legend:
`age_s?` / `models?` / `cells?` = the view on #2 before any refresh; `startup_delay?` = the seconds
#2's loop waits before its first refresh; `retry_after_s?` = a canary on a cell the snapshot lacks
defers `not-in-catalog` with this `retry_after_s` on #2 ([sessions.md §Not in the catalog](sessions.md#not-in-the-catalog)'s rule: the next scheduled
refresh — #1's recorded attempt at T0 + 21600, the store keeping the [leader](health.md#gw-leader)'s attempt — or
`defer_retry_s` (60) when none is scheduled or the scheduled one is already due).

| description | restart_at | age_s? | models? | cells? | startup_delay? | retry_after_s? |
|---|---|---|---|---|---|---|
| a PVC store keeps the snapshot and the cells across a restart | T0 + 600 s | 600 | 2 | 15 (M 8 providers + G 7 providers) | 21000 | 21000 |
| a restart inside the interval refreshes nothing at start ⚖ | T0 + 3600 s | 3600 | 2 | 15 (M 8 providers + G 7 providers) | 18000 | 18000 |
| a restart after the interval refreshes at start ⚖ | T0 + 21600 s | 21600 | 2 | 15 (M 8 providers + G 7 providers) | 0 | 60 |

#### What /metrics says about the OpenRouter catalog

Legend: `refreshes` = the refreshes before the read, in order, each run at T0; `read_at` = when `/metrics` is read;
`series` = the series sampled (two, `/`-separated, give two values); `gateway_openrouter_catalog_age_seconds` = seconds since the last good refresh; `_models` = the last good snapshot's model count; `_refresh_total{outcome}` = refreshes by outcome; `_last_outcome{outcome}` = 1 for the last refresh's outcome, 0 for every other.

| description | refreshes | read_at | series | value? |
|---|---|---|---|---|
| age is seconds since the last good refresh | ok | T0 + 600 s | gateway_openrouter_catalog_age_seconds | 600 |
| the model count of the last good snapshot | ok | T0 | gateway_openrouter_catalog_models | 2 |
| every refresh is counted by outcome | ok, then mcp 503 | T0 | gateway_openrouter_catalog_refresh_total{outcome="ok"} / gateway_openrouter_catalog_refresh_total{outcome="fetch-failed"} | 1 / 1 |
| the last outcome is 1, the others 0 | ok, then mcp 503 | T0 | gateway_openrouter_catalog_last_outcome{outcome="fetch-failed"} / gateway_openrouter_catalog_last_outcome{outcome="ok"} | 1 / 0 |

#### The view's shape (OpenRouter)

The view carries exactly the keys `catalog.schema.json` requires of `openrouter_output`: its own, each model row's, each endpoint row's, each `benchmarks` row's and `canary`'s `required` sets, no key more and none fewer.

Legend: `shape?` = `exactly the schema's required keys` when the view's keys (`benchmarks` among
them), each model row's, each endpoint row's, each benchmarks row's and `canary`'s equal the `required` sets of `openrouter_output`; else the
difference.

| description | mcp_answer | shape? |
|---|---|---|
| the view's shape is the schema's | ok | exactly the schema's required keys |

#### The floors' verdict on the view

The policy's `providers.tool_choice` names three harnesses (`opencode` / `goose`: `auto`; `claude`:
`auto`, `required`, `function`), its floors are fp8 and uptime 95 (the `policy-default` world);
M's rows as [§Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto) lists
them. Legend: `cell` = M's cell by provider (`M@morph`: fp8, uptime 99.5, tool_choice `auto` only;
`M@open-inference`: fp4; `M@deepinfra`: fp8, with its `/flex` (uptime 84.5) and `/priority` service
tiers; `M@inference-net`: fp8); `quantization_floor` = the policy's `providers.quantization_floor`
(`fp4` = a second gateway on the same DB under the fixture with that floor); `pinnable?` = the view
row's `pinnable` as `opencode / goose / claude`; `floor?` = its `floor` map (`none` = `{}`; `all
three:` when the three harnesses share the reason); `rows?` = the view rows of that provider.

| description | cell | endpoints | quantization_floor | pinnable? | floor? | rows? |
|---|---|---|---|---|---|---|
| the view says which cells selection could pin: a cell without required/function is pinnable for opencode and goose, not claude ⚖ | M@morph | ok | fp8 | true / true / false | claude: no tool_choice required,function | 1 |
| the 2026-10-20 cell: fp4 is pinnable for no harness | M@open-inference | ok | fp8 | false / false / false | all three: quantization fp4 < fp8 | 1 |
| a cell clearing every floor is pinnable everywhere; its service tiers carry the representative's verdict ⚖ | M@deepinfra | ok | fp8 | true / true / true | none | 3 |
| a null uptime clears no floor on any harness ⚖ | M@inference-net | endpoints-null-uptime@inference-net/fp8 for M | fp8 | false / false / false | all three: uptime_1d unknown | 1 |
| the flag follows the policy, not the data ⚖ | M@open-inference | ok | fp4 | true / true / true | none | 1 |

#### Selected is a pinnable cell

Legend: `canaried` = the cells a clean canary made `eligible`; `selected?` / `order?` = M's
`selected` and `order` on the view (`order` = the cells that are both `eligible` and pinnable for the canary harness, in selection's order; `selected` is its first); `open_inference?` / `deepinfra?` = that cell's `state` and
`pinnable.opencode`.

| description | canaried | selected? | order? | open_inference? | deepinfra? |
|---|---|---|---|---|---|
| selected is always a pinnable cell: the cheaper eligible fp4 cell is passed over ⚖ | M@open-inference (out $0.08/M) and M@deepinfra (out $0.42/M) | deepinfra | deepinfra | eligible, pinnable false | eligible, pinnable true |

#### Named gaps — the registry

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a `:variant` benched row | a `:variant` row in the `list-benchmarks` answer | kept under its own key | a `:variant` row in the benched answer is kept under its own key, not its family's, and no world input carries one ([#5423](https://github.com/teststuffstash/homelab/issues/5423)) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-OR.md"

</details>

<a id="the-entry-canary"></a>

### GW-CATALOG-OR-CANARY

*A provider enters the order only after a clean canary through our stack.* Split from
[GW-CATALOG-OR](#gw-catalog-or) (the registry) 2026-11-06 ⚖. A `(model, provider)`
[cell](../glossary.md#cell) new to the snapshot — or back from exclusion — is **`candidate`**, not
`eligible`: [selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto) pins only
`eligible` cells, and ⚖ a model none of whose cells has passed rides **unpinned** (the vendor's own
routing, exactly as before this leg — never refused for lack of a canary). A cell becomes
`eligible` when ONE [canary](../glossary.md#canary) ride completes a tool-call loop through the
gateway on exactly that cell: a session admitted by `POST /sessions` with **`canary: {model,
provider}`** (the policy's `canary.role` — `prober` — on rail openrouter; a `canary` body from any other role is a `400 malformed-body`, the harness the cell
serves — `canary.harness`, `opencode` — unless the body names another the rail speaks), pinned to
that provider with fallbacks off and **no failover**, whose outcome is the verdict: `clean` →
`eligible`; any strike (the consumer's class, or the gateway's own transport class) → `excluded`
with the class, a `candidate` again after `canary.cooldown_s` (⚖ 86400 s). A canary session is a
session like any other (a token, an env, the outcome endpoint), so its rides are metered by the
gateway; its model is the catalog's, not the policy's (⚖
[GW-MODEL-RESOLVE](anthropic-messages.md#gw-model-resolve)'s entry-canary exception, which the codex rail's canary shares: the catalog is the
entry gate the policy's lists are derived from). A `canary` body from any role but
the policy's is a 400 `malformed-body` — the admission's own check, before any of the cell's. The
checks, in order: the cell is in the snapshot
(a defer `not-in-catalog`, `retry_after_s` = the next refresh), it is a candidate (`canary-not-due` —
already eligible, or excluded inside its cooldown: `retry_after_s` = the cooldown's end, and for an
already-eligible cell, which has no cooldown, the seconds to the next catalog refresh — 21600 at T0, the refresh interval), the
budget, then the rail's slot count and credential as any admission.

**Who rides the canaries** is the jail's `gateway/scripts/canary-entrants.sh`: it reads the view,
launches one prober ride per candidate cell through `agents/agent-session.sh`'s
`AGENT_GATEWAY_CANARY` knob (the ride names no model: the launcher's preflight refuses `--model`
under `AGENT_GATEWAY=sessions`, and the pod's provider + model are the admission's
`OPENCODE_CONFIG_CONTENT`), and walks only the candidate cells that are **pinnable for its ride's
harness** (`opencode`, the script's own `HARNESS`), **cheapest first** — the endpoint's output price,
then its input price, then the model id — naming the cells it skipped, each with its `floor`, in
its banner, so `--dry-run < /dev/null` shows the whole decision without a ride. It superseded
FU-161's model scout, whose canary leg and digest both retired on 2026-11-01.

⚖ **A 429'd canary is no verdict** (operator ruling 2026-10-22, homelab#2775: *exponential backoff
for providers — skip and move on, eventual consistency*). The 2026-10-20 window's 429s were the
PINNED provider throttling OpenRouter's **shared** upstream account (`error.metadata.limit_source:
upstream_provider_shared_pool` — the key was fine, the same cell served 200s minutes earlier and
again a day later), which a regular ride never sees (request-level failover) and a pinned canary
with fallbacks off cannot avoid; the catalog's `uptime_1d` reads 100 % through it. So a 429 on the
canary ride's cell judges nothing: the cell stays **`candidate`**, the ride **consumes no
admission** (the per-refresh count skips a canary session whose 429 was the last word — one with no
`clean` outcome after it), and the cell gets a persisted **re-try horizon** — `retry_at` = now +
`canary.backoff_s` on the first 429'd canary, the step **doubling per consecutive one** up to
`canary.backoff_max_s` (⚖ policy knobs; prod 3600 s → 86400 s: the budget's own retry unit up to
the catalog's stale horizon); the 429 body's `limit_source` rides onto the cell so a key-level 429
stays telling. Inside the horizon a canary on the cell defers **`canary-not-due`** (`retry_after_s`
= the horizon's end) and the launcher skips it, naming it in a `== throttled` banner section; at
the horizon it is due again — judged whenever the provider serves our traffic, never escalated.
Any verdict (a clean ride, a strike) resets the horizon and the step and clears the cell's `limit_source`; a strike reported on a ride
that saw a 429 on its cell is the task's strike as ever but **not** the cell's verdict — the 429 is
the likelier cause. The capacity half's own 30/60 s cell cooldown
([sessions.md §Capacity](sessions.md#gw-sessions-capacity)) is untouched by this:
that is selection's signal, this is the entry gate's. `gateway_canary_rides_total{outcome}` counts each canary ride by what it judged: `eligible` (clean), `excluded` (a strike), `no-verdict` (a 429'd ride, counted even when the same session later finishes clean).

**The budget cap** ⚖ — policy knobs, never code constants (`rails.openrouter.canary`):
**`max_per_refresh`** canary admissions between two catalog refreshes (3), and **`usd_per_day`** of canary spend metered over the trailing 86400 s, a ride metered exactly 86400 s earlier being outside it (1.0 — the gateway's own token accounting on canary sessions, priced at the
cell's endpoint rates: uncached input and cache reads at `in`, output at `out`, ⚖ an upper bound).
Over either → the canary defers **`canary-budget`** (`retry_after_s` = the next refresh or the hour,
whichever first ⚖) and entrants stay `candidate`; `gateway_canary_budget_exhausted` reads 1 while
the cap holds and candidates wait — `GatewayCanaryBudgetExhausted` fires on it
(`argocd/resources/agent-gateway/prometheusrule.yaml`, promtool fixture
`openrouter-catalog.promtool-test`). A failed canary excludes exactly its cell, never the model. The
window is the STORE's: its start is the persisted `refreshed_at` the refresh writes,
`admitted_this_refresh` is the canary sessions since it, the spend the sessions' metered usage —
nothing of the cap is in memory, so a restart inside the interval (which refreshes nothing at
start) keeps the count and the defer; only a refresh opens the next window. ⚖ The per-process
counters (`gateway_canary_rides_total`, `gateway_canary_admissions_total`) restart at 0 with the
process, as any Prometheus counter — `increase()` absorbs it; they gate nothing.

**World: [`policy-default` · `openrouter-catalog`](../worlds/README.md#the-openrouter-catalog-world)**
as above, after one good refresh at T0 (M and G, 15 candidate cells); the policy's canary block:
`max_per_refresh` 3, `usd_per_day` 1.0, `cooldown_s` 86400, `backoff_s` 3600, `backoff_max_s`
14400. Legend, every table below: a *canary* = `POST /sessions {role: prober, canary: {M,
<provider>}}`; a *429'd canary* = a canary whose ride deepinfra answered `upstream-429-shared-pool` (a 429 whose body's `error.metadata.limit_source` is `upstream_provider_shared_pool`)
and whose consumer reported no outcome; a *struck canary* = one whose ride answered 500
(`provider-5xx`), no outcome; a *clean canary* = one whose ride answered 200 and whose consumer
reported `clean`; `decision?` / `reason?` / `retry_after_s?` = the admission answer (`none` in any `?` cell of the tables below = absent / null: no `provider` block, no `canary_provider`, no `retry_at`, no `limit_source`, no strike, an empty banner section; a pin, a canary's or selection's, is `order <slug>, allow_fallbacks false`); times are `T0 + N s`; a canary is asked at T0 unless a row's `at` says otherwise.

#### What a session's ride pins

Legend: `session` = the session whose ride pins — a canary, or a worker whose `POST /sessions`
body names `rail` and `tier` (the world's worker order walks opencode first; the body's `rail`
is what puts the session on openrouter, whose heavy model is M); `cell_before` = (M, deepinfra)'s state
when it is admitted; `pin?` = the `provider` block of the body the upstream received;
`canary_provider?` = the session row's `canary_provider`; a pin, the canary's or selection's, is `provider: {order: [<the one slug>], allow_fallbacks: false}`; selection pins the eligible cell, here the only one.

| description | session | cell_before | pin? | canary_provider? |
|---|---|---|---|---|
| a new cell is a candidate: selection does not pin it ⚖ | worker, rail openrouter, tier heavy (M) | candidate | none | none |
| a canary session is admitted on a candidate cell, pinned to it ⚖ | prober, canary {M, deepinfra} | candidate | order deepinfra, allow_fallbacks false | deepinfra |
| a clean canary makes the cell eligible: selection pins it | worker, rail openrouter, tier heavy (M) | eligible (a clean canary) | order deepinfra, allow_fallbacks false | none |

#### Admitting a canary

| description | role | canary | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|
| the canary role is the policy's ⚖ | worker | {M, deepinfra} | 400 | malformed-body | none |
| a canary on a cell the snapshot lacks | prober | {M, fireworks} | defer | not-in-catalog | 21600 |
| a canary names a model the snapshot lacks | prober | {moonshotai/kimi-k3, deepinfra} | defer | not-in-catalog | 21600 |

#### Is the cell due

Legend: `cell_before` = (M, deepinfra)'s state and how it got there; `at` = when the canary is
admitted.

| description | cell_before | at | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|
| a canary on an eligible cell is not due ⚖ | eligible (a clean canary at T0) | T0 | defer | canary-not-due | 21600 |
| a canary on an excluded cell inside its cooldown is not due | excluded (a struck canary at T0) | T0 + 3600 s | defer | canary-not-due | 82800 |
| an excluded cell is a candidate again after the cooldown ⚖ | excluded (a struck canary at T0) | T0 + 86400 s | dispatch | none | none |
| a backed-off cell is not due until its horizon ⚖ | backed off (a 429'd canary at T0) | T0 | defer | canary-not-due | 3600 |
| at the horizon the cell is due again | backed off (a 429'd canary at T0) | T0 + 3600 s | dispatch | none | none |

#### A struck canary

Legend: `ride` = what the canary's pinned provider answers; `status?` = the ride's status at the
gateway; `upstream_pins?` = the providers the upstream calls pinned, in order; `state?` / `class?`
/ `cooldown_until?` = (M, deepinfra)'s row after; `other_cell?` = (M, atlas-cloud)'s state.

| description | ride | status? | upstream_pins? | state? | class? | cooldown_until? | other_cell? |
|---|---|---|---|---|---|---|---|
| a struck canary never fails over and excludes exactly its cell ⚖ | deepinfra answers 500 | 500 | deepinfra | excluded | provider-5xx | T0 + 86400 s | candidate |

#### A 429'd canary is no verdict

Legend: `rides` = the canary rides on (M, deepinfra), in order; `state?` / `retry_at?` /
`limit_source?` = the cell's row after (the view's row reads the same); `backoff_s?` = the cell's
`backoff_s` after each 429'd ride, then after any verdict (`none` = cleared); `counted?` =
`gateway_canary_rides_total{outcome}`: `eligible` per clean canary, `excluded` per struck one, `no-verdict` per 429'd ride, counted even when the same session later finishes clean; `strike?` = the last outcome answer's `strike` as `<class>, scope <scope>` (`harness-gave-up` is cell-scoped, [GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome));
`admitted?` = the view's `canary.admitted_this_refresh`.

| description | rides | state? | retry_at? | backoff_s? | limit_source? | counted? | strike? | admitted? |
|---|---|---|---|---|---|---|---|---|
| a 429'd canary is no verdict: the cell backs off ⚖ | a 429'd canary at T0 | candidate | T0 + 3600 s | 3600 | upstream_provider_shared_pool | no-verdict 1 | none | 0 |
| a cell back from exclusion backs off the same way | a struck canary at T0; a 429'd canary at T0 + 86400 s; no refresh between | candidate | T0 + 90000 s | 3600 | upstream_provider_shared_pool | no-verdict 1, excluded 1 | none | 1 |
| a consecutive 429'd canary doubles the horizon; the policy caps it ⚖ | four 429'd canaries, each at the previous horizon | candidate | T0 + 39600 s | 3600, 7200, 14400, 14400 | upstream_provider_shared_pool | no-verdict 4 | none | 0 |
| a verdict resets the backoff ⚖ | a 429'd canary at T0, a second at its horizon (T0 + 3600 s), then a clean canary at the second one's horizon (T0 + 10800 s) | eligible | none | 3600, 7200, none | none | no-verdict 2, eligible 1 | none | 1 |
| a strike on a ride that saw a 429 is not the cell's verdict ⚖ | a 429'd canary at T0, then its consumer reports harness-gave-up | candidate | T0 + 3600 s | 3600 | upstream_provider_shared_pool | no-verdict 1 | harness-gave-up, scope cell | 0 |
| a clean finish after a 429 on the same ride: the cell enters | a 429'd canary at T0; the same session then 200, outcome clean | eligible | none | 3600, none | none | no-verdict 1, eligible 1 | none | 1 |

#### The budget cap

Legend: `canaries_before` = the canaries admitted this refresh before the next one, which is on a candidate cell none of them rode (`2` =
deepinfra, atlas-cloud; `3` = + morph; `3, the first 429'd` = deepinfra's ride 429'd with no
outcome, the other two clean); `then` = what happens before it (`—` = nothing: no refresh and no roll; `a pod roll +N s` = a new gateway on the same DB at T0 + N s); `admitted?` = `canary.admitted_this_refresh` after it; `exhausted?` =
`gateway_canary_budget_exhausted` after it (1 once the cap is reached — the next entrant waits).

| description | canaries_before | then | decision? | reason? | retry_after_s? | admitted? | exhausted? |
|---|---|---|---|---|---|---|---|
| under budget: N entrants are canaried | 2 | — | dispatch | none | none | 3 | 1 |
| at the cap the N+1th waits ⚖ | 3 | — | defer | canary-budget | 3600 | 3 | 1 |
| a refresh opens the next N ⚖ | 3 | a refresh | dispatch | none | none | 1 | 0 |
| a 429'd canary consumes no admission ⚖ | 3, the first 429'd | — | dispatch | none | none | 3 | 1 |
| a pod roll inside the window keeps the count ⚖ | 3 | a pod roll +3600 s | defer | canary-budget | 3600 | 3 | 1 |
| a pod roll after the interval refreshes and opens the next N | 3 | a pod roll +21600 s, its refresh at start | dispatch | none | none | 1 | 0 |

#### The spend cap

One canary ride on (M, deepinfra) with the claude harness, metered `usage` at deepinfra's 0.14 /
0.42 $/M; then a canary on (M, atlas-cloud) at `at`. Legend: `spend_usd?` =
`gateway_canary_spend_usd` (= the view's `canary.spend_usd_1d`).

`usd_per_day` sums the canary sessions' metered spend over the trailing 86400 s — not since the refresh; a ride at T0 is outside the window at T0 + 86400 s.

| description | usage | at | decision? | reason? | retry_after_s? | spend_usd? | exhausted? |
|---|---|---|---|---|---|---|---|
| the day's spend at the cap defers ⚖ | in 5M, out 1M | T0 | defer | canary-budget | 3600 | 1.12 | 1 |
| the day rolls over | in 5M, out 1M | T0 + 86400 s | dispatch | none | none | 0 | 0 |
| spend is metered at the cell's endpoint price ⚖ | in 1M, out 1M | T0 | dispatch | none | none | 0.56 | 0 |

#### Cells and verdicts are counted

Legend: `gateway_openrouter_cells{state}` = the snapshot's cells in that state (15 after the world's refresh); `gateway_canary_rides_total{outcome}` as §A 429'd canary is no verdict.

| description | rides | series | value? |
|---|---|---|---|
| cells are counted by state | a clean canary on (M, deepinfra), a struck one on (M, atlas-cloud) | gateway_openrouter_cells{state="candidate"} / gateway_openrouter_cells{state="eligible"} / gateway_openrouter_cells{state="excluded"} | 13 / 1 / 1 |
| canary verdicts are counted | a clean canary on (M, deepinfra), a struck one on (M, atlas-cloud) | gateway_canary_rides_total{outcome="eligible"} / gateway_canary_rides_total{outcome="excluded"} | 1 / 1 |

#### The launcher

`scripts/canary-entrants.sh --dry-run < /dev/null`, a fake HTTP server handing it the view (the
script needs only `bash`, `curl`, `jq` and a gateway URL; `--dry-run` rides nothing). Legend:
`view` = the view it is handed; `g_cells` = G's endpoints in it; `floors` = the view's pinning floors; `the same` at the start of a cell = that cell of the row above (`the same` alone = the whole cell, as in `g_cells` and `floors`; `the same six` in `skipped?` = its six skipped cells, each with its floor; `the same view after …` in `view` = its view after the event the cell names); `walk?` = the `== canary n/N: <cell>` lines in order (cheapest first
by output price, then input price, then model id; `$/M out` in parentheses here only); `skipped?` =
the `== skipped` banner section, each cell with its floor (the view's floors here: quantization `fp8`, `uptime_1d` 95; an unknown quantization clears none); `throttled?` = the `== throttled` section; the first row's view, a cell at a time — the view's 15 candidate cells (out · in $/M, the floor if any): M@open-inference 0.08·0.028 fp4; M@deepinfra 0.42·0.14; M@atlas-cloud 0.54·0.135; M@morph 0.60·0.035; M@alibaba 0.66·0.165 quantization unknown; M@inference-net 0.715·0.103; M@baidu 1.20·0.30; M@parasail 1.20·0.30 uptime 77.4359; G@open-inference 0.16·0.048 fp4; G@reka 1.6·0.06 quantization unknown; G@near-ai 0.50·0.08; G@inceptron 0.69·0.10; G@atlas-cloud 0.50·0.15 uptime 77.8199; G@z-ai 0.50·0.15; G@morph 0.65·0.161; 9 of the 15 pinnable for opencode.

| description | view | g_cells | floors | walk? | skipped? | throttled? |
|---|---|---|---|---|---|---|
| the launcher walks pinnable candidate cells cheapest-first; the skipped cells and their floor are in the banner ⚖ | after a refresh: 15 candidate cells — M's eight (the openrouter-endpoints world's, parasail's uptime_1d 77.4359) and G = z-ai/glm-5.3-flash's seven (the `g_cells` column) — 9 pinnable for opencode | quantization · uptime_1d · in / out $/M, each supporting tool_choice auto: open-inference fp4 · 100 · 0.048 / 0.16; reka unknown · 100 · 0.06 / 1.6; near-ai fp8 · 99.5139 · 0.08 / 0.50; inceptron fp8 · 99.4441 · 0.10 / 0.69; atlas-cloud fp8 · 77.8199 · 0.15 / 0.50; z-ai fp8 · 99.8611 · 0.15 / 0.50; morph fp8 · 99.7917 · 0.161 / 0.65 | quantization ≥ fp8, uptime_1d ≥ 95, opencode's tool_choice auto | M@deepinfra, G@near-ai, G@z-ai, M@atlas-cloud, M@morph, G@morph, G@inceptron, M@inference-net, M@baidu | M@alibaba (quantization unknown), M@open-inference (quantization fp4 < fp8), M@parasail (uptime_1d 77.4359 < 95), G@atlas-cloud (uptime_1d 77.8199 < 95), G@open-inference (quantization fp4 < fp8), G@reka (quantization unknown) | none |
| the launcher skips a backed-off cell and names it in `== throttled` | the same view after a 429'd canary on M@deepinfra (retry_at T0 + 3600 s, T0 = 2027-01-15T08:00:00Z, the test's fixed clock, ahead of the wall clock) | the same | the same | G@near-ai, G@z-ai, M@atlas-cloud, M@morph, G@morph, G@inceptron, M@inference-net, M@baidu | the same six | M@deepinfra (upstream_provider_shared_pool; candidate again at 2027-01-15T09:00:00Z, backoff 3600 s) |

#### Named gaps — the entry canary

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: no in-cluster canary trigger | a refresh lands N candidate cells | they wait for the jail's `canary-entrants.sh` | the on-demand launcher is a jail verb; a cluster-side trigger (a CronWorkflow reading the view) is unbuilt |
| ⚑ gap: the Go rail's canary | a new Go model in the Go catalog | no entry gate on the opencode rail | [#2743](https://github.com/teststuffstash/homelab/issues/2743): the same canary is the yardstick on both rails |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CATALOG-OR-CANARY.md"

</details>

## The tier evidence — the derivation and the rail choice (`GW-MODEL-TIERS`, `GW-RAIL-CHOICE`)

The third leg: the tier lists the admission walks are the output of a derivation the gateway runs
over the benchmark evidence in its own store, ordered by cost per clean ride; and when a tier names one model on two rails, the
admission chooses the rail by the same unit.

```mermaid
flowchart LR
  AA["AA rows\n(the OpenRouter leg's benched set)"] --> J["join_aa_id\n(a rule, never a table)"]
  MB["manual benchmark rows\n(only ids the feed lacks)"] --> J
  GV["GET /catalog/opencode\n(the Go price)"] --> C
  OV["GET /catalog/openrouter\n(selected endpoint's price, rides)"] --> C
  J --> C["cost per clean ride\n= p × T ÷ r + o × (1 ÷ r − 1)"]
  C --> D["derive at each good refresh:\nbands of the rail's top,\ncheapest first, cap"]
  D -->|a tier with no\npriced candidate| F["undecided: the last\nderived list stands"]
  D --> L["the derivation (the store)\nGET /catalog/tiers"]
  F --> L
  L --> AGE["gateway_tier_evidence_age_seconds\n→ TierEvidenceStale"]
  L --> AD["admission: a tier names\na twin on two rails?"]
  AD -->|yes| RC["rail choice: the cheaper twin\ncell per clean ride walks first"]
  AD -->|no| RO["the role's rail order"]
  click AA href "#the-benched-set-is-kept-whole" "GW-CATALOG-OR — the benched set" _self
  click MB href "#manual-benchmark-rows" "Manual benchmark rows" _self
  click GV href "#the-go-price" "The Go price" _self
  click OV href "#the-rulings" "The rulings — the candidates per rail" _self
  click J href "#the-id-join-go-ids" "The id join" _self
  click C href "#cost-per-clean-ride" "Cost per clean ride" _self
  click D href "#the-bands-on-a-hand-written-rail" "The bands, on a hand-written rail" _self
  click F href "#empty-and-undecided-tiers" "Empty and undecided tiers" _self
  click L href "#the-derivation-at-a-refresh" "The derivation at a refresh" _self
  click AGE href "#the-evidence-age" "The evidence age" _self
  click AD href "#the-twin-rule" "The twin rule" _self
  click RC href "#the-rail-choice" "The rail choice" _self
  click RO href "#the-rail-choice" "The rail choice — no twin" _self
```

### GW-MODEL-TIERS

*The per-(rail, tier) model lists the admission walks are the output of a derivation over
benchmark evidence, not a hand-picked set* — the
[tier evidence](../glossary.md#tier-evidence) (operator rulings 2026-10-18, FU-270) — *and the
unit every cell is ordered and chosen by is its* [cost per clean ride](../glossary.md#cost-per-clean-ride)
*, never a per-token price* (operator ruling 2026-10-19, homelab#2718; built as homelab#2743: on
OpenRouter the headline price is a 1/price² lottery over 20+ providers and a failed ride bills a
reviewer round + a coordinator re-entry on top; on the Go rail one flat fee buys every model). The
gateway derives the lists itself, at each good catalog refresh, from evidence in its own store
(the Goal [homelab#3305](https://github.com/teststuffstash/homelab/issues/3305), operator ruling
2026-11-12); nothing re-cuts a committed snapshot. Three parts, each with one home:

- **The rules** (git) — the policy's top-level `tiers` block (`$defs.tiers_block`), which the loader
  validates: `score` (one of `intelligence` | `coding` | `agentic` | `coding_agent`; [§The coding-agent axis](#the-coding-agent-axis)), `bands` (every tier, a
  fraction in (0, 1], `heavy ≥ standard ≥ light`), `cap` (a positive integer), and **`cost`** —
  the cost-per-clean-ride terms (`ride_tokens_out_m`, `strike_overhead_usd`, `min_rides`;
  [§Cost per clean ride](#cost-per-clean-ride)); the `cost` block is required, `ride_tokens_out_m` a
  positive number, `min_rides` a positive integer. Unknown keys refuse the load like every other
  policy block. The fixture worlds carry the same block so one loader shape holds everywhere. These
  numbers are all git keeps of the tier evidence. The block itself is optional ⚖: a policy without
  `tiers` loads with no rules (`Policy.tiers` None), and the gateway then derives nothing.
- **The evidence** (the store) — per rail, every **candidate** policy id
  ([§The rulings](#the-rulings)) with its Artificial Analysis row — the benched set the OpenRouter
  leg keeps ([GW-CATALOG-OR §The benched set is kept whole](#the-benched-set-is-kept-whole)), joined
  by the rule below — its **price** — the openrouter model's SELECTED endpoint's output/input price
  (`GET /catalog/openrouter` `selected`: after the floors and the entry canary,
  [§Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto); **null until a
  cell passed the canary — never the headline**), the Go model's
  [Go price](../glossary.md#go-price) (`GET /catalog/opencode` `pricing`), the subscription model's **list price** (basis `list` — [§The list price](#the-list-price)) — its clean-ride
  evidence (`rides`: the cell's clean and judged rides from the outcome store, and the prior) and
  its Go monthly limit (`$defs.candidate_row`). The derivation's age is
  `gateway_tier_evidence_age_seconds` ([§The evidence age](#the-evidence-age)), and
  **`TierEvidenceStale`** fires past ⚖ 7 days (a comparison on a month-old price is a wrong answer
  with a confident face — the 10-18 snapshot read $0.144/M against a live $0.080/M a day later), or
  when the gateway serves with no derivation (`argocd/resources/agent-gateway/prometheusrule.yaml`,
  fixture `tier-evidence.promtool-test`).
- **The manual benchmark rows** ⚖ — the optional file `GATEWAY_BENCHMARKS_MANUAL` names
  (`$defs.manual_benchmarks`; operator ruling 2026-11-11; the committed
  `argocd/resources/agent-gateway/benchmarks-manual.json` is the deploy's copy — unverified that the
  deploy mounts it: the Deployment sets no `GATEWAY_BENCHMARKS_MANUAL` today, so no manual row
  scores in production until it does): hand-entered Artificial Analysis scores for a model the feed
  has not caught up with (the feed lags a release). **A manual row scores ONLY an id the feed does
  not carry**: the moment the feed has the id the feed's scores stand and the row is reported
  **retired** (the view's `manual.retired`) — the file cannot shadow real evidence. A candidate row
  scored from one says so: `score_source: manual` with `score_source_url` and `score_read_at`
  (optional row keys, absent on a feed-scored row). The join stays the rule below: a manual id is
  one more AA id it runs over, never a policy-id → row pair. A top-level key beginning with `_` is a comment and is ignored; any other unknown top-level key is refused ⚖ (so the committed file's `_comment` loads). The file is strict — every row carries exactly
  the row keys: a `vendor/model` id no other row repeats, at least one score (each a number in
  [0, 100] or null), its https source url, the day it was read (`YYYY-MM-DD`) and a non-empty
  note; an unknown key at either level, or a row short of that, and the whole file is refused and
  the derivation runs without it ([§Manual benchmark rows](#manual-benchmark-rows),
  [§The manual rows on the derivation](#the-manual-rows-on-the-derivation)).
- **The derivation** (the store, on `GET /catalog/tiers`) — `agent_gateway.tiers` (`derive`,
  `join_aa_id`, `same_model`, `cost_per_clean_ride`, `undecided`, `unscored`), run by the gateway
  at each good catalog refresh ([§The derivation at a refresh](#the-derivation-at-a-refresh)); the
  last good derivation is kept and is the list the admission walks. A list is ordered by cost per clean ride; ties break by input price, then score descending, then id. It keeps its first `cap` ids in that order and drops the rest. ⚖ A subscription rail (`anthropic`, `codex`) is priced at the vendor's list price and ordered like every other rail, by cost per clean ride ([§The list price](#the-list-price)). A candidate with no list price is unpriced and in no list, as on every priced rail. ⚖ A tier whose derivation is
  **empty** — no benched, priced candidate reaches its band (the openrouter rail before its first
  eligible cell) — is **undecided**: its last derived list stands and the view names it. ⚖ A
  benched candidate with **no value on the score axis** — the feed scores a row on some axes and
  not others — is in no pool, so in no tier and never a rail's top; `unscored` names every such id
  per rail on the view: out of the pool, never out of sight.

**Cost per clean ride** ⚖. For a cell with price `p` ($ per 1M output tokens), clean-ride rate `r`
and the policy's `tiers.cost` (`T` M output tokens a ride spends, `o` $ a failed ride costs on top
of itself): **`cost = p × T ÷ r + o × (1 ÷ r − 1)`** — one clean ride takes `1 ÷ r` rides, each at
the cell's price, and every failed one in between bills the strike overhead. `r` is **measured**
from the outcome store (clean rides ÷ judged rides — a ride = a session the cell served a 2xx to
whose latest outcome is reported, [GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome)) once the
cell has `min_rides` judged rides; before that a **prior** stands — the selected endpoint's
`uptime_1d ÷ 100` on openrouter (the same prior [§Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto)
orders by), ⚖ 1.0 on the Go rail (one endpoint, no vendor uptime; [GW-RAIL-CHOICE](#gw-rail-choice)'s
gap row). A rate of 0 is an unaffordable cell. The deployed terms: `T` 0.01 (10k output tokens —
the 30-day mean per session of the two openai-dialect rails off the gateway's own ledger,
2026-10-20), `o` 0 (⚖ UNMEASURED: the term exists so the measurement has a home — the gap row; at 0
the order is price over clean rate), `min_rides` 5 (the same number as `providers.min_rides`; two
knobs because two rules).

**The Go price** ⚖. The opencode rail has no per-token price: one monthly fee buys an allowance of
every listed model at list prices. Its price per model is therefore DERIVED: **the list price × the
plan's discount, `fee ÷ max(the rail's trailing-30-day list-priced draw, the model's monthly
limit)`** — the fee buys at least the model's own allowance (`promise`), and a busier rail makes
every Go token cheaper (`measured`); an unlimited model prices at 0 (`unlimited`). The fee is the
Go page's Plan table ([GW-CATALOG-GO-PARSE](#gw-catalog-go-parse), never a policy copy — ruling 5);
the draw is the gateway's own ledger at the catalog's list rates, the window draw's arithmetic
([GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity)); the model's
windows stay the gate — a window at its threshold holds the cell whatever its price. Shown on
`GET /catalog/opencode` `pricing` (`output.pricing`), read by the derivation and the rail choice.

**The list price** ⚖ (the operator's design of 2026-12-21, homelab#2977 part C). A subscription's fee buys no listed allowance to divide, so its candidate is priced at its vendor's LIST price. That price is read from the `list_prices` the Go leg keeps from models.dev ([GW-CATALOG-GO](#gw-catalog-go)), and shown with basis `list`. The join is a rule, never a table: the candidate's AA id `<vendor>/<model>` names the models.dev provider `<vendor>`. The id is `<model>` as it is, or else `<model>` with every `.` read as `-`. One match prices the candidate; none leaves it unpriced. `out_price` / `in_price` = the row's `output` / `input`. ⚖ Cache reads cost nothing on a subscription rail, the design's reading of the vendor's window, and no term of the cost per clean ride reads a cache price. ⚖ The clean-rate prior is 1.0, as on the Go rail: one vendor, no endpoint uptime. ⚖ The list price orders the subscription rail's own lists and nothing else. A subscription cell is never a priced twin, so [GW-RAIL-CHOICE](#gw-rail-choice) prices the Go and openrouter cells only (a list dollar on a subscription is not a dollar spent, the design's F5: unverified — expected, no row drives a codex twin). Not built: a per-model multiplier on top of the list price. The design measures it at the seat from a week of usage-scope readings ([GW-METRICS](metrics.md#the-usage-scopes-are-read)).

**The coding-agent axis** ⚖ (the operator's design of 2026-12-21, homelab#2977 part D). `coding_agent` is the benched set's `coding_agent` ([GW-CATALOG-OR §The benched set is kept whole](#the-benched-set-is-kept-whole)). The feed scores a model once, inside the harness its `coding_agent_name` names. A candidate takes that value only when the name is the name of the candidate's cell's harness. Otherwise its value on the axis is null, and it is `unscored` there, like a row the feed does not score. ⚖ The cell's harness, for this axis, is the default harness of the cell's dialect (the one harness per dialect of [GW-SESSIONS-ADMIT §The harness follows the cell](sessions.md#the-harness-follows-the-cell): anthropic → `claude`, openai → `opencode`, responses → `codex`), not the harness a session on the cell ends up running. That section keeps a role's own harness wherever the cell speaks it, so a `goose` role on an openai cell runs `goose` and a `claude` role on an `openrouter` cell runs `claude`; such a cell is still scored by its dialect's default (unverified: no row drives such a role; the deployed policy has none on those cells). So a cell of the `anthropic` rail is scored as `claude`, a cell of `codex` as `codex`, a Go cell as its model's dialect's harness, and ⚖ an `openrouter` cell as `opencode`. That rail serves both dialects, and every role the deployed policy lets walk it declares `opencode`. The harnesses' names, as the feed spells them (read on `GET /catalog/openrouter`, 2026-12-23), are: `claude` = `Claude Code`, `codex` = `Codex`, `opencode` = `OpenCode`; `goose` has none, and no dialect's default is `goose`. They are the harnesses' own names, not an alias of any model id. ⚖ The name is compared exactly as the feed spells it. If the feed respells a harness, that harness's rows are unscored on the axis and `unscored` names them; nothing is guessed. Two alternatives were not taken. Matching the role's harness would make one rail's list differ by role, but the derivation runs per rail. A normalised comparison (case and spaces ignored) would match spellings nobody has read.

**World:** the hand-written cells and rails each table names (no gateway, no upstream) for the
arithmetic; [`policy-default` · `openrouter-endpoints`](../worlds/README.md#the-openrouter-endpoints-world)
with the Go catalog (`catalog-ok` + `docs-ok`, plan `go`: fee $10/month; `deepseek-v4.1-flash`
$80/month at list 0.15 in / 0.60 out; `claude-haiku-5-5` $15 at 0.10 / 0.50;
`longcat-2.5-preview-free` unlimited; T0 = Fri 2027-01-15 08:00:00Z) for the Go price; the
[tier derivation's world](../worlds/README.md#the-tier-derivation-world) for the rulings and the
evidence age.

#### Cost per clean ride

Legend: `out_price` = `p` ($/M output); `rides` = the cell's `clean / judged` rides; `prior` = the
prior rate; `terms` = `tiers.cost` as `T · o · min_rides`; `rate?` = the clean-ride rate used and
`basis?` where it came from; `cost?` = $ per clean ride (`inf` = unaffordable).

| description | out_price | rides | prior | terms | rate? | basis? | cost? |
|---|---|---|---|---|---|---|---|
| a clean cell costs its price for one ride's tokens ⚖ | 0.42 | 0 / 0 | 1 | 0.01 · 0 · 5 | 1 | prior | 0.0042 |
| under min_rides the prior stands ⚖ | 0.42 | 2 / 4 | 0.9 | 0.01 · 0 · 5 | 0.9 | prior | 0.004667 |
| a measured clean rate of one half doubles the cost ⚖ | 0.42 | 3 / 6 | 1 | 0.01 · 0 · 5 | 0.5 | measured | 0.0084 |
| the strike overhead is paid once per failed ride ⚖ | 0.42 | 3 / 6 | 1 | 0.01 · 0.1 · 5 | 0.5 | measured | 0.1084 |
| a cell with no clean ride yet is unaffordable ⚖ | 0.42 | 0 / 5 | 1 | 0.01 · 0 · 5 | 0 | measured | inf |

#### The Go price

Legend: `ledger` = the rail's trailing-30-day ledger (`nothing`; `one ride at T0 + 2 h: in 1000M,
out 100M` = $210 at list, off-peak; `the docs snapshot without plan_fees` = written before the Plan
table was read); `discount?` / `basis?` / `out?` / `in?` = the model's row of `go_pricing`
(`out` / `in` in $/M); `none` = null (the model's row carries no discount, basis or price).

| description | ledger | model | discount? | basis? | out? | in? |
|---|---|---|---|---|---|---|
| the plan's promise prices an idle rail ⚖ | nothing | deepseek-v4.1-flash | 0.125 | promise | 0.075 | 0.01875 |
| each model's own allowance is its promise ⚖ | nothing | claude-haiku-5-5 | 0.666667 | promise | 0.333333 | 0.066667 |
| a rail drawing past the allowance is priced on the meter ⚖ | one ride at T0 + 2 h: in 1000M, out 100M | deepseek-v4.1-flash | 0.047619 | measured | 0.028571 | 0.007143 |
| an unlimited model prices at 0 ⚖ | nothing | longcat-2.5-preview-free | 0 | unlimited | 0 | 0 |
| no fee read: no price ⚖ | the docs snapshot without plan_fees | deepseek-v4.1-flash | none | none | none | none |

#### The price on the view

Legend: as §The Go price; `fee?` = `pricing.fee_usd_month` (the plan fee, $/month); `draw_30d?` = `pricing.draw_30d_usd`; the model cell = its `pricing.models` row, `rides` = clean / judged rides from the outcome store (none in this world).

| description | ledger | fee? | draw_30d? | deepseek_v4_1_flash? |
|---|---|---|---|---|
| the price shows on GET /catalog/opencode ⚖ | nothing | 10 | 0 | out 0.075, in 0.01875, discount 0.125, basis promise, rides 0 / 0 |

#### The list price

Legend: `list_prices` = the config snapshot's (`the world's` = `catalog-ok`'s: anthropic `claude-opus-5-6` 4 / 20, `claude-fable-5-2` 8 / 40; openai `gpt-6.3-astra` 8 / 40; `none` = no config snapshot); `aa_id` = the candidate's joined AA row; `price?` / `in?` / `basis?` = its candidate row's `out_price`, `in_price`, `price_basis` (`none` = null); `rides` 0 / 0 and the prior 1.0 throughout.

| description | rail | policy_id | aa_id | list_prices | price? | in? | basis? |
|---|---|---|---|---|---|---|---|
| a subscription candidate is priced at its list price ⚖ | anthropic | claude/opus | anthropic/claude-opus-5.6 | the world's | 20 | 4 | list |
| a dotted version joins the dashed registry id ⚖ | anthropic | claude/fable | anthropic/claude-fable-5.2 | the world's | 40 | 8 | list |
| a codex candidate is priced at the openai provider's list price | codex | codex/gpt-6.3-astra | openai/gpt-6.3-astra | the world's | 40 | 8 | list |
| an id the registry does not list is unpriced ⚖ | anthropic | claude/haiku | anthropic/claude-haiku-5.5 | the world's | none | none | none |
| no config snapshot: every subscription candidate is unpriced | anthropic | claude/opus | anthropic/claude-opus-5.6 | none | none | none | none |

#### The bands, on a hand-written rail

Legend: `rail` = a hand-written rail — `fx` (priced; `fx/top` 50 · out 2.0 / in 0.5, `fx/near` 46 ·
1.0 / 0.2, `fx/mid` 40 · 0.5 / 0.1, `fx/low` 26 · 0.1 / 0.05, `fx/far` 20 · 0.05 / 0.01, `fx/none`
unbenched · 0 / 0; under `score: coding` `top` 10, `near` 60, `mid` 55, `low` 50, `far` 5), `fxt`
(`fxt/a` 40 · 0.5 / 0.2, `fxt/b` 44 · 0.5 / 0.1, `fxt/c` 44 · 0.5 / 0.2), `anthropic` (`claude/fx-a`
40 · out 5 / in 1, `claude/fx-b` 55 · 40 / 8, `claude/fx-c` 60 · 20 / 4, list prices), `fx + fx/mid rides 2 / 6` (fx with `fx/mid` at
two clean of six judged rides); bands 0.9 / 0.75 / 0.5, cap 3, `tiers.cost` 0.01 · 0 · 5 and prior 1 throughout;
under `intelligence` fx's top is 50 → heavy ≥ 45, standard ≥ 37.5, light ≥ 25. `list?` = the
derived list of `tier` (several tiers: their lists in that order, `·`-separated).

| description | rail | score | tier | list? |
|---|---|---|---|---|
| heavy = within 0.90 of the rail's top, cheapest first ⚖ | fx | intelligence | heavy | fx/near, fx/top |
| standard = within 0.75 ⚖ | fx | intelligence | standard | fx/mid, fx/near, fx/top |
| light = within 0.50, the cap drops the 4th by price ⚖ | fx | intelligence | light | fx/low, fx/mid, fx/near |
| a price tie breaks by input price, then score, then id ⚖ | fxt | intelligence | heavy | fxt/b, fxt/c, fxt/a |
| the axis is the policy's: the same rail under `score: coding` | fx | coding | heavy | fx/mid, fx/near |
| the subscription rail is priced at list: cheapest per clean ride first ⚖ | anthropic | intelligence | light · standard · heavy | claude/fx-a, claude/fx-c, claude/fx-b · claude/fx-c, claude/fx-b · claude/fx-c, claude/fx-b |
| a measured clean rate reorders a list ⚖ | fx + fx/mid rides 2 / 6 | intelligence | standard | fx/near, fx/mid, fx/top |

#### The coding-agent axis

Legend: `rail` = a hand-written rail of the policy rail its line names (the rail decides the harness its cells are scored in, [§The coding-agent axis](#the-coding-agent-axis)), every candidate benched and priced (out / in $ per 1M), with bands 0.9 / 0.75 / 0.5, cap 3, `tiers.cost` 0.01 · 0 · 5 and prior 1 throughout. Each candidate is listed as its `coding_agent` value, then the feed's `coding_agent_name` for it, then its price:
- `anthropic-ca` = the `anthropic` rail (harness `claude`, named `Claude Code`): `claude/fx-a` 53 · `Claude Code` · 5 / 1; `claude/fx-b` 58 · `Claude Code` · 40 / 8; `claude/fx-c` 60 · `Codex` · 20 / 4. The top scored value is 58, so heavy ≥ 52.2 and standard ≥ 43.5; were the unscored 60 the top, heavy would be ≥ 54 and leave `claude/fx-a` out.
- `anthropic-ca + fx-i`: the same, plus `claude/fx-i` 62 · `claude code` · 10 / 2 (were it scored, the top would be 62, heavy ≥ 55.8, and the list `claude/fx-i, claude/fx-b`).
- `codex-ca` = the `codex` rail (harness `codex`, named `Codex`): `codex/fx-d` 55 · `Codex` · 10 / 2; `codex/fx-e` 52 · `Claude Code` · 5 / 1.
- `opencode-ca` = the `opencode` rail (each cell its model's dialect's harness: openai → `opencode`, named `OpenCode`; anthropic → `claude`, named `Claude Code`): the Go models `opencode-go/fx-f` (openai dialect) 40 · `OpenCode` · 1 / 0.2; `opencode-go/fx-g` (anthropic dialect) 45 · `Claude Code` · 2 / 0.4; `opencode-go/fx-h` (openai dialect) 44 · `Claude Code` · 0.5 / 0.1.
- `openrouter-ca` = the `openrouter` rail (every cell scored as `opencode`, named `OpenCode`; the rail gives a cell no dialect of its own): `or/fx-j` 40 · `OpenCode` · 1 / 0.2; `or/fx-k` 50 · `Claude Code` · 0.5 / 0.1.

`score` = the policy's `tiers.score`. `list?` = the derived list of `tier`. `unscored?` = the view's `unscored` on that rail.

| description | rail | score | tier | list? | unscored? |
|---|---|---|---|---|---|
| a candidate measured in its rail's harness is scored, one measured in another is unscored ⚖ | anthropic-ca | coding_agent | standard | claude/fx-a, claude/fx-b | claude/fx-c |
| the band is of the top scored candidate, not of an unscored one ⚖ | anthropic-ca | coding_agent | heavy | claude/fx-a, claude/fx-b | claude/fx-c |
| a name spelled otherwise than the harness's is unscored ⚖ | anthropic-ca + fx-i | coding_agent | heavy | claude/fx-a, claude/fx-b | claude/fx-c, claude/fx-i |
| the codex rail's harness is Codex | codex-ca | coding_agent | heavy | codex/fx-d | codex/fx-e |
| a Go cell runs its model's dialect's harness ⚖ | opencode-ca | coding_agent | standard | opencode-go/fx-f, opencode-go/fx-g | opencode-go/fx-h |
| an openrouter cell is scored in OpenCode ⚖ | openrouter-ca | coding_agent | heavy | or/fx-j | or/fx-k |

#### Which tiers hold a candidate

Legend: the rail `fx` and its terms as in §The bands, on a hand-written rail (`score: intelligence`, bands 0.9 / 0.75 / 0.5, cap 3, `tiers.cost` 0.01 · 0 · 5, prior 1); `tiers?` = the tiers whose derived list holds `candidate` (`none` = no tier); `heavy?` = the rail's heavy list;
`fx + fx/nopx` = fx plus a benched candidate at 49 with no price; `fx + fx/noscore` = fx plus a
benched candidate with no `intelligence` (coding 70) · out 0.01 / in 0.01, the cheapest on the rail.

| description | rail | candidate | tiers? | heavy? |
|---|---|---|---|---|
| a model sits in several tiers | fx | fx/near | heavy, light, standard | fx/near, fx/top |
| an unbenched candidate never tiers, however cheap ⚖ | fx | fx/none | none | fx/near, fx/top |
| an unpriced candidate on a priced rail never tiers ⚖ | fx + fx/nopx (49, no price) | fx/nopx | none | fx/near, fx/top |
| a benched candidate with no value on the score axis never tiers, however cheap ⚖ | fx + fx/noscore (no intelligence, coding 70) | fx/noscore | none | fx/near, fx/top |

#### Empty and undecided tiers

Legend: `rail` = `fx-empty` (`fx/none` only, unbenched) or `fx-unpriced` (`fx/a` 50, benched, no
price); `derived?` = the three derived lists; `undecided?` = `undecided()`.

| description | rail | derived? | undecided? |
|---|---|---|---|
| no benched candidate: empty lists, every tier undecided | fx-empty | [] · [] · [] | light, standard, heavy |
| a tier with no priced candidate is undecided ⚖ | fx-unpriced | [] · [] · [] | light, standard, heavy |

#### The id join — Go ids

The join to the AA row is a rule, not a table ⚖: AA ids are `vendor/model` with dotted versions; Go
ids are bare: join on the part after the vendor `/` with `-N-N` ↔ `-N.N` normalisation, a
`:variant` suffix dropped, the vendor kept when the policy id names one; a `claude/<alias>` joins the
NEWEST `anthropic/claude-<alias>-<version>` row by version, a held version passed over ([§The id join — a held version](#the-id-join-a-held-version)); no match, or more than one, =
unbenched. Legend: `aa_ids` = the AA ids present; `joins?` = the row joined (`none` = unbenched).

| description | policy_id | aa_ids | joins? |
|---|---|---|---|
| a Go id joins the dotted AA id ⚖ | opencode-go/claude-haiku-5-5 | anthropic/claude-haiku-5.5, anthropic/claude-haiku-4.5 | anthropic/claude-haiku-5.5 |
| a dotted Go id joins as is | opencode-go/glm-5.3 | z-ai/glm-5.3, z-ai/glm-5.3-flash | z-ai/glm-5.3 |
| a Go id the table lacks is unbenched | opencode-go/beam-free | anthropic/claude-haiku-5.5, anthropic/claude-haiku-4.5, z-ai/glm-5.3, z-ai/glm-5.3-flash | none |
| a suffix is not a match | opencode-go/hy3 | tencent/hy3-preview | none |
| two vendors' rows for one bare id: unbenched ⚖ | opencode-go/gpt-6-luna | openai/gpt-6-luna, other/gpt-6-luna | none |

#### The id join — aliases and openrouter ids

Legend: as §The id join — Go ids; no version is held.

| description | policy_id | aa_ids | joins? |
|---|---|---|---|
| an alias joins the newest row of its family by version ⚖ | claude/opus | anthropic/claude-opus-5, anthropic/claude-opus-5.5, anthropic/claude-opus-4.1 | anthropic/claude-opus-5.5 |
| an alias with no row of its family is unbenched | claude/haiku | anthropic/claude-opus-5, anthropic/claude-opus-5.5, anthropic/claude-opus-4.1 | none |
| an openrouter id keeps its vendor | deepseek/deepseek-v4-flash | deepseek/deepseek-v4-flash, other/deepseek-v4-flash | deepseek/deepseek-v4-flash |
| a `:free` variant joins its family ⚖ | inclusionai/ling-3.0-flash:free | inclusionai/ling-3.0-flash | inclusionai/ling-3.0-flash |

#### The id join — a held version

⚖ An alias is scored as the version its sessions are dispatched on: the newest of its family that is not held ([GW-MODEL-REFUSAL](catalog-anthropic.md#gw-model-refusal)). One row serves the family everywhere: its score, its harness-matched coding score and its list price all come from it. ⚖ That row must have a value on every axis the derivation runs on, and a list price. When it lacks one, or when every version is held, the family keeps the row of its newest version. So a hold never leaves a family unscored or unpriced: a missing number is not evidence against a family, and the ruling of 2026-12-23 (homelab#2977) forbids cooling all of it. The alternative not taken, the next older version that has them all, would score a family as a version nobody runs or offers. What a hold does do is lower the score, and a lower score can move the family to other tier lists, or off one, as any new evidence does.

⚖ The lists follow a hold at the next good refresh, not at once (unverified — expected; the rows show the state after one). `GET /catalog/anthropic` shows the version that is dispatched meanwhile. The clean-ride evidence stays the family's, whichever version rode (unverified — expected, no row).

Legend: `benched` = the family's rows as `id = intelligence` (`—` = no value); `held` = the held versions; `joins?` = the row joined; `score?` = the candidate's score on `intelligence`; `coding_agent?` = the candidate row's `coding_agent` value (`—` = the row does not read it). Every row has a list price unless its cell says `no price`. `axes` = the axes the derivation runs on; a row's `coding_agent` value, where it matters, follows its id after a comma, and both rows that carry one carry the feed's `coding_agent_name` `Claude Code`.

| description | policy_id | axes | benched | held | joins? | score? | coding_agent? |
|---|---|---|---|---|---|---|---|
| a held version is passed over: the family is scored as the one before ⚖ | claude/opus | intelligence | anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55 | claude-opus-5-6 | anthropic/claude-opus-5.5 | 55 | — |
| a hold on an older version changes nothing | claude/opus | intelligence | anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55 | claude-opus-5-5 | anthropic/claude-opus-5.6 | 65 | — |
| the version before has no score: the family keeps its newest row ⚖ | claude/fable | intelligence | anthropic/claude-fable-5.2 = 62, anthropic/claude-fable-5.1 = — | claude-fable-5-2 | anthropic/claude-fable-5.2 | 62 | — |
| every version held: the family keeps its newest row ⚖ | claude/opus | intelligence | anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55 | claude-opus-5-6, claude-opus-5-5 | anthropic/claude-opus-5.6 | 65 | — |
| the version before has no list price: the family keeps its newest row ⚖ | claude/opus | intelligence | anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55 (no price) | claude-opus-5-6 | anthropic/claude-opus-5.6 | 65 | — |
| a value on one of two axes is not enough: one row serves both ⚖ | claude/fable | intelligence, coding_agent | anthropic/claude-fable-5.2 = 62, 58; anthropic/claude-fable-5.1 = —, 52 | claude-fable-5-2 | anthropic/claude-fable-5.2 | 62 | 58 |

#### Manual benchmark rows

Legend: `feed` = the benched rows the candidate rows are assembled from (`id = intelligence`); `manual` = the
manual file's rows (`id = intelligence`, each read at `https://bench.example/fx` on `2027-01-10`;
`none` = no file); `policy_id` = the one anthropic candidate; `aa_id?` / `intelligence?` = its
candidate row; `score_source?` = `manual · <score_source_url> · <score_read_at>` when the row carries
the three keys, `feed` when it carries none of them; `retired?` = `tiers_output` `manual.retired`
(`none` = empty, or no file).

| description | feed | manual | policy_id | aa_id? | intelligence? | score_source? | retired? |
|---|---|---|---|---|---|---|---|
| a manual row scores an id the feed lacks ⚖ | anthropic/claude-fx-5.1 = 50 | anthropic/claude-fx-5.2 = 65 | claude/fx | anthropic/claude-fx-5.2 | 65 | manual · https://bench.example/fx · 2027-01-10 | none |
| the feed wins the moment it carries the id: the manual row is retired ⚖ | anthropic/claude-fx-5.1 = 50, anthropic/claude-fx-5.2 = 63 | anthropic/claude-fx-5.2 = 65 | claude/fx | anthropic/claude-fx-5.2 | 63 | feed | anthropic/claude-fx-5.2 |
| no manual file: the feed alone scores | anthropic/claude-fx-5.1 = 50 | none | claude/fx | anthropic/claude-fx-5.1 | 50 | feed | none |
| a manual row for another family marks no row | anthropic/claude-fx-5.1 = 50 | anthropic/claude-fy-2.0 = 65 | claude/fx | anthropic/claude-fx-5.1 | 50 | feed | none |
| a manual row older than the feed's newest does not score: the join is still newest-by-version | anthropic/claude-fx-5.2 = 63 | anthropic/claude-fx-5.1 = 65 | claude/fx | anthropic/claude-fx-5.2 | 63 | feed | none |

#### The manual file's shape

Legend: `manual` = the file — `the committed file` (`benchmarks-manual.json`: a `_comment` string beside `rows`, and one row carrying exactly the row keys — `{id: anthropic/claude-fable-5.2, intelligence: 65, coding: null, agentic: null, source_url: https://artificialanalysis.ai/models/claude-fable-5-2, read_at: 2026-11-11, note: <non-empty>}`), or an edit to a
one-row document `{rows: [{id: anthropic/claude-fx-5.2, intelligence: 65, coding: null, agentic:
null, source_url: https://bench.example/fx, read_at: 2027-01-10, note: fx}]}` (`as is` = unchanged;
`x = v` sets, `x dropped` deletes, `rows.0 twice` repeats the row); `load?` = `parse_manual`'s answer; `refused, naming X` = the load is refused and its error text contains X: a malformed value names its path (`rows[i].<key>`, `tiers.<key path>`); a dropped key names the key (`source_url`, `light`); a row with no score names `no score`; a repeated id `duplicate`; bands out of order `heavy >= standard >= light`; an unknown key in the manual file names the key (`weight`, `scores`); an unknown key in `tiers` names `tiers`.

| description | manual | load? |
|---|---|---|
| the committed file loads | the committed file | loads |
| a complete row loads | as is | loads |
| a score with no source is refused ⚖ | rows.0.source_url dropped | refused, naming source_url |
| a score with no date read is refused ⚖ | rows.0.read_at = "last week" | refused, naming rows[0].read_at |
| a row with no score is refused | rows.0.intelligence = null | refused, naming no score |
| a score that is not a number is refused | rows.0.intelligence = "65" | refused, naming rows[0].intelligence |
| an id that is not vendor/model is refused | rows.0.id = "fx" | refused, naming rows[0].id |
| one id twice is refused | rows.0 twice | refused, naming duplicate |
| an unknown key is refused | rows.0.weight = 2 | refused, naming weight |
| an unknown top-level key is refused | scores = [] | refused, naming scores |

#### The tiers block's shape

Legend: `tiers` = the edit to `tiers` in an otherwise `policy-default` document (`the world's` =
`{score: intelligence, bands: {heavy: 0.9, standard: 0.75, light: 0.5}, cap: 3, cost: {…}}`
unchanged; `x = v` sets, `x dropped` deletes); `load?` = the policy load's answer; `refused, naming X` = the load is refused and its error text contains X: a malformed value names its path (`rows[i].<key>`, `tiers.<key path>`); a dropped key names the key (`source_url`, `light`), and a dropped `cost` block names its path, `tiers.cost`; a row with no score names `no score`; a repeated id `duplicate`; bands out of order `heavy >= standard >= light`; an unknown key in the manual file names the key (`weight`, `scores`); an unknown key in `tiers` names `tiers`.

| description | tiers | load? |
|---|---|---|
| the block loads | the world's | loads; Policy.tiers = the world's block |
| an unknown key refuses the load | foo = 1 | refused, naming tiers |
| an unknown score axis refuses the load | score = "vibes" | refused, naming tiers.score |
| a missing tier band refuses the load | bands.light dropped | refused, naming light |
| a non-positive cap refuses the load | cap = 0 | refused, naming tiers.cap |
| the coding-agent axis loads | score = "coding_agent" | loads; Policy.tiers.score = coding_agent |

#### The tiers block's bands and cost terms

Legend: as §The tiers block's shape.

| description | tiers | load? |
|---|---|---|
| a band above 1 refuses the load | bands.heavy = 1.5 | refused, naming tiers.bands.heavy |
| a zero band refuses the load | bands.light = 0 | refused, naming tiers.bands.light |
| bands out of order refuse the load | bands.standard = 0.95 | refused, naming heavy >= standard >= light |
| no cost terms refuse the load ⚖ | cost dropped | refused, naming tiers.cost |
| a non-positive ride size refuses the load | cost.ride_tokens_out_m = 0 | refused, naming tiers.cost.ride_tokens_out_m |
| a non-positive min_rides refuses the load | cost.min_rides = 0 | refused, naming tiers.cost.min_rides |

#### Without a block

Legend: `tiers` = the policy document's `tiers` block (`absent` = the document carries none); `load?` = the policy load's answer; `derived?` = the derivation's `derived_at` after a good refresh over a benched set (`none` =
no derivation).

| description | tiers | load? | derived? |
|---|---|---|---|
| no block: the policy loads with no rules, and the gateway derives nothing ⚖ | absent | loads; Policy.tiers None | none |

#### The rulings

Each ruling binds on a derivation the gateway computed from the fixture evidence of the
[tier derivation's world](../worlds/README.md#the-tier-derivation-world). **The candidates per rail** ⚖:
opencode = the Go catalog's `listed` models with a limit under the deployed plan (`opencode-go/<id>`)
**minus any model a subscription rail already serves** — a Go id whose [twin](../glossary.md#twin) is
an anthropic alias's or a codex candidate's AA row, the newest version's row included while it is held ⚖ (unverified — expected, no row; the alternative would offer on the Go plan the very version the subscription is waiting for) (operator ruling 2026-11-01: Go is the cheaper door to
the priced catalog with the plan's spend limits built in, never a second door to a model the
subscription already pays for) — each at the Go price (`promise` / `measured` / `unlimited`, or
unpriced before the fee is read); openrouter = the OpenRouter catalog's `vendor/model` ids
([GW-CATALOG-OR](#gw-catalog-or)) at the SELECTED endpoint's price (basis `endpoint`, with the
provider) or unpriced — never the headline, never the old proxy's table; anthropic ⚖ = the ids of the policy's `rails.anthropic.models` lists; codex ⚖ = the ids the codex catalog view shows as listed and eligible ([§The codex candidates](#the-codex-candidates)): the enrolled account's own catalog plus one completed turn per id
(the gateway adds no upstream read on a subscription credential for either); both at their list price ([§The list price](#the-list-price)), a codex id joined to the AA row by tail (`codex/gpt-6-astra` ↔
`openai/gpt-6-astra`). **The score axis** ⚖ is `intelligence` (operator ruling
2026-10-18) and stays the knob whatever the feed covers: the feed does not score every row on it.
Read on the 2026-11-08 pull (the snapshot of 2026-11-11): 46 of the 54 benched candidate rows carry
`intelligence`; 8 carry `coding` and `agentic` only — opencode `glm-5.2`, `kimi-k2.7-code`,
`longcat-2.0`, `mimo-v2.5`, `mimo-v2.5-pro`, `qwen3.7-plus`, openrouter `deepseek/deepseek-v4-flash`,
`z-ai/glm-5.2` — every one of them scored on `intelligence` in the 2026-10-25 pull, and each a
model with a newer generation in the feed that kept its score (`glm-5.3`, `kimi-k3`, `mimo-v2.6`,
`qwen3.8`, `deepseek-v4.1-flash`). Of the feed's 353 rows that pull refreshed 169: 118 came back
with no `intelligence`, and every candidate row that kept one changed it (`z-ai/glm-5.3` 44.8 →
31.7) while `coding` / `agentic` mostly stood — the shape of an index re-based on the newer models
(unverified — nobody read the vendor's note). Such rows are in no pool until the feed scores them
again.

Legend: the evidence is the [tier derivation's world](../worlds/README.md#the-tier-derivation-world)'s
benched set and openrouter view (`V4`, `V41`, `GLM`, the aliases `FXA` … `FXD` declared in the
policy's anthropic lists) plus three openrouter models: `z-ai/glm-5.2` (benched with coding 70 and no
`intelligence`, out $0.05/M — the cheapest on the rail), `fx/unbenched` (no benched row, out
$0.01/M) and `fx/unpriced` (intelligence 49, no selected endpoint); the policy-default `tiers`
block; one good refresh at T0; no version is held. `invariant` = the predicate evaluated over the derivation
(`GET /catalog/tiers`) and the evidence it was derived from; `knob?` = the value the ruling rests
on; `violations?` = the ids or lists that break the invariant (`none`).

| description | invariant | knob? | violations? |
|---|---|---|---|
| the score is the Artificial Analysis intelligence index ⚖ | every id of a derived list carries `intelligence`; a benched row without it is in no list and is named by `unscored` | tiers.score: intelligence | none |
| a tier is a band of the rail's best ⚖ | within a rail, every id of a derived list scores ≥ its band × the rail's top score | tiers.bands | none |
| each list is cheapest per clean ride first, capped ⚖ | every priced-rail list has ≤ cap ids with non-decreasing cost per clean ride | tiers.cap | none |
| the subscription rail is priced at list ⚖ | every anthropic and codex row with a price carries basis `list`, and each of their lists has non-decreasing cost per clean ride | the list price | none |
| the candidates per rail ⚖ | every id of a derived list is a candidate of its rail's source: openrouter = the OpenRouter view's ids priced at the selected endpoint; anthropic = the policy's ids (this world declares no codex rail: its candidates are §The codex candidates' rows); opencode = the Go catalog's listed ids at the Go price, none a subscription rail's twin | the sources | none |
| the join to the AA row is a rule, not a table ⚖ | every evidence row's `aa_id` is what `join_aa_id` returns over the store's benched ids | the rule | none |
| unbenched never tiers ⚖ | no id in a derived list has a null `aa_id`, nor a null price | derive | none |

Removed (homelab#4843): the rows "the subscription rail has no price: score ascending is its cost proxy ⚖" and "the subscription rail orders by score ascending ⚖", bound on PRICELESS_RAILS / score-ascending order; the proof is retired by the list-price design and carried by "the subscription rail is priced at list: cheapest per clean ride first ⚖" and "the subscription rail is priced at list ⚖".

#### The deployed policy

Removed (homelab#3309): the rows "the deployed tier lists equal the derivation", "a hand edit of a
list fails the check", "the fixture worlds carry the block, not the derivation" and "an undecided
tier keeps its deployed list" bound on the committed `benchmarks.json` and the deployed
`policy.json`; no list is committed for the admission any more, and an undecided tier keeps its last
derived list ([§The derivation at a refresh](#the-derivation-at-a-refresh)).

#### The snapshot's shape

Removed (homelab#3309): the row "the snapshot is the schema's shape" bound on the committed
`benchmarks.json` and `$defs.benchmarks_snapshot`, both gone; the view's shape is
[§The view's shape (tiers)](#the-views-shape-tiers).

#### The evidence age

`gateway_tier_evidence_age_seconds` is seconds since the benched set's `as_of` behind the
derivation the admission walks ⚖ (the OpenRouter snapshot's `fetched_at` when the feed names no
`as_of` ⚖); with no derivation there is no series, and a kept derivation keeps ageing while
refreshes fail — so `TierEvidenceStale` reads a derivation nobody refreshed. Legend: `store_state` = the
derivation held when `/metrics` is read (`as of` = its benched set's `as_of`; `fetched at` = the
OpenRouter snapshot's `fetched_at` when the benched set carries no `as_of`); `refreshes failing` =
the OpenRouter leg's refresh answered 503 at the read time; `age?` = the gauge (`absent` = no
series).

| description | store_state | read_at | age? |
|---|---|---|---|
| age is seconds since the walked derivation's benched `as_of` ⚖ | a derivation whose benched set is as of T0 − 600 s | T0 | 600 |
| no derivation, no series | empty store | T0 | absent |
| a kept derivation ages while refreshes fail | a derivation as of T0, refreshes failing | T0 + 43200 s | 43200 |
| a benched set with no `as_of` ages from the OpenRouter snapshot's fetch ⚖ | a derivation with no `as_of`, fetched at T0 − 600 s | T0 | 600 |

#### The derivation at a refresh

**The gateway derives the lists itself** ⚖ (the Goal [homelab#3305](https://github.com/teststuffstash/homelab/issues/3305),
operator ruling 2026-11-12: "I am also leaning towards runtime"). After every good refresh of either
catalog leg the derivation runs, with `agent_gateway.tiers`' own `derive`, `join_aa_id`,
`cost_per_clean_ride`, `undecided` and `unscored` — no rule of it changes, only where its inputs come
from and where its output goes. Its inputs are the gateway's own store: the held versions ([§The id join — a held version](#the-id-join-a-held-version)), the benched rows
(`GET /catalog/openrouter` `benchmarks`), the Go price (`GET /catalog/opencode` `pricing`), the codex catalog view (`GET /catalog/codex`), the
openrouter models' selected endpoints and rides, the manual benchmark rows when a file is mounted, and
the policy's `tiers` block. **The candidates per rail** ⚖ are [§The rulings](#the-rulings)' for
`opencode` and `openrouter` (from the two catalogs); for `anthropic` they are the ids of
the policy's `rails.anthropic.models` lists, and for `codex` [§The codex candidates](#the-codex-candidates)' — the gateway adds no upstream read on a subscription
credential. **A rail whose input is absent is held** ⚖: `opencode` while no Go catalog snapshot
exists, `codex` while no codex catalog snapshot exists, and any rail the policy does not declare, is absent from the derivation and the view; the
other rails derive. **When no derivation can run** — no benched rows, no `tiers` block, no OpenRouter
leg — the last good derivation stands. **An undecided tier keeps its last derived list** ⚖ and is named `undecided`; with none yet its list is empty. **An axis a role names is derived too** ⚖ ([GW-SESSIONS-ADMIT §A role's score axis](sessions.md#a-roles-score-axis)). The derivation runs once on the block's `score`, and once more on each other axis a role of the policy names (`roles.<role>.score`). Each run uses the same candidates, prices, bands, cap and cost terms; only the score it reads differs. The view keeps the block's axis where it is (`rails.<rail>.tiers`, `undecided`, `unscored`). Each other named axis is shown under `rails.<rail>.axes.<axis>`, with the same three keys. `axes` is `{}` when no role names another axis. Each axis's undecided tier keeps its own last derived list (unverified: no row drives it; expected to behave as the block axis's undecided tier). `equals_walked` under an axis reads as it does on the rail: whether the list is the same ids in the same order as the list the admission walks for a role on that axis, so it is true wherever the axis is derived. ⚖ A stored derivation whose rails carry no `axes` (one kept from before this key existed) is served with `axes: {}` on each rail until the next good refresh derives, so the view validates against `tiers_output` from the first read after a restart; the alternative, discarding such a stored derivation, would leave every rail underived until that refresh. ⚖ The alternative, putting every axis under `axes` (the block's too), was not taken: it would move every reader of `rails.<rail>.tiers` for a policy that names no other axis. ⚖ `gateway_tier_cell` renders the block axis's lists only (unverified: no row of this item drives the series with a role's axis named; expected to show the same cells as without it). The alternative, an `axis` label, would change the family's label set for lists no deployed role walks. The last good derivation is stored
(`catalog_snapshots`, source `tier-derivation`) and a restart serves it. **The manual rows keep
their rule** ⚖ ([§Manual benchmark rows](#manual-benchmark-rows)): the optional file
`GATEWAY_BENCHMARKS_MANUAL` names — unset or absent, no manual rows — scores only an id the feed lacks;
a row the feed carries is reported `retired` on the view; a file `parse_manual` refuses is refused
whole, the derivation runs without it, and the view carries the reason.

**The admission walks the derivation** ⚖ ([GW-SESSIONS-ADMIT §Where a tier's list comes from](sessions.md#where-a-tiers-list-comes-from)):
`GET /catalog/tiers` (`tiers_output`) shows the derivation, and `equals_walked` says per tier whether
it is the same ids in the same order as the list the admission walks — true wherever the rail is derived,
because the walk reads the derivation; the policy's `rails.<rail>.models` lists order nothing.

**World:** `policy-default` · `openrouter-endpoints` with the Go catalog (`catalog-ok` + `docs-ok`),
the [tier derivation's world](../worlds/README.md#the-tier-derivation-world) (a hand-written benched
set and openrouter view, the real Go catalog snapshots), and for the refresh, failure and restart
rows the real `openrouter-catalog` fakes; T0 = Fri 2027-01-15 08:00:00Z.

#### The refresh runs the derivation

Legend: `store_before` = what the store holds before the refresh (`the Go catalog (the world's) at T0,
no derivation` = the `catalog-ok` + `docs-ok` snapshots, no OpenRouter snapshot yet; `the openrouter leg
refreshed at T0` = a good refresh of the `openrouter-catalog` world at T0, which derived); `refresh` =
the leg and source whose good refresh lands; `derived_at?` = the view's `derived_at`.

| description | store_before | refresh | derived_at? |
|---|---|---|---|
| a good openrouter refresh derives ⚖ | the Go catalog (the world's) at T0, no derivation | openrouter leg ok at T0 + 21600 s | T0 + 21600 s |
| a good Go refresh derives too ⚖ | the openrouter leg refreshed at T0 | Go leg docs source ok at T0 + 21600 s | T0 + 21600 s |

#### The derivation at a refresh

Legend (the [tier derivation's world](../worlds/README.md#the-tier-derivation-world)): the benched set
`V4` = `deepseek/deepseek-v4-flash` (intelligence 50, out $0.3/M), `V41` = `deepseek/deepseek-v4.1-flash`
(40, $0.2), `GLM` = `z-ai/glm-5.3-flash` (30, $0.1), each one selected endpoint, uptime 100; the
anthropic aliases `FXA` … `FXD` = `claude/fxa` … `claude/fxd` (20, 40, 60, 80). The policy's lists
(they order nothing since the cut-over; the table's legend only): `openrouter` heavy `V41`, standard `V41, V4`, light `V4, V41`; with four aliases
declared (`store_before`) `anthropic` light `FXA, FXB`, standard `FXC`, heavy `FXD`. `store_before` = the store before the refresh: `catalogs and benched rows at T0, no derivation` = the world's catalogs and benched set in the store at T0, nothing derived yet; `catalogs at T0` = the same; `a derivation at T0` = that store after one good refresh at T0 derived (the lists it derived follow a `:` where a row needs them); `policy rails.anthropic.models naming four aliases` = the first of these, with the policy's `rails.anthropic.models` declaring the four aliases in the `anthropic` lists above; `refresh` = the
leg's good refresh at T0 + 21600 s over the store after the change it names (`ok` = no change;
`GLM intelligence 30 → 48`; `every openrouter price null`; `GLM intelligence null` = its row keeps
coding 70); `rail` = the rail the expected cells read; `lists?` = the rail's derived list per tier;
`undecided?` / `unscored?` / `equals_walked?` as the view says them; the policy's `tiers` block is `policy-default`'s: `score: intelligence`, bands 0.9 / 0.75 / 0.5, cap 3, `tiers.cost` 0.01 · 0 · 5, prior 1 (uptime 100).

| description | store_before | refresh | rail | derived_at? | lists? | undecided? | unscored? | equals_walked? |
|---|---|---|---|---|---|---|---|---|
| a good refresh derives every rail's tiers ⚖ | catalogs and benched rows at T0, no derivation | ok | openrouter | T0 + 21600 s | heavy V4 · standard V41, V4 · light GLM, V41, V4 | none | none | heavy true · standard true · light true |
| the feed moves, the lists move with no commit ⚖ | a derivation at T0 | GLM intelligence 30 → 48 | openrouter | T0 + 21600 s | heavy GLM, V4 · standard GLM, V41, V4 · light GLM, V41, V4 | none | none | heavy true · standard true · light true |
| a tier with no priced candidate is undecided and keeps its last derived list ⚖ | a derivation at T0: heavy V4 · standard V41, V4 · light GLM, V41, V4 | every openrouter price null | openrouter | T0 + 21600 s | heavy V4 · standard V41, V4 · light GLM, V41, V4 | heavy, standard, light | none | heavy true · standard true · light true |
| a benched candidate with no value on the score axis is in no list and is named ⚖ | catalogs at T0 | GLM intelligence null | openrouter | T0 + 21600 s | heavy V4 · standard V41, V4 · light V41, V4 | none | GLM | heavy true · standard true · light true |
| the anthropic rail's candidates are the policy's ids ⚖ | policy rails.anthropic.models naming four aliases | ok | anthropic | T0 + 21600 s | heavy FXD · standard FXC, FXD · light FXB, FXC, FXD | none | none | heavy true · standard true · light true |

Legend: as that table, for `policy rails.anthropic.models naming four aliases` and a good refresh at T0 + 21600 s; the view also holds `anthropic/claude-fxd-0.9`, intelligence 50, list price out $2.5 / in $0.5 per 1M; `held` = the versions held at the refresh.

| description | held | lists? | unscored? |
|---|---|---|---|
| nothing held: the newest version places the family | none | heavy FXD · standard FXC, FXD · light FXB, FXC, FXD | none |
| the newest version held: the older score moves the family, here off heavy ⚖ | claude-fxd-1-0 | heavy FXC · standard FXD, FXC · light FXB, FXD, FXC | none |

(With `claude-fxd-1-0` held FXD scores 50 at $2.5. The rail's top is FXC's 60, so heavy needs 54, standard 45 and light 30; the prices are FXB $2, FXD $2.5, FXC $3.)

#### The codex candidates

The `codex` rail's candidates are the ids of the codex catalog view ([GW-CATALOG-CODEX](catalog-codex.md#gw-catalog-codex)) with visibility `list` and state `eligible` ([GW-CATALOG-CODEX-CANARY](catalog-codex.md#gw-catalog-codex-canary)), each as `codex/<id>`. The ids of the policy's `rails.codex.models` are no candidates and order nothing; the loader still requires the key (unverified — expected, no row).

⚖ Every listed, eligible id is a candidate, older generations included: the score, the price and the cap choose among them, as on the priced rails. The alternative, the newest eligible id of each family, was not taken: the vendor's answer names no family, so the gateway would have to guess one from the spelling of the id.

⚖ While the view holds no snapshot (its `fetched_at` is `null`) the rail is held, as `opencode` is without its catalog. The alternative, falling back to the policy's list, would keep a second copy of the ids that goes stale unseen.

⚖ Before it reads the view, the derivation makes [GW-CATALOG-CODEX](catalog-codex.md#gw-catalog-codex)'s own read of the record, as a codex canary admission does, so the candidates never wait for someone to open the view. That read is of the gateway's store and sends nothing to the vendor (unverified — expected, no row).

⚖ A change of the eligible ids reaches the lists at the next good refresh of either catalog leg, at most one refresh interval later (unverified for the Go leg — expected, no row). The alternative, a derivation at every canary verdict, would add a second trigger for a list that moves a few times a month.

A Go id is left to a subscription only when its twin is a codex *candidate*: a listed codex id that is not `eligible` hides no Go id (unverified — expected, no row).

**World: [`policy-codex`](../worlds/README.md#policy-worlds) · [`wire-codex`](../worlds/README.md#policy-worlds) · [`codex-canary`](../worlds/README.md#policy-worlds)**, with the [tier derivation's world](../worlds/README.md#the-tier-derivation-world)'s hand-written view.

Legend: every row is one good openrouter refresh at T0 + 21600 s, which derives. The hand-written view also holds five `openai/` rows, as intelligence · list price out / in per 1M: `m-a` 60 · $40 / $8; `m-b` 54 · $10 / $2; `m-c` 47 · $5 / $1; `m-o` none · $12 / $2.4; `fixture-model` 80 · $1 / $0.2. `policy_ids` = the ids of the policy's `rails.codex.models`, the same in every tier. `view` = the codex view's rows at the refresh, as `id · visibility · state`, the snapshot's `fetched_at` T0 and no newer record on file; `none` = no record was ever parsed. `derivation_before` = what is derived before the refresh (`none`, or the codex rail's lists). `m_o_score` = the intelligence of `m-o` at the refresh (`none` = the row carries no value). `lists?` = the codex rail's derived lists; `undecided?` / `unscored?` = as the view says them; `no codex rail` = the derivation's `rails` has no `codex` key, and the other two cells are then `—`. In `derivation_before`, `lists?` and `unscored?`, `m-x` stands for the policy id `codex/m-x`. The policy's `tiers` block is bands 0.9 / 0.75 / 0.5, cap 3, `tiers.cost` 0.01 · 0 · 5; an `eligible` id has one clean judged ride, an `excluded` one a struck canary inside its cooldown, a `candidate` one no ride. No id has `min_rides` (5) judged rides, so the clean rate is the prior 1.0 for all and the price orders them. With `m-a` a candidate the rail's top is 60: heavy needs 54, standard 45, light 30.

| description | policy_ids | view | derivation_before | m_o_score | lists? | undecided? | unscored? |
|---|---|---|---|---|---|---|---|
| the listed, eligible ids are the candidates, not the policy's ⚖ | codex/fixture-model | m-a · list · eligible, m-b · list · eligible, m-c · list · eligible | none | none | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | none | none |
| a listed id that has not had its clean turn is no candidate | codex/fixture-model | m-a · list · eligible, m-b · list · candidate, m-c · list · eligible | none | none | heavy m-a · standard m-c, m-a · light m-c, m-a | none | none |
| an excluded id is no candidate | codex/fixture-model | m-a · list · eligible, m-b · list · excluded, m-c · list · eligible | none | none | heavy m-a · standard m-c, m-a · light m-c, m-a | none | none |
| an id the vendor hides leaves the lists, though it once rode clean ⚖ | codex/fixture-model | m-a · list · eligible, m-b · hide · eligible, m-c · list · eligible | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | none | heavy m-a · standard m-c, m-a · light m-c, m-a | none | none |
| an id the account no longer lists leaves the lists | codex/fixture-model | m-a · list · eligible, m-c · list · eligible | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | none | heavy m-a · standard m-c, m-a · light m-c, m-a | none | none |
| an eligible id without a score is named and in no list ⚖ | codex/fixture-model | m-a · list · eligible, m-b · list · eligible, m-c · list · eligible, m-o · list · eligible | none | none | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | none | m-o |
| an older id with a score competes, and the cap drops the dearest ⚖ | codex/fixture-model | m-a · list · eligible, m-b · list · eligible, m-c · list · eligible, m-o · list · eligible | none | 52 | heavy m-b, m-a · standard m-c, m-b, m-o · light m-c, m-b, m-o | none | none |
| no eligible id: every tier is undecided and keeps its last derived list ⚖ | codex/fixture-model | m-a · list · candidate, m-b · list · candidate | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | none | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a | heavy, standard, light | none |
| no codex snapshot: the rail is held, the policy's list stands in for nothing ⚖ | codex/fixture-model | none | none | none | no codex rail | — | — |

Legend: as that table, for `policy_ids` `codex/fixture-model`, `m-o` without a score and nothing derived before. `snapshot` = the codex snapshot the store holds, with the ids it lists; `record` = the `codex-models` record on file; each id's outcomes hold one clean judged ride, so each id is `eligible` once the view lists it. No `GET /catalog/codex` is made before the refresh at T0 + 21600 s.

| description | snapshot | record | lists? |
|---|---|---|---|
| a newer record is read by the derivation itself, with nobody opening the view ⚖ | m-a, m-c, all `list`, fetched T0 | m-a, m-b, m-c, all `list`, fetched T0 + 21000 s | heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a |

#### An axis a role names

Legend (the tier derivation world, as in §The derivation at a refresh): `store_before` = `policy rails.anthropic.models naming four aliases`, as in that table. `refresh` = the leg's good refresh at T0 + 21600 s, after the change it names. `ok` = no change, and no role names an axis. `reviewer coding_agent, FXA … FXD 80 / 60 / 40 / 20 in Claude Code` = the policy's `roles.reviewer.score` is `coding_agent`, and the hand-written view's rows for the four aliases carry `coding_agent` 80, 60, 40 and 20, each with `coding_agent_name` `Claude Code`. `reviewer intelligence` = the policy's `roles.reviewer.score` is `intelligence`, the block's own axis. The aliases' list prices are the world's (out $1 / 2 / 3 / 4). `lists?` = the rail's derived list per tier, as in that table (`rails.anthropic.tiers` as `heavy · standard · light`). `axes?` = `rails.anthropic.axes` (`{}` = empty; `coding_agent: <lists>` = that axis's `tiers` in the same order, with its `unscored` and its tiers' `equals_walked`).

| description | store_before | refresh | lists? | axes? |
|---|---|---|---|---|
| no role names an axis: axes is empty ⚖ | policy rails.anthropic.models naming four aliases | ok | heavy FXD · standard FXC, FXD · light FXB, FXC, FXD | {} |
| a role's axis is derived beside the block's ⚖ | policy rails.anthropic.models naming four aliases | reviewer coding_agent, FXA … FXD 80 / 60 / 40 / 20 in Claude Code | heavy FXD · standard FXC, FXD · light FXB, FXC, FXD | coding_agent: heavy FXA · standard FXA, FXB · light FXA, FXB, FXC; unscored none; equals_walked true on every tier |
| a role naming the block's own axis adds nothing ⚖ | policy rails.anthropic.models naming four aliases | reviewer intelligence | heavy FXD · standard FXC, FXD · light FXB, FXC, FXD | {} |

#### The walked list is the derived one

| description | store_state | equals_walked? |
|---|---|---|
| after the cut-over every tier equals what the admission walks ⚖ | a derivation at T0 | true on every tier |

Legend: `store_state` = the store when `GET /catalog/tiers` is read (`a derivation at T0` as in §The derivation at a refresh); `equals_walked?` = the view's `equals_walked` per tier of every derived rail.

#### The derivation as series

Legend (the tier derivation's world, as in §The derivation at a refresh): `store_before` = the store before the refresh (`catalogs and benched rows at T0, no derivation` = the world's catalogs and benched set in the store at T0, nothing derived yet; `empty store` = no OpenRouter snapshot); `refresh` = the OpenRouter leg's refresh at T0 + 21600 s (`ok`; `GLM intelligence null` as in §The derivation at a refresh; `openrouter leg fetch-failed` = the MCP answers 503); `series` = the sample lines read from the leader's `GET /metrics` after the refresh — a cell naming a subset of the family's labels reads every line that carries those labels; `gateway_tier_cell{rail,tier,model,position}` = `1` for each model of the rail's derived list for that tier, `position` from 1 in list order — a model in no list, and a rail with no derivation, has no line; `value?` = the line's value, `absent` = no such line.

| description | store_before | refresh | series | value? |
|---|---|---|---|---|
| a derived list renders one series per model, by position | catalogs and benched rows at T0, no derivation | ok | `gateway_tier_cell{rail="openrouter",tier="light",model="z-ai/glm-5.3-flash",position="1"}` | `1` |
| the list's last model carries the last position | catalogs and benched rows at T0, no derivation | ok | `gateway_tier_cell{rail="openrouter",tier="light",model="deepseek/deepseek-v4-flash",position="3"}` | `1` |
| a model in no list has no series ⚖ | catalogs and benched rows at T0, no derivation | GLM intelligence null | `gateway_tier_cell{rail="openrouter",model="z-ai/glm-5.3-flash"}` | `absent` |
| a rail with no derivation has no series ⚖ | empty store | openrouter leg fetch-failed | `gateway_tier_cell{rail="openrouter"}` | `absent` |

#### What a failed input leaves

Legend: `store_before` = the store before the refresh (`a derivation at T0` = a good `openrouter-catalog`
refresh at T0; `benched rows present, no Go catalog` = the same world with no Go catalog snapshot;
`empty store` = no OpenRouter snapshot); `refresh` = the OpenRouter leg's refresh (`ok`;
`fetch-failed` = the MCP answers 503) at T0 + 21600 s, or, for the restart, none — a new gateway on
the same store at T0 + 3600 s; `lists?` = the view's rails (`none` = no rail; `the T0 lists` = the
rails as the derivation at T0 served them; `opencode: none; the other rails derived` = no `opencode`
rail, the `anthropic` and `openrouter` rails present); `derived_at?` = the view's `derived_at` (`none` = null: no derivation).

| description | store_before | refresh | derived_at? | lists? |
|---|---|---|---|---|
| no benched rows, no derivation | empty store | openrouter leg fetch-failed | none | none |
| a failed refresh keeps the last good derivation | a derivation at T0 | openrouter leg fetch-failed at T0 + 21600 s | T0 | the T0 lists |
| one rail's input missing holds that rail only ⚖ | benched rows present, no Go catalog | ok | T0 + 21600 s | opencode: none; the other rails derived |
| the derivation survives a restart | a derivation at T0 | none (restart at T0 + 3600 s) | T0 | the T0 lists |

#### The manual rows on the derivation

Legend: As §The derivation at a refresh; `file` = the file `GATEWAY_BENCHMARKS_MANUAL` names (`none` = unset); `manual_row` = its one
row — `FXE = 90` is `{id: anthropic/claude-fxe-1.0, intelligence: 90, source_url: https://bench.example/fx,
read_at: 2027-01-10, note: fx}`, `FXD = 95` the same for `anthropic/claude-fxd-1.0` (a row the feed
carries), `no source` a row without its `source_url`, `—` = no file, so no row; the policy declares the alias `claude/fxe`
beside `FXA` … `FXD`, and the feed has no row for it; `anthropic_heavy?` = the anthropic rail's
derived heavy list with the score behind each id; `manual?` = the view's `manual` (`used` · `retired`
· `refused`, `none` = empty).

| description | file | manual_row | anthropic_heavy? | manual? |
|---|---|---|---|---|
| the derivation scores a manual row for an alias the feed lacks ⚖ | a file | FXE = 90 | claude/fxe 90 | used anthropic/claude-fxe-1.0 · retired none · refused none |
| a row the feed carries is reported retired and does not score ⚖ | a file | FXD = 95 | claude/fxd 80 | used none · retired anthropic/claude-fxd-1.0 · refused none |
| no file, no manual rows | none | — | claude/fxd 80 | used none · retired none · refused none |
| a malformed file is refused whole and the derivation runs without it ⚖ | a file | no source | claude/fxd 80 | used none · retired none · refused naming source_url |

#### The view's shape (tiers)

The view carries exactly the keys `catalog.schema.json` requires of `tiers_output`, no key more and none fewer.

Legend: `shape?` = `exactly the schema's required keys` when the view's top-level keys equal the `required` set of `tiers_output`; else what the cell says; `state` = the store when the view is read (`a derivation at T0` = a good refresh's derivation held; `empty store` = no OpenRouter snapshot and no derivation, and the view then answers with `derived_at` null and no rails).

| description | state | shape? |
|---|---|---|
| the view's shape is the schema's | a derivation at T0 | exactly the schema's required keys |
| no derivation is an empty view, never an error | empty store | `derived_at` null, no rails |

#### Named gaps — the tier evidence

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a list dollar is not a window dollar | the `anthropic` and `codex` rails | ordered at the list price | the vendor's window burns faster per list dollar on some models (the design's F5: Fable about 1.6–1.9× Opus); no per-model multiplier is built — the seat measures it from a week of usage-scope readings (#2977) |
| ⚑ gap: coding / agentic unused | `tiers.score: coding`, or a role's `score: coding` | loads and derives over no value: the feed gives `coding` and `agentic` on none of its rows | Artificial Analysis retired its Coding and Agentic indices (null on all 274 rows of the feed's answer of 2026-12-23). The axis that measures code is `coding_agent` ([§The coding-agent axis](#the-coding-agent-axis)). It scores only rows measured in the cell's harness: 36 of the 269 benched ids carry a coding-agent score, and one of them (`z-ai/glm-5.3`) is measured in `OpenCode`. So no single axis covers every benched row, and nothing combines them. |
| ⚑ gap: a Go-only id spelling joins nothing | `gemini-4-argon-contributor`, `muse-spark-1.3-contributor`, `hy3`, `hy4-preview`, `qwen3.8-flash`, `space-bunny` | unbenched (9 of 29 listed Go models) | the vendor's `-contributor` / `-preview` suffixes and bare family ids have no AA spelling; a per-id alias would be a table, which the ruling forbids |
| ⚑ gap: the strike overhead is unmeasured | a failed ride | `tiers.cost.strike_overhead_usd` 0: the order is price over clean rate | the reviewer round + the coordinator re-entry a failed ride costs ride the subscription (no per-token price) — the term has a home and no measurement |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-MODEL-TIERS.md"

</details>

### GW-RAIL-CHOICE

*The gateway chooses between `openrouter` and `opencode-go` for one model on equal terms*
(operator acceptance 2026-10-19, homelab#2743: every bad OpenRouter provider filtered out first —
fp8 vs fp8, tool-call support, uptime — then price per CLEAN ride, a failed provider relaunched
transparently). Split from [GW-MODEL-TIERS](#gw-model-tiers) (the derivation) 2026-11-06 ⚖. When the
admission's tier names ONE model on two of the role's allowed rails — a
[twin](../glossary.md#twin) (`same_model`, one rule, no table): two DIFFERENT policy ids whose tails
agree once the rail prefix (`opencode-go/`, `codex/`, …) and a `:variant` are stripped and the tail
after the vendor's `/` is read in the AA spelling (`-N-N` ↔ `-N.N`); a vendor is kept, never
stripped — when BOTH ids carry one the vendors must agree, and a Go id carries none, so it twins any
vendor's spelling of its tail; an id is not its own twin; a `claude/` alias names a family, never a
model, and twins nothing — the walk's rail order puts the rail whose twin cell costs less per
[clean ride](../glossary.md#cost-per-clean-ride) FIRST, with that twin at the head of its list;
everything else about [GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit)'s walk stands (the other
rail is still walked when the first yields nothing; the tier's lists decide which models exist —
the choice never adds one). Each twin's standing: the Go cell at the
[Go price](../glossary.md#go-price), its window or its catalog standing holding it (`headroom` — a
window at its threshold or a 429 cooldown; `not-in-catalog`); the openrouter cell at its SELECTED
endpoint's price — the floors, the entry canary, the task's strikes and the cooldowns applied as
[§Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto) does
(`no-eligible-endpoint` when nothing is left to price: no cell has passed the canary, or none
clears the floors); each over the cell's clean-ride rate. A twin struck for the task is the retry
contract's business, not the choice's (no choice; the walk skips it). Both unpriced → no choice:
the role's order, and the walk's own defer (both twins held, the openrouter twin with no eligible endpoint: `no-eligible-provider`, `retry_after_s` the policy's `defer_retry_s`, 60). The answer carries **`rail_choice: {rail, over,
reason}`** (`null` when no twin) and `gateway_rail_choice_total{model, rail, reason}` counts it
(`model` = the twin's openrouter spelling, the provider families' bound). Reasons: `price` (cheaper
per clean ride and by price alone), `clean-rate` (the measured rate flipped the price order),
`headroom`, `not-in-catalog` (unverified — expected: no row drives it), `no-eligible-endpoint`, and
⚖ `order` — the two twin cells cost exactly the same per clean ride, so the role's rail order
decides and the answer says so (unverified — expected: no row drives an exact tie; the sixth value
of `RAIL_CHOICE_REASONS`, enumerated by both `metrics.schema.json`'s `gateway_rail_choice_total.reason`
and `sessions.schema.json`'s `rail_choice.reason`). A failed-over request bills the serving provider: the failed attempt keeps a request row of its own, naming the provider that failed and its status; the serving attempt's row names the serving provider, and the ride's outcome judges the serving cell
([§Failover](openai-chat.md#failover--before-the-first-byte-only) — the choice does not change it).

**World: [`policy-default` · `openrouter-endpoints`](../worlds/README.md#the-openrouter-endpoints-world)**
(the snapshot of `deepseek/deepseek-v4.1-flash` = **M**, every cell eligible) with the Go catalog
(`catalog-ok` + `docs-ok`, plan `go`). A worker with harness opencode at tier **light** (its rails `[opencode, openrouter]`, in that order): opencode
names `opencode-go/deepseek-v4.1-flash` (**MG**), openrouter `deepseek/deepseek-v4-flash` then M —
M and MG are twins. Go's promise $0.075/M vs deepinfra's $0.42/M, both at the prior rate. T0 = Fri
2027-01-15 08:00:00Z, a Go peak hour.

#### The twin rule

| description | a | b | twins? |
|---|---|---|---|
| a Go id and its openrouter spelling are twins ⚖ | opencode-go/deepseek-v4.1-flash | deepseek/deepseek-v4.1-flash | yes |
| the dotted and the dashed version are twins | opencode-go/claude-haiku-5-5 | anthropic/claude-haiku-5.5 | yes |
| a variant twins its family | inclusionai/ling-3.0-flash:free | inclusionai/ling-3.0-flash | yes |
| two vendors' spellings are not twins ⚖ | deepseek/deepseek-v4.1-flash | other/deepseek-v4.1-flash | no |
| a suffix is not a twin | opencode-go/glm-5.3 | z-ai/glm-5.3-flash | no |
| an alias twins nothing ⚖ | claude/haiku | opencode-go/claude-haiku-5-5 | no |
| the same id is not a twin | deepseek/deepseek-v4.1-flash | deepseek/deepseek-v4.1-flash | no |

#### The rail choice

Legend: `arrange` = the standing before the admission (`the Go window near its share` = a worker
ride on opencode drew in 30M / out 3.2M at T0, a peak hour: 30 × $0.15 × 2 + 3.2 × $0.60 × 2 = $9.00 + $3.84 = $12.84 ≥ the 5h window's threshold 0.80 × its share $16 (20 % of MG's $80 `go` monthly limit) — the window holds the Go cell; `six judged Go rides on MG, one
clean` = rate ⅙: $0.075 ÷ 0.1667 = $0.45/M per clean ride, past deepinfra's $0.42; `the snapshot
trimmed to the ineligible endpoints` = `openrouter-endpoints-ineligible`; `every cell of M candidate`
= every endpoint cell of M still `candidate`: none has passed the entry canary (the production state of 2026-10-20)); `the task's earlier ride struck no-verdict on deepseek/deepseek-v4-flash` = the task already carries a strike on `deepseek/deepseek-v4-flash`, the model beside M on the openrouter rail's light list, and the walk skips a model the task struck; `tier` = the worker's tier (`standard` names MG and
`deepseek/deepseek-v4-flash` — no twin); `rail_choice?` = the answer's `{rail} over {over}:
{reason}` (`null` = no twin; `none` = a defer); `counted?` = the `gateway_rail_choice_total{model=M,…}`
series after (`none` = no series); `reason?` / `retry_after_s?` = the defer's `reason` and
`retry_after_s` (`—` = a dispatch, which carries neither); an openrouter model the snapshot covers with no eligible endpoint defers `no-eligible-provider`, `retry_after_s` = the policy's `defer_retry_s` (60) — sooner than the Go 5h window's lift, and a walk that finds every cell held defers with the hold that lifts first; `decision?` / `rail?` / `model?` = the answer's `decision`, `rail`, `model` (`none` = a defer, which carries no rail or model); the worker's rail order = `opencode`, then `openrouter` (`policy-default`'s `roles.worker.rails`).

| description | arrange | tier | decision? | rail? | model? | rail_choice? | counted? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|
| Go wins with free headroom and an equal clean rate ⚖ | nothing | light | dispatch | opencode | MG | opencode over openrouter: price | rail="opencode",reason="price" 1 | — | — |
| openrouter wins when Go's window is near its share ⚖ | the Go window near its share | light | dispatch | openrouter | M | openrouter over opencode: headroom | rail="openrouter",reason="headroom" 1 | — | — |
| openrouter wins when Go's clean rate is lower ⚖ | six judged Go rides on MG, one clean | light | dispatch | openrouter | M | openrouter over opencode: clean-rate | rail="openrouter",reason="clean-rate" 1 | — | — |
| no eligible openrouter endpoint: Go ⚖ | the snapshot trimmed to the ineligible endpoints | light | dispatch | opencode | MG | opencode over openrouter: no-eligible-endpoint | rail="opencode",reason="no-eligible-endpoint" 1 | — | — |
| no openrouter cell has passed the entry canary yet: Go ⚖ | every cell of M candidate | light | dispatch | opencode | MG | opencode over openrouter: no-eligible-endpoint | rail="opencode",reason="no-eligible-endpoint" 1 | — | — |
| both twins held: no choice, the walk defers with the hold that lifts first ⚖ | the Go window near its share; the snapshot trimmed to the ineligible endpoints; the task's earlier ride struck no-verdict on deepseek/deepseek-v4-flash | light | defer | none | none | none | none | no-eligible-provider | 60 |
| no twin at the tier: the role's order, no choice | nothing | standard | dispatch | opencode | MG | null | none | — | — |

#### The choice survives a failover

Legend: as [§The rail choice](#the-rail-choice); `request_rows?` = the session's request rows as `provider status`; `rides?` = the view's
`rides` of the two cells as `clean / judged`.

| description | arrange | decision? | rail? | rail_choice? | request_rows? | rides? |
|---|---|---|---|---|---|---|
| the choice survives a failover: the ride's rows name the serving provider, its outcome judges that cell ⚖ | the Go window near its share; the openrouter fake's deepinfra answers 500; the consumer reports outcome clean | dispatch | openrouter | openrouter over opencode: headroom | deepinfra 500, atlas-cloud 200 | atlas-cloud 1 / 1, deepinfra 0 / 0 |

#### A preference for the strongest

⚖ An admission that carries `prefer: strongest`
([GW-SESSIONS-ADMIT §The preferred end of the list](sessions.md#the-preferred-end-of-the-list))
makes no rail choice: the choice puts the CHEAPER twin first, and that body asked for the other end
of the list. The role's rail order stands, each rail's list is walked strongest first ([GW-SESSIONS-ADMIT §The preferred end of the list](sessions.md#the-preferred-end-of-the-list); this world's lists carry no score, so from their end), `rail_choice` is
`null` and `gateway_rail_choice_total` counts nothing. Legend: as [§The rail choice](#the-rail-choice);
`prefer` = the body's, `(policy)` when it carries none.

| description | arrange | tier | prefer | decision? | rail? | model? | rail_choice? | counted? |
|---|---|---|---|---|---|---|---|---|
| no preference: the twin's cheaper rail is chosen | the Go window near its share | light | (policy) | dispatch | openrouter | M | openrouter over opencode: headroom | rail="openrouter",reason="headroom" 1 |
| strongest makes no rail choice: the role's order, each list from its end ⚖ | the Go window near its share | light | strongest | dispatch | openrouter | M | null | none |
| strongest with both twins free: the role's first rail, uncounted ⚖ | nothing | light | strongest | dispatch | opencode | MG | null | none |

#### Named gaps — the rail choice

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: the Go rail's quantization is undeclared | a Go cell beside an fp8 openrouter cell | compared as if on equal terms | the vendor states no quantization for its endpoints (checked 2026-10-19); the entry canary is the common yardstick both rails lack today ([GW-CATALOG-OR-CANARY](#gw-catalog-or-canary)'s "the Go rail's canary" row) — a Go cell gets no entry gate, its clean-rate prior is 1.0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-RAIL-CHOICE.md"

</details>
