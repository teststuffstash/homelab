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

All three data-plane dialects ride this — the codex rail's (`/openai/v1/responses`, codex.py) too — and the
control plane's store readers honour the flag (sessions.py `_through_store`: 503 store-unavailable).
"""

from __future__ import annotations

import asyncio
import collections
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .store import Session, Store, Usage

log = logging.getLogger("gateway.ridecache")

# ⚖ 10 000 rows: ~a week of today's traffic (~1,260 requests a day, Goal homelab#4465), ~2 MB of memory.
# The alternatives: unbounded (a long outage grows the pod without limit) or ~100 (a busy hour's outage
# already loses rows).
MAX_ROWS = 10_000
# How often the flush loop tries the store while the outage flag is set — the StoreGate's retry interval.
FLUSH_S = 5.0
# ⚖ A buffered row that fails with an error that is not an outage is dropped after 3 flush passes (~15 s): enough
# for a transient error to clear; the alternative, retrying forever, lets one bad row hold every admission's defer.
HEAD_ATTEMPTS = 3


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
    ended: str | None = None


def _ended(r: _Row) -> dict:
    """The `ended` argument, only when the row has one (GW-RAIL-CODEX: how a codex request ended)."""
    return {} if r.ended is None else {"ended": r.ended}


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
        self._head_failures = 0  # consecutive non-outage failures of the current head row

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

    def side(self, what: str, skipped: Any, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """A data-plane store write (or read) that is not the request row — a strike, a capacity mark, the provider
        plan's reads, the codex turn state and headroom report (GW-STORE-OUTAGE): while the flag is set it is skipped
        (`skipped` is its answer), and a store that stops answering during it sets the flag and skips it the same ⚖ —
        dropped, never buffered: these facts steer later admissions or turns, and a replay after the outage would
        judge a window that has moved on."""
        if not self.down:
            try:
                return fn(*args, **kwargs)
            except self.store.unavailable as e:
                self.lost(e, what)
        log.warning("store outage: %s skipped", what)
        return skipped

    # -- the session cache -------------------------------------------------------------------------
    def seen(self, row: Session) -> None:
        """Keep the row as the store (or this pod's own release) gave it; drop every row past its expiry."""
        now = self.clock()
        with self._lock:
            self._sessions[row.token_hash] = row
            for th in [th for th, r in self._sessions.items() if r.expires_at <= now]:
                del self._sessions[th]

    def forget(self, token_hash: str) -> None:
        """Drop the row of a token this pod replaced (GW-SESSIONS-PULL §Codex token re-read)."""
        with self._lock:
            self._sessions.pop(token_hash, None)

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
               incomplete: str | None = None, provider: str = "", ended: str | None = None) -> None:
        """Store.record_request, or into the buffer. The choice is made under the lock, together with the append:
        while the flag is set OR rows still wait, the row queues behind them (order kept, and a flush that is
        just clearing the flag sees it); a store that fails the direct write sets the flag and takes the row in
        the same lock hold — the flush can never clear the flag between the decision and the append."""
        r = _Row(session_id, status, upstream_ms, usage or Usage(), self.clock() if ts is None else ts, incomplete, provider, ended)
        if self._buffer(r):
            return
        try:
            self.store.record_request(r.session_id, r.status, r.upstream_ms, r.usage, ts=r.ts, incomplete=r.incomplete,
                                      provider=r.provider, **_ended(r))
        except self.store.unavailable as e:
            self.lost(e, "a request row")
            self._buffer(r, force=True)

    def _buffer(self, r: _Row, force: bool = False) -> bool:
        """Append `r` when the flag is set or rows wait (or `force`, setting the flag) — one lock hold. False = write it directly."""
        dropped = None
        with self._lock:
            if not (force or self.down or self._rows):
                return False
            self.down = self.down or force
            self._rows.append(r)
            if len(self._rows) > self.max_rows:
                dropped = self._rows.popleft()
        if dropped is not None:
            self._drop(dropped, f"the request buffer is full ({self.max_rows} rows)")
        return True

    def _drop(self, row: _Row, why: str) -> None:
        self.on_drop()
        log.warning("store outage: %s — dropped a request row: session=%s ts=%.3f status=%d", why, row.session_id, row.ts,
                    row.status)

    def buffered(self) -> int:
        with self._lock:
            return len(self._rows)

    def due(self) -> bool:
        """The loop flushes while the flag is set OR rows wait (a row can never strand behind a clear flag)."""
        with self._lock:
            return self.down or bool(self._rows)

    def flush(self) -> int:
        """Write the buffer to the store in arrival order, each row at most once (Store.record_request `once`);
        stop at the first row the store does not take — it stays at the head. A head row that fails with an error
        that is NOT an outage (a defect, not a store that does not answer) is retried on the next passes and
        dropped after HEAD_ATTEMPTS failures (logged, counted) ⚖ — a deterministic one would otherwise hold the
        flag, and every admission's defer, forever. An empty buffer while the flag is set pings the store. The
        flag clears when the buffer is empty and the store answered. Returns the rows written. Blocking: the loop
        runs it in a worker thread."""
        if not self.due():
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
                                                  incomplete=head.incomplete, provider=head.provider, once=True, **_ended(head))
                except self.store.unavailable:
                    return written
                except Exception as e:  # noqa: BLE001 — a defect on one row, never an outage
                    self._head_failures += 1
                    if self._head_failures < HEAD_ATTEMPTS:
                        log.warning("store outage: a buffered request row failed (%s: %s) — retried on the next pass (%d/%d)",
                                    type(e).__name__, e, self._head_failures, HEAD_ATTEMPTS)
                        return written
                    with self._lock:
                        if self._rows and self._rows[0] is head:
                            self._rows.popleft()
                    self._head_failures = 0
                    self._drop(head, f"it failed {HEAD_ATTEMPTS} flushes ({type(e).__name__}: {e})")
                    continue
                self._head_failures = 0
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

    def tick(self) -> int:
        """One pass of the loop: a flush when one is due."""
        return self.flush() if self.due() else 0

    async def run(self, every_s: float = FLUSH_S) -> None:
        """The lifespan's flush loop: per pod, never leader-only (each pod's buffer is its own)."""
        while True:
            await asyncio.sleep(every_s)
            if self.due():
                try:
                    await asyncio.to_thread(self.tick)
                except Exception:  # noqa: BLE001 — the loop must outlive any one pass's failure
                    log.exception("store outage: one flush pass failed")
