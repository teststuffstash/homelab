"""SQLite sessions + requests (GW-SESSIONS-TOKEN, GW-SESSIONS-RELEASE, GW-HEALTH).

Single replica on a Longhorn PVC (ADR-139). If the file cannot be opened the store falls open to
`:memory:` and says so loudly — a gateway that cannot persist still admits sessions; `/healthz`
reports `db: memory` so the belt sees it.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import json
import logging
import sqlite3
import threading
import time
from dataclasses import dataclass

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
  canary_provider TEXT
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
  provider TEXT NOT NULL DEFAULT ''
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
  body TEXT NOT NULL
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
CREATE TABLE IF NOT EXISTS capacity_marks (
  kind TEXT NOT NULL,
  key TEXT NOT NULL,
  until REAL,
  stack TEXT,
  at REAL,
  backoff REAL,
  PRIMARY KEY (kind, key)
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
                 "canary_provider": "TEXT"},  # GW-CATALOG-OR: the cell a canary session is pinned to (NULL = not a canary)
    "requests": {"tokens_cache_read": _COUNTER, "tokens_cache_write": _COUNTER, "incomplete": "TEXT",
                 "provider": "TEXT NOT NULL DEFAULT ''"},  # GW-RAIL-OPENROUTER: the serving provider's slug ('' = none named)
    # GW-CATALOG-OR §The entry canary (operator 2026-10-22): a 429'd canary's re-try horizon on its cell —
    # `retry_at` (the horizon's end), `backoff_s` (the step it doubled to), `limit_source` (the 429 body's);
    # all NULL once a verdict lands. The cell stays `candidate` throughout.
    "provider_cells": {"retry_at": "REAL", "backoff_s": "REAL", "limit_source": "TEXT"},
    # GW-SESSIONS-OUTCOME §The store (operator 2026-10-24): the session's harness, on every strike; only a
    # harness-scoped strike is matched on it. '' = a strike written before the column existed (matches no harness).
    "strikes": {"harness": "TEXT NOT NULL DEFAULT ''"},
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
    "release_reason", "canary_provider",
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


class Store:
    def __init__(self, path: str):
        self.path = path
        self.mode = "memory" if path == ":memory:" else "pvc"
        self._lock = threading.RLock()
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
    def create_session(self, **fields) -> Session:
        cols = [c for c in _SESSION_COLS if c in fields]
        with self._lock:
            self._db.execute(
                f"INSERT INTO sessions ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                [fields[c] for c in cols],
            )
        return self.get_session(fields["id"])  # type: ignore[return-value]

    def get_session(self, session_id: str) -> Session | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return Session(**dict(row)) if row else None

    def sessions_by_task(self, task: str) -> list[Session]:
        """Every session carrying exactly `task` (GET /sessions?task= — GW-SESSIONS-AUTH), released
        and expired included, oldest first. `task` is an original column, so the `sessions_task`
        index lives in _SCHEMA (CREATE INDEX IF NOT EXISTS is idempotent on an existing table and
        needs no _migrate step)."""
        with self._lock:
            rows = self._db.execute("SELECT * FROM sessions WHERE task = ? ORDER BY created_at, id", (task,)).fetchall()
        return [Session(**dict(r)) for r in rows]

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()
        return Session(**dict(row)) if row else None

    def release(self, session_id: str, now: float | None = None, reason: str = "released") -> Session | None:
        now = time.time() if now is None else now
        with self._lock:
            self._db.execute(
                "UPDATE sessions SET released_at = ?, release_reason = ? WHERE id = ? AND released_at IS NULL",
                (now, reason, session_id),
            )
        return self.get_session(session_id)

    def set_live_pod(self, session_id: str, namespace: str | None, pod: str | None, uid: str | None) -> None:
        with self._lock:
            self._db.execute("UPDATE sessions SET live_namespace = ?, live_pod = ?, live_pod_uid = ? WHERE id = ?",
                             (namespace, pod, uid, session_id))

    def live_sessions(self, now: float) -> list[Session]:
        """ACTIVE sessions with a known pod — the reaper's work list."""
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM sessions WHERE released_at IS NULL AND expires_at > ? AND live_pod IS NOT NULL", (now,)
            ).fetchall()
        return [Session(**dict(r)) for r in rows]

    def deliver_env(self, session_id: str, token_hash: str, now: float) -> bool:
        """GW-SESSIONS-PULL's at-most-once write: store the freshly minted token's hash and stamp
        `env_delivered_at` — only on a bound row not yet delivered. False = someone pulled first
        (one conditional UPDATE, so two racing pulls cannot both win)."""
        with self._lock:
            cur = self._db.execute(
                "UPDATE sessions SET token_hash = ?, env_delivered_at = ? WHERE id = ? AND env_delivered_at IS NULL"
                " AND bind_serviceaccount IS NOT NULL",
                (token_hash, now, session_id),
            )
            return cur.rowcount == 1

    def rotate_pulled_token(self, sid: str, previous: str, replacement: str, now: float) -> bool:
        """Atomically replace only a still-active delivered token; racing reads cannot both win."""
        with self._lock:
            cur = self._db.execute(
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
            rows = self._db.execute(
                "SELECT id FROM sessions WHERE stack = ? AND task = ? AND round = ? AND attempt = ? AND caller IS ?"
                " AND bind_pod IS ? AND released_at IS NULL AND expires_at > ?",
                (stack, task, rnd, attempt, caller, pod, now)).fetchall()
        return [r[0] for r in rows]

    def active_count(self, rail: str, now: float | None = None) -> int:
        now = time.time() if now is None else now
        with self._lock:
            (n,) = self._db.execute(
                "SELECT COUNT(*) FROM sessions WHERE rail = ? AND released_at IS NULL AND expires_at > ?",
                (rail, now),
            ).fetchone()
        return int(n)

    def active_counts(self, now: float | None = None) -> dict[str, int]:
        now = time.time() if now is None else now
        with self._lock:
            rows = self._db.execute(
                "SELECT rail, COUNT(*) AS n FROM sessions WHERE released_at IS NULL AND expires_at > ? GROUP BY rail",
                (now,),
            ).fetchall()
        return {r["rail"]: int(r["n"]) for r in rows}

    # -- requests -------------------------------------------------------------------------------
    def record_request(
        self, session_id: str, status: int, upstream_ms: int, usage: Usage | None = None, ts: float | None = None,
        incomplete: str | None = None, provider: str = "",
    ) -> None:
        ts = time.time() if ts is None else ts
        u = usage or Usage()
        with self._lock:
            self._db.execute(
                "INSERT INTO requests (session_id, ts, status, upstream_ms, tokens_in, tokens_out, tokens_cache_read,"
                " tokens_cache_write, incomplete, provider) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (session_id, ts, status, upstream_ms, u.tokens_in, u.tokens_out, u.tokens_cache_read, u.tokens_cache_write,
                 incomplete, provider),
            )
            self._db.execute(
                "UPDATE sessions SET requests = requests + 1, tokens_in = tokens_in + ?, tokens_out = tokens_out + ?,"
                " tokens_cache_read = tokens_cache_read + ?, tokens_cache_write = tokens_cache_write + ?,"
                " requests_incomplete = requests_incomplete + ? WHERE id = ?",
                (u.tokens_in, u.tokens_out, u.tokens_cache_read, u.tokens_cache_write, 1 if incomplete else 0, session_id),
            )

    # -- captures (GW-CODEX-CAPTURE: the four-boundary records of a scoped codex ride) ------------
    def record_capture(self, session_id: str, seq: int, boundary: str, ts: float, record: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO captures (session_id, seq, boundary, ts, record) VALUES (?,?,?,?,?)",
                             (session_id, seq, boundary, ts, record))

    def capture_count(self, session_id: str) -> int:
        with self._lock:
            (n,) = self._db.execute("SELECT COUNT(*) FROM captures WHERE session_id = ?", (session_id,)).fetchone()
        return int(n)

    def captures(self, session_id: str) -> list[str]:
        with self._lock:
            rows = self._db.execute("SELECT record FROM captures WHERE session_id = ? ORDER BY seq", (session_id,)).fetchall()
        return [r[0] for r in rows]

    def purge_captures(self, before: float) -> int:
        """Bounded retention: records older than `before` go (the bundle lives in restricted storage
        for review, never here for long)."""
        with self._lock:
            cur = self._db.execute("DELETE FROM captures WHERE ts < ?", (before,))
        return cur.rowcount

    def rail_usage_since(self, rail: str, since: float) -> list[tuple[float, str, int, int, int, int]]:
        """The rail's metered (2xx) requests since `since`, ascending: (ts, session model, tokens_in,
        cache_read, cache_write, tokens_out) — the window-draw ledger (GW-SESSIONS-CAPACITY)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT r.ts, s.model, r.tokens_in, r.tokens_cache_read, r.tokens_cache_write, r.tokens_out"
                " FROM requests r JOIN sessions s ON s.id = r.session_id"
                " WHERE s.rail = ? AND r.ts >= ? AND r.status BETWEEN 200 AND 299 ORDER BY r.ts",
                (rail, since),
            ).fetchall()
        return [(float(r[0]), r[1], int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in rows]

    def session_providers(self, session_id: str) -> set[str]:
        """The providers this session's 2xx answers were attributed to (GW-RAIL-OPENROUTER)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT provider FROM requests WHERE session_id = ? AND provider <> '' AND status BETWEEN 200 AND 299",
                (session_id,)).fetchall()
        return {r[0] for r in rows}

    def cell_outcomes(self, rail: str, model: str) -> dict[str, tuple[int, int]]:
        """Per provider of (rail, model): (clean rides, judged rides) — a ride = a session whose
        2xx answers that provider served and whose LATEST outcome is reported; clean = that outcome
        is `clean` (GW-RAIL-OPENROUTER §Selection: the clean-ride rate the order reads). Provider
        `''` is the model's own cell — the only one on the rails that pin none (the Go rail's clean
        rate, GW-MODEL-TIERS §The rail choice), the unattributed rides on openrouter."""
        with self._lock:
            rows = self._db.execute(
                "SELECT p.provider, o.class, COUNT(*) FROM"
                " (SELECT DISTINCT r.session_id, r.provider FROM requests r JOIN sessions s ON s.id = r.session_id"
                "  WHERE s.rail = ? AND s.model = ? AND r.status BETWEEN 200 AND 299) p"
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
            cur = self._db.execute(
                "INSERT INTO outcomes (session_id, class, subclass, evidence, reporter, at) VALUES (?,?,?,?,?,?)",
                (session_id, klass, sub, evidence, reporter, at),
            )
            row = self._db.execute("SELECT * FROM outcomes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def outcome_by(self, session_id: str, reporter: str | None) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM outcomes WHERE session_id = ? AND reporter IS ? ORDER BY id DESC LIMIT 1", (session_id, reporter)
            ).fetchone()
        return dict(row) if row else None

    def latest_outcome(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM outcomes WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
        return dict(row) if row else None

    def add_strike(self, stack: str, task: str, rail: str, model: str, provider: str, klass: str, scope: str, source: str,
                   session_id: str, at: float, harness: str = "") -> bool:
        """One strike per (session, class, source); False = it was already counted."""
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO strikes (stack, task, rail, model, provider, class, scope, source, session_id, at, harness)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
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
            cur = self._db.execute(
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
            rows = self._db.execute(q, (stack, task)).fetchall()
        return [dict(r) for r in rows]

    def requests_for(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM requests WHERE session_id = ? ORDER BY id", (session_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- the Go catalog's last good snapshots (GW-CATALOG-GO) ---------------------------------
    def snapshot_save(self, source: str, fetched_at: float, body: dict) -> None:
        """Replace the source's last good snapshot (one row per source)."""
        with self._lock:
            self._db.execute(
                "INSERT INTO catalog_snapshots (source, fetched_at, body) VALUES (?,?,?)"
                " ON CONFLICT(source) DO UPDATE SET fetched_at = excluded.fetched_at, body = excluded.body",
                (source, fetched_at, json.dumps(body, sort_keys=True, separators=(",", ":"))),
            )

    def snapshot_load(self, source: str) -> tuple[float, dict] | None:
        with self._lock:
            row = self._db.execute("SELECT fetched_at, body FROM catalog_snapshots WHERE source = ?", (source,)).fetchone()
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
            self._db.execute(
                "INSERT INTO wire_records (source, class, url, status, content_type, body, bytes, sha256, fetched_at, complete,"
                " last_error, last_error_at) VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL)"
                " ON CONFLICT(source) DO UPDATE SET class = excluded.class, url = excluded.url, status = excluded.status,"
                " content_type = excluded.content_type, body = excluded.body, bytes = excluded.bytes, sha256 = excluded.sha256,"
                " fetched_at = excluded.fetched_at, complete = excluded.complete, last_error = NULL, last_error_at = NULL",
                (source, cls, url, status, content_type, body, len(body), sha256, fetched_at, 1 if complete else 0))

    def wire_fail(self, source: str, cls: str, url: str, error: str, at: float) -> None:
        """A failed read: the last good answer stays; the failure is recorded beside it."""
        with self._lock:
            self._db.execute(
                "INSERT INTO wire_records (source, class, url, last_error, last_error_at) VALUES (?,?,?,?,?)"
                " ON CONFLICT(source) DO UPDATE SET last_error = excluded.last_error, last_error_at = excluded.last_error_at",
                (source, cls, url, error, at))

    def wire_get(self, source: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM wire_records WHERE source = ?", (source,)).fetchone()
        return dict(row) if row is not None else None

    def wire_all(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM wire_records ORDER BY source").fetchall()
        return [dict(r) for r in rows]

    # -- the OpenRouter catalog's cells + the canary meter (GW-CATALOG-OR) ----------------------
    def cells_sync(self, pairs: list[tuple[str, str]], now: float) -> int:
        """Every (model, provider) the snapshot carries gets a row; a pair new to the table enters as
        `candidate`. Returns how many entered."""
        n = 0
        with self._lock:
            for model, provider in set(pairs):
                cur = self._db.execute("INSERT OR IGNORE INTO provider_cells (model, provider, state, class, since, cooldown_until)"
                                       " VALUES (?,?,'candidate',NULL,?,NULL)", (model, provider, now))
                n += cur.rowcount
        return n

    def cell_get(self, model: str, provider: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM provider_cells WHERE model = ? AND provider = ?", (model, provider)).fetchone()
        return dict(row) if row else None

    def cell_states(self, model: str) -> dict[str, dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM provider_cells WHERE model = ?", (model,)).fetchall()
        return {r["provider"]: dict(r) for r in rows}

    def cell_set(self, model: str, provider: str, state: str, klass: str | None, now: float, cooldown_until: float | None) -> None:
        """A verdict on the cell: its state, class and cooldown — and the re-try horizon of any 429'd
        canary before it is cleared (a verdict resets the backoff)."""
        with self._lock:
            self._db.execute(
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
            self._db.execute(
                "INSERT INTO provider_cells (model, provider, state, class, since, cooldown_until, retry_at, backoff_s, limit_source)"
                " VALUES (?,?,'candidate',NULL,?,NULL,?,?,?)"
                " ON CONFLICT(model, provider) DO UPDATE SET state = 'candidate', class = NULL, cooldown_until = NULL,"
                " retry_at = excluded.retry_at, backoff_s = excluded.backoff_s, limit_source = excluded.limit_source",
                (model, provider, now, retry_at, backoff_s, limit_source))

    def cells_count(self, now: float) -> dict[str, int]:
        """Cells by state at `now` — an exclusion past its cooldown counts as a candidate."""
        with self._lock:
            rows = self._db.execute("SELECT state, cooldown_until, COUNT(*) AS n FROM provider_cells GROUP BY state, cooldown_until").fetchall()
        out: dict[str, int] = {}
        for r in rows:
            state = "candidate" if r["state"] == "excluded" and r["cooldown_until"] is not None and now >= r["cooldown_until"] else r["state"]
            out[state] = out.get(state, 0) + int(r["n"])
        return out

    # -- the codex catalog's canary states (GW-CATALOG-CODEX-CANARY) -------------------------------
    def codex_cell_get(self, cid: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM codex_cells WHERE id = ?", (cid,)).fetchone()
        return dict(row) if row else None

    def codex_cell_set(self, cid: str, state: str, klass: str | None, now: float, cooldown_until: float | None) -> None:
        """A verdict on the id: its state, class and cooldown; any backoff before it is cleared."""
        with self._lock:
            self._db.execute(
                "INSERT INTO codex_cells (id, state, class, since, cooldown_until) VALUES (?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET state = excluded.state, class = excluded.class, since = excluded.since,"
                " cooldown_until = excluded.cooldown_until, retry_at = NULL, backoff_s = NULL",
                (cid, state, klass, now, cooldown_until))

    def codex_cell_throttle(self, cid: str, retry_at: float, backoff_s: float, now: float) -> None:
        """A 429'd canary on the id: no verdict — it reads `candidate`, the horizon and its step are written."""
        with self._lock:
            self._db.execute(
                "INSERT INTO codex_cells (id, state, class, since, cooldown_until, retry_at, backoff_s) VALUES (?,'candidate',NULL,?,NULL,?,?)"
                " ON CONFLICT(id) DO UPDATE SET state = 'candidate', class = NULL, cooldown_until = NULL,"
                " retry_at = excluded.retry_at, backoff_s = excluded.backoff_s",
                (cid, now, retry_at, backoff_s))

    def canary_sessions_since(self, since: float, rail: str = "openrouter") -> int:
        """The canary admissions the per-refresh cap counts: canary sessions since `since`, minus those
        with no verdict — a 429 on the ride and no `clean` outcome after it (GW-CATALOG-OR §The entry
        canary, operator 2026-10-22: a 429'd canary consumes no admission)."""
        with self._lock:
            (n,) = self._db.execute(
                "SELECT COUNT(*) FROM sessions s WHERE s.canary_provider IS NOT NULL AND s.rail = ? AND s.created_at >= ?"
                " AND NOT (EXISTS (SELECT 1 FROM requests r WHERE r.session_id = s.id AND r.status = 429)"
                "          AND NOT EXISTS (SELECT 1 FROM outcomes o WHERE o.session_id = s.id AND o.class = 'clean'))",
                (rail, since)).fetchone()
        return int(n)

    def session_throttled(self, session_id: str) -> bool:
        """Whether the session's ride saw an upstream 429 (the ledger's fact) — a canary's no-verdict."""
        with self._lock:
            row = self._db.execute("SELECT 1 FROM requests WHERE session_id = ? AND status = 429 LIMIT 1", (session_id,)).fetchone()
        return row is not None

    def session_last_throttled(self, session_id: str) -> bool:
        """Whether the session's LAST relayed upstream answer was a 429 — a consumer's non-clean outcome
        after it is a capacity death, no strike (GW-SESSIONS-OUTCOME §The store)."""
        with self._lock:
            row = self._db.execute("SELECT status FROM requests WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                                   (session_id,)).fetchone()
        return row is not None and row["status"] == 429

    def canary_usage_since(self, since: float) -> list[tuple[str, str, int, int, int, int]]:
        """The canary sessions' 2xx requests since `since`: (model, provider, tokens_in, cache_read,
        cache_write, tokens_out) — the budget meter's ledger."""
        with self._lock:
            rows = self._db.execute(
                "SELECT s.model, s.canary_provider, r.tokens_in, r.tokens_cache_read, r.tokens_cache_write, r.tokens_out"
                " FROM requests r JOIN sessions s ON s.id = r.session_id"
                " WHERE s.canary_provider IS NOT NULL AND s.rail = 'openrouter' AND r.ts > ? AND r.status BETWEEN 200 AND 299", (since,)).fetchall()
        return [(r[0], r[1], int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in rows]

    def meta_get(self, key: str) -> float | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return float(row[0]) if row else None

    def meta_set(self, key: str, value: float) -> None:
        with self._lock:
            self._db.execute("INSERT INTO meta (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    # -- the capacity marks (GW-SESSIONS-CAPACITY §Kept across a restart) --------------
    # One row per mark the admission's capacity state holds (capacity.py writes through under its own
    # lock; a new gateway on the same DB reloads them at start): `kind` cooled (key `rail|model|provider`)
    # | latched (the rail) | rejected (`rail|<credential fingerprint>`, with the mark's stack, at = since,
    # backoff; until = its next re-verification) | hold (`rail|<fingerprint>`: the last backoff a
    # credential's rejection doubled from — no expiry, so `until` is NULL; cleared by the same events
    # that clear it in memory). Never a credential value: the fingerprint is a sha256 prefix. A new
    # table, so `CREATE TABLE IF NOT EXISTS` in _SCHEMA builds it on an existing PVC (no _migrate step).
    def mark_set(self, kind: str, key: str, until: float | None, stack: str | None = None, at: float | None = None,
                 backoff: float | None = None) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO capacity_marks (kind, key, until, stack, at, backoff) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(kind, key) DO UPDATE SET until = excluded.until, stack = excluded.stack, at = excluded.at,"
                " backoff = excluded.backoff",
                (kind, key, until, stack, at, backoff))

    def mark_delete(self, kind: str, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM capacity_marks WHERE kind = ? AND key = ?", (kind, key))

    def marks_load(self) -> list[dict]:
        """Every stored mark, as written (the caller judges expiry: a cooldown's `until` is an expiry,
        a probe rail's rejected `until` is a due time)."""
        with self._lock:
            rows = self._db.execute("SELECT kind, key, until, stack, at, backoff FROM capacity_marks ORDER BY kind, key").fetchall()
        return [dict(r) for r in rows]

    def ping(self) -> bool:
        try:
            with self._lock:
                self._db.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def close(self) -> None:
        with self._lock:
            self._db.close()
