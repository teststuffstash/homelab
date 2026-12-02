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
FIXTURE_TEXT = '{"models": <tests/fixtures/codex-catalog/models.json>}'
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


def R(body: str, at: str) -> str:
    """A record cell as the spec spells it: the body, then when it was fetched."""
    return f"`{body}`, fetched {at}"


def S(rows: str, at: str) -> str:
    """A snapshot cell as the spec spells it."""
    return f"`{rows}`, fetched {at}"


FAILURE = "no kept answer; `last_error` `status 503` at T0"


def _put(store: Store, record: str) -> None:
    """Place the record cell in the store: no row, a recorded failure only, or a kept answer fetched at the cell's time."""
    if record == "none":
        return
    if record == FAILURE:
        store.wire_fail(SOURCE, "account", URL, "status 503", T0)
        return
    text, _, fetched = record.removeprefix("`").rpartition("`, fetched ")
    body = {"models": json.loads(FIXTURE.read_text(encoding="utf-8"))} if text == FIXTURE_TEXT else json.loads(text)
    raw = json.dumps(body, separators=(",", ":")).encode()
    store.wire_ok(SOURCE, "account", URL, 200, "application/json", raw, hashlib.sha256(raw).hexdigest(), T0 + at_offset(fetched), True)


def _seed_snapshot(store: Store, snapshot: str) -> None:
    if snapshot != "none":
        rows, _, at = snapshot.removeprefix("`").rpartition("`, fetched ")
        store.snapshot_save(SOURCE, T0 + at_offset(at), {"models": _rows(rows)})


def _null(cell: str) -> str | None:
    return None if cell == "null" else at_iso(cell)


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
def _r(*models, **kw):
    return json.dumps({"models": list(models)})


VIEW_ROWS = [
    pytest.param("none", R(_r(_m("m-a", priority=1, display_name={"len": 5}), _m("m-b", ver="0.155.0", priority=2, display_name={"len": 7})), "T0"),
                 "T0 + 60 s", "ok", "T0", 60, "m-a · list · 0.144.0, m-b · list · 0.155.0", id="a recorded answer becomes the view"),
    pytest.param("none", R(_r(_m("m-a"), _m("m-h", "hide", "0.98.0")), "T0"), "T0 + 60 s", "ok", "T0", 60,
                 "m-a · list · 0.144.0, m-h · hide · 0.98.0", id="a hidden model is kept and marked, never dropped ⚖"),
    pytest.param("none", R(_r(_m("m-a", "preview")), "T0"), "T0 + 60 s", "ok", "T0", 60, "m-a · preview · 0.144.0",
                 id="a visibility never seen before is shown as recorded ⚖"),
    pytest.param(S("m-a · list · 0.144.0", "T0"), R(_r(_m("m-c", ver="0.155.0")), "T0 + 21600 s"), "T0 + 21660 s", "ok", "T0 + 21600 s", 60,
                 "m-c · list · 0.155.0", id="a newer record replaces the snapshot"),
    pytest.param(S("m-a · list · 0.144.0", "T0"), R(_r(_m("m-a")), "T0"), "T0 + 3600 s", "ok", "T0", 3600, "m-a · list · 0.144.0",
                 id="an unchanged record shows the same rows at a later read"),
    pytest.param("none", R(FIXTURE_TEXT, "T0"), "T0 + 60 s", "ok", "T0", 60,
                 "gpt-reserve · hide · 0.144.0, gpt-6-astra · list · 0.153.0, gpt-6-sol · list · 0.155.0, gpt-6-luna · list · 0.155.0, "
                 "gpt-5.6-sol · list · 0.144.0, gpt-5.6-terra · list · 0.144.0, gpt-5.6-luna · list · 0.144.0, codex-auto-review · hide · 0.98.0",
                 id="the recorded account answer parses"),
]


@pytest.mark.parametrize(("snapshot", "record", "at", "expected_last_outcome", "expected_fetched_at", "expected_age_s", "expected_models"),
                         VIEW_ROWS, ids=[p.id for p in VIEW_ROWS])
