"""GW-SESSIONS-ADMIT §An admission while the store does not answer (specs/endpoints/sessions.md): one table, header ==
the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id. World: policy-default on a Postgres
store (tests/_outage.py's `pgw` gateway: a fresh database on the throwaway server, its outage real —
the database refuses every new connection and its open ones are ended)."""

from __future__ import annotations

import pytest

from ._outage import pgw  # noqa: F401 — the fixture
from .conftest import given, rule, then, when, world

pytestmark = rule("GW-SESSIONS-ADMIT")

DASH = "—"
WORKER = {"stack": "platform", "role": "worker", "task": "homelab-4473-r1"}
ROWS = [
    pytest.param("answering", "worker", 200, "dispatch", DASH, DASH, id="a store that answers dispatches"),
    # the walk finds the store gone: the defer, retry_after_s = policy-default's defer_retry_s (60, specs/worlds/policy-default.json)
    pytest.param("refusing", "worker", 200, "defer", "store-unavailable", 60,
                 id="an admission while the store does not answer defers store-unavailable ⚖"),
    # the outage flag is already set by the first ask: no walk runs, the same defer
    pytest.param("refusing, a second ask", "worker", 200, "defer", "store-unavailable", 60,
                 id="a second admission in the same outage defers the same"),
    # the body check runs before the store is read: 400 malformed-body
    pytest.param("refusing", "not JSON", 400, DASH, "malformed-body", DASH, id="a malformed body is refused during an outage, never deferred"),
    # the database answers again and the flush has run: the walk runs again
    pytest.param("answering again", "worker", 200, "dispatch", DASH, DASH, id="once the store answers again and the flush ran, admissions dispatch"),
]


@pytest.mark.parametrize(("store", "body", "expected_status", "expected_decision", "expected_reason", "expected_retry_after_s"), ROWS)
async def test_an_admission_while_the_store_does_not_answer(pgw, store, body, expected_status, expected_decision, expected_reason,  # noqa: F811
                                                           expected_retry_after_s):
    world(note="on a Postgres store")
    with given(f"the store {store}"):
        if store != "answering":
            pgw.begin("refused")
        if store == "refusing, a second ask":
            await pgw.gw.post("/sessions", json=WORKER)  # the first ask sets the outage flag
        if store == "answering again":
            await pgw.gw.post("/sessions", json=WORKER)  # sets the outage flag
            pgw.end("refused")
            pgw.app.state.ride.flush()
    try:
        with when(f"POST /sessions, body {body}"):
            if body == "not JSON":
                r = await pgw.gw.post("/sessions", content=b"{not json", headers={"content-type": "application/json"})
            else:
                r = await pgw.gw.post("/sessions", json=WORKER)
    finally:
        if store.startswith("refusing"):
            pgw.end("refused")
    doc = r.json()
    got_decision = doc.get("decision", DASH)
    got_reason = doc["error"]["code"] if "error" in doc else doc.get("reason", DASH)
    got_retry = doc.get("retry_after_s", DASH)
    with then(f"status = {expected_status}, decision = {expected_decision}, reason = {expected_reason}, retry_after_s = {expected_retry_after_s}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_decision={"expected": expected_decision, "actual": got_decision},
              expected_reason={"expected": expected_reason, "actual": got_reason},
              expected_retry_after_s={"expected": expected_retry_after_s, "actual": got_retry}):
        assert (r.status_code, got_decision, got_reason, got_retry) == (expected_status, expected_decision, expected_reason,
                                                                         expected_retry_after_s), doc
