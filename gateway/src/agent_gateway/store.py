"""The gateway's store: sessions, requests, outcomes, strikes, catalog state (GW-SESSIONS-TOKEN,
GW-SESSIONS-RELEASE, GW-HEALTH, GW-STORE).

One interface, two backends, chosen by `GATEWAY_DB` (Goal homelab#4465 pin 2): a path is SQLite (the
`pvc` mode — if the file cannot be opened the store falls open to `:memory:` and says so loudly, the
`memory` mode, so a gateway that cannot persist still admits sessions); a postgresql:// URI is Postgres
(the `postgres` mode — never failed open, pin 6: two replicas each counting alone would double every
cap). `/healthz` reports the mode as `db` so the belt sees it.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import functools
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from dataclasses import fields as dataclass_fields

log = logging.getLogger("gateway.store")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  stack TEXT NOT NULL,
  role TEXT NOT NULL,
  task TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 0,
  rail TEXT NOT NULL,
  harness TEXT NOT NULL,
  model TEXT NOT NULL,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL,
  released_at REAL,
  requests INTEGER NOT NULL DEFAULT 0,
  tokens_in INTEGER NOT NULL DEFAULT 0,
  tokens_out INTEGER NOT NULL DEFAULT 0,
  tokens_cache_read INTEGER NOT NULL DEFAULT 0,
  tokens_cache_write INTEGER NOT NULL DEFAULT 0,
  bind_namespace TEXT,
  bind_serviceaccount TEXT,
  bind_pod TEXT,
  env_delivered_at REAL,
  caller TEXT,
  requests_incomplete INTEGER NOT NULL DEFAULT 0,
  attempt INTEGER NOT NULL DEFAULT 1,
  live_namespace TEXT,
  live_pod TEXT,
  live_pod_uid TEXT,
  release_reason TEXT,
  canary_provider TEXT,
  version TEXT,
  version_ran TEXT,
  refused_at REAL,
  refused_ok INTEGER
);
CREATE INDEX IF NOT EXISTS sessions_active ON sessions (rail, released_at, expires_at);
CREATE INDEX IF NOT EXISTS sessions_task ON sessions (task);
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  ts REAL NOT NULL,
  status INTEGER NOT NULL,
  upstream_ms INTEGER NOT NULL,
  tokens_in INTEGER NOT NULL DEFAULT 0,
  tokens_out INTEGER NOT NULL DEFAULT 0,
  tokens_cache_read INTEGER NOT NULL DEFAULT 0,
  tokens_cache_write INTEGER NOT NULL DEFAULT 0,
  incomplete TEXT,
  provider TEXT NOT NULL DEFAULT '',
  ended TEXT
);
CREATE INDEX IF NOT EXISTS requests_session ON requests (session_id, ts);
CREATE TABLE IF NOT EXISTS outcomes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  class TEXT NOT NULL,
  subclass TEXT,
  evidence TEXT,
  reporter TEXT,
  at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS outcomes_session ON outcomes (session_id, id);
CREATE TABLE IF NOT EXISTS strikes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  stack TEXT NOT NULL,
  task TEXT NOT NULL,
  rail TEXT NOT NULL,
  model TEXT NOT NULL,
  provider TEXT NOT NULL DEFAULT '',
  class TEXT NOT NULL,
  scope TEXT NOT NULL,
  source TEXT NOT NULL,
  session_id TEXT NOT NULL,
  at REAL NOT NULL,
  refuted_at REAL,
  harness TEXT NOT NULL DEFAULT '',
  UNIQUE (session_id, class, source, provider)
);
CREATE INDEX IF NOT EXISTS strikes_task ON strikes (stack, task);
CREATE INDEX IF NOT EXISTS requests_ts ON requests (ts);
CREATE TABLE IF NOT EXISTS catalog_snapshots (
  source TEXT PRIMARY KEY,
  fetched_at REAL NOT NULL,
  body TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS provider_cells (
  model TEXT NOT NULL,
  provider TEXT NOT NULL,
  state TEXT NOT NULL,
  class TEXT,
  since REAL NOT NULL,
  cooldown_until REAL,
  retry_at REAL,
  backoff_s REAL,
  limit_source TEXT,
  PRIMARY KEY (model, provider)
);
CREATE TABLE IF NOT EXISTS codex_cells (
  id TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  class TEXT,
  since REAL NOT NULL,
  cooldown_until REAL,
  retry_at REAL,
  backoff_s REAL
);
CREATE TABLE IF NOT EXISTS captures (
    session_id TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    boundary   TEXT NOT NULL,
    ts         REAL NOT NULL,
    record     TEXT NOT NULL,
    PRIMARY KEY (session_id, seq)
);
CREATE TABLE IF NOT EXISTS wire_records (
  source TEXT PRIMARY KEY,
  class TEXT NOT NULL,
  url TEXT NOT NULL,
  status INTEGER,
  content_type TEXT,
  body BLOB,
  bytes INTEGER,
  sha256 TEXT,
  fetched_at REAL,
  complete INTEGER,
  last_error TEXT,
  last_error_at REAL
);
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS held_versions (
  version TEXT PRIMARY KEY,
  cli_version TEXT,
  since REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cli_seen (
  cli_version TEXT PRIMARY KEY,
  seen_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS capacity_marks (
  kind TEXT NOT NULL,
  key TEXT NOT NULL,
  until REAL,
  stack TEXT,
  at REAL,
  backoff REAL,
  PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS utilization_readings (
  rail TEXT NOT NULL,
  win TEXT NOT NULL,
  utilization REAL NOT NULL,
  resets_at REAL NOT NULL,
  seen_at REAL NOT NULL,
  PRIMARY KEY (rail, win)
);
CREATE TABLE IF NOT EXISTS usage_scopes (
  rail TEXT NOT NULL,
  scope TEXT NOT NULL,
  utilization REAL NOT NULL,
  resets_at REAL NOT NULL,
  at_limit INTEGER NOT NULL,
  seen_at REAL NOT NULL,
  PRIMARY KEY (rail, scope)
);
CREATE TABLE IF NOT EXISTS scope_claims (
  rail TEXT NOT NULL,
  model TEXT NOT NULL,
  scope TEXT NOT NULL,
  seen_at REAL NOT NULL,
  PRIMARY KEY (rail, model)
);
CREATE TABLE IF NOT EXISTS headroom_snapshots (
  rail TEXT PRIMARY KEY,
  observed_at REAL NOT NULL,
  source TEXT NOT NULL,
  limited INTEGER NOT NULL,
  windows TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session_efforts (
  session_id TEXT PRIMARY KEY,
  effort TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS codex_turn_states (
  session_id TEXT PRIMARY KEY,
  account TEXT,
  turn TEXT NOT NULL,
  state TEXT,
  seq INTEGER NOT NULL
);
"""
_STRIKES_REBUILD = """
CREATE TABLE strikes_v2 (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  stack TEXT NOT NULL,
  task TEXT NOT NULL,
  rail TEXT NOT NULL,
  model TEXT NOT NULL,
  provider TEXT NOT NULL DEFAULT '',
  class TEXT NOT NULL,
  scope TEXT NOT NULL,
  source TEXT NOT NULL,
  session_id TEXT NOT NULL,
  at REAL NOT NULL,
  refuted_at REAL,
  harness TEXT NOT NULL DEFAULT '',
  UNIQUE (session_id, class, source, provider)
);
INSERT INTO strikes_v2 (id, stack, task, rail, model, provider, class, scope, source, session_id, at, refuted_at, harness)
  SELECT id, stack, task, rail, model, provider, class, scope, source, session_id, at, refuted_at, harness FROM strikes;
DROP TABLE strikes;
ALTER TABLE strikes_v2 RENAME TO strikes;
CREATE INDEX IF NOT EXISTS strikes_task ON strikes (stack, task);
"""
# Columns added after the first PVC database was created: `CREATE TABLE IF NOT EXISTS` never adds
# them to an existing table, so _migrate() does (idempotent, additive only). The bind columns
# (GW-SESSIONS-PULL) are nullable: NULL = an unbound session, whose env went out in the dispatch.
# `caller` (GW-SESSIONS-AUTH) is the admitting caller's ServiceAccount username; NULL = admitted
# with no authenticated identity (the `observe` knob), or before the column existed.
# `requests_incomplete` / `requests.incomplete` (GW-RAIL-*): a 2xx whose body stopped before its end
# (no terminal event, a mid-stream timeout or transport error, the client gone) — the reason; NULL = complete.
_COUNTER = "INTEGER NOT NULL DEFAULT 0"
_ADDED_COLUMNS = {
    "sessions": {"tokens_cache_read": _COUNTER, "tokens_cache_write": _COUNTER, "bind_namespace": "TEXT",
                 "bind_serviceaccount": "TEXT", "bind_pod": "TEXT", "env_delivered_at": "REAL",
                 "caller": "TEXT", "requests_incomplete": _COUNTER, "attempt": "INTEGER NOT NULL DEFAULT 1",
                 "live_namespace": "TEXT", "live_pod": "TEXT", "live_pod_uid": "TEXT", "release_reason": "TEXT",
                 "canary_provider": "TEXT",  # GW-CATALOG-OR: the cell a canary session is pinned to (NULL = not a canary)
                 "version": "TEXT",  # GW-MODEL-VERSION: the exact id the session was dispatched on (NULL = none known)
                 "version_ran": "TEXT",  # GW-MODEL-VERSION: the version the family's first 2xx request named (NULL = none yet)
                 "refused_at": "REAL",  # GW-MODEL-REFUSAL: when the vendor answered 404 on the dispatched version (NULL = never)
                 "refused_ok": "INTEGER"},  # GW-MODEL-REFUSAL: 1 = the family got a 2xx after that 404
    "requests": {"tokens_cache_read": _COUNTER, "tokens_cache_write": _COUNTER, "incomplete": "TEXT",
                 "provider": "TEXT NOT NULL DEFAULT ''",  # GW-RAIL-OPENROUTER: the serving provider's slug ('' = none named)
                 "ended": "TEXT"},  # GW-RAIL-CODEX: how a codex request ended (`completed`, `failed`, `incomplete`, …); NULL = not recorded
    # GW-CATALOG-OR §The entry canary (operator 2026-10-22): a 429'd canary's re-try horizon on its cell —
    # `retry_at` (the horizon's end), `backoff_s` (the step it doubled to), `limit_source` (the 429 body's);
    # all NULL once a verdict lands. The cell stays `candidate` throughout.
    "provider_cells": {"retry_at": "REAL", "backoff_s": "REAL", "limit_source": "TEXT"},
    # GW-SESSIONS-OUTCOME §The store (operator 2026-10-24): the session's harness, on every strike; only a
    # harness-scoped strike is matched on it. '' = a strike written before the column existed (matches no harness).
    "strikes": {"harness": "TEXT NOT NULL DEFAULT ''"},
    # GW-LEADER §A follower reads the leader's results: every save of a row bumps its version, so a process
    # holding a parsed copy re-reads the body only when the row moved (fetched_at alone can repeat).
    "catalog_snapshots": {"version": _COUNTER},
}
# A bound session's token is minted at the PULL, not the dispatch: until then its token_hash
# column (NOT NULL UNIQUE) holds this prefix + the id, which no sha256 hex digest can equal.
UNMINTED_PREFIX = "unminted:"


