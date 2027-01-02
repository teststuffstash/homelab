"""GW-STORE-OUTAGE — a store outage does not end an admitted ride (specs/endpoints/anthropic-messages.md#gw-store-outage).

Three tables, one question each; header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the
row id. World: policy-default, on a Postgres store — a fresh database on the throwaway server tests/_pg.py starts
(GW-STORE) — whose outage is real: `refused` = the database refuses every new connection and its open ones are
ended (`ALTER DATABASE … ALLOW_CONNECTIONS false` + `pg_terminate_backend`); `stopped` = the whole server stops
(`pg_ctl stop -m fast`) and is started again. The flush is the one the lifespan's loop runs every 5 s
(`RideCache.flush`), called by the row once the store answers again — ASGI transports run no lifespan.
"""

from __future__ import annotations

import logging

import httpx
import pytest

from agent_gateway.app import create_served_app
from agent_gateway.store import Store

from ._outage import pgw  # noqa: F401 — the fixture
from .conftest import (
    ObservedAsyncClient,
    attach_json,
    bearer,
    check,
    given,
    open_session,
    quiet,
    rule,
    then,
    when,
    world,
)

pytestmark = rule("GW-STORE-OUTAGE")

DASH = "—"
ANTHROPIC = "/anthropic/v1/messages"
OPENAI = "/openai/v1/chat/completions"
# The session each route rides (the page's legend): a reviewer on the anthropic rail, a goose worker on openrouter.
SESSION = {ANTHROPIC: {"role": "reviewer", "rail": "anthropic"},
           OPENAI: {"role": "worker", "harness": "goose", "rail": "openrouter"}}
RAIL = {ANTHROPIC: "anthropic", OPENAI: "openrouter"}


def body(route: str, stream: bool) -> dict:
    if route == ANTHROPIC:
        return {"max_tokens": 16, "messages": [{"role": "user", "content": "hi"}], "stream": stream}
    return {"messages": [{"role": "user", "content": "hi"}], "stream": stream}


def _reader(uri: str) -> Store:
    return Store(uri)


# -- A ride across an outage: description | route | event | statuses? | ledger_before_flush? | ledger_after_flush? | requests? | incomplete?
RIDE_ROWS = [
    # Request 1 lands directly (store up); request 2 streams, the outage begins after its first byte, its row is
    # buffered at its end; request 3 rides during the outage (cache, buffer). After the store returns: the store
    # holds request 1 only; the flush writes 2 and 3 in order; counter 1 + 2 = 3; the stream ended clean → 0 incomplete.
    pytest.param(ANTHROPIC, "refused", "200, 200, 200", "1", "1, 2, 3", 3, 0,
                 id="a stream open when the database refuses connections completes, and its rows land after it returns"),
    pytest.param(OPENAI, "refused", "200, 200, 200", "1", "1, 2, 3", 3, 0,
                 id="the openai dialect rides the same outage the same way"),
    pytest.param(ANTHROPIC, "stopped", "200, 200, 200", "1", "1, 2, 3", 3, 0,
                 id="a stream open when the server stops completes, and its rows land after it starts again"),
]


@pytest.mark.parametrize(("route", "event", "expected_statuses", "expected_ledger_before_flush", "expected_ledger_after_flush",
                          "expected_requests", "expected_incomplete"), RIDE_ROWS)
