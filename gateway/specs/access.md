---
id: GW-ACCESS-INVENTORY
use-cases: [UC-1]
---
# Access — the role × stack × service inventory

Operator ruling (2026-10-15): the role × stack × service [access inventory](glossary.md#access-inventory)
is P2 scope. **One table**: rows are roles, columns are services, cells are `allowed` / `denied` /
`🚧 WIP`. v0 enforces **only the rail columns** (`roles.<role>.rails` in the policy —
[GW-SESSIONS-ADMIT](endpoints/sessions.md#gw-sessions-admit)), plus who may call the control plane
for which stack and role ([GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth) — per caller
ServiceAccount, not per role, so it is a row of the enforcement table below, not a column); every other column documents
today's reality as the launchers render it (`agents/agent-session.sh`, `agents/stacks.json`,
`agents/reviewer-session.sh`, `agents/coordinator-session.sh`, `agents/coordinator/responder-argo.yaml`,
`agents/coordinator/fix-debounce-argo.yaml`, `agents/coordinator/deep-dig-argo.yaml`, `agents/coordinator/island-rules-digest-argo.yaml`,
`agents/retro-session.sh`, `agents/research-fanout.sh`, the AgentStack composition's prober,
`agents/specs-reviewer-session.sh`) and is marked unenforced. Read 2026-10-15 (specs reviewer row
added 2026-10-16); a cell is what the launcher does, not what a doc says it should.

## Flow overview

```mermaid
flowchart LR
  R["POST /sessions\nrole × stack"] --> S["rail anthropic\n(the subscription)"]
  R --> G["rail opencode\n(Go)"]
  R --> O["rail openrouter"]
  S & G & O --> V{"rail in roles.&lt;role&gt;.rails?"}
  V -->|yes| A["dispatch on that rail"]
  V -->|no| D["defer: role-rail-denied"]
  R -.-> C["the caller's ServiceAccount\n(policy callers)"]
  R -.-> U["git identity · stack MCP · browser MCP\n(unenforced — the launchers' reality)"]
  click R href "#gw-access" "GW-ACCESS — the enforced half" _self
  click S href "#who-may-ride-the-subscription-rail" "Who may ride the subscription rail" _self
  click G href "#who-may-ride-the-go-rail" "Who may ride the Go rail" _self
  click O href "#who-may-ride-the-openrouter-rail" "Who may ride the OpenRouter rail" _self
  click V href "#gw-access" "GW-ACCESS — the policy's roles map" _self
  click A href "#gw-access" "GW-ACCESS — a listed rail dispatches" _self
  click D href "#gw-access" "GW-ACCESS — an unlisted rail defers" _self
  click C href "#role-and-caller" "Role and caller — the callers map" _self
  click U href "#the-inventory-today-by-launcher" "The inventory, by launcher" _self
```

A role asks for a rail; the policy's `roles.<role>.rails` list answers
([GW-ACCESS](#gw-access)). Who may ask at all, for which stack and role, is the policy's
`callers` map ([Role and caller](#role-and-caller)); the columns no gateway code reads are the
[inventory](#the-inventory-today-by-launcher).

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-ACCESS](#gw-access) | the enforced half |  |

## The inventory (today, by launcher)

| role | rail `anthropic` | rail `opencode` | rail `openrouter` | git identity | stack MCP (`spec.mcp`) | browser MCP |
|---|---|---|---|---|---|---|
| worker | allowed — claude harness, `ref:agent-egress/claude-session-<ns>` (a Secret in the platform namespace, never in the ride's; the old proxy reads stack and role from that Secret's `identity-namespace` label, not from the caller); under the opt-in below: the gateway's walk (the deployed policy's worker rails list it since 2026-10-24; the `policy-default` world drops it — [GW-ACCESS](#gw-access) ⚖) | allowed — `opencode-go/*` models on the claude harness; **opt-in `AGENT_GATEWAY=sessions` (FU-270, platform stack only, ⚖ env knob, no claim field yet):** admitted through `POST /sessions` with `bind` (the pod's namespace, ServiceAccount and name), authenticated as the dispatcher's ServiceAccount (`platform-agents:agentstack-loop`; the jail canary mints that SA's token — [GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth)) — the launcher never sees the token: the pod pulls its `env` from `POST /sessions/{id}/env` with its projected ServiceAccount token (audience `agent-gateway`, TokenReview'd, at most once — [GW-SESSIONS-PULL](endpoints/sessions.md#gw-sessions-pull)); no Secret, no ref rail, the gateway's model and harness | allowed — goose/opencode, `ref:<ns>/<project>-openrouter` (session key); under the opt-in: the gateway's walk past a full [Go rail](../../docs/agents/chainless-redesign.md), the stack key resolved gateway-side (no ref in the pod) | broker — `GIT_CRED_BROKER_URL` per-op token, no standing Secret (FU-089) | allowed when the claim sets `spec.mcp.endpoint` (`stack-mcp`, #1041/#1276) | denied — no pod renders it (jail sidecar only) |
| reviewer | allowed — **every stack:** admitted through `POST /sessions` as role `reviewer` for the stack that claims the repo (`agents/stacks.json`), caller that stack's loop ServiceAccount (`<stack>-agents:agentstack-loop`, its `review-<stack>` cron), with no `harness` (the harness follows the cell; the pod runs claude, codex, opencode and goose, the policy's `roles.reviewer.harnesses`), bound to the reviewer pod, which pulls its env — no ref rail and no `AGENT_GATEWAY` knob; an admission that is deferred or refused creates no pod, and the review waits for the next tick; a repo that no stack claims, and an explicit `--model`, are refused before any request | allowed — the gateway's walk onto a Go cell, on claude or opencode by the cell's dialect; the role's `harnesses` list passes over a Go cell this pod cannot run ([GW-SESSIONS-ADMIT §A role's harnesses](endpoints/sessions.md#a-roles-harnesses)) | denied — the policy's reviewer rails list no openrouter; an answer whose harness this pod cannot run fails closed in the launcher, and the review waits | standing — `reviewer-git` Secret `GH_TOKEN` (the homelab-reviewer App) | allowed when the claim sets it (`--mcp-config`) | denied |
| specs reviewer (gateway role `reviewer`) | allowed — the FIRST launcher admitted through `POST /sessions` (ADR-155, FU-270 dogfood), as the caller `agent-coordinator:specs-review` — the tick's own SA, #2685 (GW-SESSIONS-AUTH): `env` exported verbatim, no ref rail | allowed — the role's failover, as the gateway walks it | denied — the role's list | standing — `specs-reviewer-git` Secret `GH_TOKEN` (the homelab-specs-reviewer App; absent = shadow, no verdicts) | denied — none rendered (inputs are a diff, a body, a CI log) | denied |
| coordinator | allowed — `ref:agent-coordinator/coordinator-claude`; **the platform stack's headless sessions (FU-270):** admitted through `POST /sessions` IN the session pod, unbound, as that pod's own ServiceAccount (the loop's `platform-agents:agentstack-loop`; a jail-launched pod `agent-coordinator:agent-coordinator`) via `agents/gateway-admit.sh` — the dispatch `env` handed to the harness the answer names (claude, codex, opencode or goose, the policy's `roles.coordinator.harnesses`), the gateway's model; **a fix-debounce set-pass** (as the set's one non-platform stack, else platform) likewise, as `agent-coordinator:agent-coordinator` in the responder row's unbound lane shape, run by `agents/harness-run.sh` and reporting its outcome; **the island intake sitting (tier `heavy`)** in the same shape as its own SA, `agent-coordinator:island-intake`, except for the harness, which each request names: `claude` first, and for the author and the repair one more request naming `codex` when the first is deferred or answered on the Go rail — that session then runs codex and no claude; a lens asks once and runs claude only (`islands/intake/specs/sitting.md`, INTAKE-SITTING-ADMIT) | allowed — a stack whose `coordinatorModel` is `opencode-go/*` (none today: platform's `opencode-go/deepseek-v4-flash` went back to `opus` on 2026-10-27, #2960); the admitted headless session: the gateway's walk onto a Go cell, on claude or opencode by the cell's dialect | denied — class `dispatch` rails = subscription only | standing — `coordinator-git` Secret `GH_TOKEN` (ESO); the island intake sitting: its own `homelab-intake` App's `intake-git` (and the read-only `intake-read-git` for a stack's source repos), never `coordinator-git` (`islands/intake/specs/access.md`) | denied — none rendered | denied |
| responder | allowed — `ref:agent-coordinator/coordinator-claude`; **every triage and the deep dig: admitted through `POST /sessions`** (FU-270 rollout, unbound — `agents/gateway-admit.sh` `gw_admit_lane`, caller `agent-coordinator:responder` for the triage and `agent-coordinator:agent-coordinator` for the deep dig; the dispatch `env` is handed to the harness the answer names (claude, codex, opencode or goose), run by `agents/harness-run.sh` under a wall clock, and each session reports its outcome ([GW-SESSIONS-OUTCOME](endpoints/sessions.md#gw-sessions-outcome)). The policy's `roles.responder.harnesses` names all four, so the walk names `goose` where `opencode` is struck for the task ([§A role's harnesses](endpoints/sessions.md#a-roles-harnesses)). The `codex` rail is walked the same way) | allowed — the role's failover as the gateway walks it, on claude or opencode by the cell's dialect | denied — class `dispatch` | standing — `responder-git` `GH_TOKEN` (triage), `coordinator-git` (deep dig) | denied — none rendered | denied |
| retro | allowed — the claude-harness cell (`harnessA`); **every stack that `agents/retro-project.sh` maps (platform, oracle, sleep): admitted through `POST /sessions` as role `retro`** (FU-270, operator rulings 2026-11-01 and 2026-12-21), caller `agent-coordinator:agent-coordinator` bound into the stack's retro ride namespace (`openrouter-operator`, `oracle-fleet`, `sleep-tracking`), the gateway's model, the report named after the served one; a cell that is not admitted does not run; **the island rules digest** (`agents/coordinator/island-rules-digest-argo.yaml`) admits one unbound session as role `retro`, caller `agent-coordinator:agent-coordinator`, run by `agents/harness-run.sh` on the harness the answer names (claude, codex, opencode or goose, the policy's `roles.retro.harnesses`, so `goose` where `opencode` is struck for the task; a retro cell names its `harness`, which the list does not bound), and reports its outcome | allowed — the gateway's walk (the goose cell's openai dialect), every stack the map holds (platform, oracle, sleep) | allowed — the gateway's walk, every stack the map holds (platform, oracle, sleep); no cell mints or rides a key of its own | standing, read-only — `RETRO_GH_TOKEN` file mount (retro-git.yaml, #2171); the broker URL is not rendered; the island rules digest: `coordinator-git` | inherits the worker launcher's knob | denied |
| prober | allowed — the parent of every stack's prober (`probe-platform`, `probe-oracle`) is admitted by the gateway: `POST /sessions` as role `prober`, caller the stack's `agentstack-loop`, unbound, the gateway's model, no ref rail | denied — not rendered | denied — not rendered; **under the opt-in: the entry canary** ([GW-CATALOG-OR](endpoints/catalog.md#the-entry-canary)) — `gateway/scripts/canary-entrants.sh` admits one prober ride per candidate cell (`canary: {model, provider}`, harness opencode) as the dispatcher's ServiceAccount, whose `callers` entry grants `prober` beside `worker` ([GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth), 2026-10-20) — unbound | broker — the loop git token fetched with the pod's SA token | denied — none rendered | denied |
| researcher | allowed — **every stack: each arm admitted through `POST /sessions` as role `researcher`** (FU-270, operator rulings 2026-11-01 and 2026-12-21), the jail minting the token of the loop ServiceAccount of the stack that claims the project (`<stack>-agents:agentstack-loop`; `AGENT_GATEWAY_CALLER_SA` overrides it), no draw — the gateway's model, recorded per arm; an arm that is not admitted does not ride (`no ride (<cause>)` in the arm table); a project that no stack claims is refused before any arm starts | allowed — the gateway's walk, every stack | allowed — the gateway's walk, the stack key resolved gateway-side (no ref in the pod); no pool draw | broker — inherits the worker launcher | inherits the worker launcher's knob | denied |

Until [#4822](https://github.com/teststuffstash/homelab/issues/4822) is done a launcher's refused admission waits, takes the ref rail, or ends the retro cell or research arm, its own script says which, and the ref rail leaves with the old proxy.

| column | enforced by v0? | enforcement point | what "enforced" would mean later |
|---|---|---|---|
| rail `anthropic` / `opencode` / `openrouter` / `codex` | **yes** | `POST /sessions` — `roles.<role>.rails`; a rail not listed is `defer: role-rail-denied`, and no session means no data-plane credential | — |
| control-plane caller (who may call `/sessions`, for which stack, role and bind namespace; who may list and judge) | **yes** (`enforce` since 2026-10-17) | `POST /sessions`, `GET` / `DELETE /sessions/{id}`, `GET /sessions?task=` — the policy's `callers`, keyed by the caller's reviewed ServiceAccount ([GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth)); a known caller outside its entry is refused in both modes, a caller with no valid token is counted under `observe` and refused under `enforce` | — |
| git identity | no | the launchers render it; the broker is `openrouter-proxy`'s `/git-token` today and leaves for its own service (FU-269, ADR-139 step 1) | the broker consults the session's role before minting |
| stack MCP | no | the launcher reads the claim knob and renders the harness config | the gateway's `env` carries the MCP config; the knob moves into the policy |
| browser MCP | no (and not reachable) | the browser sidecar is a jail-host network (`jail-browser`); no cluster pod joins it | a decision, not a wiring — `🚧 WIP` until one exists |

### Role and caller

Which CALLER may ask for which role is the policy's `callers` map, per
ServiceAccount ([GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth)): the platform loop's
dispatcher SA (`platform-agents:agentstack-loop`) `worker` + `prober` — its graduated workers, the
entry canary's rides and the `probe-platform` tick's parent session (the parent of every stack's
prober, `probe-platform` and `probe-oracle`, is admitted by the gateway: one unbound session through
the shared helper) — and `coordinator` +
`reviewer` (bind namespace `platform-agents`) for the loop's coordinator and
reviewer pods — the coordinator session admits unbound from its own pod (operator ruling 2026-11-01: the platform lanes move onto the
gateway; granted ahead of the launchers, which adopt the shared admission helper
`agents/gateway-admit.sh` one PR at a time — every platform launcher in the inventory above has, except the specs reviewer, which predates the helper and keeps its own `/sessions` calls in `agents/specs-reviewer-session.sh`),
plus `researcher` for the jail's research fan-out, which impersonates the loop SA of the stack that claims the project (every loop's entry holds the role);
the coordinator namespace's shared SA (`agent-coordinator:agent-coordinator`) `coordinator` +
`responder`, no bind — the deep dig and fix-debounce lanes, each one
unbound session (the fix-debounce set-pass's `dispatch-unit` class maps to `coordinator`) — and
`retro`, bound into `openrouter-operator`, `oracle-fleet` and `sleep-tracking`, for the retro cron's
cells (worker-launcher rides in the retro ride namespace of the cell's stack, `agents/retro-project.sh`; a jail retro run mints this account) and, unbound, the island rules digest; the island intake sitting's own SA (`agent-coordinator:island-intake`)
`coordinator` only, no bind — it admits its sessions one at a time; the responder's own SA
(`agent-coordinator:responder`) `responder` only, no bind — one unbound triage session per alert; the oracle loop's SA (`oracle-agents:agentstack-loop`) the platform loop's five roles for stack `oracle`, bound into `oracle-agents`, `oracle-fleet` and `oracle-iac` (operator ruling 2026-12-21, homelab#4746; the `probe-oracle` tick's parent session, and its nested mission child on the codex rail since 2026-10-24); the circles loop's SA (`circles-agents:agentstack-loop`) and the sleep loop's SA (`sleep-agents:agentstack-loop`) the same five roles, each for its own stack, bound into that stack's loop namespace and its repo namespaces that hold an `agentstack-worker` SA (the same ruling) — granted ahead of their launchers; the idp loop's SA (`idp-agents:agentstack-loop`) the same five roles for stack `idp`, bound into `idp-agents`, `idp-iac`, `idp-system` and `tara-reference` (a stack claimed 2026-12-23, under the same ruling; its coordinator is on since 2026-12-24); the four coordinator-namespace dispatchers hold every stack; the oracle workbench prober's SA (`oracle-agents:agentstack-workbench-run`) `prober` only, no bind — the oracle jail's hand-driven prober sessions, never as `agentstack-loop` ([GW-SESSIONS-AUTH](endpoints/sessions.md#gw-sessions-auth)); the specs reviewer's SA (`agent-coordinator:specs-review`) `reviewer` +
`worker` — the tick and its shadow cell; the [judge](glossary.md#judge)'s SA
(`agent-coordinator:outcome-judge`, the deploy-revert chain's judge step, FU-270 (b)) no role at
all — `outcome: any`, so it lists a task's sessions and reports `wrong-verdict` on them
([GW-SESSIONS-OUTCOME](endpoints/sessions.md#gw-sessions-outcome)). No other caller, no wildcard;
the deployed map is `argocd/resources/agent-gateway/policy.json` (`kustomization.yaml` comments it).

## Per stack

The service set is the same for every stack; what differs per stack is which credential each
rail resolves to and which rail the coordinator rides today (`agents/stacks.json`, the
committed mirror of the cluster claims — the cluster wins at runtime).

| stack | `coordinatorModel` (mirror) | coordinator rail today | openrouter credential | `spec.mcp` |
|---|---|---|---|---|
| sleep | `sonnet` | anthropic | the stack's session key (`<project>-openrouter`) | cluster claim only — not mirrored, `🚧 WIP` to read |
| platform | `opus` | anthropic | the stack's session key | `🚧 WIP` |
| oracle | `sonnet` | anthropic | the stack's session key | `🚧 WIP` |
| circles | `sonnet` | anthropic | the stack's session key | `🚧 WIP` |
| idp | `sonnet` | anthropic | the stack's session key | `🚧 WIP` |

## GW-ACCESS

v0 enforces the rail columns of the [access inventory](glossary.md#access-inventory) and nothing
else of it (the caller check is GW-SESSIONS-AUTH's, per ServiceAccount): a role's allowed rails
are exactly `roles.<role>.rails` in the policy, consulted in that order by
[GW-SESSIONS-ADMIT](endpoints/sessions.md#gw-sessions-admit); a rail outside the list is never
walked, even when explicitly requested — the answer is `defer` with the reason
`role-rail-denied`, whatever capacity and credential the rail has. A rail inside the list
dispatches on it. The `policy-default` world encodes the inventory above with two
differences, each flagged ⚖: the **worker** loses the `anthropic` rail (the brief's example policy; the
subscription's slots are the review and coordination lanes' safety net — `model-routing.md` M10)
even though today's launcher lets a haiku-tier worker ride it. ⚖ The second: the world's `retro`
and `researcher` lists hold no `opencode`, while the deployed policy lists that rail for both roles
and the inventory above says so. The rows "the retro has no Go cell" and "the researcher has no Go
rail" below are rows of this world: they show that a rail outside a role's list is never walked, not
what the deployed retro or researcher may ride. The alternative not taken is to add `opencode` to
the world's two lists and turn those two rows into dispatches.

The non-rail columns change nothing at this seam: the gateway mints no git token, its `env` carries
no MCP configuration and no cluster pod reaches the browser sidecar (unverified — expected to hold;
no row drives these columns, they are documented in the inventory only).

**World: [policy-default](worlds/README.md#policy-worlds)** — every row is one `POST /sessions`
for stack `platform` naming the `rail` explicitly, no caller token (`control_plane_auth: observe`),
the role's default harness and tier. `policy-default`'s `roles.<role>.rails`: worker `[opencode, openrouter]`, reviewer `[anthropic, opencode]`, coordinator `[anthropic, opencode]`, responder `[anthropic, opencode]`, retro `[anthropic, openrouter]`, prober `[anthropic]`, researcher `[openrouter, anthropic]`. Legend: `decision?` = the answer's `decision`; `reason?` = its
`reason` (`none` on a dispatch).

#### Who may ride the subscription rail

| description | role | rail | decision? | reason? |
|---|---|---|---|---|
| the worker never rides the subscription — its slots are the review and coordination lanes' ⚖ | `worker` | `anthropic` | `defer` | `role-rail-denied` |
| the reviewer's review lane is the subscription | `reviewer` | `anthropic` | `dispatch` | `none` |
| the coordinator's dispatch lane is the subscription | `coordinator` | `anthropic` | `dispatch` | `none` |
| the responder's triage lane is the subscription | `responder` | `anthropic` | `dispatch` | `none` |
| the retro's claude cell is the subscription | `retro` | `anthropic` | `dispatch` | `none` |
| the prober's only rail is the subscription | `prober` | `anthropic` | `dispatch` | `none` |
| the researcher's draws may ride the subscription | `researcher` | `anthropic` | `dispatch` | `none` |

#### Who may ride the Go rail

| description | role | rail | decision? | reason? |
|---|---|---|---|---|
| the Go rail is the worker's rail | `worker` | `opencode` | `dispatch` | `none` |
| the Go rail is the reviewer's failover | `reviewer` | `opencode` | `dispatch` | `none` |
| the Go rail is the coordinator's failover | `coordinator` | `opencode` | `dispatch` | `none` |
| the Go rail is the responder's failover | `responder` | `opencode` | `dispatch` | `none` |
| the retro has no Go cell | `retro` | `opencode` | `defer` | `role-rail-denied` |
| the prober has no Go rail | `prober` | `opencode` | `defer` | `role-rail-denied` |
| the researcher has no Go rail | `researcher` | `opencode` | `defer` | `role-rail-denied` |

#### Who may ride the OpenRouter rail

| description | role | rail | decision? | reason? |
|---|---|---|---|---|
| OpenRouter is the worker's pool rail | `worker` | `openrouter` | `dispatch` | `none` |
| the reviewer never rides OpenRouter | `reviewer` | `openrouter` | `defer` | `role-rail-denied` |
| the coordinator never rides OpenRouter | `coordinator` | `openrouter` | `defer` | `role-rail-denied` |
| the responder never rides OpenRouter | `responder` | `openrouter` | `defer` | `role-rail-denied` |
| the retro's API cell is OpenRouter | `retro` | `openrouter` | `dispatch` | `none` |
| the prober never rides OpenRouter | `prober` | `openrouter` | `defer` | `role-rail-denied` |
| OpenRouter is the researcher's draw rail | `researcher` | `openrouter` | `dispatch` | `none` |

> Tombstones (removed by PR #3184; one cycle): ~~the seven "allowed rails (set, in order) / denied
> rails (set)" rows~~ — carried now, one rail per row, by the three tables above (the order is
> [GW-SESSIONS-ADMIT](endpoints/sessions.md#gw-sessions-admit)'s); ~~an explicit rail inside the
> role's set~~ → "the Go rail is the reviewer's failover"; ~~an explicit rail outside the role's set~~
> → "the prober never rides OpenRouter"; ~~an explicit rail outside the set, even with capacity and a
> credential~~ → "the worker never rides the subscription — …"; ~~the git / MCP / browser column
> changes nothing here~~ → the marked prose above.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-ACCESS.md"

</details>
