"""GW-HEALTH — liveness, the drain and the store mode (specs/endpoints/health.md). Eight tables here (the ninth, §What a drain lets finish, is tests/test_health_drain.py), one question
each; header == the parametrize argnames (`name?` ⇄ `expected_name`), description == the row id.
World: policy-default (one world — declared here, not per row)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import time
import uuid

import httpx
import pytest

from agent_gateway.app import create_app, create_served_app
from agent_gateway.config import Settings
from agent_gateway.store import Store

from . import _pg
from .conftest import (
    POLICY_FIXTURE,
    UPSTREAM_BASES,
    FakeUpstream,
    ObservedAsyncClient,
    RailTransport,
    bearer,
    err,
    given,
    open_session,
    quiet,
    rule,
    seed_go_catalog,
    then,
    when,
    world,
)

pytestmark = rule("GW-HEALTH")

CHAT = "/openai/v1/chat/completions"
ACTIVE_RE = re.compile(r'^gateway_sessions_active\{rail="opencode"\} (\d+)$', re.M)
UNKNOWN_TOKEN = "gws_" + "x" * 32


def _app(policy, secrets, path: str, extra_env: dict[str, str] | None = None):
    """A gateway on `path` whose rails reach the in-process fakes (no live upstream, ever)."""
    settings = Settings.from_env({**(extra_env or {}), "GATEWAY_POLICY": str(POLICY_FIXTURE), "GATEWAY_DB": path, "OPENCODE_GO_API_KEY": "go-key-for-tests-only",
                                  "ANTHROPIC_UPSTREAM": UPSTREAM_BASES["anthropic"], "OPENROUTER_UPSTREAM": UPSTREAM_BASES["openrouter"],
                                  "OPENCODE_GO_UPSTREAM": UPSTREAM_BASES["opencode"]})
    fakes = RailTransport({rail: FakeUpstream(rail) for rail in UPSTREAM_BASES}, UPSTREAM_BASES)
    return create_app(settings, policy=policy, source=secrets, store=seed_go_catalog(Store(path)), client=httpx.AsyncClient(transport=fakes))


def _client(app) -> ObservedAsyncClient:
    return ObservedAsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")


# -- Which store the gateway runs on ---------------------------------------------------------------
FAIL_OPEN = "db: memory — FAIL-OPEN, sessions do not survive a restart"
STATE_ROWS = [
    pytest.param("file", "pvc", "db: pvc", id="the PVC is mounted and writable"),
    pytest.param("missing-dir", "memory", FAIL_OPEN, id="the PVC is missing — fail open ⚖"),
    pytest.param("read-only", "memory", FAIL_OPEN, id="the PVC is read-only — fail open ⚖"),
    pytest.param("corrupt", "memory", FAIL_OPEN, id="the DB file is corrupt — fail open ⚖"),
    pytest.param("postgres", "postgres", "db: postgres", id="a postgresql:// URI that answers is the postgres store"),
]


@pytest.mark.parametrize(("store_state", "expected_db", "expected_log_prefix"), STATE_ROWS)
async def test_which_store_the_gateway_runs_on(tmp_path, policy, secrets, caplog, store_state, expected_db, expected_log_prefix):
    world()
    caplog.set_level(logging.INFO, logger="gateway.store")
    path = _pg.fresh_db() if store_state == "postgres" else str(tmp_path / "data" / "gateway.db")
    # the line names the database (Postgres: user, host, port, name — the URI's query never appears), else the path
    named = path.split("?")[0].rsplit("/", 1)[1] if store_state == "postgres" else path
    with given(f"store_state {store_state}: GATEWAY_DB={'a postgresql:// URI to a fresh database' if store_state == 'postgres' else '<tmp>/data/gateway.db'}"):
        if store_state == "file":
            (tmp_path / "data").mkdir()
        elif store_state == "read-only":
            (tmp_path / "data").mkdir()
            Store(path).close()
            os.chmod(path, 0o444)
            os.chmod(tmp_path / "data", 0o555)
        elif store_state == "corrupt":
            (tmp_path / "data").mkdir()
            (tmp_path / "data" / "gateway.db").write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    caplog.clear()  # the arrange's own Store() logged too; the lines below are the gateway's
    with when(f"the gateway starts on the {store_state} store, then GET /healthz"):
        try:
            app = _app(policy, secrets, path)
            async with _client(app) as c:
                r = await c.get("/healthz")
        finally:
            if store_state == "read-only":
                os.chmod(tmp_path / "data", 0o755)
    lines = [rec.getMessage() for rec in caplog.records]
    # the gateway's own line: a first-in-process run also logs the suite's store template being built (conftest)
    line = next((ln for ln in lines if ln.startswith("db: ") and named in ln), next((ln for ln in lines if ln.startswith("db: ")), ""))
    with then(f"200 {{ok: true, db: {expected_db}}}; the store log line starts {expected_log_prefix!r} and names the path (postgres: the database)",
              expected_db={"expected": expected_db, "actual": r.json().get("db")},
              expected_log_prefix={"expected": expected_log_prefix, "actual": line[: len(expected_log_prefix)], "line": line}):
        assert r.status_code == 200 and r.json().get("db") == expected_db and set(r.json()) == {"ok", "db", "release"}, r.text
        assert line.startswith(expected_log_prefix) and named in line, lines


# -- A Postgres store is waited for, never failed open --------------------------------------------
UNAVAILABLE = "db: postgres — UNAVAILABLE, the gateway stays unready until the store answers"
PASSWORD = "pw-never-logged"
DROPPED = "answers, then drops before the first start"
WAIT_ROWS = [
    pytest.param("absent", "503 db-unavailable", "503 db-unavailable", "200", UNAVAILABLE, "0", "no",
                 id="a database that does not answer keeps the pod unready — no fail-open ⚖"),
    pytest.param("created after start", "200 postgres", "200", "200", "db: postgres", "0", "no", id="the pod turns ready once the database answers"),
    pytest.param(DROPPED, "200 postgres", "200", "200", "db: postgres", "1", "no", id="a start that fails after the store answered is retried"),
]
GATE_FAILED = "store gate: the store answered, then the gateway failed to start on it"


def _answer(r: httpx.Response, field: str | None = None) -> str:
    if r.status_code != 200:
        return f"{r.status_code} {err(r)}"
    return f"200 {r.json()[field]}" if field else "200"


@pytest.mark.parametrize(("database", "expected_healthz", "expected_metrics", "expected_livez", "expected_log_prefix", "expected_start_failures",
                          "expected_password_in_log"), WAIT_ROWS)
async def test_a_postgres_store_is_waited_for_never_failed_open(policy, secrets, pods, caplog, database, expected_healthz, expected_metrics,
                                                                expected_livez, expected_log_prefix, expected_start_failures,
                                                                expected_password_in_log):
    world()
    caplog.set_level(logging.INFO, logger="gateway.store")
    caplog.set_level(logging.INFO, logger="gateway.app")
    name = "t_" + uuid.uuid4().hex[:16]
    uri = _pg.uri(name, password=PASSWORD)
    with given(f"database {database}: GATEWAY_DB = a postgresql:// URI (with a password) to database {name}, which "
               + ("exists at start" if database == DROPPED else "does not exist at start")):
        if database == DROPPED:
            _pg.create_db(name)
    settings = Settings.from_env({"GATEWAY_POLICY": str(POLICY_FIXTURE), "GATEWAY_DB": uri, "OPENCODE_GO_API_KEY": "go-key-for-tests-only",
                                  "ANTHROPIC_UPSTREAM": UPSTREAM_BASES["anthropic"], "OPENROUTER_UPSTREAM": UPSTREAM_BASES["openrouter"],
                                  "OPENCODE_GO_UPSTREAM": UPSTREAM_BASES["opencode"], "GATEWAY_GO_CATALOG_REFRESH_S": "0",
                                  "GATEWAY_OR_CATALOG_REFRESH_S": "0"})
    fakes = RailTransport({rail: FakeUpstream(rail) for rail in UPSTREAM_BASES}, UPSTREAM_BASES)
    with when("the gateway starts on that URI (the store retried every 50 ms), then GET /healthz, GET /metrics and GET /livez"
              + {"created after start": " — the database created after the first /healthz",
                 DROPPED: " — the server ends the store's connection between its first answer and the first start"}.get(database, "")):
        app = create_served_app(settings, retry_s=0.05, policy=policy, source=secrets, client=httpx.AsyncClient(transport=fakes),
                                reprobe_every_s=0, pods=pods)
        if database == DROPPED:  # the fault: the server ends the store's connection between its ping and the first start's reads
            build, builds = app._build, []

            def dropping_build():
                if not builds:
                    _pg.terminate_backends(uri)
                builds.append(1)
                return build()

            app._build = dropping_build
        await app.start()
        try:
            async with _client(app) as c:
                r = await c.get("/healthz")
                if database != "absent":
                    if database == "created after start":
                        _pg.create_db(name)
                    deadline = time.monotonic() + 10
                    with quiet():  # the poll count is timing-bound: unmuted, a slow run trips ATTACH_BULK (verdict carries the last)
                        while r.status_code != 200 and time.monotonic() < deadline:
                            await asyncio.sleep(0.05)
                            r = await c.get("/healthz")
                else:
                    await asyncio.sleep(0.3)  # several retries pass: the answer does not change
                    r = await c.get("/healthz")
                with quiet():
                    m = await c.get("/metrics")
                lz = await c.get("/livez")
        finally:
            await app.stop()
    lines = [rec.getMessage() for rec in caplog.records]
    line = next((ln for ln in reversed(lines) if ln.startswith("db: ")), "")
    leaked = [ln for ln in lines if PASSWORD in ln]
    password_in_log = "yes" if leaked else "no"
    start_failures = str(sum(ln.startswith(GATE_FAILED) for ln in lines))
    healthz, metrics, livez = _answer(r, "db"), _answer(m), str(lz.status_code)
    with then(f"healthz = {expected_healthz}, metrics = {expected_metrics}, livez = {expected_livez}, start_failures = {expected_start_failures}; "
              f"the last store line starts {expected_log_prefix!r}, "
              f"names the database, password_in_log = {expected_password_in_log}",
              expected_healthz={"expected": expected_healthz, "actual": healthz},
              expected_metrics={"expected": expected_metrics, "actual": metrics},
              expected_livez={"expected": expected_livez, "actual": livez},
              expected_log_prefix={"expected": expected_log_prefix, "actual": line[: len(expected_log_prefix)], "line": line},
              expected_start_failures={"expected": expected_start_failures, "actual": start_failures},
              expected_password_in_log={"expected": expected_password_in_log, "actual": password_in_log, "lines": leaked}):
        assert (healthz, metrics, livez, start_failures) == (expected_healthz, expected_metrics, expected_livez, expected_start_failures), (r.text, m.status_code, lines)
        assert line.startswith(expected_log_prefix) and name in line, lines
        assert password_in_log == expected_password_in_log, leaked


# -- The answer names the running release ---------------------------------------------------------
RELEASE_ROWS = [
    pytest.param("2026.11.16-g3446cf3bba98", "2026.11.16-g3446cf3bba98", id="the deploy's pinned tag is answered"),
    pytest.param("unset", "unknown", id="no release declared is unknown ⚖"),
    pytest.param("empty", "unknown", id="an empty value is unknown"),
    pytest.param('v1 {"x"}', "unknown", id="a value that is not tag-shaped is never echoed ⚖"),
]


@pytest.mark.parametrize(("GATEWAY_RELEASE", "expected_release"), RELEASE_ROWS)
async def test_the_answer_names_the_running_release(tmp_path, policy, secrets, GATEWAY_RELEASE, expected_release):  # noqa: N803 — the header cell is the argname
    world()
    env = {} if GATEWAY_RELEASE == "unset" else {"GATEWAY_RELEASE": "" if GATEWAY_RELEASE == "empty" else GATEWAY_RELEASE}
    with given(f"GATEWAY_RELEASE {GATEWAY_RELEASE}: environment {env}"):
        (tmp_path / "data").mkdir()
    with when("the gateway starts with that environment, then GET /healthz"):
        async with _client(_app(policy, secrets, str(tmp_path / "data" / "gateway.db"), env)) as c:
            r = await c.get("/healthz")
    with then(f"200, release = {expected_release}", expected_release={"expected": expected_release, "actual": r.json().get("release")}):
        assert r.status_code == 200 and r.json()["release"] == expected_release, r.text


# -- What survives a restart -----------------------------------------------------------------------
async def _restart(policy, secrets, path: str, store: str, migrate: bool = False) -> tuple[int, httpx.Response, dict]:
    """Two gateways on one GATEWAY_DB in turn: the first dispatches a worker session and closes;
    the second reads /metrics, lets the old token ride once, and (when asked) shows the session."""
    with given(f"a gateway on the {store} store dispatched a worker session (opencode), then its store closed"):
        app1 = _app(policy, secrets, path)
        async with _client(app1) as c:
            doc = await open_session(c)
        app1.state.store.close()
    if migrate and store == "postgres":
        import psycopg

        with psycopg.connect(path, autocommit=True) as db:
            for table in ("sessions", "requests"):
                for col in ("tokens_cache_read", "tokens_cache_write"):
                    db.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
            cols = [r[0] for r in db.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'sessions' ORDER BY ordinal_position")]
        with given(f"schema_at_restart 2026-10-16: tokens_cache_read / tokens_cache_write dropped from sessions and requests — sessions columns now {cols}"):
            pass
    elif migrate:
        db = sqlite3.connect(path)
        for table in ("sessions", "requests"):
            for col in ("tokens_cache_read", "tokens_cache_write"):
                db.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
        db.commit()
        cols = [r[1] for r in db.execute("PRAGMA table_info(sessions)")]
        db.close()
        with given(f"schema_at_restart 2026-10-16: tokens_cache_read / tokens_cache_write dropped from sessions and requests — sessions columns now {cols}"):
            pass
    with when(f"a second gateway starts on the same {store} store: GET /metrics, then the old token rides POST {CHAT}"):
        app2 = _app(policy, secrets, path)
        # GW-LEADER: the start's leadership attempt (the lifespan's, which an ASGI client does not run) — the one
        # process on the store leads, so it renders the store-derived gauges
        assert await app2.state.leadership.step(), "the only gateway on the store did not lead"
        async with _client(app2) as c:
            with quiet():  # the exposition is bulk; the verdict carries the one sample it judged
                text = (await c.get("/metrics")).text
            active = int(ACTIVE_RE.search(text).group(1))
            r = await c.post(CHAT, json={"messages": []}, headers=bearer(doc))
            row = (await c.get(f"/sessions/{doc['session']['id']}")).json() if migrate else {}
    return active, r, row


RESTART_ROWS = [
    pytest.param("memory", 0, "401 session-unknown", id="a memory store forgets on restart"),
    pytest.param("pvc", 1, "200", id="a PVC store remembers"),
    pytest.param("postgres", 1, "200", id="a Postgres store remembers"),
]


@pytest.mark.parametrize(("store", "expected_active_after", "expected_ride_after"), RESTART_ROWS)
async def test_what_survives_a_restart(tmp_path, policy, secrets, store, expected_active_after, expected_ride_after):
    world()
    path = {"memory": ":memory:", "postgres": None}.get(store, str(tmp_path / "gateway.db")) or _pg.fresh_db()
    active, r, _ = await _restart(policy, secrets, path, store)
    ride = str(r.status_code) + (f" {err(r)}" if r.status_code != 200 else "")
    with then(f"active_after = {expected_active_after}, ride_after = {expected_ride_after}",
              expected_active_after={"expected": expected_active_after, "actual": active},
              expected_ride_after={"expected": expected_ride_after, "actual": ride}):
        assert active == expected_active_after and ride == expected_ride_after, (active, ride)


# -- An older schema is migrated on open -----------------------------------------------------------
MIGRATION_ROWS = [
    pytest.param("pvc", "2026-10-16", 1, 1, 0, 0, id="a PVC store from before the cache columns is migrated"),
    pytest.param("postgres", "2026-10-16", 1, 1, 0, 0, id="a Postgres store from before the cache columns is migrated"),
]


@pytest.mark.parametrize(("store", "schema_at_restart", "expected_active_after", "expected_requests", "expected_tokens_cache_read", "expected_tokens_cache_write"),
                         MIGRATION_ROWS)
async def test_an_older_schema_is_migrated_on_open(tmp_path, policy, secrets, store, schema_at_restart, expected_active_after, expected_requests,
                                                   expected_tokens_cache_read, expected_tokens_cache_write):
    world()
    assert schema_at_restart == "2026-10-16"  # the one older schema this row knows how to build
    path = _pg.fresh_db() if store == "postgres" else str(tmp_path / "gateway.db")
    active, r, row = await _restart(policy, secrets, path, store, migrate=True)
    got = {"expected_active_after": active, "expected_requests": row.get("requests"),
           "expected_tokens_cache_read": row.get("tokens_cache_read"), "expected_tokens_cache_write": row.get("tokens_cache_write")}
    want = {"expected_active_after": expected_active_after, "expected_requests": expected_requests,
            "expected_tokens_cache_read": expected_tokens_cache_read, "expected_tokens_cache_write": expected_tokens_cache_write}
    with then(f"active_after = {expected_active_after}; the ride is recorded: requests = {expected_requests}, "
              f"tokens_cache_read = {expected_tokens_cache_read}, tokens_cache_write = {expected_tokens_cache_write}",
              **{k: {"expected": want[k], "actual": got[k]} for k in want}):
        assert r.status_code == 200, r.text  # the write is the probe: an unmigrated table reads fine and breaks on the UPDATE
        assert got == want


# -- The probe needs no credential -----------------------------------------------------------------
BODY = '{"ok": true, "db": "pvc", "release": "unknown"}'
PROBE_ROWS = [
    pytest.param("none", 200, BODY, id="no auth is required"),
    pytest.param("an unknown session token", 200, BODY, id="a bearer changes nothing — the probe reads no credential"),
]


@pytest.mark.parametrize(("authorization", "expected_status", "expected_body"), PROBE_ROWS)
async def test_the_probe_needs_no_credential(gw, authorization, expected_status, expected_body):
    world()
    headers = {} if authorization == "none" else {"authorization": f"Bearer {UNKNOWN_TOKEN}"}
    with given(f"authorization {authorization}: headers {headers}"):
        pass
    with when(f"GET /healthz, authorization {authorization}"):
        r = await gw.get("/healthz", headers=headers)
    with then(f"status = {expected_status}, body = {expected_body}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_body={"expected": json.loads(expected_body), "actual": r.json()}):
        assert r.status_code == expected_status and r.json() == json.loads(expected_body), r.text


# -- The drain on SIGTERM --------------------------------------------------------------------------
DRAIN_ROWS = [
    pytest.param("serving", 200, BODY, id="a serving gateway answers its normal body"),
    # unchanged while draining (health.md §The drain on SIGTERM): the whole body equals the serving row's.
    pytest.param("draining", 200, BODY, id="a draining gateway answers the same — Kubernetes marks it not-ready, the probe keeps it serving ⚖"),
]


async def _probe(app, gw, drain: str, path: str):
    with given(f"drain {drain}" + (": the gateway received SIGTERM (its Drain is entered — the state "
                                   "DrainingServer.handle_exit(SIGTERM) flips)" if drain == "draining" else ": no SIGTERM")):
        if drain == "draining":
            app.state.drain.begin()
    with when(f"GET {path}, drain {drain}"):
        return await gw.get(path)


@pytest.mark.parametrize(("drain", "expected_status", "expected_body"), DRAIN_ROWS)
async def test_the_drain_on_sigterm(app, gw, drain, expected_status, expected_body):
    world()
    r = await _probe(app, gw, drain, "/healthz")
    with then(f"status = {expected_status}, body = {expected_body}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_body={"expected": json.loads(expected_body), "actual": r.json()}):
        assert r.status_code == expected_status and r.json() == json.loads(expected_body), r.text


# -- Liveness --------------------------------------------------------------------------------------
LIVEZ = '{"ok": true}'
LIVEZ_ROWS = [
    pytest.param("serving", 200, LIVEZ, id="the event loop answers"),
    pytest.param("draining", 200, LIVEZ, id="a drain changes nothing"),
]


@pytest.mark.parametrize(("drain", "expected_status", "expected_body"), LIVEZ_ROWS)
async def test_liveness(app, gw, drain, expected_status, expected_body):
    world()
    r = await _probe(app, gw, drain, "/livez")
    with then(f"status = {expected_status}, body = {expected_body}",
              expected_status={"expected": expected_status, "actual": r.status_code},
              expected_body={"expected": json.loads(expected_body), "actual": r.json()}):
        assert r.status_code == expected_status and r.json() == json.loads(expected_body), r.text
