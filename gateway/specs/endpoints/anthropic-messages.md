---
id: EP-ANTHROPIC-MESSAGES
use-cases: [UC-1]
schema: anthropic-messages.schema.json
---
# POST /anthropic/v1/messages — the Anthropic Messages dialect, on any rail that speaks it

The data-plane path a `claude` harness rides ([UC-1](../use-cases/uc-1-worker-ride.md) step ③,
anthropic [dialect](../glossary.md#dialect)). Per request: the [session token](../glossary.md#session-token)
is resolved to a [session](../glossary.md#session) ([GW-CRED-BOUNDARY](#gw-cred-boundary)); the
body's `model` is checked against the session's model ([GW-MODEL-RESOLVE](#gw-model-resolve)); the
session's [rail](../glossary.md#rail) decides the upstream URL, the credential and the header
rewrites ([GW-RAIL-ANTHROPIC](#gw-rail-anthropic), [GW-RAIL-OPENCODE](#gw-rail-opencode),
[GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)); the upstream response streams back
**byte-unchanged** (SSE included); usage is recorded on the session best-effort. A store outage does
not end an admitted ride ([GW-STORE-OUTAGE](#gw-store-outage) — one home for both dialects). This page owns the
five requirements below; the OpenRouter rail's rows live on [openai-chat.md](openai-chat.md) and are
linked from the coupling table.

## Interface — the machine half

**[`anthropic-messages.schema.json`](anthropic-messages.schema.json)** holds the inbound
envelope the gateway inspects (`model`, `stream`, the auth and session headers), the response
contract (passthrough) and the error envelope; the service **imports it**. The Anthropic
Messages body itself is the vendor's — the gateway validates only what it reads.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-RAIL-ANTHROPIC](#gw-rail-anthropic) | `upstream.anthropic` (URL, auth, `anthropic-beta`), `output.complete` | `upstream-auth`, `upstream-unreachable`, `upstream-timeout` | v0 |
| [GW-RAIL-OPENCODE](#gw-rail-opencode) | `upstream.opencode` (URL, auth, session headers), `input.headers.x-opencode-session`, `input.headers.x-claude-code-session-id` | `upstream-auth`, `upstream-unreachable`, `upstream-timeout` | v0; the `upstream-timeout` row `🚧 WIP` (the `upstream-slow` world is clock-faked only) |
| [GW-MODEL-RESOLVE](#gw-model-resolve) | `input.body.model` | `model-not-session` | v0 — the ADR-096 ladder `⚑ gap` ([the ladder gaps](#gaps-the-adr-096-ladder)); the provider pin is [GW-RAIL-OPENROUTER §Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto)'s (homelab#2741 — no `:exacto`, not ported) |
| [GW-CRED-BOUNDARY](#gw-cred-boundary) | `input.headers.authorization`, `input.headers.x-api-key`, `upstream.*.auth` | `session-unknown`, `session-expired`, `session-released`, `credential-unresolved`, `credential-transient`, `upstream-auth`, `upstream-refused`, `upstream-edge-refused`, `header-refused` | v0; the codex rail's `upstream-auth` is still 502 (`⚑ gap`, [the codex rail's verdict](#gaps-the-codex-rails-verdict)) |
| [GW-STORE-OUTAGE](#gw-store-outage) | `errors.store-unavailable`; `openai-responses.schema.json` `errors.store-unavailable`; `sessions.schema.json` `errors.store-unavailable`; `health.schema.json` `output.store`; `metrics.schema.json` `families.gateway_store_outage`, `families.gateway_store_buffer_dropped_total` | `store-unavailable`, `credential-store-unavailable` | v0 — on this dialect, the openai dialect ([openai-chat.md](openai-chat.md)) and the codex rail's responses dialect ([openai-responses.md](openai-responses.md)); the control plane's store readers ([sessions.md](sessions.md)) |
| [GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter) (owned on openai-chat.md) | `upstream.openrouter` | `upstream-auth`, `upstream-unreachable` | linked — the anthropic-dialect cell is a verified row there |
| [GW-SESSIONS-RELEASE](sessions.md#gw-sessions-release) (owned on sessions.md) | `input.headers.authorization` | `session-expired`, `session-released` | linked |
| [GW-CRED-RESOLVE](sessions.md#gw-cred-resolve) (owned on sessions.md) | `upstream.*.auth` | `credential-unresolved`, `credential-transient` | linked |

## Flow overview

```mermaid
flowchart LR
  A["inbound auth\nBearer gws_… or x-api-key gws_…"] --> S{"a live session?"}
  S -->|unknown · released · expired| E1["401 typed"]
  S -->|credential unreadable| E2["401 credential-unresolved\n503 credential-transient"]
  S -->|the store does not answer| C["this pod's session cache —\n503 store-unavailable if it lacks the token"]
  C -->|cached, live| M
  S -->|resolved| M{"body.model = the session's model?"}
  M -->|no| E3["403 model-not-session"]
  M -->|yes| H["inbound auth stripped\nthe rail's credential injected"]
  H --> R{"the session's rail"}
  R -->|anthropic| RA["api.anthropic.com\nBearer AUTH_TOKEN · oauth beta added"]
  R -->|opencode| RO["opencode.ai/zen/go\nx-api-key · beta dropped · fixed UA"]
  R -->|openrouter| RR["openrouter.ai/api/v1\n(openai-chat.md)"]
  RA --> U["the upstream answers"]
  RO --> U
  RR --> U
  U -->|2xx| B["bytes unchanged · usage recorded\ncompleteness judged"]
  U -->|429| P["429 passthrough, retry-after kept"]
  U -->|401 · 403| X["424 upstream-auth · 403 upstream-refused\n403 upstream-edge-refused — no upstream body"]
  U -->|no connection · timeout| D["502 upstream-unreachable\n504 upstream-timeout"]
  click A href "#which-header-carries-the-session-token" "Which header carries the session token" _self
  click S href "#gw-cred-boundary" "GW-CRED-BOUNDARY" _self
  click E1 href "#a-session-that-can-no-longer-serve" "A session that can no longer serve" _self
  click E2 href "#a-session-that-can-no-longer-serve" "A session that can no longer serve" _self
  click C href "#gw-store-outage" "GW-STORE-OUTAGE" _self
  click M href "#gw-model-resolve" "GW-MODEL-RESOLVE" _self
  click E3 href "#the-bodys-model-against-the-sessions" "The body's model against the session's" _self
  click H href "#what-of-the-inbound-reaches-upstream" "What of the inbound reaches upstream" _self
  click R href "#gw-model-resolve" "GW-MODEL-RESOLVE — the wire id per rail" _self
  click RA href "#gw-rail-anthropic" "GW-RAIL-ANTHROPIC" _self
  click RO href "#gw-rail-opencode" "GW-RAIL-OPENCODE" _self
  click RR href "#gw-rail-anthropic" "GW-RAIL-OPENROUTER is owned on openai-chat.md; this rail's 501 is here" _self
  click U href "#the-subscription-upstream" "The subscription upstream" _self
  click B href "#what-a-2xx-carries-back-and-records" "What a 2xx carries back and records" _self
  click P href "#upstream-answers-that-are-not-a-2xx" "Upstream answers that are not a 2xx" _self
  click X href "#a-credential-verdict-against-a-refusal" "A credential verdict against a refusal" _self
  click D href "#a-go-answer-that-is-not-a-2xx" "A Go answer that is not a 2xx" _self
```

A request enters through the [credential boundary](#gw-cred-boundary) — the session token is
the only inbound credential, and it is stripped before anything leaves — then its body's model is
[resolved against the session](#gw-model-resolve), and the session's rail decides the upstream, the
credential and the header rewrites: the [subscription](#gw-rail-anthropic) or the
[Go rail](#gw-rail-opencode) here, the [OpenRouter rail](openai-chat.md#gw-rail-openrouter) on
its own page. Whatever the upstream answers comes back unchanged or typed: a 2xx byte for byte with
its [completeness judged](#stream-completeness-the-terminal-event-decides), a 429 as it is, a
401/403 as a [credential verdict or a refusal](#a-credential-verdict-against-a-refusal) with no
upstream body, a failed connection or a timeout as 502/504.

## Requirement index

Every requirement of this page, in reading order; the flow overview above links into it.

| Requirement | Section | Status |
|---|---|---|
| [GW-RAIL-ANTHROPIC](#gw-rail-anthropic) | the subscription rail | |
| [GW-RAIL-OPENCODE](#gw-rail-opencode) | the Go rail | the `upstream-timeout` row `🚧 WIP` (the `upstream-slow` world is clock-faked only) |
| [GW-MODEL-RESOLVE](#gw-model-resolve) | the model check | the ADR-096 ladder `⚑ gap` ([the ladder gaps](#gaps-the-adr-096-ladder)) |
| [GW-CRED-BOUNDARY](#gw-cred-boundary) | the credential boundary | the codex rail's `upstream-auth` is still 502 (`⚑ gap`, [the codex rail's verdict](#gaps-the-codex-rails-verdict)) |
| [GW-STORE-OUTAGE](#gw-store-outage) | a store outage, all three data-plane dialects and the control plane's store readers; readiness and `/metrics` through it | v0 |

## GW-RAIL-ANTHROPIC

The `anthropic` [rail](../glossary.md#rail) is the operator's Claude subscription: upstream
`https://api.anthropic.com/v1/messages`, credential `Authorization: Bearer <AUTH_TOKEN>` (the
OAuth token from the `claude-session` Secret the stack's `anthropic_ref` names — deployed: a Secret
in the platform namespace, `agent-egress/claude-session-<mainRepo>`, never one in a stack's namespace). claude-code sends the beta
`oauth-2025-04-20` only when IT holds the OAuth token; through the gateway it does not, so the
gateway **adds** `anthropic-beta: oauth-2025-04-20`, appended to any inbound beta list after its last entry, `,`-separated with no space (an entry already there is not repeated) (the old
proxy's `OAUTH_BETA` precedent). An inbound `x-api-key` never reaches upstream; every other inbound header the gateway does not rewrite is forwarded unchanged. The rail speaks the anthropic [dialect](../glossary.md#dialect)
only: an openai-dialect request on a session pinned here is 501 `dialect-unsupported-on-rail`, and
so is the models list. Upstream 429 passes through with its `retry-after`; an upstream 401 is 424 `upstream-auth`; an upstream 403 is 424
`upstream-auth`, 403 `upstream-refused` or 403 `upstream-edge-refused` by what its body says
([GW-CRED-BOUNDARY](#gw-cred-boundary)) with no upstream body; timeouts are connect 10 s / read
600 s (504 `upstream-timeout`); a connection that fails for any other reason — refused, DNS, TLS,
reset — is 502 `upstream-unreachable` (nothing reached the vendor; the request row is written, so a
dead upstream is visible on the session and in `gateway_requests_total{status="502"}`). The
connect-timeout half of `upstream-timeout` is unverified — expected to answer 504 like the read
half; the `upstream-slow` world fakes only the read.
Every call on the session writes one request row and adds 1 to the session's `requests`, whatever the upstream answered (a 429, a 401/403, no connection, a timeout).

**Stream completeness.** A 2xx is recorded **complete** only when its body reached its end: a
non-streamed body read to its last byte, a stream that carried its terminal event — `message_stop`
on this dialect (`data: [DONE]` on the openai one, [GW-RAIL-OPENROUTER](openai-chat.md#gw-rail-openrouter)),
seen through any `content-encoding` the gateway can decode. Otherwise the request row carries
`incomplete` = `no-terminal` (the body ended without it), `timeout` (a mid-stream read timeout;
the row's status is 504), `transport-error` (the connection broke mid-body) or `client-closed` (the
pod hung up), the session's `requests_incomplete` + 1, and
`gateway_requests_incomplete_total{rail,dialect,reason,traffic}` + 1 ([GW-METRICS](metrics.md#gw-metrics)).
A broken stream is never a clean 200 with 0 tokens. The bytes the pod got are unchanged either way.
The experiment's tap (2026-10-17) saw 8 opencode streams cut by the client mid-body; the old
record showed each as a 200.

**World: [`policy-default`](../worlds/README.md#policy-worlds)** — a reviewer session (harness
`claude`) on this rail, carrying `Authorization: Bearer <session token>`; the fake anthropic
upstream in the [behaviour](../worlds/README.md#upstream-behaviours-fake-upstreams) the `upstream`
column names. The canonical pair is
[`uc-1/anthropic-request.json`](../use-cases/uc-1/anthropic-request.json) →
[`anthropic-response.json`](../use-cases/uc-1/anthropic-response.json).

### The subscription credential and the header rewrites

Legend: `inbound` = the header the pod sends beside its session bearer (`(none)` = no extra
header; `<session token>` = the session token); `upstream_header?` = the same header as the
upstream received it (`(absent)` = it did not reach upstream; `<AUTH_TOKEN>` = the
`claude-session` Secret's key, never a value).

| description | upstream | inbound | upstream_header? |
|---|---|---|---|
| the credential is the OAuth token as a bearer | `upstream-ok` | `(none)` | `Authorization: Bearer <AUTH_TOKEN>` |
| no x-api-key reaches upstream | `upstream-ok` | `x-api-key: <session token>` | `x-api-key: (absent)` |
| the OAuth beta is added | `upstream-ok` | `(none)` | `anthropic-beta: oauth-2025-04-20` |
| the OAuth beta is merged, not replaced | `upstream-ok` | `anthropic-beta: interleaved-thinking-2025-05-14` | `anthropic-beta: interleaved-thinking-2025-05-14,oauth-2025-04-20` |
| the OAuth beta is never duplicated | `upstream-ok` | `anthropic-beta: oauth-2025-04-20` | `anthropic-beta: oauth-2025-04-20` |
| anthropic-version passes through | `upstream-ok` | `anthropic-version: 2023-06-01` | `anthropic-version: 2023-06-01` |
| the claude-code session id passes through | `upstream-ok` | `X-Claude-Code-Session-Id: 7b1e-uuid` | `X-Claude-Code-Session-Id: 7b1e-uuid` |
| the user agent passes through (`user_agent: forward`) ⚖ | `upstream-ok` | `User-Agent: claude-cli/2.1.281` | `User-Agent: claude-cli/2.1.281` |

### What a 2xx carries back and records

Legend: `stream` = the body's `stream` flag; `body?` = the answer's body against the upstream's
own answer to the same call (`the upstream bytes` = byte-identical, SSE included, same
content-type); `content_encoding?` = the answer's `content-encoding` (`(none)` = no header);
`recorded?` = the session's `requests · tokens_in · tokens_cache_read · tokens_cache_write ·
tokens_out` after the call — a non-streamed answer's from its `usage`, a stream's from its final
`message_delta` (the `message_start` input count), decoded through the content-encoding;
`input_tokens` already excludes the cache. `upstream-ok` answers `usage {input_tokens: 12, output_tokens: 7}`; `upstream-stream` and `upstream-stream-gzip` carry `message_start` `input_tokens: 23` and a final `message_delta` `output_tokens: 9`.

| description | upstream | stream | status? | body? | content_encoding? | recorded? |
|---|---|---|---|---|---|---|
| a messages call lands | `upstream-ok` | `false` | `200` | `the upstream bytes` | `(none)` | `1 · 12 · 0 · 0 · 7` |
| a streamed call streams | `upstream-stream` | `true` | `200` | `the upstream bytes` | `(none)` | `1 · 23 · 0 · 0 · 9` |
| cache classes are recorded apart | `upstream-ok-cached` | `false` | `200` | `the upstream bytes` | `(none)` | `1 · 12 · 300 · 40 · 7` |
| a gzipped stream still counts | `upstream-stream-gzip` | `true` | `200` | `the upstream bytes` | `gzip` | `1 · 23 · 0 · 0 · 9` |

### Upstream answers that are not a 2xx

Legend: `body?` as above, or `<code> envelope` = the gateway's error envelope with that code and
no upstream body; `retry_after?` = the answer's `retry-after` header (`(none)` = no header);
`requests?` = the session's `requests` after the call.

| description | upstream | status? | body? | retry_after? | requests? |
|---|---|---|---|---|---|
| a rate limit passes through | `upstream-429` | `429` | `the upstream bytes` | `30` | `1` |
| an upstream auth failure is typed and hidden | `upstream-401` | `424` | `upstream-auth envelope` | `(none)` | `1` |
| an unreachable upstream is typed | `upstream-down` | `502` | `upstream-unreachable envelope` | `(none)` | `1` |
| a read past 600 s is a typed timeout | `upstream-slow` | `504` | `upstream-timeout envelope` | `(none)` | `1` |

### The dialect this rail does not speak

Legend: `op` = the inbound call (`chat` = `POST /openai/v1/chat/completions`, `models` =
`GET /openai/v1/models`); `code?` = the error envelope's code; `upstream_calls?` = the requests
the upstream received.

| description | upstream | op | status? | code? | upstream_calls? |
|---|---|---|---|---|---|
| the openai dialect is not served on the subscription | `upstream-ok` | `chat` | `501` | `dialect-unsupported-on-rail` | `0` |
| the models list is not served on the subscription | `upstream-ok` | `models` | `501` | `dialect-unsupported-on-rail` | `0` |

### The subscription upstream

Legend: `op` = `messages` (`POST /anthropic/v1/messages`); `upstream_path?` = the path the
upstream received; `production_url?` = the URL the same call takes under the production default
(`ANTHROPIC_UPSTREAM` unset).

| description | upstream | op | upstream_path? | production_url? |
|---|---|---|---|---|
| the subscription upstream is api.anthropic.com/v1/messages | `upstream-ok` | `messages` | `/v1/messages` | `https://api.anthropic.com/v1/messages` |

### Stream completeness: the terminal event decides

Legend (a streamed call, `stream: true`): `requests_incomplete?` = the session's counter after the
call; `incomplete?` = the request row's `incomplete` (`(none)` = null, complete);
`incomplete_total?` = `gateway_requests_incomplete_total{rail="anthropic",dialect="anthropic",reason,traffic="real"}`
for the row's reason (`no-terminal` when the row is complete).

| description | upstream | requests_incomplete? | incomplete? | incomplete_total? |
|---|---|---|---|---|
| a stream that ends without message_stop is recorded incomplete | `upstream-stream-truncated` | `1` | `no-terminal` | `1` |
| a gzipped stream's message_stop is seen through the encoding | `upstream-stream-gzip` | `0` | `(none)` | `0` |

### Stream completeness: the pod hangs up

A pod that closes its connection after the first relayed chunk ends the stream on the gateway's
side: the request row records `client-closed`, whatever the upstream still had to send. Legend as
above; `client` = what the pod does with the answer (`closes after the first chunk` = it closes its
connection once the first relayed chunk arrived; on every other table of this rule the pod reads
the answer to its end).

| description | upstream | client | requests_incomplete? | incomplete? | incomplete_total? |
|---|---|---|---|---|---|
| the client going away mid-stream is recorded incomplete | `upstream-stream` | `closes after the first chunk` | `1` | `client-closed` | `1` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-RAIL-ANTHROPIC.md"

</details>

## GW-RAIL-OPENCODE

The `opencode` [rail](../glossary.md#rail) is the OpenCode Go subscription, served from the
gateway's own mounted key. Both [dialects](../glossary.md#dialect) are spoken: anthropic →
`https://opencode.ai/zen/go/v1/messages` with `x-api-key: <go key>`; openai →
`https://opencode.ai/zen/go/v1/chat/completions` with `Authorization: Bearer <go key>`;
`GET /openai/v1/models` → `https://opencode.ai/zen/go/v1/models`. `anthropic-beta` is **dropped**
on this rail. ⚖ **The User-Agent is the gateway's own** (`user_agent: fixed`, a per-rail policy key,
`fixed` by default). The caller's UA never reaches opencode.ai, whose edge judges client signatures:
it answered `Python-urllib` with a 403 block page and accepted `agent-gateway` (probed live from the
gateway pod, 2026-10-17). **Accept-Encoding is the client's** (every rail): the upstream answers in
the encoding the client asked for, and the bytes come back unchanged. A client that sent none is
sent upstream as `identity`, so it never gets a gzip body it did not ask for (the transport's own
default asked for gzip — a 2026-10-17 observation). The vendor routes by a session id and 400s
(`MissingSessionID`) without one — measured, not argued
([chainless-redesign.md §Proved on the wire, 2026-09-17](../../../docs/agents/chainless-redesign.md)):
either `X-Claude-Code-Session-Id` or `x-opencode-session` alone clears the gate and carries
prompt-cache affinity, so both pass through untouched. ⚖ A request carrying **neither** gets
`x-opencode-session: <gateway session id>` — a per-ride bucket, the granularity the 09-17 re-read
found correct (the credential-ref fallback bucketed too coarsely). The body's `model` is the
[wire id](../glossary.md#wire-id) — the policy id with `opencode-go/` removed
([GW-MODEL-RESOLVE](#gw-model-resolve)). A 429, a 401 and a failed connection are typed as on the
[subscription rail](#upstream-answers-that-are-not-a-2xx); the vendor's own 400 is relayed as it is.

**World: [`policy-default`](../worlds/README.md#policy-worlds)** — a session on this rail whose
harness speaks the call's dialect (`messages` → a claude reviewer pinned to the Go rail, `chat` /
`models` → an opencode worker), carrying `Authorization: Bearer <session token>`; the fake Go
upstream in the [behaviour](../worlds/README.md#upstream-behaviours-fake-upstreams) the `upstream`
column names. The canonical pair is beside the anthropic one under
[`uc-1/`](../use-cases/uc-1-worker-ride.md).

Legend for every table of this rule: `op` = the inbound call (`messages` =
`POST /anthropic/v1/messages`, `chat` = `POST /openai/v1/chat/completions`, `models` =
`GET /openai/v1/models`); `inbound` = the header(s) the pod sends beside its session bearer
(`Name: value` pairs, `;`-separated; `(none)` = no extra header; a value `(none)` = the client sent
no such header at all); `upstream_header?` = the same header(s) as the upstream received them
(`(absent)` = it did not reach upstream; `<OPENCODE_GO_API_KEY>` = the mounted Go key, never a
value; `<session id>` = the gateway's id for this session).

### The Go credential and the beta

| description | upstream | op | inbound | upstream_header? |
|---|---|---|---|---|
| the Go key rides as x-api-key on the anthropic dialect | `upstream-ok` | `messages` | `(none)` | `x-api-key: <OPENCODE_GO_API_KEY>` |
| no bearer reaches the Go anthropic endpoint | `upstream-ok` | `messages` | `(none)` | `Authorization: (absent)` |
| the Go key rides as a bearer on the openai dialect | `upstream-ok` | `chat` | `(none)` | `Authorization: Bearer <OPENCODE_GO_API_KEY>; x-api-key: (absent)` |
| anthropic-beta is dropped | `upstream-ok` | `messages` | `anthropic-beta: oauth-2025-04-20` | `anthropic-beta: (absent)` |

### The vendor's session id

| description | upstream | op | inbound | upstream_header? |
|---|---|---|---|---|
| the claude-code session id passes through alone | `upstream-ok` | `messages` | `X-Claude-Code-Session-Id: u1` | `X-Claude-Code-Session-Id: u1; x-opencode-session: (absent)` |
| the opencode session id passes through alone | `upstream-ok` | `chat` | `x-opencode-session: c1` | `x-opencode-session: c1; X-Claude-Code-Session-Id: (absent)` |
| both session headers pass through | `upstream-ok` | `messages` | `x-opencode-session: c1; X-Claude-Code-Session-Id: u1` | `x-opencode-session: c1; X-Claude-Code-Session-Id: u1` |
| no session header — the gateway supplies its session id ⚖ | `upstream-ok` | `messages` | `(none)` | `x-opencode-session: <session id>` |

### The client's signature and encoding

| description | upstream | op | inbound | upstream_header? |
|---|---|---|---|---|
| the caller's user agent is replaced by the gateway's own ⚖ | `upstream-ok` | `chat` | `User-Agent: Python-urllib/3.13` | `User-Agent: agent-gateway` |
| the client's Accept-Encoding passes through | `upstream-ok` | `chat` | `Accept-Encoding: gzip` | `Accept-Encoding: gzip` |
| no Accept-Encoding from the client is identity upstream ⚖ | `upstream-ok` | `chat` | `Accept-Encoding: (none)` | `Accept-Encoding: identity` |

### A call lands on the Go upstream

Legend: `upstream_path?` = the path the Go upstream received (the production default is
`https://opencode.ai/zen/go` + this path); `body?` = the answer's body against the upstream's own
answer to the same call (`the upstream bytes` = byte-identical, SSE included, same content-type);
`recorded?` = the session's `requests · tokens_in · tokens_cache_read · tokens_cache_write ·
tokens_out` after the call (the openai dialect's `prompt_tokens` / `completion_tokens`, a stream's
last chunk's `usage`).

| description | upstream | op | upstream_path? | status? | body? | recorded? |
|---|---|---|---|---|---|---|
| an anthropic-dialect call lands | `upstream-ok` | `messages` | `/v1/messages` | `200` | `the upstream bytes` | `1 · 12 · 0 · 0 · 7` |
| an openai-dialect call lands | `upstream-ok` | `chat` | `/v1/chat/completions` | `200` | `the upstream bytes` | `1 · 7 · 0 · 0 · 3` |
| the models list passes through | `upstream-ok` | `models` | `/v1/models` | `200` | `the upstream bytes` | `1 · 0 · 0 · 0 · 0` |
| a stream streams | `upstream-stream` | `chat` | `/v1/chat/completions` | `200` | `the upstream bytes` | `1 · 19 · 0 · 0 · 4` |

### A Go answer that is not a 2xx

Legend: `body?` as above, or `<code> envelope` = the gateway's error envelope with that code and
no upstream body; `retry_after?` = the answer's `retry-after` header (`(none)` = no header).

| description | upstream | op | status? | body? | retry_after? |
|---|---|---|---|---|---|
| a rate limit passes through | `upstream-429` | `messages` | `429` | `the upstream bytes` | `30` |
| an upstream auth failure is typed and hidden | `upstream-401` | `chat` | `424` | `upstream-auth envelope` | `(none)` |
| the vendor's MissingSessionID is passed through, not masked ⚖ | `upstream-400-missing-session` | `messages` | `400` | `the upstream bytes` | `(none)` |
| an unreachable upstream is typed | `upstream-down` | `messages` | `502` | `upstream-unreachable envelope` | `(none)` |
| a read past 600 s is a typed timeout | `upstream-slow` | `messages` | `504` | `upstream-timeout envelope` | `(none)` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-RAIL-OPENCODE.md"

</details>

## GW-MODEL-RESOLVE

A [session](../glossary.md#session) pins one model; **no caller names a model**. The body's
`model` is resolved against the session: it must name the session's model as the harness spells it — the wire id (on the anthropic rail, a member of the family, below); the policy spelling with its rail prefix is not the harness's and is refused, else 403 `model-not-session`, logged with the session id and both names. The
[wire id](../glossary.md#wire-id) sent upstream is the policy id with its rail prefix removed —
`opencode-go/x` → `x` on the Go rail; an openrouter id is already bare. ⚖ On the `anthropic` rail the policy names a family (`claude/sonnet`), and the session is dispatched on an exact version of it ([GW-MODEL-VERSION](catalog-anthropic.md#gw-model-version)) or, when none is known, on the bare alias the claude CLI resolves. The check there stays by **family**: a body passes when it names the bare alias or an id that starts with `claude-<alias>-` (`sonnet` and `claude-sonnet-4-6` for `claude/sonnet`). So a CLI, or a sub-agent, that uses another version of the family is served, never refused; the alternative, an exact check, would end a ride over a version difference. The body is forwarded **untouched** (the old proxy's "anthropic leg: model untouched", kept). ⚖ A rail may
declare `side_models` in [policy](../glossary.md#policy) — the families a harness's own side-calls
name regardless of the session's model: claude-code makes small calls on the haiku family
(`ANTHROPIC_SMALL_FAST_MODEL`'s default) under a sonnet session, so the anthropic rail admits the
session's family **and** `claude/haiku` (seat ruling, 2026-10-16); the key lives in policy because
no model id lives in code, and a rail that declares none (the Go rail today) keeps the exact check.
An absent `model` is filled with the wire id. The dispatch answer's `model` is the policy id — the
first id of the rail's derived list for the tier (the rail's last good derivation,
[GW-MODEL-TIERS](catalog.md#gw-model-tiers)) when nothing is struck or cooled
([tier](../glossary.md#tier)) — except on an entry canary, whose model is the catalog id the canary names
([GW-CATALOG-OR-CANARY](catalog.md#gw-catalog-or-canary) on openrouter,
[GW-CATALOG-CODEX-CANARY](catalog-codex.md#gw-catalog-codex-canary) on codex). The ADR-096 ladder — classes, label tiers — is
a gap ([below](#gaps-the-adr-096-ladder)); strikes and cooldowns are
[GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit)'s, and the provider pin is
[GW-RAIL-OPENROUTER §Selection](openai-chat.md#selection--the-gateways-own-evidence-never-exacto)'s
(present once the endpoint snapshot covers the session's model; `:exacto` is not ported — operator
2026-10-19).

**The deployed policy** (`argocd/resources/agent-gateway/policy.json`, the
`agent-gateway-policy` configMapGenerator's source) loads under the island's loader with the worlds'
shape — the [`policy-codex`](../worlds/README.md#policy-worlds) world's rails (`policy-default`'s
plus `codex`, the rail lit 2026-10-22, FU-270), `policy-default`'s roles, every rail's tiers
`light` / `standard` / `heavy` — and every anthropic id it names is **known**: every anthropic model and
side-model id is an id the [`policy-codex`](../worlds/README.md#policy-worlds) world's anthropic rail
names (`claude/haiku`, `claude/sonnet`, `claude/opus`, `claude/fable`), so a family reaches the
deployed policy only after a world names it; ⚖ no opencode, openrouter or codex id is checked against
a committed candidate set — none is committed since homelab#3309: the admission walks
the [tier evidence](../glossary.md#tier-evidence)'s runtime derivation
([GW-MODEL-TIERS](catalog.md#gw-model-tiers)), whose candidates are the gateway's own catalog reads
on the priced rails and on `codex`; the priced rails' lists order nothing and leave
the deployed policy in the Goal's post-launch step ([homelab#3305](https://github.com/teststuffstash/homelab/issues/3305)). The opencode rail's
`max_sessions` is 3, the Go rail's concurrency bound: the old proxy's model table declared it
(`rails.opencode-go.concurrency`), and the deployed policy declares it now.

⚖ The known anthropic ids are the `policy-codex` world's, the world this paragraph already takes the
rails from. The alternatives not taken: a check of the `claude/<alias>` shape alone, which passes a
misspelled family (`claude/sonet`) that the claude CLI cannot resolve; and a list file of known ids,
which would be a second home for the ids. The old proxy's model table held this set; it retires with
the old proxy (homelab#4822).

**World: [`policy-default`](../worlds/README.md#policy-worlds)**, every fake upstream at
`upstream-ok`; a session's (rail, policy model) pair is reached through the admission that lands
there ([`policy-default`'s roles](../worlds/README.md#policy-worlds)).

### The body's model against the session's

Legend: `session_model` = the policy id the session pins (the dispatch answer's `model`);
`body_model` = the body's `model` (`(absent)` = no key); `code?` = the error envelope's code
(`(none)` on a 200); `upstream_model?` = the `model` the upstream received (`(no upstream call)` on
a refusal); a body names the session's model by its wire id; the prefixed policy id does not name it.

| description | rail | session_model | body_model | status? | code? | upstream_model? |
|---|---|---|---|---|---|---|
| the Go wire id is the policy id without its prefix | `opencode` | `opencode-go/deepseek-v4.1-flash` | `deepseek-v4.1-flash` | `200` | `(none)` | `deepseek-v4.1-flash` |
| the openrouter wire id is the policy id itself | `openrouter` | `deepseek/deepseek-v4-flash` | `deepseek/deepseek-v4-flash` | `200` | `(none)` | `deepseek/deepseek-v4-flash` |
| an absent model is filled | `opencode` | `opencode-go/deepseek-v4.1-flash` | `(absent)` | `200` | `(none)` | `deepseek-v4.1-flash` |
| a different model is refused | `opencode` | `opencode-go/deepseek-v4.1-flash` | `claude-haiku-5-5` | `403` | `model-not-session` | `(no upstream call)` |
| the policy spelling is not the wire spelling ⚖ | `opencode` | `opencode-go/deepseek-v4.1-flash` | `opencode-go/deepseek-v4.1-flash` | `403` | `model-not-session` | `(no upstream call)` |
| a Go-rail claude id is exact, not family | `opencode` | `opencode-go/claude-haiku-5-5` | `claude-haiku-5-5` | `200` | `(none)` | `claude-haiku-5-5` |
| a Go-rail claude id refuses a dated sibling | `opencode` | `opencode-go/claude-haiku-5-5` | `claude-sonnet-4-5` | `403` | `model-not-session` | `(no upstream call)` |

### The anthropic rail's family check and the side-call families

Legend as above; on the anthropic rail `upstream_model?` is the body's own spelling, untouched.

| description | rail | session_model | body_model | status? | code? | upstream_model? |
|---|---|---|---|---|---|---|
| an anthropic alias matches its family ⚖ | `anthropic` | `claude/haiku` | `claude-haiku-4-5` | `200` | `(none)` | `claude-haiku-4-5` |
| an anthropic alias refuses another family | `anthropic` | `claude/sonnet` | `claude-opus-4-1` | `403` | `model-not-session` | `(no upstream call)` |
| a bare alias in the body matches ⚖ | `anthropic` | `claude/sonnet` | `sonnet` | `200` | `(none)` | `sonnet` |
| a claude-code haiku side-call under a sonnet session is admitted ⚖ | `anthropic` | `claude/sonnet` | `claude-haiku-4-5` | `200` | `(none)` | `claude-haiku-4-5` |
| a bare haiku side-call under a sonnet session is admitted ⚖ | `anthropic` | `claude/sonnet` | `haiku` | `200` | `(none)` | `haiku` |
| a side-call family is policy, not code: the Go rail declares none | `opencode` | `opencode-go/claude-haiku-5-5` | `claude-haiku-4-5` | `403` | `model-not-session` | `(no upstream call)` |

### The dispatch answer names the policy id

One `POST /sessions` per role (stack `platform`, the role's default tier and harness), on a store
with nothing struck or cooled. Legend: `policy` = the role's `rails` · its tier · that tier's list on the first rail (a list's head is taken); `rail?` / `model?` = the dispatch answer's `rail` and `model`.

| description | role | policy | rail? | model? |
|---|---|---|---|---|
| a worker lands on the Go rail's standard model | `worker` | `[opencode, openrouter] · standard · opencode-go/deepseek-v4.1-flash` | `opencode` | `opencode-go/deepseek-v4.1-flash` |
| a reviewer lands on the subscription's heavy list, first id | `reviewer` | `[anthropic, opencode] · heavy · [claude/sonnet, claude/opus]` | `anthropic` | `claude/sonnet` |
| a coordinator lands on the subscription's standard model | `coordinator` | `[anthropic, opencode] · standard · claude/sonnet` | `anthropic` | `claude/sonnet` |
| a responder lands on the subscription's standard model | `responder` | `[anthropic, opencode] · standard · claude/sonnet` | `anthropic` | `claude/sonnet` |
| a retro lands on the subscription's heavy list, first id | `retro` | `[anthropic, openrouter] · heavy · [claude/sonnet, claude/opus]` | `anthropic` | `claude/sonnet` |
| a prober lands on the subscription's light model | `prober` | `[anthropic] · light · claude/haiku` | `anthropic` | `claude/haiku` |
| a researcher lands on openrouter's heavy model | `researcher` | `[openrouter, anthropic] · heavy · deepseek/deepseek-v4.1-flash` | `openrouter` | `deepseek/deepseek-v4.1-flash` |

### The policy is the only home of a model id

Legend: `policy_document` = the policy world read; `leaked_ids?` = the policy's model ids (full,
and bare of their rail prefix) found anywhere under `src/` (`(none)`).

| description | policy_document | leaked_ids? |
|---|---|---|
| no model id from the policy appears in src/ | `policy-default` | `(none)` |

### The anthropic body is forwarded untouched

Legend: `body_model` = the body's `model` (a raw, indented JSON body on a prober session);
`upstream_body?` = the bytes the upstream received against the bytes the pod sent (`the inbound
bytes` = identical).

| description | rail | body_model | upstream_body? |
|---|---|---|---|
| the anthropic body is forwarded byte-untouched | `anthropic` | `claude-haiku-4-5` | `the inbound bytes` |

### The deployed policy

Legend: `policy_document` = the deployed document, relative to the repo root; `shape?` = its
rails, roles and tiers against the worlds' (`the worlds' shape` as the prose above states it);
`unknown_ids?` = the deployed anthropic model and side-model ids that the `policy-codex` world's
anthropic rail does not name (`(none)`; the rail names an id when one of its `models` lists or its
`side_models` holds it); `opencode_max_sessions?` = `rails.opencode.max_sessions` (3).

| description | policy_document | shape? | unknown_ids? | opencode_max_sessions? |
|---|---|---|---|---|
| the deployed policy loads under the island's loader, every anthropic id known ⚖ | `argocd/resources/agent-gateway/policy.json` | `the worlds' shape` | `(none)` | `3` |

### Gaps: the ADR-096 ladder

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a per-task deny list | claim `modelDeny` names the session's model | dispatched anyway | the claim's `modelDeny` projection into the policy |
| ⚑ gap: a mid-session model change | a strike on this session | the same model until release | strikes / cooldowns / the pair hold |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-MODEL-RESOLVE.md"

</details>

## GW-CRED-BOUNDARY

Pods never see a real key. Inbound, the only credential is the
[session token](../glossary.md#session-token) — `Authorization: Bearer gws_…` or
`x-api-key: gws_…` (claude-code sends the former through `ANTHROPIC_AUTH_TOKEN`; some SDKs the
latter); when both are sent the bearer is consulted ⚖. The inbound auth header **never** reaches
upstream; the upstream credential is injected from the session's rail
([GW-CRED-RESOLVE](sessions.md#gw-cred-resolve)) — on the openrouter rail as `Authorization: Bearer <OPENROUTER_API_KEY>` — and hop-by-hop headers are stripped; every other inbound header the gateway does not rewrite is forwarded unchanged. An
unknown token, or no session token at all, is 401 `session-unknown`; an expired one 401 `session-expired`; a released one 401 `session-released`; a resolvable session whose credential
cannot be read is 401 `credential-unresolved` (definitive) or 503 `credential-transient`.
Upstream 401/403 never relays its body — a key hint never crosses back — and is told apart by
what it says (the body is read, never forwarded): a 401, or a 403 whose error names a credential
reason (`type` `authentication_error` / `permission_error`, `code` `api_key_expired` /
`invalid_api_key` / …), is **424 `upstream-auth`**: the
rail credential is bad, and the [admission](sessions.md#gw-sessions-capacity) skips
that credential until a 2xx on it or a new value. ⚖ 424 (Failed Dependency), not 502: the pinned
harnesses retry 5xx with backoff (opencode retried the expired Go key's 502 nine times in the
2026-10-17 experiment, `docs/spikes/gateway-free-models-2026-10-17/cells.tsv`), and they retry
neither 424 nor 403 — a dead credential must end the ride, not stall it. A 403 whose JSON error object names no credential reason is a
**policy refusal**: **403 `upstream-refused`**, and the credential is untouched. ⚖ The observed one
is OpenRouter's harness gate (`… is only available on agentic harnesses`, `failed_routing_step:
Gate Free Endpoints by Agentic Harness`): the model refused this caller, and the key is fine.
⚖ A 403 with **no readable JSON error object**, such as an HTML block page or Cloudflare's
`error code: 1010`, is an **edge refusal**: **403 `upstream-edge-refused`**. A proxy in front of
the vendor judged THIS request's client signature, so the refusal is scoped to that request, never
rail-wide, and the credential is untouched. The 2026-10-17 defect: a `Python-urllib` caller's 403
1010 was read as a credential verdict (the old "unreadable 403 = credential" rule) and self-latched
the Go rail until a restart.
The boundary also runs outward: a credential-shaped value (the [GW-REDACT](sessions.md#gw-redact)
patterns) in any header the gateway does not own is 502 `header-refused` before any upstream
call — the old proxy's FU-251 tripwire; a harness that smuggles a real key in a vendor header
never gets it past this hop.

**World: [`policy-default`](../worlds/README.md#policy-worlds)** — unless a `rail` column says
otherwise, a goose worker's session on the openrouter rail (`POST /openai/v1/chat/completions`);
`<A>` and `<B>` are the session tokens of two such sessions A and B; the fake upstream in the
[behaviour](../worlds/README.md#upstream-behaviours-fake-upstreams) the `upstream` column names.

### Which header carries the session token

Legend: `authorization` / `x_api_key` = the two inbound auth headers (`(none)` = not sent);
`code?` = the error envelope's code (`(none)` on a 200); `served?` = which session's `requests`
counted the call (`(none)` = neither).

| description | upstream | authorization | x_api_key | status? | code? | served? |
|---|---|---|---|---|---|---|
| a bearer session token | `upstream-ok` | `Bearer <A>` | `(none)` | `200` | `(none)` | `A` |
| an x-api-key session token | `upstream-ok` | `(none)` | `<A>` | `200` | `(none)` | `A` |
| the bearer is consulted first ⚖ | `upstream-ok` | `Bearer <A>` | `<B>` | `200` | `(none)` | `A` |
| no credential | `upstream-ok` | `(none)` | `(none)` | `401` | `session-unknown` | `(none)` |
| a token nobody minted | `upstream-ok` | `Bearer gws_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA` | `(none)` | `401` | `session-unknown` | `(none)` |
| a real-looking key is not a session | `upstream-ok` | `Bearer sk-or-v1-FAKEFAKEFAKE` | `(none)` | `401` | `session-unknown` | `(none)` |

A real-looking key never reaches upstream and is logged as `session-unknown` with its value absent.

### A session that can no longer serve

Session A's bearer on every row. Legend: `state` = what happened to session A before the call
(`released` = `DELETE /sessions/{id}`; `expired` = the clock past `expires_at`; `credential ref a
definitive miss` = its rail credential's Secret gone; `credential read transient` = the kube API
failing on that ref).

| description | upstream | state | status? | code? |
|---|---|---|---|---|
| a released session's token | `upstream-ok` | `released` | `401` | `session-released` |
| an expired session's token | `upstream-ok` | `expired` | `401` | `session-expired` |
| a session whose credential went away | `upstream-ok` | `credential ref a definitive miss` | `401` | `credential-unresolved` |
| a session whose credential read is failing | `upstream-ok` | `credential read transient` | `503` | `credential-transient` |

### What of the inbound reaches upstream

Legend: `inbound` = the header(s) the pod sends beside `Authorization: Bearer <session token>`
(`Name: value` pairs, `;`-separated; `(none)` = the bearer alone); `upstream_header?` = the same
header(s) as the upstream received them (`(absent)` = it did not reach upstream; `(the gateway's
own)` = the gateway's HTTP client's value, never the pod's; `<OPENROUTER_API_KEY>` = the stack
key's Secret key, never a value); a header the expected cell names that `inbound` does not (`Transfer-Encoding`) is one the pod did not send, and the upstream received none either. No `gws_` token reaches upstream on any row.

| description | upstream | inbound | upstream_header? |
|---|---|---|---|
| the inbound bearer is stripped | `upstream-ok` | `(none)` | `Authorization: Bearer <OPENROUTER_API_KEY>` |
| the inbound x-api-key is stripped | `upstream-ok` | `x-api-key: <session token>` | `x-api-key: (absent)` |
| hop-by-hop headers are stripped | `upstream-ok` | `Connection: close; Keep-Alive: timeout=5; TE: trailers; Trailer: x; Upgrade: h2c; Proxy-Authorization: Basic x` | `Connection: (the gateway's own); Keep-Alive: (absent); TE: (absent); Trailer: (absent); Upgrade: (absent); Proxy-Authorization: (absent); Transfer-Encoding: (absent)` |
| content-type passes through | `upstream-ok` | `Content-Type: application/json` | `Content-Type: application/json` |
| an unknown vendor header passes through | `upstream-ok` | `x-foo: bar` | `x-foo: bar` |

### A credential-shaped vendor header

Legend: `inbound` as above; `code?` = the error envelope's code; `upstream_calls?` = the
requests the upstream received.

| description | upstream | inbound | status? | code? | upstream_calls? |
|---|---|---|---|---|---|
| a credential-shaped value in a vendor header is refused | `upstream-ok` | `x-foo: Bearer sk-ant-oat-x` | `502` | `header-refused` | `0` |

### An upstream 401 or 403 never relays its body

Legend: `upstream_body_relayed?` = whether the answer's body is the upstream's own (`no` = the
gateway's envelope, no credential value in it); `log_line_prefix?` = how the one `upstream-auth`
log line starts (`upstream-auth <rail> <upstream status>`, summarised — never the body).

| description | upstream | status? | code? | upstream_body_relayed? | log_line_prefix? |
|---|---|---|---|---|---|
| an upstream 401 never leaks | `upstream-401` | `424` | `upstream-auth` | `no` | `upstream-auth openrouter 401` |
| an upstream 403 naming a credential reason is the same class | `upstream-403` | `424` | `upstream-auth` | `no` | `upstream-auth openrouter 403` |

### A credential verdict against a refusal

Legend: `rail` = the session's rail (a goose worker's); `upstream-401-key-expired` = the Go
vendor's live `api_key_expired` answer; `upstream-403-refused` = OpenRouter's harness gate;
`upstream-403-edge` = `text/plain` `error code: 1010`; `upstream-403-html` = an HTML block page
(what opencode.ai's edge answered `Python-urllib`, probed live); `credentials_rejected?` =
`gateway_credentials_rejected{rail}` after the call (`1` = the rail's credential is skipped by
admission); `upstream_body_relayed?` as above (`no` = neither the gate text nor the routing step
nor the block page crosses back).

| description | rail | upstream | status? | code? | credentials_rejected? | upstream_body_relayed? |
|---|---|---|---|---|---|---|
| an expired key is a credential verdict ⚖ | `opencode` | `upstream-401-key-expired` | `424` | `upstream-auth` | `1` | `no` |
| a policy refusal is not a credential verdict ⚖ | `openrouter` | `upstream-403-refused` | `403` | `upstream-refused` | `0` | `no` |
| an edge's error-code 403 is not a credential verdict ⚖ | `opencode` | `upstream-403-edge` | `403` | `upstream-edge-refused` | `0` | `no` |
| an edge's HTML 403 is not a credential verdict | `opencode` | `upstream-403-html` | `403` | `upstream-edge-refused` | `0` | `no` |

> Tombstone (removed by the data-plane migration PR; one cycle): ~~a refusal's body is not
> relayed either~~ — carried now by the `upstream_body_relayed?` cell of "a policy refusal is not
> a credential verdict ⚖" (above).

### Gaps: the codex rail's verdict

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: the codex rail's upstream-auth | an upstream 401/403 on the dark codex rail | 502 `upstream-auth` ([GW-RAIL-CODEX](openai-responses.md#gw-rail-codex)), no rejection mark | the codex rail's own lifecycle owns its credential verdicts (GW-CODEX-OAUTH); aligning its status waits on that rail leaving dark |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-CRED-BOUNDARY.md"

</details>

## GW-STORE-OUTAGE

A [store outage](../glossary.md#store-outage) — the store does not answer: on Postgres no connection
can be opened, the one in use broke or the server cannot serve ([§What counts as an outage](#what-counts-as-an-outage); a CNPG switchover's write gap was 16–17 s,
`docs/postgres.md`), on SQLite the file cannot be read or written — does not end a ride already
admitted (Goal homelab#4465 pin 6). This holds on every data-plane dialect, this page's
`POST /anthropic/v1/messages`, [openai-chat.md](openai-chat.md)'s `POST /openai/v1/chat/completions` and
the codex rail's `POST /openai/v1/responses` ([openai-responses.md](openai-responses.md)) — one home here,
the codex rail's own facts in [§The codex rail through an outage](#the-codex-rail-through-an-outage). Each
gateway pod keeps three things of its own:

- **the session cache** — every session row a data-plane request of this pod read from the store,
  keyed by its token's hash, kept until the row's `expires_at`; a release this pod performs (`DELETE`,
  superseded, pod-gone) replaces it with the released row, and a token this pod replaces
  ([GW-SESSIONS-PULL §Codex token re-read](sessions.md#codex-token-re-read)) leaves it — a replacement another pod
  performed is not seen, as a release is not. During an outage a request is
  authorised from it as [GW-CRED-BOUNDARY](#gw-cred-boundary) authorises from the store: a live row
  rides, a released one is 401 `session-released`, an expired one 401 `session-expired`. A release another pod performed during the
  outage is not seen ⚖ (the alternative, refusing every cached row, ends every ride the outage
  touches): a session revoked on the other replica keeps riding on this one until the outage ends —
  never past its own `expires_at` (the policy's `session_ttl_s`) — the worst case for whoever revokes a
  token during an incident;
- **the request buffer** — the request row and its session's counter update that the store could not
  take, held in memory in arrival order and written in that order once the store answers, each row
  at most once (a row the store already holds — its commit landed before the connection broke — is
  not written again). It is bounded at **10 000 rows** ⚖ (~a week of today's ~1,260 requests a day,
  ~2 MB; the alternatives: unbounded, which grows the pod for as long as an outage lasts, or ~100,
  which loses rows in a busy hour's outage); past the bound the oldest row is dropped, one `WARNING`
  line names it and `gateway_store_buffer_dropped_total` counts it
  ([GW-METRICS](metrics.md#gw-metrics)). While any row waits, a new request row queues behind it,
  never written ahead of it, and the loop writes the buffer whether the flag is set or not. A row the
  store refuses for a reason that is not an outage (a defect in the row, not a store that does not
  answer) is retried on the next passes and dropped after its third failed flush — the pass that drops it goes on to write the rows behind it —, logged and counted
  the same ⚖ (the alternative, retrying it forever, leaves the flag — and every admission's defer — set
  for good behind one bad row). A pod that ends during an outage loses its unflushed rows ⚖
  (accepted by the Goal: the alternative is a durable local queue — the volume two replicas exist to
  shed);
- **the outage flag** — set by the first data-plane or admission store call that finds the store not
  answering (one `WARNING` line per outage), cleared once the buffer is empty and the store answered.
  While it is set no data-plane request and no admission calls the store at all ⚖ (the alternative,
  trying the store on every request, stalls every open stream behind each failed connect); a loop of
  the pod's own tries the store every 5 s (unverified — expected to run the flush every 5 s), writing the buffer, and one `INFO` line ends the outage.

<a id="what-counts-as-an-outage"></a>**What counts as an outage.** On Postgres an error is an outage when the server
cannot serve, never when it refuses one statement:

| the error | read as |
|---|---|
| no connection can be opened (its schema step included: unverified — no row drives a failing one), or the one in use is closed or broken | an outage |
| no SQLSTATE, and psycopg raises it as an `OperationalError` or an `InterfaceError` (the latter unverified — no row drives it): its own word on the connection | an outage |
| no SQLSTATE, and any other class — a `DataError`: a parameter psycopg cannot send, such as a text with a NUL | a refused statement |
| SQLSTATE class 08, connection exception (unverified — no row drives it) | an outage |
| class 53, insufficient resources: the disk full; out of memory, too many connections (these two unverified — no row drives them) | an outage ⚖ |
| class 57, operator intervention: a shutdown, a cancelled statement; a server not accepting connections yet (unverified — no row drives it) | an outage ⚖ |
| severity `FATAL` or `PANIC`, whatever its SQLSTATE and whatever exception psycopg files it under (`PANIC` unverified — no row drives it): the server ends the session with it | an outage |
| any other class — 54 (a limit exceeded by the statement); 22 (data), 23 (constraint), 42 (syntax or access), 58 (a system error, such as a failed read or write of a file) and the rest (unverified — no row drives them) | a refused statement |

An outage drops the connection; the next call opens a new one. A refused statement fails the call that made it and
nothing else: the connection is kept, the flag stays as it was, and an admission that meets it answers 500 and admits
nothing ([§A statement the server refuses](#a-statement-the-server-refuses)). ⚖ Classes 53 and 57 are the server's
state, not the statement's fault, so request rows wait in the buffer through a full disk (the alternative, a
connection failure only, fails them). Class 57 is taken whole, a cancelled statement included (the alternative,
telling its codes apart, gains nothing while no caller can cancel one).

A session this pod never served — its cache has no row for the token — answers **503
`store-unavailable`** with `retry-after: 5` (the loop's interval) ⚖: without the store the token may
well be live (the other replica admitted it, or served it until it went away), and the harnesses retry
a 503; the alternative, 401 `session-unknown` as for any unknown token, would end that ride for good.
For the same reason a token nobody minted answers the same 503 during an outage — the two cannot be
told apart without the store. A request with no `gws_` token is 401 `session-unknown` as always.
The request's other store writes — a strike ([GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome)),
a capacity mark ([GW-SESSIONS-CAPACITY](sessions.md#gw-sessions-capacity)), a canary's throttle — and
the openrouter provider plan's reads are skipped during an outage, the request riding unpinned ⚖
(dropped, never buffered: those facts steer later admissions, and a replay after the outage would
judge a window that has moved on; the alternative, buffering them beside the request rows). An
admission during an outage answers the typed defer `store-unavailable`
([GW-SESSIONS-ADMIT §An admission while the store does not answer](sessions.md#an-admission-while-the-store-does-not-answer)).

<a id="the-codex-rail-through-an-outage"></a>**The codex rail through an outage.** A codex request rides the
same session cache, buffer and flag. Two more things it reads need the store, each decided here:

- **its credential** — the codex OAuth record lives in the same database
  ([GW-CODEX-OAUTH](openai-responses.md#gw-codex-oauth)), so an outage takes it too. While the flag is set the
  request uses the credential this pod's last successful acquire returned, as long as it is still more than
  `refresh_margin_s` from expiry (acquire's own test) ⚖; once it is not, a refresh is due, and a refresh
  needs the record's fence — the store — so the request answers GW-CODEX-OAUTH's store class, **503
  `credential-store-unavailable`** with `retry-after` = the policy's `defer_retry_s`, without trying it (the
  alternative, that 503 for every codex request of the outage, ends nothing either but stalls every codex
  ride for the whole outage; refreshing without the fence risks replaying a rotated refresh token, the one
  unrecoverable move). A pod that never acquired the credential answers the same 503. The session check comes first: a session this pod never served answers `store-unavailable` whether or not the pod holds a credential. The cached credential
  is the one this pod last saw: a rotation or a revocation another pod performed after it is not seen — the
  vendor then refuses the old token (502 `upstream-auth`), never past its own expiry. While the flag is
  clear nothing changes: every request acquires through the store, and a store fault there is GW-CODEX-OAUTH's
  503 as before;
- **its turn state** ([GW-RAIL-CODEX §Opaque turn state](openai-responses.md#opaque-turn-state)) — during an
  outage it can be neither checked nor kept, so the request rides without it ⚖: an inbound
  `x-codex-turn-state` is not forwarded (whatever its value — nothing unchecked crosses) and no state is issued
  back; the store keeps the turn's state from before the outage, which the next request after it is checked
  against (the alternative, a per-pod copy of the states checked from memory, needs writing them back after
  the outage over whatever the other replica wrote meanwhile).

The codex request's other store calls are skipped as above: the upstream headroom headers
([GW-CODEX-UPSTREAM-HEADERS](openai-responses.md#gw-codex-upstream-headers) — neither stored nor counted), a
codex canary's throttle on a 429, and the capture ([GW-CODEX-CAPTURE](openai-responses.md#gw-codex-capture) —
none starts during an outage).

**The control plane during an outage.** Every control-plane route that reads or writes the store —
`GET` / `DELETE /sessions/{id}`, `GET /sessions?task=`, `POST /sessions/{id}/env`,
`POST /sessions/{id}/outcome` and `GET /sessions/{id}/capture` ([sessions.md](sessions.md)) — answers **503
`store-unavailable`** with `retry-after: 5` while the store does not answer, after its caller check (401 / 403
come first; the env pull, whose caller check needs the session's bind, answers 503 first). It honours the flag
as the data plane does: while it is set the route does not call the store, and a route that finds the store
gone — at any of its store reads, not only the first — sets it. ⚖ No route answers from the session cache: it holds only the rows this pod's data plane read —
not their later counters, their outcome, another pod's release, nor a task's other sessions — and a judge or
launcher acting on such an answer would act on a guess (the alternative, a cache answer for `GET
/sessions/{id}` of a session this pod served). ⚖ A release during an outage is not buffered: it answers the
503 and releases nothing, the session riding on until the caller's retry lands or its `expires_at` (the
alternative, buffering it as the request rows are, acknowledges a release the other replica does not see and a
pod that ends loses). An outcome report is not buffered for the same reason — its window and one-class checks
read the store.

**Readiness through an outage.** A Postgres-mode gateway that has started (its store answered once —
[GW-HEALTH §A Postgres store is waited for](health.md#a-postgres-store-is-waited-for-never-failed-open),
unchanged) stays ready while the store does not answer: `GET /healthz` answers `200 {ok, db, release,
store: "unavailable"}` ⚖ — readiness means "this pod can serve the rides it admitted", and two pods
failing it together (each probe failing past the readiness window, 3 × 15 s) would leave the Service no
endpoint, ending exactly the rides this requirement keeps; the alternative, 503 `db-unavailable` as at
start, does that for any outage longer than the window. The `store` key is absent while the pod's outage flag
is clear: it follows the flag, not the store's answer at that moment — once set, it stays until the flush clears
it, even if the database already answers ⚖ (the alternative, always present, changes the exact body every other [GW-HEALTH](health.md#gw-health) row
pins). The probe sets the outage flag when its ping finds the store gone, and pings nothing while the flag is
set. A SQLite store that stops answering keeps GW-HEALTH's 503. A gateway that has not started answers `GET /metrics` 503 as it answers `/healthz` (the start gate), so it has no gauge to read. Because readiness stays green, the outage is
a gauge: `gateway_store_outage` is `1` while the pod's flag is set, else `0`
([GW-METRICS](metrics.md#gw-metrics)); `GatewayStoreUnreachable` fires on a pod whose gauge has read `1`
for 2 m (`argocd/resources/agent-gateway/prometheusrule.yaml`, a switchover's write gap stays silent;
unverified here — proven by its promtool scenarios S5–S7, `db-mode.promtool-test`). `GET /metrics` answers through the outage: a series derived from the
store (the active-session gauge, the OpenRouter catalog's and the wire probe's) holds the value of its last
good read ⚖ (the alternative, dropping the series, reads as a gateway that never had them; zeros read as
an empty gateway).

**World: [`policy-default`](../worlds/README.md#policy-worlds)** on a Postgres store — a fresh
database on the throwaway server of [GW-STORE](health.md#gw-store) — whose outage is real: `refused`
= the database refuses every new connection and the open ones are ended (the shape of a switchover's
write gap); `stopped` = the whole server stops and is started again. "The store returns" = the same
database takes connections again; "the flush" = the loop's one pass, run once. The fake upstream answers `upstream-ok` on every request a table does not give another behaviour.

#### A ride across an outage

One session, three requests, one second apart: request 1 while the store answers; request 2 a
stream (`upstream-stream`), the outage beginning after its first byte has been relayed; request 3
during the outage. Then the store returns, its ledger is read, the flush runs, and it is read again.

Legend: `route` = the path the session rides — `/anthropic/v1/messages` a reviewer session on the
`anthropic` rail, `/openai/v1/chat/completions` a goose worker session on the `openrouter` rail;
`event` = the outage (World above); `statuses?` = the three requests' statuses, in order;
`ledger_before_flush?` / `ledger_after_flush?` = the session's request rows in the store, each by
its request's number (1–3), in `ts` order; `requests?` = the session's request counter after the
flush; `incomplete?` = its incomplete-answer counter after the flush (`0` = the stream open across
the outage's start ended with its terminal event).

| description | route | event | statuses? | ledger_before_flush? | ledger_after_flush? | requests? | incomplete? |
|---|---|---|---|---|---|---|---|
| a stream open when the database refuses connections completes, and its rows land after it returns | `/anthropic/v1/messages` | `refused` | `200, 200, 200` | `1` | `1, 2, 3` | `3` | `0` |
| the openai dialect rides the same outage the same way | `/openai/v1/chat/completions` | `refused` | `200, 200, 200` | `1` | `1, 2, 3` | `3` | `0` |
| a stream open when the server stops completes, and its rows land after it starts again | `/anthropic/v1/messages` | `stopped` | `200, 200, 200` | `1` | `1, 2, 3` | `3` | `0` |

#### Who rides during an outage

A goose worker session on the `openrouter` rail, admitted while the store answers; the database then
refuses connections and one `POST /openai/v1/chat/completions` is made.

Legend: `session` = what this pod did with the session before the outage — `served here` = one
request through this pod; `admitted, never served here` = admitted, no request (the shape of a session
the other replica served); `served, then released here` = one request, then `DELETE` through this pod;
`served, expires during the outage` = one request, then the clock passes `expires_at` (the policy's
`session_ttl_s`) during the outage; `a token nobody minted` = `Bearer gws_` + 32 `A`s; `no token` = no
auth header; `code?` = the error envelope's code (`—` on a 200); `retry_after?` = the answer's
`retry-after` header (`—` = none).

| description | session | status? | code? | retry_after? |
|---|---|---|---|---|
| a session this pod served rides on from its cache | served here | 200 | — | — |
| a session this pod never served answers 503 store-unavailable ⚖ | admitted, never served here | 503 | store-unavailable | 5 |
| a release this pod saw is kept through the outage | served, then released here | 401 | session-released | — |
| a cached session still expires | served, expires during the outage | 401 | session-expired | — |
| a token nobody minted is not told apart during an outage | a token nobody minted | 503 | store-unavailable | 5 |
| no token is refused without the store | no token | 401 | session-unknown | — |

#### The buffer's bound

A goose worker session on the `openrouter` rail, served once while the store answers (that row lands
at once and is not counted below); the buffer's bound is set; the database refuses connections;
requests are made one second apart; the store returns and the flush runs.

Legend: `bound` = the buffer's bound for this row (production: 10 000); `outage_requests` = the
requests made during the outage, each `200`; `stored_after_flush?` = those requests whose rows are
in the store after the flush, by their number in the outage (1 = its first); `dropped?` =
`gateway_store_buffer_dropped_total` after it; `drop_lines?` = the `WARNING` lines naming a dropped row.

| description | bound | outage_requests | stored_after_flush? | dropped? | drop_lines? |
|---|---|---|---|---|---|
| rows within the bound all reach the store | 2 | 2 | 1, 2 | 0 | 0 |
| past the bound the oldest row is dropped, counted and logged ⚖ | 2 | 3 | 2, 3 | 1 | 1 |

#### Readiness through an outage

Legend: `started` = whether the gateway has started on its store (`started` = it answered once and the
gateway serves; `not started` = it has not answered since the process began — the start gate); `store` =
the database at the probes (`answering`; `refusing` = it refuses every new connection, open ones ended;
`answering again` = a probe found it refusing, then it takes connections again and the outage loop's flush
ran once); `probes` = `GET /healthz` calls, 15 s apart; `statuses?` = their statuses, in order;
`store_field?` = the 200 body's `store` key (`—` = absent, or the answer is not a 200); `outage_gauge?` = `gateway_store_outage` read from
`GET /metrics` after the probes (`—` = `/metrics` answered 503).

| description | started | store | probes | statuses? | store_field? | outage_gauge? |
|---|---|---|---|---|---|---|
| a started gateway whose store answers is ready | started | answering | 1 | 200 | — | 0 |
| an outage past the readiness window leaves the pod ready, the outage visible ⚖ | started | refusing | 4 | 200, 200, 200, 200 | unavailable | 1 |
| once the store answers again and the flush ran, the outage is over | started | answering again | 1 | 200 | — | 0 |
| a gateway whose store never answered since start stays unready | not started | refusing | 1 | 503 | — | — |

#### The buffer's edges

**World:** no gateway — the pod's buffer over a Postgres store, as in [GW-STORE](health.md#gw-store);
rows are request rows of one session, numbered by when they were made (1, 2).

Legend: `state` = the buffer before the passes — `flag clear, row 1 waiting` = row 1 is in the buffer
and the outage flag is clear (the state a row recorded just as the outage ended could once be left
in); `then request 2` = after that, a request records row 2; `flag set, rows 1 and 2 waiting` = both
rows buffered, the flag set; `row 1 a defect on every flush` / `on 2 flushes` = writing row 1 fails with
an error that is not an outage (a Postgres `DataError`) on every flush, or on the first two; `the disk full` = the database answers every request
row with SQLSTATE `53100`; `passes`
= passes of the flush loop, run one after another; `stored?` = the rows in the store, in the order they
were written; `flag_after?` = the outage flag after the passes; `dropped?` = the rows dropped (the
`gateway_store_buffer_dropped_total` increments).

| description | state | passes | stored? | flag_after? | dropped? |
|---|---|---|---|---|---|
| a row waiting behind a clear flag is still written | flag clear, row 1 waiting | 1 | 1 | clear | 0 |
| a request while rows wait queues behind them | flag clear, row 1 waiting, then request 2 | 1 | 1, 2 | clear | 0 |
| a row that fails three flushes for a defect is dropped, the rest flows ⚖ | flag set, rows 1 and 2 waiting, row 1 a defect on every flush | 3 | 2 | clear | 1 |
| rows wait through a full disk, none dropped ⚖ | flag set, rows 1 and 2 waiting, the disk full | 4 | none | set | 0 |
| a defect that clears before the third pass is written in order | flag set, rows 1 and 2 waiting, row 1 a defect on 2 flushes | 3 | 1, 2 | clear | 0 |

#### A statement the server refuses

The store answers; its database answers one admission's insert as the row says. A platform worker is admitted with
the task `refused-statement`, the one whose insert is answered so, then an `oracle` worker with the task `another`.

Legend: `answer` = the server's answer to the insert, as severity and SQLSTATE (`54000` = a server limit exceeded,
`53100` = the disk full, `57014` = the statement cancelled, `57P01` = the server ends the connection while the
statement runs, `25P04` = it ends it for a transaction timeout, which psycopg files under `InternalError`), or `client DataError` = psycopg
refuses a parameter of the insert (a text with a NUL) and sends nothing; `status?` = the first admission's HTTP status; `reason?` = its defer's `reason` (`—` = no defer);
`flag_after?` = the pod's outage flag after it (`set` / `clear`); `connection_after?` = the store's connection after
it (`kept` = the same one still serves; `dropped`); `next_admission?` = the `decision` of the second admission.

| description | answer | status? | reason? | flag_after? | connection_after? | next_admission? |
|---|---|---|---|---|---|---|
| a statement over a server limit fails for its caller alone ⚖ | ERROR 54000 | 500 | — | clear | kept | dispatch |
| a full disk is an outage ⚖ | ERROR 53100 | 200 | store-unavailable | set | dropped | defer |
| a parameter psycopg cannot send fails for its caller alone | client DataError | 500 | — | clear | kept | dispatch |
| a session the server ends is an outage, whatever psycopg files it under | FATAL 25P04 | 200 | store-unavailable | set | dropped | defer |
| a cancelled statement is an outage, as its whole class ⚖ | ERROR 57014 | 200 | store-unavailable | set | dropped | defer |
| a connection the server ends during the statement is an outage | FATAL 57P01 | 200 | store-unavailable | set | dropped | defer |

#### A codex ride across an outage

**World: [`policy-codex`](../worlds/README.md#the-codex-rails-fakes-tests_codex_worldpy)** on a Postgres
store as above — the gateway's store **and** the codex OAuth record on the one database, so the outage takes
both (in place of the `MemoryStore` the world's entry describes); the record seeded 1 s from expiry, the exchange rotating it to a credential 2000 s away,
`refresh_margin_s` 30, `defer_retry_s` 60. The codex backend answers `upstream-ok`. A codex session (prober, harness `codex`) admitted on fresh headroom,
then three requests one second apart, as in [§A ride across an outage](#a-ride-across-an-outage): request 1
while the store answers; request 2, the outage beginning after its first byte; request 3 during the outage.
Then the store returns, its ledger is read, the flush runs, and it is read again.

Legend: `event` = the outage (World above); `statuses?`, `ledger_before_flush?`, `ledger_after_flush?`,
`requests?` as in [§A ride across an outage](#a-ride-across-an-outage); `exchanges?` = the OAuth refresh
exchanges over the whole ride (request 1 refreshes the 1-s credential; request 3 rides on its rotation, 1997 s
from expiry, beyond the margin).

| description | event | statuses? | ledger_before_flush? | ledger_after_flush? | requests? | exchanges? |
|---|---|---|---|---|---|---|
| a codex stream open when the database refuses connections completes, and its rows land after it returns | `refused` | `200, 200, 200` | `1` | `1, 2, 3` | `3` | `1` |
| a codex stream open when the server stops completes, and its rows land after it starts again | `stopped` | `200, 200, 200` | `1` | `1, 2, 3` | `3` | `1` |

#### Who rides the codex rail during an outage

World as in [§A codex ride across an outage](#a-codex-ride-across-an-outage). A codex session admitted while the
store answers; the database then refuses connections, the clock is set, and one `POST /openai/v1/responses` is made.

Legend: `session` = what this pod did with the session before the outage — `served here` = one request through this
pod (which refreshed the credential: this pod's last acquired credential is the rotation); `admitted, never served
here` = admitted, no request; `served here, then its token re-read here` = one request, then the bound pod re-read
its token through this pod, the request being made with the token before it; `credential_left_s` = seconds from the request to the expiry of this pod's last acquired
credential (`—` = this pod acquired none); the margin is 30, and "beyond the margin" means strictly more than 30;
`status?`; `code?` = the error envelope's code (`—` on a 200); `retry_after?` = the answer's `retry-after` header (`—`
= none); `upstream_calls?` = the backend's calls during the outage.

| description | session | credential_left_s | status? | code? | retry_after? | upstream_calls? |
|---|---|---|---|---|---|---|
| a codex session this pod served rides on the cached credential | served here | 1990 | 200 | — | — | 1 |
| a credential just beyond the refresh margin still rides | served here | 31 | 200 | — | — | 1 |
| a refresh due during the outage answers the credential store's 503 ⚖ | served here | 30 | 503 | credential-store-unavailable | 60 | 0 |
| a codex session this pod never served answers 503 store-unavailable | admitted, never served here | — | 503 | store-unavailable | 5 | 0 |
| a token replaced through this pod rides no more | served here, then its token re-read here | 1990 | 503 | store-unavailable | 5 | 0 |

#### The codex turn state during an outage

World as in [§A codex ride across an outage](#a-codex-ride-across-an-outage), the backend answering every request
with the state `dummy-state`. A codex session's turn `dummy-turn` is served while the store answers — the client
receives the state —; then the database refuses connections.

Legend: `sequence` = the whole row, in order — `issue` = the turn `dummy-turn` served while the store answers, its state issued; `outage` = the database refuses connections; `replay` = a request of turn `dummy-turn` carrying the issued state;
`forged replay` = the same carrying another value; `store returns` = the database takes connections again and the
flush runs; `status?` = the last request's status; `forwarded?` = whether the backend's call for the last request
carried `x-codex-turn-state` (`yes` / `no`); `issued?` = the state header on the last answer (`the issued state` =
`dummy-state`, `none` = absent).

| description | sequence | status? | forwarded? | issued? |
|---|---|---|---|---|
| a replay during an outage rides without the turn state ⚖ | issue, outage, replay | 200 | no | none |
| a forged state during an outage does not cross | issue, outage, forged replay | 200 | no | none |
| after the outage the turn's state is checked and forwarded again | issue, outage, replay, store returns, replay | 200 | yes | the issued state |

#### The control plane during an outage

World as in [§Who rides during an outage](#who-rides-during-an-outage): a goose worker session on the `openrouter`
rail, task `outage-control`, served once while the store answers.

Legend: `route` = the call made (`{id}` = the session's id, `<task>` = its task; the outcome's body `{"class":
"clean", "evidence": "dummy"}`); `store` = the database at the call (`refusing`; `answering again` = a lookup found it
refusing — the outage flag set —, then it takes connections again and the flush ran once, and the route then answers as with the store up: `GET /sessions/{id}` 200 with the session, `DELETE /sessions/{id}` 200, releasing it; `refusing after the session
read` = the database answers the route's session read, then refuses every connection before its capture read); `status?`;
`code?` = the error envelope's code (`—` = none); `retry_after?` = the answer's `retry-after` header (`—` = none);
`flag_after?` = this pod's outage flag right after the call (`set` / `clear`); `ride_after?` =
the status of one `POST /openai/v1/chat/completions` of the session made right after, the store as at the call
(`200` = it still rides, `401` = `session-released`); a route the store answers answers as it always does — a lookup 200, a release 200.

| description | route | store | status? | code? | retry_after? | flag_after? | ride_after? |
|---|---|---|---|---|---|---|---|
| a session lookup during an outage answers 503 store-unavailable ⚖ | GET /sessions/{id} | refusing | 503 | store-unavailable | 5 | set | 200 |
| a task's session list during an outage answers 503 store-unavailable | GET /sessions?task=<task> | refusing | 503 | store-unavailable | 5 | set | 200 |
| an env pull during an outage answers 503 store-unavailable | POST /sessions/{id}/env | refusing | 503 | store-unavailable | 5 | set | 200 |
| an outcome report during an outage answers 503 store-unavailable | POST /sessions/{id}/outcome | refusing | 503 | store-unavailable | 5 | set | 200 |
| a capture read during an outage answers 503 store-unavailable | GET /sessions/{id}/capture | refusing | 503 | store-unavailable | 5 | set | 200 |
| an outage between a capture read's two store reads answers 503 store-unavailable | GET /sessions/{id}/capture | refusing after the session read | 503 | store-unavailable | 5 | set | 200 |
| a release during an outage answers 503 and releases nothing ⚖ | DELETE /sessions/{id} | refusing | 503 | store-unavailable | 5 | set | 200 |
| once the store answers again and the flush ran, a lookup answers | GET /sessions/{id} | answering again | 200 | — | — | clear | 200 |
| once the store answers again and the flush ran, a release releases | DELETE /sessions/{id} | answering again | 200 | — | — | clear | 401 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-STORE-OUTAGE.md"

</details>
