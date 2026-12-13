"""Starlette app factory (the island's one wiring point)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import types
from collections.abc import Callable

import httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from . import __version__
from .capacity import Capacity
from .capture import Recorder
from .catalog import GoCatalog
from .codex import CodexBackend, CodexProxy, CodexRail, get_session_capture, openai_responses
from .codex_catalog import CodexCatalog, catalog_codex
from .codex_usage import UsagePoll
from .config import Policy, Settings, load_codex_canary, wire_model
from .credentials import CredentialResolver, CredentialSource, KubeSecrets
from .drain import Drain, TrackOpen
from .go_usage import GoUsagePoll
from .headroom import Headroom
from .liveness import KubePods, PodSource
from .logging import register_literal
from .metrics import Metrics
from .orcatalog import OpenRouterCatalog
from .providers import UNATTRIBUTED, EndpointSnapshot
from .proxy import Proxy, anthropic_messages, openai_chat, openai_models
from .pull import KubeTokenReviews, TokenReviewer
from .sessions import (
    SessionService,
    delete_session,
    get_session,
    list_sessions,
    post_session_env,
    post_session_outcome,
    post_sessions,
)
from .store import Store
from .tierview import TierDerivation
from .wire import WireProbe, WireRecorder, load_declarations, wire_index, wire_member

log = logging.getLogger("gateway.app")


async def healthz(request: Request) -> JSONResponse:
    # GW-HEALTH §The drain on SIGTERM: unchanged while draining — Kubernetes marks a terminating pod not-ready
    # itself, and a still-passing probe keeps its endpoint `serving` for the terminating-endpoint fallback.
    store: Store = request.app.state.store
    if not store.ping():
        return JSONResponse({"error": {"code": "db-unavailable", "message": "the store does not answer"}}, status_code=503)
    return JSONResponse({"ok": True, "db": store.mode, "release": request.app.state.release})


async def livez(request: Request) -> JSONResponse:
    """GW-HEALTH §Liveness: answered on the event loop, reads nothing — a wedged loop answers nothing; a drain changes nothing."""
    return JSONResponse({"ok": True})


async def catalog_opencode(request: Request) -> JSONResponse:
    """GW-CATALOG-GO's read-only view: the snapshots admission reads, never a credential — with the
    Go rail's price per model (GW-MODEL-TIERS §Cost per clean ride: the plan fee over what it bought)."""
    svc: SessionService = request.app.state.sessions
    pricing = svc.capacity.go_pricing("opencode", svc.clock()) if "opencode" in svc.policy.rails else None
    return JSONResponse(request.app.state.catalog.view(pricing))


def _openrouter_view(svc: SessionService, cat: OpenRouterCatalog) -> dict:
    harness = cat.canary.harness if cat.canary else "opencode"

    def order(model: str) -> list[str]:
        verdict, plan = svc.provider_plan("openrouter", model, harness, "", "", svc.clock())
        return [e.slug for e in plan] if verdict == "pinned" else []

    return cat.view(order)


async def catalog_openrouter(request: Request) -> JSONResponse:
    """GW-CATALOG-OR's read-only view: the endpoint snapshot with every cell's entry state, the
    provider the data plane would pin per model, the canary budget — never a credential."""
    return JSONResponse(_openrouter_view(request.app.state.sessions, request.app.state.orcatalog))


async def catalog_tiers(request: Request) -> JSONResponse:
    """GW-MODEL-TIERS' read-only view: the lists the gateway derived at its last good refresh, the evidence
    behind each id, and whether each equals the list the admission walks. No derivation = an empty view."""
    return JSONResponse(request.app.state.tier_derivation.view())


async def metrics(request: Request) -> PlainTextResponse:
    return PlainTextResponse(request.app.state.metrics.render(), media_type="text/plain; version=0.0.4; charset=utf-8")


