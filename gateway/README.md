# agent-gateway — the LLM egress gateway island

The agent fleet's LLM egress gateway, rebuilt spec-first as an **island** inside the homelab
monorepo (ADR-139, P2 of `docs/spikes/context-and-autonomy.md`): its own build, specs, tests and
context, nothing shared with the old `argocd/resources/openrouter-proxy/`, which
carries no model traffic any more: every stack rides this gateway, and the old proxy is left with
`POST /report`, the git-token fallback and the token-gated `POST /go-usage-report` ingest on `192.168.40.30:8081` until it is removed (FU-270).

It owns three things: the **credential boundary** (a pod holds a `gws_…` session token, never a
real key), **per-session model resolution** (one model per session, from `policy.json`), and the
four live **rails** — `anthropic` (the operator's Claude subscription OAuth token), `openrouter`
(per-stack keys minted by openrouter-operator), `opencode` (the OpenCode Go key) — and `codex`
(the ChatGPT subscription, `responses` dialect — lit 2026-10-22, listed for every role since
2026-10-23; see §Implementation notes).

## The contract

**The contract is `specs/`** — this README does not restate it.

| Topic | Where |
|---|---|
| Process rules, how rows are gated | [`specs/README.md`](specs/README.md) |
| Terms (session, rail, dialect, harness, credential ref, policy, defer, island) | [`specs/glossary.md`](specs/glossary.md) |
| The spine: launcher → pod env → LLM calls → release | [`specs/use-cases/uc-1-worker-ride.md`](specs/use-cases/uc-1-worker-ride.md) |
| `POST/GET/DELETE /sessions`, the bound pod's env pull `POST /sessions/{id}/env`, the judge's `GET /sessions?task=` (`GW-SESSIONS-*`, `GW-MODEL-RESOLVE`) | [`specs/endpoints/sessions.md`](specs/endpoints/sessions.md) |
| `POST /anthropic/v1/messages` (`GW-RAIL-*`, `GW-CRED-*`), and what a store outage leaves an admitted ride on every data-plane dialect and the control plane (`GW-STORE-OUTAGE`) | [`specs/endpoints/anthropic-messages.md`](specs/endpoints/anthropic-messages.md) |
| `POST /openai/v1/chat/completions`, `GET /openai/v1/models` — the OpenRouter rail and its provider axis (attribution, selection from the endpoint snapshot, request-level failover; `GW-RAIL-OPENROUTER`) | [`specs/endpoints/openai-chat.md`](specs/endpoints/openai-chat.md) |
| `POST /openai/v1/responses` — the codex rail (`GW-RAIL-CODEX`, `GW-CODEX-HEADROOM`, `GW-CODEX-OAUTH`) and its scoped four-boundary capture, `GET /sessions/{id}/capture` (`GW-CODEX-CAPTURE`) | [`specs/endpoints/openai-responses.md`](specs/endpoints/openai-responses.md) |
| `GET /catalog/opencode` — the Go catalog leg: vendor models, prices and per-model plan limits, refreshed every 6 h (`GW-CATALOG-GO`) | [`specs/endpoints/catalog.md`](specs/endpoints/catalog.md) |
| `GET /catalog/openrouter` — the OpenRouter catalog leg: the weekly ranking ∩ AA-benched, each candidate's endpoints, the cells' entry states, the floors' verdict per harness (`pinnable` / `floor`) and the budget-capped entry canary (`GW-CATALOG-OR`; the jail launcher `scripts/canary-entrants.sh` walks the pinnable candidate cells cheapest-first) | [`specs/endpoints/catalog.md#gw-catalog-or`](specs/endpoints/catalog.md#gw-catalog-or) |
| `GET /catalog/anthropic` — the exact Claude version each family is dispatched as, its versions newest first, and who did not run it (`GW-MODEL-VERSION`), and the versions the vendor refused, held until the images' Claude Code changes (`GW-MODEL-REFUSAL`) | [`specs/endpoints/catalog-anthropic.md`](specs/endpoints/catalog-anthropic.md) |
| The tier evidence — the per-(rail, tier) model lists the admission walks, derived by the gateway at every good catalog refresh from the evidence in its own store, ordered by cost per clean ride (the openrouter model's selected endpoint, the Go plan's discounted price), the manual benchmark rows for a model the feed lacks (the optional `GATEWAY_BENCHMARKS_MANUAL` file, self-retiring), the evidence-age gauge `TierEvidenceStale` reads; git keeps only the policy's `tiers` block; the admission's rail choice between a model's twin cells (`GW-MODEL-TIERS`) | [`specs/endpoints/catalog.md#gw-model-tiers`](specs/endpoints/catalog.md#gw-model-tiers) |
| `GET /catalog/tiers` — the runtime derivation: after every good catalog refresh the gateway derives the per-(rail, tier) lists from its own store (the benched rows, the Go price, the selected endpoints, the manual rows in the optional `GATEWAY_BENCHMARKS_MANUAL` file, the policy's `tiers`), keeps the last good one across restarts, and shows it with the evidence behind each id and whether it equals the list the admission walks — the admission walks the derivation itself (`GW-MODEL-TIERS`) | [`specs/endpoints/catalog.md#the-derivation-at-a-refresh`](specs/endpoints/catalog.md#the-derivation-at-a-refresh) |
| `python -m agent_gateway git-broker` — the git credential broker, a second process in this image: `GET /git-token` and `GET /loop-git-token` hand a loop pod or a ride the GitHub token of its own namespace, read from labelled Secrets in `agent-coordinator` (`GW-GIT-BROKER`); the gateway process itself serves neither route | [`specs/endpoints/git-broker.md`](specs/endpoints/git-broker.md) |
| `GET /metrics` (`GW-METRICS`), `GET /healthz` · `GET /livez` (`GW-HEALTH`), the store's two backends (`GW-STORE`), the one leader that runs the background loops (`GW-LEADER`) | [`specs/endpoints/metrics.md`](specs/endpoints/metrics.md), [`specs/endpoints/health.md`](specs/endpoints/health.md) |
| Role × service access inventory (`GW-ACCESS`) | [`specs/access.md`](specs/access.md) |
| Fixture worlds (the test policy, fake upstream behaviours) | [`specs/worlds/`](specs/worlds/) |
| Evidence (`devbox run evidence` after a run; gitignored): the pinned tool's per-rule fragments + `evidence.json` + `digest.md`, and the run's one-file **Allure report** (`devbox run report`, open `allure-report-single/index.html`) | `allure-evidence/`, `allure-report-single/` |
| **The browsable site** — this README + `specs/` with each rule's decision tables joined to the run's evidence (descriptions link into the report), the fragment transcluded where a table joins nothing, and the Allure report at `report/index.html`; master at the root, PR previews at `/pr-<N>/` (LAN/VPN; `mkdocs.yml`, `scripts/specs-build.sh`, `scripts/specs-publish.sh`, bucket `gateway-specs`) | [`gateway-specs.homelab.teststuff.net`](https://gateway-specs.homelab.teststuff.net) · [`…/report/index.html`](https://gateway-specs.homelab.teststuff.net/report/index.html) |

## Run

```sh
cd gateway
devbox run serve          # uvicorn on :8080; GATEWAY_POLICY=/etc/agent-gateway/policy.json, GATEWAY_DB=/data/gateway.db
```

Environment: `GATEWAY_RELEASE` (the running release — the image tag the deploy pin carries, derived at render by the kustomization; answered as `/healthz` `release` and `gateway_build_info{release}`; unset or not tag-shaped = `unknown`), `GATEWAY_POLICY`, `GATEWAY_DB` (a SQLite path, `:memory:` fail-open if the file is unusable —
logged, and `/healthz` says `db: memory`; or a `postgresql://` URI — the Postgres backend, never failed open: the pod
answers 503 `db-unavailable` on every path until the database answers — GW-STORE), `OPENCODE_GO_API_KEY` (the gateway's own mounted Go
key), `GATEWAY_SELF_URL` (what the pod env points at; defaults to the cluster Service name),
`ANTHROPIC_UPSTREAM` / `OPENROUTER_UPSTREAM` / `OPENCODE_GO_UPSTREAM` (base URLs, overridable for
tests), `CODEX_UPSTREAM` (native backend; no default), `CODEX_SEED_FILE` (ESO-mounted JSON seed; SHA-256-gated import into `GATEWAY_DB`), `CODEX_USAGE_URL` (the account usage endpoint the gateway polls for headroom — GW-CODEX-HEADROOM §Poll; no default), `CODEX_CAPTURE_TASK_PREFIX` (GW-CODEX-CAPTURE's scope; empty = off) / `CODEX_CAPTURE_MAX_BYTES` (262144) / `CODEX_CAPTURE_RETENTION_DAYS` (7), `GATEWAY_CRED_CACHE_S` (300) / `GATEWAY_CRED_NEGATIVE_CACHE_S` (20), `GATEWAY_CONNECT_TIMEOUT_S` (10) / `GATEWAY_READ_TIMEOUT_S` (600: httpx's per-read upstream timeout, and the fixed wall-clock cap on the drain after SIGTERM — GW-HEALTH §The drain on SIGTERM),
`GATEWAY_GO_CATALOG_URL` / `GATEWAY_GO_CONFIG_URL` / `GATEWAY_GO_DOCS_URL` / `GATEWAY_GO_LIMITS_URL` (the Go catalog's four
reads — models.dev, the console overlay, the Go page, the public Go models list — overridable for tests) and `GATEWAY_GO_CATALOG_REFRESH_S` (21600; 0 = no schedule), `GATEWAY_OR_MCP_URL` (the OpenRouter
MCP the catalog's ranking + benchmark reads ride) and `GATEWAY_OR_CATALOG_REFRESH_S` (21600; 0 = no schedule),
`GATEWAY_BENCHMARKS_MANUAL` (the optional manual benchmark rows the tier derivation reads; unset = none),
`OPENCODE_USAGE_URL` (the Go account usage endpoint the gateway polls with its own key — GW-SESSIONS-CAPACITY §Go account headroom, read only when the policy carries `rails.opencode.headroom`; unset under that block = the Go rail answers `quota-unknown`), `GATEWAY_WIRE` (GW-WIRE-PROBE's declarations file; unset = no probe) / `GATEWAY_WIRE_MAX_BYTES` (1048576),
`GATEWAY_LEADER_RETRY_S` (10: seconds between leadership attempts under a `postgresql://` `GATEWAY_DB` — GW-LEADER),
`GATEWAY_PORT` (8080) and `GATEWAY_LOG_LEVEL` (INFO).

Deploy manifests: `argocd/resources/agent-gateway/` (the Service is
`agent-gateway.agent-egress.svc.cluster.local:8080`); image built by
`.github/workflows/gateway-image.yaml`.

### Migrating the PVC store to Postgres (the window)

`python -m agent_gateway migrate --from <sqlite path> --to <postgresql URI>` copies a SQLite store into an
**empty** Postgres database — every table, the codex OAuth record included — in one transaction, moves each
identity column past its largest copied id, then verifies on a fresh connection: the row count of every table
against the source and the codex record read back field for field. Exit 0 only when all of it matches; 1 = a
mismatch, 2 = refused before anything was written (a non-empty target, a source that is not a SQLite file, a
source table or column the target lacks). A copy that fails midway rolls back: the target stays empty, the
verb can be run again. The source is opened read-only. Rows written while it copies are not copied, so run it
in a window with the gateway stopped:

1. Open a maintenance window, then pause ArgoCD's self-heal on BOTH the root `platform` Application and
   `agent-gateway` (`kubectl -n argocd patch applications.argoproj.io <app> --type json -p
   '[{"op":"remove","path":"/spec/syncPolicy/automated"}]'`). Record both `spec.syncPolicy` objects first.
   Both are needed: `agent-gateway` self-heals the Deployment, and the root self-heals the `agent-gateway`
   Application object, so a pause on the child alone is reverted.
2. Merge the switch PR (the Deployment's `GATEWAY_DB` from the `agent-gateway-pg-app` Secret's `uri`, replicas,
   strategy, PDB) while paused. It changes git only. If it merged while auto-sync ran, the pods would start on
   the empty database and admit rides, and step 4 would refuse the non-empty target.
3. Scale the gateway to zero (`kubectl -n agent-egress scale deploy/agent-gateway --replicas=0`). The pod drains
   (open streams finish, up to 600 s); after it exits, nothing writes the PVC.
4. Copy, from a one-shot pod with the running image, the PVC mounted **read-write** (the store is in WAL mode;
   a read-only open can need its `-shm` file) and `GATEWAY_DB` from the Secret:
   `python -m agent_gateway migrate --from /data/gateway.db --to "$GATEWAY_DB"`. Read the per-table lines; stop
   on any `FAIL`, a nonzero exit, or a codex line other than `present, every field equal`. Delete the pod.
5. Restore `agent-gateway`'s sync policy. ArgoCD applies the switch: each pod's `GET /healthz` answers
   `db: "postgres"`, and `gateway_leader` reads 1 on exactly one pod. Then restore the root's sync policy, and
   compare both with the recorded copies.
6. Keep the PVC (and its Longhorn backups) unchanged for **14 days**. It is the rollback: revert the switch PR and
   the gateway runs on the store as it stood at step 3 (rides written to Postgres since are lost). Delete it
   after the 14 days by removing `pvc.yaml` from the kustomization (the app prunes).

Production ran this on 2026-12-14 (#4475, PR #4532): 59 s of downtime, 15 tables and the codex record verified. The old volume was deleted 2027-01-01 (step 6).

## Test

```sh
cd gateway
devbox run ci             # THE gate: uv sync --frozen, ruff, pytest (+ evidence), spec gate, the join + hygiene ratchets, evidence render, the Allure report, specs-build + lychee
devbox run join-ratchet -- --write-baseline     # after a FULL green run: re-record scripts/spec-join-baseline.json (lines only ever go down)
devbox run hygiene-ratchet -- --write-baseline  # likewise scripts/spec-hygiene-baseline.json (identities, not counts)
devbox run specs-site-e2e # the rendered site in the pinned playwright image: diagrams render, flowchart node links navigate (docker)
devbox run test -- -k admit   # one table
devbox run evidence       # after a test run: allure-results/ → allure-report-single/index.html + allure-evidence/ (evidence.json, digest.md, <RULE>.md, allure-results/)
devbox run specs-build    # the site as CI publishes it (specs-site/, joined tables + report/index.html) — open specs-site/index.html
```

Every test module is a decision table (`@pytest.mark.parametrize(..., ids=[row descriptions])`
with the same table in the module docstring) under one `@rule("GW-…")` marker, which fails at
collection when `specs/` has no such heading. The plugin in `tests/conftest.py` writes
`evidence/evidence.json`; `scripts/spec_gate.py` couples requirement headings ⇄ schema
`x-requirements` ⇄ evidence rows; `scripts/spec-join-ratchet.py` and `scripts/spec-hygiene-ratchet.py`
hold the spec ⇄ test join (five codes per rule) and the report-hygiene identities flat against
their committed baselines through the pinned wheel's own join (`specs/README.md` §Rules names
the gate in full); `scripts/evidence_render.py` renders the per-rule tables.
Every run also writes raw **Allure** results (`allure-results/`, pyproject `addopts`) in the
oracle-fleet conventions' shape (ADR-156 — one portable process): `rule()` sets story == rule ID
(epic = spec page, feature = section, a link to the anchor), every case names its world
(`world()` → the `world` label; a rule-labelled case without one fails), and its steps read
`Given:` / one `When:` / `Then:` per claim (a `verdict: …` JSON with expected/actual under each),
with every gateway and fake-upstream exchange attached under the step it supports;
`environment.properties` stamps `git.commit` (the head sha — the pinned snippets key), policy sha256, timestamp and
`artifact=pr-head (not the built image)`. `devbox run evidence` (`scripts/gateway-evidence.sh`,
snippets pin in `scripts/lib/snippets.sh`) turns them into the reviewer's pack, joining each spec
page's tables (`--spec`) where the tool can parse them; CI publishes the pack to the `gateway-specs`
bucket (`scripts/evidence-publish.sh`, `evidence/<pr-N|branch>/<sha>.tar.gz` — never an Actions
artifact: the org's included Actions storage is 2 GB). The same run's single-file Allure report
(`scripts/allure-report.sh`) is what every row links into: `scripts/specs-build.sh` rewrites each
joined rule's staged page (`allure-evidence --spec-page-out`) and ships the report beside the site
at `report/index.html` (`scripts/lib/site.sh` names the URL; `scripts/specs-publish.sh` gzips it);
`evidence_render.py` keeps only `evidence/evidence.md` + its `evidence-render: BEGIN/END` log block.
`GATEWAY_SPECS_OPTIONAL=1` lets the rule check + gate skip with a warning when `specs/` is absent
(only for a checkout that carries the service half alone — CI never sets it).

The test policy `tests/fixtures/policy-default.json` must stay **byte-identical** to
`specs/worlds/policy-default.json` (the gate checks it when both exist). Model ids live only in
policy files — never in code (`GW-MODEL-RESOLVE`): the policy spells its ids
`claude/<alias>`, `opencode-go/<id>` and bare openrouter ids and the gateway derives
the wire id by stripping the rail prefix. The deployed policy
(`argocd/resources/agent-gateway/policy.json`, generated into the `agent-gateway-policy`
ConfigMap by a hash-suffixed configMapGenerator, so an edit rolls the pod) carries the same shape; a
`GW-MODEL-RESOLVE` row loads it through the same loader and checks its anthropic ids against the
ids the `policy-codex` world names. **A key NEW to the loader lands in a second PR, after the image that reads it
is deployed** — the ConfigMap rolls on sync, the image only after the deploy auto-bump (~10 min
behind), and the loader refuses unknown keys by design (`_keys`): #2810 shipped `canary.backoff_s`
beside its parser and the old image crash-looped the single Recreate replica for the whole gap
(2026-10-22 06:55–07:0xZ). Values of known keys roll freely. Its rails' tier LISTS order nothing: `GW-MODEL-TIERS` derives the lists the admission walks at
every good catalog refresh from the gateway's own store under the policy's `tiers` block (git keeps
only those numbers); the `anthropic` list declares that rail's candidates, the `codex` rail's come from its catalog view, and the
priced rails' lists are left for the post-launch policy edit (homelab#3305) — no snapshot is
committed or mounted for the derivation.

## KPIs

The gateway's own numbers, each with a target. Each is a recorded series in the
`agent-gateway-kpi` group of `argocd/resources/agent-gateway/prometheusrule.yaml`. An alert
(`triage: dig`) fires when a series has been under its target for an hour; the deep dig reads
it, and its finding is an input of the island's intake sitting.

| KPI | series | target | when named (7 d to 2026-11-24T05:13Z) | alert |
|---|---|---|---|---|
| real requests answered without a 5xx | `gateway:real_requests_success:ratio_7d` | at least 0.99 | 1 (0 of 7 020) | `GatewayRequestSuccessBelowTarget` |
| session requests dispatched, the prober's left out | `gateway:sessions_dispatched:ratio_7d` | at least 0.90 | 0.963 (534 of 554) | `GatewayDispatchShareBelowTarget` |

A series has no sample while its floor is not met (200 real requests, 50 session requests, in
the 7 d). A target moves in the rule and in this table in one PR.

The requests share reads slightly high after pod rolls: a `gateway_requests_total` series is born at its first sample, and `increase()` does not count that sample. The sessions share did too until `gateway_sessions_total` rendered from `0` (`GW-METRICS`): when named, the 7 d held 23 gateway pods; 4 deferred and 58 dispatched session requests were uncounted, so the dispatched share was about 0.961 with them, and no 5xx series existed at all.

## Implementation notes the specs do not state

- The OpenAI dialect is served under `/openai/v1/*` (the contract) **and** `/api/v1/*` (the
  OpenRouter-shaped alias): goose computes `$OPENROUTER_HOST/api/v1/…` and opencode's provider
  baseURL is `<host>/api/v1` today (`agents/agent-session.sh`), so the alias is what those
  harnesses reach if a launcher keeps today's wiring. One handler set, two prefixes.
- The store's Postgres leg in the suite (`tests/_pg.py`) starts one throwaway server per pytest process
  from this devbox's `postgresql` package; outside the devbox the run fails (never skips) for want of
  `initdb`.
- The codex rail keeps its OAuth record in the store `GATEWAY_DB` selects (Postgres in production); `CODEX_UPSTREAM` and
  `CODEX_SEED_FILE` enable the executable's native backend. The mounted seed is imported only
  when its content hash changes; rotations and recovery markers stay in that store.
  The seed is minted by the repo root's `scripts/codex-seed-bootstrap.sh` (`devbox run codex-seed` there — the
  gateway's OWN device login, never the jail's; runbook §Enrol the gateway's own Codex login).
  The deployed policy declares the rail since 2026-10-22 (the explicit canary cell, `prober` only);
  since 2026-10-23 every role lists it — subscriptions go to all roles, and the walk's harness
  follows the cell (`specs/endpoints/sessions.md` §The harness follows the cell), so a ride reaches
  it without an explicit harness. Headroom comes from two gateway-owned producers: the
  usage poll (`CODEX_USAGE_URL`) and the `x-codex-*` headers of every relayed answer
  (GW-CODEX-HEADROOM §Upstream headers). Native-CLI evidence lives in `experiments/codex-rail/`.
- The `upstream-slow` world is clock-faked (the fake transport raises `ReadTimeout`), so the
  `upstream-timeout` rows prove the 504 mapping, not the 600 s budget itself (specs: `🚧 WIP`).
