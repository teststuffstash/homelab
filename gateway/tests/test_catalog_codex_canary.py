"""GW-CATALOG-CODEX-CANARY — the codex rail's entry canary: a codex id the catalog lists enters the candidates on one
clean turn through the gateway (specs/endpoints/catalog-codex.md §GW-CATALOG-CODEX-CANARY).

World: policy-codex · wire-codex · codex-canary (the declaration file `GATEWAY_CODEX_CANARY` names; the one row that
says `policy-default` runs in that world instead). T0 = the `codex-models` record's `fetched_at` = the test clock's
origin. The record lists `m-n`, `m-g`, `m-e`, `m-f` (visibility `list`) and `m-h` (`hide`); the outcome store holds
`codex/m-e`: 3 clean of 3 judged and `codex/m-f`: 0 clean of 2 judged (both `harness-gave-up`). The tables are the spec's,
verbatim; the header is the parameter list.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.codex import CodexBackend
from agent_gateway.headroom import ReportError
from agent_gateway.oauth import Record
from agent_gateway.store import Store

from ._catalog_rows import T0, at_iso, at_offset
from ._catalog_world import gw_client
from ._codex_rows import row, verdicts
from ._codex_world import CODEX_BASE, body, fresh_report
from .conftest import attach_json, given, quiet, rule, when, world

pytestmark = rule("GW-CATALOG-CODEX-CANARY")

HERE = Path(__file__).resolve().parent
DECLARATION = HERE / "fixtures" / "codex-canary.json"
WIRE = HERE / "fixtures" / "wire-codex.json"
SOURCE = "codex-models"
URL = f"{CODEX_BASE}/models?client_version=0.155.0"
IDS = [("m-n", "list"), ("m-g", "list"), ("m-e", "list"), ("m-f", "list"), ("m-h", "hide")]


def _record(store: Store, fetched: float, ids=IDS) -> None:
    models = [{"slug": i, "visibility": v, "minimal_client_version": "0.144.0"} for i, v in ids]
    raw = json.dumps({"models": models}, separators=(",", ":")).encode()
    store.wire_ok(SOURCE, "account", URL, 200, "application/json", raw, hashlib.sha256(raw).hexdigest(), fetched, True)


def _history(store: Store, cid: str, classes: list[str]) -> None:
    """The outcome store's judged rides on `codex/<cid>`: one finished codex session each, a 2xx, its outcome."""
    for n, klass in enumerate(classes):
        sid = f"hist-{cid}-{n}"
        store.create_session(id=sid, stack="platform", role="worker", task=f"hist-{cid}-{n}", round=0, attempt=1, rail="codex",
                             harness="codex", model=f"codex/{cid}", created_at=T0 - 2000, expires_at=T0 - 1000, caller=None,
                             canary_provider=None, token_hash=f"hash-{sid}")
        store.record_request(sid, 200, 10, ts=T0 - 1900)
        store.add_outcome(sid, klass, None, None, None, T0 - 1800)


