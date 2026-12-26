"""The codex rail (GW-RAIL-CODEX, GW-CODEX-HEADROOM, GW-CODEX-OAUTH) — the ChatGPT subscription,
spoken by the `codex` harness in the `responses` dialect at `POST /openai/v1/responses`.

Lit 2026-10-22 (FU-270) as the explicit canary cell: the deployed policy declares the rail for the
`prober` role only (last in its list — only `harness: codex` speaks responses, so nothing lands on it
by default). `create_app` wires a backend only when it is handed a credential `Store` + refresh
`exchange` AND `CODEX_UPSTREAM` is set — production: the selected store's record (SQLite or Postgres) seeded from the gateway's own
login (`devbox run codex-seed`), the native refresh. Without a backend the rail is a definitive
credential miss: admission skips it (`credential-unresolved`) and the data plane answers 401
`credential-unresolved`.

Per admission (`SessionService.admit`, on the codex rail): backend present → headroom verdict →
the lifecycle's durable state. Per request: session → dialect → body (model, mode, input) →
`Lifecycle.acquire()` (off the event loop: the store lock may wait on another owner's refresh) →
the allowlisted upstream headers → stream with the bounded parser → one accounting record.

A store outage (GW-STORE-OUTAGE, ridecache.py — the same machinery as the other dialects): the session from
the pod's session cache, the request row buffered; the credential is the lifecycle's last acquired one while
it is beyond the refresh margin (`Lifecycle.cached`), a due refresh answers 503 `credential-store-unavailable`
(GW-CODEX-OAUTH's answer); the turn state is neither checked, forwarded nor issued, the headroom headers and
a canary's throttle are skipped, and no capture starts.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from . import codex_headers, responses
from .capture import Capture, Recorder, Splitter
from .config import RailPolicy, model_matches, wire_model
from .headroom import Headroom, ReportError, Verdict
from .metrics import Metrics
from .oauth import Code, Credential, Failure, Lifecycle, Store
from .proxy import inbound_token  # one token rule for every dialect (GW-CRED-BOUNDARY)
from .sessions import (
    STORE_RETRY_AFTER,
    SessionService,
    _owned_row,
    _StoreGone,
    _through_store,
    error,
    store_unavailable,
)
from .store import Store as GatewayStore
from .store import Usage
from .turn_state import HEADER, TurnStates

log = logging.getLogger("gateway.codex")

DIALECT = "responses"
UPSTREAM_PATH = "/responses"

# Lifecycle failure → data-plane answer. A store that does not answer may answer next time (503,
# retry); every other code is a durable state only an operator act changes (401, typed).
FAILURE_STATUS = {Code.STORE: 503, Code.RECOVERY: 401, Code.REVOKED: 401, Code.REFRESH: 401, Code.INVALID: 401}
# The live-canary capture (spike §Recorded live protocol experiment, the "upstream response received"
# boundary): a 200 that is not an event stream, or a typed non-2xx, is the vendor telling us something
# the fixtures never saw — the first live ride (2026-10-22 21:54Z) answered 200 with a non-SSE body and
# the log said only "upstream 200". Bounded read, response header NAMES only, a short preview with
# non-printables escaped; the formatter (GW-REDACT) scrubs the rendered line, so no credential shape
# survives even if the vendor echoed one. Never the request, never a stream (a 200 SSE is relayed, not read).
PREVIEW_BYTES = 512
PREVIEW_READ_BYTES = 4096
# Stream outcome → the status the request row and gateway_requests_total record. The client got
# 200 + bytes in every case; a broken stream is recorded as the gateway's 502, a client that went
# away as 499 (⚖ GW-RAIL-CODEX).
_SKIPPED = object()  # RideCache.side's answer for a call skipped during a store outage
OUTCOME_STATUS = {"completed": 200, "failed": 200, "incomplete": 200, "truncated": 502,
                  "protocol-error": 502, "transport-error": 502, "cancelled": 499, "pending": 499}


@dataclass(frozen=True)
class CodexBackend:
    """What production does not have yet: the credential store and the refresh exchange."""
    store: Store
    exchange: Callable[[Credential], Credential]


class CodexRail:
    def __init__(self, policy: RailPolicy, clock: Callable[[], float], backend: CodexBackend | None, upstream: str, store: GatewayStore):
        assert policy.headroom is not None and policy.refresh_margin_s is not None  # config._codex_policy
        self.policy = policy
        self.headroom = Headroom(clock, policy.headroom, store, "codex")  # the gateway's store, not the OAuth record's
        self.upstream = upstream
        self.lifecycle = (Lifecycle(backend.store, backend.exchange, clock, policy.refresh_margin_s)
                          if backend is not None and upstream else None)
        if self.lifecycle is None:
            log.warning("codex rail declared but dark: %s", "no credential store wired (gap: production write-back)"
                        if backend is None else "CODEX_UPSTREAM unset (gap: upstream profile unselected)")

    def admission(self, default_retry_s: int) -> tuple[str, int] | None:
        """None = admissible now; else (reason, retry_after_s). `credential-unresolved` and
        `credential-transient` are the credential classes GW-CRED-RESOLVE already names."""
        if self.lifecycle is None:
            return "credential-unresolved", default_retry_s
        verdict = self.headroom.verdict()
        if verdict != Verdict.ADMIT:
            return verdict.value, self.headroom.retry_after(default_retry_s)
        code = self.lifecycle.status()
        if code is Code.STORE:
            return "credential-transient", default_retry_s
        if code is not None:
            log.warning("codex: credential %s — not admissible", code.value)
            return "credential-unresolved", default_retry_s
        return None


def usage_of(obs: responses.Observation) -> Usage:
    """The four classes from a Responses usage: `input_tokens` INCLUDES `cached_tokens`, so `in` =
    the difference; no cache-write class exists on this wire. Unknown input → nothing counted."""
    if obs.input_tokens is None:
        return Usage(tokens_out=obs.output_tokens or 0)
    cached = min(obs.cached_tokens or 0, obs.input_tokens)
    return Usage(tokens_in=obs.input_tokens - cached, tokens_cache_read=cached, tokens_out=obs.output_tokens or 0)


async def _preview(resp: httpx.Response) -> str:
    """At most PREVIEW_READ_BYTES of a refused answer's body, rendered as PREVIEW_BYTES of printable
    text (non-printables escaped) with a `…(+N bytes)` tail when cut. Read errors yield `<unreadable>`."""
    try:
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body += chunk
            if len(body) >= PREVIEW_READ_BYTES:
                break
    except httpx.HTTPError:
        return "<unreadable>"
    text = bytes(body[:PREVIEW_BYTES]).decode("utf-8", "replace")
    text = "".join(c if c.isprintable() else f"\\x{ord(c):02x}" for c in text)
    return text + (f"…(+{len(body) - PREVIEW_BYTES} bytes)" if len(body) > PREVIEW_BYTES else "")


class CodexProxy:
    def __init__(self, sessions: SessionService, metrics: Metrics, rail: CodexRail | None, client: httpx.AsyncClient,
                 store: GatewayStore, recorder: Recorder | None = None):
        self.sessions, self.metrics, self.rail, self.client = sessions, metrics, rail, client
        self.turn_states = TurnStates(store)
        self.recorder = recorder

    def _refuse(self, rail: str, row, status: int, code: str, message: str, headers: dict | None = None) -> Response:
        self.metrics.request(rail, DIALECT, status, role=row and row.role, stack=row and row.stack)
        return error(status, code, message, headers)

    async def forward(self, request: Request) -> Response:
        """The relay; a scoped session's capture (GW-CODEX-CAPTURE) rides along — a gateway-side
        refusal (a typed JSON answer) persists its record here, a stream persists at its close."""
        cap_box: list[Capture] = []
        resp = await self._forward(request, cap_box)
        if cap_box and not isinstance(resp, StreamingResponse) and not cap_box[0].persisted:
            cap = cap_box[0]
            code = "?"
            with contextlib.suppress(Exception):
                code = json.loads(bytes(resp.body))["error"]["code"]
            self._record(cap, "client-response", resp.status_code, dict(resp.headers), code, len(bytes(resp.body)), None)
            self.recorder.persist(cap)
        return resp

    async def _forward(self, request: Request, cap_box: list[Capture]) -> Response:
        ride = self.sessions.ride
        row, code = self.sessions.authenticate(inbound_token(request), cached=True)
        if code == "store-unavailable":
            # GW-STORE-OUTAGE: the store does not answer and this pod never served the token — a retryable 503 ⚖
            log.warning("%s %s → 503 store-unavailable (a session this pod has not served, the store does not answer)",
                        request.method, request.url.path)
            return self._refuse("none", None, 503, code, "the store does not answer and this gateway has not served this session — retry",
                                headers={"retry-after": STORE_RETRY_AFTER})
        if code:
            log.info("%s %s → 401 %s", request.method, request.url.path, code)
            return self._refuse("none", None, 401, code, "session token unknown, expired or released")
        assert row is not None
        if row.rail != "codex":
            return self._refuse(row.rail, row, 501, "dialect-unsupported-on-rail", f"rail {row.rail} does not serve the responses dialect")
        raw = await request.body()
        try:
            doc = json.loads(raw) if raw else None
        except ValueError:
            doc = None
        if not isinstance(doc, dict):
            return self._refuse(row.rail, row, 400, "malformed-body", "body must be a JSON object")
        # GW-STORE-OUTAGE: no capture starts during an outage (its records would go to a store that does not answer)
        cap = self.recorder.start(row.id, row.task) if self.recorder is not None and not ride.down else None
        if cap is not None:
            cap_box.append(cap)
            self._record(cap, "client-request", request.method, request.url.path, request.headers, raw, doc)
        wire = wire_model(row.rail, row.model)
        asked = doc.get("model")
        if asked is None:
            doc["model"] = wire
            raw = json.dumps(doc, separators=(",", ":")).encode()
        elif not isinstance(asked, str) or not model_matches(row.rail, row.model, asked):
            log.warning("model-not-session: session=%s asked=%s session_model=%s", row.id, asked, row.model)
            return self._refuse(row.rail, row, 403, "model-not-session", f"this session rides {row.model}")
        try:
            responses.check_body(doc)
        except responses.Refused as e:
            return self._refuse(row.rail, row, 400, str(e), "the codex rail serves streaming Responses with store=false and array input")
        if self.rail is None or self.rail.lifecycle is None:
            self.metrics.credential(row.rail, "definitive")
            return self._refuse(row.rail, row, 401, "credential-unresolved", "the codex rail has no credential backend")
        try:
            credential = await asyncio.to_thread(self._credential)
        except Failure as f:
            self.metrics.credential(row.rail, "transient" if f.code is Code.STORE else "definitive")
            log.warning("codex: credential %s session=%s", f.code.value, row.id)
            return self._refuse(row.rail, row, FAILURE_STATUS[f.code], f.code.value, f"the codex credential is not usable: {f.code.value}",
                                headers={"retry-after": str(self.sessions.policy.defer_retry_s)} if f.code is Code.STORE else None)
        self.metrics.credential(row.rail, "resolved")
        try:
            headers = responses.upstream_headers(credential.access_token, credential.account_id)
        except responses.Refused:
            return self._refuse(row.rail, row, 401, "credential-invalid", "the codex credential is not usable: credential-invalid")
        try:
            # GW-STORE-OUTAGE ⚖: during an outage the turn state can be neither checked nor kept — the request rides
            # without it (the inbound header is not forwarded, no state is issued back)
            turn_key = ride.side("the codex turn state", _SKIPPED, self.turn_states.request, row.id, credential.account_id, doc,
                                 request.headers.get(HEADER))
        except ValueError:
            return self._refuse(row.rail, row, 400, "turn-state-invalid", "routing state is not bound to this session and turn")
        if turn_key is _SKIPPED:
            turn_key = None
        elif request.headers.get(HEADER) is not None:
            headers[HEADER] = request.headers[HEADER]
        del credential
        t0 = time.monotonic()
        if cap is not None:
            self._record(cap, "upstream-request", "POST", self.rail.upstream + UPSTREAM_PATH, headers, raw, doc)
        try:
            req = self.client.build_request("POST", self.rail.upstream + UPSTREAM_PATH, headers=headers, content=raw)
            resp = await self.client.send(req, stream=True)
        except httpx.TimeoutException as e:
            return self._upstream_error(row, 504, "upstream-timeout", type(e).__name__, t0, cap)
        except httpx.HTTPError as e:
            return self._upstream_error(row, 502, "upstream-unreachable", type(e).__name__, t0, cap)
        status = resp.status_code
        refusal = responses.http_failure(status)
        ctype = resp.headers.get("content-type", "").split(";")[0].strip()
        # A 200 whose content-type is PRESENT and not an event stream is refused; a 200 with NO
        # content-type is relayed as a stream — the live backend omits the header on its streaming
        # answer (2026-10-22 22:27Z, the second ride's capture: a real Responses stream behind
        # Cloudflare with no Content-Type; the bounded parser fails closed on a non-SSE body).
        if refusal is None and status == 200 and ctype and ctype != "text/event-stream":
            refusal = "upstream-content-type"
        if refusal is None and status == 200 and not ctype:
            log.info("codex upstream 200 without a content-type — relayed as a stream session=%s", row.id)
        if cap is not None:
            self._record(cap, "upstream-response", status, resp.headers, refusal)
        if refusal:
            # An auth refusal's body is never read (GW-RAIL-CODEX: 401/403 never relay a body — not into a log either).
            preview = await _preview(resp) if refusal != "upstream-auth" else "<not read: auth>"
            await resp.aclose()
            log.error("%s codex %d session=%s content-type=%r length=%s headers=[%s] body=%r", refusal, status, row.id,
                      ctype, resp.headers.get("content-length", "?"), ",".join(sorted(set(resp.headers.keys()))), preview)
            if refusal == "upstream-auth":
                self.metrics.upstream_auth_rejected(row.rail)
            return self._upstream_error(row, 502, refusal, f"upstream {status}", t0, cap)
        if status == 429:
            body = await resp.aread()
            await resp.aclose()
            elapsed = time.monotonic() - t0
            self.metrics.request(row.rail, DIALECT, 429, elapsed, role=row.role, stack=row.stack)
            ride.record(row.id, 429, int(elapsed * 1000), ts=self.sessions.clock(), ended="rate-limited")
            if row.canary_provider == "codex" and self.sessions.codex_catalog is not None:
                # GW-CATALOG-CODEX-CANARY: a 429 on the canary's turn is no verdict — the id backs off and stays candidate
                ride.side("the codex canary's throttle", None, self.sessions.codex_catalog.throttle, row.model, self.sessions.clock())
            out = {"content-type": resp.headers.get("content-type", "application/json"),
                   "retry-after": resp.headers.get("retry-after", "30")}
            if cap is not None:
                self._record(cap, "client-response", 429, out, "rate-limited", len(body), None)
                self.recorder.persist(cap)
            return Response(body, status_code=429, headers=out)
        state = (ride.side("the codex turn state", None, self.turn_states.response, row.id, turn_key, resp.headers.get(HEADER))
                 if turn_key is not None else None)
        self._headroom_headers(row, resp.headers)
        return self._stream(resp, row, t0, {HEADER: state} if state else {}, cap)

    def _credential(self) -> Credential:
        """The lifecycle's acquire while the store answers; during an outage (GW-STORE-OUTAGE) the lifecycle's last
        acquired credential while it is beyond the refresh margin ⚖ — a refresh needs the fence, which is the store,
        so a due one answers the store class (503 `credential-store-unavailable`, GW-CODEX-OAUTH's answer) without
        trying it."""
        if self.sessions.ride.down:
            cached = self.rail.lifecycle.cached()
            if cached is None:
                raise Failure(Code.STORE)
            return cached
        return self.rail.lifecycle.acquire()

    def _headroom_headers(self, row, headers) -> None:
        """GW-CODEX-HEADROOM §Upstream headers: the relayed answer's `x-codex-*` windows are the second
        observation source. Read on the relayed 200 only (a refused answer and a 429 are not read); the
        outcome is counted and logged, never the request's — a malformed header leaves the ride alone."""
        try:
            report = codex_headers.translate(headers, self.rail.headroom.clock())
            if report is None:
                outcome = "absent"
            elif self.sessions.ride.side("the codex upstream headroom report", _SKIPPED, self.rail.headroom.observe, report) is _SKIPPED:
                return  # GW-STORE-OUTAGE: the report is dropped, uncounted (no read was judged)
            else:
                outcome = "accepted"
        except ReportError as e:
            outcome = str(e)
        self.metrics.codex_upstream_headroom(outcome)
        (log.info if outcome in ("accepted", "absent") else log.warning)("codex upstream headroom headers: %s session=%s", outcome, row.id)

    def _record(self, cap: Capture, boundary: str, *args) -> None:
        """A recorder fault never reaches the ride (GW-CODEX-CAPTURE: the observer is passive)."""
        try:
            {"client-request": cap.client_request, "upstream-request": cap.upstream_request,
             "upstream-response": cap.upstream_response, "client-response": cap.client_response,
             "upstream-event": cap.event}[boundary](*args)
        except Exception as e:  # noqa: BLE001
            log.warning("capture: %s record failed session=%s: %s", boundary, cap.session_id, type(e).__name__)

    def _upstream_error(self, row, status: int, code: str, detail: str, t0: float, cap: Capture | None = None) -> Response:
        elapsed = time.monotonic() - t0
        self.metrics.request(row.rail, DIALECT, status, elapsed, role=row.role, stack=row.stack)
        self.sessions.ride.record(row.id, status, int(elapsed * 1000), ts=self.sessions.clock(), ended=code)
        log.warning("%s codex session=%s: %s", code, row.id, detail)
        if cap is not None:
            self._record(cap, "client-response", status, {"content-type": "application/json"}, code, 0, None)
            self.recorder.persist(cap)
        return error(status, code, f"rail codex upstream: {detail}")

    def _stream(self, resp: httpx.Response, row, t0: float, headers: dict, cap: Capture | None = None) -> StreamingResponse:
        obs = responses.Observation()
        closed = [False]
        relayed = [0]

        async def close():
            if not closed[0]:
                closed[0] = True
                await resp.aclose()
                elapsed = time.monotonic() - t0
                status = OUTCOME_STATUS[obs.outcome]
                usage = usage_of(obs)
                self.metrics.request(row.rail, DIALECT, status, elapsed, role=row.role, stack=row.stack)
                self.metrics.tokens(row.rail, usage, role=row.role, stack=row.stack)
                self.sessions.ride.record(row.id, status, int(elapsed * 1000), usage, ts=self.sessions.clock(), ended=obs.outcome)
                log.info("responses rail=codex session=%s outcome=%s status=%d ms=%d in=%d cache_read=%d out=%d",
                         row.id, obs.outcome, status, int(elapsed * 1000), usage.tokens_in, usage.tokens_cache_read,
                         usage.tokens_out)
                if cap is not None:
                    self._record(cap, "client-response", status, headers, obs.outcome, relayed[0],
                                 {"in": usage.tokens_in, "cache_read": usage.tokens_cache_read, "out": usage.tokens_out},
                                 obs.outcome == "cancelled")
                    self.recorder.persist(cap)

        async def tee(chunks):
            """The capture's tap on the relayed bytes: each chunk is counted and split into events for the
            record, then yielded unchanged — the observer never buffers, delays or replays the relay."""
            splitter = Splitter()
            async for chunk in chunks:
                relayed[0] += len(chunk)
                try:
                    for data in splitter.feed(chunk):
                        self._record(cap, "upstream-event", data)
                except Exception as e:  # noqa: BLE001
                    log.warning("capture: event split failed session=%s: %s", row.id, type(e).__name__)
                yield chunk

        source = resp.aiter_raw() if cap is None else tee(resp.aiter_raw())
        return StreamingResponse(responses.relay(source, obs, close), status_code=200,
                                 media_type="text/event-stream", headers=headers)


async def openai_responses(request: Request) -> Response:
    return await request.app.state.codex_proxy.forward(request)


async def get_session_capture(request: Request) -> Response:
    """GET /sessions/{id}/capture (GW-CODEX-CAPTURE): the sanitized four-boundary bundle of a scoped
    codex session, under the session's own lookup rule (GW-SESSIONS-AUTH route `lookup`: the admitting
    caller or a judge). No records = 404 `capture-not-found` (an unscoped session, or the recorder off)."""
    svc, row, refused = await _owned_row(request, "lookup")
    if refused is not None:
        return refused
    recorder = request.app.state.codex_proxy.recorder
    try:  # GW-STORE-OUTAGE: the capture read is the route's second store read — guarded like the first
        bundle = _through_store(svc, f"capture id={row.id}", recorder.bundle, row.id, row.task) if recorder is not None else None
    except _StoreGone as e:
        return store_unavailable(str(e))
    if bundle is None:
        return error(404, "capture-not-found", "no capture records for that session (not scoped, or the recorder is off)")
    return JSONResponse(bundle)
