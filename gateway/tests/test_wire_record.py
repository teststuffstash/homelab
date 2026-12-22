"""GW-WIRE-RECORD — the gateway keeps each vendor read's latest answer (specs/endpoints/wire.md §The recorder).

World: policy-codex · the fake vendor (tests/_catalog_world.py: `catalog-*`, `config-*`) for the Go
catalog's reads, the codex usage fake (tests/fixtures/codex-usage-observed.json) for the account poll.
T0 = the test clock (2027-01-15T08:00:00Z). The tables are the spec's, verbatim; the header is the
parameter list (`class` is `source_class` here — a column cannot be a Python keyword).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging

import httpx
import pytest
from starlette.responses import JSONResponse

from agent_gateway.codex import CodexBackend, CodexRail
from agent_gateway.codex_usage import UsagePoll
from agent_gateway.config import Policy
from agent_gateway.metrics import Metrics
from agent_gateway.wire import WireDeclarationError, parse_declarations

from ._catalog_rows import T0, at_offset
from ._catalog_world import catalog_doc, limits_doc
from ._codex_rows import row, verdicts
from ._codex_world import CODEX_BASE, CODEX_POLICY, creds
from ._rows import enter_world
from .conftest import (
    GO_KEY,
    SUBSCRIPTION_HEADERS,
    attach_json,
    bearer,
    given,
    open_session,
    quiet,
    rule,
    when,
    world,
)
from .test_codex_usage_poll import usage_doc

pytestmark = rule("GW-WIRE-RECORD")

CODEX_USAGE_URL = "https://codex.test/backend-api/wham/usage"


def _bytes_of(behaviour: str) -> bytes:
    """What the fake vendor's catalog read answers for `behaviour`, byte for byte."""
    return JSONResponse(catalog_doc(behaviour)).body


async def _read(cworld, vendor, vendor_transport, clock, reads: str):
    """`catalog-ok at T0, then catalog-503 at T0 + 60 s` → the config source refreshed once per step."""
    app = cworld.build()
    steps = [s.strip() for s in reads.replace("then ", "").split(",")]
    for step in steps:
        behaviour, _, at = step.partition(" at ")
        clock.t = T0 + (at_offset(at) if at else 0)
        vendor.catalog = behaviour if behaviour.startswith("catalog-") else "catalog-ok"
        if behaviour.endswith("-down"):
            vendor_transport.down.add("catalog")
        with quiet():
            await app.state.catalog.refresh_source("config")
    return app


def _stored(app, source: str) -> dict:
    return app.state.store.wire_get(source) or {}


def _strings_only_as_len(doc) -> bool:
    """Independent of the recorder's own walk: no str value anywhere in the stored structure."""
    if isinstance(doc, dict):
        if set(doc) == {"len"}:
            return isinstance(doc["len"], int)
        return all(_strings_only_as_len(v) for v in doc.values())
    if isinstance(doc, list):
        return all(_strings_only_as_len(v) for v in doc)
    return not isinstance(doc, str)


def _leaves(doc, path="", raw_strings=False) -> dict:
    """Key path -> leaf: numbers/booleans/null as themselves, a string as its length (`{"len": n}` stored, or the raw string's length)."""
    if isinstance(doc, dict) and set(doc) == {"len"} and not raw_strings:
        return {path: f"len={doc['len']}"}
    if isinstance(doc, dict):
        return {k: v for key, val in doc.items() for k, v in _leaves(val, f"{path}/{key}", raw_strings).items()}
    if isinstance(doc, list):
        return {k: v for i, val in enumerate(doc) for k, v in _leaves(val, f"{path}[{i}]", raw_strings).items()}
    if isinstance(doc, str):
        return {path: f"len={len(doc)}"}
    return {path: doc}


def _expected_embedded(doc):
    """The structure an embedded document must keep, derived from the raw fixture independently of the recorder:
    strings -> {"len": n} (a JSON-number string like a price is a string, so a length too)."""
    if isinstance(doc, dict):
        return {k: _expected_embedded(v) for k, v in doc.items()}
    if isinstance(doc, list):
        return [_expected_embedded(v) for v in doc]
    if isinstance(doc, str):
        return {"len": len(doc)}
    return doc


