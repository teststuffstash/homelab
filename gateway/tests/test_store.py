"""GW-STORE — one store interface, two backends (specs/endpoints/health.md#gw-store). Twelve tables (seven
contract tables, one per operation; an unknown column; the cap; the lost connection; the store connection's
keepalives, server side and client side), one question each; header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id.
World: policy-default (no gateway — each row drives `Store` instances directly). `sqlite` = a fresh file under
a temp dir; `postgres` = a fresh database on the throwaway server tests/_pg.py starts from the gateway devbox's
`postgresql` package (`initdb` + `pg_ctl` on a unix socket, dropped at the end of the run) — a run without the
binaries fails, never skips."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading

import psycopg
import pytest

from agent_gateway.store import UNMINTED_PREFIX, Store, Usage

from . import _pg
from ._rows import DASH, expect
from .conftest import given, rule, then, when, world


def spec_row(test):
    """The GW-STORE label, per test: only a case that proves a spec row carries it (the join ratchet counts
    any other labelled case as unspecified)."""
    for mark in rule("GW-STORE"):
        test = mark(test)
    return test


def _db(store: str, tmp_path, name: str = "gateway") -> str:
    """The GATEWAY_DB value of a fresh store on the backend."""
    return str(tmp_path / f"{name}.db") if store == "sqlite" else _pg.fresh_db()


def _fields(**over) -> dict:
    base = dict(id="s1", token_hash="h1", stack="st", role="worker", task="t", rail="opencode", harness="opencode", model="m",
                created_at=1000.0, expires_at=2000.0)
    return {**base, **over}


# -- the contract: one table per operation; each operation reads one store and returns one value per column ----
def _a_sessions_life(s: Store) -> dict:
    s.create_session(**_fields())
    s.create_session(**_fields(id="s2", token_hash=UNMINTED_PREFIX + "s2", harness="codex", bind_namespace="ns",
                               bind_serviceaccount="sa", bind_pod="pod-1"))
    active, counts = s.active_count("opencode", 1500.0), s.active_counts(1500.0)
    dups = s.active_duplicates("st", "t", 0, 1, None, None, 1500.0)  # caller and pod NULL: matched NULL-safely
    pulls = [s.deliver_env("s2", "h2", 1500.0), s.deliver_env("s2", "h2-again", 1501.0)]
    s.set_live_pod("s2", "ns", "pod-1", "uid-1")
    rotated = s.rotate_pulled_token("s2", "h2", "h3", 1500.0) and (s.get_by_token_hash("h3") or s).id == "s2"
    s.release("s1", 1600.0)
    released = s.release("s1", 1650.0).released_at
    return {
        "expected_active_at_1500": str(active) if counts == {"opencode": active} else f"{active} (all rails: {counts})",
        "expected_duplicates": ", ".join(dups) or "none",
        "expected_pulls": ", ".join(str(p).lower() for p in pulls),
        "expected_rotated": str(bool(rotated)).lower(),
        "expected_released_at": f"{released:g}",
        "expected_live_at_1700": ", ".join(x.id for x in s.live_sessions(1700.0)) or "none",
        "expected_by_task": ", ".join(x.id for x in s.sessions_by_task("t")),
    }


def _ledger(s: Store) -> None:
    s.create_session(**_fields())
    s.record_request("s1", 200, 10, Usage(tokens_in=5, tokens_cache_read=1, tokens_cache_write=2, tokens_out=3), ts=1100.0, provider="p1")
    s.record_request("s1", 200, 10, Usage(tokens_in=1, tokens_out=1), ts=1200.0, incomplete="timeout")
    s.record_request("s1", 429, 5, ts=1300.0)


def _the_request_ledger(s: Store) -> dict:
    _ledger(s)
    row = s.get_session("s1")
    ts = [r["ts"] for r in s.requests_for("s1")]
    return {
        "expected_requests": str(row.requests) if ts == [1100.0, 1200.0, 1300.0] and len(ts) == row.requests else f"{row.requests} (ledger {ts})",
        "expected_tokens": f"{row.tokens_in}/{row.tokens_out}/{row.tokens_cache_read}/{row.tokens_cache_write}",
        "expected_incomplete": str(row.requests_incomplete),
        "expected_window_from_1150": "; ".join(f"{t:g} {m} {i}/{cr}/{cw}/{o}" for t, m, i, cr, cw, o in s.rail_usage_since("opencode", 1150.0)) or "none",
        "expected_providers": ", ".join(sorted(s.session_providers("s1"))) or "none",
        "expected_last_429": str(s.session_throttled("s1") and s.session_last_throttled("s1")).lower(),
    }


def _outcomes_and_strikes(s: Store) -> dict:
    _ledger(s)
    o = s.add_outcome("s1", "clean", None, None, None, 1400.0)
    found = s.outcome_by("s1", None) == o and (s.latest_outcome("s1") or {}).get("id") == o["id"]
    wrote = [s.add_strike("st", "t", "opencode", "m", "", "failed", "cell", "consumer", "s1", 1350.0) for _ in range(2)]
    rows = len(s.strikes_for("st", "t", counted_only=False))
    refuted = s.refute_strikes("st", "t", "opencode", "m", 1400.0, {"p1"})
    rides = s.cell_outcomes("opencode", "m")
    return {
        "expected_outcome": f"{o['id']} {o['class']}",
        "expected_reporter_less": "found" if found else "missing",
        "expected_strike_writes": ", ".join(str(w).lower() for w in wrote) + ("" if rows == 1 else f" ({rows} rows)"),
        "expected_refuted": str(refuted),
        "expected_counted_after": str(len(s.strikes_for("st", "t"))),
        "expected_clean_rides": ", ".join(f"{p or '(model)'} {c}/{j}" for p, (c, j) in sorted(rides.items())),
    }


def _cells_and_the_canary_meter(s: Store) -> dict:
    entered = s.cells_sync([("m", "p1"), ("m", "p1"), ("m", "p2")], 1000.0)
    again = s.cells_sync([("m", "p1")], 1001.0)
    s.cell_set("m", "p1", "excluded", "failed", 1000.0, 1500.0)
    s.cell_throttle("m", "p2", 1700.0, 60.0, "rpm", 1000.0)
    states = s.cell_states("m")
    s.codex_cell_set("c1", "eligible", None, 1000.0, None)
    s.codex_cell_throttle("c1", 1700.0, 60.0, 1000.0)
    s.create_session(**_fields(id="k1", token_hash="hk", rail="openrouter", canary_provider="p1"))
    s.record_request("k1", 200, 10, Usage(tokens_in=1, tokens_out=1), ts=1100.0, provider="p1")
    p1 = (s.cell_get("m", "p1") or {}).get("state")
    return {
        "expected_entered": str(entered),
        "expected_entered_again": str(again),
        "expected_count_at_1600": ", ".join(f"{k} {v}" for k, v in sorted(s.cells_count(1600.0).items())),
        "expected_p1_state": p1 if set(states) == {"p1", "p2"} and states["p2"]["retry_at"] == 1700.0 else f"{p1} (cells {states})",
        "expected_codex_state": str((s.codex_cell_get("c1") or {}).get("state")),
        "expected_canary": f"{s.canary_sessions_since(900.0)} session, {len(s.canary_usage_since(900.0))} request",
    }


def _upserts(s: Store) -> dict:
    s.snapshot_save("config", 1.0, {"a": 1})
    s.snapshot_save("config", 2.0, {"a": 2})
    snap = s.snapshot_load("config")
    s.meta_set("k", 1.0)
    s.meta_set("k", 2.0)
    s.mark_set("cooled", "opencode/m", 1500.0)
    s.mark_set("cooled", "opencode/m", 1600.0, stack="st")
    s.mark_set("latched", "opencode", None)
    s.mark_delete("latched", "opencode")
    s.wire_ok("src", "public", "https://vendor.test/x", 200, "application/json", b"{}", "sha", 1.0, True)
    s.wire_fail("src", "public", "https://vendor.test/x", "boom", 2.0)
    wire, every = s.wire_get("src") or {}, s.wire_all()
    return {
        "expected_snapshot": f"{snap[0]:g} {json.dumps(snap[1])}" if snap else "none",
        "expected_meta": f"{s.meta_get('k'):g}",
        "expected_marks": "; ".join(f"{m['kind']} {m['key']} {m['until']:g} {m['stack']}" for m in s.marks_load()),
        "expected_wire": f"{bytes(wire.get('body') or b'').decode()} · {wire.get('last_error')}" + ("" if len(every) == 1 else f" ({len(every)} records)"),
    }


def _captures(s: Store) -> dict:
    for seq, ts in enumerate((100.0, 200.0, 300.0)):
        s.record_capture("s1", seq, "client-request", ts, f"r{seq}")
    kept, order = s.capture_count("s1"), s.captures("s1")
    purged = s.purge_captures(250.0)
    return {"expected_kept": str(kept), "expected_order": ", ".join(order), "expected_purged": str(purged),
            "expected_left": str(s.capture_count("s1"))}


def _shared_state(s: Store) -> dict:
    s.mark_set("cooled", "r:m:p1", 1500.0)
    s.mark_set("cooled", "r:m:p2", 1600.0)
    s.mark_set("cooled", "r:mx:p1", 1700.0)
    prefixed = [m["key"] for m in s.marks_prefixed("cooled", "r:m:")]
    cleared = s.marks_clear([("cooled", "r:m:p1"), ("latched", "r")])
    s.readings_set("anthropic", {"5h": (0.5, 2000.0)}, 100.0)
    s.readings_set("anthropic", {"5h": (0.9, 2100.0)}, 90.0)  # seen earlier: an older reading
    reading = s.readings_get("anthropic")
    writes = [s.headroom_save("codex", at, "poll", False, [[0.2, 1000.0, 300]]) for at in (10.0, 10.0, 5.0, 20.0)]
    turn = [s.turn_state_begin("s1", "a", "t1", 2), s.turn_state_install("s1", "a", "t1", "v1"),
            s.turn_state_install("s1", "a", "t1", "v2"), s.turn_state_begin("s1", "a", "t1", 2)]
    s.turn_state_begin("s2", "a", "t1", 2)
    s.turn_state_begin("s3", "a", "t1", 2)
    left = s.turn_state_count()
    return {
        "expected_prefixed": ", ".join(prefixed) or "none",
        "expected_cleared": "; ".join(f"{m['kind']} {m['key']} {m['until']:g}" for m in cleared) or "none",
        "expected_reading": "; ".join(f"{w} {u:g} {r:g} {at:g}" for w, (u, r, at) in reading.items()) or "none",
        "expected_headroom_writes": ", ".join(str(w).lower() for w in writes) + f" · stored {(s.headroom_load('codex') or {}).get('observed_at', 0):g}",
        "expected_turn_state": ", ".join("none" if v is None else v for v in turn),
        "expected_evicted": f"{left}, {s.turn_state_begin('s1', 'a', 't1', 2) or 'none'}",
    }


def _contract(tmp_path, store: str, operation: str, read, expected: dict) -> None:
    """One contract row: a fresh store on the backend, one operation, every column compared."""
    world()
    with given(f"store {store}: a fresh, empty store on the backend"):
        s = Store(_db(store, tmp_path))
        assert s.mode == ("postgres" if store == "postgres" else "pvc"), s.mode
    try:
        with when(f"the store is driven through {operation}, clock fixed by the table"):
            got = read(s)
    finally:
        s.close()
    claim = ", ".join(f"{k.removeprefix('expected_')} = {v}" for k, v in expected.items())
    with then(claim, **{k: {"expected": v, "actual": got[k]} for k, v in expected.items()}):
        assert got == expected


LIFE = ("2", "s1", "true, false", "true", "1600", "s2", "s1, s2")


@spec_row
@pytest.mark.parametrize(("store", "expected_active_at_1500", "expected_duplicates", "expected_pulls", "expected_rotated",
                          "expected_released_at", "expected_live_at_1700", "expected_by_task"), [
    pytest.param("sqlite", *LIFE, id="a session's life on a file store"),
    pytest.param("postgres", *LIFE, id="the same life on a shared database reads the same"),
])
def test_a_sessions_life(tmp_path, store, expected_active_at_1500, expected_duplicates, expected_pulls, expected_rotated,
                         expected_released_at, expected_live_at_1700, expected_by_task):
    _contract(tmp_path, store, "a session's life", _a_sessions_life, {k: v for k, v in locals().items() if k.startswith("expected_")})


LEDGER = ("3", "6/4/1/2", "1", "1200 m 1/0/0/1", "p1", "true")


@spec_row
@pytest.mark.parametrize(("store", "expected_requests", "expected_tokens", "expected_incomplete", "expected_window_from_1150",
                          "expected_providers", "expected_last_429"), [
    pytest.param("sqlite", *LEDGER, id="the ledger on a file store"),
    pytest.param("postgres", *LEDGER, id="the same ledger on a shared database reads the same"),
])
def test_the_request_ledger(tmp_path, store, expected_requests, expected_tokens, expected_incomplete, expected_window_from_1150,
                            expected_providers, expected_last_429):
    _contract(tmp_path, store, "the request ledger", _the_request_ledger, {k: v for k, v in locals().items() if k.startswith("expected_")})


OUTCOMES = ("1 clean", "found", "true, false", "1", "0", "(model) 1/1, p1 1/1")


@spec_row
@pytest.mark.parametrize(("store", "expected_outcome", "expected_reporter_less", "expected_strike_writes", "expected_refuted",
                          "expected_counted_after", "expected_clean_rides"), [
    pytest.param("sqlite", *OUTCOMES, id="outcomes and strikes on a file store"),
    pytest.param("postgres", *OUTCOMES, id="the same outcomes on a shared database read the same"),
])
def test_outcomes_and_strikes(tmp_path, store, expected_outcome, expected_reporter_less, expected_strike_writes, expected_refuted,
                              expected_counted_after, expected_clean_rides):
    _contract(tmp_path, store, "outcomes and strikes", _outcomes_and_strikes, {k: v for k, v in locals().items() if k.startswith("expected_")})


CELLS = ("2", "0", "candidate 2", "excluded", "candidate", "1 session, 1 request")


@spec_row
@pytest.mark.parametrize(("store", "expected_entered", "expected_entered_again", "expected_count_at_1600", "expected_p1_state",
                          "expected_codex_state", "expected_canary"), [
    pytest.param("sqlite", *CELLS, id="cells and the canary meter on a file store"),
    pytest.param("postgres", *CELLS, id="the same cells on a shared database read the same"),
])
def test_cells_and_the_canary_meter(tmp_path, store, expected_entered, expected_entered_again, expected_count_at_1600, expected_p1_state,
                                    expected_codex_state, expected_canary):
    _contract(tmp_path, store, "cells and the canary meter", _cells_and_the_canary_meter,
              {k: v for k, v in locals().items() if k.startswith("expected_")})


UPSERTS = ('2 {"a": 2}', "2", "cooled opencode/m 1600 st", "{} · boom")


@spec_row
@pytest.mark.parametrize(("store", "expected_snapshot", "expected_meta", "expected_marks", "expected_wire"), [
    pytest.param("sqlite", *UPSERTS, id="upserts on a file store"),
    pytest.param("postgres", *UPSERTS, id="the same upserts on a shared database read the same"),
])
def test_upserts_replace_in_place(tmp_path, store, expected_snapshot, expected_meta, expected_marks, expected_wire):
    _contract(tmp_path, store, "upserts", _upserts, {k: v for k, v in locals().items() if k.startswith("expected_")})


CAPTURES = ("3", "r0, r1, r2", "2", "1")


@spec_row
@pytest.mark.parametrize(("store", "expected_kept", "expected_order", "expected_purged", "expected_left"), [
    pytest.param("sqlite", *CAPTURES, id="captures on a file store"),
    pytest.param("postgres", *CAPTURES, id="the same captures on a shared database read the same"),
])
def test_captures(tmp_path, store, expected_kept, expected_order, expected_purged, expected_left):
    _contract(tmp_path, store, "captures", _captures, {k: v for k, v in locals().items() if k.startswith("expected_")})


SHARED = ("r:m:p1, r:m:p2", "cooled r:m:p1 1500", "5h 0.5 2000 100", "true, false, false, true · stored 20", "none, v1, v1, v1", "2, none")


@spec_row
@pytest.mark.parametrize(("store", "expected_prefixed", "expected_cleared", "expected_reading", "expected_headroom_writes",
                          "expected_turn_state", "expected_evicted"), [
    pytest.param("sqlite", *SHARED, id="the shared-state operations on a file store"),
    pytest.param("postgres", *SHARED, id="the same shared-state operations on a shared database read the same"),
])
def test_the_shared_state_operations(tmp_path, store, expected_prefixed, expected_cleared, expected_reading, expected_headroom_writes,
                                     expected_turn_state, expected_evicted):
    _contract(tmp_path, store, "the shared-state operations", _shared_state, {k: v for k, v in locals().items() if k.startswith("expected_")})


# -- A column the release does not know ----------------------------------------------------------------
def _columns(test) -> list[str]:
    """The expected columns of an operation's own table: its test's `expected_*` argnames, in header order."""
    (mark,) = [m for m in test.pytestmark if m.name == "parametrize"]
    return list(mark.args[0][1:])


# operation -> (how the store is driven, what the operation's own table says — the same on both backends)
OPERATIONS = {name: (read, dict(zip(_columns(test), expected, strict=True))) for name, read, test, expected in [
    ("a session's life", _a_sessions_life, test_a_sessions_life, LIFE),
    ("the request ledger", _the_request_ledger, test_the_request_ledger, LEDGER),
    ("outcomes and strikes", _outcomes_and_strikes, test_outcomes_and_strikes, OUTCOMES),
    ("cells and the canary meter", _cells_and_the_canary_meter, test_cells_and_the_canary_meter, CELLS),
    ("upserts", _upserts, test_upserts_replace_in_place, UPSERTS),
]}


def _second_connection(store: str, db: str, statements: list[str]) -> None:
    """Run `statements` on a connection that is not the row's store."""
    if store == "sqlite":
        with contextlib.closing(sqlite3.connect(db, isolation_level=None)) as conn:
            for stmt in statements:
                conn.execute(stmt)
    else:
        with psycopg.connect(db, autocommit=True) as conn:
            for stmt in statements:
                conn.execute(stmt)


