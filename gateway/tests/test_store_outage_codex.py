"""GW-STORE-OUTAGE on the codex rail — a codex ride survives a store outage (specs/endpoints/anthropic-messages.md
§A codex ride across an outage, §Who rides the codex rail during an outage, §The codex turn state during an outage).

Three tables, one question each; header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the
row id. World: policy-codex on a Postgres store (tests/_outage.py `codex_pgw`): the gateway's store AND the codex OAuth
record on ONE fresh database of the throwaway server, so an outage takes both — `refused` = the database refuses every
new connection and its open ones are ended; `stopped` = the whole server stops and is started again. The stored
credential is 1 s from expiry, the exchange rotates it to one 2000 s away (`refresh_margin_s` 30); the flush is
`RideCache.flush`, called by the row once the store answers again (ASGI transports run no lifespan).
"""

from __future__ import annotations

import pytest

from agent_gateway.pull import POD_NAME_EXTRA, POD_UID_EXTRA, Review, StaticTokenReviews
from agent_gateway.turn_state import HEADER

from ._codex_world import admitted, body, fresh_report
from ._outage import codex_pgw  # noqa: F401 — the fixture
from .conftest import attach_json, given, quiet, rule, then, when, world
from .test_store_outage import _reader

pytestmark = rule("GW-STORE-OUTAGE")

DASH = "—"
ROUTE = "/openai/v1/responses"
STATE = "dummy-state"
ROTATION_S = 2000  # tests/_codex_world.py creds(): the rotation expires 2000 s after the world's start


def _auth(doc: dict) -> dict:
    return {"authorization": f"Bearer {doc['session']['token']}"}


def _code(r) -> str:
    return r.json()["error"]["code"] if r.status_code != 200 else DASH


# -- A codex ride across an outage: description | event | statuses? | ledger_before_flush? | ledger_after_flush? | requests? | exchanges?
RIDE_ROWS = [
    # Request 1 (store up) refreshes the 1-s credential once and lands directly; request 2 streams, the outage begins
    # after its first byte, its row is buffered at its end; request 3 rides during the outage on the cached rotation
    # (1997 s left > the 30 s margin — no refresh, no store). After the store returns: request 1 only; the flush writes
    # 2 and 3 in order; counter 1 + 2 = 3; the one exchange is request 1's.
    pytest.param("refused", "200, 200, 200", "1", "1, 2, 3", 3, 1,
                 id="a codex stream open when the database refuses connections completes, and its rows land after it returns"),
    pytest.param("stopped", "200, 200, 200", "1", "1, 2, 3", 3, 1,
                 id="a codex stream open when the server stops completes, and its rows land after it starts again"),
]


@pytest.mark.parametrize(("event", "expected_statuses", "expected_ledger_before_flush", "expected_ledger_after_flush",
                          "expected_requests", "expected_exchanges"), RIDE_ROWS)
async def test_a_codex_ride_across_an_outage(codex_pgw, clock, event, expected_statuses, expected_ledger_before_flush,  # noqa: F811
                                             expected_ledger_after_flush, expected_requests, expected_exchanges):
    world("policy-codex", "upstream-ok", note="on a Postgres store, the OAuth record on the same database")
    pg = codex_pgw
    t0 = clock()
    doc = await admitted(pg.app, pg.gw, clock)
    sid = doc["session"]["id"]
    statuses = []
    with when(f"the ride on {ROUTE}: request 1 (store up), request 2 — the store {event} after its first byte —, request 3 "
              "during the outage; then the store returns and the flush runs"):
        with quiet():  # the exchanges fold into the one summary below (ATTACH_BULK)
            clock.advance(1)
            statuses.append((await pg.gw.post(ROUTE, json=body(), headers=_auth(doc))).status_code)
            pg.transport.on_first_byte = lambda: pg.begin(event)
            try:
                clock.advance(1)
                r2 = await pg.gw.post(ROUTE, json=body(), headers=_auth(doc))
                statuses.append(r2.status_code)
                clock.advance(1)
                statuses.append((await pg.gw.post(ROUTE, json=body(), headers=_auth(doc))).status_code)
            finally:
                pg.end(event)
            reader = _reader(pg.uri)
            before = [round(r["ts"] - t0) for r in reader.requests_for(sid)]
            pg.app.state.ride.flush()
            after = [round(r["ts"] - t0) for r in reader.requests_for(sid)]
            row = reader.get_session(sid)
            reader.close()
        attach_json("the ride", {"statuses": statuses, "ledger_before_flush": before, "ledger_after_flush": after,
                                 "requests": row.requests, "exchanges": pg.exchange.calls, "stream_body_tail": r2.text[-120:]})
    got = {"statuses": ", ".join(map(str, statuses)), "ledger_before_flush": ", ".join(map(str, before)) or "none",
           "ledger_after_flush": ", ".join(map(str, after)) or "none", "requests": row.requests, "exchanges": pg.exchange.calls}
    want = {"statuses": expected_statuses, "ledger_before_flush": expected_ledger_before_flush,
            "ledger_after_flush": expected_ledger_after_flush, "requests": expected_requests, "exchanges": expected_exchanges}
    with then(f"statuses {expected_statuses}; ledger {expected_ledger_before_flush} before the flush, {expected_ledger_after_flush} "
              f"after; requests {expected_requests}; exchanges {expected_exchanges}",
              **{f"expected_{k}": {"expected": want[k], "actual": got[k]} for k in want}):
        assert got == want, r2.text


