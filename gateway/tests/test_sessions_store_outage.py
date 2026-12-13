"""GW-SESSIONS-ADMIT §A store outage (specs/endpoints/sessions.md): one table per question, header == the
parametrize argnames (`name?` ⇄ `expected_name`), description == the row id. World: policy-default on a
POSTGRES store (a fresh database on tests/_pg.py's throwaway server); the outage = the server ends this
pod's connection and refuses every new one (psycopg.connect patched to raise OperationalError — the
refused-connect a database switchover shows), lifted by `back`."""

from __future__ import annotations

import dataclasses

import psycopg
import pytest

from agent_gateway.sessions import new_token, token_hash
from agent_gateway.store import Store

from . import _pg
from .conftest import bearer, given, open_session, quiet, rule, then, when, world

pytestmark = rule("GW-SESSIONS-ADMIT")
MODEL = "claude-sonnet-4-6"
DASH = "—"
BODY = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 8}
WORKER = {"stack": "platform", "role": "worker", "task": "homelab-4473-r1"}


@pytest.fixture
def settings(settings):
    return dataclasses.replace(settings, db_path=_pg.fresh_db())


class Outage:
    def __init__(self, monkeypatch, uri: str):
        self.mp, self.uri = monkeypatch, uri
        self.real = psycopg.connect

    def away(self) -> None:
        def refuse(*a, **kw):
            raise psycopg.OperationalError("connection refused (fake switchover)")

        _pg.terminate_backends(self.uri)
        self.mp.setattr(psycopg, "connect", refuse)

    def back(self) -> None:
        self.mp.setattr(psycopg, "connect", self.real)


@pytest.fixture
def outage(monkeypatch, settings) -> Outage:
    return Outage(monkeypatch, settings.db_path)


async def _ride(gw, doc) -> tuple[int, str]:
    r = await gw.post("/anthropic/v1/messages", json=BODY, headers=bearer(doc))
    return r.status_code, (r.json().get("error", {}).get("code", DASH) if r.status_code >= 400 else DASH)


# -- the data plane while the store is away ------------------------------------------------------------
PLANE_ROWS = [
    pytest.param("served here", 200, DASH, id="a session this pod served rides on while the store is away ⚖"),
    pytest.param("admitted here, never used", 200, DASH, id="a session this pod admitted rides on while the store is away"),
    pytest.param("released here", 401, "session-released", id="a release this pod saw ends the session while the store is away"),
    pytest.param("past its expiry", 401, "session-expired", id="a session past its expiry is refused while the store is away"),
    pytest.param("admitted by another pod", 503, "store-unavailable", id="a session this pod never saw is not guessed at ⚖"),
]


@pytest.mark.parametrize(("session", "expected_status", "expected_code"), PLANE_ROWS)
async def test_the_data_plane_while_the_store_is_away(gw, app, store, clock, upstreams, outage, session, expected_status, expected_code):
    world()
    with given(f"session {session}, on a Postgres store"):
        doc = await open_session(gw, role="reviewer", harness="claude", stack="platform")
        if session in ("served here", "released here", "past its expiry"):
            assert (await _ride(gw, doc))[0] == 200
        if session == "admitted by another pod":
            token = new_token()
            other = Store(outage.uri)
            other.create_session(id="other-1", token_hash=token_hash(token), stack="platform", role="reviewer", task="t", round=1,
                                 rail="anthropic", harness="claude", model=MODEL, created_at=clock(), expires_at=clock() + 3600,
                                 released_at=None, requests=0, tokens_in=0, tokens_out=0)
            other.close()
            doc = {"session": {"token": token}}
        if session == "released here":
            assert (await gw.delete(f"/sessions/{doc['session']['id']}", headers=bearer(doc))).status_code == 200
    with when("the store refuses connections, then the session's token rides"):
        outage.away()
        if session == "past its expiry":
            clock.advance(10 * 24 * 3600)
        got = await _ride(gw, doc)
    with then(f"status = {expected_status}, code = {expected_code}",
              expected_status={"expected": expected_status, "actual": got[0]}, expected_code={"expected": expected_code, "actual": got[1]}):
        assert got == (expected_status, expected_code)


# -- an admission while the store is away -----------------------------------------------------------------
ADMIT_ROWS = [
    pytest.param("away", 200, "defer", "store-unavailable", 15, id="an admission while the store is away defers"),
    pytest.param("back", 200, "dispatch", DASH, DASH, id="an admission once the store answers again dispatches"),
]


@pytest.mark.parametrize(("state", "expected_status", "expected_decision", "expected_reason", "expected_retry_after_s"), ADMIT_ROWS)
async def test_an_admission_while_the_store_is_away(gw, store, outage, state, expected_status, expected_decision, expected_reason,
                                                    expected_retry_after_s):
    world()
    with given(f"store {state}" + (": it refuses connections" if state == "away" else ": it refused connections, then answers again")):
        outage.away()
        if state == "back":
            outage.back()
            assert store.ping() or store.ping()  # the readiness probe: the first call on the lost connection fails and drops it
    with when("POST /sessions"):
        r = await gw.post("/sessions", json=WORKER)
    doc = r.json()
    got = (r.status_code, doc.get("decision", DASH), doc.get("reason", DASH), doc.get("retry_after_s", DASH))
    want = (expected_status, expected_decision, expected_reason, expected_retry_after_s)
    with then(f"status = {expected_status}, decision = {expected_decision}, reason = {expected_reason}, retry_after_s = {expected_retry_after_s}",
              expected_status={"expected": expected_status, "actual": got[0]}, expected_decision={"expected": expected_decision, "actual": got[1]},
              expected_reason={"expected": expected_reason, "actual": got[2]},
              expected_retry_after_s={"expected": expected_retry_after_s, "actual": got[3]}):
        assert got == want, doc


# -- the request rows written while the store is away -------------------------------------------------------
BUFFER_ROWS = [  # description | rides while away | buffer bound | rows after the store is back | dropped
    pytest.param(3, 100, 3, 0, id="request rows written while the store was away land once it answers, none lost"),
    pytest.param(3, 2, 2, 1, id="past the bound the oldest buffered row is dropped, counted ⚖"),
]


@pytest.mark.parametrize(("rides", "bound", "expected_rows", "expected_dropped"), [r.values for r in BUFFER_ROWS],
                         ids=[r.id for r in BUFFER_ROWS])
async def test_request_rows_are_buffered_and_flushed_in_order(gw, store, outage, rides, bound, expected_rows, expected_dropped):
    world()
    store.pending_max = bound
    with given(f"the hold's bound is {bound} row(s); an admitted session has ridden once"):
        doc = await open_session(gw, role="reviewer", harness="claude", stack="platform")
        sid = doc["session"]["id"]
        assert (await _ride(gw, doc))[0] == 200
    with when(f"the store refuses connections for {rides} rides, then answers"):
        outage.away()
        with quiet():  # the rides' exchanges fold into the one verdict below (ATTACH_BULK)
            for _ in range(rides):
                assert (await _ride(gw, doc))[0] == 200
        outage.back()
        assert store.ping()
    rows = store.requests_for(sid)
    with then(f"{expected_rows} buffered row(s) landed after the first; the session counts them; {expected_dropped} dropped",
              expected_rows={"expected": expected_rows, "actual": len(rows) - 1},
              expected_dropped={"expected": expected_dropped, "actual": store.pending_dropped}):
        assert len(rows) == expected_rows + 1 and store.pending_dropped == expected_dropped
        assert store.get_session(sid).requests == expected_rows + 1
        assert [r["ts"] for r in rows] == sorted(r["ts"] for r in rows)
