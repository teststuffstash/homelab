"""The control plane: POST/GET/DELETE /sessions (GW-SESSIONS-ADMIT, -ENV, -TOKEN, -RELEASE), the
judge's list GET /sessions?task= (GW-SESSIONS-AUTH) and
the pod's env pull, POST /sessions/{id}/env (GW-SESSIONS-PULL — the identity half lives in pull.py).
Every POST/GET/DELETE is caller-checked first (GW-SESSIONS-AUTH, control.py); the pull is not — its
caller is the bound pod, checked against the bind.

`POST /sessions` is the launcher's one question: may this unit run now, with which harness, and
what goes in the pod's env. `decision: defer` is a normal 200 answer (typed reason + retry_after_s),
never an HTTP error; the HTTP errors are 400 (malformed body, harness×rail mismatch) and 503
(the kube API away while resolving a credential). Shapes: specs/endpoints/sessions.schema.json.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import secrets
import time
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from .capacity import Capacity
from .config import (
    HARNESS_DIALECT,
    HARNESSES,
    PREFERENCES,
    RAIL_DIALECTS,
    RAILS,
    SECOND_HARNESS,
    TIERS,
    Policy,
    RolePolicy,
    StackPolicy,
    harness_for_cell,
    wire_model,
)
from .control import ControlPlaneAuth, authorize_outcome, visible_to
from .credentials import CredentialResolver, CredentialTransient, CredentialUnresolved
from .headroom import Headroom, Verdict
from .liveness import PodSource, PodState
from .metrics import Metrics
from .outcomes import OutcomeRefused, Outcomes, parse_outcome, public_outcome
from .providers import Endpoint, EndpointSnapshot, eligible, order
from .pull import (
    POD_NAME_EXTRA,
    POD_UID_EXTRA,
    PULL_AUDIENCE,
    ReviewTransient,
    StaticTokenReviews,
    TokenReviewer,
    identity_mismatch,
)
from .ridecache import FLUSH_S, RideCache
from .store import UNMINTED_PREFIX, Session, Store, iso
from .tiers import clean_rate, cost_per_clean_ride, same_model
from .versions import active_holds, dispatch_version

log = logging.getLogger("gateway.sessions")

TOKEN_PREFIX = "gws_"
# GW-STORE-OUTAGE: a 503 store-unavailable's retry-after (data plane and control plane) — the flush loop's interval,
# the soonest this pod reads the store again
# GW-SESSIONS-RETRY ⚖: the launchers' own freshness bound for a bound session that has not pulled yet (#4593).
HELD_UNPULLED_S = 300.0
STORE_RETRY_AFTER = str(int(FLUSH_S))
TOKEN_CHARS = 32  # url-safe chars after the prefix
# GW-SESSIONS-ADMIT §A task key's shape ⚖: bytes of UTF-8, under the 2704 bytes a Postgres btree index row holds
# (`sessions_task`, `strikes_task` — the latter beside the stack's name).
TASK_MAX_BYTES = 2048


def new_token() -> str:
    tok = secrets.token_urlsafe(TOKEN_CHARS)[:TOKEN_CHARS]
    return TOKEN_PREFIX + tok


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    """The schemas' error envelope: {error: {code, message}} — one line, never a credential value."""
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


class BadRequest(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# Kubernetes object-name shapes: a namespace is a DNS-1123 label, a ServiceAccount and a Pod name
# a DNS-1123 subdomain (the bind is compared verbatim with a TokenReview's username / pod extra).
# Read with fullmatch: `$` alone also matches before a trailing newline.
_DNS_LABEL = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
_DNS_SUBDOMAIN = re.compile(r"^(?=.{1,253}$)[a-z0-9]([-a-z0-9.]*[a-z0-9])?$")


@dataclass(frozen=True)
class Bind:
    """GW-SESSIONS-PULL: the pod identity a bound session's env may be pulled by."""

    namespace: str
    serviceaccount: str
    pod: str | None


def parse_bind(raw: object) -> Bind:
    if not isinstance(raw, dict):
        raise BadRequest("malformed-body", "bind must be an object {namespace, serviceaccount, pod?}")
    extra = set(raw) - {"namespace", "serviceaccount", "pod"}
    if extra:
        raise BadRequest("malformed-body", f"bind carries unknown keys: {', '.join(sorted(extra))}")
    ns, sa, pod = raw.get("namespace"), raw.get("serviceaccount"), raw.get("pod")
    if not isinstance(ns, str) or not _DNS_LABEL.fullmatch(ns):
        raise BadRequest("malformed-body", "bind.namespace is required (a DNS-1123 label)")
    if not isinstance(sa, str) or not _DNS_SUBDOMAIN.fullmatch(sa):
        raise BadRequest("malformed-body", "bind.serviceaccount is required (a DNS-1123 subdomain)")
    if pod is not None and (not isinstance(pod, str) or not _DNS_SUBDOMAIN.fullmatch(pod)):
        raise BadRequest("malformed-body", "bind.pod, when present, is a DNS-1123 subdomain")
    return Bind(ns, sa, pod)


@dataclass(frozen=True)
class Admission:
    stack: StackPolicy
    role: RolePolicy
    task: str
    round: int
    tier: str
    harness: str
    rail_override: str | None
    bind: Bind | None = None
    harness_explicit: bool = False  # GW-SESSIONS-ADMIT §The harness follows the cell: the body named it
    passed_over: str = ""  # GW-SESSIONS-ADMIT §A passed-over rail is named: appended to every defer of this walk
    struck_harnesses: frozenset[str] = frozenset()  # the task's harness-scoped strikes, read at the walk's start
    canary: tuple[str, str] | None = None  # GW-CATALOG-OR: (model, provider) — a canary session on that cell
    caller: str | None = None  # GW-SESSIONS-AUTH: the reviewed caller identity, stored on the row
    caller_pod: str | None = None  # GW-SESSIONS-LIVENESS: the caller's pod (a pod-bound caller token)
    caller_pod_uid: str | None = None
    attempt: int = 1  # GW-SESSIONS-RETRY: the consumer's automatic re-admission counter at this round
    prefer: str = "cheapest"  # GW-SESSIONS-ADMIT §The preferred end of the list: `strongest` walks each list strongest first, by the derivation's score


def check_task(task: str) -> None:
    """GW-SESSIONS-ADMIT §A task key's shape: one line of at most TASK_MAX_BYTES bytes of UTF-8, else 400 `malformed-body`."""
    try:
        size = len(task.encode())
    except UnicodeEncodeError:  # a lone surrogate (JSON's \ud800): no UTF-8, so no store can hold it
        raise BadRequest("malformed-body", "task is not encodable as UTF-8 (a lone surrogate)") from None
    if size > TASK_MAX_BYTES:
        raise BadRequest("malformed-body", f"task is at most {TASK_MAX_BYTES} bytes of UTF-8, not {size}")
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in task):  # NUL, newline, DEL, NEL, U+2028 …
        raise BadRequest("malformed-body", "task holds a control character or a line separator")


def parse_admission(policy: Policy, body: object) -> Admission:
    """Validate the body against `post.input`; every shape miss is 400 `malformed-body` (the
    message says which). The harness × rail dialect question is NOT decided here — a Go cell's
    dialect is a catalog fact — so an explicit `harness` × `rail` pair no cell of which speaks it
    is 400 `harness-rail-mismatch` from the walk (SessionService.admit)."""
    if not isinstance(body, dict):
        raise BadRequest("malformed-body", "body must be a JSON object")
    for key in ("stack", "role", "task"):
        v = body.get(key)
        if not isinstance(v, str) or not v:
            raise BadRequest("malformed-body", f"{key} is required (non-empty string)")
    check_task(body["task"])
    role_name = body["role"]
    if role_name not in policy.roles:
        raise BadRequest("malformed-body", f"role {role_name!r} is not in the role enum / policy")
    role = policy.roles[role_name]
    rnd = body.get("round", 0)
    if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 0:
        raise BadRequest("malformed-body", "round must be a non-negative integer")
    attempt = body.get("attempt", 1)
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
        raise BadRequest("malformed-body", "attempt must be a positive integer (default 1)")
    tier = body.get("tier", role.tier)
    if tier not in TIERS:
        raise BadRequest("malformed-body", f"tier {tier!r} is not one of {', '.join(TIERS)}")
    prefer = body.get("prefer", PREFERENCES[0])
    if not isinstance(prefer, str) or prefer not in PREFERENCES:
        raise BadRequest("malformed-body", f"prefer {prefer!r} is not one of {', '.join(PREFERENCES)}")
    harness = body.get("harness", role.harness)
    harness_explicit = "harness" in body  # absent: the harness follows the cell the walk picks (§The harness follows the cell)
    if harness not in HARNESSES:
        raise BadRequest("malformed-body", f"harness {harness!r} is not one of {', '.join(HARNESSES)}")
    rail = body.get("rail")
    if rail is not None and rail not in RAILS:
        raise BadRequest("malformed-body", f"rail {rail!r} is not one of {', '.join(RAILS)}")
    # stack-unknown is a DEFER (typed), not a 400 — the body is well-formed, the policy just does
    # not know the stack. Carry the name through for the defer answer.
    bind = parse_bind(body["bind"]) if "bind" in body else None
    canary = None
    if "canary" in body:  # GW-CATALOG-OR §The entry canary: the catalog's own gate, the policy's canary role
        c = body["canary"]
        if (not isinstance(c, dict) or set(c) != {"model", "provider"} or not isinstance(c.get("model"), str)
                or not c["model"] or not isinstance(c.get("provider"), str) or not c["provider"]):
            raise BadRequest("malformed-body", "canary must be an object {model, provider} of non-empty strings")
        if c["provider"] == "codex":  # GW-CATALOG-CODEX-CANARY: `provider: codex` names the codex rail (the cell is the id alone);
            # the declaration is its own file, so the role, the harness and the rest are checked at the admission (SessionService)
            if rail not in (None, "codex"):
                raise BadRequest("malformed-body", "canary: the rail is codex")
            if "prefer" in body:  # ⚖ a canary names its own cell: there is no list to walk from either end
                raise BadRequest("malformed-body", "canary: a canary names its own cell — prefer does not apply")
            stack = policy.stacks.get(body["stack"]) or StackPolicy(body["stack"], "", None, None)
            return Admission(stack, role, body["task"], rnd, tier, harness, "codex", bind, canary=(c["model"], "codex"),
                             attempt=attempt, harness_explicit=harness_explicit, prefer=prefer)
        can = policy.rails["openrouter"].canary if "openrouter" in policy.rails else None
        if can is None:
            raise BadRequest("malformed-body", "canary: the openrouter rail declares no canary policy")
        if role_name != can.role:
            raise BadRequest("malformed-body", f"canary: the canary role is {can.role}, not {role_name}")
        if "harness" not in body:
            harness = can.harness
        if HARNESS_DIALECT[harness] not in RAIL_DIALECTS["openrouter"]:
            raise BadRequest("harness-rail-mismatch", f"canary: harness {harness} does not speak a dialect the openrouter rail serves")
        if rail not in (None, "openrouter"):
            raise BadRequest("malformed-body", "canary: the rail is openrouter")
        if "prefer" in body:  # ⚖ a canary names its own cell: there is no list to walk from either end
            raise BadRequest("malformed-body", "canary: a canary names its own cell — prefer does not apply")
        rail = "openrouter"
        canary = (c["model"], c["provider"])
    stack = policy.stacks.get(body["stack"]) or StackPolicy(body["stack"], "", None, None)
    return Admission(stack, role, body["task"], rnd, tier, harness, rail, bind, canary=canary, attempt=attempt,
                     harness_explicit=harness_explicit, prefer=prefer)