def _statements(script: str) -> list[str]:
    """A DDL script as single statements, for `execute()` inside the open-time transaction:
    `executescript()` cannot run there — it COMMITs any open transaction first (Python 3.15, even
    with isolation_level=None). Splits on `sqlite3.complete_statement`, so a ';' inside a quoted
    default never cuts a statement."""
    out, buf = [], ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            out.append(buf.strip())
            buf = ""
    assert not buf.strip(), f"incomplete trailing statement: {buf!r}"
    return out


_SCHEMA_STATEMENTS = _statements(_SCHEMA)
_STRIKES_REBUILD_STATEMENTS = _statements(_STRIKES_REBUILD)


@dataclass(frozen=True)
class Usage:
    """One response's token usage in four classes (the old router's gometer split). `tokens_in` is
    UNCACHED input on every rail: anthropic's `input_tokens` already excludes the cache; the openai
    dialect's `prompt_tokens` includes it, so the parser subtracts `cached_tokens` there."""
    tokens_in: int = 0
    tokens_cache_read: int = 0
    tokens_cache_write: int = 0
    tokens_out: int = 0


def iso(ts: float | None) -> str | None:
    """Epoch seconds → RFC 3339 UTC (the schemas' `timestamp`)."""
    if ts is None:
        return None
    return _dt.datetime.fromtimestamp(ts, tz=_dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


_SESSION_COLS = (
    "id", "token_hash", "stack", "role", "task", "round", "rail", "harness", "model",
    "created_at", "expires_at", "released_at", "requests", "tokens_in", "tokens_out",
    "tokens_cache_read", "tokens_cache_write", "bind_namespace", "bind_serviceaccount", "bind_pod",
    "env_delivered_at", "caller", "requests_incomplete", "attempt", "live_namespace", "live_pod", "live_pod_uid",
    "release_reason", "canary_provider", "version", "version_ran", "refused_at", "refused_ok",
)


@dataclass(frozen=True)
class Session:
    id: str
    token_hash: str
    stack: str
    role: str
    task: str
    round: int
    rail: str
    harness: str
    model: str
    created_at: float
    expires_at: float
    released_at: float | None
    requests: int
    tokens_in: int
    tokens_out: int
    tokens_cache_read: int = 0
    tokens_cache_write: int = 0
    # GW-SESSIONS-PULL: the identity a bound session's env is pulled by (NULL = unbound) and when it was.
    bind_namespace: str | None = None
    bind_serviceaccount: str | None = None
    bind_pod: str | None = None
    env_delivered_at: float | None = None
    # GW-SESSIONS-AUTH: who admitted it (`system:serviceaccount:<ns>:<sa>`); None = no authenticated caller.
    caller: str | None = None
    # GW-RAIL-*: the 2xx answers whose body stopped before its end (never counted as clean).
    requests_incomplete: int = 0
    attempt: int = 1  # GW-SESSIONS-RETRY: the consumer's re-admission counter at this round
    # GW-SESSIONS-LIVENESS: the pod this session lives in (the pulling pod, else the caller's), and why it ended
    live_namespace: str | None = None
    live_pod: str | None = None
    live_pod_uid: str | None = None
    release_reason: str | None = None  # released (DELETE) | superseded | pod-gone; NULL = not released
    canary_provider: str | None = None  # GW-CATALOG-OR: the (model, provider) cell this canary session is pinned to
    version: str | None = None  # GW-MODEL-VERSION: the exact model id the session was dispatched on (the anthropic rail)
    version_ran: str | None = None  # GW-MODEL-VERSION: the version its family's first 2xx request named
    refused_at: float | None = None  # GW-MODEL-REFUSAL: when the dispatched version was answered 404
    refused_ok: int | None = None  # GW-MODEL-REFUSAL: 1 = the family got a 2xx after that 404

    @property
    def bound(self) -> bool:
        return self.bind_serviceaccount is not None

    def bind_public(self) -> dict | None:
        """GW-SESSIONS-TOKEN: the admission body's bind as sent — the `pod` key absent when none was named; None = unbound."""
        if not self.bound:
            return None
        bind = {"namespace": self.bind_namespace, "serviceaccount": self.bind_serviceaccount}
        if self.bind_pod is not None:
            bind["pod"] = self.bind_pod
        return bind

    def state(self, now: float | None = None) -> str:
        """`active` | `released` | `expired` — the OLDER fact wins: a session that expired before
        its DELETE stays `expired` on the data plane (GW-SESSIONS-RELEASE ⚖)."""
        now = time.time() if now is None else now
        expired = self.expires_at <= now
        if self.released_at is not None and (not expired or self.released_at < self.expires_at):
            return "released"
        if expired:
            return "expired"
        return "active"

    def public(self, now: float | None = None) -> dict:
        """The GET /sessions/{id} row — exactly the schema's fields; never the token, never its hash."""
        return {
            "id": self.id,
            "stack": self.stack,
            "role": self.role,
            "task": self.task,
            "round": self.round,
            "attempt": self.attempt,
            "state": self.state(now),
            "release_reason": self.release_reason if self.released_at is not None else None,
            "rail": self.rail,
            "harness": self.harness,
            "model": self.model,
            "created_at": iso(self.created_at),
            "expires_at": iso(self.expires_at),
            "released_at": iso(self.released_at),
            "requests": self.requests,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "tokens_cache_read": self.tokens_cache_read,
            "tokens_cache_write": self.tokens_cache_write,
            "caller": self.caller,
            "requests_incomplete": self.requests_incomplete,
            "bind": self.bind_public(),
        }


def _session(row) -> Session:
    """GW-STORE §A column the release does not know: only the fields this release has are read — a newer
    release's column in the row is left where it is."""
    return Session(**{f.name: row[f.name] for f in dataclass_fields(Session)})


# The Postgres backend (GW-STORE, Goal homelab#4465 pin 2): the same _SCHEMA, translated once here —
# REAL epoch columns stay floats (double precision), INTEGER widens to bigint, AUTOINCREMENT becomes an
# identity, BLOB becomes bytea. `GENERATED BY DEFAULT` (not ALWAYS) so a copy of a SQLite store's rows
# may carry their ids (the migration verb, homelab#4474, then moves each identity past its max id).
PG_PREFIXES = ("postgresql://", "postgres://")


def is_postgres(db: str) -> bool:
    """GW-STORE: `GATEWAY_DB` a postgresql:// (or postgres://) URI selects the Postgres backend; anything else is a SQLite path."""
    return db.startswith(PG_PREFIXES)


def _pg_ddl(sql: str) -> str:
    sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")
    sql = re.sub(r"\bINTEGER\b", "BIGINT", sql)
    sql = re.sub(r"\bREAL\b", "DOUBLE PRECISION", sql)
    return re.sub(r"\bBLOB\b", "BYTEA", sql)


_PG_SCHEMA_STATEMENTS = [_pg_ddl(s) for s in _SCHEMA_STATEMENTS]


@functools.lru_cache(maxsize=512)
def _pg_sql(sql: str) -> str:
    """The ONE place the store's SQL changes dialect for Postgres: qmark placeholders become psycopg's
    `%s` (a literal `%` is escaped first), and SQLite's NULL-safe `IS ?` becomes `IS NOT DISTINCT FROM`.
    Everything else the store writes is already common to both (ON CONFLICT, RETURNING)."""
    sql = sql.replace("%", "%%")
    sql = re.sub(r"\bIS \?", "IS NOT DISTINCT FROM ?", sql)
    return sql.replace("?", "%s")


def lock_key(name: str) -> int:
    """A stable signed 64-bit advisory-lock key for `name` (both processes derive the same one)."""
    return int.from_bytes(hashlib.sha256(f"agent-gateway:{name}".encode()).digest()[:8], "big", signed=True)


# Every Postgres connection the gateway opens (the store's, the leader's lock, the codex fence's) notices a peer that
# vanished without a FIN (node power loss, a failover leaving a dead pod IP behind `-rw`) in seconds, not the kernel's
# ~2 h keepalive default — in BOTH directions, the values homelab#4491's review set for the codex fence: keepalive
# probes after 10 s idle, every 5 s, 3 misses; unacknowledged data gives up after 30 s. PG_TCP_KEEPALIVE is the
# client's side (libpq parameters): a call blocked in recv on a dead server fails instead of hanging. PG_SERVER_KEEPALIVE
# is the server backend's side: a backend whose client vanished ends, and with it every lock it holds (an advisory
# lock, or a transaction's `pg_advisory_xact_lock`) — the server's own defaults are the kernel's. PG_SERVER_OPTIONS
# asks for them at connect (libpq `options`). Both sides ignore them on a unix socket (Postgres reads the server ones as 0).
PG_TCP_KEEPALIVE = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3,
                    "tcp_user_timeout": 30000}
