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
on first use and dropped on any error, so the next `lock()` reconnects. The seed import is
sqlite_oauth.read_seed — one rule on both backends.
"""

from __future__ import annotations

import contextlib
import threading

from .oauth import Code, Credential, Failure, Record
from .sqlite_oauth import read_seed
from .store import lock_key

LOCK_NAME = "codex_oauth"
_DDL = """CREATE TABLE IF NOT EXISTS codex_oauth (
    id INTEGER PRIMARY KEY CHECK(id=1), access TEXT NOT NULL, refresh TEXT NOT NULL, account TEXT NOT NULL,
    expires DOUBLE PRECISION NOT NULL, state TEXT NOT NULL, seed_hash TEXT NOT NULL)"""


class PostgresStore:
    def __init__(self, uri: str, seed_file: str):
        self.uri = uri
        self.seed_file = seed_file
        self.mutex = threading.Lock()  # one connection: the advisory lock is re-entrant per session, so threads queue here
        self.conn = None
        self.imports = 0  # seed imports by THIS owner (as SqliteStore.imports)

    def _connect(self):
        import psycopg

        if self.conn is None or self.conn.closed:
            self.conn = None
            conn = psycopg.connect(self.uri, autocommit=True, connect_timeout=5)
            try:
                conn.execute("SET synchronous_commit = on")  # explicit: no database/role default may weaken a save
                with conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key("schema"),))  # the Store's DDL lock
                    conn.execute(_DDL)
            except BaseException:
                conn.close()
                raise
            self.conn = conn
        return self.conn

    def _drop(self) -> None:
        if self.conn is not None:
            with contextlib.suppress(Exception):
                self.conn.close()  # the server ends the session: its advisory lock goes with it
        self.conn = None

    @contextlib.contextmanager
    def lock(self):
        code = None
        try:
            with self.mutex:
                conn = self._connect()
                conn.execute("SELECT pg_advisory_lock(%s)", (lock_key(LOCK_NAME),))
                try:
                    self._seed()
                    yield
                finally:
                    try:
                        conn.execute("SELECT pg_advisory_unlock(%s)", (lock_key(LOCK_NAME),))
                    except Exception:  # noqa: BLE001 — an unlock that cannot run ends the session, which unlocks
                        self._drop()
                        raise
        except Failure as error:
            code = error.code
        except Exception:  # noqa: BLE001 — never expose psycopg/seed exception contents
            self._drop()
            code = Code.STORE
        if code is not None:
            raise Failure(code)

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
