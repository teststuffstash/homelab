"""The runtime tier derivation (GW-MODEL-TIERS §The derivation at a refresh, specs/endpoints/catalog.md).

The gateway derives the per-(rail, tier) model lists ITSELF, after every good refresh of either catalog
leg, from the evidence in its own store — the benched rows the OpenRouter leg keeps (`GET /catalog/openrouter`
`benchmarks`), the Go price (`GET /catalog/opencode` `pricing`), the openrouter models' selected endpoints
and rides, the codex catalog view's listed, eligible ids (the `codex` rail's candidates), the manual benchmark rows when a file is mounted, and the policy's `tiers` block. The derivation
is `agent_gateway.tiers`' own (`build_snapshot` assembles the candidate rows, `derive` / `unscored` run the
rules) — nothing of it is rewritten here; only where its inputs come from and where its output goes.

CUT OVER (GW-SESSIONS-ADMIT): the admission walks `walk()`; the policy's priced-rail lists order nothing.
`GET /catalog/tiers` shows the derivation and `equals_walked` (true wherever a list is derived). The last good derivation is kept in the store (`catalog_snapshots`,
source `tier-derivation`) and survives a restart; a refresh whose derivation cannot run keeps it.
`evidence_age` is `gateway_tier_evidence_age_seconds`: seconds since the benched set's `as_of` behind the
walked derivation (the OpenRouter snapshot's `fetched_at` when the feed names none); absent with no derivation.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from .config import RAIL_PREFIX, TIERS, Policy
from .providers import SNAPSHOT_SOURCE as OR_SOURCE
from .store import SnapshotCache, Store
from .tiers import (
    AA_SOURCE,
    ManualError,
    build_snapshot,
    derive,
    parse_manual,
    undecided,
    unscored,
)
from .versions import active_holds, family_of, versions_of

log = logging.getLogger("gateway.tierview")

SOURCE = "tier-derivation"  # the store's catalog_snapshots row
RAILS = ("anthropic", "opencode", "openrouter", "codex")


def _iso(ts: float | None) -> str | None:
    from .store import iso

    return iso(ts)


def _ts(v) -> float | None:
    """An ISO-8601 stamp as epoch seconds (a stamp without a zone is UTC); None when absent or unreadable."""
    if not isinstance(v, str) or not v:
        return None
    try:
        at = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp()


def _parse_derivation(derived_at: float, body: dict) -> tuple[float, dict]:
    if not isinstance(body.get("rails"), dict):
        raise ValueError("no rails")
    return derived_at, body


class TierDerivation:
    """Runs `derive` over the store's evidence, keeps the last good result, serves the view."""

    def __init__(self, policy: Policy, store: Store, go_view: Callable[[], dict], or_view: Callable[[], dict] | None,
                 clock, manual_path: str = "", list_prices: Callable[[], dict | None] | None = None, *,
                 codex_ids: Callable[[], list[str] | None]):
        self.policy = policy
        self.store = store
        self.go_view = go_view
        self.or_view = or_view
        self.clock = clock
        self.manual_path = manual_path
        self.list_prices = list_prices  # the subscription list prices (GW-MODEL-TIERS §The list price); None = none read
        self.codex_ids = codex_ids  # the codex candidates' ids (`CodexCatalog.candidates`); None = no codex snapshot
        # GW-LEADER §A follower reads the leader's results: the derivation is the store's row, re-read whenever
        # its version moved — the leader derives at its refreshes, every replica's walk reads the result.
        self._cache = SnapshotCache(store, SOURCE, _parse_derivation, "tierview")
        self._local: tuple[float | None, dict] | None = None  # a hand-set derivation (tests), kept until the row moves
        self._local_version: int | None = None

    def _current(self) -> tuple[float | None, dict]:
        stored = self._cache.get()
        if self._local is not None and self._cache.version == self._local_version:
            return self._local
        self._local = None
        return stored if stored is not None else (None, {})

    def _set(self, derived_at: float | None, body: dict) -> None:
        self._current()
        self._local, self._local_version = (derived_at, body), self._cache.version

    @property
    def derived_at(self) -> float | None:
        return self._current()[0]

    @derived_at.setter
    def derived_at(self, value: float | None) -> None:
        self._set(value, self.body)

    @property
    def body(self) -> dict:
        return self._current()[1]

    @body.setter
    def body(self, value: dict) -> None:
        self._set(self.derived_at, value)

    # -- inputs -----------------------------------------------------------------------------------
    def _manual(self) -> tuple[dict | None, str | None]:
        """(the manual file's document, why it was refused): no path or no file = no manual rows; a file
        `parse_manual` refuses is refused WHOLE — the derivation runs without it (⚖)."""
        if not self.manual_path:
            return None, None
        path = Path(self.manual_path)
        if not path.is_file():
            return None, None
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            parse_manual(doc)
        except (OSError, ValueError, ManualError) as e:  # a ManualError is a ValueError; json errors are too
            log.error("tierview: the manual benchmark file is refused (%s) — deriving without it", e)
            return None, str(e)
        return doc, None

    def versions(self, policy_id: str) -> list[tuple[str, str]]:
        """GW-MODEL-VERSION: the versions of a `claude/<family>` among the ids this derivation joins to — the benched set
        the store holds and the manual rows where a file is mounted — newest first, as (exact id, benchmark row id)."""
        family = family_of(policy_id)
        if family is None:
            return []
        row = self.store.snapshot_load(OR_SOURCE)
        ids = set(((row[1] if row else {}).get("benchmarks")) or {})
        manual, _ = self._manual()
        if manual is not None:
            ids |= {r["id"] for r in manual.get("rows", ()) if isinstance(r, dict) and isinstance(r.get("id"), str)}
        return versions_of(family, ids)

    def _subscription(self, rail: str) -> list[str]:
        r = self.policy.rails.get(rail)
        ids: list[str] = []
        for tier in TIERS:
            for pid in (r.models.get(tier, ()) if r else ()):
                if pid not in ids:
                    ids.append(pid)
        return ids

    def pending(self) -> bool:
        """True while no derivation is stored AND one could run (a `tiers` block, the OpenRouter leg):
        the catalogs' startup_delay then refreshes at once — the walk defers until this first one."""
        return self.derived_at is None and self.policy.tiers is not None and self.or_view is not None

    # -- the derivation ---------------------------------------------------------------------------
    def run(self) -> bool:
        """Derive now. False (the last good derivation stands) when it cannot run: no `tiers` block,
        no OpenRouter leg, no benched rows."""
        try:
            return self._run()
        except Exception:  # noqa: BLE001 — a derivation never takes a refresh down; the last good one stands
            log.exception("tierview: the derivation raised — keeping the last good one")
            return False

    def _run(self) -> bool:
        tiers = self.policy.tiers
        if tiers is None or self.or_view is None:
            return False
        orv = self.or_view()
        benched = orv.get("benchmarks") or {}
        if not benched:
            log.info("tierview: no benched rows — keeping the last good derivation")
            return False
        gov = self.go_view()
        go_held = (gov.get("sources") or {}).get("config", {}).get("fetched_at") is None
        codex_ids = self.codex_ids() if "codex" in self.policy.rails else None
        manual, refused = self._manual()
        now = self.clock()
        capability = [[mid, AA_SOURCE, r.get("intelligence"), r.get("coding"), r.get("agentic"), None,
                       r.get("coding_agent"), r.get("coding_agent_name")] for mid, r in benched.items()]
        snap = build_snapshot(
            capability=capability,
            go_catalog=gov if not go_held else {"models": {}, "sources": {"config": {"fetched_at": None}}},
            openrouter_catalog=orv,
            anthropic_aliases=self._subscription("anthropic"),
            codex_candidates=[RAIL_PREFIX["codex"] + cid for cid in codex_ids or ()],
            snapshot_at=_iso(now) or "", manual=manual,
            held=active_holds(self.store, now, self.policy.session_ttl_s), axes=(tiers.score, *self.policy.role_axes()),
            list_prices=self.list_prices() if self.list_prices is not None else None)
        held = {r for r in RAILS if r not in self.policy.rails or (r == "opencode" and go_held) or (r == "codex" and codex_ids is None)}
        snap["rails"] = {r: rows for r, rows in snap["rails"].items() if r not in held}
        prev = self.body.get("rails") or {}
        rails: dict[str, dict] = {}
        # GW-MODEL-TIERS §An axis a role names: the block's axis, then one more run per other axis a role names
        for axis in (tiers.score, *self.policy.role_axes()):
            ax_tiers = replace(tiers, score=axis)
            lists = derive(snap, ax_tiers)
            undec = undecided(snap, ax_tiers)
            unsc = unscored(snap, ax_tiers)
            for rail, per_tier in lists.items():
                rows = snap["rails"][rail]
                prev_rail = prev.get(rail, {})
                prev_tiers = prev_rail.get("tiers", {}) if axis == tiers.score else ((prev_rail.get("axes") or {}).get(axis) or {}).get("tiers", {})
                out_tiers: dict[str, dict] = {}
                for tier in TIERS:
                    ids = per_tier[tier]
                    if ids:
                        out_tiers[tier] = {"list": ids, "evidence": {pid: self._evidence(rows[pid], axis) for pid in ids}}
                    else:  # undecided: the last derived list stands, never an empty one
                        out_tiers[tier] = prev_tiers.get(tier) or {"list": [], "evidence": {}}
                block = {"tiers": out_tiers, "undecided": undec.get(rail, []), "unscored": unsc.get(rail, [])}
                if axis == tiers.score:
                    rails[rail] = {**block, "axes": {}}
                else:
                    rails[rail]["axes"][axis] = block
        cap = snap["sources"]["capability"]
        body = {
            "stamps": {"benchmarks_as_of": (orv.get("sources") or {}).get("benchmarks", {}).get("as_of"),
                       "openrouter_fetched_at": orv.get("fetched_at"),
                       "opencode_fetched_at": None if go_held else snap["sources"]["go_catalog"]["fetched_at"]},
            "manual": {"used": (cap.get("manual") or {}).get("used", []), "retired": (cap.get("manual") or {}).get("retired", []),
                       "refused": refused},
            "rails": rails,
        }
        self._cache.put(now, body, (now, body))
        self._local = None
        log.info("tierview: derived — %s", "; ".join(f"{r}: " + "/".join(str(len(t['list'])) for t in v['tiers'].values())
                                                      for r, v in rails.items()))
        return True

    @staticmethod
    def _evidence(row: dict, axis: str) -> dict:
        rides = row.get("rides") or {}
        return {"aa_id": row.get("aa_id"), "score": row.get(axis), "price": row.get("out_price"), "basis": row.get("price_basis"),
                "score_source": row.get("score_source", "feed"),
                "rides": {"clean": rides.get("clean", 0), "judged": rides.get("judged", 0), "prior": rides.get("prior", 1.0)}}

    def _lists(self, rail: str, axis: str | None) -> dict | None:
        """The stored lists block a walk on `axis` reads for `rail` (GW-SESSIONS-ADMIT §A role's score axis): the
        axis's own when the derivation holds it, else the block axis's (an axis named after the last derivation ran).
        None = the rail has no derivation."""
        v = (self.body.get("rails") or {}).get(rail)
        if v is None:
            return None
        block = self.policy.tiers.score if self.policy.tiers is not None else None
        if axis is not None and axis != block:
            held = (v.get("axes") or {}).get(axis)
            if held is not None:
                return held
        return v

    def walk(self, rail: str, tier: str, axis: str | None = None) -> tuple[str, ...] | None:
        """The list the admission walks (GW-SESSIONS-ADMIT): the derivation's (last good) list for (rail, tier) on the
        role's `axis` (None = the block's). None = the rail has no derivation; () = derived, nothing for this tier."""
        v = self._lists(rail, axis)
        if v is None:
            return None
        return tuple(((v.get("tiers") or {}).get(tier) or {}).get("list") or ())

    def scores(self, rail: str, tier: str, axis: str | None = None) -> dict[str, float | None]:
        """The `score` each id of the walked (rail, tier) list carries in the derivation's evidence (GW-SESSIONS-ADMIT
        §The strongest is the highest score); None = an evidence row with no score; an id with no row is absent."""
        v = self._lists(rail, axis) or {}
        ev = ((v.get("tiers") or {}).get(tier) or {}).get("evidence") or {}
        return {mid: (row or {}).get("score") for mid, row in ev.items()}

    def cells(self) -> list[tuple[str, str, str, int]]:
        """`gateway_tier_cell`: (rail, tier, model, position from 1) for every model of the STORED derivation's walked
        lists; a rail with no derivation has none."""
        out: list[tuple[str, str, str, int]] = []
        stored = self.body.get("rails") or {}  # the stored row itself, not walk(): what is rendered is what is stored
        for rail in RAILS:
            for tier in TIERS:
                ids = (((stored.get(rail) or {}).get("tiers") or {}).get(tier) or {}).get("list") or ()
                out += [(rail, tier, mid, i) for i, mid in enumerate(ids, 1)]
        return out

    def evidence_age(self, now: float) -> float | None:
        """`gateway_tier_evidence_age_seconds`: seconds since the benched set's `as_of` behind the walked
        derivation (⚖ the OpenRouter snapshot's `fetched_at` when the feed names no `as_of`). None — no
        series — while no derivation exists; a kept derivation keeps ageing while refreshes fail."""
        if self.derived_at is None:
            return None
        stamps = self.body.get("stamps") or {}
        at = _ts(stamps.get("benchmarks_as_of"))
        if at is None:
            at = _ts(stamps.get("openrouter_fetched_at"))
        return None if at is None else max(0.0, now - at)

    def _block_view(self, rail: str, axis: str | None, v: dict) -> dict:
        tiers = {}
        for tier in TIERS:
            t = (v.get("tiers") or {}).get(tier) or {"list": [], "evidence": {}}
            walked = self.walk(rail, tier, axis)  # the cut-over: the admission walks the derivation itself
            tiers[tier] = {"list": t["list"], "evidence": t["evidence"], "equals_walked": walked is not None and list(walked) == t["list"]}
        return {"tiers": tiers, "undecided": v.get("undecided", []), "unscored": v.get("unscored", [])}

    # -- the view ---------------------------------------------------------------------------------
    def view(self) -> dict:
        """`GET /catalog/tiers`: the derivation beside the lists the admission walks. No derivation =
        `derived_at` null and no rails, never an error."""
        stamps = self.body.get("stamps") or {"benchmarks_as_of": None, "openrouter_fetched_at": None, "opencode_fetched_at": None}
        manual = self.body.get("manual") or {"used": [], "retired": [], "refused": None}
        rails: dict[str, dict] = {}
        for rail, v in (self.body.get("rails") or {}).items():
            axes = {axis: self._block_view(rail, axis, b) for axis, b in (v.get("axes") or {}).items()}  # {} for a derivation stored before `axes`
            rails[rail] = {**self._block_view(rail, None, v), "axes": axes}
        return {"derived_at": _iso(self.derived_at), **stamps, "manual": manual, "rails": rails}