async def test_a_ride_across_an_outage(pgw, upstreams, clock, route, event, expected_statuses, expected_ledger_before_flush,  # noqa: F811
                                       expected_ledger_after_flush, expected_requests, expected_incomplete):
    world(upstream="upstream-stream", note="on a Postgres store")
    t0 = clock()
    with given(f"a {SESSION[route]['role']} session on rail {RAIL[route]}, admitted while the store answers"):
        with quiet():
            doc = await open_session(pgw.gw, task="outage-ride", **SESSION[route])
        sid = doc["session"]["id"]
        attach_json("the session", {"id": sid, "rail": doc["rail"]})
    statuses = []
    with when(f"the ride on {route}: request 1 (store up), request 2 streaming — the store {event} after its first byte —, "
              "request 3 during the outage; then the store returns and the flush runs"):
        with quiet():  # the exchanges fold into the one summary below (ATTACH_BULK)
            clock.advance(1)
            statuses.append((await pgw.gw.post(route, json=body(route, False), headers=bearer(doc))).status_code)
            upstreams[RAIL[route]].behaviour = "upstream-stream"
            pgw.transport.on_first_byte = lambda: pgw.begin(event)
            clock.advance(1)
            r2 = await pgw.gw.post(route, json=body(route, True), headers=bearer(doc))
            statuses.append(r2.status_code)
            upstreams[RAIL[route]].behaviour = "upstream-ok"
            clock.advance(1)
            statuses.append((await pgw.gw.post(route, json=body(route, False), headers=bearer(doc))).status_code)
            pgw.end(event)
            reader = _reader(pgw.uri)
            before = [round(r["ts"] - t0) for r in reader.requests_for(sid)]
            pgw.app.state.ride.flush()
            after = [round(r["ts"] - t0) for r in reader.requests_for(sid)]
            row = reader.get_session(sid)
            reader.close()
        attach_json("the ride", {"statuses": statuses, "ledger_before_flush": before, "ledger_after_flush": after,
                                 "requests": row.requests, "requests_incomplete": row.requests_incomplete, "stream_body_tail": r2.text[-120:]})
    got = {"statuses": ", ".join(map(str, statuses)), "ledger_before_flush": ", ".join(map(str, before)) or "none",
           "ledger_after_flush": ", ".join(map(str, after)) or "none", "requests": row.requests, "incomplete": row.requests_incomplete}
    want = {"statuses": expected_statuses, "ledger_before_flush": expected_ledger_before_flush,
            "ledger_after_flush": expected_ledger_after_flush, "requests": expected_requests, "incomplete": expected_incomplete}
    with then(f"statuses {expected_statuses}; ledger {expected_ledger_before_flush} before the flush, {expected_ledger_after_flush} after; "
              f"requests {expected_requests}, incomplete {expected_incomplete}",
              **{f"expected_{k}": {"expected": want[k], "actual": got[k]} for k in want}):
        assert got == want, r2.text


# -- Who rides during an outage: description | session | status? | code? | retry_after? ----------------
WHO_ROWS = [
    pytest.param("served here", 200, DASH, DASH, id="a session this pod served rides on from its cache"),
    # ⚖ 503, retryable: the token may well be live (the other replica served it); 401 session-unknown would end the ride.
    pytest.param("admitted, never served here", 503, "store-unavailable", "5",
                 id="a session this pod never served answers 503 store-unavailable ⚖"),
    pytest.param("served, then released here", 401, "session-released", DASH, id="a release this pod saw is kept through the outage"),
    pytest.param("served, expires during the outage", 401, "session-expired", DASH, id="a cached session still expires"),
    # without the store an unknown token cannot be told from a session this pod never served — the same 503
    pytest.param("a token nobody minted", 503, "store-unavailable", "5", id="a token nobody minted is not told apart during an outage"),
    pytest.param("no token", 401, "session-unknown", DASH, id="no token is refused without the store"),
]