class Rig:
    """One store, gateways built over it (a restart = a second build on the same store), the fake codex upstream."""

    def __init__(self, settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange, store, tmp_path, codex_upstream):
        self.settings, self.policy, self.secrets, self.transport = settings, codex_policy, secrets, codex_transport
        self.clock, self.codex_store, self.exchange, self.store = clock, codex_store, exchange, store
        self.tmp, self.upstream = tmp_path, codex_upstream
        self.clients: list[httpx.AsyncClient] = []
        self.app = None

    def build(self, declaration: str | None = "codex-canary", policy=None, wire: bool = True):
        path = ""
        if declaration is not None:
            path = str(self.tmp / "codex-canary.json")
            shutil.copy(DECLARATION, path)
        client = httpx.AsyncClient(transport=self.transport)
        self.clients.append(client)
        s = dataclasses.replace(self.settings, upstreams={**self.settings.upstreams, "codex": CODEX_BASE}, codex_canary_path=path, wire_path=str(WIRE) if wire else "")
        self.app = create_app(s, policy=policy or self.policy, source=self.secrets, store=self.store, client=client, clock=self.clock,
                              codex_backend=CodexBackend(self.codex_store, self.exchange))
        return self.app

    def at(self, offset: int) -> None:
        self.clock.t = T0 + offset

    def observe(self, used=(20, 64), resets=(1000, 8000)) -> None:
        if self.app.state.codex is not None:
            try:
                self.app.state.codex.headroom.observe(fresh_report(self.clock, used=used, resets=resets))
            except ReportError:  # an observation at this very instant is already held
                pass

    def canary(self, model: str, role: str = "prober", task: str | None = None) -> dict:
        return {"stack": "platform", "role": role, "task": task or f"canary-{model}", "canary": {"model": model, "provider": "codex"}}

    async def ask(self, model: str, role: str = "prober", task: str | None = None) -> httpx.Response:
        async with gw_client(self.app) as c:
            return await c.post("/sessions", json=self.canary(model, role, task))

    async def admit(self, model: str, task: str | None = None) -> dict:
        """ARRANGE: a canary admitted now on fresh headroom (exchanges muted, one summary attached)."""
        with quiet():
            self.observe()
            r = await self.ask(model, task=task)
        doc = r.json()
        assert doc.get("decision") == "dispatch", r.text
        attach_json(f"arranged: canary on {model} admitted", {"session": doc["session"]["id"], "rail": doc["rail"], "model": doc["model"]})
        return doc

    async def turn(self, doc: dict, behaviour: str = "upstream-ok") -> int:
        self.upstream.behaviour = behaviour
        old = self.codex_store.record.credential  # the fixture's credential expires one second after T0: keep it alive across the clock
        self.codex_store.record = Record(dataclasses.replace(old, expires_at=self.clock.t + 5000), self.codex_store.record.state)
        with quiet():
            async with gw_client(self.app) as c:
                r = await c.post("/openai/v1/responses", json=body(model=doc["model"].removeprefix("codex/")),
                                 headers={"authorization": f"Bearer {doc['session']['token']}"})
        self.upstream.behaviour = "upstream-ok"
        assert r.status_code == (429 if behaviour == "upstream-429" else 200), r.text
        return r.status_code

    async def outcome(self, doc: dict, klass: str) -> None:
        with quiet():
            async with gw_client(self.app) as c:
                r = await c.post(f"/sessions/{doc['session']['id']}/outcome", json={"class": klass})
        assert r.status_code == 200, r.text

    async def view(self) -> dict:
        async with gw_client(self.app) as c:
            return (await c.get("/catalog/codex")).json()


@pytest.fixture
async def rig(settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange, store, tmp_path, codex_upstream):
    r = Rig(settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange, store, tmp_path, codex_upstream)
    _record(store, T0)
    _history(store, "m-e", ["clean"] * 3)
    _history(store, "m-f", ["harness-gave-up"] * 2)
    yield r
    for c in r.clients:
        await c.aclose()


def _canary_cell(text: str) -> str:
    return text.strip("{}").split(",")[0].strip()


def _answer(r: httpx.Response) -> dict:
    doc = r.json()
    if r.status_code != 200:
        return {"decision": str(r.status_code), "reason": doc.get("error", {}).get("code", "none"), "retry_after_s": "none"}
    return {"decision": doc["decision"], "reason": doc.get("reason", "none"), "retry_after_s": doc.get("retry_after_s", "none")}


