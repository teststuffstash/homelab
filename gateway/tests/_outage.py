"""GW-STORE-OUTAGE's world, shared by its row modules (tests/test_store_outage.py, tests/test_store_outage_codex.py,
tests/test_store_outage_control.py, tests/test_sessions_store_unavailable.py):
a gateway on a fresh Postgres database of the throwaway server (tests/_pg.py), and the outage events — `refused` (the
database refuses every new connection, its open ones ended) and `stopped` (the server stops; `end` starts it again).
Not a test module."""

from __future__ import annotations

import dataclasses
import json

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.codex import CodexBackend
from agent_gateway.pg_oauth import PostgresStore
from agent_gateway.store import Store

from . import _pg
from .conftest import ObservedAsyncClient, seed_go_catalog


class _MidStream(httpx.AsyncBaseTransport):
    """The rails' fake transport, plus a hook: `on_first_byte` (when set, once) runs after the upstream's first chunk
    has been handed to the gateway — the moment a stream is open and not yet ended."""

    def __init__(self, inner: httpx.AsyncBaseTransport):
        self.inner = inner
        self.on_first_byte = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        resp = await self.inner.handle_async_request(request)
        hook, self.on_first_byte = self.on_first_byte, None
        if hook is None:
            return resp
        inner_stream = resp.stream

        class _Hooked(httpx.AsyncByteStream):
            async def __aiter__(self):
                first = True
                async for chunk in inner_stream:
                    yield chunk
                    if first:
                        first = False
                        hook()

            async def aclose(self):
                await inner_stream.aclose()

        return httpx.Response(resp.status_code, headers=resp.headers, stream=_Hooked(), request=request)


class PgGateway:
    """A gateway on a fresh Postgres database, its client, and the outage events."""

    def __init__(self, app, gw, uri: str, transport: _MidStream):
        self.app, self.gw, self.uri, self.transport = app, gw, uri, transport

    def begin(self, event: str) -> None:
        if event == "refused":
            _pg.refuse_connections(self.uri)
        else:
            _pg.stop_server()

    def end(self, event: str) -> None:
        if event == "refused":
            _pg.allow_connections(self.uri)
        else:
            _pg.start_server()


@pytest.fixture
async def pgw(settings, policy, secrets, mcp_transport, clock, reviews, pods):
    uri = _pg.fresh_db()
    store = seed_go_catalog(Store(uri))
    transport = _MidStream(mcp_transport)
    client = httpx.AsyncClient(transport=transport)
    app = create_app(settings, policy=policy, source=secrets, store=store, client=client, clock=clock, reviewer=reviews, pods=pods)
    async with ObservedAsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as gw:
        yield PgGateway(app, gw, uri, transport)
    await client.aclose()
    store.close()


class _Exchange:
    """The codex refresh exchange's fake: returns `rotated`, counts its calls."""

    def __init__(self, rotated):
        self.rotated, self.calls = rotated, 0

    def __call__(self, old):
        self.calls += 1
        return self.rotated


@pytest.fixture
async def codex_pgw(settings, codex_policy, secrets, codex_transport, clock, reviews, pods, tmp_path):
    """The `policy-codex` world on a Postgres store: the gateway's store AND the codex OAuth record (pg_oauth.PostgresStore,
    seeded from a file with the world's credential 1 s from expiry) on ONE fresh database — an outage takes both. The
    exchange rotates to the world's rotation (2000 s away). `.exchange` counts the refreshes."""
    from ._codex_world import CODEX_BASE, creds

    old, new = creds(clock)
    seed = tmp_path / "codex-seed.json"
    seed.write_text(json.dumps(dataclasses.asdict(old)))
    uri = _pg.fresh_db()
    store = Store(uri)
    exchange = _Exchange(new)
    transport = _MidStream(codex_transport)
    client = httpx.AsyncClient(transport=transport)
    s = dataclasses.replace(settings, upstreams={**settings.upstreams, "codex": CODEX_BASE})
    oauth = PostgresStore(uri, str(seed))
    app = create_app(s, policy=codex_policy, source=secrets, store=store, client=client, clock=clock, reviewer=reviews, pods=pods,
                     codex_backend=CodexBackend(oauth, exchange))
    async with ObservedAsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as gw:
        pg = PgGateway(app, gw, uri, transport)
        pg.exchange = exchange
        yield pg
    await client.aclose()
    oauth._drop()
    if oauth.reader is not None:
        oauth.reader.close()
    store.close()