def assemble_env(self_url: str, harness: str, token: str, wire: str, effort: str | None = None) -> dict[str, str]:
    """The pod's complete LLM env for `harness`, pointing at THIS gateway (GW-SESSIONS-ENV).

    `claude` gets exactly ANTHROPIC_BASE_URL / ANTHROPIC_AUTH_TOKEN / ANTHROPIC_MODEL (the names
    agents/agent-session.sh renders today), then CLAUDE_CODE_EFFORT_LEVEL when the session has an
    `effort` level; no other harness reads it. The openai-dialect harnesses get what their PINNED CLI
    was observed to read (agent-base 2026.10.15, in-cluster probe 2026-10-17 — the specs rows):
    goose 1.49.0 reads OPENAI_BASE_URL / OPENAI_API_KEY / GOOSE_MODEL only once GOOSE_PROVIDER
    names the openai provider; opencode 1.18.35 ignores OPENCODE_MODEL and its built-in openai
    provider speaks /responses, so it gets ONE var — OPENCODE_CONFIG_CONTENT, an
    openai-compatible provider block carrying the base url, the token and the model.
    """
    if harness == "claude":
        claude = {
            "ANTHROPIC_BASE_URL": f"{self_url}/anthropic",
            "ANTHROPIC_AUTH_TOKEN": token,
            "ANTHROPIC_MODEL": wire,
        }
        if effort is not None:
            claude["CLAUDE_CODE_EFFORT_LEVEL"] = effort
        return claude
    if harness == "opencode":
        return {"OPENCODE_CONFIG_CONTENT": json.dumps(opencode_config(f"{self_url}/openai/v1", token, wire), separators=(",", ":"))}
    env = {"OPENAI_BASE_URL": f"{self_url}/openai/v1", "OPENAI_API_KEY": token}
    if harness == "codex":
        # The CLI reads neither the base URL nor the model from env (observed 0.161.0, compat.py):
        # its `[model_providers.<id>]` block does — base_url, wire_api = "responses",
        # env_key = "OPENAI_API_KEY" — rendered by the harness wrapper FROM these values (⚖).
        env["CODEX_MODEL"] = wire
    elif harness == "goose":
        env["GOOSE_PROVIDER"] = "openai"
        env["GOOSE_MODEL"] = wire
    return env


OPENCODE_PROVIDER_ID = "gateway"


def opencode_config(base_url: str, token: str, wire: str) -> dict:
    """The opencode session config (GW-SESSIONS-ENV): one openai-compatible provider pointing at
    this gateway, the session token as its key, the wire id as BOTH the main and the small
    (title) model — every request is resolved to the session's model anyway (GW-MODEL-RESOLVE)."""
    model = f"{OPENCODE_PROVIDER_ID}/{wire}"
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": model,
        "small_model": model,
        "provider": {
            OPENCODE_PROVIDER_ID: {
                "npm": "@ai-sdk/openai-compatible",
                "options": {"baseURL": base_url, "apiKey": token},
                "models": {wire: {}},
            }
        },
    }