async def _mcp_kept(mcp, app, source, read, expected_source_class, expected_sha256, expected_fetched_at):
    """The openrouter-catalog world's fake MCP, refreshed once at T0 (specs/endpoints/wire.md World line)."""
    from ._catalog_rows import or_refresh
    from ._orcatalog_world import fixture
    mcp.mcp = "malformed" if "malformed" in read else "ok"
    await or_refresh(app)
    rec = _stored(app, source)
    body = json.loads(rec["body"])
    text = body["result"]["content"][0]["text"]
    raw = fixture("benchmarks-aa.json")
    want_text = {"json": _expected_embedded(raw)} if source == "openrouter-mcp-benchmarks" else {"len": len("not json at all")}
    call_id = body["id"]
    envelope = {**body, "result": {"content": [{**body["result"]["content"][0], "text": None}]}}
    want_envelope = {"jsonrpc": {"len": 3}, "id": call_id, "result": {"content": [{"type": {"len": 4}, "text": None}]}}
    attach_json("the stored record's provenance", {k: v for k, v in rec.items() if k != "body"})
    verdicts(source_class=(rec["class"], expected_source_class), stored=((envelope, text), (want_envelope, want_text)),
             sha256=(len(rec["sha256"]), 64), fetched_at=(rec["fetched_at"], T0 + at_offset(expected_fetched_at)))


class Cell(str):
    """A spec cell that carries a backslash: Allure records a parameter by `repr`, which doubles the backslash and wraps
    the cell in a quote pair, so the join would never read it back. This one reprs as itself."""

    def __repr__(self) -> str:
        return str(self)


# ── A read's answer is kept ──────────────────────────────────────────────────────────────────
NOCRED = "none (no credential, no account header)"
KEPT_ROWS = [
    pytest.param("go-models-dev", "catalog-ok at T0", NOCRED, "public", "the fake's bytes, byte-identical", "the bytes' sha256", "T0",
                 id="a public read's bytes are kept verbatim"),
    pytest.param("go-models-dev", "catalog-ok at T0, then catalog-trimmed at T0 + 21600 s", NOCRED, "public", "the later bytes", "the later bytes' sha256",
                 "T0 + 21600 s", id="a later answer replaces it"),
    pytest.param("go-models-dev", "catalog-malformed at T0", NOCRED, "public", "the malformed bytes", "their sha256", "T0",
                 id="a shape the parser refuses is still recorded ⚖"),
    pytest.param("go-limits", "limits-ok at T0", NOCRED, "public", "the fake's bytes, byte-identical", "the bytes' sha256", "T0",
                 id="the Go limits read's bytes are kept verbatim"),
    pytest.param("codex-usage", "the observed usage shape at T0, no allowlist (GATEWAY_WIRE unset)", "the codex bearer and account header", "account", "every key, number and boolean; every string `{\"len\": n}`",
                 "the raw bytes' sha256", "T0", id="an account read keeps its structure and no string value ⚖"),
    pytest.param("openrouter-mcp-benchmarks", "mcp ok at T0, no allowlist (GATEWAY_WIRE unset)", "the openrouter account key as a bearer", "account",
                 "the JSON-RPC envelope's keys, numbers, booleans and nulls, its strings `{\"len\": n}`; `result.content[0].text` = `{\"json\": …}` holding every key, "
                 "number and null of `benchmarks-aa.json` (`intelligence_index`, `coding_index`, `agentic_index` included) and each of its strings as `{\"len\": n}`",
                 "the raw bytes' sha256", "T0", id="a payload sent as one text value is kept as its structure ⚖"),
    pytest.param("openrouter-mcp-rankings", "mcp malformed at T0, no allowlist (GATEWAY_WIRE unset)", "the openrouter account key as a bearer", "account",
                 "the JSON-RPC envelope's keys, numbers, booleans and nulls, its strings `{\"len\": n}`; `result.content[0].text` = `{\"len\": n}`",
                 "the raw bytes' sha256", "T0", id="a text value that is not JSON stays its length"),
]


@pytest.mark.parametrize(("source", "read", "credential_sent", "expected_source_class", "expected_stored", "expected_sha256", "expected_fetched_at"), KEPT_ROWS,
                         ids=[p.id for p in KEPT_ROWS])
