"""Hand-rolled Prometheus text exposition (GW-METRICS) — bounded label values only.

Families: `gateway_sessions_active{rail}`, `gateway_sessions_total{rail,role,stack,decision}`,
`gateway_requests_total{rail,dialect,status,traffic,role,stack}`, `gateway_upstream_seconds{rail,traffic}` (histogram),
`gateway_tokens_total{rail,class,traffic,role,stack}`, `gateway_credential_resolve_total{rail,outcome}`,
`gateway_upstream_auth_rejected_total{rail}` (every upstream 401/403 credential verdict, answered 424 `upstream-auth` —
the rail's credential is bad; every rail renders from 0),
`gateway_control_plane_unauthenticated_total{route,reason}` (GW-SESSIONS-AUTH — every control-plane
request without a valid caller token, admitted under `observe` or refused under `enforce`),
`gateway_subscription_utilization{rail,window}` + `gateway_subscription_reset_seconds{rail,window}`
(gauges, last seen on the subscription rail's `anthropic-ratelimit-unified-*` response headers; on the
codex rail the last ACCEPTED headroom report's windows — GW-CODEX-HEADROOM §Gauges).
`gateway_db_mode{mode}` (gauge — 1 for the store mode the gateway opened at start, 0 for the others; GW-METRICS).
`gateway_cells_cooled{rail}` + `gateway_credentials_rejected{rail}` (gauges — the admission's transport
facts, sessions.md §Capacity) and `gateway_requests_incomplete_total{rail,dialect,reason,traffic}` (a 2xx whose
body stopped before its end, GW-RAIL-*).
`gateway_store_outage` (gauge — 1 while the pod's store-outage flag is set, else 0; GW-STORE-OUTAGE).
`gateway_store_buffer_dropped_total` (buffered request rows dropped past the buffer's bound during a store outage, GW-STORE-OUTAGE).
`gateway_build_info{release}` (gauge — 1 for the release the process started as, GATEWAY_RELEASE or `unknown`).
`gateway_leader` (gauge — 1 while this process holds the leadership, 0 otherwise; GW-LEADER).
Two kinds of family (GW-METRICS §Store-derived gauges come from the leader): a STORE-DERIVED gauge (computed from store reads — the session
count, the capacity marks, the subscription readings, the catalogs' and the evidence's ages) renders on the
LEADER only, so `sum()` and `max()` over pods both read one value; a per-process family (every counter, the
store mode, the build, the leader gauge itself) renders on every pod.
A label value outside its declared set renders as `other` (except `release`, fixed once at start) — a task key, a session id or a model
string can never become a series (cardinality is a policy decision, not a request's).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping

from .config import DIALECTS, RAILS, ROLES, SUBSCRIPTION_WINDOWS
from .outcomes import OUTCOME_CLASSES  # the one vocabulary (GW-SESSIONS-OUTCOME)

OTHER = "other"
DECISIONS = ("dispatch", "defer")
TRAFFIC = ("real", "synthetic", "none")  # GW-METRICS §Real and synthetic traffic
TOKEN_CLASSES = ("in", "cache_read", "cache_write", "out")
CRED_OUTCOMES = ("resolved", "definitive", "transient")
CP_ROUTES = ("admit", "lookup", "release", "outcome", "list")  # control.ROUTES (not imported: control imports this module)
CP_REASONS = ("absent", "invalid", "review-transient")
INCOMPLETE_REASONS = ("no-terminal", "timeout", "transport-error", "client-closed")
STRIKE_SOURCES = ("outcome", "gateway")
PROBE_OUTCOMES = ("cleared", "rejected", "inconclusive")
DB_MODES = ("pvc", "memory", "postgres")  # GW-METRICS §gateway_db_mode — the store modes (store.py Store.mode, glossary §store mode)
# GW-CODEX-HEADROOM §Poll — codex_usage.OUTCOMES (not imported: codex_usage imports nothing from here, but the
# label set is the schema's, spelled once per side like the others)
POLL_OUTCOMES = ("accepted", "quota-invalid", "quota-time-invalid", "quota-out-of-order", "credential-unresolved",
                 "credential-transient", "upstream-auth", "upstream-http-error", "upstream-content-type",
                 "upstream-unreachable", "upstream-timeout")
# GW-SESSIONS-CAPACITY §Go account headroom — the Go usage poll's outcomes: the codex poll's less `credential-transient`
GO_POLL_OUTCOMES = tuple(o for o in POLL_OUTCOMES if o != "credential-transient")
# The Go usage reading's window names (the vendor's, not spans) — the `window` vocabulary beside `5h`, `7d`
GO_WINDOWS = ("rolling", "weekly", "monthly")
# GW-CODEX-HEADROOM §Upstream headers — codex_headers.OUTCOMES, spelled once per side like the poll's
HEADROOM_HEADER_OUTCOMES = ("accepted", "absent", "quota-invalid", "quota-time-invalid", "quota-out-of-order")
# GW-RAIL-OPENROUTER: how one attempt on a (rail, model, provider) cell ended — `ok` (a complete 2xx),
# `incomplete` (a 2xx whose body stopped early), the pre-byte failures the gateway fails over on
# (`5xx`, `429`, `unreachable`, `timeout`, `content-type`, `provider-error`), and the request-scoped
# answers it never fails over on (`refused`, `auth`, `edge`).
PROVIDER_OUTCOMES = ("ok", "incomplete", "5xx", "429", "unreachable", "timeout", "content-type", "provider-error",
                     "refused", "auth", "edge")
# GW-MODEL-TIERS §The rail choice: why one rail's twin cell went first — `price` (cheaper per clean ride,
# and by price alone), `clean-rate` (the measured clean rate flipped the price order), `headroom` (the Go
# twin's window holds it), `not-in-catalog` (the Go twin is not priced by the catalog), `no-eligible-endpoint`
# (the openrouter twin has no eligible endpoint to price), `order` (equal costs: the role's rail order).
RAIL_CHOICE_REASONS = ("price", "clean-rate", "headroom", "not-in-catalog", "no-eligible-endpoint", "order")
BUCKETS = (0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600)


def _bounded(value: str, allowed: Iterable[str]) -> str:
    return value if value in allowed else OTHER


def _status_class(status: int) -> str:
    return str(status) if 100 <= status < 600 else OTHER


def window_label(minutes: int) -> str:
    """A headroom window's profile minutes in the `window` vocabulary: a whole number of days renders
    `<n>d`, of hours `<n>h`, else `<n>m` (300 → `5h`, 10080 → `7d`). The policy profile, never a code
    literal, decides which labels exist; one outside the schema's set is bounded to `other` like any
    other label value (GW-CODEX-HEADROOM §Gauges ⚖)."""
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def _fmt_labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    return "{" + ",".join(f'{k}="{v}"' for k, v in labels.items()) + "}"


def traffic_of(rail: str, role: str | None) -> str:
    """GW-METRICS §Real and synthetic traffic: `none` when no live session owns the request (rail `none`, whatever
    role an expired row had), `synthetic` for a `prober` session, `real` otherwise."""
    if rail == "none":
        return "none"
    return "synthetic" if role == "prober" else "real"


class Metrics:
    def __init__(self, stacks: Iterable[str]):
        self.stacks = tuple(stacks)
        self._lock = threading.Lock()
        self.sessions_total: dict[tuple[str, str, str, str], int] = {}
        self.requests_total: dict[tuple[str, str, str, str, str, str], int] = {}
        self.tokens_total: dict[tuple[str, str, str, str, str], int] = {}
        self._zero_roles: dict[str, tuple[str, ...]] = {}  # bind_policy_sets
        self.cred_total: dict[tuple[str, str], int] = {}
        self.upstream_auth_total: dict[str, int] = {}
        self.poll_total: dict[str, int] = {}  # GW-CODEX-HEADROOM §Poll
        self.headroom_header_total: dict[str, int] = {}  # GW-CODEX-HEADROOM §Upstream headers
        self.go_poll_total: dict[str, int] = {}  # GW-SESSIONS-CAPACITY §Go account headroom
        self.go_declared = False  # the Go poll family renders only under `rails.opencode.headroom` (bind_go_rail)
        self.codex_declared = False  # the family renders only for a declared codex rail (bind_codex_rail)
        self.cp_unauth_total: dict[tuple[str, str], int] = {}
        # GW-METRICS §Store-derived gauges come from the leader: the subscription windows as the store holds them — (rail, window key, used 0–1,
        # resets_at) per window — read at render time (subscription_source), never a copy set by a report.
        self._subscription: Callable[[], Iterable[tuple[str, str | int, float, float]]] = lambda: ()
        # GW-METRICS §The usage scopes are read: ([(rail, scope, used, resets_at, at_limit)], [(rail, model, scope)]) as the store holds them, live ones only.
        self._scopes: Callable[[], tuple[list, list]] = lambda: ([], [])
        self._leader: Callable[[], bool] = lambda: True  # GW-LEADER: a process with no election bound is the leader
        self.upstream_buckets: dict[tuple[str, str], list[int]] = {}
        self.upstream_sum: dict[tuple[str, str], float] = {}
        self.upstream_count: dict[tuple[str, str], int] = {}
        self.incomplete_total: dict[tuple[str, str, str, str], int] = {}
        self.strikes_total: dict[tuple[str, str], int] = {}
        self.probe_total: dict[tuple[str, str], int] = {}
        self.reaped_total: dict[str, int] = {}
        self.buffer_dropped_total = 0  # GW-STORE-OUTAGE: request rows dropped past the buffer's bound
        self._store_outage: Callable[[], bool] = lambda: False  # GW-STORE-OUTAGE: the pod's outage flag
        self.provider_total: dict[tuple[str, str, str, str], int] = {}
        self.failover_total: dict[tuple[str, str, str], int] = {}
        # The two provider families' bounded sets are the POLICY's openrouter models and the endpoint
        # SNAPSHOT's providers (plus `unattributed`) — never a value a response invented.
        self._provider_models: Callable[[], set[str]] = lambda: set()
        self._provider_slugs: Callable[[], set[str]] = lambda: set()
        self._gauge_source: Callable[[], dict[str, int]] | None = None
        self._cooled_source: Callable[[], dict[str, int]] | None = None
        self._rejected_source: Callable[[], dict[str, int]] | None = None
        # GW-METRICS §The routing state: the cooled cells and the stored derivation's lists, read at render time (leader only).
        self._cooled_cells: Callable[[], list[tuple[str, str, str, float]]] = lambda: []
        self._tier_cells: Callable[[], list[tuple[str, str, str, int]]] = lambda: []
        self._routed_models: Callable[[], set[str]] = lambda: set()
        self._extra: list[Callable[[], list[str]]] = []
        # GW-MODEL-TIERS: the rail choice's counter (model bounded like the provider families) and the
        # mounted tier-evidence snapshot's age (None = none mounted — no series).
        self._rail_choices: dict[tuple[str, str, str], int] = {}
        self._tier_evidence_age: Callable[[], float | None] = lambda: None
        self._release = "unknown"  # GW-METRICS §gateway_build_info
        self._db_mode: Callable[[], str] = lambda: ""  # GW-METRICS §gateway_db_mode: the store mode the process opened at start

    def bind_policy_sets(self, roles: Mapping[str, Iterable[str]], rails: Iterable[str]) -> None:
        """GW-METRICS §The session and token counters render from 0: the policy's label sets for `gateway_sessions_total`
        and `gateway_tokens_total` — per role, the rails it lists that the policy declares (never `other`, never a token
        series with rail `none`)."""
        declared = set(rails)
        self._zero_roles = {r: tuple(x for x in rl if x in declared) for r, rl in roles.items()}

    def _zero_sessions(self) -> set[tuple[str, str, str, str]]:
        out = set()
        for role, rails in self._zero_roles.items():
            for stack in self.stacks:
                out.add(("none", role, stack, "defer"))
                out.update((rail, role, stack, "dispatch") for rail in rails)
        return out

    def _zero_tokens(self) -> set[tuple[str, str, str, str, str]]:
        out = set()
        for role, rails in self._zero_roles.items():
            for stack in self.stacks:
                for rail in rails:
                    out.update((rail, cls, traffic_of(rail, role), role, stack) for cls in TOKEN_CLASSES)
        return out

    def bind_leader(self, leader: Callable[[], bool]) -> None:
        """GW-LEADER: whether this process holds the leadership now — `gateway_leader`, and whether the
        store-derived gauges render here."""
        self._leader = leader

    def bind_subscription(self, source: Callable[[], Iterable[tuple[str, str | int, float, float]]]) -> None:
        """GW-METRICS §Store-derived gauges come from the leader: the subscription windows the two gauges render — subscription_source() in production."""
        self._subscription = source

    def bind_scopes(self, source: Callable[[], tuple[list, list]]) -> None:
        """GW-METRICS §The usage scopes are read: the usage-scope gauges' source — scopes_source() in production."""
        self._scopes = source

    def bind_release(self, release: str) -> None:
        """GW-METRICS §gateway_build_info: the release the process started as (config.release_of — already
        tag-shaped or `unknown`, so no out-of-pattern value reaches the label)."""
        self._release = release

    def bind_db_mode(self, mode: Callable[[], str]) -> None:
        """GW-METRICS §gateway_db_mode: the store mode (`pvc`, `memory` or `postgres`) the gateway opened at start."""
        self._db_mode = mode

    def bind_active_sessions(self, source: Callable[[], dict[str, int]]) -> None:
        self._gauge_source = source

    def bind_transport_facts(self, cooled: Callable[[], dict[str, int]], rejected: Callable[[], dict[str, int]]) -> None:
        """The capacity state's two gauges (sessions.md §Capacity): cooled cells, rejected credentials."""
        self._cooled_source, self._rejected_source = cooled, rejected

    def bind_routing_state(self, cooled: Callable[[], list[tuple[str, str, str, float]]],
                           tier_cells: Callable[[], list[tuple[str, str, str, int]]],
                           policy_models: Callable[[], set[str]]) -> None:
        """GW-METRICS §The routing state: `gateway_cell_cooled_until_seconds` from the cooled cells (rail, model,
        provider, until), `gateway_tier_cell` from the stored derivation's (rail, tier, model, position); a `model`
        is bounded to the ids the derivation lists or the policy names (`policy_models`)."""
        self._cooled_cells, self._tier_cells, self._routed_models = cooled, tier_cells, policy_models

    def bind_provider_bounds(self, models: Callable[[], set[str]], providers: Callable[[], set[str]]) -> None:
        self._provider_models, self._provider_slugs = models, providers

    def provider_request(self, rail: str, model: str, provider: str, outcome: str) -> None:
        """One attempt on a cell (GW-RAIL-OPENROUTER): `model` is the wire id (bounded to the policy's
        openrouter models), `provider` the snapshot's slug (or `unattributed`)."""
        key = (_bounded(rail, RAILS), _bounded(model, self._provider_models()),
               _bounded(provider, self._provider_slugs() | {"unattributed"}), _bounded(outcome, PROVIDER_OUTCOMES))
        with self._lock:
            self.provider_total[key] = self.provider_total.get(key, 0) + 1

    def rail_choice(self, model: str, rail: str, reason: str) -> None:
        """GW-MODEL-TIERS §The rail choice: one admission chose `rail` for the twin `model` (its
        openrouter spelling — the same bound as the provider families) for `reason`."""
        key = (_bounded(model, self._provider_models()), _bounded(rail, RAILS), _bounded(reason, RAIL_CHOICE_REASONS))
        with self._lock:
            self._rail_choices[key] = self._rail_choices.get(key, 0) + 1

    def bind_tier_evidence(self, age: Callable[[], float | None]) -> None:
        """GW-MODEL-TIERS: seconds since the walked tier derivation's benched `as_of` (None = no derivation)."""
        self._tier_evidence_age = age

    def failover(self, model: str, frm: str, to: str) -> None:
        slugs = self._provider_slugs()
        key = (_bounded(model, self._provider_models()), _bounded(frm, slugs), _bounded(to, slugs))
        with self._lock:
            self.failover_total[key] = self.failover_total.get(key, 0) + 1

    def strike(self, klass: str, source: str) -> None:
        key = (_bounded(klass, tuple(OUTCOME_CLASSES)), _bounded(source, STRIKE_SOURCES))
        with self._lock:
            self.strikes_total[key] = self.strikes_total.get(key, 0) + 1
    def session_reaped(self, rail: str) -> None:
        r = _bounded(rail, RAILS)
        with self._lock:
            self.reaped_total[r] = self.reaped_total.get(r, 0) + 1

    def bind_store_outage(self, flag: Callable[[], bool]) -> None:
        self._store_outage = flag

    def store_buffer_dropped(self) -> None:
        with self._lock:
            self.buffer_dropped_total += 1

    def credential_probe(self, rail: str, outcome: str) -> None:
        key = (_bounded(rail, RAILS), _bounded(outcome, PROBE_OUTCOMES))
        with self._lock:
            self.probe_total[key] = self.probe_total.get(key, 0) + 1

    def request_incomplete(self, rail: str, dialect: str, reason: str, role: str | None = None) -> None:
        key = (_bounded(rail, RAILS), _bounded(dialect, DIALECTS), _bounded(reason, INCOMPLETE_REASONS), traffic_of(rail, role))
        with self._lock:
            self.incomplete_total[key] = self.incomplete_total.get(key, 0) + 1

    def bind_extra(self, render: Callable[[bool], list[str]]) -> None:
        """A module that owns its own families renders them here (the Go catalog — GW-CATALOG-GO); it is called
        with whether this process leads, and renders its store-derived gauges only then (GW-METRICS §Store-derived gauges come from the leader)."""
        self._extra.append(render)

    def session_decision(self, rail: str, role: str, stack: str, decision: str) -> None:
        key = (_bounded(rail, RAILS + ("none",)), _bounded(role, ROLES), _bounded(stack, self.stacks), _bounded(decision, DECISIONS))
        with self._lock:
            self.sessions_total[key] = self.sessions_total.get(key, 0) + 1

    def _identity(self, rail: str, role: str | None, stack: str | None) -> tuple[str, str]:
        """GW-METRICS §Labels are bounded: the session's (role, stack) — a ROLES value, a policy stack key else
        `other`; `none` for both on a request no live session owns (rail `none`, or no session read)."""
        if rail == "none" or role is None or stack is None:
            return "none", "none"
        return _bounded(role, ROLES), _bounded(stack, self.stacks)

    def request(self, rail: str, dialect: str, status: int, upstream_s: float | None = None, *, role: str | None = None,
                stack: str | None = None) -> None:
        r = _bounded(rail, RAILS + ("none",))  # `none`: refused before a session named a rail
        t = traffic_of(r, role)
        ro, st = self._identity(r, role, stack)
        key = (r, _bounded(dialect, DIALECTS), _status_class(status), t, ro, st)
        with self._lock:
            self.requests_total[key] = self.requests_total.get(key, 0) + 1
            if upstream_s is not None:
                rt = (r, t)
                b = self.upstream_buckets.setdefault(rt, [0] * len(BUCKETS))
                for i, le in enumerate(BUCKETS):
                    if upstream_s <= le:
                        b[i] += 1
                self.upstream_sum[rt] = self.upstream_sum.get(rt, 0.0) + upstream_s
                self.upstream_count[rt] = self.upstream_count.get(rt, 0) + 1

    def tokens(self, rail: str, usage, role: str | None = None, stack: str | None = None) -> None:
        r = _bounded(rail, RAILS)
        t = traffic_of(r, role)
        ro, st = self._identity(r, role, stack)
        counts = {"in": usage.tokens_in, "cache_read": usage.tokens_cache_read,
                  "cache_write": usage.tokens_cache_write, "out": usage.tokens_out}
        with self._lock:
            for cls, n in counts.items():
                if n:
                    k = (r, cls, t, ro, st)
                    self.tokens_total[k] = self.tokens_total.get(k, 0) + n

    def _subscription_series(self) -> dict[tuple[str, str], tuple[float, float]]:
        """{(rail, window label): (used, resets_at)} from the bound source — the `window` label is the
        window's name, or a codex profile's minutes in the window vocabulary (window_label), bounded."""
        out: dict[tuple[str, str], tuple[float, float]] = {}
        for rail, key, used, resets_at in self._subscription():
            label = _bounded(key if isinstance(key, str) else window_label(key), (*SUBSCRIPTION_WINDOWS, *GO_WINDOWS))
            out[(_bounded(rail, RAILS), label)] = (used, resets_at)
        return out

    def credential(self, rail: str, outcome: str) -> None:
        key = (_bounded(rail, RAILS), _bounded(outcome, CRED_OUTCOMES))
        with self._lock:
            self.cred_total[key] = self.cred_total.get(key, 0) + 1

    def bind_codex_rail(self, declared: bool) -> None:
        """GW-CODEX-HEADROOM §Poll: `gateway_codex_usage_poll_total` exists only while the policy declares the
        codex rail — an undeclared rail renders no series, so CodexUsagePollSilent cannot fire on it."""
        self.codex_declared = declared

    def codex_poll(self, outcome: str) -> None:
        """GW-CODEX-HEADROOM §Poll: one usage poll's bounded outcome (`accepted` = a report the headroom took)."""
        o = _bounded(outcome, POLL_OUTCOMES)
        with self._lock:
            self.poll_total[o] = self.poll_total.get(o, 0) + 1

    def bind_go_rail(self, declared: bool) -> None:
        """GW-SESSIONS-CAPACITY §Go account headroom: `gateway_opencode_usage_poll_total` exists only while the policy
        carries `rails.opencode.headroom` — otherwise no series, so GoUsagePollSilent cannot fire on it."""
        self.go_declared = declared

    def go_poll(self, outcome: str) -> None:
        """GW-SESSIONS-CAPACITY §Go account headroom: one Go usage poll's bounded outcome."""
        o = _bounded(outcome, GO_POLL_OUTCOMES)
        with self._lock:
            self.go_poll_total[o] = self.go_poll_total.get(o, 0) + 1

    def codex_upstream_headroom(self, outcome: str) -> None:
        """GW-CODEX-HEADROOM §Upstream headers: one relayed answer's headroom-header read (`accepted` = a
        report the headroom took, `absent` = no window header on the answer)."""
        o = _bounded(outcome, HEADROOM_HEADER_OUTCOMES)
        with self._lock:
            self.headroom_header_total[o] = self.headroom_header_total.get(o, 0) + 1

    def upstream_auth_rejected(self, rail: str) -> None:
        """The upstream answered 401/403 to the gateway's own credential (502 `upstream-auth`)."""
        r = _bounded(rail, RAILS)
        with self._lock:
            self.upstream_auth_total[r] = self.upstream_auth_total.get(r, 0) + 1

    def control_plane_unauthenticated(self, route: str, reason: str) -> None:
        key = (_bounded(route, CP_ROUTES), _bounded(reason, CP_REASONS))
        with self._lock:
            self.cp_unauth_total[key] = self.cp_unauth_total.get(key, 0) + 1

    def render(self) -> str:
        lines: list[str] = []
        leader = bool(self._leader())
        lines += ["# HELP gateway_leader 1 while this process holds the leadership and runs the background loops, 0 otherwise (GW-LEADER).",
                  "# TYPE gateway_leader gauge", f"gateway_leader {1 if leader else 0}"]
        sub: dict[tuple[str, str], tuple[float, float]] = {}
        scope_readings, scope_claims = ([], [])
        if leader:
            scope_readings, scope_claims = self._scopes()  # GW-METRICS §Store-derived gauges come from the leader: the store-derived gauges render on the leader only
            active = self._gauge_source() if self._gauge_source else {}
            cooled = self._cooled_source() if self._cooled_source else {}
            rejected = self._rejected_source() if self._rejected_source else {}
            sub = self._subscription_series()
            cells = self._cooled_cells()
            tier_cells = self._tier_cells()
            routed = self._routed_models() | {m for _r, _t, m, _p in tier_cells}
            # Every rail renders, zeros included (an absent series reads as "never scraped", not "none").
            lines += ["# HELP gateway_cells_cooled (rail, model) cells an upstream 429 cooled, until their reset — admission skips them.",
                      "# TYPE gateway_cells_cooled gauge"]
            lines += [f"gateway_cells_cooled{_fmt_labels({'rail': rail})} {cooled.get(rail, 0)}" for rail in RAILS]
            lines += ["# HELP gateway_cell_cooled_until_seconds Unix seconds at which a cooled (rail, model, provider) cell's cooldown ends; a series only while the cell is cooled (GW-SESSIONS-CAPACITY).",
                      "# TYPE gateway_cell_cooled_until_seconds gauge"]
            for rail, model, provider, until in sorted(cells):
                lines.append(f"gateway_cell_cooled_until_seconds{_fmt_labels({'rail': _bounded(rail, RAILS), 'model': _bounded(model, routed), 'provider': provider or 'none'})} {until:.0f}")
            lines += ["# HELP gateway_tier_cell 1 for each model of the stored derivation's list for (rail, tier) - the list the admission walks -, position 1 = the list's first id (GW-MODEL-TIERS).",
                      "# TYPE gateway_tier_cell gauge"]
            for rail, tier, model, pos in tier_cells:
                lines.append(f"gateway_tier_cell{_fmt_labels({'rail': _bounded(rail, RAILS), 'tier': tier, 'model': _bounded(model, routed), 'position': str(pos)})} 1")
            lines += ["# HELP gateway_credentials_rejected Rail credentials an upstream 401/403 rejected, until a 2xx on them or a new credential.",
                      "# TYPE gateway_credentials_rejected gauge"]
            lines += [f"gateway_credentials_rejected{_fmt_labels({'rail': rail})} {rejected.get(rail, 0)}" for rail in RAILS]
            lines += ["# HELP gateway_sessions_active Sessions admitted and neither released nor expired.", "# TYPE gateway_sessions_active gauge"]
            for rail in RAILS:
                lines.append(f"gateway_sessions_active{_fmt_labels({'rail': rail})} {active.get(rail, 0)}")
        with self._lock:
            lines += ["# HELP gateway_sessions_total POST /sessions decisions.", "# TYPE gateway_sessions_total counter"]
            for (rail, role, stack, decision), n in sorted({k: self.sessions_total.get(k, 0) for k in self._zero_sessions() | set(self.sessions_total)}.items()):
                lines.append(f"gateway_sessions_total{_fmt_labels({'rail': rail, 'role': role, 'stack': stack, 'decision': decision})} {n}")
            lines += ["# HELP gateway_requests_total Data-plane requests by rail, dialect, response status, traffic class, role and stack.", "# TYPE gateway_requests_total counter"]
            for (rail, dialect, status, traffic, role, stack), n in sorted(self.requests_total.items()):
                lines.append(f"gateway_requests_total{_fmt_labels({'rail': rail, 'dialect': dialect, 'status': status, 'traffic': traffic, 'role': role, 'stack': stack})} {n}")
            lines += ["# HELP gateway_upstream_seconds Upstream round-trip (first byte to last byte) per rail.", "# TYPE gateway_upstream_seconds histogram"]
            for rt in sorted(self.upstream_buckets):
                rail, traffic = rt
                b = self.upstream_buckets[rt]
                for i, le in enumerate(BUCKETS):
                    lines.append(f"gateway_upstream_seconds_bucket{_fmt_labels({'rail': rail, 'traffic': traffic, 'le': str(le)})} {b[i]}")
                lines.append(f"gateway_upstream_seconds_bucket{_fmt_labels({'rail': rail, 'traffic': traffic, 'le': '+Inf'})} {self.upstream_count[rt]}")
                lines.append(f"gateway_upstream_seconds_sum{_fmt_labels({'rail': rail, 'traffic': traffic})} {self.upstream_sum[rt]:.6f}")
                lines.append(f"gateway_upstream_seconds_count{_fmt_labels({'rail': rail, 'traffic': traffic})} {self.upstream_count[rt]}")
            lines += ["# HELP gateway_tokens_total Tokens reported by upstream usage, by rail, class, traffic, role and stack (in = uncached input).", "# TYPE gateway_tokens_total counter"]
            for (rail, cls, traffic, role, stack), n in sorted({k: self.tokens_total.get(k, 0) for k in self._zero_tokens() | set(self.tokens_total)}.items()):
                lines.append(f"gateway_tokens_total{_fmt_labels({'rail': rail, 'class': cls, 'traffic': traffic, 'role': role, 'stack': stack})} {n}")
            if leader:
                lines += ["# HELP gateway_subscription_utilization Last-seen subscription window utilization (0-1) per rail and window.", "# TYPE gateway_subscription_utilization gauge"]
                for (rail, w), (used, _reset) in sorted(sub.items()):
                    lines.append(f"gateway_subscription_utilization{_fmt_labels({'rail': rail, 'window': w})} {used:g}")
                lines += ["# HELP gateway_subscription_reset_seconds Last-seen subscription window reset time (unix seconds).", "# TYPE gateway_subscription_reset_seconds gauge"]
                for (rail, w), (_used, reset) in sorted(sub.items()):
                    lines.append(f"gateway_subscription_reset_seconds{_fmt_labels({'rail': rail, 'window': w})} {reset:.0f}")
            if leader:
                lines += ["# HELP gateway_subscription_scope_utilization Last-seen utilization (0-1) of a subscription usage scope, by the vendor's scope id; a series only while its reset is ahead (GW-METRICS).",
                          "# TYPE gateway_subscription_scope_utilization gauge"]
                lines += [f"gateway_subscription_scope_utilization{_fmt_labels({'rail': _bounded(r, RAILS), 'scope': sc})} {u:g}" for r, sc, u, _rs, _al in scope_readings]
                lines += ["# HELP gateway_subscription_scope_reset_seconds Last-seen reset time (unix seconds) of a subscription usage scope (GW-METRICS).",
                          "# TYPE gateway_subscription_scope_reset_seconds gauge"]
                lines += [f"gateway_subscription_scope_reset_seconds{_fmt_labels({'rail': _bounded(r, RAILS), 'scope': sc})} {rs:.0f}" for r, sc, _u, rs, _al in scope_readings]
                lines += ["# HELP gateway_subscription_scope_at_limit 1 while a subscription usage scope's latest reading says at_limit, else 0 (GW-METRICS).",
                          "# TYPE gateway_subscription_scope_at_limit gauge"]
                lines += [f"gateway_subscription_scope_at_limit{_fmt_labels({'rail': _bounded(r, RAILS), 'scope': sc})} {1 if al else 0}" for r, sc, _u, _rs, al in scope_readings]
                lines += ["# HELP gateway_subscription_scope_claimed 1 for the usage scope the model's latest answer claimed - the scope that model draws on; a series only while the scope has one (GW-METRICS).",
                          "# TYPE gateway_subscription_scope_claimed gauge"]
                lines += [f"gateway_subscription_scope_claimed{_fmt_labels({'rail': _bounded(r, RAILS), 'model': _bounded(m, routed), 'scope': sc})} 1" for r, m, sc in scope_claims]
            lines += ["# HELP gateway_credential_resolve_total Credential resolves by rail and outcome.", "# TYPE gateway_credential_resolve_total counter"]
            for (rail, outcome), n in sorted(self.cred_total.items()):
                lines.append(f"gateway_credential_resolve_total{_fmt_labels({'rail': rail, 'outcome': outcome})} {n}")
            # Every rail renders, zeros included: the alert reads increase(), and a series born at 1 on
            # a fresh pod would hide its first rejection from it.
            lines += ["# HELP gateway_upstream_auth_rejected_total Upstream 401/403 credential verdicts on the gateway's rail credential (answered 424 upstream-auth), per rail.",
                      "# TYPE gateway_upstream_auth_rejected_total counter"]
            for rail in RAILS:
                lines.append(f"gateway_upstream_auth_rejected_total{_fmt_labels({'rail': rail})} {self.upstream_auth_total.get(rail, 0)}")
            # Only for a DECLARED codex rail (bind_codex_rail): an undeclared rail renders no series at all, so the
            # silent-poll alert cannot fire on it. Once declared, every outcome renders from 0 (the alerts read
            # increase(): a fresh pod's first `accepted` must count).
            if self.codex_declared:
                lines += ["# HELP gateway_codex_usage_poll_total The codex rail's usage polls by outcome (GW-CODEX-HEADROOM §Poll); accepted = the headroom took the report.",
                          "# TYPE gateway_codex_usage_poll_total counter"]
                for outcome in POLL_OUTCOMES:
                    lines.append(f"gateway_codex_usage_poll_total{_fmt_labels({'outcome': outcome})} {self.poll_total.get(outcome, 0)}")
                lines += ["# HELP gateway_codex_upstream_headroom_total The codex rail's relayed answers read for their x-codex-* headroom headers, by outcome (GW-CODEX-HEADROOM §Upstream headers); accepted = the headroom took the report, absent = no window header.",
                          "# TYPE gateway_codex_upstream_headroom_total counter"]
                for outcome in HEADROOM_HEADER_OUTCOMES:
                    lines.append(f"gateway_codex_upstream_headroom_total{_fmt_labels({'outcome': outcome})} {self.headroom_header_total.get(outcome, 0)}")
            if self.go_declared:
                lines += ["# HELP gateway_opencode_usage_poll_total The Go rail's usage polls by outcome (GW-SESSIONS-CAPACITY §Go account headroom); accepted = the headroom took the reading.",
                          "# TYPE gateway_opencode_usage_poll_total counter"]
                for outcome in GO_POLL_OUTCOMES:
                    lines.append(f"gateway_opencode_usage_poll_total{_fmt_labels({'outcome': outcome})} {self.go_poll_total.get(outcome, 0)}")
            lines += ["# HELP gateway_requests_incomplete_total 2xx answers whose body stopped before its end, by reason.",
                      "# TYPE gateway_requests_incomplete_total counter"]
            for (rail, dialect, reason, traffic), n in sorted(self.incomplete_total.items()):
                lines.append(f"gateway_requests_incomplete_total{_fmt_labels({'rail': rail, 'dialect': dialect, 'reason': reason, 'traffic': traffic})} {n}")
            lines += ["# HELP gateway_strikes_total Strikes written to the store, by class and source (outcome = the consumer, gateway = a transport fact).",
                      "# TYPE gateway_strikes_total counter"]
            for (klass, source), n in sorted(self.strikes_total.items()):
                lines.append(f"gateway_strikes_total{_fmt_labels({'class': klass, 'source': source})} {n}")
            lines += ["# HELP gateway_provider_requests_total Attempts on a (rail, model, provider) cell by how they ended (GW-RAIL-OPENROUTER).",
                      "# TYPE gateway_provider_requests_total counter"]
            for (rail, model, provider, outcome), n in sorted(self.provider_total.items()):
                lines.append(f"gateway_provider_requests_total{_fmt_labels({'rail': rail, 'model': model, 'provider': provider, 'outcome': outcome})} {n}")
            lines += ["# HELP gateway_provider_failovers_total Requests reissued to the next provider before the first byte (GW-RAIL-OPENROUTER).",
                      "# TYPE gateway_provider_failovers_total counter"]
            for (model, frm, to), n in sorted(self.failover_total.items()):
                lines.append(f"gateway_provider_failovers_total{_fmt_labels({'model': model, 'from': frm, 'to': to})} {n}")
            lines += ["# HELP gateway_rail_choice_total Admissions where the tier named one model on two allowed rails, by the rail chosen and why (GW-MODEL-TIERS).",
                      "# TYPE gateway_rail_choice_total counter"]
            for (model, rail, reason), n in sorted(self._rail_choices.items()):
                lines.append(f"gateway_rail_choice_total{_fmt_labels({'model': model, 'rail': rail, 'reason': reason})} {n}")
            if leader:
                lines += ["# HELP gateway_tier_evidence_age_seconds Seconds since the benched set's as_of behind the walked tier derivation (absent: no derivation) (GW-MODEL-TIERS).",
                          "# TYPE gateway_tier_evidence_age_seconds gauge"]
                age = self._tier_evidence_age()
                if age is not None:
                    lines.append(f"gateway_tier_evidence_age_seconds {age:.0f}")
            # Both modes render on every gateway, the inactive one at 0 — a series born at 1 on a fail-open pod
            # would be indistinguishable from one never scraped (GW-METRICS §gateway_db_mode).
            db_mode = self._db_mode()
            lines += ["# HELP gateway_db_mode The store mode the gateway opened at start: 1 for the active mode, 0 for the others (GW-METRICS).",
                      "# TYPE gateway_db_mode gauge"]
            lines += [f"gateway_db_mode{_fmt_labels({'mode': mode})} {1 if db_mode == mode else 0}" for mode in DB_MODES]
            lines += ["# HELP gateway_build_info The release the process started as (the value /healthz answers): 1, set once (GW-METRICS).",
                      "# TYPE gateway_build_info gauge",
                      f"gateway_build_info{_fmt_labels({'release': self._release})} 1"]
            lines += ["# HELP gateway_sessions_reaped_total Sessions released because their pod was gone (GW-SESSIONS-LIVENESS).",
                      "# TYPE gateway_sessions_reaped_total counter"]
            lines += [f"gateway_sessions_reaped_total{_fmt_labels({'rail': rail})} {self.reaped_total.get(rail, 0)}" for rail in RAILS]
            lines += ["# HELP gateway_store_buffer_dropped_total Request rows dropped from the full request buffer during a store outage (GW-STORE-OUTAGE).",
                      "# TYPE gateway_store_buffer_dropped_total counter",
                      f"gateway_store_buffer_dropped_total {self.buffer_dropped_total}"]
            lines += ["# HELP gateway_store_outage 1 while this pod's store does not answer (its outage flag is set), else 0 (GW-STORE-OUTAGE).",
                      "# TYPE gateway_store_outage gauge",
                      f"gateway_store_outage {1 if self._store_outage() else 0}"]
            lines += ["# HELP gateway_credential_probes_total Re-verifications of a rejected rail credential, by outcome.",
                      "# TYPE gateway_credential_probes_total counter"]
            for (rail, outcome), n in sorted(self.probe_total.items()):
                lines.append(f"gateway_credential_probes_total{_fmt_labels({'rail': rail, 'outcome': outcome})} {n}")
            # Every (route, reason) renders, zeros included: the flip's soak reads a flat series, and
            # an absent series cannot be told apart from a scrape that never saw the family.
            lines += ["# HELP gateway_control_plane_unauthenticated_total Control-plane requests without a valid caller token (admitted under observe, refused under enforce).",
                      "# TYPE gateway_control_plane_unauthenticated_total counter"]
            for route in CP_ROUTES:
                for reason in CP_REASONS:
                    n = self.cp_unauth_total.get((route, reason), 0)
                    lines.append(f"gateway_control_plane_unauthenticated_total{_fmt_labels({'route': route, 'reason': reason})} {n}")
        for render in self._extra:
            lines += render(leader)
        return "\n".join(lines) + "\n"