def _empty_every_table(store: str, db: str) -> None:
    """Every table emptied, row ids restarting; the store's connection and its statements stay as they are."""
    if store == "sqlite":
        with contextlib.closing(sqlite3.connect(db)) as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        _second_connection(store, db, [f"DELETE FROM {t}" for t in tables])  # sqlite_sequence is one of them
    else:
        with psycopg.connect(db) as conn:
            tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")]
        _second_connection(store, db, [f"TRUNCATE {', '.join(tables)} RESTART IDENTITY"])


UNKNOWN_COLUMN_ROWS = [
    pytest.param("sqlite", "sessions", "a session's life", "before the open", "as its table",
                 id="a rolled-back release reads its sessions from a file store ⚖"),
    pytest.param("postgres", "sessions", "a session's life", "before the open", "as its table",
                 id="a rolled-back release reads its sessions from a shared database ⚖"),
    pytest.param("sqlite", "sessions", "the request ledger", "before the open", "as its table",
                 id="a rolled-back release reads a session's ledger from a file store ⚖"),
    pytest.param("postgres", "sessions", "the request ledger", "before the open", "as its table",
                 id="a rolled-back release reads a session's ledger from a shared database ⚖"),
    pytest.param("sqlite", "sessions", "a session's life", "under the open store", "as its table",
                 id="a session column added under an open file store changes no read of a session's life"),
    pytest.param("postgres", "sessions", "a session's life", "under the open store", "as its table",
                 id="a session column added during a roll changes no read of a session's life ⚖"),
    pytest.param("sqlite", "sessions", "the request ledger", "under the open store", "as its table",
                 id="a session column added under an open file store changes no read of a session's ledger"),
    pytest.param("postgres", "sessions", "the request ledger", "under the open store", "as its table",
                 id="a session column added during a roll changes no read of a session's ledger"),
    pytest.param("sqlite", "requests", "the request ledger", "under the open store", "as its table",
                 id="a request column added under an open file store changes no read"),
    pytest.param("postgres", "requests", "the request ledger", "under the open store", "as its table",
                 id="a request column added during a roll changes no read"),
    pytest.param("sqlite", "outcomes", "outcomes and strikes", "under the open store", "as its table",
                 id="an outcome column added under an open file store changes no read"),
    pytest.param("postgres", "outcomes", "outcomes and strikes", "under the open store", "as its table",
                 id="an outcome column added during a roll changes no read"),
    pytest.param("sqlite", "strikes", "outcomes and strikes", "under the open store", "as its table",
                 id="a strike column added under an open file store changes no read"),
    pytest.param("postgres", "strikes", "outcomes and strikes", "under the open store", "as its table",
                 id="a strike column added during a roll changes no read"),
    pytest.param("sqlite", "provider_cells", "cells and the canary meter", "under the open store", "as its table",
                 id="an OpenRouter cell column added under an open file store changes no read"),
    pytest.param("postgres", "provider_cells", "cells and the canary meter", "under the open store", "as its table",
                 id="an OpenRouter cell column added during a roll changes no read"),
    pytest.param("sqlite", "codex_cells", "cells and the canary meter", "under the open store", "as its table",
                 id="a codex cell column added under an open file store changes no read"),
    pytest.param("postgres", "codex_cells", "cells and the canary meter", "under the open store", "as its table",
                 id="a codex cell column added during a roll changes no read"),
    pytest.param("sqlite", "wire_records", "upserts", "under the open store", "as its table",
                 id="a wire record column added under an open file store changes no read"),
    pytest.param("postgres", "wire_records", "upserts", "under the open store", "as its table",
                 id="a wire record column added during a roll changes no read"),
]