def _hr(headroom: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """`20 % / 64 %` → the used percents; `96 % / 64 %, the 5h window resetting 1000 s after the ask` → the resets."""
    used = tuple(int(p.strip(" %")) for p in headroom.split(",")[0].split(" / "))
    return used, (1000, 8000)


# ── Admitting a codex canary ─────────────────────────────────────────────────────────────────
ADMIT_ROWS = [
    pytest.param("codex-canary", "prober", "{codex/m-n, codex}", "20 % / 64 %", "dispatch", "none", "none",
                 id="a candidate id on the view is admitted though no policy list names it"),
    pytest.param("codex-canary", "worker", "{codex/m-n, codex}", "20 % / 64 %", "400", "malformed-body", "none",
                 id="the canary role is the declaration's"),
    pytest.param("codex-canary", "prober", "{codex/m-x, codex}", "20 % / 64 %", "defer", "not-in-catalog", 21540,
                 id="an id the view does not list"),
    pytest.param("codex-canary", "prober", "{codex/m-h, codex}", "20 % / 64 %", "defer", "not-in-catalog", 21540,
                 id="a hidden id is never canaried ⚖"),
    pytest.param("codex-canary", "prober", "{codex/m-e, codex}", "20 % / 64 %", "defer", "canary-not-due", 21540,
                 id="an id that already rides clean is not due ⚖"),
    pytest.param("codex-canary", "prober", "{codex/m-n, codex}", "96 % / 64 %, the 5h window resetting 1000 s after the ask", "defer",
                 "quota-limited", 1000, id="the account's headroom outranks the canary ⚖"),
    pytest.param("none", "prober", "{codex/m-n, codex}", "20 % / 64 %", "defer", "canary-budget", 21540,
                 id="no declaration, no canary ⚖"),
]


@pytest.mark.parametrize(("declaration", "role", "canary", "headroom", "expected_decision", "expected_reason", "expected_retry_after_s"),
                         ADMIT_ROWS, ids=[p.id for p in ADMIT_ROWS])
async def test_admitting_a_codex_canary(rig, declaration, role, canary, headroom, expected_decision, expected_reason, expected_retry_after_s):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(declaration=declaration, role=role, canary=canary, headroom=headroom, expected_decision=expected_decision,
        expected_reason=expected_reason, expected_retry_after_s=expected_retry_after_s)
    with given(f"declaration = {declaration}; the record lists m-n, m-g, m-e, m-f (list) and m-h (hide); headroom {headroom}"):
        rig.build(None if declaration == "none" else declaration)
        rig.at(60)
        used, resets = _hr(headroom)
        rig.observe(used, resets)
    with when(f"POST /sessions {{role: {role}, canary: {canary}}}"):
        r = await rig.ask(_canary_cell(canary), role=role)
    a = _answer(r)
    verdicts(decision=(a["decision"], expected_decision), reason=(a["reason"], expected_reason),
             retry_after_s=(a["retry_after_s"], expected_retry_after_s))


# ── Not due, or held by the rail ─────────────────────────────────────────────────────────────
HELD_ROWS = [
    pytest.param("a canary on m-n admitted at T0 + 60 s, outcome strike `harness-gave-up` at T0 + 60 s", "T0 + 3600 s", "defer",
                 "canary-not-due", 82860, id="an excluded id is not due inside its cooldown"),
    pytest.param("a canary on m-n admitted at T0 + 60 s, its turn answered 429 at T0 + 60 s, no outcome", "T0 + 1860 s", "defer",
                 "canary-not-due", 1800, id="a backed-off id is not due until its retry_at"),
    pytest.param("2 codex sessions from role `worker` active, neither a canary (`max_sessions` 2)", "T0 + 60 s", "defer",
                 "rail-capacity", 60, id="the rail's session cap still applies to a canary"),
    pytest.param("the codex credential record `revoked`", "T0 + 60 s", "defer", "credential-unresolved", 60,
                 id="a canary needs the rail's credential"),
    pytest.param("world `policy-default` (no codex rail), no declaration", "T0 + 60 s", "defer", "not-in-catalog", 60,
                 id="with no codex rail a codex canary names no cell ⚖"),
]


@pytest.mark.parametrize(("arranged", "at", "expected_decision", "expected_reason", "expected_retry_after_s"), HELD_ROWS,
                         ids=[p.id for p in HELD_ROWS])
async def test_not_due_or_held_by_the_rail(rig, policy, arranged, at, expected_decision, expected_reason,
                                           expected_retry_after_s):
    world("policy-default" if "policy-default" in arranged else "policy-codex",
          upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(arranged=arranged, at=at, expected_decision=expected_decision, expected_reason=expected_reason,
        expected_retry_after_s=expected_retry_after_s)
    with given(f"arranged = {arranged}"):
        if "policy-default" in arranged:
            rig.build(None, policy=policy, wire=False)
        else:
            rig.build()
        rig.at(60)
        if arranged.startswith("a canary on m-n"):
            doc = await rig.admit("codex/m-n")
            if "429" in arranged:
                await rig.turn(doc, "upstream-429")
            else:
                await rig.turn(doc)
                await rig.outcome(doc, "harness-gave-up")
        elif arranged.startswith("2 codex sessions"):
            with quiet():
                rig.observe()
                async with gw_client(rig.app) as c:
                    for n in range(2):
                        r = await c.post("/sessions", json={"stack": "platform", "role": "worker", "harness": "codex", "rail": "codex",
                                                            "task": f"fill-{n}"})
                        assert r.json()["decision"] == "dispatch", r.text
            attach_json("arranged: 2 worker sessions on rail codex", {"active": 2})
        elif "revoked" in arranged:
            rig.codex_store.record = Record(rig.codex_store.record.credential, "revoked")
        rig.at(int(at_offset(at)))
        rig.observe()
    with when(f"POST /sessions {{role: prober, canary: {{codex/m-n, codex}}}} at {at}"):
        r = await rig.ask("codex/m-n")
    a = _answer(r)
    verdicts(decision=(a["decision"], expected_decision), reason=(a["reason"], expected_reason),
             retry_after_s=(a["retry_after_s"], expected_retry_after_s))


# ── What a codex canary session is ───────────────────────────────────────────────────────────
SESSION_ROWS = [
    pytest.param("{codex/m-n, codex}", "codex", "codex/m-n", "codex",
                 id="the session rides the catalog id on the codex rail with the declared harness"),
]


@pytest.mark.parametrize(("canary", "expected_rail", "expected_model", "expected_harness"), SESSION_ROWS, ids=[p.id for p in SESSION_ROWS])
async def test_what_a_codex_canary_session_is(rig, canary, expected_rail, expected_model, expected_harness):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(canary=canary, expected_rail=expected_rail, expected_model=expected_model, expected_harness=expected_harness)
    with given("the declaration codex-canary; headroom 20 % / 64 %"):
        rig.build()
        rig.at(60)
        rig.observe()
    with when(f"POST /sessions {{role: prober, canary: {canary}}}"):
        doc = (await rig.ask(_canary_cell(canary))).json()
    assert doc["decision"] == "dispatch", doc
    sess = rig.store.get_session(doc["session"]["id"])
    attach_json("the session row", {"rail": sess.rail, "model": sess.model, "harness": sess.harness, "canary_provider": sess.canary_provider,
                                    "wire_id": sess.model.removeprefix("codex/")})
    verdicts(rail=(doc["rail"], expected_rail), model=(doc["model"], expected_model), harness=(doc["harness"], expected_harness))


# ── The verdict (codex) ──────────────────────────────────────────────────────────────────────
VERDICT_ROWS = [
    pytest.param("its one request ends completed; outcome `clean`", "eligible", "null", "null", 1, id="a clean canary makes the id eligible"),
    pytest.param("its turn answers 200; outcome strike `harness-gave-up`", "excluded", "harness-gave-up", "T0 + 86460 s", 1,
                 id="a struck canary excludes it, with the class ⚖"),
    pytest.param("struck as above; the view read at T0 + 86460 s", "candidate", "null", "null", 1,
                 id="an excluded id is a candidate again at its retry_at ⚖"),
    pytest.param("its turn answers 429; no outcome", "candidate", "null", "T0 + 3660 s", 0,
                 id="a 429'd canary is no verdict: the id backs off ⚖"),
    pytest.param("a 429'd canary at T0 + 60 s, then a canary at T0 + 3660 s whose one request ends completed and whose outcome is `clean`", "eligible", "null", "null", 1,
                 id="a verdict resets the backoff"),
]


@pytest.mark.parametrize(("rides", "expected_state", "expected_class", "expected_retry_at", "expected_admitted"), VERDICT_ROWS,
                         ids=[p.id for p in VERDICT_ROWS])
async def test_the_verdict(rig, rides, expected_state, expected_class, expected_retry_at, expected_admitted):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(rides=rides, expected_state=expected_state, expected_class=expected_class, expected_retry_at=expected_retry_at,
        expected_admitted=expected_admitted)
    with given("the declaration codex-canary; a canary on m-n admitted at T0 + 60 s"):
        rig.build()
        rig.at(60)
        doc = await rig.admit("codex/m-n")
    with when(f"rides: {rides}"):
        if "429'd canary at T0 + 60 s, then" in rides:
            await rig.turn(doc, "upstream-429")
            rig.at(3660)
            doc = await rig.admit("codex/m-n", task="canary-m-n-second")
            await rig.turn(doc)
            await rig.outcome(doc, "clean")
        elif "429" in rides:
            await rig.turn(doc, "upstream-429")
        elif "clean" in rides:
            await rig.turn(doc)
            await rig.outcome(doc, "clean")
        else:
            await rig.turn(doc)
            await rig.outcome(doc, "harness-gave-up")
        if "the view read at T0 + 86460 s" in rides:
            rig.at(86460)
        v = await rig.view()
    m = next(x for x in v["models"] if x["id"] == "m-n")
    want = None if expected_retry_at == "null" else at_iso(expected_retry_at)
    verdicts(state=(m["state"], expected_state), klass=(m["class"] or "null", expected_class),
             retry_at=(m["retry_at"], want), admitted=(v["canary"]["admitted_this_refresh"], expected_admitted))


# ── How the ride ended ───────────────────────────────────────────────────────────────────────
ENDED_BEHAVIOUR = {"completed": "upstream-ok", "failed": "upstream-stream-failed", "incomplete": "upstream-stream-incomplete",
                   "429": "upstream-429"}
ENDED_ROWS = [
    pytest.param("completed, completed", "clean", "eligible", "null", "null", "T0 + 60 s", 1, id="every request completed: eligible"),
    pytest.param("completed, failed", "clean", "candidate", "null", "null", "T0 + 60 s", 1,
                 id="the first completes and the last fails: a reported clean is no pass ⚖"),
    pytest.param("failed", "clean", "candidate", "null", "null", "T0 + 60 s", 1, id="none completes: a reported clean is no pass"),
    pytest.param("completed, incomplete", "clean", "candidate", "null", "null", "T0 + 60 s", 1, id="an incomplete last answer is no pass"),
    pytest.param("failed, completed", "clean", "eligible", "null", "null", "T0 + 60 s", 1,
                 id="a failure the ride recovered from does not count ⚖"),
    pytest.param("none", "clean", "candidate", "null", "null", "T0 + 60 s", 1, id="a clean with no request recorded is no pass ⚖"),
    pytest.param("completed, 429", "clean", "candidate", "null", "T0 + 3660 s", "T0 + 60 s", 0,
                 id="a 429 last is no verdict, though an earlier request completed ⚖"),
    pytest.param("429, completed", "clean", "eligible", "null", "null", "T0 + 60 s", 1, id="a 429 the ride got past does not count"),
    pytest.param("429", "harness-gave-up", "candidate", "null", "T0 + 3660 s", "T0 + 60 s", 0,
                 id="a strike after a 429 last is no verdict either ⚖"),
    pytest.param("429, completed", "harness-gave-up", "excluded", "harness-gave-up", "T0 + 86460 s", "T0 + 60 s", 1,
                 id="a strike on a ride that got past its 429 excludes ⚖"),
    pytest.param("completed, failed", "none", "candidate", "null", "null", "T0 + 60 s", 1,
                 id="a ride nobody reports is a try without a verdict"),
]


def _iso(cell: str) -> str | None:
    return None if cell == "null" else at_iso(cell)


@pytest.mark.parametrize(("requests", "outcome", "expected_state", "expected_class", "expected_retry_at", "expected_last_tried",
                          "expected_admitted"), ENDED_ROWS, ids=[p.id for p in ENDED_ROWS])
async def test_how_the_ride_ended(rig, requests, outcome, expected_state, expected_class, expected_retry_at, expected_last_tried,
                                  expected_admitted):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(requests=requests, outcome=outcome, expected_state=expected_state, expected_class=expected_class,
        expected_retry_at=expected_retry_at, expected_last_tried=expected_last_tried, expected_admitted=expected_admitted)
    with given("the declaration codex-canary; a canary on m-n admitted at T0 + 60 s"):
        rig.build()
        rig.at(60)
        doc = await rig.admit("codex/m-n")
    with when(f"its requests end: {requests}; then the outcome {outcome}"):
        for ended in ([] if requests == "none" else [x.strip() for x in requests.split(",")]):
            await rig.turn(doc, ENDED_BEHAVIOUR[ended])
        if outcome != "none":
            await rig.outcome(doc, outcome)
        v = await rig.view()
    m = next(x for x in v["models"] if x["id"] == "m-n")
    verdicts(state=(m["state"], expected_state), klass=(m["class"] or "null", expected_class),
             retry_at=(m["retry_at"], _iso(expected_retry_at)), last_tried=(m["last_tried_at"], _iso(expected_last_tried)),
             admitted=(v["canary"]["admitted_this_refresh"], expected_admitted))


# ── The ids around it ────────────────────────────────────────────────────────────────────────
AROUND_ROWS = [
    pytest.param("nothing", "candidate", "null", id="an id never tried"),
    pytest.param("a canary admitted at T0 − 86400 s, reported `clean`, its requests on file without how they ended", "eligible",
                 "T0 − 86400 s", id="a verdict from before the gateway recorded how requests end stands ⚖"),
]


@pytest.mark.parametrize(("before", "expected_state", "expected_last_tried"), AROUND_ROWS, ids=[p.id for p in AROUND_ROWS])
async def test_the_ids_around_it(rig, before, expected_state, expected_last_tried):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(before=before, expected_state=expected_state, expected_last_tried=expected_last_tried)
    with given(f"before = {before}"):
        rig.build()
        rig.at(60)
        if before != "nothing":
            then = T0 - 86400
            rig.store.create_session(id="old-canary", stack="platform", role="prober", task="old-canary", round=0, attempt=1, rail="codex",
                                     harness="codex", model="codex/m-n", created_at=then, expires_at=then + 600, caller=None,
                                     canary_provider="codex", token_hash="hash-old-canary")
            rig.store.record_request("old-canary", 200, 10, ts=then + 5)  # no `ended`: written before the gateway kept it
            rig.store.add_outcome("old-canary", "clean", None, None, None, then + 30)
            rig.store.codex_cell_set("m-n", "eligible", None, then + 30, None)
    with when("GET /catalog/codex"):
        v = await rig.view()
    m = next(x for x in v["models"] if x["id"] == "m-n")
    verdicts(state=(m["state"], expected_state), last_tried=(m["last_tried_at"], _iso(expected_last_tried)))


# ── An id that already rides ─────────────────────────────────────────────────────────────────
RIDES_ROWS = [
    pytest.param("m-e (3 clean of 3 judged)", "eligible", id="an id with a clean judged ride is eligible without a canary ⚖"),
    pytest.param("m-f (0 clean of 2 judged)", "candidate", id="an id with judged rides and none clean stays a candidate ⚖"),
]


@pytest.mark.parametrize(("id", "expected_state"), RIDES_ROWS, ids=[p.id for p in RIDES_ROWS])
async def test_an_id_that_already_rides(rig, id, expected_state):
    world("policy-codex", upstream="codex-models record fetched T0")
    row(id=id, expected_state=expected_state)
    with given("no declaration needed; the outcome store holds the rides"):
        rig.build()
        rig.at(60)
    with when("GET /catalog/codex"):
        v = await rig.view()
    cid = id.split(" ")[0]
    verdicts(state=(next(x for x in v["models"] if x["id"] == cid)["state"], expected_state))


# ── The cap (codex) ──────────────────────────────────────────────────────────────────────────
CAP_ROWS = [
    pytest.param("1 (on m-g, still riding)", "—", "T0 + 60 s", "defer", "canary-budget", 21540, 1,
                 id="the cap is a count per refresh, never a price ⚖"),
    pytest.param("1 (on m-g: its turn answered 429, no outcome)", "—", "T0 + 60 s", "dispatch", "none", "none", 1,
                 id="a 429'd canary consumes no admission ⚖"),
    pytest.param("1 (on m-g, still riding)", "a pod roll at T0 + 3600 s", "T0 + 3660 s", "defer", "canary-budget", 17940, 1,
                 id="a restart inside the window keeps the count ⚖"),
    pytest.param("1 (on m-g, still riding)", "a record fetched at T0 + 21600 s, listing the same five ids, is on file", "T0 + 21660 s",
                 "dispatch", "none", "none", 1, id="the next record opens the next window, with no view read between ⚖"),
    pytest.param("1 (on m-g, still riding)", "no record newer than T0", "T0 + 21700 s", "defer", "canary-budget", 60, 1,
                 id="a late probe keeps the window closed and the retry short ⚖"),
]


@pytest.mark.parametrize(("before", "then", "at", "expected_decision", "expected_reason", "expected_retry_after_s", "expected_admitted"),
                         CAP_ROWS, ids=[p.id for p in CAP_ROWS])
async def test_the_cap(rig, before, then, at, expected_decision, expected_reason, expected_retry_after_s, expected_admitted):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(before=before, then=then, at=at, expected_decision=expected_decision, expected_reason=expected_reason,
        expected_retry_after_s=expected_retry_after_s, expected_admitted=expected_admitted)
    with given(f"before = {before}; then = {then}"):
        rig.build()
        rig.at(60)
        doc = await rig.admit("codex/m-g")
        if "429" in before:
            await rig.turn(doc, "upstream-429")
        if then.startswith("a pod roll"):
            rig.at(3600)
            rig.build()
        elif then.startswith("a record fetched"):
            _record(rig.store, T0 + 21600)
        rig.at(int(at_offset(at)))
        rig.observe()
    with when(f"POST /sessions {{role: prober, canary: {{codex/m-n, codex}}}} at {at}"):
        r = await rig.ask("codex/m-n")
    a = _answer(r)
    admitted = rig.store.canary_sessions_since(rig.store.snapshot_load(SOURCE)[0], "codex")
    verdicts(decision=(a["decision"], expected_decision), reason=(a["reason"], expected_reason),
             retry_after_s=(a["retry_after_s"], expected_retry_after_s),
             admitted=(admitted, expected_admitted))


# ── The view (codex canary) ──────────────────────────────────────────────────────────────────
def _spell(models: list[dict]) -> str:
    return ", ".join(f"{m['id']} · {m['state']} · {m['class'] or 'null'} · {m['retry_at'] or 'null'}" for m in models)


VIEW_ROWS = [
    pytest.param("codex-canary", "one canary on m-n: its one request ends completed, outcome `clean`",
                 "m-n · eligible · null · null, m-g · candidate · null · null, m-e · eligible · null · null, "
                 "m-f · candidate · null · null, m-h · candidate · null · null",
                 "declared true, max_per_refresh 1, admitted_this_refresh 1", id="the view shows each id's state and the window's count"),
    pytest.param("none", "none",
                 "m-n · candidate · null · null, m-g · candidate · null · null, m-e · eligible · null · null, "
                 "m-f · candidate · null · null, m-h · candidate · null · null",
                 "declared false, max_per_refresh null, admitted_this_refresh 0", id="no declaration: the block says so"),
]


@pytest.mark.parametrize(("declaration", "rides", "expected_models", "expected_canary"), VIEW_ROWS, ids=[p.id for p in VIEW_ROWS])
async def test_the_view(rig, declaration, rides, expected_models, expected_canary):
    world("policy-codex", upstream="wire-codex · codex-canary · codex-models record fetched T0")
    row(declaration=declaration, rides=rides, expected_models=expected_models, expected_canary=expected_canary)
    with given(f"declaration = {declaration}; rides = {rides}"):
        rig.build(None if declaration == "none" else declaration)
        rig.at(60)
        if rides != "none":
            doc = await rig.admit("codex/m-n")
            await rig.turn(doc)
            await rig.outcome(doc, "clean")
    with when("GET /catalog/codex"):
        v = await rig.view()
    c = v["canary"]
    spelled = f"declared {str(c['declared']).lower()}, max_per_refresh {'null' if c['max_per_refresh'] is None else c['max_per_refresh']}, " \
              f"admitted_this_refresh {c['admitted_this_refresh']}"
    verdicts(models=(_spell(v["models"]), expected_models), canary=(spelled, expected_canary))


# ── The launcher (codex) ─────────────────────────────────────────────────────────────────────
LAUNCHER = HERE.parents[0] / "scripts" / "canary-codex.sh"
_AGO = {"null": None, "1 w": -7 * 86400, "2 w": -14 * 86400, "later": 3600}


def _wall_iso(offset: int | None) -> str | None:
    if offset is None:
        return None
    return datetime.datetime.fromtimestamp(time.time() + offset, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _launcher_view(models: str, canary: str) -> dict:
    """The page's cells → the view the fake server hands the launcher (the schema's model rows, the canary block)."""
    rows = []
    for cell in models.split(", "):
        mid, vis, state, retry, tried = (x.strip() for x in cell.split(" · "))
        rows.append({"id": mid, "visibility": vis, "minimal_client_version": "0.144.0", "state": state, "class": None,
                     "retry_at": _wall_iso(_AGO[retry]), "last_tried_at": _wall_iso(_AGO[tried])})
    declared, cap, admitted = (x.strip() for x in canary.split(" / "))
    return {"models": rows, "source": {}, "canary": {"declared": declared == "true", "max_per_refresh": None if cap == "null" else int(cap),
                                                      "admitted_this_refresh": int(admitted)}}


LAUNCHER_ROWS = [
    pytest.param("gpt-6-sol · list · candidate · null · null, gpt-6.3-astra · list · eligible · null · null, gpt-6.2-astra · list · candidate · null · null, "
                 "gpt-6.2-sol · list · candidate · null · null, gpt-5.6-luna · list · candidate · null · null",
                 "true / 3 / 0", "gpt-6.2-astra, gpt-6.2-sol, gpt-6-sol", 0, id="ids never tried are ridden newest first, up to the cap ⚖"),
    pytest.param("gpt-6.2-astra · list · candidate · null · 1 w, gpt-6.2-sol · list · candidate · null · 1 w, gpt-6-sol · list · candidate · null · 1 w, "
                 "gpt-6-luna · list · candidate · null · null, gpt-5.6-luna · list · candidate · null · null",
                 "true / 3 / 0", "gpt-6-luna, gpt-5.6-luna, gpt-6.2-astra", 0, id="an id that failed before waits behind the ones never tried ⚖"),
    pytest.param("gpt-6.2-astra · list · candidate · null · 1 w, gpt-6-sol · list · candidate · null · 2 w",
                 "true / 3 / 0", "gpt-6-sol, gpt-6.2-astra", 0, id="among tried ids the one tried longest ago is first ⚖"),
    pytest.param("gpt-6.9-sol · list · candidate · null · null, gpt-6.10-sol · list · candidate · null · null",
                 "true / 3 / 0", "gpt-6.10-sol, gpt-6.9-sol", 0, id="versions compare by number, not as text"),
    pytest.param("codex-next · list · candidate · null · null, gpt-6-sol · list · candidate · null · null",
                 "true / 3 / 0", "gpt-6-sol, codex-next", 0, id="an id with no number comes last ⚖"),
    pytest.param("gpt-reserve · hide · candidate · null · null, gpt-6-sol · list · candidate · null · null",
                 "true / 3 / 0", "gpt-6-sol", 0, id="a hidden id is not ridden"),
    pytest.param("gpt-6-sol · list · excluded · later · 1 w, gpt-6-luna · list · candidate · later · 1 w, gpt-5.6-luna · list · candidate · null · null",
                 "true / 3 / 0", "gpt-5.6-luna", 0, id="an excluded id and one still backing off are not due"),
    pytest.param("gpt-6.2-astra · list · candidate · null · null, gpt-6.2-sol · list · candidate · null · null",
                 "true / 3 / 2", "gpt-6.2-astra", 0, id="what the window already admitted counts"),
    pytest.param("gpt-6.3-astra · list · eligible · null · null", "true / 3 / 0", "none", 0, id="nothing due: nothing is ridden"),
    pytest.param("gpt-6-sol · list · candidate · null · null", "false / null / 0", "none", 1, id="no declaration is an error, not an empty week ⚖"),
    pytest.param("the server answers 503", "—", "none", 1, id="an unreadable view is an error"),
]


@pytest.mark.parametrize(("models", "canary", "expected_walk", "expected_exit"), LAUNCHER_ROWS, ids=[p.id for p in LAUNCHER_ROWS])
def test_the_launcher(models, canary, expected_walk, expected_exit):
    world("policy-codex", note="no gateway: a fake HTTP server hands scripts/canary-codex.sh the row's own view; stdin /dev/null; --dry-run")
    row(models=models, canary=canary, expected_walk=expected_walk, expected_exit=expected_exit)
    unreadable = models.startswith("the server answers")
    body = b"" if unreadable else json.dumps(_launcher_view(models, canary)).encode()
    seen: list[str] = []

    class View(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(503 if unreadable else 200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), View)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with when("bash scripts/canary-codex.sh --dry-run < /dev/null, AGENT_GATEWAY_URL = the fake serving the view"):
            r = subprocess.run(["bash", str(LAUNCHER), "--dry-run"], env={**os.environ, "AGENT_GATEWAY_URL": f"http://127.0.0.1:{srv.server_port}"},
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, check=False)
            attach_json("the launcher's output", {"exit": r.returncode, "stdout": r.stdout, "stderr": r.stderr, "requests": seen})
    finally:
        srv.shutdown()
        srv.server_close()
    walk = re.findall(r"^== canary \d+/\d+: (\S+)$", r.stdout, re.M)
    verdicts(walk=(", ".join(walk) or "none", expected_walk), exit=(r.returncode, expected_exit))