async def _reprobe_loop(proxy: Proxy, every_s: float = 30.0) -> None:
    while True:
        try:
            await proxy.reprobe()
        except Exception:  # noqa: BLE001 — the loop must outlive any one probe's failure
            log.exception("credential re-probe loop: one pass failed")
        await asyncio.sleep(every_s)


async def _reap_loop(sessions: SessionService, every_s: float) -> None:
    while True:
        await asyncio.sleep(every_s)
        try:
            await sessions.reap()
        except Exception:  # noqa: BLE001 — the loop must outlive any one pass's failure
            log.exception("session reaper: one pass failed")


async def _lead(store: Store, loops: list[tuple[str, Callable[[], object]]], every_s: float, first: asyncio.Event) -> None:
    """GW-HEALTH §The leader: the background loops run only on the pod holding the store's leadership. Each tick
    asks the store (`leader_hold` — a Postgres advisory lock on a dedicated connection; SQLite: always), starts
    the loops on gaining it and cancels them on losing it. `first` is set after the first tick."""
    tasks: list[asyncio.Task] = []

    async def stop() -> None:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        tasks.clear()

    try:
        while True:
            try:
                held = await asyncio.to_thread(store.leader_hold)
            except Exception:  # noqa: BLE001 — an unanswering store is no leadership; the next tick retries
                held = False
            if held and not tasks:
                log.info("leader: this pod holds the leadership — the background loops start")
                tasks.extend(asyncio.create_task(make(), name=name) for name, make in loops)
            elif not held and tasks:
                log.warning("leader: leadership lost — the background loops stop")
                await stop()
            first.set()
            await asyncio.sleep(every_s)
    finally:
        await stop()
        with contextlib.suppress(Exception):
            await asyncio.to_thread(store.leader_release)


