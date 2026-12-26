"""GW-SESSIONS-CAPACITY §Shared across replicas — the capacity marks and the readings an admission depends
on are read from the store at decision time, so what one replica learns is what the other answers by
(specs/endpoints/sessions.md; Goal homelab#4465 pin 3). Replica A and replica B: tests/_replicas.py (two
gateways, two store clients, one Postgres database). T0 = 1_800_000_000 (the conftest Clock). Every mark
and reading reaches A through its data plane (or its usage poll), never by seeding; the ask goes to the
replica the row names. Header == argnames, description == id (tests/_rows.py)."""

from __future__ import annotations

import dataclasses

import pytest

from agent_gateway.config import Policy

from ._replicas import two_replicas
from ._rows import DASH, POLICY, body_of, enter_world, expect, inputs
from .conftest import HERE, given, quiet, rule
from .test_sessions_capacity import _rate
from .test_sessions_capacity import _ride as _rate_ride
from .test_sessions_capacity_cells import _admit, _arrange, _ride, _seconds
from .test_sessions_capacity_go_headroom import (
    FRESH,
    GO_POLLS,
    GO_USAGE_URL,
    _usage_doc,
    enter_world_policy,
    go_usage,  # noqa: F401 — the fake Go usage endpoint's fixture
)

pytestmark = rule("GW-SESSIONS-CAPACITY")
T0 = 1_800_000_000.0

# `on_a` cells this module adds to the shared ARRANGE map's (test_sessions_capacity_cells.ARRANGE)
READING_90 = "reviewer ride on anthropic → 5h 0.90 / 7d 0.10 (resets T0 + 3600 / T0 + 259200)"

# `on_b` cell → what replica B does after the elapsed seconds
SAME_200 = "the same session → 200"
PROBE_OK = "the re-probe pass, the upstream answering upstream-ok"
PROBER_401 = "prober ride on anthropic → upstream-401"

MARK_ROWS = [
    # A cooled the cell until T0 + 42; B asked at T0 + 10 → 42 − 10 = 32
    pytest.param("policy-default · upstream-429-reset", "worker ride on openrouter → 429, reset T0 + 42 s", "+10 s", DASH, "B", "worker", "openrouter",
                 "defer", DASH, "cell-cooled", 32, id="a cell cooled through replica A defers the same ask on replica B"),
    # A latched the subscription until T0 + 30 (retry-after: 30); B asked at T0 + 10 → 20
    pytest.param("policy-default · upstream-429", "reviewer ride on anthropic → 429 (retry-after: 30)", "+10 s", DASH, "B", "reviewer", "anthropic",
                 "defer", DASH, "rail-latched", 20, id="a 429 latch set through A latches the subscription on B"),
    # opencode's first probe backoff is 60 → due at T0 + 60; B asked at T0 + 10 → 50
    pytest.param("policy-default · upstream-401-key-expired", "worker ride on opencode → upstream-401-key-expired", "+10 s", DASH, "B", "worker", "opencode",
                 "defer", DASH, "credential-rejected", 50, id="a credential rejected through A is rejected on B, with its backoff"),
    # A set the cooldown (A's own write); the same session's next request lands on B and is answered 200,
    # which clears the cell; A asked → the cell admits again
    pytest.param("policy-default · upstream-429-reset", "worker ride on openrouter → 429, reset T0 + 42 s", "+10 s", SAME_200, "A", "worker", "openrouter",
                 "dispatch", "openrouter", DASH, DASH, id="a mark cleared through B is gone for A, which set it"),
    # due at T0 + 60; B's re-probe pass at T0 + 60 gets a 2xx and clears the mark; A asked → dispatch
    pytest.param("policy-default · upstream-401-key-expired", "worker ride on opencode → upstream-401-key-expired", "+60 s", PROBE_OK, "A", "worker", "opencode",
                 "dispatch", "opencode", DASH, DASH, id="a re-probe on B clears the rejection for A"),
    # anthropic has no probe: A's 401 holds 900 s; at T0 + 900 B re-admits half-open, its 401 doubles the
    # hold A wrote to 1800; A asked at T0 + 900 → 1800
    pytest.param("policy-default · upstream-401", "prober ride on anthropic → upstream-401", "+900 s", PROBER_401, "A", "prober", POLICY,
                 "defer", DASH, "credential-rejected", 1800, id="a repeat rejection on B doubles the hold A set"),
    # the 5h threshold is 0.80; A's reading 0.90 resets at T0 + 3600; B asked at T0 + 10 → 3590
    pytest.param("policy-default · upstream-ok-usage", READING_90, "+10 s", DASH, "B", "reviewer", "anthropic",
                 "defer", DASH, "rail-window", 3590, id="a subscription reading over its threshold seen through A defers B"),
]


@pytest.mark.parametrize(("world", "on_a", "elapsed", "on_b", "asked_on", "role", "rail",
                          "expected_decision", "expected_rail", "expected_reason", "expected_retry_after_s"), MARK_ROWS)
