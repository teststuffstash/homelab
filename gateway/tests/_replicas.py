"""Two replicas on one Postgres (Goal homelab#4465 pin 3 — the shared-state rows): replica A and replica B
are two gateways composed by `create_app`, each over its OWN `Store` client on the SAME fresh database of
the throwaway server (tests/_pg.py), sharing the world's fakes, policy and clock. A row arranges through
one replica's HTTP surface and asks the other; nothing is seeded into the second.

The shared Go catalog snapshot (conftest `seed_go_catalog`) is written once, through A's client — the
catalog's own refresh is the leader's (#4472), not what these rows are about."""

from __future__ import annotations

import contextlib
import dataclasses

import httpx

from agent_gateway.app import create_app
from agent_gateway.store import Store

from . import _pg
from .conftest import ObservedAsyncClient, given, seed_go_catalog


@contextlib.asynccontextmanager
async def two_replicas(settings, transport, *, policy, secrets, clock, reviews=None, pods=None, codex_backend=None, tcp: bool = False, **app_kwargs):
    """Yield ((app A, client A), (app B, client B)) — two gateways, two store clients, one database
    (`app_kwargs` reach both `create_app` calls)."""
    uri = _pg.fresh_db(tcp=tcp)
    cfg = dataclasses.replace(settings, db_path=uri)
    stores = [Store(uri), Store(uri)]
    seed_go_catalog(stores[0])
    clients = [httpx.AsyncClient(transport=transport) for _ in stores]
    apps = [create_app(cfg, policy=policy, source=secrets, store=st, client=c, clock=clock, reviewer=reviews, pods=pods,
                       codex_backend=codex_backend, **app_kwargs) for st, c in zip(stores, clients, strict=True)]
    modes = "/".join(a.state.store.mode for a in apps)
    same = stores[0] is not stores[1] and stores[0].path == stores[1].path
    with given(f"two replicas, A and B: two gateways, each over its own store client (db {modes}) on one fresh Postgres database "
               f"(same database: {str(same).lower()})"):
        assert modes == "postgres/postgres" and same, (modes, same)
    try:
        async with (ObservedAsyncClient(transport=httpx.ASGITransport(app=apps[0]), base_url="http://replica-a") as a,
                    ObservedAsyncClient(transport=httpx.ASGITransport(app=apps[1]), base_url="http://replica-b") as b):
            yield (apps[0], a), (apps[1], b)
    finally:
        for c in clients:
            await c.aclose()
        for st in stores:
            st.close()