async def test_a_reads_answer_is_kept(mcp, app, cworld, vendor, vendor_transport, clock, codex_store, exchange, source, read, credential_sent, expected_source_class, expected_stored,
                                      expected_sha256, expected_fetched_at):
    world("policy-codex", upstream=read, note="the openrouter-catalog world's MCP" if source.startswith("openrouter-mcp") else None)
    row(source=source, read=read, credential_sent=credential_sent)
    if source.startswith("openrouter-mcp"):
        await _mcp_kept(mcp, app, source, read, expected_source_class, expected_sha256, expected_fetched_at)
        return
    if source == "codex-usage":
        app = cworld.build()
        raw = json.dumps(usage_doc(clock)).encode()
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, headers={"content-type": "application/json"}, content=raw)))
        rail = CodexRail(Policy.load(CODEX_POLICY).rails["codex"], clock, CodexBackend(codex_store, exchange), CODEX_BASE, app.state.store)
        poll = UsagePoll(rail, client, CODEX_USAGE_URL, Metrics(["platform"]), clock, app.state.wire)
        with when("the codex usage poll reads the account's usage at T0"):
            await poll.poll()
        await client.aclose()
        want_bytes = None
    elif source == "go-limits":
        app = cworld.build()
        with when(f"the docs source refreshes: {read}"), quiet():
            await app.state.catalog.refresh_source("docs")
        want_bytes = JSONResponse(limits_doc("limits-ok")).body
    else:
        with when(f"the config source refreshes: {read}"):
            app = await _read(cworld, vendor, vendor_transport, clock, read)
        last = read.split("then ")[-1].split(" at ")[0]
        want_bytes = _bytes_of(last.strip())
    rec = _stored(app, source)
    if want_bytes is not None:
        got_view = {"body_sha256": hashlib.sha256(rec["body"]).hexdigest(), "bytes": len(rec["body"])}
        want_view = {"body_sha256": hashlib.sha256(want_bytes).hexdigest(), "bytes": len(want_bytes)}
        want_sha = hashlib.sha256(want_bytes).hexdigest()
    else:
        doc = json.loads(rec["body"])
        assert _strings_only_as_len(doc) and b"DUMMY-SECRET" not in rec["body"]
        got_view = _leaves(doc)
        want_view = _leaves(usage_doc(clock), raw_strings=True)
        want_sha = hashlib.sha256(raw).hexdigest()
    attach_json("the stored record", {k: v for k, v in rec.items() if k != "body"})
    attach_json("compared: stored key paths and leaves", {"stored": got_view, "expected": want_view})
    verdicts(source_class=(rec["class"], expected_source_class), stored=(got_view, want_view), sha256=(rec["sha256"], want_sha),
             fetched_at=(rec["fetched_at"], T0 + at_offset(expected_fetched_at)))


# ── A failed read, a bound, a restart ────────────────────────────────────────────────────────
FAIL_ROWS = [
    pytest.param("go-models-dev", "catalog-ok at T0, then catalog-503 at T0 + 60 s", 1048576, "T0's bytes", "status 503 at the later time", "true",
                 id="a failed read keeps the last good answer and records the failure beside it ⚖"),
    pytest.param("go-models-dev", "catalog-down at T0", 1048576, "none", "unreachable", "true", id="an unreachable vendor records no bytes"),
    pytest.param("go-models-dev", "catalog-ok at T0", 600, "the first 600 bytes", "none", "false", id="an answer over the bound is cut and says so ⚖"),
    pytest.param("go-models-dev", "catalog-ok at T0, restart at T0 + 3600 s on the same store (a SQLite file)", 1048576, "T0's bytes", "none", "true",
                 id="a record survives a restart"),
]


@pytest.mark.parametrize(("source", "read", "max_bytes", "expected_last_ok", "expected_last_error", "expected_complete"), FAIL_ROWS,
                         ids=[p.id for p in FAIL_ROWS])