async def test_marks_shared_across_replicas(settings, policy, secrets, mcp_transport, upstreams, clock, reviews, pods, world, on_a, elapsed, on_b,
                                            asked_on, role, rail, expected_decision, expected_rail, expected_reason, expected_retry_after_s):
    enter_world(world)
    inputs(on_a=on_a, elapsed=elapsed, on_b=on_b, asked_on=asked_on, role=role, rail=rail)
    async with two_replicas(settings, mcp_transport, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods) as ((_a, gw_a), (b, gw_b)):
        doc = None
        if on_a == READING_90:
            with given(f"on_a = {on_a}"):
                await _rate_ride(gw_a, upstreams, rail="anthropic", role="reviewer", rate=_rate(0.90, 0.10, clock.t + 3600, clock.t + 3 * 86400))
        elif on_a == "worker ride on openrouter → 429, reset T0 + 42 s":
            with given(f"on_a = {on_a}"):
                doc = await _ride(gw_a, upstreams, clock, rail="openrouter", role="worker", behaviour="upstream-429-reset", reset_in=42)
        else:
            await _arrange(gw_a, upstreams, clock, secrets, on_a)
        clock.advance(_seconds(elapsed))
        if on_b == SAME_200:
            with given(f"on_b = {on_b}: the session A admitted sends its next request to B"):
                await _ride(gw_b, upstreams, clock, rail="openrouter", role="worker", behaviour="upstream-ok", doc=doc)
        elif on_b == PROBE_OK:
            with given(f"on_b = {on_b}"):
                upstreams["opencode"].behaviour = "upstream-ok"
                with quiet():
                    await b.state.proxy.reprobe()
        elif on_b == PROBER_401:
            with given(f"on_b = {on_b} (another task — the first ride's own auth-storm strike excludes its cell for ITS task)"):
                await _ride(gw_b, upstreams, clock, rail="anthropic", role="prober", behaviour="upstream-401", task="arrange-second-ride")
        got = await _admit(gw_a if asked_on == "A" else gw_b, body_of(role=role, rail=rail))
    expect(got, decision=expected_decision, rail=expected_rail, reason=expected_reason, retry_after_s=expected_retry_after_s)


# -- the Go account headroom reading -------------------------------------------------------------------
# `poll_on_b` cell → (at, windows) of the report B's own poll reads
B_POLLS = {
    "none": None,
    "rolling 95 % resets T0 + 1000, others fresh @ T0 − 20": (-20, {**FRESH, "rolling": ("ok", 95, 1000)}),
}

GO_SHARED_ROWS = [
    pytest.param("policy-go · upstream-ok", "fresh @ T0 − 10 → accepted", "none", 0, DASH, "dispatch", "opencode", DASH, DASH,
                 id="a Go reading accepted through A admits the opencode rail on B"),
    # rolling 95 % ≥ the 0.95 ceiling, its reset at T0 + 1000; asked at T0 → 1000
    pytest.param("policy-go · upstream-ok", "rolling 95 % resets T0 + 1000, others fresh @ T0 − 10 → accepted", "none", 0, DASH,
                 "defer", DASH, "quota-limited", 1000, id="a limited Go reading accepted through A defers B"),
    # max_age_s 120: A's reading observed at T0 − 10 is 125 s old at T0 + 115
    pytest.param("policy-go · upstream-ok", "fresh @ T0 − 10 → accepted", "none", 115, DASH, "defer", DASH, "quota-stale", 60,
                 id="a reading accepted through A goes stale on B at max_age_s"),
    # B's report (T0 − 20) is older than the stored one (T0 − 10): refused, the fresh reading stands
    pytest.param("policy-go · upstream-ok", "fresh @ T0 − 10 → accepted", "rolling 95 % resets T0 + 1000, others fresh @ T0 − 20", 0,
                 "quota-out-of-order", "dispatch", "opencode", DASH, DASH, id="a report older than the one A accepted is out of order on B ⚖"),
]


@pytest.mark.parametrize(("world", "polls_on_a", "poll_on_b", "ask", "expected_outcome_on_b", "expected_decision", "expected_rail", "expected_reason",
                          "expected_retry_after_s"), GO_SHARED_ROWS)
async def test_go_headroom_shared_across_replicas(settings, secrets, clock, reviews, pods, go_usage, world, polls_on_a, poll_on_b, ask,  # noqa: F811
                                                  expected_outcome_on_b, expected_decision, expected_rail, expected_reason, expected_retry_after_s):
    policy = Policy.load(HERE / "fixtures" / f"{enter_world_policy(world)}.json")
    inputs(polls_on_a=polls_on_a, poll_on_b=poll_on_b, ask=ask)
    cfg = dataclasses.replace(settings, opencode_usage_url=GO_USAGE_URL)
    async with two_replicas(cfg, go_usage, policy=policy, secrets=secrets, clock=clock, reviews=reviews, pods=pods) as ((a, _gw_a), (b, gw_b)):
        with given(f"polls_on_a = {polls_on_a}: A's usage poll reads each report at its time"):
            for at, windows, _ in GO_POLLS[polls_on_a]:
                clock.t = T0 + at
                go_usage.doc = _usage_doc(windows)
                await a.state.go_usage.poll()
        outcome_b = DASH
        if (bp := B_POLLS[poll_on_b]) is not None:
            with given(f"poll_on_b = {poll_on_b}: B's own usage poll reads it"):
                clock.t = T0 + bp[0]
                go_usage.doc = _usage_doc(bp[1])
                outcome_b = await b.state.go_usage.poll()
        clock.t = T0 + ask
        got = await _admit(gw_b, body_of(rail="opencode"))
    expect({**got, "outcome_on_b": outcome_b}, outcome_on_b=expected_outcome_on_b, decision=expected_decision, rail=expected_rail,
           reason=expected_reason, retry_after_s=expected_retry_after_s)
