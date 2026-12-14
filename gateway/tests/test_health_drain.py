"""GW-HEALTH §What a drain lets finish (specs/endpoints/health.md): one table, header == the parametrize
argnames (`name?` ⇄ `expected_name`), description == the row id. World: policy-default · upstream-stream-held (specs/worlds/README.md).

Unlike the in-process ASGI rows, these run the PRODUCTION server — `drain.build_server`, the uvicorn
`__main__` starts — on a loopback port, with real HTTP connections, and hand it SIGTERM through the
server's own `handle_exit` (what uvicorn's signal handler calls). Two test seams, both named: the
server runs with `lifespan="off"` (the background loops are not this table's question) and with
`capture_signals` replaced by a no-op (the test process's own SIGTERM disposition stays untouched;
uvicorn re-raises a captured signal on exit)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import signal
import time

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.config import Settings
from agent_gateway.drain import build_server
from agent_gateway.liveness import StaticPods
from agent_gateway.store import Store

from .conftest import (
    POLICY_FIXTURE,
    UPSTREAM_BASES,
    ObservedAsyncClient,
    bearer,
    given,
    open_session,
    rule,
    seed_go_catalog,
    then,
    when,
    world,
)

pytestmark = rule("GW-HEALTH")

CHAT = "/openai/v1/chat/completions"
DASH = "—"


def _sse(model: str) -> list[bytes]:
    chunks = [
        {"id": "c", "object": "chat.completion.chunk", "model": model, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hel"}}]},
        {"id": "c", "object": "chat.completion.chunk", "model": model, "choices": [{"index": 0, "delta": {"content": "lo"}}]},
        {"id": "c", "object": "chat.completion.chunk", "model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
         "usage": {"prompt_tokens": 19, "completion_tokens": 4}},
    ]
    return [f"data: {json.dumps(c)}\n\n".encode() for c in chunks] + [b"data: [DONE]\n\n"]


class _Held(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes], first_sent: asyncio.Event, release: asyncio.Event | None):
        self.chunks, self.first_sent, self.release = chunks, first_sent, release

    async def __aiter__(self):
        yield self.chunks[0]
        self.first_sent.set()
        if self.release is not None:
            await self.release.wait()  # the held chunks: sent only once the row releases them
        for c in self.chunks[1:]:
            yield c


class HeldGo(httpx.AsyncBaseTransport):
    """The fake Go upstream of this table: a chat completion answers SSE; the FIRST one holds every chunk
    after its first until `release` is set (never, on a row that does not release); later ones answer at once."""

    def __init__(self):
        self.first_sent = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/chat/completions"):
            return httpx.Response(404, json={"error": "not served by this fake"}, request=request)
        model = json.loads(request.content or b"{}").get("model", "")
        self.calls += 1
        held = self.release if self.calls == 1 else None
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              stream=_Held(_sse(model), self.first_sent if self.calls == 1 else asyncio.Event(), held), request=request)


ROWS = [
    # nothing open → the first tick after SIGTERM sees open == 0 → exit; uvicorn ticks every 0.1 s.
    pytest.param("nothing", 600, "none", "no", DASH, DASH, "at once", id="nothing open: the process exits at once"),
    # the stream is held 1.2 s into the drain (longer than "at once"), the second ride is sent in that time,
    # then released: it ends with [DONE], and the process exits after it, long before the 600 s budget.
    pytest.param("a stream", 600, "none", "yes", "complete", 200, "after the stream",
                 id="an open stream runs to its end and an admitted session still rides, then the process exits"),
    # never released: the budget (2 s) runs out with the stream open → it is cut; the exit lands in [2, 3) s.
    pytest.param("a stream", 2, "none", "no", "cut", DASH, "at the budget", id="a stream still open at the budget is cut ⚖"),
    # a second SIGTERM 1.5 s in: uvicorn gets the cap's remainder (0.5 s) → exit in [2, 3) s; a fresh 2 s budget
    # would exit at ≈ 3.5 s (1.5 + 2), outside the bucket.
    pytest.param("a stream", 2, "SIGTERM at 1.5 s", "no", "cut", DASH, "at the budget",
                 id="a second SIGTERM keeps the cap's remainder, never a fresh budget"),
]


@pytest.mark.parametrize(("open_at_sigterm", "budget_s", "second_signal", "released", "expected_stream", "expected_ride_during_drain", "expected_exit"), ROWS)
async def test_what_a_drain_lets_finish(tmp_path, policy, secrets, open_at_sigterm, budget_s, second_signal, released, expected_stream,
                                        expected_ride_during_drain, expected_exit):
    world("policy-default", "upstream-stream-held")
    upstream = HeldGo()
    settings = Settings.from_env({"GATEWAY_POLICY": str(POLICY_FIXTURE), "GATEWAY_DB": str(tmp_path / "gateway.db"),
                                  "OPENCODE_GO_API_KEY": "go-key-for-tests-only", "OPENCODE_GO_UPSTREAM": UPSTREAM_BASES["opencode"],
                                  "GATEWAY_READ_TIMEOUT_S": str(budget_s)})
    client = httpx.AsyncClient(transport=upstream)
    app = create_app(settings, policy=policy, source=secrets, store=seed_go_catalog(Store(settings.db_path)), client=client, pods=StaticPods())
    server = build_server(app, settings.read_timeout_s, host="127.0.0.1", port=0, log_config=None, access_log=False, lifespan="off")
    server.capture_signals = contextlib.nullcontext  # the seam named in the module docstring
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    stream_body = bytearray()
    stream_error: list[str] = []

    async def ride_stream(c: httpx.AsyncClient, doc: dict) -> None:
        try:
            async with c.stream("POST", CHAT, json={"stream": True, "messages": []}, headers=bearer(doc)) as resp:
                async for chunk in resp.aiter_bytes():
                    stream_body.extend(chunk)
        except httpx.HTTPError as e:
            stream_error.append(type(e).__name__)

    async with ObservedAsyncClient(base_url=base, timeout=30) as gw, httpx.AsyncClient(base_url=base, timeout=30) as raw:
        with given(f"a worker session admitted on the Go rail; open_at_sigterm {open_at_sigterm}; budget_s {budget_s} (GATEWAY_READ_TIMEOUT_S={budget_s})"):
            doc = await open_session(gw, task="homelab-4467-drain")
            streamer = None
            if open_at_sigterm == "a stream":
                streamer = asyncio.create_task(ride_stream(raw, doc))
                await asyncio.wait_for(upstream.first_sent.wait(), 10)
        ride_status = DASH
        release_at = None
        with when(f"SIGTERM reaches the server (second_signal {second_signal}, released {released})"):
            t0 = time.monotonic()
            server.handle_exit(signal.SIGTERM, None)
            if second_signal == "SIGTERM at 1.5 s":
                await asyncio.sleep(1.5)
                server.handle_exit(signal.SIGTERM, None)
            if released == "yes":
                await asyncio.sleep(0.6)
                ride_status = (await gw.post(CHAT, json={"stream": True, "messages": []}, headers=bearer(doc))).status_code
                await asyncio.sleep(0.6)
                release_at = time.monotonic() - t0
                upstream.release.set()
            await asyncio.wait_for(serving, budget_s + 10)
            exit_at = time.monotonic() - t0
            if streamer is not None:
                await asyncio.wait_for(streamer, 10)
    await client.aclose()
    app.state.store.close()
    if streamer is None:
        stream = DASH
    else:
        stream = "complete" if not stream_error and stream_body.endswith(b"data: [DONE]\n\n") else "cut"
    if exit_at < 1 and release_at is None:
        exit_ = "at once"
    elif release_at is not None and release_at <= exit_at < budget_s:
        exit_ = "after the stream"
    elif budget_s <= exit_at < budget_s + 1:
        exit_ = "at the budget"
    else:
        exit_ = f"other ({exit_at:.2f}s)"
    with then(f"stream = {expected_stream}, ride_during_drain = {expected_ride_during_drain}, exit = {expected_exit}",
              expected_stream={"expected": expected_stream, "actual": stream, "client_error": stream_error, "bytes": len(stream_body)},
              expected_ride_during_drain={"expected": expected_ride_during_drain, "actual": ride_status},
              expected_exit={"expected": expected_exit, "actual": exit_, "exit_s": round(exit_at, 2),
                             "release_s": None if release_at is None else round(release_at, 2)}):
        assert (stream, ride_status, exit_) == (expected_stream, expected_ride_during_drain, expected_exit), (stream_error, exit_at)