@pytest.mark.parametrize(("session", "expected_status", "expected_code", "expected_retry_after"), WHO_ROWS)
async def test_who_rides_during_an_outage(pgw, clock, policy, session, expected_status, expected_code, expected_retry_after):  # noqa: F811
    world(upstream="upstream-ok", note="on a Postgres store")
    with given(f"a goose worker session on rail openrouter: {session}; then the database refuses connections"):
        with quiet():
            doc = await open_session(pgw.gw, task="outage-who", **SESSION[OPENAI])
            if session.startswith("served"):
                assert (await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=bearer(doc))).status_code == 200
            if session == "served, then released here":
                assert (await pgw.gw.delete(f"/sessions/{doc['session']['id']}")).status_code == 200
        attach_json("the session", {"id": doc["session"]["id"], "before the outage": session})
        headers = bearer(doc)
        if session == "a token nobody minted":
            headers = {"authorization": "Bearer gws_" + "A" * 32}
        elif session == "no token":
            headers = {}
        pgw.begin("refused")
        if session == "served, expires during the outage":
            clock.advance(policy.session_ttl_s + 1)
    try:
        with when(f"POST {OPENAI} during the outage"):
            r = await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=headers)
    finally:
        pgw.end("refused")
    got_code = r.json()["error"]["code"] if r.status_code != 200 else DASH
    got_retry = r.headers.get("retry-after", DASH) if r.status_code != 200 else DASH
    with then(f"status {expected_status}, code {expected_code}, retry-after {expected_retry_after}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_code={"expected": expected_code, "actual": got_code},
              expected_retry_after={"expected": expected_retry_after, "actual": got_retry}):
        assert (r.status_code, got_code, got_retry) == (expected_status, expected_code, expected_retry_after), r.text


# -- The buffer's bound: description | bound | outage_requests | stored_after_flush? | dropped? | drop_lines? ----
BOUND_ROWS = [
    pytest.param(2, 2, "1, 2", 0, 0, id="rows within the bound all reach the store"),
    # 3 rows into a bound of 2: the oldest (1) is dropped once — one counter increment, one WARNING line.
    pytest.param(2, 3, "2, 3", 1, 1, id="past the bound the oldest row is dropped, counted and logged ⚖"),
]


@pytest.mark.parametrize(("bound", "outage_requests", "expected_stored_after_flush", "expected_dropped", "expected_drop_lines"),
                         BOUND_ROWS)
async def test_the_buffers_bound(pgw, clock, caplog, bound, outage_requests, expected_stored_after_flush, expected_dropped,  # noqa: F811
                                 expected_drop_lines):
    world(upstream="upstream-ok", note="on a Postgres store")
    caplog.set_level(logging.WARNING, logger="gateway.ridecache")
    with given(f"a goose worker session on rail openrouter, served once while the store answers; the buffer bound {bound}; "
               "then the database refuses connections"):
        with quiet():
            doc = await open_session(pgw.gw, task="outage-bound", **SESSION[OPENAI])
            assert (await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=bearer(doc))).status_code == 200
        sid = doc["session"]["id"]
        attach_json("the session", {"id": sid, "bound": bound})
        pgw.app.state.ride.max_rows = bound
        pgw.begin("refused")
        t_out = clock()
    with when(f"outage_requests = {outage_requests} requests during the outage; the store returns; the flush runs"), quiet():  # ATTACH_BULK
        for _ in range(outage_requests):
            clock.advance(1)
            assert (await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=bearer(doc))).status_code == 200
        pgw.end("refused")
        pgw.app.state.ride.flush()
    with then(f"stored {expected_stored_after_flush}, dropped {expected_dropped}, {expected_drop_lines} drop line(s)"):
        reader = _reader(pgw.uri)
        stored = [round(r["ts"] - t_out) for r in reader.requests_for(sid) if r["ts"] > t_out]
        reader.close()
        check("expected_stored_after_flush", ", ".join(map(str, stored)) or "none", expected_stored_after_flush)
        metrics = (await pgw.gw.get("/metrics")).text
        dropped = next(int(line.split()[-1]) for line in metrics.splitlines()
                       if line.startswith("gateway_store_buffer_dropped_total "))
        check("expected_dropped", dropped, expected_dropped)
        lines = sum(1 for rec in caplog.records if "request buffer is full" in rec.getMessage())
        check("expected_drop_lines", lines, expected_drop_lines)


