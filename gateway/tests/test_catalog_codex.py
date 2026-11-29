"""GW-CATALOG-CODEX — `GET /catalog/codex`: the codex account's model list, parsed from the `codex-models` wire record
(specs/endpoints/catalog-codex.md).

World: policy-codex · the `codex-models` wire record placed in the store as each row says (the recorder's
own write path, `Store.wire_ok` / `Store.wire_fail`), the fake codex upstream counting the `GET /models` it receives.
T0 = the test clock's origin. The tables are the spec's, verbatim; the header is the parameter list.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.codex import CodexBackend
from agent_gateway.store import Store

from ._catalog_rows import T0, at_iso, at_offset
from ._catalog_world import gw_client
from ._codex_rows import row, verdicts
from ._codex_world import CODEX_BASE
from .conftest import attach_json, given, rule, when, world

pytestmark = rule("GW-CATALOG-CODEX")

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE.parent / "specs" / "endpoints" / "catalog-codex.schema.json").read_text(encoding="utf-8"))
FIXTURE = HERE / "fixtures" / "codex-catalog" / "models.json"
FIXTURE_CELL = '{"models": <tests/fixtures/codex-catalog/models.json>}'
SOURCE = "codex-models"
URL = f"{CODEX_BASE}/models?client_version=0.155.0"


def _m(slug, vis="list", ver="0.144.0", **extra) -> dict:
    return {"slug": slug, "visibility": vis, "minimal_client_version": ver, **extra}


def _cell(text: str) -> tuple[str, str, str]:
    a, b, c = (x.strip() for x in text.split("·"))
    return a, b, c


def _rows(cell: str) -> list[dict]:
    if cell == "none":
        return []
    return [{"id": i, "visibility": v, "minimal_client_version": c} for i, v, c in map(_cell, cell.split(", "))]


def _spell(models: list[dict]) -> str:
    return ", ".join(f"{m['id']} · {m['visibility']} · {m['minimal_client_version']}" for m in models) or "none"


def _body(record: str):
    """The record cell as the JSON body the store holds (None = no row, 'failure' = a recorded failure only)."""
    if record in ("none", "failure"):
        return None
    if record == FIXTURE_CELL:
        return {"models": json.loads(FIXTURE.read_text(encoding="utf-8"))}
    return json.loads(record)


def _put(store: Store, record: str, fetched: str) -> None:
    body = _body(record)
    if record == "failure":
        store.wire_fail(SOURCE, "account", URL, "status 503", T0)
    elif body is not None:
        raw = json.dumps(body, separators=(",", ":")).encode()
        store.wire_ok(SOURCE, "account", URL, 200, "application/json", raw, hashlib.sha256(raw).hexdigest(), T0 + at_offset(fetched), True)


def _seed_snapshot(store: Store, snapshot: str) -> None:
    if snapshot != "none":
        rows, _, at = snapshot.partition(", fetched ")
        store.snapshot_save(SOURCE, T0 + at_offset(at), {"models": _rows(rows)})


class Gateways:
    """Builds gateways on one DB (a restart = a second build on the same file) over the fake codex upstream."""

    def __init__(self, settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange):
        self.args = (settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange)
        self.clients: list[httpx.AsyncClient] = []

    def build(self, store: Store):
        settings, policy, secrets, transport, clock, codex_store, exchange = self.args
        client = httpx.AsyncClient(transport=transport)
        self.clients.append(client)
        s = dataclasses.replace(settings, upstreams={**settings.upstreams, "codex": CODEX_BASE})
        return create_app(s, policy=policy, source=secrets, store=store, client=client, clock=clock,
                          codex_backend=CodexBackend(codex_store, exchange))


@pytest.fixture
async def gateways(settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange):
    g = Gateways(settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange)
    yield g
    for c in g.clients:
        await c.aclose()


async def _get(app) -> httpx.Response:
    async with gw_client(app) as c:  # no Authorization header
        return await c.get("/catalog/codex")


# ── The record becomes the view ──────────────────────────────────────────────────────────────
VIEW_ROWS = [
    pytest.param("none", json.dumps({"models": [_m("m-a", priority=1, display_name={"len": 5}), _m("m-b", ver="0.155.0", priority=2, display_name={"len": 7})]}),
                 "T0", "T0 + 60 s", "ok", "T0", 60, "m-a · list · 0.144.0, m-b · list · 0.155.0", id="a recorded answer becomes the view"),
    pytest.param("none", json.dumps({"models": [_m("m-a"), _m("m-h", "hide", "0.98.0")]}),
                 "T0", "T0 + 60 s", "ok", "T0", 60, "m-a · list · 0.144.0, m-h · hide · 0.98.0", id="a hidden model is kept and marked, never dropped ⚖"),
    pytest.param("none", json.dumps({"models": [_m("m-a", "preview")]}),
                 "T0", "T0 + 60 s", "ok", "T0", 60, "m-a · preview · 0.144.0", id="a visibility never seen before is shown as recorded ⚖"),
    pytest.param("m-a · list · 0.144.0, fetched T0", json.dumps({"models": [_m("m-c", ver="0.155.0")]}),
                 "T0 + 21600 s", "T0 + 21660 s", "ok", "T0 + 21600 s", 60, "m-c · list · 0.155.0", id="a newer record replaces the snapshot"),
    pytest.param("m-a · list · 0.144.0, fetched T0", json.dumps({"models": [_m("m-a")]}),
                 "T0", "T0 + 3600 s", "ok", "T0", 3600, "m-a · list · 0.144.0", id="an unchanged record shows the same rows at a later read"),
    pytest.param("none", FIXTURE_CELL, "T0", "T0 + 60 s", "ok", "T0", 60,
                 "gpt-reserve · hide · 0.144.0, gpt-6-astra · list · 0.153.0, gpt-6-sol · list · 0.155.0, gpt-6-luna · list · 0.155.0, "
                 "gpt-5.6-sol · list · 0.144.0, gpt-5.6-terra · list · 0.144.0, gpt-5.6-luna · list · 0.144.0, codex-auto-review · hide · 0.98.0",
                 id="the recorded account answer parses"),
]


@pytest.mark.parametrize(("snapshot", "record", "record_fetched", "at", "expected_last_outcome", "expected_fetched_at", "expected_age_s", "expected_models"),
                         VIEW_ROWS, ids=[p.id for p in VIEW_ROWS])
async def test_the_record_becomes_the_view(gateways, store, clock, snapshot, record, record_fetched, at, expected_last_outcome,
                                           expected_fetched_at, expected_age_s, expected_models):
    world("policy-codex", upstream=f"codex-models record fetched {record_fetched}")
    row(snapshot=snapshot, record=record[:60], at=at)
    with given(f"snapshot = {snapshot}; the codex-models record fetched {record_fetched}"):
        _seed_snapshot(store, snapshot)
        _put(store, record, record_fetched)
        app = gateways.build(store)
        clock.t = T0 + at_offset(at)
    with when(f"GET /catalog/codex at {at}"):
        r = await _get(app)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome),
             fetched_at=(doc["source"]["fetched_at"], at_iso(expected_fetched_at)),
             age_s=(doc["source"]["age_s"], expected_age_s), models=(_spell(doc["models"]), expected_models))


# ── A record the parser refuses keeps the last good ─────────────────────────────────────────
GOOD = "m-a · list · 0.144.0, fetched T0"
LATER = "T0 + 21600 s"
REFUSE_ROWS = [
    pytest.param(GOOD, json.dumps({"models": [_m({"len": 3})]}), "parse-failed", "T0", "m-a · list · 0.144.0", id="a kept string that became a length is a parse failure ⚖"),
    pytest.param(GOOD, json.dumps({"models": [_m("m-a", {"len": 4})]}), "parse-failed", "T0", "m-a · list · 0.144.0", id="a length under the visibility is a parse failure"),
    pytest.param(GOOD, json.dumps({"models": [_m("m-a", ver={"len": 6})]}), "parse-failed", "T0", "m-a · list · 0.144.0",
                 id="a length under the minimal client version is a parse failure"),
    pytest.param(GOOD, json.dumps({"models": [_m("m-a", "")]}), "parse-failed", "T0", "m-a · list · 0.144.0", id="an empty string is a parse failure"),
    pytest.param(GOOD, json.dumps({"models": [_m("m-a"), {"slug": "m-b", "minimal_client_version": "0.155.0"}]}), "parse-failed", "T0", "m-a · list · 0.144.0",
                 id="a model without its visibility refuses the whole record"),
    pytest.param(GOOD, json.dumps({"models": ["m-a"]}), "parse-failed", "T0", "m-a · list · 0.144.0", id="an entry that is no object is a parse failure"),
    pytest.param(GOOD, json.dumps({"models": {"m-a": "list"}}), "parse-failed", "T0", "m-a · list · 0.144.0", id="a models that is no list is a parse failure"),
    pytest.param(GOOD, json.dumps(["m-a"]), "parse-failed", "T0", "m-a · list · 0.144.0", id="a record that is no object is a parse failure"),
    pytest.param(GOOD, json.dumps({"data": []}), "parse-failed", "T0", "m-a · list · 0.144.0", id="an answer without `models` is a parse failure"),
    pytest.param(GOOD, json.dumps({"models": []}), "parse-failed", "T0", "m-a · list · 0.144.0", id="an empty list is refused, the last good stands ⚖"),
    pytest.param("none", json.dumps({"data": []}), "parse-failed", "none", "none", id="a refused first record leaves an empty view"),
    pytest.param("none", "none", "not-recorded", "none", "none", id="no record is not an error ⚖"),
    pytest.param("none", "failure", "not-recorded", "none", "none", id="a source with only a recorded failure is not recorded ⚖"),
]


@pytest.mark.parametrize(("snapshot", "record", "expected_last_outcome", "expected_fetched_at", "expected_models"), REFUSE_ROWS,
                         ids=[p.id for p in REFUSE_ROWS])
async def test_a_refused_record_keeps_the_last_good(gateways, store, clock, snapshot, record, expected_last_outcome, expected_fetched_at, expected_models):
    world("policy-codex", upstream="codex-models record as the row says")
    row(snapshot=snapshot, record=record[:60])
    with given(f"snapshot = {snapshot}; record = {record[:60]}"):
        _seed_snapshot(store, snapshot)
        _put(store, record, LATER if snapshot != "none" else "T0")
        app = gateways.build(store)
        clock.t = T0 + 21660
    with when("GET /catalog/codex"):
        r = await _get(app)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome), fetched_at=(doc["source"]["fetched_at"], at_iso(expected_fetched_at)),
             models=(_spell(doc["models"]), expected_models))


# ── Kept across a restart (codex) ────────────────────────────────────────────────────────────
RESTART_ROWS = [
    pytest.param(json.dumps({"models": [_m("m-a")]}), "T0", "T0 + 3600 s", "ok", "T0", "m-a · list · 0.144.0",
                 id="after a restart an unchanged record shows the same rows"),
    pytest.param(json.dumps({"data": []}), LATER, "T0 + 21700 s", "parse-failed", "T0", "m-a · list · 0.144.0",
                 id="after a restart a refused record still shows the last good"),
]


@pytest.mark.parametrize(("stored", "record_fetched", "restart_at", "expected_last_outcome", "expected_fetched_at", "expected_models"), RESTART_ROWS,
                         ids=[p.id for p in RESTART_ROWS])
async def test_kept_across_a_restart(gateways, store, clock, settings, stored, record_fetched, restart_at, expected_last_outcome, expected_fetched_at, expected_models):
    world("policy-codex", upstream="codex-models record as the row says")
    row(stored=f"snapshot {GOOD}; record {stored}", restart_at=restart_at)
    with given(f"gateway #1 holds the snapshot {GOOD} and the record {stored} fetched {record_fetched}"):
        _seed_snapshot(store, GOOD)
        _put(store, stored, record_fetched)
        gateways.build(store)
        store.close()
    with when(f"gateway #2 starts on the same DB at {restart_at}; GET /catalog/codex"):
        clock.t = T0 + at_offset(restart_at)
        second = gateways.build(Store(settings.db_path))
        r = await _get(second)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome), fetched_at=(doc["source"]["fetched_at"], at_iso(expected_fetched_at)),
             models=(_spell(doc["models"]), expected_models))


# ── No read of its own ───────────────────────────────────────────────────────────────────────
NO_READ_ROWS = [
    pytest.param(json.dumps({"models": [_m("m-a")]}), 2, "200, 200", 0, id="the view reads the store, never the vendor ⚖"),
    pytest.param("none", 1, "200", 0, id="no record, no credential, still 200"),
]


@pytest.mark.parametrize(("record", "calls", "expected_status", "expected_models_requests"), NO_READ_ROWS, ids=[p.id for p in NO_READ_ROWS])
async def test_no_read_of_its_own(gateways, store, clock, codex_upstream, record, calls, expected_status, expected_models_requests):
    world("policy-codex", upstream="codex upstream counting GET /models")
    row(record=record, calls=f"GET /catalog/codex x{calls}, no token")
    with given(f"record = {record}"):
        _put(store, record, "T0")
        app = gateways.build(store)
        clock.t = T0 + 60
    with when(f"GET /catalog/codex x{calls} (no Authorization header)"):
        statuses = [(await _get(app)).status_code for _ in range(calls)]
    verdicts(status=(", ".join(map(str, statuses)), expected_status), models_requests=(len(codex_upstream.models_requests), expected_models_requests))


# ── The view's shape (codex) ─────────────────────────────────────────────────────────────────
async def test_the_views_shape(gateways, store, clock):
    world("policy-codex", upstream="codex-models record fetched T0")
    record = json.dumps({"models": [_m("m-a")]})
    row(record=record, shape="exactly the schema's required keys")
    with given(f"record = {record}"):
        _put(store, record, "T0")
        app = gateways.build(store)
        clock.t = T0 + 60
    with when("GET /catalog/codex"):
        doc = (await _get(app)).json()
    out = SCHEMA["output"]
    row_req = SCHEMA["$defs"]["model_row"]["required"]
    src_req = SCHEMA["$defs"]["source_state"]["required"]
    same = (sorted(doc) == sorted(out["required"]) and all(sorted(m) == sorted(row_req) for m in doc["models"])
            and sorted(doc["source"]) == sorted(src_req))
    attach_json("compared", {"view": sorted(doc), "row": sorted(doc["models"][0]), "source": sorted(doc["source"]),
                             "required": {"view": out["required"], "row": row_req, "source": src_req}})
    verdicts(shape=("exactly the schema's required keys" if same else f"MISMATCH {doc}", "exactly the schema's required keys"))
