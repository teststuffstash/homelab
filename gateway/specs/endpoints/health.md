---
id: EP-HEALTH
use-cases: [UC-1]
schema: health.schema.json
---
# GET /healthz — liveness, readiness through a drain, which store the gateway is running on, and which release

The probe target and the one place the [store mode](../glossary.md#store-mode) is visible.
`{ok: true, db: "pvc", release: "<the image tag>"}` is the normal answer; `release` names the build the pod is running, so a metric sample can be tied to the release that produced it. ADR-139 keeps the gateway single-replica on SQLite
at `/data/gateway.db` (a 1Gi Longhorn PVC); when the PVC is unusable at start the gateway **fails
open** to an in-memory store, logs it loudly, and says so here (`db: "memory"`) — sessions, and the
admission's capacity marks ([GW-SESSIONS-CAPACITY §Kept across a restart](sessions.md#kept-across-a-restart)),
then live only until the next restart. HA (FU-271) is a gap. On SIGTERM the gateway
[drains](#the-drain-on-sigterm): the probe answers 503 `draining`, so readiness drops, while what is
already open runs to its end.

## Interface — the machine half

**[`health.schema.json`](health.schema.json)** holds the one output shape and the two error codes;
the service **imports it**. A process that is not serving answers nothing; a process whose opened
store stops answering mid-life answers 503 `db-unavailable` (unverified — no row drives the open
store into refusing `SELECT 1`; expected to hold); a process that received SIGTERM answers 503
`draining` until it exits ([§The drain on SIGTERM](#the-drain-on-sigterm)).

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-HEALTH](#gw-health) | `output` | `db-unavailable` (503, unverified), `draining` (503) | v0 — HA (FU-271) is `⚑ gap` (row below) |

## Flow overview

```mermaid
flowchart LR
  P["GET /healthz\n(no credential read)"] --> S{"the store opened at start"}
  S -->|/data/gateway.db opens| V["db: pvc"]
  S -->|PVC missing · read-only · corrupt| M["db: memory — FAIL-OPEN, logged"]
  V --> A["200 ok: true, db, release"]
  M --> A
  V --> R["sessions survive a restart;\nan older schema is migrated on open"]
  M --> F["sessions are forgotten on restart"]
  A --> D["SIGTERM: 503 draining —\nopen requests finish, then exit"]
  click P href "#the-probe-needs-no-credential" "The probe needs no credential" _self
  click S href "#which-store-the-gateway-runs-on" "Which store the gateway runs on" _self
  click V href "#which-store-the-gateway-runs-on" "The PVC store" _self
  click M href "#which-store-the-gateway-runs-on" "The fail-open memory store" _self
  click A href "#gw-health" "GW-HEALTH" _self
  click R href "#what-survives-a-restart" "What survives a restart" _self
  click F href "#what-survives-a-restart" "What survives a restart" _self
  click D href "#the-drain-on-sigterm" "The drain on SIGTERM" _self
```

The store is chosen once, at start ([which store](#which-store-the-gateway-runs-on)); the probe
reports it on every call ([no credential](#the-probe-needs-no-credential)); what the choice costs
is visible at the next restart ([what survives](#what-survives-a-restart)); the end of a process is a
drain ([the drain](#the-drain-on-sigterm)).

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-HEALTH](#gw-health) | liveness, the drain and the store mode | v0 — HA (FU-271) is `⚑ gap` (row below) |

## GW-HEALTH

The gateway opens its store once, at start, from `GATEWAY_DB`: a path that opens is the `pvc`
[store mode](../glossary.md#store-mode); a path whose directory is missing, that cannot be opened
for writing, or whose file fails SQLite's integrity check falls open to an in-memory store, the
`memory` mode ⚖ — one `ERROR` log line names the path and the cause, and `GET /healthz` reports
the mode in `db` for the process's whole life. The gateway reads its release once, at start, from
`GATEWAY_RELEASE`: a value matching `^[A-Za-z0-9._-]{1,64}$` is answered as `release` for the
process's whole life, anything else — unset, empty, another shape — is answered as `unknown`. The
answer is, until SIGTERM, always `200 {ok: true, db, release}`, nothing more and nothing less, and the probe reads
no credential. A `pvc` store keeps its sessions across a
restart and adds the columns a newer schema needs on open (additive only — the 2026-10-16 schema
without the cache columns opens and its sessions ride). The schema and its migration apply in one
transaction: a crash or error midway leaves the file at the schema it had, never a partial one
(the error falls open like any other; unverified — no row drives a mid-migration error). A `memory` store forgets everything at
restart, so a pod's session token is `session-unknown` to its successor.

**The drain.** On SIGTERM the process keeps listening and stops admitting: from then on `GET /healthz`
answers `503 draining` (the error envelope) ⚖ — the status is what a readiness probe reads, so the pod
leaves the Service's endpoints while it finishes; the alternative, a `200` with a draining field, keeps
it ready. `POST /sessions` answers the typed defer `draining`
([GW-SESSIONS-ADMIT §A draining gateway admits nothing](sessions.md#a-draining-gateway-admits-nothing));
every other request — the data plane of an already-admitted session above all — is served as before,
and a stream already open runs to its end. The process exits as soon as no HTTP request is open (a
stream is open until its last byte), or when the drain budget runs out ⚖ — the budget is
`GATEWAY_READ_TIMEOUT_S` (600), the upstream read budget, so a stream that is still within its read
budget is not cut by a drain that started with it; whatever is still open at the budget is cut (a
request that began during the drain gets only what is left of it). The alternative, a drain that
waits for every request however late it began, has no bound the Deployment's grace could match.
uvicorn's graceful-shutdown timeout is set to the same budget and is given only what remains of it,
so the whole exit stays within the budget. The Deployment's `terminationGracePeriodSeconds` is the
budget + 60 s (660) and its `preStop` sleeps 5 s before the signal, while the endpoint removal
propagates (deploy facts, `argocd/resources/agent-gateway/deployment.yaml` — no row reads them).
A second SIGTERM, or SIGINT, takes uvicorn's own shutdown (unverified — no row sends one).

**World: [policy-default](../worlds/README.md#policy-worlds)** — `GATEWAY_DB=<tmp>/data/gateway.db`
unless a row says `memory`; `GATEWAY_RELEASE` unset unless a row's `GATEWAY_RELEASE` cell says otherwise; a worker session is admitted on the Go rail (`opencode`) and its
ride goes to the fake Go upstream, `upstream-ok`.

#### Which store the gateway runs on

Legend: `store_state` = how the DB path looks when the gateway starts — `file` = `/data` exists
and `gateway.db` opens; `missing-dir` = no `/data` directory; `read-only` = `/data` and the file
exist, open for write fails; `corrupt` = the file fails integrity on open; `db?` = the `db` field
of the 200 answer; `log_prefix?` = the start of the store's one log line (the line goes on to name
the path, and the cause on a fail-open).

| description | store_state | db? | log_prefix? |
|---|---|---|---|
| the PVC is mounted and writable | `file` | `pvc` | `db: pvc` |
| the PVC is missing — fail open ⚖ | `missing-dir` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |
| the PVC is read-only — fail open ⚖ | `read-only` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |
| the DB file is corrupt — fail open ⚖ | `corrupt` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |

#### The answer names the running release

Legend: `GATEWAY_RELEASE` = the environment variable when the gateway starts (`unset` = not in the
environment; `empty` = set to the empty string); `release?` = the `release` field of the 200 answer.

| description | GATEWAY_RELEASE | release? |
|---|---|---|
| the deploy's pinned tag is answered | `2026.11.16-g3446cf3bba98` | `2026.11.16-g3446cf3bba98` |
| no release declared is unknown ⚖ | `unset` | `unknown` |
| an empty value is unknown | `empty` | `unknown` |
| a value that is not tag-shaped is never echoed ⚖ | `v1 {"x"}` | `unknown` |

#### What survives a restart

Legend: `store` = the store mode of two gateways started on the same `GATEWAY_DB` in turn
(`memory` = `:memory:`), the first having dispatched one worker session; `active_after?` =
`gateway_sessions_active{rail="opencode"}` on the second; `ride_after?` = the second gateway's
answer to the first's session token on `POST /openai/v1/chat/completions` — the status, and the
error code when there is one.

| description | store | active_after? | ride_after? |
|---|---|---|---|
| a memory store forgets on restart | `memory` | `0` | `401 session-unknown` |
| a PVC store remembers | `pvc` | `1` | `200` |

#### An older schema is migrated on open

Legend: `schema_at_restart` = the schema of the file the second gateway opens (`2026-10-16` =
`tokens_cache_read` and `tokens_cache_write` dropped from `sessions` and `requests` after the first
gateway closed); `active_after?` as above; `requests?`, `tokens_cache_read?`,
`tokens_cache_write?` = the `GET /sessions/{id}` fields after the old token rode once.

| description | store | schema_at_restart | active_after? | requests? | tokens_cache_read? | tokens_cache_write? |
|---|---|---|---|---|---|---|
| a PVC store from before the cache columns is migrated | `pvc` | `2026-10-16` | `1` | `1` | `0` | `0` |

#### The probe needs no credential

Legend: `authorization` = the request's `Authorization` header (`none` = no header; `an unknown
session token` = `Bearer gws_` + 32 characters no session owns); `status?` = the HTTP status;
`body?` = the whole JSON body, exactly.

| description | authorization | status? | body? |
|---|---|---|---|
| no auth is required | `none` | `200` | `{"ok": true, "db": "pvc", "release": "unknown"}` |
| a bearer changes nothing — the probe reads no credential | `an unknown session token` | `200` | `{"ok": true, "db": "pvc", "release": "unknown"}` |

> Tombstone (removed by PR #3184; one cycle): ~~no other field is served~~ — carried now by the
> `body?` cell of both rows above (the whole body, exactly).

#### The drain on SIGTERM

Legend: `drain` = the process's state when the probe arrives (`serving` = no SIGTERM yet;
`draining` = SIGTERM received, the process not yet exited); `status?` = the HTTP status; `code?` =
the error envelope's code (`—` = a 200 answer, no envelope).

| description | drain | status? | code? |
|---|---|---|---|
| a serving gateway is ready | `serving` | `200` | — |
| a draining gateway is not ready ⚖ | `draining` | `503` | `draining` |

#### What a drain lets finish

These rows run the production server (uvicorn as `__main__` builds it, on a loopback port) and hand
it SIGTERM through the server's own signal handler; one worker session is admitted on the Go rail
before the signal. **World: policy-default · [upstream-stream-held](../worlds/README.md#upstream-behaviours-fake-upstreams)**.
Legend: `open_at_sigterm` = what is open when SIGTERM arrives (`nothing`; `a stream` = the session's
streaming chat completion, its fake upstream holding the final chunks); `budget_s` =
`GATEWAY_READ_TIMEOUT_S`; `released` = whether the fake upstream sends the held chunks during the
drain; `stream?` = how the open stream ends at the client (`complete` = every chunk and `data: [DONE]`;
`cut` = the connection closes before `[DONE]`; `—` = nothing was open); `ride_during_drain?` = the
status of a second chat completion of the same session sent during the drain (`—` = none sent);
`exit?` = when the server's `serve()` returns (`at once` = within 1 s of the signal; `after the
stream` = after the stream's last byte, before the budget; `at the budget` = between the budget and
the budget + 1 s).

| description | open_at_sigterm | budget_s | released | stream? | ride_during_drain? | exit? |
|---|---|---|---|---|---|---|
| nothing open: the process exits at once | `nothing` | `600` | `no` | — | — | `at once` |
| an open stream runs to its end and an admitted session still rides, then the process exits | `a stream` | `600` | `yes` | `complete` | `200` | `after the stream` |
| a stream still open at the budget is cut ⚖ | `a stream` | `2` | `no` | `cut` | — | `at the budget` |

#### Gaps

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a second replica | 2 replicas | both count sessions alone — every cap doubles | HA, FU-271 (a session store + a durable store after a per-request measurement) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-HEALTH.md"

</details>
