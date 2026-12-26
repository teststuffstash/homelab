"""GW-SESSIONS-ADMIT §A draining gateway admits nothing (specs/endpoints/sessions.md): one table, header ==
the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id. World: policy-default
(declared on the section, not per row). The drain is entered through the app's own Drain — the state
`DrainingServer.handle_exit(SIGTERM)` flips (tests/test_health_drain.py drives that path end to end)."""

from __future__ import annotations

import pytest

from .conftest import given, rule, then, when, world

pytestmark = rule("GW-SESSIONS-ADMIT")

DASH = "—"
BODIES = {
    "worker": {"stack": "platform", "role": "worker", "task": "homelab-4467-r1"},
    "not JSON": None,  # sent as raw bytes below
}
ROWS = [
    # serving: the walk runs as on every other row of the page — policy-default dispatches a worker.
    pytest.param("serving", "worker", 200, "dispatch", DASH, DASH, id="a serving gateway dispatches"),
    # draining: the defer, retry_after_s = policy-default's defer_retry_s (60, specs/worlds/policy-default.json).
    pytest.param("draining", "worker", 200, "defer", "draining", 60, id="a draining gateway defers every admission ⚖"),
    # the body check runs before the drain is read (sessions.md §GW-SESSIONS-ADMIT): 400 malformed-body.
    pytest.param("draining", "not JSON", 400, DASH, "malformed-body", DASH, id="a malformed body is refused while draining, never deferred ⚖"),
]


@pytest.mark.parametrize(("drain", "body", "expected_status", "expected_decision", "expected_reason", "expected_retry_after_s"), ROWS)
async def test_a_draining_gateway_admits_nothing(app, gw, drain, body, expected_status, expected_decision, expected_reason,
                                                 expected_retry_after_s):
    world()
    with given(f"drain {drain}" + (": the gateway received SIGTERM (its Drain is entered)" if drain == "draining" else ": no SIGTERM")):
        if drain == "draining":
            app.state.drain.begin()
    with when(f"POST /sessions, body {body}"):
        if BODIES[body] is None:
            r = await gw.post("/sessions", content=b"{not json", headers={"content-type": "application/json"})
        else:
            r = await gw.post("/sessions", json=BODIES[body])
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
