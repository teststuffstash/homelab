"""GW-SESSIONS-ADMIT §An admission while the store does not answer and §A task key's shape (specs/endpoints/sessions.md):
header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id. World: policy-default on a Postgres
store (tests/_outage.py's `pgw` gateway: a fresh database on the throwaway server, its outage real —
the database refuses every new connection and its open ones are ended)."""

from __future__ import annotations

import json
import random
import string

import pytest

from ._outage import pgw  # noqa: F401 — the fixture
from .conftest import given, quiet, rule, then, when, world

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


NAMED = {"a NUL": "\0", "a lone surrogate": "\ud800", "a newline": "\n", "a line separator": "\u2028"}


# -- A task key's shape: description | task | status? | decision? | reason? | store_read? | flag_after? | next_admission? ----
def _task(cell: str) -> str:
    """`<n> letters` / `<n> four-byte characters`: fixed pseudo-random characters, which Postgres cannot compress."""
    if cell in NAMED:
        return "issue" + NAMED[cell] + "-1"
    n, _, kind = cell.partition(" ")
    rnd = random.Random(1)
    if kind == "letters":
        return "".join(rnd.choices(string.ascii_letters + string.digits, k=int(n)))
    return "".join(chr(rnd.randrange(0x20000, 0x2A000)) for _ in range(int(n)))  # CJK extension B: 4 bytes each in UTF-8


DISPATCHED = (200, "dispatch", DASH, "yes", "clear", "dispatch")
MALFORMED = (400, DASH, "malformed-body", "no", "clear", "dispatch")
SHAPE_ROWS = [  # the bound: 2048 bytes of UTF-8 (sessions.md); a Postgres btree index row holds 2704
    pytest.param("2000 letters", *DISPATCHED, id="a long task key dispatches"),
    pytest.param("2048 letters", *DISPATCHED, id="a task key at the byte bound dispatches ⚖"),
    pytest.param("2049 letters", *MALFORMED, id="a task key one byte over the bound is malformed, the store not read"),
    # 512 × 4 = 2048 bytes; 513 × 4 = 2052
    pytest.param("512 four-byte characters", *DISPATCHED, id="the bound counts bytes: 2048 of them in four-byte characters dispatch"),
    pytest.param("513 four-byte characters", *MALFORMED, id="the bound counts bytes: 2052 of them in four-byte characters are malformed"),
    pytest.param("3000 letters", *MALFORMED, id="a task key longer than an index row holds is malformed the same"),
    pytest.param("a NUL", *MALFORMED, id="a NUL character is malformed"),
    pytest.param("a lone surrogate", *MALFORMED, id="a lone surrogate is malformed"),
    pytest.param("a newline", *MALFORMED, id="a newline is malformed: a key is one line ⚖"),
    pytest.param("a line separator", *MALFORMED, id="a Unicode line separator is malformed the same"),
]


@pytest.mark.parametrize(("task", "expected_status", "expected_decision", "expected_reason", "expected_store_read",
                          "expected_flag_after", "expected_next_admission"), SHAPE_ROWS)
async def test_a_task_keys_shape(pgw, monkeypatch, task, expected_status, expected_decision, expected_reason, expected_store_read,  # noqa: F811
                                  expected_flag_after, expected_next_admission):
    world(note="on a Postgres store")
    store, calls = pgw.app.state.sessions.store, []
    real = store._x
    monkeypatch.setattr(store, "_x", lambda sql, params=(): (calls.append(sql), real(sql, params))[1])
    with given(f"task = {task}"):
        key = _task(task)
    with when("POST /sessions of a platform worker with that task, then one of an oracle worker"):
        r = await pgw.gw.post("/sessions", content=json.dumps({**WORKER, "task": key}),  # ASCII escapes: \ud800 as a caller sends it
                              headers={"content-type": "application/json"})
        read = "yes" if calls else "no"
        flag = "set" if pgw.app.state.ride.down else "clear"
        with quiet():
            nxt = (await pgw.gw.post("/sessions", json={**WORKER, "stack": "oracle"})).json()
    doc = r.json()
    got = {"status": r.status_code, "decision": doc.get("decision", DASH),
           "reason": doc["error"]["code"] if "error" in doc else doc.get("reason", DASH),
           "store_read": read, "flag_after": flag, "next_admission": nxt.get("decision")}
    want = {"status": expected_status, "decision": expected_decision, "reason": expected_reason, "store_read": expected_store_read,
            "flag_after": expected_flag_after, "next_admission": expected_next_admission}
    with then(f"status {expected_status}, decision {expected_decision}, reason {expected_reason}, store read {expected_store_read}, "
              f"flag {expected_flag_after}, the next stack's admission {expected_next_admission}",
              **{f"expected_{k}": {"expected": want[k], "actual": got[k]} for k in want}):
        assert got == want, {k: v for k, v in doc.items() if k != "env"}
