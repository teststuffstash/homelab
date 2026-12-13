"""GW-STORE — one store interface, two backends (specs/endpoints/health.md#gw-store). Three tables, one
question each; header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id.
World: policy-default (no gateway — each row drives `Store` instances directly). The Postgres leg runs on
the throwaway server tests/_pg.py starts from the gateway devbox; a run without it fails, never skips."""

from __future__ import annotations

import threading

import pytest

from agent_gateway.store import UNMINTED_PREFIX, Store, Usage

from . import _pg
from .conftest import given, rule, then, when, world

pytestmark = rule("GW-STORE")


def _db(store: str, tmp_path, name: str = "gateway") -> str:
    """The GATEWAY_DB value of a fresh store on the backend."""
    return str(tmp_path / f"{name}.db") if store == "sqlite" else _pg.fresh_db()


def _fields(**over) -> dict:
    base = dict(id="s1", token_hash="h1", stack="st", role="worker", task="t", rail="opencode", harness="opencode", model="m",
                created_at=1000.0, expires_at=2000.0)
    return {**base, **over}


# -- the operations: each drives one store instance and answers what it saw, compacted -------------------
def _a_sessions_life(s: Store) -> str:
    s.create_session(**_fields())
    s.create_session(**_fields(id="s2", token_hash=UNMINTED_PREFIX + "s2", harness="codex", bind_namespace="ns",
                               bind_serviceaccount="sa", bind_pod="pod-1"))
    active, counts = s.active_count("opencode", 1500.0), s.active_counts(1500.0)
    dups = s.active_duplicates("st", "t", 0, 1, None, None, 1500.0)  # caller and pod NULL: matched NULL-safely
    pulls = [s.deliver_env("s2", "h2", 1500.0), s.deliver_env("s2", "h2-again", 1501.0)]
    s.set_live_pod("s2", "ns", "pod-1", "uid-1")
    rotated = s.rotate_pulled_token("s2", "h2", "h3", 1500.0) and (s.get_by_token_hash("h3") or s).id == "s2"
    r1, r2 = s.release("s1", 1600.0), s.release("s1", 1650.0)
    live = [x.id for x in s.live_sessions(1700.0)]
    by_task = [x.id for x in s.sessions_by_task("t")]
    return " · ".join([
        f"active {active}" + ("" if counts == {"opencode": active} else f" (counts {counts})"),
        f"duplicates {','.join(dups) or 'none'}",
        "pull once" if pulls == [True, False] else f"pull {pulls}",
        "rotated" if rotated else "not rotated",
        f"released at {r1.released_at:g} " + ("once" if r2.released_at == r1.released_at else f"then {r2.released_at:g}"),
        f"live {','.join(live) or 'none'}",
        f"by task {','.join(by_task)}",
    ])


def _ledger(s: Store) -> None:
    s.create_session(**_fields())
    s.record_request("s1", 200, 10, Usage(tokens_in=5, tokens_cache_read=1, tokens_cache_write=2, tokens_out=3), ts=1100.0, provider="p1")
    s.record_request("s1", 200, 10, Usage(tokens_in=1, tokens_out=1), ts=1200.0, incomplete="timeout")
    s.record_request("s1", 429, 5, ts=1300.0)


def _the_request_ledger(s: Store) -> str:
    _ledger(s)
    row = s.get_session("s1")
    ledger = s.requests_for("s1")
    window = s.rail_usage_since("opencode", 1150.0)
    last = s.session_throttled("s1") and s.session_last_throttled("s1")
    ordered = [r["ts"] for r in ledger] == [1100.0, 1200.0, 1300.0]
    return " · ".join([
        f"requests {row.requests}" + ("" if len(ledger) == row.requests and ordered else f" (ledger {[r['ts'] for r in ledger]})"),
        f"tokens {row.tokens_in}/{row.tokens_out}/{row.tokens_cache_read}/{row.tokens_cache_write}",
        f"incomplete {row.requests_incomplete}",
        f"window {len(window)} row" + ("" if window == [(1200.0, "m", 1, 0, 0, 1)] else f" ({window})"),
        f"providers {','.join(sorted(s.session_providers('s1'))) or 'none'}",
        "last 429" if last else "last not 429",
    ])


def _outcomes_and_strikes(s: Store) -> str:
    _ledger(s)
    o = s.add_outcome("s1", "clean", None, None, None, 1400.0)
    found = s.outcome_by("s1", None) == o  # reporter NULL: matched NULL-safely
    latest = (s.latest_outcome("s1") or {}).get("class")
    wrote = [s.add_strike("st", "t", "opencode", "m", "", "failed", "cell", "consumer", "s1", 1350.0) for _ in range(2)]
    every = s.strikes_for("st", "t", counted_only=False)
    refuted = s.refute_strikes("st", "t", "opencode", "m", 1400.0, {"p1"})
    counted = s.strikes_for("st", "t")
    rides = s.cell_outcomes("opencode", "m")
    return " · ".join([
        f"outcome {o['id']} {latest}",
        "reporter-less found" if found else "reporter-less missing",
        "strike once" if wrote == [True, False] and len(every) == 1 else f"strike {wrote} ({len(every)} rows)",
        f"refuted {refuted}",
        f"counted {len(counted)}",
        "clean rides " + ", ".join(f"{p or '(model)'} {c}/{j}" for p, (c, j) in sorted(rides.items())),
    ])