# -- Readiness through an outage: description | started | store | probes | statuses? | store_field? | outage_gauge? ----
READY_ROWS = [
    pytest.param("started", "answering", 1, "200", DASH, "0", id="a started gateway whose store answers is ready"),
    # 4 probes 15 s apart = 60 s, past the readiness probe's 3 × 15 s failure window: every one 200, the body says so,
    # the gauge reads 1 (and /metrics answers through the outage to show it).
    pytest.param("started", "refusing", 4, "200, 200, 200, 200", "unavailable", "1",
                 id="an outage past the readiness window leaves the pod ready, the outage visible ⚖"),
    pytest.param("started", "answering again", 1, "200", DASH, "0", id="once the store answers again and the flush ran, the outage is over"),
    # the start gate (GW-HEALTH §A Postgres store is waited for): nothing served yet, every path but /livez 503 db-unavailable
    pytest.param("not started", "refusing", 1, "503", DASH, DASH, id="a gateway whose store never answered since start stays unready"),
]


@pytest.mark.parametrize(("started", "store", "probes", "expected_statuses", "expected_store_field", "expected_outage_gauge"), READY_ROWS)
async def test_readiness_through_an_outage(pgw, settings, clock, started, store, probes, expected_statuses, expected_store_field,  # noqa: F811
                                           expected_outage_gauge):
    world(note="on a Postgres store")
    gw, gate = pgw.gw, None
    with given(f"started = {started}; the store {store}"):
        if started == "not started":
            pgw.begin("refused")
            gate = create_served_app(settings, store=Store(pgw.uri), retry_s=3600)
            gw = ObservedAsyncClient(transport=httpx.ASGITransport(app=gate), base_url="http://gw")
        elif store != "answering":
            pgw.begin("refused")
            if store == "answering again":
                with quiet():
                    await gw.get("/healthz")  # the probe finds the store gone: the outage flag is set
                pgw.end("refused")
                pgw.app.state.ride.flush()
    statuses, field = [], DASH
    try:
        with when(f"probes = {probes} GET /healthz, 15 s apart"), quiet():
            for i in range(probes):
                if i:
                    clock.advance(15)
                r = await gw.get("/healthz")
                statuses.append(r.status_code)
                if r.status_code == 200:
                    field = r.json().get("store", DASH)
            attach_json("the probes", {"statuses": statuses, "last body": r.json()})
        with then(f"statuses {expected_statuses}, store {expected_store_field}, gateway_store_outage {expected_outage_gauge}"):
            check("expected_statuses", ", ".join(map(str, statuses)), expected_statuses)
            check("expected_store_field", field, expected_store_field)
            m = await gw.get("/metrics")
            gauge = (next(line.split()[-1] for line in m.text.splitlines() if line.startswith("gateway_store_outage "))
                     if m.status_code == 200 else DASH)
            check("expected_outage_gauge", gauge, expected_outage_gauge)
    finally:
        if store == "refusing":
            pgw.end("refused")
        if gw is not pgw.gw:
            await gw.aclose()
            gate.store.close()


# -- The buffer's edges: description | state | passes | stored? | flag_after? | dropped? ----------------
EDGE_ROWS = [
    # the stranded-row state (a row in the buffer, the flag clear): the loop flushes while rows wait, not only while the flag is set
    pytest.param("flag clear, row 1 waiting", "1", "1", "clear", 0, id="a row waiting behind a clear flag is still written"),
    # a request recorded while row 1 waits queues behind it (never written ahead of it): the pass writes 1 then 2
    pytest.param("flag clear, row 1 waiting, then request 2", "1", "1, 2", "clear", 0, id="a request while rows wait queues behind them"),
    # row 1 fails every flush with a defect (not an outage): retried on passes 1 and 2, dropped on pass 3 (HEAD_ATTEMPTS = 3), row 2 then written
    pytest.param("flag set, rows 1 and 2 waiting, row 1 a defect on every flush", "3", "2", "clear", 1,
                 id="a row that fails three flushes for a defect is dropped, the rest flows ⚖"),
    # 53100 on every write is an outage, not a defect of row 1: past HEAD_ATTEMPTS = 3 passes both rows still wait
    pytest.param("flag set, rows 1 and 2 waiting, the disk full", "4", "none", "set", 0, id="rows wait through a full disk, none dropped ⚖"),
    # the defect clears before the third pass: row 1 is written on pass 3, nothing dropped
    pytest.param("flag set, rows 1 and 2 waiting, row 1 a defect on 2 flushes", "3", "1, 2", "clear", 0,
                 id="a defect that clears before the third pass is written in order"),
]


