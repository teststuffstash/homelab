"""GW-LEADER — one leader runs the background loops (specs/endpoints/health.md; Goal homelab#4465 pin 4).

Process A and process B: two gateways composed by `create_app`, each over its own store client on ONE fresh
Postgres database (tests/_replicas.py), each with its own leadership connection. `starts` = the process's
lifespan entered (its start's leadership attempt, then the loops if it leads); an `attempt` is one
`Leadership.step()` — what the process does every `GATEWAY_LEADER_RETRY_S` (the elector is off here,
`leader_retry_s=0`, so the rows drive each attempt). The server ending a connection is
`pg_terminate_backend` on that connection's server process — the shape of a vanished peer or a failover.
Header == argnames, description == id (tests/_rows.py)."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import time

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.store import Store

from . import _pg
from ._replicas import two_replicas
from ._rows import DASH, POLICY, body_of, enter_world, expect, inputs
from .conftest import given, quiet, rule, seed_go_catalog, then, when
from .test_sessions_capacity_cells import _admit

pytestmark = rule("GW-LEADER")

# The loops policy-default + the settings fixture declare: the re-probe (reprobe_every_s 30), the reaper
# (liveness_check_s 60), the Go catalog (rails.opencode, refresh 21600), the OpenRouter catalog
# (rails.openrouter.catalog, refresh 21600); no codex rail, no Go headroom block, no wire declarations.
FOUR = {"go-catalog", "openrouter-catalog", "reaper", "reprobe"}
ALL = "all four"
NONE = "none"


def _terminate(pid: int) -> None:
    """End one server process — the connection it serves is gone, server side."""
    import psycopg

    with psycopg.connect(_pg.uri("postgres"), autocommit=True) as conn:
        conn.execute("SELECT pg_terminate_backend(%s)", (pid,))
        deadline = time.monotonic() + 5
        while conn.execute("SELECT count(*) FROM pg_stat_activity WHERE pid = %s", (pid,)).fetchone()[0] and time.monotonic() < deadline:
            time.sleep(0.02)


def _loops(app) -> str:
    running = app.state.leadership.loops.running()
    return ALL if set(running) == FOUR else ", ".join(running) or NONE


class _Procs:
    """The processes of a row by name, their lifespans entered and exited on demand."""

    def __init__(self, apps: dict):
        self.apps, self.stack, self.stopped = apps, contextlib.AsyncExitStack(), set()
        self.lifespans: dict[str, contextlib.AsyncExitStack] = {}

    async def do(self, event: str) -> None:
        if event.startswith("the server ends "):
            target = self.apps[event.removeprefix("the server ends ")[0]].state.leadership
            assert target.backend_pid is not None, "no lock connection to end"
            _terminate(target.backend_pid)
            return
        name = event[0]
        app = self.apps[name]
        lead = app.state.leadership
        if event.endswith(" starts"):
            ls = contextlib.AsyncExitStack()
            await ls.enter_async_context(app.router.lifespan_context(app))
            self.lifespans[name] = ls
        elif event.endswith(" stops"):
            await self.lifespans.pop(name).aclose()
            self.stopped.add(name)
        elif " attempts" in event:
            times = int(event.split("×")[1]) if "×" in event else 1
            for _ in range(times):
                await lead.step()
        else:
            raise AssertionError(f"unknown event {event!r}")

    async def close(self) -> None:
        for ls in self.lifespans.values():
            await ls.aclose()


ELECTION_ROWS = [
    pytest.param("sqlite", "A starts", "A", ALL, DASH, id="under SQLite the one process leads and runs every loop"),
    pytest.param("postgres", "A starts; B starts", "A", ALL, NONE,
                 id="two processes on one Postgres: the first to ask leads, the other runs no loop ⚖"),
    pytest.param("postgres", "A starts; B starts; B attempts ×3", "A", ALL, NONE,
                 id="a follower's further attempts leave the leader in place"),
    pytest.param("postgres", "A starts; B starts; the server ends A's lock connection; B attempts; A attempts", "B", NONE, ALL,
                 id="the leader's connection ended by the server: B leads at its next attempt, A stops its loops at its own"),
    pytest.param("postgres", "A starts; B starts; the server ends A's lock connection; B attempts", "A, B", ALL, ALL,
                 id="until the old leader's next attempt both run the loops ⚖"),
    pytest.param("postgres", "A starts; B starts; A stops; B attempts", "B", NONE, ALL,
                 id="a leader that stops releases the lock: B leads at its next attempt"),
    pytest.param("postgres", "A starts; B starts; the server ends B's lock connection; B attempts", "A", ALL, NONE,
                 id="a follower whose connection is lost still follows, and A keeps leading"),
]


@contextlib.asynccontextmanager
async def _processes(store, settings, policy, secrets, transport, clock, reviews, pods):
    if store == "sqlite":
        st = seed_go_catalog(Store(settings.db_path))
        client = httpx.AsyncClient(transport=transport)
        a = create_app(settings, policy=policy, source=secrets, store=st, client=client, clock=clock, reviewer=reviews, pods=pods,
                       leader_retry_s=0)
        with given(f"process A alone on a SQLite file (db {a.state.store.mode})"):
            assert a.state.store.mode == "pvc"
        try:
            yield {"A": a}
        finally:
            await client.aclose()
            st.close()
        return
    async with two_replicas(settings, transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0) as ((a, _), (b, _)):
        yield {"A": a, "B": b}


@pytest.mark.parametrize(("store", "events", "expected_leaders", "expected_loops_on_a", "expected_loops_on_b"), ELECTION_ROWS)
async def test_who_leads(settings, policy, secrets, mcp_transport, clock, reviews, pods, store, events, expected_leaders,
                         expected_loops_on_a, expected_loops_on_b):
    enter_world("policy-default")
    inputs(store=store, events=events)
    async with _processes(store, settings, policy, secrets, mcp_transport, clock, reviews, pods) as apps:
        procs = _Procs(apps)
        try:
            with when(f"events: {events}"), quiet():
                for event in events.split("; "):
                    await procs.do(event)
            leaders = ", ".join(n for n, app in apps.items() if n not in procs.stopped and app.state.leadership.is_leader) or NONE
            got = {"leaders": leaders, "loops_on_a": _loops(apps["A"]),
                   "loops_on_b": _loops(apps["B"]) if "B" in apps else DASH}
        finally:
            await procs.close()
    expect(got, leaders=expected_leaders, loops_on_a=expected_loops_on_a, loops_on_b=expected_loops_on_b)


# -- within the retry interval: the elector's own schedule --------------------------------------------
TIMING_ROWS = [
    pytest.param(0.5, "the server ends A's lock connection", "2 × retry_s", "2 × retry_s",
                 id="leadership moves to B within two retry intervals, and A's loops stop within them"),
]


@pytest.mark.parametrize(("retry_s", "event", "expected_b_leads_within", "expected_a_stops_within"), TIMING_ROWS)
async def test_within_the_retry_interval(settings, policy, secrets, mcp_transport, clock, reviews, pods, retry_s, event,
                                         expected_b_leads_within, expected_a_stops_within):
    enter_world("policy-default")
    inputs(retry_s=retry_s, event=event)
    # the loops make no vendor read here (no catalog schedule, no re-probe): the leader runs the reaper alone
    cfg = dataclasses.replace(settings, go_catalog_refresh_s=0, or_catalog_refresh_s=0)
    async with two_replicas(cfg, mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=retry_s, reprobe_every_s=0) as ((a, _), (b, _)):
        async with a.router.lifespan_context(a), b.router.lifespan_context(b):
            with given(f"A started, then B, each electing every {retry_s} s; A runs its loop (the reaper)"):
                assert a.state.leadership.is_leader and not b.state.leadership.is_leader
                assert a.state.leadership.loops.running() == ["reaper"], a.state.leadership.loops.running()
            bound = 2 * retry_s
            with when(f"{event}; wait (up to {bound} s) for B to lead and A to stop its loops"), quiet():
                _terminate(a.state.leadership.backend_pid)
                t0 = time.monotonic()
                b_at = a_at = None
                while time.monotonic() - t0 < bound + 1 and (b_at is None or a_at is None):
                    if b_at is None and b.state.leadership.is_leader:
                        b_at = time.monotonic() - t0
                    if a_at is None and not a.state.leadership.loops.running():
                        a_at = time.monotonic() - t0
                    await asyncio.sleep(0.01)

            def cell(at: float | None) -> str:
                return "2 × retry_s" if at is not None and at <= bound else f"{at} s" if at is not None else "never"

            with then(f"observed: B led after {b_at} s, A's loops stopped after {a_at} s (bound {bound} s)"):
                pass
    expect({"b_leads_within": cell(b_at), "a_stops_within": cell(a_at)}, b_leads_within=expected_b_leads_within,
           a_stops_within=expected_a_stops_within)


# -- a follower reads the leader's results ------------------------------------------------------------
RETIRED = "the Go catalog's config source refreshes against catalog-retired"
READ_ROWS = [
    pytest.param("policy-default · catalog-retired", DASH, "B", "opencode", "dispatch", "opencode", DASH, DASH,
                 id="before the leader's refresh the follower admits the Go model"),
    # A's attempt at T0 is the store's record; the next refresh is T0 + 21600 → 21600 s from the ask at T0
    pytest.param("policy-default · catalog-retired", RETIRED, "B", "opencode", "defer", DASH, "not-in-catalog", 21600,
                 id="a follower's admission sees the leader's Go catalog refresh"),
    pytest.param("policy-default · catalog-retired", RETIRED, "A", "opencode", "defer", DASH, "not-in-catalog", 21600,
                 id="the leader's own admission answers the same"),
]


@pytest.mark.parametrize(("world", "on_leader", "asked_on", "rail", "expected_decision", "expected_rail", "expected_reason",
                          "expected_retry_after_s"), READ_ROWS)
async def test_a_follower_reads_the_leaders_results(settings, policy, secrets, mcp_transport, vendor, clock, reviews, pods, world, on_leader,
                                                    asked_on, rail, expected_decision, expected_rail, expected_reason, expected_retry_after_s):
    enter_world(world)
    inputs(on_leader=on_leader, asked_on=asked_on, rail=rail)
    # the leader's loops wait: the Go catalog's stored snapshot is fresh (its schedule sleeps 21600 s), the reaper
    # sleeps its interval, and no OpenRouter schedule or re-probe is declared — nothing but the row writes
    cfg = dataclasses.replace(settings, go_catalog_refresh_s=21600, or_catalog_refresh_s=0)
    async with two_replicas(cfg, mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0, reprobe_every_s=0) as ((a, gw_a), (b, gw_b)):
        try:
            with given("A leads, B follows (each one attempt)"):
                assert await a.state.leadership.step() and not await b.state.leadership.step()
            if on_leader == RETIRED:
                with given(f"on_leader = {on_leader}: A's catalog refresh, as its go-catalog loop runs it"):
                    vendor.catalog = "catalog-retired"
                    with quiet():
                        assert await a.state.catalog.refresh_source("config") == "ok"
            got = await _admit(gw_a if asked_on == "A" else gw_b, body_of(rail=rail, tier=POLICY))
        finally:
            await a.state.leadership.close()
    expect(got, decision=expected_decision, rail=expected_rail, reason=expected_reason, retry_after_s=expected_retry_after_s)


# -- the lock connection's server-side keepalives ------------------------------------------------------
GUC_ROWS = [
    pytest.param("tcp_keepalives_idle", "client", "10", "10", id="the lock's backend keeps a 10 s keepalive idle in force"),
    pytest.param("tcp_keepalives_interval", "client", "5", "5", id="the lock's backend keeps a 5 s keepalive interval in force"),
    pytest.param("tcp_keepalives_count", "client", "3", "3", id="the lock's backend keeps 3 keepalive probes in force"),
    pytest.param("tcp_user_timeout", "client", "30000", "30000", id="the lock's backend keeps a 30 s user timeout in force"),
]


@pytest.mark.parametrize(("setting", "expected_source", "expected_requested", "expected_shown"), GUC_ROWS)
async def test_the_lock_connections_server_side_keepalives(settings, policy, secrets, mcp_transport, clock, reviews, pods, setting,
                                                            expected_source, expected_requested, expected_shown):
    enter_world("policy-default")
    inputs(setting=setting)
    async with two_replicas(settings, mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0, reprobe_every_s=0, tcp=True) as ((a, _), (_b, _)):
        lead = a.state.leadership
        try:
            with given("A leads (one attempt; its loops cancelled before they run)"):
                assert await lead.step()
                await lead.loops.stop()
            with when(f"on A's lock connection: pg_settings for {setting}, then SHOW {setting}"):
                source, requested = lead.conn.execute("SELECT source, reset_val FROM pg_settings WHERE name = %s", (setting,)).fetchone()
                (shown,) = lead.conn.execute(f"SHOW {setting}").fetchone()
        finally:
            await lead.close()
    expect({"source": source, "requested": requested, "shown": shown}, source=expected_source, requested=expected_requested,
           shown=expected_shown)