PG_SERVER_KEEPALIVE = {"tcp_keepalives_idle": 10, "tcp_keepalives_interval": 5, "tcp_keepalives_count": 3,
                       "tcp_user_timeout": 30000}
PG_SERVER_OPTIONS = " ".join(f"-c {k}={v}" for k, v in PG_SERVER_KEEPALIVE.items())


class _PgRow(tuple):
    """A row that reads like sqlite3.Row: by index, by column name, and through dict()."""
    __slots__ = ()
    _index: dict[str, int] = {}

    def __getitem__(self, key):  # type: ignore[override]
        if isinstance(key, str):
            return tuple.__getitem__(self, self._index[key])
        return tuple.__getitem__(self, key)

    def keys(self) -> list[str]:
        return list(self._index)


def _pg_row_factory(cursor):
    names = [c.name for c in cursor.description or ()]
    row_type = type("Row", (_PgRow,), {"__slots__": (), "_index": {n: i for i, n in enumerate(names)}})
    return row_type


def _where(uri: str) -> str:
    """The URI as a log may carry it: user, host, port, database — never the password (GW-REDACT)."""
    try:
        from psycopg.conninfo import conninfo_to_dict

        d = conninfo_to_dict(uri)
    except Exception:  # noqa: BLE001 — an unparsable URI still gets a log line, just not its parts
        return "postgresql://(unparsable URI)"
    return f"postgresql://{d.get('user') or ''}@{d.get('host') or ''}:{d.get('port') or 5432}/{d.get('dbname') or ''}"


