"""GW-MODEL-REFUSAL — a refused Claude version is held alone, the version before it is next, and it is tried again
when the images' Claude Code changes (specs/endpoints/catalog-anthropic.md).

World: policy-default · the benched set sonnet 5.5 and 5.6 in the store (tests/test_model_version.py `seed`). The
session is a `reviewer`'s with harness `claude`, model `claude/sonnet`, dispatched on `claude-sonnet-5-6` at T0 = 1_800_000_000.
The tables are the spec's, verbatim; the header is the parameter list, the description the test id.
"""

from __future__ import annotations

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.store import Store

from ._rows import enter_world, expect, inputs
from .conftest import ObservedAsyncClient, attach_json, bearer, given, open_session, quiet, rule, when
from .test_model_version import MESSAGES, T0, seed

pytestmark = rule("GW-MODEL-REFUSAL")

BENCHED = "anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6"
CLI = "claude-cli/{} (external, cli)"
CURL = "curl/8.0"
ANSWER = {"200": "upstream-ok", "404": "upstream-404", "500": "upstream-500"}
TASKS = iter(range(1, 10_000))


def _ua(cli: str) -> str:
    return CURL if cli == "null" else CLI.format(cli)


async def _admit(gw) -> dict:
    return await open_session(gw, role="reviewer", harness="claude", task=f"homelab-{next(TASKS) + 3000}-r1")