@spec_row
@pytest.mark.parametrize(("store", "table", "operation", "added", "expected_reads"), UNKNOWN_COLUMN_ROWS)
def test_a_column_the_release_does_not_know(tmp_path, store, table, operation, added, expected_reads):
    world()
    assert added in ("before the open", "under the open store")
    read, expected = OPERATIONS[operation]
    db = _db(store, tmp_path)
    add = [f"ALTER TABLE {table} ADD COLUMN zz_unknown TEXT"]
    with given(f"store {store}, table {table}, added {added}: a fresh store on the backend"):
        if added == "before the open":
            Store(db).close()
            _second_connection(store, db, add)
        s = Store(db)
        assert s.mode == ("postgres" if store == "postgres" else "pvc"), s.mode
    try:
        if added == "under the open store":
            threshold = s._be.conn.prepare_threshold if store == "postgres" else None
            runs = 1 if threshold is None else threshold + 1
            with given(f"{operation} run {runs} time(s), every table emptied after each, then a second connection adds the column"):
                for _ in range(runs):
                    assert read(s) == expected
                    _empty_every_table(store, db)
                _second_connection(store, db, add)
        with when(f"the store is driven through {operation}, clock fixed by the table"):
            got = read(s)
    finally:
        s.close()
    differs = {k.removeprefix("expected_"): got[k] for k, v in expected.items() if got[k] != v}
    reads = f"not as its table: {differs}" if differs else "as its table"
    with then(f"expected reads = {expected_reads}", expected_reads={"expected": expected_reads, "actual": reads},
              **{k: {"expected": v, "actual": got[k]} for k, v in expected.items()}):
        assert reads == expected_reads


