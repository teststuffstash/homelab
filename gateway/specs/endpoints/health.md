---
id: EP-HEALTH
use-cases: [UC-1]
schema: health.schema.json
---
# GET /healthz · GET /livez — readiness, which store the gateway is running on and which release; liveness

`/healthz` is the readiness probe's target and the one place the [store mode](../glossary.md#store-mode) is visible;
`/livez` is the liveness probe's ([§Liveness](#liveness)).
`{ok: true, db: "pvc", release: "<the image tag>"}` is the normal answer; `release` names the build the pod is running, so a metric sample can be tied to the release that produced it. ADR-139 keeps the gateway single-replica on SQLite
at `/data/gateway.db` (a 1Gi Longhorn PVC); when the PVC is unusable at start the gateway **fails
open** to an in-memory store, logs it loudly, and says so here (`db: "memory"`) — sessions, and the
admission's capacity marks ([GW-SESSIONS-CAPACITY §Kept across a restart](sessions.md#kept-across-a-restart)),
then live only until the next restart. The same store also runs on Postgres ([GW-STORE](#gw-store),
`db: "postgres"`, Goal homelab#4465): there the gateway never fails open — it stays unready until the
database answers. On two replicas one of them is the [leader](#the-leader). HA (FU-271) is a gap until the Goal's later children land. On SIGTERM the gateway
[drains](#the-drain-on-sigterm): it admits nothing, both probes answer as before, and what is
already open runs to its end.

## Interface — the machine half

**[`health.schema.json`](health.schema.json)** holds the two output shapes (`output` for `/healthz`, `livez`) and the one error code;
the service **imports it**. A process that is not serving answers nothing; a Postgres store that has
not answered since start answers 503 `db-unavailable` on every path but `/livez`
([waited for](#a-postgres-store-is-waited-for-never-failed-open)); a SQLite store that stops answering
mid-life answers 503 `db-unavailable` too (unverified — no row drives the open SQLite store into
refusing `SELECT 1`; expected to hold). `/livez` reads no store and has no error code — it answers
`200` while a Postgres store is still awaited, too.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-HEALTH](#gw-health) | `output`, `livez` | `db-unavailable` (503) | v0 — HA (FU-271) is `⚑ gap` (row below) |
| [GW-STORE](#gw-store) | `output.db` | — | v0 — the shared capacity state and the leader are later children of homelab#4465 |

## Flow overview

```mermaid
flowchart LR
  P["GET /healthz\n(no credential read)"] --> S{"the store opened at start"}
  S -->|/data/gateway.db opens| V["db: pvc"]
  S -->|PVC missing · read-only · corrupt| M["db: memory — FAIL-OPEN, logged"]
  S -->|a postgresql:// URI| G{"the database answers?"}
  G -->|yes| PG["db: postgres"]
  G -->|not yet| U["503 db-unavailable on every path but /livez — unready, retried"]
  U -->|it answers| PG
  V --> A["200 ok: true, db, release"]
  M --> A
  PG --> A
  V --> R["sessions survive a restart;\nan older schema is migrated on open"]
  M --> F["sessions are forgotten on restart"]
  A --> D["SIGTERM: still 200 —\nopen requests finish, then exit"]
  L["GET /livez\n(the event loop answers)"] --> LA["200 ok: true"]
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
  click D href "#the-drain-on-sigterm" "The drain on SIGTERM" _self
  click L href "#liveness" "Liveness" _self
  click LA href "#liveness" "Liveness" _self
```

The store is chosen once, at start ([which store](#which-store-the-gateway-runs-on)); the probe
reports it on every call ([no credential](#the-probe-needs-no-credential)); what the choice costs
is visible at the next restart ([what survives](#what-survives-a-restart)); the end of a process is a
drain ([the drain](#the-drain-on-sigterm)).

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-HEALTH](#gw-health) | readiness and the store mode, liveness, the drain | v0 — HA (FU-271) is `⚑ gap` (row below) |
| [GW-STORE](#gw-store) | one store interface, two backends; one cap across processes | v0 |

## GW-HEALTH

The gateway opens its store once, at start, from `GATEWAY_DB`: a path that opens is the `pvc`
[store mode](../glossary.md#store-mode); a path whose directory is missing, that cannot be opened
for writing, or whose file fails SQLite's integrity check falls open to an in-memory store, the
`memory` mode ⚖ — one `ERROR` log line names the path and the cause, and `GET /healthz` reports
the mode in `db` for the process's whole life. A `postgresql://` URI is the `postgres` mode
([GW-STORE](#gw-store)) and is never failed open ⚖ (the alternative, falling open to memory as
SQLite does, would let two replicas each count sessions alone — every cap doubled; Goal
homelab#4465 pin 6): while the database does not answer, every path but `/livez` (which answers as
[always](#liveness) — liveness never waits for the store) answers 503 `db-unavailable`
— the readiness probe keeps the pod out of the Service — one `ERROR` line per distinct cause (unverified
— no row changes the cause mid-wait) names
the database (user, host, port, name; never the URI's password) and the cause, and the store is
retried every 5 s (the production interval; unverified — the rows below retry every 50 ms); on its first answer the gateway starts on it, logs `db: postgres` and serves. A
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

**Liveness.** `GET /livez` answers `200 {ok: true}`, nothing more, for the process's whole life: it is
served on the event loop and reads nothing (no store, no credential), so a wedged loop answers nothing
and the liveness probe restarts the pod, while a store fault or a drain changes nothing.

**The drain.** On SIGTERM the process keeps listening and stops admitting. `GET /healthz` answers as
before ⚖ — Kubernetes already marks a terminating pod not-ready on its own; a probe that keeps passing
leaves its endpoint `serving` (and `terminating`), which is what a dataplane's terminating-endpoint
fallback needs to keep reaching the only replica (whether Cilium 1.20 takes that fallback for new
connections is unverified — no row, no in-cluster probe). The alternative, a 503, makes the endpoint
neither ready nor serving, so a single replica has no backend at all for the whole drain. The drain
is not shown in the body either ⚖ (the alternative, a `draining` field, changes the exact body every
other row pins for a fact the log already carries — one `WARNING` line at the signal). `GET /livez`
is unchanged too. `POST /sessions` answers the typed defer `draining`
([GW-SESSIONS-ADMIT §A draining gateway admits nothing](sessions.md#a-draining-gateway-admits-nothing));
every other request — the data plane of an already-admitted session above all — is served as before,
and a stream already open runs to its end. The process exits as soon as no HTTP request is open (a
stream is open until its last byte), or when the drain budget runs out ⚖ — the budget is a fixed
wall-clock cap on the whole drain: `GATEWAY_READ_TIMEOUT_S` (600) seconds from the signal. (That
variable is also httpx's per-read upstream timeout, which bounds no stream's total length: a stream
that keeps sending can outlive the cap and is cut by it.) Whatever is still open at the cap is cut,
and a request that began during the drain gets only what is left of it. The alternative, a drain
that waits for every request however long, has no bound the Deployment's grace could match.
uvicorn's graceful-shutdown timeout starts at the same cap and is only ever given what remains of
it — at the drain's end, and on a second SIGTERM or a SIGINT mid-drain — so the whole exit stays
within the cap. The Deployment's `terminationGracePeriodSeconds` is the
budget + 60 s (660) and its `preStop` sleeps 5 s before the signal, while the endpoint removal
propagates (deploy facts, `argocd/resources/agent-gateway/deployment.yaml` — no row reads them).
A second SIGTERM, or a SIGINT, mid-drain ends the drain at once and takes uvicorn's own shutdown
with the cap's remainder (the SIGINT arm is unverified — the row sends a second SIGTERM).

**World: [policy-default](../worlds/README.md#policy-worlds)** — `GATEWAY_DB=<tmp>/data/gateway.db`
unless a row says `memory`; `GATEWAY_RELEASE` unset unless a row's `GATEWAY_RELEASE` cell says otherwise; a worker session is admitted on the Go rail (`opencode`) and its
ride goes to the fake Go upstream, `upstream-ok`.

#### Which store the gateway runs on

Legend: `store_state` = how the DB path looks when the gateway starts — `file` = `/data` exists
and `gateway.db` opens; `missing-dir` = no `/data` directory; `read-only` = `/data` and the file
exist, open for write fails; `corrupt` = the file fails integrity on open; `postgres` =
`GATEWAY_DB` is a `postgresql://` URI whose database answers; `db?` = the `db` field
of the 200 answer; `log_prefix?` = the start of the store's one log line (for `postgres` it goes on to
name the database — user, host, port, name — never the URI's password; otherwise it goes on to name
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
one); `livez?` = `GET /livez` at the same moment (the status); `log_prefix?` = the start of the store's last log line (it goes on to name the database, and the cause); `start_failures?` = the gate's `store gate: the store
answered, then the gateway failed to start on it` lines; `password_in_log?` = whether any log line of
the run carries the URI's password.

| description | database | healthz? | metrics? | livez? | log_prefix? | start_failures? | password_in_log? |
|---|---|---|---|---|---|---|---|
| a database that does not answer keeps the pod unready — no fail-open ⚖ | `absent` | `503 db-unavailable` | `503 db-unavailable` | `200` | `db: postgres — UNAVAILABLE, the gateway stays unready until the store answers` | `0` | `no` |
| the pod turns ready once the database answers | `created after start` | `200 postgres` | `200` | `200` | `db: postgres` | `0` | `no` |
| a start that fails after the store answered is retried | `answers, then drops before the first start` | `200 postgres` | `200` | `200` | `db: postgres` | `1` | `no` |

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

#### The drain on SIGTERM

Legend: `drain` = the process's state when the probe arrives (`serving` = no SIGTERM yet;
`draining` = SIGTERM received, the process not yet exited); `status?` = the HTTP status of
`GET /healthz`; `body?` = its whole JSON body, exactly.

| description | drain | status? | body? |
|---|---|---|---|
| a serving gateway answers its normal body | `serving` | `200` | `{"ok": true, "db": "pvc", "release": "unknown"}` |
| a draining gateway answers the same — Kubernetes marks it not-ready, the probe keeps it serving ⚖ | `draining` | `200` | `{"ok": true, "db": "pvc", "release": "unknown"}` |

#### What a drain lets finish

These rows run the production server (uvicorn as `__main__` builds it, on a loopback port) and hand
it SIGTERM through the server's own signal handler; one worker session is admitted on the Go rail
before the signal. **World: policy-default · [upstream-stream-held](../worlds/README.md#upstream-behaviours-fake-upstreams)**.
Legend: `open_at_sigterm` = what is open when SIGTERM arrives (`nothing`; `a stream` = the session's
streaming chat completion, its fake upstream holding the final chunks); `budget_s` =
`GATEWAY_READ_TIMEOUT_S`, the drain's cap; `second_signal` = a second signal sent during the drain
(`none`; `SIGTERM at 1.5 s` = a second SIGTERM 1.5 s after the first); `released` = whether the fake upstream sends the held chunks during the
drain; `stream?` = how the open stream ends at the client (`complete` = every chunk and `data: [DONE]`;
`cut` = the connection closes before `[DONE]`; `—` = nothing was open); `ride_during_drain?` = the
status of a second chat completion of the same session sent during the drain (`—` = none sent);
`exit?` = when the server's `serve()` returns (`at once` = within 1 s of the signal; `after the
stream` = after the stream's last byte, before the budget; `at the budget` = between the budget and
the budget + 1 s — a second signal handed a fresh graceful-shutdown timeout would land at 1.5 s +
the budget, past it).

| description | open_at_sigterm | budget_s | second_signal | released | stream? | ride_during_drain? | exit? |
|---|---|---|---|---|---|---|---|
| nothing open: the process exits at once | `nothing` | `600` | `none` | `no` | — | — | `at once` |
| an open stream runs to its end and an admitted session still rides, then the process exits | `a stream` | `600` | `none` | `yes` | `complete` | `200` | `after the stream` |
| a stream still open at the budget is cut ⚖ | `a stream` | `2` | `none` | `no` | `cut` | — | `at the budget` |
| a second SIGTERM keeps the cap's remainder, never a fresh budget | `a stream` | `2` | `SIGTERM at 1.5 s` | `no` | `cut` | — | `at the budget` |

#### Liveness

Legend: `drain` as above; `status?` = the HTTP status of `GET /livez`; `body?` = its whole JSON body, exactly.

| description | drain | status? | body? |
|---|---|---|---|
| the event loop answers | `serving` | `200` | `{"ok": true}` |
| a drain changes nothing | `draining` | `200` | `{"ok": true}` |

#### The leader

The seven background loops — the credential re-probe, the session reaper, the Go catalog, the OpenRouter
catalog, the codex usage poll, the Go usage poll and the wire probe — run on **one** pod: the leader. On
SQLite the process is the leader. On Postgres the leader holds a session-level advisory lock on a
dedicated connection, asked for every few seconds; leadership is lost with that connection (the server
frees the lock with the session) and retried by every other replica's next ask, and a pod that shuts down
gives it up with its connection. The loops start on gaining it and stop on losing it; the leader alone
renders the store-derived gauges ([`gateway_leader`](metrics.md)). Legend: `store` = the backend; `event` =
what happens to replicas A and B (each its own gateway and store client on one database, lifespans entered
A first; a SQLite store has A alone); `leader?` = the replicas that hold the leadership; `loops?` = the
replicas on which the credential re-probe loop is running (the one loop the rows watch — all seven start
and stop together); `gauges?` = the replicas whose `GET /metrics` renders `gateway_sessions_active`.

| description | store | event | leader? | loops? | gauges? |
|---|---|---|---|---|---|
| a SQLite process is its own leader | `sqlite` | `A starts` | `A` | `A` | `A` |
| two replicas on one database: the first to ask leads, the other follows | `postgres` | `A, then B, start` | `A` | `A` | `A` |
| a leader whose session ends loses the lock and the other replica takes over ⚖ | `postgres` | `the leader's database session ends` | `B` | `B` | `B` |
| a leader that shuts down hands the lock over at once | `postgres` | `the leader shuts down` | `B` | `B` | `B` |

#### Gaps

| description | input | v0 answer | the gap |
|---|---|---|---|
| ⚑ gap: a promoted leader's catalog | a follower becomes the leader | its catalogs and tier derivation were read from the store when IT started, so its first refresh may come earlier than the stored snapshot's interval allows, and its catalog views are as old as its start until that refresh lands | none yet — the Goal's acid test (homelab#4465) measures it |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-HEALTH.md"

</details>

## GW-STORE

The store is one interface with two backends, selected by `GATEWAY_DB` (Goal homelab#4465 pin 2): a
path or `:memory:` is **SQLite** — the `pvc` and `memory` [store modes](../glossary.md#store-mode),
exactly as [GW-HEALTH](#gw-health) pins them; a `postgresql://` URI (or `postgres://`, unverified —
no row uses that spelling) is **Postgres**, the `postgres` mode. Every store call answers the same on both: the same tables (the
SQLite schema translated once — epoch columns stay floats, counters are 64-bit, row ids are
identities), the same upserts, the same NULL-safe matches, the same ordering.

On Postgres the gateway holds ONE connection, used under the store's lock, as it holds one SQLite
connection. Opening it applies the schema and the additive column migration in one transaction under
an advisory lock, so two replicas starting together never race their `CREATE … IF NOT EXISTS`, and a
second open writes nothing (both unverified — no row starts two stores at once or reads a second
open's writes; expected to hold). A call whose connection breaks fails, and the next call opens a new
connection ⚖ — the failed call is not retried (the alternative, retrying it once, would land a write
twice whenever the server committed it before the connection broke).

A session is admitted into a rail only while the rail holds fewer than its `max_sessions` active
sessions, and that count and the insert run in one transaction holding the rail's write lock — on
SQLite `BEGIN IMMEDIATE`, on Postgres `pg_advisory_xact_lock` on a key derived from the rail ⚖ (the
alternatives: `SERIALIZABLE` isolation, which aborts one of two racing admissions and needs a retry
loop; `LOCK TABLE sessions`, which would also stall every request's counter update). So two gateway
processes on one store never both take a rail's last slot; the loser answers `defer rail-capacity`
like any full rail ([GW-SESSIONS-ADMIT](sessions.md#gw-sessions-admit); unverified at the gateway — no
row races two gateways' admissions). The admission's earlier read of
the count stays as a pre-check.

**World: [policy-default](../worlds/README.md#policy-worlds)** — no gateway: the rows read `Store`
instances directly. `store` = the backend a row's store runs on — `sqlite` = a fresh SQLite file,
`postgres` = a fresh, empty Postgres database (Postgres 18).

Every table of the contract below starts from an empty store, with the clock fixed by the row, and
reads one store instance. A **session** in these tables is an opencode session of stack `st`, task
`t`, round 0, attempt 1, model `m`, created at 1000 and expiring at 2000; it is **active** at a time
when it is not released and has not expired. Each table has one row per backend: the contract is
that both rows read the same.

#### A session's life

Two sessions are created: `s1`, unbound, with no caller; `s2`, bound to pod `pod-1`, harness `codex`.
At 1500 `s2`'s env is pulled, then pulled again at 1501, its live pod is set and its token rotated.
`s1` is released at 1600 and again at 1650.

Legend: `active_at_1500?` = the active sessions on rail `opencode` at 1500 — the per-rail count and the
all-rails count agree; `duplicates?` = the active sessions at 1500 matching (stack `st`, task `t`,
round 0, attempt 1, no caller, no bound pod) — "no caller" and "no pod" match only a session that has
none (a NULL matches a NULL, never a value); `pulls?` = the answers of the two env pulls (`true` =
the pull delivered, `false` = already delivered); `rotated?` = the token rotation took and the new
token finds `s2`; `released_at?` = `s1`'s release time after both releases (the first release stands);
`live_at_1700?` = the sessions active at 1700 that have a live pod; `by_task?` = the sessions of task
`t`, released ones included, oldest first (ties by id).

| description | store | active_at_1500? | duplicates? | pulls? | rotated? | released_at? | live_at_1700? | by_task? |
|---|---|---|---|---|---|---|---|---|
| a session's life on a file store | `sqlite` | `2` | `s1` | `true, false` | `true` | `1600` | `s2` | `s1, s2` |
| the same life on a shared database reads the same | `postgres` | `2` | `s1` | `true, false` | `true` | `1600` | `s2` | `s1, s2` |

#### The request ledger

On session `s1`, three requests: at 1100 a 200 attributed to provider `p1` with 5 tokens in, 1 cache
read, 2 cache write, 3 out; at 1200 a 200 whose body stopped early (incomplete: `timeout`) with 1 in, 1
out, no provider; at 1300 a 429.

Legend: `requests?` = `s1`'s request counter, which equals its ledger rows in time order; `tokens?` =
`s1`'s token counters as in / out / cache read / cache write; `incomplete?` = its incomplete-answer
counter; `window_from_1150?` = the rail's metered requests (2xx only) from ts 1150 on, each as `ts
model in/cache_read/cache_write/out`; `providers?` = the providers `s1`'s 2xx answers are attributed
to; `last_429?` = `s1`'s last answer was a 429 (and it saw one).

| description | store | requests? | tokens? | incomplete? | window_from_1150? | providers? | last_429? |
|---|---|---|---|---|---|---|---|
| the ledger on a file store | `sqlite` | `3` | `6/4/1/2` | `1` | `1200 m 1/0/0/1` | `p1` | `true` |
| the same ledger on a shared database reads the same | `postgres` | `3` | `6/4/1/2` | `1` | `1200 m 1/0/0/1` | `p1` | `true` |

#### Outcomes and strikes

On the ledger above: a `clean` outcome on `s1` at 1400 with no reporter; one cell-scoped strike of
class `failed` (rail `opencode`, model `m`, provider none) written twice at 1350; then a clean ride on
(`opencode`, `m`) that touched provider `p1` refutes the task's strikes at 1400.

Legend: `outcome?` = the stored outcome's id and class as the write returns it; `reporter_less?` =
reading `s1`'s outcome by "no reporter" finds it (`found`); `strike_writes?` = the answers of the two
strike writes (`true` = counted, `false` = already counted); `refuted?` = the strikes the clean ride
refuted; `counted_after?` = the task's strikes still counted; `clean_rides?` = per provider of
(`opencode`, `m`): the sessions whose latest outcome is `clean` over those with a reported outcome,
among the sessions that provider served a 2xx — the 1200 answer named no provider, so it counts under
the model's own cell, written `(model)`.

| description | store | outcome? | reporter_less? | strike_writes? | refuted? | counted_after? | clean_rides? |
|---|---|---|---|---|---|---|---|
| outcomes and strikes on a file store | `sqlite` | `1 clean` | `found` | `true, false` | `1` | `0` | `(model) 1/1, p1 1/1` |
| the same outcomes on a shared database read the same | `postgres` | `1 clean` | `found` | `true, false` | `1` | `0` | `(model) 1/1, p1 1/1` |

#### Cells and the canary meter

At 1000 the OpenRouter cells are synced from (`m`, `p1`), (`m`, `p1`), (`m`, `p2`), then at 1001 from
(`m`, `p1`) again; `p1` is excluded at 1000 with a cooldown until 1500; `p2`'s canary is throttled (a
429: no verdict, re-try at 1700). The codex id `c1` is set `eligible` at 1000, then its canary is
throttled. A canary session `k1` on rail `openrouter`, pinned to `p1`, gets one 200 at 1100.

Legend: `entered?` = the cells the first sync added — a pair new to the table enters as `candidate`,
a repeated pair once; `entered_again?` = the cells the second sync added; `count_at_1600?` = the
OpenRouter cells only — the (model, provider) pairs; the codex id `c1` is not one of them and is not
counted — by state at 1600, where an exclusion past its cooldown counts as `candidate`: `p1` (excluded
until 1500) counts `candidate`, and `p2` is `candidate` already — a throttled canary leaves its cell
`candidate` with only a re-try time (1700) — so the count is `p1` + `p2`; `p1_state?` =
`p1`'s stored state (the cooldown changes the count, not the row); `codex_state?` = `c1`'s state — a
throttled canary is no verdict, so the id reads `candidate` again whatever it was
([GW-CATALOG-CODEX-CANARY](catalog-codex.md#gw-catalog-codex-canary)); `canary?` = the canary sessions
since 900 and their metered (2xx) requests.

| description | store | entered? | entered_again? | count_at_1600? | p1_state? | codex_state? | canary? |
|---|---|---|---|---|---|---|---|
| cells and the canary meter on a file store | `sqlite` | `2` | `0` | `candidate 2` | `excluded` | `candidate` | `1 session, 1 request` |
| the same cells on a shared database read the same | `postgres` | `2` | `0` | `candidate 2` | `excluded` | `candidate` | `1 session, 1 request` |

#### Upserts replace in place

Each keyed write lands twice: the catalog snapshot `config` as `{"a": 1}` at 1, then `{"a": 2}` at 2;
the meta key `k` as 1, then 2; the capacity mark `cooled` / `opencode/m` until 1500, then until 1600
for stack `st` (and a `latched` / `opencode` mark written, then deleted); the wire record `src` as a
good answer with body `{}`, then a failed read `boom`.

Legend: `snapshot?` = the stored snapshot (fetched_at, body); `meta?` = `k`'s value; `marks?` = every
stored mark as `kind key until stack`; `wire?` = `src`'s body and last error — a failed read keeps
the last good body beside it.

| description | store | snapshot? | meta? | marks? | wire? |
|---|---|---|---|---|---|
| upserts on a file store | `sqlite` | `2 {"a": 2}` | `2` | `cooled opencode/m 1600 st` | `{} · boom` |
| the same upserts on a shared database read the same | `postgres` | `2 {"a": 2}` | `2` | `cooled opencode/m 1600 st` | `{} · boom` |

#### Captures

Three capture records on session `s1`, seq 0, 1, 2 at ts 100, 200, 300, bodies `r0`, `r1`, `r2`; then
the records before ts 250 are purged.

Legend: `kept?` = the records before the purge; `order?` = their bodies in seq order; `purged?` = the
records the purge removed; `left?` = the records after it.

| description | store | kept? | order? | purged? | left? |
|---|---|---|---|---|---|
| captures on a file store | `sqlite` | `3` | `r0, r1, r2` | `2` | `1` |
| the same captures on a shared database read the same | `postgres` | `3` | `r0, r1, r2` | `2` | `1` |

#### The shared-state operations

What the admission's shared state is read and written through (Goal homelab#4465 pin 3 —
[GW-SESSIONS-CAPACITY §Shared across replicas](sessions.md#shared-across-replicas),
[GW-CODEX-HEADROOM](openai-responses.md#gw-codex-headroom),
[GW-RAIL-CODEX §Opaque turn state](openai-responses.md#opaque-turn-state)). Three `cooled` marks are
set: `r:m:p1` until 1500, `r:m:p2` until 1600, `r:mx:p1` until 1700; then `cooled r:m:p1` and
`latched r` (never set) are cleared together. The anthropic `5h` utilization is written as 0.5
(resets 2000) seen at 100, then as 0.9 (resets 2100) seen at 90. A `codex` headroom snapshot is
offered four times, observed at 10, 10, 5, 20. With a bound of 2 sessions, session `s1` begins turn
`t1` of account `a`, installs `v1`, then `v2`, and begins `t1` again; sessions `s2` and `s3` then begin
`t1`, and `s1` begins `t1` once more.

Legend: `prefixed?` = the `cooled` marks whose key starts with `r:m:` (`r:mx:p1` does not);
`cleared?` = the marks the clear removed, as `kind key until` (the never-set latch removes nothing);
`reading?` = the stored `5h` reading as `window utilization resets_at seen_at` — a reading seen
earlier than the stored one never replaces it; `headroom_writes?` = each offer's answer (`true` =
stored, `false` = not strictly newer than the stored snapshot) and the stored `observed_at` after;
`turn_state?` = the state each of `s1`'s four calls answers (`none` = no state bound) — the first value
installed in a turn wins; `evicted?` = the session rows left after `s3` begins, and the state `s1`
finds on its last begin — the least recently used row (`s1`) is evicted past the bound, so it begins
again with none.

| description | store | prefixed? | cleared? | reading? | headroom_writes? | turn_state? | evicted? |
|---|---|---|---|---|---|---|---|
| the shared-state operations on a file store | `sqlite` | `r:m:p1, r:m:p2` | `cooled r:m:p1 1500` | `5h 0.5 2000 100` | `true, false, false, true · stored 20` | `none, v1, v1, v1` | `2, none` |
| the same shared-state operations on a shared database read the same | `postgres` | `r:m:p1, r:m:p2` | `cooled r:m:p1 1500` | `5h 0.5 2000 100` | `true, false, false, true · stored 20` | `none, v1, v1, v1` | `2, none` |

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