POD_AUTH = {"authorization": "Bearer DUMMY-SECRET-pod"}


async def _admitted_bound(pg, clock) -> dict:
    """A codex session bound to a pod that pulled its env once; `session.token` = the pulled token."""
    pg.app.state.sessions.reviewer = StaticTokenReviews({"DUMMY-SECRET-pod": Review(
        True, "system:serviceaccount:platform-agents:agentstack-worker", ("agent-gateway",),
        {POD_NAME_EXTRA: ("dummy-pod",), POD_UID_EXTRA: ("dummy-uid",)})})
    pg.app.state.codex.headroom.observe(fresh_report(clock))
    with quiet():
        r = await pg.gw.post("/sessions", json={"stack": "platform", "role": "prober", "harness": "codex", "task": "dummy", "bind": {
            "namespace": "platform-agents", "serviceaccount": "agentstack-worker", "pod": "dummy-pod"}})
        sid = r.json()["session"]["id"]
        pulled = await pg.gw.post(f"/sessions/{sid}/env", headers=POD_AUTH)
    return {"session": {"id": sid, "token": pulled.json()["env"]["OPENAI_API_KEY"]}}


# -- Who rides the codex rail during an outage: description | session | credential_left_s | status? | code? | retry_after? | upstream_calls?
WHO_ROWS = [
    # the cached rotation has 1990 s left, beyond the 30 s margin: it rides without the store
    pytest.param("served here", "1990", 200, DASH, DASH, 1, id="a codex session this pod served rides on the cached credential"),
    # 31 s left > 30 s margin: acquire's own test still returns the token
    pytest.param("served here", "31", 200, DASH, DASH, 1, id="a credential just beyond the refresh margin still rides"),
    # 30 s left is NOT more than the 30 s margin: a refresh is due, it needs the fence (the store) — GW-CODEX-OAUTH's store
    # class: 503 credential-store-unavailable, retry-after = policy-codex's defer_retry_s (60), no upstream call ⚖
    pytest.param("served here", "30", 503, "credential-store-unavailable", "60", 0,
                 id="a refresh due during the outage answers the credential store's 503 ⚖"),
    # the session cache has no row for the token: GW-STORE-OUTAGE's 503 store-unavailable, retry-after 5 (the flush loop's interval)
    pytest.param("admitted, never served here", DASH, 503, "store-unavailable", "5", 0,
                 id="a codex session this pod never served answers 503 store-unavailable"),
    # the re-read replaced the token through this pod, which dropped the old one's row from its cache: no row, the same 503
    pytest.param("served here, then its token re-read here", "1990", 503, "store-unavailable", "5", 0,
                 id="a token replaced through this pod rides no more"),
]


@pytest.mark.parametrize(("session", "credential_left_s", "expected_status", "expected_code", "expected_retry_after",
                          "expected_upstream_calls"), WHO_ROWS)