async def test_a_failed_read_a_bound_a_restart(cworld, vendor, vendor_transport, clock, source, read, max_bytes, expected_last_ok,
                                               expected_last_error, expected_complete):
    world("policy-codex", upstream=read)
    row(source=source, read=read, max_bytes=max_bytes)
    restart = ", restart at" in read
    reads = read.split(", restart")[0]
    with when(f"the config source refreshes: {reads} (max_bytes {max_bytes})"):
        first = cworld.build()
        first.state.wire.max_bytes = max_bytes
        steps = [s.strip() for s in reads.replace("then ", "").split(",")]
        for step in steps:
            behaviour, _, at = step.partition(" at ")
            clock.t = T0 + at_offset(at)
            vendor.catalog = behaviour
            if behaviour.endswith("-down"):
                vendor_transport.down.add("catalog")
            with quiet():
                await first.state.catalog.refresh_source("config")
        app = first
    if restart:
        with when("the gateway restarts at T0 + 3600 s on the same store (a SQLite file)"):
            first.state.store.close()
            clock.t = T0 + 3600
            app = cworld.build()
    rec = _stored(app, source)
    ok_bytes = _bytes_of("catalog-ok")
    want = {"T0's bytes": ok_bytes, "the first 600 bytes": ok_bytes[:600], "none": None}[expected_last_ok]
    got_ok = rec.get("body")
    want_error = {"status 503 at the later time": ("status 503", T0 + 60), "unreachable": ("unreachable", T0), "none": (None, None)}[expected_last_error]
    attach_json("the stored record", {k: v for k, v in rec.items() if k != "body"})
    verdicts(last_ok=(got_ok, want), last_error=((rec["last_error"], rec["last_error_at"]), want_error),
             complete=(str(bool(rec["complete"]) if rec["fetched_at"] is not None else True).lower(), expected_complete))


# ── The credential never lands in a record ──────────────────────────────────────────────────
KEY_ROWS = [
    pytest.param("go-console-config", "config-401-echo", "the Go key as a bearer", "account", "status 401", 0, 0,
                 id="a vendor answer that echoes the key is withheld ⚖"),
    pytest.param("go-console-config", "config-200-echo", "the Go key as a bearer", "account", "withheld", 0, 0,
                 id="a good answer that echoes the key is withheld whole ⚖"),
    pytest.param("go-console-config", "config-ok", "the Go key as a bearer", "account", "none", 0, 0,
                 id="a read that carried a credential is never class public ⚖"),
]


@pytest.mark.parametrize(("source", "read", "credential_sent", "expected_source_class", "expected_last_error",
                          "expected_record_fields_with_key", "expected_log_lines_with_key"), KEY_ROWS, ids=[p.id for p in KEY_ROWS])
async def test_the_credential_never_lands_in_a_record(cworld, vendor, caplog, source, read, credential_sent, expected_source_class,
                                                      expected_last_error, expected_record_fields_with_key, expected_log_lines_with_key):
    world("policy-codex", upstream=read)
    row(source=source, read=read, credential_sent=credential_sent)
    caplog.set_level(logging.DEBUG)
    app = cworld.build()
    with given(f"the console answers {read}"):
        vendor.config = read
    with when(f"the config source refreshes (the config read carries {credential_sent})"):
        with quiet():
            await app.state.catalog.refresh_source("config")
    rec = _stored(app, source)
    key = GO_KEY.encode()
    in_record = sum(1 for v in rec.values() if isinstance(v, (str, bytes)) and key in (v if isinstance(v, bytes) else v.encode()))
    lines = sum(1 for r in caplog.records if GO_KEY in r.getMessage())
    got_error = rec.get("last_error")
    verdicts(source_class=(rec.get("class"), expected_source_class), last_error=("none" if got_error is None else got_error, expected_last_error),
             record_fields_with_key=(in_record, expected_record_fields_with_key), log_lines_with_key=(lines, expected_log_lines_with_key))


# ── The account class's allowlist (GW-WIRE-PROBE's declarations file) ────────────────────────
async def _probe_answer(tmp_path, settings, secrets, store, clock, codex_store, exchange, keep_keys, answer: str):
    import dataclasses

    from agent_gateway.app import create_app
    from agent_gateway.codex import CodexBackend

    from .test_wire_probe import WIRE_CODEX
    doc = json.loads(WIRE_CODEX)
    doc["keep_keys"] = {"codex-models": keep_keys}
    f = tmp_path / "wire.json"
    f.write_text(json.dumps(doc), encoding="utf-8")
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "application/json"}, content=answer.encode())))
    s = dataclasses.replace(settings, upstreams={**settings.upstreams, "codex": CODEX_BASE}, wire_path=str(f))
    app = create_app(s, policy=Policy.load(CODEX_POLICY), source=secrets, store=store, client=client, clock=clock,
                     codex_backend=CodexBackend(codex_store, exchange))
    attach_json("declarations", doc)
    await app.state.wire_probe.tick()
    await client.aclose()
    return app