class _Sqlite:
    """The SQLite backend: one connection, autocommit (isolation_level=None) — today's store."""
    errors: tuple[type[BaseException], ...] = (sqlite3.Error,)
    unavailable: tuple[type[BaseException], ...] = (sqlite3.OperationalError,)  # the file could not be read or written

    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def execute(self, sql: str, params=()):
        return self.db.execute(sql, params)

    @contextlib.contextmanager
    def transaction(self, name: str | None):
        """BEGIN IMMEDIATE takes the database's write lock up front: a second connection (another
        process on the same file) waits at its own BEGIN until this one commits."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                with contextlib.suppress(sqlite3.Error):
                    self.db.execute("ROLLBACK")
            raise

    def close(self) -> None:
        self.db.close()


class StoreUnavailable(Exception):
    """GW-STORE-OUTAGE: the Postgres store does not answer — no connection could be opened, the one in
    use broke, or the server says it cannot serve."""


class _Postgres:
    """The Postgres backend (GW-STORE): psycopg 3, synchronous, ONE connection in autocommit (as the
    SQLite connection is), used only under the Store's lock, with the vanished-peer keepalives both ways
    (PG_TCP_KEEPALIVE / PG_SERVER_OPTIONS). A call finding no connection opens one and applies the schema; a call whose connection breaks drops it and raises — the failed call is not
    retried ⚖ (a write the server committed before the loss would land twice) — and the next call reconnects."""

    def __init__(self, uri: str):
        import psycopg

        self.uri = uri
        self.where = _where(uri)
        self.conn: psycopg.Connection | None = None
        self.errors: tuple[type[BaseException], ...] = (psycopg.Error, StoreUnavailable)
        # psycopg's class does not say whether the store answers (3.3.6 files SQLSTATE class 54 under OperationalError,
        # the session-ending 25P03 / 25P04 under InternalError): _is_outage decides, for every psycopg.Error.
        self._pg_error = psycopg.Error
        self._connection_error = (psycopg.OperationalError, psycopg.InterfaceError)
        self.unavailable: tuple[type[BaseException], ...] = (StoreUnavailable,)
        self._last_error: str | None = None

    def connect(self) -> None:
        import psycopg

        try:
            # the vanished-peer keepalives both ways (PG_TCP_KEEPALIVE): every store call runs on the event loop
            # under the Store's lock, so a call blocked in recv on a dead primary would freeze the whole loop —
            # streams included — and never raise the error that marks the store unavailable; and a
            # vanished replica's backend would hold create_session_capped's rail lock until the server reaps it
            # prepare_threshold=None, never a server-side prepared statement (GW-STORE §A column the release does
            # not know): a newer release adds columns while this one serves, and a prepared `SELECT *` / `RETURNING *`
            # then fails with `cached plan must not change result type` for as long as the connection lives
            conn = psycopg.connect(self.uri, autocommit=True, connect_timeout=5, options=PG_SERVER_OPTIONS,
                                   row_factory=_pg_row_factory, prepare_threshold=None, **PG_TCP_KEEPALIVE)
            try:
                self._apply_schema(conn)
            except BaseException:
                conn.close()
                raise
        except psycopg.Error as e:
            msg = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
            if msg != self._last_error:  # once per distinct cause, not once per retry
                log.error("db: postgres — UNAVAILABLE, the gateway stays unready until the store answers (%s: %s)",
                          self.where, msg)
                self._last_error = msg
            raise
        self.conn = conn
        self._last_error = None
        log.info("db: postgres %s", self.where)

    def _apply_schema(self, conn) -> None:
        """_SCHEMA translated, plus the additive column migration, in ONE transaction under an advisory
        lock: two replicas starting together never race their CREATE IF NOT EXISTS, and an error midway
        leaves the schema the database had (Postgres DDL is transactional)."""
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key("schema"),))
            for stmt in _PG_SCHEMA_STATEMENTS:
                conn.execute(stmt)
            for table, cols in _ADDED_COLUMNS.items():
                have = {r[0] for r in conn.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s",
                    (table,)).fetchall()}
                for col, decl in cols.items():
                    if col not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {_pg_ddl(decl)}")
                        log.info("db: migrated %s.%s", table, col)

    def _conn(self):
        if self.conn is None or self.conn.closed:
            self.conn = None
            try:
                self.connect()
            except self._pg_error as e:
                raise StoreUnavailable(str(e)) from e
        return self.conn

    def _is_outage(self, e) -> bool:
        """Whether `e` means the store does not answer, not that the server refused the statement (the page's table,
        GW-STORE-OUTAGE §What counts as an outage). An outage: the connection is closed (psycopg's `closed` covers
        `broken`); an OperationalError or InterfaceError with no SQLSTATE — libpq's or psycopg's own word on the
        connection (a DataError with none is a parameter psycopg could not send); SQLSTATE class 08 (connection
        exception), 53 (insufficient resources) or 57 (operator intervention); or a severity of FATAL or PANIC,
        whatever the class — the server ends the session with it, which psycopg may not have noticed yet."""
        if self.conn is None or self.conn.closed:
            return True
        if not e.sqlstate:
            return isinstance(e, self._connection_error)
        if e.sqlstate[:2] in ("08", "53", "57"):
            return True
        return e.diag.severity_nonlocalized in ("FATAL", "PANIC")

    def _raise(self, e):
        """Re-raise `e`: an outage drops the connection and becomes StoreUnavailable; a refused statement stays what it is."""
        if not self._is_outage(e):
            raise e
        self._drop(e)
        raise StoreUnavailable(str(e)) from e

    def _drop(self, e: BaseException) -> None:
        if self.conn is None:  # already dropped by the statement that failed inside a transaction
            return
        log.warning("db: postgres connection lost — the call failed, the next one reconnects (%s: %s)", self.where,
                    str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__)
        if self.conn is not None:
            with contextlib.suppress(Exception):
                self.conn.close()
        self.conn = None

    def execute(self, sql: str, params=()):
        conn = self._conn()
        try:
            return conn.execute(_pg_sql(sql), params)
        except self._pg_error as e:
            self._raise(e)

    @contextlib.contextmanager
    def transaction(self, name: str | None):
        """One transaction holding `pg_advisory_xact_lock(<name>)`: a second process asking for the same
        name waits until this one commits or rolls back (the lock ends with the transaction). `name` None =
        a plain transaction, no lock (the request row and its counter update, all or nothing)."""
        conn = self._conn()
        try:
            with conn.transaction():
                if name is not None:
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key(name),))
                yield
        except self._pg_error as e:
            self._raise(e)

    def close(self) -> None:
        if self.conn is not None:
            with contextlib.suppress(Exception):
                self.conn.close()
            self.conn = None


class Store:
    """One store interface, two backends (GW-STORE): `path` a SQLite path or `:memory:` (the `pvc` /
    `memory` store modes, the fail-open kept), or a postgresql:// URI (the `postgres` mode — never
    failed open: a database that does not answer at start leaves the store unanswering, `ping()` False,
    until a later call reaches it)."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._be: _Sqlite | _Postgres
        if is_postgres(path):
            self.mode = "postgres"
            self._be = _Postgres(path)
            with contextlib.suppress(*self._be.errors):
                self._be.connect()
            return
        self.mode = "memory" if path == ":memory:" else "pvc"
        try:
            self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            if self.mode == "pvc":
                self._db.execute("PRAGMA journal_mode=WAL")
                (integrity,) = self._db.execute("PRAGMA quick_check").fetchone()
                if integrity != "ok":
                    raise sqlite3.DatabaseError(f"quick_check: {integrity}")
            self._apply_schema(migrate=True)
        except sqlite3.Error as e:
            if self.mode == "memory":
                raise
            log.error("db: memory — FAIL-OPEN, sessions do not survive a restart (%s unusable: %s)", path, e)
            self.mode = "memory"
            self._db = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
            self._apply_schema(migrate=False)
        else:
            log.info("db: %s %s", self.mode, path)
        self._db.row_factory = sqlite3.Row
        self._be = _Sqlite(self._db)

    @property
    def unavailable(self) -> tuple[type[BaseException], ...]:
        """GW-STORE-OUTAGE: the exceptions read as "the store does not answer" — Postgres: no connection could be
        opened, the one in use broke, or the server cannot serve (a statement the server refuses is outside the set:
        that call fails, never an outage); SQLite: `sqlite3.OperationalError`, which covers the file being unreadable or unwritable but ALSO
        a bad statement ("no such column") — on SQLite a defect reads as an outage. SQLite is not the production
        backend after ADR-175."""
        return self._be.unavailable

    def _x(self, sql: str, params=()):
        """Every store statement goes through here — written once, in the SQL both backends read."""
        return self._be.execute(sql, params)

    def _apply_schema(self, migrate: bool) -> None:
        """_SCHEMA (+ _migrate on a file) in ONE transaction: one commit, one WAL fsync, instead of
        one per DDL statement under autocommit (~150 → ~40 ms for a fresh file). All or nothing —
        a crash or error midway rolls back to the schema the file had, never a partial one. The
        journal_mode / quick_check pragmas run before it: journal_mode cannot change inside a
        transaction."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _SCHEMA_STATEMENTS:
                self._db.execute(stmt)
            if migrate:
                self._migrate()
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                with contextlib.suppress(sqlite3.Error):
                    self._db.execute("ROLLBACK")
            raise

    def _migrate(self) -> None:
        for table, cols in _ADDED_COLUMNS.items():
            have = {r[1] for r in self._db.execute(f"PRAGMA table_info({table})").fetchall()}
            for col, decl in cols.items():
                if col not in have:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                    log.info("db: migrated %s.%s", table, col)
        # The strike key gained the provider (GW-RAIL-OPENROUTER: a failed-over ride strikes each
        # provider it tried, in the same class): a table built with the old UNIQUE is rebuilt once.
        (sql,) = self._db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'strikes'").fetchone()
        if "UNIQUE (session_id, class, source)" in sql:
            for stmt in _STRIKES_REBUILD_STATEMENTS:
                self._db.execute(stmt)
            log.info("db: migrated strikes — the unique key now carries provider")

    # -- sessions -------------------------------------------------------------------------------
    def _insert_session(self, fields: dict) -> None:
        cols = [c for c in _SESSION_COLS if c in fields]
        self._x(f"INSERT INTO sessions ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", [fields[c] for c in cols])
        # GW-SESSIONS-ENV §A role's effort level: a table of its own, never a `sessions` column — a release from
        # before GW-STORE §A column the release does not know reads that table's rows whole into Session and fails
        # on a column it does not know.
        if fields.get("effort") is not None:
            self._x("INSERT INTO session_efforts (session_id, effort) VALUES (?,?)", (fields["id"], fields["effort"]))

    def create_session(self, **fields) -> Session:
        with self._lock, self._be.transaction(None):
            self._insert_session(fields)
        return self.get_session(fields["id"])  # type: ignore[return-value]

    def create_session_capped(self, max_sessions: int, now: float, **fields) -> Session | None:
        """GW-STORE §One cap across processes: insert the session only while its rail holds fewer than
        `max_sessions` active sessions at `now` — the count and the insert in ONE transaction that holds the
        rail's write lock (SQLite: BEGIN IMMEDIATE; Postgres: pg_advisory_xact_lock on the rail's key), so two
        processes on one store can never both take the last slot. None = the rail was full."""
        with self._lock, self._be.transaction(f"rail-cap:{fields['rail']}"):
            (n,) = self._x("SELECT COUNT(*) FROM sessions WHERE rail = ? AND released_at IS NULL AND expires_at > ?",
                           (fields["rail"], now)).fetchone()
            if int(n) >= max_sessions:
                return None
            self._insert_session(fields)
        return self.get_session(fields["id"])

    def set_version_ran(self, session_id: str, ran: str) -> None:
        """GW-MODEL-VERSION: keep the version the session's first judged request named; a later request never replaces it."""
        with self._lock:
            self._x("UPDATE sessions SET version_ran = ? WHERE id = ? AND version_ran IS NULL", (ran, session_id))

    # -- GW-MODEL-REFUSAL: the held versions, the Claude Code versions seen, and a ride's refusal --------------------
    def hold_version(self, version: str, cli_version: str | None, since: float) -> None:
        """Hold `version` (the first hold stands: a second 404 never moves its time)."""
        with self._lock:
            self._x("INSERT INTO held_versions (version, cli_version, since) VALUES (?,?,?) ON CONFLICT(version) DO NOTHING",
                    (version, cli_version, since))

    def unhold_version(self, version: str) -> None:
        with self._lock:
            self._x("DELETE FROM held_versions WHERE version = ?", (version,))

    def held_versions(self) -> dict[str, dict]:
        """{version: {cli_version, since}} of every stored hold."""
        with self._lock:
            rows = self._x("SELECT version, cli_version, since FROM held_versions").fetchall()
        return {r[0]: {"cli_version": r[1], "since": float(r[2])} for r in rows}

    def cli_seen_set(self, cli_version: str, at: float) -> None:
        """The last request seen from a Claude Code version; an older time never replaces a newer one."""
        with self._lock:
            self._x("INSERT INTO cli_seen (cli_version, seen_at) VALUES (?,?) ON CONFLICT(cli_version) DO UPDATE SET"
                    " seen_at = excluded.seen_at WHERE excluded.seen_at >= cli_seen.seen_at", (cli_version, at))

    def cli_seen(self) -> dict[str, float]:
        with self._lock:
            rows = self._x("SELECT cli_version, seen_at FROM cli_seen").fetchall()
        return {r[0]: float(r[1]) for r in rows}

    def set_refused(self, session_id: str, at: float) -> None:
        with self._lock:
            self._x("UPDATE sessions SET refused_at = ? WHERE id = ? AND refused_at IS NULL", (at, session_id))

    def set_refused_ok(self, session_id: str) -> None:
        """A 2xx on the family after the refusal (a 2xx before it counts for nothing)."""
        with self._lock:
            self._x("UPDATE sessions SET refused_ok = 1 WHERE id = ? AND refused_at IS NOT NULL", (session_id,))

    def session_refused(self, session_id: str) -> bool:
        """Whether the session's dispatched version was answered 404 and its family got no 2xx after that."""
        with self._lock:
            row = self._x("SELECT 1 FROM sessions WHERE id = ? AND refused_at IS NOT NULL AND refused_ok IS NULL", (session_id,)).fetchone()
        return row is not None

    def version_runs(self) -> list[tuple[str | None, str, str, str, str]]:
        """GW-MODEL-VERSION: (caller, role, model, version, version_ran) of every anthropic session dispatched on an exact
        version whose first judged request is on file, oldest first."""
        with self._lock:
            rows = self._x("SELECT caller, role, model, version, version_ran FROM sessions"
                           " WHERE rail = 'anthropic' AND version IS NOT NULL AND version_ran IS NOT NULL"
                           " ORDER BY created_at, id").fetchall()
        return [(r[0], r[1], r[2], r[3], r[4]) for r in rows]

    def get_session(self, session_id: str) -> Session | None:
        with self._lock:
            row = self._x("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return _session(row) if row else None

    def session_effort(self, session_id: str) -> str | None:
        """The effort level the session was admitted with; None = it has none."""
        with self._lock:
            row = self._x("SELECT effort FROM session_efforts WHERE session_id = ?", (session_id,)).fetchone()
        return row[0] if row else None

    def sessions_by_task(self, task: str) -> list[Session]:
        """Every session carrying exactly `task` (GET /sessions?task= — GW-SESSIONS-AUTH), released
        and expired included, oldest first. `task` is an original column, so the `sessions_task`
        index lives in _SCHEMA (CREATE INDEX IF NOT EXISTS is idempotent on an existing table and
        needs no _migrate step)."""
        with self._lock:
            rows = self._x("SELECT * FROM sessions WHERE task = ? ORDER BY created_at, id", (task,)).fetchall()
        return [_session(r) for r in rows]

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        with self._lock:
            row = self._x("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()
        return _session(row) if row else None

    def release(self, session_id: str, now: float | None = None, reason: str = "released") -> Session | None:
        now = time.time() if now is None else now
        with self._lock:
            self._x(
                "UPDATE sessions SET released_at = ?, release_reason = ? WHERE id = ? AND released_at IS NULL",
                (now, reason, session_id),
            )
        return self.get_session(session_id)

    def set_live_pod(self, session_id: str, namespace: str | None, pod: str | None, uid: str | None) -> None:
        with self._lock:
            self._x("UPDATE sessions SET live_namespace = ?, live_pod = ?, live_pod_uid = ? WHERE id = ?",
                             (namespace, pod, uid, session_id))

    def live_sessions(self, now: float) -> list[Session]:
        """ACTIVE sessions with a known pod — the reaper's work list."""
        with self._lock:
            rows = self._x(
                "SELECT * FROM sessions WHERE released_at IS NULL AND expires_at > ? AND live_pod IS NOT NULL", (now,)
            ).fetchall()
        return [_session(r) for r in rows]

    def deliver_env(self, session_id: str, token_hash: str, now: float) -> bool:
        """GW-SESSIONS-PULL's at-most-once write: store the freshly minted token's hash and stamp
        `env_delivered_at` — only on a bound row not yet delivered. False = someone pulled first
        (one conditional UPDATE, so two racing pulls cannot both win)."""
        with self._lock:
            cur = self._x(
                "UPDATE sessions SET token_hash = ?, env_delivered_at = ? WHERE id = ? AND env_delivered_at IS NULL"
                " AND bind_serviceaccount IS NOT NULL",
                (token_hash, now, session_id),
            )
            return cur.rowcount == 1

    def rotate_pulled_token(self, sid: str, previous: str, replacement: str, now: float) -> bool:
        """Atomically replace only a still-active delivered token; racing reads cannot both win."""
        with self._lock:
            cur = self._x(
                "UPDATE sessions SET token_hash=? WHERE id=? AND token_hash=?"
                " AND harness='codex' AND env_delivered_at IS NOT NULL"
                " AND released_at IS NULL AND expires_at>? AND live_pod_uid IS NOT NULL",
                (replacement, sid, previous, now),
            )
            return cur.rowcount == 1

    def active_duplicates(self, stack: str, task: str, rnd: int, attempt: int, caller: str | None, pod: str | None,
                          now: float) -> list[str]:
        """ACTIVE sessions the same caller admitted for (stack, task, round, attempt) and the same bound
        pod (NULL = unbound) — the ids a re-admission supersedes."""
        with self._lock:
            rows = self._x(
                "SELECT id FROM sessions WHERE stack = ? AND task = ? AND round = ? AND attempt = ? AND caller IS ?"
                " AND bind_pod IS ? AND released_at IS NULL AND expires_at > ?",
                (stack, task, rnd, attempt, caller, pod, now)).fetchall()
        return [r[0] for r in rows]

    def active_count(self, rail: str, now: float | None = None) -> int:
        now = time.time() if now is None else now
        with self._lock:
            (n,) = self._x(
                "SELECT COUNT(*) FROM sessions WHERE rail = ? AND released_at IS NULL AND expires_at > ?",
                (rail, now),
            ).fetchone()
        return int(n)

    def active_counts(self, now: float | None = None) -> dict[str, int]:
        now = time.time() if now is None else now
        with self._lock:
            rows = self._x(
                "SELECT rail, COUNT(*) AS n FROM sessions WHERE released_at IS NULL AND expires_at > ? GROUP BY rail",
                (now,),
            ).fetchall()
        return {r["rail"]: int(r["n"]) for r in rows}

    # -- requests -------------------------------------------------------------------------------
    def record_request(
        self, session_id: str, status: int, upstream_ms: int, usage: Usage | None = None, ts: float | None = None,
        incomplete: str | None = None, provider: str = "", once: bool = False, ended: str | None = None,
    ) -> bool:
        """The request row and its session's counter update, in ONE transaction — both land or neither does.
        `once` (GW-STORE-OUTAGE's flush of a buffered row): the row is written only when no row of the session
        carries the same (ts, status, upstream_ms) — a write whose commit landed before its connection broke is
        not written twice. False = that row was already there, nothing written."""
        ts = time.time() if ts is None else ts
        u = usage or Usage()
        values = (session_id, ts, status, upstream_ms, u.tokens_in, u.tokens_out, u.tokens_cache_read, u.tokens_cache_write,
                  incomplete, provider, ended)
        cols = ("INSERT INTO requests (session_id, ts, status, upstream_ms, tokens_in, tokens_out, tokens_cache_read,"
                " tokens_cache_write, incomplete, provider, ended)")
        with self._lock, self._be.transaction(None):
            if once:
                cur = self._x(cols + " SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM requests"
                              " WHERE session_id = ? AND ts = ? AND status = ? AND upstream_ms = ?)",
                              (*values, session_id, ts, status, upstream_ms))
                if cur.rowcount != 1:
                    return False
            else:
                self._x(cols + " VALUES (?,?,?,?,?,?,?,?,?,?,?)", values)
            self._x(
                "UPDATE sessions SET requests = requests + 1, tokens_in = tokens_in + ?, tokens_out = tokens_out + ?,"
                " tokens_cache_read = tokens_cache_read + ?, tokens_cache_write = tokens_cache_write + ?,"
                " requests_incomplete = requests_incomplete + ? WHERE id = ?",
                (u.tokens_in, u.tokens_out, u.tokens_cache_read, u.tokens_cache_write, 1 if incomplete else 0, session_id),
            )
        return True

    # -- captures (GW-CODEX-CAPTURE: the four-boundary records of a scoped codex ride) ------------
    def record_capture(self, session_id: str, seq: int, boundary: str, ts: float, record: str) -> None:
        with self._lock:
            self._x("INSERT INTO captures (session_id, seq, boundary, ts, record) VALUES (?,?,?,?,?)",
                             (session_id, seq, boundary, ts, record))

    def capture_count(self, session_id: str) -> int:
        with self._lock:
            (n,) = self._x("SELECT COUNT(*) FROM captures WHERE session_id = ?", (session_id,)).fetchone()
        return int(n)

    def captures(self, session_id: str) -> list[str]:
        with self._lock:
            rows = self._x("SELECT record FROM captures WHERE session_id = ? ORDER BY seq", (session_id,)).fetchall()
        return [r[0] for r in rows]

    def purge_captures(self, before: float) -> int:
        """Bounded retention: records older than `before` go (the bundle lives in restricted storage
        for review, never here for long)."""
        with self._lock:
            cur = self._x("DELETE FROM captures WHERE ts < ?", (before,))
        return cur.rowcount

    def rail_usage_since(self, rail: str, since: float) -> list[tuple[float, str, int, int, int, int]]:
        """The rail's metered (2xx) requests since `since`, ascending: (ts, session model, tokens_in,
        cache_read, cache_write, tokens_out) — the window-draw ledger (GW-SESSIONS-CAPACITY)."""
        with self._lock:
            rows = self._x(
                "SELECT r.ts, s.model, r.tokens_in, r.tokens_cache_read, r.tokens_cache_write, r.tokens_out"
                " FROM requests r JOIN sessions s ON s.id = r.session_id"
                " WHERE s.rail = ? AND r.ts >= ? AND r.status BETWEEN 200 AND 299 ORDER BY r.ts",
                (rail, since),
            ).fetchall()
        return [(float(r[0]), r[1], int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in rows]

    def session_providers(self, session_id: str) -> set[str]:
        """The providers this session's 2xx answers were attributed to (GW-RAIL-OPENROUTER)."""
        with self._lock:
            rows = self._x(
                "SELECT DISTINCT provider FROM requests WHERE session_id = ? AND provider <> '' AND status BETWEEN 200 AND 299",
                (session_id,)).fetchall()
        return {r[0] for r in rows}

    def cell_outcomes(self, rail: str, model: str, canaries: bool = True) -> dict[str, tuple[int, int]]:
        """Per provider of (rail, model): (clean rides, judged rides) — a ride = a session whose
        2xx answers that provider served and whose LATEST outcome is reported; clean = that outcome
        is `clean` (GW-RAIL-OPENROUTER §Selection: the clean-ride rate the order reads). Provider
        `''` is the model's own cell — the only one on the rails that pin none (the Go rail's clean
        rate, GW-MODEL-TIERS §The rail choice), the unattributed rides on openrouter. `canaries=False` leaves the entry
        canary sessions out (GW-CATALOG-CODEX-CANARY: a canary's own `clean` counts only as the verdict judges it)."""
        with self._lock:
            rows = self._x(
                "SELECT p.provider, o.class, COUNT(*) FROM"
                " (SELECT DISTINCT r.session_id, r.provider FROM requests r JOIN sessions s ON s.id = r.session_id"
                "  WHERE s.rail = ? AND s.model = ? AND r.status BETWEEN 200 AND 299" + ("" if canaries else " AND s.canary_provider IS NULL") + ") p"
                " JOIN outcomes o ON o.id = (SELECT id FROM outcomes WHERE session_id = p.session_id ORDER BY id DESC LIMIT 1)"
                " GROUP BY p.provider, o.class", (rail, model)).fetchall()
        out: dict[str, list[int]] = {}
        for provider, klass, n in rows:
            cell = out.setdefault(provider, [0, 0])
            cell[1] += int(n)
            if klass == "clean":
                cell[0] += int(n)
        return {p: (c[0], c[1]) for p, c in out.items()}

    # -- outcomes + strikes (GW-SESSIONS-OUTCOME) ---------------------------------------------
    def add_outcome(self, session_id: str, klass: str, sub: str | None, evidence: str | None, reporter: str | None,
                    at: float) -> dict:
        with self._lock:
            (row,) = self._x(
                "INSERT INTO outcomes (session_id, class, subclass, evidence, reporter, at) VALUES (?,?,?,?,?,?) RETURNING *",
                (session_id, klass, sub, evidence, reporter, at),
            ).fetchall()
        return dict(row)

    def outcome_by(self, session_id: str, reporter: str | None) -> dict | None:
        with self._lock:
            row = self._x(
                "SELECT * FROM outcomes WHERE session_id = ? AND reporter IS ? ORDER BY id DESC LIMIT 1", (session_id, reporter)
            ).fetchone()
        return dict(row) if row else None

    def latest_outcome(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._x("SELECT * FROM outcomes WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
        return dict(row) if row else None

    def add_strike(self, stack: str, task: str, rail: str, model: str, provider: str, klass: str, scope: str, source: str,
                   session_id: str, at: float, harness: str = "") -> bool:
        """One strike per (session, class, source); False = it was already counted."""
        with self._lock:
            cur = self._x(
                "INSERT INTO strikes (stack, task, rail, model, provider, class, scope, source, session_id, at, harness)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (stack, task, rail, model, provider, klass, scope, source, session_id, at, harness),
            )
            return cur.rowcount == 1

    def refute_strikes(self, stack: str, task: str, rail: str, model: str, at: float, providers: set[str] = frozenset(),
                       harness: str = "", twins: set[str] = frozenset()) -> int:
        """A clean outcome on (rail, model) refutes the task's counted model strikes on that model and
        its cell strikes on the cells the ride touched: (rail, model, '') and (rail, model, p) for each
        provider p the session rode (GW-RAIL-OPENROUTER: a provider-scoped strike is refuted only by
        a clean ride on that provider); and its harness strikes on the session's harness, whatever the
        cell (§Harness-scoped strikes: a clean ride proves the harness's machinery works)."""
        ps = sorted(providers)
        marks = ",".join("?" for _ in ps)
        ts = sorted(twins)  # the model's twins: a model-scoped strike on one is refuted from either (GW-SESSIONS-RETRY §A strike crosses the twins)
        tmarks = ",".join("?" for _ in ts)
        with self._lock:
            cur = self._x(
                "UPDATE strikes SET refuted_at = ? WHERE stack = ? AND task = ? AND refuted_at IS NULL AND at <= ?"
                " AND ((scope = 'harness' AND harness = ? AND harness != '')"
                " OR (scope != 'harness' AND model = ? AND (scope = 'model' OR (rail = ? AND (provider = ''"
                + (f" OR provider IN ({marks})" if ps else "") + "))))"
                + (f" OR (scope = 'model' AND model IN ({tmarks}))" if ts else "") + ")",
                (at, stack, task, at, harness, model, rail, *ps, *ts),
            )
            return cur.rowcount

    def strikes_for(self, stack: str, task: str, counted_only: bool = True) -> list[dict]:
        q = "SELECT * FROM strikes WHERE stack = ? AND task = ?" + (" AND refuted_at IS NULL" if counted_only else "") + " ORDER BY id"
        with self._lock:
            rows = self._x(q, (stack, task)).fetchall()
        return [dict(r) for r in rows]

    def requests_for(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._x(
                "SELECT * FROM requests WHERE session_id = ? ORDER BY id", (session_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- the Go catalog's last good snapshots (GW-CATALOG-GO) ---------------------------------
    def snapshot_save(self, source: str, fetched_at: float, body: dict) -> int:
        """Replace the source's last good snapshot (one row per source); returns the row's new version."""
        with self._lock:
            (version,) = self._x(
                "INSERT INTO catalog_snapshots (source, fetched_at, body, version) VALUES (?,?,?,1)"
                " ON CONFLICT(source) DO UPDATE SET fetched_at = excluded.fetched_at, body = excluded.body,"
                " version = catalog_snapshots.version + 1 RETURNING version",
                (source, fetched_at, json.dumps(body, sort_keys=True, separators=(",", ":"))),
            ).fetchone()
        return int(version)

    def snapshot_version(self, source: str) -> int | None:
        """The row's version (None = no row): one indexed read, so a cached copy checks it before every use."""
        with self._lock:
            row = self._x("SELECT version FROM catalog_snapshots WHERE source = ?", (source,)).fetchone()
        return None if row is None else int(row[0])

    def snapshot_load(self, source: str) -> tuple[float, dict] | None:
        with self._lock:
            row = self._x("SELECT fetched_at, body FROM catalog_snapshots WHERE source = ?", (source,)).fetchone()
        if row is None:
            return None
        try:
            return float(row[0]), json.loads(row[1])
        except ValueError:
            log.error("db: catalog_snapshots.%s is not JSON — ignored (the next refresh replaces it)", source)
            return None

    # -- the wire record (GW-WIRE-RECORD): the latest answer of each vendor read, one row per source ----
    def wire_ok(self, source: str, cls: str, url: str, status: int, content_type: str, body: bytes, sha256: str,
                fetched_at: float, complete: bool) -> None:
        with self._lock:
            self._x(
                "INSERT INTO wire_records (source, class, url, status, content_type, body, bytes, sha256, fetched_at, complete,"
                " last_error, last_error_at) VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL)"
                " ON CONFLICT(source) DO UPDATE SET class = excluded.class, url = excluded.url, status = excluded.status,"
                " content_type = excluded.content_type, body = excluded.body, bytes = excluded.bytes, sha256 = excluded.sha256,"
                " fetched_at = excluded.fetched_at, complete = excluded.complete, last_error = NULL, last_error_at = NULL",
                (source, cls, url, status, content_type, body, len(body), sha256, fetched_at, 1 if complete else 0))

    def wire_fail(self, source: str, cls: str, url: str, error: str, at: float) -> None:
        """A failed read: the last good answer stays; the failure is recorded beside it."""
        with self._lock:
            self._x(
                "INSERT INTO wire_records (source, class, url, last_error, last_error_at) VALUES (?,?,?,?,?)"
                " ON CONFLICT(source) DO UPDATE SET last_error = excluded.last_error, last_error_at = excluded.last_error_at",
                (source, cls, url, error, at))

    def wire_get(self, source: str) -> dict | None:
        with self._lock:
            row = self._x("SELECT * FROM wire_records WHERE source = ?", (source,)).fetchone()
        return dict(row) if row is not None else None

    def wire_all(self) -> list[dict]:
        with self._lock:
            rows = self._x("SELECT * FROM wire_records ORDER BY source").fetchall()
        return [dict(r) for r in rows]

    # -- the OpenRouter catalog's cells + the canary meter (GW-CATALOG-OR) ----------------------
    def cells_sync(self, pairs: list[tuple[str, str]], now: float) -> int:
        """Every (model, provider) the snapshot carries gets a row; a pair new to the table enters as
        `candidate`. Returns how many entered."""
        n = 0
        with self._lock:
            for model, provider in set(pairs):
                cur = self._x("INSERT INTO provider_cells (model, provider, state, class, since, cooldown_until)"
                              " VALUES (?,?,'candidate',NULL,?,NULL) ON CONFLICT DO NOTHING", (model, provider, now))
                n += cur.rowcount
        return n

    def cell_get(self, model: str, provider: str) -> dict | None:
        with self._lock:
            row = self._x("SELECT * FROM provider_cells WHERE model = ? AND provider = ?", (model, provider)).fetchone()
        return dict(row) if row else None

    def cell_states(self, model: str) -> dict[str, dict]:
        with self._lock:
            rows = self._x("SELECT * FROM provider_cells WHERE model = ?", (model,)).fetchall()
        return {r["provider"]: dict(r) for r in rows}

    def cell_set(self, model: str, provider: str, state: str, klass: str | None, now: float, cooldown_until: float | None) -> None:
        """A verdict on the cell: its state, class and cooldown — and the re-try horizon of any 429'd
        canary before it is cleared (a verdict resets the backoff)."""
        with self._lock:
            self._x(
                "INSERT INTO provider_cells (model, provider, state, class, since, cooldown_until) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(model, provider) DO UPDATE SET state = excluded.state, class = excluded.class,"
                " since = excluded.since, cooldown_until = excluded.cooldown_until,"
                " retry_at = NULL, backoff_s = NULL, limit_source = NULL",
                (model, provider, state, klass, now, cooldown_until))

    def cell_throttle(self, model: str, provider: str, retry_at: float, backoff_s: float, limit_source: str | None,
                      now: float) -> None:
        """A 429'd canary on the cell (GW-CATALOG-OR §The entry canary, operator 2026-10-22): no verdict —
        the row reads `candidate` (a canary rides only a candidate cell: a new row enters as one, a row
        back from exclusion is written as one — its old class and cooldown cleared, since a verdict is
        what re-excludes it), the horizon and its step are written."""
        with self._lock:
            self._x(
                "INSERT INTO provider_cells (model, provider, state, class, since, cooldown_until, retry_at, backoff_s, limit_source)"
                " VALUES (?,?,'candidate',NULL,?,NULL,?,?,?)"
                " ON CONFLICT(model, provider) DO UPDATE SET state = 'candidate', class = NULL, cooldown_until = NULL,"
                " retry_at = excluded.retry_at, backoff_s = excluded.backoff_s, limit_source = excluded.limit_source",
                (model, provider, now, retry_at, backoff_s, limit_source))

    def cells_count(self, now: float) -> dict[str, int]:
        """Cells by state at `now` — an exclusion past its cooldown counts as a candidate."""
        with self._lock:
            rows = self._x("SELECT state, cooldown_until, COUNT(*) AS n FROM provider_cells GROUP BY state, cooldown_until").fetchall()
        out: dict[str, int] = {}
        for r in rows:
            state = "candidate" if r["state"] == "excluded" and r["cooldown_until"] is not None and now >= r["cooldown_until"] else r["state"]
            out[state] = out.get(state, 0) + int(r["n"])
        return out

    # -- the codex catalog's canary states (GW-CATALOG-CODEX-CANARY) -------------------------------
    def codex_cell_get(self, cid: str) -> dict | None:
        with self._lock:
            row = self._x("SELECT * FROM codex_cells WHERE id = ?", (cid,)).fetchone()
        return dict(row) if row else None

    def codex_cell_set(self, cid: str, state: str, klass: str | None, now: float, cooldown_until: float | None) -> None:
        """A verdict on the id: its state, class and cooldown; any backoff before it is cleared."""
        with self._lock:
            self._x(
                "INSERT INTO codex_cells (id, state, class, since, cooldown_until) VALUES (?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET state = excluded.state, class = excluded.class, since = excluded.since,"
                " cooldown_until = excluded.cooldown_until, retry_at = NULL, backoff_s = NULL",
                (cid, state, klass, now, cooldown_until))

    def codex_cell_throttle(self, cid: str, retry_at: float, backoff_s: float, now: float) -> None:
        """A 429'd canary on the id: no verdict — it reads `candidate`, the horizon and its step are written."""
        with self._lock:
            self._x(
                "INSERT INTO codex_cells (id, state, class, since, cooldown_until, retry_at, backoff_s) VALUES (?,'candidate',NULL,?,NULL,?,?)"
                " ON CONFLICT(id) DO UPDATE SET state = 'candidate', class = NULL, cooldown_until = NULL,"
                " retry_at = excluded.retry_at, backoff_s = excluded.backoff_s",
                (cid, now, retry_at, backoff_s))

    def canary_sessions_since(self, since: float, rail: str = "openrouter") -> int:
        """The canary admissions the per-refresh cap counts: canary sessions since `since`, minus those
        with no verdict. Openrouter: a 429 on the ride and no `clean` outcome after it (GW-CATALOG-OR §The entry
        canary, operator 2026-10-22: a 429'd canary consumes no admission). Codex: the ride's LAST request was
        answered 429 (GW-CATALOG-CODEX-CANARY §The verdict — a 429 the ride got past counts)."""
        if rail == "codex":
            no_verdict = ("COALESCE((SELECT r.status FROM requests r WHERE r.session_id = s.id ORDER BY r.id DESC LIMIT 1), 0) = 429")
        else:
            no_verdict = ("(EXISTS (SELECT 1 FROM requests r WHERE r.session_id = s.id AND r.status = 429)"
                          " AND NOT EXISTS (SELECT 1 FROM outcomes o WHERE o.session_id = s.id AND o.class = 'clean'))")
        with self._lock:
            (n,) = self._x(
                "SELECT COUNT(*) FROM sessions s WHERE s.canary_provider IS NOT NULL AND s.rail = ? AND s.created_at >= ?"
                f" AND NOT ({no_verdict})",
                (rail, since)).fetchone()
        return int(n)

    def session_last_request(self, session_id: str) -> dict | None:
        """The session's last recorded request: `status` and `ended` (how a codex request ended; NULL = not recorded)
        — None when the session has no request on file."""
        with self._lock:
            row = self._x("SELECT status, ended FROM requests WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                          (session_id,)).fetchone()
        return dict(row) if row else None

    def codex_last_tried(self) -> dict[str, float]:
        """When each codex id's latest canary was admitted, whatever came of it: `codex/<id>` → created_at."""
        with self._lock:
            rows = self._x("SELECT model, MAX(created_at) AS t FROM sessions WHERE canary_provider = 'codex' GROUP BY model").fetchall()
        return {r["model"].removeprefix("codex/"): float(r["t"]) for r in rows}

    def session_throttled(self, session_id: str) -> bool:
        """Whether the session's ride saw an upstream 429 (the ledger's fact) — a canary's no-verdict."""
        with self._lock:
            row = self._x("SELECT 1 FROM requests WHERE session_id = ? AND status = 429 LIMIT 1", (session_id,)).fetchone()
        return row is not None

    def session_last_throttled(self, session_id: str) -> bool:
        """Whether the session's LAST relayed upstream answer was a 429 — a consumer's non-clean outcome
        after it is a capacity death, no strike (GW-SESSIONS-OUTCOME §The store)."""
        with self._lock:
            row = self._x("SELECT status FROM requests WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                                   (session_id,)).fetchone()
        return row is not None and row["status"] == 429

    def canary_usage_since(self, since: float) -> list[tuple[str, str, int, int, int, int]]:
        """The canary sessions' 2xx requests since `since`: (model, provider, tokens_in, cache_read,
        cache_write, tokens_out) — the budget meter's ledger."""
        with self._lock:
            rows = self._x(
                "SELECT s.model, s.canary_provider, r.tokens_in, r.tokens_cache_read, r.tokens_cache_write, r.tokens_out"
                " FROM requests r JOIN sessions s ON s.id = r.session_id"
                " WHERE s.canary_provider IS NOT NULL AND s.rail = 'openrouter' AND r.ts > ? AND r.status BETWEEN 200 AND 299", (since,)).fetchall()
        return [(r[0], r[1], int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in rows]

    def meta_get(self, key: str) -> float | None:
        with self._lock:
            row = self._x("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return float(row[0]) if row else None

    def meta_set(self, key: str, value: float) -> None:
        with self._lock:
            self._x("INSERT INTO meta (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    # -- the capacity marks (GW-SESSIONS-CAPACITY §Shared across replicas, §Kept across a restart) --------------
    # One row per mark the admission's capacity state holds — the ONLY copy: capacity.py reads it at decision
    # time, so a mark set or cleared through one store client (replica) is what every other one answers by,
    # and a new gateway on the same DB starts from it: `kind` cooled (key `rail|model|provider`)
    # | latched (the rail) | rejected (`rail|<credential fingerprint>`, with the mark's stack, at = since,
    # backoff; until = its next re-verification) | hold (`rail|<fingerprint>`: the last backoff a
    # credential's rejection doubled from — no expiry, so `until` is NULL; cleared by the same events
    # that clear the rejection). Never a credential value: the fingerprint is a sha256 prefix. A new
    # table, so `CREATE TABLE IF NOT EXISTS` in _SCHEMA builds it on an existing PVC (no _migrate step).
    def mark_set(self, kind: str, key: str, until: float | None, stack: str | None = None, at: float | None = None,
                 backoff: float | None = None) -> None:
        with self._lock:
            self._x(
                "INSERT INTO capacity_marks (kind, key, until, stack, at, backoff) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(kind, key) DO UPDATE SET until = excluded.until, stack = excluded.stack, at = excluded.at,"
                " backoff = excluded.backoff",
                (kind, key, until, stack, at, backoff))

    def mark_delete(self, kind: str, key: str) -> None:
        with self._lock:
            self._x("DELETE FROM capacity_marks WHERE kind = ? AND key = ?", (kind, key))

    def marks_load(self, kind: str | None = None) -> list[dict]:
        """Every stored mark (of `kind`, when named), as written (the caller judges expiry: a cooldown's
        `until` is an expiry, a probe rail's rejected `until` is a due time)."""
        with self._lock:
            if kind is None:
                rows = self._x("SELECT kind, key, until, stack, at, backoff FROM capacity_marks ORDER BY kind, key").fetchall()
            else:
                rows = self._x("SELECT kind, key, until, stack, at, backoff FROM capacity_marks WHERE kind = ? ORDER BY key",
                               (kind,)).fetchall()
        return [dict(r) for r in rows]

    def mark_get(self, kind: str, key: str) -> dict | None:
        """One stored mark, or None (GW-SESSIONS-CAPACITY §Shared across replicas: read at decision time)."""
        with self._lock:
            row = self._x("SELECT kind, key, until, stack, at, backoff FROM capacity_marks WHERE kind = ? AND key = ?",
                          (kind, key)).fetchone()
        return dict(row) if row else None

    def marks_prefixed(self, kind: str, prefix: str) -> list[dict]:
        """The marks of `kind` whose key starts with `prefix` — compared with substr, never LIKE (a model
        id may carry `_`, LIKE's wildcard)."""
        with self._lock:
            rows = self._x("SELECT kind, key, until, stack, at, backoff FROM capacity_marks WHERE kind = ? AND substr(key, 1, ?) = ?"
                           " ORDER BY key", (kind, len(prefix), prefix)).fetchall()
        return [dict(r) for r in rows]

    def marks_clear(self, marks: list[tuple[str, str]]) -> list[dict]:
        """Delete the named (kind, key) marks in ONE statement; return the rows that existed (a 2xx clears
        whatever any replica set — one round trip whether or not a mark was there)."""
        if not marks:
            return []
        where = " OR ".join("(kind = ? AND key = ?)" for _ in marks)
        with self._lock:
            rows = self._x(f"DELETE FROM capacity_marks WHERE {where} RETURNING kind, key, until",
                           tuple(v for m in marks for v in m)).fetchall()
        return [dict(r) for r in rows]

    # -- the readings (GW-SESSIONS-CAPACITY §Shared across replicas, GW-CODEX-HEADROOM) ----------------
    # `utilization_readings`: the subscription's last-seen `anthropic-ratelimit-unified-<w>-*` per (rail, window),
    # an older reading never replacing a newer one. `headroom_snapshots`: one account headroom snapshot per rail
    # (codex, opencode), written only when strictly newer than the stored one — the compare is the statement's,
    # so two replicas accepting reports at once keep the newest. `windows` = JSON [[used 0–1, resets_at, key], …].
    def readings_set(self, rail: str, seen: dict[str, tuple[float, float]], seen_at: float) -> None:
        if not seen:
            return
        values = ",".join("(?,?,?,?,?)" for _ in seen)
        with self._lock:
            self._x("INSERT INTO utilization_readings (rail, win, utilization, resets_at, seen_at) VALUES " + values
                    + " ON CONFLICT(rail, win) DO UPDATE SET utilization = excluded.utilization, resets_at = excluded.resets_at,"
                    " seen_at = excluded.seen_at WHERE excluded.seen_at >= utilization_readings.seen_at",
                    tuple(v for w, (u, r) in seen.items() for v in (rail, w, u, r, seen_at)))

    def readings_get(self, rail: str) -> dict[str, tuple[float, float, float]]:
        """{window: (utilization, resets_at, seen_at)} for the rail."""
        with self._lock:
            rows = self._x("SELECT win, utilization, resets_at, seen_at FROM utilization_readings WHERE rail = ?", (rail,)).fetchall()
        return {r[0]: (float(r[1]), float(r[2]), float(r[3])) for r in rows}

    # `usage_scopes` / `scope_claims` (GW-METRICS §The usage scopes are read): one reading per (rail, scope) and one claim per
    # (rail, model), each replaced by a later answer — the compare is the statement's, so two replicas keep the newest.
    def scopes_set(self, rail: str, readings: dict[str, tuple[float, float, bool]], claim: tuple[str, str] | None, seen_at: float) -> None:
        """Store one answer's scope readings {scope: (utilization, resets_at, at_limit)} and, when it claimed one, `claim` = (model, scope)."""
        with self._lock:
            if readings:
                values = ",".join("(?,?,?,?,?,?)" for _ in readings)
                self._x("INSERT INTO usage_scopes (rail, scope, utilization, resets_at, at_limit, seen_at) VALUES " + values
                        + " ON CONFLICT(rail, scope) DO UPDATE SET utilization = excluded.utilization, resets_at = excluded.resets_at,"
                        " at_limit = excluded.at_limit, seen_at = excluded.seen_at WHERE excluded.seen_at >= usage_scopes.seen_at",
                        tuple(v for sc, (u, r, al) in readings.items() for v in (rail, sc, u, r, 1 if al else 0, seen_at)))
            if claim is not None:
                self._x("INSERT INTO scope_claims (rail, model, scope, seen_at) VALUES (?,?,?,?)"
                        " ON CONFLICT(rail, model) DO UPDATE SET scope = excluded.scope, seen_at = excluded.seen_at"
                        " WHERE excluded.seen_at >= scope_claims.seen_at", (rail, claim[0], claim[1], seen_at))

    def scopes_get(self, rail: str) -> dict[str, tuple[float, float, bool]]:
        """{scope: (utilization, resets_at, at_limit)} for the rail."""
        with self._lock:
            rows = self._x("SELECT scope, utilization, resets_at, at_limit FROM usage_scopes WHERE rail = ?", (rail,)).fetchall()
        return {r[0]: (float(r[1]), float(r[2]), bool(r[3])) for r in rows}

    def scope_claims_get(self, rail: str) -> dict[str, str]:
        """{model: scope} for the rail."""
        with self._lock:
            rows = self._x("SELECT model, scope FROM scope_claims WHERE rail = ?", (rail,)).fetchall()
        return {r[0]: r[1] for r in rows}

    def headroom_save(self, rail: str, observed_at: float, source: str, limited: bool, windows: list) -> bool:
        """Store the snapshot when it is strictly newer than the stored one; False = an older or equal one stands."""
        with self._lock:
            cur = self._x(
                "INSERT INTO headroom_snapshots (rail, observed_at, source, limited, windows) VALUES (?,?,?,?,?)"
                " ON CONFLICT(rail) DO UPDATE SET observed_at = excluded.observed_at, source = excluded.source,"
                " limited = excluded.limited, windows = excluded.windows WHERE excluded.observed_at > headroom_snapshots.observed_at",
                (rail, observed_at, source, 1 if limited else 0, json.dumps(windows)))
            return cur.rowcount == 1

    def headroom_load(self, rail: str) -> dict | None:
        with self._lock:
            row = self._x("SELECT observed_at, source, limited, windows FROM headroom_snapshots WHERE rail = ?", (rail,)).fetchone()
        if row is None:
            return None
        return {"observed_at": float(row[0]), "source": row[1], "limited": bool(row[2]), "windows": json.loads(row[3])}

    # -- the codex turn state (GW-RAIL-CODEX §Opaque turn state) ------------------------------------------
    # One row per session: the (account, turn) the state is bound to, the upstream-issued value (NULL until the
    # turn's first successful answer carries one) and `seq`, the recency order the LRU bound evicts by.
    def turn_state_begin(self, session_id: str, account: str | None, turn: str, max_turns: int) -> str | None:
        """A request in (account, turn): a new key resets the row to no state; the row becomes the most recent;
        rows past the `max_turns` most recent are evicted. Returns the state bound to the key (None = none)."""
        with self._lock, self._be.transaction("codex-turn-state"):
            row = self._x("SELECT account, turn, state FROM codex_turn_states WHERE session_id = ?", (session_id,)).fetchone()
            (seq,) = self._x("SELECT COALESCE(MAX(seq), 0) + 1 FROM codex_turn_states").fetchone()
            if row is None or (row[0], row[1]) != (account, turn):
                state = None
                self._x("INSERT INTO codex_turn_states (session_id, account, turn, state, seq) VALUES (?,?,?,NULL,?)"
                        " ON CONFLICT(session_id) DO UPDATE SET account = excluded.account, turn = excluded.turn, state = NULL,"
                        " seq = excluded.seq", (session_id, account, turn, seq))
            else:
                state = row[2]
                self._x("UPDATE codex_turn_states SET seq = ? WHERE session_id = ?", (seq, session_id))
            self._x("DELETE FROM codex_turn_states WHERE seq <= (SELECT seq FROM codex_turn_states ORDER BY seq DESC LIMIT 1 OFFSET ?)",
                    (max_turns,))
        return state

    def turn_state_drop(self, session_id: str) -> None:
        with self._lock:
            self._x("DELETE FROM codex_turn_states WHERE session_id = ?", (session_id,))

    def turn_state_install(self, session_id: str, account: str | None, turn: str, value: str) -> str | None:
        """The first value wins within the turn: install `value` only while the row is still bound to
        (account, turn) and holds none. Returns the state now bound (None = the row moved on or is gone)."""
        with self._lock:
            self._x("UPDATE codex_turn_states SET state = ? WHERE session_id = ? AND account IS ? AND turn = ? AND state IS NULL",
                    (value, session_id, account, turn))
            row = self._x("SELECT state FROM codex_turn_states WHERE session_id = ? AND account IS ? AND turn = ?",
                          (session_id, account, turn)).fetchone()
        return row[0] if row else None

    def turn_state_count(self) -> int:
        with self._lock:
            return int(self._x("SELECT count(*) FROM codex_turn_states").fetchone()[0])

    def ping(self) -> bool:
        """The store answers `SELECT 1` — on Postgres, a store without a connection tries to open one first."""
        try:
            with self._lock:
                self._x("SELECT 1").fetchone()
            return True
        except self._be.errors:
            return False

    @property
    def errors(self) -> tuple[type[BaseException], ...]:
        """The backend's error classes — what a store call raises when the store does not answer."""
        return self._be.errors

    def close(self) -> None:
        with self._lock:
            self._be.close()


class SnapshotCache:
    """A process-local parsed copy of one `catalog_snapshots` row (GW-LEADER §A follower reads the leader's
    results): `get()` checks the row's version and re-reads + re-parses the body only when it moved, so the
    copy every reader uses is the store's — a refresh written by the leader is what a follower's next read
    sees. `parse(fetched_at, body)` returns the parsed value or raises (a body of another shape = no snapshot,
    logged once per version). Once a first read has succeeded, a store that does not answer keeps the copy
    last read ⚖ (the alternative, failing the read, would turn a store outage into a refusal on paths that
    only consult the copy); the FIRST read raises, so a process that cannot read its store at start fails
    its start (the StoreGate retries it)."""

    _UNREAD = object()

    def __init__(self, store: Store, source: str, parse, label: str):
        self.store, self.source, self.parse, self.label = store, source, parse, label
        self.version: object = self._UNREAD
        self.value = None

    def get(self):
        try:
            version = self.store.snapshot_version(self.source)
            if version != self.version:
                row = self.store.snapshot_load(self.source) if version is not None else None
                self._load(version, row)
        except self.store.errors:
            if self.version is self._UNREAD:
                raise
        return self.value

    def _load(self, version: object, row: tuple[float, dict] | None) -> None:
        self.version = version
        if row is None:
            self.value = None
            return
        try:
            self.value = self.parse(row[0], row[1])
        except (KeyError, TypeError, ValueError, AttributeError):
            log.error("%s: the stored %s snapshot is not this build's shape — ignored", self.label, self.source)
            self.value = None

    def put(self, fetched_at: float, body: dict, value) -> None:
        """Save through the store and keep `value` as the copy for the version just written."""
        self.version = self.store.snapshot_save(self.source, fetched_at, body)
        self.value = value