async def test_who_rides_the_codex_rail_during_an_outage(codex_pgw, clock, codex_upstream, session, credential_left_s,  # noqa: F811
                                                        expected_status, expected_code, expected_retry_after, expected_upstream_calls):
    world("policy-codex", "upstream-ok", note="on a Postgres store, the OAuth record on the same database")
    pg = codex_pgw
    t0 = clock()
    reread = session == "served here, then its token re-read here"
    doc = await (_admitted_bound(pg, clock) if reread else admitted(pg.app, pg.gw, clock))
    with given(f"before the outage: {session}; the database refuses connections; credential_left_s = {credential_left_s} "
               "(seconds the cached credential has left)"):
        if session.startswith("served here"):
            with quiet():
                clock.advance(1)
                assert (await pg.gw.post(ROUTE, json=body(), headers=_auth(doc))).status_code == 200
            clock.advance(t0 + ROTATION_S - int(credential_left_s) - clock())
        if reread:
            with quiet():
                again = await pg.gw.post(f"/sessions/{doc['session']['id']}/env", headers=POD_AUTH)
            assert again.status_code == 200 and again.text != doc["session"]["token"]
        pg.begin("refused")
        calls = len(codex_upstream.calls)
        attach_json("arranged", {"session": doc["session"]["id"], "credential_left_s": credential_left_s,
                                 "exchanges": pg.exchange.calls})
    try:
        with when(f"POST {ROUTE} during the outage"):
            r = await pg.gw.post(ROUTE, json=body(), headers=_auth(doc))
    finally:
        pg.end("refused")
    got_retry = r.headers.get("retry-after", DASH) if r.status_code != 200 else DASH
    got_calls = len(codex_upstream.calls) - calls
    with then(f"status {expected_status}, code {expected_code}, retry-after {expected_retry_after}, upstream calls {expected_upstream_calls}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_code={"expected": expected_code, "actual": _code(r)},
              expected_retry_after={"expected": expected_retry_after, "actual": got_retry},
              expected_upstream_calls={"expected": expected_upstream_calls, "actual": got_calls}):
        assert (r.status_code, _code(r), got_retry, got_calls) == (expected_status, expected_code, expected_retry_after,
                                                                    expected_upstream_calls), r.text


# -- The codex turn state during an outage: description | sequence | status? | forwarded? | issued? -------------
TURN_ROWS = [
    # the store cannot check the replayed state: it is not forwarded, and the backend's state on the answer is not issued ⚖
    pytest.param("issue, outage, replay", 200, "no", "none", id="a replay during an outage rides without the turn state ⚖"),
    # nothing is checked — so nothing the caller sends crosses: a forged value is not forwarded either
    pytest.param("issue, outage, forged replay", 200, "no", "none", id="a forged state during an outage does not cross"),
    # the store still binds the turn to the state issued before the outage: the replay matches, is forwarded, and the
    # answer carries it again (the first value wins within the turn)
    pytest.param("issue, outage, replay, store returns, replay", 200, "yes", "the issued state",
                 id="after the outage the turn's state is checked and forwarded again"),
]


@pytest.mark.parametrize(("sequence", "expected_status", "expected_forwarded", "expected_issued"), TURN_ROWS)
async def test_the_codex_turn_state_during_an_outage(codex_pgw, clock, codex_upstream, sequence, expected_status,  # noqa: F811
                                                     expected_forwarded, expected_issued):
    world("policy-codex", "upstream-ok", note="on a Postgres store, the OAuth record on the same database")
    pg = codex_pgw
    doc = await admitted(pg.app, pg.gw, clock)
    turn = body(client_metadata={"turn_id": "dummy-turn"})
    codex_upstream.response_headers = {HEADER: STATE}  # the backend issues the state on every answer
    with given("turn 'dummy-turn' served while the store answers, the backend issuing a state; then the database refuses connections"):
        with quiet():
            clock.advance(1)
            first = await pg.gw.post(ROUTE, json=turn, headers=_auth(doc))
        assert first.headers.get(HEADER) == STATE, first.headers
        pg.begin("refused")
    replayed = "forged" if "forged" in sequence else STATE
    try:
        with when(f"{sequence}: the replay(s) carry {'a forged value' if replayed != STATE else 'the issued state'}"), quiet():
            clock.advance(1)
            r = await pg.gw.post(ROUTE, json=turn, headers={**_auth(doc), HEADER: replayed})
            if sequence.endswith("store returns, replay"):
                pg.end("refused")
                pg.app.state.ride.flush()
                clock.advance(1)
                r = await pg.gw.post(ROUTE, json=turn, headers={**_auth(doc), HEADER: STATE})
            seen = codex_upstream.calls[-1]["headers"].get(HEADER)
            attach_json("the last request", {"status": r.status_code, "backend_saw_header": seen is not None,
                                             "answer_state": r.headers.get(HEADER)})
    finally:
        if not sequence.endswith("store returns, replay"):
            pg.end("refused")
    got_forwarded = "yes" if seen is not None else "no"
    issued = r.headers.get(HEADER)
    got_issued = "the issued state" if issued == STATE else "none" if issued is None else f"<{len(issued)} bytes>"
    with then(f"status {expected_status}, forwarded {expected_forwarded}, issued {expected_issued}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_forwarded={"expected": expected_forwarded, "actual": got_forwarded},
              expected_issued={"expected": expected_issued, "actual": got_issued}):
        assert (r.status_code, got_forwarded, got_issued) == (expected_status, expected_forwarded, expected_issued), r.text

