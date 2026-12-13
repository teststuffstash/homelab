"""GW-STORE-OUTAGE's world, shared by its two row modules (tests/test_store_outage.py, tests/test_sessions_store_unavailable.py):
a gateway on a fresh Postgres database of the throwaway server (tests/_pg.py), and the outage events — `refused` (the
database refuses every new connection, its open ones ended) and `stopped` (the server stops; `end` starts it again).
Not a test module."""

from __future__ import annotations

import httpx
import pytest

from agent_gateway.app import create_app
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