SLUG = '`{"slug": "fixture-model", "note": "hello"}`'
UNSET = "`GATEWAY_WIRE` unset, source `codex-usage`"
# the stored? cell -> the document the record must hold
STORED = {
    '`"slug": "fixture-model"`, `"note": {"len": 5}`': {"slug": "fixture-model", "note": {"len": 5}},
    "both strings as lengths": {"slug": {"len": 13}, "note": {"len": 5}},
    '`{"a": {"slug": "x"}, "slug": ["p", 3], "other": [{"len": 1}]}`': {"a": {"slug": "x"}, "slug": ["p", 3], "other": [{"len": 1}]},
    "the value as its length": {"slug": {"len": 25}},
    "the account id as its length": {"slug": {"len": 13}},
    '`"note": {"json": {"n": 3, "s": {"len": 2}}}`': {"note": {"json": {"n": 3, "s": {"len": 2}}}},
    '`"note": {"json": [1, {"len": 2}]}`': {"note": {"json": [1, {"len": 2}]}},
    '`"note": {"len": 1}`': {"note": {"len": 1}},
    '`"slug": "{\\"n\\": 3}"`': {"slug": '{"n": 3}'},
    '`"note": {"json": {"slug": "x"}}`': {"note": {"json": {"slug": "x"}}},
}
ALLOW_ROWS = [
    pytest.param("`[slug]`", SLUG, '`"slug": "fixture-model"`, `"note": {"len": 5}`', "loads", id="an allowlisted key keeps its string, every other string its length ⚖"),
    pytest.param("`[]`", SLUG, "both strings as lengths", "loads", id="no allowlist keeps no string"),
    pytest.param("`[slug]`", '`{"a": {"slug": "x"}, "slug": ["p", 3], "other": ["q"]}`',
                 '`{"a": {"slug": "x"}, "slug": ["p", 3], "other": [{"len": 1}]}`', "loads", id="an allowlisted key is kept at any depth and in a list"),
    pytest.param(UNSET, "the observed usage shape", "every string as its length", "—", id="no declarations file keeps no string ⚖"),
    pytest.param("`[slug]`", '`{"slug": "sk-ant-oat-FAKE0123456789"}` (credential-shaped, held by no rail)', "the value as its length", "loads",
                 id="an allowlisted value that matches a credential pattern is still withheld ⚖"),
    pytest.param("`[slug]`", '`{"slug": "dummy-account"}`', "the account id as its length", "loads",
                 id="an allowlisted value equal to the account id is kept as its length ⚖"),
    pytest.param("`[]`", '`{"note": "{\\"n\\": 3, \\"s\\": \\"ab\\"}"}`', '`"note": {"json": {"n": 3, "s": {"len": 2}}}`', "loads",
                 id="a string that is a JSON object is kept as its structure ⚖"),
    pytest.param("`[]`", '`{"note": "[1, \\"ab\\"]"}`', '`"note": {"json": [1, {"len": 2}]}`', "loads",
                 id="a string that is a JSON array is kept as its structure"),
    pytest.param("`[]`", '`{"note": "3"}`', '`"note": {"len": 1}`', "loads", id="a string that is a JSON scalar stays its length ⚖"),
    pytest.param("`[slug]`", Cell('`{"slug": "{\\"n\\": 3}"}`'), Cell('`"slug": "{\\"n\\": 3}"`'), "loads", id="an allowlisted key keeps its JSON string verbatim ⚖"),
    pytest.param("`[slug]`", '`{"note": "{\\"slug\\": \\"x\\"}"}`', '`"note": {"json": {"slug": "x"}}`', "loads",
                 id="the allowlist applies inside an embedded document ⚖"),
]


