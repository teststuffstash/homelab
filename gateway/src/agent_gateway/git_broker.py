"""The git credential broker — `python -m agent_gateway git-broker` (GW-GIT-BROKER, ADR-139 step 1).

A process of its own, from the gateway's image: it hands a loop pod or a ride the GitHub token of its own
namespace, once per git operation (`GET /git-token`, `GET /loop-git-token`). It mints nothing — External Secrets
writes the tokens into labelled Secrets in `agent-coordinator` — and it opens no store, reads no policy and
holds no LLM credential. The caller is TokenReviewed on every request (for the API server's own audience: callers
send their pod's default ServiceAccount token); the Secret read behind it is cached 60 s, a miss 5 s.

`TokenReviewer` (pull.py) and `SecretReader` are the seams: `KubeTokenReviews` / `KubeSecretReader` in the pod,
the same two classes over a fake kube API in tests.
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from .credentials import KUBE_API, SA_DIR
from .pull import KubeTokenReviews, ReviewTransient, TokenReviewer

log = logging.getLogger("gateway.git_broker")

SECRET_NS = "agent-coordinator"
TOKEN_TTL_S = 60.0
MISS_TTL_S = 5.0
LOOP_SA = "agentstack-loop"
ROLE_SECRETS = {"coordinator": "loop-git-{stack}", "reviewer": "loop-reviewer-git-{stack}", "intake": "loop-intake-git-{stack}"}
ROUTES = ("git-token", "loop-git-token")
OUTCOMES = ("served", "refused", "absent", "transient", "review-transient")
DNS_LABEL = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")

_BODIES = {403: "forbidden", 404: "unresolvable", 503: "unresolvable (transient)"}


class SecretMissing(Exception):
    """The kube API's verdict on the read: the Secret is not there for the broker (404 / 403)."""


class SecretBlip(Exception):
    """The read says nothing about the Secret (a 5xx, a 401, a refused connection, no answer)."""


class SecretReader(Protocol):
    async def read(self, name: str) -> dict:
        """The Secret `name` of `agent-coordinator`, or raise SecretMissing / SecretBlip (the message is the reason)."""
        ...


class KubeSecretReader:
    """The in-pod reader: the broker's own ServiceAccount token + CA from the projected volume, one GET per read."""

    def __init__(self, sa_dir: str = SA_DIR, api: str = KUBE_API, timeout_s: float = 10.0):
        self.sa_dir, self.api, self.timeout_s = sa_dir, api, timeout_s
        self._client: httpx.AsyncClient | None = None

    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            ctx = ssl.create_default_context(cafile=f"{self.sa_dir}/ca.crt")
            self._client = httpx.AsyncClient(base_url=self.api, verify=ctx, timeout=self.timeout_s)
        return self._client

    async def read(self, name: str) -> dict:
        try:
            with open(f"{self.sa_dir}/token", encoding="utf-8") as fh:
                own = fh.read().strip()
            r = await self.client().get(f"/api/v1/namespaces/{SECRET_NS}/secrets/{name}", headers={"Authorization": "Bearer " + own})
        except (OSError, httpx.HTTPError) as e:
            raise SecretBlip("kube API unreachable") from e
        if r.status_code in (403, 404):
            raise SecretMissing(f"kube API {r.status_code}")
        if r.status_code != 200:
            raise SecretBlip(f"kube API {r.status_code}")
        return r.json()


@dataclass
class _Entry:
    expires: float
    outcome: str  # served | absent | transient
    value: str | None
    reason: str


@dataclass
class _Answer:
    status: int
    outcome: str
    tail: str  # what follows the status in the log line; `<by>` stands for the reviewed username
    username: str | None = None
    value: str | None = None  # the token, on a 200


def _plain(status: int) -> Response:
    headers = {"Retry-After": "2"} if status == 503 else {}
    return PlainTextResponse(_BODIES[status], status_code=status, headers=headers)


def _printable(text: str) -> str:
    return re.sub(r"[^\x21-\x7e]", "?", text)


