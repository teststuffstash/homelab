"""GW-STORE-OUTAGE — the control plane's store readers during an outage (specs/endpoints/anthropic-messages.md
§The control plane during an outage). One table; header == the parametrize argnames (`name?` ⇄ `expected_name`),
description == the row id. World: policy-default on a Postgres store (tests/_outage.py `pgw`), the outage `refused`
(the database refuses every new connection, its open ones ended); the flush is `RideCache.flush`, called by the row.
"""

from __future__ import annotations

import pytest

from ._outage import pgw  # noqa: F401 — the fixture
from .conftest import attach_json, bearer, given, quiet, rule, then, when, world
from .conftest import open_session as admit
from .test_store_outage import OPENAI, SESSION, body

pytestmark = rule("GW-STORE-OUTAGE")

DASH = "—"
OUTCOME = {"class": "clean", "evidence": "dummy"}


async def _call(gw, route: str, sid: str, task: str):
    method, path = route.split(" ", 1)
    path = path.replace("{id}", sid).replace("<task>", task)
    if method == "GET":
        return await gw.get(path)
    if method == "DELETE":
        return await gw.delete(path)
    return await gw.post(path, json=OUTCOME if path.endswith("/outcome") else None)


# -- The control plane during an outage: description | route | store | status? | code? | retry_after? | ride_after? ------
ROWS = [
    # every route below needs its session row (or the task's rows) from the store: 503 store-unavailable, retry-after 5
    # (the flush loop's interval, as on the data plane) ⚖; the session served here then still rides from the cache (200)
    pytest.param("GET /sessions/{id}", "refusing", 503, "store-unavailable", "5", 200,
                 id="a session lookup during an outage answers 503 store-unavailable ⚖"),
    pytest.param("GET /sessions?task=<task>", "refusing", 503, "store-unavailable", "5", 200,
                 id="a task's session list during an outage answers 503 store-unavailable"),
    pytest.param("POST /sessions/{id}/env", "refusing", 503, "store-unavailable", "5", 200,
                 id="an env pull during an outage answers 503 store-unavailable"),
    pytest.param("POST /sessions/{id}/outcome", "refusing", 503, "store-unavailable", "5", 200,
                 id="an outcome report during an outage answers 503 store-unavailable"),
    # ⚖ a release is not buffered: 503, and nothing was released — the session rides on (200), the caller retries
    pytest.param("DELETE /sessions/{id}", "refusing", 503, "store-unavailable", "5", 200,
                 id="a release during an outage answers 503 and releases nothing ⚖"),
    # the store answers again and the flush ran: the lookup answers the row again
    pytest.param("GET /sessions/{id}", "answering again", 200, DASH, DASH, 200,
                 id="once the store answers again and the flush ran, a lookup answers"),
    # the release lands: the session's next data-plane request is 401 session-released
    pytest.param("DELETE /sessions/{id}", "answering again", 200, DASH, DASH, 401,
                 id="once the store answers again and the flush ran, a release releases"),
]


@pytest.mark.parametrize(("route", "store", "expected_status", "expected_code", "expected_retry_after", "expected_ride_after"), ROWS)
async def test_the_control_plane_during_an_outage(pgw, clock, route, store, expected_status, expected_code,  # noqa: F811
                                                  expected_retry_after, expected_ride_after):
    world(upstream="upstream-ok", note="on a Postgres store")
    task = "outage-control"
    with given(f"a goose worker session on rail openrouter, served once while the store answers; then the store {store}"):
        with quiet():
            doc = await admit(pgw.gw, task=task, **SESSION[OPENAI])
            assert (await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=bearer(doc))).status_code == 200
        sid = doc["session"]["id"]
        attach_json("the session", {"id": sid, "task": task})
        pgw.begin("refused")
        if store == "answering again":
            with quiet():
                await pgw.gw.get(f"/sessions/{sid}")  # finds the store gone: the outage flag is set
            pgw.end("refused")
            pgw.app.state.ride.flush()
    try:
        with when(f"{route}, then one POST {OPENAI} of the session"):
            r = await _call(pgw.gw, route, sid, task)
            with quiet():
                clock.advance(1)
                ride = await pgw.gw.post(OPENAI, json=body(OPENAI, False), headers=bearer(doc))
    finally:
        if store == "refusing":
            pgw.end("refused")
    got_code = r.json()["error"]["code"] if r.status_code != 200 else DASH
    got_retry = r.headers.get("retry-after", DASH) if r.status_code != 200 else DASH
    with then(f"status {expected_status}, code {expected_code}, retry-after {expected_retry_after}; the ride after: {expected_ride_after}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_code={"expected": expected_code, "actual": got_code},
              expected_retry_after={"expected": expected_retry_after, "actual": got_retry},
              expected_ride_after={"expected": expected_ride_after, "actual": ride.status_code}):
        assert (r.status_code, got_code, got_retry, ride.status_code) == (expected_status, expected_code, expected_retry_after,
                                                                          expected_ride_after), r.text

