---
id: EP-HEALTH
use-cases: [UC-1]
schema: health.schema.json
---
# GET /healthz — liveness, which store the gateway is running on, and which release

The probe target and the one place the [store mode](../glossary.md#store-mode) is visible.
`{ok: true, db: "pvc", release: "<the image tag>"}` is the normal answer; `release` names the build the pod is running, so a metric sample can be tied to the release that produced it. ADR-139 keeps the gateway single-replica on SQLite
at `/data/gateway.db` (a 1Gi Longhorn PVC); when the PVC is unusable at start the gateway **fails
open** to an in-memory store, logs it loudly, and says so here (`db: "memory"`) — sessions, and the
admission's capacity marks ([GW-SESSIONS-CAPACITY §Kept across a restart](sessions.md#kept-across-a-restart)),
then live only until the next restart. The same store also runs on Postgres ([GW-STORE](#gw-store),
`db: "postgres"`, Goal homelab#4465): there the gateway never fails open — it stays unready until the
database answers. HA (FU-271) is a gap until the Goal's later children land.

## Interface — the machine half

**[`health.schema.json`](health.schema.json)** holds the one output shape and the one error code;
the service **imports it**. A process that is not serving answers nothing; a Postgres store that has
not answered since start answers 503 `db-unavailable` on every path
([waited for](#a-postgres-store-is-waited-for-never-failed-open)); a SQLite store that stops answering
mid-life answers 503 `db-unavailable` too (unverified — no row drives the open SQLite store into
refusing `SELECT 1`; expected to hold).

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-HEALTH](#gw-health) | `output` | `db-unavailable` (503) | v0 — HA (FU-271) is `⚑ gap` (row below) |
| [GW-STORE](#gw-store) | `output.db` | — | v0 — the shared capacity state and the leader are later children of homelab#4465 |

## Flow overview

```mermaid
flowchart LR
  P["GET /healthz\n(no credential read)"] --> S{"the store opened at start"}
  S -->|/data/gateway.db opens| V["db: pvc"]
  S -->|PVC missing · read-only · corrupt| M["db: memory — FAIL-OPEN, logged"]
  S -->|a postgresql:// URI| G{"the database answers?"}
  G -->|yes| PG["db: postgres"]
  G -->|not yet| U["503 db-unavailable on every path — unready, retried"]
  U -->|it answers| PG
  V --> A["200 ok: true, db, release"]
  M --> A
  PG --> A
  V --> R["sessions survive a restart;\nan older schema is migrated on open"]
  M --> F["sessions are forgotten on restart"]
  click P href "#the-probe-needs-no-credential" "The probe needs no credential" _self
  click S href "#which-store-the-gateway-runs-on" "Which store the gateway runs on" _self
  click V href "#which-store-the-gateway-runs-on" "The PVC store" _self
  click M href "#which-store-the-gateway-runs-on" "The fail-open memory store" _self
  click G href "#a-postgres-store-is-waited-for-never-failed-open" "A Postgres store is waited for" _self
  click PG href "#gw-store" "GW-STORE" _self
  click U href "#a-postgres-store-is-waited-for-never-failed-open" "A Postgres store is waited for" _self
  click A href "#gw-health" "GW-HEALTH" _self
  click R href "#what-survives-a-restart" "What survives a restart" _self
  click F href "#what-survives-a-restart" "What survives a restart" _self
```

The store is chosen once, at start ([which store](#which-store-the-gateway-runs-on)); the probe
reports it on every call ([no credential](#the-probe-needs-no-credential)); what the choice costs
is visible at the next restart ([what survives](#what-survives-a-restart)).

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-HEALTH](#gw-health) | liveness and the store mode | v0 — HA (FU-271) is `⚑ gap` (row below) |
| [GW-STORE](#gw-store) | one store interface, two backends; one cap across processes | v0 |

## GW-HEALTH

The gateway opens its store once, at start, from `GATEWAY_DB`: a path that opens is the `pvc`
[store mode](../glossary.md#store-mode); a path whose directory is missing, that cannot be opened
for writing, or whose file fails SQLite's integrity check falls open to an in-memory store, the
`memory` mode ⚖ — one `ERROR` log line names the path and the cause, and `GET /healthz` reports
the mode in `db` for the process's whole life. A `postgresql://` URI is the `postgres` mode
([GW-STORE](#gw-store)) and is never failed open ⚖ (the alternative, falling open to memory as
SQLite does, would let two replicas each count sessions alone — every cap doubled; Goal
homelab#4465 pin 6): while the database does not answer, every path answers 503 `db-unavailable`
— the readiness probe keeps the pod out of the Service — one `ERROR` line per distinct cause names
the database (user, host, port, name; never the URI's password) and the cause, and the store is
retried every 5 s; on its first answer the gateway starts on it, logs `db: postgres` and serves. A
start that fails after the store answered (the connection dropping between the answer and the
start's own reads) is logged — one `ERROR` line from the gate — and retried the same way, never left
behind a gate that answers 503 for good. The gateway reads its release once, at start, from
`GATEWAY_RELEASE`: a value matching `^[A-Za-z0-9._-]{1,64}$` is answered as `release` for the
process's whole life, anything else — unset, empty, another shape — is answered as `unknown`. The
answer is always `200 {ok: true, db, release}`, nothing more and nothing less, and the probe reads
no credential. A `pvc` store keeps its sessions across a
restart and adds the columns a newer schema needs on open (additive only — the 2026-10-16 schema
without the cache columns opens and its sessions ride). The schema and its migration apply in one
transaction: a crash or error midway leaves the file at the schema it had, never a partial one
(the error falls open like any other; unverified — no row drives a mid-migration error). A `memory` store forgets everything at
restart, so a pod's session token is `session-unknown` to its successor. A `postgres` store keeps
its sessions across a restart and migrates an older schema on open exactly as a `pvc` store does.

**World: [policy-default](../worlds/README.md#policy-worlds)** — `GATEWAY_DB=<tmp>/data/gateway.db`
unless a row says `memory`; `GATEWAY_RELEASE` unset unless a row's `GATEWAY_RELEASE` cell says otherwise; a worker session is admitted on the Go rail (`opencode`) and its
ride goes to the fake Go upstream, `upstream-ok`.

#### Which store the gateway runs on

Legend: `store_state` = how the DB path looks when the gateway starts — `file` = `/data` exists
and `gateway.db` opens; `missing-dir` = no `/data` directory; `read-only` = `/data` and the file
exist, open for write fails; `corrupt` = the file fails integrity on open; `postgres` =
`GATEWAY_DB` is a `postgresql://` URI whose database answers; `db?` = the `db` field
of the 200 answer; `log_prefix?` = the start of the store's one log line (the line goes on to name
the path, and the cause on a fail-open).

| description | store_state | db? | log_prefix? |
|---|---|---|---|
| the PVC is mounted and writable | `file` | `pvc` | `db: pvc` |
| the PVC is missing — fail open ⚖ | `missing-dir` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |
| the PVC is read-only — fail open ⚖ | `read-only` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |
| the DB file is corrupt — fail open ⚖ | `corrupt` | `memory` | `db: memory — FAIL-OPEN, sessions do not survive a restart` |
| a postgresql:// URI that answers is the postgres store | `postgres` | `postgres` | `db: postgres` |

#### A Postgres store is waited for, never failed open

Legend: `database` = the state of the database a `postgresql://` `GATEWAY_DB` names — `absent` =
the server answers, the database does not exist, for the whole row; `created after start` = absent
at start, created once the first `GET /healthz` has answered; `answers, then drops before the first
start` = the database exists, and the server ends the store's connection between its first answer and
the first start's reads (the start fails once); the URI carries a password in every row; `healthz?` = the last `GET /healthz` answer — the status, then the error code or the `db`
field; `metrics?` = `GET /metrics` at the same moment (the status, and the error code when there is
one); `log_prefix?` = the start of the store's last log line (it goes on to name the database
without the URI's password, and the cause); `start_failures?` = the gate's `store gate: the store
answered, then the gateway failed to start on it` lines.

| description | database | healthz? | metrics? | log_prefix? | start_failures? |
|---|---|---|---|---|---|
| a database that does not answer keeps the pod unready — no fail-open ⚖ | `absent` | `503 db-unavailable` | `503 db-unavailable` | `db: postgres — UNAVAILABLE, the gateway stays unready until the store answers` | `0` |
| the pod turns ready once the database answers | `created after start` | `200 postgres` | `200` | `db: postgres` | `0` |
| a start that fails after the store answered is retried | `answers, then drops before the first start` | `200 postgres` | `200` | `db: postgres` | `1` |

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
| a Postgres store remembers | `postgres` | `1` | `200` |

#### An older schema is migrated on open

Legend: `schema_at_restart` = the schema of the store (file or database) the second gateway opens (`2026-10-16` =
`tokens_cache_read` and `tokens_cache_write` dropped from `sessions` and `requests` after the first
gateway closed); `active_after?` as above; `requests?`, `tokens_cache_read?`,
`tokens_cache_write?` = the `GET /sessions/{id}` fields after the old token rode once.

| description | store | schema_at_restart | active_after? | requests? | tokens_cache_read? | tokens_cache_write? |
|---|---|---|---|---|---|---|
| a PVC store from before the cache columns is migrated | `pvc` | `2026-10-16` | `1` | `1` | `0` | `0` |
| a Postgres store from before the cache columns is migrated | `postgres` | `2026-10-16` | `1` | `1` | `0` | `0` |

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

#### Gaps

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a second replica | 2 replicas | on SQLite both count sessions alone — every cap doubles; on Postgres the session cap is one count ([GW-STORE](#one-cap-across-processes)), but capacity marks, headroom and the background loops are still per pod | HA, FU-271 — Goal homelab#4465's shared-state and leader children (#4471, #4472) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-HEALTH.md"

</details>

## GW-STORE

The store is one interface with two backends, selected by `GATEWAY_DB` (Goal homelab#4465 pin 2): a
path or `:memory:` is **SQLite** — the `pvc` and `memory` [store modes](../glossary.md#store-mode),
exactly as [GW-HEALTH](#gw-health) pins them; a `postgresql://` (or `postgres://`) URI is
**Postgres**, the `postgres` mode. Every store call answers the same on both: the same tables (the
SQLite schema translated once — epoch columns stay floats, counters are 64-bit, row ids are
identities), the same upserts, the same NULL-safe matches, the same ordering.

On Postgres the gateway holds ONE connection, used under the store's lock, as it holds one SQLite
connection. Opening it applies the schema and the additive column migration in one transaction under
an advisory lock, so two replicas starting together never race their `CREATE … IF NOT EXISTS`, and a
second open writes nothing. A call whose connection breaks fails, and the next call opens a new
connection ⚖ — the failed call is not retried (the alternative, retrying it once, would land a write
twice whenever the server committed it before the connection broke).

A session is admitted into a rail only while the rail holds fewer than its `max_sessions` active
sessions, and that count and the insert run in one transaction holding the rail's write lock — on
SQLite `BEGIN IMMEDIATE`, on Postgres `pg_advisory_xact_lock` on a key derived from the rail ⚖ (the
alternatives: `SERIALIZABLE` isolation, which aborts one of two racing admissions and needs a retry
loop; `LOCK TABLE sessions`, which would also stall every request's counter update). So two gateway
processes on one store never both take a rail's last slot; the loser answers `defer rail-capacity`
like any full rail ([GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit); unverified at the gateway — the
rows below drive the store, no row races two gateways' admissions). The admission's earlier read of
the count stays as a pre-check.

**World: [policy-default](../worlds/README.md#policy-worlds)** — no gateway; each row drives `Store`
instances directly. `sqlite` = a fresh file under a temp dir; `postgres` = a fresh database on the
throwaway server the suite starts from the gateway devbox's `postgresql` package (`initdb` + `pg_ctl`
on a unix socket, dropped at the end of the run — a run without the binaries fails, never skips).

#### The store answers the same on both backends

Legend: `store` = the backend; `operation` = what one store instance is driven through, clock
fixed: `a session's life` = two opencode sessions created for one task at T=1000 expiring at 2000 —
`s1` unbound with no caller, `s2` bound to a pod, harness `codex` — then `s2`'s env pulled twice and
its token rotated, `s1` released twice, the counts read at 1500 and 1700; `the request ledger` =
three requests on `s1` (a 2xx from provider `p1` with usage 5 in / 1 cache read / 2 cache write / 3
out at 1100, an incomplete 2xx with 1 in / 1 out at 1200, a 429 at 1300); `outcomes and strikes` =
that ledger, then a reporter-less `clean` outcome on `s1`, one cell strike written twice, refuted by
a clean ride on `p1`; `cells and the canary meter` = the cell `(m, p1)` synced twice and `(m, p2)`
once, `p1` excluded until 1500 and `p2` throttled, a codex id throttled, one openrouter canary
session on `p1` with one 2xx; `snapshots, meta, marks, wire` = each upsert written twice (a
snapshot, a meta key, a mark — two marks, one deleted — a wire record's good answer then its
failure); `captures` = three capture records at ts 100, 200, 300, then those before 250 purged.
`answer?` = what the store answered, compacted (`·` between facts).

| description | store | operation | answer? |
|---|---|---|---|
| a session's life on SQLite | `sqlite` | `a session's life` | `active 2 · duplicates s1 · pull once · rotated · released at 1600 once · live s2 · by task s1,s2` |
| a session's life on Postgres | `postgres` | `a session's life` | `active 2 · duplicates s1 · pull once · rotated · released at 1600 once · live s2 · by task s1,s2` |
| the request ledger on SQLite | `sqlite` | `the request ledger` | `requests 3 · tokens 6/4/1/2 · incomplete 1 · window 1 row · providers p1 · last 429` |
| the request ledger on Postgres | `postgres` | `the request ledger` | `requests 3 · tokens 6/4/1/2 · incomplete 1 · window 1 row · providers p1 · last 429` |
| outcomes and strikes on SQLite | `sqlite` | `outcomes and strikes` | `outcome 1 clean · reporter-less found · strike once · refuted 1 · counted 0 · clean rides (model) 1/1, p1 1/1` |
| outcomes and strikes on Postgres | `postgres` | `outcomes and strikes` | `outcome 1 clean · reporter-less found · strike once · refuted 1 · counted 0 · clean rides (model) 1/1, p1 1/1` |
| cells and the canary meter on SQLite | `sqlite` | `cells and the canary meter` | `entered 2 then 0 · candidate 2 at 1600 · p1 excluded · codex candidate · canary 1 session, 1 metered row` |
| cells and the canary meter on Postgres | `postgres` | `cells and the canary meter` | `entered 2 then 0 · candidate 2 at 1600 · p1 excluded · codex candidate · canary 1 session, 1 metered row` |
| snapshots, meta, marks, wire on SQLite | `sqlite` | `snapshots, meta, marks, wire` | `snapshot replaced · meta replaced · marks 1 · wire body kept beside its error` |
| snapshots, meta, marks, wire on Postgres | `postgres` | `snapshots, meta, marks, wire` | `snapshot replaced · meta replaced · marks 1 · wire body kept beside its error` |
| captures on SQLite | `sqlite` | `captures` | `3 kept in order · 2 purged · 1 left` |
| captures on Postgres | `postgres` | `captures` | `3 kept in order · 2 purged · 1 left` |

#### One cap across processes

Legend: `store` = the backend; `cap` = the rail's `max_sessions`; `contenders` = separate `Store`
instances on the same file or database — one connection each, as two gateway processes hold — each
asking for one opencode session at the same instant (a barrier releases them), repeated for 20
rounds on an emptied table; `admitted?` = the sessions created per round.

| description | store | cap | contenders | admitted? |
|---|---|---|---|---|
| two processes never both take the last slot on SQLite | `sqlite` | `2` | `6` | `2 in every round` |
| two processes never both take the last slot on Postgres ⚖ | `postgres` | `2` | `6` | `2 in every round` |

#### A lost connection

Legend: `event` = what happens between two store calls — `the server ends the connection` = the
server terminates the backend serving the store (`pg_terminate_backend`, the shape of a CNPG
failover); `first_call?` = the next store call (`ping()`): `false` = it failed; `next_call?` = the call
after it.

| description | store | event | first_call? | next_call? |
|---|---|---|---|---|
| the call in flight fails, the next one reconnects ⚖ | `postgres` | `the server ends the connection` | `false` | `true` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-STORE.md"

</details>