# -- One cap across processes -------------------------------------------------------------------------
ROUNDS = 20
CAP_ROWS = [
    pytest.param("sqlite", 2, 6, "2 in every round", id="two processes never both take the last slot on SQLite"),
    pytest.param("postgres", 2, 6, "2 in every round", id="two processes never both take the last slot on Postgres ⚖"),
]


@spec_row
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


@spec_row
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


# -- The store connection's keepalives -----------------------------------------------------------------
SERVER_GUC_ROWS = [
    pytest.param("postgres", "tcp_keepalives_idle", "client", "10", "10", id="the store's backend keeps a 10 s keepalive idle in force"),
    pytest.param("postgres", "tcp_keepalives_interval", "client", "5", "5", id="the store's backend keeps a 5 s keepalive interval in force"),
    pytest.param("postgres", "tcp_keepalives_count", "client", "3", "3", id="the store's backend keeps 3 keepalive probes in force"),
    pytest.param("postgres", "tcp_user_timeout", "client", "30000", "30000", id="the store's backend keeps a 30 s user timeout in force"),
]


@spec_row
@pytest.mark.parametrize(("store", "setting", "expected_source", "expected_requested", "expected_shown"), SERVER_GUC_ROWS)
def test_the_store_connections_server_side_keepalives(store, setting, expected_source, expected_requested, expected_shown):
    world()
    assert store == "postgres"  # the one backend with a connection
    with given(f"store {store}: a Postgres store that answered once, opened over TCP (127.0.0.1)"):
        s = Store(_pg.fresh_db(tcp=True))
        assert s.ping()
    try:
        with when(f"on the store's connection: pg_settings for {setting}, then SHOW {setting}"):
            source, requested = s._x("SELECT source, reset_val FROM pg_settings WHERE name = ?", (setting,)).fetchone()
            (shown,) = s._x(f"SHOW {setting}").fetchone()
    finally:
        s.close()
    expect({"source": source, "requested": requested, "shown": shown}, source=expected_source, requested=expected_requested,
           shown=expected_shown)


