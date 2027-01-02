---
id: EP-SESSIONS
use-cases: [UC-1]
schema: sessions.schema.json
---
# POST /sessions · GET /sessions/{id} · DELETE /sessions/{id} · POST /sessions/{id}/env · POST /sessions/{id}/outcome · GET /sessions?task= — the launcher's one question

*May this unit run now, with which harness, and what goes in the pod's env.* The control-plane
seam of the island ([UC-1](../use-cases/uc-1-worker-ride.md) steps ① and ④). The caller sends
`(stack, role, task, round)` and optional `tier` / `harness` / `rail` / `prefer` — or, for the catalog's
entry canary, `canary: {model, provider}` ([GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary)); the gateway answers
`dispatch` (a session, a rail, a harness, a model, the pod's complete LLM env) or `defer` (a
typed reason and when to ask again). The caller authenticates with its projected ServiceAccount
token and may ask only for what the policy's `callers` grant it ([GW-SESSIONS-AUTH](#gw-sessions-auth)).
A body carrying `bind` gets a dispatch without the
credential, and the bound pod pulls its env itself ([GW-SESSIONS-PULL](#gw-sessions-pull)). No caller names a model: the policy does, and every
data-plane request is resolved from the session identity
([GW-MODEL-RESOLVE](anthropic-messages.md#gw-model-resolve)). The canonical end-to-end pair is
[`uc-1/request.json`](../use-cases/uc-1/request.json) → [`uc-1/expected-response.json`](../use-cases/uc-1/expected-response.json).

## Interface — the machine half

**[`sessions.schema.json`](sessions.schema.json)** is the single source for the request,
response and error shapes; the service **imports it**. Coupling is enforced by
`scripts/spec_gate.py` in `devbox run ci` (rule 7).

| Requirement | operation | Governs (schema) | Error codes | Status |
|---|---|---|---|---|
| [GW-SESSIONS-ADMIT](#gw-sessions-admit) | `POST /sessions` | `post.input` (incl. `prefer` — [§The preferred end of the list](#the-preferred-end-of-the-list) — and `canary` — [GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary)'s entry canary, whose rows live there: the defers `canary-not-due`, `canary-budget`, `not-in-catalog`), `post.output` (`dispatch` / `defer`; `dispatch.rail_choice` — [GW-RAIL-CHOICE](catalog.md#gw-rail-choice)'s rail choice, whose rows live there; `defer.reason` `tiers-underived` and `draining` — [§A draining gateway admits nothing](#a-draining-gateway-admits-nothing) — and `store-unavailable` — [§An admission while the store does not answer](#an-admission-while-the-store-does-not-answer)) | `malformed-body`, `harness-rail-mismatch`, `credential-transient` | v0: the walk — rails in the role's order, the twin's cheaper rail first, the harness taken from the cell, each tier list from its head or (`prefer: strongest`) strongest first, by the derivation's score; `⚑ gap`: `/route` is not served (consumers move to this endpoint) and the ADR-096 ladder's labels / urgency / budget inputs are not read ([§Named gaps — admission](#named-gaps-admission)) |
| [GW-SESSIONS-RETRY](#gw-sessions-retry) | `POST /sessions` | `post.input.attempt`, `get.output.attempt`, `post.output.defer.reason` (`cells-exhausted`, the one defer with no `retry_after_s`) | `malformed-body` (`attempt` < 1), `held` (a re-admission whose earlier session's bound pod is live or unknown, or that is bound, unpulled and under 300 s old) | v0 — the walk reads [GW-SESSIONS-OUTCOME](#gw-sessions-outcome)'s counted strikes, tier lists are ordered, `attempt` makes a re-run detectable |
| [GW-SESSIONS-CAPACITY](#gw-sessions-capacity) | `POST /sessions` | `post.output.defer.reason` (`rail-window`, `rail-latched`, `cell-cooled`, `credential-rejected`, `not-in-catalog`, `no-eligible-provider`; the Go account headroom's `quota-unknown`, `quota-stale`, `quota-limited`), `post.output.defer.retry_after_s` | — | v0 + the ladder's capacity half (window utilization, the 429 latch, the Go window draw, the Go account headroom ([§Go account headroom](#go-account-headroom)), the per-cell 429 cooldown, the rejected credential and its recovery, the marks and readings shared across replicas and kept across a restart) + the openrouter provider axis (the cell is (rail, model, provider), `no-eligible-provider`; homelab#2741); `⚑ gap`: FU-109 tier thresholds, the OpenRouter account latch, the free-tier key budget, a Go 402 and the capacity doorbell are rows under [§Named gaps — capacity](#named-gaps-capacity) |
| [GW-SESSIONS-ENV](#gw-sessions-env) | `POST /sessions` | `post.output.dispatch.env`, `post.output.dispatch.context_tokens` | — | v0 for `claude` / `opencode` / `goose` / `codex` (the codex rail lit 2026-10-22 — [openai-responses.md](openai-responses.md)); `⚑ gap (2026-10-17, PR #2656 → work #2650)`: the goose/opencode wire evidence is a one-off in-cluster probe, not CI, and opencode's provider-package fetch under enforced egress is unobserved ([§Evidence outside CI](#evidence-outside-ci)) |
| [GW-SESSIONS-TOKEN](#gw-sessions-token) | `POST /sessions`, `GET /sessions/{id}` | `post.output.dispatch.session`, `get.output` | `session-not-found` | v0 |
| [GW-SESSIONS-RELEASE](#gw-sessions-release) | `DELETE /sessions/{id}`, `GET /sessions/{id}` | `delete.output`, `get.output.released_at` | `session-not-found` | v0 |
| [GW-SESSIONS-PULL](#gw-sessions-pull) | `POST /sessions` (`bind`), `POST /sessions/{id}/env` | `post.input.bind`, `post.output.dispatch_bound`, `pull.output`, `pull.token_reread`, `get.output.bind` | `pull-identity-refused`, `tokenreview-transient`, `env-already-delivered`, `session-released`, `session-expired`, `session-not-found`, `token-rotation-conflict` | v0; the Codex same-pod token re-read after the first delivery; `⚑ gap`: the racing-rotation arm has no row ([§Named gaps — pull](#named-gaps-pull)) |
| [GW-SESSIONS-LIVENESS](#gw-sessions-liveness) | `GET /sessions/{id}` | `get.output.state`, `get.output.release_reason` | — | v0 |
| [GW-SESSIONS-AUTH](#gw-sessions-auth) | `all` | `caller`, `get.output.caller`, `list.input`, `list.output` (the judge's `GET /sessions?task=` — [§A judge finds a task's sessions](#a-judge-finds-a-tasks-sessions)) | `caller-unauthenticated`, `caller-unknown`, `caller-stack-denied`, `caller-role-denied`, `caller-bind-denied`, `caller-not-owner`, `tokenreview-transient`, `session-not-found`, `malformed-body` (a list without `task`) | v0, deployed in `enforce` (the knob; `observe` 2026-10-17 until every caller sent its token); `⚑ gap (2026-10-17, PR #2683 → work #2684)`: a bind's ServiceAccount is not constrained per caller ([§Named gaps — auth](#named-gaps-auth)) |
| [GW-SESSIONS-OUTCOME](#gw-sessions-outcome) | `POST /sessions/{id}/outcome`, `GET /sessions/{id}` | `outcome.input`, `outcome.output`, `outcome.strike`, `get.output.outcome` | `outcome-class-unknown`, `outcome-evidence-refused`, `outcome-judge-only`, `outcome-window-closed`, `outcome-conflict`, `caller-not-owner`, `session-not-found` | v0 — the admission's walk reads it ([GW-SESSIONS-RETRY](#gw-sessions-retry)); `⚑ gap`: the fleet view across tasks ([§Named gaps — outcome](#named-gaps-outcome)) |
| [GW-CRED-RESOLVE](#gw-cred-resolve) | `POST /sessions` | `post.output.defer.reason` (`credential-unresolved`) | `credential-transient` | v0 |
| [GW-REDACT](#gw-redact) | `all` | `$defs.error_envelope.error.message` (the one wire surface a log-shaped string reaches) + log lines (a formatter invariant) | — | v0 |
| [GW-MODEL-RESOLVE](anthropic-messages.md#gw-model-resolve) (owned there) | `POST /sessions` | `post.output.dispatch.model` | — | linked — the model a dispatch names is the one every data-plane request must carry |
| [GW-ACCESS](../access.md#gw-access) (owned there) | `POST /sessions` | `post.input.role` | — | linked — the role's rail set is the inventory's enforced column |
| [GW-STORE-OUTAGE](anthropic-messages.md#gw-store-outage) (owned there) | `GET` / `DELETE /sessions/{id}`, `GET /sessions?task=`, `POST /sessions/{id}/env`, `POST /sessions/{id}/outcome`, `GET /sessions/{id}/capture` | `errors.store-unavailable` | `store-unavailable` | linked — during a store outage these routes answer 503 `store-unavailable`; the rows live there ([§The control plane during an outage](anthropic-messages.md#the-control-plane-during-an-outage)) |
| [GW-CODEX-CAPTURE](openai-responses.md#gw-codex-capture) (owned there) | `GET /sessions/{id}/capture` | `capture` (the bundle — owned there, not in this schema) | `capture-not-found` | linked — the bundle is read under this page's lookup rule ([GW-SESSIONS-AUTH](#gw-sessions-auth)); its records and sanitization are [GW-CODEX-CAPTURE](openai-responses.md#gw-codex-capture)'s |

## Flow overview

```mermaid
flowchart LR
  L["launcher: POST /sessions\n(stack, role, task, round, attempt)"] --> C{"the caller:\nTokenReview × callers"}
  C -->|refused| E["401 / 403"]
  C --> W["the walk:\nrails in the role's order"]
  W --> S["the task's strikes,\nthe tier's model list"]
  S --> K["capacity: slots, windows, latch,\ncooldowns, credential marks"]
  K -->|every rail held| D["defer\n(reason, retry_after_s)"]
  K --> R["the stack's credential ref"]
  R --> H["the cell → its harness → its env"]
  H --> T["dispatch: the session token"]
  H --> B["a bound dispatch: pull_url,\nno credential"]
  B --> P["the pod pulls its env once\n(TokenReview of the bind)"]
  T --> DP["the data plane\n(anthropic-messages.md, openai-chat.md, openai-responses.md)"]
  P --> DP
  DP --> O["POST /sessions/‹id›/outcome:\nthe consumer's class → a strike"]
  O --> X["DELETE, or expiry"]
  DP --> RP["the reaper: the pod is gone"]
  X --> G["GET /sessions/‹id›:\nstate, release_reason"]
  RP --> G
  click L href "#gw-sessions-admit" "GW-SESSIONS-ADMIT" _self
  click C href "#gw-sessions-auth" "GW-SESSIONS-AUTH" _self
  click E href "#who-may-call-under-enforce" "Who may call, under enforce" _self
  click W href "#the-policy-walk" "The policy walk" _self
  click S href "#gw-sessions-retry" "GW-SESSIONS-RETRY" _self
  click K href "#gw-sessions-capacity" "GW-SESSIONS-CAPACITY" _self
  click D href "#a-defer-is-200-a-transient-fault-is-503" "A defer is 200" _self
  click R href "#gw-cred-resolve" "GW-CRED-RESOLVE" _self
  click H href "#the-harness-follows-the-cell" "The harness follows the cell" _self
  click T href "#gw-sessions-token" "GW-SESSIONS-TOKEN" _self
  click B href "#the-bound-answer" "The bound answer" _self
  click P href "#gw-sessions-pull" "GW-SESSIONS-PULL" _self
  click O href "#gw-sessions-outcome" "GW-SESSIONS-OUTCOME" _self
  click X href "#gw-sessions-release" "GW-SESSIONS-RELEASE" _self
  click RP href "#gw-sessions-liveness" "GW-SESSIONS-LIVENESS" _self
  click G href "#what-get-says" "What GET says" _self
```

A launcher's `POST /sessions` is answered by the [admission](#admission):
the caller is read first ([GW-SESSIONS-AUTH](#gw-sessions-auth)), then the [walk](../glossary.md#walk)
crosses the role's rails in order ([GW-SESSIONS-ADMIT](#gw-sessions-admit)), reading the task's
[strikes](../glossary.md#strike) and the tier's ordered model list ([GW-SESSIONS-RETRY](#gw-sessions-retry)),
the rail's and the cell's capacity ([GW-SESSIONS-CAPACITY](#gw-sessions-capacity)) and the stack's
credential ([GW-CRED-RESOLVE](#gw-cred-resolve)); the first admissible [cell](../glossary.md#cell)
names the harness and the env ([GW-SESSIONS-ENV](#gw-sessions-env)). [The session](#the-session)
then lives on a token ([GW-SESSIONS-TOKEN](#gw-sessions-token)) — minted into the answer, or pulled once by
the bound pod ([GW-SESSIONS-PULL](#gw-sessions-pull)) — rides the data plane, which is the other pages'
([anthropic-messages.md](anthropic-messages.md), [openai-chat.md](openai-chat.md),
[openai-responses.md](openai-responses.md)), reports how it ended ([GW-SESSIONS-OUTCOME](#gw-sessions-outcome)),
and ends by `DELETE`, by expiry ([GW-SESSIONS-RELEASE](#gw-sessions-release)) or by the reaper when its
pod is gone ([GW-SESSIONS-LIVENESS](#gw-sessions-liveness)). No log line of any of this carries a
credential value ([GW-REDACT](#gw-redact)).

## Requirement index

Every requirement of this page, in reading order; the section flowcharts below link into it. The
`⚑ gap` marks are rule 10's — the same marks the Interface table carries.

| Requirement | Section | Status |
|---|---|---|
| [GW-SESSIONS-ADMIT](#gw-sessions-admit) | admission | `⚑ gap`: `/route` is not served; the ADR-096 ladder's labels / urgency / budget inputs are not read |
| [GW-SESSIONS-RETRY](#gw-sessions-retry) | admission | |
| [GW-SESSIONS-CAPACITY](#gw-sessions-capacity) | admission | `⚑ gap`: FU-109 tier thresholds, the OpenRouter account latch, the free-tier key budget, a Go 402 and the capacity doorbell |
| [GW-SESSIONS-ENV](#gw-sessions-env) | the session | `⚑ gap (2026-10-17, PR #2656 → work #2650)`: the goose/opencode wire evidence is a one-off probe, opencode's provider-package fetch under enforced egress unobserved |
| [GW-SESSIONS-TOKEN](#gw-sessions-token) | the session | |
| [GW-SESSIONS-PULL](#gw-sessions-pull) | the session | `⚑ gap`: the racing-rotation arm has no row |
| [GW-SESSIONS-RELEASE](#gw-sessions-release) | the session | |
| [GW-SESSIONS-LIVENESS](#gw-sessions-liveness) | the session | |
| [GW-SESSIONS-AUTH](#gw-sessions-auth) | cross-cutting | `⚑ gap (2026-10-17, PR #2683 → work #2684)`: a bind's ServiceAccount is not constrained per caller |
| [GW-SESSIONS-OUTCOME](#gw-sessions-outcome) | cross-cutting | `⚑ gap`: the fleet view across tasks |
| [GW-CRED-RESOLVE](#gw-cred-resolve) | cross-cutting | |
| [GW-REDACT](#gw-redact) | cross-cutting | |

**Reading the tables.** The header is the parameter list (CONVENTIONS § The intent column): every
column after `description` is an input or, ending in `?`, an expected observable. Four literals read
the same way on every table of this page: `—` = not in the answer (the key is null or absent);
`null` = a JSON null the answer carries; `(absent)` = the key is not in the answer at all; `(policy)` =
the body does not name it, so the role's policy default applies. A `world` column names the
[world](../glossary.md#world) a row rides — the policy document plus, after `·`, the fake upstream's
behaviour ([worlds/README.md](../worlds/README.md)); a rule whose rows share one world names it once
instead.

<a id="admission"></a>

## Admission — may this unit run now, and on which cell (`GW-SESSIONS-ADMIT`, `-RETRY`, `-CAPACITY`)

The [walk](../glossary.md#walk) is one question asked rail by rail, cell by cell, and the three
requirements here own its three kinds of answer: ADMIT the order and the overrides (which rail, which
harness, what is an HTTP error), RETRY what the task's [strikes](../glossary.md#strike) and the
`attempt` counter exclude, CAPACITY what the rail's and the cell's capacity hold back.

```mermaid
flowchart TD
  B["body: stack, role, task, round, attempt\n(tier, harness, rail, prefer optional)"] --> V{"well-formed?"}
  V -->|no| E400["400 malformed-body /\nharness-rail-mismatch"]
  V -->|yes| ST{"stack known,\nthe rail allowed?"}
  ST -->|no| DR["defer stack-unknown /\nrole-rail-denied"]
  ST -->|yes| RL["the next rail in the role's order\n(a twin's cheaper rail first)"]
  RL --> CAP{"slots · window · latch\n· credential marks"}
  CAP -->|held| NX["skip the rail;\nremember what frees first"]
  CAP -->|free| ML["the tier's ordered model list\n(strongest first under prefer: strongest)"]
  ML --> STR{"struck for the task?\ncooled? held?"}
  STR -->|yes| ML
  STR -->|no| CR{"the stack's credential\nresolves?"}
  CR -->|transient| E503["503 credential-transient"]
  CR -->|miss| NX
  CR -->|yes| CL["the cell → the harness that speaks it"]
  CL --> DI["dispatch"]
  NX --> MORE{"another rail?"}
  MORE -->|yes| RL
  MORE -->|no| DF["defer: the rail that frees first\n(cells-exhausted when only strikes hold)"]
  click B href "#gw-sessions-admit" "GW-SESSIONS-ADMIT" _self
  click V href "#a-malformed-body" "A malformed body" _self
  click E400 href "#an-explicit-harness-and-rail-pair" "An explicit harness and rail pair" _self
  click ST href "#the-policy-walk" "The policy walk" _self
  click DR href "#explicit-tier-harness-and-rail" "Explicit tier, harness and rail" _self
  click RL href "#the-policy-walk" "The policy walk" _self
  click CAP href "#gw-sessions-capacity" "GW-SESSIONS-CAPACITY" _self
  click NX href "#the-go-rails-429-latch-and-a-rail-that-declares-none" "The rail that frees first" _self
  click ML href "#strikes-walk-the-list" "Strikes walk the list" _self
  click STR href "#cooled-exhausted-or-held" "Cooled, exhausted, or held" _self
  click CR href "#gw-cred-resolve" "GW-CRED-RESOLVE" _self
  click E503 href "#a-defer-is-200-a-transient-fault-is-503" "A transient fault is 503" _self
  click CL href "#the-harness-follows-the-cell" "The harness follows the cell" _self
  click DI href "#counting" "Counting" _self
  click MORE href "#the-policy-walk" "The policy walk" _self
  click DF href "#cooled-exhausted-or-held" "Cooled, exhausted, or held" _self
```

### GW-SESSIONS-ADMIT

A `POST /sessions` body is admitted by [walking](../glossary.md#walk) `roles.<role>.rails` in order — ⚖ the role's
order yields once: when the tier's lists name ONE model on two allowed rails (a
[twin](../glossary.md#twin)), the rail whose twin cell costs less per clean ride walks first,
with that twin at its list's head, and the answer's `rail_choice` says why
([GW-RAIL-CHOICE](catalog.md#gw-rail-choice) owns those rows; `null` when no twin; its `reason` is one of
`price`, `clean-rate`, `headroom`, `not-in-catalog`, `no-eligible-endpoint`, `order` — the last when
both twin cells cost the same per clean ride and the role's order decides: unverified — no row drives it) — and, inside each rail, the [tier](../glossary.md#tier)'s ORDERED model list
([GW-SESSIONS-RETRY](#gw-sessions-retry)) —
and picking the **first rail** whose `active_sessions < rails.<rail>.max_sessions`, that is not
capacity-blocked — the rail, or the [cell](../glossary.md#cell) its tier's model makes on it
([GW-SESSIONS-CAPACITY](#gw-sessions-capacity)) — AND whose credential for the stack resolves
([GW-CRED-RESOLVE](#gw-cred-resolve)) and has not been rejected upstream. None → [`defer`](../glossary.md#defer), whose `reason` and
`retry_after_s` are those of the blocked rail that frees **first** (a full rail's reason is `rail-capacity`; it frees after the
policy's `defer_retry_s`, 60 s; ties go to walk order — ⚖ a gateway choice, the old proxy has no multi-rail answer); a walk blocked only on credentials
defers `credential-unresolved`, or `credential-rejected` when any of its credentials was rejected
upstream (⚖ the rejection outranks: it names the operator act, a rotation). A `stack` the policy does not hold is a `defer` `stack-unknown`; no walk runs. An **explicit**
`harness` filters the walk to the **cells** that serve its dialect: `claude` speaks the anthropic
dialect; `opencode` / `goose` speak openai; `codex` speaks responses (rail `codex` only — gated by
account headroom, [GW-CODEX-HEADROOM](openai-responses.md#gw-codex-headroom), whose admission rows
live there). A cell's dialect is its rail's — except a Go cell, which is its model's
([GW-CATALOG-GO-PARSE §The model's dialect](catalog.md#the-models-dialect)): a cell the harness cannot speak
is skipped, a rail none of whose tier cells speak it is passed over, and an explicit `harness` ×
`rail` pair none of whose tier cells speak it is a 400 `harness-rail-mismatch`, never a silent
skip. An explicit `harness` that leaves the role no rail to walk, and an explicit `rail` the role's list does not hold, are each a `defer` `role-rail-denied`; a rail the policy does not declare holds no cell, so it is that defer, never the 400. Without one, **the harness follows the cell**
([§The harness follows the cell](#the-harness-follows-the-cell)): every allowed rail is walked in
the role's order, the first cell its tier list admits is picked — where the role names `roles.<role>.harnesses`, the first whose harness that list holds ([§A role's harnesses](#a-roles-harnesses)) —, and the dispatch names the harness
that speaks that cell's dialect. An explicit `rail` the role is allowed is taken even when it is
later in the list, as an override (logged as one: unverified — no row reads the line). An explicit
`prefer: strongest` walks each rail's tier list strongest first, by the derivation's score on the role's axis ([§A role's score axis](#a-roles-score-axis)), instead of from its head
([§The preferred end of the list](#the-preferred-end-of-the-list)). `defer` is HTTP 200 — a normal answer the caller
polls after `retry_after_s`; only a malformed body, a transient credential fault or a held re-admission (409 `held`, [GW-SESSIONS-RETRY](#gw-sessions-retry)) is an HTTP
error. ⚖ The gateway admits on count, capacity, strikes and credential: no labels, no urgency, no
budget class — the rest of the ADR-096 ladder is a gap, rendered as rows, not omitted. The
transport facts the gateway sees FIRST-HAND (a 429, a 401/403, a stream's end) are its own and are
[GW-SESSIONS-CAPACITY](#gw-sessions-capacity)'s rows; a ride's outcome is the consumer's and is not read here. The
caller never polls `/anthropic-limit` / `/opencode-limit`: the defer IS the limit answer.
⚖ **A tier's list is the derived one** ([GW-MODEL-TIERS §The derivation at a refresh](catalog.md#the-derivation-at-a-refresh);
operator ruling 2026-11-12, "2 defer"): the walk reads each rail's list from the gateway's last good
derivation, never from the policy's `rails.<rail>.models`; everything else about the walk — the order,
the overrides, the harness rule, `prefer`, the rail choice — is as above. A rail with **no derivation** is
held — the typed defer `tiers-underived`, `retry_after_s` the policy's `defer_retry_s` — and the walk moves to
the role's next rail; every rail held answers that defer, so a gateway on an empty store defers every session
until its first derivation lands. A tier a derived rail holds no list for is passed over on that rail. The last
good derivation is stored and a restart on a file store dispatches from it at once.
**A draining gateway admits nothing** ([GW-HEALTH §The drain on SIGTERM](health.md#the-drain-on-sigterm)): once the
process has received SIGTERM, every `POST /sessions` that passes the caller check and the body check answers the
typed defer `draining`, `retry_after_s` the policy's `defer_retry_s` (60) — no walk runs, no session is minted.
⚖ After those checks, not before: a refused caller or a malformed body is refused the same while draining, so
the drain never turns a refusal into a wait; the alternative, deferring before the caller check, would answer
an unauthenticated caller with a 200. ⚖ The wait is `defer_retry_s`, the full rail's wait: by then the
caller's next ask reaches a ready pod where one exists (Kubernetes marks the terminating pod not-ready, [GW-HEALTH](health.md#the-drain-on-sigterm));
the alternative, the drain's remaining budget (up to 600 s), would idle a caller for a drain it does not need to
outwait. The data plane, `POST /sessions/{id}/env`, `/outcome`, `GET` and `DELETE` of sessions already admitted
are served as before.
**An admission while the store does not answer** ([GW-STORE-OUTAGE](anthropic-messages.md#gw-store-outage), the
store outage's one home): every `POST /sessions` that passes the caller, body and drain checks answers the typed
defer `store-unavailable`, `retry_after_s` the policy's `defer_retry_s` (60) ⚖ — no session can be counted against
its rail's cap or minted without the store; the wait is the one knob every gateway-wide defer uses (the
alternative, the outage loop's 5 s, has every waiting caller ask twelve times a minute for an outage a CNPG
switchover measures at 16–17 s). The walk that first finds the store gone defers this way; while the gateway's
outage flag is set no walk runs at all. The flag clears once the outage loop's flush finds the store answering and its buffer empty; admissions walk again from then. After the caller and body checks, as the drain: a refusal stays a refusal.

Legend, every table of this rule: unless a table or a row says otherwise, the body's stack is `platform`, every credential of that stack resolves, and no rail holds a session.

#### The policy walk

**World: [policy-default](../worlds/README.md#policy-worlds)**, the task `homelab-2588-r1`, round 0. Legend: `tier` / `harness` / `rail` = what the body names, `(policy)` when it does not; `active` = the active
sessions per rail as `anthropic/opencode/openrouter`; `credential` = how the stack's refs resolve
(`all resolve`; `anthropic_ref definitive miss` = the Secret the ref names is gone); the world's roles, for every `policy-default` table of this rule: `worker` walks `[opencode, openrouter]` at tier `standard` (harness `opencode`), `reviewer` walks `[anthropic, opencode]` at tier `heavy` (harness `claude`), `prober` walks `[anthropic]` at tier `light` (harness `claude`); its bare-string lists: openrouter `standard` = `deepseek/deepseek-v4-flash`, `heavy` = `deepseek/deepseek-v4.1-flash`, anthropic `light` = `claude/haiku`, `standard` = `claude/sonnet`; no body of this table names a `tier`, a `harness` or a `rail`.

| description | world | stack | role | active | credential | decision? | rail? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|
| a worker takes the first rail in its list | policy-default | platform | worker | 0/0/0 | all resolve | dispatch | opencode | opencode-go/deepseek-v4.1-flash | — |
| the first rail is full, the second is taken | policy-default | platform | worker | 0/3/0 | all resolve | dispatch | openrouter | deepseek/deepseek-v4-flash | — |
| every allowed rail is full | policy-default | platform | worker | 0/3/20 | all resolve | defer | — | — | rail-capacity |
| a reviewer rides the subscription first | policy-default | platform | reviewer | 0/0/0 | all resolve | dispatch | anthropic | claude/sonnet | — |
| the subscription is full, the reviewer takes Go | policy-default | platform | reviewer | 5/0/0 | all resolve | dispatch | opencode | opencode-go/claude-haiku-5-5 | — |
| the stack's anthropic ref does not resolve, the walk continues ⚖ | policy-default | platform | reviewer | 0/0/0 | anthropic_ref definitive miss | dispatch | opencode | opencode-go/claude-haiku-5-5 | — |
| the only allowed rail's credential does not resolve | policy-default | platform | prober | 0/0/0 | anthropic_ref definitive miss | defer | — | — | credential-unresolved |
| an unknown stack | policy-default | nope | worker | 0/0/0 | all resolve | defer | — | — | stack-unknown |

#### Where a tier's list comes from

**World: [policy-default](../worlds/README.md#policy-worlds)**, the task `homelab-2588-r1`, no rail holds a session,
the stack's refs all resolve. Legend: `derivation` = what the gateway's derivation holds
(`O` = `opencode`, `R` = `openrouter`; `none` = no derivation on any rail; `<tier> undecided, its kept list <model>` = the last refresh left that tier undecided on the rail and the derivation keeps the tier's last derived list, which the walk reads); the policy's lists would answer
`opencode-go/deepseek-v4.1-flash` for the worker's `standard` tier.

| description | world | derivation | role | tier | decision? | rail? | model? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|
| the walk reads the derived list, not the policy's ⚖ | policy-default | O and R derived, O standard `opencode-go/claude-haiku-5-5` | worker | standard | dispatch | opencode | opencode-go/claude-haiku-5-5 | — | — |
| no derivation anywhere: every session defers ⚖ | policy-default | none | worker | standard | defer | — | — | tiers-underived | 60 |
| a rail with no derivation is held, the next rail serves ⚖ | policy-default | R derived, R standard `deepseek/deepseek-v4.1-flash`, none for O | worker | standard | dispatch | openrouter | deepseek/deepseek-v4.1-flash | — | — |
| an undecided tier walks its last derived list ⚖ | policy-default | O derived, light undecided, its kept list `opencode-go/claude-haiku-5-5` | worker | light | dispatch | opencode | opencode-go/claude-haiku-5-5 | — | — |
| a tier never derived on a derived rail is empty there ⚖ | policy-default | O derived with an empty heavy list, R derived, R heavy `deepseek/deepseek-v4.1-flash` | worker | heavy | dispatch | openrouter | deepseek/deepseek-v4.1-flash | — | — |

⚑ gap: the issue's sixth proposed row (an explicit `model` outside the derived lists) has no input — a
`POST /sessions` body names no model; the explicit overrides are `tier`, `harness`, `rail` and `prefer`, whose rows
are unchanged and read the derived lists.

#### A restart keeps the derivation

**World: [policy-default](../worlds/README.md#policy-worlds)**, a file store; the derivation at T0 is stored; the
new gateway starts on that file (a pod roll) before any refresh.

`store_state` names what the T0 derivation holds: on `opencode` the `standard` list leads with
`opencode-go/claude-haiku-5-5`, on `openrouter` the `standard` list is `deepseek/deepseek-v4.1-flash`; `empty` holds none.

| description | world | store_state | role | tier | decision? | model? | reason? |
|---|---|---|---|---|---|---|---|
| a restart on a file store dispatches from the stored derivation ⚖ | policy-default | a derivation at T0 (opencode standard `opencode-go/claude-haiku-5-5`) | worker | standard | dispatch | opencode-go/claude-haiku-5-5 | — |
| a restart on an empty store defers until the first derivation ⚖ | policy-default | empty | worker | standard | defer | — | tiers-underived |

The first derivation does not wait out the snapshot's interval: a restart that holds no derivation refreshes at
once, even on an OpenRouter snapshot younger than `refresh_s` (the leg that carries the benchmark rows) (else every session defers for up to `refresh_s`).

| description | world | store_state | openrouter_delay_s? |
|---|---|---|---|
| a restart with no derivation and a young OpenRouter snapshot refreshes at once ⚖ | policy-default | a young snapshot, no derivation | 0 |
| a restart with a derivation and a young OpenRouter snapshot waits out the interval | policy-default | a young snapshot, a derivation | more than 0 and at most 21600 (`refresh_s`) |

The verdict step and attachment of each row carry the seconds compared: the delay the second gateway returned and the
bound it is checked against.

A boot refresh that does not come back `ok` still derives from the stored snapshots — only where the stored OpenRouter snapshot holds benched rows; with none no derivation can run — and while no derivation exists the loop retries after a short wait (60 s), not `refresh_s` (21600 s).

| description | world | store_state | boot_refresh | derivation? | next_sleep_s? |
|---|---|---|---|---|---|
| a failed boot refresh derives from the stored snapshot, then waits the interval ⚖ | policy-default | no derivation; an OpenRouter snapshot with benched rows | fetch-failed | exists | 21600 |
| a failed boot refresh that cannot derive retries on the short wait ⚖ | policy-default | no derivation; an OpenRouter snapshot with no benched rows | fetch-failed | none | 60 |

#### The policy without the priced rails' lists

The `anthropic` rail's list stays required: its derivation candidates are the policy's ids ([GW-MODEL-TIERS](catalog.md#gw-model-tiers)), so the loader refuses a policy without `rails.anthropic.models`, naming it; the priced rails' lists are optional and order nothing.

| description | policy | load? |
|---|---|---|
| a policy with the lists loads; they order nothing | policy-default | ok |
| a policy without `rails.opencode.models` and `rails.openrouter.models` loads ⚖ | policy-default without `rails.opencode.models` and `rails.openrouter.models` | ok |
| a policy without `rails.anthropic.models` is refused ⚖ | policy-default without `rails.anthropic.models` | refused, naming rails.anthropic.models |

Legend: `policy` = the document the load reads: `policy-default` ([worlds](../worlds/README.md#policy-worlds)), whose `rails.anthropic.models` is present, or that document without the keys the cell names; `load?` = `ok`, or the refusal and the key it names.

#### Explicit tier, harness and rail

**World: [policy-default](../worlds/README.md#policy-worlds)**, a platform body, no rail holds a session.
Legend: `tier` / `harness` / `rail` = what the body names, `(policy)` when it does not; at tier `light` the opencode cell `opencode-go/deepseek-v4.1-flash` twins openrouter's `deepseek/deepseek-v4.1-flash`; with no endpoint snapshot the openrouter twin is unpriced (`no-eligible-endpoint`), so the role's order stands and openrouter's list is walked from its head.

| description | world | role | tier | harness | rail | decision? | rail? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|
| an explicit tier picks the model inside the rail | policy-default | worker | heavy | (policy) | (policy) | dispatch | opencode | opencode-go/claude-haiku-5-5 | — |
| an explicit harness narrows the walk to its dialect | policy-default | worker | (policy) | goose | (policy) | dispatch | opencode | opencode-go/deepseek-v4.1-flash | — |
| an explicit harness passes the rail whose cells all speak another dialect | policy-default | worker | light | claude | (policy) | dispatch | openrouter | deepseek/deepseek-v4-flash | — |
| a harness that cannot speak the role's only rail ⚖ | policy-default | prober | (policy) | opencode | (policy) | defer | — | — | role-rail-denied |
| an explicit rail the role is not allowed | policy-default | worker | (policy) | claude | anthropic | defer | — | — | role-rail-denied |
| an explicit rail the policy does not declare ⚖ | policy-default | worker | (policy) | claude | codex | defer | — | — | role-rail-denied |
| an explicit rail the role is allowed is taken even when later in the list ⚖ | policy-default | worker | (policy) | (policy) | openrouter | dispatch | openrouter | deepseek/deepseek-v4-flash | — |

#### The harness follows the cell

⚖ Operator ruling 2026-10-23 (FU-270, [the spike §Role routing](../../../docs/spikes/codex-subscription-rail.md#role-routing--ruled-2026-10-23-fu-270)):
**every subscription rail is every role's.** The role's rail ORDER is the operator's weekly knob —
one week the reviewer rides claude, the next codex; a week's tokens drained on purpose for a
special use are made up by the next rail with no policy edit; and a reviewer that is always the
same model is blind to the same classes of problem. The walk therefore crosses the dialect
boundary on its own: with no `harness` in the body every allowed rail is a candidate.

⚖ Operator ruling 2026-10-24 (homelab#2870): **the harness is taken LAST, from the cell.** The
walk's order is role + tier → rails in the role's order, with capacity and credentials → the first
unstruck model on that rail's tier list → **the harness that speaks that cell's dialect**. A
cell's dialect is its rail's — except a Go cell, which is its model's (the models.dev per-model
`provider` override, [GW-CATALOG-GO-PARSE §The model's dialect](catalog.md#the-models-dialect)); the
`openrouter` rail's cells serve both dialects, as its upstream does. A cell that speaks
`roles.<role>.harness` keeps the role's harness; a cell that does not names its own dialect's
harness (⚖ one harness per dialect, the launcher's baked defaults — `config.DIALECT_HARNESS`: anthropic → `claude`, openai → `opencode`, responses → `codex`; a role whose list holds `goose` has it as the openai dialect's second harness, [§A role's harnesses](#a-roles-harnesses)).
`roles.<role>.harness` is thus the role's harness wherever the picked cell speaks it, no longer a
filter; the env follows the harness ([GW-SESSIONS-ENV](#gw-sessions-env)), and the launcher runs
the harness the answer names (`agents/agent-session.sh`, the `gateway-sessions` block). The filter
a role may declare is `roles.<role>.harnesses` ([§A role's harnesses](#a-roles-harnesses)): the cells of every allowed rail stay
candidates, less those whose harness the role's pods do not run. An
explicit `harness` keeps its meaning above: it filters CELLS — a cell it cannot speak is skipped
(never ridden onto), a rail none of whose tier cells speak it is passed over, and an explicit
`harness` × `rail` pair none of whose tier cells speak it is a 400 `harness-rail-mismatch`; an
explicit `rail` without a harness takes the picked cell's.

**World: [policy-codex](../worlds/README.md#policy-worlds)** — roles shaped as the 2026-10-23 ruling (the `reviewer` walks `anthropic`, `opencode`, `codex`; the `worker` `opencode`, `codex`, `anthropic`, `openrouter`; the `prober` `anthropic`, `codex`; codex `max_sessions` 2; the opencode standard list carries both
dialect shapes, `deepseek-v4.1-flash` openai first, `claude-haiku-5-5` anthropic second; the `reviewer`'s tier is `heavy` and its harness `claude`, the `worker`'s tier is `standard` and its harness `opencode`) with codex
[headroom](../glossary.md#headroom) fresh at 20 % / 64 %; the task `homelab-2588-r1`. Legend: `active` = the active
sessions per rail as `anthropic/opencode/codex`.

| description | world | role | tier | harness | rail | active | decision? | rail? | harness? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| without a harness the walk crosses the dialect boundary: the reviewer reaches codex ⚖ | policy-codex | reviewer | (policy) | (policy) | (policy) | 5/3/0 | dispatch | codex | codex | codex/fixture-model | — |
| a dual-dialect rail keeps the role's harness | policy-codex | reviewer | (policy) | (policy) | (policy) | 5/0/0 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| the Go cell's dialect is the model's: an openai cell rides the opencode harness | policy-codex | reviewer | standard | (policy) | (policy) | 5/0/0 | dispatch | opencode | opencode | opencode-go/deepseek-v4.1-flash | — |
| an explicit harness on the Go rail skips the openai cells and takes the Claude model | policy-codex | reviewer | standard | claude | (policy) | 5/0/0 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| an opencode-harness worker reaching the anthropic rail rides claude ⚖ | policy-codex | worker | (policy) | (policy) | (policy) | 0/3/2 | dispatch | anthropic | claude | claude/sonnet | — |
| an explicit harness still narrows the walk to its dialect | policy-codex | reviewer | (policy) | claude | (policy) | 5/3/0 | defer | — | — | — | rail-capacity |
| an explicit rail without a harness takes the rail's harness ⚖ | policy-codex | reviewer | (policy) | (policy) | codex | 0/0/0 | dispatch | codex | codex | codex/fixture-model | — |

The env is the picked harness's, never the role's: a worker whose walk lands on the anthropic rail is
handed claude's three vars, `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` in that order ([GW-SESSIONS-ENV](#gw-sessions-env)), nothing of its policy harness's.
Legend: `env_keys?` = the dispatch's `env` keys, in order; `active` = the active sessions per rail as `anthropic/opencode/codex`, as the table above.

| description | world | role | active | harness? | env_keys? |
|---|---|---|---|---|---|
| the env is the picked harness's | policy-codex | worker | 0/3/2 | claude | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL |

#### A role's harnesses

A role may name the harnesses its pods run: **`roles.<role>.harnesses`**, a list of harness names (`claude`, `opencode`, `goose`, `codex`). It is optional. When the role names one and the body names no `harness`, the walk takes a cell only where the harness it would name for that cell ([§The harness follows the cell](#the-harness-follows-the-cell)) is in the list. A cell whose harness is not in the list is skipped, as a cell an explicit `harness` cannot speak is: the walk goes on to the tier list's next cell, then to the role's next rail. A rail none of whose tier cells the list admits is passed over. It is neither a blocked rail nor an exhausted one: a `defer` never takes its reason from it, and a walk that the list leaves no cell at all answers the `defer` `role-rail-denied`, as an explicit `harness` that leaves the role no rail does. A role that names no list walks as above, every cell a candidate.

⚖ The set is the role's, in the policy. Not taken: a `harnesses` list in the request body. The launchers know which harnesses they run, but a body field is a change to the wire contract and to every launcher that sends it, and until each sends it the gateway still answers a cell the pod cannot run. The callers that send no `harness` for these roles are the roles' own launchers (`agents/reviewer-session.sh` for `reviewer`; `agents/coordinator-session.sh` for `coordinator`; the triage, `agents/coordinator/responder-argo.yaml`, and the deep dig, `agents/coordinator/deep-dig-argo.yaml`, for `responder`; the island rules digest, `agents/coordinator/island-rules-digest-argo.yaml`, for `retro`: each runs `claude`, `codex`, `opencode` and `goose`), so the set the body leaves open is a fact of the role; a launcher that asks as the same role and names its `harness` is answered by the next rule. What this costs: a launcher that learns another harness needs a policy edit before the walk offers it one.

⚖ An explicit `harness` in the body is taken as the body names it, whether or not the role's list holds it. Not taken: refusing or deferring an explicit harness outside the list. A caller that names its harness has said what its pod runs (the specs reviewer's shadow cells ask as role `reviewer` with `opencode` or `goose`), and the list answers only the question the body left open.

⚖ The load refuses a `harnesses` that is not a list, that is empty, that holds a name that is no harness, or that does not hold the role's own `roles.<role>.harness`, with a `PolicyError` naming `roles.<role>.harnesses` (the refusal of a `harnesses` that is not a list is unverified — expected to refuse the same way: no row drives it). Not taken: loading a list without the role's harness, which would skip every cell that §The harness follows the cell says keeps the role's harness.

⚖ The list is read against the ONE harness the walk names for a cell, never against every harness that could speak the cell. That harness is the one [§The harness follows the cell](#the-harness-follows-the-cell) names (the role's harness where the cell speaks it, else the cell's own dialect's — anthropic → `claude`, openai → `opencode`, responses → `codex`), with one exception: **`goose` is the second harness of the openai dialect**. Where the walk would name `opencode`, a [harness-scoped strike](#harness-scoped-strikes) holds `opencode` for the task and the role's list holds `goose`, the walk names `goose`: the same model on the same rail. So a list that holds `goose` and not `opencode` skips an openai cell while `opencode` is unstruck, and takes it under `goose` once it is struck. With `opencode` and `goose` both struck the cell is excluded and the walk goes on to the tier list's next cell (unverified — expected to take it as any excluded cell is passed: no row drives a list with a next cell here), then to the role's next rail. A role whose list does not hold `goose`, or that names no list, has no second harness. The rule is the walk's: a body that names its `harness` is answered for that harness. Not taken: spreading openai cells over `opencode` and `goose` without a strike, a second choice with no evidence behind it (Goal homelab#4659, design pin 3); a second harness for a role with no list, whose pods the gateway does not know to run `goose`.

**World: [policy-codex](../worlds/README.md#policy-worlds)**, read as the table below reads it. Legend: the columns as there; `strikes` = the harnesses the task's earlier attempts reported `harness-fault` on, one attempt per harness in the order named, each on the row's tier and the `opencode` rail (`—` = none, the body's attempt 1); the row's body asks as the next attempt; no body of this table names a `harness`.

| description | world | role | role_harnesses | tier | rail | strikes | active | decision? | rail? | harness? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| no strike: the openai cell rides opencode though the list holds goose ⚖ | policy-codex | reviewer | [claude, codex, opencode, goose] | standard | (policy) | — | 5/0/0 | dispatch | opencode | opencode | opencode-go/deepseek-v4.1-flash | — |
| opencode struck: the same model rides goose ⚖ | policy-codex | reviewer | [claude, codex, opencode, goose] | standard | (policy) | opencode | 5/0/0 | dispatch | opencode | goose | opencode-go/deepseek-v4.1-flash | — |
| goose not in the list: the struck openai cell is skipped and the list's next cell is taken | policy-codex | reviewer | [claude, codex, opencode] | standard | (policy) | opencode | 5/0/0 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| goose in a list without opencode takes the openai cell once opencode is struck ⚖ | policy-codex | reviewer | [claude, goose] | light | (policy) | opencode | 5/0/0 | dispatch | opencode | goose | opencode-go/deepseek-v4.1-flash | — |
| both struck: the walk goes on to the next rail | policy-codex | reviewer | [claude, codex, opencode, goose] | light | (policy) | opencode, goose | 5/0/0 | dispatch | codex | codex | codex/fixture-model | — |
| both struck on the only rail walked: cells-exhausted | policy-codex | reviewer | [claude, codex, opencode, goose] | light | opencode | opencode, goose | 0/0/0 | defer | — | — | — | cells-exhausted |

⚖ A body that names a `rail` and no `harness`, where the list admits no tier cell of that rail, is answered the `defer` `role-rail-denied`. Not taken: the 400 `harness-rail-mismatch`, which answers a body whose own `harness` × `rail` pair no cell speaks; here the body named no harness, and it is the policy that leaves the rail no cell.

The list and the task's strikes ([GW-SESSIONS-RETRY](#gw-sessions-retry)) each skip cells, and neither changes what the other skips: a cell is taken only when the list holds its harness and no strike excludes it. A harness-scoped strike excludes every cell the struck harness would ride, except an openai cell that `goose` takes over from a struck `opencode` where the role's list holds `goose`. A harness-scoped strike ([§Harness-scoped strikes](#harness-scoped-strikes)) on a harness of the list leaves the walk the cells the list's other harnesses ride.

⚖ When every cell the list admits is struck for the task, and no rail is held only by time, the answer is the `defer` `cells-exhausted` with no `retry_after_s`, as [GW-SESSIONS-RETRY](#gw-sessions-retry) answers a walk whose every candidate cell is struck — also where a cell outside the list is unstruck: that cell is no candidate. Not taken: a defer that names a retry, or offering the cell outside the list. Waiting frees nothing, and the pod cannot run that cell.

A [twin](../glossary.md#twin) cell whose harness the list does not hold is expected to take no part in the rail choice ([GW-RAIL-CHOICE](catalog.md#gw-rail-choice)): no rail is promoted for it and the role's order stands (unverified: no row drives it — every list in the deployed policy holds all four harnesses, so it leaves no deployed cell out).

**World: [policy-codex](../worlds/README.md#policy-worlds)**, codex [headroom](../glossary.md#headroom) fresh at 20 % / 64 %; the task `homelab-2588-r1`, round 0. The rows read these values of the world: the `reviewer` walks `anthropic`, `opencode`, `codex` at tier `heavy` with harness `claude`; `max_sessions` is 5 on `anthropic`, 3 on `opencode` and 2 on `codex`; the opencode `light` list is the one model `opencode-go/deepseek-v4.1-flash` (openai dialect: harness `opencode`), its `standard` list is `[opencode-go/deepseek-v4.1-flash, opencode-go/claude-haiku-5-5]` (openai first, anthropic second: harness `claude`); the anthropic `light` list is the one model `claude/haiku` and its `standard` list the one model `claude/sonnet` (harness `claude`), neither with a twin on another rail; every codex list is `codex/fixture-model` (harness `codex`). Legend: `role_harnesses` = the `roles.reviewer.harnesses` the row adds to its world's policy (`—` = none); `tier` / `harness` / `rail` = what the body names, `(policy)` when it does not (a named `rail` is the only rail walked); `strikes` = what the task's attempt 1 reported through the outcome endpoint after riding the anthropic cell of the row's tier (`claude/haiku` at `light`, `claude/sonnet` at `standard`) on harness `claude`, the row's body then asking as attempt 2 (`—` = no earlier attempt and no strike, the body's attempt 1): `no-verdict on claude/haiku` is a model-scoped strike, so the walk skips that model for the task; `harness-fault on harness claude` is a harness-scoped strike, so the walk skips every cell it would ride on `claude`; `active` = the active sessions per rail as `anthropic/opencode/codex`; `harness?` = the dispatch's harness; `—` in an expected cell = not part of that answer.

| description | world | role | role_harnesses | tier | harness | rail | strikes | active | decision? | rail? | harness? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| no list: the openai Go cell rides the opencode harness, as before | policy-codex | reviewer | — | standard | (policy) | (policy) | — | 5/0/0 | dispatch | opencode | opencode | opencode-go/deepseek-v4.1-flash | — |
| the role's list skips a cell whose harness it does not hold and takes the list's next ⚖ | policy-codex | reviewer | [claude, codex] | standard | (policy) | (policy) | — | 5/0/0 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| the list is read against the harness the walk names: goose in the list does not admit the openai cell ⚖ | policy-codex | reviewer | [claude, goose] | standard | (policy) | (policy) | — | 5/0/0 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| a rail none of whose tier cells the list admits is passed over ⚖ | policy-codex | reviewer | [claude, codex] | light | (policy) | (policy) | — | 5/0/0 | dispatch | codex | codex | codex/fixture-model | — |
| the list keeps the walk across the dialect boundary: the reviewer still reaches codex | policy-codex | reviewer | [claude, codex] | (policy) | (policy) | (policy) | — | 5/3/0 | dispatch | codex | codex | codex/fixture-model | — |
| the other rails full: the walk defers on them and does not ride the passed-over rail | policy-codex | reviewer | [claude, codex] | light | (policy) | (policy) | — | 5/0/2 | defer | — | — | — | rail-capacity |
| a passed-over rail is neither blocked nor exhausted: a walk the list leaves no cell is role-rail-denied ⚖ | policy-codex | reviewer | [claude, codex] | light | (policy) | opencode | — | 0/0/0 | defer | — | — | — | role-rail-denied |
| an explicit harness is taken as the body names it, outside the role's list ⚖ | policy-codex | reviewer | [claude, codex] | standard | opencode | (policy) | — | 5/0/0 | dispatch | opencode | opencode | opencode-go/deepseek-v4.1-flash | — |
| the report's path: the subscription cell struck, the Go cell passed over by the list, codex taken | policy-codex | reviewer | [claude, codex] | light | (policy) | (policy) | no-verdict on claude/haiku | 0/0/0 | dispatch | codex | codex | codex/fixture-model | — |
| a harness strike on a harness of the list leaves the walk the list's other harness | policy-codex | reviewer | [claude, codex] | standard | (policy) | (policy) | harness-fault on harness claude | 0/0/0 | dispatch | codex | codex | codex/fixture-model | — |
| every cell the list admits is struck and a cell outside it is not: cells-exhausted, the cell outside is not offered ⚖ | policy-codex | reviewer | [claude, codex] | standard | (policy) | opencode | harness-fault on harness claude | 0/0/0 | defer | — | — | — | cells-exhausted |

Legend: `role_harnesses` = the `roles.reviewer.harnesses` added to the world's policy (the world's `roles.reviewer.harness` is `claude`), or the deployed document `argocd/resources/agent-gateway/policy.json`, as it is (its `roles.reviewer.harnesses`, `roles.coordinator.harnesses`, `roles.responder.harnesses` and `roles.retro.harnesses` are each `[claude, codex, opencode, goose]`, and no other role of it holds the key); `load?` = the policy load's answer (`loads; … = V` = the load succeeds and the loaded policy holds V there; `PolicyError, naming X` = the load is refused, and its error names X).

| description | world | role_harnesses | load? |
|---|---|---|---|
| a role's list loads | policy-codex | [claude, codex] | loads; the loaded policy's roles.reviewer.harnesses = [claude, codex] |
| a name that is no harness refuses the load ⚖ | policy-codex | [claude, cursor] | PolicyError, naming roles.reviewer.harnesses |
| an empty list refuses the load ⚖ | policy-codex | [] | PolicyError, naming roles.reviewer.harnesses |
| a list without the role's own harness refuses the load ⚖ | policy-codex | [codex] | PolicyError, naming roles.reviewer.harnesses |
| the deployed policy: the reviewer, the coordinator, the responder and the retro run claude, codex, opencode and goose ⚖ | policy-codex | argocd/resources/agent-gateway/policy.json | loads; roles.reviewer.harnesses = [claude, codex, opencode, goose], roles.coordinator.harnesses = [claude, codex, opencode, goose], roles.responder.harnesses = [claude, codex, opencode, goose], roles.retro.harnesses = [claude, codex, opencode, goose], no other role holds a list |

The deployed lists open the Go rail to both roles: with `anthropic` and `codex` full, each is still answered. The rows lay the deployed document's `roles.<role>` and its `rails.opencode.models` over the world's policy, and the world's Go catalog lists each of those models, with a monthly limit, as an openai-dialect one (the dialect of the deployed Go models); the body names only the role.

| description | world | role | active | decision? | rail? | harness? |
|---|---|---|---|---|---|---|
| with anthropic and codex full, the deployed reviewer is answered on the Go rail under opencode | policy-codex | reviewer | 5/0/2 | dispatch | opencode | opencode |
| with anthropic and codex full, the deployed coordinator is answered on the Go rail under opencode | policy-codex | coordinator | 5/0/2 | dispatch | opencode | opencode |

#### A passed-over rail is named

A walk passes over an allowed rail for want of a harness in two cases: no cell of its tier list runs on a harness of the role's list ([§A role's harnesses](#a-roles-harnesses)), or no cell of it speaks the body's explicit `harness` ([§Explicit tier, harness and rail](#explicit-tier-harness-and-rail)). Every `defer` of that walk, whatever its reason, ends its message, which is the text of its `session: defer` log line, with `passed over for want of a harness:`, then each such rail with the harness its cells need, then in brackets the harnesses the caller has. The harness a cell needs is the one [§The harness follows the cell](#the-harness-follows-the-cell) names for the role; a rail whose cells need several names each (unverified — expected to: no row drives a rail whose cells need more than one harness). A rail with no derivation, or with no model for the tier, is not named: no harness would give it a cell (unverified — expected to hold: no row drives such a rail).

⚖ Naming the rail changes nothing else: `reason` and `retry_after_s` are what they are without it, because a passed-over rail is neither blocked nor exhausted.

⚖ A `role-rail-denied` defer carries `retry_after_s` = the policy's `defer_retry_s` (60). Not taken: no `retry_after_s`, or a different wait for this reason.

⚖ The message is the log's: the wire `defer` carries `decision`, `reason` and `retry_after_s` only. Not taken: a message key in the answer, which is a change to the wire contract.

**World: [policy-codex](../worlds/README.md#policy-worlds)**, as [§A role's harnesses](#a-roles-harnesses) reads it. Legend: the input columns as there; `active` = the active sessions per rail as `anthropic/opencode/codex`; `walk_store` = `answering`, or `gone in the walk` (the store stops answering at the walk's first read, and the defer is `store-unavailable`); `passed_over?` = what the defer's log line says after `passed over for want of a harness:`.

| description | world | role | role_harnesses | tier | harness | rail | active | walk_store | decision? | reason? | retry_after_s? | passed_over? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the role's list passes a rail over and the defer on the other rails names it ⚖ | policy-codex | reviewer | [claude, codex] | light | (policy) | (policy) | 5/0/2 | answering | defer | rail-capacity | 60 | rail opencode needs opencode (role reviewer runs claude, codex) |
| the body's harness passes rails over and the defer on the remaining rail names each ⚖ | policy-codex | reviewer | — | light | codex | (policy) | 0/0/2 | answering | defer | rail-capacity | 60 | rail anthropic needs claude, rail opencode needs opencode (the body names codex) |
| the role's list leaves the walk no cell and the defer names the rail ⚖ | policy-codex | reviewer | [claude, codex] | light | (policy) | opencode | 0/0/0 | answering | defer | role-rail-denied | 60 | rail opencode needs opencode (role reviewer runs claude, codex) |
| the body's harness leaves the walk no rail and the defer names the rail ⚖ | policy-codex | prober | — | (policy) | opencode | (policy) | 0/0/0 | answering | defer | role-rail-denied | 60 | rail anthropic needs claude, rail codex needs codex (the body names opencode) |
| the store stops answering during the walk and the defer still names the rail ⚖ | policy-codex | reviewer | [claude, codex] | light | (policy) | (policy) | 0/0/0 | gone in the walk | defer | store-unavailable | 60 | rail opencode needs opencode (role reviewer runs claude, codex) |

#### The preferred end of the list

A tier's list is ordered cheapest first ([GW-MODEL-TIERS](catalog.md#gw-model-tiers)), so the walk's first admissible model is the cheapest the tier names. A body may carry **`prefer`**: `cheapest` — the default, the walk as every table above has it — or `strongest`. ⚖ Under `strongest` every rail's tier list is walked strongest first: by the score the derivation's evidence gives each id on the role's score axis ([§A role's score axis](#a-roles-score-axis); `tiers.score` when the role names none; the `score` of the id's row in the evidence of the list the walk reads), highest first. So a strongest model the task has struck gives way to the next score down, never to the list's head (a cooled or held strongest model: unverified — expected to behave like the struck row; a scored list on a later rail of the role's order: unverified — expected to be walked by score as the first rail's is). The alternative not taken is the list's END. On a list ordered by cost per clean ride, the end is the band's most expensive model, which the derivation does not promise is its highest score (the operator's design of 2026-12-21, homelab#2977). ⚖ Ids of equal score keep the list's order from its end. An id the evidence gives no score is walked after every scored one, from the list's end. So a list that carries no score at all is walked from its end, the last model first. The preference names an ORDER, never an id: no caller names a model, and "strongest" is what the evidence scores highest. ⚖ It reorders the list inside each rail and nothing else: the role's rail order, the
slot count, capacity, the task's strikes, the credential and the harness rules stand, and the
harness still follows the picked cell. ⚖ It makes no rail choice: the choice puts a twin's CHEAPER
rail first, which is the other preference, so the role's order stands, the answer's `rail_choice` is
`null` and nothing is counted ([GW-RAIL-CHOICE §A preference for the
strongest](catalog.md#a-preference-for-the-strongest)). ⚖ Any role may ask: the policy carries no
per-role grant. An admission under `strongest` is logged as one (unverified — no row reads the
line); neither the answer nor a metric carries the preference — the answer's `model` says which model the order took.

**World: [policy-codex](../worlds/README.md#policy-worlds)**, codex headroom fresh at 20 % / 64 % —
`rails.anthropic.models.heavy` = `[claude/sonnet, claude/opus, claude/fable]`, its `standard` the
one model `claude/sonnet`, the opencode `standard` list `[opencode-go/deepseek-v4.1-flash,
opencode-go/claude-haiku-5-5]`; the reviewer task `specs-review homelab#2700`, round 0. Legend:
`prefer` = the body's, `(policy)` when it carries none; `active` = the active sessions per rail as
`anthropic/opencode/codex`; `strikes` = what the task's attempt 1 — admitted with the row's own
preference — reported through the outcome endpoint, as `class on (rail, model)` (the row then asks
as attempt 2; `—` = none, attempt 1); `harness-gave-up` is a cell-scoped class: it excludes that (rail, model) for the task, nothing else; the world's derivation is its policy lists (no refresh runs), which carry no score, so under `strongest` each list is walked from its end.

| description | world | role | tier | prefer | active | strikes | decision? | rail? | model? |
|---|---|---|---|---|---|---|---|---|---|
| no preference: the list is walked from its head | policy-codex | reviewer | heavy | (policy) | 0/0/0 | — | dispatch | anthropic | claude/sonnet |
| cheapest is the default, spelled | policy-codex | reviewer | heavy | cheapest | 0/0/0 | — | dispatch | anthropic | claude/sonnet |
| strongest takes the last model of the rail's list ⚖ | policy-codex | reviewer | heavy | strongest | 0/0/0 | — | dispatch | anthropic | claude/fable |
| the strongest is struck: the next-strongest is taken, not the cheapest ⚖ | policy-codex | reviewer | heavy | strongest | 0/0/0 | harness-gave-up on (anthropic, claude/fable) | dispatch | anthropic | claude/opus |
| the role's rail order stands: the next rail's list is walked from its end too ⚖ | policy-codex | reviewer | standard | strongest | 5/0/0 | — | dispatch | opencode | opencode-go/claude-haiku-5-5 |
| a one-model list is the same from either end | policy-codex | reviewer | standard | strongest | 0/0/0 | — | dispatch | anthropic | claude/sonnet |

#### The strongest is the highest score

**World: [policy-codex](../worlds/README.md#policy-worlds)**, as above, except that the walk reads a derivation the row arranges. Legend: `derivation` = the anthropic rail's derived `heavy` list, in its order, each id with the `score` its evidence row carries (`no score` = an evidence row with a null `score`); every other rail and tier as the world's policy lists; `prefer`, `active`, `strikes` as the table above.

| description | world | role | tier | prefer | derivation | active | strikes | decision? | rail? | model? |
|---|---|---|---|---|---|---|---|---|---|---|
| strongest takes the highest score, not the list's end ⚖ | policy-codex | reviewer | heavy | strongest | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | dispatch | anthropic | claude/opus |
| the highest score struck: the next score down, not the list's head or its end ⚖ | policy-codex | reviewer | heavy | strongest | claude/haiku 40, claude/fable 62, claude/opus 65, claude/sonnet 59 | 0/0/0 | harness-gave-up on (anthropic, claude/opus) | dispatch | anthropic | claude/fable |
| cheapest still takes the head | policy-codex | reviewer | heavy | cheapest | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | dispatch | anthropic | claude/sonnet |
| equal scores keep the list's order from its end ⚖ | policy-codex | reviewer | heavy | strongest | claude/sonnet 59, claude/opus 65, claude/fable 65 | 0/0/0 | — | dispatch | anthropic | claude/fable |
| an id with no score is walked after every scored one ⚖ | policy-codex | reviewer | heavy | strongest | claude/sonnet 59, claude/opus 65, claude/fable no score | 0/0/0 | — | dispatch | anthropic | claude/opus |

A `prefer` outside the enum is a 400 `malformed-body`. ⚖ A `canary` body names its own cell
([GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary)) — there is no list to walk from either
end — so `prefer` beside `canary` is a 400 `malformed-body` whatever its value, never a field
silently dropped. **World: [policy-default](../worlds/README.md#policy-worlds)** (its canary role is
`prober`; no catalog leg runs, so a well-formed canary defers `not-in-catalog`). Legend: `body` =
the role and the keys a well-formed platform body carries besides `stack` and `task`; `code?` = the
error envelope's code; `decision?` = the 200 answer's.

| description | world | body | status? | code? | decision? |
|---|---|---|---|---|---|
| a preference outside the enum | policy-default | worker, prefer: fastest | 400 | malformed-body | — |
| a preference that is not a string | policy-default | worker, prefer: 1 | 400 | malformed-body | — |
| a canary without a preference is answered as a canary | policy-default | prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra} | 200 | — | defer |
| a canary names its own cell: a preference with it is refused ⚖ | policy-default | prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: strongest | 400 | malformed-body | — |
| the default spelled on a canary is refused too ⚖ | policy-default | prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: cheapest | 400 | malformed-body | — |

#### A role's score axis

A role may name the score axis its lists are derived on: **`roles.<role>.score`**. It is optional, and it is one of the axes of `tiers.score` (`catalog.schema.json` `$defs.score_axis`: `intelligence`, `coding`, `agentic`, `coding_agent`). ⚖ When it is absent, the role takes the block's `tiers.score`, so a policy that names none walks exactly as above (the operator's design of 2026-12-21, homelab#2977 part D: "a role may name its axis and falls back to the block's"). On each rail, the role's admissions walk the tier list derived on that axis ([GW-MODEL-TIERS §An axis a role names](catalog.md#an-axis-a-role-names)). That is `rails.<rail>.axes.<axis>.tiers.<tier>` of `GET /catalog/tiers` when the axis is not the block's, and `rails.<rail>.tiers.<tier>` when it is. `prefer: strongest` orders that list by the scores on the same axis. Everything else about the walk stands. ⚖ A rail whose derivation holds no list on the role's axis (the axis was named after the last derivation ran) is walked on the block axis's list until a derivation on the role's axis lands (unverified: no row drives the walk moving to the axis's list at that derivation; expected to read it from the next admission on). Once the axis is derived, a tier it holds no list for is passed over on that rail, as on any derived rail ([§Where a tier's list comes from](#where-a-tiers-list-comes-from)); that is the live case for a role naming `coding_agent` on a rail whose candidates are measured in other harnesses (unverified: no row drives it; expected to go on to the role's next rail, and not to fall back to the block axis's list). Two alternatives were not taken. Holding the rail (`tiers-underived`) would defer that role on every rail until the next good catalog refresh, which can be a whole refresh interval after the policy changed. Deriving at load would add a trigger the derivation does not have. A role's `score` that is not one of the axes refuses the load, naming `roles.<role>.score`. The deployed policy names no axis on any role (the operator's rulings 2 and 3 of 2026-12-21 on homelab#2977), so no deployed role changes model.

**World: [policy-codex](../worlds/README.md#policy-worlds)**, codex headroom fresh at 20 % / 64 %, as in §The preferred end of the list. The reviewer walks `anthropic`, `opencode`, `codex` at tier `heavy` with harness `claude`, and the world's `tiers.score` is `intelligence`. No rail holds a session (`active` 0/0/0). The task is `specs-review homelab#2700`, round 0, attempt 1, with no strike. Two things differ from the world: the walk reads a derivation the row arranges, and the policy carries the reviewer's `score` the row adds. Legend: `role_score` = the `roles.reviewer.score` the row adds (`—` = none). `derivation` = the anthropic rail's derived heavy lists, each in its order, each id with its `score`: `intelligence:` = `rails.anthropic.tiers.heavy`; `coding_agent:` = `rails.anthropic.axes.coding_agent.tiers.heavy`; `no coding_agent list` = `axes` is `{}`. Every other rail and tier is as the world's policy lists. `prefer` is as in §The preferred end of the list (`(policy)` = the body carries none, the walk from the list's head).

| description | world | role | role_score | tier | prefer | derivation | decision? | rail? | model? |
|---|---|---|---|---|---|---|---|---|---|
| a role with no axis walks the block axis's list ⚖ | policy-codex | reviewer | — | heavy | (policy) | intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58 | dispatch | anthropic | claude/sonnet |
| a role naming an axis walks that axis's list ⚖ | policy-codex | reviewer | coding_agent | heavy | (policy) | intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58 | dispatch | anthropic | claude/opus |
| strongest orders by the role's axis ⚖ | policy-codex | reviewer | coding_agent | heavy | strongest | intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58 | dispatch | anthropic | claude/fable |
| strongest with no axis orders by the block's ⚖ | policy-codex | reviewer | — | heavy | strongest | intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58 | dispatch | anthropic | claude/opus |
| the role's axis not derived yet: the block axis's list is walked ⚖ | policy-codex | reviewer | coding_agent | heavy | (policy) | intelligence: claude/sonnet 59, claude/opus 65 · no coding_agent list | dispatch | anthropic | claude/sonnet |

Legend: `role_score` as above. `load?` = the policy load's answer (`loads; … = V` = the load succeeds and the loaded policy holds V there; `PolicyError, naming X` = the load is refused, and its error names X).

| description | world | role_score | load? |
|---|---|---|---|
| a role's axis loads | policy-codex | coding_agent | loads; the loaded policy's roles.reviewer.score = coding_agent |
| a role's axis that is not an axis refuses the load ⚖ | policy-codex | vibes | PolicyError, naming roles.reviewer.score |

#### A caller's stopgap first model

A stopgap, ordered by the operator on 2026-12-22 ("Stopgap: intake on Fable now."), kept until the operator removes it on homelab#2977: deleting the island intake sitting's entry restores that caller's walk above. Part D (a role names its score axis, [§A role's score axis](#a-roles-score-axis)) landed without removing that entry: on the evidence of 2026-12-23 both the `intelligence` and the `coding_agent` axis rank `claude/opus` above `claude/fable`, so no axis a role could name puts Fable first. ⚖ The block defined next also holds the specs-review tick (`system:serviceaccount:agent-coordinator:specs-review`), mapped to `claude/opus`: the operator's ruling of 2026-12-21 on homelab#2977, "The specs reviewer is Opus." It is not a stopgap for a score axis but a named model, first on each list that holds it and kept until the operator changes the ruling. The alternative not taken is for the tick to ask `prefer: strongest`: that follows the feed's scores, and the ruling names a model, not a rank. ⚖ The entry moves every admission by that ServiceAccount, its shadow cells included, on each list that holds `claude/opus`; the alternative, a key per task, would let the caller choose the model. The policy's optional top-level block **`stopgap_first_model`** maps a caller (a key of `callers`, [GW-SESSIONS-AUTH](#gw-sessions-auth)) to one model id. A `_`-prefixed key inside the block is a comment, as everywhere in the policy. On an admission by that caller, each rail's tier list that holds the id is walked with that id first, then the rest of the list in the order the body's `prefer` gives it ([§The preferred end of the list](#the-preferred-end-of-the-list)). ⚖ It reorders, never adds: a tier list that does not hold the id is walked as before, so the dispatched id still comes from the tier's derived list (`sessions.schema.json`'s `model`: "the only place a model id comes from"). The alternative not taken is to put the id on every list, which would admit a model the derivation left out of the tier. A stopgap id the walk cannot take is passed over like any model the walk cannot take: the walk goes on to the list's next model in the preference's order, then to the role's next rail. That covers an id struck for the task, an id held by its usage scope ([GW-SESSIONS-CAPACITY](#gw-sessions-capacity)) and a rail that is full. A cooled stopgap cell and a rail blocked by its window or credential are unverified: they are expected to behave like the struck and full rows. The role's rail order, the slot count, capacity, strikes, credentials and the harness rule stand. ⚖ The first place goes to the stopgap whatever the body's `prefer`, and the preference orders the rest. The alternative not taken, applying it only under `strongest`, would make the policy's order depend on what the caller sends. ⚖ Where the twin rail choice puts a twin at a list's head, the stopgap id still goes first on that list, and the twin rule's rail order stands (unverified: no row drives it). ⚖ It is keyed by caller, never by role or task. The island intake sitting and the platform coordinate lane both admit as role `coordinator`, so a role key would move both. A new role would change every caller entry, rail list and cost attribution that reads the role. A task is a string the caller writes, so a task key would let the caller choose the model. The load refuses a block that has a non-`_` key that is not a key of `callers`, or whose value no `rails.<rail>.models` tier names, with a `PolicyError` naming `stopgap_first_model`.

**World: [policy-codex](../worlds/README.md#policy-worlds)**, codex headroom fresh at 20 % / 64 %, except that the walk reads a derivation the row arranges and the policy carries the stopgap block the row adds; the `arrange` row runs on `upstream-ok-usage`, as §A usage scope holds its model. The task is `specs-review homelab#2700`, round 0. The rows read these values of the world:
- the `reviewer` walks `anthropic`, `opencode`, `codex` at tier `heavy` with harness `claude`;
- the `worker` walks `opencode`, `codex`, `anthropic`, `openrouter` at tier `standard` with harness `opencode`;
- `max_sessions` is 5 on `anthropic`, 3 on `opencode` and 2 on `codex`;
- the anthropic `light` list is `claude/haiku`;
- the opencode `heavy` list is the one model `opencode-go/claude-haiku-5-5` (anthropic dialect);
- the codex `heavy` list is `codex/fixture-model`.

Legend:
- `role` = the body's role.
- `presented` = the caller whose token the body carries, as GW-SESSIONS-AUTH's legend. `the specs reviewer` = `system:serviceaccount:agent-coordinator:agent-coordinator`, roles `[reviewer, worker]`. `the platform loop` = `system:serviceaccount:platform-agents:agentstack-loop`, roles `[worker]`.
- `stopgap` = the `stopgap_first_model` block the row adds, as `<caller> → <model>` (`none` = no block).
- `tier` = the body's tier.
- `derivation` = the anthropic rail's derived `heavy` list, in its order, each id with its `score`. Every other rail and tier is as the world's policy lists above.
- `prefer`, `active`, `strikes` are as in §The preferred end of the list. `active` = `anthropic/opencode/codex`. `strikes` = what the task's attempt 1, admitted the same way as the row, reported.
- `arrange` = rides of the presented caller before the ask, each released before the ask, as `<model>: <what the usage-scopes header of its answer said>` in the grammar of §A usage scope holds its model. `claims a at 0.50, at_limit` = `claimed` names scope `a` with utilization 0.50, `at_limit` true, its reset at T0 + 3600, and every answer's `5h / 7d` reading is 0.10 / 0.10; a model whose answer claimed a scope with `at_limit` true is held by that scope until the scope's reset, and the ask comes before T0 + 3600, so at the ask `claude/fable` is held and no other model is. `—` = none.

| description | world | presented | role | tier | prefer | stopgap | derivation | active | strikes | arrange | decision? | rail? | model? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the caller's stopgap model is walked first, over the highest score ⚖ | policy-codex | the specs reviewer | reviewer | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | — | dispatch | anthropic | claude/fable |
| no block: the highest score, as before | policy-codex | the specs reviewer | reviewer | heavy | strongest | none | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | — | dispatch | anthropic | claude/opus |
| the block's caller gets the stopgap model in any role it asks as ⚖ | policy-codex | the specs reviewer | worker | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/3/2 | — | — | dispatch | anthropic | claude/fable |
| another caller asking as the same role is not moved ⚖ | policy-codex | the platform loop | worker | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/3/2 | — | — | dispatch | anthropic | claude/opus |
| the stopgap model struck: the next in the preference's order ⚖ | policy-codex | the specs reviewer | reviewer | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | harness-gave-up on (anthropic, claude/fable) | — | dispatch | anthropic | claude/opus |
| the stopgap model held by its usage scope: the next in the preference's order ⚖ | policy-codex · upstream-ok-usage | the specs reviewer | reviewer | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | claude/fable: claims a at 0.50, at_limit | dispatch | anthropic | claude/opus |
| the stopgap's rail is full: the role's next rail, as before | policy-codex | the specs reviewer | reviewer | heavy | strongest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 5/0/0 | — | — | dispatch | opencode | opencode-go/claude-haiku-5-5 |
| a stopgap model the tier's list does not hold is not added ⚖ | policy-codex | the specs reviewer | reviewer | heavy | strongest | the specs reviewer → claude/haiku | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | — | dispatch | anthropic | claude/opus |
| the stopgap leads under cheapest too ⚖ | policy-codex | the specs reviewer | reviewer | heavy | cheapest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | — | — | dispatch | anthropic | claude/fable |
| the stopgap struck under cheapest: the list's head | policy-codex | the specs reviewer | reviewer | heavy | cheapest | the specs reviewer → claude/fable | claude/sonnet 59, claude/opus 65, claude/fable 62 | 0/0/0 | harness-gave-up on (anthropic, claude/fable) | — | dispatch | anthropic | claude/sonnet |

Legend: `policy` = the `stopgap_first_model` block added to the world's policy, as `<caller> → <model>` (`an unlisted ServiceAccount` = `system:serviceaccount:platform-agents:default`, as GW-SESSIONS-AUTH's legend; `+ _comment` = the block also holds a `_comment` key with a string value); or the deployed document `argocd/resources/agent-gateway/policy.json`, as it is (its `callers` hold `system:serviceaccount:agent-coordinator:island-intake` and `system:serviceaccount:agent-coordinator:specs-review`, its `rails.anthropic.models` name `claude/fable` and `claude/opus`, and its `stopgap_first_model` block holds a `_comment` key and maps the first to `claude/fable` and then the second to `claude/opus`); `load?` = `PolicyError, naming stopgap_first_model`, or what loads.

| description | world | policy | load? |
|---|---|---|---|
| a block keyed by a caller the policy does not list refuses the load ⚖ | policy-codex | an unlisted ServiceAccount → claude/fable | PolicyError, naming stopgap_first_model |
| a block naming a model no rail's list names refuses the load ⚖ | policy-codex | the specs reviewer → claude/nope | PolicyError, naming stopgap_first_model |
| a comment key in the block is no caller ⚖ | policy-codex | the specs reviewer → claude/fable + _comment | loads; stopgap_first_model = the specs reviewer → claude/fable |
| the deployed policy maps the island intake sitting to Fable and the specs-review tick to Opus ⚖ | policy-codex | argocd/resources/agent-gateway/policy.json | loads; stopgap_first_model = system:serviceaccount:agent-coordinator:island-intake → claude/fable, system:serviceaccount:agent-coordinator:specs-review → claude/opus |

#### A malformed body

A body the schema refuses is the one 400 `malformed-body`: a missing required field, a value outside an
enum, a negative `round`, a body that is not JSON. **World: [policy-default](../worlds/README.md#policy-worlds)**.
Legend: `body` = the one change to a well-formed platform worker body (`k: v` sets the key; `no task`
drops it; `not JSON` = the raw bytes `not json` under `content-type: application/json`); the enums: `role` ∈ {worker, reviewer, coordinator, responder, retro, prober, researcher}; `tier` ∈ {light, standard, heavy}; `rail` ∈ {anthropic, opencode, openrouter, codex}; the required fields: `stack`, `role`, `task` (non-empty strings; a `task` has a bound, [§A task key's shape](#a-task-keys-shape)).

| description | world | body | status? | code? |
|---|---|---|---|---|
| a missing required field | policy-default | no task | 400 | malformed-body |
| a role outside the enum | policy-default | role: janitor | 400 | malformed-body |
| a tier outside the enum | policy-default | tier: enormous | 400 | malformed-body |
| a rail outside the enum | policy-default | rail: zen | 400 | malformed-body |
| a negative round | policy-default | round: -1 | 400 | malformed-body |
| a body that is not JSON | policy-default | not JSON | 400 | malformed-body |

#### A task key's shape

A `task` is at most **2048 bytes** of UTF-8 ⚖; a longer one is the 400 `malformed-body`, answered before the store
is read. So is one that is not one line of text ⚖: a control character (a NUL, which the store cannot hold; a
newline, which would split a log line), a line or paragraph separator, or a lone surrogate (no UTF-8 encodes it). No
caller's key holds one (the alternative, refusing only what the store cannot hold, leaves every reader of the key to
quote it). The store indexes the key, and a Postgres index row holds 2704 bytes; the bound leaves the rest to the stack's name and
the row's header (the alternative, 512 characters whatever their bytes, refuses keys the index holds). The schema's
`maxLength` counts characters, so it is exact for ASCII only.

The callers' keys are short (`issue-2588`, `specs-review homelab#1`, a pod name), except one that names every issue
of a pending set: `fix-debounce-set:` and then `<repo>#<number>` per issue, joined by commas. At 13 bytes per issue
of `homelab` (four-digit numbers) 156 issues fit, at 30 of the longest repository name 67.

**World: [policy-default](../worlds/README.md#policy-worlds)** on a Postgres store, as in
[§An admission while the store does not answer](#an-admission-while-the-store-does-not-answer), answering throughout.
Legend: `task` = the key of a platform worker's body, by its length and kind (`letters` = letters and digits, one byte
each; `four-byte characters` = each four bytes in UTF-8), pseudo-random so that Postgres cannot compress them, or
`issue-1` with the named character in it; `status?` = the HTTP status; `decision?` = the answer's `decision`;
`reason?` = the defer's `reason`, or the error code of a non-200; `store_read?` = whether the call reached the store;
`flag_after?` = the pod's [outage flag](anthropic-messages.md#gw-store-outage) after it (`set` / `clear`);
`next_admission?` = the `decision` an `oracle` worker's admission gets right after.

| description | task | status? | decision? | reason? | store_read? | flag_after? | next_admission? |
|---|---|---|---|---|---|---|---|
| a long task key dispatches | 2000 letters | 200 | dispatch | — | yes | clear | dispatch |
| a task key at the byte bound dispatches ⚖ | 2048 letters | 200 | dispatch | — | yes | clear | dispatch |
| a task key one byte over the bound is malformed, the store not read | 2049 letters | 400 | — | malformed-body | no | clear | dispatch |
| the bound counts bytes: 2048 of them in four-byte characters dispatch | 512 four-byte characters | 200 | dispatch | — | yes | clear | dispatch |
| the bound counts bytes: 2052 of them in four-byte characters are malformed | 513 four-byte characters | 400 | — | malformed-body | no | clear | dispatch |
| a task key longer than an index row holds is malformed the same | 3000 letters | 400 | — | malformed-body | no | clear | dispatch |
| a NUL character is malformed | a NUL | 400 | — | malformed-body | no | clear | dispatch |
| a lone surrogate is malformed | a lone surrogate | 400 | — | malformed-body | no | clear | dispatch |
| a newline is malformed: a key is one line ⚖ | a newline | 400 | — | malformed-body | no | clear | dispatch |
| a Unicode line separator is malformed the same | a line separator | 400 | — | malformed-body | no | clear | dispatch |

#### An explicit harness and rail pair

An explicit `harness` × `rail` pair none of whose tier cells speak the harness is a 400
`harness-rail-mismatch`, never a silent skip; a pair some cell does speak dispatches. An explicit `harness` that no tier cell of any allowed rail speaks — `codex` with no
allowed rail serving responses among them — is a `defer` `role-rail-denied` (a walk with nothing to walk), while
`codex` against a named rail that does not serve responses is the 400. **World: [policy-default](../worlds/README.md#policy-worlds)**
(no codex rail). Legend: `rail` = what the body names, `(policy)` when it does not; `code?` = the error envelope's code; `decision?` / `reason?` = the 200
answer's.

| description | world | role | harness | rail | status? | code? | decision? | reason? |
|---|---|---|---|---|---|---|---|---|
| an explicit harness and rail that cannot speak | policy-default | reviewer | goose | anthropic | 400 | harness-rail-mismatch | — | — |
| an explicit harness and rail no cell of which speaks it | policy-default | worker | claude | opencode | 400 | harness-rail-mismatch | — | — |
| an explicit harness and rail that can speak | policy-default | reviewer | claude | opencode | 200 | — | dispatch | — |
| codex where no allowed rail serves responses | policy-default | worker | codex | (policy) | 200 | — | defer | role-rail-denied |
| codex against a rail that does not serve responses | policy-default | worker | codex | openrouter | 400 | harness-rail-mismatch | — | — |

#### A defer is 200, a transient fault is 503

A well-formed request that must wait is a 200 `defer`; the kube API away while a credential is being
resolved is a 503 `credential-transient` with a `retry-after` header — the credential resolver's negative-cache window, 20 s
(the [GW-CRED-RESOLVE](#gw-cred-resolve) miss TTL, reused rather than a separate transient value) ⚖ — the only transient HTTP error
of admission ([GW-CRED-RESOLVE](#gw-cred-resolve)). **World: [policy-default](../worlds/README.md#policy-worlds)**.
Legend: `active`, `credential` as in [§The policy walk](#the-policy-walk) (`anthropic_ref transient fault`
= the Secret source answers 5xx / unreachable); `retry_after_header?` = the response's `retry-after`; a `defer` carries its wait in the body's `retry_after_s` only, never a `retry-after` header.

| description | world | role | active | credential | status? | code? | decision? | retry_after_header? |
|---|---|---|---|---|---|---|---|---|
| a well-formed request that must wait | policy-default | worker | 0/3/20 | all resolve | 200 | — | defer | — |
| the kube API is away while resolving the credential | policy-default | reviewer | 0/0/0 | anthropic_ref transient fault | 503 | credential-transient | — | 20 |

#### A draining gateway admits nothing

**World: [policy-default](../worlds/README.md#policy-worlds)** — no rail is full, every credential
resolves: a gateway not draining dispatches.
Legend: `drain` = the process's state (`serving` = no SIGTERM; `draining` = SIGTERM received);
`body` = the `POST /sessions` body (`worker` = `{stack: platform, role: worker, task}`; `not JSON` =
an undecodable body); `status?` = the HTTP status; `decision?` = the answer's `decision`;
`reason?` = the defer's `reason`, or the error code of a non-200; `retry_after_s?` = the defer's
`retry_after_s`.

| description | drain | body | status? | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|
| a serving gateway dispatches | serving | worker | 200 | dispatch | — | — |
| a draining gateway defers every admission ⚖ | draining | worker | 200 | defer | draining | 60 |
| a malformed body is refused while draining, never deferred ⚖ | draining | not JSON | 400 | — | malformed-body | — |

#### An admission while the store does not answer

**World: [policy-default](../worlds/README.md#policy-worlds)** on a Postgres store — a fresh database on the
throwaway server of [GW-STORE](health.md#gw-store) — no rail is full, every credential resolves: a store that
answers dispatches.
Legend: `store` = the database before the call (`answering`; `refusing` = it refuses every new connection, its open
ones ended — the call is the outage's first store call; `refusing, a second ask` = the same, after one admission
already found it gone; `answering again` = after an admission found it refusing, it takes connections again and the
outage loop's flush has run once); `body` = the `POST /sessions` body (`worker` = `{stack: platform, role: worker,
task}`; `not JSON` = an undecodable body); `status?` = the HTTP status; `decision?` = the answer's `decision`;
`reason?` = the defer's `reason`, or the error code of a non-200; `retry_after_s?` = the defer's `retry_after_s`.

| description | store | body | status? | decision? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|
| a store that answers dispatches | answering | worker | 200 | dispatch | — | — |
| an admission while the store does not answer defers store-unavailable ⚖ | refusing | worker | 200 | defer | store-unavailable | 60 |
| a second admission in the same outage defers the same | refusing, a second ask | worker | 200 | defer | store-unavailable | 60 |
| a malformed body is refused during an outage, never deferred | refusing | not JSON | 400 | — | malformed-body | — |
| once the store answers again and the flush ran, admissions dispatch | answering again | worker | 200 | dispatch | — | — |

#### Counting

A dispatch counts one active session on its rail; a `DELETE` or an expiry frees it; a defer counts
nothing. **World: [policy-default](../worlds/README.md#policy-worlds)**, the opencode rail (cap 3). Legend:
`before` = the rail's active sessions before the action; `a worker defer` = a worker ask whose body names `rail: opencode`, the rail at its cap; `gauge?` = `gateway_sessions_active{rail="opencode"}`
after it.

| description | world | before | action | gauge? |
|---|---|---|---|---|
| a dispatch counts on its rail | policy-default | 0 | a worker dispatch | 1 |
| a release frees the slot | policy-default | 1 | DELETE | 0 |
| an expiry frees the slot without a DELETE | policy-default | 1 | expires_at passes | 0 |
| a defer counts nothing | policy-default | 3 | a worker defer | 3 |

#### Named gaps — admission

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: labels, urgency, budget class | body carries no labels, urgency or budget class; none is read | — | the ADR-096 ladder's inputs; `tier` is the only size knob |
| ⚑ gap: `POST /route` | `POST /route`, any body | 404 | not served by this gateway — consumers moved to `/sessions`, and the old proxy that served it is deleted |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-ADMIT.md"

</details>

<a id="the-retry-contract--model-lists-strikes-attempt"></a>

### GW-SESSIONS-RETRY

*A failed attempt costs a re-dispatch, never a round* ([model-routing.md §The design's three
rules](../../../docs/agents/model-routing.md#the-designs-three-rules), rule 3). A rail tier names
an **ordered list** of models, `rails.<rail>.models.<tier>: [id, …]`; a bare string is the
one-item list (every policy written before this keeps loading). The [walk](../glossary.md#walk) reads the task's
**counted [strikes](../glossary.md#strike)** ([GW-SESSIONS-OUTCOME](#gw-sessions-outcome)) and takes, rail by rail, the
first model of the tier's list that the task has not struck: a cell-scoped strike excludes that
(rail, model), a model-scoped one excludes the model id and its [twins](../glossary.md#twin) on every rail, a harness-scoped one excludes
every cell the struck harness would ride, except an openai cell that `goose` takes over from a struck `opencode` where the role's list holds `goose` ([§Harness-scoped strikes](#harness-scoped-strikes)), and a cooled cell
([GW-SESSIONS-CAPACITY](#gw-sessions-capacity)) is skipped as well. A rail with no admissible
model is passed over, and the walk moves on to the role's next rail. ⚖ When every candidate cell is
**struck**, and no rail is held only by time (capacity, latch, window, cooldown — those defer as
before, because waiting helps there), the answer is `defer` **`cells-exhausted` with no
`retry_after_s`**. Waiting does not help: the caller escalates (the old ladder's "chain exhausted
with the strike list"). ⚖ Model identity for a strike is the policy id and its twins
([glossary §twin](../glossary.md#twin), `same_model`): a model strike on `deepseek/deepseek-v4.1-flash` excludes
`opencode-go/deepseek-v4.1-flash` too; an alias twins nothing, so a model strike on `claude/sonnet` does not exclude
`opencode-go/claude-haiku-5-5`. A strike is the task's: it comes from an earlier
session of the same task, and a `clean` outcome on the same cell, model or harness refutes it.

`POST /sessions` carries **`attempt`** (default 1; below 1 is `400 malformed-body`; `GET /sessions/{id}` shows it): the consumer's automatic re-admission counter at
this round. Strikes are keyed by TASK, not by attempt, so the exclusion holds however the attempt is
counted. `attempt` is what makes a re-run **detectable**. ⚖ The same caller re-admitting the same (stack, task, round, attempt) for the same bound pod (both unbound counts as the same pod) while the earlier session is still **active** is a **re-admission**. The caller alone cannot tell a re-run from a second, concurrent dispatcher of the same key: both review dispatchers admit as one ServiceAccount (PR #4525, 2026-12-14). So the earlier session's pod decides (operator ruling, homelab#4622):
- a **bound** earlier session whose pod has pulled its env ([GW-SESSIONS-PULL](#gw-sessions-pull)) is checked with one `pods get`, as the reaper checks it ([GW-SESSIONS-LIVENESS](#gw-sessions-liveness)). A pod that is **gone** — 404, `Succeeded` / `Failed`, or another uid under the same name — means a killed pod's re-run: the earlier session is **superseded**. A pod that runs is a live session, and a pod the API cannot answer for (5xx, unreachable, no Role) is treated the same ⚖ — an unknown is never a reap, and superseding a live session is the fault this rule removes: the admission is a **409 `held`**;
- a **bound** earlier session not yet pulled is judged by its age: admitted **under 300 s** ago ⚖, it is a dispatcher that has not created its pod yet — **409 `held`**; 300 s old or older, it is a slot leaked before its pod pulled — **superseded**;
- an **unbound** earlier session (dispatched without `bind`) is **superseded**, as before ⚖.

**Superseded**: the earlier session is released (`release_reason: superseded`), and its token is refused from then on (401 `session-released`); then this admission proceeds. **409 `held`**: nothing is released and no session is minted — the key is being served, and waiting does not free it. **What the gateway cannot detect:** two first admissions of one key in flight at the same instant — the duplicate check and the session insert are separate steps, so both can be admitted; and a re-run that restarts at attempt 1 after the earlier session was released or expired. The experiment saw Argo re-run a review as a fresh round-0
admission. It is admitted as new, but it meets the task's strikes all the same.
The consumers' side: report the outcome before the DELETE, and re-admit at the SAME
round with `attempt + 1` (`agents/agent-session.sh`,
`agents/reviewer-session.sh` and `agents/specs-reviewer-session.sh`, under `AGENT_GATEWAY=sessions` /
the specs review).

⚖ When a launcher re-admits, and how many times, is that launcher's own rule and is not stated here; the worker launcher's is
[LAUNCH-OUTCOME-GATEWAY](https://github.com/teststuffstash/homelab/blob/master/islands/launch/specs/outcome.md#launch-outcome-gateway). The alternative not taken is to list each launcher's conditions on this page: they differ between launchers, and they change without the gateway.

#### Strikes walk the list

**World: [policy-default](../worlds/README.md#policy-worlds)**: `rails.anthropic.models.heavy` = `[claude/sonnet, claude/opus]` (the
reviewer's tier), `rails.openrouter.models.light` = `[deepseek/deepseek-v4-flash, deepseek/deepseek-v4.1-flash]`,
every other tier a bare string; the reviewer's body, round 0. The reviewer walks `anthropic` (heavy list `[claude/sonnet, claude/opus]`), then `opencode` (whose heavy tier is `opencode-go/claude-haiku-5-5`). Legend: `T` = the task
`specs-review homelab#2700`, `another task` = `specs-review homelab#2701`; `strikes` = what the task's earlier
sessions reported through the outcome endpoint, as `class on (rail, model)`, or `class on model` for a model strike (`for T` = reported for T,
whatever task now asks; `provider-5xx (gateway) on claude/sonnet, then clean` = the gateway's own
transport strike on that session, refuted by its `clean` outcome; `—` = none); `attempt` = the body's.

| description | world | role | task | strikes | attempt | decision? | rail? | model? |
|---|---|---|---|---|---|---|---|---|
| a tier names an ordered list: the first model is taken | policy-default | reviewer | T | — | 1 | dispatch | anthropic | claude/sonnet |
| a cell strike moves the walk to the next model in the list | policy-default | reviewer | T | harness-gave-up on (anthropic, claude/sonnet) | 2 | dispatch | anthropic | claude/opus |
| a model strike excludes the model, the list continues | policy-default | reviewer | T | no-verdict on claude/sonnet | 2 | dispatch | anthropic | claude/opus |
| a struck list moves the walk to the next rail | policy-default | reviewer | T | no-verdict on claude/sonnet, no-verdict on claude/opus | 3 | dispatch | opencode | opencode-go/claude-haiku-5-5 |
| a strike is per task | policy-default | reviewer | another task | no-verdict on claude/sonnet for T | 1 | dispatch | anthropic | claude/sonnet |
| a refuted strike excludes nothing | policy-default | reviewer | T | provider-5xx (gateway) on claude/sonnet, then clean | 2 | dispatch | anthropic | claude/sonnet |

#### A strike crosses the twins

**World: [policy-default](../worlds/README.md#policy-worlds)**; a worker's rails are `opencode` then `openrouter`; the light lists are
`opencode-go/deepseek-v4.1-flash` and `[deepseek/deepseek-v4-flash, deepseek/deepseek-v4.1-flash]`, and `deepseek/deepseek-v4.1-flash`
and `opencode-go/deepseek-v4.1-flash` are twins ([GW-RAIL-CHOICE §The twin rule](catalog.md#gw-rail-choice), row "a Go id and its
openrouter spelling are twins"). Legend: `T` = the task; `strikes` = `class on (rail, model)` for a cell strike, `class on model` for a
model strike; `tier` is an input (the worker's policy tier is `standard`); `reason?` as [§Cooled, exhausted, or held](#cooled-exhausted-or-held)
spells it, `—` on a dispatch; in `rail?` and `model?`, `—` on a defer. In every row one of the twins is struck for T, so no rail choice runs and the role's rail order stands
(GW-RAIL-CHOICE: "A twin struck for the task is the retry contract's business, not the choice's (no choice; the walk skips it)") — whatever
the Go cell's price in the world.

| description | world | role | tier | task | strikes | attempt | decision? | rail? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|---|
| a model strike on a twin excludes the twin on the other rail ⚖ | policy-default | worker | light | T | no-pr on deepseek/deepseek-v4.1-flash | 2 | dispatch | openrouter | deepseek/deepseek-v4-flash | — |
| a cell strike on a twin leaves the other rail's twin cell admissible | policy-default | worker | light | T | harness-gave-up on (openrouter, deepseek/deepseek-v4.1-flash) | 2 | dispatch | opencode | opencode-go/deepseek-v4.1-flash | — |
| every model struck once its twins count: cells-exhausted | policy-default | worker | light | T | no-pr on opencode-go/deepseek-v4.1-flash, no-pr on deepseek/deepseek-v4-flash | 3 | defer | — | — | cells-exhausted |

⚖ The first row: the alternative is the status quo (two ids, the twin is the retry); the scope table already calls a model-scoped strike the
model's own fault, not the cell's, so the twin — the same model under another rail's price — inherits it.

#### Cooled, exhausted, or held

Legend: `strikes` as above, plus `a 429 cooled (openrouter, deepseek/deepseek-v4-flash)` = a worker
standard ride on openrouter answered 429, so the light list's first cell is cooled, and `…; opencode at
its 3` = the opencode rail at its cap, which defers `rail-capacity` and frees after the policy's `defer_retry_s`, 60 s; the prober walks `anthropic` alone at tier `light` (`claude/haiku`), the reviewer `anthropic`, then `opencode`, at tier `heavy`; `(absent)` = the defer carries no `retry_after_s` at all; `—` = not part of that answer (`rail?` and `model?` on a defer, `reason?` and `retry_after_s?` on a dispatch); `(policy)` = the body leaves the field out, so the role's own tier or rails stand; `T`
is the task of every row.

**World:** [policy-default](../worlds/README.md#policy-worlds); after the `·`, the fake upstream's behaviour ([worlds/README.md §Upstream behaviours](../worlds/README.md#upstream-behaviours-fake-upstreams)). The prober walks `anthropic` alone, on the light tier, `claude/haiku`; the reviewer walks `anthropic`, then `opencode`; a rail at its cap defers `rail-capacity`, `retry_after_s` = the policy's `defer_retry_s`, 60.

| description | world | role | tier | rail | strikes | attempt | decision? | rail? | model? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a cooled cell in the list is skipped, the next model taken | policy-default · upstream-429 | worker | light | openrouter | a 429 cooled (openrouter, deepseek/deepseek-v4-flash) | 1 | dispatch | openrouter | deepseek/deepseek-v4.1-flash | — | — |
| every cell struck: cells-exhausted, no retry_after_s ⚖ | policy-default | prober | (policy) | (policy) | no-verdict on claude/haiku | 2 | defer | — | — | cells-exhausted | (absent) |
| a capacity-blocked rail outranks struck cells: the defer waits ⚖ | policy-default | reviewer | (policy) | (policy) | no-verdict on claude/sonnet, no-verdict on claude/opus; opencode at its 3 | 3 | defer | — | — | rail-capacity | 60 |

#### Harness-scoped strikes

⚖ Operator ruling 2026-10-24 (FU-270, homelab#2867's round 1): a fault in the **harness** is not a
verdict on the model. Two of #2867's three strikes were the launcher's dead opencode permission grant
(opencode 1.19.0 read `mode.autoApprove` as an agent and auto-rejected the recipe read). They would
have killed any model, yet as `unknown` (model-scoped) the walk moved to the next model, twice, and
burned a ride each time. A **harness-scoped** strike excludes the struck harness for the task on
every cell. The walk then takes the first admissible cell that **another** harness speaks (the harness
follows the cell, homelab#2870). With an **explicit** `harness` that is struck for the task, nothing
is admissible: the answer is `defer` `cells-exhausted`, because the platform has to fix the
harness and waiting does not help. A clean outcome on the same harness refutes the strike.

⚖ The harness a cell rides is the one the walk derives for it ([§The harness follows the
cell](#the-harness-follows-the-cell)), and a harness-scoped strike skips that **cell**, never the
rail whole: a cell another harness speaks stays a candidate, so a mixed-dialect Go rail keeps
walking its other-dialect cells while `opencode` is struck — its Claude-dialect cell is taken under
`claude`. With an explicit `harness` that is not struck, the struck harness's own cells stay
admissible to it: the strike names no model and no cell.

Where the role's list holds `goose`, a strike on `opencode` does not exclude an openai cell: the cell is named `goose`
on the same model, until `goose` is struck too ([§A role's harnesses](#a-roles-harnesses), which holds the rule's rows).

**World: [policy-codex](../worlds/README.md#policy-worlds)**, codex headroom fresh at 20 % / 64 %; the worker walks `opencode`, `codex`, `anthropic`, `openrouter` at tier `standard` (opencode's list `[opencode-go/deepseek-v4.1-flash, opencode-go/claude-haiku-5-5]`, the first openai, the second anthropic) with harness `opencode`; no rail holds a session; the
worker task `homelab-2867-r1`, round 1, whose attempt 1 rode (opencode, `opencode-go/deepseek-v4.1-flash`)
on the `opencode` harness. Legend: `strikes` = what that attempt reported (`harness-fault on harness
opencode`; `…, then clean on attempt 2's opencode session` = attempt 2, admitted before the strike on
the same harness, standard tier, then reported `clean`); `harness` = the body's, `(policy)` when absent; `—` = not part of that answer (`rail?`, `harness?` and `model?` on a defer, `reason?` on a dispatch).

| description | world | strikes | harness | attempt | decision? | rail? | harness? | model? | reason? |
|---|---|---|---|---|---|---|---|---|---|
| a harness strike moves the walk to a cell another harness speaks ⚖ | policy-codex | harness-fault on harness opencode | (policy) | 2 | dispatch | opencode | claude | opencode-go/claude-haiku-5-5 | — |
| a harness strike excludes no model | policy-codex | harness-fault on harness opencode | goose | 2 | dispatch | opencode | goose | opencode-go/deepseek-v4.1-flash | — |
| an explicit harness that is struck defers ⚖ | policy-codex | harness-fault on harness opencode | opencode | 2 | defer | — | — | — | cells-exhausted |
| a refuted harness strike excludes nothing | policy-codex | harness-fault on harness opencode, then clean on attempt 2's opencode session | (policy) | 3 | dispatch | opencode | opencode | opencode-go/deepseek-v4.1-flash | — |

#### The attempt counter

**World: [policy-default](../worlds/README.md#policy-worlds)**; `T` = the reviewer task `specs-review homelab#2700`,
round 0, unbound and with no caller token (`observe`) unless the sequence binds it; the reviewer walks `anthropic` (heavy list `[claude/sonnet, claude/opus]`), then `opencode`. Legend: `sequence`
= the admissions in order; `result?` = what the rows and the data plane show afterwards. `bound to fixer-1` = admitted with `bind: platform-agents/agentstack-worker/fixer-1`; `fixer-1 pulls` = fixer-1 pulls the first session's env, its TokenReview naming pod `fixer-1`, uid `uid-1`; `fixer-1: <answer>` = the pods API's answer for fixer-1 at the second admission (`running, uid-1`, `running, uid-2`, `404`, `phase Failed`, `phase Succeeded`, `unknown (5xx / unreachable / no Role)` — the pods API answers 5xx or 403, or does not answer); `never pulled` = no pull made; `+n s` = the second admission's clock, n seconds after the first admission (the world's `session_ttl_s` is 14400, so the first is still active); `409 held` = the second admission's answer, HTTP 409 with error code `held`, no session minted; `superseded` = released with `release_reason: superseded`.

| description | world | sequence | result? |
|---|---|---|---|
| attempt defaults to 1 and is on the row | policy-default | admit with no attempt, GET | attempt = 1 |
| attempt below 1 is malformed | policy-default | attempt: 0 | 400 malformed-body |
| a re-admission of the same attempt supersedes the active one ⚖ | policy-default | admit T attempt 1 twice (the same caller, unbound) | the first released, its token 401 session-released; the second active |
| the next attempt does not supersede | policy-default | admit T attempt 1, then attempt 2 | both active |
| another pod's same attempt is not superseded | policy-default | admit T attempt 1 bound to fixer-1, then bound to fixer-2 | both active |
| a re-admission while the bound pod runs is held ⚖ | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: running, uid-1; +400 s admit T attempt 1 bound to fixer-1 again | the second 409 held; the first active |
| a re-admission whose bound pod is gone supersedes | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: 404; +10 s admit T attempt 1 bound to fixer-1 again | the first superseded; the second active |
| a re-admission whose bound pod is terminal supersedes | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: phase Failed; +10 s admit T attempt 1 bound to fixer-1 again | the first superseded; the second active |
| a re-admission whose bound pod Succeeded supersedes | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: phase Succeeded; +10 s admit T attempt 1 bound to fixer-1 again | the first superseded; the second active |
| a re-admission whose pod was re-created under the same name supersedes | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: running, uid-2; +10 s admit T attempt 1 bound to fixer-1 again | the first superseded; the second active |
| a pod the API cannot answer for holds the key ⚖ | policy-default | admit T attempt 1 bound to fixer-1; fixer-1 pulls; fixer-1: unknown (5xx / unreachable / no Role); +400 s admit T attempt 1 bound to fixer-1 again | the second 409 held; the first active |
| an unpulled bound session under 300 s old holds the key ⚖ | policy-default | admit T attempt 1 bound to fixer-1, never pulled; +299 s admit T attempt 1 bound to fixer-1 again | the second 409 held; the first active |
| an unpulled bound session 300 s old is superseded ⚖ | policy-default | admit T attempt 1 bound to fixer-1, never pulled; fixer-1: running, uid-1; +300 s admit T attempt 1 bound to fixer-1 again | the first superseded; the second active |
| a re-run that restarts at attempt 1 still meets the task's strikes ⚖ | policy-default | attempt 1 struck no-verdict on claude/sonnet and released; admit T attempt 1 again | dispatch claude/opus |

#### Named gaps — retry

No named gap.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-RETRY.md"

</details>

<a id="capacity--the-ladders-capacity-half"></a>

### GW-SESSIONS-CAPACITY

Four per-rail checks and four per-cell checks after the slot count ([model-routing.md §The ladder](../../../docs/agents/model-routing.md#the-ladder--rail--class--tier--cell)'s
capacity facts, moved from the old proxy's two limit endpoints into the admission answer). Every
threshold, hold and anchor is policy data under `rails.<rail>.admission` — none is a code literal —
and each is ⚖ **copied** from the old proxy, deleted since (homelab#4822), so this is the one copy. The Go rail's vendor facts — prices,
peak rows and hours, per-model monthly limits, window shares — are not policy: they are the
[Go catalog](../glossary.md#go-catalog)'s snapshot ([GW-CATALOG-GO](catalog.md#gw-catalog-go),
operator ruling 5, 2026-10-17). The per-cell checks walk the tier's ordered list: a model a check
holds is skipped for the next one, and only when every model is held does the rail defer, with the
hold that lifts first. A rail with no `admission` key has no
capacity check. A blocked rail is skipped like a full one; it frees when the **last** of its
blocks lifts. When every rail of the walk is blocked or full, the defer carries the reason and the `retry_after_s` of the rail that frees first.

- **Window utilization** (`anthropic`): the last-seen `anthropic-ratelimit-unified-<w>-utilization`
  of each window at/over `utilization_thresholds.<w>` blocks the rail until that window's
  `-reset` (`rail-window`, `retry_after_s` = that reset). ⚖ The deployed policy sets 5h and 7d to **0.99** (operator ruling: defer at 99 % of a
  window); the worlds keep the old proxy's 5h **0.80** (`ANTHROPIC_UTIL_THRESHOLD`'s code default,
  `openrouter-proxy.py`) and 7d **0.95** (`ANTHROPIC_UTIL_THRESHOLD_7D`) as fixture values. A reading
  whose reset has passed is no reading (the old proxy's "dead data" rule); a reading older than
  `reading_stale_s` (**900 s**) is no reading either — an unavailable reading admits, never blocks.
  ⚖ The 900 s bound has **no** old-proxy precedent (it sees every subscription ride; this gateway
  sees only its own, so its reading ages out) — a guess the operator may tune.
- **Scope utilization** (`anthropic`, per cell): ⚖ a model whose latest answer claimed a [usage scope](../glossary.md#usage-scope) — the stored claim and the scope's stored reading, [GW-METRICS §The usage scopes are read](metrics.md#the-usage-scopes-are-read) — is held while that scope's reading says `at_limit`, or its utilization is at/over `utilization_thresholds.7d`; the stored claim is the one GW-METRICS keeps, so a later answer of the model that claims nothing leaves it standing. The threshold is the rail's weekly threshold applied to the scope, which is a weekly line of the same subscription (the alternative, a threshold of its own, waits for a week of readings to say the scope needs one). ⚖ With no `utilization_thresholds.7d` above 0 in the rail's `admission` the utilization leg is off and `at_limit` alone holds the model (the alternative, no scope check without a threshold, lets the vendor's own word pass unread). The model is held until the scope's reset: the walk skips it for the tier's next model, and when every model of the list is held by its scope the rail defers `rail-window`, with `retry_after_s` = the reset of the hold that lifts first; where the list's models are held by different checks — one by its scope, one by a cooldown — the defer carries the reason and the reset of the hold that lifts first, as this section's first paragraph has it. ⚖ The reason is `rail-window`, not a reason of its own and not `cell-cooled`: the hold is a window's utilization at its threshold; a new reason is a word every caller of `POST /sessions` would have to learn; and a cooldown is cleared by a 2xx on its cell, which a session of the held model admitted earlier still earns. A model with no stored claim is gated by no scope. A scope reading whose reset has passed is no reading. ⚖ `reading_stale_s` does not age a scope reading out: a scope's utilization only rises until its reset, so an old reading at its threshold is still true (the alternative, the windows' 900 s, re-admits a capped model after every quiet quarter of an hour, for the vendor to refuse). The windows' own block is unchanged and is checked first: it blocks the rail, whatever the scopes say.
- **Cell [cooldown](../glossary.md#cooldown)** (every rail): an upstream 429 cools the **cell** — (rail, the session's policy
  model, provider) — until its reset, read from the wire: `retry-after` (delta seconds) first, then
  `x-ratelimit-reset` (OpenRouter sends the reset as epoch **milliseconds** and no `retry-after`),
  else the rail's `latch_429_hold_s`, else the policy's `defer_retry_s`. Admission skips a cooled
  cell (`cell-cooled`, `retry_after_s` = its reset); any 2xx on that cell clears it early — the old
  router's transport belt, which a 2xx also clears
  ([model-routing.md §The strike ladder](../../../docs/agents/model-routing.md#the-strike-ladder)).
  ⚖ The cell is (rail, model, provider): on the openrouter rail a 429 answered to a PINNED attempt
  cools that provider's cell only ([§The provider axis](#the-provider-axis-openrouter); the model
  admits while another eligible provider remains), an unpinned 429 cools the model's own cell
  (provider `''`) — the only cell on the rails that pin none. The evidence that a 429
  is a MODEL's fact, not the rail's: the 2026-10-17 free-model experiment
  (`docs/spikes/gateway-free-models-2026-10-17/cells.tsv`, 549 upstream responses) saw 115
  OpenRouter 429s across three models, each the model's own limit (`limit_source`
  `upstream_provider_shared_pool` 105, `openrouter_shared_capacity` 3,
  `openrouter_free_tier_per_minute` 7), while two other models on the same key served 200s
  throughout; an experiment rail latch on one model's 429 deferred a different model.
- **429 [latch](../glossary.md#latch)** (a rail declaring `latch_scope: account` — `opencode` deployed, `anthropic` in the
  worlds; the deployed `anthropic` declares `model`, so its 429 only cools the cell): the ACCOUNT-scope signal. ⚖ Scope is a property the policy
  declares, never inferred from a count: a rail whose policy sets `latch_429_hold_s` with
  `latch_scope: account` (the default) is one subscription account whose limits are account
  windows (the subscription's 5h/7d), so a 429 there latches the whole rail as well as cooling its
  cell, for the same reset (a reset-less 429 → the hold); a latched rail defers `rail-latched` with `retry_after_s` = the latch's reset — the rail checks run before the cell walk, so the latch names the defer, not the cooled cell; any 2xx on the rail clears it early.
  ⚖ hold **900 s** = `ANTHROPIC_429_HOLD_S` (`openrouter-proxy.py`). The deployed `anthropic` rail
  declares `latch_scope: model` (operator ruling): the subscription meters Fable against a weekly
  limit of its own, and a Fable 429 under account scope latched every model on the rail until that
  limit's reset; the account 5h/7d windows are guarded by the window-utilization block above.
  `opencode` declares
  `latch_scope: account` too (since 2026-11-01): the vendor meters every paid Go model against **one**
  shared account allowance — the published per-model limits only WEIGHT a request's cost against
  that pool (OpenCode support's statement in anomalyco/opencode#54875; the docs still say per model,
  anomalyco/opencode#60311) — so a Go 429 latches the rail for its `retry-after` (the vendor names
  the block's reset: ~2 h on 2026-11-01), else the rail's `latch_429_hold_s` (**900 s** =
  `GO_CAPACITY_HOLD_S`). The spike's ruling 3 (per model, [§F2](../../../docs/spikes/opencode-go-catalog.md))
  is superseded by the wire: on 2026-11-01 three Go cells 429'd within eight minutes against one
  reset, two of them admitted fresh after the first — the per-model scope re-admitted the rail
  twice into the same exhausted block. `openrouter` declares none: its 429s
  are per model (the experiment above). A count rule ("≥ 2 models 429'd") would have latched it
  wrongly: two models' independent provider-pool 429s overlapped there while two others served.
- **Credential rejected** (every rail): an upstream 401, or a 403 whose error names a credential
  reason ([GW-CRED-BOUNDARY](anthropic-messages.md#gw-cred-boundary)), marks THAT credential —
  the rail plus a sha256 fingerprint of the value, never the value — rejected. Admission resolves
  the stack's credential as before and skips the rail when that credential is rejected; any 2xx on
  it clears it, and a changed value is a different fingerprint, so a rotation clears it by
  construction. A rejected credential **recovers without traffic**. A mark that only data-plane
  traffic could clear is a self-latch, because admission stops sending traffic once it is set. That
  happened live on 2026-10-17: an edge's 403 latched the Go rail until a pod restart.
  ⚖ A rail whose policy declares **`credential_probe`** (`{method, path, body?, backoff_s:
  [first, cap]}`, relative to the rail's upstream base) is re-verified by the gateway itself. A
  background loop re-resolves the credential through the stack that saw it (a changed value clears
  the mark) and sends the probe with it, on a doubling backoff. Only a 2xx clears the mark. A
  credential verdict doubles the backoff. Anything else (5xx, unreachable, an edge refusal) is no
  verdict and is retried at the same backoff.
  - opencode probes with `POST /v1/chat/completions`, one token on the rail's model. Its
    `/v1/models` answers 200 to no key at all, and a bogus model fails before the key is checked
    (both probed live), so neither proves the key.
  - openrouter probes with `GET /v1/key`, which costs nothing.
  - ⚖ A rail with **no probe** (anthropic: no free authenticated call on the subscription) is
    re-admitted **half-open** after `credential_hold_s` (**900 s**): the next ride is the probe, and
    a fresh rejection doubles the hold.
  A walk blocked only by rejected credentials defers `credential-rejected` with `retry_after_s` =
  the earliest re-verification. The [capacity marks](../glossary.md#capacity-mark) — the cooldowns, the latch, the rejections and the
  backoff a repeat doubles from — live in the store, are read there by every replica and survive a pod roll
  ([§Shared across replicas](#shared-across-replicas), [§Kept across a restart](#kept-across-a-restart)). A policy refusal or an edge
  refusal ([GW-CRED-BOUNDARY](anthropic-messages.md#gw-cred-boundary)) rejects nothing.
- **Go window draw** (`opencode`, per cell): each `window_draw.windows.<w>` (`5h` / `7d` / `30d`)
  sums the **model's** metered (2xx) requests inside the window open at `now`, priced from the
  four token classes at the Go catalog's **list** rates — uncached input and output at `in`/`out`,
  each cache class at its own rate (a `null` rate draws nothing); the model's peak row inside a
  peak hour by the REQUEST's timestamp; else the cost tier the request's prompt (uncached + cache
  read + cache write tokens) exceeds — gometer's `window_draw()` semantics. A window at/over
  `threshold × monthly limit × share` holds that model until the window resets (`rail-window` too, `retry_after_s` = that reset), where the monthly
  limit is the model's own under `rails.opencode.plan` and the share is the page's (5h 20 % ·
  weekly 50 % · monthly 100 % today). ⚖ The rules stay copied from `gometer.py`: the anchors
  (`_GO_WINDOW_DEFAULTS`: 5h `chain` · 7d `weekly` Mon 00:00 · 30d `monthly` 13th 11:30 —
  self-measured, no vendor source) and `OPENCODE_UTIL_THRESHOLD`'s 0.80. The `chain` window opens
  at the model's first request after its previous one expired (`router.go_usage_chain_open`).
  Prices apply at READ time from the ledger (`requests` × `sessions.model`), so a catalog refresh
  re-prices the open windows. A model whose monthly limit is `unlimited` draws against no window.
  ⚠ Since the allowance is ONE pool (the latch bullet above), this per-model draw is a lower bound of
  that pool, not the pool: the account reading is [§Go account headroom](#go-account-headroom).
- **Go account headroom** (`opencode`): the vendor's account reading gates the whole Go rail before
  any Go model is walked — [§Go account headroom](#go-account-headroom).
- **Not in the catalog** (`opencode`, per cell): a Go model the catalog's config snapshot does not
  list, or that has no monthly-limit row under the policy's plan (or no snapshot exists yet), is
  refused — `not-in-catalog`, `retry_after_s` = the next scheduled catalog refresh (the latest recorded
  refresh attempt + the interval; `defer_retry_s` when none is scheduled or the scheduled one is already due ⚖ —
  the alternative, `now + 1`, asks a restarted gateway's callers back every second) — never priced at
  a fallback (operator ruling 4). This is the 2026-10-14 retirement (the spike's §F3) turned from
  silent into a typed defer.

**World: [policy-default](../worlds/README.md#policy-worlds)** (`gateway/specs/worlds/policy-default.json`) — the worker walks `opencode`, then `openrouter`, on the standard tier; the reviewer `anthropic`, then `opencode`, on the heavy tier; the researcher `openrouter`, then `anthropic`, on the heavy tier; the prober `anthropic` alone, on the light tier. The anthropic heavy tier is the list `claude/sonnet`, then `claude/opus`. In the `openrouter-endpoints` world the providers eligible for `deepseek/deepseek-v4.1-flash` under the worker's harness are five: `deepinfra`, `atlas-cloud`, `morph`, `inference-net`, `baidu`.

**Worlds** (the `world` column): `policy-default` with the fake upstream's behaviour after the `·`
([worlds/README.md §Upstream behaviours](../worlds/README.md#upstream-behaviours-fake-upstreams)); the [Go account headroom](#go-account-headroom) rows and [§The Go account reading across replicas](#the-go-account-reading-across-replicas) name [policy-go](../worlds/README.md#policy-worlds) instead; in [§Not in the catalog](#not-in-the-catalog) the half after the `·` is the Go catalog fake's behaviour ([worlds/README.md §The Go catalog's fakes](../worlds/README.md#the-go-catalogs-fakes)); `T0` = Fri 2027-01-15 08:00:00Z, the clock every
row starts at (a Go peak hour); every `then` / `roll` cell is seconds that pass before the ask (`—` = none pass).

#### The subscription's windows

The reviewer's body with `rail: anthropic`. Legend: `reading` = the last anthropic answer's
`5h / 7d` utilization, its resets at T0 + 3600 / T0 + 259200.

| description | world | reading | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|
| the 5h window at its threshold defers the subscription until its reset | policy-default · upstream-ok-usage | 0.80 / 0.10 | defer | — | rail-window | 3600 |
| the 5h window under its threshold admits | policy-default · upstream-ok-usage | 0.79 / 0.10 | dispatch | anthropic | — | — |
| the 7d window under its own threshold admits | policy-default · upstream-ok-usage | 0.10 / 0.94 | dispatch | anthropic | — | — |
| the 7d window at its threshold defers until the 7d reset | policy-default · upstream-ok-usage | 0.10 / 0.95 | defer | — | rail-window | 259200 |
| both windows over: the later reset names the wait | policy-default · upstream-ok-usage | 0.90 / 0.97 | defer | — | rail-window | 259200 |

#### A reading that is no reading

The reviewer's body. Legend: `reading` as above, `(reset T0 − 1)` = that window's reset already passed
when it was read; `then` = seconds that pass with no further anthropic answer (`—` = none); `rail` =
the body's rail, `(policy)` = the policy walk (the reviewer's rails: anthropic, then opencode).

| description | world | reading | then | rail | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|
| a window whose reset has passed is no reading | policy-default · upstream-ok-usage | 0.90 (reset T0 − 1) / 0.10 | — | anthropic | dispatch | anthropic | — | — |
| a reading older than reading_stale_s is no reading ⚖ | policy-default · upstream-ok-usage | 0.90 / 0.10 | +901 s | anthropic | dispatch | anthropic | — | — |
| a reading just inside reading_stale_s still defers | policy-default · upstream-ok-usage | 0.90 / 0.10 | +900 s | anthropic | defer | — | rail-window | 2700 |
| the walk continues past a blocked subscription | policy-default · upstream-ok-usage | 0.90 / 0.10 | — | (policy) | dispatch | opencode | — | — |

#### A usage scope holds its model

The reviewer's body with `rail: anthropic`; its heavy list is `claude/sonnet`, then `claude/opus`, and the world's 7d threshold is 0.95. Legend: `arrange` = the reviewer rides before the ask, in order, each as `<model>: <what the usage-scopes header of its answer said>` — `claims a at 0.95` = `claimed` names scope `a` with that utilization, `at_limit` false, its reset at T0 + 3600 unless the cell gives another; `, at_limit` = with `at_limit` true; `lists a at 0.99` = scope `a` under `others` with that utilization, `at_limit` false, reset T0 + 3600, and nothing claimed; a ride on `claude/opus` is the reviewer's with `prefer: strongest`, which in this world takes the list's last model; every answer's `5h / 7d` reading is 0.10 / 0.10; `then` = seconds that pass before the ask (`—` = none pass); `model?` = the dispatch answer's `model`. The usage-scopes header a row arranges is the one the worlds page gives `upstream-ok-usage` ([GW-METRICS](metrics.md#the-usage-scopes-are-read); `FakeUpstream.scopes_header`).

| description | world | arrange | then | decision? | rail? | model? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|
| a scope at the weekly threshold holds its model: the walk takes the next ⚖ | policy-default · upstream-ok-usage | sonnet: claims a at 0.95 | — | dispatch | anthropic | claude/opus | — | — |
| under the threshold the model is walked | policy-default · upstream-ok-usage | sonnet: claims a at 0.94 | — | dispatch | anthropic | claude/sonnet | — | — |
| at_limit holds the model whatever the utilization ⚖ | policy-default · upstream-ok-usage | sonnet: claims a at 0.50, at_limit | — | dispatch | anthropic | claude/opus | — | — |
| every model held: the hold that lifts first names the defer ⚖ | policy-default · upstream-ok-usage | sonnet: claims a at 0.95 (reset T0 + 7200); opus: claims b at 0.97 | — | defer | — | — | rail-window | 3600 |
| a scope reading does not age out ⚖ | policy-default · upstream-ok-usage | sonnet: claims a at 0.95 | +901 s | dispatch | anthropic | claude/opus | — | — |
| the hold lifts at the scope's reset | policy-default · upstream-ok-usage | sonnet: claims a at 0.95 | +3600 s | dispatch | anthropic | claude/sonnet | — | — |
| a model that claimed no scope is gated by none | policy-default · upstream-ok-usage | sonnet: lists a at 0.99 | — | dispatch | anthropic | claude/sonnet | — | — |
| another model's answer moves the scope's reading | policy-default · upstream-ok-usage | sonnet: claims a at 0.50; opus: lists a at 0.96 | — | dispatch | anthropic | claude/opus | — | — |
| a later answer that claims nothing leaves the claim standing ⚖ | policy-default · upstream-ok-usage | sonnet: claims a at 0.50; sonnet: lists a at 0.96 | — | dispatch | anthropic | claude/opus | — | — |

#### The subscription's 429 latch

The reviewer's body with `rail: anthropic`. Legend: `arrange` = the rides before the ask and what the
fake answered them (`upstream-429` sends `retry-after: 30`; `no retry-after` = `upstream-429-no-header`;
`the same session → 200` = that session's next request answered 200); `then` = seconds that pass (`—` = none).

| description | world | arrange | then | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|
| an anthropic 429 latches the subscription for its retry-after | policy-default · upstream-429 | reviewer ride on anthropic → 429 | — | defer | — | rail-latched | 30 |
| a 429 without retry-after latches for the policy hold | policy-default · upstream-429-no-header | reviewer ride on anthropic → 429, no retry-after | — | defer | — | rail-latched | 900 |
| the latch lifts at its expiry | policy-default · upstream-429 | reviewer ride on anthropic → 429 | +30 s | dispatch | anthropic | — | — |
| any 2xx on the rail clears the latch | policy-default · upstream-429 | reviewer ride on anthropic → 429, the same session → 200 | — | dispatch | anthropic | — | — |

#### The Go rail's 429 latch, and a rail that declares none

The worker's body. Legend: `arrange` as above (`openrouter at its 20` = the rail at its cap, which frees after the policy's `defer_retry_s`, 60 s);
`rail` / `tier` = the body's, `(policy)` = the policy walk (the worker's rails: opencode, then openrouter).

| description | world | arrange | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|
| a Go 429 latches the rail for its retry-after | policy-default · upstream-429 | worker ride on opencode → 429 | opencode | (policy) | defer | — | rail-latched | 30 |
| a Go 429 without retry-after latches for the rail's hold | policy-default · upstream-429-no-header | worker ride on opencode → 429, no retry-after | opencode | (policy) | defer | — | rail-latched | 900 |
| one Go model's 429 blocks every Go model: one shared allowance ⚖ | policy-default · upstream-429 | worker ride on opencode → 429 | opencode | heavy | defer | — | rail-latched | 30 |
| a latched Go rail is skipped, the walk continues | policy-default · upstream-429 | worker ride on opencode → 429 | (policy) | (policy) | dispatch | openrouter | — | — |
| a rail whose policy declares no latch is not latched: its other model admits ⚖ | policy-default · upstream-429 | worker ride on openrouter → 429 | openrouter | heavy | dispatch | openrouter | — | — |
| every rail blocked: the rail that frees first names the defer ⚖ | policy-default · upstream-429 | worker ride on opencode → 429; openrouter at its 20 | (policy) | (policy) | defer | — | rail-latched | 30 |

#### The cell cooldown

Legend: `arrange` = the rides before the ask and what the fake answered them (`→ 429, reset T0 + 42 s` =
`upstream-429-reset`, OpenRouter's shape: `x-ratelimit-reset` in epoch milliseconds, no `retry-after`;
`the same, plus retry-after: 30` = both headers; `no header` = `upstream-429-no-header`; `the same
session → 200` = that session's next request answered 200; `(the heavy cell)` = the researcher's
heavy tier on openrouter); `then` = seconds that pass (`—` = none); `role` / `rail` / `tier` = the body's.
A worker on openrouter rides the standard tier's `deepseek/deepseek-v4-flash`; its heavy tier is
`deepseek/deepseek-v4.1-flash`.

| description | world | arrange | then | role | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|
| a 429 cools its cell until x-ratelimit-reset (epoch ms) | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | — | worker | openrouter | (policy) | defer | — | cell-cooled | 42 |
| retry-after outranks x-ratelimit-reset | policy-default · upstream-429-reset | the same, plus retry-after: 30 | — | worker | openrouter | (policy) | defer | — | cell-cooled | 30 |
| a 429 that names no reset cools for defer_retry_s ⚖ | policy-default · upstream-429-no-header | worker ride on openrouter → 429, no header | — | worker | openrouter | (policy) | defer | — | cell-cooled | 60 |
| another model on the rail is not cooled | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | — | worker | openrouter | heavy | dispatch | openrouter | — | — |
| the cell admits again at its reset | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | +42 s | worker | openrouter | (policy) | dispatch | openrouter | — | — |
| a 2xx on the cell clears it | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s, the same session → 200 | — | worker | openrouter | (policy) | dispatch | openrouter | — | — |
| a cooled cell is skipped, the walk continues | policy-default · upstream-429-reset | researcher ride on openrouter → 429, reset T0 + 42 s (the heavy cell) | — | researcher | (policy) | (policy) | dispatch | anthropic | — | — |
| a subscription 429 latches the rail and cools the cell: the latch names the defer ⚖ | policy-default · upstream-429 | reviewer ride on anthropic → 429 (retry-after: 30) | — | reviewer | anthropic | (policy) | defer | — | rail-latched | 30 |

#### A rejected credential

Legend: `arrange` = one ride answered an upstream 401 (`upstream-401`, or the Go vendor's
`upstream-401-key-expired`) or OpenRouter's harness-gate 403 (`upstream-403-refused`), with what the
Secret source then holds (`oracle's key differs` = the oracle stack's OpenRouter Secret holds its own
value; `the Secret then holds a new key` = the platform key is rotated); `then` = seconds that pass (`—` = none;
`+301 s (the ref cache)` = past [GW-CRED-RESOLVE](#gw-cred-resolve)'s 300 s positive TTL);
`stack` / `role` / `rail` = the body's.

| description | world | arrange | then | stack | role | rail | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|
| a rejected credential is skipped, the walk continues | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | — | platform | worker | (policy) | dispatch | openrouter | — | — |
| every allowed rail's credential rejected defers credential-rejected ⚖ | policy-default · upstream-401 | prober ride on anthropic → upstream-401 | — | platform | prober | (policy) | defer | — | credential-rejected | 900 |
| a rejection is per credential: another stack's key still admits | policy-default · upstream-401 | platform worker ride on openrouter → upstream-401 (oracle's key differs) | — | oracle | worker | openrouter | dispatch | openrouter | — | — |
| a new credential value clears it | policy-default · upstream-401 | platform worker ride on openrouter → upstream-401; the Secret then holds a new key | +301 s (the ref cache) | platform | worker | openrouter | dispatch | openrouter | — | — |
| a 2xx on the credential clears it | policy-default · upstream-401 | platform worker ride on openrouter → upstream-401, the same session → 200 | — | platform | worker | openrouter | dispatch | openrouter | — | — |
| a policy refusal does not reject the credential | policy-default · upstream-403-refused | worker ride on openrouter → upstream-403-refused | — | platform | worker | openrouter | dispatch | openrouter | — | — |

#### Recovery without traffic

The probe pass is the app's background loop. `policy-default`'s opencode probe is `POST
/v1/chat/completions` (1 token, backoff `[60, 3600]`); anthropic declares none (hold 900 s). Legend:
`arrange` as above (`upstream-403-edge` = the upstream answers 403 `text/plain` `error code: 1010`, an edge's refusal that names no credential reason); `then` = seconds that pass before the probe pass (`—` = none); `probe_answers` = what the
upstream answers the probe (`—` = no pass runs); `probes_sent?` = the probes the pass sent (`—` = no pass ran).

| description | world | arrange | then | role | rail | probe_answers | probes_sent? | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a probe's 2xx clears a rejected credential without traffic | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +60 s | worker | opencode | upstream-ok | 1 | dispatch | opencode | — | — |
| a probe rejected again doubles the backoff | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +60 s | worker | opencode | upstream-401-key-expired | 1 | defer | — | credential-rejected | 120 |
| a probe with no verdict keeps the backoff ⚖ | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +60 s | worker | opencode | upstream-500 | 1 | defer | — | credential-rejected | 60 |
| a probe is not sent before it is due | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +30 s | worker | opencode | upstream-ok | 0 | defer | — | credential-rejected | 30 |
| a rail with no probe is re-admitted half-open after its hold ⚖ | policy-default · upstream-401 | prober ride on anthropic → upstream-401 | +900 s | prober | (policy) | upstream-ok | 0 | dispatch | anthropic | — | — |
| a repeat rejection after half-open doubles the hold | policy-default · upstream-401 | prober ride on anthropic → upstream-401; +900 s; prober ride on anthropic → upstream-401 again | — | prober | (policy) | — | — | defer | — | credential-rejected | 1800 |
| an edge refusal marks nothing: the rail keeps admitting | policy-default · upstream-403-edge | worker ride on opencode → upstream-403-edge | — | worker | opencode | upstream-ok | 0 | dispatch | opencode | — | — |

#### The Go window draw

The Go rows ride the world's Go catalog (`catalog-ok` + `docs-ok`, plan `go` —
[worlds/README.md §The Go catalog's fakes](../worlds/README.md#the-go-catalogs-fakes)). A worker
ride on opencode rides `opencode-go/deepseek-v4.1-flash`: base in 0.15 / out 0.60 / cache_read
0.003 / cache_write `null`, peak 0.30 / 1.20 / 0.006 / `null`, $80 a month → windows $16 / $40 /
$80, thresholds $12.80 / $32 / $64. A reviewer ride (or a worker's `tier: heavy`) rides
`opencode-go/claude-haiku-5-5`: base 0.10 / 0.50 / 0.01 / 0.125, above 100000 prompt tokens
0.50 / 2.50 / 0.05 / 0.625, no peak row, $15 a month → 5h threshold $2.40. Legend: `ride` = the
arranged ride's role and the usage its answer carried (`in` / `out` / `cache_read` / `cache_write`,
`M` = 10⁶, `K` = 10³); `at` = when it rode (`T0` = a peak hour, `T0 + 2 h` = off-peak); `then` =
seconds that pass before the ask (`—` = none); `rail` / `tier` = the body's, a worker's (the asking role in every
row, whichever role the arranged ride had). The draws: 30M in + 3.2M out at
peak = $12.84 (≥ $12.80), 3.1M out = $12.72, off-peak = $6.42; 1000M cache_read = $6.00 (not the
input rate's $300); 1000M cache_write = $0; haiku 4M in + 0.2M out = $2.50 at the tier row (≥ $2.40;
the base row would be $0.50); 90K in + 1M out = $0.509 at the base row (the tier row would be $2.545).

| description | world | ride | at | then | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|
| a 5h draw over threshold defers the Go model until its window resets | policy-default · upstream-ok-usage | worker in 30M, out 3.2M | T0 | — | opencode | (policy) | defer | — | rail-window | 18000 |
| a 5h draw under threshold admits | policy-default · upstream-ok-usage | worker in 30M, out 3.1M | T0 | — | opencode | (policy) | dispatch | opencode | — | — |
| an off-peak request draws at the base rate | policy-default · upstream-ok-usage | worker in 30M, out 3.2M | T0 + 2 h | — | opencode | (policy) | dispatch | opencode | — | — |
| cache reads draw at their own rate, not the input rate | policy-default · upstream-ok-usage | worker cache_read 1000M | T0 | — | opencode | (policy) | dispatch | opencode | — | — |
| a cache class with no rate draws nothing ⚖ | policy-default · upstream-ok-usage | worker cache_write 1000M | T0 | — | opencode | (policy) | dispatch | opencode | — | — |
| a prompt past the context tier draws at the tier's rate ⚖ | policy-default · upstream-ok-usage | reviewer in 4M, out 0.2M | T0 | — | opencode | heavy | defer | — | rail-window | 18000 |
| a prompt within the context tier draws at the base row ⚖ | policy-default · upstream-ok-usage | reviewer in 90K, out 1M | T0 | — | opencode | heavy | dispatch | opencode | — | — |

#### The Go windows

Legend as above. The draws: 10M in + 1M out = $4.20 (under v4.1-flash's $12.80; haiku's $2.40 would
hold it); 110M in = $33 (≥ the 7d $32, under the 30d $64), the 7d window resetting Mon 2027-01-18
00:00Z = T0 + 230400; 220M in = $66 (≥ the 30d $64), the 30d window resetting 2027-02-13 11:30Z =
T0 + 2518200.

| description | world | ride | at | then | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|
| each model's windows are its own monthly limit's shares | policy-default · upstream-ok-usage | worker in 10M, out 1M | T0 | — | opencode | (policy) | dispatch | opencode | — | — |
| a full window on one Go model never blocks another | policy-default · upstream-ok-usage | worker in 30M, out 3.2M | T0 | — | opencode | heavy | dispatch | opencode | — | — |
| the walk continues past a full Go window | policy-default · upstream-ok-usage | worker in 30M, out 3.2M | T0 | — | (policy) | (policy) | dispatch | openrouter | — | — |
| an expired 5h window draws nothing | policy-default · upstream-ok-usage | worker in 30M, out 3.2M | T0 | +18000 s | opencode | (policy) | dispatch | opencode | — | — |
| the 7d window binds once the 5h one has expired | policy-default · upstream-ok-usage | worker in 110M | T0 | +18000 s | opencode | (policy) | defer | — | rail-window | 212400 |
| the 30d window binds once the week has reset | policy-default · upstream-ok-usage | worker in 220M | T0 | +230401 s | opencode | (policy) | defer | — | rail-window | 2287799 |

#### Not in the catalog

The worker's body. Legend: `refresh` = the world's Go catalog refreshed against the fake vendor before the ask
(`catalog-retired` = the catalog, models.dev, without `deepseek-v4.1-flash` — §F3 replayed;
`docs-retired` = the limits answer without `claude-haiku-5-5`'s row; `none (a fresh store)` = the world's seeded Go catalog left out: no
snapshot exists and no refresh has run); `retry_after_s?` = the next scheduled refresh, 21600 s
after the one just run, or `defer_retry_s` (60) when none is scheduled yet (or the scheduled one is already due).

| description | world | refresh | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|
| a Go model the catalog no longer lists defers not-in-catalog ⚖ | policy-default · catalog-retired | catalog-retired | opencode | (policy) | defer | — | not-in-catalog | 21600 |
| a not-in-catalog model is skipped, the walk continues ⚖ | policy-default · catalog-retired | catalog-retired | (policy) | (policy) | dispatch | openrouter | — | — |
| a listed model with no monthly limit under the plan defers not-in-catalog ⚖ | policy-default · docs-retired | docs-retired | opencode | heavy | defer | — | not-in-catalog | 21600 |
| the other Go models still admit ⚖ | policy-default · catalog-retired | catalog-retired | opencode | heavy | dispatch | opencode | — | — |

| description | world | refresh | rail | tier | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|
| no catalog snapshot at all: every Go model is not-in-catalog ⚖ | policy-default | none (a fresh store) | opencode | (policy) | defer | — | not-in-catalog | 60 |

#### Go account headroom

The Go rail's one account allowance (the latch bullet above) is read, not learnt from a ride's first
429. The vendor publishes the reading at `GET /zen/go/v1/usage`, probed 200 with the gateway's own Go
key on 2026-11-01: `{usage: {rolling, weekly, monthly: {status, percent, resetsAt}}}`, account-level
only (no per-model split, no absolute amounts). The gateway polls the URL named by
`OPENCODE_USAGE_URL` (no default: unset = no poll) with its own key, every `poll_interval_s` ⚖ (30 s),
and keeps ONE snapshot as the codex rail does ([GW-CODEX-HEADROOM](openai-responses.md#gw-codex-headroom)):
a strictly newer valid reading replaces it, and the verdicts are the same — `admit`, `quota-unknown`,
`quota-stale`, `quota-limited` — read from `rails.opencode.headroom`. The numbers in parentheses here (30 s, 120 s, 0.95) are the [policy-go](../worlds/README.md#policy-worlds) world's; a deployed policy declares its own in that block. A reading older than `max_age_s`
(120 s ⚖) is stale. A window at or above `ceiling` (0.95 ⚖) limits the account until that window's
reset. A window whose `status` is not `ok` limits it too ⚖ — the vendor's other status spellings are
unverified, and `percent` is taken as a number from 0 to 100 (observed as whole numbers).
`retry_after_s` is what [GW-CODEX-ADMISSION](openai-responses.md#gw-codex-admission) rules for the
codex rail: the latest reset among the windows at or above the ceiling; with no such window — a
non-`ok` status under the ceiling, `quota-unknown`, `quota-stale` — the policy's `defer_retry_s`
(60 s). No reading and a stale reading defer ⚖ (fail closed, where the anthropic window reading
admits): a ride admitted onto an exhausted Go block meets the 429 this reading exists to prevent.

The window profile is the names `rolling`, `weekly`, `monthly`, not spans: the monthly window is
anchored at the subscription, so a span would be a guess. Every reading carries exactly that profile.
The verdict gates the whole Go rail before any Go model is walked, because it is one allowance under
every Go model: no ride admits onto a Go cell against an exhausted block. A reading the gateway refuses
(a window missing, a window outside the profile, a reset already passed) changes nothing: the last
accepted reading stands. A policy without `rails.opencode.headroom` admits the Go rail as it did before
this block existed, on the window draw and the latch alone. An ACCEPTED reading — and only one — sets the two subscription gauges of [GW-METRICS](metrics.md#gw-metrics) for `rail="opencode"`, one series per window, the `window` label being the vendor's name (`rolling`, `weekly`, `monthly` ⚖ — names, not spans, as above): `gateway_subscription_utilization` = `percent / 100`, `gateway_subscription_reset_seconds` = `resetsAt` as unix seconds. A refused reading reaches no gauge; a gateway renders no opencode series of either gauge until a reading is accepted.

The worker's body. Legend: the `world` is [policy-go](../worlds/README.md#policy-worlds) (its
`rails.opencode.headroom`) except the one `policy-default` row; `usage_url` = whether
`OPENCODE_USAGE_URL` names the fake Go usage endpoint (`set`) or nothing (`unset`); `polls` = the
gateway's own polls before the ask and what each made of the answer (`@ T0 − n` = polled n seconds
before T0; `resets T0 + n` = that window resets n seconds after T0; `fresh` = rolling 20 %, weekly
46 %, monthly 36 %, every window `ok`, resetting at T0 + 18000, T0 + 80000 and T0 + 2000000; `others
fresh` keeps those values for the windows a cell does not name; `<window> limited at n %` = that window
answers `status: limited` (not `ok`) at `percent` n, resetting when `fresh` has it reset; `none` = no poll answered); `ask` =
the seconds after T0 the admission is asked; `rail` = the body's, `(policy)` = the policy walk (the
worker's rails: opencode, then openrouter).

| description | world | usage_url | polls | ask | rail | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|
| a fresh Go reading under the ceiling admits the opencode rail | policy-go · upstream-ok | set | fresh @ T0 − 10 → accepted | 0 | opencode | dispatch | opencode | — | — |
| the rolling block at the ceiling defers until its reset ⚖ | policy-go · upstream-ok | set | rolling 95 % resets T0 + 1000, others fresh @ T0 − 10 → accepted | 0 | opencode | defer | — | quota-limited | 1000 |
| two exhausted windows wait for the later reset ⚖ | policy-go · upstream-ok | set | rolling 96 % resets T0 + 1000, weekly 97 % resets T0 + 8000, others fresh @ T0 − 10 → accepted | 0 | opencode | defer | — | quota-limited | 8000 |
| a window whose status is not ok limits ⚖ | policy-go · upstream-ok | set | rolling limited at 20 %, others fresh @ T0 − 10 → accepted | 0 | opencode | defer | — | quota-limited | 60 |
| no reading yet is unknown — fail closed ⚖ | policy-go · upstream-ok | set | none | 0 | opencode | defer | — | quota-unknown | 60 |
| a stale reading is stale ⚖ | policy-go · upstream-ok | set | fresh @ T0 − 10 → accepted | 115 | opencode | defer | — | quota-stale | 60 |
| a missing window refuses the whole report, the last accepted reading stands | policy-go · upstream-ok | set | fresh @ T0 − 20 → accepted; monthly absent @ T0 − 10 → quota-invalid | 0 | opencode | dispatch | opencode | — | — |
| a passed resetsAt refuses the report, the last accepted reading stands | policy-go · upstream-ok | set | fresh @ T0 − 20 → accepted; rolling resets T0 − 15, others fresh @ T0 − 10 → quota-invalid | 0 | opencode | dispatch | opencode | — | — |
| a limited Go rail is skipped, the walk continues | policy-go · upstream-ok | set | rolling 96 % resets T0 + 1000, others fresh @ T0 − 10 → accepted | 0 | (policy) | dispatch | openrouter | — | — |
| no headroom block keeps today's admission ⚖ | policy-default · upstream-ok | set | none | 0 | opencode | dispatch | opencode | — | — |
| a headroom block with no usage URL sends no poll: the Go rail answers quota-unknown ⚖ | policy-go · upstream-ok | unset | none | 0 | opencode | defer | — | quota-unknown | 60 |

The poll's request carries `authorization: Bearer <the Go key>`. The answer's fields beyond `usage` are
never read, stored or logged. Each outcome is logged as one line (`opencode usage poll: <outcome>`) and counted on `gateway_opencode_usage_poll_total{outcome}` ([GW-METRICS](metrics.md#gw-metrics)): the family exists only while the policy carries `rails.opencode.headroom` (a policy without the block renders no series, so the silent-poll alert cannot fire on it) and then every outcome renders from 0 ⚖. A poll's outcome is one of ten ⚖ — the codex poll's eleven ([GW-CODEX-USAGE-POLL](openai-responses.md#gw-codex-usage-poll)) less `credential-transient`, since the Go key is a mounted value with no store that can fail to answer: `accepted`; `credential-unresolved` (the Go key mount is empty — the endpoint is never contacted); `upstream-auth` (a 401 or a 403 ⚖: the vendor refuses the request on the usage path); `upstream-http-error` (any other status that is not 200); `upstream-content-type` (a 200 whose body is not JSON: another content type, `application/json` that does not parse, or a body over the poll's 64 KiB bound ⚖ — counted as the codex poll counts it); `quota-invalid` (a 200 JSON answer the gateway refuses as a reading: not an object, no `usage` object, a window missing or outside the profile — unverified for "outside the profile": no row proves it, expected to be refused as `quota-invalid` — a reset already passed); `quota-out-of-order` (a reading not strictly newer than the snapshot's: a second poll in the same clock instant); `quota-time-invalid` (the snapshot refuses the reading's own time stamp — the poll stamps a reading with the gateway's clock, so no vendor answer produces it; its series stays 0 and is kept so that every answer the snapshot can give has a label ⚖); `upstream-unreachable`; `upstream-timeout`. A failed or refused poll leaves the last accepted reading standing. The poll sends `user-agent: agent-gateway/<version> (go-usage)` — `<version>` is the gateway package's own version, as on the Go catalog's reads ([catalog.md §What a fetch sends](catalog.md#what-a-fetch-sends)) — and no `x-opencode-session` ⚖: the request the vendor answered 200 on 2026-11-25 (the operator's probe on #3764) named the gateway and carried no session header. Legend: one poll at T0 − 10 answers a `fresh` reading that also carries a
dummy account identity; `observable` = what is looked at afterwards; `<version>` in a `value?` cell = the gateway package's own version (`agent_gateway.__version__`), whatever it is in the build under test.

| description | world | observable | value? |
|---|---|---|---|
| the poll carries the Go key | policy-go · upstream-ok | poll authorization | Bearer <the Go key> |
| no identity reaches a log | policy-go · upstream-ok | identity in log lines | none |
| the poll names the gateway ⚖ | policy-go · upstream-ok | poll user-agent | agent-gateway/<version> (go-usage) |
| the poll carries no session header ⚖ | policy-go · upstream-ok | poll x-opencode-session | absent |

An accepted reading renders the gauges. Legend: `usage_url`, `polls` as in the table above (`fresh` = rolling 20 %, weekly 46 %, monthly 36 %, resetting at T0 + 18000, T0 + 80000 and T0 + 2000000); `utilization?` / `reset_seconds?` = the `rolling` / `weekly` / `monthly` series of each gauge on `rail="opencode"`, read at T0 (`absent` = no series).

| description | world | usage_url | polls | utilization? | reset_seconds? |
|---|---|---|---|---|---|
| an accepted reading renders both gauges per window | policy-go · upstream-ok | set | fresh @ T0 − 10 → accepted | 0.2 / 0.46 / 0.36 | T0 + 18000 / T0 + 80000 / T0 + 2000000 |
| a refused reading leaves the gauges unchanged ⚖ | policy-go · upstream-ok | set | fresh @ T0 − 20 → accepted; rolling 50 % resets T0 − 15, others fresh @ T0 − 10 → quota-invalid | 0.2 / 0.46 / 0.36 | T0 + 18000 / T0 + 80000 / T0 + 2000000 |
| no accepted reading, no opencode series | policy-go · upstream-ok | set | none | absent | absent |
| no headroom block, no opencode series ⚖ | policy-default · upstream-ok | set | none | absent | absent |

A failed poll is counted. Legend: `last_reading` = the snapshot before the poll (`accepted` = one accepted `fresh` reading 5 s earlier; `none`); `answer` = what the fake usage endpoint answers the poll (`/`-separated variants are each offered; `(the key) …` = the endpoint is never contacted: the poll stops at the Go key, the gateway's own mount, `OPENCODE_GO_API_KEY`, which is empty in this row — as §The Go key's `env unset`); `outcome?` = the poll's counted outcome per variant; `verdict?` = the Go rail's headroom verdict after.

| description | world | last_reading | answer | outcome? | verdict? |
|---|---|---|---|---|---|
| an upstream 401 or 403 is counted and changes nothing ⚖ | policy-go · upstream-ok | accepted | 401 / 403 | upstream-auth | admit |
| a 429 or a 500 is an http error, nothing accepted | policy-go · upstream-ok | none | 429 / 500 | upstream-http-error | quota-unknown |
| an unreachable endpoint and a timeout are told apart | policy-go · upstream-ok | none | connect error / read timeout | upstream-unreachable / upstream-timeout | quota-unknown |
| a body that is not JSON is refused ⚖ | policy-go · upstream-ok | none | 200 text/html / 200 application/json that is not JSON / 200 application/json of 70 KiB (bound 64 KiB) | upstream-content-type | quota-unknown |
| a JSON answer that is no reading is refused as a reading, not as a content type ⚖ | policy-go · upstream-ok | none | 200 application/json `[]` / 200 application/json `{"usage": []}` | quota-invalid | quota-unknown |
| an empty Go key mount is counted, the endpoint never contacted ⚖ | policy-go · upstream-ok | none | (the key) the Go key mount is empty | credential-unresolved | quota-unknown |

The poll counter. Legend: `policies` = the world(s) `GET /metrics` is read under; `usage_url`, `polls` as above (`unset` = `OPENCODE_USAGE_URL` is not set, so no poll ever runs; `—` = none); `series?` = the `gateway_opencode_usage_poll_total` series rendered and their values; `the 10 outcomes` = `accepted`, `credential-unresolved`, `upstream-auth`, `upstream-http-error`, `upstream-content-type`, `quota-invalid`, `quota-out-of-order`, `quota-time-invalid`, `upstream-unreachable`, `upstream-timeout`; `the other eight` = those ten less the two the cell names.

| description | policies | usage_url | polls | series? |
|---|---|---|---|---|
| a policy without the headroom block renders no poll family; one with it renders every outcome from 0 ⚖ | policy-default / policy-go | set | — | none / the 10 outcomes, each 0 |
| the headroom block without a usage URL still renders every outcome from 0: the poll is dark, the family is not ⚖ | policy-go | unset | — | the 10 outcomes, each 0 |
| each poll adds one to its outcome | policy-go | set | fresh @ T0 − 20 → accepted; monthly absent @ T0 − 10 → quota-invalid | accepted 1 · quota-invalid 1 · the other eight 0 |
| a second reading in the same instant is counted out of order ⚖ | policy-go | set | fresh @ T0 − 10 → accepted; rolling 50 %, others fresh @ T0 − 10 → quota-out-of-order | accepted 1 · quota-out-of-order 1 · the other eight 0 |

#### Shared across replicas

The capacity state lives in the store and nowhere else, and every admission reads it there (Goal
homelab#4465 pin 3): one row of `capacity_marks` per [capacity mark](../glossary.md#capacity-mark) —
`cooled` (the cell `rail|model|provider`, until its reset), `latched` (the rail, until its reset),
`rejected` (`rail|<credential fingerprint>` with the mark's stack, `at`, `backoff` and `until` = its
next re-verification) and `hold` (the backoff a credential's next rejection doubles from; it has no
expiry, so `until` is empty) — never a credential value; and one row of `utilization_readings` per
(rail, window) of the subscription's last-seen utilization (a reading never replaces one seen later).
A mark set, cleared or re-scheduled by one gateway process is therefore what every process on the
same store answers by: a 2xx on any replica clears what any replica set, a repeat rejection on one
doubles the hold another wrote, and the re-probe pass of one clears a rejection for all. No copy in a
process can answer an admission. ⚖ The cost is store reads on the admission walk and one write per
upstream 2xx (the delete that clears whatever is set, one statement whether or not anything is) —
about a millisecond each against a ride's seconds (the alternative, a per-process cache invalidated
by notification, is a second consistency system for a table of a few rows).

**Replica A** and **replica B** are two gateways, each with its own store client on ONE Postgres
database ([GW-STORE](health.md#gw-store)), sharing the world's fakes, policy and clock. Legend:
`on_a` = the ride(s) through A at T0, as in the tables above (`5h 0.90 / 7d 0.10` = the anthropic
answer's utilization headers, resetting at T0 + 3600 / T0 + 259200); `elapsed` = the seconds that
pass next; `on_b` = what B does then (`—` = nothing; `the same session → 200` = the session A
admitted sends its next request to B, answered 200; `the re-probe pass, the upstream answering
upstream-ok` = B's re-probe pass of the due credentials; a ride = a new session's ride through B, of
another task); `asked_on` = the replica the admission is asked of; `role` / `rail` = the body's
(`(policy)` = the policy walk).

| description | world | on_a | elapsed | on_b | asked_on | role | rail | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a cell cooled through replica A defers the same ask on replica B | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | +10 s | — | B | worker | openrouter | defer | — | cell-cooled | 32 |
| a 429 latch set through A latches the subscription on B | policy-default · upstream-429 | reviewer ride on anthropic → 429 (retry-after: 30) | +10 s | — | B | reviewer | anthropic | defer | — | rail-latched | 20 |
| a credential rejected through A is rejected on B, with its backoff | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +10 s | — | B | worker | opencode | defer | — | credential-rejected | 50 |
| a mark cleared through B is gone for A, which set it | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | +10 s | the same session → 200 | A | worker | openrouter | dispatch | openrouter | — | — |
| a re-probe on B clears the rejection for A | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +60 s | the re-probe pass, the upstream answering upstream-ok | A | worker | opencode | dispatch | opencode | — | — |
| a repeat rejection on B doubles the hold A set | policy-default · upstream-401 | prober ride on anthropic → upstream-401 | +900 s | prober ride on anthropic → upstream-401 | A | prober | (policy) | defer | — | credential-rejected | 1800 |
| a subscription reading over its threshold seen through A defers B | policy-default · upstream-ok-usage | reviewer ride on anthropic → 5h 0.90 / 7d 0.10 (resets T0 + 3600 / T0 + 259200) | +10 s | — | B | reviewer | anthropic | defer | — | rail-window | 3590 |

#### The Go account reading across replicas

The [Go account headroom](#go-account-headroom) snapshot is the store's too (`headroom_snapshots`,
the row of rail `opencode`), read at every verdict; "strictly newer" is judged against the stored
row, so a reading older than one another replica accepted is `quota-out-of-order`. The staleness rule
(`max_age_s`) is unchanged and counts from the reading's `observed_at`, whichever replica polled it.

Replicas A and B as above, in the [policy-go](../worlds/README.md#policy-worlds) world, both pointed
at the fake Go usage endpoint; the worker's body with `rail: opencode` is asked of B. Legend:
`polls_on_a` = A's polls before the ask and what each made of the answer, spelled as in
[§Go account headroom](#go-account-headroom)'s `polls`; `poll_on_b` = B's own poll after them
(`none` = no poll), its report spelled the same; `ask` = the seconds after T0 the admission is asked;
`outcome_on_b?` = B's poll outcome (`—` = no poll).

| description | world | polls_on_a | poll_on_b | ask | outcome_on_b? | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|
| a Go reading accepted through A admits the opencode rail on B | policy-go · upstream-ok | fresh @ T0 − 10 → accepted | none | 0 | — | dispatch | opencode | — | — |
| a limited Go reading accepted through A defers B | policy-go · upstream-ok | rolling 95 % resets T0 + 1000, others fresh @ T0 − 10 → accepted | none | 0 | — | defer | — | quota-limited | 1000 |
| a reading accepted through A goes stale on B at max_age_s | policy-go · upstream-ok | fresh @ T0 − 10 → accepted | none | 115 | — | defer | — | quota-stale | 60 |
| a report older than the one A accepted is out of order on B ⚖ | policy-go · upstream-ok | fresh @ T0 − 10 → accepted | rolling 95 % resets T0 + 1000, others fresh @ T0 − 20 | 0 | quota-out-of-order | dispatch | opencode | — | — |

The last row's ⚖: the newest `observed_at` wins across replicas, as within one — the alternative,
the last write winning, would let a slow poll on one replica replace a fresher reading with an older
one.

#### Kept across a restart

A restart is the same read by a process that starts later: a new gateway on the same DB answers by
the marks [§Shared across replicas](#shared-across-replicas) keeps, prunes at start what the logic
would already have let go and logs `capacity: reloaded N marks from the store (C cooled, L latched, R rejected, H holds; D dropped as expired)`, N = C + L + R + H — every rejection writes its `hold` row beside its `rejected` row, on a probe rail too; the reloaded marks are on the first scrape: `gateway_cells_cooled{rail}` counts the rail's cooled cells and `gateway_credentials_rejected{rail}` its rejected credentials ([GW-METRICS](metrics.md#gw-metrics)); the fail-open `:memory:`
store ([GW-HEALTH](health.md#gw-health)) keeps none. Operator ruling 2026-10-21: the old proxy
persisted its latches (`router.latch_save`), so a roll must not forget what a 429 or a 401 taught.
⚖ What a reload drops is exactly what the admission would already have let go by then: a
cooldown or latch past its `until`, a no-probe rail's rejection past its half-open (its `hold`
stays, so a repeat still doubles), a latch on a rail that no longer latches — no `latch_429_hold_s`, or a
`latch_scope` other than `account` (such a rail never sets one, so a latch written under the old
policy must not block the whole rail after the roll — the #3622 rollout reloaded a Fable latch that deferred every
reviewer until Fable's weekly reset), a mark on a rail the policy no longer names. ⚖ A probe rail's
rejection past its due time reloads as due — the first re-probe pass after the roll sends it —
because the mark waits for the probe's verdict, never a clock. The admission's reads apply the same
predicates, so a latch another replica wrote under an older policy blocks nothing either.

Legend: `arrange` = the ride(s) on the first gateway, as in the tables above; `roll` = the first
gateway's store closes, that many seconds pass, a second gateway starts on the same DB path (a
`roll` naming `the policy now declares <rail> <admission key>: <value>` starts it on the policy with
that one admission value changed, `none` = the key removed — a policy rollout riding the roll); `after`
= a ride on the second gateway before the ask (`—` = none); `role` / `rail` = the body's.

| description | world | arrange | roll | after | role | rail | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|
| a cooled cell survives a restart | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | +10 s | — | worker | openrouter | defer | — | cell-cooled | 32 |
| a 429 latch on the subscription survives a restart | policy-default · upstream-429 | reviewer ride on anthropic → 429 (retry-after: 30) | +10 s | — | reviewer | anthropic | defer | — | rail-latched | 20 |
| a rejected credential's mark survives with its backoff | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +10 s | — | worker | opencode | defer | — | credential-rejected | 50 |
| a latch written under account scope does not reload once the rail declares model scope | policy-default · upstream-429 | reviewer ride on anthropic → 429 (retry-after: 30) | +10 s, the policy now declares anthropic latch_scope: model | — | reviewer | anthropic | dispatch | anthropic | — | — |
| a latch does not reload once the rail drops its latch hold | policy-default · upstream-429 | reviewer ride on anthropic → 429 (retry-after: 30) | +10 s, the policy now declares anthropic latch_429_hold_s: none | — | reviewer | anthropic | dispatch | anthropic | — | — |
| a mark cleared by a 2xx before the roll is gone after it | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s, the same session → 200 | +10 s | — | worker | openrouter | dispatch | openrouter | — | — |
| a half-open hold survives: a repeat rejection after the roll doubles the hold ⚖ | policy-default · upstream-401 | prober ride on anthropic → upstream-401 | +900 s | prober ride on anthropic → upstream-401 | prober | (policy) | defer | — | credential-rejected | 1800 |

#### The re-probe schedule across a restart

The worker's body with `rail: opencode`. Legend: `arrange`, `roll` as above; `probe_answers` = what
the upstream answers the second gateway's first re-probe pass; `probes_sent?` = the probes that
pass sent.

| description | world | arrange | roll | probe_answers | probes_sent? | decision? | rail? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|
| the re-probe schedule continues after the roll: a probe rejected again doubles | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +60 s | upstream-401-key-expired | 1 | defer | — | credential-rejected | 120 |
| a probe due while the gateway was down is sent on the first pass after the roll ⚖ | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +90 s | upstream-ok | 1 | dispatch | opencode | — | — |
| a probe is not sent before it is due, across the roll | policy-default · upstream-401-key-expired | worker ride on opencode → upstream-401-key-expired | +30 s | upstream-ok | 0 | defer | — | credential-rejected | 30 |

#### What the second gateway shows first

Legend: `arrange`, `roll` as above (`on a :memory: gateway` = the first gateway failed open to the
memory store; `a new :memory: store` = so does the second); `observed?` = what the second gateway
shows before any admission; `read` = where it is read — its `capacity_marks` rows after the load and
the answer to a worker on openrouter, its gauges on the first scrape, its reload line, or the answer to
a worker ask on openrouter.

| description | world | arrange | roll | read | observed? |
|---|---|---|---|---|---|
| an expired mark is not reloaded | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s | +42 s | the marks table, then a worker ask on openrouter | capacity_marks holds no row; worker, rail openrouter → dispatch openrouter |
| the gauges show the reloaded counts on the first scrape ⚖ | policy-default · upstream-429-reset · upstream-401-key-expired | worker ride on openrouter → 429, reset T0 + 42 s; worker ride on opencode → upstream-401-key-expired | +10 s | the first scrape | gateway_cells_cooled{rail="openrouter"} 1 · gateway_credentials_rejected{rail="opencode"} 1 |
| the reload is logged | policy-default · upstream-429-reset · upstream-401-key-expired | worker ride on openrouter → 429, reset T0 + 42 s; worker ride on opencode → upstream-401-key-expired | +10 s | the reload line | capacity: reloaded 3 marks from the store (1 cooled, 0 latched, 1 rejected, 1 holds; 0 dropped as expired) |
| the memory store keeps no mark ⚖ | policy-default · upstream-429-reset | worker ride on openrouter → 429, reset T0 + 42 s, on a :memory: gateway | +10 s, a new :memory: store | a worker ask on openrouter | dispatch openrouter |

#### The provider axis (openrouter)

Once the [endpoint snapshot](../glossary.md#endpoint-snapshot) covers a model ([GW-RAIL-OPENROUTER §Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto),
homelab#2741), the openrouter [cell](../glossary.md#cell) is `(rail, model, provider)`: a cell-scoped
strike or a 429 cooldown on one provider leaves the model admissible while another eligible
provider remains; the model is **exhausted** for the task (a defer `cells-exhausted`, no `retry_after_s`) when every eligible provider is struck,
**cell-cooled** (until the earliest reset) when every remaining one is cooled, and ⚖
**`no-eligible-provider`** (a typed defer, `retry_after_s` = `defer_retry_s`) when the snapshot
covers the model but no endpoint clears the policy floors — the model is not ridden, the walk
continues. ⚖ A provider-scoped strike on a model the snapshot does NOT cover excludes the model's
cell (the same `cells-exhausted` defer, no `retry_after_s`): nothing can route around it. The rails that pin no provider keep provider `''`.

Worlds: `policy-default · openrouter-endpoints` (the snapshot of `deepseek/deepseek-v4.1-flash` = M, the
openrouter heavy tier; `deepseek/deepseek-v4-flash` = the standard tier has no entry);
`openrouter-endpoints-ineligible` = the snapshot trimmed to open-inference/fp4, alibaba and
parasail/fp8, none of which clears the floors ([worlds/README.md](../worlds/README.md#the-openrouter-endpoints-world)).
Legend: `arrange` = the task's earlier rides and their outcomes (`T` = the row's task; `struck` =
reported `harness-gave-up`, a cell-scoped class: it strikes the provider cell the ride rode (provider `''` when unpinned); `—` = none); `role` / `rail` / `tier` / `attempt` = the body's; `(absent)` in `retry_after_s?` = the defer carries no `retry_after_s` key: an exhausted task waits on no clock.

| description | world | arrange | role | rail | tier | attempt | decision? | rail? | model? | reason? | retry_after_s? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a provider cell strike leaves the model admissible while another eligible provider remains ⚖ | policy-default · openrouter-endpoints | T's earlier ride struck harness-gave-up on deepinfra | worker | openrouter | heavy | 2 | dispatch | openrouter | deepseek/deepseek-v4.1-flash | — | — |
| every eligible provider struck for the task: the model is exhausted ⚖ | policy-default · openrouter-endpoints | T's five earlier rides struck deepinfra, atlas-cloud, morph, inference-net, baidu | worker | openrouter | heavy | 6 | defer | — | — | cells-exhausted | (absent) |
| every eligible provider cooled: cell-cooled until the earliest reset ⚖ | policy-default · openrouter-endpoints · upstream-429 | two requests whose pinned attempts answered 429 (retry-after: 30) on all five eligible providers: deepinfra, atlas-cloud, morph, inference-net, baidu | worker | openrouter | heavy | 1 | defer | — | — | cell-cooled | 30 |
| no endpoint clears the floors: the model defers no-eligible-provider ⚖ | policy-default · openrouter-endpoints-ineligible | — | worker | openrouter | heavy | 1 | defer | — | — | no-eligible-provider | 60 |
| an ineligible model is skipped, the walk continues | policy-default · openrouter-endpoints-ineligible | — | researcher | (policy) | (policy) | 1 | dispatch | anthropic | claude/sonnet | — | — |
| a provider strike with no snapshot to steer by excludes the model's cell ⚖ | policy-default · openrouter-endpoints | T's unpinned v4-flash ride (served by Sail Research) struck harness-gave-up | worker | openrouter | standard | 2 | defer | — | — | cells-exhausted | (absent) |

#### Named gaps — capacity

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: FU-109 tier thresholds | a dispatch-unit tier asking past the 5h threshold | deferred at the per-window threshold | the old proxy RAISED a window's threshold per consumer tier (`model-classes.json` `tier_thresholds`); the gateway's `light`/`standard`/`heavy` is not that vocabulary |
| ⚑ gap: the OpenRouter account latch | 402s / credit below the floor on a stack key | no latch | the old proxy's `rpd` / `credit` / hard-402 legs (homelab#158) and the key headroom poll ([GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)); cross-model 429s are per-cell facts here, not an account signal |
| ⚑ gap: the free-tier key budget spans every `:free` cell | a 429 whose body says `limit_source: openrouter_free_tier_per_minute` | only the cell that saw it cools; the next `:free` cell 429s once and cools itself | the limit is the key's across `:free` models (20 req/min in the experiment's headers); reading the body's `limit_source` would cool them as one group — not built |
| ⚑ gap: a Go 402 | an upstream 402 on opencode | no latch | the old proxy latched a Go 402 for `GO_CAPACITY_402_HOLD_S` (1800 s) |
| ⚑ gap: a capacity doorbell | a rail frees a slot | nothing is pushed | the caller polls `retry_after_s` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-CAPACITY.md"

</details>

<a id="the-session"></a>

## The session — env, token, pull, release, liveness (`GW-SESSIONS-ENV`, `-TOKEN`, `-PULL`, `-RELEASE`, `-LIVENESS`)

What a dispatch hands over and how the [session](../glossary.md#session) ends: the env for the picked
harness, the token that is the pod's only credential (minted into the answer, or pulled once by the
bound pod), release by `DELETE`, expiry, or the reaper.

```mermaid
flowchart LR
  DI["dispatch"] --> ENV["the harness's complete LLM env\n+ context_tokens"]
  DI --> TK["the session token:\ngws_ + 32 chars, hashed in the row"]
  DI --> BD["a bound dispatch:\nenv_keys + pull_url, no credential"]
  BD --> PL["POST /sessions/‹id›/env:\nTokenReview of the bind, once"]
  PL --> TK
  PL --> RR["codex: a token-only re-read\nby the same pod"]
  TK --> DEL["DELETE /sessions/‹id›\n→ released"]
  TK --> EXP["expires_at passes\n→ expired"]
  TK --> REAP["the reaper: pod gone, terminal,\nor re-created → pod-gone"]
  DEL --> ST["GET /sessions/‹id›:\nstate, release_reason"]
  EXP --> ST
  REAP --> ST
  click DI href "#gw-sessions-admit" "GW-SESSIONS-ADMIT" _self
  click ENV href "#gw-sessions-env" "GW-SESSIONS-ENV" _self
  click TK href "#gw-sessions-token" "GW-SESSIONS-TOKEN" _self
  click BD href "#the-bound-answer" "The bound answer" _self
  click PL href "#the-bound-identity-one-thing-changed" "Who may pull" _self
  click RR href "#codex-token-re-read" "Codex token re-read" _self
  click DEL href "#gw-sessions-release" "GW-SESSIONS-RELEASE" _self
  click EXP href "#release-and-expiry" "Release and expiry" _self
  click REAP href "#the-reaper-pass" "The reaper pass" _self
  click ST href "#what-get-says" "What GET says" _self
```

### GW-SESSIONS-ENV

`POST /sessions` answers a `dispatch` that carries `env`: the pod's **complete** LLM environment for that harness,
pointing at THIS gateway with the session token as the credential — the launcher copies it
verbatim and adds nothing LLM-shaped. Var names mirror what each harness consumes today
(`agents/agent-session.sh`): `claude` reads `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN`
(rendered there today) and `ANTHROPIC_MODEL` (the name the CLI starts on). The openai-dialect vars are what the **pinned** CLI was observed to read — not the
brief's names. They were probed in-cluster on 2026-10-17 in an `agent-base:2026.10.15-gd10904baa8fa`
pod (goose 1.49.0, opencode 1.18.35), with a loopback listener standing in for this gateway and
recording each request's path, `Authorization` and body `model`. A harness that ignores a var the
gateway hands it is a failed requirement, not a passed one:

- **goose** reads `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `GOOSE_PROVIDER` / `GOOSE_MODEL`, in this order, only when
  `GOOSE_PROVIDER=openai`. Without it the run exits `No provider configured` before any request.
  With it: `GET <base>/models`, then `POST <base>/chat/completions` with `Bearer <key>` and
  `model` = `GOOSE_MODEL` (title side-calls included).
- **opencode** does not read `OPENCODE_MODEL`. Given only `OPENAI_BASE_URL` / `OPENAI_API_KEY`,
  its built-in openai provider sent `POST <base>/responses` with its OWN default models
  (`gpt-5.6-terra`, `gpt-5.4-nano`), so that env is unusable here. One `OPENCODE_CONFIG_CONTENT`
  value holding an `@ai-sdk/openai-compatible` provider (`baseURL`, `apiKey`, the model as both
  `model` and `small_model`) gave `POST <base>/chat/completions` with `Bearer <key>` and
  `model: deepseek-v4.1-flash` on every request. So opencode's env is that ONE var.

The model var carries the policy id with its rail prefix removed (`claude/sonnet` →
`sonnet`, `opencode-go/deepseek-v4.1-flash` → `deepseek-v4.1-flash`; openrouter ids are bare) — the
same strip `agents/agent-session.sh` performs today. ⚖ One exception: on the anthropic rail it carries the exact id of the version [GW-MODEL-VERSION](catalog-anthropic.md#gw-model-version) names (`claude/sonnet` → `claude-sonnet-5-6`), and the stripped alias only when it names none. `context_tokens` is the harness window the
launcher hands the CLI: on the Go rail it is the Go catalog's `context` for the wire model (models.dev's
`limit.context` under the console's overlay — [GW-CATALOG-GO](catalog.md#gw-catalog-go) ruling 5: the
vendor's fact lives in the snapshot, and a policy `context_tokens` entry for an `opencode-go/*` model
refuses the load, naming `context_tokens`, so a stale hand copy can never shadow the catalog); on every other rail it is the
policy's declared per-model window (the openrouter rail has no catalog context yet). `null` is "no
catalog row" / "not declared", never a guess.

In `policy-default` the worker's rails are `[opencode, openrouter]` at tier `standard`, the reviewer's `[anthropic, opencode]` at tier `heavy`; a tier that names a list takes its head. The tiers read here: anthropic heavy `[claude/sonnet, claude/opus]`; opencode standard `opencode-go/deepseek-v4.1-flash`, heavy `opencode-go/claude-haiku-5-5`; openrouter standard `deepseek/deepseek-v4-flash`, heavy `deepseek/deepseek-v4.1-flash`. opencode names the model `gateway/<bare id>` (its provider key is `gateway`).

**`codex`** ([world](../glossary.md#world) `policy-codex`; the deployed rail lit 2026-10-22, every role lists it since 2026-10-23): the pinned CLI reads its provider from
config, not from env — observed with codex-cli 0.161.0 (`experiments/codex-rail/compat.py`):
a bare `OPENAI_BASE_URL` + `OPENAI_API_KEY` with no provider block is ignored (the CLI dialled
`api.openai.com`, refused by the fixture's closed proxy), while a `[model_providers.<id>]` block
with `base_url`, `wire_api = "responses"`, `env_key` and the model completes a turn. So the env
carries the three VALUES that block needs and the harness wrapper renders the block from them
(`base_url = $OPENAI_BASE_URL`, `env_key = "OPENAI_API_KEY"`, `model = $CODEX_MODEL`) ⚖ — the
only var the CLI itself reads is the `env_key` one, the token. The compat harness renders exactly
that block from a real dispatch answer; its run is recorded under [§Evidence outside CI](#evidence-outside-ci).

Legend, every env table: `value?` = the var's value in the dispatch's `env` (`the session token` = equal
to `session.token`); `http://agent-gateway.agent-egress.svc.cluster.local:8080` is this gateway, its anthropic base `…:8080/anthropic`, its openai-dialect base `…:8080/openai/v1`.

#### The claude env

A reviewer with `harness: claude`; the store holds no benched set, so no family has a version. Legend: `rail` = the body's rail, `(policy)` = the walk's first (anthropic); a reviewer's tier is heavy (anthropic heavy head `claude/sonnet`, opencode heavy `opencode-go/claude-haiku-5-5`).

| description | world | rail | var | value? |
|---|---|---|---|---|
| claude: the base url is this gateway's anthropic path | policy-default | (policy) | ANTHROPIC_BASE_URL | http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic |
| claude: the auth token is the session token | policy-default | (policy) | ANTHROPIC_AUTH_TOKEN | the session token |
| claude: with no version known, the model name is the alias the CLI resolves | policy-default | (policy) | ANTHROPIC_MODEL | sonnet |
| claude on the Go rail: same three vars, Go's model name | policy-default | opencode | ANTHROPIC_MODEL | claude-haiku-5-5 |

#### The opencode env

A worker with `harness: opencode`: ONE var, `OPENCODE_CONFIG_CONTENT`, holding a JSON config. Legend:
`path` = the JSON path read inside it; the worker's rail is `opencode`, tier `standard` (`opencode-go/deepseek-v4.1-flash`); `.model` / `.small_model` = `gateway/<the bare id>`.

| description | world | path | value? |
|---|---|---|---|
| opencode: an openai-compatible provider block | policy-default | .provider.gateway.npm | @ai-sdk/openai-compatible |
| opencode: the provider's base url is this gateway's openai path | policy-default | .provider.gateway.options.baseURL | http://agent-gateway.agent-egress.svc.cluster.local:8080/openai/v1 |
| opencode: the provider's api key is the session token | policy-default | .provider.gateway.options.apiKey | the session token |
| opencode: the session model is the bare id under that provider | policy-default | .model | gateway/deepseek-v4.1-flash |
| opencode: the title model is the same id | policy-default | .small_model | gateway/deepseek-v4.1-flash |

#### The goose env

A worker with `harness: goose` and `rail: openrouter`, tier standard (openrouter standard `deepseek/deepseek-v4-flash`).

| description | world | var | value? |
|---|---|---|---|
| goose: the provider is goose's openai provider | policy-default | GOOSE_PROVIDER | openai |
| goose: the base url is this gateway's openai path | policy-default | OPENAI_BASE_URL | http://agent-gateway.agent-egress.svc.cluster.local:8080/openai/v1 |
| goose: the api key is the session token | policy-default | OPENAI_API_KEY | the session token |
| goose: the model var carries the bare id | policy-default | GOOSE_MODEL | deepseek/deepseek-v4-flash |

#### The codex env

A prober with `harness: codex`, on fresh headroom.

| description | world | var | value? |
|---|---|---|---|
| codex: the base url is this gateway's openai path (wrapper-rendered) ⚖ | policy-codex | OPENAI_BASE_URL | http://agent-gateway.agent-egress.svc.cluster.local:8080/openai/v1 |
| codex: the api key is the session token, read through env_key ⚖ | policy-codex | OPENAI_API_KEY | the session token |
| codex: the model var carries the bare id (wrapper-rendered) ⚖ | policy-codex | CODEX_MODEL | fixture-model |

#### Exactly these vars

Legend: `present?` = the env's keys, in order; `absent?` = names and prefixes (`X_*`) no key matches.

The env's keys are written in this order: claude `ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL`, then `CLAUDE_CODE_EFFORT_LEVEL` when the session has an effort level ([§A role's effort level](#a-roles-effort-level)), which no session of this table has; goose `OPENAI_BASE_URL, OPENAI_API_KEY, GOOSE_PROVIDER, GOOSE_MODEL`; codex `OPENAI_BASE_URL, OPENAI_API_KEY, CODEX_MODEL`.

| description | world | harness | present? | absent? |
|---|---|---|---|---|
| claude's env is exactly three vars | policy-default | claude | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL | ANTHROPIC_API_KEY, OPENAI_*, OPENROUTER_* |
| opencode's env is exactly the provider config | policy-default | opencode | OPENCODE_CONFIG_CONTENT | ANTHROPIC_*, OPENAI_*, OPENROUTER_* |
| goose's env is exactly four vars | policy-default | goose | OPENAI_BASE_URL, OPENAI_API_KEY, GOOSE_PROVIDER, GOOSE_MODEL | ANTHROPIC_*, OPENROUTER_* |

| description | world | harness | present? | absent? |
|---|---|---|---|---|
| codex's env is exactly three vars ⚖ | policy-codex | codex | OPENAI_BASE_URL, OPENAI_API_KEY, CODEX_MODEL | ANTHROPIC_*, OPENROUTER_* |

No env value is a real key: every value (each leaf of opencode's config included) is the session
token, a URL, a model name, an effort level or a provider / package name — never a value the [GW-REDACT](#gw-redact)
patterns would catch. Legend: `credential_shaped_values?` = how many values are not one of those.

| description | world | harnesses | credential_shaped_values? |
|---|---|---|---|
| no env value is a real key | policy-default | claude, claude on Go, opencode, goose | 0 |

#### A role's effort level

A role may name the [effort level](../glossary.md#effort-level) its Claude Code sessions run at: **`roles.<role>.effort`**, one of `low`, `medium`, `high`, `xhigh`, `max`. It is optional. A session whose role has one and whose harness is `claude` gets one var more in its env, `CLAUDE_CODE_EFFORT_LEVEL`, with that level, after `ANTHROPIC_MODEL`. When the role has none, or a JSON `null`, no var is sent and Claude Code runs at its own default, which differs by its version and by model. The var wins over the `--effort` argument (run on Claude Code 2.1.358, 2026-12-24), and by Claude Code's documentation (read the same day, not run) over the effort a subagent or a skill names for itself, so a role's level is the level of its subagents too. Whether the vendor accepts each level on each model a role can be given is unverified; it is read before a level is set. The deployed policy names no level on any role.

⚖ The level belongs to the role (the operator, 2026-12-21, homelab#2977: "reasoning effort per role"). Not taken: a level per tier, which several roles share; a level per model, which would give a review and a routine tick on one model the same effort.

⚖ Any other value refuses the load, naming `roles.<role>.effort`. Not taken: handing it on. Claude Code runs at its default on a value it does not know and says nothing (2.1.347 and 2.1.358, run 2026-12-24), so a misspelt level would look like one that is set. `auto` is refused as well: with it those two versions send no effort at all, which is neither a level nor their default.

⚖ The harness decides, not the rail: a `claude` session on the Go rail gets the level too. Not taken: the anthropic rail alone. Claude Code sends an effort when it is given none, for a model that is not Claude's too (2.1.358, run 2026-12-24), so leaving the var out would not leave the effort out (whether a Go model acts on it is unverified).

⚖ The other harnesses get nothing, and the role's level does not reach their sessions: the env has no var that `codex` reads an effort from. The reviewer's and the coordinator's launchers pass codex `model_reasoning_effort` themselves, the worker's passes none; for `opencode` and `goose` no knob is established (homelab#1237). Not taken: a var that a wrapper would have to translate, which needs a launcher change.

⚖ A session keeps the level it was admitted with. A bound session's `env_keys` is answered at the admission and its env at the pull, and a policy may change between the two. Not taken: reading the policy again at the pull. While a policy change rolls, one replica has the new policy and the other the old one, and a pod told to expect a var that the pull then lacks does not start its harness.

⚖ The level is kept in a table of its own, keyed by the session's id, with no foreign key: `gateway/src/agent_gateway/migrate.py` copies the tables in the order of their names, so a level could land before its session. Not taken: a column on `sessions`. A release from before [health.md §A column the release does not know](health.md#a-column-the-release-does-not-know) reads that table's rows whole and fails on a column it does not know, so every session request it serves would fail while the new release rolls out, and all of them after a rollback to it (unverified: no row). What a rollback still costs: a bound session admitted with a level whose pod has not pulled yet is answered without it, and that pod does not start its harness.

What a session ran at is read from Claude Code's own telemetry: the label `effort` of `claude_code_token_usage_tokens_total`, beside `role`, `stack` and `model` (read live 2026-12-24 with `low`, `medium` and `high`; no row reads it).

Legend: `role_effort` = the `roles.<role>.effort` the row adds to its world's policy for the row's role (`—` = none). `role`, `harness` and `rail` = the body's; `(policy)` = the body names no rail, and the walk takes the role's first (reviewer anthropic, worker opencode). `env_keys?` = the keys of the dispatch's `env`, in order. `effort?` = the value of `CLAUDE_CODE_EFFORT_LEVEL` in it (`—` = the env has no such key). No body here carries a `bind`.

| description | world | role | role_effort | harness | rail | env_keys? | effort? |
|---|---|---|---|---|---|---|---|
| no level: claude's three vars and no more | policy-default | reviewer | — | claude | (policy) | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL | — |
| a role's level is claude's fourth var ⚖ | policy-default | reviewer | low | claude | (policy) | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL, CLAUDE_CODE_EFFORT_LEVEL | low |
| claude on the Go rail gets the level too ⚖ | policy-default | reviewer | low | claude | opencode | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL, CLAUDE_CODE_EFFORT_LEVEL | low |
| a role's level does not reach an opencode session ⚖ | policy-default | worker | low | opencode | (policy) | OPENCODE_CONFIG_CONTENT | — |
| a role's level does not reach a goose session ⚖ | policy-default | worker | low | goose | openrouter | OPENAI_BASE_URL, OPENAI_API_KEY, GOOSE_PROVIDER, GOOSE_MODEL | — |

A prober on the codex rail, on fresh headroom; the legend above.

| description | world | role | role_effort | harness | rail | env_keys? | effort? |
|---|---|---|---|---|---|---|---|
| a role's level does not reach a codex session ⚖ | policy-codex | prober | low | codex | codex | OPENAI_BASE_URL, OPENAI_API_KEY, CODEX_MODEL | — |

The body names no harness and no rail: the walk picks both. Codex headroom is fresh. Legend: `active` = the active sessions per rail as `anthropic/opencode/codex`, whose `max_sessions` are 5, 3 and 2; the reviewer walks anthropic, opencode, codex, the worker opencode, codex, anthropic. `harness?` = the dispatch's; the other columns as above.

| description | world | role | role_effort | active | harness? | env_keys? | effort? |
|---|---|---|---|---|---|---|---|
| a worker the walk hands to claude gets its role's level ⚖ | policy-codex | worker | low | 0/3/2 | claude | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL, CLAUDE_CODE_EFFORT_LEVEL | low |
| a reviewer the walk hands to codex gets none ⚖ | policy-codex | reviewer | low | 5/3/0 | codex | OPENAI_BASE_URL, OPENAI_API_KEY, CODEX_MODEL | — |

A reviewer with `harness: claude`, bound to `platform-agents/agentstack-worker/fixer-1`, that pulls its env once. Legend: `role_effort_at_admission` / `role_effort_at_pull` = the policy's `roles.reviewer.effort` when `POST /sessions` is answered, and when the pod pulls (`—` = none). `env_keys?` = the bound answer's. `effort?` = the value of `CLAUDE_CODE_EFFORT_LEVEL` in the pulled env (`—` = no such key).

| description | world | role_effort_at_admission | role_effort_at_pull | env_keys? | effort? |
|---|---|---|---|---|---|
| the pull hands over the level env_keys announced | policy-default | low | low | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL, CLAUDE_CODE_EFFORT_LEVEL | low |
| a level removed before the pull is still handed over ⚖ | policy-default | low | — | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL, CLAUDE_CODE_EFFORT_LEVEL | low |
| a level set after the admission waits for the next session ⚖ | policy-default | — | high | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL | — |

Legend: `role_effort` = the `roles.reviewer.effort` added to an otherwise `policy-default` document (`null` = a JSON null, `''` = the empty string). `load?` = the policy load's answer (`loads; … = V` = the load succeeds and the loaded policy holds V there, `none` = no level; `PolicyError, naming X` = the load is refused, and its error names X).

| description | world | role_effort | load? |
|---|---|---|---|
| the level low loads | policy-default | low | loads; the loaded policy's roles.reviewer.effort = low |
| the level medium loads | policy-default | medium | loads; the loaded policy's roles.reviewer.effort = medium |
| the level high loads | policy-default | high | loads; the loaded policy's roles.reviewer.effort = high |
| the level xhigh loads | policy-default | xhigh | loads; the loaded policy's roles.reviewer.effort = xhigh |
| the level max loads | policy-default | max | loads; the loaded policy's roles.reviewer.effort = max |
| a null level is no level ⚖ | policy-default | null | loads; the loaded policy's roles.reviewer.effort = none |
| an empty level refuses the load ⚖ | policy-default | '' | PolicyError, naming roles.reviewer.effort |
| a word that is no level refuses the load ⚖ | policy-default | hihg | PolicyError, naming roles.reviewer.effort |
| auto refuses the load ⚖ | policy-default | auto | PolicyError, naming roles.reviewer.effort |

#### context_tokens

`policy-default` declares `context_tokens` for `deepseek/deepseek-v4.1-flash` (163840) and for no other model; its Go catalog gives `deepseek-v4.1-flash` a `context` of 1000000. An opencode-rail admission whose wire model has no Go catalog row defers with reason `not-in-catalog`.

Legend: `world` `policy-default · catalog-retired` = the Go catalog refreshed against the fake vendor
without `deepseek-v4.1-flash`; `context_tokens?` = the dispatch's, or the catalog read for the wire
model when the admission defers; `reason?` = the defer's; `(policy)` = the role's own rail walk and tier (worker: opencode, standard; reviewer: anthropic, heavy); the seeded Go catalog's `context` for `deepseek-v4.1-flash` is 1000000; a Go model with no catalog row defers the admission, reason `not-in-catalog`; `policy-default` declares `context_tokens` {`deepseek/deepseek-v4.1-flash` (openrouter heavy): 163840} and nothing else.

| description | world | role | harness | rail | tier | context_tokens? | decision? | reason? |
|---|---|---|---|---|---|---|---|---|
| a Go model's context_tokens is the catalog's context ⚖ | policy-default | worker | opencode | (policy) | (policy) | 1000000 | dispatch | — |
| a Go model with no catalog row answers null, never a default | policy-default · catalog-retired | worker | opencode | opencode | (policy) | null | defer | not-in-catalog |
| a declared context_tokens is echoed | policy-default | worker | goose | openrouter | heavy | 163840 | dispatch | — |
| an undeclared context_tokens is null, never a default | policy-default | reviewer | claude | (policy) | (policy) | null | dispatch | — |

#### The policy refuses a Go context_tokens

Legend: `context_tokens` = the key added to an otherwise `policy-default` document.

| description | world | context_tokens | load? |
|---|---|---|---|
| a declared context_tokens for a Go model refuses the load ⚖ | policy-default | {"opencode-go/deepseek-v4.1-flash": 1000000} | refused, naming context_tokens |

#### Evidence outside CI

| description | harness | the evidence | not in CI |
|---|---|---|---|
| ⚖ cluster evidence: the pinned goose and opencode send this gateway's dialect from this env | goose 1.49.0, opencode 1.18.35 (agent-base 2026.10.15-gd10904baa8fa) | goose: `GET /openai/v1/models` + `POST /openai/v1/chat/completions`, `Bearer` = the token, `model` = `GOOSE_MODEL`; opencode: `POST /openai/v1/chat/completions` only, `Bearer` = the token, `model` = the bare id | the in-cluster probe of 2026-10-17 (the PR that resolved these rows), not CI; the shadow cells (specs-reviewer.md §Shadow runs) are the end-to-end check |
| ⚑ gap (2026-10-17, PR #2656 → work #2650): opencode's provider package under enforced egress | opencode | the probe namespace (`agent-coordinator`) reached `registry.npmjs.org` and `models.dev` (HTTP 200), so whether opencode FETCHES `@ai-sdk/openai-compatible` at run time was not observed | a ride whose egress blocks npm (homelab#990's class) is unproven: it may wedge before the first request |
| ⚖ live evidence: the pinned Codex CLI completes a turn from this env through the gateway | codex | the canary pod pulled `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `CODEX_MODEL`, `agent-codex` rendered the provider block from it, `codex exec --json` posted `/openai/v1/responses` and the turn completed (the rides of 2026-10-22, PRs #2835 / #2837 / #2840) | dated live evidence from a maintenance window, not CI |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-ENV.md"

</details>

### GW-SESSIONS-TOKEN

`POST /sessions` mints the [session token](../glossary.md#session-token) as `gws_` + 32 url-safe random characters from a CSPRNG, once
per dispatch, and returns it **once** — in the `dispatch` body. The DB stores `sha256(token)` and never
the token; `GET /sessions/{id}` returns the row without it: `id, stack, role, task, round, attempt, rail,
harness, model, created_at, expires_at, released_at, requests, tokens_in, tokens_out, tokens_cache_read,
tokens_cache_write, caller, requests_incomplete, outcome, state, release_reason, bind` (`state` / `release_reason`:
[GW-SESSIONS-LIVENESS](#gw-sessions-liveness); `outcome`: the latest reported outcome,
[GW-SESSIONS-OUTCOME](#gw-sessions-outcome); `requests_incomplete`: the 2xx answers whose body stopped
before its end, [GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter); `caller`: the admitting caller,
[GW-SESSIONS-AUTH](#gw-sessions-auth); `bind`: the admission body's [`bind`](../glossary.md#bind) exactly as it was sent — `{namespace, serviceaccount, pod}`, the `pod` key absent when the body named none — and `null` for a session admitted without one, [GW-SESSIONS-PULL](#gw-sessions-pull) ⚖) — no `token`, no `token_hash`. The bind is an identity, never a credential: the row shows it to whoever may read the row. A `GET /sessions/{id}` whose id names no session is 404 `session-not-found`. The data plane accepts the token as
`Authorization: Bearer gws_…` or `x-api-key: gws_…` ([GW-CRED-BOUNDARY](anthropic-messages.md#gw-cred-boundary)).
`expires_at = created_at + session_ttl_s` (14400 s in `policy-default`). A request through the data
plane is counted on the row: `requests`, and the upstream `usage` as `tokens_in` (uncached input) /
`tokens_out`, the cache classes in `tokens_cache_read` / `tokens_cache_write` ([GW-METRICS](metrics.md#gw-metrics)).

#### The token and the row

A platform worker's dispatch. Legend: `action` = what happens after it; `result?` = what the answer,
the row or the DB dump shows. `bound to <namespace>/<serviceaccount>[/<pod>]` in `action` = the dispatch body
carries `bind: {namespace, serviceaccount[, pod]}`; a dispatch with no such words is unbound. `one upstream-ok call` =
one data-plane request that the `upstream-ok` fake answers 200 with a usage of 7 uncached input and 3 output tokens.

| description | world | action | result? |
|---|---|---|---|
| the token has the fixed shape | policy-default | dispatch | token matches ^gws_[A-Za-z0-9_-]{32}$ |
| two dispatches never share a token | policy-default | dispatch twice | tokens differ, ids differ |
| the row holds a hash, not the token | policy-default | dispatch, read the DB | token_hash = sha256(token); the token nowhere in the dump |
| GET returns the row without the token | policy-default | dispatch, GET | 200; the 23 row fields; no token, no token_hash |
| GET on an unknown id | policy-default | GET /sessions/nope | 404 session-not-found |
| expiry is the policy TTL | policy-default | dispatch, GET | expires_at = created_at + 14400 s |
| a bound session's row names its bind | policy-default | dispatch bound to platform-agents/agentstack-worker/fixer-1, GET | bind = {namespace: platform-agents, serviceaccount: agentstack-worker, pod: fixer-1} |
| a bind without a pod is on the row as it was sent ⚖ | policy-default | dispatch bound to platform-agents/agentstack-worker, GET | bind = {namespace: platform-agents, serviceaccount: agentstack-worker}; no pod key |
| an unbound session's row has a null bind ⚖ | policy-default | dispatch, GET | bind = null |
| a request through the data plane is counted on the row | policy-default · upstream-ok | dispatch, one upstream-ok call, GET | requests 1, tokens_in 7, tokens_out 3 |
| the x-api-key form is accepted on the data plane | policy-default · upstream-ok | dispatch, x-api-key: the token on the data plane | 200 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-TOKEN.md"

</details>

### GW-SESSIONS-PULL

*The pod pulls its own env through `POST /sessions/{id}/env`; the launcher never holds the session token* (operator ruling
2026-10-17, FU-270). A `POST /sessions` body may carry **[`bind`](../glossary.md#bind)`: {namespace, serviceaccount, pod?}`**
— the identity of the pod the launcher is about to create. A bound `dispatch` carries **no
credential**: `decision`, `session.id`, `session.expires_at`, `rail`, `harness`, `model`, `context_tokens`, `rail_choice`,
plus `env_keys` (the NAMES of the env [GW-SESSIONS-ENV](#gw-sessions-env) would have handed over,
in its order) and `pull_url` (`<this gateway>/sessions/{id}/env`) — no `session.token`, no `env`.
⚖ `context_tokens` and `session.expires_at` stay in the bound answer: neither is a credential, and
the launcher reads both (the harness's context window, the TTL it reports); the env's model
*values* do not — the launcher has `model`, the pod gets the wire names in its pulled env.
The token does not exist yet: the row holds the placeholder `unminted:<id>`, which no token hashes to. **Without
`bind` the answer is byte-for-byte GW-SESSIONS-ENV's** — the specs reviewer's launcher depends on it.
Which namespaces a caller may bind is the policy's `callers` entry for it ([GW-SESSIONS-AUTH](#gw-sessions-auth)):
the bind is no longer the caller's word alone.

The pod then calls **`POST /sessions/{id}/env`** (the [env pull](../glossary.md#env-pull)) with `Authorization: Bearer <its projected
ServiceAccount token>`, audience **`agent-gateway`**. The gateway TokenReviews it
(`spec.audiences: [agent-gateway]`) and serves only when the review is `authenticated`, lists
that audience, names the user `system:serviceaccount:<bind.namespace>:<bind.serviceaccount>`,
and — when the bind names a pod — carries the extra `authentication.kubernetes.io/pod-name`
equal to exactly that pod. Then it **mints the token** (GW-SESSIONS-TOKEN's shape; only the
sha256 is stored) and answers `{id, expires_at, env}`, the `env` exactly GW-SESSIONS-ENV's.
The minted token rides the data plane as any session token: each request is counted on the row's `requests`.
The checks run in a fixed order — the id (404 `session-not-found`), the identity (403
`pull-identity-refused`; a review the API cannot answer is 503 `tokenreview-transient`,
retriable — also when the API refuses the GATEWAY's review with 401/403 ⚖: that is the gateway's own
RBAC, not a verdict on the caller), the session's state (401 `session-released` / `session-expired`, exactly as the
data plane refuses it), delivery (409 `env-already-delivered`) — so a caller with the wrong
identity learns nothing about a session but that its id exists. **At most once** ⚖: the
launcher's pods are `restartPolicy: Never` (`agents/agent-session.sh`), so a legitimate pod
pulls exactly once, and a leaked projected token cannot fetch the credential a second time
inside its own lifetime. The identity check is the git broker's pattern
(`GIT_CRED_BROKER_URL`, FU-089 — the old proxy's `_token_review`: the caller's projected token,
TokenReview'd, a failed review never a pass-through); the gateway's RBAC adds
`tokenreviews.create` and nothing else.

Why a pull and not a launcher-written Secret (#2667's first cut): the loop SA cannot create
Secrets in fixer namespaces, deliberately. **Credential writes stay gateway-only** — the codex
rail's OAuth refresh needs ONE owner per account writing each rotation durably
([codex spike §Gateway prototype](../../../docs/spikes/codex-subscription-rail.md#gateway-prototype--isolated-build-2026-10-16-fu-270)'s
OAuth row and refresh-persistence paragraph); a launcher that wrote the session's Secret would
be a second writer of credential material. And Codex's own seam is a pull: a custom provider's
`auth.command` prints the bearer from a command
([§Public ChatGPT/Codex OAuth contract](../../../docs/spikes/codex-subscription-rail.md#public-chatgptcodex-oauth-contract)),
so a codex harness can point that command at this endpoint after its initial full env pull.

Legend, this rule: `platform-agents/agentstack-worker/fixer-1` = `bind: {namespace: platform-agents,
serviceaccount: agentstack-worker, pod: fixer-1}`; `«id»` = the session's id.
`http://agent-gateway.agent-egress.svc.cluster.local:8080` is this gateway (`…` in a cell). In `policy-default` the env GW-SESSIONS-ENV hands over is, in order: worker · opencode (rail opencode) `OPENCODE_CONFIG_CONTENT` (`baseURL` `…/openai/v1`, `model` `gateway/deepseek-v4.1-flash`); reviewer · claude (rail anthropic) `ANTHROPIC_BASE_URL` `…/anthropic`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` `sonnet`; worker · goose · openrouter `OPENAI_BASE_URL` `…/openai/v1`, `OPENAI_API_KEY`, `GOOSE_PROVIDER` `openai`, `GOOSE_MODEL` `deepseek/deepseek-v4-flash`.

#### The bound answer

**World: [policy-default](../worlds/README.md#policy-worlds)**, a platform worker. Legend: `bind` = the body's bind (`—` = none);
`answer?` = what the dispatch answer, or the row, holds; `http://agent-gateway.agent-egress.svc.cluster.local:8080` is this gateway.

| description | world | bind | answer? |
|---|---|---|---|
| a bound dispatch carries the session's identity, not its credential ⚖ | policy-default | platform-agents/agentstack-worker/fixer-1 | keys decision, session (id, expires_at), rail, harness, model, env_keys, pull_url, context_tokens, rail_choice; no gws_ in the body |
| pull_url is this gateway's pull path for the session | policy-default | platform-agents/agentstack-worker/fixer-1 | http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/«id»/env |
| without bind the dispatch answer is unchanged | policy-default | — | session.token a gws_ token; env present; no env_keys, no pull_url |
| a bound session holds no token until its pull | policy-default | platform-agents/agentstack-worker/fixer-1 | token_hash = unminted:«id»; the bind recorded |

#### env_keys names the harness's env

Legend: `role` / `harness` / `rail` = the body's, bound to fixer-1; `env_keys?` = the answer's `env_keys`, in order; `(policy)` = the role's first rail (worker opencode, reviewer anthropic); each harness's env names, in order: opencode `OPENCODE_CONFIG_CONTENT`; claude `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL`; goose `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `GOOSE_PROVIDER`, `GOOSE_MODEL`.

| description | world | role | harness | rail | env_keys? |
|---|---|---|---|---|---|
| env_keys names the opencode env | policy-default | worker | opencode | (policy) | OPENCODE_CONFIG_CONTENT |
| env_keys names the claude env | policy-default | reviewer | claude | (policy) | ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL |
| env_keys names the goose env | policy-default | worker | goose | openrouter | OPENAI_BASE_URL, OPENAI_API_KEY, GOOSE_PROVIDER, GOOSE_MODEL |

#### A malformed bind

A bind without a `serviceaccount`, or whose `namespace` is not a DNS label (`⏎` = a newline), is the body's 400 `malformed-body`.

| description | world | bind | status? | code? |
|---|---|---|---|---|
| a bind without a serviceaccount is malformed | policy-default | {namespace: platform-agents} | 400 | malformed-body |
| a bind namespace that is not a DNS label is malformed | policy-default | {namespace: Platform_Agents, serviceaccount: agentstack-worker} | 400 | malformed-body |
| a bind namespace that ends in a newline is malformed | policy-default | {namespace: platform-agents⏎, serviceaccount: agentstack-worker} | 400 | malformed-body |

#### The bound identity, one thing changed

The bound identity = authenticated · audiences `[agent-gateway]` · `system:serviceaccount:platform-agents:agentstack-worker`
· pod-name `fixer-1`. Legend: `session` = how the session was admitted (`bound to fixer-1` = the bind
above); `presented` = what the TokenReview answers for the presented token, ONE thing changed from the
bound identity (`unauthenticated` = `authenticated: false`; `the kube API audience` = audiences
`[https://kubernetes.default.svc]`; a username = that user; `pod-name fixer-2`; `no pod-name extra`;
`no bearer` = no `Authorization` header at all).

| description | world | session | presented | status? | code? |
|---|---|---|---|---|---|
| the bound pod's projected token is served | policy-default | bound to fixer-1 | the bound identity | 200 | — |
| no bearer token | policy-default | bound to fixer-1 | no bearer | 403 | pull-identity-refused |
| a token the API does not authenticate | policy-default | bound to fixer-1 | unauthenticated | 403 | pull-identity-refused |
| the bound identity without the gateway audience | policy-default | bound to fixer-1 | the kube API audience | 403 | pull-identity-refused |
| another ServiceAccount of the bound namespace | policy-default | bound to fixer-1 | system:serviceaccount:platform-agents:default | 403 | pull-identity-refused |
| the bound ServiceAccount name in another namespace | policy-default | bound to fixer-1 | system:serviceaccount:oracle-agents:agentstack-worker | 403 | pull-identity-refused |
| another pod of the bound ServiceAccount | policy-default | bound to fixer-1 | pod-name fixer-2 | 403 | pull-identity-refused |
| a token with no pod binding when the bind names a pod | policy-default | bound to fixer-1 | no pod-name extra | 403 | pull-identity-refused |

#### The bind's shape, the id, the API

Legend: `session` `bound, no pod` = the bind without `pod`; `unbound` = dispatched without `bind`; `—` =
no session (`POST /sessions/nope/env`); `presented` `(the review raises)` = the TokenReview API is
away (5xx / unreachable); `(the API answers the gateway's review 403)` = the API refuses the GATEWAY's
own TokenReview (its RBAC).

| description | world | session | presented | status? | code? |
|---|---|---|---|---|---|
| a bind without a pod admits any pod of its ServiceAccount ⚖ | policy-default | bound, no pod | pod-name fixer-2 | 200 | — |
| an unbound session refuses every pull ⚖ | policy-default | unbound | the bound identity | 403 | pull-identity-refused |
| an unknown id | policy-default | — | the bound identity | 404 | session-not-found |
| the TokenReview API fails | policy-default | bound to fixer-1 | (the review raises) | 503 | tokenreview-transient |
| the TokenReview API refuses the gateway itself ⚖ | policy-default | bound to fixer-1 | (the API answers the gateway's review 403) | 503 | tokenreview-transient |

#### What a pull returns

Legend: `role` / `harness` / `rail` = the body's, bound to fixer-1 and pulled by it; `pulled?` = what
the pulled `env`, the data plane, or the row then shows (`…` = this gateway's base URL); `(policy)` and the tiers as §env_keys names the harness's env; `…/anthropic` and `…/openai/v1` are this gateway's bases; models: worker opencode `gateway/deepseek-v4.1-flash`, reviewer claude `sonnet`, worker goose (openrouter standard) `deepseek/deepseek-v4-flash`.

| description | world | role | harness | rail | pulled? |
|---|---|---|---|---|---|
| the pull answers the opencode env GW-SESSIONS-ENV would have | policy-default | worker | opencode | (policy) | env keys = env_keys; apiKey a fresh gws_ token; baseURL …/openai/v1; model gateway/deepseek-v4.1-flash |
| the pull answers the claude env | policy-default | reviewer | claude | (policy) | ANTHROPIC_AUTH_TOKEN a fresh gws_ token; ANTHROPIC_BASE_URL …/anthropic; ANTHROPIC_MODEL sonnet |
| the pull answers the goose env | policy-default | worker | goose | openrouter | OPENAI_API_KEY a fresh gws_ token; OPENAI_BASE_URL …/openai/v1; GOOSE_PROVIDER openai; GOOSE_MODEL deepseek/deepseek-v4-flash |
| the pulled token rides the data plane | policy-default · upstream-ok | worker | opencode | (policy) | POST /openai/v1/chat/completions with the pulled apiKey → 200; the row's requests = 1 |
| the row stores the pulled token's sha256 only | policy-default | worker | opencode | (policy) | token_hash = sha256(token); the token nowhere in the sqlite dump |

#### Codex token re-read

After the first full env delivery, a Codex pull returns **only a fresh session token** as
`text/plain` with `Cache-Control: no-store`. It never returns configuration again.
TokenReview runs every time. ⚖ Re-read requires the first pull's exact pod name AND UID;
missing UID fails closed, even if namespace/ServiceAccount/name match. Every successful re-read
atomically replaces the stored token hash; the old token stops authenticating immediately.
Release and expiry are checked before rotation and again in the conditional write. A racing
rotation returns 409 `token-rotation-conflict` and may be retried ([§Named gaps — pull](#named-gaps-pull)). Other harnesses stay once-only.
The wrapper performs its initial full env pull before starting Codex; its `auth.command` can
then print this endpoint's plain token. No upstream OAuth credential reaches the pod.

**World: [policy-codex](../worlds/README.md#policy-worlds)**: a codex session bound to a pod whose first
pull named its UID. Legend: `second_pull` = what the second pull presents or finds (`same UID` /
`different UID` / `missing UID` = the TokenReview's pod UID extra; `released` / `expired` = the
session's state); `answer?` = the 200 body and its effects (`—` = an error envelope).

| description | world | second_pull | status? | answer? |
|---|---|---|---|---|
| same pod rotates token only | policy-codex | same UID | 200 | a plain gws_ token, Cache-Control no-store; the old token refused; the data plane serves the new one |
| recreated pod is refused ⚖ | policy-codex | different UID | 403 | — |
| absent UID cannot reread ⚖ | policy-codex | missing UID | 403 | — |
| released session cannot reread | policy-codex | released | 401 | — |
| expired session cannot reread | policy-codex | expired | 401 | — |

#### Only once, and in order

**World: [policy-default](../worlds/README.md#policy-worlds)** (· upstream-ok for the first row), a platform worker bound to fixer-1, the TokenReview
answering the bound identity for the pod's token and `pod-name fixer-2` for a second token. Legend:
`sequence` = what happens before the pull under test, and which token that pull presents.

| description | world | sequence | status? | code? |
|---|---|---|---|---|
| a second pull by the same pod is refused ⚖ | policy-default | pull, pull again (the same identity) | 409 | env-already-delivered |
| a second pull by another pod is refused by identity first ⚖ | policy-default | pull, then a pull whose token reviews as pod-name fixer-2 | 403 | pull-identity-refused |
| a released session is refused as the data plane refuses it | policy-default | DELETE, then pull | 401 | session-released |
| an expired session is refused as the data plane refuses it | policy-default | the clock past expires_at, then pull | 401 | session-expired |
| a wrong identity on a released session is refused by identity first ⚖ | policy-default | DELETE, then a pull whose token reviews as pod-name fixer-2 | 403 | pull-identity-refused |

The log rows (a pull line names the session and the identity, never either token; a refused
pull never logs the presented token; a JWT is masked by shape) are
[GW-REDACT](#gw-redact)'s.

#### Named gaps — pull

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a racing rotation | two concurrent same-pod re-reads | one plain token, one 409 `token-rotation-conflict` (the conditional write) | unexercised: the ASGI test client serializes the two pulls, so the conflict arm has no row — it rides with the first concurrent fixture |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-PULL.md"

</details>

### GW-SESSIONS-RELEASE

`DELETE /sessions/{id}` is the launcher's finalize hook: it stamps `released_at`, frees the
rail slot, and from that moment the token is refused on the data plane with 401
`session-released`. An expired session is refused with 401 `session-expired` without any
DELETE, and its slot counts as free. Release is idempotent — a second DELETE answers 200 with the
same `released_at`. ⚖ A DELETE of an already expired session stamps `released_at` too, but the data
plane keeps saying `session-expired`: expiry is the older fact. A DELETE whose id names no session is 404 `session-not-found`.

#### Release and expiry

**World: [policy-default](../worlds/README.md#policy-worlds)**, a platform worker on opencode (a reviewer on anthropic
for the anthropic data-plane row). Legend: `session_state` = the session before the action (`—` =
none; `expired, no DELETE, the rail at its cap` = the expired session was one of the rail's 3, and a
further admission had deferred); `action` = the request under test; `result?` = the body, the gauge
`gateway_sessions_active{rail="opencode"}`, or the data plane's answer afterwards.

| description | world | session_state | action | status? | result? |
|---|---|---|---|---|---|
| release an active session | policy-default | active | DELETE | 200 | released_at set; gateway_sessions_active{rail="opencode"} 0 |
| release twice | policy-default | released | DELETE | 200 | the same released_at; gateway_sessions_active{rail="opencode"} 0 |
| release an unknown id | policy-default | — | DELETE /sessions/nope | 404 | session-not-found |
| a released token on the data plane | policy-default | released | POST /openai/v1/chat/completions | 401 | session-released |
| an expired token on the data plane | policy-default | expired | POST /anthropic/v1/messages | 401 | session-expired |
| an expired session releases its slot | policy-default | expired, no DELETE, the rail at its cap | POST /sessions rail opencode | 200 | dispatch opencode |
| release of an expired session: expiry is the older fact ⚖ | policy-default | expired | DELETE | 200 | released_at set; the data plane stays session-expired |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-RELEASE.md"

</details>

### GW-SESSIONS-LIVENESS

*A session whose pod is gone is reaped; `GET /sessions/{id}` reports the reap as `state` and `release_reason`* (operator ruling 2026-10-17, FU-270). A ride whose pod is
SIGKILLed never sends its DELETE, and without liveness its session would hold the rail slot until the
TTL. The 2026-10-17 experiment's probe left one active for its whole TTL
(`docs/spikes/gateway-free-models-2026-10-17/cells.tsv`, probe-c: `released_at: null` at
expiry). The gateway already knows the pod first-hand, from the TokenReviews it does anyway:
- a **bound** session's pod is the one whose projected token pulled its env
  ([GW-SESSIONS-PULL](#gw-sessions-pull)); the review names the pod and its uid;
- an **unbound** session's pod is its **caller's**, when the caller's projected token is pod-bound
  ([GW-SESSIONS-AUTH](#gw-sessions-auth); the same extras).

⚖ **A pod check, not a TTL-with-renewal.** The pod check is one namespaced `pods get` per live
session per pass. The cost is a reaper interval (`liveness_check_s`, **60 s**) times the active
sessions (≤ 29 today, the deployed rails' caps summed) GETs, so at most about 29 requests a minute to the
kube API. A renewal protocol would put a heartbeat into every consumer and every harness wrapper,
and still lose the session when the heartbeat process itself is what died. The RBAC is a namespaced
`agent-gateway-session-pods` Role (`pods: get`) in each bind namespace and each caller namespace
(`argocd/resources/agent-gateway/rbac.yaml`). It adds no cluster-scoped name.

A pass releases a session whose pod is **gone** (404), **terminal** (`Succeeded` / `Failed`), or
**another pod under the same name** (a different uid: the launcher re-creates a retried ride's pod
with the same name). The release has `release_reason: pod-gone`, the slot frees, the token is refused
from then on, and `gateway_sessions_reaped_total{rail}` goes up by 1. ⚖ A pod the API cannot answer
for (5xx, unreachable, no Role in that namespace) is left to its TTL: an unknown is never a reap.
Sessions with no known pod are left to the TTL as well: a bound session not yet pulled, or an
unbound session whose caller token is not pod-bound (a jail canary's minted token).

`GET /sessions/{id}` says which state the session is in. **`state`**: `active` | `released` |
`expired` — the data plane's verdict ([GW-SESSIONS-RELEASE](#gw-sessions-release): the older fact
wins). **`release_reason`**: `released` (a DELETE) | `superseded` (a re-admission of the same attempt,
[GW-SESSIONS-RETRY](#gw-sessions-retry)) | `pod-gone`. It is null
while the session is not released. An expired session therefore reads `state: expired`, where before
it showed only `released_at: null`.

**World: [policy-default](../worlds/README.md#policy-worlds)**; the pods API is the fake `StaticPods` (every pod running unless a
row says otherwise); the pass is the reaper's, the app's background loop in production.

#### The reaper pass

Legend: `session` = how it was admitted (`bound, pulled by fixer-1` = bound to `platform-agents/agentstack-worker/fixer-1`
and pulled by a token the TokenReview names pod `fixer-1`, uid `uid-1`; `bound, never pulled` = bound to `platform-agents/agentstack-worker/fixer-1`, no pull made; `unbound, the caller's token
pod-bound to specs-review-tick` = admitted by the specs reviewer with a token naming that pod, uid
`uid-c`; `minted` = a caller token with no pod extra); `pods_api` = the pods API's answer for that pod
(`—` = no pod to ask for); `calls?` = the pods API calls the pass made; `bound, never pulled` = bound to `platform-agents/agentstack-worker/fixer-1`, no pull yet.

| description | world | session | pods_api | calls? | state? | release_reason? |
|---|---|---|---|---|---|---|
| a bound session whose pod is gone is reaped | policy-default | bound, pulled by fixer-1 | fixer-1: 404 | 1 | released | pod-gone |
| a terminal pod is reaped | policy-default | bound, pulled by fixer-1 | fixer-1: phase Succeeded | 1 | released | pod-gone |
| a re-created pod under the same name is reaped ⚖ | policy-default | bound, pulled by fixer-1 (uid-1) | fixer-1: running, uid-2 | 1 | released | pod-gone |
| a running pod keeps its session | policy-default | bound, pulled by fixer-1 | fixer-1: running, uid-1 | 1 | active | null |
| a pod the API cannot answer for is left to the TTL ⚖ | policy-default | bound, pulled by fixer-1 | fixer-1: unknown (5xx / no Role) | 1 | active | null |
| a bound session not yet pulled is not checked ⚖ | policy-default | bound, never pulled | — | 0 | active | null |
| an unbound session lives in its caller's pod ⚖ | policy-default | unbound, the caller's token pod-bound to specs-review-tick | specs-review-tick: 404 | 1 | released | pod-gone |
| a caller token with no pod binding is left to the TTL ⚖ | policy-default | unbound, the caller's token not pod-bound (minted) | — | 0 | active | null |

#### What GET says

Legend: `sequence` = the admissions and what follows them; `released_at?` = `set` or `null`.

| description | world | sequence | state? | release_reason? | released_at? |
|---|---|---|---|---|---|
| an active session says active | policy-default | admit, GET | active | null | null |
| a released session says why | policy-default | admit, DELETE, GET | released | released | set |
| an expired session says expired, not a null release | policy-default | admit, the clock past expires_at, GET | expired | null | null |
| a superseded session says so | policy-default | admit attempt 1 twice (the same caller, unbound), GET the first | released | superseded | set |

#### Counted

| description | world | sequence | result? |
|---|---|---|---|
| a reap is counted on its rail | policy-default | a bound opencode session reaped (its pod gone) | gateway_sessions_reaped_total{rail="opencode"} 1 |
| one pods API call per live session per pass | policy-default | three pulled bound sessions, one pass | 3 calls |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-LIVENESS.md"

</details>

<a id="cross-cutting"></a>

## Cross-cutting — the caller, the outcome, the credential, the log (`GW-SESSIONS-AUTH`, `-OUTCOME`, `GW-CRED-RESOLVE`, `GW-REDACT`)

Four requirements every verb of `/sessions` leans on: who is asking ([GW-SESSIONS-AUTH](#gw-sessions-auth)),
how a ride ended and what that excludes next time ([GW-SESSIONS-OUTCOME](#gw-sessions-outcome)), how a
credential ref becomes a verdict ([GW-CRED-RESOLVE](#gw-cred-resolve)), and that no log line carries a
credential ([GW-REDACT](#gw-redact)).

```mermaid
flowchart LR
  REQ["any /sessions verb"] --> AU["the caller: TokenReview,\nthe callers entry, the owner rule"]
  AU --> VERB["admit · lookup · release · list · outcome"]
  VERB --> CRED["credential ref → Secret read\n→ resolved / definitive / transient"]
  VERB --> OUT["POST /sessions/‹id›/outcome\n→ a strike (class, scope, source)"]
  OUT --> WALK["the next walk reads\nthe task's counted strikes"]
  VERB --> LOG["every log line:\ncredential values redacted"]
  click REQ href "#gw-sessions-auth" "GW-SESSIONS-AUTH" _self
  click AU href "#who-may-call-under-enforce" "Who may call" _self
  click VERB href "#lookup-and-release-belong-to-the-admitting-caller" "Lookup and release" _self
  click CRED href "#gw-cred-resolve" "GW-CRED-RESOLVE" _self
  click OUT href "#gw-sessions-outcome" "GW-SESSIONS-OUTCOME" _self
  click WALK href "#gw-sessions-retry" "GW-SESSIONS-RETRY" _self
  click LOG href "#gw-redact" "GW-REDACT" _self
```

### GW-SESSIONS-AUTH

*The control plane knows who is asking, for every verb of `/sessions`* (operator order 2026-10-17, FU-270). Every `POST /sessions`,
`GET /sessions/{id}`, `DELETE /sessions/{id}` and `GET /sessions?task=` carries **`Authorization:
Bearer <the caller's projected ServiceAccount token>`**, audience **`agent-gateway`**. The gateway reviews it through the
**same** TokenReview path as [the env pull](#gw-sessions-pull) (`TokenReviewer`, `spec.audiences:
[agent-gateway]`, one implementation, one review per call, sent with the gateway's own ServiceAccount token) and reads the reviewed username,
`system:serviceaccount:<ns>:<sa>`, as the caller. The policy's **`callers`** map, keyed by that
username, says what the caller may ask for: its admissions' `stacks` and `roles`, and the
`bind_namespaces` a [`bind`](../glossary.md#bind) may name. Exact values only, every key required, a
key that is not a ServiceAccount username refuses the policy load, and so does an entry naming a stack
or role the policy does not hold. So a wildcard can never be
written. The caller is stored on the session row (`caller`, returned by `GET`, and named on the dispatch log line as `caller=<username>`, never with its token), and `GET` / `DELETE`
belong to that caller. ⚖ A row stored with no caller (admitted under `observe` with no bearer, with a token the review does not authenticate, or while the API cannot answer the review) has no
owner to check against: any listed caller may read it and may release it. The env pull is NOT caller-checked here: its caller is the bound pod, which
GW-SESSIONS-PULL checks against the bind; a bound pod absent from `callers` pulls 200 `{id, expires_at, env}`.

**`GET /sessions?task=<exact task key>`** (route `list`, FU-270 (b)) is the [judge](../glossary.md#judge)'s
lookup: `{"sessions": [<the GET /sessions/{id} row — `caller`, `state` (`active` | `released` | `expired`), `bind` and `outcome` included>…]}`, ordered by
`created_at`, released and expired sessions INCLUDED — a judge reads a verdict's fate after
release ([GW-SESSIONS-OUTCOME](#gw-sessions-outcome)). A missing or empty `task` is 400
`malformed-body`. ⚖ Visibility is GET's owner rule, never a refusal: a caller whose entry says
`outcome: any` sees every session of ITS stacks carrying the task; any other caller sees only the
sessions it admitted; a row admitted with no caller (`observe`) is visible to any listed caller, as
the owner rule already says for `GET`; a request with no identity (no bearer, under `observe`) sees
every session of the task, as `GET`'s owner rule lets it read any row. A row outside that is simply not listed — an empty list,
never a 403, since a list reveals nothing. The caller check is every control-plane route's (401 /
403 / 503 under `enforce`; counted under `observe`, `{route="list"}`).

⚖ The checks run in a fixed order (an alternative would read the body first, or answer 404 before the caller check): the caller's token (401 / 503), its `callers` entry (403
`caller-unknown`), the body (400 with the code [GW-SESSIONS-ADMIT](#gw-sessions-admit) gives that miss: `malformed-body` for a shape miss, and that requirement's own codes otherwise, such as `harness-rail-mismatch`), then the body against
the entry: stack, role, bind namespace (403: `caller-stack-denied`, `caller-role-denied`, `caller-bind-denied`). For `GET` / `DELETE` the order is the
token, the entry, the id (404 `session-not-found`), the owner (403 `caller-not-owner`). A caller without a valid token
therefore learns nothing about a body or an id.

**`control_plane_auth`** is the rollout knob. ⚖ It and `callers` are REQUIRED in the policy: a policy silent about its callers must not default to "anyone" (or to `observe`). **`enforce`**: a call with no
bearer, or one the review does not authenticate for audience `agent-gateway`, is 401
`caller-unauthenticated`; a review the API cannot answer is 503 `tokenreview-transient` with
`retry-after: 5`, as on the pull. **`observe`**: each of those calls — no bearer, a token the review does not authenticate, a review the API cannot answer — is **admitted** on every control-plane route, as a call with no caller; where the call is an admission (`POST /sessions`), its row is stored with no caller. The gateway writes one log line naming the
route and the reason, `control-plane: <route> unauthenticated (<reason>) — ADMITTED under control_plane_auth=observe`, and counts it on
**`gateway_control_plane_unauthenticated_total{route,reason}`** ([GW-METRICS](metrics.md#gw-metrics)).
It counts in both modes. The deployed policy ran in `observe` until every caller sent its token
and the series stayed flat, then flipped to `enforce` (2026-10-17); `observe` stays the rollback knob. ⚖ **A VALID token is checked against `callers`
in both modes.** Under `observe`, a caller the gateway can identify but that is unlisted, or that
asks outside its entry, is refused exactly as under `enforce`. The knob forgives a missing identity
during the rollout. It never waves through a known identity the policy does not grant.

**Worlds** (the `world` column): [`policy-default`](../worlds/README.md#policy-worlds) is `observe`, so every other rule of this page
runs unchanged without a caller token; `policy-enforce` is the same document with `enforce`. Both hold three fixture callers.
**The platform loop** = `system:serviceaccount:platform-agents:agentstack-loop` · stacks
`[platform]` · roles `[worker, prober]` (the dispatcher's workers, and the entry canary's prober
rides — [GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary) — which `canary-entrants.sh`
admits as this SA) · bind namespaces `[platform-agents]`. **The specs reviewer** =
`system:serviceaccount:agent-coordinator:agent-coordinator` · stacks `[platform]` · roles
`[reviewer, worker]` · bind namespaces `[]`. **The judge** =
`system:serviceaccount:agent-coordinator:outcome-judge` · stacks `[platform]` · roles `[]` ·
`outcome: any`, admits nothing: it is [GW-SESSIONS-OUTCOME](#gw-sessions-outcome)'s reporter and
the list's reader. Legend, every table of this rule: `presented` = what the TokenReview answers for the presented
token — a caller's name = authenticated · audiences `[agent-gateway]` · that username; `an unlisted
ServiceAccount` = the same, as `system:serviceaccount:platform-agents:default`; `unauthenticated` =
`authenticated: false`; `the kube API audience` = the platform loop with audiences
`[https://kubernetes.default.svc]`; `no bearer` = no `Authorization` header; `(the review raises)` =
the API is away. The body is a platform worker bound to `{platform-agents, agentstack-worker, fixer-1}`
unless a cell says otherwise. `counted?` = the `gateway_control_plane_unauthenticated_total{route,reason}`
series that the request under test moved, as `route/reason +1` (`none` = no series moved). `route` = `admit` (`POST /sessions`), `lookup` (`GET /sessions/{id}`), `release` (`DELETE /sessions/{id}`), `outcome` (`POST /sessions/{id}/outcome`) or `list` (`GET /sessions?task=`); `reason` = `absent` (no bearer), `invalid` (a token the review does not authenticate for audience `agent-gateway`) or `review-transient` (the review raises). `status?` = the answer's HTTP status, 200 where no check of this rule refuses the call. `code?` = the refusal's error code (`—` = the call is not refused). `caller?` = the row's stored `caller` (`null` = stored with no caller; `—` = no row was written).

#### Who may call, under enforce

| description | world | presented | status? | code? | caller? | counted? |
|---|---|---|---|---|---|---|
| the platform loop admits a bound platform worker | policy-enforce | the platform loop | 200 | — | system:serviceaccount:platform-agents:agentstack-loop | none |
| no bearer, under enforce | policy-enforce | no bearer | 401 | caller-unauthenticated | — | admit/absent +1 |
| a token the API does not authenticate, under enforce | policy-enforce | unauthenticated | 401 | caller-unauthenticated | — | admit/invalid +1 |
| a token for another audience, under enforce | policy-enforce | the kube API audience | 401 | caller-unauthenticated | — | admit/invalid +1 |
| the TokenReview API fails, under enforce | policy-enforce | (the review raises) | 503 | tokenreview-transient | — | admit/review-transient +1 |
| the caller check precedes the body ⚖ | policy-enforce | no bearer, the body not JSON | 401 | caller-unauthenticated | — | admit/absent +1 |
| an unlisted ServiceAccount, under enforce | policy-enforce | an unlisted ServiceAccount | 403 | caller-unknown | — | none |

#### Who may call, under observe

| description | world | presented | status? | code? | caller? | counted? |
|---|---|---|---|---|---|---|
| no bearer, under observe, is admitted and counted ⚖ | policy-default | no bearer | 200 | — | null | admit/absent +1 |
| an invalid token, under observe, is admitted and counted | policy-default | unauthenticated | 200 | — | null | admit/invalid +1 |
| a review the API cannot answer, under observe, is admitted and counted ⚖ | policy-default | (the review raises) | 200 | — | null | admit/review-transient +1 |
| an unlisted ServiceAccount is refused under observe too ⚖ | policy-default | an unlisted ServiceAccount | 403 | caller-unknown | — | none |

#### What a caller may ask for

Under `policy-default` (the same answers under `policy-enforce`: a known caller is checked identically).
Legend: `body` = the admission body as `<stack> <role>, bind <namespace>/<serviceaccount>[/<pod>]`
(`no bind`; `no task` = the required field dropped).

| description | world | presented | body | status? | code? |
|---|---|---|---|---|---|
| a stack outside the caller's entry | policy-default | the platform loop | oracle worker, bind platform-agents/agentstack-worker | 403 | caller-stack-denied |
| a role outside the caller's entry | policy-default | the platform loop | platform reviewer, bind platform-agents/agentstack-worker/fixer-1 | 403 | caller-role-denied |
| the entry canary's role is inside the dispatcher's entry ⚖ | policy-default | the platform loop | platform prober, no bind | 200 | — |
| a bind namespace outside the caller's entry | policy-default | the platform loop | platform worker, bind oracle-agents/agentstack-worker | 403 | caller-bind-denied |
| a caller with no bind namespaces may not bind | policy-default | the specs reviewer | platform reviewer, bind platform-agents/agentstack-worker | 403 | caller-bind-denied |
| an unbound admission needs no bind namespace | policy-default | the specs reviewer | platform reviewer, no bind | 200 | — |
| a known caller's malformed body is still 400 | policy-default | the platform loop | platform worker, bind platform-agents/agentstack-worker/fixer-1, no task | 400 | malformed-body |

#### Lookup and release belong to the admitting caller

Legend: `admitter` = who admitted the session (`no bearer` = admitted with no caller, under `observe`);
`verb` / `presented` = the request under test.

| description | world | admitter | verb | presented | status? | code? | counted? |
|---|---|---|---|---|---|---|---|
| the admitting caller reads its session | policy-enforce | the platform loop | GET | the platform loop | 200 | — | none |
| the admitting caller releases its session | policy-enforce | the platform loop | DELETE | the platform loop | 200 | — | none |
| another listed caller may not read it | policy-enforce | the platform loop | GET | the specs reviewer | 403 | caller-not-owner | none |
| another listed caller may not release it | policy-enforce | the platform loop | DELETE | the specs reviewer | 403 | caller-not-owner | none |
| a release without a bearer, under enforce | policy-enforce | the platform loop | DELETE | no bearer | 401 | caller-unauthenticated | release/absent +1 |
| a lookup without a bearer, under observe, is served and counted | policy-default | the platform loop | GET | no bearer | 200 | — | lookup/absent +1 |
| a session admitted with no caller is released by any listed caller ⚖ | policy-default | no bearer | DELETE | the specs reviewer | 200 | — | none |

#### An unknown id

Legend: every row is `GET /sessions/nope`, an id no session holds.

| description | world | presented | status? | code? |
|---|---|---|---|---|
| an unknown id is 404 only after the caller check ⚖ | policy-enforce | the platform loop | 404 | session-not-found |
| an unknown id without a bearer, under enforce ⚖ | policy-enforce | no bearer | 401 | caller-unauthenticated |

#### A judge finds a task's sessions

`GET /sessions?task=` (route `list`). The task is the worker body's (`T` = `homelab-2588-r1`); the specs
reviewer admits it unbound as `reviewer`. Legend: `admitted_by` = the task's sessions, one per
admitter, oldest first (`(released)` = that admitter DELETEd its own; `an oracle dispatcher` = a
session of stack `oracle` recorded as admitted by `system:serviceaccount:oracle-agents:agentstack-loop`
— stored directly, since no fixture caller may admit that stack; `—` = none); `task` = the query
(`(none)` = no `task` parameter; `(a NUL)` = a key with a NUL in it — a shape [no admission takes](#a-task-keys-shape), refused before the store is read); `rows?` = the listed `(caller, state)` pairs (`state` = `active` until the session is released or expires, then `released` or `expired`), oldest first, or the
error code of a refused list.

| description | world | admitted_by | presented | task | status? | rows? | counted? |
|---|---|---|---|---|---|---|---|
| the judge lists a task two callers admitted | policy-enforce | the platform loop (released) + the specs reviewer | the judge | T | 200 | (the platform loop, released), (the specs reviewer, active) | none |
| the admitting caller lists only its own | policy-enforce | the platform loop + the specs reviewer | the platform loop | T | 200 | (the platform loop, active) | none |
| another listed caller sees an empty list, never a 403 | policy-enforce | the platform loop | the specs reviewer | T | 200 | [] | none |
| the judge lists a task of a stack outside its entry ⚖ | policy-enforce | an oracle dispatcher | the judge | T | 200 | [] | none |
| an unknown task is an empty list | policy-enforce | the platform loop | the judge | nope | 200 | [] | none |
| a list without a bearer, under observe, is served and counted ⚖ | policy-default | the platform loop | no bearer | T | 200 | (the platform loop, active) | list/absent +1 |
| no task is 400 malformed-body | policy-enforce | — | the judge | (none) | 400 | malformed-body | none |
| a task no admission takes is 400 malformed-body | policy-enforce | — | the judge | (a NUL) | 400 | malformed-body | none |
| a list without a bearer, under enforce | policy-enforce | — | no bearer | T | 401 | caller-unauthenticated | list/absent +1 |

**The listed rows name their binds.** Legend: `T` = `homelab-2588-r1`; `admitted_by` = the task's sessions, oldest
first — `the platform loop bound to fixer-N` = a platform worker body at round 1, attempt 1, with `bind: {namespace:
platform-agents, serviceaccount: agentstack-worker, pod: fixer-N}`; `the specs reviewer` = the same unbound `reviewer`
admission as in the table above (round 0); `binds?` = the listed rows' `bind`, oldest first, as
`<namespace>/<serviceaccount>/<pod>` (`null` = the row's `bind` is null).

| description | world | admitted_by | presented | task | status? | binds? |
|---|---|---|---|---|---|---|
| the admitting caller tells one task's two bound sessions apart | policy-enforce | the platform loop bound to fixer-1 + the platform loop bound to fixer-2 | the platform loop | T | 200 | platform-agents/agentstack-worker/fixer-1, platform-agents/agentstack-worker/fixer-2 |
| the judge reads the bind of a session it did not admit ⚖ | policy-enforce | the platform loop bound to fixer-1 + the specs reviewer | the judge | T | 200 | platform-agents/agentstack-worker/fixer-1, null |

#### One TokenReview path, and the pull stays the pod's

Legend: `sequence` = what is arranged, then the row's calls, in order; `result?` = the last call's status and answer (`200 dispatch` = status 200 and the answer's `decision` is `dispatch`; `200 {…}` = status 200 and the answer's keys), then, where the row names a fake API, what that API was sent.

| description | world | sequence | result? |
|---|---|---|---|
| the caller's token is reviewed by the pull's reviewer, for audience agent-gateway | policy-enforce | the gateway's reviewer is the kube one on a fake API that answers authenticated, audiences [agent-gateway], the platform loop's username; POST /sessions with the loop's bearer | 200 dispatch; one TokenReview, spec.audiences [agent-gateway], sent with the gateway's own ServiceAccount token |
| the env pull is not caller-checked | policy-enforce | the platform loop admits a bound worker; the bound pod (not in callers) pulls | 200 {id, expires_at, env} |

#### The policy shape

Legend: `policy` = the one change to `policy-default`'s control-plane keys, or the deployed document
`argocd/resources/agent-gateway/policy.json`; `load?` = `PolicyError`, or what loads. In the deployed row a caller's name stands for the entry the paragraph under the table gives it, not for a fixture caller of the same name: `the platform loop` = `platform-agents:agentstack-loop`, `the oracle loop` = `oracle-agents:agentstack-loop`, `the circles loop` = `circles-agents:agentstack-loop`, `the sleep loop` = `sleep-agents:agentstack-loop`, `the idp loop` = `idp-agents:agentstack-loop`, `the oracle workbench prober` = `oracle-agents:agentstack-workbench-run`, `the specs-review tick` = `agent-coordinator:specs-review`, `the coordinator namespace's shared SA` = `agent-coordinator:agent-coordinator`, `the island intake sitting` = `agent-coordinator:island-intake`, `the responder` = `agent-coordinator:responder`, `the outcome judge` = `agent-coordinator:outcome-judge`; the deployed document's `stacks` are `platform`, `oracle`, `sleep`, `circles`, `idp` and its `roles` are all seven, so every deployed entry names only stacks and roles the document holds.

| description | world | policy | load? |
|---|---|---|---|
| a caller key that is not a ServiceAccount username refuses the load | policy-default | callers key system:serviceaccount:platform-agents:* | PolicyError |
| a caller naming a stack the policy does not hold refuses the load | policy-default | the platform loop's stacks: [nope] | PolicyError |
| a caller entry missing a key refuses the load | policy-default | the platform loop without bind_namespaces | PolicyError |
| a policy without control_plane_auth refuses the load ⚖ | policy-default | control_plane_auth absent | PolicyError |
| a policy without callers refuses the load ⚖ | policy-default | callers absent | PolicyError |
| the deployed callers are nine dispatchers, the oracle workbench prober and the judge, under enforce ⚖ | policy-default | argocd/resources/agent-gateway/policy.json | loads: control_plane_auth enforce; callers = the platform loop, the oracle loop, the circles loop, the sleep loop, the idp loop, the oracle workbench prober, the specs-review tick, the coordinator namespace's shared SA, the island intake sitting, the responder, the outcome judge |

The deployed entries are today's in-cluster callers, named by the SA they run as, and the deployed
row holds exactly: `system:serviceaccount:platform-agents:agentstack-loop` (stacks `[platform]`, roles
`[coordinator, prober, researcher, reviewer, worker]`, bind namespaces `[agent-runtime, homelab,
openrouter-operator, platform-agents]`, outcome `own`), `system:serviceaccount:oracle-agents:agentstack-loop`
(`[oracle]`, `[coordinator, prober, researcher, reviewer, worker]`, `[oracle-agents, oracle-fleet, oracle-iac]`, `own`), `system:serviceaccount:circles-agents:agentstack-loop` (`[circles]`, `[coordinator, prober, researcher, reviewer, worker]`, `[circles, circles-agents]`, `own`), `system:serviceaccount:sleep-agents:agentstack-loop` (`[sleep]`, `[coordinator, prober, researcher, reviewer, worker]`, `[sleep-agents, sleep-iac, sleep-tracking, snore-recorder]`, `own`), `system:serviceaccount:idp-agents:agentstack-loop` (`[idp]`, `[coordinator, prober, researcher, reviewer, worker]`, `[idp-agents, idp-iac, idp-system, tara-reference]`, `own`), `system:serviceaccount:oracle-agents:agentstack-workbench-run`
(`[oracle]`, `[prober]`, `[]`, `own`), `system:serviceaccount:agent-coordinator:specs-review`
(`[circles, idp, oracle, platform, sleep]`, `[reviewer, worker]`, `[]`, `own`), `system:serviceaccount:agent-coordinator:agent-coordinator`
(`[circles, idp, oracle, platform, sleep]`, `[coordinator, responder, retro]`, `[openrouter-operator, oracle-fleet, sleep-tracking]`, `own`),
`system:serviceaccount:agent-coordinator:island-intake` (`[circles, idp, oracle, platform, sleep]`, `[coordinator]`, `[]`, `own`),
`system:serviceaccount:agent-coordinator:responder` (`[circles, idp, oracle, platform, sleep]`, `[responder]`, `[]`, `own`) and
`system:serviceaccount:agent-coordinator:outcome-judge` (`[platform]`, `[]`, `[]`, outcome **`any`**).
**The oracle workbench prober** is `oracle-agents:agentstack-workbench-run`: the identity the
oracle stack jail's hand-driven prober sessions run as. ⚖ It gets `prober` only and no bind
namespace because a hand-driven session is one unbound probe, and it must never reach what
`agentstack-loop` reaches (the proxy's loop git tokens for the reviewer and coordinator). So the
jail's Workflows run as this SA, never as `agentstack-loop`, which an admission guard enforces
(`argocd/resources/agentstack/workbench-workflow-guard.yaml`). It runs sessions by hand and
dispatches nothing, so it is not counted among the dispatchers.
The platform
stack's graduated coordinator pod (`agents/coordinator-session.sh --loop-ns`, SA `agentstack-loop`)
is the one in-cluster caller of `agents/agent-session.sh`; the jail's `canary-entrants.sh` mints
the same SA's token to ride the entry canary, which is why its entry grants `prober` beside
`worker` (2026-10-20 — until then every canary admission was 403 `caller-role-denied`). The same
`prober` grant admits the `probe-platform` tick's outer session — ONE unbound session from the
AgentStack Composition's prober pod (`prober.gateway: sessions`, the shared helper
`agents/gateway-admit.sh`), no bind. It binds
into the platform repo namespaces that hold an `agentstack-worker` SA. ⚖ `agent-coordinator` is a platform repo but holds
no `agentstack-worker`, so a bind there could never be pulled and is not granted. ⚖ The same SA
also holds `coordinator` and `reviewer`, bound into its OWN namespace `platform-agents` (operator
ruling 2026-11-01, the platform lanes' move onto the gateway, FU-270): the loop's coordinator and
reviewer pods run there as `agentstack-loop` (`agents/coordinator-session.sh` /
`agents/reviewer-session.sh --loop-ns`), launched by that same SA — granted ahead of the launchers
that will use it; until they do, the grant admits nothing new. ⚖ It also holds `researcher`: the
jail's `agents/research-fanout.sh` mints this SA's token (the entry canary's impersonation) and each
platform arm is a worker-launcher ride bound into a platform repo namespace, as `researcher`. ⚖ **The coordinator namespace's
shared SA** `agent-coordinator:agent-coordinator` holds `coordinator` + `responder`, no bind: the
deep dig (which admits as `responder`) and the fix-debounce set-pass run as it
(`agents/coordinator/{deep-dig,fix-debounce}-argo.yaml`) and will admit
ONE unbound session each, the specs reviewer's shape. ⚖ **The responder** runs as its own SA,
`agent-coordinator:responder` (`agents/coordinator/responder-argo.yaml`, homelab#3628): its entry
holds `responder` only, no bind — one unbound triage session per alert. ⚖ **Island intake** runs as its own SA,
`agent-coordinator:island-intake` (`agents/coordinator/island-intake-argo.yaml`; a read-only
kube identity, homelab#3577): its entry holds `coordinator` only, no bind — the sitting admits
`coordinator` sessions, one at a time (the author, each lens, the repair). ⚖ The shared SA also holds `retro`, bound into the retro ride namespace of every stack that `agents/retro-project.sh` maps: `openrouter-operator` (platform), `oracle-fleet` (oracle) and `sleep-tracking` (sleep). The retro cron's cells (`agents/coordinator/retro-argo.yaml`) run as this SA and hand each cell to the worker launcher, whose ride pod lives in the namespace of the cell's stack, so the shared grant reaches a bind in each of the three (operator ruling 2026-12-21, homelab#4746: every stack's LLM consumers move to `/sessions`). `agents/retro-session.sh` admits every stack's cells through the gateway (homelab#5386), so all three binds are used. `circles` and `idp` have no entry in that map, so no namespace of theirs is granted. The alternative not taken is to grant one ahead of a retro that nobody has mapped. Being shared, the grant reaches every
workflow on that SA; a per-workflow SA (the specs reviewer's #2685 split) is the narrower
alternative, deferred until a lane needs to be told apart from the others at the gateway. ⚖ The **oracle loop** `oracle-agents:agentstack-loop` holds what the platform loop holds, for stack `oracle` only (operator ruling 2026-12-21, homelab#4746: every stack's LLM consumers move to `/sessions`, oracle first; the ruling of 2026-10-24 had granted `prober` alone): `prober` for the `probe-oracle` CronWorkflow's pod, which admits ONE unbound session for its own nested mission child (`rail: codex`) and holds the answer's token itself, the specs reviewer's shape — its projected token is pod-bound, so the reaper knows the pod ([GW-SESSIONS-LIVENESS](#gw-sessions-liveness)); `worker` and `researcher` for the rides it dispatches; `coordinator` and `reviewer` for the loop's own pods. It binds into `oracle-agents` (its own namespace) and the oracle repo namespaces `oracle-fleet` and `oracle-iac`. Both repo namespaces hold an `agentstack-worker` ServiceAccount, the platform loop's rule above. ⚖ The alternative not taken to the whole grant is one role per launcher PR, as the platform lanes moved; the grant is made whole instead, ahead of the launchers that will use it, and until they ask the grant admits nothing new — as the platform loop's `coordinator` and `reviewer` were granted on 2026-11-01. `allure-behavior-snippets` is an oracle repo with no namespace in the cluster, so no bind is granted there.

⚖ The **circles loop** `circles-agents:agentstack-loop` and the **sleep loop** `sleep-agents:agentstack-loop` hold what the oracle loop holds, each for its own stack only (the same ruling: circles and sleep after oracle). The roles are granted whole, ahead of the launchers, as oracle's were; neither stack declares a prober today, so that role admits nothing until one does. The alternative not taken is to leave `prober` out, one more policy change on the day a prober is declared. Each binds into its own loop namespace and into the repo namespaces of its stack that hold an `agentstack-worker` ServiceAccount: `circles` for circles; `sleep-iac`, `sleep-tracking` and `snore-recorder` for sleep. ⚖ `circles-iac` holds none (its repo has no fixer), so a bind there could never be pulled and is not granted, as `agent-coordinator` is not for the platform loop. The alternative not taken is to grant it ahead of a fixer nobody has declared.

⚖ The **idp loop** `idp-agents:agentstack-loop` holds what the circles and sleep loops hold, for stack `idp` only: a stack claimed on 2026-12-23, after that ruling, and covered by its "every stack". The roles are granted whole; the stack declares no prober today, so that role admits nothing until one does. The alternative not taken is to grant `reviewer` alone, the one role its loop ran until its coordinator was turned on (2026-12-24): one more policy change for the coordinator, and another for its first worker ride. It binds into its own loop namespace `idp-agents` and into `idp-iac`, `idp-system` and `tara-reference`, the three repo namespaces of the stack that hold an `agentstack-worker` ServiceAccount. ⚖ `idp-iac` joined when its repo gained a fixer (idp-iac#15, operator 2026-12-30), the sleep loop's `sleep-iac` shape: the platform's claim fixes land in that repo, and without the bind its first queued fix (idp-iac#13) was refused `caller-bind-denied`. `circles-iac` still holds none (its repo has no fixer), so a bind there could never be pulled and is not granted.

⚖ The four coordinator-namespace dispatchers (`specs-review`, `agent-coordinator`, `island-intake`, `responder`) hold every stack (`circles`, `idp`, `oracle`, `platform`, `sleep`) under the same ruling, with their roles unchanged and no bind namespace but the shared SA's three for the retro (above): each serves every stack's work from one namespace, and which stack an admission names is the launcher's to send. The alternative not taken is one ServiceAccount per stack in that namespace. ⚖ An entry's stacks, roles and bind namespaces are checked one by one, not as pairs, so the shared SA's entry admits any of its five stacks, as any of its three roles, bound into any of its three namespaces: a `platform` `retro` bound into `oracle-fleet`, or an `oracle` `coordinator` bound into `sleep-tracking` (unverified — expected, no row). This is a known consequence, taken because a bind gives this caller nothing it does not hold: unbound, it is answered the env of any of its stacks and roles itself, and each of the three namespaces is one where a retro cell of this SA rides. The alternatives not taken are a second entry shape that pairs a stack with its binds, and a ServiceAccount of its own for the retro cron (the specs reviewer's #2685 split), which would keep these binds from the deep dig, the fix-debounce and the rules digest. Either is the next step if a workflow on this SA must not bind where the retro does. The judge keeps `[platform]`: it admits nothing, and it lists only the review sessions of merges the deploy-revert chain reverted. The specs-review
tick and its shadow cells run as their own SA `specs-review` (`agents/coordinator/specs-review-argo.yaml`;
homelab#2685 — `callers` is per SA, and `agent-coordinator` is the SA every other workflow in that
namespace shares): role `reviewer`, plus ⚖ `worker` for the goose@openrouter shadow cell, which rode `--role worker`
because the reviewer role has no openrouter rail
([specs-reviewer.md §Shadow runs](../../../docs/agents/specs-reviewer.md#shadow-runs--harness--rail-cells-gatewayplanmd-step-3)). A jail
canary mints the loop SA's token (`kubectl create token`) and acts as that dispatcher. **The
judge** `agent-coordinator:outcome-judge` admits nothing (roles `[]`, no bind): it is the
deploy-revert chain's judge step (`agents/coordinator/deploy-revert-argo.yaml`, FU-270 (b)) —
`outcome: any` lets it list a reverted merge's review sessions and report `wrong-verdict` on them
([GW-SESSIONS-OUTCOME §Who may report](#who-may-report)).

#### The reaper's Role

The reaper reads a session's pod with a namespaced Role ([GW-SESSIONS-LIVENESS](#gw-sessions-liveness)); a namespace without it leaves a dead pod's session to its TTL. ⚖ So the deployed entries and the deployed Roles are checked against each other here, where a caller is granted. The alternative not taken is to find out from a slot that stays held.

Legend: `policy` = the deployed document `argocd/resources/agent-gateway/policy.json`, with the one change the cell names; `roles` = the manifest read for Roles; `missing?` = the namespaces, sorted, that a `callers` entry of `policy` runs in (the namespace of its ServiceAccount) or lists in `bind_namespaces`, and for which `roles` holds no `agent-gateway-session-pods` Role with `pods: get` bound to `agent-egress/agent-gateway` (`none` = every one has it); `argocd/resources/agent-gateway/rbac.yaml` holds that Role, bound so, in exactly `agent-coordinator`, `agent-runtime`, `circles`, `circles-agents`, `homelab`, `idp-agents`, `idp-iac`, `idp-system`, `openrouter-operator`, `oracle-agents`, `oracle-fleet`, `oracle-iac`, `platform-agents`, `sleep-agents`, `sleep-iac`, `sleep-tracking`, `snore-recorder` and `tara-reference`.

| description | world | policy | roles | missing? |
|---|---|---|---|---|
| the gateway may read pods in every namespace a deployed caller runs in or binds into ⚖ | policy-default | as deployed | argocd/resources/agent-gateway/rbac.yaml | none |
| a bind namespace without the Role is named | policy-default | the circles loop also binds circles-iac | argocd/resources/agent-gateway/rbac.yaml | circles-iac |

#### What the log says

A dispatch's log line names its caller as `caller=<username>`, never the presented token.

Legend: `lines?` = how many log lines of the call name the route (`—` = not counted); `holds?` = a
fragment some log line of the call holds; `never_holds?` = a value no line holds (`—` in `never_holds?` = none named).

| description | world | sequence | lines? | holds? | never_holds? |
|---|---|---|---|---|---|
| a dispatch line names the caller, never its token | policy-enforce | the platform loop admits | — | caller=system:serviceaccount:platform-agents:agentstack-loop | the presented token |
| an unauthenticated call is one line naming the route and the reason | policy-default | POST /sessions with no bearer | 1 | control-plane: admit unauthenticated (absent) — ADMITTED under control_plane_auth=observe | — |

#### Named gaps — auth

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a bind's ServiceAccount is not constrained per caller | the platform loop binds `{homelab, default}` | admitted, because the namespace is listed | an entry lists bind NAMESPACES only, so any pod SA in a listed namespace can be named; a per-caller ServiceAccount list is the next key if a listed namespace ever holds an SA that must not ride |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-AUTH.md"

</details>

### GW-SESSIONS-OUTCOME

*The consumer classifies its own output through `POST /sessions/{id}/outcome`; the gateway owns what it sees first-hand; one store, one
vocabulary* (operator ruling 2026-10-17, FU-270). `POST /sessions/{id}/outcome {class, subclass?,
evidence?}` is how a consumer says how its ride ended. The gateway can see a 429, a 401 or a cut
stream ([GW-SESSIONS-CAPACITY](#gw-sessions-capacity)), but not a review that returned no
verdict, or one that invented its findings — the 2026-10-17 free-model experiment
(`docs/spikes/gateway-free-models-2026-10-17/cells.tsv`) had both behind clean 200s. The caller
check is [GW-SESSIONS-AUTH](#gw-sessions-auth)'s with the DELETE rule: the admitting caller may
report. ⚖ A **[judge](../glossary.md#judge)** may report too: a `callers` entry with `outcome: any` may report on any
session of its `stacks`, which a later check (did the APPROVE hold?) needs, since the reviewer
cannot grade its own verdict. The key is optional and `own` by default, so an absent key grants
nothing extra. The deployed judge is `system:serviceaccount:agent-coordinator:outcome-judge`
(`argocd/resources/agent-gateway/policy.json`): the deploy-revert chain's judge step
(`agents/coordinator/deploy-revert-argo.yaml`, FU-270 (b)), which finds the review sessions of a
merge the chain reverted through `GET /sessions?task=` ([GW-SESSIONS-AUTH §A judge finds a task's
sessions](#a-judge-finds-a-tasks-sessions)) and reports `wrong-verdict` on each.

⚖ **When:** before release, and after release or expiry for the policy's `outcome_window_s`
(**86400 s**). The launcher reports before its DELETE; a judge reads a verdict's fate later, so a
pre-release-only rule would have no place for `wrong-verdict`. ⚖ **Once per reporter:** the same
class again is a replay (200, `replay: true`, nothing new stored); a different class from the same
reporter is 409 `outcome-conflict`; a judge's outcome is another reporter's and supersedes on
`GET` (`outcome` = the latest). The checks run in a fixed order: the caller (401 `caller-unauthenticated` / 403 / 503), the
id (404 `session-not-found`), owner or judge (403 `caller-not-owner`), the body (400), a judge-only class (403 `outcome-judge-only`), the
window (409 `outcome-window-closed`), the reporter's earlier class (409 `outcome-conflict`). A body that is not `{class, subclass?, evidence?}` — no `class`, or a key outside the three — is 400 `malformed-body`. `evidence` is any JSON of at most 4096 bytes — a larger one is 400 `malformed-body` — and an `evidence` or `subclass` value a [GW-REDACT](#gw-redact) pattern matches (a bearer value, `gws_…`, `sk-ant-oat…`, `sk-or-v1-…`, a JWT) is 400 `outcome-evidence-refused`, never stored.

**Rounds ≠ strikes** ([model-routing.md §The design's three rules](../../../docs/agents/model-routing.md#the-designs-three-rules)):
a logic failure, a reviewer's `CHANGES_REQUESTED` or CI red on the change, is a ROUND, owned by
the consumer's round counter. It is **no class here**, and saying one is 400
`outcome-class-unknown`. An infra or serving failure is a [STRIKE](../glossary.md#strike). A `class` outside the vocabulary — a round's name included — is 400 `outcome-class-unknown`.

#### The vocabulary — one home

`sessions.schema.json` `outcome.input.properties.class` (`enum` + `x-scope`) is the set; the code's
copy (`outcomes.py` `OUTCOME_CLASSES`) is pinned to it ([§One vocabulary, one view](#one-vocabulary-one-view)). **Scope** is the old router's rule
([model-routing.md §The strike ladder](../../../docs/agents/model-routing.md#the-strike-ladder)): a
**cell**-scoped (serving-shaped) strike excludes that (rail, model, provider) [cell](../glossary.md#cell) for
the task; a **model**-scoped one excludes the model on every rail for the task; a **harness**-scoped
one excludes the session's harness on every cell for the task ([GW-SESSIONS-RETRY §Harness-scoped strikes](#harness-scoped-strikes)). ⚖ Each new
class's scope is a judgment, marked.

| class | scope | who writes it | what it means |
|---|---|---|---|
| `clean` | — | consumer | the ride did its job; refutes the task's counted strikes on this cell / model |
| `harness-death` | model | consumer | the harness died (goose `-32602` and kin) |
| `auth-storm` | cell | consumer · **gateway** (an upstream 424 `upstream-auth`) | 401/403 from the serving upstream |
| `timeout` | cell | consumer · **gateway** (504, or a stream cut by a read timeout) | the completion timed out at the provider |
| `provider-5xx` | cell | consumer · **gateway** (an upstream 5xx relayed, 502 `upstream-unreachable`, or a pre-byte 2xx the dialect cannot read) | the provider failed |
| `no-pr` | model | consumer | the ride produced no artifact |
| `unknown` | model | consumer | an unclassified death |
| `turn-cap` | model | consumer | the ride died at a turn / output cap |
| `tool-loop` | cell | consumer | a cap death with zero tool-result progress |
| `no-verdict` | model ⚖ | consumer | a review ride ended without a verdict; the experiment's no-verdict behind an all-200 ride was the model's (nemotron on #2640: 16 × 200, then the 600 s cap) — the serving ones carry their own transport strike |
| `wrong-verdict` | model | **judge only** | the verdict did not hold under a later check — the experiment's judged-WRONG verdicts: inkling's APPROVE on #2640, cohere's on #2628 and #2635 |
| `invented-findings` | model ⚖ | consumer | a review cited defects the diff does not contain |
| `repetition` | model ⚖ | consumer | the model looped on its own output |
| `harness-gave-up` | cell ⚖ | consumer | the harness abandoned after the upstream kept failing (retries exhausted) — a serving shape |
| `stream-incomplete` | cell ⚖ | **gateway** (a 2xx with `incomplete` = `no-terminal` / `transport-error`) | the stream ended before its terminal event |
| `refused` | cell ⚖ | **gateway** (403 `upstream-refused`) | the upstream refused this model for this caller (OpenRouter's harness gate) |
| `harness-fault` | harness ⚖ | consumer | the harness failed on its own machinery and would fail the same way on any model: a config it did not honour, a permission it auto-rejected, a crash before its first model call (homelab#2867's dead opencode grant) |

#### The store

A strike is a row keyed **(stack, task, rail, model, provider, harness)** with its class, scope and
**source** (`outcome` = the consumer, `gateway` = a transport fact); `provider` is the serving
provider's slug on the openrouter rail ([GW-RAIL-OPENROUTER §Attribution](openai-chat.md#attribution--the-answer-names-the-cell)),
`''` where none was named — a cell-scoped class lands on the provider(s) the ride rode, a
model-scoped one carries none. `harness` is the session's harness, written on every strike. Only a
harness-scoped strike is matched on it. ⚖ At most one per
(session, class, source, provider): nine 502s on one ride are one `provider-5xx`, not nine — and a
failed-over ride strikes each provider it tried, one per cell. ⚖ A 429 writes
**no** strike: the cell cooldown is that fact's whole answer, and a rate limit says nothing about
this task. ⚖ A consumer's non-`clean` outcome after a session's LAST relayed upstream answer was a 429
is stored (`GET` shows it) and counts **no** strike: the gateway owns that transport fact first-hand,
and the 429 already latched or cooled the cell — a capacity death is no verdict on the model, cell or
harness. ⚖ So too for a refused model version ([GW-MODEL-REFUSAL](catalog-anthropic.md#gw-model-refusal)): a consumer's non-`clean` outcome on a session whose dispatched version was answered 404, and which got no 2xx on its family, is stored and counts **no** strike. The version is held already, and a strike would fall on the whole family for the task. A judge's outcome (`wrong-verdict`) is on the verdict, not the ride, and still counts; a canary
ride keeps its task strike by [GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary)'s ruling
(2026-10-22: the 429 withholds the cell's verdict only). ⚖ A pod that hung up (`client-closed`) writes none either: why it hung up is the
consumer's to say (unverified — no row). **A clean outcome refutes** the task's counted strikes on the same cell
(cell-scoped), the same model (model-scoped — the policy id and its [twins](../glossary.md#twin): two policy ids that name one model on two rails, as `opencode-go/deepseek-v4.1-flash` and `deepseek/deepseek-v4.1-flash`) and the same harness (harness-scoped): they stay as
history, with `refuted_at` set.
**A bare 2xx refutes nothing**: a provider serving badly behind HTTP 200 is exactly what a strike
routes around (the old router's refutation rule). ⚖ A clean outcome refutes cell strikes only on
the cells the ride rode CLEAN (the providers that served it a 2xx, and the model's own cell): a
provider the ride failed over from keeps its strike. `gateway_strikes_total{class,source}` counts
them ([GW-METRICS](metrics.md#gw-metrics)).

**Worlds** (the `world` column): `policy-enforce` for the caller rows, `policy-default` with the fake
upstream's behaviour after the `·` for the rest (there a report the row gives to the judge presents the
judge's token; every other call presents none). Legend, every table of this rule: `the judge` = the fixture caller with `outcome: any` whose `stacks` hold `platform`; `the worker session` =
the platform loop admitted `{platform, worker, task homelab-2700, round 1}` on the policy walk
(opencode, `opencode-go/deepseek-v4.1-flash`, harness opencode); a strike cell reads
`{rail, model, harness, class, scope, source}`, `none` = no counted strike on the task; `series?` =
the `gateway_strikes_total` series and its value (`—` = no strike was written, so no series is read).

#### Who may report

Legend: `reporter` = who presents its token (`no bearer` = none); `session` = whose outcome (`nope` =
an unknown id); `result?` = the 200 answer's `strike` as `{class, scope}`, or the error code.

| description | world | reporter | session | class_ | status? | result? |
|---|---|---|---|---|---|---|
| the admitting caller reports an outcome | policy-enforce | the platform loop | the worker session | no-verdict | 200 | strike {no-verdict, model} |
| another listed caller may not | policy-enforce | the specs reviewer | the worker session | no-verdict | 403 | caller-not-owner |
| a judge may report on a session it did not admit ⚖ | policy-enforce | the judge | the worker session | wrong-verdict | 200 | strike {wrong-verdict, model} |
| wrong-verdict is a judge's call ⚖ | policy-enforce | the platform loop | the worker session | wrong-verdict | 403 | outcome-judge-only |
| no bearer, under enforce | policy-enforce | no bearer | the worker session | no-verdict | 401 | caller-unauthenticated |
| an unknown id after the caller check | policy-enforce | the platform loop | nope | no-verdict | 404 | session-not-found |

#### What an outcome may say

Legend: `body` = the outcome body (`5000 × x` = a 5000-byte value); `sk-or-v1-…` (an OpenRouter key) is one of the [GW-REDACT](#gw-redact) patterns.

| description | world | body | status? | code? |
|---|---|---|---|---|
| a logic failure is not an outcome class | policy-default | class: changes-requested | 400 | outcome-class-unknown |
| a class outside the vocabulary | policy-default | class: flaky | 400 | outcome-class-unknown |
| a missing class | policy-default | {} | 400 | malformed-body |
| an unknown key | policy-default | class: no-verdict, verdict: APPROVE | 400 | malformed-body |
| a credential-shaped evidence value is refused ⚖ | policy-default | class: no-verdict, evidence: {log: auth sk-or-v1-FAKE0000} | 400 | outcome-evidence-refused |
| evidence over 4096 bytes ⚖ | policy-default | class: no-verdict, evidence: {log: 5000 × x} | 400 | malformed-body |

#### When

Legend: `sequence` = what happens before the report under test (`+3600 s` = seconds that pass after the
DELETE); `result?` = whether the outcome is stored, the replay, or the error code.

| description | world | sequence | status? | result? |
|---|---|---|---|---|
| an outcome before release is accepted | policy-default | report, the session active | 200 | stored |
| an outcome after release, inside the window ⚖ | policy-default | DELETE, +3600 s, report | 200 | stored |
| an outcome after the window | policy-default | DELETE, +86401 s, report | 409 | outcome-window-closed |
| the same outcome twice is a replay ⚖ | policy-default | report no-verdict twice | 200 | replay: true; one strike |
| a different outcome from the same reporter | policy-default | report no-verdict, then repetition | 409 | outcome-conflict |

#### The consumer's strike

Legend: `report` = the class the consumer reports.

| description | world | report | strike? | series? |
|---|---|---|---|---|
| a model-scoped class strikes the model | policy-default | no-verdict | {opencode, opencode-go/deepseek-v4.1-flash, opencode, no-verdict, model, outcome} | {class="no-verdict",source="outcome"} 1 |
| a serving-scoped class strikes the cell | policy-default | harness-gave-up | {opencode, opencode-go/deepseek-v4.1-flash, opencode, harness-gave-up, cell, outcome} | {class="harness-gave-up",source="outcome"} 1 |
| a harness-scoped class strikes the harness | policy-default | harness-fault | {opencode, opencode-go/deepseek-v4.1-flash, opencode, harness-fault, harness, outcome} | {class="harness-fault",source="outcome"} 1 |

#### The gateway's transport strike

Legend: `answered` = what the fake upstream answers the session's request (`× 3` = three requests;
`a stream` = a streaming request).

| description | world | answered | strike? | series? |
|---|---|---|---|---|
| the gateway writes its own transport class | policy-default · upstream-401 | upstream-401 | {opencode, opencode-go/deepseek-v4.1-flash, opencode, auth-storm, cell, gateway} | {class="auth-storm",source="gateway"} 1 |
| one transport strike per session and class ⚖ | policy-default · upstream-500 | upstream-500 × 3 | {opencode, opencode-go/deepseek-v4.1-flash, opencode, provider-5xx, cell, gateway} | {class="provider-5xx",source="gateway"} 1 |
| a 429 is a cooldown, not a strike ⚖ | policy-default · upstream-429 | upstream-429 | none | — |
| a read timeout is a transport strike | policy-default · upstream-slow | upstream-slow (504 upstream-timeout) | {opencode, opencode-go/deepseek-v4.1-flash, opencode, timeout, cell, gateway} | {class="timeout",source="gateway"} 1 |
| an unreachable upstream is a transport strike | policy-default · upstream-down | upstream-down (502 upstream-unreachable) | {opencode, opencode-go/deepseek-v4.1-flash, opencode, provider-5xx, cell, gateway} | {class="provider-5xx",source="gateway"} 1 |
| a policy refusal is a transport strike, not a rejected credential | policy-default · upstream-403-refused | upstream-403-refused (403 upstream-refused) | {opencode, opencode-go/deepseek-v4.1-flash, opencode, refused, cell, gateway} | {class="refused",source="gateway"} 1 |
| a cut stream is a transport strike | policy-default · upstream-stream-truncated | upstream-stream-truncated (a stream) | {opencode, opencode-go/deepseek-v4.1-flash, opencode, stream-incomplete, cell, gateway} | {class="stream-incomplete",source="gateway"} 1 |

#### After a relayed 429

Legend: `sequence` = the session's requests and the reports, in order (the consumer's, sent with no
caller token, unless the cell names the judge, who presents its own token); `strikes?` = the
task's counted strikes afterwards; `outcome?` = the class `GET /sessions/{id}` shows stored; `series?`
= the reported class's `gateway_strikes_total` series (each reported class's, where two reporters report).

| description | world | sequence | strikes? | outcome? | series? |
|---|---|---|---|---|---|
| a consumer outcome after a relayed 429 strikes nothing ⚖ | policy-default · upstream-429 | upstream-429, then the consumer reports unknown | none | unknown | {class="unknown",source="outcome"} 0 |
| a harness that gave up on a 429 strikes nothing ⚖ | policy-default · upstream-429 | upstream-429, then the consumer reports harness-gave-up | none | harness-gave-up | {class="harness-gave-up",source="outcome"} 0 |
| a 429 followed by a 2xx is no capacity death ⚖ | policy-default · upstream-429 | upstream-429, then upstream-ok on the same session, then the consumer reports unknown | {opencode, opencode-go/deepseek-v4.1-flash, opencode, unknown, model, outcome} | unknown | {class="unknown",source="outcome"} 1 |
| a judge's wrong-verdict after a relayed 429 still strikes ⚖ | policy-default · upstream-429 | upstream-429, then the judge reports wrong-verdict | {opencode, opencode-go/deepseek-v4.1-flash, opencode, wrong-verdict, model, outcome} | wrong-verdict | {class="wrong-verdict",source="outcome"} 1 |
| two reporters on one 429'd session: the consumer's unknown strikes nothing, the judge's wrong-verdict counts ⚖ | policy-default · upstream-429 | upstream-429, then the consumer reports unknown, then the judge reports wrong-verdict | {opencode, opencode-go/deepseek-v4.1-flash, opencode, wrong-verdict, model, outcome} | wrong-verdict | {class="wrong-verdict",source="outcome"} 1 · {class="unknown",source="outcome"} 0 |

#### After a refused model version

Legend: the session is a `reviewer`'s with harness `claude` on rail `anthropic`, model `claude/sonnet`, dispatched on `claude-sonnet-5-6` (the benched set holds sonnet 5.5 and 5.6); `sequence` as in [After a relayed 429](#after-a-relayed-429), each request as `<body model> → <status>`; `strikes?`, `outcome?`, `series?` as there.

| description | world | sequence | strikes? | outcome? | series? |
|---|---|---|---|---|---|
| a ride that died on a refused version strikes nothing ⚖ | policy-default · upstream-404 | claude-sonnet-5-6 → 404, then the consumer reports harness-death | none | harness-death | {class="harness-death",source="outcome"} 0 |
| a harness that went on with another version is judged as any ride ⚖ | policy-default · upstream-404 | claude-sonnet-5-6 → 404, claude-sonnet-5-5 → 200, then the consumer reports harness-death | {anthropic, claude/sonnet, claude, harness-death, model, outcome} | harness-death | {class="harness-death",source="outcome"} 1 |

#### Refutation

Legend: `sequence` = the session's requests and reports in order; `strikes?` = the counted strikes
afterwards; `refuted?` = the outcome answer's `refuted` count (`—` = no outcome was reported).

| description | world | sequence | strikes? | refuted? |
|---|---|---|---|---|
| a bare 2xx refutes nothing | policy-default · upstream-500 | upstream-500, then upstream-ok on the same session | {opencode, opencode-go/deepseek-v4.1-flash, opencode, provider-5xx, cell, gateway} | — |
| a clean outcome refutes the task's counted strikes | policy-default · upstream-500 | upstream-500, then the consumer reports clean | none | 1 |
| a clean outcome on another model refutes nothing there | policy-default | an earlier session of the task on opencode, tier heavy (opencode-go/claude-haiku-5-5, harness claude) reported no-verdict (counted); a standard-tier session of the task reports clean | {opencode, opencode-go/claude-haiku-5-5, claude, no-verdict, model, outcome} | 0 |
| a clean outcome after a 429 still refutes ⚖ | policy-default · upstream-429 | an earlier session's counted no-verdict on opencode-go/deepseek-v4.1-flash; this session upstream-429, then the consumer reports clean | none | 1 |
| a clean outcome on a twin refutes the model strike on the other rail's twin ⚖ | policy-default | an earlier session of the task on deepseek/deepseek-v4.1-flash and this session on opencode-go/deepseek-v4.1-flash both admitted; the earlier reports no-pr (counted, model-scoped); this session's consumer reports clean | none | 1 |

#### One vocabulary, one view

Legend: `sequence` as in §When; `result?` = the `outcome` object `GET /sessions/{id}` shows — `{class, subclass, reporter}`, `reporter` = the reporting caller's name, `null` for a report that presented no caller token (`policy-default` observes); on the vocabulary row, `sequence` = the two sets compared and `result?` = whether they are equal, by class and by scope.

| description | world | sequence | result? |
|---|---|---|---|
| GET shows the latest outcome | policy-default | report no-verdict (subclass rc=1), GET | outcome {class no-verdict, subclass rc=1, reporter null} |
| the code's vocabulary is the schema's | policy-default | OUTCOME_CLASSES vs outcome.input.properties.class (enum, x-scope) | equal, class and scope |

#### Strikes on the provider axis

World `policy-default · openrouter-endpoints` ([GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)):
a worker session on rail openrouter, `tier: heavy`, rides `deepseek/deepseek-v4.1-flash` pinned.
Legend: `ride` = how the providers answered the one ride (`served by deepinfra` = a 200 from the first
pinned provider; `deepinfra 500 → atlas-cloud 500 → morph 200` = two fail-overs); `report` = the
consumer's outcome (`—` = none); `strikes?` = the task's strikes as `(class, provider, refuted)`.

| description | world | ride | report | strikes? |
|---|---|---|---|---|
| a cell-scoped class lands on the provider the ride rode ⚖ | policy-default · openrouter-endpoints | served by deepinfra | harness-gave-up | (harness-gave-up, deepinfra, no) |
| a failed-over ride strikes each provider it tried, one per cell ⚖ | policy-default · openrouter-endpoints | deepinfra 500 → atlas-cloud 500 → morph 200 | — | (provider-5xx, deepinfra, no), (provider-5xx, atlas-cloud, no) |
| a clean ride refutes only the cells it rode clean ⚖ | policy-default · openrouter-endpoints | deepinfra 500 → atlas-cloud 500 → morph 200 | clean | (provider-5xx, deepinfra, no), (provider-5xx, atlas-cloud, no) |

#### Named gaps — outcome

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: the fleet view | the same class on ≥ 2 distinct tasks | per-task strikes only | the old router's pair cooldown / model nomination across tasks (`router.py:pair_cooldowns`) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-SESSIONS-OUTCOME.md"

</details>

### GW-CRED-RESOLVE

Under `POST /sessions`, a [credential ref](../glossary.md#credential-ref) (`namespace/name`) is resolved by reading the Secret through the gateway's
ServiceAccount (`/var/run/secrets/kubernetes.io/serviceaccount`). The read is a verdict in
three classes: **resolved** (the Secret exists, carries the label
`openrouter.teststuff.net/session-key=true`, and the rail's key is present), **definitive miss**
(404, 403, the label absent, the key absent — the ref is wrong), **transient** (5xx or the API
unreachable — nothing is known about the ref). Resolved values are cached 300 s; misses 20 s.
Per rail: `anthropic` → `stacks.<stack>.anthropic_ref`, key `AUTH_TOKEN`; `openrouter` →
`stacks.<stack>.openrouter_ref`, key `OPENROUTER_API_KEY`; `opencode` → the gateway's **own**
mounted Secret (`agent-egress/opencode-go-key`, key `api-key`, env `OPENCODE_GO_API_KEY`) — no
kube read, no per-stack ref; an empty mount (`OPENCODE_GO_API_KEY` unset) is a definitive miss. The precedent is the old proxy's `_resolve_ref` (homelab#1004
negative TTL, homelab#1620 transient class); RBAC is a Role per loop namespace granting `get`
on secrets to the gateway SA. A definitive miss skips the rail on admission (`defer
credential-unresolved` when it was the last) and refuses the data plane 401 `credential-unresolved`;
a transient is 503 `credential-transient` on both; `gateway_credential_resolve_total{rail,outcome}`
counts each verdict.

**Worlds** (the `world` column): [`policy-default`](../worlds/README.md#policy-worlds), with the fake upstream's behaviour after the `·` where the row sends a data-plane request; the Secret source is the worlds page's [credential source (`FakeSecrets`)](../worlds/README.md#the-credential-source-fakesecrets).

#### The read's verdict

A session admitted on the rail while the ref was good, then the Secret read changes. Legend:
`secret_read` = what the Secret source answers the ref once the good read's 300 s entry has expired (+301 s, as in [§The caches](#the-caches) "a positive entry expires"); `admission?` = the next admission
on that rail only (a `defer`'s `retry_after_s` is the policy's `defer_retry_s`, 60 in this world); `data_plane?` = the session's next data-plane request; `resolve_total?` = the
rail's `gateway_credential_resolve_total{outcome=…}` series.

| description | world | rail | secret_read | verdict? | admission? | data_plane? | resolve_total? |
|---|---|---|---|---|---|---|---|
| a labeled Secret with the rail's key (anthropic) | policy-default · upstream-ok | anthropic | 200, label true, AUTH_TOKEN present | resolved | dispatch | 200 | outcome=resolved ≥ 1 |
| a labeled Secret with the rail's key (openrouter) | policy-default · upstream-ok | openrouter | 200, label true, OPENROUTER_API_KEY present | resolved | dispatch | 200 | outcome=resolved ≥ 1 |
| the Secret is missing | policy-default · upstream-ok | openrouter | 404 | definitive | defer credential-unresolved, retry_after_s 60 | 401 credential-unresolved | outcome=definitive ≥ 1 |
| RBAC refuses the read | policy-default · upstream-ok | anthropic | 403 | definitive | defer credential-unresolved, retry_after_s 60 | 401 credential-unresolved | outcome=definitive ≥ 1 |
| the Secret exists but is unlabeled | policy-default · upstream-ok | anthropic | 200, no label | definitive | defer credential-unresolved, retry_after_s 60 | 401 credential-unresolved | outcome=definitive ≥ 1 |
| the Secret is labeled but the rail's key is absent | policy-default · upstream-ok | openrouter | 200, label true, only AUTH_TOKEN | definitive | defer credential-unresolved, retry_after_s 60 | 401 credential-unresolved | outcome=definitive ≥ 1 |
| the API server fails | policy-default · upstream-ok | anthropic | 503 | transient | 503 credential-transient | 503 credential-transient | outcome=transient ≥ 1 |
| the API server is unreachable | policy-default · upstream-ok | openrouter | connection refused / timeout | transient | 503 credential-transient | 503 credential-transient | outcome=transient ≥ 1 |

#### The Go key

Legend: `(no read)` = the Go key is the gateway's own mount, never a kube read; `env unset` = the
mount is empty.

| description | world | rail | secret_read | verdict? | admission? | data_plane? | resolve_total? |
|---|---|---|---|---|---|---|---|
| the Go key is the gateway's own mount | policy-default · upstream-ok | opencode | (no read) | resolved | dispatch | 200 | outcome=resolved ≥ 1 |
| the Go mount is empty | policy-default · upstream-ok | opencode | (no read), env unset | definitive | defer credential-unresolved, retry_after_s 60 | 401 credential-unresolved | outcome=definitive ≥ 1 |

#### The caches

Legend: `sequence` = the resolver's calls and the seconds that pass between them (`the ref missing` =
the openrouter Secret gone before the first resolve; `restored` = put back before the second); the resolver is asked for the stack `platform`, whose refs in this world are `openrouter_ref` = `platform-agents/platform-openrouter` and `anthropic_ref` = `platform-agents/claude-session`;
`kube_reads?` = the Secrets read, in order, by name.

| description | world | sequence | kube_reads? |
|---|---|---|---|
| a resolved ref is cached | policy-default | resolve openrouter, +299 s, resolve again | platform-openrouter |
| a positive entry expires | policy-default | resolve openrouter, +301 s, resolve again | platform-openrouter, platform-openrouter |
| a miss is cached briefly | policy-default | the ref missing: resolve openrouter, +19 s, resolve again | platform-openrouter |
| a miss expires fast | policy-default | the ref missing: resolve openrouter, +21 s (the ref restored), resolve again | platform-openrouter, platform-openrouter |
| a transient never poisons a stack's other rail ⚖ | policy-default | the anthropic ref transient: resolve anthropic, then resolve openrouter | claude-session, platform-openrouter |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CRED-RESOLVE.md"

</details>

### GW-REDACT

On every operation (`all`), no log line the gateway emits contains a credential value: a bearer value, a `gws_` token, an
`sk-ant-oat…` OAuth token, an `sk-or-v1-…` OpenRouter key (unverified — expected to be masked
like the bearer value), a JWT (the projected ServiceAccount token a pod presents to
[the env pull](#gw-sessions-pull)), or the Go key's value (unverified — expected to be masked
like the bearer value). The log formatter replaces any such substring with `<redacted>` before
the line is written, whatever the call site passed — the precedent is the old proxy's
`_looks_like_credential`. A ref or a model id is not a credential and is logged verbatim
(unverified — expected to be logged verbatim). A value a caller chose and nothing checked — a `stack`, a body's `model`, a URL's
id — is written quoted, its control characters escaped, so it cannot start a line of its own (the `stack` row
below; the others unverified — expected to be written the same).

**Worlds** (the `world` column): [`policy-default`](../worlds/README.md#policy-worlds), with the fake upstream's behaviour after the `·` where the row sends a data-plane request.

#### What the log holds, and never holds

Legend: `path` = the request path that writes the lines; `log_line_contains?` = a fragment some log
line of that path holds (a containment check — `…` stands for the session id the row's own admission
returned); `never_logged?` = fragments separated by `, `, none of which appears on any log line. For the `upstream-401` row, the upstream fake's 401 body is `invalid x-api-key sk-ant-oat-LEAK` (gateway/tests/conftest.py), so `LEAK`, `sk-ant-oat` and `invalid x-api-key` are fragments of the upstream body's text and none may appear on any log line; the lines these paths write: an upstream 401/403 on rail R is one line `upstream-auth <R> <upstream status>`, summarised, never the upstream body; an unknown inbound bearer on the data plane is logged as `session-unknown` with its value absent; a dispatch line holds `id=<session id>`; a successful pull holds `env pulled id=<session id> by <reviewed username>`; a refused pull logs its code `pull-identity-refused`; `⏎` = a newline, and `\n` its escaped form.

| description | world | path | log_line_contains? | never_logged? |
|---|---|---|---|---|
| an upstream 401 body is summarised, not copied | policy-default · upstream-401 | upstream-401 on openrouter | upstream-auth openrouter 401 | LEAK, sk-ant-oat, invalid x-api-key |
| a bad inbound header is logged by shape | policy-default | POST /openai/v1/chat/completions with Authorization: Bearer notatoken | session-unknown | notatoken |
| a dispatch line names the session id, never the token | policy-default | POST /sessions | id=… | gws_ |
| a pull line names the session and the identity, never either token | policy-default | a dispatch bound to platform-agents/agentstack-worker/fixer-1, then its pull with the pod's projected token, reviewing as that identity | env pulled id=… by system:serviceaccount:platform-agents:agentstack-worker | eyJ, gws_ |
| a caller's unchecked value is written quoted, on the line it belongs to | policy-default | POST /sessions of stack nope⏎forged | stack='nope\nforged' | ⏎forged |
| a refused pull never logs the presented token | policy-default | a pull whose token reviews as another ServiceAccount | pull-identity-refused | eyJ |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-REDACT.md"

</details>