def scopes_source(store, rails: Iterable[str], clock: Callable[[], float]) -> Callable[[], tuple[list, list]]:
    """GW-METRICS §The usage scopes are read: the usage scopes the store holds at scrape time, whichever replica stored them — the
    readings whose reset is still ahead, and the claims on those scopes."""

    def read() -> tuple[list, list]:
        now = clock()
        readings: list = []
        claims: list = []
        for rail in rails:
            live = {sc: v for sc, v in store.scopes_get(rail).items() if v[1] > now}
            readings += [(rail, sc, u, r, al) for sc, (u, r, al) in sorted(live.items())]
            claims += [(rail, m, sc) for m, sc in sorted(store.scope_claims_get(rail).items()) if sc in live]
        return readings, claims

    return read


def subscription_source(store, rails: Iterable[str], rooms: Mapping[str, object | None]) -> Callable[[], list[tuple[str, str | int, float, float]]]:
    """GW-METRICS §Store-derived gauges come from the leader: what the two subscription gauges render, read from the store at scrape time — each
    rail's `utilization_readings` (the anthropic answers' window headers, whichever replica saw them) and each
    headroom engine's stored snapshot (`rooms`: rail → Headroom, the codex and Go readings, whichever replica
    accepted them). A refused report changed no row, so it changes no series."""

    def read() -> list[tuple[str, str | int, float, float]]:
        out: list[tuple[str, str | int, float, float]] = []
        for rail in rails:
            out += [(rail, w, used, reset) for w, (used, reset, _seen) in sorted(store.readings_get(rail).items())]
        for rail, room in rooms.items():
            snap = room.snapshot if room is not None else None
            if snap is not None:
                out += [(rail, w.key, w.used, w.resets_at) for w in snap.windows]
        return out

    return read