async def test_the_record_becomes_the_view(gateways, store, clock, snapshot, record, at, expected_last_outcome,
                                           expected_fetched_at, expected_age_s, expected_models):
    world("policy-codex", upstream="codex-models record as the row says")
    row(snapshot=snapshot, record=record, at=at)
    with given(f"snapshot = {snapshot}; record = {record[:80]}"):
        _seed_snapshot(store, snapshot)
        _put(store, record)
        app = gateways.build(store)
        clock.t = T0 + at_offset(at)
    with when(f"GET /catalog/codex at {at}"):
        r = await _get(app)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome),
             fetched_at=(doc["source"]["fetched_at"], _null(expected_fetched_at)),
             age_s=(doc["source"]["age_s"], expected_age_s), models=(_spell(doc["models"]), expected_models))


# ── A record the parser refuses keeps the last good ─────────────────────────────────────────
GOOD = S("m-a · list · 0.144.0", "T0")
LATER = "T0 + 21600 s"
KEPT = "m-a · list · 0.144.0"
REFUSE_ROWS = [
    pytest.param(GOOD, R(_r(_m({"len": 3})), LATER), "parse-failed", "T0", KEPT, id="a kept string that became a length is a parse failure ⚖"),
    pytest.param(GOOD, R(_r(_m("m-a", {"len": 4})), LATER), "parse-failed", "T0", KEPT, id="a length under the visibility is a parse failure"),
    pytest.param(GOOD, R(_r(_m("m-a", ver={"len": 6})), LATER), "parse-failed", "T0", KEPT,
                 id="a length under the minimal client version is a parse failure"),
    pytest.param(GOOD, R(_r(_m("m-a", "")), LATER), "parse-failed", "T0", KEPT, id="an empty string is a parse failure"),
    pytest.param(GOOD, R(_r(_m("m-a"), {"slug": "m-b", "minimal_client_version": "0.155.0"}), LATER), "parse-failed", "T0", KEPT,
                 id="a model without its visibility refuses the whole record"),
    pytest.param(GOOD, R(_r("m-a"), LATER), "parse-failed", "T0", KEPT, id="an entry that is no object is a parse failure"),
    pytest.param(GOOD, R(json.dumps({"models": {"m-a": "list"}}), LATER), "parse-failed", "T0", KEPT, id="a models that is no list is a parse failure"),
    pytest.param(GOOD, R(json.dumps(["m-a"]), LATER), "parse-failed", "T0", KEPT, id="a record that is no object is a parse failure"),
    pytest.param(GOOD, R(json.dumps({"data": []}), LATER), "parse-failed", "T0", KEPT, id="an answer without `models` is a parse failure"),
    pytest.param(GOOD, R(_r(), LATER), "parse-failed", "T0", KEPT, id="an empty list is refused, the last good stands ⚖"),
    pytest.param("none", R(json.dumps({"data": []}), "T0"), "parse-failed", "null", "none", id="a refused first record leaves an empty view"),
    pytest.param("none", "none", "not-recorded", "null", "none", id="no record is not an error ⚖"),
    pytest.param("none", FAILURE, "not-recorded", "null", "none", id="a source with only a recorded failure is not recorded ⚖"),
]


@pytest.mark.parametrize(("snapshot", "record", "expected_last_outcome", "expected_fetched_at", "expected_models"), REFUSE_ROWS,
                         ids=[p.id for p in REFUSE_ROWS])
async def test_a_refused_record_keeps_the_last_good(gateways, store, clock, snapshot, record, expected_last_outcome, expected_fetched_at, expected_models):
    world("policy-codex", upstream="codex-models record as the row says")
    row(snapshot=snapshot, record=record)
    with given(f"snapshot = {snapshot}; record = {record[:80]}"):
        _seed_snapshot(store, snapshot)
        _put(store, record)
        app = gateways.build(store)
        clock.t = T0 + 21660
    with when("GET /catalog/codex"):
        r = await _get(app)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome), fetched_at=(doc["source"]["fetched_at"], _null(expected_fetched_at)),
             models=(_spell(doc["models"]), expected_models))


# ── Kept across a restart (codex) ────────────────────────────────────────────────────────────
def _stored(record: str) -> str:
    return f"snapshot {GOOD}; the record on file is {record}"


RESTART_ROWS = [
    pytest.param(_stored(R(_r(_m("m-a")), "T0")), "T0 + 3600 s", "ok", "T0", KEPT, id="after a restart an unchanged record shows the same rows"),
    pytest.param(_stored(R(json.dumps({"data": []}), LATER)), "T0 + 21700 s", "parse-failed", "T0", KEPT,
                 id="after a restart a refused record still shows the last good"),
]


