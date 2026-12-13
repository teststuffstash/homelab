"""The codex OAuth record on Postgres (GW-CODEX-OAUTH §Fencing across processes, Goal homelab#4465 pin 5).

The same contract as sqlite_oauth.SqliteStore, with Postgres as the fence: `lock()` takes
`pg_advisory_lock` on the record's key on this owner's OWN connection and holds it across load →
exchange → save, so two gateway processes on one database never both refresh. Each `save` is its own
transaction, committed durably before it returns (the connection sets `synchronous_commit = on` itself)
— the `refreshing` marker is on disk before upstream is contacted, as with the SQLite store's
FULL-synchronous commits. ⚖ A session-level lock, not one transaction holding `pg_advisory_xact_lock`:
that transaction would roll the write-ahead marker back with a crash mid-exchange, and the next owner
would replay a rotated refresh token — the one unrecoverable move. A lost connection releases the lock
server-side (the peer then reads whatever the dead owner committed: `refreshing` fails closed).

The connection is dedicated, not the gateway Store's: the lock is held through the exchange (an HTTPS
round trip), and the Store's one connection must keep answering session writes meanwhile. It is opened
on first use and dropped on any error; a connection the server ended while idle is retried once before
the lock is taken. The wait for the lock is bounded (`lock_timeout`, LOCK_WAIT_S → the store class), and
TCP keepalives on both ends of each connection (libpq's client-side options and the server backend's
`tcp_keepalives_*` / `tcp_user_timeout`, set per session) end a vanished peer's session — and the lock its
backend holds — in well under a minute. The admission read (`peek`) runs on a second
connection without waiting on the fence. The seed import is sqlite_oauth.read_seed — one rule on both
backends.
"""

from __future__ import annotations

import contextlib
import threading

from .oauth import Code, Credential, Failure, Record
from .sqlite_oauth import read_seed, seed_digest
from .store import lock_key

LOCK_NAME = "codex_oauth"
# ⚖ The fence's wait bound: longer than one whole exchange (native_oauth.TIMEOUT_S 10 s per phase), so a waiter
# behind a live refresh gets the rotation; a holder that never releases (its node gone without a FIN) costs a
# waiter at most this, answered as the store class (retriable), never an unbounded block.
LOCK_WAIT_S = 30.0
# A vanished peer is noticed in seconds, not the kernel's 2 h keepalive default, in BOTH directions: keepalive probes
# after 10 s idle, every 5 s, 3 misses; unacknowledged data gives up after 30 s. _TCP is this client's side (libpq).
# _SERVER is the server backend's side of the same connection — the side that matters for the fence: the advisory
# lock lives in that backend, which outlives a holder whose node vanished without a FIN until ITS keepalive fires.
# Both are ignored on a unix socket (Postgres reads the server ones as 0 there).
_TCP = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3, "tcp_user_timeout": 30000}
_SERVER = {"tcp_keepalives_idle": 10, "tcp_keepalives_interval": 5, "tcp_keepalives_count": 3, "tcp_user_timeout": 30000}
_DDL = """CREATE TABLE IF NOT EXISTS codex_oauth (
    id INTEGER PRIMARY KEY CHECK(id=1), access TEXT NOT NULL, refresh TEXT NOT NULL, account TEXT NOT NULL,
    expires DOUBLE PRECISION NOT NULL, state TEXT NOT NULL, seed_hash TEXT NOT NULL)"""


def _open(uri: str, lock_wait_s: float):
    import psycopg

    conn = psycopg.connect(uri, autocommit=True, connect_timeout=5, **_TCP)
    try:
        conn.execute("SET synchronous_commit = on")  # explicit: no database/role default may weaken a save
        conn.execute(f"SET lock_timeout = {int(lock_wait_s * 1000)}")  # bounds pg_advisory_lock's wait (ms)
        for name, value in _SERVER.items():  # user-context GUCs: the backend holding our lock reaps us if we vanish
            conn.execute(f"SET {name} = {int(value)}")
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key("schema"),))  # the Store's DDL lock
            conn.execute(_DDL)
    except BaseException:
        conn.close()
        raise
    return conn


def _close(conn) -> None:
    if conn is not None:
        with contextlib.suppress(Exception):
            conn.close()  # the server ends the session: its advisory lock goes with it


