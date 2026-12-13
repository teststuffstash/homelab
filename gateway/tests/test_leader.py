"""GW-HEALTH §The leader (specs/endpoints/health.md): one table, header == the parametrize argnames (`name?` ⇄
`expected_name`), description == the row id. World: policy-default (no upstream is called — the loops the rows
watch are the credential re-probe's, started by the lifespan; the gateways reach the in-process fakes).

Replica A and replica B are two gateways composed by `create_app`, each over its OWN `Store` client; their lifespans
are entered here (ASGI transports run none), A's first, with a 50 ms leadership tick."""

from __future__ import annotations

import asyncio
import contextlib

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.config import Settings
from agent_gateway.store import Store

from . import _pg
from .conftest import (
    POLICY_FIXTURE,
    UPSTREAM_BASES,
    FakeUpstream,
    RailTransport,
    given,
    rule,
    seed_go_catalog,
    then,
    when,
    world,
)

pytestmark = rule("GW-HEALTH")

TICK_S = 0.05


def _gateway(policy, secrets, store: Store, path: str):
    settings = Settings.from_env({"GATEWAY_POLICY": str(POLICY_FIXTURE), "GATEWAY_DB": path, "OPENCODE_GO_API_KEY": "go-key-for-tests-only",
                                  "ANTHROPIC_UPSTREAM": UPSTREAM_BASES["anthropic"], "OPENROUTER_UPSTREAM": UPSTREAM_BASES["openrouter"],
                                  "OPENCODE_GO_UPSTREAM": UPSTREAM_BASES["opencode"]})
    fakes = RailTransport({rail: FakeUpstream(rail) for rail in UPSTREAM_BASES}, UPSTREAM_BASES)
    return create_app(settings, policy=policy, source=secrets, store=store, client=httpx.AsyncClient(transport=fakes), leader_every_s=TICK_S)


def _looping(apps: dict[str, object]) -> str:
    """The replicas whose credential re-probe loop is a live task (the loop's frame holds ITS gateway's proxy)."""
    names = []
    for t in asyncio.all_tasks():
        if t.get_name() != "reprobe" or t.done():
            continue
        frame = t.get_coro().cr_frame  # type: ignore[union-attr]
        proxy = frame.f_locals.get("proxy") if frame is not None else None
        names += [n for n, a in apps.items() if proxy is a.state.proxy]  # type: ignore[attr-defined]
    return " ".join(sorted(names)) or "none"


def _gauged(apps: dict[str, object]) -> str:
    """The replicas whose `/metrics` renders the store-derived gauge `gateway_sessions_active`."""
    return " ".join(n for n, a in apps.items() if "gateway_sessions_active{" in a.state.metrics.render()) or "none"  # type: ignore[attr-defined]


def _leading(apps: dict[str, object]) -> str:
    return " ".join(n for n, a in apps.items() if a.state.store.leader) or "none"  # type: ignore[attr-defined]


async def _until(pred, what: str, timeout_s: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout_s
    while not pred():
        assert asyncio.get_running_loop().time() < deadline, f"never: {what}"
        await asyncio.sleep(TICK_S / 2)


LEADER_ROWS = [
    pytest.param("sqlite", "A starts", "A", "A", "A", id="a SQLite process is its own leader"),
    pytest.param("postgres", "A, then B, start", "A", "A", "A", id="two replicas on one database: the first to ask leads, the other follows"),
    pytest.param("postgres", "the leader's database session ends", "B", "B", "B",
                 id="a leader whose session ends loses the lock and the other replica takes over ⚖"),
    pytest.param("postgres", "the leader shuts down", "B", "B", "B", id="a leader that shuts down hands the lock over at once"),
]


@pytest.mark.parametrize(("store", "event", "expected_leader", "expected_loops", "expected_gauges"), LEADER_ROWS)
async def test_the_leader(tmp_path, policy, secrets, store, event, expected_leader, expected_loops, expected_gauges):
    world("policy-default", note=f"store: {store}")
    path = str(tmp_path / "gateway.db") if store == "sqlite" else _pg.fresh_db()
    names = ["A"] if store == "sqlite" else ["A", "B"]
    with given(f"store {store}: replicas {', '.join(names)}, each its own gateway and store client on {'one file' if store == 'sqlite' else 'one fresh database'}"):
        apps = {n: _gateway(policy, secrets, seed_go_catalog(Store(path)), path) for n in names}
    stacks = {n: contextlib.AsyncExitStack() for n in apps}
    try:
        with when(f"event {event}"):
            for n, a in apps.items():  # A's lifespan first
                await stacks[n].enter_async_context(a.router.lifespan_context(a))
            if event == "the leader's database session ends":
                await _until(lambda: _leading(apps) == "A", "A leads first")
                _pg.terminate_backends(path)
                await _until(lambda: _leading(apps) == "B", "B takes over")
            elif event == "the leader shuts down":
                await _until(lambda: _leading(apps) == "A", "A leads first")
                await stacks.pop("A").aclose()  # A's lifespan ends: its loops stop, its lock goes with its session
                apps = {"B": apps["B"]}
                await _until(lambda: _leading(apps) == "B", "B takes over")
            else:
                await _until(lambda: _leading(apps) == expected_leader, f"leader {expected_leader}")
        await _verdict(apps, expected_leader, expected_loops, expected_gauges)
    finally:
        for st in stacks.values():
            await st.aclose()


async def _verdict(apps, expected_leader, expected_loops, expected_gauges) -> None:
    for a in apps.values():
        a.state.store.ping()  # a call connection the server ended reconnects here, as the next scrape's would
    leader, loops, gauges = _leading(apps), _looping(apps), _gauged(apps)
    with then(f"leader = {expected_leader}, loops running on {expected_loops}, store-derived gauges rendered on {expected_gauges}",
              expected_leader={"expected": expected_leader, "actual": leader},
              expected_loops={"expected": expected_loops, "actual": loops},
              expected_gauges={"expected": expected_gauges, "actual": gauges}):
        assert (leader, loops, gauges) == (expected_leader, expected_loops, expected_gauges)