@pytest.mark.parametrize(("stored", "restart_at", "expected_last_outcome", "expected_fetched_at", "expected_models"), RESTART_ROWS,
                         ids=[p.id for p in RESTART_ROWS])
async def test_kept_across_a_restart(gateways, store, clock, settings, stored, restart_at, expected_last_outcome, expected_fetched_at, expected_models):
    world("policy-codex", upstream="codex-models record as the row says")
    row(stored=stored, restart_at=restart_at)
    snapshot, _, record = stored.removeprefix("snapshot ").partition("; the record on file is ")
    with given(f"gateway #1 holds {stored}"):
        _seed_snapshot(store, snapshot)
        _put(store, record)
        gateways.build(store)
        store.close()
    with when(f"gateway #2 starts on the same DB at {restart_at}; GET /catalog/codex"):
        clock.t = T0 + at_offset(restart_at)
        second = gateways.build(Store(settings.db_path))
        r = await _get(second)
    doc = r.json()
    attach_json("the view", doc)
    verdicts(last_outcome=(doc["source"]["last_outcome"], expected_last_outcome), fetched_at=(doc["source"]["fetched_at"], _null(expected_fetched_at)),
             models=(_spell(doc["models"]), expected_models))


# ── No read of its own ───────────────────────────────────────────────────────────────────────
NO_READ_ROWS = [
    pytest.param(R(_r(_m("m-a")), "T0"), "`GET /catalog/codex` twice, no token", "200, 200", 0, id="the view reads the store, never the vendor ⚖"),
    pytest.param("none", "`GET /catalog/codex`, no token", "200", 0, id="no record, no credential, still 200"),
]


@pytest.mark.parametrize(("record", "calls", "expected_status", "expected_models_requests"), NO_READ_ROWS, ids=[p.id for p in NO_READ_ROWS])
async def test_no_read_of_its_own(gateways, store, clock, codex_upstream, record, calls, expected_status, expected_models_requests):
    world("policy-codex", upstream="codex upstream counting GET /models")
    row(record=record, calls=calls)
    n = 2 if "twice" in calls else 1
    with given(f"record = {record[:80]}"):
        _put(store, record)
        app = gateways.build(store)
        clock.t = T0 + 60
    with when(f"{calls} (no Authorization header)"):
        statuses = [(await _get(app)).status_code for _ in range(n)]
    verdicts(status=(", ".join(map(str, statuses)), expected_status), models_requests=(len(codex_upstream.models_requests), expected_models_requests))


# ── The view's shape (codex) ─────────────────────────────────────────────────────────────────
SHAPE_ROWS = [pytest.param(R(_r(_m("m-a")), "T0"), "exactly the schema's required keys", id="the view's shape is the schema's")]


@pytest.mark.parametrize(("record", "expected_shape"), SHAPE_ROWS, ids=[p.id for p in SHAPE_ROWS])
async def test_the_views_shape(gateways, store, clock, record, expected_shape):
    world("policy-codex", upstream="codex-models record fetched T0")
    row(record=record, shape=expected_shape)
    with given(f"record = {record}"):
        _put(store, record)
        app = gateways.build(store)
        clock.t = T0 + 60
    with when("GET /catalog/codex"):
        doc = (await _get(app)).json()
    out = SCHEMA["output"]
    row_req = SCHEMA["$defs"]["model_row"]["required"]
    src_req = SCHEMA["$defs"]["source_state"]["required"]
    blk_req = SCHEMA["$defs"]["canary_block"]["required"]
    same = (sorted(doc) == sorted(out["required"]) and all(sorted(m) == sorted(row_req) for m in doc["models"])
            and sorted(doc["source"]) == sorted(src_req) and sorted(doc["canary"]) == sorted(blk_req))
    attach_json("compared", {"view": sorted(doc), "row": sorted(doc["models"][0]), "source": sorted(doc["source"]),
                             "canary": sorted(doc["canary"]),
                             "required": {"view": out["required"], "row": row_req, "source": src_req, "canary": blk_req}})
    verdicts(shape=("exactly the schema's required keys" if same else f"MISMATCH {doc}", expected_shape))