@pytest.mark.parametrize(("keep_keys", "answer", "expected_stored", "expected_load"), ALLOW_ROWS, ids=[p.id for p in ALLOW_ROWS])
async def test_the_account_classs_allowlist(tmp_path, settings, secrets, store, clock, codex_store, exchange, keep_keys, answer, expected_stored, expected_load):
    world("policy-codex", upstream="wire-codex")
    row(keep_keys=keep_keys, answer=answer)
    if keep_keys == UNSET:
        from agent_gateway.app import create_app
        app = create_app(settings, policy=Policy.load(CODEX_POLICY), source=secrets, store=store, clock=clock)
        raw = json.dumps(usage_doc(clock)).encode()
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, headers={"content-type": "application/json"}, content=raw)))
        rail = CodexRail(Policy.load(CODEX_POLICY).rails["codex"], clock, CodexBackend(codex_store, exchange), CODEX_BASE, app.state.store)
        with when("the codex usage poll reads the account's usage with no declarations file"):
            await UsagePoll(rail, client, CODEX_USAGE_URL, Metrics(["platform"]), clock, app.state.wire).poll()
        await client.aclose()
        stored = _strings_only_as_len(json.loads(app.state.store.wire_get("codex-usage")["body"]))
        verdicts(stored=("every string as its length" if stored else "a string kept", expected_stored), load=("—", expected_load))
        return
    keys = [k.strip() for k in keep_keys.strip("`[]").split(",") if k.strip()]
    text, _, note = answer.removeprefix("`").partition("`")  # the cell: the JSON, then what the row says about a value
    if "held by no rail" in note:
        held = {base64.b64decode(v).decode() for sec in secrets.secrets.values() for v in sec["data"].values()}
        held |= {v for c in creds(clock) for v in (c.access_token, c.refresh_token)} | {GO_KEY}
        with given(f"the answer's value is {note.strip(' ()')}: no credential of the world equals it"):
            assert held and not any(v in text for v in held), "the row's value is a credential the world holds"
    with when(f"the codex-models probe reads an answer with keep_keys {keys}"):
        app = await _probe_answer(tmp_path, settings, secrets, store, clock, codex_store, exchange, keys, text)
    stored = json.loads(app.state.store.wire_get("codex-models")["body"])
    attach_json("the stored record", stored)
    verdicts(stored=(stored, STORED[expected_stored]), load=("loads", expected_load))


# ── What an allowlist may not name ───────────────────────────────────────────────────────────
NAME_ROWS = [
    pytest.param("`[email]`", "refused, naming email", id="an identity key can never be allowlisted ⚖"),
    pytest.param("`[account_id]`", "refused, naming account_id", id="an account id is an identity key"),
    pytest.param("`[user_id]`", "refused, naming user_id", id="a user id is an identity key"),
    pytest.param("`[access_token]`", "refused, naming access_token", id="a token-named key is never allowlisted"),
    pytest.param("`[Set-Cookie]`", "refused, naming Set-Cookie", id="a cookie-named key is never allowlisted"),
    pytest.param("`[client_secret]`", "refused, naming client_secret", id="a secret-named key is never allowlisted"),
]


@pytest.mark.parametrize(("keep_keys", "expected_load"), NAME_ROWS, ids=[p.id for p in NAME_ROWS])
def test_what_an_allowlist_may_not_name(keep_keys, expected_load):
    world("policy-codex", upstream="wire-codex")
    row(keep_keys=keep_keys)
    key = keep_keys.strip("`[]")
    with when(f"a declarations file allowlists {key}"):
        try:
            parse_declarations({"keep_keys": {"codex-usage": [key]}}, ["codex"])
            got = "loads"
        except WireDeclarationError as e:
            got = f"refused, naming {key}" if key in str(e) else "refused"
    verdicts(load=(got, expected_load))


# ── A relayed answer's header is kept ────────────────────────────────────────────────────────
H1 = '{"a": {"name": "abcde", "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}'
H2 = '{"a": {"name": "xyz", "used": 0.41, "full": false}}'
HEADERS = {"H1": H1, "H2": H2, "not-json": "not-json", "no such header": None}
S1 = '{"a": {"name": {"len": 5}, "used": 0.39, "full": false}, "b": {"k1": {"used": 0.5, "at": 1792274400}}}'
S2 = '{"a": {"name": {"len": 3}, "used": 0.41, "full": false}}'
SONNET, FABLE = "anthropic-usage-scopes-sonnet", "anthropic-usage-scopes-fable"
RELAY_ROWS = [
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1", SONNET, "account", S1, "none", "T0",
                 id="a relayed answer's usage-scopes header is kept as structure ⚖"),
    pytest.param("policy-codex · upstream-ok", "T0: no such header", SONNET, "—", "—", "—", "—",
                 id="an answer without the header records nothing"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1, T0 + 299 s: H2", SONNET, "account", S1, "none", "T0",
                 id="a second answer inside the span is not recorded ⚖"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1, T0 + 300 s: H2", SONNET, "account", S2, "none", "T0 + 300 s",
                 id="an answer after the span replaces the record"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1, T0 + 10 s (strongest): H2", FABLE, "account", S2, "none", "T0 + 10 s",
                 id="each model has its own source ⚖"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1, T0 + 300 s: not-json", SONNET, "account", S1, "unparsable at T0 + 300 s", "T0",
                 id="a header that is no JSON object keeps the last good answer ⚖"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: H1, T0 + 10 s: not-json", SONNET, "account", S1, "none", "T0",
                 id="a header that is no JSON object, inside the span, is not recorded ⚖"),
    pytest.param("policy-codex · upstream-ok-usage", "T0: not-json, T0 + 10 s: H1", SONNET, "account", "—", "unparsable at T0", "—",
                 id="a recorded failure starts a span too ⚖"),
]