async def _post(gw, upstreams, doc, model: str, answer: str, ua: str):
    upstreams["anthropic"].behaviour = ANSWER[answer]
    r = await gw.post(MESSAGES, json={"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 8},
                      headers={**bearer(doc), "user-agent": ua})
    upstreams["anthropic"].behaviour = "upstream-ok"
    return r


async def _held(gw) -> str:
    with quiet():
        doc = (await gw.get("/catalog/anthropic")).json()
    attach_json("the view", doc)
    got = [f"{v['id']} · {v['held']['cli_version'] or 'null'}" for f in doc["families"] for v in f["versions"] if v["held"] is not None]
    return ", ".join(got) or "none"


async def _next(gw) -> str:
    with quiet():
        return (await _admit(gw))["env"]["ANTHROPIC_MODEL"]


def _requests(cell: str) -> list[tuple[str, str]]:
    return [tuple(one.split(" → ")) for one in cell.split(", ")]


# -- What holds a version ---------------------------------------------------------------------------------
HOLD_ROWS = [
    pytest.param("claude-sonnet-5-6 → 404", "claude-cli/2.1.347 (external, cli)", 404, "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="a 404 on the dispatched version holds it, the previous version is next ⚖"),
    pytest.param("claude-sonnet-5-5 → 200", "claude-cli/2.1.347 (external, cli)", 200, "none", "claude-sonnet-5-6",
                 id="a session that used another version from the start holds nothing ⚖"),
    pytest.param("claude-sonnet-5-6-20261201 → 404", "claude-cli/2.1.347 (external, cli)", 404, "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="a dated spelling of the version is that version"),
    pytest.param("claude-sonnet-5-6 → 200, claude-sonnet-5-5 → 404", "claude-cli/2.1.347 (external, cli)", 404, "none", "claude-sonnet-5-6",
                 id="a 404 on a version nobody dispatched holds nothing"),
    pytest.param("claude-sonnet-5-6 → 500", "claude-cli/2.1.347 (external, cli)", 500, "none", "claude-sonnet-5-6",
                 id="a vendor failure is no refusal"),
    pytest.param("claude-sonnet-5-6 → 404", "curl/8.0", 404, "claude-sonnet-5-6 · null", "claude-sonnet-5-5",
                 id="a caller that names no Claude Code version is held as null ⚖"),
    # 65 characters, one over the bound: read as no version
    pytest.param("claude-sonnet-5-6 → 404", "claude-cli/2.1." + "0" * 61, 404, "claude-sonnet-5-6 · null", "claude-sonnet-5-5",
                 id="a version over 64 characters is read as none ⚖"),
]


@pytest.mark.parametrize(("requests", "user_agent", "expected_status", "expected_held", "expected_next"), HOLD_ROWS, ids=[p.id for p in HOLD_ROWS])
async def test_what_holds_a_version(gw, app, store, upstreams, tmp_path, requests, user_agent, expected_status, expected_held, expected_next):
    enter_world("policy-default")
    inputs(requests=requests, user_agent=user_agent)
    with given(f"benched = {BENCHED}; a reviewer's session dispatched on claude-sonnet-5-6"):
        seed(store, app, tmp_path, BENCHED, "none")
        doc = await _admit(gw)
        assert doc["env"]["ANTHROPIC_MODEL"] == "claude-sonnet-5-6"
    with when(f"the session sends: {requests}"):
        with quiet():
            for model, answer in _requests(requests):
                r = await _post(gw, upstreams, doc, model, answer, user_agent)
    held = await _held(gw)
    expect({"status": r.status_code, "held": held, "next": await _next(gw)},
           status=expected_status, held=expected_held, next=expected_next)


# -- What the family falls back to -------------------------------------------------------------------------
FALL_ROWS = [
    pytest.param("claude-sonnet-5-6", "dispatch", "claude/sonnet", "claude-sonnet-5-5", id="the newest version that is not held ⚖"),
    pytest.param("claude-sonnet-5-5", "dispatch", "claude/sonnet", "claude-sonnet-5-6", id="an older version held changes nothing"),
    pytest.param("claude-sonnet-5-6, claude-sonnet-5-5", "dispatch", "claude/sonnet", "sonnet",
                 id="every version held: the bare alias, never a held family ⚖"),
]


@pytest.mark.parametrize(("held", "expected_decision", "expected_model", "expected_next"), FALL_ROWS, ids=[p.id for p in FALL_ROWS])
async def test_what_the_family_falls_back_to(gw, app, store, tmp_path, held, expected_decision, expected_model, expected_next):
    enter_world("policy-default")
    inputs(held=held)
    with given(f"benched = {BENCHED}; held before the admission: {held}"):
        seed(store, app, tmp_path, BENCHED, "none")
        for v in held.split(", "):
            store.hold_version(v, "2.1.347", T0)
    with when("POST /sessions as a reviewer with harness claude"):
        doc = await _admit(gw)
    expect({"decision": doc["decision"], "model": doc["model"], "next": doc["env"]["ANTHROPIC_MODEL"]},
           decision=expected_decision, model=expected_model, next=expected_next)


# -- When a hold ends --------------------------------------------------------------------------------------
# `seen` cell → [(cli, offset s, (model, answer) | None)]; `ask` = the offset of the next admission
def _seen(cell: str) -> list[tuple[str, int, tuple[str, str] | None]]:
    if cell.startswith("none"):
        return []
    out = []
    for one in cell.split(", "):
        head, _, own = one.partition(": ")
        cli, _, off = head.partition(" at T0 + ")
        out.append((cli, int(off.removesuffix(" s")), tuple(own.split(" → ")) if own else None))
    return out


END_ROWS = [
    pytest.param("2.1.347 at T0 + 604000 s", "T0 + 604800 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5", id="the same Claude Code a week later: still held"),
    pytest.param("2.1.354 at T0 + 3600 s", "T0 + 14399 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5", id="a new version, the old one just seen: still held ⚖"),
    pytest.param("2.1.354 at T0 + 3600 s", "T0 + 14400 s", "none", "claude-sonnet-5-6", id="a new version, the old one gone for session_ttl_s: tried again ⚖"),
    pytest.param("2.1.354 at T0 + 3600 s, 2.1.347 at T0 + 10000 s", "T0 + 14400 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="an old pod during the rollout restarts the wait ⚖"),
    pytest.param("2.1.354 at T0 + 3600 s, 2.1.347 at T0 + 10000 s", "T0 + 24400 s", "none", "claude-sonnet-5-6", id="the rollout over, tried again"),
    pytest.param("none", "T0 + 604800 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5", id="an idle rail ends nothing ⚖"),
    pytest.param("2.1.340 at T0 + 3600 s", "T0 + 14400 s", "none", "claude-sonnet-5-6", id="a rollback to an older version is a change too ⚖"),
    pytest.param("null at T0 + 3600 s", "T0 + 14400 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="a caller that names no Claude Code version ends nothing ⚖"),
    pytest.param("2.1.347 at T0 + 60 s: claude-sonnet-5-6 → 200", "T0 + 61 s", "none", "claude-sonnet-5-6",
                 id="the refusing version gets a 2xx on it: the hold ends at once ⚖"),
    pytest.param("2.1.354 at T0 + 60 s: claude-sonnet-5-6 → 200", "T0 + 61 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="another version's 2xx on it does not end it while the old one runs ⚖"),
    pytest.param("none; a new gateway starts on the same file store at T0 + 60 s", "T0 + 61 s", "claude-sonnet-5-6 · 2.1.347", "claude-sonnet-5-5",
                 id="a restart keeps the hold"),
]


@pytest.mark.parametrize(("seen", "ask", "expected_held", "expected_next"), END_ROWS, ids=[p.id for p in END_ROWS])
async def test_when_a_hold_ends(gw, app, store, clock, upstreams, tmp_path, settings, policy, secrets, mcp_transport, reviews, pods, seen, ask,
                                expected_held, expected_next):
    enter_world("policy-default")
    inputs(seen=seen, ask=ask)
    restart = "; a new gateway starts" in seen
    cells = _seen("none" if restart else seen)
    with given(f"benched = {BENCHED}; claude-sonnet-5-6 is held at T0 by 2.1.347, whose last request is that one"):
        seed(store, app, tmp_path, BENCHED, "none")
        clock.t = T0
        with quiet():
            pre = {i: await _admit(gw) for i, (_, _, own) in enumerate(cells) if own}  # sessions dispatched on 5-6 before T0
            first = await _admit(gw)
            await _post(gw, upstreams, first, "claude-sonnet-5-6", "404", CLI.format("2.1.347"))
        assert await _held(gw) == "claude-sonnet-5-6 · 2.1.347"
    client = None
    try:
        with when(f"the rail sees: {seen}; then the admission at {ask}"):
            with quiet():
                for i, (cli, off, own) in enumerate(cells):
                    clock.t = T0 + off
                    if own:
                        await _post(gw, upstreams, pre[i], own[0], own[1], _ua(cli))
                    else:
                        doc = await _admit(gw)
                        assert doc["env"]["ANTHROPIC_MODEL"] == "claude-sonnet-5-5"
                        await _post(gw, upstreams, doc, "claude-sonnet-5-5", "200", _ua(cli))
                target = gw
                if restart:
                    clock.t = T0 + 60
                    fresh = Store(settings.db_path)
                    client = httpx.AsyncClient(transport=mcp_transport)
                    again = create_app(settings, policy=policy, source=secrets, store=fresh, client=client, clock=clock, reviewer=reviews, pods=pods)
                    target = ObservedAsyncClient(transport=httpx.ASGITransport(app=again), base_url="http://gw-restarted")
                clock.t = T0 + int(ask.removeprefix("T0 + ").removesuffix(" s"))
                held = await _held(target)
                nxt = await _next(target)
    finally:
        if client is not None:
            await target.aclose()
            await client.aclose()
    expect({"held": held, "next": nxt}, held=expected_held, next=expected_next)
