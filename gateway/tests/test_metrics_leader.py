"""GW-METRICS §Store-derived gauges come from the leader (specs/endpoints/metrics.md; GW-LEADER §Gauges).

Two gateways on one Postgres database (tests/_replicas.py): A leads, B follows (one leadership attempt
each — the elector is off, `leader_retry_s=0` — and A's loops are cancelled before their first run). The arrange runs through B; both expositions are read after it. T0 = 1_800_000_000 (the conftest
Clock). Header == argnames, description == id (tests/_rows.py)."""

from __future__ import annotations

import dataclasses
import json
import re

import pytest

from agent_gateway.config import Policy

from ._replicas import two_replicas
from ._rows import enter_world, expect, inputs
from .conftest import HERE, given, open_session, quiet, rule, when
from .test_sessions_capacity import _ride
from .test_sessions_capacity_go_headroom import (
    FRESH,
    GO_USAGE_URL,
    T0,
    _usage_doc,
    enter_world_policy,
    go_usage,  # noqa: F401 — the fake Go usage endpoint's fixture
)

pytestmark = rule("GW-METRICS")
ABSENT = "absent"
SCHEMA = json.loads((HERE.parent / "specs" / "endpoints" / "metrics.schema.json").read_text(encoding="utf-8"))


def _sample(text: str, series: str) -> str:
    m = re.search(r"^" + re.escape(series) + r" (\S+)$", text, re.M)
    if m is None:
        return ABSENT
    v = float(m.group(1))
    return str(int(v)) if v.is_integer() else f"{v:g}"


def _cfg(settings):
    return dataclasses.replace(settings, go_catalog_refresh_s=0, or_catalog_refresh_s=0)


async def _expositions(a, gw_a, b, gw_b, arrange) -> tuple[str, str]:
    try:
        with given("A leads, B follows (each one attempt); A's loops are cancelled before they run, so nothing but the arrange writes"):
            assert await a.state.leadership.step() and not await b.state.leadership.step()
            await a.state.leadership.loops.stop()
        await arrange()
        with when("GET /metrics on A, then on B"), quiet():
            return (await gw_a.get("/metrics")).text, (await gw_b.get("/metrics")).text
    finally:
        await a.state.leadership.close()


ARRANGE = "through B: a worker session on opencode, then one reviewer call on anthropic (upstream-ok: 5h 0.13)"
SERIES_ROWS = [
    pytest.param("policy-default · upstream-ok", ARRANGE, "gateway_leader", "1", "0", id="each pod says whether it leads"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_sessions_active{rail="opencode"}', "1", ABSENT,
                 id="the session count comes from the leader, which counts the follower's admission"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_subscription_utilization{rail="anthropic",window="5h"}', "0.13", ABSENT,
                 id="a window reading seen on the follower renders on the leader"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_cells_cooled{rail="openrouter"}', "0", ABSENT,
                 id="a capacity-mark gauge comes from the leader alone"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_go_catalog_age_seconds{source="config"}', "0", ABSENT,
                 id="a catalog age comes from the leader alone"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_sessions_total{rail="opencode",role="worker",stack="platform",decision="dispatch"}',
                 ABSENT, "1", id="an admission is counted by the pod that answered it"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_requests_total{rail="anthropic",dialect="anthropic",status="200",traffic="real"}',
                 ABSENT, "1", id="a request is counted by the pod that served it"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_go_catalog_refresh_total{source="config",outcome="ok"}', "0", "0",
                 id="a loop's counter renders on every pod"),
    pytest.param("policy-default · upstream-ok", ARRANGE, 'gateway_db_mode{mode="postgres"}', "1", "1",
                 id="the store mode renders on every pod"),
]


@pytest.mark.parametrize(("world", "arrange", "series", "expected_on_leader", "expected_on_follower"), SERIES_ROWS)
async def test_store_derived_gauges_come_from_the_leader(settings, policy, secrets, mcp_transport, upstreams, clock, reviews, pods,
                                                         world, arrange, series, expected_on_leader, expected_on_follower):
    enter_world(world)
    inputs(arrange=arrange, series=series)
    async with two_replicas(_cfg(settings), mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0, reprobe_every_s=0) as ((a, gw_a), (b, gw_b)):
        async def through_b():
            with given(f"arrange = {arrange}"), quiet():
                await open_session(gw_b, role="worker", rail="opencode", task="leader-gauges-worker")
                await _ride(gw_b, upstreams, rail="anthropic", role="reviewer")

        text_a, text_b = await _expositions(a, gw_a, b, gw_b, through_b)
    expect({"on_leader": _sample(text_a, series), "on_follower": _sample(text_b, series)},
           on_leader=expected_on_leader, on_follower=expected_on_follower)