def _cells_and_the_canary_meter(s: Store) -> str:
    entered = s.cells_sync([("m", "p1"), ("m", "p1"), ("m", "p2")], 1000.0)
    again = s.cells_sync([("m", "p1")], 1001.0)
    s.cell_set("m", "p1", "excluded", "failed", 1000.0, 1500.0)
    s.cell_throttle("m", "p2", 1700.0, 60.0, "rpm", 1000.0)
    counts = s.cells_count(1600.0)  # p1's exclusion is past its cooldown at 1600: it counts as a candidate
    p1 = (s.cell_get("m", "p1") or {}).get("state")
    states = s.cell_states("m")
    s.codex_cell_set("c1", "eligible", None, 1000.0, None)
    s.codex_cell_throttle("c1", 1700.0, 60.0, 1000.0)
    codex = (s.codex_cell_get("c1") or {}).get("state")
    s.create_session(**_fields(id="k1", token_hash="hk", rail="openrouter", canary_provider="p1"))
    s.record_request("k1", 200, 10, Usage(tokens_in=1, tokens_out=1), ts=1100.0, provider="p1")
    canaries, metered = s.canary_sessions_since(900.0), s.canary_usage_since(900.0)
    return " · ".join([
        f"entered {entered} then {again}",
        ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + " at 1600",
        f"p1 {p1}" + ("" if set(states) == {"p1", "p2"} and states["p2"]["retry_at"] == 1700.0 else f" (states {states})"),
        f"codex {codex}",
        f"canary {canaries} session, {len(metered)} metered row",
    ])


def _snapshots_meta_marks_wire(s: Store) -> str:
    s.snapshot_save("config", 1.0, {"a": 1})
    s.snapshot_save("config", 2.0, {"a": 2})
    snap = s.snapshot_load("config")
    s.meta_set("k", 1.0)
    s.meta_set("k", 2.0)
    meta = s.meta_get("k")
    s.mark_set("cooled", "opencode|m|", 1500.0)
    s.mark_set("cooled", "opencode|m|", 1600.0, stack="st")
    s.mark_set("latched", "opencode", None)
    s.mark_delete("latched", "opencode")
    marks = s.marks_load()
    s.wire_ok("src", "public", "https://vendor.test/x", 200, "application/json", b"{}", "sha", 1.0, True)
    s.wire_fail("src", "public", "https://vendor.test/x", "boom", 2.0)
    wire, every = s.wire_get("src") or {}, s.wire_all()
    return " · ".join([
        "snapshot replaced" if snap == (2.0, {"a": 2}) else f"snapshot {snap}",
        "meta replaced" if meta == 2.0 else f"meta {meta}",
        f"marks {len(marks)}" + ("" if [(m["key"], m["until"], m["stack"]) for m in marks] == [("opencode|m|", 1600.0, "st")] else f" ({marks})"),
        "wire body kept beside its error" if bytes(wire.get("body") or b"") == b"{}" and wire.get("last_error") == "boom" and len(every) == 1
        else f"wire {wire}",
    ])


def _captures(s: Store) -> str:
    for seq, ts in enumerate((100.0, 200.0, 300.0)):
        s.record_capture("s1", seq, "client-request", ts, f"r{seq}")
    kept, ordered = s.capture_count("s1"), s.captures("s1") == ["r0", "r1", "r2"]
    purged = s.purge_captures(250.0)
    return f"{kept} kept {'in order' if ordered else 'out of order'} · {purged} purged · {s.capture_count('s1')} left"


OPERATIONS = {
    "a session's life": _a_sessions_life,
    "the request ledger": _the_request_ledger,
    "outcomes and strikes": _outcomes_and_strikes,
    "cells and the canary meter": _cells_and_the_canary_meter,
    "snapshots, meta, marks, wire": _snapshots_meta_marks_wire,
    "captures": _captures,
}