def create_app(
    settings: Settings,
    policy: Policy | None = None,
    source: CredentialSource | None = None,
    store: Store | None = None,
    client: httpx.AsyncClient | None = None,
    clock=time.time,
    codex_backend: CodexBackend | None = None,
    reviewer: TokenReviewer | None = None,
    reprobe_every_s: float = 30.0,
    pods: PodSource | None = None,
    drain: Drain | None = None,
    leader_every_s: float = 5.0,
) -> Starlette:
    policy = policy or Policy.load(settings.policy_path)
    register_literal(settings.opencode_go_api_key)  # the Go key has no recognisable shape — GW-REDACT masks it by value
    store = store or Store(settings.db_path)
    source = source or KubeSecrets()
    resolver = CredentialResolver(policy, source, settings.opencode_go_api_key, settings.cred_cache_s,
                                  settings.cred_negative_cache_s, clock)
    m = Metrics(policy.stacks)
    m.bind_active_sessions(lambda: store.active_counts(clock()))
    m.bind_db_mode(lambda: store.mode)
    m.bind_leader(lambda: store.leader)
    m.bind_release(settings.release)
    client = client or httpx.AsyncClient(
        timeout=httpx.Timeout(connect=settings.connect_timeout_s, read=settings.read_timeout_s, write=60, pool=10),
        follow_redirects=False,
    )
    # The Go catalog leg (GW-CATALOG-GO): starts from the store's last good snapshots, refreshes on
    # the schedule the lifespan runs (tests call refresh() themselves — ASGI transports run no lifespan).
    # Admission reads it: the Go window draw's prices, per-model limits and not-in-catalog.
    # GW-WIRE-RECORD: every vendor read's latest answer, kept before its parser reads it.
    # GW-WIRE-PROBE: the declarations file (its own file, never the policy) — a malformed one refuses to start.
    declarations = load_declarations(settings.wire_path, policy.rails)
    wire = WireRecorder(store, clock, settings.wire_max_bytes, secrets=(settings.opencode_go_api_key or "",), declarations=declarations)
    catalog = GoCatalog(policy, store, client, settings.go_catalog_urls, settings.opencode_go_api_key, clock,
                        settings.go_catalog_refresh_s, wire)
    m.bind_extra(catalog.render)
    # GW-SESSIONS-PULL's identity check: the kube TokenReview API (tests hand a StaticTokenReviews in).
    sessions = SessionService(policy, store, resolver, m, settings.self_url, clock,
                              capacity=Capacity(policy, store, catalog, clock), reviewer=reviewer or KubeTokenReviews())
    sessions.pods = pods or KubePods()
    m.bind_transport_facts(lambda: sessions.capacity.cooled_counts(clock()), sessions.capacity.rejected_counts)
    # The openrouter rail's provider axis (GW-RAIL-OPENROUTER): the endpoint snapshot the catalog leg
    # writes (homelab#2742) and selection reads; no snapshot = every openrouter request rides unpinned.
    providers = EndpointSnapshot(store)
    sessions.providers = providers
    or_rail = policy.rails.get("openrouter")
    or_models = {wire_model("openrouter", mid) for tier in (or_rail.models.values() if or_rail else ()) for mid in tier}
    m.bind_provider_bounds(lambda: or_models, lambda: providers.slugs() | {UNATTRIBUTED})
    # The OpenRouter catalog leg (GW-CATALOG-OR): the registry the snapshot comes from, the cells' entry
    # states and the canary gate. Runs only when the policy declares `rails.openrouter.catalog`.
    orcatalog = OpenRouterCatalog(policy, store, client, resolver, providers, settings.upstreams["openrouter"],
                                  settings.or_mcp_url, clock, settings.or_catalog_refresh_s, wire)
    sessions.orcatalog = orcatalog if orcatalog.enabled else None
    # GW-CATALOG-CODEX-CANARY: the codex rail's entry canary — its declaration is its own file (never the policy);
    # a canary session's verdict goes to the catalog of its rail (`provider: codex` names the codex rail).
    codex_probe = declarations.probes.get("codex-models")
    codex_catalog = CodexCatalog(store, clock, load_codex_canary(settings.codex_canary_path),
                                 codex_probe.interval_s if codex_probe is not None else None)
    sessions.codex_catalog = codex_catalog

    def _judge(model: str, provider: str, clean: bool, klass: str | None, now: float) -> None:
        if provider == "codex":
            codex_catalog.judge(model, provider, clean, klass, now)
        elif orcatalog.enabled:
            orcatalog.judge(model, provider, clean, klass, now)

    sessions.outcomes.judge = _judge
    if orcatalog.enabled:
        m.bind_extra(orcatalog.render)
    # GW-MODEL-TIERS §The derivation at a refresh (the cut-over: the admission walks the derived lists):
    # every good refresh of either catalog leg re-derives the lists from the store's own evidence.
    def _go_view() -> dict:
        return catalog.view(sessions.capacity.go_pricing("opencode", clock()) if "opencode" in policy.rails else None)

    tier_derivation = TierDerivation(policy, store, _go_view,
                                     (lambda: _openrouter_view(sessions, orcatalog)) if orcatalog.enabled else None,
                                     clock, settings.benchmarks_manual_path)
    sessions.tier_derivation = tier_derivation
    catalog.on_refresh = tier_derivation.run
    orcatalog.on_refresh = tier_derivation.run
    orcatalog.derivation_pending = tier_derivation.pending  # the OpenRouter leg carries the benchmark rows: it refreshes at once when none is stored
    # The walked derivation's evidence age is the staleness alert's signal (a comparison on a month-old
    # price is a wrong answer — #2718 item 3); absent while no derivation exists.
    m.bind_tier_evidence(lambda: tier_derivation.evidence_age(clock()))
    proxy = Proxy(sessions, m, settings.upstreams, client)
    # The codex rail exists only when the policy declares it; it has a credential backend only when
    # one is handed in (tests: the FAKE store; production: __main__'s SqliteStore + NativeRefresh).
    codex = (CodexRail(policy.rails["codex"], clock, codex_backend, settings.upstreams.get("codex", ""), store)
             if "codex" in policy.rails else None)
    sessions.codex = codex
    if codex is not None:
        # GW-CODEX-HEADROOM §Gauges: an ACCEPTED report renders gateway_subscription_*{rail="codex"};
        # a restart renders nothing until the next one (the headroom is forgotten with the process).
        codex.headroom.on_accept = lambda snapshot: m.subscription_report("codex", snapshot.windows)
    recorder = Recorder(store, settings.codex_capture_task_prefix, settings.codex_capture_max_bytes, clock)
    if recorder.enabled:
        purged = store.purge_captures(clock() - settings.codex_capture_retention_days * 86400)
        log.info("codex capture: ON for tasks %r* (max %d bytes/request, retention %gd, %d old records purged)",
                 recorder.task_prefix, recorder.max_bytes, settings.codex_capture_retention_days, purged)
    codex_proxy = CodexProxy(sessions, m, codex, client, store, recorder)
    # GW-CODEX-HEADROOM §Poll: the gateway's own usage observation — the only report producer today.
    # Runs on the lifespan when the rail has a credential backend AND CODEX_USAGE_URL names the endpoint.
    m.bind_codex_rail(codex is not None)  # the poll counter family exists only for a declared rail
    codex_poll = UsagePoll(codex, client, settings.codex_usage_url, m, clock, wire) if codex is not None else None
    if codex is not None and not (codex_poll and codex_poll.enabled):
        log.warning("codex usage poll dark: %s — the rail answers quota-unknown",
                    "CODEX_USAGE_URL unset" if not settings.codex_usage_url else "no credential backend")
    wire_probe = WireProbe(declarations, {"codex": codex} if codex is not None else {}, settings.upstreams, client, wire, clock)
    m.bind_extra(wire_probe.render)
    # GW-SESSIONS-CAPACITY §Go account headroom: gated by `rails.opencode.headroom` — a policy without the
    # block admits the Go rail exactly as before, with no poll. The poll uses the gateway's own Go key.
    go_headroom = (Headroom(clock, policy.rails["opencode"].headroom, store, "opencode")
                   if "opencode" in policy.rails and policy.rails["opencode"].headroom is not None else None)
    sessions.go_headroom = go_headroom
    go_poll = (GoUsagePoll(go_headroom, client, settings.opencode_usage_url, settings.opencode_go_api_key, clock, m)
               if go_headroom is not None else None)
    m.bind_go_rail(go_headroom is not None)  # the Go poll counter family exists only under the headroom block
    if go_headroom is not None:
        # GW-SESSIONS-CAPACITY §Go account headroom: an ACCEPTED reading renders gateway_subscription_*{rail="opencode"}.
        go_headroom.on_accept = lambda snapshot: m.subscription_report("opencode", snapshot.windows)
    if go_poll is not None and not go_poll.enabled:
        log.warning("opencode usage poll dark: OPENCODE_USAGE_URL unset — the Go rail answers quota-unknown")

    @contextlib.asynccontextmanager
    async def lifespan(app):
        log.info("agent-gateway %s up: db=%s rails=%s stacks=%s", __version__, store.mode,
                 ",".join(policy.rails), ",".join(policy.stacks))
        # The seven background loops run on the LEADER only (GW-HEALTH §The leader; _lead): a rejected credential
        # recovers WITHOUT traffic (sessions.md §Capacity); a session whose pod is gone is reaped (GW-SESSIONS-LIVENESS);
        # the Go catalog's schedule (GW-CATALOG-GO: a refresh at start unless the stored snapshots are younger than
        # go_catalog_refresh_s, then every interval); the OpenRouter catalog's (GW-CATALOG-OR: the same rule — a roll
        # inside the interval keeps the persisted refreshed_at, i.e. the canary window, #2775 gap 2); the codex usage
        # poll and the Go usage poll (GW-CODEX-HEADROOM §Poll, GW-SESSIONS-CAPACITY §Go account headroom: a poll at
        # start, then every poll_interval_s); the declared probes (GW-WIRE-PROBE: at start only what is older than its interval).
        loops: list[tuple[str, Callable[[], object]]] = []
        if reprobe_every_s:
            loops.append(("reprobe", lambda: _reprobe_loop(proxy)))
        if policy.liveness_check_s:
            loops.append(("reaper", lambda: _reap_loop(sessions, policy.liveness_check_s)))
        if "opencode" in policy.rails and settings.go_catalog_refresh_s > 0:
            loops.append(("go-catalog", catalog.run))
        if orcatalog.enabled and settings.or_catalog_refresh_s > 0:
            loops.append(("openrouter-catalog", orcatalog.run))
        if codex_poll is not None and codex_poll.enabled:
            loops.append(("codex-usage-poll", codex_poll.run))
        if go_poll is not None and go_poll.enabled:
            loops.append(("go-usage-poll", go_poll.run))
        if wire_probe.enabled:
            loops.append(("wire-probe", wire_probe.run))
        first = asyncio.Event()
        leading = asyncio.create_task(_lead(store, loops, leader_every_s, first), name="leader")
        await first.wait()  # the first tick: a SQLite process leads (loops started) before it serves
        try:
            yield
        finally:
            leading.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await leading
            await client.aclose()
            store.close()

    drain = drain or Drain()  # GW-HEALTH §The drain on SIGTERM — __main__'s DrainingServer flips it (a StoreGate hands its own in)
    openai_routes = [
        Route("/chat/completions", openai_chat, methods=["POST"]),
        Route("/models", openai_models, methods=["GET"]),
    ]
    app = Starlette(
        routes=[
            Route("/healthz", healthz, methods=["GET"]),
            Route("/livez", livez, methods=["GET"]),
            Route("/metrics", metrics, methods=["GET"]),
            Route("/catalog/opencode", catalog_opencode, methods=["GET"]),
            Route("/catalog/openrouter", catalog_openrouter, methods=["GET"]),
            Route("/catalog/codex", catalog_codex, methods=["GET"]),
            Route("/catalog/tiers", catalog_tiers, methods=["GET"]),
            Route("/wire", wire_index, methods=["GET"]),
            Route("/wire/{source}", wire_member, methods=["GET"]),
            Route("/sessions", post_sessions, methods=["POST"]),
            Route("/sessions", list_sessions, methods=["GET"]),
            Route("/sessions/{id}", get_session, methods=["GET"]),
            Route("/sessions/{id}", delete_session, methods=["DELETE"]),
            Route("/sessions/{id}/env", post_session_env, methods=["POST"]),
            Route("/sessions/{id}/outcome", post_session_outcome, methods=["POST"]),
            Route("/sessions/{id}/capture", get_session_capture, methods=["GET"]),
            Route("/anthropic/v1/messages", anthropic_messages, methods=["POST"]),
            # The OpenAI dialect under its contract prefix AND the OpenRouter-shaped `/api/v1`
            # alias: goose computes `$OPENROUTER_HOST/api/v1/…` and opencode's provider baseURL
            # is `<host>/api/v1` today (agent-session.sh), so the alias is what those harnesses
            # reach without a new launcher knob. One handler set, two prefixes.
            # The `responses` dialect (GW-RAIL-CODEX) — the contract prefix only, no `/api/v1` alias.
            Route("/openai/v1/responses", openai_responses, methods=["POST"]),
            *[Route("/openai/v1" + r.path, r.endpoint, methods=list(r.methods or [])) for r in openai_routes],
            *[Route("/api/v1" + r.path, r.endpoint, methods=list(r.methods or [])) for r in openai_routes],
        ],
        lifespan=lifespan,
        middleware=[Middleware(TrackOpen, drain=drain)],
    )
    app.state.settings = settings
    app.state.policy = policy
    app.state.store = store
    app.state.release = settings.release
    app.state.drain = drain
    app.state.resolver = resolver
    app.state.metrics = m
    app.state.sessions = sessions
    app.state.capacity = sessions.capacity
    app.state.proxy = proxy
    app.state.codex = codex
    app.state.codex_proxy = codex_proxy
    app.state.go_usage = go_poll
    app.state.codex_poll = codex_poll
    app.state.catalog = catalog
    app.state.wire = wire
    app.state.codex_catalog = codex_catalog
    app.state.wire_probe = wire_probe
    app.state.providers = providers
    app.state.orcatalog = orcatalog
    app.state.tier_derivation = tier_derivation
    return app


