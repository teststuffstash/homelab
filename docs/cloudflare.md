# Cloudflare — the public edge (zones, ingress capability, observability)

`teststuff.net` lives on Cloudflare and Cloudflare is the homelab's **public edge**: DNS, the
tunnel transport, the WAF, and the edge-analytics source. What began as "reach Home Assistant
from the phone" (2026-06) is now a platform capability (ADR-101). Status snapshot:

| Leg | Status |
|---|---|
| Zone on Cloudflare (NS cutover, ACME DNS-01 swap) | ✅ LIVE 2026-06-06 (§History) |
| Remote access `ha.teststuff.net` — tunnel + client-cert mTLS | ✅ LIVE, phone-verified (§Remote access); a **PublicRoute claim since 2026-10-26** (consumer #2) |
| **PublicRoute XRD** (ADR-101) — public ingress as a claim | ✅ **BUILT + ARMED 2026-08-08**; consumers: the two minutark claims (oracle-iac) + `ha.teststuff.net` (2026-10-26, the retrofit — §Remote access) (§PublicRoute) |
| Observability — read token, GraphQL, cloudflared metrics | ✅ LIVE (§Observability) |
| Full-LAN remote access | Not Cloudflare — WireGuard on OPNsense (ADR-090) |

The *why* behind the June decisions is condensed in [`adr.md`](adr.md) (ADR-050…054); the
capability decision chain is ADR-101. Live IDs: account `07b08646b26bb43cd3073826f43b73da`;
zones `teststuff.net` = `6b63f95592a9e036f8b8f6934511d321` (**Free** plan),
`eid-demo.com` = `e0f1153fa0a3eb3b1a8ed898f2ec8851` (Pro, currently record-less).

## PublicRoute — public ingress as a platform capability (ADR-101, FU-039)

A stack claims `{hostname, backend}`; the composition renders a **per-claim Cloudflare Tunnel**
(deliberately sidestepping the singleton remote-config contention), the tunnel config, a proxied
CNAME via a provider-terraform `Workspace` (the Garage-bucket donor shape, ADR-076), and the
`cloudflared` Deployment in the claim's namespace (digest-pinned, restricted). **Subtree
enforcement fail-louds in the composition template**: a claim can only create
`*.<its-namespace>.teststuff.net` (a platform-owned namespace excepted — §Zone classes). The XRD
is the privilege boundary — claims never see a Cloudflare credential.

**The connector, every claim (2026-10-26):** at least **two** replicas — a floor in the template,
not an XRD `minimum` (that would strand stored composites, gotcha 5), so a claim's `replicas: 1`
is a no-op the stack can drop — spread across nodes (hostname topology spread, `ScheduleAnyway`);
`--metrics` on the named port `metrics` (:2000, scraped by the `cloudflared` PodMonitor in every
namespace — §Observability); a readiness probe on `/ready`, which answers 200 only once a tunnel
connection is **registered**, and a `RollingUpdate` of `maxSurge: 1, maxUnavailable: 0`, so a
rollout (every Renovate cloudflared bump) replaces one replica at a time and only after the new
one is connected — Cloudflare's own ask in its 2026-10 upgrade notice; a generous liveness probe
on the same path. Before this, the composition's connector had no probe at all and the oracle
claims ran one replica, so every restart darkened their hostname.

Files: `argocd/resources/publicroute/{xrd,composition}.yaml` (+ `example-claim.yaml.example` for
the shape), app `argocd/platform/publicroute.yaml`, provider secret
`argocd/resources/cf-api-proxy/externalsecret.yaml` (the ingress-write token lives with the proxy since
the 2026-08-09 custody move; the reconciler holds no Cloudflare credential).

**Built mechanism — per-route profile classes (built #1303–#1307, merged into goal/1302-public-edge 2026-09-02):** every shipped public hostname is one of two kinds, and the claim says which via the REQUIRED `.spec.profile` field (`consumer` | `api` — no default on the object, the 2026-07-16 API-server-stamp lesson). The composition fans out class-appropriate edge defaults the way ADR-101's zone classes fan out zone defaults. Glossary rows for the profile names: [`docs/glossary.md`](glossary.md) (FU-163, coining commit).

**Consumer profile** (`consumer`): browser-facing routes. Edge caching defaults on (`respect_origin` via the `http_request_cache_settings` phase ruleset — origin cache-control if present, Cloudflare's default edge TTL if not; the "1h default" the first cut promised is not an API mode: `respect_origin` takes no `default`, error 20107 on the first live apply 2026-09-03), and `browser_ttl` is `respect_origin` too — browsers get the origin's max-age, not the zone's 4 h Browser Cache TTL (oracle-iac#613); RUM/client telemetry (Web Analytics) auto-installs the JS beacon for the route; challenge-shaped mitigations (captchas, managed challenges) are legal — the zone's `http_request_firewall_managed` phase runs normally for these routes. Rendered by the composition when `.spec.profile = "consumer"` (or absent on v1alpha1 claims, which default to consumer-class rendering for backwards compatibility).

**API profile** (`api`): machine-facing routes. Per-IP rate limiting ON (`http_ratelimit` phase ruleset, `characteristics = ["cf.colo.id", "ip.src"]`, **period 10 s, `mitigation_timeout` 10 s** — the Free plan's only entitled values, and `cf.colo.id` is required by the API (gotcha 6); threshold from `.spec.rateLimit.threshold`, platform default 1200/min, bounds 60–6000, enforced as ⌈threshold/6⌉ requests per 10 s window, so 1200/min means a burst cap of 200 per 10 s from one IP); a limited/rejected request answers a structured 429 JSON body (`{"success":false,"errors":[{"code":10429,"message":"rate limit exceeded"}],"messages":[],"result":null}`) a machine client can parse — SERVED on the Free zone — verified live 2026-09-03 (homelab#1334 check 1: 97 of 300 burst requests answered 429 with exactly this body and `Retry-After: 10`, the mitigation timeout; Cloudflare's docs list custom responses as Pro+ — the API accepted and the edge served it regardless). NO challenge-shaped mitigation can reach an api route: a Skip rule in the zone's **`http_request_firewall_custom`** phase (a products/phases Skip is a WAF custom rule — the managed phase refuses it, gotcha 6) skips products `["bic", "securityLevel", "uaBlock"]` and phases `["http_request_sbfm", "http_request_firewall_managed"]` for the route. CORS/preflight edge-owned via claim fields (`.spec.origins`): the edge enforces the allow-list (a preflight from an origin outside it is rejected at `http_request_firewall_custom` with a 403 — a rule in the SAME ruleset as the Skip, one entry point per phase; the body is Cloudflare's block page, **not** structured JSON: a custom response is not entitled in this phase on Free, corrected 2026-09-17 with FU-206, gotcha 8 — the shape had never been applied, the live claim carries no `.spec.origins`) and sets `Access-Control-*` response headers (`http_response_headers_transform`, `action = "rewrite"`). An **allowed** `OPTIONS` reaches the origin, which answers the preflight — the Ruleset Engine cannot synthesize a 2xx, so an edge-terminated 204 would need a Worker/Snippet plus a cf-api-proxy allowlist entry (deliberately not in scope for Goal #1302). ⚠ `cors_headers` reflects `.spec.origins` into `Access-Control-Allow-Origin` with **no `Vary: Origin`** — inert today because the api profile renders no cache rule, but a constraint on whoever ever adds one to the api branch.

**Profile-agnostic default, ruled 2026-09-03 (ADR-123), BUILT 2026-09-17 (FU-206):** a backend's [operational paths](glossary.md) (`/metrics`, `/healthz` and their subpaths) are non-public on every PublicRoute, both profiles. Two legs, because the edge one is a scarce per-zone resource:

- **Connector leg (every claim, every zone):** the tunnel config's first ingress rule matches `^/(metrics|healthz)(/|$)` on the claim's hostname and answers `http_status:403`. Per-claim, so it needs no zone-phase ruleset — this is what makes the default actually universal.
- **Edge leg (the claim that owns the zone's `http_request_firewall_custom` entry point — today an `api` claim):** one more `block` rule, FIRST in that ruleset, so the request never reaches the home connection. A consumer claim cannot render a second ruleset in the phase (error 20217, gotcha 8) and gets the connector leg alone until zone-phase aggregation (FU-039).

Per-path opt-in is `.spec.operationalPaths.public` on the claim (a subset of the platform list). ⚠ **The block body is Cloudflare's own 403 page, not the structured JSON ADR-123 asked for** — `block` + a custom response in this phase is refused on the Free plan (gotcha 8). Live-verified on `mcp.minutark.ee` 2026-09-17: public `/metrics`, `/healthz` and their subpaths → 403, `/metricsx` → origin 404 (no over-match), `/` → 405 (route unaffected), in-cluster `/metrics` → 200 (the LAN scrape path is untouched).

**Profile-agnostic, optional — client-cert mTLS (`.spec.mtls.enforce`, 2026-10-26, the ha
retrofit):** renders the block rule `(http.host eq "<host>" and not
cf.tls_client_auth.cert_verified)` in the zone's `http_request_firewall_custom` ruleset — so the
claim OWNS that phase's entry point, and the ADR-123 edge leg joins the same ruleset (block rules
first: operational paths, mTLS, then the api profile's preflight/Skip when present). The
**credential half is not the claim's**: the zone's managed-CA hostname association (a per-zone
singleton) and the client certificate need SSL/Certificates write, which the composition's token
deliberately does not carry — they are done once in `tofu/cloudflare/mtls.tf`, and without the
association the edge never asks for a certificate, so the rule blocks every request. Like the api
Skip it takes the zone's custom phase: **one such claim per zone** until aggregation (FU-039).

**Consumer-profile opt-outs (`.spec.cacheRule: false`, 2026-10-26; `.spec.rum`, 2026-11-30):** for
an app rather than a page. `cacheRule: false` renders no cache rule — the route keeps Cloudflare's
zone default (static file extensions only, origin `Cache-Control` honoured) and does not take the
zone's `http_request_cache_settings` entry point. `rum` picks the zone's Web Analytics mode —
`auto` / `auto-excluding-eu` / `"off"` (quoted: a bare `off` is a YAML boolean), absent =
`auto-excluding-eu` — see §Web Analytics below. Absent = on, so the existing claims render unchanged.

**Adoption (`.spec.imports`, 2026-10-26):** `{dnsRecordId, ruleset: {id, name}}` renders Terraform
`import` blocks (Terraform 1.5, which provider-terraform v1.1.1 embeds; a no-op once the resource
is in state, so the field stays in the claim) — an existing record or custom-phase ruleset is
UPDATED in place by the claim's first apply instead of created, the zero-gap move off a
hand-applied root. The ruleset's live `name` is carried because provider 5.23 REPLACES a ruleset
on a name change (a window with no WAF rule, then a 20217 on create). **Zone owners only** (the
product zone's owner or a platform-owned namespace): an import id is a handle on any object in the
zone, so the template fail-louds it for a subtree tenant (guard fixture
`tenant-imports-v1alpha2-xr.must-fail.yaml`).

**Profile-agnostic, optional — the origin mark (`.spec.originMark`, 2026-09-23, oracle-fleet#667):**
an origin that is reachable from the public internet cannot tell OUR traffic (probers, rides, the
nested `claude -p`, the jail seat) from a stranger's — our requests take the same honest path
through Cloudflare, and a client-supplied header would be worthless. Set `.spec.originMark`
(`{header, value}`) and the composition renders ONE `http_request_late_transform` zone ruleset
with two rules: **set** the header when `ip.src` equals the homelab's WAN egress, **remove** it
for every other source so a client copy never reaches the origin (Cloudflare's own
header-injection defence — gotcha 9). Rejected alternatives, recorded on oracle-fleet#667:
client-declared header, User-Agent, a LAN hostname.

The egress address is a **platform fact and never appears in the claim**. It is read at every
reconcile from the `wg.teststuff.net` A record — the same record [ddclient](runbook.md) keeps on
the dynamic Telia lease for the WireGuard endpoint (ADR-090) — through the provider, i.e. the
authoritative record, not a resolver answer. So there is **no updater to own**: a lease change
self-heals within one `provider-terraform` poll (`--poll=10m`, jitter 1m). If the record cannot
be read, a `postcondition` fails the plan and the last-applied rule stays — stale but working,
loud, never a rule carrying a garbage address. ⚠ Two consequences: the mark is **coarse** (every
source behind that WAN address marks as ours — the jail, the operator's laptop, WireGuard
clients), and **one claim per zone** may set it (one entry-point ruleset per phase, FU-039).
The name coupling to `wg.` is cosmetic debt: FU-282.

**Zone-wide response headers are the bootstrap's, page headers are the app's (2026-10-16):** HSTS
(180 d, `includeSubDomains`, no preload) and `nosniff` ride the zone's `security_header` setting
in the product-zone bootstrap (`cloudflare_zone_setting.minutark_security_header`) — a promise
about the hostname's TLS, beside the TLS floor (request-flow `PRF-TLS`). CSP, `frame-ancestors`
and `Referrer-Policy` depend on what a page loads, so they are the app's (`CTR-HEADERS`). The same
bootstrap pins `email_obfuscation` off (it rewrites HTML and fights a strict CSP).

The quick-start wizard's zone-wide knobs (Bot Fight Mode, client-side security, leaked-credentials, speed optimizations) were DECLINED 2026-08-12 precisely because they cannot see this split — zone-wide toggles are the wrong altitude; the class default is per-route, in the claim. **The bot contract is robots.txt** (ruled 2026-09-24, oracle-fleet#732): Cloudflare's zone default `ai_bots_protection = only_on_ad_pages` had been 403-ing GPTBot/ClaudeBot on minutark.ee ("Block AI bots on ad pages", `source = firewallManaged`) while robots.txt said `Allow: /`. Bot Management is a per-zone setting with no per-host form, so the zone bootstrap pins every bot knob OFF in tofu (`cloudflare_bot_management.minutark`, managed robots.txt included), so re-bootstrapping the zone cannot bring the default back. A new product zone needs the same pin in its own bootstrap. The OpenAPI schema validation 2.0 path (originally part of the predicted shape) was **not built** — app-side validation stays the real gate, and the free-plan 1 KB body limit makes schema validation a non-starter for the api profile's first consumer (oracle-gateway, streamable-HTTP/SSE).

**Completion state (2026-09-02):**

| Piece | State |
|---|---|
| XRD + Composition deployed (Established/Offered) | ✅ |
| Armed — `CLOUDFLARE_INGRESS_WRITE` minted+stored, ESO synced, provider pod carries it in-process | ✅ (verified by exec) |
| Profile field (`consumer` \| `api`) on XRD v1alpha2 — REQUIRED, no default | ✅ (#1303, merged) |
| Api profile: per-IP rate limit + structured 429 + edge CORS + never-challenge Skip | ✅ (#1304, merged) |
| Consumer profile: edge caching + RUM/client telemetry | ✅ (#1305, merged) |
| Edge observability export: DIY GraphQL poller (per-route series) | ✅ (#1306, merged) |
| cf-api-proxy allowlist extended for RUM account-scoped paths | ✅ (#1322/#1324, merged) |
| First consumers — the apex `consumer` claim (oracle-iac, 2026-08-12 → v1alpha2 #531; static site behind it 2026-09-03) and the `mcp.minutark.ee` `api` claim (oracle-iac#532, public 21:28Z 2026-09-03). The live checks (homelab#1334): 1 api 429 ✅ observed 21:30Z (97×429, JSON body, `Retry-After: 10`, no interstitial in 300 responses), 2 consumer cache ✅ observed 12:35Z, 3 RUM ✗ 403 — the ingress token lacked Account Settings Write, the group `rum/site_info` accepts (re-read 2026-11-30; v3 of `tofu/cloudflare-token/ingress-write.tf` adds it) — and it holds the consumer claim's Workspace `Synced=False` forever, which masked a week-old state lock: FU-250 | ✅ 1+2 / ✗ 3 |
| `ha.teststuff.net` retrofit = consumer #2 | ✅ **2026-10-26** — claim `home-assistant/ha` (`argocd/resources/ha-publicroute/`): tunnel, config, connector, CNAME and the mTLS rule reconciled; CNAME + mTLS ruleset ADOPTED (`.spec.imports`), zero gap. Triggered by a security notice the hand-applied pin missed for 11 days (§Remote access). `tofu/cloudflare/` and the write-key do NOT retire: the root keeps the credential half (client cert, hostname association) + `wg`/`*.local` + the minutark bootstrap, with no pin |
| Product zones (a claim owning a whole zone, e.g. the IdP/oracle-sales domains) | ☐ future — §Zone classes |
| Operational paths non-public by default (ADR-123; `/metrics`, `/healthz`; per-path opt-in) | ✅ **BUILT 2026-09-17 (FU-206)** — connector leg on every claim, edge leg on the claim owning the zone's custom phase. §PublicRoute above. |
| Origin mark (`.spec.originMark`) — edge-asserted "this request came from the homelab" header, both profiles | ✅ **BUILT 2026-09-23** (oracle-fleet#667) — entitlement live-probed (gotcha 9); egress address read from the ddclient record at every reconcile, no updater. §PublicRoute above. |
| The request map (ADR-124): platform stage map + renderer + self-test | ✅ phase 1 (2026-09-03) — [`patterns/public-request-flow.md`](patterns/public-request-flow.md). ☐ phase 2: publish the claim's platform rows on the PublicRoute XR **status** so an app renders against what is live. |
| Never-challenge Skip is over-broad (seam S5) — listing `http_request_firewall_managed` drops the Free managed WAF for the api host, not only challenges | ☐ decide: keep the products (bic/securityLevel/uaBlock) + `http_request_sbfm`, drop the managed phase from the Skip? Dry-run through the proxy first. |
| DDoS L7 (`ddos_l7`) is outside the Skip (seam S4) — its mitigations can be challenge-shaped on an api route | ☐ verify whether the Free plan lets the HTTP DDoS ruleset action be overridden to block; if not, record it as a plan ceiling on the never-challenge promise. |
| Zone-phase ruleset aggregation | ☐ **still the open leg (FU-039) — and now a live LIMIT.** The profiles' rulesets are rendered PER CLAIM, but Cloudflare keeps ONE entry-point ruleset per phase per zone (a second is added as a *rule* on the existing entry point, never as another ruleset — Ruleset Engine docs). So today: **at most one claim per profile per zone** (minutark.ee: the apex `consumer` + `mcp` `api` fit, disjoint phases); and on the platform zone `http_request_firewall_custom` is already the ha claim's mTLS entry point (`.spec.mtls`, 2026-10-26), so **any `api` claim on teststuff.net is unsupported** until aggregation lands (the never-challenge Skip lives in that phase since 2026-09-03 — before, only claims with `.spec.origins` collided). A collision is expected to fail the claim's Workspace loudly (create of a second phase ruleset), not to replace the existing entry point — expected from the API model, not yet observed live. Tracked as the post-launch child filed at assembly (2026-09-03). |

Three claims serve real traffic through it (the completion rows above): rendering, credential
flow, Workspace reconciliation, the api rate limit and the consumer cache rule are live-verified
on the product zone, and the ha retrofit (2026-10-26) proved the schema generalizes to the
platform zone's one-off — the ≥2-projects acceptance test below.

### Design record (requirements source — kept; the build followed it)

Mechanism/policy split as every platform capability (ADR-076 provider-terraform, ADR-085 XRD
doctrine, ADR-092's LAN precedent). Claim = safe knobs only: hostnames/routes under the
delegated subtree → in-cluster backend; `.spec.profile` selects the class defaults (consumer
or api); `.spec.rateLimit.threshold` and `.spec.origins` are the api profile's claim-field
knobs. Composition = sane defaults, tunnel+DNS+zone wiring, the scoped token, profile-specific
rulesets (rate-limit, cache, skip-challenge, CORS, RUM), and the deprecation lifecycle (when
Cloudflare retires a primitive, the composition absorbs it once; no stack migrates a Cloudflare
feature). Requirements came from four live artifacts, not design sessions: (1) diff-the-existing
`tofu/cloudflare/` — the claim schema must express everything the ha one-off does; (2) the first
consumer's backend contract (oracle gateway: streamable-HTTP/SSE, no buffering, never-challenge
on the MCP path); (3) ADR-092 parity — the LAN claim is the ergonomics benchmark; (4) the
≥2-projects rule — the schema isn't frozen until the **ha retrofit converges as consumer #2**;
that convergence is the acceptance test that the XRD generalizes.

### Zone classes: two kinds + a delegation verb (operator design, 2026-08-08)

**The Cloudflare zone is the real tenancy boundary** (tokens, WAF baseline, rulesets, cache
config are zone-scoped; Free/Pro has no finer grain), so a zone has exactly ONE owner:

- **Product zones** — one stack's claim owns the whole zone (full-domain scope, zone-scoped
  token bound in the composition). No co-owners.
- **Platform zones** — the platform composition owns the zone; stacks are TENANTS of delegated
  subtrees (`<stack>.<domain>` — ADR-092's LAN model at the WAN). teststuff.net is this class.

A new stack wanting to live UNDER an existing domain is a **consent record, not a modeling
problem**: platform zone → ordinary subtree claim, self-service; product zone → the owning
stack's `-iac` claim grows a `delegations:` entry granting the named subtree — consent is a
reviewable line in the OWNER's IaC, and the tenant claims routes only within the grant. The
XRD invariant that holds it all: **a claim may create routes only in zones it owns ∪ subtrees
delegated to it.** Cloudflare cannot enforce subtrees (zone tokens are its finest grain below
Enterprise) — and that costs nothing, because the privilege boundary is the XRD: claims never
touch tokens, the composition validates the grant. Promotion (tenant outgrows the subtree →
own domain) is a claim migration, not Cloudflare surgery.

**The live zone map** (merged here from the old §"Zone classes + spend surface" header,
2026-08-12 — the parked structural debt, closed when the minutark onboarding landed):
`teststuff.net` = **platform zone** (any ns claims in its delegated subtree; its
**platform-owned namespaces** — today `home-assistant` — claim anywhere in it); `minutark.ee` =
**product zone, owner `oracle-fleet`** (the owning ns claims anywhere incl. the apex; consumer
#1 is the minutark placeholder claim in oracle-iac). The zone map is a platform constant in the
PublicRoute composition; a product zone's BOOTSTRAP (records, TLS floor, DNSSEC) is
`tofu/cloudflare/minutark.tf` until the composition grows a product-zone bootstrap class.

**Platform-owned namespaces (2026-10-26, the ha retrofit).** The platform's own public hostnames
(`ha.teststuff.net`) sit outside every delegated subtree, so the subtree guard refused them for
any namespace. The doctrine already answers it — the composition owns the platform zone, and a
zone's owner claims anywhere in it — so the zone map names the namespaces the platform claims
FROM (`owners` on `teststuff.net`): each is the backend's own namespace (the stack model the
oracle claims follow; the connector runs beside its backend), each is a reviewed line in the
composition, and each may also ADOPT existing objects (`.spec.imports`), which a tenant may not.

## Token matrix (who holds what — the ONE table; drafts died here. Expiry dates are NOT kept here: the `credential_expiry_timestamp_seconds` gauge reads them live, `CredentialExpiringSoon` alerts at <30 d)

| Token | Scope | Canonical + delivery | Consumer / applier |
|---|---|---|---|
| **Account admin** (CF name: "Create Additional Tokens"; expiry: the `credential_expiry_timestamp_seconds` gauge, FU-156) | mint scope: user `API Tokens: Write` + zone/account read — *transitively* everything (it mints the rest); exact dashboard recipe in [`tofu/cloudflare-token/README.md`](../tofu/cloudflare-token/README.md) | **KeePass ONLY**, host (`~/Documents/homelab-admin.kdbx`, beside the GitHub org-admin) | the operator, solely to apply `tofu/cloudflare-token` (the mint). Never jail, never cluster. |
| `homelab-tofu-apply` | **both product zones** DNS/SSL/WAF/**Settings**/Single Redirects/Bot Management + account Tunnel/Notifications, write (Settings = Argo-capable, see §Spend surface; Single Redirects added 2026-09-03 for the minutark www→apex rule — `Zone WAF Write` does NOT unlock the redirect phase despite the docs' "at least one of" list) | wallet `cloudflare-write-key`; jail `~/.claude/cloudflare/write-key`; ⚠ **expires 2027-01-01** (FU-156) | jail applies `tofu/cloudflare/` (the ha mTLS credential half, `wg`/`*.local`, the minutark zone bootstrap), plan-gated by the operator; the management box held a copy for its plans until `homelab-mgmt-read` replaced it (FU-238). Did NOT retire at the consumer-#2 retrofit (2026-10-26): the mTLS credential half needs its SSL group. |
| `homelab-acme-dns` | one zone, DNS write | wallet `cloudflare-acme-token`; OPNsense env (`ACME_CF_TOKEN` when running the ACME playbook) | acme.sh DNS-01 |
| `homelab-observability-read` | ALL zones read (analytics/zone/WAF-config) + account read (analytics, tunnel, **audit logs via `Account Settings Read`** — fixed 2026-08-08, see the gotcha) | KeePass → `~/.claude/cloudflare/observability-read` (jail) + Infisical `CLOUDFLARE_OBSERVABILITY_READ` (→ ESO) | jail LLM sessions (GraphQL + audit), the CF exporter, responder triage later |
| `homelab-ingress-write` | DNS (both product zones) + Tunnel write + zone WAF/Cache/Transform write (the rulesets) + account **Account Settings Write/Read** (the RUM leg, FU-250 — account-wide, narrowed to `/rum/*` by the cf-api-proxy allowlist) — **no SSL/Certificates** (why the mTLS credential half stays in `tofu/cloudflare`) | KeePass → Infisical `CLOUDFLARE_INGRESS_WRITE` → ESO **`cf-api-proxy/cf-api-token`** — the PROXY holds it (2026-08-09 custody move); provider-terraform is TOKENLESS (`base_url` → the proxy). Never in claims, never the reconciler. | **cf-api-proxy** (§below), on behalf of PublicRoute Workspaces. |
| `homelab-inventory-read` (CF name `homelab-token-inventory-read`, never-expiring) | user `API Tokens: Read` — token METADATA only (names, status, `expires_on`), for the FU-156 expiry belt | `inventory-read.tf` → wallet `cloudflare-inventory-read` + Infisical `CLOUDFLARE_INVENTORY_READ` (the store script) → ESO `monitoring/cloudflare-inventory-read` | **cloudflare-credential-expiry-probe** (`argocd/resources/cloudflare-exporter/credential-expiry-probe.py`): every token's expiry into `credential_expiry_timestamp_seconds` |
| `homelab-mgmt-read` | the write token's group set in READ form — both product zones DNS/SSL/WAF/Settings/Single Redirects/Bot Management + account Tunnel/Notifications read; **not** the tunnel token endpoint (a credential read no Read group covers — the box's plan excludes that data source + its two in-cluster dependents, `policy/mgmt/plan-input.yaml`) | `mgmt-read.tf` → KeePass `cloudflare-mgmt-read` (the store script) → the management box's `/var/lib/mgmt/env` as `CLOUDFLARE_API_TOKEN` via `mgmt/scripts/mgmt-provision-secrets.sh --push` (mint BEFORE the push: the table fails loudly on a missing entry) | the **management box** plans `tofu/cloudflare/` on every PR head (the sentinel, ADR-131 / FU-238) — plan only, never apply; retired the write key from the box |
| `homelab-jail-read-all` | EVERY read group per scope, filtered live from the catalog (`\bRead\b` — 43 zone + ~117 account + 2 user groups at mint); zones `*`, account `*`, user | `jail-read-all.tf` → KeePass → `~/.claude/cloudflare/jail-read-all` via wallet-files.sh. **Replaced the dashboard "Read all resources" token (deleted at apply, 2026-08-12)** | jail LLM sessions' ad-hoc read-everything archaeology (token audits, settings dumps, permission probes) |

Not homelab's, deliberately absent above: "Cloudflare Tunnel API Token for eid-demo.com" (dashboard-made, never-expiring) is the operator's WORK token in the same account (operator, 2026-10-14) — the inventory read lists it; the expiry gauge emits nothing for it.

**Operator-applied tofu = exactly one root, one command**: `devbox run cloudflare-token-tofu
plan|apply` (`scripts/cloudflare-token-tf.sh`, the github-tofu twin). Minted tokens flow into
the ordinary wallet: `keepass-init.sh` entry → `wallet-files.sh` regenerates the jail cache →
Infisical for cluster consumers via ESO (the apply prints the store checklist). Note on mTLS:
the write token needs `SSL and Certificates Write` — **not** the `Access: Mutual TLS…` groups
(that's the Enterprise Access path we deliberately avoided; same trap as the audit-logs group,
see gotcha 3's lesson: pick permission groups from the ENDPOINT's docs, not by name-similarity).

## cf-api-proxy — the autonomous write path (2026-08-09)

The one Cloudflare consumer that writes WITHOUT a human per action is provider-terraform
reconciling PublicRoute claims — so that path, and only that path, goes through an allowlisting
proxy (`argocd/resources/cf-api-proxy/`; third instantiation of the proxy+policy pattern after
the OpenRouter proxy and oracle's ert-egress-proxy). The jail's `write-key` deliberately does
NOT route through it: jail applies are operator-plan-gated, and the bootstrap needs paths
(settings, DNSSEC) that must never enter the autonomous allowlist.

- **The nginx location table IS the permission model** — method+path in git, reviewed like any
  manifest: `dns_records` CRUD on the two product zones, `cfd_tunnel` under the account,
  `rulesets` CRUD on the two product zones (rate-limit rules, cache rules, skip rules),
  `rum/site_info` CRUD under the account (`cloudflare_web_analytics_site`),
  `rum/v2/{ruleset_id}/rule` CRUD under the account (`cloudflare_web_analytics_rule`),
  read-only zone lookups + token verify. Everything else
  403s in Cloudflare's own error shape, naming the configmap.
- **Two independent layers**: a request must pass the allowlist AND the token's permission
  groups (live-verified 2026-08-09: an Argo enable dies at the proxy; a settings READ passes
  the allowlist and is then 403'd by the token). Cloudflare's undocumented group semantics stop
  being the only line of defense.
- **Custody**: the reconciler holds no credential at all — bypassing the proxy would need a
  token the pod doesn't have. A Cilium egress lockdown on provider-terraform is the deliberate
  residual (needs the full egress inventory: garage, infisical, k8s API — do it with care, it
  can brick Garage bucket reconciles fleet-wide).
- **Extended for consumer-profile RUM** (#1322/#1324/#1335): the consumer profile renders
  `cloudflare_web_analytics_site` and `cloudflare_web_analytics_rule`, which use account-scoped
  API paths (`/client/v4/accounts/{account_id}/rum/site_info` and
  `/client/v4/accounts/{account_id}/rum/v2/{ruleset_id}/rule`). These account-scoped paths are
  the whole of what RUM needs — the zone-scoped `web_analytics/rules` entry was removed as dead
  (#1322 established the rendered resources use account-scoped paths only, #1324 added the
  account-scoped pair, #1335 removed the unused zone-scoped entry).
- Re-resolution: `resolver <kube-dns> valid=30s` + variable `proxy_pass` (the ert-egress-proxy
  pin-forever lesson).

## Spend surface (2026-08-09; argo verdict 2026-08-12)

Zone-class definitions + the live zone map: §Zone classes above (one home — the duplicate
header this section used to carry was merged up 2026-08-12).

**Spend surface**: the account has a payment card attached (eid-demo.com is Pro), and the
assumed usage-toggle case was **Argo Smart Routing (per-GB) via
`PATCH /zones/{id}/argo/smart_routing`, gated by Zone Settings Write** — flagged ⚠ UNPROVEN at
PR#220 and **SETTLED 2026-08-12 by the host-side admin-token session: the argo setting is
ENTITLEMENT-gated, not permission-gated.** The evidence chain, complete:

| Token | Relevant groups | `GET/PATCH …/argo/smart_routing` |
|---|---|---|
| admin | Zone Read only | 10000 Authentication error |
| `observability-read` | Zone Read + Zone Settings Read | 1015 `Cause(s): smart_routing` |
| `tofu-apply` | Zone Settings **Write** | 1015 `Cause(s): smart_routing` |
| legacy "Read all resources" | every read group incl. Billing Read | 1015 `Cause(s): smart_routing` |

…and no Argo permission group exists in the full catalog, and the endpoint's docs name no
accepted-permissions line. **No mintable token scope can read OR write it on these zones** — the
metered-spend toggle effectively can't be reached by any credential we hold, jail token
included, which is good news for containment. Consequences: the spend-probe's **argo leg was
RETIRED** (not reinterpreted — "1015 ⇒ off on a free zone" is plausible but unverifiable without
buying the entitlement; conservative option taken), so the belt is now the PLAN gauge +
probe-health, and a dashboard-side Argo toggle lands in the **audit log** (`Account Settings
Read` on the observability token — an on-demand jail read, `accounts/{id}/audit_logs`).
⚠ Scope of that claim, measured 2026-08-12: the account audit log carries ZONE/account actions
(`zone.settings` updates verified present) but NOT user-token CRUD — the day's own token mints
and the legacy-token deletion never appeared in it. Token lifecycle is `/user/tokens` territory
(the FU-156 inventory credential), not the audit log's.
Purchase-shaped spend (plans, subscriptions) needs Billing groups no token carries — verify
anytime with `devbox run cloudflare-token-audit` (renders minted policies with NAMES; plans show
hex only). Containment: the autonomous path can't reach those endpoints (allowlist); the jail
token can, so the drift belt (homelab#217, **built** — §Observability) alerts on any plan change
on the product zones. Doctrine (the mTLS/audit-logs lesson, generalized, now with the argo
verdict as its sharpest instance): **permission semantics come from the target ENDPOINT's
"accepted permissions" docs line — the catalog names document nothing, the dashboard shows a
subset, and any `*Write` group is presumed entitlement-toggling until the endpoint list says
otherwise; a group can also gate NOTHING, because the gate may not be a permission at all.**

## Observability

**What exists today:** `cloudflared`'s own Prometheus metrics (PodMonitor
`argocd/resources/cloudflare-exporter/podmonitor-cloudflared.yaml` — every PublicRoute connector
in every namespace since the 2026-10-26 retrofit, ~119 series per pair of replicas — per-tunnel
request totals + connection health; ⚠ this build exports **no response-code dimension
and no hostname label** on `cloudflared_tunnel_total_requests` (labels: container/instance/job/
namespace/pod — verified live, homelab#362), so the tunnel metrics are a liveness signal, NOT a
substitute for zone analytics); the `homelab-observability-read` token for on-demand GraphQL +
audit-log reads from the jail; the lablabs exporter (`argocd/resources/cloudflare-exporter/`) —
correctly configured, and **partly idle rather than wholly idle** (corrected 2026-09-17 by a live
read): its ZONE-ANALYTICS path is empty as designed, because that path uses `httpRequests1mGroups`,
which free zones refuse (below) — but its **colocation** datasets DO answer on the free zone, and
`cloudflare_zone_colocation_requests_total` / `_visits` carry ~98 live series for `minutark.ee`
today. Nothing consumes them. Its alert stays keyed to scrape-target health
(`CloudflareExporterDown`), not data presence; the **DIY GraphQL poller** (`argocd/resources/cloudflare-exporter/edge-probe.py`,
built #1306) — a ConfigMap-python poller beside the exporter in the same app/namespace, on the
same ESO-delivered `CLOUDFLARE_OBSERVABILITY_READ` token, polling `httpRequestsAdaptiveGroups`
and `firewallEventsAdaptive` (both ✅ on free zones per the validated matrix below) to produce
per-route edge series. ⚠ NOT routed through `cf-api-proxy`: that allowlist injects the
ingress-write token and deliberately 403s settings paths; this is a direct read against
`api.cloudflare.com/client/v4/graphql`, same as the spend probe's direct REST reads.

**Public-path reachability (the outside vantage):** Cloudflare's own **Tunnel Health Alert**
(`tofu/cloudflare/notifications.tf`, every tunnel, every status change) emails the account's
existing destination from Cloudflare's side, so it arrives during a homelab WAN/DNS loss; the
in-cluster `CloudflaredTunnelDown` (`argocd/resources/cloudflare-exporter/prometheusrule.yaml`)
only records such an outage afterwards, and an in-cluster probe of a public URL never stands in
for either (standalone Health Checks are not entitled on the free plan).

**Edge series contract** (the ORACLE stack's Grafana folder consumes these — cross-repo consumers
grep this doc, so the strings must match the emitter exactly):

| series | type | labels | how to query it |
|---|---|---|---|
| `cloudflare_edge_requests_total` | counter | `zone`, `host`, `status` | `sum by (host) (rate(…[$__rate_interval]))` |
| `cloudflare_edge_cached_requests_total` | counter | `zone`, `host` | the cache-served SUBSET of the above; ratio is the consumer's division — `sum by (host) (rate(cached…)) / sum by (host) (rate(requests…))` |
| `cloudflare_edge_rate_limit_events_total` | counter | `zone`, `host`, `action` | `sum by (host, action) (rate(…[$__rate_interval]))` — ⚠ the name is historical: it counts firewall events of **every** action (`block`, `skip`, `rate_limit`, …), not only rate limiting |
| `cloudflare_edge_firewall_events_host_action_source_total` | counter | `zone`, `host`, `action`, `source` | the same events split by the acting product (`firewallCustom`, `firewallManaged`, `rateLimiter`, …) — `sum by (host, action, source) (rate(…[$__rate_interval]))`; added 2026-09-24 for oracle-fleet#732 (the "Block AI bots" managed rule was only nameable by a GraphQL read) |
| `cloudflare_edge_firewall_events_host_action_source_rule_total` | counter | `zone`, `host`, `action`, `source`, `rule_id`, `rule` | the same events split by the rule that acted (`rule_id` = Cloudflare `ruleId`, `rule` = its description; `unknown`/empty for sources without one). **`source="firewallManaged"` is the whole managed WAF** — the AI-bot rule (`eb4f2dedc16c49f9bf27a5170989fb0f`, "Block AI bots on ad pages") AND every CVE signature, which blocks scanners near-daily (31d read 2026-10-07: the bot rule silent since 09-24, WordPress/React-RCE signatures firing on 20 of the days). Alert on a RULE, not on the source: `sum(increase(…{host="minutark.ee",action="block",rule_id="eb4f2dedc16c49f9bf27a5170989fb0f"}[24h])) > 0` |
| `cloudflare_edge_probe_ok` | gauge | `zone` | `min by (zone) (min_over_time(…[10m]))` |
| `cloudflare_edge_client_ip_retention_seconds_dataset` | gauge | `zone`, `dataset` | how long Cloudflare serves each **enabled dataset that exposes `clientIP`** (`settings.notOlderThan`; 2678400 = 31d on `firewallEventsAdaptive` + `httpRequestsAdaptive` as of 2026-10-07). The dataset set is introspected, so a NEW IP-bearing dataset appears on its own. Refreshed hourly, holds its last value; a failed read flips `probe_ok`. Drift alert for a page that states the period: `max by (zone) (cloudflare_edge_client_ip_retention_seconds_dataset{zone="minutark.ee"}) != 2678400` — the threshold is the consumer's published value, so the alert lives in the consumer's repo (oracle-fleet#798) |

**There is no `route` label — the per-hostname dimension is `host`.** `by (route)` parses, returns
one empty unlabelled series, and fails nothing: it is what oracle-fleet#572 shipped, and what its
"query parses" acceptance rows could not catch.

⚠ **The counters are process-cumulative, and that is deliberate** (rewritten 2026-09-17). The
first cut re-published each 5-minute window's count under a `_total` name declared `counter`;
one lie produced three defects — `rate()` read every decrease as a counter reset, the 300s
lookback against a 120s poll double-counted 2.5x, and only label sets seen in the last window
were emitted, so series churned in and out of existence (measured: 14 series over 12h, present
on only 26% of instant queries). The probe now dedupes per-bucket by the row's own `datetime`
dimension, adds only the increase, and emits every label set it has ever seen. Consequences a
consumer must know:

- **A flat counter is not idle traffic — check `cloudflare_edge_probe_ok`.** Counters hold their
  last value through a failed poll on purpose; the gauge is the staleness signal.
- **Restart = counter reset**, which `rate()`/`increase()` handle natively. Do not build on the
  absolute value.
- A **new** series here should name its dimensions in the metric name (the lablabs
  `cloudflare_zone_requests_status_country_host` convention) so the contract travels with the
  series and not only with this table. The four original series keep their names to avoid a flag day; `…_firewall_events_host_action_source_total` is the first one named to this convention.

The poller queries one zone at a time (never batched — a free zone riding into a batched query
would make Cloudflare reject the whole batch, homelab#132 round 3). Self-test replays recorded
API shapes through the real collector AND through the alert expressions scraped out of the
committed `prometheusrule.yaml` (`python3 edge-probe.py --self-test`). The alert
`CloudflareEdgeProbeBlind` (severity: warning, `platform_machinery: "true"`) fires when the
probe has not read a zone's edge data for 30m — the counters above are STALE (holding their last
value), not safe, and edge data absence would go unnoticed.

**Edge-5xx belt** (2026-10-29 — the data-series alert FU-039 deferred at #1306):
`CloudflareEdgeHost5xxRatio` fires when, per `host`, more than a quarter of the edge responses
over 30m were 5xx AND more than 20 of them, for 15m. It is **sized from the first real event, not
by symmetry**: the first edge 5xx in 28 days of zone history were 20 Cloudflare-generated 520s on
`mcp.minutark.ee` across 2026-10-28/29 (origin status 0, duration 0 — never handed to cloudflared,
whose per-code counters and the origin's `gateway_http_responses_total` both read zero 5xx; all
eight QUIC edge connections flat-normal; a 2026.10.4→10.5 connector bump 12 h earlier correlated in
time with no mechanism in its changelog). Worst 30m window: 13 errors, 11.6 %. The operator ruled
that rate not worth hunting, so the belt leaves ~2× headroom over it and its fixture replays that
day (`edge-5xx.promtool-test`, 2026-10-29 13:00–16:00Z at the poller's real counter shape). What
it catches is a dead tunnel or origin — every request 52x/530 — at any real traffic level; the
accepted cost is that a host under ~40 req/h is invisible to it even when fully down (the apex at
~9 req/h is one — its availability is the consumer's own probe, not an edge ratio). Reading a
firing: `originResponseStatus` by hour from the same GraphQL dataset separates the edge↔tunnel hop
(status 0 → connector pods, `cloudflared_tunnel_response_by_code`, Cloudflare status) from an
origin-generated 5xx (the origin's own counters show it). Not `platform_machinery`: connector,
claim and origin are in-cluster and a dig can act.

**Spend drift belt** (homelab#217, 2026-08-09; argo leg retired 2026-08-12 — §Spend surface):
`cloudflare-spend-probe` — a ConfigMap-python poller beside the exporter in the same
app/namespace, on the same ESO-delivered `CLOUDFLARE_OBSERVABILITY_READ` token, polling the
zone REST surface the exporter doesn't touch. One gauge per product zone —
`cloudflare_zone_plan_is_free` — plus
`cloudflare_zone_spend_probe_ok`, so a blind belt is loud rather than reassuring
(`CloudflareZonePlanNotFree` / `CloudflareSpendProbeBlind`,
both `severity: warning` into the normal responder path). Unlike the exporter it watches
`teststuff.net` too — `CF_EXCLUDE_ZONES` hides that zone from the exporter (#132) and the belt
must not inherit that blind spot. `eid-demo.com` is out of scope: legitimately Pro, outside every
write token's zone map. Why a belt and not a guard is §Spend surface above; the mechanism and its
`--self-test` (recorded API shapes replayed through the committed alert exprs) live in
`argocd/resources/cloudflare-exporter/spend-probe.py`. That self-test evaluates ONE instant; the
alerts' behaviour over time — the `for:` windows, and the fact that neither restarts one
when the single-replica probe rolls (homelab#334) — is the promtool fixture beside it,
`spend-belt.promtool-test`, run by `devbox run prometheus-rules-lint` in CI.

### Free-zone GraphQL matrix (VALIDATED LIVE 2026-08-08, teststuff.net free vs eid-demo.com pro)

Retention and window limits are **queryable, not doc lore**: `viewer { zones(filter:{zoneTag}) {
settings { <dataset> { enabled notOlderThan maxDuration availableFields } } } }` returns each
dataset's per-zone boundaries (seconds) — read that before quoting a number; the matrix's
retention cells were re-read that way 2026-10-07.

Probed with `homelab-observability-read` against `api.cloudflare.com/client/v4/graphql` — the
limits below are the API's own error messages, not doc paraphrase (probe script shape:
scratchpad `cf-graphql-probe.sh`, one dataset per query so errors can't mask each other):

| Dataset | free (teststuff.net) | pro (eid-demo.com) | monitoring use |
|---|---|---|---|
| `httpRequests1dGroups` | ✅ (requests/cached/bytes/threats/encrypted + uniques; no wall hit at 11 months back) | ✅ | daily traffic + threat trending |
| `httpRequestsAdaptiveGroups` | ✅ — **30d max window/query, 31d retention** (`settings.notOlderThan` = 2678400 s, re-read live 2026-10-07; the 2026-08-08 probe measured 1d / 1w1d — Cloudflare widened free adaptive retention, docs "Limits" page 2026-10-02); host+status dims proven. **Field shape**: `count` (request count), `dimensions { datetime, clientRequestHTTPHost, edgeResponseStatus, cacheStatus }`, `sum { edgeResponseBytes }` | ✅ — same 30d window / 31d retention as free (2026-10-07) | per-host/per-status series — poll short windows into Prometheus and retention becomes ours |
| `firewallEventsAdaptive` | ✅ — flat event list (one row per event), **31d retention, carries `clientIP`** (2026-10-07). **Field shape**: `datetime`, `clientRequestHTTPHost`, `action`, `source` — no `dimensions`/`sum` wrapper. Count events by counting rows in Python. | ✅ | WAF hits on `ha.teststuff.net` = someone probing the public edge |
| `dnsAnalyticsAdaptiveGroups` | ✅ live rows (queryName, responseCode) | ✅ | authoritative-DNS query monitoring |
| `httpRequests1mGroups` | ❌ "does not have access to the path" | ✅ | minute-granularity totals — **the lablabs exporter's dataset** (why it can't serve free zones, #132) |
| `healthCheckEventsAdaptiveGroups` | ❌ | ❌ (Health Checks not configured; Biz/Ent feature) | n/a |

**Pro-for-monitoring verdict: thin.** The measured delta is 1-minute granularity (the query-window
gap closed 2026-10-07 — both plans 30d); adaptive retention does NOT improve, and a poller that scrapes every few minutes makes
both moot (Prometheus keeps the history). A Pro upgrade should be justified by WAF/bot features
on public endpoints, not analytics. Per-request logs (Logpush/Logpull) are Enterprise — but
`httpRequestsAdaptive` (per-request sampled records: datetime/host/path/status/country/UA **and `clientIP`**, 31d) IS
queryable on free, and at our traffic volumes sampling ≈ 100%: that's the incident-forensics
"log", fetched on demand from the jail.

**Web Analytics (RUM), free, built for consumer-profile routes** (built #1305, merged 2026-09-02;
adoption + modes FU-250, 2026-11-30): a Web Analytics site is ZONE-scoped (one per zone; a second
create is refused, 10023 `siteInfoForZoneExist`) and Cloudflare auto-enrols proxied zones with a
site plus a catch-all rule (host `*`) — minutark.ee and eid-demo.com both carry one. So the
consumer profile ADOPTS by construction: the Workspace looks the zone's site up
(`cloudflare_web_analytics_sites`) and exports its tag (output `rum_zone_site`, `""` = none); the
next render reads that output off the observed Workspace into a **literal** `import` block
(Terraform 1.5 — provider-terraform v1.1.1 — takes only literal import ids) and manages the site in
the claim's mode (`.spec.rum`, operator ruling 2026-11-30):

| `rum` | Cloudflare setting | rendered site | zone with no site |
|---|---|---|---|
| `auto` | Enable | `auto_install`, `enabled`, `lite = false` | created |
| `auto-excluding-eu` (**default when absent**) | Enable, excluding visitor data in the EU (the dashboard default) | `auto_install`, `enabled`, `lite = true` — EU visitors are not measured | created |
| `"off"` | Disable | `auto_install`, `enabled = false` (the API accepts it only with `auto_install`) | nothing |

`off` adopts and DISABLES rather than rendering nothing: an auto-enrolled site would otherwise keep
injecting the snippet (the hole the old `rum: false` had). Cloudflare's fourth mode, **manual
snippet installation** (`auto_install = false`), is deliberately not offered until a stack asks
for it. The site a Workspace created comes back from its own lookup, and its import is then a
no-op. `cloudflare_web_analytics_rule` (host = the route, paths = ["*"]) renders only when no
catch-all rule covers the zone (`off`: none). Convergence takes two applies on a fresh claim (the
first only exports the tag). **Deletion edge:** the site sits in the claim's Workspace state in
every mode — usually Cloudflare's auto-enrolled site with its history, which this platform did not
create — so it carries `prevent_destroy`: deleting the claim fails the destroy loudly instead of
deleting the site. The block never drops once rendered: a render that lost the observed output
falls back to the Workspace's last rendered module (block + import id), and a profile change away
from `consumer` is refused by the render, naming the same `state rm`. Once managed, the block is
sticky: if the site is later deleted out-of-band, `"off"` re-creates it disabled rather than
rendering nothing. To delete a consumer claim, first
`terraform state rm cloudflare_web_analytics_site.rum` in its Workspace (the site then stays in
Cloudflare, untouched). Two consumer claims on one zone manage the same site — keep their `rum` equal. The token needs Account Settings **Read** (every RUM GET) and **Write**
(`tofu/cloudflare-token/ingress-write.tf`); the cf-api-proxy allowlist passes the account-scoped
paths (#1322/#1324). `ha.teststuff.net` (an app behind mTLS, not a page we optimize) sets
`rum: "off"`; its zone has no site, so nothing renders beyond the lookup.

## Remote access to Home Assistant (the original leg, LIVE 2026-06-06)

Goal was: reach **Home Assistant from the phone, anywhere**. `https://ha.teststuff.net` returns
**403 without a client cert** (mTLS + WAF enforcing) and serves HA **with** it — verified from
the phone on mobile data. The phone `.p12` is at `~/.claude/cloudflare/ha-client.p12`
(`scripts/make-client-p12.sh` regenerates).

**Since 2026-10-26 it is a PublicRoute claim** — `home-assistant/ha`
(`argocd/resources/ha-publicroute/publicroute.yaml`, app `argocd/platform/ha-publicroute.yaml`):
consumer profile, `mtls.enforce`, `cacheRule: false`, `rum: "off"`, 2 connectors beside HA. **Why
then:** Cloudflare emailed an upgrade notice (cloudflared ≥ 2026.10.2); Renovate had merged
2026.10.2/.3/.4 into the composition AND the tofu variable (one version-set PR each time), the two
oracle claims took every bump on merge, and the ha connector sat on 2026.10.1 for 11 days —
its pin lived in a root applied by hand, so the merged pin had no deploy edge (the G16 resight,
[`dependency-upgrades.md`](dependency-upgrades.md) §Gap register). The fix is structural: what
drifts or pins moved into the reconciled claim; what stayed in tofu is credential/singleton
class with no pin.

**The split:**

| Piece | Owner | Why |
|---|---|---|
| tunnel + config + connector token + `cloudflared` Deployment | the claim (Crossplane Workspace + composed Deployment) | the pinned, drifting piece — a merged pin IS the deploy |
| `ha` CNAME, the mTLS **enforcement** ruleset (zone custom phase) | the claim — ADOPTED at the cutover (`.spec.imports`, zero gap) | DNS + WAF write are in the composition's token |
| client key/CSR/cert (the phone credential), managed-CA **hostname association** | `tofu/cloudflare/mtls.tf` | SSL/Certificates write, which the composition's token does not carry (re-minting it is a Tier-0 act, docs/secrets.md); the association is a per-zone singleton; `make-client-p12.sh` reads `tofu output` |

**Cutover (2026-10-26, in a declared window):** the claim's first apply imported the record and
the ruleset and UPDATED both in place — the CNAME re-pointed to the claim's tunnel, the ruleset
kept its live name (a rename would replace it) and gained the ADR-123 operational-path rule
before the mTLS rule, so `ha` never answered without the 403; then, only after the new connector
had registered, `tofu/cloudflare` was applied: the CNAME and ruleset FORGOTTEN (`removed`
blocks, `destroy = false` — `tofu/cloudflare/removed.tf`), the old tunnel, its config, the token
Secret, the Deployment and the `cloudflared` namespace destroyed.

**Decisions** (detail: ADR-050…054): transport = **Cloudflare Tunnel** (outbound-only, no WAN
port-forward, CGNAT-proof); auth = **mTLS via Application-Security / SSL Client Certificates**,
NOT Cloudflare Access — Cloudflare has TWO mTLS mechanisms and only this one is Free-plan
(Access mTLS is Enterprise; managed-CA client certs + WAF custom rules are not). The client
cert rides the TLS handshake, so the HA companion app works with no interactive login; HA's own
login + TOTP stays as a second factor. **Don't buy Pro for teststuff.net** — nothing this leg
uses needs it. IaC = OpenTofu + the official `cloudflare/cloudflare` provider (NOT Crossplane's
community CF providers — they lag; note this predates ADR-101, whose composition drives the
SAME tf provider via provider-terraform Workspaces, which is the reconciliation).

**Request chain** for a proxied tunneled hostname: (1) L3/L4 DDoS drop → (2) TLS termination —
mTLS *validates* here, records `cf.tls_client_auth.*`, does not block → (3) rules pipeline —
WAF custom rule **enforces** (`http.host in {"ha.teststuff.net"} and not
cf.tls_client_auth.cert_verified` → Block) → (4) cache (HA passes through) → (5) Access —
skipped, no Access app exists → (6) tunnel egress via `cloudflared` → in-cluster HA → (7) HA
login + TOTP. CNAME gotcha: enable mTLS on the **specific hostname**, not the CNAME target.

**What `tofu/cloudflare/` contains** (since the 2026-10-26 retrofit — credential/singleton
class, **no dependency pin a running thing consumes**): the mTLS credential chain
`tls_private_key` → `cloudflare_client_certificate` (zone managed-CA) +
`certificate_authorities_hostname_associations` (per-zone **singleton**); DNS records `wg`
(existence only, ddclient owns the content) and `*.local` A → 127.0.0.1 (DNS-only); the minutark
product-zone bootstrap. Until the retrofit it also held the tunnel, the `ha` CNAME, the WAF
ruleset and the `cloudflared` namespace/Secret/Deployment (digest-pinned — the pin that drifted).
Lesson that keeps recurring: don't trust model memory for CF v5 — provider GitHub docs + a
credential-free `tofu validate` before any apply.

## Rollout gotchas (hit + fixed 2026-06-06; +1 2026-08-08)

1. **502, cloudflared dialing `127.0.0.1`.** The connector pod's `resolv.conf` has
   `search … teststuff.net` + `ndots:5`, so the Go resolver appended search domains to the
   origin FQDN `home-assistant.home-assistant.svc.cluster.local` → tried
   `…svc.cluster.local.teststuff.net`, which **matches the `*.local.teststuff.net → 127.0.0.1`
   wildcard** (the name ends in `.local.teststuff.net`). cloudflared took that first answer and
   dialed loopback. Fix: a **trailing dot** on the origin host (`…svc.cluster.local.:8123`) →
   absolute name, no search expansion. ⚠️ This is a cluster-wide landmine: any client using a
   full `.cluster.local` name *without* a trailing dot can hit the wildcard.
   **Bit again 2026-09-22** when Talos v1.14 started applying the DHCP search domain on metal nodes
   (FU-277): the LAN answer is now NXDOMAIN for all of `local.teststuff.net` (Unbound DNSBL policy,
   `ansible/group_vars/opnsense.yml` `unbound_nxdomain_wildcards`); the public wildcard is unchanged.
2. **400, "reverse proxy not configured".** HA rejects requests carrying `X-Forwarded-For`
   unless trust is configured. cloudflared sends XFF; the LAN HAProxy path does **not**, which
   is why HAProxy worked with no `http:` block. Fix: `http.use_x_forwarded_for: true` +
   `trusted_proxies: [10.244.0.0/16]` (cluster pod CIDR) in `homeassistant/ha-config/
   configuration.yaml`. `http` only loads at startup → needs a full HA restart, not a reload.
3. **(2026-08-08, token root) Provider v5 "inconsistent result after apply" on
   `cloudflare_api_token` modify = ORDERING, not failure.** Editing a token's permission
   groups errors with four "Provider produced inconsistent result" messages — the API returns
   policies/groups in a different order than sent and the provider doesn't normalize. The
   mutation LANDS anyway: verify live (`/user/tokens/verify` with the STORED value — it does
   not rotate on modify — then hit the endpoint the permission was for), then re-`plan`; if
   the plan shows only a policy/group reorder, it is cosmetic. Confirmed on the
   `observability-read` audit-logs fix: apply "failed", audit endpoint worked seconds later.
   **Addendum 2026-09-13 (`jail-read-all`, 146 + 45 filtered groups):** for large lists the
   API's read-back order is ARBITRARY — not catalog order, not by id, not by name, not reversed
   (measured) — so no HCL expression reproduces it and the plan shows a standing permutation of
   `~ id` lines on that one token. Read such a plan by its `+ { id = … }` / `- { id = … }`
   elements (a real widening/narrowing); a pure `~` cascade is nothing. Never apply the mint
   root for THAT diff alone (it re-errors identically). Upstream #5548/#5710 are closed and
   the bump to 5.25.0 (#1636) did NOT fix it, so `scripts/cloudflare-token-tf.sh` excludes that
   resource from plan/apply by default and runs a targeted plan afterwards that reports real
   `+`/`-` elements; `CF_INCLUDE_READ_ALL=1` includes it (FU-239).

4. **(2026-09-03, goal #1302 assembly) `Composition.spec.compositeTypeRef` is IMMUTABLE.** Moving
   the PublicRoute composition from v1alpha1 to v1alpha2 in place was rejected by the API server
   (`Value is immutable`), ArgoCD's server-side-apply sync retried forever, and the XRD — which
   had already flipped its referenceable version — left the live composite reporting "referenced
   composition is not compatible". Un-wedged with `kubectl replace --force` from master; composed
   resources (Workspace, cloudflared) are owned by the XR, not the Composition, so nothing
   serving was touched. Next time: either a NEW composition name per XR version, or the
   `argocd.argoproj.io/sync-options: Replace=true` annotation on the Composition for the flip
   commit. Companion gotcha: a version that makes a field REQUIRED (`profile`) strands every
   stored composite lacking it (`spec.profile: Required value`) until its CLAIM is updated in the
   owning -iac repo — the apex claim sat Synced=False (Ready=True, still serving) until
   oracle-iac#530.

7. **A backend flip on a live claim has TWO windows, and only the first is the platform's (2026-09-03,
   the minutark apex placeholder → static site).** (a) **The 502 window**: ArgoCD prunes the old
   Service the moment the -iac commit syncs, but the tunnel keeps the old origin until the Workspace
   reconciles the claim's new `backend` (provider-terraform's poll, or a nudge) and cloudflared logs
   `Updated to new configuration … version=N+1` — ~2 min here; every uncached path 502s meanwhile.
   Choreograph it: change the claim first, watch `GET accounts/{a}/cfd_tunnel/{id}/configurations`
   for the version bump, THEN remove the old Service. (b) **The cache window is longer and is the
   consumer's**: the edge kept serving the placeholder's `/` as a HIT (age 50 min at the flip) and
   will until its TTL runs out — a silent origin (no `Cache-Control`; nginx here) gets Cloudflare's
   default 120 min on 200s, 3 min on 404s; the `max-age=14400` clients see is the zone's **Browser
   Cache TTL** (4 h), not the origin. **No token we hold carries `Cache Purge`** (a zone-scope
   permission group; nobody mints it) — so a flip cannot be hurried short of the dashboard. Either
   the origin sets `Cache-Control` (request-map row `CTR-CACHE`, oracle-fleet#414) or the tofu-apply
   token gains `Cache Purge` for launch-day hygiene (operator mint). The RUM `Synced=False` on the
   same Workspace did NOT block the tunnel update — terraform applied the other resources.

Client-side gotchas from the phone rollout: a cached NXDOMAIN needs **airplane-mode toggle**
(force-stop doesn't flush system DNS; Chrome masks it via DoH, the HA app's WebView doesn't);
the companion app's Internal URL stays `homeassistant.teststuff.net` (LAN HAProxy, NXDOMAIN
off-LAN) and External must be `https://ha.teststuff.net` — pointing External at the LAN name
works on WiFi and dies on mobile.

5. **A storage-version flip with a new REQUIRED field strands the stored XR on TWO things, not
   one (2026-09-03, the G-G rollout, oracle-iac#530).** Gotcha 4 covers the claim manifest;
   after the claim moved to `v1alpha2 + profile`, the composite STILL refused: its
   `spec.claimRef.apiVersion` was pinned at `v1alpha1`, so the claim controller declined to
   propagate the new field ("refusing to operate on composite resource … not bound to this
   claim") while the XR controller could not update the XR without it (`spec.profile: Required
   value`). Neither side can move first. Un-wedge = two merge patches on the XR, composed
   resources untouched (the tunnel served throughout):
   `kubectl patch xpublicroute <xr> --type merge -p '{"spec":{"profile":"<class>"}}'` then
   `… -p '{"spec":{"claimRef":{"apiVersion":"platform.teststuff.net/v1alpha2"}}}'`. Design
   consequence for the NEXT XRD rev: ship a conversion webhook, or add the field as optional
   with the class default and make it REQUIRED one rev later, once every stored XR carries it.

6. **Free-plan entitlement + phase legality of the api-profile rulesets (2026-09-03, pre-merge
   dry-run for oracle-iac#532).** The composition's first api shape was rejected by the API on
   `minutark.ee` (Free) — invisible to `tofu validate`, which checks HCL, not entitlements. Probed
   by POSTing the exact rendered payloads THROUGH the deployed cf-api-proxy (the Workspace's own
   path: allowlist + ingress-write token + plan), then deleting what landed (204s; zero residue):

   | payload | verdict |
   |---|---|
   | rate limit, `characteristics = ["ip.src"]` | ✗ 20155 `characteristics field is missing 'cf.colo.id', this is required as ratelimiting counting is processed at colocation level only` |
   | rate limit, `["cf.colo.id","ip.src"]`, period 60 | ✗ `not entitled to use the period 60, can only use a period among [10]` |
   | rate limit, period 10 / timeout 10, with the JSON 429 custom response | ✓ created (custom response accepted at create despite the docs' Pro+ note; serve-time = #1334 check 1) |
   | Skip `products`+`phases` in `http_request_firewall_managed` | ✗ 20120 `skip action parameter phase 'http_request_sbfm' is not authorized` |
   | same Skip in `http_request_firewall_custom` | ✓ created |

   Consequence: a `terraform apply` is not transactional — with the old shape the tunnel, tunnel
   config, CNAME and cloudflared would have landed and the route gone PUBLIC with no rate limit
   and no Skip (Workspace `Synced=False` forever). Composition fixed in the same change (period
   10 s, ⌈threshold/6⌉ per window, `cf.colo.id`, Skip + preflight in ONE custom-phase ruleset).
   Doctrine: a NEW Cloudflare resource shape is dry-run through the proxy before its first claim
   merges — `tofu validate` proves syntax, only the API proves entitlement.

8. **Two more Free-plan/API-model limits, probed the same way for FU-206 (2026-09-17, through
   cf-api-proxy against `minutark.ee`; every probe deleted, zero residue).**

   | payload | verdict |
   |---|---|
   | a SECOND `kind = "zone"` ruleset in a phase that already has one | ✗ 20217 `'zone' is not a valid value for kind because exceeded maximum number of zone rulesets for phase …` — **the one-ruleset-per-phase-per-zone limit, finally observed live** (it was "expected from the API model, not yet observed" since 2026-09-02). It fails LOUDLY at create, so a colliding claim wedges its own Workspace rather than replacing the incumbent's rules. |
   | `block` + `action_parameters.response` in `http_request_firewall_custom` | ✗ `not entitled to use a custom response` — and note the asymmetry: the SAME account gets a custom 429 body in the `http_ratelimit` phase (gotcha 6). Entitlement is per phase, not per plan. |
   | `block`, no `action_parameters`, `starts_with(http.request.uri.path, …)` in the expression | ✓ created; serves Cloudflare's 403 block page. `starts_with()` is entitled on Free (unlike `matches`, which needs a paid plan). |

   Consequence: FU-206's edge leg carries no structured body, and the CORS preflight rule shipped
   in #1304 — `block` with a structured 403 in this phase — **would have failed at apply for the
   first claim that set `.spec.origins`**; it never had, so the defect was latent. Both corrected
   in the FU-206 change.

9. **Request-header transform on Free: ENTITLED (2026-09-23, same proxy, same zero-residue
   recipe — for the origin mark, oracle-fleet#667).** The doctrine cuts both ways: a ✓ is worth
   probing for too, because the alternative design was an origin-side compare costing a stack
   rewrite.

   | payload | verdict |
   |---|---|
   | `rewrite` + `headers.<name>.operation = "set"` **and** `"remove"`, both rules in ONE `http_request_late_transform` zone ruleset, `ip.src` in the expression | ✓ created (2 rules), `DELETE` 204, zero residue |

   Confirmed in the same call: `http_request_late_transform` was the only unoccupied request
   phase on `minutark.ee` (the pre-state list holds cache-settings, dynamic-redirect, ratelimit,
   firewall-custom), so the origin mark does **not** hit the one-ruleset-per-phase limit — it
   spends the last free request phase on that zone. Docs corroborate the plan surface:
   [Transform Rules availability](https://developers.cloudflare.com/rules/transform/) is
   Free-plan with **10 active rules per zone and NO regex** (these expressions use `eq`/`and`/
   `not` only), and the set+strip pair is Cloudflare's own header-injection defence — the
   `Client-Cert` forwarding example carries the same warning verbatim ("ensure that … can only
   originate from this transform rule"). No cf-api-proxy change was needed: the `rulesets`
   allowlist entry is phase-agnostic by design.

10. **A tunnel that is DOWN gets no stale serving — only a still-FRESH cached copy survives
    (2026-10-16 drill on teststuff.net: a throwaway jail-run tunnel + a cache rule identical to
    minutark's consumer rule, warmed at both colos the jail lands on, then broken three ways;
    zero residue).** Cloudflare documents stale-on-error for an origin that "returns a 5xx or
    cannot be reached", and that holds while the CONNECTOR is up: origin 502 and origin process
    dead both answered `200 STALE` — even for `Cache-Control: no-cache`, which the Cache-Control
    table says "does not serve stale". With the connector gone, every copy that needed
    revalidation (`no-cache`, `max-age=0`, `max-age=0, stale-if-error=604800`) answered
    **`530` / error 1033** — the tunnel lookup runs before the cache's error path — while a
    `max-age=600` copy kept answering `200 HIT`. So a consumer page survives a pod outage on
    today's headers, but a cluster/WAN outage only for the remainder of its edge TTL; outlasting a
    long one needs a long edge TTL + a purge on rollout (no token holds Cache Purge) or serving the
    static site off the home origin. Custom error pages, the other escape, are paid-plan only.

## Cloudflare MCP

`github.com/cloudflare/mcp-server-cloudflare` — 13 Cloudflare-hosted remote servers, mostly
read-only. The **Docs** server (`https://docs.mcp.cloudflare.com/mcp`) is wired into this
project (local scope) and fixes "model too old / UI hides IaC options". No token-management
server exists (define tokens in tofu). The read servers (GraphQL, Audit Logs, CASB, DNS
Analytics) aren't self-hostable → the jail uses `homelab-observability-read` directly instead.

## History (2026-06, all ✅ — kept for the record)

- **Route53 → Cloudflare, clean slate** (2026-06-05): imported zero records; kept only
  `*.local.teststuff.net → 127.0.0.1` (work use: local envs with self-signed TLS) and added
  `ha`. Deleted dead records (`burger`/`rancher` — internal-IP leaks; retired projects and
  their ACM validation CNAMEs). AWS cruft cleanup ran via `scripts/aws-cleanup-legacy.sh`.
- **NS cutover** ✅: `teststuff.net` is registered at **Route53 Domains** (so are `eid-demo.com`
  + `taranortaltest.net`); its NS were repointed to Cloudflare's two. Domain registration stays
  at AWS, auto-renew ON.
- **ACME swap** ✅ (real renewal verified): certs were DNS-01 via Route53; now
  `dns_cf` with the `homelab-acme-dns` token (`tofu/cloudflare-token/acme-dns.tf`,
  `ansible/opnsense-acme.yml`; export `ACME_CF_TOKEN` for ACME-touching playbook runs).
- **FU-036 (still open, needs admin SSO)**: the orphaned Route53 **hosted zone**
  `ZCGRPARGVE3CW` still exists — delete the stale `burger` A record first (Route53 refuses to
  delete a zone with more than apex NS+SOA), then the zone:
  `aws sso login --profile rasmus && ZID=ZCGRPARGVE3CW && aws route53 change-resource-record-sets --hosted-zone-id $ZID --change-batch '{"Changes":[{"Action":"DELETE","ResourceRecordSet":{"Name":"burger.teststuff.net.","Type":"A","TTL":300,"ResourceRecords":[{"Value":"192.168.2.3"}]}}]}' && aws route53 delete-hosted-zone --id $ZID`
  — this is the hosted zone only; leave the domain registration alone.