class SessionService:
    def __init__(
        self, policy: Policy, store: Store, resolver: CredentialResolver, metrics: Metrics, self_url: str, clock=time.time,
        capacity: Capacity | None = None, reviewer: TokenReviewer | None = None,
    ):
        self.policy = policy
        self.store = store
        self.capacity = capacity or Capacity(policy, store, clock=clock)
        self.resolver = resolver
        self.metrics = metrics
        self.self_url = self_url
        self.clock = clock
        self.reviewer: TokenReviewer = reviewer or StaticTokenReviews()  # app.py hands the kube one in
        self.pods: PodSource | None = None  # GW-SESSIONS-LIVENESS: app.py hands the kube one in
        self.auth = ControlPlaneAuth(policy, self, metrics)  # reviews through self.reviewer (one TokenReview path)
        self.codex = None  # a codex.CodexRail when the policy declares the rail (GW-CODEX-HEADROOM)
        self.go_headroom: Headroom | None = None  # the Go rail's account headroom when its policy declares one (app.py hands it in)
        self.outcomes = Outcomes(store, metrics, policy.outcome_window_s, clock)  # GW-SESSIONS-OUTCOME
        # GW-STORE-OUTAGE: the session cache, the request buffer and the outage flag (per pod)
        self.ride = RideCache(store, clock, on_drop=metrics.store_buffer_dropped)
        self.providers: EndpointSnapshot | None = None  # GW-RAIL-OPENROUTER: the endpoint snapshot (app.py hands it in)
        self.codex_catalog = None  # a codex_catalog.CodexCatalog: the codex ids' entry states + the canary gate (app.py hands it in)
        self.orcatalog = None  # an orcatalog.OpenRouterCatalog: the cells' entry states + the canary gate (app.py hands it in)
        self.tier_derivation = None  # a tierview.TierDerivation: the lists the walk reads (GW-SESSIONS-ADMIT; app.py hands it in)

    @staticmethod
    def _axis(adm) -> str | None:
        """The score axis the role's admissions walk (GW-SESSIONS-ADMIT §A role's score axis); None = the block's."""
        return getattr(adm.role, "score", None)

    def tier_models(self, rail: str, tier: str, axis: str | None = None) -> tuple[str, ...] | None:
        """The ordered list the walk reads for (rail, tier) — the DERIVED one (GW-SESSIONS-ADMIT §Where a tier's
        list comes from), never the policy's. None = the rail has no derivation (held `tiers-underived`); an
        empty tuple = derived, but this tier has no list there (the rail is passed over for the tier)."""
        td = self.tier_derivation
        return td.walk(rail, tier, axis) if td is not None else None

    def strongest_first(self, rail: str, tier: str, models: tuple[str, ...], axis: str | None = None) -> tuple[str, ...]:
        """GW-SESSIONS-ADMIT §The preferred end of the list: the list walked strongest first — by the score the
        derivation's evidence gives each id (highest first). ⚖ Equal scores keep the list's order from its end; an id
        with no score is walked after every scored one, also from the list's end (so a list with no score is simply
        walked from its end)."""
        sc = self.tier_derivation.scores(rail, tier, axis) if self.tier_derivation is not None else {}
        out = list(reversed(models))
        out.sort(key=lambda m: (sc.get(m) is None, -(sc.get(m) or 0.0)))  # stable
        return tuple(out)

    def eligible_cells(self, model: str, now: float) -> set[str] | None:
        """The providers the catalog admitted on `model` (GW-CATALOG-OR: a clean canary) — None when no
        catalog leg runs (every snapshot provider counts as admitted: the seeded worlds)."""
        if self.orcatalog is None:
            return None
        return self.orcatalog.eligible_slugs(model, now)

    def provider_plan(self, rail: str, model: str, harness: str, stack: str, task: str, now: float
                      ) -> tuple[str, list[Endpoint] | float | str]:
        """The provider order for one request / one admission on (rail, model) — GW-RAIL-OPENROUTER
        §Selection. Returns (verdict, detail): `unpinned` (no snapshot for the model, or the rail
        declares no `providers` policy — the request rides as today), `pinned` (the ordered
        eligible providers not struck for this task nor cooled), `ineligible` (a snapshot, but no
        endpoint clears the floors — the model is not ridden), `exhausted` (every eligible provider
        is struck for this task), `cooled` (every remaining one is cooled: the earliest expiry)."""
        pol = self.policy.rails[rail].providers
        eps = self.providers.endpoints(wire_model(rail, model)) if self.providers is not None else None
        if pol is None or eps is None:
            return "unpinned", "no endpoint snapshot for the model" if pol is not None else "no providers policy"
        kept, dropped = eligible(eps, pol, harness)
        if not kept:
            return "ineligible", "; ".join(f"{s}: {why}" for s, why in sorted(dropped.items())) or "no endpoints"
        admitted = self.eligible_cells(model, now)
        if admitted is not None:  # ⚖ GW-CATALOG-OR: only a canaried cell is pinned; none yet = the request rides unpinned
            kept = [e for e in kept if e.slug in admitted]
            if not kept:
                return "unpinned", "no provider of the model has passed the entry canary yet"
        struck = {st["provider"] for st in self.store.strikes_for(stack, task)
                  if st["scope"] == "cell" and st["rail"] == rail and st["model"] == model and st["provider"]}
        cooled = self.capacity.cooled_providers(rail, model, now)
        ranked = order(kept, self.store.cell_outcomes(rail, model), pol, exclude=struck, cooled=set(cooled))
        if ranked:
            return "pinned", ranked
        if all(e.slug in struck for e in kept):
            return "exhausted", ", ".join(sorted(struck))
        return "cooled", min(until for s, until in cooled.items() if s not in struck)

    async def review(self, token: str, audiences: list[str]):
        """The TokenReviewer seam ControlPlaneAuth calls — delegated, so swapping `self.reviewer`
        (tests: the kube reviewer on a mock API) swaps it for the pull and the control plane alike."""
        return await self.reviewer.review(token, audiences)

    def _cell_dialects(self, rail: str, model: str) -> tuple[str, ...]:
        """The dialects the (rail, model) CELL serves: its rail's, except a Go cell's, which is its
        MODEL's — the config snapshot's `dialect` (GW-CATALOG-GO §The model's dialect). No snapshot
        or no row: the rail's own dialects (never a guess — the `not-in-catalog` gate still holds
        an unlisted Go cell)."""
        if rail == "opencode":
            cat = self.capacity.catalog
            d = cat.dialect_for(wire_model(rail, model)) if cat is not None else None
            if d is not None:
                return (d,)
        return RAIL_DIALECTS[rail]

    def _cell_speaks(self, rail: str, model: str, harness: str) -> bool:
        return HARNESS_DIALECT[harness] in self._cell_dialects(rail, model)

    async def admit(self, adm: Admission) -> JSONResponse:
        """The rail pick: first allowed rail that (a) names a cell its tier list gives the picked
        harness — an explicit `harness` filters CELLS (a cell it cannot speak is skipped; an
        explicit `harness` × `rail` pair no cell of which speaks it is 400
        `harness-rail-mismatch`), (b) has a free slot, (c) is not capacity-blocked (window
        utilization / 429 latch / window draw / the tier model's cell cooled by a 429 —
        capacity.py), (d) has a resolvable credential for the stack that no upstream has rejected
        (credential-rejected). A TRANSIENT credential fault stops the walk with 503 — the kube API
        being away is not a verdict. A walk that finds no rail defers with the reason and
        `retry_after_s` of the blocked rail that frees FIRST (a full rail frees after the policy's
        `defer_retry_s`)."""
        if adm.rail_override and adm.harness_explicit and adm.rail_override in self.policy.rails:
            # GW-SESSIONS-ADMIT: the mismatch is per CELL — the rail may serve the harness's
            # dialect overall (the Go rail serves both) while this tier's cells speak another.
            # A rail the policy does not declare skips this check and falls to the role's list
            # below (role-rail-denied): it holds no cell to speak anything.
            cells = self.tier_models(adm.rail_override, adm.tier, self._axis(adm)) or ()
            if cells and not any(self._cell_speaks(adm.rail_override, m, adm.harness) for m in cells):
                return error(400, "harness-rail-mismatch",
                             f"harness {adm.harness} speaks {HARNESS_DIALECT[adm.harness]}; no cell of "
                             f"rail {adm.rail_override} tier {adm.tier} speaks it")
        if adm.stack.name not in self.policy.stacks:
            return self._defer(adm, "stack-unknown", f"stack {adm.stack.name!r} is not in policy")
        if adm.canary is not None:
            return await self._admit_canary(adm)
        adm = replace(adm, passed_over=self._passed_over(adm))
        try:
            return await self._walk(adm)
        except self.store.unavailable as e:  # the walk raised: its defer names the passed-over rails too
            self.ride.lost(e, "an admission")
            return self._defer(adm, "store-unavailable", "the store does not answer")

    async def _walk(self, adm: Admission) -> JSONResponse:
        """The walk of `admit`, after the passed-over rails are read."""
        # The strikes come first: a struck harness decides which harness a cell is named (`_for_cell`).
        struck_models, struck_cells, struck_harnesses = self._struck(adm)
        adm = replace(adm, struck_harnesses=frozenset(struck_harnesses))
        if struck_harnesses:
            adm = replace(adm, passed_over=self._passed_over(adm))
        if adm.rail_override:
            log.info("session: explicit rail override %s for %s/%r (operator)", adm.rail_override, adm.stack.name, adm.task)
            if adm.rail_override not in adm.role.rails:
                return self._defer(adm, "role-rail-denied", f"role {adm.role.name} may not ride rail {adm.rail_override}")
            candidates = [adm.rail_override]
        elif adm.harness_explicit:
            # GW-SESSIONS-ADMIT: an explicit harness filters CELLS, not rails — a rail walks when
            # its tier list holds a cell the harness speaks (a Go cell's dialect is its model's,
            # GW-CATALOG-GO); a rail none of whose cells speak it is passed over, never silently
            # ridden onto a cell that cannot.
            # (a rail with no derivation stays a candidate: the walk holds it `tiers-underived`.)
            candidates = [r for r in adm.role.rails
                          if self.tier_models(r, adm.tier, self._axis(adm)) is None
                          or any(self._cell_speaks(r, m, adm.harness) for m in self.tier_models(r, adm.tier, self._axis(adm)))]
            if not candidates:
                return self._defer(adm, "role-rail-denied", f"no rail allowed for role {adm.role.name} serves harness {adm.harness}")
        else:
            # ⚖ §The harness follows the cell (operator rulings 2026-10-23 + 2026-10-24): no
            # harness named = every allowed rail is walked, and the dispatch's harness is the
            # picked CELL's (`_for_cell`).
            candidates = list(adm.role.rails)
        # GW-SESSIONS-ADMIT §A role's harnesses: a rail none of whose tier cells the role's list admits is
        # passed over BEFORE any rail-level check, so it is never the blocked rail a defer names.
        # (a rail with no derivation stays a candidate: the walk holds it `tiers-underived`.)
        if not adm.harness_explicit and adm.role.harnesses is not None:
            candidates = [r for r in candidates
                          if (cells := self.tier_models(r, adm.tier, self._axis(adm))) is None
                          or any(self._role_runs(adm, r, m) for m in cells)]
            if not candidates:
                return self._defer(adm, "role-rail-denied",
                                   f"no rail of role {adm.role.name} has a tier {adm.tier} cell on harness {', '.join(adm.role.harnesses)}")
        # ⚖ The same (stack, task, round, attempt) from the same caller, for the same pod (or both
        # unbound), while the earlier session is still active = a re-admission. The earlier session's
        # pod decides (operator ruling, homelab#4622): a bound session's pulled pod that runs — or that
        # the API cannot answer for — HOLDS the key (409 `held`, nothing released); a bound session not
        # yet pulled holds it under HELD_UNPULLED_S; a gone pod, a leaked unpulled slot, and an unbound
        # earlier session are SUPERSEDED (released, its token refused) and this one admitted.
        now = self.clock()
        supersede: list[str] = []
        for dup in self.store.active_duplicates(adm.stack.name, adm.task, adm.round, adm.attempt, adm.caller,
                                                adm.bind.pod if adm.bind else None, now):
            row = self.store.get_session(dup)
            if row is None:
                continue
            if adm.bind is not None and row.bound:
                if row.live_pod is None:
                    if now - row.created_at < HELD_UNPULLED_S:
                        return self._held(adm, row, f"not yet pulled and under {HELD_UNPULLED_S:g} s old")
                else:
                    st = PodState("unknown") if self.pods is None else await self.pods.pod(row.live_namespace or "", row.live_pod)
                    gone = st.state in ("gone", "terminal") or (
                        st.state == "running" and st.uid is not None and row.live_pod_uid is not None and st.uid != row.live_pod_uid)
                    if not gone:
                        return self._held(adm, row, f"its pod {row.live_namespace}/{row.live_pod} is {st.state}")
            supersede.append(dup)
        for dup in supersede:
            self._released(self.store.release(dup, self.clock(), reason="superseded"))
            log.warning("session: superseded id=%s — the same caller re-admitted %s/%r round %d attempt %d",
                        dup, adm.stack.name, adm.task, adm.round, adm.attempt)
        capacity_blocked: list[tuple[str, str, float, str]] = []  # (rail, reason, free_at, detail)
        cred_blocked: list[str] = []
        cred_rejected: list[str] = []
        exhausted: list[str] = []  # "rail model" cells this task's strikes excluded
        now = self.clock()
        # GW-MODEL-TIERS §The rail choice: when the tier names ONE model on two allowed rails, the rail
        # whose twin cell costs less per clean ride walks first, with that twin at its list's head; the
        # role's order stands for everything else (the other rail is still walked when the first yields nothing).
        # ⚖ GW-SESSIONS-ADMIT §The preferred end of the list: `prefer: strongest` walks every rail's tier
        # list strongest first, by score (the lists are ordered cheapest first) and makes NO rail choice — the choice
        # is the cheaper twin first, which is the other preference; the role's rail order stands.
        strongest = adm.prefer == "strongest"
        if strongest:
            log.info("session: prefer strongest for %s/%r — each rail's tier %s list is walked strongest first by score, no rail choice",
                     adm.stack.name, adm.task, adm.tier)
        choice = None if strongest else self.rail_choice(
            adm, [r for r in candidates
                  if any(self._role_runs(adm, r, m) and self._for_cell(adm, r, m).harness not in struck_harnesses
                         for m in (self.tier_models(r, adm.tier, self._axis(adm)) or ()))],
            struck_models, struck_cells, now)
        promoted: dict[str, str] = {}
        answer_choice: dict | None = None
        if choice is not None:
            candidates = [choice["rail"]] + [r for r in candidates if r != choice["rail"]]
            promoted[choice["rail"]] = choice["models"][choice["rail"]]
            answer_choice = {"rail": choice["rail"], "over": choice["over"], "reason": choice["reason"]}
            self.metrics.rail_choice(choice["label"], choice["rail"], choice["reason"])
            log.info("session: rail choice %s over %s for %s (%s) — %s", choice["rail"], choice["over"], choice["label"],
                     choice["reason"], choice["detail"])
        for rail in candidates:
            rp = self.policy.rails[rail]
            models = self.tier_models(rail, adm.tier, self._axis(adm))
            if models is None:
                # ⚖ GW-SESSIONS-ADMIT: no derivation for the rail = held, the walk moves to the next rail
                log.info("session: rail %s has no tier derivation — held for %ds", rail, self.policy.defer_retry_s)
                capacity_blocked.append((rail, "tiers-underived", now + self.policy.defer_retry_s,
                                         f"{rail} has no tier derivation yet"))
                continue
            if not models:
                log.info("session: rail %s has no model for tier %s — skipped", rail, adm.tier)
                continue
            if strongest:
                models = self.strongest_first(rail, adm.tier, models, self._axis(adm))
            if rail in promoted:
                models = [promoted[rail]] + [m for m in models if m != promoted[rail]]
            if first := self.policy.stopgap_first_model.get(adm.caller or ""):
                # ⚖ GW-SESSIONS-ADMIT §A caller's stopgap first model: it reorders, never adds — a list that does not hold
                # the id is walked as before; the preference orders the rest. Kept until the operator changes the order on homelab#2977.
                if first in models:
                    models = [first] + [m for m in models if m != first]
            if self.store.active_count(rail, now) >= rp.max_sessions:
                capacity_blocked.append((rail, "rail-capacity", now + self.policy.defer_retry_s, f"{rail} at max_sessions"))
                continue
            if rail == "opencode" and self.go_headroom is not None:
                # GW-SESSIONS-CAPACITY §Go account headroom: ONE account allowance under every Go model, so
                # its verdict holds the whole rail before any model is walked (the codex twin is per candidate below).
                verdict = self.go_headroom.verdict()
                if verdict != Verdict.ADMIT:
                    retry_s = self.go_headroom.retry_after(self.policy.defer_retry_s)
                    log.info("session: rail %s account headroom %s — skipped for %ds", rail, verdict.value, retry_s)
                    capacity_blocked.append((rail, verdict.value, now + retry_s, f"opencode account headroom {verdict.value}"))
                    continue
            block = self.capacity.blocked(rail, now)
            if block is not None:
                log.info("session: rail %s capacity-blocked (%s) until %s — skipped", rail, block.detail, iso(block.free_at))
                capacity_blocked.append((rail, block.reason, block.free_at, block.detail))
                continue
            # The tier's ordered list (reordered under `prefer: strongest`): the first model this task has not struck, whose cell is not
            # cooled, that an explicit harness (when the body named one) can speak, and that the
            # model's own capacity admits (the Go rail: listed in the Go catalog, its own windows
            # under threshold — GW-CATALOG-GO; one model's block never holds another).
            model = None
            held: list[tuple[float, str, str, str]] = []  # (free_at, reason, model, detail)
            for m in models:
                cell_harness = self._for_cell(adm, rail, m).harness
                if not self._role_runs(adm, rail, m):
                    # §A role's harnesses: no candidate, so neither exhausted nor held — asked before the strikes.
                    log.info("session: rail %s cell %s skipped — role %s runs no harness %s",
                             rail, m, adm.role.name, cell_harness)
                    continue
                if cell_harness in struck_harnesses:
                    # §Harness-scoped strikes (operator 2026-10-24), read at the CELL: the harness this
                    # cell would ride is struck for the task, so the cell is excluded — the strike still
                    # excludes no model (a cell another harness speaks stays a candidate), and a mixed
                    # Go rail keeps walking its other-dialect cells (§The harness follows the cell).
                    exhausted.append(f"{rail} {m} (harness {cell_harness})")
                    log.info("session: rail %s cell %s skipped — harness %s is struck for task %r",
                             rail, m, cell_harness, adm.task)
                    continue
                if adm.harness_explicit and not self._cell_speaks(rail, m, adm.harness):
                    # GW-SESSIONS-ADMIT: the explicit harness filters CELLS — this one speaks
                    # another dialect, so it is no candidate for THIS admission (not struck, not
                    # exhausted: the same cell rides under a harness that speaks it).
                    log.info("session: rail %s cell %s skipped for explicit harness %s — the cell speaks %s",
                             rail, m, adm.harness, "/".join(self._cell_dialects(rail, m)))
                    continue
                if m in struck_models or (rail, m, "") in struck_cells:
                    exhausted.append(f"{rail} {m}")
                    continue
                until = self.capacity.cooled(rail, m, now)
                if until is not None:
                    held.append((until, "cell-cooled", m, f"{rail} cell {m} cooled (429)"))
                    continue
                # The provider axis (GW-RAIL-OPENROUTER §Selection): with a snapshot, the model admits
                # only while an eligible provider is neither struck for this task nor cooled.
                verdict, detail = self.provider_plan(rail, m, self._for_cell(adm, rail, m).harness,
                                                     adm.stack.name, adm.task, now)
                if verdict == "unpinned" and any(r == rail and mm == m for r, mm, _p in struck_cells):
                    # ⚖ a provider-scoped strike with no snapshot to steer by: nothing can route around it
                    exhausted.append(f"{rail} {m}")
                    continue
                if verdict == "exhausted":
                    exhausted.append(f"{rail} {m}")
                    continue
                if verdict == "cooled":
                    held.append((detail, "cell-cooled", m, f"{rail} cell {m}: every eligible provider cooled (429)"))
                    continue
                if verdict == "ineligible":
                    held.append((now + self.policy.defer_retry_s, "no-eligible-provider", m,
                                 f"{rail} {m}: no endpoint clears the provider floors ({detail})"))
                    continue
                mb = self.capacity.model_block(rail, m, now)
                if mb is not None:
                    log.info("session: rail %s model %s blocked (%s) until %s", rail, m, mb.detail, iso(mb.free_at))
                    held.append((mb.free_at, mb.reason, m, mb.detail))
                    continue
                model = m
                break
            if model is None:
                if held:
                    until, reason, _m, detail = min(held)
                    capacity_blocked.append((rail, reason, until, detail))
                log.info("session: rail %s — no admissible model for tier %s (struck: %s; held: %s)", rail, adm.tier,
                         ", ".join(e for e in exhausted if e.startswith(rail + " ")) or "-",
                         ", ".join(f"{m} {r}" for _, r, m, _ in held) or "-")
                continue
            radm = self._for_cell(adm, rail, model)  # the picked CELL's harness (§The harness follows the cell)
            if rail == "codex":  # the codex rail's own gate (GW-CODEX-HEADROOM) — no Secret ref to resolve
                blocked = self.codex.admission(self.policy.defer_retry_s) if self.codex else ("credential-unresolved", 0)
                if blocked is None:
                    self.metrics.credential(rail, "resolved")
                    return self._dispatch(radm, rail, model, now, answer_choice)
                if blocked[0] == "credential-transient":
                    self.metrics.credential(rail, "transient")
                    return error(503, "credential-transient", "the codex credential store does not answer — retry",
                                 headers={"retry-after": str(self.policy.defer_retry_s)})
                if blocked[0] == "credential-unresolved":
                    self.metrics.credential(rail, "definitive")
                    cred_blocked.append(rail)
                else:  # a quota-* headroom verdict joins the "frees first" race like any capacity block
                    capacity_blocked.append((rail, blocked[0], now + blocked[1], f"codex headroom {blocked[0]}"))
                continue
            try:
                credential = await self.resolver.resolve(rail, adm.stack)
            except CredentialTransient as e:
                self.metrics.credential(rail, "transient")
                log.warning("session: credential-transient on rail %s for stack %s: %s", rail, adm.stack.name, e)
                return error(503, "credential-transient", f"kube API failed resolving the {rail} credential — retry",
                             headers={"retry-after": str(self.resolver.negative_cache_s)})
            except CredentialUnresolved:
                cred_blocked.append(rail)
                self.metrics.credential(rail, "definitive")
                continue
            self.metrics.credential(rail, "resolved")
            due = self.capacity.credential_rejected(rail, credential, now)
            if due is not None:
                log.info("session: rail %s skipped — its credential for stack %s was rejected upstream (re-verified at %s)",
                         rail, adm.stack.name, iso(due))
                cred_rejected.append((rail, due))
                continue
            return self._dispatch(radm, rail, model, now, answer_choice)
        if capacity_blocked:
            rail, reason, free_at, _ = min(capacity_blocked, key=lambda b: b[2])  # ties: walk order (min is stable)
            return self._defer(adm, reason, "every allowed rail is blocked: " + "; ".join(b[3] for b in capacity_blocked),
                               retry_after_s=max(1, math.ceil(free_at - now)))
        if cred_rejected:  # ⚖ a rejected credential outranks an unresolved one: it names the operator act
            first = min(d for _, d in cred_rejected)  # the earliest re-verification is when asking again helps
            return self._defer(adm, "credential-rejected",
                               f"the upstream rejected the credential of rail(s) {', '.join(r for r, _ in cred_rejected)} for stack {adm.stack.name}",
                               retry_after_s=max(1, math.ceil(first - now)))
        if cred_blocked:
            return self._defer(adm, "credential-unresolved",
                               f"no allowed rail has a resolvable credential for stack {adm.stack.name}: {', '.join(cred_blocked)}")
        if exhausted:  # every candidate cell is struck for this task: no wait helps — the caller escalates
            return self._defer(adm, "cells-exhausted", "this task's strikes exclude every cell: " + ", ".join(exhausted),
                               retry_after_s=None, escalate=True)
        return self._defer(adm, "role-rail-denied", f"no allowed rail of role {adm.role.name} names a model for tier {adm.tier}")

    def _for_cell(self, adm: Admission, rail: str, model: str) -> Admission:
        """The admission as the (rail, model) CELL would dispatch it: an explicit harness is the
        caller's and stands (the walk already skipped cells it cannot speak); otherwise the harness
        follows the cell (GW-SESSIONS-ADMIT §The harness follows the cell) — the role's harness
        when the cell speaks it, else the harness of the cell's own dialect; where that one is struck for the
        task and the role's list holds the dialect's second harness, the second (§Harness-scoped strikes)."""
        if adm.harness_explicit:
            return adm
        h = harness_for_cell(self._cell_dialects(rail, model), adm.harness)
        second = SECOND_HARNESS.get(h)
        if h in adm.struck_harnesses and second in (adm.role.harnesses or ()):
            h = second
        return adm if h == adm.harness else replace(adm, harness=h)

    def _passed_over(self, adm: Admission) -> str:
        """GW-SESSIONS-ADMIT §A passed-over rail is named: the allowed rails the walk asks for no cell of, because
        none runs on a harness the caller has, each with the harness its cells need; "" = none. A rail with no
        derivation or an empty tier list is not one: no harness would give it a cell."""
        if not adm.harness_explicit and adm.role.harnesses is None:
            return ""
        rails = [r for r in adm.role.rails if adm.rail_override in (None, r)]
        named = []
        for r in rails:
            cells = self.tier_models(r, adm.tier, self._axis(adm))
            if not cells or any(self._cell_speaks(r, m, adm.harness) if adm.harness_explicit else self._role_runs(adm, r, m)
                                for m in cells):
                continue
            needs = dict.fromkeys(harness_for_cell(self._cell_dialects(r, m), adm.role.harness) for m in cells)
            named.append(f"rail {r} needs {' or '.join(needs)}")
        if not named:
            return ""
        has = (f"the body names {adm.harness}" if adm.harness_explicit
               else f"role {adm.role.name} runs {', '.join(adm.role.harnesses)}")
        return f"; passed over for want of a harness: {', '.join(named)} ({has})"

    def _role_runs(self, adm: Admission, rail: str, model: str) -> bool:
        """GW-SESSIONS-ADMIT §A role's harnesses: may the walk take this cell? Read against the ONE harness
        the walk names for it; an explicit `harness`, or a role with no list, admits every cell."""
        if adm.harness_explicit or adm.role.harnesses is None:
            return True
        return self._for_cell(adm, rail, model).harness in adm.role.harnesses

    def rail_choice(self, adm: Admission, candidates: list[str], struck_models: set[str],
                    struck_cells: set[tuple[str, str, str]], now: float) -> dict | None:
        """GW-MODEL-TIERS §The rail choice. The first twin pair in the role's rail order — one model
        (`tiers.same_model`) named by two allowed rails' lists for this tier — compared by cost per
        clean ride on equal terms: the Go twin at the plan's discounted price (its window or its
        catalog standing holds it: `headroom` / `not-in-catalog`), the openrouter twin at its
        SELECTED endpoint's price (none eligible to price: `no-eligible-endpoint`), each over the
        cell's clean-ride rate (`tiers.cost.min_rides`, the prior before). None = no twin, or neither
        side can be priced, or a twin is struck for the task (the retry contract's business) — the
        role's order stands. Returns {rail, over, reason, label, models: {rail: twin}, detail}."""
        tiers = self.policy.tiers
        if tiers is None or len(candidates) < 2:
            return None
        pair = None
        for i, a in enumerate(candidates):
            for b in candidates[i + 1:]:
                for ma in self.tier_models(a, adm.tier, self._axis(adm)) or ():
                    for mb in self.tier_models(b, adm.tier, self._axis(adm)) or ():
                        if same_model(ma, mb) and self._role_runs(adm, a, ma) and self._role_runs(adm, b, mb):
                            pair = (a, ma, b, mb)
                            break
                    if pair:
                        break
                if pair:
                    break
            if pair:
                break
        if pair is None:
            return None
        a, ma, b, mb = pair
        for rail, m in ((a, ma), (b, mb)):
            if m in struck_models or any(r == rail and mm == m for r, mm, _p in struck_cells):
                return None
        sa, sb = self._standing(a, ma, adm, now), self._standing(b, mb, adm, now)
        if sa["cost"] is None and sb["cost"] is None:
            return None
        if sa["cost"] is None:
            winner, loser, reason = b, a, sa["held"]
        elif sb["cost"] is None:
            winner, loser, reason = a, b, sb["held"]
        elif sa["cost"] == sb["cost"]:
            winner, loser, reason = a, b, "order"
        else:
            winner, loser = (a, b) if sa["cost"] < sb["cost"] else (b, a)
            price_order_agrees = sa["price"] != sb["price"] and ((sa["price"] < sb["price"]) == (winner == a))
            reason = "price" if price_order_agrees else "clean-rate"
        label = mb if b == "openrouter" else ma if a == "openrouter" else wire_model(a, ma)
        detail = (f"{a} {ma}: {sa['detail']}; {b} {mb}: {sb['detail']}")
        return {"rail": winner, "over": loser, "reason": reason, "label": label, "models": {a: ma, b: mb}, "detail": detail}

    def _standing(self, rail: str, model: str, adm: Admission, now: float) -> dict:
        """One twin cell's standing for the choice: {cost, price, rate, held, detail} — cost None when
        the cell cannot be priced now, with `held` naming why (a reason of the choice's enum)."""
        cost = self.policy.tiers.cost
        rp = self.policy.rails[rail]
        if rp.providers is not None:  # the openrouter rail: the selected endpoint prices the cell
            verdict, plan = self.provider_plan(rail, model, self._for_cell(adm, rail, model).harness, adm.stack.name, adm.task, now)
            if verdict != "pinned" or not plan or plan[0].out_price is None:
                return {"cost": None, "price": None, "rate": None, "held": "no-eligible-endpoint",
                        "detail": f"no eligible endpoint to price ({verdict}: {plan if isinstance(plan, str) else '-'})"}
            e = plan[0]
            clean, judged = self.store.cell_outcomes(rail, model).get(e.slug, (0, 0))
            rate, basis = clean_rate(clean, judged, (e.uptime_1d or 0.0) / 100.0, cost.min_rides)
            c = cost_per_clean_ride(e.out_price, rate, cost)
            return {"cost": c, "price": e.out_price, "rate": rate, "held": None,
                    "detail": f"selected {e.slug} out ${e.out_price:g}/M, clean rate {basis}, ${c:.6f}/clean ride"}
        if rp.admission.window_draw is not None:  # the Go rail: the plan's discounted price, its windows the gate
            mb = self.capacity.model_block(rail, model, now)
            if mb is not None or self.capacity.cooled(rail, model, now) is not None:
                held = "not-in-catalog" if mb is not None and mb.reason == "not-in-catalog" else "headroom"
                return {"cost": None, "price": None, "rate": None, "held": held,
                        "detail": mb.detail if mb is not None else f"{rail} cell {model} cooled (429)"}
            row = self.capacity.go_pricing(rail, now)["models"].get(wire_model(rail, model)) or {}
            if row.get("out") is None:
                return {"cost": None, "price": None, "rate": None, "held": "not-in-catalog",
                        "detail": "the Go catalog prices it not (no plan fee read yet)"}
            clean, judged = self.store.cell_outcomes(rail, model).get("", (0, 0))
            rate, basis = clean_rate(clean, judged, 1.0, cost.min_rides)
            c = cost_per_clean_ride(row["out"], rate, cost)
            return {"cost": c, "price": row["out"], "rate": rate, "held": None,
                    "detail": f"{row['basis']} out ${row['out']:g}/M (discount {row['discount']:g}), clean rate {basis}, ${c:.6f}/clean ride"}
        return {"cost": None, "price": None, "rate": None, "held": None, "detail": "no price on this rail"}

    async def _admit_canary(self, adm: Admission) -> JSONResponse:
        """GW-CATALOG-OR §The entry canary: a prober-role session pinned to one `(model, provider)` cell
        of the openrouter rail. In order: the cell is in the snapshot (`not-in-catalog`), it is a
        `candidate` (`canary-not-due`: already eligible, excluded inside its cooldown, or a 429'd
        canary's re-try horizon still ahead — no verdict, operator 2026-10-22), the budget
        (`canary-budget`: the per-refresh count or the day's spend at the cap), then the rail's slot
        count and credential as any admission."""
        if adm.canary[1] == "codex":
            return await self._admit_codex_canary(adm)
        model, provider = adm.canary
        now = self.clock()
        cat = self.orcatalog
        if cat is None or self.providers is None:
            return self._defer(adm, "not-in-catalog", "no OpenRouter catalog leg runs on this gateway")
        eps = self.providers.endpoints(model)
        if eps is None or provider not in {e.slug for e in eps}:
            cat.canary_admissions["not-in-catalog"] += 1
            return self._defer(adm, "not-in-catalog", f"({model!r}, {provider!r}) is not in the endpoint snapshot",
                               retry_after_s=max(1, math.ceil(cat.retry_at(now, self.policy.defer_retry_s) - now)))
        cell = cat.cell(model, provider, now)
        if cell.state != "candidate":
            cat.canary_admissions["not-due"] += 1
            until = cell.cooldown_until if cell.cooldown_until is not None else cat.retry_at(now, self.policy.defer_retry_s)
            return self._defer(adm, "canary-not-due", f"({model}, {provider}) is {cell.state}" + (f" ({cell.klass})" if cell.klass else ""),
                               retry_after_s=max(1, math.ceil(until - now)))
        if cell.retry_at is not None and now < cell.retry_at:  # a 429'd canary's horizon (operator 2026-10-22): no verdict yet
            cat.canary_admissions["not-due"] += 1
            return self._defer(adm, "canary-not-due",
                               f"({model}, {provider}) is candidate, a 429'd canary ({cell.limit_source or 'limit_source unnamed'}) "
                               f"backs it off {cell.backoff_s:.0f} s until {iso(cell.retry_at)}",
                               retry_after_s=max(1, math.ceil(cell.retry_at - now)))
        budget = cat.budget(now)
        if budget["exhausted"]:
            cat.canary_admissions["budget"] += 1
            return self._defer(adm, "canary-budget",
                               f"canary budget spent: {budget['admitted_this_refresh']}/{budget['max_per_refresh']} this refresh, "
                               f"${budget['spend_usd_1d']:.4f}/${budget['usd_per_day']:g} today",
                               retry_after_s=max(1, math.ceil(cat.budget_retry(now, self.policy.defer_retry_s) - now)))
        rail = "openrouter"
        rp = self.policy.rails[rail]
        if self.store.active_count(rail, now) >= rp.max_sessions:
            return self._defer(adm, "rail-capacity", f"{rail} at max_sessions", retry_after_s=self.policy.defer_retry_s)
        try:
            credential = await self.resolver.resolve(rail, adm.stack)
        except CredentialTransient:
            self.metrics.credential(rail, "transient")
            return error(503, "credential-transient", f"kube API failed resolving the {rail} credential — retry",
                         headers={"retry-after": str(self.resolver.negative_cache_s)})
        except CredentialUnresolved:
            self.metrics.credential(rail, "definitive")
            return self._defer(adm, "credential-unresolved", f"no resolvable {rail} credential for stack {adm.stack.name}")
        self.metrics.credential(rail, "resolved")
        due = self.capacity.credential_rejected(rail, credential, now)
        if due is not None:
            return self._defer(adm, "credential-rejected", f"the upstream rejected the {rail} credential of stack {adm.stack.name}",
                               retry_after_s=max(1, math.ceil(due - now)))
        def admitted() -> None:  # counted only once the slot is really taken (a capped insert may still defer rail-capacity)
            cat.canary_admissions["dispatch"] += 1
            log.info("session: canary admitted on (%s, %s) — %d/%d this refresh, $%.4f today", model, provider,
                     budget["admitted_this_refresh"] + 1, budget["max_per_refresh"], budget["spend_usd_1d"])

        return self._dispatch(adm, rail, model, now, on_dispatch=admitted)

    async def _admit_codex_canary(self, adm: Admission) -> JSONResponse:
        """GW-CATALOG-CODEX-CANARY: a session on one codex catalog id. In order: the policy declares a codex rail
        (`not-in-catalog`), a declaration is loaded (`canary-budget`), the role is the declaration's (400), the id is on
        the view with visibility `list` (`not-in-catalog`), it is a candidate and due (`canary-not-due`), the window
        holds room (`canary-budget`), then the rail's slot count, capacity, headroom and credential as any codex admission."""
        model, _ = adm.canary
        now = self.clock()
        retry = self.policy.defer_retry_s
        cat = self.codex_catalog
        if "codex" not in self.policy.rails or cat is None or self.codex is None:
            return self._defer(adm, "not-in-catalog", "the policy declares no codex rail")
        snap = cat.snapshot()  # the leg's own read, so the ids and the window never wait for a view read
        nxt = cat.next_refresh_s(snap, now, retry)
        decl = cat.decl
        if decl is None:
            return self._defer(adm, "canary-budget", "no codex canary declaration is loaded", retry_after_s=nxt)
        if adm.role.name != decl.role:
            return error(400, "malformed-body", f"canary: the canary role is {decl.role}, not {adm.role.name}")
        harness = adm.harness if adm.harness_explicit else decl.harness
        if HARNESS_DIALECT[harness] not in RAIL_DIALECTS["codex"]:
            return error(400, "harness-rail-mismatch", f"canary: harness {harness} does not speak a dialect the codex rail serves")
        adm = replace(adm, harness=harness)
        cid = model.removeprefix("codex/") if model.startswith("codex/") else None
        row = next((m for m in (snap[1].get("models", []) if snap else []) if m["id"] == cid), None)
        if row is None or row["visibility"] != "list":
            return self._defer(adm, "not-in-catalog", f"{model!r} is not a listed id of the codex catalog", retry_after_s=nxt)
        state, klass, retry_at = cat.state(cid, now)
        if state != "candidate" or (retry_at is not None and now < retry_at):
            until = (retry_at - now) if retry_at is not None else nxt
            return self._defer(adm, "canary-not-due", f"{model} is {state}" + (f" ({klass})" if klass else "")
                               + (f", backed off until {iso(retry_at)}" if state == "candidate" else ""),
                               retry_after_s=max(1, math.ceil(until)))
        admitted = cat.admitted(snap)
        if admitted >= decl.max_per_refresh:
            return self._defer(adm, "canary-budget", f"canary budget spent: {admitted}/{decl.max_per_refresh} this refresh",
                               retry_after_s=nxt)
        rail = "codex"
        if self.store.active_count(rail, now) >= self.policy.rails[rail].max_sessions:
            return self._defer(adm, "rail-capacity", f"{rail} at max_sessions", retry_after_s=retry)
        block = self.capacity.blocked(rail, now)
        if block is not None:
            return self._defer(adm, block.reason, block.detail, retry_after_s=max(1, math.ceil(block.free_at - now)))
        blocked = self.codex.admission(retry)
        if blocked is not None:
            if blocked[0] == "credential-transient":
                self.metrics.credential(rail, "transient")
                return error(503, "credential-transient", "the codex credential store does not answer — retry",
                             headers={"retry-after": str(retry)})
            self.metrics.credential(rail, "definitive" if blocked[0] == "credential-unresolved" else "resolved")
            return self._defer(adm, blocked[0], f"codex {blocked[0]}", retry_after_s=max(1, math.ceil(blocked[1])))
        self.metrics.credential(rail, "resolved")
        return self._dispatch(adm, rail, model, now, on_dispatch=lambda: log.info(
            "session: codex canary admitted on %s — %d/%d this refresh", model, admitted + 1, decl.max_per_refresh))

    def _defer(self, adm: Admission, reason: str, detail: str, retry_after_s: int | None = None,
               escalate: bool = False) -> JSONResponse:
        self.metrics.session_decision("none", adm.role.name, adm.stack.name, "defer")
        detail += adm.passed_over
        if escalate:  # cells-exhausted: no retry_after_s — waiting does not help, a human / the coordinator decides
            log.info("session: defer %s (escalate) stack=%r role=%s task=%r attempt=%d — %s",
                     reason, adm.stack.name, adm.role.name, adm.task, adm.attempt, detail)
            return JSONResponse({"decision": "defer", "reason": reason})
        retry = retry_after_s if retry_after_s is not None else self.policy.defer_retry_s
        log.info("session: defer %s retry_after_s=%d stack=%r role=%s task=%r — %s",
                 reason, retry, adm.stack.name, adm.role.name, adm.task, detail)
        return JSONResponse({"decision": "defer", "reason": reason, "retry_after_s": retry})

    def _struck(self, adm: Admission) -> tuple[set[str], set[tuple[str, str, str]], set[str]]:
        """This task's counted strikes (GW-SESSIONS-OUTCOME): model-scoped → the model id and its twins
        (`tiers.same_model`, GW-SESSIONS-RETRY §A strike crosses the twins) on every rail;
        cell-scoped → that (rail, model, provider) — provider '' is the model's own cell, a slug one
        provider's cell on it (GW-RAIL-OPENROUTER); harness-scoped → the harness on every cell."""
        models: set[str] = set()
        cells: set[tuple[str, str, str]] = set()
        harnesses: set[str] = set()
        for st in self.store.strikes_for(adm.stack.name, adm.task):
            if st["scope"] == "model":
                models.add(st["model"])
                # The twin rule is id arithmetic: every policy id that names the same model is struck too.
                for rcfg in self.policy.rails.values():
                    for tier_models in rcfg.models.values():
                        models.update(m for m in tier_models if same_model(st["model"], m))
            elif st["scope"] == "harness":
                if st["harness"]:
                    harnesses.add(st["harness"])
            else:
                cells.add((st["rail"], st["model"], st["provider"] or ""))
        return models, cells, harnesses

    def version_for(self, rail: str, model: str) -> str | None:
        """GW-MODEL-VERSION: the exact id of the family's newest version, on the anthropic rail; None = none known (the bare alias)."""
        if rail != "anthropic" or self.tier_derivation is None:
            return None
        vs = self.tier_derivation.versions(model)
        if not vs:
            return None
        return dispatch_version(vs, active_holds(self.store, self.clock(), self.policy.session_ttl_s))  # GW-MODEL-REFUSAL

    def _dispatch(self, adm: Admission, rail: str, model: str, now: float, choice: dict | None = None,
                  on_dispatch: Callable[[], None] | None = None) -> JSONResponse:
        """Take the slot and answer `dispatch`, or `defer rail-capacity` when the capped insert finds the rail full;
        `on_dispatch` runs only after the slot is taken (a caller's dispatch count and log never precede it)."""
        sid = uuid.uuid4().hex
        version = self.version_for(rail, model)
        wire = version or wire_model(rail, model)
        # GW-SESSIONS-ENV §A role's effort level: the harness decides, not the rail; kept with the session from here on
        effort = adm.role.effort if adm.harness == "claude" else None
        common = dict(effort=effort, version=version, id=sid, stack=adm.stack.name, role=adm.role.name, task=adm.task, round=adm.round, attempt=adm.attempt, rail=rail,
                      harness=adm.harness, model=model, created_at=now, expires_at=now + self.policy.session_ttl_s,
                      caller=adm.caller, canary_provider=adm.canary[1] if adm.canary else None)
        who = adm.caller or "(unauthenticated)"
        # GW-STORE §One cap across processes: the walk's active_count read is a pre-check; the slot is taken
        # here, counted and inserted in one locked transaction, so a second gateway on the same store
        # (or a concurrent admission in this one) cannot take the rail's last slot twice.
        cap = self.policy.rails[rail].max_sessions
        if adm.bind is not None:
            # GW-SESSIONS-PULL: nothing credential-shaped leaves in this answer — the token is minted
            # at the pull, so the row holds the unminted placeholder no token hashes to.
            row = self.store.create_session_capped(
                cap, now, **common, token_hash=UNMINTED_PREFIX + sid, bind_namespace=adm.bind.namespace,
                bind_serviceaccount=adm.bind.serviceaccount, bind_pod=adm.bind.pod,
            )
            if row is None:
                return self._defer(adm, "rail-capacity", f"{rail} at max_sessions (taken at insert)")
            if on_dispatch is not None:
                on_dispatch()
            self.metrics.session_decision(rail, adm.role.name, adm.stack.name, "dispatch")
            log.info("session: dispatch id=%s stack=%s role=%s task=%r attempt=%d rail=%s harness=%s model=%s%s bind=%s/%s pod=%s caller=%s",
                     sid, adm.stack.name, adm.role.name, adm.task, adm.attempt, rail, adm.harness, model,
                     f" version={version}" if version else "", adm.bind.namespace, adm.bind.serviceaccount, adm.bind.pod or "(any)", who)
            return JSONResponse({
                "decision": "dispatch",
                "session": {"id": row.id, "expires_at": iso(row.expires_at)},
                "rail": rail,
                "harness": adm.harness,
                "model": model,
                "env_keys": list(assemble_env(self.self_url, adm.harness, "", wire, effort)),
                "pull_url": f"{self.self_url}/sessions/{row.id}/env",
                "context_tokens": self._context_tokens(rail, model),
                "rail_choice": choice,
            })
        token = new_token()
        row = self.store.create_session_capped(cap, now, **common, token_hash=token_hash(token))
        if row is None:
            return self._defer(adm, "rail-capacity", f"{rail} at max_sessions (taken at insert)")
        if on_dispatch is not None:
            on_dispatch()
        if adm.caller_pod and adm.caller:  # an unbound session lives in its caller's pod (GW-SESSIONS-LIVENESS)
            self.store.set_live_pod(row.id, adm.caller.split(":")[2], adm.caller_pod, adm.caller_pod_uid)
        self.metrics.session_decision(rail, adm.role.name, adm.stack.name, "dispatch")
        log.info("session: dispatch id=%s stack=%s role=%s task=%r attempt=%d rail=%s harness=%s model=%s%s caller=%s",
                 sid, adm.stack.name, adm.role.name, adm.task, adm.attempt, rail, adm.harness, model,
                 f" version={version}" if version else "", who)
        return JSONResponse({
            "decision": "dispatch",
            "session": {"id": row.id, "token": token, "expires_at": iso(row.expires_at)},
            "rail": rail,
            "harness": adm.harness,
            "model": model,
            "env": assemble_env(self.self_url, adm.harness, token, wire, effort),
            "context_tokens": self._context_tokens(rail, model),
            "rail_choice": choice,
        })

    def _context_tokens(self, rail: str, model: str) -> int | None:
        """GW-SESSIONS-ENV: the dispatch answer's harness window. On the Go rail it is the Go
        catalog's `context` for the wire model — null when the model has no catalog row, never a
        default (GW-CATALOG-GO ruling 5: the vendor's fact lives in the snapshot, the policy loader
        refuses a copy). Every other rail answers the policy's declared `context_tokens` (null =
        not declared)."""
        if rail == "opencode":
            cat = self.capacity.catalog
            return cat.context_for(wire_model(rail, model)) if cat is not None else None
        return self.policy.context_tokens_for(model)

    async def pull_env(self, sid: str, presented: str | None) -> JSONResponse:
        """GW-SESSIONS-PULL, in order: the id (404) → the identity (403; a TokenReview the API
        cannot answer is 503) → the session's state (401 released / expired, as the data plane
        refuses it) → at most once (409). Identity precedes state, so a stranger learns nothing
        about a session but that its id exists. Success mints the token now; only its sha256 is
        stored, and the answer is the env GW-SESSIONS-ENV would have handed the launcher."""
        row = self.store.get_session(sid)
        if row is None:
            return error(404, "session-not-found", "no session carries that id")
        if not row.bound:
            return self._refuse_pull(row, "the session has no bind — its env went out in the dispatch answer")
        if not presented:
            return self._refuse_pull(row, "no bearer ServiceAccount token presented")
        try:
            review = await self.reviewer.review(presented, [PULL_AUDIENCE])
        except ReviewTransient as e:
            log.warning("session: env pull id=%s — tokenreview-transient: %s", row.id, e)
            return error(503, "tokenreview-transient", "the TokenReview API did not answer — retry",
                         headers={"retry-after": "5"})
        why = identity_mismatch(review, row.bind_namespace or "", row.bind_serviceaccount or "", row.bind_pod)
        if why:
            return self._refuse_pull(row, why)
        now = self.clock()
        state = row.state(now)
        if state != "active":
            code = "session-released" if state == "released" else "session-expired"
            log.info("session: env pull id=%s refused — %s", row.id, code)
            return error(401, code, f"the session is {state}")
        if row.env_delivered_at is not None and row.harness == "codex":
            # Refresh commands may rotate only for the original, positively identified pod.
            names, uids = review.extra.get(POD_NAME_EXTRA), review.extra.get(POD_UID_EXTRA)
            if (not row.live_pod_uid or names != (row.live_pod,) or uids != (row.live_pod_uid,)):
                return self._refuse_pull(row, "token re-read requires the original pod UID")
            token = new_token()
            if not self.store.rotate_pulled_token(row.id, row.token_hash, token_hash(token), now):
                return error(409, "token-rotation-conflict", "session changed during token re-read; retry")
            self.ride.forget(row.token_hash)  # the replaced token stops here during an outage too (GW-STORE-OUTAGE)
            return PlainTextResponse(token, headers={"cache-control": "no-store"})
        if row.env_delivered_at is not None:
            log.warning("session: env pull id=%s refused — env-already-delivered (at %s)", row.id, iso(row.env_delivered_at))
            return error(409, "env-already-delivered", "this session's env was already pulled")
        # read BEFORE the delivered mark: a store fault after it would answer every retry 409 and the pod would never start
        effort = self.store.session_effort(row.id)
        token = new_token()
        if not self.store.deliver_env(row.id, token_hash(token), now):
            log.warning("session: env pull id=%s refused — env-already-delivered (a racing pull won)", row.id)
            return error(409, "env-already-delivered", "this session's env was already pulled")
        pulled = review.extra.get(POD_NAME_EXTRA) or ()
        if pulled:  # a bound session lives in the pod that pulled its env (GW-SESSIONS-LIVENESS)
            self.store.set_live_pod(row.id, row.bind_namespace, pulled[0], (review.extra.get(POD_UID_EXTRA) or (None,))[0])
        env = assemble_env(self.self_url, row.harness, token, row.version or wire_model(row.rail, row.model), effort)
        log.info("session: env pulled id=%s by %s pod=%s keys=%s", row.id, review.username,
                 ",".join(review.extra.get(POD_NAME_EXTRA, ())) or "?", ",".join(env))
        return JSONResponse({"id": row.id, "expires_at": iso(row.expires_at), "env": env})

    def _refuse_pull(self, row: Session, why: str) -> JSONResponse:
        log.warning("session: env pull id=%s refused — pull-identity-refused: %s", row.id, why)
        return error(403, "pull-identity-refused", why)

    def _held(self, adm: Admission, row: Session, why: str) -> JSONResponse:
        """GW-SESSIONS-RETRY: a re-admission of a key whose earlier session is being served — nothing released, nothing minted."""
        log.warning("session: held — %s/%r round %d attempt %d: earlier session %s is %s", adm.stack.name, adm.task,
                    adm.round, adm.attempt, row.id, why)
        return error(409, "held", f"the earlier session {row.id} of this (stack, task, round, attempt) is still being served: {why}")

    async def reap(self) -> int:
        """GW-SESSIONS-LIVENESS: release every active session whose pod is gone, terminal, or another
        pod under the same name (a different uid). Unknown (the API away, no Role) = left to the TTL."""
        if self.pods is None:
            return 0
        now = self.clock()
        reaped = 0
        for row in self.store.live_sessions(now):
            st = await self.pods.pod(row.live_namespace or "", row.live_pod or "")
            gone = st.state in ("gone", "terminal") or (
                st.state == "running" and st.uid is not None and row.live_pod_uid is not None and st.uid != row.live_pod_uid)
            if gone:
                self._released(self.store.release(row.id, now, reason="pod-gone"))
                self.metrics.session_reaped(row.rail)
                reaped += 1
                log.warning("session: reaped id=%s rail=%s — pod %s/%s is %s", row.id, row.rail, row.live_namespace,
                            row.live_pod, st.state if st.state != "running" else "a different pod (uid)")
        return reaped

    def _released(self, row: Session | None) -> None:
        """A release this pod saw (DELETE, superseded, pod-gone): the session cache holds the released row (GW-STORE-OUTAGE)."""
        if row is not None:
            self.ride.seen(row)

    def authenticate(self, token: str | None, cached: bool = False) -> tuple[Session | None, str | None]:
        """Data-plane auth: (session, None) or (None, typed 401 code). `cached` (every data-plane dialect,
        GW-STORE-OUTAGE): read through the session cache — a store that does not answer
        serves the row this pod last saw, and a token the cache lacks answers `store-unavailable` (503)."""
        if not token or not token.startswith(TOKEN_PREFIX):
            return None, "session-unknown"
        if cached:
            row, answered = self.ride.lookup(token_hash(token))
            if not answered:
                return None, "store-unavailable"
        else:
            row = self.store.get_by_token_hash(token_hash(token))
        if row is None:
            return None, "session-unknown"
        state = row.state(self.clock())
        if state == "released":
            return row, "session-released"
        if state == "expired":
            return row, "session-expired"
        return row, None


