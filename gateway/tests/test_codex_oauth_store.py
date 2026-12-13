"""GW-CODEX-OAUTH §Durable ownership in the selected store + §Fencing across processes — the codex OAuth
record in a real store (specs/endpoints/openai-responses.md). `store` selects the backend the way
`GATEWAY_DB` does: `sqlite` = sqlite_oauth.SqliteStore on a file under a temp dir; `postgres` =
pg_oauth.PostgresStore on a fresh database of the throwaway server tests/_pg.py starts from the gateway
devbox's `postgresql` package. Argnames = each table's header, ids = its description cells. Every value is
OBSERVED from the store after the step (durable state, WHICH refresh token by name, the owner's import
count, the failure code, the exchange calls counted across processes) — never a bare boolean. Dummy
credentials only.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import time
from dataclasses import asdict

import pytest

from agent_gateway.oauth import Code, Credential, Failure, Lifecycle, Record
from agent_gateway.pg_oauth import PostgresStore
from agent_gateway.sqlite_oauth import SqliteStore

from . import _pg
from ._codex_rows import row, verdicts
from .conftest import attach_json, given, rule, then_eq, when, world

pytestmark = rule("GW-CODEX-OAUTH")
OLD = Credential("DUMMY-SECRET-access", "DUMMY-SECRET-refresh", "dummy-account", 1001)
NEW = Credential("DUMMY-SECRET-new", "DUMMY-SECRET-new-refresh", "dummy-account", 9000)
RESEED = Credential("DUMMY-SECRET-reseed", "DUMMY-SECRET-reseed-refresh", "dummy-account", 10000)
NAMES = {OLD.refresh_token: "seed", NEW.refresh_token: "rotation", RESEED.refresh_token: "reseed"}
EXCHANGE_DELAY_S = 0.3  # the fencing rows' exchange: long enough that an unfenced second owner loads before the first saves


def open_store(db: str, seed: str):
    """The store `GATEWAY_DB` selects — the same branch as __main__."""
    return PostgresStore(db, seed) if _pg_uri(db) else SqliteStore(db, seed)


def _pg_uri(db: str) -> bool:
    return db.startswith("postgresql://")


def _db(store: str, tmp_path) -> str:
    return str(tmp_path / "gateway.db") if store == "sqlite" else _pg.fresh_db()


def crash_exchange(_):
    os._exit(42)


def crash_worker(db, seed):
    Lifecycle(open_store(db, seed), crash_exchange, lambda: 1000, 30).acquire()


def observed(store) -> dict:
    """The durable row as this owner reads it — state + WHICH refresh token (by name, never the value)."""
    with store.lock():
        record = store.load()
    return {"state": record.state, "refresh_token": NAMES.get(record.credential.refresh_token, "other"),
            "imports_by_this_owner": store.imports}


DURABLE = [
    pytest.param("sqlite", "an empty database, a mounted seed", "ready", "seed", 1, id="seed once"),
    pytest.param("sqlite", "rotate, restart on the same seed bytes", "ready", "rotation", 0, id="seed unchanged is not imported again"),
    pytest.param("sqlite", "rotate and leave a refreshing marker, reseed, restart", "ready", "reseed", 1, id="changed seed replaces ⚖"),
    pytest.param("sqlite", "rotate, revoke, restart", "revoked", "rotation", 0, id="restart recovers state"),
    pytest.param("sqlite", "the child exits in the exchange; the parent acquires; reseed; acquire",
                 "refreshing, then credential-recovery-required, then ready after the reseed", "reseed", 1, id="crash between exchange and save ⚖"),
    pytest.param("sqlite", "a :memory: store path", "credential-store-unavailable", "—", "—", id="memory fallback is refused"),
    pytest.param("postgres", "an empty database, a mounted seed", "ready", "seed", 1, id="seed once on Postgres"),
    pytest.param("postgres", "rotate, restart on the same seed bytes", "ready", "rotation", 0,
                 id="seed unchanged is not imported again on Postgres"),
    pytest.param("postgres", "rotate and leave a refreshing marker, reseed, restart", "ready", "reseed", 1, id="changed seed replaces on Postgres ⚖"),
    pytest.param("postgres", "rotate, revoke, restart", "revoked", "rotation", 0, id="restart recovers state on Postgres"),
    pytest.param("postgres", "the child exits in the exchange; the parent acquires; reseed; acquire",
                 "refreshing, then credential-recovery-required, then ready after the reseed", "reseed", 1,
                 id="crash between exchange and save on Postgres ⚖"),
    pytest.param("postgres", "a URI to a database that does not exist", "credential-store-unavailable", "—", "—",
                 id="an unreachable database is the store class"),
]


@pytest.mark.parametrize(("store", "sequence", "expected_result", "expected_refresh_token", "expected_imports"), DURABLE)
def test_durable_ownership(tmp_path, request, store, sequence, expected_result, expected_refresh_token, expected_imports):
    world("policy-codex")
    row(store=store, sequence=sequence, expected_result=expected_result, expected_refresh_token=expected_refresh_token,
        expected_imports=expected_imports)
    case = request.node.callspec.id
    db, seed = _db(store, tmp_path), tmp_path / "seed"
    with given(f"store {store}, sequence {sequence}: a mounted seed (the dummy OLD record)"):
        seed.write_text(json.dumps(asdict(OLD)))
    if case.startswith("seed once"):
        with when("the first owner opens the store"):
            got = observed(open_store(db, str(seed)))
            attach_json("durable row after the first open", got)
    elif case.startswith("seed unchanged"):
        first = open_store(db, str(seed))
        with first.lock():
            first.save(Record(NEW))
        with when("a new owner opens the store on the UNCHANGED seed bytes"):
            got = observed(open_store(db, str(seed)))
            attach_json("durable row after the restart", got)
    elif case.startswith("changed seed"):
        first = open_store(db, str(seed))
        with first.lock():
            first.save(Record(NEW, "refreshing"))
        before = observed(first)
        with when("the seed bytes change (a fresh login's RESEED record) and a new owner opens the store"):
            seed.write_text(json.dumps(asdict(RESEED)))
            got = observed(open_store(db, str(seed)))
            attach_json("durable row before → after the reseed", {"before": before, "after": got})
        then_eq("the marker before the reseed", before["state"], "refreshing")
    elif case.startswith("restart recovers"):
        first = open_store(db, str(seed))
        with given("the first owner rotates (saves the rotation ready), then revokes it"):
            with first.lock():
                first.save(Record(NEW))
            with first.lock():
                first.save(Record(NEW, "revoked"))
        with when("a new owner opens the store"):
            got = observed(open_store(db, str(seed)))
            attach_json("durable row after the restart", got)
    elif case.startswith("crash between"):
        with when("the child acquires (refresh → exchange → os._exit(42)); the parent acquires, is reseeded, acquires again"):
            child = multiprocessing.get_context("spawn").Process(target=crash_worker, args=(db, str(seed)))
            child.start()
            child.join(20)
            assert not child.is_alive()
            # On Postgres the child died holding pg_advisory_lock: the parent's lock() returning at all is the server
            # having ended the dead session and its lock with it.
            owner = open_store(db, str(seed))
            after_crash = observed(owner)
            life = Lifecycle(owner, lambda _: NEW, lambda: 1000, 30)
            with pytest.raises(Failure) as error:
                life.acquire()
            next_acquire = str(error.value.code)
            seed.write_text(json.dumps(asdict(RESEED)))
            reseeded = NAMES.get(life.acquire().refresh_token, "other")
            got = observed(owner)
            attach_json("sequence", {"child_exitcode": child.exitcode, "after_crash": after_crash, "next_acquire": next_acquire,
                                     "acquired_after_reseed": reseeded, "after_reseed": got})
        then_eq("child exit code", child.exitcode, 42)
        then_eq("acquire after the reseed returns", reseeded, "reseed")
        verdicts(
            result=(f"{after_crash['state']}, then {next_acquire}, then {got['state']} after the reseed", expected_result),
            refresh_token=(got["refresh_token"], expected_refresh_token),
            imports=(got["imports_by_this_owner"], expected_imports),
        )
        return
    else:
        if store == "sqlite":
            target, step = ":memory:", "the lifecycle acquires through a `:memory:` store"
        else:
            target, step = db.replace("/t_", "/absent_", 1), "the lifecycle acquires through a URI naming a database the server does not have"
            assert target != db
        with when(step):
            life = Lifecycle(open_store(target, str(seed)), lambda _: NEW, lambda: 1000, 30)
            with pytest.raises(Failure) as error:
                life.acquire()
            code = str(error.value.code)
            attach_json("failure", {"code": code})
        verdicts(
            result=(code, expected_result),
            refresh_token=("—", expected_refresh_token),
            imports=("—", expected_imports),
        )
        assert code == str(Code.STORE)
        return
    verdicts(
        result=(got["state"], expected_result),
        refresh_token=(got["refresh_token"], expected_refresh_token),
        imports=(got["imports_by_this_owner"], expected_imports),
    )


# -- Fencing across processes -------------------------------------------------------------------------
def fencing_worker(db, seed, barrier, calls, results):
    """One gateway process: its own store client (its own file descriptor / its own connection), one acquire
    the moment every owner is ready. The exchange counts itself in shared memory, then takes EXCHANGE_DELAY_S."""

    def exchange(_old):
        with calls.get_lock():
            calls.value += 1
        time.sleep(EXCHANGE_DELAY_S)
        return NEW

    life = Lifecycle(open_store(db, seed), exchange, lambda: 1000, 30)
    barrier.wait()
    try:
        results.put(NAMES.get(life.acquire().refresh_token, "other"))
    except Failure as error:
        results.put(str(error.code))


FENCING = [
    pytest.param("sqlite", 2, "the rotation, after 0.3 s", "both owners get the rotation", 1, "ready, rotated",
                 id="two processes on one SQLite file never both refresh"),
    pytest.param("postgres", 2, "the rotation, after 0.3 s", "both owners get the rotation", 1, "ready, rotated",
                 id="two processes on one Postgres never both refresh ⚖"),
]


@pytest.mark.parametrize(("store", "owners", "exchange", "expected_results", "expected_exchanges", "expected_state"), FENCING)
def test_fencing_across_processes(tmp_path, store, owners, exchange, expected_results, expected_exchanges, expected_state):
    world("policy-codex")
    row(store=store, owners=owners, exchange=exchange, expected_results=expected_results, expected_exchanges=expected_exchanges,
        expected_state=expected_state)
    assert exchange == f"the rotation, after {EXCHANGE_DELAY_S:g} s"  # the one exchange this table drives
    db, seed = _db(store, tmp_path), tmp_path / "seed"
    with given(f"store {store}: the seed imported — the record ready, 1 s from expiry (clock 1000, expires 1001, margin 30)"):
        seed.write_text(json.dumps(asdict(OLD)))
        assert observed(open_store(db, str(seed)))["state"] == "ready"
    ctx = multiprocessing.get_context("spawn")
    barrier, calls, results = ctx.Barrier(owners), ctx.Value("i", 0), ctx.Queue()
    with when(f"owners {owners}: {owners} processes, each its own store client, acquire at the same instant; exchange {exchange}"):
        procs = [ctx.Process(target=fencing_worker, args=(db, str(seed), barrier, calls, results)) for _ in range(owners)]
        for p in procs:
            p.start()
        got = [results.get(timeout=30) for _ in procs]
        for p in procs:
            p.join(10)
        after = observed(open_store(db, str(seed)))
        attach_json("observed", {"per_owner": got, "exchange_calls": calls.value, "durable": after,
                                 "exit_codes": [p.exitcode for p in procs]})
    then_eq("every owner process exits 0", [p.exitcode for p in procs], [0] * owners)
    results_cell = (f"{'both' if owners == 2 else 'every'} owners get the rotation" if got == ["rotation"] * owners
                    else "per owner: " + ", ".join(got))
    state_cell = f"{after['state']}, rotated" if after["refresh_token"] == "rotation" else f"{after['state']}, {after['refresh_token']}"
    verdicts(
        results=(results_cell, expected_results),
        exchanges=(calls.value, expected_exchanges),
        state=(state_cell, expected_state),
    )
