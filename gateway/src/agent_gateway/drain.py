"""Graceful shutdown — the drain on SIGTERM (GW-HEALTH §The drain on SIGTERM; GW-SESSIONS-ADMIT
§A draining gateway admits nothing).

On SIGTERM the pod keeps its listening socket and stops ADMITTING: `POST /sessions` answers the
typed defer `draining`, and every other request — the data plane of an already-admitted session
above all, and the probes — is served as before. The process exits once no HTTP request is open,
or when the drain budget runs out: a fixed wall-clock cap on the whole drain, `GATEWAY_READ_TIMEOUT_S`
seconds from the signal. uvicorn's graceful-shutdown timeout is only ever the budget's remainder
(a second SIGTERM or a SIGINT included), so the whole exit stays within the cap. Plain uvicorn
closes its socket at the signal, which would refuse the admissions the drain must answer.
"""

from __future__ import annotations

import logging
import signal
import time
from types import FrameType

import uvicorn

log = logging.getLogger("gateway.drain")


class Drain:
    """The pod's drain state and its count of open HTTP requests (a stream counts until its last byte)."""

    def __init__(self) -> None:
        self.draining = False
        self.open = 0

    def begin(self) -> None:
        if not self.draining:
            self.draining = True
            log.warning("drain: SIGTERM — admissions defer `draining`, the rest is served; %d request(s) open", self.open)


class TrackOpen:
    """ASGI middleware: counts the HTTP requests in flight. Starlette returns from a streaming
    response only after its body's last chunk (or the client's disconnect), so an open stream is
    an open request."""

    def __init__(self, app, drain: Drain) -> None:
        self.app, self.drain = app, drain

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        self.drain.open += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.drain.open -= 1


class DrainingServer(uvicorn.Server):
    """uvicorn, with SIGTERM turned into a drain. Any other signal — and a second SIGTERM — keeps
    uvicorn's own handling (its graceful shutdown, bounded by `timeout_graceful_shutdown`)."""

    def __init__(self, config: uvicorn.Config, drain: Drain, budget_s: float, clock=time.monotonic) -> None:
        super().__init__(config)
        self.drain, self.budget_s, self.clock = drain, budget_s, clock
        self.deadline: float | None = None

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        if sig == signal.SIGTERM and not self.drain.draining:
            self.deadline = self.clock() + self.budget_s
            self.drain.begin()
            return
        if self.deadline is not None:
            # a second SIGTERM / a SIGINT mid-drain: uvicorn's shutdown gets what is left of the cap, never a fresh one
            self.config.timeout_graceful_shutdown = max(self.deadline - self.clock(), 0.1)
        super().handle_exit(sig, frame)

    async def on_tick(self, counter: int) -> bool:
        if self.deadline is not None and not self.should_exit:
            remaining = self.deadline - self.clock()
            if self.drain.open == 0 or remaining <= 0:
                log.warning("drain: %s — exiting", "no request open" if self.drain.open == 0
                            else f"budget {self.budget_s:g}s spent, {self.drain.open} request(s) cut")
                # uvicorn's own wait for open connections gets what is left of the budget, never a second one.
                self.config.timeout_graceful_shutdown = max(remaining, 0.1)
                self.should_exit = True
        return await super().on_tick(counter)


def build_server(app, budget_s: float, **config) -> DrainingServer:
    """The production server (`__main__`): uvicorn's graceful-shutdown timeout starts at the drain cap."""
    cfg = uvicorn.Config(app, timeout_graceful_shutdown=budget_s, **config)
    return DrainingServer(cfg, app.state.drain, budget_s)