CLIENT_PARAM_ROWS = [
    pytest.param("postgres", "keepalives", "1", id="the store's client side is opened asking for keepalives on"),
    pytest.param("postgres", "keepalives_idle", "10", id="the store's client side is opened asking for a 10 s keepalive idle"),
    pytest.param("postgres", "keepalives_interval", "5", id="the store's client side is opened asking for a 5 s keepalive interval"),
    pytest.param("postgres", "keepalives_count", "3", id="the store's client side is opened asking for 3 keepalive probes"),
    pytest.param("postgres", "tcp_user_timeout", "30000", id="the store's client side is opened asking for a 30 s user timeout"),
]


@spec_row
@pytest.mark.parametrize(("store", "parameter", "expected_asked"), CLIENT_PARAM_ROWS)
def test_the_store_connections_client_side_keepalives(store, parameter, expected_asked):
    world()
    assert store == "postgres"
    with given(f"store {store}: a Postgres store that answered once, opened over the unix socket"):
        s = Store(_pg.fresh_db())
        assert s.ping()
    try:
        with when(f"on the store's connection: the libpq connection option {parameter}"):
            asked = {o.keyword.decode(): (o.val.decode() if o.val is not None else DASH) for o in s._be.conn.pgconn.info}[parameter]
    finally:
        s.close()
    expect({"asked": asked}, asked=expected_asked)