# -- Starlette endpoints ------------------------------------------------------------------------

async def post_sessions(request: Request) -> JSONResponse:
    """GW-SESSIONS-AUTH first (401 / 403 / 503 before the body is read), then the body (400), then
    the caller's entry against the body's stack, role and bind (403), then the drain (defer
    `draining`), then the admission walk."""
    svc: SessionService = request.app.state.sessions
    caller = await svc.auth.check("admit", _bearer(request))
    if isinstance(caller, JSONResponse):
        return caller
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — any undecodable body is the same 400
        return error(400, "malformed-body", "body is not JSON")
    try:
        adm = parse_admission(svc.policy, body)
    except BadRequest as e:
        return error(400, e.code, e.message)
    denied = ControlPlaneAuth.authorize_admission(caller, adm.stack.name, adm.role.name, adm.bind.namespace if adm.bind else None)
    if denied is not None:
        return denied
    if request.app.state.drain.draining:
        # GW-SESSIONS-ADMIT §A draining gateway admits nothing: after the caller and body checks (a
        # refusal stays a refusal), before the walk — the pod is going away, the caller asks again.
        return svc._defer(adm, "draining", "the gateway is draining (SIGTERM)")
    # GW-SESSIONS-ADMIT §An admission while the store does not answer: after the drain, before the walk — while
    # the outage flag is set no walk runs (it would read a store that does not answer); a walk that finds the
    # store gone sets the flag and defers the same.
    if svc.ride.down:
        return svc._defer(adm, "store-unavailable", "the store does not answer")
    try:
        return await svc.admit(replace(adm, caller=caller.identity, caller_pod=caller.pod, caller_pod_uid=caller.pod_uid))
    except svc.store.unavailable as e:
        svc.ride.lost(e, "an admission")
        return svc._defer(adm, "store-unavailable", "the store does not answer")


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization") or ""
    scheme, _, value = auth.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return value.strip() or None