# -- which pod renders a family: the schema's `x-scope` --------------------------------------------
LEADER_SCOPED = "the schema's x-scope leader families"
REST = "every other family, less the codex rail's and the Go usage poll's"
FAMILY_ROWS = [
    pytest.param("policy-default", LEADER_SCOPED, "all", "none", id="a leader-scoped family renders on the leader only"),
    pytest.param("policy-default", REST, "all", "all", id="every other family renders on every pod"),
]


def _families(which: str) -> list[str]:
    fam = SCHEMA["families"]
    if which == LEADER_SCOPED:
        return sorted(n for n, f in fam.items() if f.get("x-scope") == "leader")
    return sorted(n for n, f in fam.items() if f.get("x-scope") != "leader"
                  and not n.startswith("gateway_codex_") and n != "gateway_opencode_usage_poll_total")


def _rendered(text: str, names: list[str]) -> str:
    have = [n for n in names if f"# TYPE {n} " in text]
    return "all" if have == names else "none" if not have else ", ".join(have)


@pytest.mark.parametrize(("world", "families", "expected_on_leader", "expected_on_follower"), FAMILY_ROWS)
async def test_which_pod_renders_a_family(settings, policy, secrets, mcp_transport, clock, reviews, pods, world, families,
                                          expected_on_leader, expected_on_follower):
    enter_world(world)
    inputs(families=families)
    names = _families(families)
    async with two_replicas(_cfg(settings), mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0, reprobe_every_s=0) as ((a, gw_a), (b, gw_b)):
        async def nothing():
            with given(f"families = {families}: {', '.join(names)}"):
                pass

        text_a, text_b = await _expositions(a, gw_a, b, gw_b, nothing)
    expect({"on_leader": _rendered(text_a, names), "on_follower": _rendered(text_b, names)},
           on_leader=expected_on_leader, on_follower=expected_on_follower)


# -- a headroom reading accepted on the follower (the codex / Go headroom gauges) -------------------
GO_ROWS = [
    # FRESH: rolling 20 % → 0.2; resets T0 + 18000 = 1800018000
    pytest.param("policy-go · upstream-ok", "fresh @ T0 − 10 → accepted", 'gateway_subscription_utilization{rail="opencode",window="rolling"}',
                 "0.2", ABSENT, id="a Go reading accepted on the follower renders on the leader"),
    pytest.param("policy-go · upstream-ok", "fresh @ T0 − 10 → accepted", 'gateway_subscription_reset_seconds{rail="opencode",window="rolling"}',
                 "1800018000", ABSENT, id="its reset renders on the leader too"),
]


@pytest.mark.parametrize(("world", "poll_on_b", "series", "expected_on_leader", "expected_on_follower"), GO_ROWS)
async def test_a_reading_accepted_on_the_follower(settings, secrets, clock, reviews, pods, go_usage, world, poll_on_b, series,  # noqa: F811
                                                  expected_on_leader, expected_on_follower):
    policy = Policy.load(HERE / "fixtures" / f"{enter_world_policy(world)}.json")
    inputs(poll_on_b=poll_on_b, series=series)
    cfg = dataclasses.replace(_cfg(settings), opencode_usage_url=GO_USAGE_URL)
    async with two_replicas(cfg, go_usage, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods,
                            leader_retry_s=0, reprobe_every_s=0) as ((a, gw_a), (b, gw_b)):
        async def poll_b():
            with given(f"poll_on_b = {poll_on_b}: B's own usage poll reads it"):
                clock.t = T0 - 10
                go_usage.doc = _usage_doc(FRESH)
                assert await b.state.go_usage.poll() == "accepted"
                clock.t = T0

        text_a, text_b = await _expositions(a, gw_a, b, gw_b, poll_b)
    expect({"on_leader": _sample(text_a, series), "on_follower": _sample(text_b, series)},
           on_leader=expected_on_leader, on_follower=expected_on_follower)