@pytest.mark.parametrize(("state", "passes", "expected_stored", "expected_flag_after", "expected_dropped"), EDGE_ROWS)
def test_the_buffers_edges(state, passes, expected_stored, expected_flag_after, expected_dropped):
    import psycopg

    from agent_gateway.ridecache import RideCache

    from . import _pg
    from .conftest import Clock

    world(note="no gateway: a RideCache over a Postgres store")
    store = Store(_pg.fresh_db())
    store.create_session(id="s1", token_hash="h1", stack="st", role="worker", task="t", rail="opencode", harness="opencode",
                         model="m", created_at=0.0, expires_at=10_000.0)
    clock = Clock(0.0)
    dropped = []
    ride = RideCache(store, clock, on_drop=lambda: dropped.append(1))
    defect = {"flushes": 0}
    if "a defect" in state:
        defect["flushes"] = 10**6 if "every flush" in state else 2
        real = store.record_request

        def record_request(session_id, status, upstream_ms, usage=None, ts=None, incomplete=None, provider="", once=False):
            if ts == 1.0 and defect["flushes"] > 0:
                defect["flushes"] -= 1
                raise psycopg.errors.DataError("a defect on this row (injected)")
            return real(session_id, status, upstream_ms, usage, ts=ts, incomplete=incomplete, provider=provider, once=once)

        store.record_request = record_request  # type: ignore[method-assign]
    if "the disk full" in state:
        store._x("CREATE FUNCTION full_disk() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN"
                 " RAISE EXCEPTION 'could not extend file' USING ERRCODE = '53100'; END $$")
        store._x("CREATE TRIGGER full_disk BEFORE INSERT ON requests FOR EACH ROW EXECUTE FUNCTION full_disk()")
    with given(f"state: {state}"):
        ride._buffer(_row("s1", 1.0), force=True)  # row 1 in the buffer, the flag set (the outage that took it)
        if "rows 1 and 2" in state:
            ride._buffer(_row("s1", 2.0))
        if state.startswith("flag clear"):
            ride.down = False  # the stranded state: the flag cleared with row 1 still waiting
        if "then request 2" in state:
            ride.record("s1", 200, 5, ts=2.0)
        attach_json("the buffer", {"rows": ride.buffered(), "flag": ride.down})
    with when(f"passes = {passes} pass(es) of the flush loop"):
        for _ in range(int(passes)):
            ride.tick()
    with then(f"stored {expected_stored}, flag {expected_flag_after}, dropped {expected_dropped}"):
        written = [r[0] for r in store._x("SELECT ts FROM requests WHERE session_id = ? ORDER BY id", ("s1",)).fetchall()]
        check("expected_stored", ", ".join(f"{t:g}" for t in written) or "none", expected_stored)  # in the order written
        check("expected_flag_after", "set" if ride.down else "clear", expected_flag_after)
        check("expected_dropped", len(dropped), expected_dropped)
    store.close()


def _row(session_id: str, ts: float):
    from agent_gateway.ridecache import _Row
    from agent_gateway.store import Usage

    return _Row(session_id, 200, 5, Usage(), ts, None, "")