def _calls(cell: str):
    for part in cell.split(", T0"):
        part = part if part.startswith("T0") else "T0" + part
        when_, _, header = part.partition(": ")
        strongest = when_.endswith(" (strongest)")
        yield at_offset(when_.removesuffix(" (strongest)")), strongest, header.strip()


@pytest.mark.parametrize(("world", "calls", "source", "expected_source_class", "expected_stored", "expected_last_error", "expected_fetched_at"),
                         RELAY_ROWS, ids=[p.id for p in RELAY_ROWS])
async def test_a_relayed_answers_header_is_kept(codex_app, codex_gw, upstreams, clock, world, calls, source, expected_source_class,
                                                expected_stored, expected_last_error, expected_fetched_at):
    enter_world(world)
    row(world=world, calls=calls, source=source)
    fake = upstreams["anthropic"]
    if world.endswith("upstream-ok-usage"):
        fake.rate_headers = dict(SUBSCRIPTION_HEADERS)
    sessions: dict[bool, dict] = {}
    for n, (offset, strongest, header) in enumerate(_calls(calls)):
        clock.t = T0 + offset
        fake.scopes_header = HEADERS[header]
        if strongest not in sessions:
            with quiet():
                sessions[strongest] = await open_session(codex_gw, role="reviewer", task=f"specs-review homelab#27{n}",
                                                         **({"prefer": "strongest"} if strongest else {}))
        doc = sessions[strongest]
        with when(f"the reviewer's call rides {doc['model']} at T0 + {offset:g} s and the fake answers with usage-scopes {header}"), quiet():
            r = await codex_gw.post("/anthropic/v1/messages", headers=bearer(doc),
                                    json={"model": doc["model"].removeprefix("claude/"), "max_tokens": 8, "messages": [{"role": "user", "content": "hi"}]})
        assert r.status_code == 200, r.text
    rec = codex_app.state.store.wire_get(source)
    attach_json("the stored record", {k: v for k, v in (rec or {}).items() if k != "body"})
    if expected_last_error == "—":
        got_error, want_error = ("—" if rec is None else "has a record"), "—"
    elif expected_last_error == "none":
        got_error, want_error = (rec["last_error"], rec["last_error_at"]), (None, None)
    else:
        text, _, at = expected_last_error.partition(" at ")
        got_error, want_error = (rec["last_error"], rec["last_error_at"]), (text, T0 + at_offset(at))
    got_stored = "—" if rec is None or rec["fetched_at"] is None else json.loads(rec["body"])
    want_stored = "—" if expected_stored == "—" else json.loads(expected_stored)
    got_fetched = "—" if rec is None or rec["fetched_at"] is None else rec["fetched_at"]
    want_fetched = "—" if expected_fetched_at == "—" else T0 + at_offset(expected_fetched_at)
    verdicts(source_class=("—" if rec is None else rec["class"], expected_source_class), stored=(got_stored, want_stored),
             last_error=(got_error, want_error), fetched_at=(got_fetched, want_fetched))
    if rec is not None and rec["fetched_at"] is not None:
        header = [h for _, _, h in _calls(calls) if HEADERS[h] and HEADERS[h].startswith("{")]
        assert rec["url"] == "https://api.anthropic.test/v1/messages" and rec["status"] == 200 and header
        assert rec["sha256"] in {hashlib.sha256(HEADERS[h].encode()).hexdigest() for h in header}