def store_unavailable(what: str) -> JSONResponse:
    """GW-STORE-OUTAGE §The control plane during an outage: the typed, retryable answer of a route that needs the store."""
    log.warning("%s → 503 store-unavailable (the store does not answer)", what)
    return error(503, "store-unavailable", "the store does not answer — retry", headers={"retry-after": STORE_RETRY_AFTER})


class _StoreGone(Exception):
    """The store did not answer inside a control-plane route (the outage flag is set): its answer is 503 store-unavailable."""


def _through_store(svc: SessionService, what: str, fn: Callable, *args, **kwargs):
    """A control-plane store call (GW-STORE-OUTAGE §The control plane during an outage): while the outage flag is set it
    is not made at all; a store that does not answer sets the flag. Either way it raises _StoreGone — the route answers
    503 store-unavailable ⚖ (no cache answer: the session cache holds only the rows this pod's data plane read, without
    their counters' later writes, their outcome or another pod's release; no buffering: a release or an outcome must be
    durable before it is acknowledged, and its checks read the store)."""
    if svc.ride.down:
        raise _StoreGone(what)
    try:
        return fn(*args, **kwargs)
    except svc.store.unavailable as e:
        svc.ride.lost(e, what)
        raise _StoreGone(what) from None


async def post_session_env(request: Request) -> JSONResponse:
    svc: SessionService = request.app.state.sessions
    sid = request.path_params["id"]
    if svc.ride.down:
        return store_unavailable(f"env pull id={sid!r}")
    try:
        return await svc.pull_env(sid, _bearer(request))
    except svc.store.unavailable as e:
        svc.ride.lost(e, "an env pull")
        return store_unavailable(f"env pull id={sid!r}")