# -- A statement the server refuses: description | answer | status? | reason? | flag_after? | connection_after? | next_admission? ----
REFUSED_ROWS = [
    # severity ERROR: the statement is refused, the connection serves on — this admission fails alone
    pytest.param("ERROR 54000", 500, DASH, "clear", "kept", "dispatch", id="a statement over a server limit fails for its caller alone ⚖"),
    # classes 53 and 57: the server cannot serve — an outage, though the severity is ERROR
    pytest.param("ERROR 53100", 200, "store-unavailable", "set", "dropped", "defer", id="a full disk is an outage ⚖"),
    pytest.param("ERROR 57014", 200, "store-unavailable", "set", "dropped", "defer",
                 id="a cancelled statement is an outage, as its whole class ⚖"),
    # psycopg's own DataError, no SQLSTATE: the parameter never left the client, the connection serves on
    pytest.param("client DataError", 500, DASH, "clear", "kept", "dispatch", id="a parameter psycopg cannot send fails for its caller alone"),
    # 25P04 transaction_timeout, severity FATAL: psycopg files class 25 under InternalError, the session is gone all the same
    pytest.param("FATAL 25P04", 200, "store-unavailable", "set", "dropped", "defer",
                 id="a session the server ends is an outage, whatever psycopg files it under"),
    # 57P01 admin_shutdown, severity FATAL: the server ends the connection under the statement — an outage
    pytest.param("FATAL 57P01", 200, "store-unavailable", "set", "dropped", "defer",
                 id="a connection the server ends during the statement is an outage"),
]


@pytest.mark.parametrize(("answer", "expected_status", "expected_reason", "expected_flag_after", "expected_connection_after",
                          "expected_next_admission"), REFUSED_ROWS)
async def test_a_statement_the_server_refuses(pgw, monkeypatch, answer, expected_status, expected_reason, expected_flag_after,  # noqa: F811
                                              expected_connection_after, expected_next_admission):
    import psycopg

    world(note="on a Postgres store")
    severity, sqlstate = answer.split(" ")
    act = {"FATAL 57P01": "PERFORM pg_terminate_backend(pg_backend_pid()); PERFORM pg_sleep(5)",
           "FATAL 25P04": "PERFORM set_config('transaction_timeout', '50ms', true); PERFORM pg_sleep(5)",
           "client DataError": "NULL",
           }.get(answer, f"RAISE EXCEPTION 'refused by the test database' USING ERRCODE = '{sqlstate}'")
    store = pgw.app.state.sessions.store
    be = store._be
    if answer == "client DataError":
        insert = store._insert_session
        monkeypatch.setattr(store, "_insert_session", lambda fields: insert(
            {**fields, "model": "a NUL \0"} if fields["task"] == "refused-statement" else fields))
    with given(f"a database that answers the insert of task `refused-statement` with {answer}"):
        with psycopg.connect(pgw.uri, autocommit=True) as conn:
            conn.execute(f"CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN {act}; RETURN NEW; END $$")
            conn.execute("CREATE TRIGGER refuse BEFORE INSERT ON sessions FOR EACH ROW WHEN (NEW.task = 'refused-statement')"
                         " EXECUTE FUNCTION refuse()")
        pid = be.conn.info.backend_pid
    with when("POST /sessions of a platform worker with that task, then one of an oracle worker with another"):
        # the 500 is read as a caller reads it, not as the exception behind it
        transport = httpx.ASGITransport(app=pgw.app, raise_app_exceptions=False)
        async with ObservedAsyncClient(transport=transport, base_url="http://gw") as gw:
            r = await gw.post("/sessions", json={"stack": "platform", "role": "worker", "task": "refused-statement"})
            flag = "set" if pgw.app.state.ride.down else "clear"
            kept = be.conn is not None and not be.conn.closed and be.conn.info.backend_pid == pid
            with quiet():
                nxt = (await gw.post("/sessions", json={"stack": "oracle", "role": "worker", "task": "another"})).json()
    got = {"status": r.status_code, "reason": r.json().get("reason", DASH) if r.status_code == 200 else DASH, "flag_after": flag,
           "connection_after": "kept" if kept else "dropped", "next_admission": nxt["decision"]}
    want = {"status": expected_status, "reason": expected_reason, "flag_after": expected_flag_after,
            "connection_after": expected_connection_after, "next_admission": expected_next_admission}
    with then(f"status {expected_status}, reason {expected_reason}, flag {expected_flag_after}, connection {expected_connection_after}, "
              f"the next stack's admission {expected_next_admission}",
              **{f"expected_{k}": {"expected": want[k], "actual": got[k]} for k in want}):
        assert got == want, r.text
