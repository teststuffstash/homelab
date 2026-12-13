"""A store outage does not end an admitted ride (GW-STORE-OUTAGE, Goal homelab#4465 pin 6).

Per pod, three things:

- the **session cache** — every session row a data-plane authentication read from the store, keyed by
  its token hash, kept until the row's `expires_at` (or replaced by the released row when this pod
  releases it); while the store does not answer, a data-plane request is authorised from it;
- the **request buffer** — a request row (and its session's counter update) the store could not take,
  held in memory in arrival order, bounded at `max_rows` (past it the oldest is dropped: one WARNING line
  and `gateway_store_buffer_dropped_total`), written in order by `flush()` once the store answers;
- the **outage flag** — set by the first data-plane store call that finds the store not answering,
  cleared by the `flush()` that empties the buffer. While it is set the data plane and the admission
  make NO store call at all (the cache, the buffer, the typed answers instead): a dead store costs the
  event loop one failed call per outage, never one per request. The flush — the lifespan's loop, every
  `FLUSH_S`, in a worker thread — is the only thing that reads the store again.

The codex rail's data plane (`/openai/v1/responses`) does not ride this (a ⚑ gap on the spec page).
"""

from __future__ import annotations

import asyncio
import collections
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

from .store import Session, Store, Usage

log = logging.getLogger("gateway.ridecache")

# ⚖ 10 000 rows: ~a week of today's traffic (~1,260 requests a day, Goal homelab#4465), ~2 MB of memory.
# The alternatives: unbounded (a long outage grows the pod without limit) or ~100 (a busy hour's outage
# already loses rows).
MAX_ROWS = 10_000
# How often the flush loop tries the store while the outage flag is set — the StoreGate's retry interval.
FLUSH_S = 5.0


@dataclass(frozen=True)
class _Row:
    """One buffered request row: Store.record_request's arguments."""
    session_id: str
    status: int
    upstream_ms: int
    usage: Usage
    ts: float
    incomplete: str | None
    provider: str


class RideCache:
    def __init__(self, store: Store, clock: Callable[[], float], max_rows: int = MAX_ROWS,
                 on_drop: Callable[[], None] | None = None):
        self.store = store
        self.clock = clock
        self.max_rows = max_rows
        self.on_drop = on_drop or (lambda: None)
        self.down = False
        self._sessions: dict[str, Session] = {}  # token hash → the row as last read (or released) here
        self._rows: collections.deque[_Row] = collections.deque()
        self._lock = threading.Lock()  # the buffer and the flag: the event loop appends, the flush thread drains
        self._flush_lock = threading.Lock()  # one flush at a time

    # -- the outage flag ---------------------------------------------------------------------------
    def lost(self, e: BaseException, what: str) -> None:
        """A data-plane or admission store call found the store not answering: set the flag (logged once per outage)."""
        with self._lock:
            first = not self.down
            self.down = True
        if first:
            log.warning("store outage: %s failed (%s: %s) — admitted sessions ride from this pod's session cache, "
                        "request rows are buffered, admissions defer store-unavailable", what, type(e).__name__,
                        str(e).strip().splitlines()[0] if str(e).strip() else "")

    # -- the session cache -------------------------------------------------------------------------
    def seen(self, row: Session) -> None:
        """Keep the row as the store (or this pod's own release) gave it; drop every row past its expiry."""
        now = self.clock()
        with self._lock:
            self._sessions[row.token_hash] = row
            for th in [th for th, r in self._sessions.items() if r.expires_at <= now]:
                del self._sessions[th]

    def lookup(self, token_hash: str) -> tuple[Session | None, bool]:
        """(row, answered): from the store while it answers — None = no such row — else from the cache;
        `answered` False = the store did not answer and the cache has no row for this token."""
        if not self.down:
            try:
                row = self.store.get_by_token_hash(token_hash)
            except self.store.unavailable as e:
                self.lost(e, "a session read")
            else:
                if row is not None:
                    self.seen(row)
                return row, True
        with self._lock:
            row = self._sessions.get(token_hash)
        return row, row is not None

    # -- the request buffer ------------------------------------------------------------------------
    def record(self, session_id: str, status: int, upstream_ms: int, usage: Usage | None = None, ts: float | None = None,
               incomplete: str | None = None, provider: str = "") -> None:
        """Store.record_request, or into the buffer when the store does not answer (or the flag is set)."""
        r = _Row(session_id, status, upstream_ms, usage or Usage(), self.clock() if ts is None else ts, incomplete, provider)
        if not self.down:
            try:
                self.store.record_request(r.session_id, r.status, r.upstream_ms, r.usage, ts=r.ts, incomplete=r.incomplete,
                                          provider=r.provider)
                return
            except self.store.unavailable as e:
                self.lost(e, "a request row")
        dropped = None
        with self._lock:
            self._rows.append(r)
            if len(self._rows) > self.max_rows:
                dropped = self._rows.popleft()
        if dropped is not None:
            self.on_drop()
            log.warning("store outage: the request buffer is full (%d rows) — dropped the oldest: session=%s ts=%.3f status=%d",
                        self.max_rows, dropped.session_id, dropped.ts, dropped.status)

    def buffered(self) -> int:
        with self._lock:
            return len(self._rows)

    def flush(self) -> int:
        """Write the buffer to the store in arrival order, each row at most once (Store.record_request `once`);
        stop at the first row the store does not take — it stays at the head. An empty buffer while the flag
        is set pings the store. The flag clears when the buffer is empty and the store answered. Returns the
        rows written. Blocking: the loop runs it in a worker thread."""
        if not self.down:
            return 0
        written = 0
        with self._flush_lock:
            while True:
                with self._lock:
                    head = self._rows[0] if self._rows else None
                try:
                    if head is None:
                        if not self.store.ping():
                            return written
                    else:
                        self.store.record_request(head.session_id, head.status, head.upstream_ms, head.usage, ts=head.ts,
                                                  incomplete=head.incomplete, provider=head.provider, once=True)
                except self.store.unavailable:
                    return written
                with self._lock:
                    if head is None:
                        if not self._rows:  # nothing arrived while the ping ran: the outage is over
                            self.down = False
                            break
                        continue
                    if self._rows and self._rows[0] is head:  # not already dropped by a full buffer meanwhile
                        self._rows.popleft()
                    written += 1
        log.info("store outage over: the store answers again — %d buffered request rows written", written)
        return written

    async def run(self, every_s: float = FLUSH_S) -> None:
        """The lifespan's flush loop: per pod, never leader-only (each pod's buffer is its own)."""
        while True:
            await asyncio.sleep(every_s)
            if self.down:
                try:
                    await asyncio.to_thread(self.flush)
                except Exception:  # noqa: BLE001 — the loop must outlive any one pass's failure
                    log.exception("store outage: one flush pass failed")
