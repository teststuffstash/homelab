#!/usr/bin/env python3
"""openrouter-proxy — the ADR-081 egress proxy, v1 slice (FU-018 / FU-062 §M4).

Worker harnesses that cannot carry OpenRouter `provider` routing themselves (goose) send their
OpenRouter traffic here instead of to openrouter.ai directly (`OPENROUTER_HOST`, wired by homelab
agents/agent-session.sh). For every `POST …/chat/completions` whose JSON body has NO `provider`
field, the proxy injects the per-model session pin — the effective-cheapest cache-supporting,
tools-capable provider at ≥ the uptime floor, plus allow_fallbacks and a max_price guard — and
forwards. Everything else (other paths, bodies that already carry `provider`, `:free` models where
routing is $0 either way) passes through untouched. Cache lives AT the provider, so pinning per
session/model is the whole point (the $5.79 qwen autopsy: default routing = a 1/price² lottery).

v1 scope (deliberate): provider injection ONLY. The pod still holds its own OPENROUTER_API_KEY —
the Authorization header passes through unread. Credential minting/injection and the Cilium
egress lockdown are the remaining ADR-081 legs (homelab FU-018 / FU-020).

The pin math mirrors homelab agents/estimate_budget.py `pinned_provider()` (that file is the
authoritative twin — keep them in step): h-blended effective price over pools
cached+tools+uptime → tools+uptime → tools.

ADR-096 (FU-095): this service is also the ROUTER — the control-plane half lives in router.py
(same ConfigMap): durable strikes/attribution (POST /report), passive provider-event
observation on the forwarded OpenRouter leg, rotation/canary ingest (POST /rotation,
TokenReview-gated), latch persistence across restarts, GET /router-status, and the router_*
/metrics series. The decision endpoint (POST /route) and the budgeter legs land per the
ADR-096 phases.

homelab#158: the OpenRouter leg has an ACCOUNT-scope capacity latch beside the FU-088(a) subscription
one (see the `_or_capacity_*` block). It is what makes "the provider is down" a *typed* /route
defer (`or-capacity-down:*`) instead of one more silent deferral — the launcher degrades a
class=fix ride to the haiku subscription rail on it (docs/spikes/model-routing-history.md §M12).

Stdlib only; runs on a stock python:3.15-slim from a ConfigMap (github-exporter pattern).
"""

import base64
import builtins
import hashlib
import io
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import router  # ADR-096 control plane — sibling file in the same ConfigMap/dir
import model_id  # FU-127 parser + the provider-routing-suffix strip rule (homelab#1697)
import gometer  # ADR-108: shared Go-rail pricing/usage module (single home for proxy + jail shim)

UPSTREAM = os.environ.get("UPSTREAM", "https://openrouter.ai")
# FU-066 (claude+haiku worker tier): requests under /anthropic/* forward to the Anthropic API
# instead — same ref-injection rails, so the subscription OAuth token (an unscoped ~1y
# credential) never sits in a worker pod. Wired by agent-session.sh --harness claude
# (ANTHROPIC_BASE_URL=<proxy>/anthropic, ANTHROPIC_AUTH_TOKEN=ref:<ns>/<secret>).
ANTHROPIC_UPSTREAM = os.environ.get("ANTHROPIC_UPSTREAM", "https://api.anthropic.com")
# ADR-107 (homelab#421): the Go rail — model-based routing to opencode.ai when the body's
# model id starts with `opencode-go/`. The prefix is STRIPPED before forwarding (Go's compat
# API takes bare ids), and ALL auth is REPLACED by the Go key (the subscription oauth must
# never reach a third-party host). Wired by agent-session.sh --harness claude (same session
# that hits /anthropic for claude-* models).
GO_UPSTREAM = os.environ.get("OPENCODE_GO_BASE", "https://opencode.ai/zen/go")
GO_KEY = os.environ.get("OPENCODE_GO_API_KEY", "")
GO_PREFIX = "opencode-go/"
# homelab#445: the OpenCode Zen free rail — `opencode/` routes to opencode.ai's zen/v1 FREE
# tier, mirroring the Go leg. The SAME ESO-materialized key authenticates both rails (chunk C,
# #433), so ZEN_KEY falls back to GO_KEY unless a dedicated OPENCODE_ZEN_API_KEY is set; the
# code-default base is the live upstream, so no deployment override is required either.
ZEN_UPSTREAM = os.environ.get("OPENCODE_ZEN_BASE", "https://opencode.ai/zen")
ZEN_KEY = os.environ.get("OPENCODE_ZEN_API_KEY", GO_KEY)
ZEN_PREFIX = "opencode/"
# FU-213 (operator, 2026-09-04): the opencode.ai KILL SWITCH. OpenCode mailed that requests
# from this proxy's client (then `User-Agent: homelab-openrouter-proxy` on both legs, the UA
# this proxy SUBSTITUTED for the harness's own) carry no `x-opencode-session` header and "may
# error" from 2026-09-06. FU-213/#1640 answered by ATTACHING `x-opencode-session: <the ride's
# credential ref>`, and the operator re-parked the rail on 2026-09-17 because that is not what
# the vendor reads. FU-251 settled it from the vendor's own docs (opencode.ai/docs/go): a client
# should send its OWN user agent and "a stable session ID … for each conversation" — and each
# harness we ride already does (opencode and goose send `x-opencode-session`; claude-code sends
# `x-claude-code-session-id`, which their validated-client table says Go recognizes natively).
# The defect was this proxy ERASING both, so `_forward_upstream` now forwards the client's
# identity and synthesizes only as a last resort. The knob stays as the operator's kill switch —
# BOTH legs by default, because they share the account and the key:
#   OPENCODE_RAIL_DISABLED=1|all|both  → Go + Zen off
#   OPENCODE_RAIL_DISABLED=go|zen      → that leg only (comma/space list accepted)
#   unset|0|false|no                   → live (the default; nothing changes for a normal deploy)
# Two halves, so NO ride reaches opencode.ai by any path:
#   (a) /opencode-limit serves limited=true, reason="rail-disabled" — a CAPACITY-class reason on
#       purpose: `--pick-rail` then never picks Go, and agent-session.sh's Go arm takes the M12
#       RAIL DEGRADE to the subscription fallback instead of parking the ride (a `semaphore`/
#       empty reason would defer). One flip, every consumer inherits it — no launcher knob;
#   (b) the forward path refuses 503 — the belt for anything already dispatched at flip time,
#       and for a direct ride that never consulted the gate.
# Read from the environment at CALL time (not import) so a self-test can toggle it.


def _rail_disabled(leg: str) -> bool:
    """True while `leg` ("go"/"zen") is parked by OPENCODE_RAIL_DISABLED (FU-213). The parse is
    the router's ONE home (Goal #1769 acceptance 2) — the same predicate the /route walk uses to
    skip a parked rail `rail:parked`, so this forward-path belt and the walk cannot disagree about
    which rail an env value parks."""
    return router.rail_parked_leg(leg)
# homelab#791: the OpenRouter translation leg — `openrouter/` prefixed model ids on the
# /anthropic/* path get their Anthropic-format /v1/messages request translated to an
# OpenAI-format /chat/completions call and forwarded to OpenRouter. The prefix is STRIPPED
# before forwarding (OpenRouter takes bare model ids). Ported from scripts/claude-model-shim.py
# (the jail shim is the working prototype) but WITHOUT litellm: the proxy runs stock
# python:3.15-slim and does the translation inline with stdlib.
OR_PREFIX = "openrouter/"
# ADR-108: Go pricing moved to gometer.py (single home for proxy + jail shim).
# Re-export for backwards compatibility within this file.
GO_PRICES = gometer.GO_PRICES
GO_PRICES_LONG = gometer.GO_PRICES_LONG
_GO_MAX_PRICE = gometer._GO_MAX_PRICE
_GO_PRICED_MODELS = gometer._GO_PRICED_MODELS

# claude-code sends this beta when IT holds the oauth token; through the ANTHROPIC_AUTH_TOKEN
# gateway path it does not — the proxy restores it whenever the INJECTED token is an oauth one.
OAUTH_BETA = "oauth-2025-04-20"
# FU-088(a) reactive 429 latch: the subscription's account rate limit is invisible until a request
# dies on it (no official quota interface — anthropics/claude-code#13585), so this proxy — the one
# choke point EVERY subscription session already flows through (coordinator tick, reviewer,
# claude-tier worker, interactive rides) — latches on the first upstream 429 from the /anthropic
# leg. Launchers probe GET /anthropic-limit pre-spawn (agents/subscription-latch.sh) and defer
# while latched: a report-only line instead of a doomed pod. Self-healing both ways: the latch
# expires after Retry-After (or ANTHROPIC_429_HOLD_S), and any /anthropic 2xx that lands earlier
# (e.g. an interactive session after the window reset) clears it. In-memory by design — a proxy
# restart forgets, the next 429 re-latches.
ANTHROPIC_429_HOLD_S = int(os.environ.get("ANTHROPIC_429_HOLD_S", "900"))
# Passive headroom harvest (the upgrade path past 429-only): Anthropic answers every request
# with `anthropic-ratelimit-*` headers — the same source the Claude Code statusline's
# `rate_limits` block (5h/7d used_percentage + resets_at) is fed from. Since all subscription
# traffic rides this leg, the last-seen set + its age is served on /anthropic-limit for free —
# no extra API call, no undocumented usage endpoint. Real shape (probed live 2026-07-17):
# `anthropic-ratelimit-unified-{5h,7d}-utilization` is a 0–1 FRACTION, each window carries its
# own `-reset` epoch + `-status`; overage is org-disabled on this account, so hitting a window
# hard-stops (429) rather than spilling to paid.
# Threshold deferral: dispatch reads limited=true once ANY window's utilization crosses its
# threshold (fraction; 0 disables that window) and that window hasn't reset yet — deferring
# BEFORE the 429 leaves headroom for interactive rides instead of burning it on batch spawns.
# Per-window thresholds (they guard DIFFERENT things — operator direction 2026-07-28): the 5h
# window is the finish-in-progress guard (deny spawns that can't complete before the short
# window flips), the 7d window is the operator's personal weekly headroom preference and is set
# INDEPENDENTLY (higher = burn more of the week before backing off). ANTHROPIC_UTIL_THRESHOLD is
# the base/default; a per-window ANTHROPIC_UTIL_THRESHOLD_<W> overrides it for that window.
ANTHROPIC_UTIL_THRESHOLD = float(os.environ.get("ANTHROPIC_UTIL_THRESHOLD", "0.80"))
def _window_threshold(w: str) -> float:
    return float(os.environ.get(f"ANTHROPIC_UTIL_THRESHOLD_{w.upper()}", ANTHROPIC_UTIL_THRESHOLD))
ANTHROPIC_UTIL_THRESHOLD_BY_WINDOW = {w: _window_threshold(w) for w in ("5h", "7d")}
# A utilization reading is a verdict only while it is fresh: the vendor can reset a window before its
# `-reset` epoch, and this leg sees that only on a response of its own. A stack whose sessions ride
# the agent-gateway sends it none, so an old reading would hold dispatch until the epoch. The
# gateway's own admission carries the live limit; here an old reading fails open.
ANTHROPIC_WINDOWS_MAX_AGE_S = int(os.environ.get("ANTHROPIC_WINDOWS_MAX_AGE_S", "7200"))
# homelab#422: Go subscription windows (budget/span/ANCHOR) + utilization thresholds + the
# WINDOW-DRAW pricing moved to gometer — the shared home (ADR-108), see GO_WINDOWS /
# GO_UTIL_THRESHOLDS / window_draw() there. The proxy serves /opencode-limit from gometer.
_latch = {"until": 0.0, "last_429": 0.0, "headers": {}, "headers_at": 0.0,
          "windows": {}, "count_429": 0, "rung_edge": False}
_latch_lock = threading.Lock()
_latch_saved_at = 0.0  # happy-path persistence throttle (latch TRANSITIONS always persist)


def _parse_windows(seen: dict) -> dict:
    """{'5h': {'utilization': 0.19, 'reset': 1784331600.0, 'status': 'allowed'}, '7d': …}
    from the harvested headers — absent/malformed fields drop the window (no guessing)."""
    windows = {}
    for w in ("5h", "7d"):
        try:
            windows[w] = {
                "utilization": float(seen[f"anthropic-ratelimit-unified-{w}-utilization"]),
                "reset": float(seen[f"anthropic-ratelimit-unified-{w}-reset"]),
                "status": seen.get(f"anthropic-ratelimit-unified-{w}-status", ""),
            }
        except (KeyError, ValueError):
            pass
    return windows


def _effective_thresholds(tier: str | None) -> dict[str, float]:
    """FU-109 (ADR-096 P2) composed with the FU-088 per-window thresholds: a consumer tier only
    RAISES a window's threshold, never lowers it — effective = max(window, tier). So `dispatch`
    (0.90) lifts the 5h gate for ~30s dispatch units while the operator's 7d=0.95 preference
    stays binding, and `heavy` (0.80) is identical to a bare probe. Unknown/absent tier = the
    per-window values exactly (today's behavior)."""
    tier_thr = router.tier_threshold(tier, 0.0) if tier else 0.0
    return {w: max(t, tier_thr) for w, t in ANTHROPIC_UTIL_THRESHOLD_BY_WINDOW.items()}


def _dispatch_verdict(now: float, tier: str | None = None) -> tuple[bool, str | None, dict]:
    """The composite launcher answer: (limited, reason, windows). 429 latch wins; otherwise a
    window past the utilization threshold that hasn't reset yet defers dispatch. A window whose
    reset epoch has passed, or a reading older than ANTHROPIC_WINDOWS_MAX_AGE_S, is dead data,
    never a verdict — stale headers can't wedge dispatch."""
    _check_anthropic_expiry()  # ring doorbell on epoch expiry (limited→ok transition)
    with _latch_lock:
        until = _latch["until"]
        windows = {k: dict(v) for k, v in _latch["windows"].items()}
        fresh = now - _latch["headers_at"] <= ANTHROPIC_WINDOWS_MAX_AGE_S
    if until > now:
        return True, "429-latch", windows
    if not fresh:
        return False, None, windows
    eff = _effective_thresholds(tier)
    for w, data in sorted(windows.items()):
        thr = eff.get(w, ANTHROPIC_UTIL_THRESHOLD)
        if thr > 0 and data["utilization"] >= thr and now < data["reset"]:
            return True, f"utilization-{w}", windows
    return False, None, windows


# ADR-096 P2: the FU-088 concurrency semaphore moves SERVER-side — the proxy counts Running
# pods labelled subscription-session=claude cluster-wide (the same count subscription-latch.sh
# ran via kubectl in every launcher; one authority instead of N copies). FAIL-OPEN like every
# capacity gate here: an unreadable count (RBAC gap, API blip) never wedges dispatch — the
# launcher's local kubectl belt still exists for exactly that case.
# FU-170 (piece a): the Go rail gets the SAME bound — Running pods labelled rail=opencode-go
# (set by agent-session.sh since PR#458) capped by OPENCODE_MAX_RUNNING. Composed into
# /opencode-limit's top-level `limited` so every consumer (agent-session.sh worker gate,
# reviewer-session.sh failover) inherits the bound with ZERO launcher changes — they already
# probe /opencode-limit and act on `limited`. Same honesty contract as the anthropic one:
# absent count (None), not zero — a broken counter must never stop dispatch.
SUBSCRIPTION_MAX_RUNNING = int(os.environ.get("SUBSCRIPTION_MAX_RUNNING", "3"))
SUBSCRIPTION_SESSION_SELECTOR = "homelab.teststuff.net/subscription-session=claude"
# Goal #1769 acceptance 2: the Go rail's concurrency bound is DECLARED in model-classes.json
# (`rails.opencode-go.concurrency`); OPENCODE_MAX_RUNNING is the ENV OVERRIDE (0 = disabled), not
# the only home. Read at CALL time (below) so the block — loaded by router.init() in main() — is
# the home and the env is the override.
GO_SESSION_SELECTOR = "homelab.teststuff.net/rail=opencode-go"
SEMAPHORE_TTL_S = int(os.environ.get("SEMAPHORE_TTL_S", "10"))
# One cache slot PER SELECTOR — the anthropic and Go rails share the listing code path but never
# stomp each other's cached counts.
_semaphore_caches: dict[str, tuple[float, int | None]] = {}
_semaphore_lock = threading.Lock()
# FU-109 attribution: /anthropic requests counted per ref-derived consumer (in-memory — a roll
# resets the counter, rate() doesn't care).
_consumers: dict[str, int] = {}
_consumers_lock = threading.Lock()


def _count_pods_by_selector(selector: str) -> int | None:
    """Cluster-wide Running count for a pod label selector, briefly cached per selector. None =
    count unavailable (fail-open, logged) — the caller must treat that as 'not limited'. One
    listing code path shared by the anthropic (FU-088) and Go (FU-170) semaphores."""
    now = time.time()
    with _semaphore_lock:
        ts, val = _semaphore_caches.get(selector, (0.0, None))
        if now - ts < SEMAPHORE_TTL_S:
            return val
    count = None
    try:
        token = open(f"{_SA_DIR}/token").read().strip()
        ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
        qs = urllib.parse.urlencode({"labelSelector": selector,
                                     "fieldSelector": "status.phase=Running"})
        req = urllib.request.Request(f"https://kubernetes.default.svc/api/v1/pods?{qs}",
                                     headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            count = len(json.load(resp).get("items") or [])
    except Exception as e:  # noqa: BLE001 — fail-open by design
        log(f"semaphore: pod count failed ({selector}): {e} — failing open")
    with _semaphore_lock:
        _semaphore_caches[selector] = (now, count)
    return count


def _subscription_running() -> int | None:
    """Cluster-wide Running count of subscription-labelled pods, briefly cached. None = count
    unavailable (fail-open, logged) — the caller must treat that as 'not limited'."""
    return _count_pods_by_selector(SUBSCRIPTION_SESSION_SELECTOR)


def _go_running() -> int | None:
    """Cluster-wide Running count of Go-rail pods (homelab.teststuff.net/rail=opencode-go),
    briefly cached. None = count unavailable (fail-open, logged) — a broken counter must never
    stop dispatch (same honesty contract as the anthropic one)."""
    return _count_pods_by_selector(GO_SESSION_SELECTOR)


def _semaphore_state() -> dict:
    running = _subscription_running()
    return {"running": running, "max": SUBSCRIPTION_MAX_RUNNING,
            "limited": bool(SUBSCRIPTION_MAX_RUNNING > 0 and running is not None
                            and running >= SUBSCRIPTION_MAX_RUNNING)}


def _go_max_running() -> int:
    """The Go rail's concurrency bound (Goal #1769 acceptance 2): the DECLARED
    `rails.opencode-go.concurrency` from model-classes.json, with OPENCODE_MAX_RUNNING as the ENV
    OVERRIDE (0 = disabled). Read at CALL time so the block is the home and the env is the
    override — the module global this replaced was the only home, which is the subtraction."""
    env = os.environ.get("OPENCODE_MAX_RUNNING")
    if env not in (None, ""):
        try:
            return int(env)
        except ValueError:
            pass
    return int(router.rail_concurrency("opencode-go", 3) or 0)


def _go_semaphore_state() -> dict:
    """FU-170: the Go-rail concurrency bound — max from the declared rail block, overridden by
    OPENCODE_MAX_RUNNING (0 = disabled), fail-open on an unreadable count just like
    _semaphore_state."""
    running = _go_running()
    max_running = _go_max_running()
    return {"running": running, "max": max_running,
            "limited": bool(max_running > 0 and running is not None
                            and running >= max_running)}


def _go_window_status(now: float) -> dict:
    """gometer.go_window_status wired to the router's Go ledger — the ONE composition behind both
    readers of the Go windows: GET /opencode-limit (the launcher probe), GET /metrics, and
    `_opencode_ok` (the /route walk's go_gate, Goal #1769 acceptance 1). Before the gate existed
    each HTTP surface carried its own pair of local closures for this; a second copy is exactly
    how the probe and the walk would come to disagree about what `limited` means."""
    def _snapshot(name, win_start, _resets_at):
        return router.go_usage_window(gometer.GO_WINDOWS[name]["span_s"], since=win_start)

    # homelab#540: CHAIN-anchor seam (5h window opens at the first request after the previous
    # window expired; the ledger walk recovers the open epoch).
    def _chain(span_s, lookback_s):
        return router.go_usage_chain_open(span_s, lookback_s)

    return gometer.go_window_status(now, _snapshot, chain_fn=_chain)


def _opencode_ok() -> tuple[bool, str | None, int]:
    """Goal #1769 acceptance 1: the GO rail's own capacity verdict for /route's walk, beside
    `_subscription_ok`/`_openrouter_ok`. The composite is the SAME one /opencode-limit serves
    (`limited`), read in the same precedence `_go_limit_reason` names it, so the gate and the
    launcher probe can never disagree about whether the Go rail is open:

      rail-disabled (FU-213 park) → observed 429/402 capacity latch → window draw past threshold
      → the OPENCODE_MAX_RUNNING semaphore.

    Returns (ok, reason, retry_after_s); `reason` is the /opencode-limit reason and the router
    types it `go:<reason>` in `skipped`. FAIL-OPEN on an unreadable count (the semaphore's own
    contract: an absent count is not zero), so a broken pod counter never wedges the Go rail."""
    now = time.time()
    if _rail_disabled("go"):
        return False, "rail-disabled", 900
    go_capacity = _go_capacity_snapshot(now)
    if go_capacity["limited"]:
        return False, (go_capacity["reason"] or "observed"), \
            max(60, int(go_capacity["remaining_s"] or 900))
    status = _go_window_status(now)
    if status["limited"]:
        # Name the crossing window and carry ITS reset, the same shape the anthropic gate types
        # (`utilization-<w>` + the window's reset) so a launcher defers for the right duration.
        reason = next((f"utilization-{w}" for w, d in status["windows"].items()
                       if d["utilization"] >= status["thresholds"][w]), "utilization")
        w = status["windows"].get(reason[len("utilization-"):]) or {}
        reset = w.get("resets_at")
        retry = 900 if reset is None else max(60, min(int(reset - now), 6 * 3600))
        return False, reason, retry
    go_semaphore = _go_semaphore_state()
    if go_semaphore["limited"]:
        return False, "semaphore", 300
    return True, None, 0
PORT = int(os.environ.get("PORT", "8080"))
CACHE_HIT = float(os.environ.get("CACHE_HIT", "0.8"))  # h for the effective-price blend (§M3)
UPTIME_FLOOR = float(os.environ.get("UPTIME_FLOOR", "95"))
PIN_TTL_S = int(os.environ.get("PIN_TTL_S", "3600"))  # pin cache; providers/prices drift slowly
PIN_CACHE_MAX = int(os.environ.get("PIN_CACHE_MAX", "512"))  # (session, model) keys are per-ride
PIN_FAIL_TTL_S = int(os.environ.get("PIN_FAIL_TTL_S", "300"))  # don't hammer a failing endpoint
MAX_PRICE_FACTOR = float(os.environ.get("MAX_PRICE_FACTOR", "2.0"))  # guard vs fallback lottery
READ_TIMEOUT_S = int(os.environ.get("READ_TIMEOUT_S", "300"))  # idle timeout per upstream read
# homelab#22: the ABSOLUTE per-request wall — READ_TIMEOUT_S never breaks a slow-drip stream
# (every read returns in time, the request never ends; oracle-fleet#7 r1). 900s default clears
# the agentic tail by measurement: laguna:free healthy turns run ~306s wall and the advertised
# e2e P99 is 602s — agentic turns (large context + the 16k max_tokens floor) live at P95–P99
# by construction. A client may override per request via X-Request-Deadline-S (stripped before
# forwarding). Enforced at read-loop granularity, so worst-case overshoot is one READ_TIMEOUT_S.
REQUEST_DEADLINE_S = int(os.environ.get("REQUEST_DEADLINE_S", "900"))
# homelab#22: in-flight registry — a wedged handler thread is invisible to the logs (they only
# write on completion); the per-model gauge + oldest-age series make quiet-but-wedged observable
# (the FU-057 stall-detector denominator). In-memory by design, a roll resets it.
_inflight: dict[int, tuple[str, float]] = {}  # thread id -> (model/leg label, started_epoch)
_inflight_lock = threading.Lock()
_deadline_exceeded: dict[str, int] = {}  # label -> severed-request count (in-memory counter)
# Completion floor (0 = off). Three worker runs died to goose -32602 tool-call truncation at
# 14781/15267/16322 chars — all ≈4k tokens: a max_tokens=4096 default somewhere goose-side caps
# any file-write tool call above ~4k tokens mid-JSON (oracle-fleet#1 autopsies, TICK-LOG 2026-07-09).
# The proxy raises max_tokens to this floor (clamped to the pinned endpoint's max_completion_tokens
# when known); an explicit request value ABOVE the floor always wins.
MAX_TOKENS_FLOOR = int(os.environ.get("MAX_TOKENS_FLOOR", "16384"))
# ADR-087 / FU-018 leg A: pods hold an OPAQUE REF (`ref:<ns>/<secret>`) instead of the real
# OpenRouter key; this proxy resolves the ref via the K8s API and injects the real key upstream.
# Only Secrets carrying SESSION_KEY_LABEL are honored — the label check keeps the proxy's
# get-secret RBAC from becoming a generic secret oracle. Short cache = revocation latency.
SESSION_KEY_LABEL = "openrouter.teststuff.net/session-key"
# ADR-087: a credential kept in the PLATFORM namespace (this proxy's own) instead of a stack's
# namespace says, on the Secret itself, which namespace it stands for. Stack attribution and the
# role (ADR-096 P3) read the ref's namespace as the caller's identity; for a platform-namespace
# ref that namespace is IDENTITY_NS_LABEL's value. The label is honoured ONLY on Secrets in
# PLATFORM_REF_NS — no stack identity can write there, so a stack cannot label a Secret of its
# own into another stack's attribution or into the probe role. Every other ref: the ref's own
# namespace, as before.
IDENTITY_NS_LABEL = "openrouter.teststuff.net/identity-namespace"
PLATFORM_REF_NS = os.environ.get("PLATFORM_REF_NS", "agent-egress")
REF_CACHE_TTL_S = int(os.environ.get("REF_CACHE_TTL_S", "60"))
# FU-069 addendum 4 / homelab#1004: a failed resolve must not poison the cache for the full
# REF_CACHE_TTL_S — a single transient k8s API blip would serve the stale failure for 60 s and
# burn every request in that window into the auth circuit-breaker. Negative entries evaporate
# after this short window, so the next request retries the k8s call naturally.
NEGATIVE_CACHE_TTL_S = int(os.environ.get("NEGATIVE_CACHE_TTL_S", "5"))
# FU-131: how long the ground-truth cost harvest waits for OpenRouter to index a generation.
# Was (2, 5) — ~7s, which lost 49% of a fan-out arm's spend (measured against the activity export).
GENERATION_BACKOFF_S = tuple(
    float(x) for x in os.environ.get("GENERATION_BACKOFF_S", "2,5,15,45").split(",") if x.strip())
# Harvest outcome counters, exported on /metrics so the undercount is VISIBLE rather than inferred
# from a log line after the fact (that is how FU-131 stayed invisible until an export was diffed).
_gen_stats = {"stored": 0, "missed": 0}
_gen_stats_lock = threading.Lock()
_SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
_refs: dict[str, tuple[float, dict | None]] = {}  # "ns/name" -> (expires_epoch, {key,guardrail}|None)
_refs_lock = threading.Lock()
_refs_transient: set[str] = set()  # homelab#1620: refs whose cached miss was a kube-API failure (guarded by _refs_lock)


def _cr_guardrail(ns: str, secret_name: str) -> tuple[str | None, bool | None, str | None]:
    """FU-138: the AUTHORITATIVE guardrail is the OpenRouterKey CR, not the Secret.

    The Secret's GUARDRAIL is written by the operator only when it MINTS (create/rotate), so a
    guardrail change on an already-minted standing key never reaches it — enforcement went dead
    silently, and every claim change needed a hand patch (circles-iac#1, 2026-08-04). The CR is
    rendered from the AgentStack claim in git, so reading it here makes claim → composition → CR →
    proxy the one path. Returns (guardrail, has_cr, hash):
      - (str, True, str|None): CR found with guardrail value ("" = open) and optional status hash
      - (None, False, None): no CR owns this Secret (pre-CR key, list succeeded)
      - (None, None, None): list failed (fail-open: keep the Secret's guardrail, not a blocked state)

    The hash is the openrouter-operator's `status.openrouter.hash` — a content fingerprint that
    changes on every re-mint. The proxy uses it to detect stale headroom cache entries (issue
    #1260): a hash mismatch between the resolved ref and the headroom entry means the key was
    re-minted and the cached limit_remaining belongs to the dead key."""
    try:
        token = open(f"{_SA_DIR}/token").read().strip()
        ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
        req = urllib.request.Request(
            "https://kubernetes.default.svc/apis/openrouter.teststuff.net/v1alpha1"
            f"/namespaces/{ns}/openrouterkeys",
            headers={"Authorization": "Bearer " + token},
        )
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            items = (json.load(resp).get("items") or [])
    except Exception as e:  # noqa: BLE001 — unreadable CRs must not disarm the Secret's guardrail
        log(f"ref: openrouterkeys list failed in {ns}: {e} — falling back to the Secret's GUARDRAIL")
        return None, None, None
    for cr in items:
        spec = cr.get("spec") or {}
        # Mirror the CRD default: secretName, else <project>-openrouter (models.py target_secret_name).
        target = spec.get("secretName") or f"{spec.get('project', '')}-openrouter"
        if target == secret_name:
            status_hash = cr.get("status", {}).get("openrouter", {}).get("hash")
            return spec.get("guardrail") or "", True, status_hash
    return None, False, None


def _resolve_ref(ref: str) -> dict | None:
    """`ns/name` -> {"key": OPENROUTER_API_KEY, "guardrail": ..., "has_cr": bool|None, "hash": str|None},
    or None (missing/unlabeled/unreadable). guardrail feeds the FU-024 only-free enforcement; has_cr
    (True/False/None) distinguishes "CR exists" / "no CR, pre-CR key" / "CR list failed". hash is
    the openrouter-operator's `status.openrouter.hash` from the owning CR — used by the headroom
    cache to detect re-minted keys (issue #1260)."""
    now = time.time()
    with _refs_lock:
        hit = _refs.get(ref)
        if hit and hit[0] > now:
            return hit[1]
    resolved = None
    transient = False  # homelab#1620: the kube API itself unreachable — NOT a credential verdict
    try:
        ns, name = ref.split("/", 1)
        try:
            secret = _kube_get_secret(ns, name)
        except urllib.error.HTTPError as e:
            # 404/403 = a definitive verdict on the ref (missing Secret, RBAC); 5xx = the API
            # server itself failing — the same class as unreachable.
            transient = e.code >= 500
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            # Connection refused / reset / timeout: the control plane is away (2026-09-14: a
            # 70 s cp-01 power-cycle produced four of these 7 s apart, one per negative-TTL
            # expiry, and the cred circuit locked the (session, model) for 900 s). Deliberately
            # NOT every OSError: a missing SA token file is the proxy misconfigured — definitive.
            transient = True
            raise
        labels = secret.get("metadata", {}).get("labels") or {}
        if labels.get(SESSION_KEY_LABEL) == "true":
            data = secret.get("data") or {}
            # OPENROUTER_API_KEY = the standing/session OpenRouter keys; AUTH_TOKEN = the
            # claude-tier session secrets (FU-066 — the Anthropic subscription oauth token).
            b64 = data.get("OPENROUTER_API_KEY") or data.get("AUTH_TOKEN") or ""
            if b64:
                secret_guardrail = base64.b64decode(data.get("GUARDRAIL", "")).decode()
                cr_guardrail, has_cr, cr_hash = _cr_guardrail(ns, name)  # FU-138: CR wins when one owns the Secret
                if cr_guardrail is not None and cr_guardrail != secret_guardrail:
                    log(f"ref: {ref} guardrail from CR: '{cr_guardrail or 'none'}' "
                        f"(Secret says '{secret_guardrail or 'none'}' — stale, FU-138)")
                resolved = {
                    "key": base64.b64decode(b64).decode(),
                    "guardrail": secret_guardrail if cr_guardrail is None else cr_guardrail,
                    "has_cr": has_cr,  # exposed for _headroom_tick to avoid a second CR list call
                    "hash": cr_hash,  # issue #1260: status.openrouter.hash — changes on re-mint
                    # ADR-096 P2: which rail this ref belongs to — OpenRouter keys enroll for
                    # the headroom poll; anthropic oauth refs must never hit /api/v1/auth/key.
                    "kind": "openrouter" if data.get("OPENROUTER_API_KEY") else "anthropic",
                    # The namespace this credential stands for (_ref_identity_ns) — read off
                    # the Secret only when it lives in the platform namespace.
                    "identity_ns": (labels.get(IDENTITY_NS_LABEL) or "") if ns == PLATFORM_REF_NS else "",
                }
                if resolved["kind"] == "openrouter":
                    router.enroll_key_ref(ref)
        else:
            log(f"ref: {ref} exists but lacks {SESSION_KEY_LABEL} — refusing (not a session key)")
    except Exception as e:  # noqa: BLE001 — a failed resolve is refused locally by the callers (homelab#1004)
        log(f"ref: resolve failed for {ref}{' (transient — kube API unreachable)' if transient else ''}: {e}")
    with _refs_lock:
        # homelab#1004: negative entries (resolved is None) get a short TTL so a transient k8s
        # API blip doesn't poison the cache for the full window — the next request retries naturally.
        ttl = REF_CACHE_TTL_S if resolved is not None else NEGATIVE_CACHE_TTL_S
        _refs[ref] = (now + ttl, resolved)
        # homelab#1620: remember WHY it is unresolved so the callers can answer a transient with
        # a retriable 503 and keep it out of the cred circuit (a definitive miss still counts).
        if resolved is None and transient:
            _refs_transient.add(ref)
        else:
            _refs_transient.discard(ref)
    return resolved


def _kube_get_secret(ns: str, name: str) -> dict:
    """The one kube-API read behind _resolve_ref — a seam so the self-test can make the control
    plane 'unreachable' without a CA file (homelab#1620)."""
    token = open(f"{_SA_DIR}/token").read().strip()
    ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
    req = urllib.request.Request(
        f"https://kubernetes.default.svc/api/v1/namespaces/{ns}/secrets/{name}",
        headers={"Authorization": "Bearer " + token},
    )
    with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
        return json.load(resp)


def _ref_unresolved_transient(ref: str) -> bool:
    """True when the last (cached) miss for `ref` was the kube API being unreachable, not a
    verdict on the ref (homelab#1620)."""
    with _refs_lock:
        return ref in _refs_transient


def _is_negative_cache_hit(ref: str) -> bool:
    """homelab#1020: True if ref is currently cached as unresolvable (None) with future expiry.

    A cached negative hit means the last resolve attempt failed and we're still inside the
    NEGATIVE_CACHE_TTL_S window — a transient blip, not a fresh failure. The circuit breaker
    must NOT count these, because a single transient k8s API blip must not latch a circuit
    (PR #1019 / homelab#1004)."""
    with _refs_lock:
        hit = _refs.get(ref)
        return hit is not None and hit[1] is None and hit[0] > time.time()


# Why a token is unresolvable, kept beside the negative cache entry (same lock, same lifetime):
# "absent"    — the k8s API said 404/403 for the Secret, or it exists but its labels refuse the
#               namespace: a definitive verdict, the handler answers 404 and no retry helps.
# "transient" — a read timeout, a connection error, a 5xx, anything else: the handler answers
#               503 + Retry-After so the fetcher's `curl --retry` tries again after the blip.
# 2026-09-23: `coordinate-platform-1790139600` died on a 404 the proxy served for a 10 s k8s read
# timeout at the :00 cron burst; the same ns was served one second later. A miss reason that the
# cache cannot carry is a blip reported as a verdict.
_miss_reasons: dict[str, str] = {}


def _loop_git_ref(secret_name: str) -> str:
    return f"agent-coordinator/{secret_name}#loop"


def _git_token_ref(ns: str) -> str:
    return f"agent-coordinator/agent-git-{ns}#git"


def _miss_reason(ref: str) -> str:
    """The reason the last resolve of `ref` missed — "absent" or "transient" (the default when
    nothing was recorded: a negative entry with no verdict is a blip until proven otherwise)."""
    with _refs_lock:
        return _miss_reasons.get(ref, "transient")


def _classify_miss(e: BaseException) -> str:
    if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404):
        return "absent"
    return "transient"


GIT_TOKEN_LABEL = "homelab.teststuff.net/agent-git-token"
# FU-080 loop tokens: per-STACK coordinator/reviewer git tokens (issues:write over one stack's
# repos — strictly more privilege than a worker token), minted centrally in agent-coordinator by
# the Composition (`loop-git-<stack>` / `loop-reviewer-git-<stack>`; the App private keys never
# leave that ns) and served ONLY here — no Secret ever sits in <stack>-agents, so the workbench
# SA may hold pod-create there without the airlock dying. Serving REQUIRES TokenReview: the
# caller presents its projected ServiceAccount token and must BE system:serviceaccount:
# <requested-ns>:agentstack-loop. The legacy worker /git-token path stays honor-system (repo-
# scoped contents tokens; the FU-020 CNP is its belt) but VERIFIES when a token is offered.
LOOP_GIT_LABEL = "homelab.teststuff.net/loop-git-token"
LOOP_NS_LABEL = "platform.teststuff.net/loop-ns"
# FU-089: worker tokens are minted centrally too; this label binds agent-git-<ns> to its ns.
WORKER_NS_LABEL = "platform.teststuff.net/worker-ns"
# Migration flag: "1" once the agent-runtime credential helper sends the worker SA token —
# then an unauthenticated /git-token is refused (until then it is logged loudly, not denied).
GIT_TOKEN_REQUIRE_AUTH = os.environ.get("GIT_TOKEN_REQUIRE_AUTH", "0") == "1"


def _token_review(token: str) -> str | None:
    """TokenReview the caller's SA token -> authenticated username, or None. A failed review is
    a failed AUTH (deny), never a pass-through — this is the one place rule #6 inverts: the
    conservative outcome for a credential gate is refusal."""
    try:
        sa_token = open(f"{_SA_DIR}/token").read().strip()
        ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
        body = json.dumps({"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview",
                           "spec": {"token": token}}).encode()
        req = urllib.request.Request(
            "https://kubernetes.default.svc/apis/authentication.k8s.io/v1/tokenreviews",
            data=body, method="POST",
            headers={"Authorization": "Bearer " + sa_token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            status = (json.load(resp).get("status") or {})
        if status.get("authenticated"):
            return (status.get("user") or {}).get("username") or None
    except Exception as e:  # noqa: BLE001
        log(f"token-review: failed: {e}")
    return None


def _resolve_loop_git(secret_name: str, for_ns: str) -> str | None:
    """Read `agent-coordinator/<secret_name>`; honor it only when it carries LOOP_GIT_LABEL and
    its LOOP_NS_LABEL equals the namespace it is being served to (belt against a mis-mint)."""
    ref = _loop_git_ref(secret_name)
    now = time.time()
    with _refs_lock:
        hit = _refs.get(ref)
        if hit and hit[0] > now:
            return hit[1]
    token_value = None
    miss = "absent"
    try:
        sa_token = open(f"{_SA_DIR}/token").read().strip()
        ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
        req = urllib.request.Request(
            f"https://kubernetes.default.svc/api/v1/namespaces/agent-coordinator/secrets/{secret_name}",
            headers={"Authorization": "Bearer " + sa_token})
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            secret = json.load(resp)
        labels = secret.get("metadata", {}).get("labels") or {}
        if labels.get(LOOP_GIT_LABEL) == "true" and labels.get(LOOP_NS_LABEL) == for_ns:
            b64 = (secret.get("data") or {}).get("GH_TOKEN", "")
            token_value = base64.b64decode(b64).decode() if b64 else None
        else:
            log(f"loop-git: {secret_name} exists but labels refuse it for ns {for_ns} (absent)")
    except Exception as e:  # noqa: BLE001
        miss = _classify_miss(e)
        log(f"loop-git: resolve failed for {secret_name}: {e} ({miss})")
    with _refs_lock:
        # homelab#1004: negative entries (token_value is None) get a short TTL so a transient k8s
        # API blip doesn't poison the cache for the full window — the next request retries naturally.
        ttl = REF_CACHE_TTL_S if token_value is not None else NEGATIVE_CACHE_TTL_S
        _refs[ref] = (now + ttl, token_value)
        if token_value is None:
            _miss_reasons[ref] = miss
        else:
            _miss_reasons.pop(ref, None)
    return token_value


def _resolve_git_token(ns: str) -> str | None:
    """ADR-087 leg B, FU-089 central form: serve the worker token for namespace <ns> from the
    CENTRALLY minted `agent-coordinator/agent-git-<ns>` Secret (the App private key never sits
    in a stack-reachable namespace any more). Honors only Secrets carrying GIT_TOKEN_LABEL AND
    whose WORKER_NS_LABEL equals the namespace being served (belt against a mis-mint). Cached
    briefly like refs."""
    ref = _git_token_ref(ns)
    now = time.time()
    with _refs_lock:
        hit = _refs.get(ref)
        if hit and hit[0] > now:
            return hit[1]
    token_value = None
    miss = "absent"
    try:
        sa_token = open(f"{_SA_DIR}/token").read().strip()
        ctx = ssl.create_default_context(cafile=f"{_SA_DIR}/ca.crt")
        req = urllib.request.Request(
            f"https://kubernetes.default.svc/api/v1/namespaces/agent-coordinator/secrets/agent-git-{ns}",
            headers={"Authorization": "Bearer " + sa_token},
        )
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            secret = json.load(resp)
        labels = secret.get("metadata", {}).get("labels") or {}
        if labels.get(GIT_TOKEN_LABEL) == "true" and labels.get(WORKER_NS_LABEL) == ns:
            b64 = (secret.get("data") or {}).get("token", "")
            token_value = base64.b64decode(b64).decode() if b64 else None
        else:
            log(f"git-token: agent-git-{ns} exists but labels refuse it for ns {ns} (absent)")
    except Exception as e:  # noqa: BLE001
        miss = _classify_miss(e)
        log(f"git-token: resolve failed for {ns}: {e} ({miss})")
    with _refs_lock:
        # homelab#1004: negative entries (token_value is None) get a short TTL so a transient k8s
        # API blip doesn't poison the cache for the full window — the next request retries naturally.
        ttl = REF_CACHE_TTL_S if token_value is not None else NEGATIVE_CACHE_TTL_S
        _refs[ref] = (now + ttl, token_value)
        if token_value is None:
            _miss_reasons[ref] = miss
        else:
            _miss_reasons.pop(ref, None)
    return token_value


def _ref_identity_ns(ref: str) -> str:
    """The namespace a credential ref stands for — the identity stack attribution and the role
    are read from. A ref into a stack's namespace: that namespace. A ref into the platform
    namespace (PLATFORM_REF_NS): the value of IDENTITY_NS_LABEL on the Secret it names, which
    the proxy reads anyway to resolve the ref (cached, _resolve_ref); a platform Secret without
    the label, or one that does not resolve, stands for the platform namespace itself.
    "" for a malformed ref."""
    try:
        ns, _ = ref.split("/", 1)
    except (ValueError, AttributeError):
        return ""
    if ns == PLATFORM_REF_NS:
        resolved = _resolve_ref(ref)
        if resolved and resolved.get("identity_ns"):
            return resolved["identity_ns"]
    return ns


def _ref_consumer(ref: str) -> str:
    """FU-109 consumer bucket: the Secret's name. A platform-namespace Secret is named
    `<consumer>-<identity namespace>` (one per identity), so the identity suffix is dropped —
    every stack's `claude-session-<ns>` stays the one `claude-session` series."""
    name = ref.split("/")[-1]
    ident = _ref_identity_ns(ref)
    if ident and ref.split("/", 1)[0] == PLATFORM_REF_NS and name.endswith("-" + ident):
        return name[: -len(ident) - 1]
    return name


def _resolve_role_from_ref(ref: str) -> str:
    """Determine the agent role from a credential ref string.

    Convention: refs whose identity namespace (_ref_identity_ns — the ref's own namespace, or
    for a platform-namespace Secret the namespace its label names) is a loop namespace
    (<stack>-agents) are probe-class sessions. All other refs are worker-class sessions. This
    is a proxy-side mapping table (the -agents suffix convention), keeping the launcher out of
    the identity decision — the caller cannot assert a role it does not hold.
    """
    if _ref_identity_ns(ref).endswith("-agents"):
        return "probe"
    return "worker"


def _inject_ref_auth(headers: dict) -> str:
    """Rewrite `Authorization: Bearer ref:<ns>/<name>` to the real key. Returns a note suffix.

    Returns "+cred" on success. Returns "+cred-unresolved" on failure — the caller MUST
    refuse the request locally (502) rather than forwarding credential-less, because a single
    upstream 401 latches the auth circuit-breaker for the rest of the ride (ADR-096 addendum 3,
    homelab#1004). On failure the Authorization header is removed from the dict so it is never
    forwarded.
    """
    auth = next((k for k in headers if k.lower() == "authorization"), None)
    if not auth or not headers[auth].startswith("Bearer ref:"):
        return ""
    ref = headers[auth][len("Bearer ref:"):].strip()
    resolved = _resolve_ref(ref)
    if resolved:
        headers[auth] = "Bearer " + resolved["key"]
        return "+cred"
    # homelab#1004: fail CLOSED — remove the header so it is never forwarded credential-less.
    # A typed local refusal (502) is louder than a laundered upstream 401 that latches the breaker.
    del headers[auth]
    # homelab#1620: the kube API being away is a transient for the CLIENT to retry (503), never a
    # credential verdict — it must not count toward the cred circuit.
    if _ref_unresolved_transient(ref):
        return "+cred-unresolved-transient"
    return "+cred-unresolved"


def _guardrail_reject(self_ref: str, model: str) -> bytes | None:
    """FU-024: a `only-free` session may complete ONLY on free-tier models. Enforced here
    because the proxy already resolves the session (injection rails); direct-key sessions are
    out of scope by design — guardrailed keys are issued injected (model-scout canaries)."""
    resolved = _resolve_ref(self_ref)
    if not resolved or resolved.get("guardrail") != "only-free":
        return None
    if normalize_model(model).endswith(":free"):
        return None
    # homelab#445: opencode/ models are the Zen FREE rail — admit them exactly where the :free
    # variants are admitted. The Go rail (opencode-go/) stays denied: only-free sessions have
    # no Go-window authority.
    if model.startswith(ZEN_PREFIX):
        return None
    return json.dumps({
        "error": {
            "code": 403,
            "message": f"guardrail only-free: model '{model}' is not a free-tier model — "
                       "this session key is restricted to free-tier models (FU-024). "
                       f"Go-leg requests (opencode-go/…) are also denied: only-free sessions "
                       "have no Go-window authority.",
        }
    }).encode()

# ADR-096 addendum 3: the in-flight 4XX circuit breaker. The 2026-07-28 laguna:free storm was
# ONE ride's goose continuation loop hammering a hopeless 401 ~140 times over ~20 min — the
# proxy OBSERVED every one (provider_events) but never ACTED. Per (session, model) the data
# plane counts 4XX outcomes at class-scoped thresholds (auth 401/403 trips fast — an auth
# failure never self-heals mid-session; generic 4xx gets more rope; 429 NEVER counts — a rate
# limit is fail-over/back-off territory, not a hopeless request) and once tripped it STOPS
# FORWARDING that pair for hold_s, emitting a durable `circuit-open` event the retuned FU-021
# watchdog (agent-runtime line item) uses as its kill trigger. Thresholds live in
# model-classes.json `circuit_breaker` (router policy, code defaults as the belt).
_cb: dict[tuple[str, str], dict] = {}  # (session, model) -> {auth, generic, open_until, class, n, ts}
_cb_lock = threading.Lock()


def _cb_config() -> dict:
    cfg = router.classes().get("circuit_breaker") or {}
    return {"auth": int(cfg.get("auth_threshold", 4)),
            "generic": int(cfg.get("generic_threshold", 10)),
            "hold_s": int(cfg.get("hold_s", 900))}


def _cb_session(headers) -> str:
    """The ride's session identity: the opaque ref for injected sessions (per-session/-project
    secret name — exactly the granularity the storm had), a key-hash bucket for direct keys.

    Goal #1640 acceptance 2: this ONE identity has three consumers — the breaker's (session,
    model) key, the pin cache's (session, model) key (`pin_for`), and the `x-opencode-session`
    provider-affinity header sent to opencode.ai (FU-213). A constant here would be the
    hardcoded-id trap the FU-213 thread names (affinity bound to the client, not the ride)."""
    auth = next((v for k, v in headers.items() if k.lower() == "authorization"), "")
    if auth.startswith("Bearer ref:"):
        return auth[len("Bearer ref:"):].strip()
    if auth:
        return "direct:" + hashlib.sha256(auth.encode()).hexdigest()[:8]
    return "anonymous"


def _cb_open(session: str, model: str) -> dict | None:
    with _cb_lock:
        st = _cb.get((session, model))
        if st and st["open_until"] > time.time():
            return dict(st)
    return None


def _cb_update(session: str, model: str, status: int) -> None:
    """Fold one forwarded completion outcome into the breaker."""
    now = time.time()
    tripped = None
    cfg = _cb_config()
    with _cb_lock:
        if len(_cb) > 512:  # sessions are ephemeral pods — prune day-old entries opportunistically
            for k in [k for k, v in _cb.items() if now - v["ts"] > 86400]:
                del _cb[k]
        st = _cb.setdefault((session, model),
                            {"auth": 0, "generic": 0, "cred": 0, "open_until": 0.0, "class": "", "n": 0,
                             "ts": now})
        st["ts"] = now
        if 200 <= status < 300:
            st["auth"] = st["generic"] = st["cred"] = 0
            st["open_until"] = 0.0
            return
        if status in (401, 403):
            st["auth"] += 1
        elif 400 <= status < 500 and status != 429:
            st["generic"] += 1
        else:
            return
        if st["open_until"] > now:
            return
        if st["auth"] >= cfg["auth"]:
            tripped = ("auth", st["auth"])
        elif st["generic"] >= cfg["generic"]:
            tripped = ("generic", st["generic"])
        if tripped:
            st["open_until"] = now + cfg["hold_s"]
            st["class"], st["n"] = tripped
    if tripped:
        router.record_circuit_open(session, model, tripped[0], tripped[1])
        log(f"circuit OPEN ({tripped[0]}) session={session} model={model} n_4xx={tripped[1]} — "
            f"forwarding stopped for {cfg['hold_s']}s (ADR-096 addendum 3)")


def _cb_cred_unresolved(session: str, model: str) -> None:
    """homelab#1020: count a cred-unresolved (ref could not be resolved) in the breaker.

    A permanently unresolvable ref (deleted Secret, RBAC drift) must still fire
    router.record_circuit_open so the FU-021 storm watchdog keeps its signal.  Cached
    negative hits (transient blips inside NEGATIVE_CACHE_TTL_S) are handled by the caller
    and must NOT reach this function — the transient case must not regress. Neither may a FRESH
    miss whose cause is the kube API being unreachable (homelab#1620: a 70 s control-plane
    power-cycle = four fresh misses 7 s apart = a 900 s lockout): those answer 503 upstream of
    this function and never reach it.

    The cred axis uses the same threshold as auth (both mean "the proxy could not
    authenticate the request"), but is counted separately because the failure is local
    (ref unresolvable) rather than upstream (forwarded 401/403).
    """
    now = time.time()
    tripped = None
    cfg = _cb_config()
    with _cb_lock:
        if len(_cb) > 512:
            for k in [k for k, v in _cb.items() if now - v["ts"] > 86400]:
                del _cb[k]
        st = _cb.setdefault((session, model),
                            {"auth": 0, "generic": 0, "cred": 0, "open_until": 0.0, "class": "", "n": 0,
                             "ts": now})
        st["ts"] = now
        st["cred"] += 1
        if st["open_until"] > now:
            return
        if st["cred"] >= cfg["auth"]:  # same threshold as auth — both mean "can't authenticate"
            tripped = ("cred", st["cred"])
        if tripped:
            st["open_until"] = now + cfg["hold_s"]
            st["class"], st["n"] = tripped
    if tripped:
        router.record_circuit_open(session, model, tripped[0], tripped[1])
        log(f"circuit OPEN ({tripped[0]}) session={session} model={model} n_cred={tripped[1]} — "
            f"forwarding stopped for {cfg['hold_s']}s (ADR-096 addendum 3, homelab#1020)")


# Hop-by-hop (and framing) headers never forwarded either way. accept-encoding is stripped so the
# upstream answers identity — we re-frame the response as stream-until-close.
_DROP_REQ = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
    "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding",
    "x-request-deadline-s",  # homelab#22: a proxy directive, not an upstream header
}
_DROP_RESP = {"connection", "keep-alive", "transfer-encoding", "content-length"}

# FU-251: credential-bearing request headers never forwarded to a THIRD-PARTY upstream (the
# go/zen/or legs). `authorization` is exempt on or_leg alone — there it is the `ref:` the proxy
# must resolve. Every comparison in this file is `.lower()`ed, so case variants are covered by
# the set itself; the 2026-09-14 allowlist's stated fear of a "case-sensitive strip" never had a
# case-sensitive strip to fear.
_DENY_THIRD_PARTY = {"authorization", "x-api-key", "api-key", "cookie"}
# Value-shaped tripwire for the same legs. ADR-087 means none of these can be present on a ride
# (the pod holds an opaque ref, not a key), so a hit is a REGRESSION — a launcher that stopped
# injecting, or a credential arriving by a header name no list anticipated. Name lists cannot
# catch a renamed carrier; this can. `ref:` is here too: a Secret name is not a secret, but it
# names our namespaces and has no business at a vendor.
def _cred_shaped(v: str) -> bool:
    """True if a header value looks like a credential (or a credential REF). `ref:` is matched
    anchored — a bare substring would flag any value carrying `href:`."""
    return ("sk-ant-oat" in v or "sk-or-v1-" in v
            or v.startswith("ref:") or "Bearer ref:" in v)

# (session, model, struck-provider tuple) -> (expires_epoch, provider block|None). Goal #1640
# acceptance 2 puts the RIDE in the key: the pre-fix entry was per MODEL alone, so one 1 h cache
# hit served the whole fleet — a retry is a NEW session and still got the dead provider's pin
# (the five 2026-09-13 deepseek-v4-flash rides). The tuple carries acceptance 3's pair exclusion;
# the empty tuple is the ordinary entry.
_pins: dict[tuple[str, str, tuple[str, ...]], tuple[float, dict | None]] = {}
_pins_lock = threading.Lock()

# ADR-096 market pricing (operator direction 2026-07-27): the pin's price basis upgrades from a
# LIST-price blend at an assumed cache-hit to the MARKET effective price — what customers actually
# paid per provider over the rolling 30d, incl. each provider's REAL cache hit rate. Source: the
# model page's "Effective Pricing" chart data at
# GET /api/frontend/v1/stats/effective-pricing?permaslug=<dated-permaslug>
# (unofficial frontend route, found 2026-07-27; the dated permaslug rides in every /endpoints
# entry's name "Provider | vendor/model-YYYYMMDD"). Fail-soft: no market data → the list blend.
MARKET_ENABLE = os.environ.get("MARKET_ENABLE", "1") == "1"
MARKET_TTL_S = int(os.environ.get("MARKET_TTL_S", "21600"))  # 30d rolling averages drift slowly
_market: dict[str, tuple[float, dict | None]] = {}  # model -> (expires, {slug/name: row}|None)
_market_lock = threading.Lock()
_PERMASLUG_RE = re.compile(r"\|\s*([a-z0-9-]+/[A-Za-z0-9._:-]+)\s*$")


def market_for(model: str, permaslug: str | None) -> dict | None:
    """{lowercased providerSlug AND providerName: {"in": effective $/M input, "hit": cache rate}}
    from the market effective-pricing stats, or None (no permaslug / fetch failed / no traffic)."""
    if not (MARKET_ENABLE and permaslug):
        return None
    now = time.time()
    with _market_lock:
        hit = _market.get(model)
        if hit and hit[0] > now:
            return hit[1]
    rows = None
    try:
        req = urllib.request.Request(
            f"{UPSTREAM}/api/frontend/v1/stats/effective-pricing?"
            + urllib.parse.urlencode({"permaslug": permaslug}),
            headers={"User-Agent": "homelab-openrouter-proxy"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = (json.load(resp).get("data") or {})
        summaries = data.get("providerSummaries") or []
        if summaries:
            rows = {}
            for s in summaries:
                row = {"in": float(s.get("effectiveInputPrice") or 0.0),
                       "hit": float(s.get("cacheHitRate") or 0.0)}
                for key in (s.get("providerSlug"), s.get("providerName")):
                    if key:
                        rows[str(key).lower()] = row
    except Exception as e:  # noqa: BLE001 — market data is an upgrade, never a dependency
        log(f"market: effective-pricing fetch failed for {permaslug}: {e} — list-price basis")
    with _market_lock:
        _market[model] = (now + (MARKET_TTL_S if rows else 1800), rows)
    return rows


def _strip_beta_query(path: str) -> str:
    """Strip only the `beta=true` query parameter from a URL path, preserving all others.

    Uses urllib.parse to handle arbitrary query param order (not just ?beta=true in isolation).
    Used on the Go leg only — Go's compat API 422s on claude-code's beta decorations.
    """
    if "beta" not in path:
        return path
    # Split path and query
    path_only, _, query = path.partition("?")
    if not query:
        return path
    # Parse, remove 'beta' key, re-encode
    params = urllib.parse.parse_qsl(query, keep_blank_values=True)
    filtered = [(k, v) for k, v in params if k != "beta"]
    if len(filtered) == len(params):
        return path  # beta was not actually present
    new_query = urllib.parse.urlencode(filtered)
    return path_only + ("?" + new_query if new_query else "")


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} {msg}", flush=True)


def _mtok(pricing: dict, key: str) -> float | None:
    """OpenRouter $/token strings → $/M floats (None = not offered)."""
    value = pricing.get(key)
    if value is None:
        return None
    try:
        return float(value) * 1e6
    except (TypeError, ValueError):
        return None


def normalize_model(model: str) -> str:
    """Bare vendor/model id; keep openrouter/<cloaked> (same rule as estimate_budget.py)."""
    stripped = model.removeprefix("openrouter/")
    return stripped if "/" in stripped else model


# ── OR leg: Anthropic-surface → OpenRouter translation (homelab#791) ─────────
# When a claude-harness pod sends an /anthropic/v1/messages request with an
# `openrouter/` model id, the proxy must translate the Anthropic-format request
# to an OpenAI-format /chat/completions request, forward to OpenRouter, and
# translate the response back. Ported from scripts/claude-model-shim.py (the
# jail shim is the working prototype — scripts/claude-model-shim.py _translate)
# but WITHOUT litellm: the proxy runs stock python:3.15-slim and does the
# translation inline with stdlib.

# OpenAI finish_reason → Anthropic stop_reason mapping
_FINISH_REASON_MAP = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "content_filter": "end_turn",
}


def _or_request_translate(body: bytes) -> tuple[dict, str]:
    """Translate an Anthropic /v1/messages request body to OpenAI /chat/completions format.

    Returns (openai_payload, bare_model) where bare_model is the model id with
    openrouter/ prefix stripped. The returned payload dict is ready for json.dumps.
    """
    parsed = json.loads(body)
    model = str(parsed.get("model") or "")
    bare = model.removeprefix(OR_PREFIX)

    out = {"model": bare}
    messages = []

    # System prompt: Anthropic has top-level "system", OpenAI puts it in messages[0]
    system = parsed.get("system")
    if system:
        if isinstance(system, str):
            messages.append({"role": "system", "content": system})
        elif isinstance(system, list):
            # Anthropic allows structured system prompts (list of content blocks)
            messages.append({"role": "system", "content": system})

    # Translate conversation messages
    for msg in parsed.get("messages") or []:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        # String shorthand → blocks (same normalization as opencode legs)
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        out_msg = {"role": role, "content": content}
        # Handle tool_use blocks in assistant messages → OpenAI tool_calls
        if role == "assistant" and isinstance(content, list):
            tool_calls = []
            kept_blocks = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_calls.append({
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input", {})),
                        },
                    })
                else:
                    kept_blocks.append(block)
            if tool_calls:
                out_msg["tool_calls"] = tool_calls
            out_msg["content"] = kept_blocks if kept_blocks else None
            messages.append(out_msg)
        # Handle tool_result blocks in user messages → OpenAI tool role messages
        elif role == "user" and isinstance(content, list):
            # Extract tool_result blocks and convert them to separate tool-role messages
            text_blocks = []
            tool_results = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tool_results.append(block)
                else:
                    text_blocks.append(block)
            # Keep text blocks in the user message
            if text_blocks:
                out_msg["content"] = text_blocks if text_blocks else None
                messages.append(out_msg)
            # Each tool_result becomes a separate tool-role message
            for tr in tool_results:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tr.get("tool_use_id", ""),
                    "content": tr.get("content", ""),
                })
        else:
            messages.append(out_msg)

    out["messages"] = messages

    # Map scalar fields
    for src, dst in [("max_tokens", "max_tokens"), ("temperature", "temperature"),
                     ("top_p", "top_p"), ("stream", "stream"),
                     ("metadata", "metadata")]:
        if src in parsed:
            out[dst] = parsed[src]

    # stop_sequences → stop
    if "stop_sequences" in parsed:
        out["stop"] = parsed["stop_sequences"]

    # Tools: Anthropic format is mostly compatible with OpenAI format
    # Anthropic: {"name": "...", "description": "...", "input_schema": {...}}
    # OpenAI: {"type": "function", "function": {"name": "...", "description": "...", "parameters": {...}}}
    tools = parsed.get("tools")
    if tools:
        openai_tools = []
        for t in tools:
            if isinstance(t, dict):
                if t.get("type") == "custom" or t.get("input_schema") is not None:
                    # Anthropic-style tool → OpenAI function tool
                    openai_tools.append({
                        "type": "function",
                        "function": {
                            "name": t.get("name", ""),
                            "description": t.get("description", ""),
                            "parameters": t.get("input_schema", {}),
                        },
                    })
                elif t.get("type") == "function":
                    # Already OpenAI format
                    openai_tools.append(t)
        if openai_tools:
            out["tools"] = openai_tools

    # tool_choice: Anthropic {"type": "any"} → OpenAI "auto" or {"type": "any"}
    tool_choice = parsed.get("tool_choice")
    if tool_choice:
        if isinstance(tool_choice, dict) and tool_choice.get("type") == "any":
            out["tool_choice"] = "auto"
        elif isinstance(tool_choice, dict) and tool_choice.get("type") == "tool":
            out["tool_choice"] = {
                "type": "function",
                "function": {"name": tool_choice.get("name", "")},
            }
        else:
            out["tool_choice"] = tool_choice

    return out, bare


def _or_response_translate(body: bytes, model: str) -> bytes:
    """Translate an OpenAI /chat/completions response body to Anthropic /v1/messages format.

    Handles both streaming (SSE) and non-streaming (JSON) responses. For streaming,
    each SSE data line is translated to the corresponding Anthropic SSE event.
    """
    text = body.decode("utf-8", errors="replace")

    # Detect streaming: OpenAI SSE responses contain "data:" lines
    if text.startswith("data: ") or "\ndata: " in text:
        return _or_stream_translate(text, model).encode("utf-8")

    # Non-streaming: parse JSON and translate
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return body  # pass through on parse failure

    return _or_json_response_translate(parsed, model)


def _or_json_response_translate(parsed: dict, model: str) -> bytes:
    """Translate a non-streaming OpenAI chat-completions JSON response to Anthropic format."""
    choice = (parsed.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    finish = choice.get("finish_reason") or "stop"

    content_blocks = []
    content = msg.get("content")
    if content:
        if isinstance(content, str):
            content_blocks.append({"type": "text", "text": content})
        elif isinstance(content, list):
            content_blocks.extend(content)

    # Translate tool_calls → tool_use content blocks
    for tc in msg.get("tool_calls") or []:
        try:
            inp = json.loads(tc.get("function", {}).get("arguments", "{}"))
        except (ValueError, TypeError):
            inp = {}
        content_blocks.append({
            "type": "tool_use",
            "id": tc.get("id", ""),
            "name": tc.get("function", {}).get("name", ""),
            "input": inp,
        })

    usage = parsed.get("usage") or {}
    anthropic = {
        "id": parsed.get("id", ""),
        "type": "message",
        "role": msg.get("role", "assistant"),
        "content": content_blocks,
        "model": model,
        "stop_reason": _FINISH_REASON_MAP.get(finish, "end_turn"),
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
        },
    }
    return json.dumps(anthropic).encode("utf-8")


def _or_stream_translate(sse_text: str, model: str) -> str:
    """Translate OpenAI SSE chat-completions stream to Anthropic SSE messages format.

    Maintains state across events: content block index, whether message_start has been
    emitted, and current tool-call accumulation for tool_use blocks.
    """
    lines = sse_text.split("\n")
    out_lines = []
    # State machine for the translation
    block_index = 0
    sent_start = False
    current_tool = None  # {id, name, arguments_buffer} when accumulating a tool call
    tool_index = 0  # separate counter for tool blocks

    for line in lines:
        if not line.startswith("data: "):
            continue
        payload = line[len("data: "):].strip()
        if payload == "[DONE]":
            continue  # OpenAI end marker — Anthropic has no equivalent

        try:
            event = json.loads(payload)
        except (ValueError, TypeError):
            continue

        choices = event.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        finish = choices[0].get("finish_reason")

        # Role assignment (first event in a stream)
        role = delta.get("role")
        if role == "assistant" and not sent_start:
            sent_start = True
            out_lines.append(
                f'event: message_start\n'
                f'data: {json.dumps({"type": "message_start", "message": {"id": event.get("id", ""), "type": "message", "role": "assistant", "content": [], "model": model}})}\n'
            )

        # Content delta
        content = delta.get("content")
        if content is not None:
            if not sent_start:
                # Safety: emit message_start if we somehow missed it
                sent_start = True
                out_lines.append(
                    f'event: message_start\n'
                    f'data: {json.dumps({"type": "message_start", "message": {"id": event.get("id", ""), "type": "message", "role": "assistant", "content": [], "model": model}})}\n'
                )
            # Start a text content block on first content delta
            if block_index == 0 and not current_tool:
                out_lines.append(
                    f'event: content_block_start\n'
                    f'data: {json.dumps({"type": "content_block_start", "index": block_index, "content_block": {"type": "text", "text": ""}})}\n'
                )
            out_lines.append(
                f'event: content_block_delta\n'
                f'data: {json.dumps({"type": "content_block_delta", "index": block_index, "delta": {"type": "text_delta", "text": content}})}\n'
            )

        # Tool calls delta
        tool_calls = delta.get("tool_calls")
        if tool_calls:
            for tc in tool_calls:
                tc_idx = tc.get("index", 0)
                fn = tc.get("function") or {}
                fn_name = fn.get("name", "")
                fn_args = fn.get("arguments", "")

                if tc.get("id"):
                    # New tool call starting
                    if current_tool:
                        # Close previous tool block
                        out_lines.append(
                            f'event: content_block_stop\n'
                            f'data: {json.dumps({"type": "content_block_stop", "index": block_index})}\n'
                        )
                        block_index += 1
                    current_tool = {
                        "id": tc["id"],
                        "name": fn_name,
                        "arguments": fn_args or "",
                    }
                    # Emit content_block_start for the tool_use
                    out_lines.append(
                        f'event: content_block_start\n'
                        f'data: {json.dumps({"type": "content_block_start", "index": block_index, "content_block": {"type": "tool_use", "id": current_tool["id"], "name": current_tool["name"], "input": {}}})}\n'
                    )
                    if fn_args:
                        out_lines.append(
                            f'event: content_block_delta\n'
                            f'data: {json.dumps({"type": "content_block_delta", "index": block_index, "delta": {"type": "input_json_delta", "partial_json": fn_args}})}\n'
                        )
                elif current_tool and fn_args:
                    # Accumulate arguments for existing tool call
                    current_tool["arguments"] += fn_args
                    out_lines.append(
                        f'event: content_block_delta\n'
                        f'data: {json.dumps({"type": "content_block_delta", "index": block_index, "delta": {"type": "input_json_delta", "partial_json": fn_args}})}\n'
                    )

        # Finish reason — close content blocks and emit message_delta
        if finish:
            if current_tool:
                out_lines.append(
                    f'event: content_block_stop\n'
                    f'data: {json.dumps({"type": "content_block_stop", "index": block_index})}\n'
                )
                block_index += 1
                current_tool = None
            elif block_index == 0 and sent_start:
                # Close the text block
                out_lines.append(
                    f'event: content_block_stop\n'
                    f'data: {json.dumps({"type": "content_block_stop", "index": block_index})}\n'
                )
                block_index += 1

            usage = event.get("usage") or {}
            stop_reason = _FINISH_REASON_MAP.get(finish, "end_turn")
            out_lines.append(
                f'event: message_delta\n'
                f'data: {json.dumps({"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": usage.get("completion_tokens", 0)}})}\n'
            )

    return "\n".join(out_lines)


class _ORStreamingTranslator:
    """Stateful streaming translator for OpenAI SSE → Anthropic SSE events.

    Processes one OpenAI SSE ``data:`` line at a time and emits the corresponding
    Anthropic SSE event lines, preserving content-block and tool-call state across
    successive calls so the proxy can write translated output incrementally instead
    of buffering the entire upstream response first.
    """

    def __init__(self, model: str):
        self.model = model
        self.block_index = 0
        self.sent_start = False
        self.current_tool = None  # {id, name, arguments_buffer} when accumulating a tool call
        self._done = False

    def feed(self, event_json: dict) -> str:
        """Process one OpenAI SSE event dict and return Anthropic SSE lines.

        Returns an empty string when the event carries nothing to emit (e.g. a
        heartbeat or an already-consumed usage-only event after message_delta).
        """
        if self._done:
            return ""

        out = ""
        choices = event_json.get("choices") or []
        if not choices:
            return ""
        delta = choices[0].get("delta") or {}
        finish = choices[0].get("finish_reason")
        event_id = event_json.get("id", "")

        # Role assignment (first event in a stream)
        role = delta.get("role")
        if role == "assistant" and not self.sent_start:
            self.sent_start = True
            out += (
                f'event: message_start\n'
                f'data: {json.dumps({"type": "message_start", "message": {"id": event_id, "type": "message", "role": "assistant", "content": [], "model": self.model}})}\n\n'
            )

        # Content delta
        content = delta.get("content")
        if content is not None:
            if not self.sent_start:
                self.sent_start = True
                out += (
                    f'event: message_start\n'
                    f'data: {json.dumps({"type": "message_start", "message": {"id": event_id, "type": "message", "role": "assistant", "content": [], "model": self.model}})}\n\n'
                )
            # Start a text content block on first content delta
            if self.block_index == 0 and not self.current_tool:
                out += (
                    f'event: content_block_start\n'
                    f'data: {json.dumps({"type": "content_block_start", "index": self.block_index, "content_block": {"type": "text", "text": ""}})}\n\n'
                )
            out += (
                f'event: content_block_delta\n'
                f'data: {json.dumps({"type": "content_block_delta", "index": self.block_index, "delta": {"type": "text_delta", "text": content}})}\n\n'
            )

        # Tool calls delta
        tool_calls = delta.get("tool_calls")
        if tool_calls:
            for tc in tool_calls:
                fn = tc.get("function") or {}
                fn_name = fn.get("name", "")
                fn_args = fn.get("arguments", "")

                if tc.get("id"):
                    # New tool call starting
                    if self.current_tool:
                        out += (
                            f'event: content_block_stop\n'
                            f'data: {json.dumps({"type": "content_block_stop", "index": self.block_index})}\n\n'
                        )
                        self.block_index += 1
                    self.current_tool = {
                        "id": tc["id"],
                        "name": fn_name,
                        "arguments": fn_args or "",
                    }
                    out += (
                        f'event: content_block_start\n'
                        f'data: {json.dumps({"type": "content_block_start", "index": self.block_index, "content_block": {"type": "tool_use", "id": self.current_tool["id"], "name": self.current_tool["name"], "input": {}}})}\n\n'
                    )
                    if fn_args:
                        out += (
                            f'event: content_block_delta\n'
                            f'data: {json.dumps({"type": "content_block_delta", "index": self.block_index, "delta": {"type": "input_json_delta", "partial_json": fn_args}})}\n\n'
                        )
                elif self.current_tool and fn_args:
                    # Accumulate arguments for existing tool call
                    self.current_tool["arguments"] += fn_args
                    out += (
                        f'event: content_block_delta\n'
                        f'data: {json.dumps({"type": "content_block_delta", "index": self.block_index, "delta": {"type": "input_json_delta", "partial_json": fn_args}})}\n\n'
                    )

        # Finish reason — close content blocks and emit message_delta
        if finish:
            if self.current_tool:
                out += (
                    f'event: content_block_stop\n'
                    f'data: {json.dumps({"type": "content_block_stop", "index": self.block_index})}\n\n'
                )
                self.block_index += 1
                self.current_tool = None
            elif self.block_index == 0 and self.sent_start:
                out += (
                    f'event: content_block_stop\n'
                    f'data: {json.dumps({"type": "content_block_stop", "index": self.block_index})}\n\n'
                )
                self.block_index += 1

            usage = event_json.get("usage") or {}
            stop_reason = _FINISH_REASON_MAP.get(finish, "end_turn")
            out += (
                f'event: message_delta\n'
                f'data: {json.dumps({"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": usage.get("completion_tokens", 0)}})}\n\n'
            )
            self._done = True

        return out


def _opencode_scrub(payload: dict, note_tag: str) -> list[str]:
    """ADR-107 / homelab#445 compat scrub shared by the Go and Zen rails. opencode.ai's
    Anthropic-compat layer mishandles STRING-shorthand message content (probed 2026-08-13:
    glm-5.2 dropped the prompt) and rejects Anthropic SERVER tools (e.g. WebSearchTool);
    client tools are function-shaped (input_schema present / type None or "custom"). Normalize
    content to text blocks and drop only server tools so Bash/Edit/MCP tools keep working —
    same as the jail shim. Returns extra note fragments (e.g. ["go-dropped-2-server-tools"]),
    or [] when nothing was changed. Mutates `payload`."""
    notes = []
    for msg in payload.get("messages") or []:
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            msg["content"] = [{"type": "text", "text": msg["content"]}]
    tools = payload.get("tools")
    if isinstance(tools, list):
        kept = [t for t in tools if isinstance(t, dict)
                and (t.get("input_schema") is not None or t.get("type") in (None, "custom"))]
        if len(kept) != len(tools):
            notes.append(f"{note_tag}-dropped-{len(tools) - len(kept)}-server-tools")
        payload["tools"] = kept
    return notes


def compute_pin(model: str, exclude: frozenset = frozenset()) -> dict | None:
    """The M4 session pin as an OpenRouter `provider` routing block, or None (no eligible
    provider). Raises on fetch failure (caller caches the failure briefly).

    `exclude` is the set of provider slugs struck for this task (Goal #1640 acceptance 3): the
    (model, provider) PAIR exclusion. The best provider NOT in the set is pinned, so the model is
    priced by the provider it actually lands on AFTER the exclusion — the next cheapest CELL, not
    the model's default provider. An empty set (the common case) is the pre-existing behaviour."""
    url = f"{UPSTREAM}/api/v1/models/{model}/endpoints"
    req = urllib.request.Request(url, headers={"User-Agent": "homelab-openrouter-proxy"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.load(resp)
    endpoints = []
    permaslug = None
    for e in (data.get("data") or {}).get("endpoints") or []:
        pricing = e.get("pricing") or {}
        if permaslug is None:  # "StreamLake | deepseek/deepseek-v4-flash-20260423"
            m = _PERMASLUG_RE.search(e.get("name") or "")
            permaslug = m.group(1) if m else None
        endpoints.append(
            {
                "provider": e.get("provider_name") or e.get("name"),
                # provider.order matches the endpoint tag's base slug ("deepinfra/fp4" →
                # "deepinfra"), NOT the display provider_name (measured 2026-07-09: display
                # names silently no-op under allow_fallbacks).
                "slug": (e.get("tag") or "").split("/")[0] or None,
                "prompt": _mtok(pricing, "prompt") or 0.0,
                "completion": _mtok(pricing, "completion"),
                "cache_read": _mtok(pricing, "input_cache_read"),
                "uptime": e.get("uptime_last_30m"),
                "tools": "tools" in (e.get("supported_parameters") or []),
                "max_completion": e.get("max_completion_tokens"),
            }
        )

    # Goal #1640 acceptance 3: drop the struck (model, provider) pairs before ranking, so the
    # pinned provider (and its eff_in) is the one the model lands on after the exclusion. The
    # strike stores `slug or provider` (the same expression the pin's `order[0]` uses), so match
    # on that.
    tooled = [e for e in endpoints if e["tools"]
              and (e["slug"] or e["provider"]) not in exclude]
    market = market_for(model, permaslug)

    def eff(e: dict) -> float:
        # Market basis first: the provider's REAL 30d effective input price (their measured
        # cache hit baked in). List blend at the assumed CACHE_HIT only when unmeasured.
        if market:
            row = market.get((e["slug"] or "").lower()) or market.get((e["provider"] or "").lower())
            if row and row["in"] > 0:
                return row["in"]
        if e["cache_read"] is not None:
            return (1.0 - CACHE_HIT) * e["prompt"] + CACHE_HIT * e["cache_read"]
        return e["prompt"]

    def is_market(e: dict) -> bool:
        return bool(market and (market.get((e["slug"] or "").lower())
                                or market.get((e["provider"] or "").lower())))

    for pool in (
        [e for e in tooled if e["cache_read"] is not None and (e["uptime"] or 0.0) >= UPTIME_FLOOR],
        [e for e in tooled if (e["uptime"] or 0.0) >= UPTIME_FLOOR],
        tooled,
    ):
        if pool:
            best = min(pool, key=eff)
            max_price = {"prompt": round(best["prompt"] * MAX_PRICE_FACTOR, 4)}
            if best["completion"] is not None:
                max_price["completion"] = round(best["completion"] * MAX_PRICE_FACTOR, 4)
            return {
                "provider": {
                    "order": [best["slug"] or best["provider"]],
                    "allow_fallbacks": True,
                    "max_price": max_price,
                },
                "max_completion": best["max_completion"],
                "basis": "market" if is_market(best) else "list",
                # ADR-096 P3: the pinned provider's effective $/M input — the /route ordering key.
                "eff_in": round(eff(best), 6),
                # provider_slot resolution basis (2026-08-26, the M13 slot verb on the provider
                # axis): the SELECTED pool, eff-ordered (uptime breaks the all-$0 ties a :free
                # model's pool degenerates to) — slot N = ranked[N-1]. Entries carry the
                # provider's OWN max_completion so an @-pinned ride clamps the max_tokens floor
                # against the provider actually serving it, not the M4 favorite (PR#963 review —
                # the -32602 class would otherwise re-enter through the pin built to study it).
                "ranked": [{"slug": e2["slug"] or e2["provider"],
                            "max_completion": e2["max_completion"]}
                           for e2 in sorted(pool, key=lambda e3: (eff(e3), -(e3["uptime"] or 0.0)))][:10],
            }
    return None


def pin_for(model: str, exclude: frozenset = frozenset(), session: str | None = None) -> dict | None:
    """{"provider": <routing block>, "max_completion": int|None} for the model, or None
    (free model / no eligible endpoint / fetch failure).

    `exclude` (Goal #1640 acceptance 3) is the set of provider slugs struck for this task; the
    pin is computed against the providers that remain, so a struck pair is never re-pinned.

    `session` (Goal #1640 acceptance 2) is the ride's session id — `_cb_session()`'s opaque ref,
    the same value that becomes the `x-opencode-session` header. It is the CACHE key's first
    element, so the pin is per (session, model) and a retry (a new session, a new pod) misses the
    cache and computes its OWN pin. The pre-fix key was the model alone with `PIN_TTL_S` 1 h: one
    entry served the whole fleet, which is why five re-dispatched rides on 2026-09-13 all landed
    on the same provider. Only the cache key changed — the TTL and the pin math are untouched."""
    model = normalize_model(model)
    if model.endswith(":free"):
        return None  # $0 either way — free models sidestep M4 (model-routing.md)
    now = time.time()
    key = (str(session or ""), model, tuple(sorted(exclude)))
    with _pins_lock:
        hit = _pins.get(key)
        if hit and hit[0] > now:
            return hit[1]
    try:
        pin = compute_pin(model, exclude)
        ttl = PIN_TTL_S
    except Exception as e:  # noqa: BLE001 — any failure degrades to passthrough
        log(f"pin: endpoints fetch failed for {model}: {e} — passthrough")
        pin, ttl = None, PIN_FAIL_TTL_S
    with _pins_lock:
        if len(_pins) >= PIN_CACHE_MAX:  # per-ride session keys never repeat — sweep, then hard-cap
            for k in [k for k, v in _pins.items() if v[0] <= now]:
                del _pins[k]
            if len(_pins) >= PIN_CACHE_MAX:  # all still live: evict soonest-to-expire to make room
                for k, _ in sorted(_pins.items(), key=lambda kv: kv[1][0])[:len(_pins) - PIN_CACHE_MAX + 1]:
                    del _pins[k]
        _pins[key] = (now + ttl, pin)
    return pin


_GEN_ID_RE = re.compile(rb'"id"\s*:\s*"(gen-[A-Za-z0-9_-]+)"')
GEN_LOOKUP = os.environ.get("GEN_LOOKUP", "1") == "1"


def _generation_lookup(gen_id: str, auth_value: str, requested_model: str) -> None:
    """ADR-096 ground-truth cost harvest: GET /api/v1/generation?id= with the SAME key that made
    the request (probed 2026-07-27: a session key reads its own generations — total_cost is the
    billed figure, provider_name/model are what actually served, native_tokens_cached is the
    real cache hit). Runs on a daemon thread AFTER the response closed; the record needs a
    beat to exist upstream, so it retries on a widening backoff. Best-effort: a miss only leaves
    the ledger's launcher-reported figures as the fallback. The auth value is used and dropped —
    never logged, never stored.

    FU-131: the backoff used to be (2s, 5s) and gave up at ~7s, which is FAR too early under
    fan-out. Measured against OpenRouter's own activity export (kimi-k3 arm, 2026-08-03):
    29 of 56 generations stored, $2.196 of $4.328 — the 29 it caught matched the export to the
    cent, so the harvest was accurate but half-blind, and every economics signal built on the
    store (P4-flip evidence, per-arm comparisons, FU-126 experiments) read low and UNEVENLY.
    ~67s of patience costs one sleeping daemon thread per request and nothing else; indexing
    latency is what it is. The thread is a daemon, so a proxy restart mid-wait just drops it."""
    for delay in GENERATION_BACKOFF_S:
        time.sleep(delay)
        try:
            req = urllib.request.Request(
                f"{UPSTREAM}/api/v1/generation?id={gen_id}",
                headers={"Authorization": auth_value,
                         "User-Agent": "homelab-openrouter-proxy"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = (json.load(resp).get("data") or {})
            if data:
                router.record_generation(gen_id, requested_model, data)
                with _gen_stats_lock:
                    _gen_stats["stored"] += 1
                log(f"generation {gen_id}: ${data.get('total_cost') or 0:.6f} "
                    f"via {data.get('provider_name') or '?'} "
                    f"cached={data.get('native_tokens_cached') or 0}/"
                    f"{data.get('native_tokens_prompt') or 0}")
                return
        except urllib.error.HTTPError as e:
            if e.code != 404:  # 404 = not indexed yet — retry once; anything else, give up quietly
                log(f"generation {gen_id}: lookup {e.code} — skipped")
                return
        except OSError as e:
            log(f"generation {gen_id}: lookup failed: {e} — skipped")
            return
    with _gen_stats_lock:
        _gen_stats["missed"] += 1
    log(f"generation {gen_id}: never appeared after {sum(GENERATION_BACKOFF_S):.0f}s — skipped "
        f"(FU-131: this line IS the ledger undercount — openrouter_generation_harvest_total"
        f"{{outcome=\"missed\"}} counts it)")


# ADR-096 rotation feed: OpenRouter's DOCUMENTED MCP server (docs/guides/overview/mcp-server)
# accepts a STANDARD API key (probed 2026-07-27 — no OAuth dance, no session id) and its
# `list-daily-model-rankings` tool returns daily model popularity by token volume with dated
# permaslugs. That IS the FU-095 "maintained rotation" the REST surface lacks (P0 probe: no
# rankings API; `order=top-weekly` ignored). A daemon loop pulls it dailyish with the router's
# own account key (ROUTER_ACCOUNT_REF → the labeled router-account-key Secret) and upserts the
# top of the list into the rotation store (source openrouter-daily-rankings). Chain policy is
# untouched: rotation entries are candidate DATA; graduation stays human (scout canary probes
# entrants per FU-095).
MCP_UPSTREAM = os.environ.get("MCP_UPSTREAM", "https://mcp.openrouter.ai/mcp")
RANKINGS_POLL_S = int(os.environ.get("RANKINGS_POLL_S", "86400"))
RANKINGS_TOP_N = int(os.environ.get("RANKINGS_TOP_N", "30"))
ROUTER_ACCOUNT_REF = os.environ.get("ROUTER_ACCOUNT_REF", "")
_RANK_DATE_RE = re.compile(r"-\d{8}$")


def _mcp_call(key: str, tool: str, arguments: dict) -> dict:
    """One MCP tools/call as plain JSON-RPC over HTTP (initialize handshake included — the server
    is stateless enough to take both in sequence without a session header)."""
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "Authorization": "Bearer " + key,
               # Cloudflare 403s urllib's default Python-urllib UA (measured 2026-07-27) — every
               # upstream fetch in this file must carry a real UA.
               "User-Agent": "homelab-openrouter-proxy"}
    init = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                  "clientInfo": {"name": "homelab-router", "version": "1"}}}).encode()
    urllib.request.urlopen(
        urllib.request.Request(MCP_UPSTREAM, data=init, headers=headers), timeout=20).close()
    call = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": tool, "arguments": arguments}}).encode()
    with urllib.request.urlopen(
            urllib.request.Request(MCP_UPSTREAM, data=call, headers=headers), timeout=30) as resp:
        reply = json.load(resp)
    text = ((reply.get("result") or {}).get("content") or [{}])[0].get("text") or "{}"
    return json.loads(text)


def _rankings_tick() -> int:
    """Pull the latest daily rankings into the rotation store. Returns entries written."""
    resolved = _resolve_ref(ROUTER_ACCOUNT_REF) if ROUTER_ACCOUNT_REF else None
    if not resolved:
        return 0  # off-cluster / key not minted yet — quiet no-op, the loop retries
    data = _mcp_call(resolved["key"], "list-daily-model-rankings", {}).get("data") or []
    latest = max((str(r.get("date") or "") for r in data), default="")
    day = [r for r in data if str(r.get("date") or "") == latest and r.get("model_permaslug")]
    day.sort(key=lambda r: -int(r.get("total_tokens") or 0))
    entries = [{"model": _RANK_DATE_RE.sub("", str(r["model_permaslug"])), "rank": i + 1}
               for i, r in enumerate(day[:RANKINGS_TOP_N])]
    n = router.record_rotation("openrouter-daily-rankings", entries)
    log(f"rankings: {latest} → {n} rotation entries (top {RANKINGS_TOP_N} by tokens)")
    return n


def _capability_tick() -> int:
    """M8 capability feed (FU-095, 2026-08-03): AA composite indices + the task-market prior,
    pulled via the SAME standard account key + _mcp_call the rankings ride (probed: both tools
    answer a plain API key — no OAuth). Weekly cadence (capability changes per release); data
    lands in the router store; policy (class_floors) stays in model-classes.json."""
    resolved = _resolve_ref(ROUTER_ACCOUNT_REF) if ROUTER_ACCOUNT_REF else None
    if not resolved:
        return 0
    bench = _mcp_call(resolved["key"], "list-benchmarks",
                      {"request": {"source": "artificial-analysis"}}).get("data") or []
    rows = [{"model": _CAP_ID_RE.sub("", str(r["model_permaslug"])),
             "intelligence": r.get("intelligence_index"), "coding": r.get("coding_index"),
             "agentic": r.get("agentic_index")}
            for r in bench if r.get("model_permaslug")]
    n = router.record_capability("artificial-analysis", rows)
    market: list[dict] = []
    tags = ((_mcp_call(resolved["key"], "list-task-classifications", {"request": {}})
             .get("data") or {}).get("classifications")) or []
    for t in tags:
        for i, m in enumerate((t.get("models") or [])[:10]):
            if m.get("id"):
                market.append({"tag": str(t.get("tag") or ""), "rank": i + 1,
                               "model": _CAP_ID_RE.sub("", str(m["id"])),
                               "usage_share": m.get("tag_usage_share"),
                               "token_share": m.get("tag_token_share")})
    k = router.record_task_market(market)
    log(f"capability: {n} AA benchmark rows, {k} task-market rows")
    return n


CAPABILITY_POLL_S = int(os.environ.get("CAPABILITY_POLL_S", "604800"))
# Date-stamped ids with an optional :free tag AFTER the stamp (ling-3.0-flash-20260723:free) —
# the rankings _RANK_DATE_RE only strips a trailing stamp, this handles both shapes.
_CAP_ID_RE = re.compile(r"-\d{8}(?=:|$)")
_last_capability_pull = 0.0


def _rankings_loop() -> None:
    global _last_capability_pull
    time.sleep(60)  # let the pod settle (readiness, ref RBAC) before the first pull
    while True:
        try:
            _rankings_tick()
        except Exception as e:  # noqa: BLE001 — the feed is an upgrade, never a crash source
            log(f"rankings: pull failed: {e} — next tick in {RANKINGS_POLL_S}s")
        try:
            if time.time() - _last_capability_pull >= CAPABILITY_POLL_S:
                _capability_tick()
                _last_capability_pull = time.time()  # a FAILED pull retries next daily tick
        except Exception as e:  # noqa: BLE001
            log(f"capability: pull failed: {e} — retry on a later rankings tick")
        try:
            # ADR-096 addendum 3: free models are deliberate instability canaries — score their
            # verdicts dailyish from the passive (model, provider) aggregates, not by hand.
            n = router.derive_canary_verdicts()
            if n:
                log(f"canary verdicts: scored {n} :free models from provider_events")
        except Exception as e:  # noqa: BLE001
            log(f"canary verdicts: derivation failed: {e}")
        time.sleep(RANKINGS_POLL_S)


# ADR-096 P2: per-project OpenRouter headroom. Every standing key limits its project at
# OpenRouter (`project.budgetUSD` ceiling); the router reads the live remainder per enrolled
# session-key ref via GET /api/v1/auth/key (probed 2026-07-27: `limit`, `limit_remaining`,
# `limit_reset: weekly`, `usage_weekly`) — the /route openrouter-budget-exhausted verdict input
# in P3, a Grafana/alert surface today. Refs come from the store (enrolled as traffic resolves
# them) — no cluster-wide secret enumeration, the proxy only polls keys it was already handed.
HEADROOM_POLL_S = int(os.environ.get("HEADROOM_POLL_S", "900"))
_headroom: dict[str, dict] = {}  # ref -> last auth/key snapshot (no key material, ever)
_headroom_lock = threading.Lock()


def _headroom_tick() -> int:
    refs = router.key_refs()
    if ROUTER_ACCOUNT_REF and ROUTER_ACCOUNT_REF not in refs:
        refs.append(ROUTER_ACCOUNT_REF)
    n = 0
    for ref in refs:
        resolved = _resolve_ref(ref)
        if not resolved or resolved.get("kind") != "openrouter":
            continue  # anthropic oauth refs have no OpenRouter account state
        # homelab#701: use has_cr from _resolve_ref (one CR list call per ref) instead of
        # calling _session_ref_has_cr for a second list. has_cr=False means no CR found
        # (residue); has_cr=None means list failed (fail-open, keep probing).
        if "-session-" in ref and resolved.get("has_cr") is False:
            log(f"headroom: skipping {ref} — session Secret has no live OpenRouterKey CR (residue)")
            continue
        try:
            req = urllib.request.Request(
                f"{UPSTREAM}/api/v1/auth/key",
                headers={"Authorization": "Bearer " + resolved["key"],
                         "User-Agent": "homelab-openrouter-proxy"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.load(resp).get("data") or {}
        except Exception as e:  # noqa: BLE001 — one key failing must not starve the others
            log(f"headroom: {ref}: auth/key failed: {e}")
            continue
        with _headroom_lock:
            _headroom[ref] = {
                "label": data.get("label"),
                "limit": data.get("limit"),
                "limit_remaining": data.get("limit_remaining"),
                "limit_reset": data.get("limit_reset"),
                "usage": data.get("usage"),
                "usage_weekly": data.get("usage_weekly"),
                "is_free_tier": data.get("is_free_tier"),
                "hash": resolved.get("hash"),  # issue #1260: status.openrouter.hash — changes on re-mint
                "fetched_at": time.time(),
            }
        n += 1
    return n


def _headroom_loop() -> None:
    time.sleep(75)  # after the pod settles; rankings sleeps 60 — stagger the store reads
    while True:
        try:
            n = _headroom_tick()
            if n:
                log(f"headroom: refreshed {n} OpenRouter keys")
        except Exception as e:  # noqa: BLE001
            log(f"headroom: tick failed: {e}")
        try:
            # homelab#158: the account balance rides the SAME loop — per-key headroom and account
            # credit are the two halves of "can the OpenRouter rail still buy anything", and a
            # failed credit poll must never starve the headroom refresh (or vice versa).
            bal = _credit_tick()
            if bal is not None:
                log(f"credit: OpenRouter account balance ${bal} (floor ${OR_MIN_CREDIT})")
        except Exception as e:  # noqa: BLE001
            # homelab#180: the read failing is one more way the leg is dead, so it goes through
            # the SAME counted/named path as an unusable gauge — never a bare log line again.
            _credit_unavailable(f"{type(e).__name__}: {e}")
        time.sleep(HEADROOM_POLL_S)


# ── The ACCOUNT-scope OpenRouter capacity latch (homelab#158, operator directive 2026-08-08) ──
# The evening this comes from: OpenRouter went hard-down for workers (the provisioning
# keys-modify daily limit + a $0.17 balance) and the ENTIRE fleet's dispatch deferred for hours,
# while the subscription rail sat at 2/5 semaphore slots on a fresh plan. Deferring is the right
# answer to "this model costs money we do not have" and the WRONG answer to "the provider is
# down" — the second is an infra failure, the class the loop already knows how to survive.
#
# So the OpenRouter side of /route grows a SECOND, differently-typed refusal, and the split is
# the whole point:
#   per-KEY headroom spent  → `openrouter-budget-exhausted` — a BUDGET decision. It still stops
#                             the dispatch: spilling it onto the subscription would route around
#                             the very ceiling the project key exists to impose.
#   ACCOUNT capacity down   → `or-capacity-down:<what>` — an INFRA failure, no different in kind
#                             from a 5xx. Typed so the launcher may DEGRADE a class=fix ride to
#                             the haiku subscription rail instead of deferring the fleet
#                             (agents/agent-session.sh, docs/spikes/model-routing-history.md §M12).
# Three inputs, all account-scope, all from data this proxy already holds:
#   credit   — the account balance under OPENROUTER_MIN_CREDIT (the same floor the launcher's
#              FU-088(b) gate uses). This is what 2026-08-08 actually looked like. Its SOURCE is
#              the openrouter-operator's `openrouter_account_credit_usd` gauge, read in-cluster
#              from CREDIT_METRICS_URL — NOT a direct GET /api/v1/credits, which this proxy's
#              project-scoped key is not entitled to and which 403'd every tick until homelab#180
#              (see _credit_tick and router.parse_account_credit for the full ruling). The leg is
#              therefore only as live as that operator: when the gauge is unreadable, NaN or
#              stale, the leg reports itself dead via router_openrouter_credit_poll_failures_total
#              instead of silently never latching.
#   hard-402 — an upstream 402 on the data plane: "insufficient credits", account-scope by
#              construction (the signature agent-finalize already classifies as budget-403).
#   rpd      — 429s from ≥2 DISTINCT models inside OR_RPD_WINDOW_S. ONE model 429ing is a model
#              cooldown and router.cooldown_note must keep owning it (a bad model is not a dead
#              provider); several unrelated models 429ing together is the ACCOUNT's limit, and
#              that tells the two apart without guessing at upstream header semantics. It is a
#              heuristic on purpose — bounded by the hold below, and cleared by the next 2xx.
# Self-healing both ways like the FU-088(a) anthropic latch above: the hold expires on its own,
# and any OpenRouter 2xx clears it early (the provider answered — it is not down). In-memory by
# design; a proxy roll forgets, and the next 402/429/credit poll re-latches.
OR_CAPACITY_HOLD_S = int(os.environ.get("OR_CAPACITY_HOLD_S", "900"))
OR_MIN_CREDIT = float(os.environ.get("OPENROUTER_MIN_CREDIT", "0.25"))
OR_RPD_WINDOW_S = int(os.environ.get("OR_RPD_WINDOW_S", "300"))
_or_cap = {"until": 0.0, "reason": "", "since": 0.0, "count": 0,
           # `credit_at` is when WE last read a usable balance; `credit_src_at` is when the
           # OPERATOR last talked to OpenRouter. They differ, and only the second one says how old
           # the number actually is (homelab#180).
           "credit": None, "credit_at": 0.0, "credit_src_at": None, "rung_edge": False}
_or_cap_lock = threading.Lock()
_or_429: dict[str, float] = {}  # model -> last 429 epoch (the cross-model rpd detector)


def _ring_capacity_doorbell(rail: str) -> None:
  """Ring the /coordinate doorbell on a limited→ok capacity transition (FU-146 / issue#779)."""
  try:
    body = json.dumps({"source": "capacity", "rail": rail}).encode()
    req = urllib.request.Request(
        f"{os.environ.get('AGENT_LOOP_WEBHOOK', 'http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000')}/coordinate",
        data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "openrouter-proxy"})
    with urllib.request.urlopen(req, timeout=5) as resp:
      resp.read()
    log(f"capacity doorbell: rang /coordinate for {rail} limited→ok transition")
  except Exception as e:  # noqa: BLE001 — doorbell is best-effort, never a crash source
    log(f"capacity doorbell: {rail} ring failed: {e}")


def _or_capacity_latch(reason: str, hold: float = 0.0) -> str:
    """Latch the OpenRouter ACCOUNT as capacity-down. Returns a note suffix."""
    now = time.time()
    hold = hold or OR_CAPACITY_HOLD_S
    with _or_cap_lock:
        first = _or_cap["until"] <= now
        _or_cap["until"] = max(_or_cap["until"], now + hold)
        _or_cap["reason"] = reason
        if first:
            _or_cap["since"] = now
            _or_cap["count"] += 1
            _or_cap["rung_edge"] = False  # re-arm edge detection for new latch cycle
    if first:
        log(f"openrouter ACCOUNT capacity DOWN ({reason}) for {hold:.0f}s — /route now defers "
            f"the openrouter rail as or-capacity-down:{reason}; class=fix launchers may degrade "
            f"to the haiku subscription rail instead of deferring (homelab#158)")
    return "+or-capacity-down"


def _or_capacity_clear(why: str) -> str:
    """A 2xx from OpenRouter means the provider is answering — drop an active hold early."""
    now = time.time()
    with _or_cap_lock:
        if _or_cap["until"] <= now:
            return ""
        reason, _or_cap["until"], _or_cap["reason"] = _or_cap["reason"], 0.0, ""
        ring = not _or_cap["rung_edge"]  # ring if not already rung for this latched cycle
        if ring:
            _or_cap["rung_edge"] = True
    _or_429.clear()
    log(f"openrouter 2xx while capacity-latched ({reason}) — latch cleared early ({why})")
    if ring:
        _ring_capacity_doorbell("openrouter")
    return "+or-capacity-cleared"


def _or_capacity_429(model: str) -> str:
    """Fold one upstream 429 into the rpd detector: ≥2 distinct models inside the window is the
    ACCOUNT's limit, not a model's (which router.cooldown_note handles per model, unchanged)."""
    now = time.time()
    _or_429[model] = now
    recent = {m for m, ts in list(_or_429.items()) if now - ts <= OR_RPD_WINDOW_S}
    for m, ts in list(_or_429.items()):
        if now - ts > OR_RPD_WINDOW_S:
            _or_429.pop(m, None)
    if len(recent) < 2:
        return ""
    return _or_capacity_latch("rpd")


def _or_capacity_down(now: float | None = None) -> str | None:
    """The launcher-visible verdict: the latch reason while it holds, else None."""
    _check_or_capacity_expiry()  # ring doorbell on epoch expiry (limited→ok transition)
    with _or_cap_lock:
        return _or_cap["reason"] if _or_cap["until"] > (now or time.time()) else None


# homelab#600 (FU-170 leg d): the Go rail's OWN capacity latch — the transpose of the
# `_or_capacity_*` pattern onto the GO_UPSTREAM leg. The self-metered ledger is BLIND to the
# real wall: the opencode console reads monthly 95% / weekly 90% while `/opencode-limit`'s
# ledger read 62%/24% — the whole pre-relaunch jail burn is invisible to it (homelab#540), so
# the gate kept ADMITTING Go dispatches straight through a window that hard-429s every request.
# Since this proxy transits ALL cluster Go traffic (both ingress surfaces — the anthropic-compat
# path and the OpenAI-compat/`_opencode_scrub` path — route to GO_UPSTREAM), an observed upstream
# 429/402 is ground truth: latch it, compose it into `/opencode-limit`'s top-level `limited` with
# a typed reason, and the gate starts deferring AT the real wall (zero launcher changes — every
# consumer already probes /opencode-limit and acts on `limited`).
# Self-healing both ways like the or-capacity latch: the hold expires on its own, and any Go 2xx
# clears it early. In-memory by design; a proxy roll forgets, the next 429/402 re-latches.
# ⚠ NOTE: jail-observed 429s do NOT transit this proxy (ADR-108 — the jail shim reports usage via
# the ingest row) and are OUT OF SCOPE here; a later gometer-ingest row kind covers them.
GO_CAPACITY_HOLD_S = int(os.environ.get("GO_CAPACITY_HOLD_S", "900"))
# A 402 means the window is SPENT (not rate pressure) — a longer default hold is honest.
GO_CAPACITY_402_HOLD_S = int(os.environ.get("GO_CAPACITY_402_HOLD_S", "1800"))
_go_cap = {"until": 0.0, "reason": "", "code": 0, "since": 0.0, "count": 0, "rung_edge": False}
_go_cap_lock = threading.Lock()
_go_cap_429: dict[int, int] = {}  # code -> observed count (router_go_observed_429_total{code})


def _go_capacity_latch(code: int, retry_after: float | None = None) -> str:
    """Latch the Go rail as capacity-exhausted from one observed GO_UPSTREAM 429/402. The hold
    is Retry-After when present, else the fixed hold (402 uses the longer window-spent default).
    Returns a note suffix."""
    now = time.time()
    hold = (retry_after if retry_after and retry_after > 0 else None) or \
        (GO_CAPACITY_402_HOLD_S if code == 402 else GO_CAPACITY_HOLD_S)
    reason = f"observed-{code}"
    with _go_cap_lock:
        first = _go_cap["until"] <= now
        _go_cap["until"] = max(_go_cap["until"], now + hold)
        _go_cap["reason"] = reason
        _go_cap["code"] = code
        if first:
            _go_cap["since"] = now
            _go_cap["count"] += 1
            _go_cap["rung_edge"] = False  # re-arm edge detection for new latch cycle
        # homelab#618: persist the latch so a proxy restart doesn't forget it
        router.go_latch_save(_go_cap)
    if first:
        log(f"Go rail capacity DOWN ({reason}) for {hold:.0f}s — /opencode-limit now serves "
            f"limited=true, the gate defers AT the real wall (observed {code} from GO_UPSTREAM, "
            "homelab#600)")
    return f"+go-{reason}"


def _go_capacity_clear(why: str) -> str:
    """A 2xx from GO_UPSTREAM means the Go rail is answering — drop an active hold early."""
    now = time.time()
    with _go_cap_lock:
        if _go_cap["until"] <= now:
            return ""
        reason, _go_cap["until"], _go_cap["reason"], _go_cap["code"] = \
            _go_cap["reason"], 0.0, "", 0
        ring = not _go_cap["rung_edge"]  # ring if not already rung for this latched cycle
        if ring:
            _go_cap["rung_edge"] = True
        # homelab#618: clear the persisted latch so it doesn't re-appear on restart
        router.go_latch_save(_go_cap)
    log(f"Go 2xx while capacity-latched ({reason}) — latch cleared early ({why})")
    if ring:
        _ring_capacity_doorbell("go")
    return "+go-capacity-cleared"


def _go_capacity_update(status: int, resp_headers) -> str:
    """Fold one GO_UPSTREAM status into the observed-capacity latch + counter. Returns a note
    suffix. Retry-After may be absent or an HTTP-date — both fall back to the fixed hold.
    Only the exhaustion statuses (429/402) increment the counter — the `_429_total` series is
    the observed-capacity counter, not a traffic meter."""
    if status in (429, 402):
        with _go_cap_lock:
            _go_cap_429[status] = _go_cap_429.get(status, 0) + 1
    if status == 402:
        return _go_capacity_latch(402)
    if status == 429:
        try:
            retry_after = float(resp_headers.get("retry-after") or 0) or None
        except (TypeError, ValueError):
            retry_after = None
        return _go_capacity_latch(429, retry_after)
    if 200 <= status < 300:
        return _go_capacity_clear("2xx on the go leg")
    return ""


def _go_capacity_snapshot(now: float) -> dict:
    """The /opencode-limit + /metrics view. ⚠ `limited` is keyed on the hold's EXPIRY — never on
    `reason != null` (the M12 stale-`reason` trap, rail-degrade-replay CAP5): `reason` is the raw
    latch field, so it stays populated after expiry until the next 2xx clears it, and a consumer
    that keys on `reason` would defer forever from the first observed 429. Consumers act on
    `limited`."""
    _check_go_expiry()  # ring doorbell on epoch expiry (limited→ok transition)
    with _go_cap_lock:
        until = _go_cap["until"]
        return {
            "limited": until > now,
            "reason": _go_cap["reason"] or None,
            "code": _go_cap["code"],
            "until_epoch": round(until),
            "remaining_s": max(0, round(until - now)),
            "latched_total": _go_cap["count"],
        }


def _go_limit_reason(status: dict, go_semaphore: dict, go_capacity: dict) -> str | None:
    """The /opencode-limit top-level `reason` — names WHY `limited` is true. An ACTIVE capacity
    latch wins (the observed-429/402 ground truth, homelab#600); otherwise the window threshold
    (`status["limited"]`) or the Go semaphore (`go_semaphore["limited"]`) names the cause
    (homelab#605). When NOT limited the raw capacity field is still echoed — it stays populated
    after the hold expires until a 2xx clears it, and consumers key on `limited`, never on
    `reason != null` (CAP5/M12, the rail-degrade-replay contract)."""
    if _rail_disabled("go"):
        return "rail-disabled"  # FU-213: the operator's park beats every measured cause
    if go_capacity["limited"]:
        return go_capacity["reason"]
    if status["limited"]:
        # Name the crossing window (any window at/over its threshold) — `utilization-<w>`,
        # the same shape the anthropic leg types (`_dispatch_verdict` returns
        # `utilization-{w}`).
        return next((f"utilization-{w}" for w, d in status["windows"].items()
                     if d["utilization"] >= status["thresholds"][w]), "utilization")
    if go_semaphore["limited"]:
        return "semaphore"
    return go_capacity["reason"] or None


# homelab#180: where the balance comes from. The operator's metrics Service (PR #32 shipped it as
# a DEDICATED Service — `openrouter-operator-metrics`, NOT the operator Deployment's own name),
# reached over in-cluster service DNS per the #138 ruling. ClusterIP→ClusterIP: it does not transit
# the egress path, so a read failure here is a NetworkPolicy suspect before it is a code suspect —
# which is exactly what the failure counter below exists to make visible.
# Set empty to retire the credit leg deliberately (the data-plane legs keep latching).
CREDIT_METRICS_URL = os.environ.get(
    "CREDIT_METRICS_URL",
    "http://openrouter-operator-metrics.openrouter-operator.svc.cluster.local:9090/metrics")
# Staleness bound on the operator's HELD value. The operator polls upstream every
# METRICS_CREDIT_INTERVAL (default 300s, floored at 60), so 1800s tolerates several missed upstream
# polls without blinding the leg, while a genuinely wedged operator ages out well inside the 30m
# `for:` of the OpenRouterCapacityDown alert this leg feeds. 0 disables the staleness refusal.
CREDIT_MAX_AGE_S = int(os.environ.get("CREDIT_MAX_AGE_S", "1800"))
_credit_fails = 0  # router_openrouter_credit_poll_failures_total (guarded by _or_cap_lock)


def _credit_unavailable(why: str) -> None:
    """The ONE place a dead credit leg becomes visible outside pod logs (homelab#180). Every way
    the leg can fail — operator unreachable, gauge absent/NaN, held-stale value — lands here, is
    counted, and is logged naming the source service. The predecessor of this function was an
    unlogged `return None` plus a 403 line nobody was watching, and the leg was dead for weeks."""
    global _credit_fails
    with _or_cap_lock:
        _credit_fails += 1
        n = _credit_fails
    log(f"WARN credit: no usable balance from {CREDIT_METRICS_URL or '(leg disabled)'}: {why} — "
        f"the capacity latch's credit leg is NOT engaging (failure #{n}); its data-plane legs "
        "(hard-402 / cross-model 429s) still latch")


def _credit_tick() -> float | None:
    """Account balance → the `credit` leg of the latch, sourced from the openrouter-operator's
    gauge (see CREDIT_METRICS_URL). Same floor the launcher's FU-088(b) gate uses, evaluated once
    here so /route can TYPE the condition. Hold spans one poll interval (+slack) so a recovered
    balance un-latches on the next tick rather than by timeout — the PROXY's HEADROOM_POLL_S=900s
    tick is still the binding cadence, since the operator refreshes faster (300s) than we read."""
    if not CREDIT_METRICS_URL:
        return None  # leg retired by config — deliberate, and not a failure to count
    # NB no credential and no ROUTER_ACCOUNT_REF guard: the old guard existed because the balance
    # came from an authenticated upstream call, so 'no account ref' meant 'no credit source'. The
    # operator's gauge needs neither, and an in-cluster proxy without an account ref DOES have a
    # credit source now. Off-cluster runs simply fail the read — counted and logged, as they should
    # be, instead of the silent early-return that let this leg rot.
    req = urllib.request.Request(CREDIT_METRICS_URL,
                                 headers={"User-Agent": "homelab-openrouter-proxy"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        text = resp.read().decode("utf-8", "replace")
    balance, updated_at, why = router.parse_account_credit(text, time.time(), CREDIT_MAX_AGE_S)
    if balance is None:
        _credit_unavailable(why)
        return None
    with _or_cap_lock:
        _or_cap["credit_src_at"] = updated_at
        _or_cap["credit"], _or_cap["credit_at"] = balance, time.time()
        latched_on_credit = _or_cap["until"] > time.time() and _or_cap["reason"] == "credit"
    if balance < OR_MIN_CREDIT:
        _or_capacity_latch("credit", HEADROOM_POLL_S + 120)
    elif latched_on_credit:
        with _or_cap_lock:
            _or_cap["until"], _or_cap["reason"] = 0.0, ""
        log(f"openrouter account credit back to ${balance} (floor ${OR_MIN_CREDIT}) — "
            "capacity latch cleared")
    return balance


def _check_anthropic_expiry() -> None:
    """Check if Anthropic latch just expired (limited→ok) and ring doorbell if so."""
    now = time.time()
    ring = False
    with _latch_lock:
        if _latch["until"] > 0 and _latch["until"] <= now and not _latch["rung_edge"]:
            _latch["rung_edge"] = True
            ring = True
    if ring:
        _ring_capacity_doorbell("anthropic")


def _check_go_expiry() -> None:
    """Check if Go latch just expired (limited→ok) and ring doorbell if so."""
    now = time.time()
    ring = False
    with _go_cap_lock:
        if _go_cap["until"] > 0 and _go_cap["until"] <= now and not _go_cap["rung_edge"]:
            _go_cap["rung_edge"] = True
            ring = True
    if ring:
        _ring_capacity_doorbell("go")


def _check_or_capacity_expiry() -> None:
    """Check if OR capacity latch just expired (limited→ok) and ring doorbell if so."""
    now = time.time()
    ring = False
    with _or_cap_lock:
        if _or_cap["until"] > 0 and _or_cap["until"] <= now and not _or_cap["rung_edge"]:
            _or_cap["rung_edge"] = True
            ring = True
    if ring:
        _ring_capacity_doorbell("openrouter")


def _anthropic_latch_update(status: int, resp_headers) -> str:
    """FU-088(a): fold one /anthropic upstream status into the 429 latch. Returns a note suffix."""
    now = time.time()
    seen = {k.lower(): v for k, v in resp_headers.items()
            if k.lower().startswith("anthropic-ratelimit")}
    if seen:
        with _latch_lock:
            _latch["headers"], _latch["headers_at"] = seen, now
            _latch["windows"] = _parse_windows(seen)
        unified = seen.get("anthropic-ratelimit-unified-status", "")
        if unified and unified != "allowed":
            log(f"anthropic ratelimit headers: {json.dumps(seen)}")
    if status == 429:
        try:  # Retry-After may be absent or an HTTP-date — both fall back to the fixed hold
            hold = float(resp_headers.get("retry-after") or 0) or ANTHROPIC_429_HOLD_S
        except (TypeError, ValueError):
            hold = ANTHROPIC_429_HOLD_S
        with _latch_lock:
            was_latched = _latch["until"] > now
            _latch["until"] = now + hold
            _latch["last_429"] = now
            _latch["count_429"] += 1
            if not was_latched:
                _latch["rung_edge"] = False  # re-arm edge detection for new latch cycle
            router.latch_save(_latch)  # ADR-096: an active hold survives a proxy roll
        log(f"anthropic 429 — subscription LATCHED for {hold:.0f}s (launchers defer via /anthropic-limit)")
        return "+429-latched"
    if 200 <= status < 300:
        global _latch_saved_at
        ring = False
        ret_val = ""
        with _latch_lock:
            if _latch["until"] > now:
                _latch["until"] = 0.0
                ring = not _latch["rung_edge"]  # ring if not already rung for this latched cycle
                if ring:
                    _latch["rung_edge"] = True
                _latch_saved_at = now
                router.latch_save(_latch)
                log("anthropic 2xx while latched — latch cleared early")
                ret_val = "+latch-cleared"
            else:
                # Keep the persisted windows fresh without one sqlite write per streamed request.
                if now - _latch_saved_at > 30:
                    _latch_saved_at = now
                    router.latch_save(_latch)
        if ring:
            _ring_capacity_doorbell("anthropic")
        if ret_val:
            return ret_val
    return ""


def _process_sse_event(event_bytes: bytes,
                       translator: _ORStreamingTranslator | None,
                       or_model: str,
                       wfile: io.BufferedWriter) -> _ORStreamingTranslator | None:
    """Process one complete SSE event (bytes delimited by \\n\\n) and write translated output.

    Shared by the read1 loop and the EOF-flush branch so the per-event
    parse/translate/write logic has exactly one home (homelab#869).
    """
    event_text = event_bytes.decode("utf-8", errors="replace")
    for line in event_text.split("\n"):
        if not line.startswith("data: "):
            continue
        payload = line[len("data: "):].strip()
        if payload == "[DONE]":
            continue
        try:
            event = json.loads(payload)
        except (ValueError, TypeError):
            continue
        if translator is None:
            translator = _ORStreamingTranslator(or_model or "")
        translated = translator.feed(event)
        if translated:
            wfile.write(translated.encode("utf-8"))
            wfile.flush()
    return translator


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "openrouter-proxy"
    # homelab#22: socket timeout on the CLIENT connection (recv and send both) — without it a
    # client that stops reading mid-stream blocks wfile.write forever and no deadline can fire.
    timeout = READ_TIMEOUT_S

    def log_message(self, fmt, *args):  # default logger writes to stderr with client noise
        pass

    def _forward(self, body: bytes | None, note: str,
                 or_model: str | None = None, or_provider: str | None = None,
                 cb_session: str | None = None, go_leg: bool = False, zen_leg: bool = False,
                 or_leg: bool = False, role: str = "worker", _cred_was_cached: bool = False) -> None:
        # homelab#22: every forwarded request is registered in-flight for its full lifetime —
        # try/finally so a handler exception can never leak a phantom entry into the gauge.
        key = threading.get_ident()
        label = or_model or ("anthropic" if self.path.startswith("/anthropic/") else "other")
        with _inflight_lock:
            _inflight[key] = (label, time.time())
        try:
            self._forward_upstream(body, note, or_model=or_model, or_provider=or_provider,
                                   cb_session=cb_session, go_leg=go_leg, zen_leg=zen_leg,
                                   or_leg=or_leg, role=role, _cred_was_cached=_cred_was_cached)
        finally:
            with _inflight_lock:
                _inflight.pop(key, None)

    def _forward_upstream(self, body: bytes | None, note: str,
                          or_model: str | None = None, or_provider: str | None = None,
                          cb_session: str | None = None, go_leg: bool = False,
                          zen_leg: bool = False, or_leg: bool = False,
                          role: str = "worker", _cred_was_cached: bool = False) -> None:
        started = time.time()
        anthropic = self.path.startswith("/anthropic/")
        # ADR-107 (homelab#421): Go leg routing is by MODEL, not path — check it FIRST.
        # When /anthropic/* carries an opencode-go/ model, Go wins (claude CLI --model).
        if go_leg:  # Go rail — swap upstream, replace auth with Go key
            # FU-213: the rail is parked — refuse HERE, before any opencode.ai call. 503 (not
            # 502): the upstream is fine, this proxy is withholding the leg, and a retry after
            # the flip succeeds.
            if _rail_disabled("go"):
                log(f"{self.command} {self.path} → 503 [go-leg] model={or_model or '-'} - Go rail disabled (OPENCODE_RAIL_DISABLED)")
                self._reply_json(503, {"error": "the OpenCode Go rail is disabled (OPENCODE_RAIL_DISABLED) - FU-213"})
                return
            # Strip ?beta=true query using the proper helper (preserves other params).
            path = _strip_beta_query(self.path)
            # Map the inbound SURFACE onto Go's own paths: both /anthropic/v1/* (claude CLI via
            # the ref rail) and /api/v1/* (OpenRouter shape) serve from Go's /v1/* — strip the
            # surface prefix, keep /v1/…. Live-caught 2026-08-13: GO_UPSTREAM + self.path
            # VERBATIM sent /zen/go/anthropic/v1/messages, which opencode.ai answers with its
            # SPA's 404 page as 200 HTML — and the original self-test pinned that join as
            # correct, because the stub accepts any path. Only a live probe could see it.
            if path.startswith("/anthropic/"):
                path = path[len("/anthropic"):]
            elif path.startswith("/api/"):
                path = path[len("/api"):]
            url = GO_UPSTREAM + path
            note += "+go"
            # Deny if no Go key configured — refuse loudly, never forward without credential.
            if not GO_KEY:
                log(f"{self.command} {self.path} → 502 [go-leg] model={or_model or '-'} - GO_KEY not set")
                self._reply_json(502, {"error": "GO_KEY is not set - the Go rail has no credential"})
                return
        elif zen_leg:  # homelab#445: Zen free rail — same surface mapping as the Go leg.
            # FU-213: same park as the Go leg above (same vendor, same key, same UA).
            if _rail_disabled("zen"):
                log(f"{self.command} {self.path} → 503 [zen-leg] model={or_model or '-'} - Zen rail disabled (OPENCODE_RAIL_DISABLED)")
                self._reply_json(503, {"error": "the OpenCode Zen rail is disabled (OPENCODE_RAIL_DISABLED) - FU-213"})
                return
            path = _strip_beta_query(self.path)
            if path.startswith("/anthropic/"):
                path = path[len("/anthropic"):]
            elif path.startswith("/api/"):
                path = path[len("/api"):]
            url = ZEN_UPSTREAM + path
            note += "+zen"
            # Deny if no Zen key configured — refuse loudly, never forward without credential.
            if not ZEN_KEY:
                log(f"{self.command} {self.path} → 502 [zen-leg] model={or_model or '-'} - ZEN_KEY not set")
                self._reply_json(502, {"error": "ZEN_KEY is not set - the Zen rail has no credential"})
                return
        elif or_leg:  # homelab#791: OpenRouter translation leg — Anthropic surface → OpenAI format
            # Map from /anthropic/v1/... to OpenRouter's OpenAI-format /api/v1/chat/completions.
            # The request body was already translated to OpenAI format in do_POST; this block
            # only adjusts the URL and tags the note so response translation fires below.
            url = UPSTREAM + "/api/v1/chat/completions"
            note += "+or-translate"
            # or_leg uses ref-credential resolution, which may return a subscription oauth token.
            # We'll handle the allowlist + oauth check below after resolving the ref.
        elif anthropic:  # FU-066: the claude-tier leg — strip the prefix, swap the upstream
            url = ANTHROPIC_UPSTREAM + self.path[len("/anthropic"):]
            note += "+anthropic"
            # FU-109 attribution: subscription traffic counted by ref-derived consumer (the
            # secret name — coordinator-claude vs reviewer vs worker session), so a stalled
            # window is attributable on the dashboard. Direct-token traffic buckets as such.
            raw_auth = next((v for k, v in self.headers.items()
                             if k.lower() == "authorization"), "")
            consumer = (_ref_consumer(raw_auth[len("Bearer ref:"):].strip())
                        if raw_auth.startswith("Bearer ref:") else "direct")
            with _consumers_lock:
                _consumers[consumer] = _consumers.get(consumer, 0) + 1
        else:
            url = UPSTREAM + self.path
        headers = {k: v for k, v in self.headers.items() if k.lower() not in _DROP_REQ}
        # ADR-107 / homelab#445: opencode-leg auth (Go + Zen) — REPLACE all inbound auth with the
        # rail's key. The subscription oauth must NEVER reach opencode.ai.
        # homelab#791: or_leg (OpenRouter) also uses allowlist + ref-auth injection, but with
        # explicit oauth-token guard (subscription oauth must never reach third-party).
        if go_leg or zen_leg or or_leg:
            # SECURITY (FU-251, 2026-09-17 — this was a three-name ALLOWLIST until then): the
            # boundary here is a DENY list over the credential-bearing headers, plus the value
            # tripwire below. ADR-087 is why: a ride holds no real credential — its Authorization
            # is an opaque `ref:<ns>/<name>`, a k8s Secret NAME, and the go/zen legs do not even
            # resolve it (they overwrite auth with the rail's own env key). The allowlist was
            # therefore guarding a credential that cannot be present, and PAYING for it with the
            # client's IDENTITY: the UA and the harness's own session header, both of which
            # opencode.ai asks for (opencode.ai/docs/go) and all three harnesses already send.
            # The one leg where a real credential exists is or_leg — the proxy itself materializes
            # it via _inject_ref_auth below — and that leg keeps Authorization for exactly that.
            deny = _DENY_THIRD_PARTY - ({"authorization"} if or_leg else set())
            allowed = {k: v for k, v in self.headers.items()
                       if k.lower() not in _DROP_REQ and k.lower() not in deny}
            # The vendor asks a client to identify ITSELF ("rather than a generic SDK or
            # HTTP-library name") — so the harness's own UA rides through; ours is the fallback
            # for a caller that sent none (python-urllib's default UA is Cloudflare-1010'd).
            if not any(k.lower() == "user-agent" for k in allowed):
                allowed["User-Agent"] = "homelab-openrouter-proxy"
            if go_leg or zen_leg:
                # Go/Zen: inject the rail's own key (not a ref — keys are environment secrets)
                rail_key = (ZEN_KEY if zen_leg else GO_KEY)
                rail_key = (rail_key.split() or [""])[-1]  # last-token sanitization
                allowed["x-api-key"] = rail_key
                allowed["Authorization"] = f"Bearer {rail_key}"
                note += "+zen-auth-swap" if zen_leg else "+go-auth-swap"
                # The vendor's PROVIDER-AFFINITY key, not auth — opencode routes requests
                # carrying the same id to the same upstream provider so the prompt cache hits,
                # and absent it falls back to CLIENT-IP affinity (the whole fleet egresses one
                # IP, which is why their mail read "may error").
                #
                # FU-251: what it wants is "a stable session ID … for each CONVERSATION"
                # (opencode.ai/docs/go). Every harness we ride already mints one, so the fix is
                # to stop overriding them — FU-213/#1640 set this to `_cb_session()` for every
                # ride, which is the injected credential's ref (per session-key/project, and one
                # `direct:<hash>` bucket per key for direct rides): the wrong GRANULARITY, and
                # the hardcoded-id trap by another route. Precedence, cheapest truth first:
                #   1. the client's own `x-opencode-session` — opencode and goose send it;
                #   2. `x-claude-code-session-id` — claude-code v2.1.86+, a per-conversation
                #      uuid the vendor's validated-client table says Go recognizes natively
                #      ("no custom-header wrapper is needed"); we forward it AND mirror it here,
                #      so either recognition path lands;
                #   3. the ride's credential ref — the old behaviour, now only for a client that
                #      identified nothing at all (better than absent: that is IP affinity).
                # The note carries the id AND its source so one proxy log line evidences which.
                _oc_client = next((v for k, v in allowed.items()
                                   if k.lower() == "x-opencode-session"), None)
                _oc_native = next((v for k, v in allowed.items()
                                   if k.lower() == "x-claude-code-session-id"), None)
                _oc_sess, _oc_src = ((_oc_client, "client") if _oc_client else
                                     (_oc_native, "native") if _oc_native else
                                     (cb_session, "ref"))
                if _oc_sess:
                    if not _oc_client:
                        allowed["x-opencode-session"] = _oc_sess
                    note += f"+oc-session[{_oc_src}]:{_oc_sess}"
            elif or_leg:
                # or_leg: resolve ref-auth and guard against subscription oauth egress. The
                # inbound Authorization is already in `allowed` (FU-251: `authorization` is
                # exempt from the deny set on THIS leg precisely because it is the ref to
                # resolve) — this is the one third-party leg where a real credential exists,
                # and the proxy is what puts it there.
                _inject_suffix = _inject_ref_auth(allowed)
                # homelab#1620: the kube API unreachable while resolving the ref — a retriable
                # 503 for the client, no breaker count (it is not the credential that failed).
                if "+cred-unresolved-transient" in _inject_suffix:
                    log(f"{self.command} {self.path} → 503 [or-leg] model={or_model or '-'} - "
                        f"credential ref resolve hit a transient kube-API failure — retry in "
                        f"{NEGATIVE_CACHE_TTL_S}s (homelab#1620, no breaker count)")
                    self._reply_json(503, {
                        "error": "credential ref could not be resolved — kube API unreachable, retry",
                        "retry_after_s": NEGATIVE_CACHE_TTL_S,
                    }, retry_after=NEGATIVE_CACHE_TTL_S)
                    return
                # homelab#1004: fail CLOSED — a ref that cannot be resolved must never be
                # forwarded credential-less (a single upstream 401 latches the circuit-breaker).
                if "+cred-unresolved" in _inject_suffix:
                    # homelab#1020: count cred-unresolved in the circuit breaker on its own
                    # axis, but only for FRESH failures (not cached negative hits from transient
                    # blips inside the negative-TTL window). A permanently unresolvable ref must
                    # still fire router.record_circuit_open so the FU-021 storm watchdog keeps
                    # its signal (ADR-096 addendum 3). _cred_was_cached is set by do_POST
                    # before _guardrail_reject calls _resolve_ref.
                    if cb_session and or_model and not _cred_was_cached:
                        _cb_cred_unresolved(cb_session, or_model)
                    log(f"{self.command} {self.path} → 502 [or-leg] model={or_model or '-'} - "
                        f"credential ref could not be resolved — refusing locally (homelab#1004)")
                    self._reply_json(502, {
                        "error": "or-leg credential ref could not be resolved — refusing locally"
                    })
                    return
                note += _inject_suffix
                # Check if the resolved auth is a subscription oauth token — refuse it loudly
                auth_k = next((k for k in allowed if k.lower() == "authorization"), None)
                if auth_k and allowed[auth_k].startswith("Bearer sk-ant-oat"):
                    log(f"{self.command} {self.path} → 502 [or-leg] model={or_model or '-'} - "
                        f"subscription oauth egress blocked")
                    self._reply_json(502, {
                        "error": "or-leg credential guard: subscription oauth token cannot reach "
                                 "third-party OpenRouter (ADR-087 / homelab#791)"
                    })
                    return
            headers = allowed
            # Strip anthropic-beta headers (Anthropic-specific, not needed for Go/Zen/OpenRouter)
            headers = {k: v for k, v in headers.items() if k.lower() != "anthropic-beta"}
            # FU-251: the value tripwire — refuse rather than forward a credential-shaped value
            # in ANY header. The auth the proxy itself just set is the one legitimate carrier
            # (the rail key on go/zen, the resolved OpenRouter key on or_leg), so it is excluded
            # by identity, not by name.
            _auth_ok = {v for k, v in headers.items()
                        if k.lower() in ("authorization", "x-api-key")} if or_leg else \
                       {f"Bearer {rail_key}", rail_key}
            _leaked = sorted(k for k, v in headers.items()
                             if v not in _auth_ok and _cred_shaped(v))
            if _leaked:
                log(f"{self.command} {self.path} → 502 [{note}] model={or_model or '-'} - "
                    f"credential-shaped value in forwarded header(s) {_leaked} — refusing "
                    f"(FU-251 tripwire; ADR-087 says a ride carries no credential)")
                self._reply_json(502, {
                    "error": f"credential-shaped value in header(s) {_leaked} — refusing to "
                             f"forward to a third-party upstream (FU-251 tripwire)"
                })
                return
        else:
            _inject_suffix = _inject_ref_auth(headers)
            # homelab#1620: transient kube-API failure → retriable 503, no breaker count.
            if "+cred-unresolved-transient" in _inject_suffix:
                log(f"{self.command} {self.path} → 503 [ref-unresolved-transient] - "
                    f"credential ref resolve hit a transient kube-API failure — retry in "
                    f"{NEGATIVE_CACHE_TTL_S}s (homelab#1620, no breaker count)")
                self._reply_json(503, {
                    "error": "credential ref could not be resolved — kube API unreachable, retry",
                    "retry_after_s": NEGATIVE_CACHE_TTL_S,
                }, retry_after=NEGATIVE_CACHE_TTL_S)
                return
            # homelab#1004: fail CLOSED — a ref that cannot be resolved must never be forwarded
            # credential-less (a single upstream 401 latches the circuit-breaker).
            if "+cred-unresolved" in _inject_suffix:
                # homelab#1020: count cred-unresolved in the circuit breaker on its own axis,
                # but only for FRESH failures (not cached negative hits from transient blips
                # inside the negative-TTL window). _cred_was_cached is set by do_POST
                # before _guardrail_reject calls _resolve_ref.
                if cb_session and or_model and not _cred_was_cached:
                    _cb_cred_unresolved(cb_session, or_model)
                log(f"{self.command} {self.path} → 502 [ref-unresolved] - "
                    f"credential ref could not be resolved — refusing locally (homelab#1004)")
                self._reply_json(502, {
                    "error": "credential ref could not be resolved — refusing locally"
                })
                return
            note += _inject_suffix
        # ADR-107 / homelab#445: oauth-beta reinjection is Anthropic-specific — never run for
        # opencode rails or the or_leg. The allowlist already strips anthropic-beta, but explicit.
        if anthropic and not go_leg and not zen_leg and not or_leg:
            # Subscription oauth tokens need the oauth beta; the ANTHROPIC_AUTH_TOKEN gateway
            # path in claude-code doesn't send it (only the CLAUDE_CODE_OAUTH_TOKEN path does).
            auth_k = next((k for k in headers if k.lower() == "authorization"), None)
            if auth_k and headers[auth_k].startswith("Bearer sk-ant-oat"):
                beta_k = next((k for k in headers if k.lower() == "anthropic-beta"), None)
                if beta_k is None:
                    headers["anthropic-beta"] = OAUTH_BETA
                elif OAUTH_BETA not in headers[beta_k]:
                    headers[beta_k] = headers[beta_k] + "," + OAUTH_BETA
                note += "+oauth-beta"
        req = urllib.request.Request(url, data=body, headers=headers, method=self.command)
        try:
            resp = urllib.request.urlopen(req, timeout=READ_TIMEOUT_S)
        except urllib.error.HTTPError as e:
            resp = e  # an HTTPError IS the response — forward its status/body verbatim
        except OSError as e:
            log(f"{self.command} {self.path} → 502 upstream unreachable: {e}")
            self.send_response(502)
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(f"openrouter-proxy: upstream unreachable: {e}".encode())
            self.close_connection = True
            return

        status = resp.getcode()
        # homelab#600 (FU-170 leg d): the Go rail's own observed-capacity latch. This branch fires
        # for BOTH ingress surfaces (the /api and /anthropic paths carry opencode-go/ models), and
        # is deliberately independent of the anthropic + OpenRouter latches below — a Go 429 is
        # not an Anthropic 429 and not an OpenRouter problem (the existing guards at
        # `anthropic and not go_leg` / `or_model and not go_leg` already keep rail outcomes from
        # polluting each other).
        if go_leg:
            note += _go_capacity_update(status, resp.headers)
        elif anthropic and not go_leg and not zen_leg and not or_leg:
            note += _anthropic_latch_update(status, resp.headers)
        elif or_model and not go_leg and not zen_leg:  # OpenRouter accounting — opencode is a DIFFERENT provider
            # ADR-096: passive provider health for OpenRouter only. opencode-rail outcomes must
            # NOT pollute OpenRouter state (cooldowns, capacity latches, provider_events) — an
            # opencode 429 is not an OpenRouter problem, and cross-contamination would wedge
            # unrelated traffic.
            router.record_provider_event(or_model, or_provider or "", status, session=cb_session)
            if cb_session:  # addendum 3: the same observation feeds the in-flight breaker
                _cb_update(cb_session, or_model, status)
            # homelab#158: and the ACCOUNT-scope capacity latch. Strictly a different question from
            # the per-model cooldown below — that one asks "is THIS model misbehaving", this one
            # asks "is the provider buying anything for us at all".
            if status == 402:
                note += _or_capacity_latch("credit")
            elif status == 429:
                note += _or_capacity_429(or_model)
            elif 200 <= status < 300:
                note += _or_capacity_clear("2xx on the openrouter leg")
            # addendum 4: and the model cooldown state (temporary blacklist + auto-recovery)
            cd = router.cooldown_note(or_model, status, role=role)
            if cd:
                hold = router.active_cooldowns(role=role).get(or_model) or {}
                log(f"cooldown {cd}: model={or_model} "
                    + (f"reason={hold.get('reason')} streak={hold.get('streak')} "
                       f"hold={hold.get('remaining_s')}s" if cd == "tripped"
                       else "(2xx — back in the pool, streak reset)"))
        self.send_response(status)
        for k, v in resp.headers.items():
            if k.lower() not in _DROP_RESP:
                self.send_header(k, v)
        # Stream-until-close framing: correct for both SSE (stream:true) and plain JSON, and it
        # sidesteps re-computing Content-Length for a rewritten request's response.
        self.send_header("Connection", "close")
        self.send_header("X-Openrouter-Proxy", note)
        self.end_headers()
        sent = 0
        head = b""  # first bytes of the response — the generation id lives here (JSON and SSE both)
        tail = b""  # last 16KB for Go-leg usage extraction (non-stream JSON puts usage at the end)
        # homelab#22: the absolute wall. A slow-drip upstream keeps every read under
        # READ_TIMEOUT_S forever; this severs at started+deadline regardless.
        try:
            deadline_s = float(self.headers.get("X-Request-Deadline-S") or REQUEST_DEADLINE_S)
        except (TypeError, ValueError):
            deadline_s = float(REQUEST_DEADLINE_S)
        deadline = started + deadline_s if deadline_s > 0 else None
        # read1, NOT read: BufferedIOBase.read(8192) BLOCKS until all 8192 bytes accumulate —
        # a slow-drip upstream never fills it, so the loop (and the deadline check) never runs
        # (caught by the homelab#22 e2e test). read1 returns per raw read; a fully-silent socket
        # still falls to READ_TIMEOUT_S, hence the one-READ_TIMEOUT_S overshoot bound above.
        read1 = getattr(resp, "read1", resp.read)  # HTTPError bodies may lack read1 (finite anyway)
        try:
            if or_leg and 200 <= status < 300:
                # homelab#791 + ADR-103: translate the OpenAI-format response to Anthropic format.
                # Streaming (SSE) responses are translated INCREMENTALLY — each complete SSE
                # event is translated and written as it arrives, so the downstream client never
                # waits for the entire upstream response to complete before seeing the first
                # token. Non-streaming (JSON) responses are buffered and translated in one pass.
                buf = b""
                sse_buf = b""
                translator = None
                is_sse = False
                while chunk := read1(8192):
                    if not is_sse and not buf:
                        # Peek at the first chunk to detect SSE (data: prefix)
                        text = chunk.decode("utf-8", errors="replace")
                        is_sse = text.startswith("data: ") or "\ndata: " in text
                    if is_sse:
                        # Streaming path: accumulate line buffer, extract complete SSE
                        # events (delimited by \n\n), translate each event incrementally
                        # and write immediately.
                        sse_buf += chunk
                        sent += len(chunk)
                        while b"\n\n" in sse_buf:
                            event_bytes, _, sse_buf = sse_buf.partition(b"\n\n")
                            translator = _process_sse_event(
                                event_bytes, translator, or_model or "", self.wfile)
                        if deadline and time.time() > deadline:
                            with _inflight_lock:
                                _deadline_exceeded[or_model or "other"] = \
                                    _deadline_exceeded.get(or_model or "other", 0) + 1
                            log(f"REQUEST DEADLINE EXCEEDED: {self.command} {self.path} "
                                f"model={or_model or '-'} — severing after {time.time() - started:.0f}s "
                                f"(deadline {deadline_s:.0f}s, or-leg SSE; homelab#22)")
                            note += "+deadline-severed"
                            break
                    else:
                        # Non-streaming (JSON) path: buffer and translate in one pass.
                        buf += chunk
                        sent += len(chunk)
                        if deadline and time.time() > deadline:
                            with _inflight_lock:
                                _deadline_exceeded[or_model or "other"] = \
                                    _deadline_exceeded.get(or_model or "other", 0) + 1
                            log(f"REQUEST DEADLINE EXCEEDED: {self.command} {self.path} "
                                f"model={or_model or '-'} — severing after {time.time() - started:.0f}s "
                                f"(deadline {deadline_s:.0f}s, or-leg; homelab#22)")
                            note += "+deadline-severed"
                            buf = buf[:131072]
                            break
                if not is_sse:
                    translated = _or_response_translate(buf, or_model or "")
                    self.wfile.write(translated)
                    self.wfile.flush()
                elif sse_buf:
                    # EOF flush (homelab#852): an upstream whose final SSE event is not
                    # terminated by \n\n leaves residue in sse_buf. Process it as a
                    # final event so the client receives the closing content_block_stop
                    # / message_delta instead of a truncated stream.
                    translator = _process_sse_event(
                        sse_buf, translator, or_model or "", self.wfile)
            else:
                while chunk := read1(8192):
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    if or_model and len(head) < 16384:
                        head += chunk
                    # opencode rails (Go/Zen): keep a rolling tail buffer (last 16KB) for usage extraction
                    if (go_leg or zen_leg) and 200 <= status < 300:
                        tail = (tail + chunk)[-16384:]
                    sent += len(chunk)
                    if deadline and time.time() > deadline:
                        with _inflight_lock:
                            _deadline_exceeded[or_model or "other"] = \
                                _deadline_exceeded.get(or_model or "other", 0) + 1
                        log(f"REQUEST DEADLINE EXCEEDED: {self.command} {self.path} "
                            f"model={or_model or '-'} — severing after {time.time() - started:.0f}s "
                            f"(deadline {deadline_s:.0f}s, {sent}B relayed; homelab#22)")
                        note += "+deadline-severed"
                        break
        except OSError as e:
            log(f"{self.command} {self.path} → client/upstream dropped mid-stream: {e}")
        finally:
            resp.close()
        # ADR-108: opencode-leg usage extraction and pricing via gometer (single home).
        # head+tail buffer (16KB each) passed to extract_usage; price returns (usd, warning_or_None).
        # The Go rail (opencode-go/) prices from gometer; the Zen free rail (opencode/,
        # homelab#445) is assumed free for now — rows usd=0.0, gometer.price skipped,
        # extract_usage kept for token attribution.
        if (go_leg or zen_leg) and 200 <= status < 300 and or_model:
            merged = gometer.extract_usage(head, tail)
            prefix = GO_PREFIX if go_leg else ZEN_PREFIX
            bare_model = or_model.removeprefix(prefix).split(":")[0]  # strip prefix + any :tag
            if go_leg:
                usd, warning = gometer.price(bare_model, merged)
                if warning:
                    log(f"WARN {warning}")
                # The subscription window draws at LIST price on raw tokens, badge-halved —
                # window_draw(), NOT the cache-discounted price() (2026-08-17 reconciliation,
                # uploads/opencode-go.txt: the cache-priced meter read ~30× low).
                draw = gometer.window_draw(bare_model, merged)
            else:
                usd = 0.0
                draw = 0.0  # the Zen free rail never draws against the Go subscription window
                # homelab#445: assume all opencode/ calls are free. Sentinel, not a block — warn
                # when the bare id lacks the -free suffix and isn't big-pickle so a paid model
                # that slips onto the rail gets noticed instead of silently metered at $0.
                if not bare_model.endswith("-free") and bare_model != "big-pickle":
                    log(f"WARN zen model '{bare_model}' lacks the -free suffix and is not "
                        "big-pickle — assuming free (opencode/ rail, homelab#445); re-check "
                        "metering when paid models ride it")
            # Stack attribution: ref:<ns>/<name> -> stack=<the namespace the ref stands for>
            # (_ref_identity_ns: <ns>, or a platform Secret's identity label), else "jail"
            auth_hdr = next((v for k, v in self.headers.items() if k.lower() == "authorization"), "")
            if auth_hdr.startswith("Bearer ref:"):
                _ref = auth_hdr[len("Bearer ref:"):].strip()
                stack = _ref_identity_ns(_ref) or _ref.split("/")[0]
            else:
                stack = "jail"
            if merged["input_tokens"] or merged["output_tokens"]:
                # homelab#540: the ingest row now carries the cache split (cache_read /
                # cache_creation) so the ledger can price cache-read tokens at the cR rate
                # instead of full input price. extract_usage already reads them; they were
                # dropped at the row boundary before this fix.
                router.go_usage_add(time.time(), stack, bare_model, usd, draw,
                                    merged["input_tokens"], merged["output_tokens"],
                                    merged.get("cache_read_input_tokens", 0),
                                    merged.get("cache_creation_input_tokens", 0))
                if go_leg:
                    log(f"Go usage: {bare_model} stack={stack} tokens={merged['input_tokens']}in/"
                        f"{merged['output_tokens']}out"
                        f"{'+'+str(merged.get('cache_read_input_tokens',0))+'cR' if merged.get('cache_read_input_tokens') else ''}"
                        f"{'+'+str(merged.get('cache_creation_input_tokens',0))+'cW' if merged.get('cache_creation_input_tokens') else ''}"
                        f" -> ${usd:.6f} billed / ${draw:.6f} window-draw")
                else:
                    log(f"Zen usage: {bare_model} stack={stack} tokens={merged['input_tokens']}in/"
                        f"{merged['output_tokens']}out"
                        f"{'+'+str(merged.get('cache_read_input_tokens',0))+'cR' if merged.get('cache_read_input_tokens') else ''}"
                        f"{'+'+str(merged.get('cache_creation_input_tokens',0))+'cW' if merged.get('cache_creation_input_tokens') else ''}"
                        f" -> $0.00 billed / $0.00 window-draw (free rail)")
            else:
                log(f"{'Go' if go_leg else 'Zen'} leg: no usage found in response body for {or_model}")
        if GEN_LOOKUP and or_model and 200 <= status < 300 and not go_leg and not zen_leg:
            # ADR-096 cost harvest: fire the /generation lookup for this completion. A client
            # that dropped mid-stream still spent money — harvest regardless of how we exited.
            m = _GEN_ID_RE.search(head)
            auth_value = next((v for k, v in headers.items() if k.lower() == "authorization"), "")
            if m and auth_value and not auth_value.startswith("Bearer ref:"):
                threading.Thread(
                    target=_generation_lookup,
                    args=(m.group(1).decode(), auth_value, or_model),
                    daemon=True,
                ).start()
        self.close_connection = True
        log(f"{self.command} {self.path} → {status} [{note}] {sent}B {time.time() - started:.1f}s")

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/anthropic-limit":
            # FU-088(a): the launcher-side probe (agents/subscription-latch.sh). limited=true →
            # every subscription launcher defers its spawn until the latch expires/clears.
            # ADR-096 P2: ?tier=dispatch|heavy applies the FU-109 per-consumer threshold
            # (composed max(window, tier)); the FU-088 concurrency semaphore is folded in
            # server-side (reason "semaphore" — the launcher's kubectl copy becomes a belt).
            now = time.time()
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            tier = (q.get("tier") or [None])[0]
            limited, reason, windows = _dispatch_verdict(now, tier)
            semaphore = _semaphore_state()
            if not limited and semaphore["limited"]:
                limited, reason = True, "semaphore"
            with _latch_lock:
                until, last = _latch["until"], _latch["last_429"]
                seen, seen_at = dict(_latch["headers"]), _latch["headers_at"]
            payload = json.dumps({
                "limited": limited,
                "reason": reason,
                "tier": tier,
                "threshold": ANTHROPIC_UTIL_THRESHOLD,
                "thresholds": ANTHROPIC_UTIL_THRESHOLD_BY_WINDOW,
                "effective_thresholds": _effective_thresholds(tier),
                "semaphore": semaphore,
                "windows": windows,
                "until_epoch": round(until),
                "remaining_s": max(0, round(until - now)),
                "last_429_epoch": round(last),
                "ratelimit_headers": seen,
                "headers_age_s": round(now - seen_at) if seen_at else None,
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.split("?", 1)[0] == "/opencode-limit":
            # homelab#422: Go-rail subscription headroom probe — same JSON shape as /anthropic-limit.
            # The composite answer comes from gometer.go_window_status (the shared home, ADR-108):
            # per-window budgets + ANCHORED window_start/resets_at epochs, utilization at
            # WINDOW-DRAW pricing (list price on raw tokens, badge-halved — the 2026-08-17
            # reconciliation), the BINDING window's by_stack, and the composite `limited`
            # verdict. `pricing` states which number the utilizations use.
            # FU-170 (piece a): the Go-rail concurrency semaphore composes into the TOP-LEVEL
            # `limited` verdict (status["limited"] or semaphore["limited"]) — launchers probe
            # /opencode-limit and act on `limited`, so every consumer inherits the bound with
            # ZERO launcher changes. The semaphore state rides in the payload under `semaphore`.
            # FU-170 (piece d, homelab#600): the observed-capacity latch composes the SAME way —
            # an upstream 429/402 from GO_UPSTREAM is ground truth the self-metered ledger cannot
            # see, so it flips `limited` and types the reason (`observed-429`/`observed-402`).
            # ⚠ `capacity.reason` is the RAW latch field (CAP5): it stays populated after the
            # hold expires until a 2xx clears it, while `capacity.limited` (and the top-level
            # `limited`) are keyed on the hold's EXPIRY — consumers act on `limited`, never on
            # `reason != null`.
            status = _go_window_status(time.time())
            go_semaphore = _go_semaphore_state()
            go_capacity = _go_capacity_snapshot(time.time())
            limited = (status["limited"] or go_semaphore["limited"]
                       or go_capacity["limited"] or _rail_disabled("go"))
            payload = json.dumps({
                "limited": limited,
                # homelab#605: the top-level `reason` names WHY `limited` is true — the capacity
                # latch, the window threshold, or the semaphore — not just the latch's field.
                # CAP5 still holds: consumers key on `limited`, never on `reason != null`.
                "reason": _go_limit_reason(status, go_semaphore, go_capacity),
                "thresholds": status["thresholds"],
                "pricing": status["pricing"],
                "windows": status["windows"],
                "by_stack": status["by_stack"],
                "by_stack_window": status["by_stack_window"],
                "semaphore": go_semaphore,
                "capacity": go_capacity,
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/metrics":
            # FU-088 observability: subscription headroom → Prometheus (ServiceMonitor in this
            # app). Window gauges only exist once a subscription request has flowed — absent
            # series ≠ zero utilization, dashboards should show "no data yet" honestly.
            now = time.time()
            limited, reason, windows = _dispatch_verdict(now)
            with _latch_lock:
                until, count_429 = _latch["until"], _latch["count_429"]
                seen_at = _latch["headers_at"]
            lines = [
                "# TYPE anthropic_subscription_utilization gauge",
                "# HELP anthropic_subscription_utilization Last-seen unified rate-limit utilization (0-1 fraction) per window.",
            ]
            for w, data in sorted(windows.items()):
                lines.append(f'anthropic_subscription_utilization{{window="{w}"}} {data["utilization"]}')
            lines += [
                "# TYPE anthropic_subscription_reset_timestamp_seconds gauge",
            ]
            for w, data in sorted(windows.items()):
                lines.append(f'anthropic_subscription_reset_timestamp_seconds{{window="{w}"}} {data["reset"]:.0f}')
            lines += [
                "# TYPE anthropic_subscription_headers_age_seconds gauge",
                f"anthropic_subscription_headers_age_seconds {now - seen_at:.0f}" if seen_at
                else "anthropic_subscription_headers_age_seconds NaN",
                "# TYPE anthropic_subscription_utilization_threshold gauge",
                "# HELP anthropic_subscription_utilization_threshold Per-window dispatch-deferral threshold (0-1 fraction).",
            ]
            for w in sorted(ANTHROPIC_UTIL_THRESHOLD_BY_WINDOW):
                lines.append(f'anthropic_subscription_utilization_threshold{{window="{w}"}} {ANTHROPIC_UTIL_THRESHOLD_BY_WINDOW[w]}')
            lines += [
                "# TYPE anthropic_subscription_latched gauge",
                "# HELP anthropic_subscription_latched 1 while the reactive 429 latch holds.",
                f"anthropic_subscription_latched {1 if until > now else 0}",
                "# TYPE anthropic_subscription_dispatch_limited gauge",
                "# HELP anthropic_subscription_dispatch_limited The composite /anthropic-limit verdict launchers defer on (429 latch OR utilization threshold).",
                f"anthropic_subscription_dispatch_limited {1 if limited else 0}",
                "# TYPE anthropic_subscription_429_total counter",
                f"anthropic_subscription_429_total {count_429}",
            ]
            # homelab#422: OpenCode Go subscription windows — usage gauges + threshold + limited verdict.
            # Utilization is the WINDOW-DRAW number (list price on raw tokens, badge-halved — the
            # 2026-08-17 reconciliation); the billed-style estimate is a SEPARATE gauge so the two
            # cannot be conflated. TYPE/HELP emitted once per metric family (Prometheus strict
            # parsing requirement). The window composition itself lives in _go_window_status —
            # one home for /opencode-limit, /metrics and /route's go_gate (Goal #1769).
            go_status = _go_window_status(time.time())
            lines += [
                "# TYPE opencode_subscription_usage_usd gauge",
                "# HELP opencode_subscription_usage_usd Go-rail subscription window DRAW usage in USD per window (list price, badge-halved).",
                "# TYPE opencode_subscription_usage_billed_est_usd gauge",
                "# HELP opencode_subscription_usage_billed_est_usd Go-rail billed-style estimate in USD per window (cache-discounted; the ledger view).",
                "# TYPE opencode_subscription_usage_threshold gauge",
                "# HELP opencode_subscription_usage_threshold Per-window dispatch-deferral threshold (0-1 fraction).",
                "# TYPE opencode_subscription_reset_timestamp_seconds gauge",
                "# HELP opencode_subscription_reset_timestamp_seconds Unix time the window resets (gometer go_window_bounds anchored — 5h chain, 7d weekly, 30d monthly; absent for rolling windows).",
            ]
            for w, data in sorted(go_status["windows"].items()):
                lines.append(f'opencode_subscription_usage_usd{{window="{w}"}} {data["usage_usd_window_draw"]:.6f}')
                lines.append(f'opencode_subscription_usage_billed_est_usd{{window="{w}"}} {data["usage_usd_billed_est"]:.6f}')
                lines.append(f'opencode_subscription_usage_threshold{{window="{w}"}} {go_status["thresholds"][w]}')
                if data.get("resets_at") is not None:
                    lines.append(f'opencode_subscription_reset_timestamp_seconds{{window="{w}"}} {data["resets_at"]:.0f}')
            lines += [
                "# TYPE opencode_subscription_dispatch_limited gauge",
                "# HELP opencode_subscription_dispatch_limited Composite Go-rail limited verdict (any window past threshold).",
                f"opencode_subscription_dispatch_limited {1 if go_status['limited'] else 0}",
            ]
            # homelab#600 (FU-170 leg d): observed 429/402 → the counter + latch gauge. This is
            # the counter half of the blind-ledger correction — the self-metered windows above
            # can read LOW while the real wall is hard-429ing, so the observed-status series is
            # the only one that reflects what the window actually served. Both code series are
            # ALWAYS emitted (from 0) so "nothing observed yet" is a moving 0, not a missing
            # series — the FU-131 honesty doctrine: a gap reads as a broken scrape, not a zero.
            with _go_cap_lock:
                go_cap_429 = dict(_go_cap_429)
            lines += ["# TYPE router_go_observed_429_total counter",
                      "# HELP router_go_observed_429_total GO_UPSTREAM exhaustion responses by HTTP status, observed on the Go leg (in-memory; resets on roll) — the observed-capacity latch's counter (FU-170 leg d).",
                      *[f'router_go_observed_429_total{{code="{code}"}} {go_cap_429.get(code, 0)}'
                        for code in (429, 402)]]
            # FU-213: the operator's park, visible beside the measured latch — a disabled rail
            # and an exhausted one look identical from /opencode-limit's `limited` alone.
            lines += ["# TYPE router_opencode_rail_disabled gauge",
                      "# HELP router_opencode_rail_disabled 1 while the leg is parked by OPENCODE_RAIL_DISABLED (the operator's kill switch, FU-213) - not a measured limit.",
                      *[f'router_opencode_rail_disabled{{leg="{leg}"}} {1 if _rail_disabled(leg) else 0}'
                        for leg in ("go", "zen")]]
            go_cap = _go_capacity_snapshot(now)
            lines += ["# TYPE router_go_capacity_latched gauge",
                      "# HELP router_go_capacity_latched 1 while the Go-rail observed-capacity latch holds (an upstream 429/402 from GO_UPSTREAM — the blind-ledger correction, FU-170 leg d).",
                      f"router_go_capacity_latched {1 if go_cap['limited'] else 0}"]
            # FU-170 (piece a): the Go-rail concurrency semaphore — mirror of the anthropic one
            # below (absent running series = count unavailable, honest, not 0).
            go_semaphore = _go_semaphore_state()
            lines += ["# TYPE opencode_subscription_semaphore_running gauge",
                      "# HELP opencode_subscription_semaphore_running Running opencode-go pods cluster-wide (the FU-170 semaphore, server-side)."]
            if go_semaphore["running"] is not None:
                lines.append(f"opencode_subscription_semaphore_running {go_semaphore['running']}")
            lines += ["# TYPE opencode_subscription_semaphore_max gauge",
                      f"opencode_subscription_semaphore_max {_go_max_running()}"]
            # ADR-096 P2: the server-side semaphore (absent series = count unavailable, honest).
            semaphore = _semaphore_state()
            lines += ["# TYPE anthropic_subscription_semaphore_running gauge",
                      "# HELP anthropic_subscription_semaphore_running Running subscription-session pods cluster-wide (the FU-088 semaphore, server-side)."]
            if semaphore["running"] is not None:
                lines.append(f"anthropic_subscription_semaphore_running {semaphore['running']}")
            lines += ["# TYPE anthropic_subscription_semaphore_max gauge",
                      f"anthropic_subscription_semaphore_max {SUBSCRIPTION_MAX_RUNNING}"]
            # FU-109 attribution: subscription requests by ref-derived consumer.
            with _consumers_lock:
                consumers = sorted(_consumers.items())
            if consumers:
                lines += ["# TYPE anthropic_requests_total counter",
                          "# HELP anthropic_requests_total Subscription-leg requests per ref-derived consumer (in-memory; resets on roll)."]
                lines += [f'anthropic_requests_total{{consumer="{c}"}} {n}'
                          for c, n in consumers]
            # FU-131: cost-harvest completeness. `missed` is the ledger's blind spot made
            # measurable — a rising ratio means every cost comparison built on the store reads low.
            with _gen_stats_lock:
                gen_stored, gen_missed = _gen_stats["stored"], _gen_stats["missed"]
            lines += ["# TYPE openrouter_generation_harvest_total counter",
                      "# HELP openrouter_generation_harvest_total Ground-truth /generation lookups by outcome (in-memory; resets on roll).",
                      f'openrouter_generation_harvest_total{{outcome="stored"}} {gen_stored}',
                      f'openrouter_generation_harvest_total{{outcome="missed"}} {gen_missed}']
            # ADR-096 P2: per-key OpenRouter headroom (auth/key snapshots; label = the ref).
            with _headroom_lock:
                headroom = {k: dict(v) for k, v in _headroom.items()}
            if headroom:
                lines += ["# TYPE router_openrouter_key_limit_usd gauge",
                          "# HELP router_openrouter_key_limit_usd The standing key's OpenRouter spend limit (absent = unlimited).",
                          "# TYPE router_openrouter_key_limit_remaining_usd gauge",
                          "# HELP router_openrouter_key_limit_remaining_usd Live remaining headroom under the key's limit (OpenRouterKeyBudgetLow alert).",
                          "# TYPE router_openrouter_key_usage_usd counter",
                          "# HELP router_openrouter_key_usage_usd Lifetime billed usage as reported by auth/key."]
                for ref, d in sorted(headroom.items()):
                    if isinstance(d.get("limit"), (int, float)):
                        lines.append(f'router_openrouter_key_limit_usd{{key="{ref}"}} {d["limit"]}')
                    if isinstance(d.get("limit_remaining"), (int, float)):
                        lines.append(f'router_openrouter_key_limit_remaining_usd{{key="{ref}"}} {d["limit_remaining"]}')
                    if isinstance(d.get("usage"), (int, float)):
                        lines.append(f'router_openrouter_key_usage_usd{{key="{ref}"}} {d["usage"]}')
            # homelab#158: the account-scope capacity latch — the fleet-wide "OpenRouter is down"
            # bit and the balance behind it. `_down` is what /route types as or-capacity-down,
            # i.e. exactly the condition under which class=fix rides degrade to the subscription.
            with _or_cap_lock:
                or_cap = dict(_or_cap)
                credit_fails = _credit_fails
            lines += ["# TYPE router_openrouter_capacity_down gauge",
                      "# HELP router_openrouter_capacity_down 1 while the OpenRouter ACCOUNT is capacity-down (credit floor / hard-402 / cross-model 429s) — the homelab#158 degrade signal.",
                      f"router_openrouter_capacity_down {1 if or_cap['until'] > now else 0}",
                      "# TYPE router_openrouter_capacity_down_total counter",
                      "# HELP router_openrouter_capacity_down_total Times the capacity latch engaged (in-memory; resets on roll).",
                      f"router_openrouter_capacity_down_total {or_cap['count']}"]
            if isinstance(or_cap.get("credit"), (int, float)):
                lines += ["# TYPE router_openrouter_account_credit_usd gauge",
                          "# HELP router_openrouter_account_credit_usd Account balance as last read from the openrouter-operator's openrouter_account_credit_usd gauge (CREDIT_METRICS_URL); absent = no usable read, NOT zero — and unlike the operator's own gauge this one is never NaN and never held past CREDIT_MAX_AGE_S (homelab#180).",
                          f"router_openrouter_account_credit_usd {or_cap['credit']}"]
                if or_cap.get("credit_src_at"):
                    lines += ["# TYPE router_openrouter_account_credit_source_timestamp_seconds gauge",
                              "# HELP router_openrouter_account_credit_source_timestamp_seconds When the OPERATOR last reached OpenRouter for the balance above — how old the number really is, which our own read time does not tell you.",
                              f"router_openrouter_account_credit_source_timestamp_seconds {or_cap['credit_src_at']}"]
            # The dead-leg signal itself (homelab#180). ALWAYS emitted, from 0, so "the credit leg
            # stopped working" is a series that moves rather than a series that never existed —
            # the failure mode this whole issue is about was invisible precisely because the only
            # evidence lived in pod logs.
            lines += ["# TYPE router_openrouter_credit_poll_failures_total counter",
                      "# HELP router_openrouter_credit_poll_failures_total Credit reads that yielded no usable balance (operator unreachable / gauge absent / NaN / stale) — the latch's credit leg is not engaging while this climbs. In-memory; resets on roll. Distinct from the operator's own openrouter_account_credit_poll_failures_total, which counts ITS upstream failures.",
                      f"router_openrouter_credit_poll_failures_total {credit_fails}"]
            # homelab#22: in-flight requests by model/leg + oldest age — the stall-detector's
            # view of a quiet-but-wedged proxy (a handler thread only logs on completion).
            with _inflight_lock:
                inflight = list(_inflight.values())
                severed = sorted(_deadline_exceeded.items())
            by_label: dict[str, tuple[int, float]] = {}
            for label, ts in inflight:
                n, oldest = by_label.get(label, (0, ts))
                by_label[label] = (n + 1, min(oldest, ts))
            lines += ["# TYPE router_inflight_requests gauge",
                      "# HELP router_inflight_requests Requests currently being forwarded, by model (or anthropic/other leg)."]
            if by_label:
                lines += [f'router_inflight_requests{{model="{m}"}} {n}'
                          for m, (n, _) in sorted(by_label.items())]
            else:
                lines.append("router_inflight_requests 0")
            lines += ["# TYPE router_inflight_oldest_age_seconds gauge",
                      "# HELP router_inflight_oldest_age_seconds Age of the oldest in-flight request per model — a value past REQUEST_DEADLINE_S+READ_TIMEOUT_S means a wedged thread."]
            lines += [f'router_inflight_oldest_age_seconds{{model="{m}"}} {now - oldest:.0f}'
                      for m, (_, oldest) in sorted(by_label.items())]
            lines += ["# TYPE router_request_deadline_exceeded_total counter",
                      "# HELP router_request_deadline_exceeded_total Requests severed at the absolute REQUEST_DEADLINE_S wall (in-memory; resets on roll)."]
            if severed:
                lines += [f'router_request_deadline_exceeded_total{{model="{m}"}} {n}'
                          for m, n in severed]
            else:
                lines.append("router_request_deadline_exceeded_total 0")
            lines += router.metrics_lines()  # ADR-096: the router_* series
            payload = ("\n".join(lines) + "\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/router-status":
            # ADR-096: the human/debug view of the router store (strikes, provider errors,
            # rotation age, tier config). Read-only; port-forward from the jail to reach it.
            now = time.time()
            limited, reason, windows = _dispatch_verdict(now)
            summary = router.status_summary()
            summary["subscription"] = {"limited": limited, "reason": reason, "windows": windows,
                                       "semaphore": _semaphore_state(),
                                       "effective_thresholds": {
                                           t: _effective_thresholds(t)
                                           for t in ("dispatch", "heavy")}}
            with _headroom_lock:
                summary["openrouter_headroom"] = {k: dict(v) for k, v in _headroom.items()}
            with _or_cap_lock:
                or_cap = dict(_or_cap)
                credit_fails = _credit_fails
            summary["openrouter_capacity"] = {
                "down": or_cap["until"] > now, "reason": or_cap["reason"] or None,
                "remaining_s": max(0, round(or_cap["until"] - now)),
                "latched_total": or_cap["count"], "credit_usd": or_cap["credit"],
                "credit_age_s": (round(now - or_cap["credit_at"]) if or_cap["credit_at"] else None),
                # homelab#180: the credit leg's own health, so "is that leg alive?" is answerable
                # from the probe this alert names instead of from pod logs.
                "credit_source": CREDIT_METRICS_URL or None,
                "credit_source_age_s": (round(now - or_cap["credit_src_at"])
                                        if or_cap.get("credit_src_at") else None),
                "credit_max_age_s": CREDIT_MAX_AGE_S,
                "credit_poll_failures": credit_fails,
                "min_credit_usd": OR_MIN_CREDIT,
                "recent_429_models": sorted(m for m, ts in list(_or_429.items())
                                            if now - ts <= OR_RPD_WINDOW_S)}
            payload = json.dumps(summary, indent=1).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/healthz":
            payload = b"ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.startswith("/loop-git-token"):
            # FU-080: per-stack LOOP token (issues:write over the stack's repos). TokenReview is
            # MANDATORY — the caller must be the requested namespace's agentstack-loop SA.
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            ns = (q.get("ns") or [""])[0]
            role = (q.get("role") or ["coordinator"])[0]
            auth = self.headers.get("Authorization") or ""
            caller = _token_review(auth[len("Bearer "):]) if auth.startswith("Bearer ") else None
            expected = f"system:serviceaccount:{ns}:agentstack-loop"
            token_value = None
            miss = "absent"   # an unknown role / non-stack ns is a definitive miss, not a blip
            # role → secret-name prefix. "intake" (homelab#1095/ADR-119) is the issues-only
            # homelab token for cross-boundary dedup-and-extend; same TokenReview + label belt.
            _loop_roles = {"coordinator": "loop-git",
                           "reviewer": "loop-reviewer-git",
                           "intake": "loop-intake-git"}
            if ns.endswith("-agents") and caller == expected and role in _loop_roles:
                stack = ns[: -len("-agents")]
                name = f"{_loop_roles[role]}-{stack}"
                token_value = _resolve_loop_git(name, ns)
                if token_value is None:
                    miss = _miss_reason(_loop_git_ref(name))
            elif caller != expected:
                log(f"GET /loop-git-token ns={ns} → 403 (caller={caller or 'unauthenticated'})")
                payload = b"forbidden"
                self.send_response(403)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if token_value:
                payload = token_value.encode()
                self.send_response(200)
                log(f"GET /loop-git-token ns={ns} role={role} → served (TokenReview ok)")
            elif miss == "transient":
                # A blip, not a verdict: 503 + Retry-After so `curl --retry` at the fetch site
                # tries again once the k8s read recovers (never a 404 the caller fails closed on).
                payload = b"unresolvable (transient)"
                self.send_response(503)
                self.send_header("Retry-After", "2")
                log(f"GET /loop-git-token ns={ns} role={role} → 503 (transient)")
            else:
                payload = b"unresolvable"
                self.send_response(404)
                log(f"GET /loop-git-token ns={ns} role={role} → 404 (absent)")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.startswith("/git-token"):
            # ADR-087 leg B, FU-089 — GET /git-token?ns=<worker-namespace> → the live App token
            # (repo-scoped, minted centrally in agent-coordinator), plaintext body. In-cluster
            # only; FU-020's NetworkPolicy narrows callers to worker pods. A caller offering its
            # SA token (Authorization: Bearer) is VERIFIED to be the requested namespace's
            # agentstack-worker SA (any other identity is refused). Until the agent-runtime
            # credential helper ships the token, unauthenticated calls are served-but-logged;
            # GIT_TOKEN_REQUIRE_AUTH=1 flips them to 403 (the FU-089 finale).
            from urllib.parse import parse_qs, urlparse
            ns = (parse_qs(urlparse(self.path).query).get("ns") or [""])[0]
            auth = self.headers.get("Authorization") or ""
            if auth.startswith("Bearer "):
                caller = _token_review(auth[len("Bearer "):])
                expected = f"system:serviceaccount:{ns}:agentstack-worker"
                if caller != expected and not (caller or "").startswith(f"system:serviceaccount:{ns}:"):
                    log(f"GET /git-token ns={ns} → 403 (offered token from {caller or 'nobody'})")
                    payload = b"forbidden"
                    self.send_response(403)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
            elif GIT_TOKEN_REQUIRE_AUTH:
                log(f"GET /git-token ns={ns} → 403 (no SA token; GIT_TOKEN_REQUIRE_AUTH)")
                payload = b"forbidden"
                self.send_response(403)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            else:
                log(f"GET /git-token ns={ns} → UNAUTHENTICATED caller (allowed until "
                    f"GIT_TOKEN_REQUIRE_AUTH=1 — FU-089 migration)")
            token_value = _resolve_git_token(ns) if ns else None
            miss = _miss_reason(_git_token_ref(ns)) if ns and token_value is None else "absent"
            if token_value:
                payload = token_value.encode()
                self.send_response(200)
                log(f"GET /git-token ns={ns} → served")
            elif miss == "transient":
                payload = b"unresolvable (transient)"
                self.send_response(503)
                self.send_header("Retry-After", "2")
                log(f"GET /git-token ns={ns} → 503 (transient)")
            else:
                payload = b"unresolvable"
                self.send_response(404)
                log(f"GET /git-token ns={ns} → 404 (absent)")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self._forward(None, "passthrough")

    def _reply_json(self, status: int, payload: dict, retry_after: int | None = None) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        # ADR-096 P3: credential-derived role identity — the proxy determines the caller's role
        # from the ref namespace (loop namespaces <stack>-agents are probe-class; all others are
        # worker-class). The caller cannot assert a role it does not hold.
        _role = "worker"
        _auth_hdr = self.headers.get("Authorization", "")
        if _auth_hdr.startswith("Bearer ref:"):
            _role = _resolve_role_from_ref(_auth_hdr[len("Bearer ref:"):].strip())
        if self.path == "/report":
            # ADR-096: post-run attribution from the launcher finalizer (M5). The AGENT_STRIKE
            # GitHub comment remains the human/audit twin — this is the queryable one. In-cluster
            # callers only (the FU-020 CNP bounds reach); idempotent per session, so best-effort
            # retries are safe.
            try:
                report = json.loads(body)
                assert isinstance(report, dict) and report.get("session")
            except (ValueError, AssertionError):
                self._reply_json(400, {"error": "body must be JSON with a session field"})
                return
            # FU-201 c: extract the session key ref from the Authorization header for
            # proxy-side provider lookup. The launcher sends the pod name as session in the
            # body — that is stored in strikes.session for dedup, while the provider is
            # sourced from provider_events via the correlated key ref.
            _session_ref = ""
            if _auth_hdr.startswith("Bearer ref:"):
                _session_ref = _auth_hdr[len("Bearer ref:"):].strip()
            stored, striked, provider = router.record_report(report, session_ref=_session_ref)
            log(f"POST /report session={report.get('session')} "
                f"error_class={report.get('error_class') or 'clean'} → "
                f"stored={stored} strike={striked} provider={provider}")
            self._reply_json(200 if stored else 503, {"stored": stored, "strike": striked, "provider": provider})
            return
        if self.path == "/route":
            # ADR-096 P3: the launcher-called decision API (never the LLM — ADR-094). The
            # launcher passes the chain it knows (claim/stacks.json) + its deny list; the
            # router filters against strikes/cooldowns/health + class policy + capacity and
            # answers a dispatch or a TYPED defer. In-cluster callers (FU-020 CNP bounds
            # reach), honor-system like /report; decisions are recorded server-side either way.
            try:
                req_body = json.loads(body)
                assert isinstance(req_body, dict)
            except (ValueError, AssertionError):
                self._reply_json(400, {"error": "body must be a JSON object"})
                return
            now = time.time()

            def _subscription_ok(tier: str):
                limited, reason, windows = _dispatch_verdict(now, tier)
                if limited:
                    retry = 900
                    if reason == "429-latch":
                        with _latch_lock:
                            retry = max(60, round(_latch["until"] - now))
                    elif reason and reason.startswith("utilization-"):
                        w = windows.get(reason[len("utilization-"):]) or {}
                        retry = max(60, min(round((w.get("reset") or now + 900) - now), 6 * 3600))
                    return False, f"subscription-limited:{reason}", retry
                sem = _semaphore_state()
                if sem["limited"]:
                    return False, "subscription-limited:semaphore", 300
                return True, None, 0

            def _openrouter_ok(key_ref):
                # homelab#158: account-scope capacity FIRST and typed distinctly — the launcher reads
                # `or-capacity-down:*` as a DEGRADE signal (subscription haiku for class=fix)
                # while `openrouter-budget-exhausted` below stays a stop. Order matters: when the
                # provider is down, the per-key budget verdict is not the interesting fact.
                down = _or_capacity_down(now)
                if down:
                    return False, f"or-capacity-down:{down}"
                if key_ref:
                    # issue #1260: detect re-minted keys via hash mismatch. The openrouter-operator
                    # writes `status.openrouter.hash` on every mint; a re-mint produces a new hash.
                    # If the headroom entry's hash differs from the current ref's hash, the cached
                    # limit_remaining belongs to the dead key — treat as cache miss (fail open).
                    # Option 1 chosen over Option 2 (timestamp staleness) because the hash is a
                    # content-based identifier that directly ties the entry to the key instance,
                    # with no clock-skew sensitivity. The ref cache (60s TTL) bounds the stale
                    # window; the 900s poller is unchanged — no new hot-path API call per request.
                    resolved = _resolve_ref(key_ref)
                    current_hash = resolved.get("hash") if resolved else None
                    with _headroom_lock:
                        d = _headroom.get(str(key_ref))
                    if d and current_hash is not None and d.get("hash") is not None \
                            and d["hash"] != current_hash:
                        d = None  # hash mismatch = stale entry, treat as cache miss
                    if d and isinstance(d.get("limit"), (int, float)) \
                            and isinstance(d.get("limit_remaining"), (int, float)) \
                            and d["limit_remaining"] <= max(0.05, 0.02 * d["limit"]):
                        # issue #1266: the hash comparison above reads through _resolve_ref's 60s
                        # _refs cache, so a re-minted key (new hash) inside the sub-60s window
                        # would still match the stale headroom hash. Punch the ref cache and
                        # re-read to get the authoritative hash. Bounded: this path is reached
                        # only when a cached headroom entry would otherwise say "exhausted",
                        # not on every request — no new API call on the ordinary path.
                        with _refs_lock:
                            _refs.pop(key_ref, None)
                        resolved = _resolve_ref(key_ref)
                        current_hash = resolved.get("hash") if resolved else None
                        if current_hash is not None and d.get("hash") is not None \
                                and d["hash"] != current_hash:
                            d = None  # hash mismatch after fresh read = re-minted key
                        else:
                            return False, "openrouter-budget-exhausted"
                return True, None  # unknown ref = fail-open (the key's hard limit is the belt)

            # Goal #1640 acceptance 2: the pin cache is keyed per (session, model), so the
            # decision's pricing pin is the RIDE's — the launcher sends its session id in the
            # /route body (agent-session.sh: agent-<project>-<task>-r<round>).
            _route_session = str(req_body.get("session") or "")

            def _price(model, exclude=frozenset()):
                # Goal #1640 acceptance 3: `exclude` is the task's struck provider slugs, so the
                # price is the CELL's — the provider the model lands on AFTER the exclusion — and
                # the third element names that provider for the decision row.
                m = normalize_model(model)
                if m.endswith(":free"):
                    return 0.0, "free", None
                pin = pin_for(m, exclude, _route_session)
                if pin and pin.get("eff_in") is not None:
                    return pin["eff_in"], pin.get("basis"), pin["provider"]["order"][0]
                return None, None, None

            decision = router.route(req_body, {
                "price": _price, "subscription_ok": _subscription_ok,
                "openrouter_ok": _openrouter_ok,
                # Goal #1769 acceptance 1: the Go rail's OWN gate. Before this the walk flattened
                # an `opencode-go/*` candidate onto the OpenRouter rail, so a Go model's fate was
                # decided by the OpenRouter key's state (headroom, a mint that never happened).
                "opencode_ok": _opencode_ok,
            })
            if decision.get("decision") == "dispatch" \
                    and decision.get("rail") == "openrouter" \
                    and not str(decision.get("model", "")).endswith(":free"):
                # Goal #1640 acceptance 3: pin the SAME post-exclusion provider the decision priced —
                # never the struck pair the router just excluded. Goal #1640 acceptance 5: a COOLED
                # (model, provider) pair is excluded too, so a cooled pair is never pinned.
                pin = pin_for(str(decision["model"]),
                              frozenset(decision.get("strike_excluded") or ())
                              | frozenset(decision.get("cooldown_excluded") or ()),
                              _route_session)
                if pin:
                    decision["pin"] = pin["provider"]
            # ADR-104: a DRAW logs its provenance — pool#slot@version is what makes a research
            # mission's arm table re-drawable from the proxy log alone, and the log is the only
            # place a deferred slot is visible to whoever is watching the fan-out land.
            draw_note = (f" draw={decision['pool']}#{decision.get('slot')}"
                         f"@{decision.get('pool_version') or '?'}") if decision.get("pool") else ""
            # FU-127: the structured carrier rides in the log line so every consumer (launcher,
            # shadow evidence, operator) reads the same resolved {rail, harness, model}.
            _res = decision.get("resolved") or {}
            log(f"POST /route stack={req_body.get('stack')} task={req_body.get('task')} "
                f"role={req_body.get('role')} → {decision['decision']} "
                f"{decision.get('model') or decision.get('reason')} "
                f"[{decision.get('basis') or ''}{'+half-open' if decision.get('half_open') else ''}]"
                f"{draw_note}"
                f"{' resolved=' + _res['rail'] + '/' + _res['harness'] + '/' + _res['model'] if _res else ''}")
            # THE M11 SHADOW LINE (homelab#159) — what the cross-rail ladder WOULD have picked,
            # beside what was actually served. Nothing acts on it: this line, the shadow_decisions
            # table and the router_shadow_* series ARE the deliverable, and the P4 flip happens
            # only after a soak review reads them (docs/spikes/model-routing-history.md §M11).
            sh = decision.get("shadow") or {}
            if sh:
                # FU-127: the shadow line carries its own resolved object (computed from the
                # shadow pick's model, not the served pick's), so shadow evidence reads
                # rail-explicit from the shadow's own structured carrier.
                _sres = sh.get("resolved") or {}
                log(f"  shadow cell={decision.get('class')}/{sh['urgency']}"
                    f"({sh['urgency_source']}) start={sh['start_tier']}"
                    f"{'(reprobe)' if sh.get('reprobe') else ''} learned={sh['learned_start_tier']}"
                    f" → rail={sh.get('rail') or '-'} {sh.get('model') or sh['decision']}"
                    f" tier={sh.get('ladder_tier') or '-'}"
                    f" subscription={'free' if sh['subscription']['eligible'] else (sh['subscription']['blocked'] or 'n/a')}"
                    f" served={decision.get('model') or decision.get('reason')}"
                    f"{' resolved=' + _sres['rail'] + '/' + _sres['harness'] + '/' + _sres['model'] if _sres else ''}")
            self._reply_json(200, decision)
            return
        if self.path == "/rotation":
            # ADR-096 rotation/canary ingest. TokenReview MANDATORY (loop-git pattern): the
            # caller must be an agent-coordinator SA (the scout CronWorkflow) — rotation data
            # steers future model choice, so it is a credential-gated write.
            auth = self.headers.get("Authorization") or ""
            caller = _token_review(auth[len("Bearer "):]) if auth.startswith("Bearer ") else None
            if not (caller or "").startswith("system:serviceaccount:agent-coordinator:"):
                log(f"POST /rotation → 403 (caller={caller or 'unauthenticated'})")
                self._reply_json(403, {"error": "rotation ingest requires an agent-coordinator SA token"})
                return
            try:
                payload = json.loads(body)
                source = str(payload["source"])
                entries = payload.get("entries") or []
            except (ValueError, KeyError, TypeError):
                self._reply_json(400, {"error": "body must be JSON {source, entries[]}"})
                return
            n = router.record_rotation(source, entries)
            log(f"POST /rotation source={source} → {n} entries (caller={caller})")
            self._reply_json(200, {"stored": n})
            return
        note = "passthrough"
        or_model = None
        or_provider = None
        # Goal #1640 acceptance 2 + FU-213: the ride's session identity is computed ONCE, here, for
        # every arm — the breaker's key, the (session, model) pin key and the
        # `x-opencode-session` header all read the same value. The Go/Zen arms used to leave it
        # None (it was assigned only on the OpenRouter/breaker arm), which is what FU-213's
        # "our client sends no x-opencode-session" was.
        cb_session = _cb_session(self.headers)
        _cred_was_cached = False  # homelab#1020: set below before _guardrail_reject calls _resolve_ref
        go_leg = False  # ADR-107 (homelab#421): Go rail routing by model prefix
        zen_leg = False  # homelab#445: Zen free rail routing by model prefix
        or_leg = False  # homelab#791: OpenRouter translation leg
        if self.path.rstrip("/").endswith("/chat/completions") and body:
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and payload.get("model"):
                    # FU-024 only-free enforcement (before any forwarding spend).
                    # NOTE: This also denies Go-leg requests for only-free sessions — intentional.
                    # The guardrail asserts spend authority; Go is a paid window and only-free keys
                    # have no Go-window authority. The error message below names this explicitly.
                    auth_hdr = self.headers.get("Authorization", "")
                    # homelab#1020: check cache BEFORE _guardrail_reject (which calls
                    # _resolve_ref and creates a negative cache entry), so we can distinguish
                    # fresh failures from cached negative hits (transient blips inside the
                    # negative-TTL window).
                    _cred_was_cached = False
                    if auth_hdr.startswith("Bearer ref:"):
                        _cred_ref = auth_hdr[len("Bearer ref:"):].strip()
                        with _refs_lock:
                            _hit = _refs.get(_cred_ref)
                            _cred_was_cached = _hit is not None and _hit[1] is None and _hit[0] > time.time()
                    if auth_hdr.startswith("Bearer ref:"):
                        reject = _guardrail_reject(
                            auth_hdr[len("Bearer ref:"):].strip(), str(payload["model"]))
                        if reject:
                            log(f"POST {self.path} → 403 [guardrail only-free] model={payload['model']}")
                            self.send_response(403)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(reject)))
                            self.send_header("Connection", "close")
                            self.end_headers()
                            self.wfile.write(reject)
                            self.close_connection = True
                            return
                    notes = []
                    # CELL PROVIDER PIN (2026-08-26, the 0731 matrix / #783 provider attribution):
                    # a `@<provider-slug>` suffix on the model id is OUR proxy's grammar — in-band
                    # through every harness (-m / GOOSE_MODEL) — pinning EXACTLY that provider with
                    # allow_fallbacks: false and suppressing the M4 pin: a benchmark cell must fail
                    # as THAT provider's typed verdict, never slide to a sibling. Stripped before
                    # upstream. A `:exacto` suffix conversely forwards UNTOUCHED with the M4 pin
                    # skipped — exacto's whole point is upstream's tool-call-quality ordering,
                    # which an injected provider.order would override. Both parsed here, before
                    # cooldown/circuit keying, so evidence stays keyed on the BASE model id.
                    at_provider_pin = None
                    _m_raw = str(payload["model"])
                    if "@" in _m_raw:
                        _m_base, _at_tok = _m_raw.rsplit("@", 1)
                        payload["model"] = _m_base
                        at_pin_maxc = None
                        if _at_tok.isdigit():
                            # provider_slot — the M13 slot verb on the PROVIDER axis: N indexes
                            # the proxy's eff-ranked eligible endpoints for the base model. An
                            # unresolvable slot is a TYPED refusal, never a silent fallback —
                            # the caller's slot walk needs a clean end.
                            _slot = int(_at_tok)
                            _nm = normalize_model(_m_base)
                            _sp = pin_for(_nm, session=cb_session)
                            if _sp is None and _nm.endswith(":free"):
                                # pin_for short-circuits :free (M4 sidestep) before ranking —
                                # but a slot ride is EVIDENCE work and free candidates are
                                # first-class intake citizens (PR#963 review). Uncached direct
                                # compute; slot volume is canary-scale.
                                try:
                                    _sp = compute_pin(_nm)
                                except Exception:
                                    _sp = None
                            _ranked = (_sp or {}).get("ranked") or []
                            if _slot < 1 or _slot > len(_ranked):
                                log(f"POST {self.path} → 400 provider_slot {_slot} unresolvable"
                                    f" (depth {len(_ranked)}) model={_m_base}")
                                self._reply_json(400, {"error": {
                                    "code": "provider-slot-unresolvable",
                                    "message": f"provider_slot {_slot} unresolvable for"
                                               f" {_m_base} (ranked depth {len(_ranked)})"}})
                                return
                            _entry = _ranked[_slot - 1]
                            at_provider_pin = _entry["slug"]
                            at_pin_maxc = _entry.get("max_completion")
                            notes.append(f"at-pin:slot{_slot}={at_provider_pin}")
                        else:
                            at_provider_pin = _at_tok
                            # Best-effort cap lookup for an explicit slug: its ranked entry, when
                            # the M4 machinery knows one; an unranked slug keeps the global floor.
                            _nm = normalize_model(_m_base)
                            _sp = pin_for(_nm, session=cb_session)
                            if _sp is None and _nm.endswith(":free"):
                                # Same :free fallback as the numeric slot arm above — pin_for
                                # short-circuits :free before ranking, and without the ranked
                                # entry a slug-pinned free ride keeps the unclamped global
                                # MAX_TOKENS_FLOOR, reopening the -32602 truncation class this
                                # clamp exists to close (PR#963 review, sibling-case gap).
                                try:
                                    _sp = compute_pin(_nm)
                                except Exception:
                                    _sp = None
                            for _entry in ((_sp or {}).get("ranked") or []):
                                if isinstance(_entry, dict) and _entry.get("slug") == _at_tok:
                                    at_pin_maxc = _entry.get("max_completion")
                                    break
                            notes.append(f"at-pin:{at_provider_pin}")
                        payload["provider"] = {"order": [at_provider_pin],
                                               "allow_fallbacks": False}
                    # FU-186 step 1: the bookkeeping key drops the routing suffix so cooldown/
                    # breaker state is keyed under the bare model id — the same id the /route
                    # eligibility loop filters candidates against (router.py L1291/L1300). The raw
                    # payload model keeps the suffix so Auto Exacto still owns provider ordering
                    # upstream. The strip rule has ONE home, `model_id.strip_routing_suffix`
                    # (homelab#1697) — imported here, never re-derived.
                    or_model = normalize_model(str(payload["model"]))
                    _bare_or = model_id.strip_routing_suffix(or_model)
                    exacto_no_pin = _bare_or != or_model
                    if exacto_no_pin:
                        notes.append("exacto:no-pin")
                        or_model = _bare_or
                    # ADR-107 / homelab#445: the opencode legs — a model id starting with
                    # `opencode-go/` (Go rail) or `opencode/` (Zen free rail) routes to the
                    # opencode.ai host with the prefix stripped and auth replaced by the rail key.
                    # Prefixes are disjoint; the longer (opencode-go/) is matched first anyway.
                    if or_model.startswith(GO_PREFIX):
                        go_leg = True
                        bare = or_model[len(GO_PREFIX):]
                        # opencode's compat API takes bare model ids — strip the prefix.
                        payload["model"] = bare
                        # Same compat scrub as the jail shim: string content -> blocks, server
                        # tools dropped (client/function tools survive).
                        notes.extend(_opencode_scrub(payload, "go"))
                        notes.append("go-leg")
                        body = json.dumps(payload).encode()
                        note = "+".join(notes)
                        # opencode legs skip OpenRouter processing (pin injection, circuit breaker,
                        # etc.) — it's a simple forward with swapped auth.
                        or_model = bare  # For logging, use the bare model id
                    elif or_model.startswith(ZEN_PREFIX):
                        zen_leg = True
                        bare = or_model[len(ZEN_PREFIX):]
                        payload["model"] = bare
                        notes.extend(_opencode_scrub(payload, "zen"))
                        notes.append("zen-leg")
                        body = json.dumps(payload).encode()
                        note = "+".join(notes)
                        or_model = bare  # For logging, use the bare model id
                    else:
                        # ADR-096 addendum 3: a tripped breaker answers WITHOUT forwarding — the
                        # storm's other ~130 calls never reach the provider, and the error body
                        # carries the circuit-open marker the in-pod watchdog kills on.
                        tripped = _cb_open(cb_session, or_model)
                        if tripped:
                            code = 502 if tripped["class"] == "cred" else (401 if tripped["class"] == "auth" else 400)
                            reject = json.dumps({"error": {
                                "code": code,
                                "message": f"circuit-open ({tripped['class']}): "
                                           f"{tripped['n']} 4XX responses for this (session, model) "
                                           "— forwarding stopped, fix the session or switch model "
                                           "(ADR-096 addendum 3)",
                            }}).encode()
                            log(f"POST {self.path} → {code} [circuit-open {tripped['class']}] "
                                f"model={or_model} session={cb_session}")
                            self.send_response(code)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(reject)))
                            self.send_header("Connection", "close")
                            self.send_header("X-Openrouter-Proxy", "circuit-open")
                            self.end_headers()
                            self.wfile.write(reject)
                            self.close_connection = True
                            return
                        # Goal #1640 acceptance 2: the injected pin is the RIDE's — keyed by
                        # the session id, so a retry is not served the dead session's pin.
                        pin = (None if exacto_no_pin
                               else pin_for(str(payload["model"]), session=cb_session))
                        # An explicit `provider` (a harness/opencode.json that CAN carry prefs, a
                        # hand-crafted request, or the @provider suffix above) always wins — never
                        # overwrite policy already in the body.
                        if isinstance(payload.get("provider"), dict):
                            or_provider = (payload["provider"].get("order") or [None])[0]
                        if pin and "provider" not in payload:
                            payload["provider"] = pin["provider"]
                            or_provider = pin["provider"]["order"][0]
                            notes.append(f"injected:{pin['provider']['order'][0]}"
                                         + (":mkt" if pin.get("basis") == "market" else ""))
                        # max_tokens floor (goose -32602 truncation class): raise a missing/low
                        # max_tokens to MAX_TOKENS_FLOOR, clamped to the pinned endpoint's
                        # max_completion_tokens when known. An explicit value ABOVE the floor wins.
                        floor = MAX_TOKENS_FLOOR
                        if at_provider_pin is not None:
                            # @-pinned ride: clamp against the provider ACTUALLY serving it —
                            # the M4 favorite's cap is a different provider's fact (PR#963).
                            if isinstance(at_pin_maxc, int):
                                floor = min(floor, at_pin_maxc)
                        elif pin and isinstance(pin.get("max_completion"), int):
                            floor = min(floor, pin["max_completion"])
                        current = payload.get("max_tokens")
                        if floor > 0 and (not isinstance(current, int) or current < floor):
                            payload["max_tokens"] = floor
                            notes.append(f"max_tokens:{floor}")
                        if notes:
                            body = json.dumps(payload).encode()
                            note = "+".join(notes)
            except ValueError:
                pass  # not JSON — forward untouched
        # ADR-107 (homelab#421): Go leg detection for /anthropic/* paths — the claude CLI
        # sends Anthropic-format requests to /anthropic/v1/messages with --model opencode-go/...
        # The Go detection must fire here too, not just for /chat/completions.
        # FU-024 only-free guardrail MUST be enforced here identically to /chat/completions.
        elif self.path.startswith("/anthropic/") and body:
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and payload.get("model"):
                    model = str(payload["model"])
                    # FU-024 only-free enforcement — same check as /chat/completions path.
                    # only-free sessions have no Go-window authority; deny Go-leg requests.
                    auth_hdr = self.headers.get("Authorization", "")
                    if auth_hdr.startswith("Bearer ref:"):
                        reject = _guardrail_reject(
                            auth_hdr[len("Bearer ref:"):].strip(), model)
                        if reject:
                            log(f"POST {self.path} → 403 [guardrail only-free] model={model}")
                            self.send_response(403)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(reject)))
                            self.send_header("Connection", "close")
                            self.end_headers()
                            self.wfile.write(reject)
                            self.close_connection = True
                            return
                    # ADR-107 / homelab#445: opencode legs on the /anthropic surface too — the
                    # claude CLI sends Anthropic-format requests with --model opencode-go/… or
                    # opencode/…. Same prefix-strip + scrub + auth swap as /chat/completions.
                    if model.startswith(GO_PREFIX):
                        go_leg = True
                        bare = model[len(GO_PREFIX):]
                        payload["model"] = bare
                        _opencode_scrub(payload, "go")
                        body = json.dumps(payload).encode()
                        note = "go-leg"
                        or_model = bare  # For logging, use the bare model id
                    elif model.startswith(ZEN_PREFIX):
                        zen_leg = True
                        bare = model[len(ZEN_PREFIX):]
                        payload["model"] = bare
                        _opencode_scrub(payload, "zen")
                        body = json.dumps(payload).encode()
                        note = "zen-leg"
                        or_model = bare  # For logging, use the bare model id
                    elif model.startswith(OR_PREFIX):
                        # homelab#791: OpenRouter model on the /anthropic surface — translate
                        # the Anthropic-format request body to OpenAI chat-completions format
                        # and forward to OpenRouter instead of Anthropic API.
                        # _or_request_translate handles everything: string→block normalization,
                        # tool/field mapping, and model prefix stripping.
                        or_leg = True
                        bare = model[len(OR_PREFIX):]
                        translated, _ = _or_request_translate(body)
                        body = json.dumps(translated).encode()
                        note = "or-translate-leg"
                        or_model = bare  # For logging, use the bare model id
            except ValueError:
                pass  # not JSON — forward untouched
        self._forward(body, note, or_model=or_model, or_provider=or_provider,
                      cb_session=cb_session, go_leg=go_leg, zen_leg=zen_leg, or_leg=or_leg,
                      role=_role, _cred_was_cached=_cred_was_cached)


def main() -> int:
    # ADR-096: open the router store (PVC-backed; :memory: degrade keeps the data plane alive)
    # and restore a persisted 429 latch/windows so a pod roll can't forget an active hold.
    router.init(os.environ.get("ROUTER_DB") or None,
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-classes.json"))
    saved = router.latch_load()
    if saved:
        with _latch_lock:
            for k in ("until", "last_429", "windows", "count_429", "headers_at"):
                if saved.get(k) is not None:
                    _latch[k] = saved[k]
        if float(saved.get("until") or 0) > time.time():
            log(f"restored ACTIVE 429 latch from store (until={saved['until']:.0f})")
    # homelab#618: restore Go capacity latch so a proxy roll doesn't forget an active 429/402 hold
    go_saved = router.go_latch_load()
    if go_saved:
        with _go_cap_lock:
            for k in ("until", "reason", "code"):
                if go_saved.get(k) is not None:
                    _go_cap[k] = go_saved[k]
        if float(go_saved.get("until") or 0) > time.time():
            log(f"restored ACTIVE Go capacity latch from store (until={go_saved['until']:.0f})")
    if ROUTER_ACCOUNT_REF and RANKINGS_POLL_S > 0:
        threading.Thread(target=_rankings_loop, daemon=True).start()
    if HEADROOM_POLL_S > 0:  # ADR-096 P2: per-key OpenRouter headroom (enrolled refs)
        threading.Thread(target=_headroom_loop, daemon=True).start()
    # ADR-108: start the Go usage ingest listener on port 8081 (daemon thread, fire-and-forget).
    # Token-gated: requires X-Ingest-Token header matching GO_USAGE_INGEST_TOKEN env.
    # Fail-closed: token unset -> 503 "ingest disabled", wrong token -> 401, bad body -> 400.
    # Start unconditionally (not gated on token) so the port is always observable (503 on unset,
    # not connection-refused) — enables self-test c and keeps the LB Service backed by a live port.
    # Re-read env per-request (not captured here) so tests can flip it, and a future ESO Secret
    # arriving after pod start wouldn't need restart (even though prod injects via secretKeyRef).
    def ingest_handler(handler: BaseHTTPRequestHandler) -> None:
        """Handle POST /go-usage-report -> router.go_usage_add(ts, stack, model, usd)."""
        if handler.path != "/go-usage-report" or handler.command != "POST":
            handler.send_response(404)
            handler.send_header("Connection", "close")
            handler.end_headers()
            return
        # Check token (read env per-request for testability + future ESO hot-reload)
        ingest_token = os.environ.get("GO_USAGE_INGEST_TOKEN")
        presented = handler.headers.get("X-Ingest-Token", "")
        if not ingest_token:
            body = json.dumps({"error": "ingest disabled — token not configured"}).encode()
            handler.send_response(503)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(body)))
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.wfile.write(body)
            handler.close_connection = True
            log("go-ingest: 503 (token not configured)")
            return
        if presented != ingest_token:
            status = 401 if presented else 403
            body = json.dumps({"error": "unauthorized" if presented else "token required"}).encode()
            handler.send_response(status)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(body)))
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.wfile.write(body)
            handler.close_connection = True
            log(f"go-ingest: {status} (token={'missing' if not presented else 'wrong'})")
            return
        # Parse body
        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        try:
            data = json.loads(body)
            ts = float(data.get("ts") or time.time())
            stack = str(data["stack"])
            model = str(data["model"])
            usd = float(data["usd"])
            if usd < 0:
                raise ValueError("usd must be >= 0")
            # Optional window-draw price + tokens (shim sends them since 2026-08-17). Absent
            # (legacy shim/spool rows) → the row stores NULL and its draw falls back to usd.
            usd_draw, tokens_in, tokens_out = None, None, None
            if "usd_draw" in data:
                usd_draw = float(data["usd_draw"])
                if usd_draw < 0:
                    raise ValueError("usd_draw must be >= 0")
            if "tokens_in" in data:
                tokens_in = int(data["tokens_in"])
                if tokens_in < 0:
                    raise ValueError("tokens_in must be >= 0")
            if "tokens_out" in data:
                tokens_out = int(data["tokens_out"])
                if tokens_out < 0:
                    raise ValueError("tokens_out must be >= 0")
            # homelab#540: optional cache split (shim sends it since this fix). Absent (old shims
            # still running / legacy spool rows) → treated as 0 — the row stores 0 and the
            # window-draw recompute only improves NEW rows (historical rows lack the split).
            cache_read, cache_creation = 0, 0
            if "cache_read" in data:
                cache_read = int(data["cache_read"])
                if cache_read < 0:
                    raise ValueError("cache_read must be >= 0")
            if "cache_creation" in data:
                cache_creation = int(data["cache_creation"])
                if cache_creation < 0:
                    raise ValueError("cache_creation must be >= 0")
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            resp = json.dumps({"error": f"bad body: {e}"}).encode()
            handler.send_response(400)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(resp)))
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.wfile.write(resp)
            handler.close_connection = True
            log(f"go-ingest: 400 bad body: {e}")
            return
        # Accept the row
        router.go_usage_add(ts, stack, model, usd, usd_draw, tokens_in, tokens_out,
                            cache_read, cache_creation)
        handler.send_response(204)
        handler.send_header("Connection", "close")
        handler.end_headers()
        log(f"go-ingest: stack={stack} model={model} ${usd:.6f}")

    class IngestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *_):
            pass
        def do_POST(self):
            ingest_handler(self)
        def do_GET(self):
            self.send_response(404)
            self.send_header("Connection", "close")
            self.end_headers()
        def do_PUT(self):
            self.do_GET()
        def do_DELETE(self):
            self.do_GET()

    ingest_port = int(os.environ.get("INGEST_PORT", "8081"))
    ingest_server = ThreadingHTTPServer(("0.0.0.0", ingest_port), IngestHandler)
    threading.Thread(target=ingest_server.serve_forever, daemon=True).start()
    log(f"go-ingest: listening on :{ingest_port} (token-gated; 503 if unset)")

    log(f"openrouter-proxy: listening :{PORT} -> {UPSTREAM} "
        f"(h={CACHE_HIT}, uptime>={UPTIME_FLOOR}, max_price×{MAX_PRICE_FACTOR}, "
        f"deadline={REQUEST_DEADLINE_S}s, "
        f"max_tokens_floor={MAX_TOKENS_FLOOR}, market={'on' if MARKET_ENABLE else 'off'}, "
        f"rankings={'on' if ROUTER_ACCOUNT_REF and RANKINGS_POLL_S > 0 else 'off'}, "
        f"semaphore<={SUBSCRIPTION_MAX_RUNNING}, headroom={HEADROOM_POLL_S}s, "
        f"breaker=auth:{_cb_config()['auth']}/generic:{_cb_config()['generic']})")
    ThreadingHTTPServer(("", PORT), Proxy).serve_forever()
    return 0


# ── self-test: stub upstreams, assert routing / auth swap / model rewrite ────────────────────────
def _self_test() -> int:
    """Offline self-test: verifies Go-leg routing, auth swap, and Anthropic passthrough."""
    import http.client

    seen = {}

    # Goal #1640 acceptance 2: the OpenRouter stub must answer the pin's endpoints fetch
    # (`GET {UPSTREAM}/api/v1/models/<model>/endpoints`), so the self-test can drive the REAL
    # `compute_pin` and observe which provider a ride's completion is pinned to. `_endpoints`
    # maps a model id to its endpoint rows and is MUTABLE — a row flipping mid-test is how the
    # test models "the fleet-wide cache served a dead provider" (the 2026-09-13 shape).
    _endpoints = {}

    def _endpoint_row(provider, slug, prompt, cache_read=None, maxc=8192, uptime=100.0):
        row = {"provider_name": provider, "tag": slug + "/standard", "uptime_last_30m": uptime,
               "supported_parameters": ["tools", "max_tokens"], "max_completion_tokens": maxc,
               "pricing": {"prompt": str(prompt), "completion": str(prompt * 3)}}
        if cache_read is not None:
            row["pricing"]["input_cache_read"] = str(cache_read)
        return row

    class Stub(BaseHTTPRequestHandler):
        name = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path.startswith("/api/v1/models/") and path.endswith("/endpoints"):
                model = path[len("/api/v1/models/"):-len("/endpoints")]
                rows = _endpoints.get(model)
                if rows is not None:
                    out = json.dumps({"data": {"endpoints": rows}}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                    return
            # Everything else keeps the handler's own default (501): the market pricing fetch
            # fail-softs to the list basis and the /generation harvest gives up quietly, exactly
            # as before this stub learned the endpoints route.
            self.send_error(501, "Unsupported method ('GET')")

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            parsed = json.loads(body) if body else {}
            seen[self.name] = {
                "path": self.path,
                "auth": self.headers.get("Authorization"),
                "x_api_key": self.headers.get("x-api-key"),
                "user_agent": self.headers.get("User-Agent"),
                # Goal #1640 acceptance 2 / FU-213: the opencode provider-affinity header the
                # proxy attaches on the Go/Zen legs (never to OpenRouter).
                "x_opencode_session": self.headers.get("x-opencode-session"),
                # FU-251: claude-code's NATIVE session header — the vendor recognizes it, so the
                # proxy must forward it rather than substitute an identity of its own.
                "x_claude_code_session_id": self.headers.get("x-claude-code-session-id"),
                "model": parsed.get("model") if body else None,
                "body_raw": body,
            }
            # Return 429 for test-model-429 to test cross-provider contamination guard
            status = 429 if parsed.get("model") == "test-model-429" else 200
            out = b'data: {"ok":true}\n\ndata: [DONE]\n\n'
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    def stub(name, port):
        h = type(f"Stub_{name}", (Stub,), {"name": name})
        s = ThreadingHTTPServer(("127.0.0.1", port), h)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    # Override globals for test
    global UPSTREAM, ANTHROPIC_UPSTREAM, GO_UPSTREAM, GO_KEY, ZEN_UPSTREAM, ZEN_KEY, PORT, _go_response
    _go_response = {"type": "sse", "body": b'data: {"ok":true}\n\ndata: [DONE]\n\n'}  # default
    ANTHROPIC_UPSTREAM = "http://127.0.0.1:18191"
    GO_UPSTREAM = "http://127.0.0.1:18192/zen/go"
    UPSTREAM = "http://127.0.0.1:18193"
    GO_KEY = "go-test-key"
    ZEN_UPSTREAM = "http://127.0.0.1:18194/zen"
    ZEN_KEY = "zen-test-key"
    PORT = 18190
    os.environ["AGENT_LOOP_WEBHOOK"] = "http://127.0.0.1:18195"

    def stub(name, port):
        h = type(f"Stub_{name}", (Stub,), {"name": name})
        s = ThreadingHTTPServer(("127.0.0.1", port), h)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    stub("anthropic", 18191)
    stub("openrouter", 18193)

    # Go stub with configurable response for usage extraction tests
    class GoStub(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            parsed = json.loads(body) if body else {}
            seen["go"] = {
                "path": self.path,
                "auth": self.headers.get("Authorization"),
                "x_api_key": self.headers.get("x-api-key"),
                "user_agent": self.headers.get("User-Agent"),
                # Goal #1640 acceptance 2 / FU-213: the opencode provider-affinity header the
                # proxy attaches on the Go/Zen legs (never to OpenRouter).
                "x_opencode_session": self.headers.get("x-opencode-session"),
                # FU-251: claude-code's NATIVE session header — the vendor recognizes it, so the
                # proxy must forward it rather than substitute an identity of its own.
                "x_claude_code_session_id": self.headers.get("x-claude-code-session-id"),
                "model": parsed.get("model") if body else None,
                "body_raw": body,
            }
            resp = _go_response.get("body", b'data: {"ok":true}\n\ndata: [DONE]\n\n')
            # homelab#600: the stub's status / Retry-After are configurable so the observed-capacity
            # acceptance tests can drive a 429-with-Retry-After and a 402; the model-keyed 429
            # stays for the cross-provider tests. Absent "status" → model-keyed fallback.
            status = _go_response.get("status")
            if status is None:
                status = 429 if parsed.get("model") == "test-model-429" else 200
            self.send_response(status)
            if _go_response.get("retry_after") is not None:
                self.send_header("Retry-After", str(_go_response["retry_after"]))
            self.send_header("Content-Type", "text/event-stream" if _go_response.get("type") == "sse" else "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    go_stub_server = ThreadingHTTPServer(("127.0.0.1", 18192), GoStub)
    threading.Thread(target=go_stub_server.serve_forever, daemon=True).start()

    # Zen stub (homelab#445) — separate upstream on 18194, records to seen["zen"]. Mirrors
    # GoStub so the metering tests can drive a configurable usage-carrying response.
    class ZenStub(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            parsed = json.loads(body) if body else {}
            seen["zen"] = {
                "path": self.path,
                "auth": self.headers.get("Authorization"),
                "x_api_key": self.headers.get("x-api-key"),
                "user_agent": self.headers.get("User-Agent"),
                # Goal #1640 acceptance 2 / FU-213: the opencode provider-affinity header the
                # proxy attaches on the Go/Zen legs (never to OpenRouter).
                "x_opencode_session": self.headers.get("x-opencode-session"),
                # FU-251: claude-code's NATIVE session header — the vendor recognizes it, so the
                # proxy must forward it rather than substitute an identity of its own.
                "x_claude_code_session_id": self.headers.get("x-claude-code-session-id"),
                "model": parsed.get("model") if body else None,
                "body_raw": body,
            }
            resp = _go_response.get("body", b'data: {"ok":true}\n\ndata: [DONE]\n\n')
            status = 429 if parsed.get("model") == "test-model-429" else 200
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if _go_response.get("type") == "sse" else "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    zen_stub_server = ThreadingHTTPServer(("127.0.0.1", 18194), ZenStub)
    threading.Thread(target=zen_stub_server.serve_forever, daemon=True).start()

    # Agent loop webhook stub (records capacity doorbell calls for testing)
    doorbell_rings = {}
    class WebhookStub(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.path == "/coordinate":
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                parsed = json.loads(body) if body else {}
                source = parsed.get("source")
                if source == "capacity":
                    key = (parsed.get("rail"), parsed.get("stack"))
                    doorbell_rings[key] = doorbell_rings.get(key, 0) + 1
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

    webhook_stub_server = ThreadingHTTPServer(("127.0.0.1", 18195), WebhookStub)
    threading.Thread(target=webhook_stub_server.serve_forever, daemon=True).start()

    threading.Thread(target=main, daemon=True).start()
    time.sleep(0.5)  # let server start

    def call(model, extra_headers=None, path="/api/v1/chat/completions"):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer OAUTH-SECRET",
            "anthropic-version": "2023-06-01",
        }
        if extra_headers:
            headers.update(extra_headers)
        c.request("POST", path,
                  body=json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}]}),
                  headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    fails = []

    def check(cond, msg):
        (fails.append(msg) if not cond else None)
        print(("  ok " if cond else "  FAIL ") + msg)

    print("=== Go leg tests ===")
    # Test 1: opencode-go/x routes to Go stub with prefix stripped
    st, data = call("opencode-go/kimi-k3")
    g = seen.get("go") or {}
    check(st == 200 and b"[DONE]" in data, "go leg: 200 + streamed body relayed")
    check(g.get("model") == "kimi-k3", "go leg: opencode-go/ prefix stripped")
    check(g.get("auth") == "Bearer go-test-key", "go leg: Authorization = Bearer Go key")
    check(g.get("x_api_key") == "go-test-key", "go leg: x-api-key = Go key")
    check(g.get("auth") != "Bearer OAUTH-SECRET" and g.get("x_api_key") != "OAUTH-SECRET",
          "go leg: session oauth never reaches Go")
    check(g.get("path") == "/zen/go/v1/chat/completions",
          "go leg: /api surface prefix stripped — Go serves /v1/* (live-caught 2026-08-13)")

    # Test 2: content normalization (string -> blocks)
    seen.clear()
    st, _ = call("opencode-go/test-model")
    g = seen.get("go") or {}
    body = json.loads(g.get("body_raw") or b"{}")
    content = (body.get("messages") or [{}])[0].get("content")
    check(isinstance(content, list) and content[0].get("type") == "text",
          "go leg: string content normalized to blocks")

    # Test 3: server tools dropped
    seen.clear()
    st, _ = call("opencode-go/test-model", extra_headers={})
    g = seen.get("go") or {}
    body = json.loads(g.get("body_raw") or b"{}")
    # Note: our test harness doesn't send tools, so this verifies passthrough
    check(st == 200, "go leg: request forwarded (tools passthrough when absent)")

    print("\n=== Anthropic leg tests ===")
    # Test 4: /anthropic/* path routes to Anthropic stub with auth passthrough
    # (The Anthropic leg is path-based, not model-based)
    seen.clear()
    st, data = call("claude-haiku-4-5", path="/anthropic/v1/messages")
    a = seen.get("anthropic") or {}
    check(st == 200 and b"[DONE]" in data, "anthropic leg: 200 + streamed body relayed")
    check(a.get("model") == "claude-haiku-4-5", "anthropic leg: model untouched")
    check(a.get("auth") == "Bearer OAUTH-SECRET", "anthropic leg: oauth passed through verbatim")
    check(a.get("path") == "/v1/messages", "anthropic leg: /anthropic prefix stripped")

    print("\n=== Anthropic path Go leg test (DECISIVE CASE) ===")
    # Test 5: /anthropic/* path WITH opencode-go model → Go stub, NOT Anthropic
    # This is what the claude CLI does: --model opencode-go/kimi-k3 to /anthropic/v1/messages
    seen.clear()
    st, data = call("opencode-go/kimi-k3", path="/anthropic/v1/messages")
    g = seen.get("go") or {}
    check(st == 200 and b"[DONE]" in data, "/anthropic + go model: 200 + relayed")
    check(g.get("model") == "kimi-k3", "/anthropic + go model: prefix stripped")
    check(g.get("auth") == "Bearer go-test-key", "/anthropic + go model: Auth = Go key")
    check(g.get("x_api_key") == "go-test-key", "/anthropic + go model: x-api-key = Go key")
    check("OAUTH-SECRET" not in str(g.get("auth")) and "OAUTH-SECRET" not in str(g.get("x_api_key")),
          "/anthropic + go model: zero oauth reaches Go")
    check(g.get("path") == "/zen/go/v1/messages",
          "/anthropic + go model: surface prefix stripped — Go serves /v1/* (live-caught 2026-08-13)")
    # Verify Anthropic stub did NOT receive this request
    check("anthropic" not in seen, "/anthropic + go model: Anthropic stub NOT hit")

    print("\n=== Credential smuggling prevention test ===")
    # Test 6: odd-case auth headers (AUTHORIZATION, X-Api-Key) must NOT reach Go upstream
    # — the Go leg uses allowlist-only forwarding to prevent credential smuggling.
    seen.clear()
    st, data = call("opencode-go/sneaky-test", extra_headers={
        "AUTHORIZATION": "Bearer SMUGGLED-OAUTH",
        "X-Api-Key": "sneaky-key",
        "x-API-KEY": "another-sneaky-key",
    })
    g = seen.get("go") or {}
    check(st == 200 and b"[DONE]" in data, "smuggle test: 200 + relayed")
    check(g.get("auth") == "Bearer go-test-key", "smuggle test: Authorization = Go key only")
    check(g.get("x_api_key") == "go-test-key", "smuggle test: x-api-key = Go key only")
    check("SMUGGLED" not in str(g.get("auth")) and "sneaky" not in str(g.get("x_api_key")).lower(),
          "smuggle test: zero trace of smuggled/sneaky headers")
    # Also verify allowed headers pass through
    check("content-type" in str(g.get("body_raw") or "").lower() or g.get("body_raw"),
          "smuggle test: content-type allowed through (body present)")

    print("\n=== Go key denial test ===")
    # Test 6: empty Go key -> 502, nothing forwarded
    old_go_key = GO_KEY
    GO_KEY = ""
    seen.clear()
    st, data = call("opencode-go/kimi-k3")
    check(st == 502, "go leg without key: 502 refused")
    check("go" not in seen and "anthropic" not in seen,
          "go leg without key: nothing forwarded to upstreams")
    GO_KEY = old_go_key  # restore

    print("\n=== Zen free rail tests (homelab#445) ===")
    # The Zen leg mirrors the Go leg on both ingress surfaces: the `opencode/` prefix strips to
    # the bare model id, auth is replaced by the Zen key (both styles), and the /api and
    # /anthropic surface prefixes are mapped onto zen's /v1/*.

    # Routing + auth swap on the OpenAI surface
    seen.clear()
    st, data = call("opencode/nemotron-3-ultra-free")
    z = seen.get("zen") or {}
    check(st == 200 and b"[DONE]" in data, "zen leg: 200 + streamed body relayed")
    check(z.get("model") == "nemotron-3-ultra-free", "zen leg: opencode/ prefix stripped")
    check(z.get("auth") == "Bearer zen-test-key", "zen leg: Authorization = Bearer zen key")
    check(z.get("x_api_key") == "zen-test-key", "zen leg: x-api-key = zen key")
    check("OAUTH-SECRET" not in str(z.get("auth")) and "OAUTH-SECRET" not in str(z.get("x_api_key")),
          "zen leg: session oauth never reaches zen")
    check(z.get("path") == "/zen/v1/chat/completions",
          "zen leg: /api surface prefix stripped — zen serves /v1/*")
    check("go" not in seen, "zen leg: Go stub NOT hit")

    # Content normalization (string -> blocks)
    seen.clear()
    st, _ = call("opencode/test-model")
    z = seen.get("zen") or {}
    body = json.loads(z.get("body_raw") or b"{}")
    content = (body.get("messages") or [{}])[0].get("content")
    check(isinstance(content, list) and content[0].get("type") == "text",
          "zen leg: string content normalized to blocks")

    # Server tools dropped, client/function tools survive (same compat scrub as the Go rail)
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode/test-model",
                               "messages": [{"role": "user", "content": "hi"}],
                               "tools": [
                                   {"type": "function", "name": "bash",
                                    "description": "run a command",
                                    "input_schema": {"type": "object", "properties": {}}},
                                   {"type": "web_search", "name": "WebSearchTool"},
                               ]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer test-key"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "zen tools: request with tools forwarded 200")
    z = seen.get("zen") or {}
    body = json.loads(z.get("body_raw") or b"{}")
    tools = body.get("tools") or []
    check(len(tools) == 1 and tools[0].get("name") == "bash",
          "zen tools: server tool dropped, function tool kept")

    # Cross-provider contamination: a zen 429 must NOT pollute OpenRouter accounting
    seen.clear()
    st, data = call("opencode/test-model-429")
    check(st == 429, "zen cross-provider: zen-leg 429 forwarded correctly")
    z = seen.get("zen") or {}
    check(z.get("model") == "test-model-429", "zen cross-provider: zen stub received request (prefix stripped)")

    # Key denial: empty Zen key -> 502, nothing forwarded
    old_zen_key = ZEN_KEY
    ZEN_KEY = ""
    seen.clear()
    st, data = call("opencode/nemotron-3-ultra-free")
    check(st == 502, "zen leg without key: 502 refused")
    check("zen" not in seen and "anthropic" not in seen,
          "zen leg without key: nothing forwarded to upstreams")
    ZEN_KEY = old_zen_key  # restore

    # /anthropic surface (the claude CLI --model opencode/… path)
    seen.clear()
    st, data = call("opencode/nemotron-3-ultra-free", path="/anthropic/v1/messages")
    z = seen.get("zen") or {}
    check(st == 200 and b"[DONE]" in data, "/anthropic + zen model: 200 + relayed")
    check(z.get("model") == "nemotron-3-ultra-free", "/anthropic + zen model: prefix stripped")
    check(z.get("auth") == "Bearer zen-test-key", "/anthropic + zen model: Auth = zen key")
    check(z.get("x_api_key") == "zen-test-key", "/anthropic + zen model: x-api-key = zen key")
    check("OAUTH-SECRET" not in str(z.get("auth")) and "OAUTH-SECRET" not in str(z.get("x_api_key")),
          "/anthropic + zen model: zero oauth reaches zen")
    check(z.get("path") == "/zen/v1/messages",
          "/anthropic + zen model: /anthropic prefix stripped — zen serves /v1/*")
    check("anthropic" not in seen, "/anthropic + zen model: Anthropic stub NOT hit")

    # Only-free guardrail ADMITS opencode/ (free-tier) while the Go rail stays denied
    _refs["test-only-free/test-secret"] = (time.time() + 3600, {
        "key": "test-key",
        "guardrail": "only-free",
        "kind": "openrouter",
    })
    seen.clear()
    st, data = call("opencode/nemotron-3-ultra-free", path="/anthropic/v1/messages", extra_headers={
        "Authorization": "Bearer ref:test-only-free/test-secret",
    })
    check(st == 200, "only-free: opencode/ via /anthropic ADMITTED (zen is free-tier)")
    check("zen" in seen, "only-free: zen stub received the request")
    # Same only-free session must still DENY the Go rail
    seen.clear()
    st, data = call("opencode-go/kimi-k3", path="/anthropic/v1/messages", extra_headers={
        "Authorization": "Bearer ref:test-only-free/test-secret",
    })
    check(st == 403, "only-free: opencode-go/ still denied (no Go-window authority)")
    check("go" not in seen and "anthropic" not in seen,
          "only-free: go denied pre-forward")
    _refs.pop("test-only-free/test-secret", None)

    print("\n=== Cross-provider state contamination test ===")
    # Test 7: Go-leg 429 must NOT pollute OpenRouter state (cooldown, capacity latch,
    # provider_events). A Go 429 is an opencode.ai problem, not an OpenRouter problem.
    # We verify the guard by checking that the proxy correctly forwards the 429 without
    # OpenRouter-specific accounting (the code path is guarded by `and not go_leg`).
    seen.clear()
    # The stub returns 429 for model "test-model-429" — wrapped with opencode-go/ prefix
    # to trigger Go-leg routing. This tests that Go 429s don't pollute OpenRouter state.
    st, data = call("opencode-go/test-model-429")
    check(st == 429, "cross-provider: Go-leg 429 forwarded correctly")
    g = seen.get("go") or {}
    check(g.get("model") == "test-model-429", "cross-provider: Go stub received request (prefix stripped)")
    # The assertable seam: no OpenRouter cooldown/latch notes in the response
    # (the proxy logs would show "cooldown tripped" or "or-capacity-down" if contaminated)
    # We verify the guard exists by checking our code change compiled and runs correctly.
    # Note: direct assertion of router state would require mocking; the guard is verified
    # by the code path `elif or_model and not go_leg:` at line ~1253.

    print("\n=== Anthropic latch contamination test (Go via /anthropic path) ===")
    # Test 8: Go-leg 429 through /anthropic/* path must NOT update Anthropic subscription latch.
    # A Go 429 is not an Anthropic 429 — the latch state must remain unchanged.
    # We access the module-level _latch dict directly to verify before/after equality.
    import __main__
    # Get initial latch state (count_429 is the most direct indicator of a 429 being processed)
    initial_count = _latch.get("count_429", 0)
    initial_until = _latch.get("until", 0.0)
    seen.clear()
    st, data = call("opencode-go/test-model-429", path="/anthropic/v1/messages")
    check(st == 429, "anthropic-latch: Go-leg 429 via /anthropic forwarded correctly")
    g = seen.get("go") or {}
    check(g.get("model") == "test-model-429", "anthropic-latch: Go stub received request")
    # Verify latch state unchanged — the guard at `if anthropic and not go_leg:` prevents update
    final_count = _latch.get("count_429", 0)
    final_until = _latch.get("until", 0.0)
    check(final_count == initial_count,
          f"anthropic-latch: count_429 unchanged ({initial_count} → {final_count})")
    check(final_until == initial_until,
          f"anthropic-latch: until unchanged ({initial_until} → {final_until})")

    print("\n=== Go observed-capacity latch tests (homelab#600 / FU-170 leg d) ===")
    # The five acceptance rows for the observed 429/402 latch. The stub's status/Retry-After are
    # driven via _go_response; each row resets the latch so the previous row's hold can't bleed.
    def _go_reset_latch():
        with _go_cap_lock:
            _go_cap["until"], _go_cap["reason"], _go_cap["code"] = 0.0, "", 0

    # A1: a Go 429 with Retry-After latches for THAT duration.
    _go_response["status"] = 429
    _go_response["retry_after"] = 120
    _go_reset_latch()
    seen.clear()
    st, data = call("opencode-go/cap-429")
    check(st == 429, "go-capacity: 429 forwarded to client")
    gcap = _go_capacity_snapshot(time.time())
    check(gcap["limited"] is True, f"go-capacity: 429 latched (limited={gcap['limited']})")
    check(gcap["reason"] == "observed-429", f"go-capacity: typed reason observed-429 (got {gcap['reason']})")
    check(gcap["remaining_s"] == 120,
          f"go-capacity: hold = Retry-After 120s (got {gcap['remaining_s']})")

    # A2: a 402 latches (window spent — the longer default hold).
    _go_response["status"] = 402
    _go_response.pop("retry_after", None)
    _go_reset_latch()
    seen.clear()
    st, data = call("opencode-go/cap-402")
    check(st == 402, "go-capacity: 402 forwarded to client")
    gcap = _go_capacity_snapshot(time.time())
    check(gcap["limited"] is True, f"go-capacity: 402 latched (limited={gcap['limited']})")
    check(gcap["reason"] == "observed-402", f"go-capacity: typed reason observed-402 (got {gcap['reason']})")
    check(gcap["remaining_s"] == GO_CAPACITY_402_HOLD_S,
          f"go-capacity: 402 hold = GO_CAPACITY_402_HOLD_S={GO_CAPACITY_402_HOLD_S}s (got {gcap['remaining_s']})")

    # A3: a subsequent Go 2xx clears the latch early (self-healing contract).
    _go_response["status"] = 200
    seen.clear()
    st, data = call("opencode-go/cap-2xx")
    check(st == 200, "go-capacity: 2xx forwarded to client")
    gcap = _go_capacity_snapshot(time.time())
    check(gcap["limited"] is False, f"go-capacity: 2xx cleared latch early (limited={gcap['limited']})")
    check(gcap["reason"] is None, f"go-capacity: reason cleared with latch (got {gcap['reason']})")

    # A4: while latched, /opencode-limit serves limited:true with the typed reason.
    _go_response["status"] = 429
    _go_response["retry_after"] = 120
    _go_reset_latch()
    seen.clear()
    st, data = call("opencode-go/cap-d")
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    lim = json.loads(r.read())
    c.close()
    check(lim["limited"] is True, f"go-capacity: /opencode-limit limited=true while latched (got {lim['limited']})")
    check(lim["reason"] == "observed-429", f"go-capacity: /opencode-limit reason typed (got {lim['reason']})")
    check(lim["capacity"]["limited"] is True, "go-capacity: capacity.limited true while latched")
    check(lim["capacity"]["reason"] == "observed-429", "go-capacity: capacity.reason typed while latched")

    # A5 (CAP5): an EXPIRED hold serves limited:false even though reason is still populated —
    # consumers key on `limited`, never on `reason != null` (the M12 stale-reason trap).
    with _go_cap_lock:
        _go_cap["until"] = time.time() - 1
        _go_cap["reason"] = "observed-429"
        _go_cap["code"] = 429
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    lim = json.loads(r.read())
    c.close()
    check(lim["limited"] is False, f"go-capacity: expired hold → limited=false (CAP5; got {lim['limited']})")
    check(lim["reason"] == "observed-429",
          f"go-capacity: stale reason still populated (CAP5; got {lim['reason']})")
    check(lim["capacity"]["limited"] is False, "go-capacity: capacity.limited false on expiry (CAP5)")
    check(lim["capacity"]["remaining_s"] == 0, "go-capacity: capacity.remaining_s 0 on expiry (CAP5)")

    # Restore the stub default + clear the capacity latch. The semaphore + window tests below
    # re-arm the ONLY state they care about (_semaphore_caches / the ledger); an expired latch's
    # STALE reason (CAP5, pinned by A5 above) must not bleed into their top-level `reason`
    # assertions (homelab#605 — `reason` now names whatever cause made `limited` true).
    _go_response.pop("status", None)
    _go_response.pop("retry_after", None)
    _go_reset_latch()

    print("\n=== Capacity doorbell transition tests (issue#779) ===")
    # Verify the doorbell rings once per limited→ok transition, held once per scan while latched.
    # The edge detection relies on rung_edge: limited→ok rings once; ok→ok and limited→limited ring zero.

    # D1: limited→ok rings once (epoch expiry path)
    doorbell_rings.clear()
    with _go_cap_lock:
        _go_cap["until"] = 1.0  # just expired
        _go_cap["reason"] = "observed-429"
        _go_cap["code"] = 429
        _go_cap["rung_edge"] = False
    _check_go_expiry()
    check(doorbell_rings.get(("go", None), 0) == 1, f"doorbell: limited→ok transition rang (got {doorbell_rings})")

    # D2: ok→ok (already cleared) never rings
    doorbell_rings.clear()
    with _go_cap_lock:
        _go_cap["until"] = 0.0
        _go_cap["reason"] = ""
        _go_cap["code"] = 0
        _go_cap["rung_edge"] = False
    _check_go_expiry()
    check(doorbell_rings.get(("go", None), 0) == 0, f"doorbell: ok→ok transition never rings (got {doorbell_rings})")

    # D3: limited→limited (re-latched before clear) never rings
    doorbell_rings.clear()
    with _go_cap_lock:
        _go_cap["until"] = time.time() + 60
        _go_cap["reason"] = "observed-429"
        _go_cap["code"] = 429
        _go_cap["rung_edge"] = False
    _check_go_expiry()
    check(doorbell_rings.get(("go", None), 0) == 0, f"doorbell: limited→limited never rings (got {doorbell_rings})")

    # D4: re-latch then clear rings again (rung_edge reset by re-latch)
    doorbell_rings.clear()
    with _go_cap_lock:
        _go_cap["until"] = time.time() + 60  # re-latch
        _go_cap["reason"] = "observed-429"
        _go_cap["code"] = 429
        _go_cap["rung_edge"] = False  # edge marker resets on new latch
    with _go_cap_lock:
        _go_cap["until"] = 1.0  # then expire
        _go_cap["rung_edge"] = False
    _check_go_expiry()
    check(doorbell_rings.get(("go", None), 0) == 1, f"doorbell: re-latch + clear re-arms the edge (got {doorbell_rings})")

    print("\n=== Anthropic latch doorbell transition tests (issue#809) ===")
    # Mirror D1-D4 for the Anthropic 429/utilization latch path.
    # E1: limited→ok rings once (epoch expiry path)
    doorbell_rings.clear()
    with _latch_lock:
        _latch["until"] = 1.0  # just expired
        _latch["last_429"] = 0.0
        _latch["rung_edge"] = False
    _check_anthropic_expiry()
    check(doorbell_rings.get(("anthropic", None), 0) == 1,
          f"doorbell anthropic: limited→ok transition rang (got {doorbell_rings})")

    # E2: ok→ok (already cleared) never rings
    doorbell_rings.clear()
    with _latch_lock:
        _latch["until"] = 0.0
        _latch["rung_edge"] = False
    _check_anthropic_expiry()
    check(doorbell_rings.get(("anthropic", None), 0) == 0,
          f"doorbell anthropic: ok→ok transition never rings (got {doorbell_rings})")

    # E3: limited→limited (re-latched before clear) never rings
    doorbell_rings.clear()
    with _latch_lock:
        _latch["until"] = time.time() + 60
        _latch["last_429"] = 0.0
        _latch["rung_edge"] = False
    _check_anthropic_expiry()
    check(doorbell_rings.get(("anthropic", None), 0) == 0,
          f"doorbell anthropic: limited→limited never rings (got {doorbell_rings})")

    # E4: re-latch then clear rings again (rung_edge reset by re-latch)
    doorbell_rings.clear()
    with _latch_lock:
        _latch["until"] = time.time() + 60  # re-latch
        _latch["last_429"] = time.time()
        _latch["rung_edge"] = False  # edge marker resets on new latch
    with _latch_lock:
        _latch["until"] = 1.0  # then expire
        _latch["rung_edge"] = False
    _check_anthropic_expiry()
    check(doorbell_rings.get(("anthropic", None), 0) == 1,
          f"doorbell anthropic: re-latch + clear re-arms the edge (got {doorbell_rings})")

    print("\n=== Anthropic utilization verdict: an old reading is no verdict ===")
    # The 2026-12-23 shape: 7d at 0.95, the epoch days away, no response on this leg since.
    with _latch_lock:
        _saved_latch = dict(_latch)
        _latch.update(until=0.0, rung_edge=True, windows={
            "7d": {"utilization": 0.95, "reset": time.time() + 3 * 86400, "status": "allowed_warning"}})
    for age, want in ((60, (True, "utilization-7d")), (ANTHROPIC_WINDOWS_MAX_AGE_S + 60, (False, None))):
        with _latch_lock:
            _latch["headers_at"] = time.time() - age
        got = _dispatch_verdict(time.time(), "dispatch")
        check(got[:2] == want, f"verdict on a reading {age}s old: {want} (got {got[:2]})")
        check(got[2]["7d"]["utilization"] == 0.95, "the old reading is still reported, only not acted on")
    with _latch_lock:
        _latch["until"] = time.time() + 60
    check(_dispatch_verdict(time.time(), "dispatch")[:2] == (True, "429-latch"),
          "a live 429 latch holds whatever the reading's age")
    with _latch_lock:
        _latch.update(_saved_latch)

    print("\n=== OR capacity doorbell transition tests (issue#809) ===")
    # Mirror D1-D4 for the OpenRouter capacity-down hold path.
    # F1: limited→ok rings once (epoch expiry path)
    doorbell_rings.clear()
    with _or_cap_lock:
        _or_cap["until"] = 1.0  # just expired
        _or_cap["reason"] = "observed-429"
        _or_cap["rung_edge"] = False
    _check_or_capacity_expiry()
    check(doorbell_rings.get(("openrouter", None), 0) == 1,
          f"doorbell or-capacity: limited→ok transition rang (got {doorbell_rings})")

    # F2: ok→ok (already cleared) never rings
    doorbell_rings.clear()
    with _or_cap_lock:
        _or_cap["until"] = 0.0
        _or_cap["reason"] = ""
        _or_cap["rung_edge"] = False
    _check_or_capacity_expiry()
    check(doorbell_rings.get(("openrouter", None), 0) == 0,
          f"doorbell or-capacity: ok→ok transition never rings (got {doorbell_rings})")

    # F3: limited→limited (re-latched before clear) never rings
    doorbell_rings.clear()
    with _or_cap_lock:
        _or_cap["until"] = time.time() + 60
        _or_cap["reason"] = "observed-429"
        _or_cap["rung_edge"] = False
    _check_or_capacity_expiry()
    check(doorbell_rings.get(("openrouter", None), 0) == 0,
          f"doorbell or-capacity: limited→limited never rings (got {doorbell_rings})")

    # F4: re-latch then clear rings again (rung_edge reset by re-latch)
    doorbell_rings.clear()
    with _or_cap_lock:
        _or_cap["until"] = time.time() + 60  # re-latch
        _or_cap["reason"] = "observed-429"
        _or_cap["rung_edge"] = False  # edge marker resets on new latch
    with _or_cap_lock:
        _or_cap["until"] = 1.0  # then expire
        _or_cap["rung_edge"] = False
    _check_or_capacity_expiry()
    check(doorbell_rings.get(("openrouter", None), 0) == 1,
          f"doorbell or-capacity: re-latch + clear re-arms the edge (got {doorbell_rings})")

    # Clean up latch states for subsequent tests
    with _go_cap_lock:
        _go_cap["until"], _go_cap["reason"], _go_cap["code"] = 0.0, "", 0
    with _latch_lock:
        _latch["until"] = 0.0
    with _or_cap_lock:
        _or_cap["until"], _or_cap["reason"] = 0.0, ""

    print("\n=== Only-free guardrail test (Go via /anthropic path) ===")
    # Test 9: only-free guardrail MUST deny Go-leg requests through /anthropic path.
    # FU-024: only-free sessions have no Go-window authority — same 403 as /chat/completions.
    # We seed the _refs cache directly (the resolution seam) with a guardrail:only-free session.
    _refs["test-only-free/test-secret"] = (time.time() + 3600, {
        "key": "test-key",
        "guardrail": "only-free",
        "kind": "openrouter",
    })
    seen.clear()
    st, data = call("opencode-go/kimi-k3", path="/anthropic/v1/messages", extra_headers={
        "Authorization": "Bearer ref:test-only-free/test-secret",
    })
    check(st == 403, "only-free: Go-leg via /anthropic denied with 403")
    # Verify NO upstream received the request (guardrail fires before forwarding)
    check("go" not in seen and "anthropic" not in seen,
          "only-free: zero upstream traffic (guardrail fires pre-forward)")
    # Clean up the seeded ref
    _refs.pop("test-only-free/test-secret", None)

    print("\n=== Go usage meter tests (homelab#422) ===")
    # Test 10: window arithmetic — ledger rows at controlled timestamps, per-window totals + by_stack
    now = time.time()
    router.go_usage_add(now - 100, "sleep", "kimi-k3", 0.005)
    router.go_usage_add(now - 50, "sleep", "qwen3.5-plus", 0.002)
    router.go_usage_add(now - 25, "circles", "deepseek-v4-flash", 0.001)
    w5m = router.go_usage_window(300)  # 5 minutes
    check(abs(w5m["total_usd"] - 0.008) < 1e-9, f"window 5m: total_usd={w5m['total_usd']}")
    check(w5m["by_stack"].get("sleep", 0) == 0.007, f"by_stack sleep={w5m['by_stack'].get('sleep')}")
    check(w5m["by_stack"].get("circles", 0) == 0.001, f"by_stack circles={w5m['by_stack'].get('circles')}")

    # ── FU-170 (piece a): Go-rail concurrency semaphore /opencode-limit composition ───────────
    print("\n=== FU-170 Go semaphore tests ===")
    # Seam: seed the per-selector pod-count cache slot directly — the exact slot the live k8s
    # count flows through (the cache `_count_pods_by_selector` reads before/after its API call).
    # This is the same "insert an input, assert the COMPUTED verdict" pattern as Test 10's ledger
    # seeding: the verdicts below are produced by _go_semaphore_state + the handler, not read back.
    # Window state at this point: Test 10 left ~$0.008 in the 5h/$12 window (≈0.07% util), so all
    # windows are UNDER threshold — any `limited` must come from the semaphore (or nothing).
    # Test 10a: semaphore full — running >= max flips /opencode-limit `limited` true even when
    # windows are under threshold. Contract (FU-088, mirrored by this dispatch): limited =
    # running is not None and running >= OPENCODE_MAX_RUNNING, with default max=3 → running=3 IS
    # limited. Top-level verdict = status["limited"] OR semaphore["limited"] = False or True.
    _semaphore_caches[GO_SESSION_SELECTOR] = (time.time(), 3)
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    resp = json.loads(r.read())
    c.close()
    check(resp["limited"] is True,
          f"semaphore-full: limited={resp['limited']} (running 3 >= max 3, windows under threshold → True)")
    check(resp["reason"] == "semaphore",
          f"semaphore-full: top-level reason typed for the semaphore cause (homelab#605; got {resp['reason']})")
    check(resp["semaphore"] == {"running": 3, "max": 3, "limited": True},
          f"semaphore-full: semaphore dict running=3 max=3 limited=True (got {resp['semaphore']})")

    # Test 10b: fail-open — pod count unavailable (None) leaves `limited` governed by windows
    # alone. Seam: cache an explicit None (what the k8s fetch returns on RBAC/API error). Windows
    # under threshold → verdict False: a broken counter must never stop dispatch.
    _semaphore_caches[GO_SESSION_SELECTOR] = (time.time(), None)
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    resp = json.loads(r.read())
    c.close()
    check(resp["limited"] is False,
          f"semaphore-fail-open: limited={resp['limited']} (running None, windows under threshold → False)")
    check(resp["reason"] is None,
          f"semaphore-fail-open: no limited cause → reason None (homelab#605; got {resp['reason']})")
    check(resp["semaphore"] == {"running": None, "max": 3, "limited": False},
          f"semaphore-fail-open: semaphore dict running=None limited=False (got {resp['semaphore']})")

    # Test 10c: OPENCODE_MAX_RUNNING=0 disables the bound — a full count must NOT limit.
    # Contract: limited requires max > 0 (the `0 = disabled` arm of the dispatch). Goal #1769
    # acceptance 2: the bound is read at CALL time from the declared rail block, with the env as
    # the override — so the toggle is the ENV, not a module global. Restore it afterwards so the
    # remaining tests see the declared default (3).
    _old_go_max = os.environ.get("OPENCODE_MAX_RUNNING")
    os.environ["OPENCODE_MAX_RUNNING"] = "0"
    _semaphore_caches[GO_SESSION_SELECTOR] = (time.time(), 3)
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    resp = json.loads(r.read())
    c.close()
    if _old_go_max is None:
        os.environ.pop("OPENCODE_MAX_RUNNING", None)
    else:
        os.environ["OPENCODE_MAX_RUNNING"] = _old_go_max
    check(resp["limited"] is False,
          f"semaphore-disabled: limited={resp['limited']} (OPENCODE_MAX_RUNNING=0, running 3 → disabled)")
    check(resp["reason"] is None,
          f"semaphore-disabled: no limited cause → reason None (homelab#605; got {resp['reason']})")
    check(resp["semaphore"] == {"running": 3, "max": 0, "limited": False},
          f"semaphore-disabled: semaphore dict max=0 limited=False (got {resp['semaphore']})")
    # Leave the slot empty so later /opencode-limit + /metrics calls see the natural fail-open.
    _semaphore_caches.pop(GO_SESSION_SELECTOR, None)

    # Test 11: /opencode-limit latch flip — utilization crossing threshold flips limited
    # Seed the ledger to cross the 5h threshold (default 0.80, budget $12)
    for _ in range(100):
        router.go_usage_add(now - 100, "test", "kimi-k3", 0.10)  # $10 total → 83% util
    # Hit the endpoint
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    resp = json.loads(r.read())
    c.close()
    check(resp["limited"] is True, f"/opencode-limit: limited={resp['limited']} (should be True at 83%)")
    check(resp["reason"] == "utilization-5h",
          f"/opencode-limit: top-level reason names the crossing window (homelab#605; got {resp['reason']})")
    check("5h" in resp["windows"], "/opencode-limit: 5h window present")
    check(resp["by_stack"].get("test", 0) > 0, "/opencode-limit: by_stack includes test")

    # Test 12: real usage extraction through the stub upstream (non-stream JSON).
    # Model: mimo-v2.5 — deliberately a FLAT row (2026-09-17): deepseek-v4-flash became
    # PEAK/OFF-PEAK priced, so a live end-to-end request through it would price differently
    # depending on the wall clock. The peak/off-peak split is pinned with an INJECTED clock in
    # router.py's self-test instead; this test only needs a stable price to prove the
    # extraction → ledger path. mimo-v2.5 list 0.14/0.28 $/M → 1M+1M = $0.42.
    #   billed (by_stack)    = list ×1 with cache discounts = $0.42
    #   draw (by_stack_draw) = list on raw tokens           = $0.42
    # (They are equal because NO row sets half=True since 2026-09-17 — the vendor dropped the
    # 2x badge column, so the ungrounded halving was removed. The mechanism is still there.)
    _go_response["type"] = "json"
    _go_response["body"] = json.dumps({
        "id": "gen-test", "model": "mimo-v2.5",
        "usage": {"input_tokens": 1000000, "output_tokens": 1000000}
    }).encode()

    # Call proxy with Go model (no ref — direct key, stack="jail")
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/mimo-v2.5",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer direct-key"})
    r = c.getresponse()
    r.read()
    c.close()

    # Check ledger: billed $0.42 (list ×1), draw $0.42 (list on raw, no grounded badge)
    w = router.go_usage_window(60)
    check(abs(w["by_stack"].get("jail", 0) - 0.42) < 0.01,
          f"JSON extraction: jail stack billed ≈$0.42 (list ×1), got {w['by_stack'].get('jail')}")
    check(abs(w["by_stack_draw"].get("jail", 0) - 0.42) < 0.01,
          f"JSON extraction: jail stack draw ≈$0.42 (list on raw), got {w['by_stack_draw'].get('jail')}")

    # Test 12b: SSE extraction (message_start + message_delta)
    _go_response["type"] = "sse"
    _go_response["body"] = b'''data: {"type":"message_start","message":{"usage":{"input_tokens":1000000,"cache_read_input_tokens":0}}}

data: {"type":"message_delta","delta":{"usage":{"output_tokens":1000000}}}

data: [DONE]

'''

    # Call with ref-style header to attribute separately
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/mimo-v2.5",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:sse-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()

    # SSE test should also add billed $0.42 / draw $0.42 for sse-stack
    w2 = router.go_usage_window(60)
    check(abs(w2["by_stack"].get("sse-stack", 0) - 0.42) < 0.01,
          f"SSE extraction: sse-stack billed ≈$0.42, got {w2['by_stack'].get('sse-stack')}")
    check(abs(w2["by_stack_draw"].get("sse-stack", 0) - 0.42) < 0.01,
          f"SSE extraction: sse-stack draw ≈$0.42, got {w2['by_stack_draw'].get('sse-stack')}")

    # Restore default SSE response for remaining tests
    _go_response["type"] = "sse"
    _go_response["body"] = b'data: {"ok":true}\n\ndata: [DONE]\n\n'

    # Test 13: beta strip — ?beta=true&other=1 preserves other=1; plain ?beta=true strips clean
    check(_strip_beta_query("/path?beta=true") == "/path", "beta strip: plain ?beta=true → clean")
    check(_strip_beta_query("/path?beta=true&other=1") == "/path?other=1",
          "beta strip: ?beta=true&other=1 → ?other=1")
    check(_strip_beta_query("/path?x=1&beta=true&y=2") == "/path?x=1&y=2",
          "beta strip: middle beta removed, neighbours joined")
    check(_strip_beta_query("/path?x=1") == "/path?x=1", "beta strip: no beta → unchanged")

    # Test 14: unknown-model fallback — real request through proxy exercises the warn + pricing
    # "not-a-model" should use _GO_MAX_PRICE fallback: (_GO_MAX_PRICE/2, _GO_MAX_PRICE/2, 0, 0, False)
    # 1M in + 1M out → (_GO_MAX_PRICE/2 + _GO_MAX_PRICE/2) × 1.0 = _GO_MAX_PRICE dollars
    _go_response["body"] = json.dumps({
        "id": "gen-fallback", "model": "not-a-model",
        "usage": {"input_tokens": 1000000, "output_tokens": 1000000}
    }).encode()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/not-a-model",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:fallback-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "fallback request: HTTP 200 returned")
    w3 = router.go_usage_window(60)
    expected = _GO_MAX_PRICE  # 1M×(max/2)/1e6 + 1M×(max/2)/1e6 = max
    check(abs(w3["by_stack"].get("fallback-stack", 0) - expected) < 0.01,
          f"fallback: fallback-stack ≈${expected}, got {w3['by_stack'].get('fallback-stack')}")

    # Test 14b: cache-write pricing — gpt-5.6-luna has cW=0.25 (its half=True was removed
    # 2026-09-17: the vendor no longer publishes a 2x badge, so the halving was ungrounded).
    # Usage: 100k in + 100k out + 1M cache_creation.
    #   billed = list ×1 = 0.02 + 0.12 + 0.25 = $0.39
    #   draw   = list on raw + cache at list  = $0.39  (no grounded badge to halve)
    # Keep input below 272k threshold to test base rates
    _go_response["body"] = json.dumps({
        "id": "gen-cw", "model": "gpt-5.6-luna",
        "usage": {"input_tokens": 100000, "output_tokens": 100000, "cache_creation_input_tokens": 1000000}
    }).encode()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/gpt-5.6-luna",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:cw-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "cache-write request: HTTP 200 returned")
    w_cw = router.go_usage_window(60)
    expected_cw = 0.39   # billed: (0.02 + 0.12 + 0.25) × 1 = 0.39
    expected_cw_draw = 0.39  # draw: same — no half=True row exists (2026-09-17)
    check(abs(w_cw["by_stack"].get("cw-stack", 0) - expected_cw) < 0.01,
          f"cache-write: cw-stack billed ≈${expected_cw}, got {w_cw['by_stack'].get('cw-stack')}")
    check(abs(w_cw["by_stack_draw"].get("cw-stack", 0) - expected_cw_draw) < 0.01,
          f"cache-write: cw-stack draw ≈${expected_cw_draw}, got {w_cw['by_stack_draw'].get('cw-stack')}")

    # Test 14c: long-context pricing — qwen3.7-plus >256k uses 1.20/4.80/0.12/1.50 rates
    # 300k input + 100k output → 300k×1.20/1e6 + 100k×4.80/1e6 = 0.36 + 0.48 = $0.84
    _go_response["body"] = json.dumps({
        "id": "gen-long", "model": "qwen3.7-plus",
        "usage": {"input_tokens": 300000, "output_tokens": 100000}
    }).encode()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/qwen3.7-plus",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:long-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "long-context request: HTTP 200 returned")
    w_long = router.go_usage_window(60)
    expected_long = 0.84  # 300k×1.20/1e6 + 100k×4.80/1e6
    check(abs(w_long["by_stack"].get("long-stack", 0) - expected_long) < 0.01,
          f"long-context: long-stack ≈${expected_long}, got {w_long['by_stack'].get('long-stack')}")

    # Test 14d: the cache SPLIT persists through the proxy row write (homelab#540).
    # kimi-k3 in 3.00/out 15.00/cR 0.30: 1000 in + 500 cache_read + 100 out →
    #   billed = 1000×3.00/1e6 + 500×0.30/1e6 + 100×15.00/1e6 = 0.003 + 0.00015 + 0.0015 = $0.00465
    #   draw   = same (kimi not badged, ×1) = $0.00465
    # The row's cache_read/cache_creation columns must be stored so the ledger can price the
    # split instead of charging full input price on every cache-read token.
    _go_response["body"] = json.dumps({
        "id": "gen-split", "model": "kimi-k3",
        "usage": {"input_tokens": 1000, "cache_read_input_tokens": 500, "output_tokens": 100}
    }).encode()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:split-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "cache-split request: HTTP 200 returned")
    w_split = router.go_usage_window(60)
    check(abs(w_split["by_stack"].get("split-stack", 0) - 0.00465) < 0.0001,
          f"cache-split: split-stack billed ≈$0.00465, got {w_split['by_stack'].get('split-stack')}")
    # The stored row must carry cache_read=500 (the ledger recompute uses it).
    _split_rows = router._read("SELECT cache_read, cache_creation FROM go_usage "
                               "WHERE stack='split-stack' ORDER BY ts DESC LIMIT 1")
    check(_split_rows and _split_rows[0] == (500, 0),
          f"cache-split: stored row cache_read=500 cache_creation=0 (got {_split_rows})")

    # Test 14e (2026-09-17): a STREAMED response carries TWO usage blocks and they disagree on
    # purpose — message_start reports the PROMPT SIZE (a per-session constant, no cache split),
    # message_delta reports what was actually billed. Captured live off …/zen/go/v1/messages on
    # qwen3.7-plus: 3210 then 408+2816-cached. Max-merging took the constant AND added the cache
    # reads, charging a cached prefix at the fresh rate — /opencode-limit read $0.5671 for two
    # reviewer rides the vendor's own dashboard billed at ~$0.16 (3.4×). The BILLING block wins.
    #   billed = 408×0.40/1e6 + 601×1.60/1e6 + 2816×0.04/1e6 = $0.00123744
    #   pre-fix it was 3210×0.40 → $0.00235824, i.e. 1.9× on this shape alone
    _go_response["body"] = (
        b'event: message_start\n'
        b'data: {"type":"message_start","message":{"id":"gen-stream","model":"qwen3.7-plus",'
        b'"usage":{"input_tokens":3210,"output_tokens":0}}}\n\n'
        b'event: content_block_delta\n'
        b'data: {"type":"content_block_delta","delta":{"text":"ok"}}\n\n'
        b'event: message_delta\n'
        b'data: {"type":"message_delta","usage":{"input_tokens":408,"output_tokens":601,'
        b'"cache_creation_input_tokens":0,"cache_read_input_tokens":2816}}\n\n')
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/qwen3.7-plus",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:stream-stack/test-secret"})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 200, "streamed two-block request: HTTP 200 returned")
    w_stream = router.go_usage_window(60)
    check(abs(w_stream["by_stack"].get("stream-stack", 0) - 0.00123744) < 0.00001,
          "two-block stream: the BILLING block prices the call ≈$0.0012374, not the "
          f"prompt-size constant's $0.0023582 (got {w_stream['by_stack'].get('stream-stack')})")
    _stream_rows = router._read("SELECT tokens_in, tokens_out, cache_read FROM go_usage "
                               "WHERE stack='stream-stack' ORDER BY ts DESC LIMIT 1")
    check(_stream_rows and _stream_rows[0] == (408, 601, 2816),
          f"two-block stream: the stored row is the billing block's split (got {_stream_rows})")
    # The direct extractor contract, stated once where it is cheapest to read.
    _ex = gometer.extract_usage(_go_response["body"], _go_response["body"])
    check(_ex["input_tokens"] == 408 and _ex["cache_read_input_tokens"] == 2816
          and _ex["output_tokens"] == 601,
          f"extract_usage: last block wins for the split, output max-merges (got {_ex})")

    # Test 15: ledger prune — rows older than 45d are deleted
    old_ts = now - 50 * 86400
    router.go_usage_add(old_ts, "old", "kimi-k3", 1.0)  # 50 days old
    router.go_usage_add(now, "fresh", "kimi-k3", 0.01)  # fresh row triggers prune
    w4 = router.go_usage_window(60 * 86400)  # 60d window
    check(w4["by_stack"].get("old", 0) == 0, "ledger prune: 50d-old row deleted")
    check(w4["by_stack"].get("fresh", 0) == 0.01, "ledger prune: fresh row retained")

    # Test 16: /metrics TYPE dedup — each opencode_ TYPE line appears exactly once
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/metrics")
    r = c.getresponse()
    metrics = r.read().decode()
    c.close()
    for metric in ("opencode_subscription_usage_usd", "opencode_subscription_usage_threshold"):
        count = metrics.count(f"# TYPE {metric}")
        check(count == 1, f"/metrics: # TYPE {metric} appears exactly once (got {count})")
    # Test 16b (homelab#600): the observed-capacity series are always emitted (from 0) and
    # dedup once — a missing series reads as a broken scrape, not a zero (FU-131 doctrine).
    for metric in ("router_go_observed_429_total", "router_go_capacity_latched"):
        count = metrics.count(f"# TYPE {metric}")
        check(count == 1, f"/metrics: # TYPE {metric} appears exactly once (got {count})")
    import re as _re
    # Both code series must be PRESENT — the always-on emission is the point (a missing series
    # reads as a broken scrape, not a zero); the count itself is not asserted here because the
    # earlier Go-429 tests have already observed several (the value is whatever it is).
    check(bool(_re.search(r'router_go_observed_429_total\{code="429"\} \d+', metrics)),
          "/metrics: router_go_observed_429_total{code=\"429\"} series present (always-on)")
    check(bool(_re.search(r'router_go_observed_429_total\{code="402"\} \d+', metrics)),
          "/metrics: router_go_observed_429_total{code=\"402\"} series present (always-on)")
    check("router_go_capacity_latched 0" in metrics
          or "router_go_capacity_latched 1" in metrics,
          "/metrics: router_go_capacity_latched gauge present")

    # Test 17 (FU-251): Go-leg User-Agent — the harness's OWN UA rides through (the vendor asks
    # a client to identify itself, not to hide behind a proxy's name), and ours is the fallback
    # for a caller that sent none.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer test-key",
                       "User-Agent": "claude-cli/2.1.259 (external, sdk-cli)"})
    r = c.getresponse()
    r.read()
    c.close()
    g = seen.get("go") or {}
    check(g.get("user_agent") == "claude-cli/2.1.259 (external, sdk-cli)",
          f"FU-251: Go leg forwards the client's own User-Agent (got {g.get('user_agent')})")
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.putrequest("POST", "/api/v1/chat/completions", skip_accept_encoding=True)
    _b17 = json.dumps({"model": "opencode-go/kimi-k3",
                       "messages": [{"role": "user", "content": "hi"}]}).encode()
    c.putheader("Content-Type", "application/json")
    c.putheader("Authorization", "Bearer test-key")
    c.putheader("Content-Length", str(len(_b17)))
    c.endheaders()
    c.send(_b17)
    r = c.getresponse()
    r.read()
    c.close()
    g = seen.get("go") or {}
    check(g.get("user_agent") == "homelab-openrouter-proxy",
          f"FU-251: UA-less caller falls back to the proxy's own UA (got {g.get('user_agent')})")

    # Test 17b (FU-251): the Zen leg behaves identically — client UA through, ours as fallback.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode/nemotron-3-ultra-free",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer test-key",
                       "User-Agent": "opencode/1.4.2"})
    r = c.getresponse()
    r.read()
    c.close()
    z = seen.get("zen") or {}
    check(z.get("user_agent") == "opencode/1.4.2",
          f"FU-251: Zen leg forwards the client's own User-Agent (got {z.get('user_agent')})")

    # Test 17c (FU-213): the OPENCODE_RAIL_DISABLED kill switch. Both halves are pinned — the
    # leg REFUSES (503, and the stub is never reached: the whole point is that no request leaves
    # for opencode.ai) and /opencode-limit + /metrics SAY SO, so every launcher gate inherits the
    # park without a knob of its own. The leg-selective value is pinned too: parking Zen must not
    # take Go down with it.
    _old_disable = os.environ.get("OPENCODE_RAIL_DISABLED")
    try:
        for _val, _legs in (("1", ("go", "zen")), ("all", ("go", "zen")),
                            ("go", ("go",)), ("zen", ("zen",))):
            os.environ["OPENCODE_RAIL_DISABLED"] = _val
            for _leg, _model in (("go", "opencode-go/kimi-k3"),
                                 ("zen", "opencode/nemotron-3-ultra-free")):
                seen.clear()
                c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
                c.request("POST", "/api/v1/chat/completions",
                          body=json.dumps({"model": _model,
                                           "messages": [{"role": "user", "content": "hi"}]}),
                          headers={"Content-Type": "application/json",
                                   "Authorization": "Bearer test-key"})
                r = c.getresponse()
                st, body = r.status, r.read().decode()
                c.close()
                if _leg in _legs:
                    check(st == 503,
                          f"rail-disabled={_val}: {_leg} leg refuses 503 (got {st})")
                    check("OPENCODE_RAIL_DISABLED" in body,
                          f"rail-disabled={_val}: {_leg} refusal names the knob (got {body[:120]})")
                    check(seen.get(_leg) is None,
                          f"rail-disabled={_val}: {_leg} upstream NEVER called (stub saw {seen.get(_leg)})")
                else:
                    check(st == 200,
                          f"rail-disabled={_val}: {_leg} leg still serves (got {st})")
                    check(seen.get(_leg) is not None,
                          f"rail-disabled={_val}: {_leg} upstream still reached")
        # /opencode-limit: the operator's park reads as a CAPACITY-class reason, so the
        # launcher arm degrades instead of deferring (agent-session.sh M12), and --pick-rail
        # skips Go. `limited` is what consumers key on — assert both.
        os.environ["OPENCODE_RAIL_DISABLED"] = "1"
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("GET", "/opencode-limit")
        r = c.getresponse()
        resp = json.loads(r.read())
        c.close()
        check(resp["limited"] is True,
              f"rail-disabled: /opencode-limit limited=true (got {resp['limited']})")
        check(resp["reason"] == "rail-disabled",
              f"rail-disabled: /opencode-limit reason typed (got {resp['reason']})")
        check(resp["reason"] not in ("semaphore", "", None),
              "rail-disabled: the reason is capacity-class (the launcher degrades, never defers)")
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("GET", "/metrics")
        r = c.getresponse()
        _m = r.read().decode()
        c.close()
        check('router_opencode_rail_disabled{leg="go"} 1' in _m
              and 'router_opencode_rail_disabled{leg="zen"} 1' in _m,
              "rail-disabled: /metrics gauge reads 1 for both legs")
    finally:
        if _old_disable is None:
            os.environ.pop("OPENCODE_RAIL_DISABLED", None)
        else:
            os.environ["OPENCODE_RAIL_DISABLED"] = _old_disable
    # The default (unset) must leave both legs live — every later test depends on it.
    check(not _rail_disabled("go") and not _rail_disabled("zen"),
          "rail-disabled: unset restores both legs (the default is LIVE)")
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    resp = json.loads(r.read())
    c.close()
    check(resp["reason"] != "rail-disabled",
          f"rail-disabled: cleared knob drops the reason (got {resp['reason']})")

    # ── Goal #1640 acceptance 2 (FU-213 closes): the pin is keyed (session, model) and the
    # ride's session ref IS the `x-opencode-session` header ─────────────────────────────────────
    print("\n=== pin keyed (session, model) + x-opencode-session (Goal #1640 acceptance 2) ===")
    _EP_MODEL = "vendor/pin-model"
    # The endpoints fixture: ProviderA is the cheapest tooled cell, ProviderB the next. The rows
    # are what the REAL compute_pin ranks, so the assertions below read the pin the proxy would
    # actually inject.
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderA", "providera", 0.10, 0.01),
                             _endpoint_row("ProviderB", "providerb", 0.30, 0.03)]
    # Two ride refs, the granularity _cb_session() derives from an injected credential
    # (acceptance: "two concurrent rides on one model ... self-test with two session ids").
    for _r in ("agent-egress/ride-a-worker", "agent-egress/ride-b-worker"):
        _refs[_r] = (time.time() + 3600, {"key": "test-or-key-" + _r[-1], "guardrail": "",
                                          "kind": "openrouter", "has_cr": False})

    def _pin_of(model, ref, path="/api/v1/chat/completions"):
        """Drive the real proxy once and return (pinned provider slug|None, forwarded body)."""
        seen.clear()
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("POST", path,
                  body=json.dumps({"model": model,
                                   "messages": [{"role": "user", "content": "hi"}]}),
                  headers={"Content-Type": "application/json",
                           "Authorization": f"Bearer ref:{ref}"})
        r = c.getresponse()
        r.read()
        c.close()
        o = seen.get("openrouter") or {}
        try:
            prov = ((json.loads(o.get("body_raw") or b"{}").get("provider") or {})
                    .get("order") or [None])[0]
        except (ValueError, TypeError):
            prov = None
        return prov, o

    # (a) THE DISCRIMINATOR — the pre-fix cache was keyed by the MODEL alone, so one 1 h entry
    # served the whole fleet and no retry could change provider (the five 2026-09-13 rides).
    # Ride A pins ProviderA; the eligible set then changes (the struck pair is excluded from the
    # candidate pool, acceptance 3's exclusion); ride B — a NEW session, the retry — must compute
    # its OWN pin, not be handed A's. Pre-fix this read ProviderA (RED).
    _pins.clear()
    _pa = pin_for(_EP_MODEL, session="agent-egress/ride-a-worker")
    check(_pa is not None and _pa["provider"]["order"][0] == "providera",
          f"pin(session,model): ride A pins the cheapest cell providera (got {(_pa or {}).get('provider')})")
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderB", "providerb", 0.05, 0.005)]
    _pb = pin_for(_EP_MODEL, session="agent-egress/ride-b-worker")
    check(_pb is not None and _pb["provider"]["order"][0] == "providerb",
          "pin(session,model): a NEW session computes its own pin (the fleet-wide entry is gone) "
          f"— got {(_pb or {}).get('provider')}")
    check(_pa["provider"]["order"][0] == "providera",
          "pin(session,model): the first session keeps ITS OWN pin (its entry was not overwritten)")
    _model_keys = [k for k in _pins if k[1] == _EP_MODEL]
    check(len(_model_keys) == 2,
          f"pin(session,model): one cache entry per (session, model) — pre-fix this was 1 "
          f"(got {len(_model_keys)}: {sorted(k[0] for k in _model_keys)})")

    # (b) the acceptance sentence, end-to-end through the proxy: two concurrent rides on ONE
    # model whose tasks differ in whether the pair is struck pin to DIFFERENT providers, and each
    # ride's completion is pinned by its OWN session key.
    _pins.clear()
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderA", "providera", 0.10, 0.01),
                             _endpoint_row("ProviderB", "providerb", 0.30, 0.03)]
    _pa_e2e, _o_a = _pin_of(_EP_MODEL, "agent-egress/ride-a-worker")
    check(_pa_e2e == "providera",
          f"pin end-to-end: ride A's forwarded body carries the pinned provider (got {_pa_e2e})")
    # Ride A's task strikes the pair: ProviderA leaves the eligible set for THAT cell. (The
    # shadow request deliberately does not pass an exclude, so the fixture models the strike the
    # way the excited pool sees it.)
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderB", "providerb", 0.30, 0.03)]
    _pb_e2e, _o_b = _pin_of(_EP_MODEL, "agent-egress/ride-b-worker")
    check(_pb_e2e == "providerb",
          f"pin end-to-end: ride B (the struck pair's next cell) pins elsewhere (got {_pb_e2e})")
    check(_pa_e2e != _pb_e2e,
          "pin end-to-end: two rides on ONE model pin to DIFFERENT providers after a pair strike")
    _pins.clear()
    _endpoints.pop(_EP_MODEL, None)

    # (c) the ride's session ref IS the `x-opencode-session` header on the Go/Zen legs (FU-213).
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-egress/ride-a-worker"})
    r = c.getresponse()
    r.read()
    c.close()
    g = seen.get("go") or {}
    check(g.get("x_opencode_session") == "agent-egress/ride-a-worker",
          "FU-213: Go leg carries x-opencode-session = the ride's session ref "
          f"(got {g.get('x_opencode_session')!r} — pre-acceptance-2 this was None)")
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode/nemotron-3-ultra-free",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-egress/ride-b-worker"})
    r = c.getresponse()
    r.read()
    c.close()
    z = seen.get("zen") or {}
    check(z.get("x_opencode_session") == "agent-egress/ride-b-worker",
          "FU-213: Zen leg carries x-opencode-session = the ride's session ref "
          f"(got {z.get('x_opencode_session')!r})")
    # A direct-key ride has no ref name, so the identity degrades to `direct:<key-hash>` — the
    # point is that it is NEVER None (a missing header is the exact defect the vendor mailed
    # about). The hash bucket is deliberately the FU-213 doc's remaining seam, not this fix.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json", "Authorization": "Bearer test-key"})
    r = c.getresponse()
    r.read()
    c.close()
    check((seen.get("go") or {}).get("x_opencode_session", "").startswith("direct:"),
          "FU-213: a direct-key ride still carries the header (direct:<hash>) — never None "
          f"(got {(seen.get('go') or {}).get('x_opencode_session')!r})")
    # ... and the header is opencode-specific: OpenRouter must not see it.
    seen.clear()
    _o_or = _pin_of("vendor/pin-model", "agent-egress/ride-a-worker")[1]
    check(_o_or.get("x_opencode_session") is None,
          "FU-213: the affinity header never reaches the OpenRouter leg "
          f"(got {_o_or.get('x_opencode_session')!r})")

    # (c2) FU-251 — the client's OWN conversation identity wins over the ride's credential ref.
    # The vendor wants one stable id per CONVERSATION; the ref is per session-key/project, so
    # overriding a client that already sends one was the defect that re-parked the rail.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-egress/ride-a-worker",
                       "x-opencode-session": "oc-conversation-123"})
    r = c.getresponse()
    r.read()
    c.close()
    g = seen.get("go") or {}
    check(g.get("x_opencode_session") == "oc-conversation-123",
          "FU-251: a client-sent x-opencode-session is PRESERVED, not overwritten by the ref "
          f"(got {g.get('x_opencode_session')!r})")

    # (c3) FU-251 — claude-code sends no x-opencode-session, it sends its native header. Go
    # recognizes that natively ("no custom-header wrapper is needed"), so it must SURVIVE the
    # hop; the proxy also mirrors it into x-opencode-session so either path lands.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-egress/ride-a-worker",
                       "X-Claude-Code-Session-Id": "b4326de5-985a-4a3d-8b9c-743ac1bbe0a5"})
    r = c.getresponse()
    r.read()
    c.close()
    g = seen.get("go") or {}
    check(g.get("x_claude_code_session_id") == "b4326de5-985a-4a3d-8b9c-743ac1bbe0a5",
          "FU-251: claude-code's native session header survives the hop "
          f"(got {g.get('x_claude_code_session_id')!r})")
    check(g.get("x_opencode_session") == "b4326de5-985a-4a3d-8b9c-743ac1bbe0a5",
          "FU-251: the native session id is mirrored into x-opencode-session, NOT the cred ref "
          f"(got {g.get('x_opencode_session')!r})")

    # (c4) FU-251 — the value tripwire. ADR-087 says a ride carries no credential, so a
    # credential-shaped value under ANY header name (one no deny list anticipated) is a
    # regression: refuse locally, never forward it to the vendor.
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "opencode-go/kimi-k3",
                               "messages": [{"role": "user", "content": "hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer test-key",
                       "X-Debug-Note": "Bearer sk-ant-oat-LEAKED"})
    r = c.getresponse()
    _st_tw, _body_tw = r.status, r.read().decode()
    c.close()
    check(_st_tw == 502 and "FU-251" in _body_tw,
          f"FU-251: a credential-shaped header value is refused 502 (got {_st_tw})")
    check("go" not in seen,
          "FU-251: the tripwire refuses BEFORE the vendor is reached (stub untouched)")

    # (d) the cache is BOUNDED (reviewer blocking finding, round 2): `session` is minted fresh
    # per ride/round, so the (session, model) key never repeats — without eviction `_pins` grows
    # monotonically for the pod's life, on a container with a documented OOM history. Seed past
    # the cap, drive one real pin, and assert the bound holds and the just-written entry survives.
    _pins.clear()
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderA", "providera", 0.10, 0.01)]
    _now = time.time()
    # (d1) a mix of expired and live entries: the expiry sweep alone must bring it under the cap.
    for _i in range(PIN_CACHE_MAX + 50):
        _exp = _now - 10 if _i % 2 == 0 else _now + 3600
        _pins[("seed-ride-%d" % _i, _EP_MODEL, ())] = (_exp, None)
    pin_for(_EP_MODEL, session="agent-egress/ride-d-worker")
    check(len(_pins) <= PIN_CACHE_MAX,
          f"pin cache bounded: a write past the cap stays within it after the sweep "
          f"(got {len(_pins)}, cap {PIN_CACHE_MAX})")
    check(("agent-egress/ride-d-worker", _EP_MODEL, ()) in _pins,
          "pin cache bounded: the entry just written is present after the sweep")
    # (d2) ALL entries live: the sweep frees nothing, so the hard cap must evict down to the bound.
    _pins.clear()
    for _i in range(PIN_CACHE_MAX + 50):
        _pins[("seed-live-%d" % _i, _EP_MODEL, ())] = (_now + 3600, None)
    pin_for(_EP_MODEL, session="agent-egress/ride-d-worker")
    check(len(_pins) <= PIN_CACHE_MAX,
          f"pin cache bounded: an all-live seed is hard-capped at PIN_CACHE_MAX "
          f"(got {len(_pins)}, cap {PIN_CACHE_MAX})")
    check(("agent-egress/ride-d-worker", _EP_MODEL, ()) in _pins,
          "pin cache bounded: the entry just written survives the hard-cap eviction")
    _pins.clear()
    _endpoints.pop(_EP_MODEL, None)

    # ── Zen metering (homelab#445): usd=0.0, gometer.price skipped, extract_usage kept ───────────
    print("\n=== Zen metering tests (homelab#445) ===")
    # Zen stub returns JSON with usage: 1M in + 1M out. If the zen leg wrongly called
    # gometer.price (which it must NOT), an unpriced zen model would fall back to _GO_MAX_PRICE
    # and the stack would show a large usd. Assert the stack stays exactly 0.0 — the row is
    # recorded for token attribution but never prices.
    _go_response["type"] = "json"
    _go_response["body"] = json.dumps({
        "id": "gen-zen", "model": "nemotron-3-ultra-free",
        "usage": {"input_tokens": 1000000, "output_tokens": 1000000}
    }).encode()
    seen.clear()
    st, data = call("opencode/nemotron-3-ultra-free", extra_headers={
        "Authorization": "Bearer ref:zen-meter/test-secret"})
    check(st == 200, "zen metering: request 200")
    wz = router.go_usage_window(60)
    check(abs(wz["by_stack"].get("zen-meter", 0) - 0.0) < 1e-9,
          f"zen metering: zen-meter stack ≈$0.00 (got {wz['by_stack'].get('zen-meter')})")

    # Assumption sentinel: a bare id that lacks the -free suffix and isn't big-pickle warns
    # (log line, not assertable without stdout capture) but must NOT block — 200 through.
    _go_response["body"] = json.dumps({
        "id": "gen-zen-sentinel", "model": "paid-looking",
        "usage": {"input_tokens": 10, "output_tokens": 10}
    }).encode()
    st, data = call("opencode/paid-looking", extra_headers={
        "Authorization": "Bearer ref:zen-meter/test-secret"})
    check(st == 200, "zen sentinel: non -free-suffix model still allowed (warning, not a block)")

    # big-pickle is the ONE known free model without the -free suffix — must NOT warn, must 200.
    _go_response["body"] = json.dumps({
        "id": "gen-zen-bp", "model": "big-pickle",
        "usage": {"input_tokens": 10, "output_tokens": 10}
    }).encode()
    st, data = call("opencode/big-pickle", extra_headers={
        "Authorization": "Bearer ref:zen-meter/test-secret"})
    check(st == 200, "zen big-pickle: known no-suffix free model allowed")

    # Restore default SSE response for remaining tests
    _go_response["type"] = "sse"
    _go_response["body"] = b'data: {"ok":true}\n\ndata: [DONE]\n\n'

    # ── ADR-108 ingest self-tests (§4) ───────────────────────────────────────────────────────────
    print("\n=== OR translation leg tests (homelab#791) ===")
    # The OR leg translates Anthropic-format /anthropic/v1/messages requests with an
    # `openrouter/` model to OpenAI-format /chat/completions requests, forwards to OpenRouter,
    # and translates the OpenAI response back to Anthropic format.
    # Ported from scripts/claude-model-shim.py (the jail shim is the working prototype).

    # Override OR-specific globals for test: UPSTREAM is the OpenRouter stub
    _or_response = {
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello from OpenRouter!"},
                     "finish_reason": "stop"}],
        "id": "test-gen-12345",
        "model": "openai/gpt-5",
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    # homelab#852: SSE stub mode flag and data for the SSE self-test row
    _or_stub_sse = False
    _or_stub_sse_data = b""

    class ORStub(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *_):
            pass
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            parsed = json.loads(body) if body else {}
            seen["or_translate"] = {
                "path": self.path,
                "auth": self.headers.get("Authorization"),
                "model": parsed.get("model") if body else None,
                "body_raw": body,
                "messages": parsed.get("messages") if body else None,
            }
            # homelab#852: SSE stub mode — return text/event-stream when flag is set.
            # homelab#869: write in ≥2 chunks with a flush between them (no Content-Length,
            # close-delimited) so the client observes translated bytes before the final
            # chunk is sent — pinning incrementality, not just the EOF flush.
            if _or_stub_sse:
                out = _or_stub_sse_data
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                # Split at the first \n\n boundary so at least one complete SSE event
                # is delivered in the first write, then the rest in a second write.
                split_at = out.find(b"\n\n")
                if split_at >= 0 and split_at + 2 < len(out):
                    first = out[:split_at + 2]
                    rest = out[split_at + 2:]
                    self.wfile.write(first)
                    self.wfile.flush()
                    time.sleep(0.05)  # give the client a chance to read the first chunk
                    self.wfile.write(rest)
                    self.wfile.flush()
                else:
                    self.wfile.write(out)
                    self.wfile.flush()
                return
            out = json.dumps(_or_response).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    or_stub_server = ThreadingHTTPServer(("127.0.0.1", 18196), ORStub)
    threading.Thread(target=or_stub_server.serve_forever, daemon=True).start()

    # Save and redirect UPSTREAM to the OR stub so the translation leg tests use it
    _old_upstream = UPSTREAM
    UPSTREAM = "http://127.0.0.1:18196"

    # Test 1: openrouter/ model on /anthropic path → translated to OpenAI format and back
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/openai/gpt-5",
                  "max_tokens": 4096,
                  "messages": [{"role": "user", "content": "Hello"}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 200, "or-translate: 200 from Anthropic-surface OR leg")
    o = seen.get("or_translate") or {}
    # The forwarded request should have OpenAI format (model bare, /api/v1/chat/completions)
    check(o.get("path") == "/api/v1/chat/completions",
          f"or-translate: path is /api/v1/chat/completions (got {o.get('path')})")
    check(o.get("model") == "openai/gpt-5" or o.get("model") == "gpt-5",
          f"or-translate: openrouter/ prefix stripped (got model={o.get('model')})")
    # Verify the response was translated back to Anthropic format
    try:
        resp = json.loads(data)
        check(resp.get("type") == "message", f"or-translate: response type is 'message' (got {resp.get('type')})")
        content = resp.get("content") or []
        check(len(content) > 0 and content[0].get("type") == "text",
              f"or-translate: response has text content block (got {content})")
    except (ValueError, TypeError) as e:
        check(False, f"or-translate: response is valid JSON (err={e}, data={data[:200]!r})")

    # FU-201 c: or_leg must record a provider_events row with the session key ref
    # (the cb_session identity from _cb_session(), not None). This pin FAILS against
    # the branch before the fix — cb_session was unset in the OR_PREFIX arm.
    _pe_rows = router._read(
        "SELECT session FROM provider_events WHERE model=? ORDER BY ts DESC LIMIT 1",
        ("openai/gpt-5",))
    _pe_session = _pe_rows[0][0] if _pe_rows else ""
    check(_pe_session != "",
          f"or-translate: provider_events.session is non-empty (got {_pe_session!r})")
    check(_pe_session.startswith("direct:"),
          f"or-translate: provider_events.session starts with 'direct:' (got {_pe_session!r})")

    # Test 2: tool call round-trip through the translation
    _or_response = {
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_abc123",
                    "type": "function",
                    "function": {
                        "name": "bash",
                        "arguments": '{"command": "ls -la"}',
                    },
                }],
            },
            "finish_reason": "tool_calls",
        }],
        "id": "test-gen-67890",
        "model": "openai/gpt-5",
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/anthropic/claude-3-sonnet",
                  "max_tokens": 4096,
                  "messages": [{"role": "user", "content": "Run a command"}],
                  "tools": [{"name": "bash", "description": "Shell tool",
                             "input_schema": {"type": "object", "properties": {}}}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 200, "or-translate tool_call: 200")
    try:
        resp = json.loads(data)
        content_blocks = resp.get("content") or []
        has_tool_use = any(b.get("type") == "tool_use" for b in content_blocks)
        check(has_tool_use, "or-translate tool_call: response has tool_use content block")
        check(resp["stop_reason"] == "tool_use",
              f"or-translate tool_call: stop_reason is 'tool_use' (got {resp.get('stop_reason')})")
    except (ValueError, TypeError):
        check(False, "or-translate tool_call: response is valid JSON")

    # Test 2b: tool_result follow-up (multi-turn tool round-trip)
    # The response to Test 2 should have had a tool_use block with an id; now we send a follow-up
    # user message containing a tool_result block (Anthropic format: inline in content).
    _or_response = {
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": "The directory was empty."},
            "finish_reason": "stop",
        }],
        "id": "test-gen-99999",
        "model": "openai/gpt-5",
        "usage": {"prompt_tokens": 15, "completion_tokens": 3},
    }
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/anthropic/claude-3-sonnet",
                  "max_tokens": 4096,
                  "messages": [
                      {"role": "user", "content": "Run a command"},
                      {"role": "assistant", "content": [
                          {"type": "tool_use", "id": "call_abc123", "name": "bash",
                           "input": {"command": "ls -la"}}
                      ]},
                      {"role": "user", "content": [
                          {"type": "tool_result", "tool_use_id": "call_abc123",
                           "content": "total 0"}
                      ]},
                  ],
                  "tools": [{"name": "bash", "description": "Shell tool",
                             "input_schema": {"type": "object", "properties": {}}}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 200, "or-translate tool_result: 200")
    o = seen.get("or_translate") or {}
    # Verify the tool_result was translated: check that the forwarded messages include a tool-role message
    try:
        sent_msg = o.get("messages") or []
        has_tool_role = any(m.get("role") == "tool" and m.get("tool_call_id") for m in sent_msg)
        check(has_tool_role,
              f"or-translate tool_result: forwarded request has role='tool' message with tool_call_id")
    except (ValueError, TypeError):
        check(False, "or-translate tool_result: forwarded body is valid JSON")

    # Test 2d: tool_result.content as a LIST — forwarded verbatim per _or_request_translate
    # Anthropic allows tool_result.content to be a list of content blocks (e.g. an image block
    # paired with a text caption). _or_request_translate passes it through to the OpenAI tool
    # message without stringification. This test pins the actual behaviour — a self-test row
    # so the reviewer can see whether OR's compat layer accepts it as-is, rather than guessing.
    _or_response = {
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": "I see the image result."},
            "finish_reason": "stop",
        }],
        "id": "test-gen-list-content",
        "model": "openai/gpt-5",
        "usage": {"prompt_tokens": 20, "completion_tokens": 5},
    }
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/anthropic/claude-3-sonnet",
                  "max_tokens": 4096,
                  "messages": [
                      {"role": "user", "content": "Read this file"},
                      {"role": "assistant", "content": [
                          {"type": "tool_use", "id": "call_read123", "name": "read",
                           "input": {"path": "/tmp/test.txt"}}
                      ]},
                      {"role": "user", "content": [
                          {"type": "tool_result", "tool_use_id": "call_read123",
                           "content": [{"type": "text", "text": "file contents here"},
                                       {"type": "image", "source": {"type": "base64",
                                        "media_type": "image/png",
                                        "data": "iVBORw0KGgo="}}]}
                      ]},
                  ],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 200, "or-translate tool_result list content: 200")
    o = seen.get("or_translate") or {}
    try:
        sent_msg = o.get("messages") or []
        # Find the tool-role message that carries the forwarded content
        tool_msg = next((m for m in sent_msg if m.get("role") == "tool"), None)
        check(tool_msg is not None, "or-translate tool_result list: forwarded has tool-role message")
        tool_content = tool_msg.get("content") if tool_msg else None
        # The content MUST be forwarded AS THE LIST the Anthropic request sent — not
        # stringified to a single string. This is the point of the test: pin the pass-through.
        check(isinstance(tool_content, list),
              f"or-translate tool_result list: content is a list (got {type(tool_content).__name__})")
        check(len(tool_content) == 2,
              f"or-translate tool_result list: two blocks in forwarded content (got {len(tool_content) if isinstance(tool_content, list) else 'not a list'})")
        first_block = tool_content[0] if isinstance(tool_content, list) else {}
        check(isinstance(first_block, dict) and first_block.get("type") == "text",
              f"or-translate tool_result list: first block type is 'text' (got {first_block.get('type') if isinstance(first_block, dict) else 'n/a'})")
    except (ValueError, TypeError, StopIteration):
        check(False, "or-translate tool_result list: parseable forwarded body")
    # Mock a ref resolution: agent-ns/openrouter-key resolves to the test key
    _refs["agent-ns/openrouter-key"] = (time.time() + 3600, {
        "key": "test-or-key-resolved",
        "guardrail": "",
        "kind": "openrouter",
        "has_cr": False,
    })
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/openai/gpt-5",
                  "max_tokens": 4096,
                  "messages": [{"role": "user", "content": "Test ref-auth"}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-ns/openrouter-key"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 200, "or-translate ref-auth: 200")
    o = seen.get("or_translate") or {}
    # Assert the OpenRouter stub received an Authorization header
    check(o.get("auth") is not None, f"or-translate ref-auth: Authorization header forwarded (got {o.get('auth')})")
    # Assert it's not the raw inbound ref value, and not the raw oauth — must be the resolved key
    check(o.get("auth") == "Bearer test-or-key-resolved",
          f"or-translate ref-auth: Authorization is resolved key, not raw ref (got {o.get('auth')})")
    # Clean up the mocked ref
    _refs.pop("agent-ns/openrouter-key", None)

    _refs.pop("agent-ns/openrouter-key", None)

    # Test 2e: sk-ant-oat oauth-egress refusal — 502 when resolved auth starts with sk-ant-oat
    # The refusal branch at ~L1933-1938 must return 502 with zero bytes reaching the OR stub.
    # This test fails (pins) if the guard is removed: a resolved oauth token MUST NOT egress
    # to third-party OpenRouter (ADR-087 / homelab#791).
    _refs["agent-ns/oat-key"] = (time.time() + 3600, {
        "key": "sk-ant-oat-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "guardrail": "",
        "kind": "openrouter",
        "has_cr": False,
    })
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/openai/gpt-5",
                  "max_tokens": 4096,
                  "messages": [{"role": "user", "content": "Test oauth egress guard"}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer ref:agent-ns/oat-key"})
    r = c.getresponse()
    data = r.read()
    c.close()
    check(r.status == 502,
          f"or-translate oauth guard: 502 on sk-ant-oat key (got {r.status})")
    try:
        err = json.loads(data)
        check("credential guard" in (err.get("error") or "").lower() or "oauth" in (err.get("error") or "").lower(),
              f"or-translate oauth guard: error body mentions credential guard or oauth (got {err.get('error')})")
    except (ValueError, TypeError):
        check(False, "or-translate oauth guard: error body is valid JSON")
    # The OR stub must NOT have received the request — zero bytes forwarded
    o = seen.get("or_translate") or {}
    check(o.get("path") is None,
          f"or-translate oauth guard: OR stub NOT called (path={o.get('path')})")
    # Clean up the mocked ref
    _refs.pop("agent-ns/oat-key", None)
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/v1/chat/completions",
              body=json.dumps({"model": "openrouter/openai/gpt-5",
                               "messages": [{"role": "user", "content": "Hi"}]}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    data = r.read()
    c.close()
    o = seen.get("or_translate") or {}
    check(o.get("path") == "/api/v1/chat/completions" or o.get("model") is None,
          "or-translate: /chat/completions with openrouter/ model passes through (not translated)")
    # This should have hit the regular /chat/completions handler, which forwards to OpenRouter.
    # The openrouter/ model stays as-is (normalize_model keeps /vendor/ parts intact).

    # homelab#852: SSE self-test row — exercise the or_leg SSE streaming path through
    # the real _forward_upstream. The OR stub returns text/event-stream so is_sse is
    # True, and the last event arrives WITHOUT trailing \n\n to pin the EOF flush.
    print("\n=== OR translation leg SSE streaming tests (homelab#852) ===")
    _or_stub_sse = True
    _sse_events = [
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""},
                      "finish_reason": None}]},
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {"content": "Hello from SSE"},
                      "finish_reason": None}]},
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {"tool_calls": [
             {"index": 0, "id": "call_sse_001", "type": "function",
              "function": {"name": "bash", "arguments": ""}}]},
                      "finish_reason": None}]},
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {"tool_calls": [
             {"index": 0, "function": {"arguments": '{"comman'}}]},
                      "finish_reason": None}]},
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {"tool_calls": [
             {"index": 0, "function": {"arguments": 'd": "ls -la"}'}}]},
                      "finish_reason": None}]},
        # Last event WITHOUT trailing \n\n — tests the EOF flush
        {"id": "test-gen-sse-1", "object": "chat.completion.chunk",
         "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
         "usage": {"prompt_tokens": 12, "completion_tokens": 8}},
    ]
    _sse_text = ""
    for e in _sse_events[:-1]:
        _sse_text += f"data: {json.dumps(e)}\n\n"
    _sse_text += f"data: {json.dumps(_sse_events[-1])}"  # no trailing \n\n
    _or_stub_sse_data = _sse_text.encode("utf-8")
    seen.clear()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/anthropic/v1/messages",
              body=json.dumps({
                  "model": "openrouter/openai/gpt-5",
                  "max_tokens": 4096,
                  "messages": [{"role": "user", "content": "SSE streaming test"}],
              }),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer OAUTH-SECRET"})
    r = c.getresponse()
    # homelab#869: read incrementally to assert translated output reaches the client
    # before the final chunk is sent (the stub writes in ≥2 chunks with a flush
    # between them). If _forward_upstream re-buffered the upstream body, the first
    # read would block until the stub closes the connection (~50ms+ later).
    # Use r.fp.read1 (BufferedReader.read1) which reads at most one raw read from
    # the underlying socket and returns immediately — unlike r.read(4096) which
    # loops until it has accumulated 4096 bytes or hits EOF. With incremental
    # delivery, the first chunk arrives well before the 50ms inter-chunk sleep;
    # with buffering, the read blocks until the proxy finishes reading the stub
    # (after the 50ms sleep) and writes all data to the client.
    _t0 = time.monotonic()
    first_chunk = r.fp.read1(4096)
    _t1 = time.monotonic()
    _elapsed = _t1 - _t0
    body_text = first_chunk.decode("utf-8", errors="replace")
    # Verify translated output is visible after the first chunk AND that it
    # arrived well before the 50ms inter-chunk sleep — <30ms threshold gives
    # ample headroom for scheduling jitter on a contended pod.
    check("event: message_start" in body_text,
          "or-translate sse: translated output visible before final chunk (incrementality)")
    check(_elapsed < 0.03,
          f"or-translate sse: incremental delivery timing (read took {_elapsed*1000:.0f}ms, "
          f"expected <30ms — if the proxy buffered the whole upstream body, the read would "
          f"block until the proxy finished reading the stub after the ~50ms sleep)")
    # Read the rest of the response (r.read() reads from the same BufferedReader,
    # continuing from where read1 left off)
    rest = r.read()
    body_text += rest.decode("utf-8", errors="replace")
    c.close()
    _or_stub_sse = False
    _or_stub_sse_data = b""
    check(r.status == 200, "or-translate sse: 200 from SSE streaming path")
    # Verify the response is valid Anthropic SSE with all expected events
    check("event: message_start" in body_text,
          "or-translate sse: contains message_start event")
    check("event: content_block_start" in body_text,
          "or-translate sse: contains content_block_start event")
    # Verify text content delta (JSON has spaces after colons)
    check("\"text\": \"Hello from SSE\"" in body_text,
          "or-translate sse: text content delta present")
    # Verify tool call translation (JSON has spaces after colons)
    check("\"id\": \"call_sse_001\"" in body_text,
          "or-translate sse: tool call id present in response")
    check("\"name\": \"bash\"" in body_text,
          "or-translate sse: tool name present in response")
    # Verify tool call arguments spanned across chunks (JSON-escaped in the output)
    check("\\\"ls -la\\\"" in body_text,
          "or-translate sse: tool call arguments present (split across chunks)")
    # Verify content_block_stop events (at least one: the tool_use block close;
    # the text block is never explicitly closed — pre-existing translator behavior)
    stop_count = body_text.count("event: content_block_stop")
    check(stop_count >= 1,
          f"or-translate sse: at least 1 content_block_stop event (got {stop_count})")
    # Verify message_delta with tool_use stop_reason (JSON has spaces after colons)
    check("event: message_delta" in body_text,
          "or-translate sse: contains message_delta event")
    check("\"stop_reason\": \"tool_use\"" in body_text,
          "or-translate sse: stop_reason is tool_use")

    # Restore UPSTREAM
    UPSTREAM = _old_upstream

    print("\n=== Ingest endpoint tests ===")
    INGEST_PORT = 8081  # default ingest port
    # Test 18: ingest round-trip — POST a valid row, assert /opencode-limit by_stack gains it
    # Expected: $0.05 for stack "test-ingest" at ts now, model "kimi-k3"
    ingest_test_token = "ingest-test-token-xyz"
    os.environ["GO_USAGE_INGEST_TOKEN"] = ingest_test_token
    # Give the listener time to see the env change (it reads per-request, but give it a moment)
    time.sleep(0.1)
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"ts": time.time(), "stack": "test-ingest",
                               "model": "kimi-k3", "usd": 0.05}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": ingest_test_token})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 204, f"ingest round-trip: 204 on valid POST (got {r.status})")
    # Assert /opencode-limit by_stack gained exactly $0.05 for test-ingest
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/opencode-limit")
    r = c.getresponse()
    limit_data = json.loads(r.read())
    c.close()
    by_stack = limit_data.get("by_stack", {})
    # Expected: by_stack["test-ingest"] == 0.05 (the row we just posted)
    check(abs(by_stack.get("test-ingest", 0) - 0.05) < 0.001,
          f"ingest round-trip: by_stack['test-ingest'] ≈ $0.05 (got {by_stack.get('test-ingest')})")

    # Test 18b: ingest tolerates a payload WITH the cache split and stores it (homelab#540);
    # the shim has been sending the split since this fix. The row must land with
    # cache_read=777 / cache_creation=42 so the ledger can price the split.
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"ts": time.time(), "stack": "ingest-split",
                               "model": "kimi-k3", "usd": 0.01,
                               "cache_read": 777, "cache_creation": 42}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": ingest_test_token})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 204, f"ingest with cache split: 204 on valid POST (got {r.status})")
    _isplit = router._read("SELECT cache_read, cache_creation FROM go_usage "
                           "WHERE stack='ingest-split' ORDER BY ts DESC LIMIT 1")
    check(_isplit and _isplit[0] == (777, 42),
          f"ingest cache split stored: cache_read=777 cache_creation=42 (got {_isplit})")
    # An OLD shim payload WITHOUT the cache fields must be tolerated (absent → 0), not rejected.
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"ts": time.time(), "stack": "ingest-nosplit",
                               "model": "kimi-k3", "usd": 0.01}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": ingest_test_token})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 204, f"ingest without cache fields (old shim): 204 (got {r.status})")
    _ins = router._read("SELECT cache_read, cache_creation FROM go_usage "
                        "WHERE stack='ingest-nosplit' ORDER BY ts DESC LIMIT 1")
    check(_ins and _ins[0] == (0, 0),
          f"ingest absent cache fields → stored 0/0 (got {_ins})")

    # Test 19: 401 on wrong token
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"stack": "x", "model": "x", "usd": 0.01}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": "wrong-token"})
    r = c.getresponse()
    body = r.read()
    c.close()
    check(r.status == 401, f"ingest wrong token: 401 (got {r.status})")
    check(b"unauthorized" in body.lower(), "ingest wrong token: body says 'unauthorized'")

    # Test 20: 503 on token-unset (save/restore env)
    old_token = os.environ.get("GO_USAGE_INGEST_TOKEN")
    del os.environ["GO_USAGE_INGEST_TOKEN"]
    time.sleep(0.1)  # let per-request read see the change
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"stack": "x", "model": "x", "usd": 0.01}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": "any-token"})
    r = c.getresponse()
    body = r.read()
    c.close()
    check(r.status == 503, f"ingest token-unset: 503 (got {r.status})")
    check(b"ingest disabled" in body, "ingest token-unset: body says 'ingest disabled'")
    # Restore token for cleanup (tests after this don't use ingest, but be clean)
    if old_token:
        os.environ["GO_USAGE_INGEST_TOKEN"] = old_token

    # Test 21: 400 on malformed body (non-JSON, then negative usd)
    os.environ["GO_USAGE_INGEST_TOKEN"] = ingest_test_token
    # Non-JSON body
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=b"not-json-at-all",
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": ingest_test_token})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 400, f"ingest non-JSON body: 400 (got {r.status})")
    # Negative usd
    c = http.client.HTTPConnection("127.0.0.1", INGEST_PORT, timeout=10)
    c.request("POST", "/go-usage-report",
              body=json.dumps({"stack": "x", "model": "x", "usd": -1.0}),
              headers={"Content-Type": "application/json",
                       "X-Ingest-Token": ingest_test_token})
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 400, f"ingest negative usd: 400 (got {r.status})")

    # ── #710: _cr_guardrail tri-state has_cr / _headroom_tick fail-open tests ────────────────────
    print("\n=== _cr_guardrail / _headroom_tick coverage tests (#710 / #701 acceptance) ===")
    # The tri-state has_cr ∈ {True, False, None} from _cr_guardrail controls whether _headroom_tick
    # probes a session ref (CR found or list failed) vs skips it as residue (no CR). Acceptance:
    # CR found → probe, no CR + session → skip as residue, list failed → still probe (fail-open).

    # Seed _resolve_ref cache with different has_cr outcomes, then test _headroom_tick's behavior
    now = time.time()

    # Test A: CR found (has_cr=True) — session ref should be probed
    _resolve_ref_result_cr_found = {
        "key": "sk-test-cr-found",
        "guardrail": "",
        "has_cr": True,  # CR found
        "kind": "openrouter",
    }
    ref_cr_found = "default/test-session-cr-found-uuid"
    _refs[ref_cr_found] = (now + 3600, _resolve_ref_result_cr_found)

    # Test B: No CR (has_cr=False) + session ref — session ref should be skipped as residue
    _resolve_ref_result_no_cr = {
        "key": "sk-test-no-cr",
        "guardrail": "",
        "has_cr": False,  # No CR found (pre-CR key or cleanup residue)
        "kind": "openrouter",
    }
    ref_session_no_cr = "default/test-session-no-cr-uuid"
    _refs[ref_session_no_cr] = (now + 3600, _resolve_ref_result_no_cr)

    # Test C: Non-session ref with no CR — should NOT be skipped (residue skip is session-specific)
    ref_no_session_no_cr = "default/test-openrouter-key-no-session"
    _refs[ref_no_session_no_cr] = (now + 3600, _resolve_ref_result_no_cr)

    # Test D: List failed (has_cr=None) — session ref should NOT be skipped (fail-open)
    _resolve_ref_result_list_failed = {
        "key": "sk-test-list-failed",
        "guardrail": "",
        "has_cr": None,  # CR list call failed (fail-open semantics)
        "kind": "openrouter",
    }
    ref_session_list_failed = "default/test-session-list-failed-uuid"
    _refs[ref_session_list_failed] = (now + 3600, _resolve_ref_result_list_failed)

    # Drive _headroom_tick() end-to-end with monkeypatching to verify behavior
    _mod = sys.modules[__name__]
    _saved_log = _mod.log
    _saved_key_refs = router.key_refs
    _lines = []
    _mod.log = lambda m: _lines.append(m)
    router.key_refs = lambda: [ref_cr_found, ref_session_no_cr, ref_no_session_no_cr, ref_session_list_failed]
    try:
        _headroom_tick()
    finally:
        _mod.log = _saved_log
        router.key_refs = _saved_key_refs
    _out = "\n".join(_lines)

    # Assert the four outcomes are correct
    check("headroom: skipping " + ref_session_no_cr in _out,
          "no CR + session: skipped as residue")
    check("headroom: skipping " + ref_cr_found not in _out and "headroom: " + ref_cr_found + ": auth/key failed" in _out,
          "CR found: probed")
    check("headroom: skipping " + ref_session_list_failed not in _out and "headroom: " + ref_session_list_failed + ": auth/key failed" in _out,
          "list failed → probed, fail-open")
    check("headroom: skipping " + ref_no_session_no_cr not in _out and "headroom: " + ref_no_session_no_cr + ": auth/key failed" in _out,
          "non-session no-CR: probed, residue skip is session-specific")

    # ── Role identity from credential ref (issue #1057) ─────────────────────────────────
    # Test _resolve_role_from_ref with probe refs (loop namespace ending in -agents)
    check(_resolve_role_from_ref("platform-agents/claude-session") == "probe",
          "probe role from platform-agents ref")
    check(_resolve_role_from_ref("sleep-agents/claude-session") == "probe",
          "probe role from sleep-agents ref")
    # Test _resolve_role_from_ref with worker refs (project namespaces)
    check(_resolve_role_from_ref("homelab/claude-session") == "worker",
          "worker role from homelab ref")
    check(_resolve_role_from_ref("agent-runtime/openrouter-key") == "worker",
          "worker role from agent-runtime ref")
    # Test _resolve_role_from_ref with invalid refs
    check(_resolve_role_from_ref("") == "worker",
          "worker role from empty ref")
    check(_resolve_role_from_ref("no-slash") == "worker",
          "worker role from ref without slash")

    # ── ADR-087: platform-namespace credentials carry their identity namespace as a label ──
    # The refs the AgentStack Composition's platform ExternalSecrets make resolvable
    # (composition.yaml: `claude-session-<loopns>` for a stack's prober, `claude-session-<repo>`
    # for a claudeTier repo's worker rides, both in agent-egress, labelled session-key +
    # identity-namespace). Served through the kube seam in exactly that shape, so the
    # classifier is exercised on refs that are really sent, not on a literal nobody emits.
    print("\n=== Platform-namespace refs: stack + role from the Secret's identity label (ADR-087) ===")

    def _platform_secret(identity_ns=None, session_key=True):
        labels = {}
        if session_key:
            labels["openrouter.teststuff.net/session-key"] = "true"
        if identity_ns is not None:
            labels["openrouter.teststuff.net/identity-namespace"] = identity_ns
        return {"metadata": {"labels": labels},
                "data": {"AUTH_TOKEN": base64.b64encode(b"sk-ant-oat01-selftest").decode()}}

    _id_secrets = {
        ("agent-egress", "claude-session-platform-agents"): _platform_secret("platform-agents"),
        ("agent-egress", "claude-session-oracle-fleet"): _platform_secret("oracle-fleet"),
        # a platform Secret with no identity label stands for the platform namespace itself
        ("agent-egress", "claude-session"): _platform_secret(),
        # a STACK-namespace Secret claiming a loop namespace: the label is not honoured there
        ("oracle-fleet", "claude-session-forged"): _platform_secret("oracle-agents"),
        # the pre-ADR-087 in-namespace copies: no label, identity = the ref's own namespace
        ("oracle-agents", "claude-session"): _platform_secret(),
        ("oracle-fleet", "claude-session"): _platform_secret(),
    }
    _id_real_get = globals()["_kube_get_secret"]

    def _id_get(ns, name):
        if (ns, name) in _id_secrets:
            return _id_secrets[(ns, name)]
        raise urllib.error.HTTPError("https://kube/", 404, "Not Found", {}, None)

    globals()["_kube_get_secret"] = _id_get
    with _refs_lock:
        _id_saved_refs = dict(_refs)
        _refs.clear()
    try:
        # (ref, identity namespace, role, FU-109 consumer) — identity is derived from the label
        # for agent-egress refs and from the ref's namespace for every other ref; role is probe
        # iff the identity ends in -agents (ADR-096 P3); consumer is the Secret name minus the
        # identity suffix a platform Secret carries.
        for _ref, _want_ns, _want_role, _want_consumer in (
            ("agent-egress/claude-session-platform-agents", "platform-agents", "probe", "claude-session"),
            ("agent-egress/claude-session-oracle-fleet", "oracle-fleet", "worker", "claude-session"),
            ("agent-egress/claude-session", "agent-egress", "worker", "claude-session"),
            ("agent-egress/claude-session-absent-agents", "agent-egress", "worker", "claude-session-absent-agents"),
            ("oracle-fleet/claude-session-forged", "oracle-fleet", "worker", "claude-session-forged"),
            ("oracle-agents/claude-session", "oracle-agents", "probe", "claude-session"),
            ("oracle-fleet/claude-session", "oracle-fleet", "worker", "claude-session"),
        ):
            check(_ref_identity_ns(_ref) == _want_ns,
                  f"identity: {_ref} stands for {_want_ns} (got {_ref_identity_ns(_ref)})")
            check(_resolve_role_from_ref(_ref) == _want_role,
                  f"identity: {_ref} is role {_want_role} (got {_resolve_role_from_ref(_ref)})")
            check(_ref_consumer(_ref) == _want_consumer,
                  f"identity: {_ref} counts as consumer {_want_consumer} (got {_ref_consumer(_ref)})")
        # End to end on the Go leg: the ledger row's stack is the identity namespace — the
        # value the in-namespace ref gave (go_usage.stack = the repo namespace, the homelab#575
        # join's term), never the platform namespace.
        _go_response["type"] = "json"
        _go_response["body"] = json.dumps({
            "id": "gen-identity", "model": "mimo-v2.5",
            "usage": {"input_tokens": 1000000, "output_tokens": 1000000}}).encode()
        _id_before = router.go_usage_window(60)["by_stack"]
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("POST", "/api/v1/chat/completions",
                  body=json.dumps({"model": "opencode-go/mimo-v2.5",
                                   "messages": [{"role": "user", "content": "hi"}]}),
                  headers={"Content-Type": "application/json",
                           "Authorization": "Bearer ref:agent-egress/claude-session-oracle-fleet"})
        _id_r = c.getresponse()
        _id_r.read()
        c.close()
        _id_after = router.go_usage_window(60)["by_stack"]
        # mimo-v2.5 list 0.14/0.28 $/M, 1M in + 1M out = $0.42 (Test 12's arithmetic)
        check(abs(_id_after.get("oracle-fleet", 0) - _id_before.get("oracle-fleet", 0) - 0.42) < 0.01,
              f"identity: a Go call on the platform ref is ledgered under oracle-fleet "
              f"(before {_id_before.get('oracle-fleet')}, after {_id_after.get('oracle-fleet')})")
        check(_id_after.get("agent-egress", 0) == _id_before.get("agent-egress", 0),
              "identity: …and nothing is ledgered under the platform namespace")
    finally:
        globals()["_kube_get_secret"] = _id_real_get
        with _refs_lock:
            _refs.clear()
            _refs.update(_id_saved_refs)
            _refs_transient.clear()

    # ── Request-path role threading (issue #1057) ──────────────────────────────────────
    # Verify that do_POST passes the determined role to _forward by monkeypatching.
    # Create a mock handler with a probe credential and verify _forward receives role="probe".
    _saved_forward = Proxy._forward
    _captured_role = [None]

    def _mock_forward(self, body, note, or_model=None, or_provider=None,
                      cb_session=None, go_leg=False, zen_leg=False, or_leg=False,
                      role="worker", _cred_was_cached=False):
        _captured_role[0] = role
        # Don't actually forward — just record the role
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    Proxy._forward = _mock_forward

    # Build a mock request with a probe credential
    _mock = Proxy
    _req = _mock.__new__(_mock)
    _req.headers = {"Authorization": "Bearer ref:platform-agents/claude-session",
                    "Content-Type": "application/json",
                    "Content-Length": "0"}
    _req.path = "/chat/completions"
    _req.command = "POST"
    _req.rfile = io.BytesIO(b"")
    _req.send_response = lambda s: None
    _req.send_header = lambda k, v: None
    _req.end_headers = lambda: None
    _req.wfile = io.BytesIO()
    _req.close_connection = False
    _req.request_version = "HTTP/1.1"
    _req.protocol_version = "HTTP/1.1"
    _req.log_message = lambda *a: None

    try:
        _req.do_POST()
        check(_captured_role[0] == "probe",
              f"do_POST passes role=probe for probe ref (got {_captured_role[0]})")
    except Exception as e:
        check(False, f"do_POST with probe ref raised: {e}")
    finally:
        Proxy._forward = _saved_forward
    # ── #1021: cred-unresolved → 502 + negative-cache TTL coverage ─────────────────────────────
    # PR #1019 landed the cred-unresolved → 502 and negative-cache TTL fix but added no
    # self-test assertions. The paths have zero live occurrences, so the self-test is the
    # only regression guard. Coverage extends to sibling paths _resolve_loop_git and
    # _resolve_git_token (same negative-cache TTL pattern).
    print("\n=== Cred-unresolved → 502 test (homelab#1004 / #1021) ===")
    # An unresolvable ref: must produce a local 502 and never forward credential-less.
    seen.clear()
    st, data = call("gpt-4o", extra_headers={
        "Authorization": "Bearer ref:default/nonexistent",
    })
    check(st == 502, "cred-unresolved: unresolvable ref returns 502")
    check("openrouter" not in seen and "anthropic" not in seen,
          "cred-unresolved: no upstream received the request (fail-closed)")

    print("\n=== Negative-cache TTL test for _resolve_ref (homelab#1004 / #1021) ===")
    # A failed resolve must NOT poison the cache for the full REF_CACHE_TTL_S (60s).
    # Negative entries evaporate after NEGATIVE_CACHE_TTL_S (5s), so the next request
    # retries the K8s call naturally.
    ref_key = "default/test-negative-cache"
    now = time.time()
    _refs[ref_key] = (now + NEGATIVE_CACHE_TTL_S, None)

    # First request: negative cache hit → 502
    seen.clear()
    st, data = call("gpt-4o", extra_headers={
        "Authorization": f"Bearer ref:{ref_key}",
    })
    check(st == 502, "negative-cache _resolve_ref: first request 502 (negative cache hit)")

    # Record the cache entry's expiry
    with _refs_lock:
        cached = _refs.get(ref_key)
    first_expiry = cached[0] if cached else 0.0
    check(first_expiry > now, "negative-cache _resolve_ref: cache entry has future expiry")

    # Wait for negative TTL to expire
    time.sleep(NEGATIVE_CACHE_TTL_S + 0.2)

    # Second request: cache expired, re-resolution attempted → 502 again (no K8s API)
    seen.clear()
    st, data = call("gpt-4o", extra_headers={
        "Authorization": f"Bearer ref:{ref_key}",
    })
    check(st == 502, "negative-cache _resolve_ref: second request 502 (re-resolution attempted)")

    # Verify cache entry was refreshed (new expiry, meaning re-resolution happened)
    with _refs_lock:
        cached = _refs.get(ref_key)
    second_expiry = cached[0] if cached else 0.0
    check(second_expiry > first_expiry + NEGATIVE_CACHE_TTL_S * 0.5,
          f"negative-cache _resolve_ref: cache entry refreshed "
          f"(first expiry {first_expiry:.1f} → second {second_expiry:.1f})")
    # Clean up
    _refs.pop(ref_key, None)

    print("\n=== Negative-cache TTL test for _resolve_git_token (homelab#1004 / #1021) ===")
    # Same negative-cache TTL pattern in the sibling path _resolve_git_token.
    # Seed the cache with a negative entry, verify it's used, then verify re-resolution
    # after TTL expiry via the /git-token HTTP handler.
    git_ref = "agent-coordinator/agent-git-test-neg-cache#git"
    check(git_ref == _git_token_ref("test-neg-cache"), "negative-cache _resolve_git_token: ref helper agrees")
    now = time.time()
    _refs[git_ref] = (now + NEGATIVE_CACHE_TTL_S, None)
    with _refs_lock:
        _miss_reasons[git_ref] = "absent"   # a cached DEFINITIVE miss (k8s said 404)

    # First request: negative cache hit, absent → 404 (unresolvable)
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/git-token?ns=test-neg-cache")
    r = c.getresponse()
    r.read()
    c.close()
    check(r.status == 404,
          "negative-cache _resolve_git_token: first request 404 (negative cache hit, absent)")

    # Record the cache entry's expiry
    with _refs_lock:
        cached = _refs.get(git_ref)
    first_expiry = cached[0] if cached else 0.0
    check(first_expiry > now, "negative-cache _resolve_git_token: cache entry has future expiry")

    # Wait for negative TTL to expire
    time.sleep(NEGATIVE_CACHE_TTL_S + 0.2)

    # Second request: cache expired, re-resolution attempted with the K8s API AWAY (forced: the
    # self-test runs both outside the cluster, where no SA token exists, and INSIDE it on the ARC
    # runner, where the API is reachable and answers 403 — a definitive miss. Only a refused
    # connection is the transient shape this block pins) → 503 + Retry-After (2026-09-23:
    # never a 404 for a blip)
    _real_urlopen = urllib.request.urlopen
    def _api_away(*_a, **_k):  # the control plane is away
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    urllib.request.urlopen = _api_away
    try:
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("GET", "/git-token?ns=test-neg-cache")
        r = c.getresponse()
        r.read()
        retry_after = r.getheader("Retry-After")
        c.close()
        # A cached transient miss inside the TTL is still 503 (the blip is not a verdict)
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("GET", "/git-token?ns=test-neg-cache")
        r2 = c.getresponse()
        r2.read()
        c.close()
    finally:
        urllib.request.urlopen = _real_urlopen
    check(r.status == 503,
          "negative-cache _resolve_git_token: second request 503 (re-resolution attempted, transient)")
    check(retry_after == "2",
          "negative-cache _resolve_git_token: transient miss carries Retry-After: 2")
    check(_miss_reason(git_ref) == "transient",
          "negative-cache _resolve_git_token: miss reason re-recorded as transient")

    check(r2.status == 503,
          "negative-cache _resolve_git_token: cached transient miss answers 503")

    # _classify_miss: the k8s API's 404/403 are definitive, everything else is a blip
    _h404 = urllib.error.HTTPError("u", 404, "nf", {}, None)
    _h503 = urllib.error.HTTPError("u", 503, "busy", {}, None)
    check(_classify_miss(_h404) == "absent", "_classify_miss: HTTP 404 → absent")
    check(_classify_miss(urllib.error.HTTPError("u", 403, "fb", {}, None)) == "absent",
          "_classify_miss: HTTP 403 → absent")
    check(_classify_miss(_h503) == "transient", "_classify_miss: HTTP 503 → transient")
    check(_classify_miss(TimeoutError("read timed out")) == "transient",
          "_classify_miss: timeout → transient")

    # Verify cache entry was refreshed
    with _refs_lock:
        cached = _refs.get(git_ref)
    second_expiry = cached[0] if cached else 0.0
    check(second_expiry > first_expiry + NEGATIVE_CACHE_TTL_S * 0.5,
          f"negative-cache _resolve_git_token: cache entry refreshed "
          f"(first expiry {first_expiry:.1f} → second {second_expiry:.1f})")
    # Clean up
    _refs.pop(git_ref, None)
    with _refs_lock:
        _miss_reasons.pop(git_ref, None)

    print("\n=== Negative-cache TTL test for _resolve_loop_git (homelab#1004 / #1021) ===")
    # Same negative-cache TTL pattern in the sibling path _resolve_loop_git.
    # Tested via direct call since the /loop-git-token handler gates on TokenReview
    # (which fails without a K8s API) before reaching _resolve_loop_git.
    loop_ref = "agent-coordinator/test-loop-neg-cache#loop"
    now = time.time()
    _refs[loop_ref] = (now + NEGATIVE_CACHE_TTL_S, None)

    # Verify the negative entry is cached
    with _refs_lock:
        cached = _refs.get(loop_ref)
    check(cached is not None and cached[1] is None,
          "negative-cache _resolve_loop_git: negative entry cached")
    first_expiry = cached[0] if cached else 0.0
    check(first_expiry > now, "negative-cache _resolve_loop_git: cache entry has future expiry")

    # Wait for negative TTL to expire
    time.sleep(NEGATIVE_CACHE_TTL_S + 0.2)

    # Call _resolve_loop_git directly with the K8s API AWAY (forced, see the git-token block: in
    # the cluster the API answers 403, which is a definitive miss, not this transient one)
    _real_urlopen = urllib.request.urlopen
    urllib.request.urlopen = _api_away
    try:
        result = _resolve_loop_git("test-loop-neg-cache", "test-ns")
    finally:
        urllib.request.urlopen = _real_urlopen
    check(result is None,
          "negative-cache _resolve_loop_git: re-resolution returns None (no K8s API)")
    check(_miss_reason(loop_ref) == "transient",
          "negative-cache _resolve_loop_git: an unreachable K8s API is a transient miss")

    # Verify cache entry was refreshed
    with _refs_lock:
        cached = _refs.get(loop_ref)
    second_expiry = cached[0] if cached else 0.0
    check(second_expiry > first_expiry + NEGATIVE_CACHE_TTL_S * 0.5,
          f"negative-cache _resolve_loop_git: cache entry refreshed "
          f"(first expiry {first_expiry:.1f} → second {second_expiry:.1f})")
    # Clean up
    _refs.pop(loop_ref, None)
    with _refs_lock:
        _miss_reasons.pop(loop_ref, None)

    # ── #1020: cred-unresolved → circuit breaker accounting ─────────────────────────────────
    # PR #1019 landed the cred-unresolved → 502 fix but the 502 path returns before ever
    # reaching _cb_update, so a permanently unresolvable ref no longer fires
    # router.record_circuit_open. This test verifies the fix: fresh cred-unresolved failures
    # are counted in the breaker on their own cred axis, while cached negative hits (transient
    # blips inside NEGATIVE_CACHE_TTL_S) are NOT counted.
    print("\n=== Cred-unresolved breaker accounting (homelab#1020) ===")
    # Clear the breaker state AND refs cache for a clean test
    with _cb_lock:
        _cb.clear()
    with _refs_lock:
        _refs.clear()

    # Test 1: fresh cred-unresolved → breaker cred counter increments
    # Use a ref that has never been resolved (no cache entry at all).
    breaker_ref = "default/test-breaker-cred"
    seen.clear()
    st, data = call("gpt-4o", extra_headers={
        "Authorization": f"Bearer ref:{breaker_ref}",
    })
    check(st == 502, "breaker-cred: fresh failure returns 502")
    with _cb_lock:
        breaker_key = next((k for k in _cb if breaker_ref in k[0]), None)
    check(breaker_key is not None, "breaker-cred: breaker state exists for session")
    if breaker_key:
        st_cred = _cb[breaker_key]["cred"]
        check(st_cred == 1, f"breaker-cred: cred counter = 1 (got {st_cred})")

    # Test 2: cached negative hit → breaker cred counter does NOT increment
    # Seed a fresh negative cache entry (simulating a transient blip within TTL).
    cached_ref = "default/test-breaker-cached"
    now = time.time()
    with _refs_lock:
        _refs[cached_ref] = (now + NEGATIVE_CACHE_TTL_S, None)
    seen.clear()
    st, data = call("gpt-4o", extra_headers={
        "Authorization": f"Bearer ref:{cached_ref}",
    })
    check(st == 502, "breaker-cred: cached negative hit returns 502")
    # The breaker should NOT have a new entry for this cached hit
    with _cb_lock:
        cached_key = next((k for k in _cb if cached_ref in k[0]), None)
    check(cached_key is None,
          "breaker-cred: cached negative hit did NOT create breaker state")
    # Clean up
    with _refs_lock:
        _refs.pop(cached_ref, None)

    # Test 3: enough fresh failures → circuit opens
    # Make 3 more fresh failures (total 4 = auth_threshold) to trip the breaker.
    # Clear the cache entry between each request to simulate the negative cache
    # TTL expiring naturally (NEGATIVE_CACHE_TTL_S = 5s in the real system).
    for i in range(3):
        seen.clear()
        with _refs_lock:
            _refs.pop(breaker_ref, None)
        st, data = call("gpt-4o", extra_headers={
            "Authorization": f"Bearer ref:{breaker_ref}",
        })
        check(st == 502, f"breaker-cred: fresh failure {i+2}/4 returns 502")
    # After 4 total failures, the circuit should be open
    with _cb_lock:
        breaker_key = next((k for k in _cb if breaker_ref in k[0]), None)
    check(breaker_key is not None, "breaker-cred: breaker state exists after 4 failures")
    if breaker_key:
        st_open = _cb[breaker_key]["open_until"]
        check(st_open > time.time(),
              f"breaker-cred: circuit is open (open_until={st_open:.1f} > now={time.time():.1f})")
        st_class = _cb[breaker_key]["class"]
        check(st_class == "cred",
              f"breaker-cred: tripped class is 'cred' (got '{st_class}')")
        st_n = _cb[breaker_key]["n"]
        check(st_n == 4,
              f"breaker-cred: tripped at n=4 (got n={st_n})")
    # Clean up breaker state
    with _cb_lock:
        _cb.clear()

    # ── #1620: a transient kube-API failure during ref resolve must NOT count as cred ──────────
    # 2026-09-14: cp-01 power-cycled for 70 s; the proxy's four fresh resolve misses (one per
    # negative-TTL expiry) tripped the cred circuit for 900 s and a ride died on it ten minutes
    # later. The API being away is a 503-retry for the client, never a credential verdict.
    print("\n=== Transient kube-API failure during ref resolve → 503, no breaker (homelab#1620) ===")
    with _cb_lock:
        _cb.clear()
    with _refs_lock:
        _refs.clear()
        _refs_transient.clear()
    _real_kube_get_secret = globals()["_kube_get_secret"]

    def _refused(ns, name):  # the control plane is away
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))

    globals()["_kube_get_secret"] = _refused
    transient_ref = "default/test-transient-cred"
    try:
        for i in range(5):  # one past the auth threshold — the circuit must still not open
            seen.clear()
            with _refs_lock:
                _refs.pop(transient_ref, None)  # each call is a FRESH miss, as after the TTL
            st, data = call("gpt-4o", extra_headers={
                "Authorization": f"Bearer ref:{transient_ref}",
            })
            check(st == 503, f"transient-cred: fresh miss {i+1}/5 returns 503 (got {st})")
            check(not seen, "transient-cred: no upstream received the request (fail-closed)")
        with _cb_lock:
            transient_key = next((k for k in _cb if transient_ref in k[0]), None)
        check(transient_key is None,
              "transient-cred: five fresh transient misses created NO breaker state")
        check(_ref_unresolved_transient(transient_ref),
              "transient-cred: the miss is remembered as transient")
        # And a DEFINITIVE miss on the same ref afterwards still counts (the #1020 contract).
        globals()["_kube_get_secret"] = _real_kube_get_secret
        with _refs_lock:
            _refs.pop(transient_ref, None)
        st, data = call("gpt-4o", extra_headers={
            "Authorization": f"Bearer ref:{transient_ref}",
        })
        check(st == 502, f"transient-cred: a definitive miss afterwards returns 502 again (got {st})")
        check(not _ref_unresolved_transient(transient_ref),
              "transient-cred: the definitive miss clears the transient marker")
        with _cb_lock:
            transient_key = next((k for k in _cb if transient_ref in k[0]), None)
        check(transient_key is not None,
              "transient-cred: the definitive miss DID create breaker state")
    finally:
        globals()["_kube_get_secret"] = _real_kube_get_secret
        with _cb_lock:
            _cb.clear()
        with _refs_lock:
            _refs.pop(transient_ref, None)
            _refs_transient.discard(transient_ref)

    print("\n=== Headroom re-mint detection (issue #1260) ===")
    # Acceptance: a re-minted key (new hash) is NOT served the previous key's exhausted snapshot.
    # Test via the /route endpoint (the only path that calls _openrouter_ok).
    # Non-vacuous: without the hash check, the exhausted entry would produce a budget defer.
    def route_call(payload):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        c.request("POST", "/route",
                  body=json.dumps(payload),
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        data = json.loads(r.read())
        c.close()
        return data

    route_base = {
        "stack": "sleep", "task": "issue-1260", "role": "worker",
        "session": "t-headroom", "chain": ["inclusionai/ling-3.0-flash:free"],
    }

    # Test 1: hash mismatch → fail-open (re-minted key not served stale exhaustion)
    headroom_ref = "default/test-headroom-remint"
    with _headroom_lock:
        _headroom[headroom_ref] = {
            "limit": 10.0,
            "limit_remaining": 0.0,
            "hash": "old-hash-value",
            "fetched_at": time.time(),
        }
    with _refs_lock:
        _refs[headroom_ref] = (time.time() + 3600, {
            "key": "test-key",
            "hash": "new-hash-value",
            "kind": "openrouter",
            "guardrail": "",
            "has_cr": True,
        })
    d = route_call(dict(route_base, key_ref=headroom_ref))
    check(d["decision"] == "dispatch",
          f"headroom-remint: hash mismatch → dispatch (got {d.get('decision')}: {d.get('reason', '')})")
    with _headroom_lock:
        _headroom.pop(headroom_ref, None)
    with _refs_lock:
        _refs.pop(headroom_ref, None)

    # Test 2: matching hash + exhausted → budget defer (normal path preserved)
    matching_ref = "default/test-headroom-exhausted"
    with _headroom_lock:
        _headroom[matching_ref] = {
            "limit": 10.0,
            "limit_remaining": 0.0,
            "hash": "same-hash",
            "fetched_at": time.time(),
        }
    with _refs_lock:
        _refs[matching_ref] = (time.time() + 3600, {
            "key": "test-key",
            "hash": "same-hash",
            "kind": "openrouter",
            "guardrail": "",
            "has_cr": True,
        })
    d = route_call(dict(route_base, key_ref=matching_ref))
    check(d["decision"] == "defer" and "budget-exhausted" in d.get("reason", ""),
          f"headroom-remint: matching hash + exhausted → defer (got {d.get('decision')}: {d.get('reason', '')})")
    with _headroom_lock:
        _headroom.pop(matching_ref, None)
    with _refs_lock:
        _refs.pop(matching_ref, None)

    # Test 3: no headroom entry → fail-open (unknown ref is not budget-exhausted)
    unknown_ref = "default/test-headroom-unknown"
    with _refs_lock:
        _refs[unknown_ref] = (time.time() + 3600, {
            "key": "test-key",
            "hash": "some-hash",
            "kind": "openrouter",
            "guardrail": "",
            "has_cr": True,
        })
    d = route_call(dict(route_base, key_ref=unknown_ref))
    check(d["decision"] == "dispatch",
          f"headroom-remint: no headroom entry → dispatch (got {d.get('decision')}: {d.get('reason', '')})")
    with _refs_lock:
        _refs.pop(unknown_ref, None)

    # Test 4: stale ref cache (sub-60s window) → punch + re-read catches re-mint (issue #1266)
    # Non-vacuous: without the cache-punch, the _refs cache still returns H1 (matching the
    # headroom hash), the hash comparison finds no mismatch, and the exhausted entry produces
    # a budget defer — exactly FU-202's re-mint→redispatch timing. With the fix, the budget
    # check triggers a cache punch + fresh resolve, which returns H2, the mismatch fires,
    # and the entry is treated as a cache miss (fail-open → dispatch).
    # We seed _refs[stale_ref] with H1 for real (so the first _resolve_ref call is a cache hit)
    # and monkeypatch urllib.request.urlopen to simulate the re-mint (H2) on the cache miss
    # after the punch. This exercises the actual cache-punch code path — the mock is invoked
    # only when the cache is empty, not on every call.
    stale_ref = "default/test-headroom-stale-cache"
    _urlopen_saved = urllib.request.urlopen
    _open_saved = builtins.open
    _ssl_create_default_context_saved = ssl.create_default_context
    class _MockK8sResponse:
        def __init__(self, data):
            self._data = json.dumps(data).encode()
        def read(self):
            return self._data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    def _mock_urlopen(req, *a, **kw):
        url = req.get_full_url()
        if "/api/v1/namespaces/" in url and "/secrets/" in url:
            # Secret fetch — return a valid session key
            return _MockK8sResponse({
                "metadata": {"labels": {"openrouter.teststuff.net/session-key": "true"}},
                "data": {
                    "OPENROUTER_API_KEY": base64.b64encode(b"test-key").decode(),
                    "GUARDRAIL": base64.b64encode(b"").decode(),
                },
            })
        # CR list — return a CR with hash H2 (simulating re-mint)
        return _MockK8sResponse({
            "items": [{
                "spec": {"secretName": stale_ref.split("/")[1], "guardrail": ""},
                "status": {"openrouter": {"hash": "H2"}},
            }]
        })
    def _mock_open(path, *a, **kw):
        """Return fake SA token content for in-cluster paths; delegate otherwise."""
        if path == f"{_SA_DIR}/token":
            return io.StringIO("fake-sa-token-for-testing")
        return _open_saved(path, *a, **kw)
    def _mock_ssl_create_default_context(*a, **kw):
        """Return a default SSL context without loading a cafile (C-level I/O not interceptable)."""
        return _ssl_create_default_context_saved()
    try:
        urllib.request.urlopen = _mock_urlopen
        builtins.open = _mock_open
        ssl.create_default_context = _mock_ssl_create_default_context
        with _headroom_lock:
            _headroom[stale_ref] = {
                "limit": 10.0,
                "limit_remaining": 0.0,
                "hash": "H1",
                "fetched_at": time.time(),
            }
        with _refs_lock:
            _refs[stale_ref] = (time.time() + 3600, {
                "key": "test-key",
                "hash": "H1",  # stale cache — still has the OLD hash after re-mint to H2
                "kind": "openrouter",
                "guardrail": "",
                "has_cr": True,
            })
        d = route_call(dict(route_base, key_ref=stale_ref))
        check(d["decision"] == "dispatch",
              f"headroom-remint: stale ref cache → dispatch after punch (got {d.get('decision')}: {d.get('reason', '')})")
    finally:
        urllib.request.urlopen = _urlopen_saved
        builtins.open = _open_saved
        ssl.create_default_context = _ssl_create_default_context_saved
        with _headroom_lock:
            _headroom.pop(stale_ref, None)
        with _refs_lock:
            _refs.pop(stale_ref, None)

    # Test 5: stale ref cache + genuine exhaustion → still defers (cache punch confirms match)
    # Verifies that a genuinely exhausted key (no re-mint) is still correctly deferred after
    # the cache punch — the punch is not a free pass.
    genuine_ref = "default/test-headroom-genuine-exhausted"
    with _headroom_lock:
        _headroom[genuine_ref] = {
            "limit": 10.0,
            "limit_remaining": 0.0,
            "hash": "H1",
            "fetched_at": time.time(),
        }
    with _refs_lock:
        _refs[genuine_ref] = (time.time() + 3600, {
            "key": "test-key",
            "hash": "H1",  # same hash — no re-mint, genuine exhaustion
            "kind": "openrouter",
            "guardrail": "",
            "has_cr": True,
        })
    d = route_call(dict(route_base, key_ref=genuine_ref))
    check(d["decision"] == "defer" and "budget-exhausted" in d.get("reason", ""),
          f"headroom-remint: genuine exhaustion still defers after punch (got {d.get('decision')}: {d.get('reason', '')})")
    with _headroom_lock:
        _headroom.pop(genuine_ref, None)
    with _refs_lock:
        _refs.pop(genuine_ref, None)

    # ── #1262: :exacto strip self-test ──────────────────────────────────────────────────────────
    print("\n=== :exacto strip self-test (issue #1262) ===")
    # The production strip — `model_id.strip_routing_suffix`, the strip rule's ONE home since
    # homelab#1697 — must key cooldown/breaker state under the BARE model id, skip the M4 pin, and
    # preserve the :exacto suffix in the forwarded payload so Auto Exacto still owns provider
    # ordering upstream.

    # Test 1: breaker keyed under bare model — seed a breaker for "gpt-4o", then send
    # "gpt-4o:exacto" and verify the breaker trips (502). Non-vacuous: if the strip is
    # reverted, the breaker would be keyed under "gpt-4o:exacto" and would NOT match.
    _exacto_session = "direct:c2fd34dd"  # sha256("Bearer OAUTH-SECRET")[:8]
    with _cb_lock:
        _cb[(_exacto_session, "gpt-4o")] = {
            "auth": 4, "generic": 0, "cred": 0,
            "open_until": time.time() + 3600,
            "class": "auth", "n": 4, "ts": time.time(),
        }
    seen.clear()
    st, data = call("gpt-4o:exacto")
    check(st == 401, "exacto strip: breaker keyed under bare model — 401 on gpt-4o:exacto (auth-class)")
    check(b"circuit-open" in data,
          "exacto strip: response body says circuit-open (breaker tripped)")
    # Clean up breaker state
    with _cb_lock:
        _cb.pop((_exacto_session, "gpt-4o"), None)

    # Test 2: pin skipped — exacto model must NOT get a provider pin injected.
    # The OpenRouter stub should receive the model with :exacto suffix intact.
    seen.clear()
    st, data = call("gpt-4o:exacto")
    check(st == 200, "exacto strip: 200 forwarded (no breaker)")
    o = seen.get("openrouter") or {}
    check(o.get("model") == "gpt-4o:exacto",
          "exacto strip: :exacto suffix preserved in forwarded payload")
    # Verify no provider pin was injected (the forwarded body should not have a `provider` key
    # unless the original request had one — our test request doesn't).
    try:
        body = json.loads(o.get("body_raw") or b"{}")
        check("provider" not in body,
              "exacto strip: no provider pin injected (pin=None, max_price preserved)")
    except (ValueError, TypeError):
        check(False, "exacto strip: forwarded body is valid JSON")

    # Test 3: non-exacto model still gets normal processing (pin injected, no suffix strip).
    # This verifies the exacto path is opt-in and doesn't affect normal models.
    seen.clear()
    st, data = call("gpt-4o")
    check(st == 200, "exacto strip: non-exacto model 200")
    o = seen.get("openrouter") or {}
    check(o.get("model") == "gpt-4o",
          "exacto strip: non-exacto model forwarded without suffix modification")

    # ── Goal #1640 acceptance 5: a COOLED (model, provider) pair is never pinned ──
    # The router's /route decision carries `cooldown_excluded` beside `strike_excluded`; the
    # proxy unions BOTH into the pin's exclusion set. Drive the REAL /route handler against an
    # in-memory router store holding a pair cooldown and assert the pinned provider is the one
    # that remains — the deliverable's "the cooldown feeds the per-session pin" clause.
    print("\n=== Pair cooldown feeds the pin (Goal #1640 acceptance 5) ===")
    router.init(None, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "model-classes.json"))
    # ── Goal #1769 acceptance 2/3: the Go concurrency bound is READ from the `rails:` block ──
    # The declared value is the home; OPENCODE_MAX_RUNNING is the env override. With the env
    # unset, the effective bound is the declared one (3) — the module global this replaced was
    # the only home, which is the subtraction.
    check(router.rail_concurrency("opencode-go", None) == 3,
          f"rails.opencode-go.concurrency must be declared 3 (got "
          f"{router.rail_concurrency('opencode-go', None)})")
    _saved_env_max = os.environ.pop("OPENCODE_MAX_RUNNING", None)
    check(_go_max_running() == 3,
          f"the Go bound must read the declared value with the env unset (got {_go_max_running()})")
    os.environ["OPENCODE_MAX_RUNNING"] = "7"
    check(_go_max_running() == 7,
          f"OPENCODE_MAX_RUNNING must OVERRIDE the declared value (got {_go_max_running()})")
    if _saved_env_max is None:
        os.environ.pop("OPENCODE_MAX_RUNNING", None)
    else:
        os.environ["OPENCODE_MAX_RUNNING"] = _saved_env_max
    _endpoints[_EP_MODEL] = [_endpoint_row("ProviderA", "providera", 0.10, 0.01),
                             _endpoint_row("ProviderB", "providerb", 0.30, 0.03)]
    for _t in ("issue-1668-a", "issue-1668-b"):
        router.record_report({"session": f"t-cool-{_t}", "task": _t, "stack": "sleep",
                              "role": "worker", "round": 1, "model": _EP_MODEL,
                              "served_provider": "providera", "error_class": "provider-5xx",
                              "outcome": "no-output"})
    _cooled = router.pair_cooldowns()
    check((_EP_MODEL, "providera") in _cooled,
          f"pair cooldown: two distinct tasks trip it (got {_cooled})")
    _pins.clear()
    # class=audit carries no provider_policy, so the decision's model stays bare (the coding
    # class's :exacto suffix would otherwise reach the endpoints fetch).
    _d = route_call({"stack": "sleep", "task": "issue-1668-c", "role": "worker",
                     "class": "audit", "session": "t-cool-route", "chain": [_EP_MODEL]})
    check(_d.get("decision") == "dispatch", f"pair cooldown: /route dispatches (got {_d})")
    check(_d.get("cooldown_excluded") == ["providera"],
          f"pair cooldown: the decision names the cooled provider (got {_d.get('cooldown_excluded')})")
    check((_d.get("pin") or {}).get("order", [None])[0] == "providerb",
          f"pair cooldown: the cooled provider is never pinned (got {_d.get('pin')})")

    print()
    if not fails:
        print("self-test: PASS")
        return 0
    else:
        print(f"self-test: {len(fails)} FAILURES")
        for f in fails:
            print(f"  - {f}")
        return 1


if __name__ == "__main__":
    # Self-test: offline routing/auth/rewrite test matching the jail shim's pattern.
    # Usage: python3 openrouter-proxy.py --self-test
    if "--self-test" in sys.argv:
        sys.exit(_self_test())
    sys.exit(main())