# -- GW-SESSIONS-ENV §A role's effort level: the level's own table -------------------------------------------
@pytest.mark.parametrize("store", ["sqlite", "postgres"])
def test_a_session_with_no_stored_level_reads_as_none(tmp_path, store):
    """A session as the running release leaves it: no row in `session_efforts`."""
    world("policy-default")
    s = Store(_db(store, tmp_path))
    try:
        s.create_session(**_fields())
        with then("the session is read, with no level and no error"):
            assert s.get_session("s1").id == "s1" and s.get_by_token_hash("h1").id == "s1"
            assert s.session_effort("s1") is None
    finally:
        s.close()


@pytest.mark.parametrize("store", ["sqlite", "postgres"])
def test_a_failed_level_write_takes_no_slot(tmp_path, store):
    """The level and the slot are one transaction."""
    world("policy-default")
    s = Store(_db(store, tmp_path))
    try:
        s._x("DROP TABLE session_efforts")  # the write of the level now fails
        with when("a slot is taken for a session with a level"), pytest.raises(s._be.errors):
            s.create_session_capped(1, 1500.0, **_fields(), effort="low")
        with then("no session and no slot taken"):
            assert s.get_session("s1") is None and s.active_count("opencode", 1500.0) == 0
    finally:
        s.close()