async def _owned_row(request: Request, route: str) -> tuple[SessionService, Session | None, JSONResponse | None]:
    """GET / DELETE: the caller check (401 / 403 / 503), the id (404 — 503 store-unavailable while the store does not
    answer), then ownership (403)."""
    svc: SessionService = request.app.state.sessions
    caller = await svc.auth.check(route, _bearer(request))
    if isinstance(caller, JSONResponse):
        return svc, None, caller
    try:
        row = _through_store(svc, f"{route} id={request.path_params['id']!r}", svc.store.get_session, request.path_params["id"])
    except _StoreGone as e:
        return svc, None, store_unavailable(str(e))
    if row is None:
        return svc, None, error(404, "session-not-found", "no session carries that id")
    denied = ControlPlaneAuth.authorize_owner(caller, route, row.id, row.caller)
    return svc, row, denied


def _public_row(svc: SessionService, row: Session, now: float) -> dict:
    """The GET /sessions/{id} row with its latest outcome (sessions.schema.json `get.output`)."""
    return {**row.public(now), "outcome": public_outcome(svc.store.latest_outcome(row.id))}


async def get_session(request: Request) -> JSONResponse:
    svc, row, refused = await _owned_row(request, "lookup")
    if refused is not None:
        return refused
    try:
        return JSONResponse(_through_store(svc, f"lookup id={row.id}", _public_row, svc, row, svc.clock()))
    except _StoreGone as e:
        return store_unavailable(str(e))