class GitBroker:
    def __init__(self, reviewer: TokenReviewer, reader: SecretReader, clock: Callable[[], float] = time.monotonic):
        self.reviewer, self.reader, self.clock = reviewer, reader, clock
        self._cache: dict[str, _Entry] = {}
        self.counts: dict[tuple[str, str], int] = {(r, o): 0 for r in ROUTES for o in OUTCOMES}

    # -- the two routes -----------------------------------------------------------------------------------
    async def git_token(self, request: Request) -> Response:
        return await self._serve(request, "git-token")

    async def loop_git_token(self, request: Request) -> Response:
        return await self._serve(request, "loop-git-token")

    async def _serve(self, request: Request, route: str) -> Response:
        ns = request.query_params.get("ns", "")
        role_sent = request.query_params.get("role", "") or "coordinator"
        role = role_sent if role_sent in ROLE_SECRETS else "unknown"
        shown = "none" if not ns else (ns if DNS_LABEL.fullmatch(ns) else "invalid")
        head = f"GET /{route} ns={shown}" + (f" role={role}" if route == "loop-git-token" else "")
        answer = await self._decide(request, route, ns, role_sent)
        by = _printable(answer.username) if answer.username else "nobody"
        tail = answer.tail.replace("<by>", by)
        self.counts[(route, answer.outcome)] += 1
        log.info("%s → %d %s", head, answer.status, tail)
        if answer.status == 200:
            return PlainTextResponse(answer.value or "", status_code=200)
        return _plain(answer.status)

    async def _decide(self, request: Request, route: str, ns: str, role: str) -> _Answer:
        auth = request.headers.get("authorization", "")
        scheme, _, presented = auth.partition(" ")
        presented = presented.strip()
        if not ns or scheme.lower() != "bearer" or not presented:
            return _Answer(403, "refused", "refused by <by>")
        try:
            review = await self.reviewer.review(presented, [])
        except ReviewTransient:
            return _Answer(503, "review-transient", "review-transient")
        username = review.username if review.authenticated and review.username else None
        prefix = f"system:serviceaccount:{ns}:"
        allowed = username is not None and (username == prefix + LOOP_SA if route == "loop-git-token" else username.startswith(prefix))
        if not allowed:
            return _Answer(403, "refused", "refused by <by>", username)
        if route == "git-token":
            name, key = f"agent-git-{ns}", "token"
            labels = {"homelab.teststuff.net/agent-git-token": "true", "platform.teststuff.net/worker-ns": ns}
        else:
            if not ns.endswith("-agents") or len(ns) == len("-agents") or role not in ROLE_SECRETS:
                return _Answer(404, "absent", "absent (no such loop token)", username)
            name, key = ROLE_SECRETS[role].format(stack=ns[: -len("-agents")]), "GH_TOKEN"
            labels = {"homelab.teststuff.net/loop-git-token": "true", "platform.teststuff.net/loop-ns": ns}
        entry = await self._secret(name, key, labels)
        if entry.outcome == "served":
            return _Answer(200, "served", f"served ({name}) by <by>", username, entry.value)
        if entry.outcome == "absent":
            return _Answer(404, "absent", f"absent ({name}: {entry.reason})", username)
        return _Answer(503, "transient", f"transient ({name}: {entry.reason})", username)

    # -- the Secret read and its cache --------------------------------------------------------------------
    async def _secret(self, name: str, key: str, labels: dict[str, str]) -> _Entry:
        now = self.clock()
        hit = self._cache.get(name)
        if hit and hit.expires > now:
            return hit
        entry = await self._read(name, key, labels, now)
        self._cache[name] = entry
        return entry

    async def _read(self, name: str, key: str, labels: dict[str, str], now: float) -> _Entry:
        miss = now + MISS_TTL_S
        try:
            secret = await self.reader.read(name)
        except SecretMissing as e:
            return _Entry(miss, "absent", None, str(e))
        except SecretBlip as e:
            return _Entry(miss, "transient", None, str(e))
        have = (secret.get("metadata") or {}).get("labels") or {}
        if any(have.get(k) != v for k, v in labels.items()):
            return _Entry(miss, "absent", None, "labels refuse it")
        try:
            value = base64.b64decode((secret.get("data") or {}).get(key) or "", validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            value = ""
        if not value:
            return _Entry(miss, "absent", None, f"no key {key}")
        return _Entry(now + TOKEN_TTL_S, "served", value, "")

    # -- probes and the counter ---------------------------------------------------------------------------
    async def probe(self, request: Request) -> Response:
        return JSONResponse({"ok": True})  # reads nothing: readiness never waits for the kube API

    async def metrics(self, request: Request) -> Response:
        lines = ["# HELP git_broker_requests_total Git-token requests answered, by route and outcome.",
                 "# TYPE git_broker_requests_total counter"]
        lines += [f'git_broker_requests_total{{route="{r}",outcome="{o}"}} {n}' for (r, o), n in self.counts.items()]
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


def create_broker_app(reviewer: TokenReviewer | None = None, reader: SecretReader | None = None,
                      clock: Callable[[], float] = time.monotonic) -> Starlette:
    broker = GitBroker(reviewer or KubeTokenReviews(), reader or KubeSecretReader(), clock)
    app = Starlette(routes=[
        Route("/healthz", broker.probe, methods=["GET"]),
        Route("/livez", broker.probe, methods=["GET"]),
        Route("/metrics", broker.metrics, methods=["GET"]),
        Route("/git-token", broker.git_token, methods=["GET"]),
        Route("/loop-git-token", broker.loop_git_token, methods=["GET"]),
    ])
    app.state.broker = broker
    return app