LIFE = "active 2 · duplicates s1 · pull once · rotated · released at 1600 once · live s2 · by task s1,s2"
LEDGER = "requests 3 · tokens 6/4/1/2 · incomplete 1 · window 1 row · providers p1 · last 429"
OUTCOMES = "outcome 1 clean · reporter-less found · strike once · refuted 1 · counted 0 · clean rides (model) 1/1, p1 1/1"
CELLS = "entered 2 then 0 · candidate 2 at 1600 · p1 excluded · codex candidate · canary 1 session, 1 metered row"
UPSERTS = "snapshot replaced · meta replaced · marks 1 · wire body kept beside its error"
CAPTURES = "3 kept in order · 2 purged · 1 left"
CONTRACT_ROWS = [
    pytest.param("sqlite", "a session's life", LIFE, id="a session's life on SQLite"),
    pytest.param("postgres", "a session's life", LIFE, id="a session's life on Postgres"),
    pytest.param("sqlite", "the request ledger", LEDGER, id="the request ledger on SQLite"),
    pytest.param("postgres", "the request ledger", LEDGER, id="the request ledger on Postgres"),
    pytest.param("sqlite", "outcomes and strikes", OUTCOMES, id="outcomes and strikes on SQLite"),
    pytest.param("postgres", "outcomes and strikes", OUTCOMES, id="outcomes and strikes on Postgres"),
    pytest.param("sqlite", "cells and the canary meter", CELLS, id="cells and the canary meter on SQLite"),
    pytest.param("postgres", "cells and the canary meter", CELLS, id="cells and the canary meter on Postgres"),
    pytest.param("sqlite", "snapshots, meta, marks, wire", UPSERTS, id="snapshots, meta, marks, wire on SQLite"),
    pytest.param("postgres", "snapshots, meta, marks, wire", UPSERTS, id="snapshots, meta, marks, wire on Postgres"),
    pytest.param("sqlite", "captures", CAPTURES, id="captures on SQLite"),
    pytest.param("postgres", "captures", CAPTURES, id="captures on Postgres"),
]


@pytest.mark.parametrize(("store", "operation", "expected_answer"), CONTRACT_ROWS)
def test_the_store_answers_the_same_on_both_backends(tmp_path, store, operation, expected_answer):
    world()
    with given(f"store {store}: a fresh store on the backend"):
        s = Store(_db(store, tmp_path))
        assert s.mode == ("postgres" if store == "postgres" else "pvc"), s.mode
    try:
        with when(f"the store is driven through: {operation}"):
            answer = OPERATIONS[operation](s)
    finally:
        s.close()
    with then(f"answer = {expected_answer}", expected_answer={"expected": expected_answer, "actual": answer}):
        assert answer == expected_answer


# -- One cap across processes -------------------------------------------------------------------------
ROUNDS = 20
CAP_ROWS = [
    pytest.param("sqlite", 2, 6, "2 in every round", id="two processes never both take the last slot on SQLite"),
    pytest.param("postgres", 2, 6, "2 in every round", id="two processes never both take the last slot on Postgres ⚖"),
]


@pytest.mark.parametrize(("store", "cap", "contenders", "expected_admitted"), CAP_ROWS)
def test_one_cap_across_processes(tmp_path, store, cap, contenders, expected_admitted):
    world()
    db = _db(store, tmp_path)
    with given(f"store {store}, cap {cap}, contenders {contenders}: {contenders} Store instances on one store — one connection each"):
        stores = [Store(db) for _ in range(contenders)]
    admitted: list[int] = []
    try:
        with when(f"{ROUNDS} rounds: the sessions table emptied, then all {contenders} ask for one opencode session at the same instant"):
            for rnd in range(ROUNDS):
                stores[0]._x("DELETE FROM sessions")
                barrier = threading.Barrier(contenders)
                got: list[bool] = []

                def ask(i: int, rnd: int = rnd, barrier: threading.Barrier = barrier, got: list[bool] = got) -> None:
                    barrier.wait()
                    row = stores[i].create_session_capped(cap, 1500.0, **_fields(id=f"r{rnd}-{i}", token_hash=f"h{rnd}-{i}"))
                    got.append(row is not None)

                threads = [threading.Thread(target=ask, args=(i,)) for i in range(contenders)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                admitted.append(sum(got))
    finally:
        for s in stores:
            s.close()
    answer = f"{cap} in every round" if admitted == [cap] * ROUNDS else f"per round {admitted}"
    with then(f"admitted = {expected_admitted}", expected_admitted={"expected": expected_admitted, "actual": answer}):
        assert answer == expected_admitted


# -- A lost connection --------------------------------------------------------------------------------
LOST_ROWS = [
    pytest.param("postgres", "the server ends the connection", "false", "true", id="the call in flight fails, the next one reconnects ⚖"),
]


@pytest.mark.parametrize(("store", "event", "expected_first_call", "expected_next_call"), LOST_ROWS)
def test_a_lost_connection(store, event, expected_first_call, expected_next_call):
    world()
    assert store == "postgres" and event == "the server ends the connection"  # the one event this table drives
    db = _pg.fresh_db()
    with given(f"store {store}: a Postgres store that answered once"):
        s = Store(db)
        assert s.ping()
    try:
        with when(f"event {event}: the server ends the store's connection, then two store calls (ping)"):
            ended = _pg.terminate_backends(db)
            first, nxt = s.ping(), s.ping()
    finally:
        s.close()
    with then(f"first_call = {expected_first_call}, next_call = {expected_next_call} ({ended} backend ended)",
              expected_first_call={"expected": expected_first_call, "actual": str(first).lower()},
              expected_next_call={"expected": expected_next_call, "actual": str(nxt).lower()}):
        assert ended >= 1
        assert (str(first).lower(), str(nxt).lower()) == (expected_first_call, expected_next_call)