async def list_sessions(request: Request) -> JSONResponse:
    """GET /sessions?task=<exact task key> (GW-SESSIONS-AUTH, route `list`): the caller check
    (401 / 403 / 503), the query (400), then every session of the task the caller may SEE —
    its own, the ownerless, and as a judge every one of its stacks (control.visible_to) — oldest
    first, released and expired included: a judge reads a verdict's fate after release."""
    svc: SessionService = request.app.state.sessions
    caller = await svc.auth.check("list", _bearer(request))
    if isinstance(caller, JSONResponse):
        return caller
    task = request.query_params.get("task") or ""
    if not task:
        return error(400, "malformed-body", "GET /sessions needs ?task=<exact task key>")
    try:
        check_task(task)
    except BadRequest as e:
        return error(400, e.code, e.message)
    now = svc.clock()
    try:
        rows = [r for r in _through_store(svc, f"list task={task!r}", svc.store.sessions_by_task, task)
                if visible_to(caller, r.caller, r.stack)]
        out = _through_store(svc, f"list task={task!r}", lambda: [_public_row(svc, r, now) for r in rows])
    except _StoreGone as e:
        return store_unavailable(str(e))
    log.info("session: list task=%r caller=%s rows=%d", task, caller.identity or "(unauthenticated)", len(rows))
    return JSONResponse({"sessions": out})


