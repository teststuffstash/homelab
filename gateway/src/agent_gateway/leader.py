"""GW-LEADER — one leader runs the background loops (Goal homelab#4465 pin 4).

The gateway's background loops (the credential re-probe, the session reaper, the two catalog schedules,
the two usage polls, the wire probe) read vendors, probe credentials and write the store's shared state.
On two replicas they run on ONE: the process holding a session-level Postgres advisory lock
(`pg_try_advisory_lock` on `lock_key("leader")`) on a connection of its own — never the store's one
connection, whose loss the store answers by reconnecting (a reconnect must not hand back a lock the
server already released). The lock lives exactly as long as that connection: the connection lost = the
leadership lost, server side at once, and this process notices at its next attempt (`step()`), stops
its loops and tries again every `retry_s`. TCP keepalives and `tcp_user_timeout` end a vanished peer's
session — and its lock — in well under a minute rather than the kernel's two-hour default, in BOTH
directions: the client's (libpq parameters) end this process's view of a dead server, the server's
(`tcp_keepalives_*` / `tcp_user_timeout` set on the lock connection's backend at connect) end the backend — and
so release the lock — of a holder that vanished without a FIN (the numbers homelab#4491's review set for the
codex fence; both sides ignore them on a unix socket).

Under SQLite (the `pvc` and `memory` store modes) there is one process per store and it is always the
leader: no lock, no connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable, Coroutine

from .store import lock_key

log = logging.getLogger("gateway.leader")

# A dead peer's TCP session is reaped in seconds: keepalive probes after 10 s idle, every 5 s, 3 misses;
# unacknowledged data gives up after 30 s (the codex fence's values — homelab#4491).
TCP_KEEPALIVE = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3,
                 "tcp_user_timeout": 30000}
# The SERVER side of the same numbers, set on the lock connection's backend: the advisory lock is held by the server
# backend, which outlives a vanished client (a node gone without a FIN) until ITS keepalives give up — the server's
# defaults are the kernel's (~2 h). The client-side ones above end this process's view; these end the lock.
SERVER_KEEPALIVE = {"tcp_keepalives_idle": 10, "tcp_keepalives_interval": 5, "tcp_keepalives_count": 3,
                    "tcp_user_timeout": 30000}
SERVER_OPTIONS = " ".join(f"-c {k}={v}" for k, v in SERVER_KEEPALIVE.items())
LOCK_NAME = "leader"


class Loops:
    """The background loops by name: `start()` creates a task per loop, `stop()` cancels them all."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], Coroutine]] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def add(self, name: str, factory: Callable[[], Coroutine]) -> None:
        self._factories[name] = factory

    def declared(self) -> list[str]:
        return sorted(self._factories)

    def running(self) -> list[str]:
        return sorted(n for n, t in self._tasks.items() if not t.done())

    def start(self) -> None:
        for name, factory in self._factories.items():
            if name not in self._tasks or self._tasks[name].done():
                self._tasks[name] = asyncio.create_task(factory(), name=name)

    async def stop(self) -> None:
        tasks, self._tasks = list(self._tasks.values()), {}
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t


class Leadership:
    """Who runs the loops. `uri` None = SQLite: always the leader. Otherwise every `step()` either keeps
    the leadership (the lock's connection still answers) or tries to take it (`pg_try_advisory_lock`,
    never a wait); a change starts or stops `loops`."""

    def __init__(self, uri: str | None, loops: Loops, retry_s: float):
        self.uri = uri
        self.loops = loops
        self.retry_s = retry_s
        self.is_leader = uri is None
        self.conn = None
        self._io = threading.Lock()  # one statement at a time on the lock's connection (steps run in a worker thread)

    @property
    def mode(self) -> str:
        return "always" if self.uri is None else "advisory-lock"

    @property
    def backend_pid(self) -> int | None:
        """The server process serving the lock's connection (None = no connection)."""
        conn = self.conn
        return conn.info.backend_pid if conn is not None and not conn.closed else None

    async def step(self) -> bool:
        """One attempt: a leader checks its lock's connection, a follower tries to take the lock. Returns
        whether this process leads after it; starts or stops the loops on a change."""
        if self.uri is None:
            self.loops.start()
            return True
        if self.is_leader:
            if not await asyncio.to_thread(self._alive):
                self.is_leader = False
                log.warning("leader: the lock's connection is gone — leadership lost, the background loops stop "
                            "(retrying every %gs)", self.retry_s)
                await self.loops.stop()
        elif await asyncio.to_thread(self._take):
            self.is_leader = True
            log.info("leader: this process holds the leadership — the background loops start (%s)",
                     ", ".join(self.loops.declared()) or "none declared")
            self.loops.start()
        return self.is_leader

    async def run(self) -> None:
        """Step every `retry_s`, for the life of the process."""
        while True:
            await asyncio.sleep(self.retry_s)
            try:
                await self.step()
            except Exception:  # noqa: BLE001 — the election must outlive any one attempt's failure
                log.exception("leader: one attempt failed")

    async def close(self) -> None:
        """Stop the loops and end the lock's connection — the lock is released with it."""
        await self.loops.stop()
        await asyncio.to_thread(self._drop)
        self.is_leader = self.uri is None

    # -- the lock's connection (worker thread) ------------------------------------------------------
    def _take(self) -> bool:
        import psycopg

        with self._io:
            try:
                if self.conn is None or self.conn.closed:
                    self.conn = psycopg.connect(self.uri, autocommit=True, connect_timeout=5, options=SERVER_OPTIONS,
                                                **TCP_KEEPALIVE)
                (got,) = self.conn.execute("SELECT pg_try_advisory_lock(%s)", (lock_key(LOCK_NAME),)).fetchone()
                return bool(got)
            except psycopg.Error as e:
                log.warning("leader: the lock could not be asked for (%s) — retrying in %gs", type(e).__name__, self.retry_s)
                self._drop_locked()
                return False

    def _alive(self) -> bool:
        import psycopg

        with self._io:
            if self.conn is None or self.conn.closed:
                return False
            try:
                self.conn.execute("SELECT 1").fetchone()
                return True
            except psycopg.Error:
                self._drop_locked()
                return False

    def _drop(self) -> None:
        with self._io:
            self._drop_locked()

    def _drop_locked(self) -> None:
        if self.conn is not None:
            with contextlib.suppress(Exception):
                self.conn.close()
        self.conn = None