class PostgresStore:
    def __init__(self, uri: str, seed_file: str, lock_wait_s: float = LOCK_WAIT_S):
        self.uri = uri
        self.seed_file = seed_file
        self.lock_wait_s = lock_wait_s
        self.mutex = threading.Lock()  # one connection: the advisory lock is re-entrant per session, so threads queue here
        self.conn = None
        self.read_mutex = threading.Lock()
        self.reader = None  # peek()'s own connection: the admission read never queues behind this process's fence
        self.imports = 0  # seed imports by THIS owner (as SqliteStore.imports)

    def _first(self, attr: str, sql: str, params=()):
        """`sql` on the connection named `attr`, opened if absent. A connection the server ended while idle (a
        restart, a switchover) still reads as open until used: on a lost-connection error the statement is retried
        ONCE on a fresh connection — safe, as it is the first statement of a call and holds nothing yet. A lock
        wait that ran out (LockNotAvailable) is not a lost connection and is not retried."""
        import psycopg

        for attempt in (1, 2):
            conn = getattr(self, attr)
            if conn is None or conn.closed:
                conn = _open(self.uri, self.lock_wait_s)
                setattr(self, attr, conn)
            try:
                return conn, conn.execute(sql, params)
            except psycopg.errors.LockNotAvailable:
                raise
            except (psycopg.OperationalError, psycopg.InterfaceError):
                _close(conn)
                setattr(self, attr, None)
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    def _drop(self) -> None:
        _close(self.conn)
        self.conn = None

    @contextlib.contextmanager
    def lock(self):
        code = None
        try:
            with self.mutex:
                conn, _ = self._first("conn", "SELECT pg_advisory_lock(%s)", (lock_key(LOCK_NAME),))
                body_raised = False
                try:
                    self._seed()
                    yield
                except BaseException:
                    body_raised = True
                    raise
                finally:
                    try:
                        conn.execute("SELECT pg_advisory_unlock(%s)", (lock_key(LOCK_NAME),))
                    except Exception:  # noqa: BLE001 — an unlock that cannot run ends the session, which unlocks
                        self._drop()
                        if not body_raised:
                            raise  # else the body's own outcome (a definitive Failure) stands
        except Failure as error:
            code = error.code
        except Exception:  # noqa: BLE001 — never expose psycopg/seed exception contents
            self._drop()
            code = Code.STORE
        if code is not None:
            raise Failure(code)

    def peek(self) -> str | None:
        """The durable state without waiting on the fence (Lifecycle.status, the admission read), so an admission
        never blocks on another process's refresh. A `refreshing` marker is told apart by the fence itself: held
        by a live owner (a non-blocking try fails) = a refresh in flight, answered `ready` — the data-plane acquire
        waits for its rotation within LOCK_WAIT_S, as the fenced read always did; free = a marker no owner is
        finishing (a crash, an uncertain exchange), re-read under the try-lock and answered as stored. None =
        take the fenced path instead: no record yet, or the mounted seed's bytes differ from the imported ones
        (the import runs only under the fence)."""
        key = lock_key(LOCK_NAME)
        with self.read_mutex:
            conn, cur = self._first("reader", "SELECT state, seed_hash FROM codex_oauth WHERE id=1")
            row = cur.fetchone()
            if row is not None and row[0] == "refreshing":
                try:
                    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (key,)).fetchone()[0]:
                        row = ("ready", row[1])  # a live owner is mid-refresh
                    else:
                        try:
                            row = conn.execute("SELECT state, seed_hash FROM codex_oauth WHERE id=1").fetchone()
                        finally:
                            conn.execute("SELECT pg_advisory_unlock(%s)", (key,))
                except Exception:
                    _close(conn)
                    self.reader = None
                    raise
        if row is None:
            return None
        digest = seed_digest(self.seed_file)
        return row[0] if digest is None or digest == row[1] else None

    def _seed(self) -> None:
        row = self.conn.execute("SELECT seed_hash FROM codex_oauth WHERE id=1").fetchone()
        imported = read_seed(self.seed_file, row[0] if row else None)
        if imported is None:
            return
        c, digest = imported
        with self.conn.transaction():
            self.conn.execute(
                "INSERT INTO codex_oauth VALUES (1,%s,%s,%s,%s,'ready',%s) ON CONFLICT (id) DO UPDATE SET"
                " access=excluded.access, refresh=excluded.refresh, account=excluded.account,"
                " expires=excluded.expires, state=excluded.state, seed_hash=excluded.seed_hash",
                (c.access_token, c.refresh_token, c.account_id, c.expires_at, digest))
        self.imports += 1

    def load(self) -> Record:
        row = self.conn.execute("SELECT access,refresh,account,expires,state FROM codex_oauth WHERE id=1").fetchone()
        if row is None:
            raise ValueError("credential absent")
        return Record(Credential(*row[:4]), row[4])

    def save(self, record: Record) -> None:
        c = record.credential
        with self.conn.transaction():  # COMMIT returns only once durable (synchronous_commit = on)
            self.conn.execute("UPDATE codex_oauth SET access=%s,refresh=%s,account=%s,expires=%s,state=%s WHERE id=1",
                              (c.access_token, c.refresh_token, c.account_id, c.expires_at, record.state))