async def post_session_outcome(request: Request) -> JSONResponse:
    """GW-SESSIONS-OUTCOME, in order: the caller (401 / 403 / 503) → the id (404) → owner or judge
    (403) → the body (400) → judge-only class (403) → the window (409) → one class per reporter (409)."""
    svc: SessionService = request.app.state.sessions
    caller = await svc.auth.check("outcome", _bearer(request))
    if isinstance(caller, JSONResponse):
        return caller
    try:
        row = _through_store(svc, f"outcome id={request.path_params['id']!r}", svc.store.get_session, request.path_params["id"])
    except _StoreGone as e:
        return store_unavailable(str(e))
    if row is None:
        return error(404, "session-not-found", "no session carries that id")
    denied, judge = authorize_outcome(caller, row.id, row.caller, row.stack)
    if denied is not None:
        return denied
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return error(400, "malformed-body", "body is not JSON")
    try:
        klass, sub, evidence = parse_outcome(body)
        answer = _through_store(svc, f"outcome id={row.id}", svc.outcomes.report, row, klass, sub, evidence, caller.identity, judge)
    except OutcomeRefused as e:
        log.info("session: outcome id=%s refused — %s", row.id, e.code)
        return error(e.status, e.code, e.message)
    except _StoreGone as e:
        return store_unavailable(str(e))
    return JSONResponse(answer)


async def delete_session(request: Request) -> JSONResponse:
    svc, row, refused = await _owned_row(request, "release")
    if refused is not None:
        return refused
    try:
        row = _through_store(svc, f"release id={row.id}", svc.store.release, row.id, svc.clock(), reason="released")
    except _StoreGone as e:
        return store_unavailable(str(e))
    svc._released(row)
    log.info("session: released id=%s rail=%s requests=%d caller=%s", row.id, row.rail, row.requests, row.caller or "(unauthenticated)")
    return JSONResponse({"id": row.id, "released_at": iso(row.released_at)})