UNREADY = {"error": {"code": "db-unavailable", "message": "the store has not answered since start — the pod stays unready"}}
LIVE = {"ok": True}  # GW-HEALTH §Liveness — the gate answers /livez itself: liveness never waits for the store


class StoreGate:
    """GW-HEALTH §A Postgres store is waited for (Goal homelab#4465 pin 6): under a postgresql:// GATEWAY_DB
    the gateway does NOT fail open. Until the store answers, every path — `/healthz` included — answers
    503 `db-unavailable` (the readiness probe keeps the pod out of the Service, so the other replica
    serves) — except `/livez`, which answers `200 {ok: true}` as the real app does (liveness reads no store,
    so a database outage never restarts the pod) — and a retry loop pings the store every `retry_s`. On the first answer the real app is built
    (its constructors read the store) and its lifespan entered; from then on every request is its."""

    def __init__(self, store: Store, build: Callable[[], Starlette], retry_s: float = 5.0, drain: Drain | None = None):
        self.store = store
        # build_server reads `app.state.drain`; the real app is built with this same Drain (create_served_app)
        self.state = types.SimpleNamespace(drain=drain or Drain())
        self._build = build
        self.retry_s = retry_s
        self.app: Starlette | None = None
        self._task: asyncio.Task | None = None
        self._stack: contextlib.AsyncExitStack | None = None

    async def start(self) -> None:
        self._stack = contextlib.AsyncExitStack()
        self._task = asyncio.create_task(self._wait(), name="store-gate")

    async def _wait(self) -> None:
        """Ping, build, enter the lifespan — all three retried: a store that answers the ping and then fails
        the build or the lifespan's reads (the connection dropping just after the database came up) is logged
        and pinged again after `retry_s`, never left as a dead task behind a gate answering 503 for good."""
        assert self._stack is not None
        while True:
            if await asyncio.to_thread(self.store.ping):
                try:
                    app = self._build()
                    await self._stack.enter_async_context(app.router.lifespan_context(app))
                except Exception as e:  # noqa: BLE001 — any failure of the first build is retried, not fatal
                    log.error("store gate: the store answered, then the gateway failed to start on it — retrying in %gs (%s: %s)",
                              self.retry_s, type(e).__name__, e)
                else:
                    self.app = app
                    log.info("store gate: the store answers — serving")
                    return
            await asyncio.sleep(self.retry_s)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._stack is not None:
            await self._stack.aclose()  # the real app's lifespan closes the store
        if self.app is None:
            self.store.close()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await self.start()
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await self.stop()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if self.app is None:
            if scope["type"] == "http":
                if scope.get("path") == "/livez":
                    await JSONResponse(LIVE)(scope, receive, send)
                else:
                    await JSONResponse(UNREADY, status_code=503)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def create_served_app(settings: Settings, store: Store | None = None, retry_s: float = 5.0, **kwargs):
    """The process's app (`__main__`): a SQLite store serves `create_app` at once (its fail-open already
    decided at open); a Postgres store is served behind the StoreGate until it answers."""
    store = store or Store(settings.db_path)
    drain = kwargs.pop("drain", None) or Drain()
    if store.mode != "postgres":
        return create_app(settings, store=store, drain=drain, **kwargs)
    return StoreGate(store, lambda: create_app(settings, store=store, drain=drain, **kwargs), retry_s, drain=drain)
