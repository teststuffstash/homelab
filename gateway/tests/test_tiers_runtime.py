"""GW-MODEL-TIERS §The derivation at a refresh — the gateway derives the tier lists itself after every good
catalog refresh, keeps the last good derivation, and shows it on GET /catalog/tiers beside the lists the
admission walks (specs/endpoints/catalog.md; homelab#3307, the shadow step of the runtime-tiers Goal); §The
rulings bound on such a derivation and §The evidence age (homelab#3309: no committed snapshot).

Worlds: `policy-default · openrouter-endpoints` with the Go catalog (catalog-ok + docs-ok, T0 = the test clock)
and, per row, either the real legs (the openrouter-catalog fakes: the trigger, failed-input and restart rows)
or a hand-written openrouter view standing in for the OpenRouter leg's evidence (specs/worlds/README.md §The
tier derivation world). The tables are the spec's, verbatim (the header is the parameter list).
"""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
from pathlib import Path

import httpx
import pytest

from agent_gateway.app import create_app
from agent_gateway.codex import CodexBackend
from agent_gateway.config import RAIL_PREFIX
from agent_gateway.tiers import SUBSCRIPTION_RAILS, join_aa_id, list_price, row_cost, same_model

from ._catalog_rows import (
    SecondGateway,
    at_iso,
    at_offset,
    iso,
    joined,
    num,
    or_refresh,
    or_refreshed,
    verdict,
)
from ._codex_world import (  # noqa: F401 — fixtures
    CODEX_BASE,
    codex_policy,
    codex_store,
    codex_transport,
    codex_upstream,
    exchange,
)
from .conftest import attach_json, given, quiet, rule, when, world
from .test_catalog_codex_canary import DECLARATION, WIRE, _history, _record

pytestmark = rule("GW-MODEL-TIERS")
WORLD = "openrouter-endpoints + the Go catalog"
SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "specs" / "endpoints" / "catalog.schema.json").read_text(encoding="utf-8"))
T0 = 1_800_000_000.0
TIERS = ("heavy", "standard", "light")  # the page's reading order

V4, V41, GLM = "deepseek/deepseek-v4-flash", "deepseek/deepseek-v4.1-flash", "z-ai/glm-5.3-flash"
ABBR = {V4: "V4", V41: "V41", GLM: "GLM", **{f"claude/fx{c}": f"FX{c.upper()}" for c in "abcde"}}
OUT = {V4: 0.3, V41: 0.2, GLM: 0.1}
BENCH = {V4: 50, V41: 40, GLM: 30, **{f"anthropic/claude-fx{c}-1.0": v for c, v in zip("abcd", (20, 40, 60, 80), strict=True)}}
# the hand-written world's subscription list prices (specs/worlds/README.md §The tier derivation world): the aliases
# `claude/fxa` … `claude/fxe` at models.dev's dashed spelling, out $1 … $5 / in $0.2 … $1 per 1M — cheapest = lowest score
HAND_LIST_PRICES = {"anthropic": {f"claude-fx{c}-1-0": {"in": 0.2 * i, "out": float(i)} for i, c in enumerate("abcde", 1)}}
WALKED = {
    "openrouter": {"heavy": (V41,), "standard": (V41, V4), "light": (V4, V41)},
    "anthropic": {"light": ("claude/fxa", "claude/fxb"), "standard": ("claude/fxc",), "heavy": ("claude/fxd",)},
}


AS_OF = "2027-01-14T00:00:00Z"


def hand_view(*, glm_intelligence="30", priced=True, at: float = T0, as_of: str | None = AS_OF, agent: bool = False) -> dict:
    """The OpenRouter leg's evidence as `GET /catalog/openrouter` carries it (the hand-written world)."""
    bench = {mid: {"intelligence": v, "coding": None, "agentic": None} for mid, v in BENCH.items()}
    bench[GLM]["intelligence"] = None if glm_intelligence == "null" else float(glm_intelligence)
    for mid in bench:  # the feed's coding-agent index; the four aliases are measured in Claude Code (FXA … FXD 80 / 60 / 40 / 20)
        bench[mid] |= {"coding_agent": None, "coding_agent_name": None}
    if agent:
        for c, v in zip("abcd", (80, 60, 40, 20), strict=True):
            bench[f"anthropic/claude-fx{c}-1.0"] |= {"coding_agent": v, "coding_agent_name": "Claude Code"}
    if glm_intelligence == "null":
        bench[GLM]["coding"] = 70
    models = {mid: {"selected": "p", "endpoints": [{"slug": "p", "service_tier": None, "in_price": 0.05, "uptime_1d": 100.0,
                                                     "out_price": price if priced else None, "rides": {"clean": 0, "judged": 0}}]}
              for mid, price in OUT.items()}
    return {"fetched_at": iso(at), "sources": {"benchmarks": {"as_of": as_of}}, "benchmarks": bench, "models": models}


def _abbr(ids) -> str:
    return ", ".join(ABBR.get(i, i) for i in ids) or "none"


def _lists(rail: dict) -> str:
    return " · ".join(f"{t} {_abbr(rail['tiers'][t]['list'])}" for t in TIERS)


def _flags(rail: dict) -> str:
    return " · ".join(f"{t} {str(rail['tiers'][t]['equals_walked']).lower()}" for t in TIERS)


def _rails_of(view: dict) -> dict:
    return {r: {t: v["tiers"][t]["list"] for t in TIERS} for r, v in view["rails"].items()}


async def tiers_view(gw) -> dict:
    r = await gw.get("/catalog/tiers")
    assert r.status_code == 200, r.text
    return r.json()


def _walk(policy, rail: str) -> None:
    for tier, ids in WALKED[rail].items():
        policy.rails[rail].models[tier] = ids


# ── The refresh runs the derivation ──────────────────────────────────────────────────────────
TRIGGER_ROWS = [
    pytest.param("the Go catalog (the world's) at T0, no derivation", "openrouter leg ok at T0 + 21600 s", "T0 + 21600 s",
                 id="a good openrouter refresh derives ⚖"),
    pytest.param("the openrouter leg refreshed at T0", "Go leg docs source ok at T0 + 21600 s", "T0 + 21600 s",
                 id="a good Go refresh derives too ⚖"),
]


@pytest.mark.parametrize(("store_before", "refresh", "expected_derived_at"), TRIGGER_ROWS, ids=[p.id for p in TRIGGER_ROWS])
async def test_refresh_runs_the_derivation(gw, app, clock, store_before, refresh, expected_derived_at):
    world(note=f"{WORLD}; the real legs")
    with given(f"store_before = {store_before}"):
        if store_before.startswith("the openrouter leg"):
            await or_refreshed(app)
        assert (await tiers_view(gw))["derived_at"] is None or store_before.startswith("the openrouter leg")
        clock.advance(21600)
    if refresh.startswith("openrouter"):
        await or_refresh(app)
    else:
        with when("the Go catalog's docs source refreshes"):
            with quiet():
                assert await app.state.catalog.refresh_source("docs") == "ok"
    v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    verdict(f"derived_at = {expected_derived_at}", expected_derived_at={"expected": at_iso(expected_derived_at), "actual": v["derived_at"]},
            store_before={"actual": store_before}, refresh={"actual": refresh})


# ── The derivation at a refresh ──────────────────────────────────────────────────────────────
DERIVE_ROWS = [
    pytest.param("catalogs and benched rows at T0, no derivation", "ok", "openrouter", "T0 + 21600 s",
                 "heavy V4 · standard V41, V4 · light GLM, V41, V4", "none", "none", "heavy true · standard true · light true",
                 id="a good refresh derives every rail's tiers ⚖"),
    pytest.param("a derivation at T0", "GLM intelligence 30 → 48", "openrouter", "T0 + 21600 s",
                 "heavy GLM, V4 · standard GLM, V41, V4 · light GLM, V41, V4", "none", "none", "heavy true · standard true · light true",
                 id="the feed moves, the lists move with no commit ⚖"),
    pytest.param("a derivation at T0: heavy V4 · standard V41, V4 · light GLM, V41, V4", "every openrouter price null", "openrouter", "T0 + 21600 s",
                 "heavy V4 · standard V41, V4 · light GLM, V41, V4", "heavy, standard, light", "none", "heavy true · standard true · light true",
                 id="a tier with no priced candidate is undecided and keeps its last derived list ⚖"),
    pytest.param("catalogs at T0", "GLM intelligence null", "openrouter", "T0 + 21600 s",
                 "heavy V4 · standard V41, V4 · light V41, V4", "none", "GLM", "heavy true · standard true · light true",
                 id="a benched candidate with no value on the score axis is in no list and is named ⚖"),
    pytest.param("policy rails.anthropic.models naming four aliases", "ok", "anthropic", "T0 + 21600 s",
                 "heavy FXD · standard FXC, FXD · light FXB, FXC, FXD", "none", "none", "heavy true · standard true · light true",
                 id="the anthropic rail's candidates are the policy's ids ⚖"),
]


@pytest.mark.parametrize(("store_before", "refresh", "rail", "expected_derived_at", "expected_lists", "expected_undecided",
                          "expected_unscored", "expected_equals_walked"), DERIVE_ROWS, ids=[p.id for p in DERIVE_ROWS])
async def test_derivation_at_a_refresh(gw, app, policy, clock, store_before, refresh, rail, expected_derived_at, expected_lists,
                                       expected_undecided, expected_unscored, expected_equals_walked):
    world(note=f"{WORLD}; a hand-written openrouter view")
    td = app.state.tier_derivation
    with given(f"store_before = {store_before}; the policy's lists as the world's legend"):
        _walk(policy, "openrouter")
        _walk(policy, "anthropic")
        td.or_view = lambda: hand_view()
        td.list_prices = lambda: HAND_LIST_PRICES
        if store_before.startswith("a derivation"):
            assert td.run()
        else:
            assert (await tiers_view(gw))["derived_at"] is None
        clock.advance(21600)
        change = {"ok": {}, "GLM intelligence 30 → 48": {"glm_intelligence": "48"}, "every openrouter price null": {"priced": False},
                  "GLM intelligence null": {"glm_intelligence": "null"}}[refresh]
        td.or_view = lambda: hand_view(at=clock(), **change)
    with when(f"the OpenRouter leg's good refresh at T0 + 21600 s ({refresh}) fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await tiers_view(gw)
    r = v["rails"][rail]
    attach_json("GET /catalog/tiers", v)
    undecided = ", ".join(t for t in TIERS if t in r["undecided"]) or "none"
    verdict(f"derived_at = {expected_derived_at} · lists = {expected_lists} · undecided = {expected_undecided} · unscored = {expected_unscored} · "
            f"equals_walked = {expected_equals_walked}",
            expected_derived_at={"expected": at_iso(expected_derived_at), "actual": v["derived_at"]},
            expected_lists={"expected": expected_lists, "actual": _lists(r)},
            expected_undecided={"expected": expected_undecided, "actual": undecided},
            expected_unscored={"expected": expected_unscored, "actual": _abbr(r["unscored"])},
            expected_equals_walked={"expected": expected_equals_walked, "actual": _flags(r)},
            store_before={"actual": store_before}, refresh={"actual": refresh}, rail={"actual": rail})


HELD_ROWS = [
    pytest.param("none", "heavy FXD · standard FXC, FXD · light FXB, FXC, FXD", "none",
                 id="nothing held: the newest version places the family"),
    pytest.param("claude-fxd-1-0", "heavy FXC · standard FXD, FXC · light FXB, FXD, FXC", "none",
                 id="the newest version held: the older score moves the family, here off heavy ⚖"),
]


@pytest.mark.parametrize(("held", "expected_lists", "expected_unscored"), HELD_ROWS, ids=[p.id for p in HELD_ROWS])
async def test_derivation_with_a_held_version(gw, app, policy, clock, held, expected_lists, expected_unscored):
    world(note=f"{WORLD}; a hand-written openrouter view with claude-fxd-0.9")
    td = app.state.tier_derivation
    with given(f"policy rails.anthropic.models naming four aliases · held = {held}"):
        _walk(policy, "openrouter")
        _walk(policy, "anthropic")
        td.list_prices = lambda: {"anthropic": {**HAND_LIST_PRICES["anthropic"], "claude-fxd-0-9": {"in": 0.5, "out": 2.5}}}
        if held != "none":
            app.state.sessions.store.hold_version(held, "2.1.347", clock())
        clock.advance(21600)

        def view() -> dict:
            v = hand_view(at=clock())
            v["benchmarks"]["anthropic/claude-fxd-0.9"] = {"intelligence": 50, "coding": None, "agentic": None,
                                                           "coding_agent": None, "coding_agent_name": None}
            return v
        td.or_view = view
    with when("the OpenRouter leg's good refresh at T0 + 21600 s fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await tiers_view(gw)
    r = v["rails"]["anthropic"]
    attach_json("GET /catalog/tiers", v)
    verdict(f"lists = {expected_lists} · unscored = {expected_unscored}",
            expected_lists={"expected": expected_lists, "actual": _lists(r)},
            expected_unscored={"expected": expected_unscored, "actual": _abbr(r["unscored"])},
            held={"actual": held})


# ── An axis a role names ─────────────────────────────────────────────────────────────────────
AXIS_ROWS = [
    pytest.param("policy rails.anthropic.models naming four aliases", "ok",
                 "heavy FXD · standard FXC, FXD · light FXB, FXC, FXD", "{}", id="no role names an axis: axes is empty ⚖"),
    pytest.param("policy rails.anthropic.models naming four aliases", "reviewer coding_agent, FXA … FXD 80 / 60 / 40 / 20 in Claude Code",
                 "heavy FXD · standard FXC, FXD · light FXB, FXC, FXD",
                 "coding_agent: heavy FXA · standard FXA, FXB · light FXA, FXB, FXC; unscored none; equals_walked true on every tier",
                 id="a role's axis is derived beside the block's ⚖"),
    pytest.param("policy rails.anthropic.models naming four aliases", "reviewer intelligence",
                 "heavy FXD · standard FXC, FXD · light FXB, FXC, FXD", "{}", id="a role naming the block's own axis adds nothing ⚖"),
]


@pytest.mark.parametrize(("store_before", "refresh", "expected_lists", "expected_axes"), AXIS_ROWS, ids=[p.id for p in AXIS_ROWS])
async def test_an_axis_a_role_names(gw, app, policy, clock, store_before, refresh, expected_lists, expected_axes):
    world(note=f"{WORLD}; a hand-written openrouter view")
    td = app.state.tier_derivation
    with given(f"store_before = {store_before}"):
        _walk(policy, "openrouter")
        _walk(policy, "anthropic")
        td.list_prices = lambda: HAND_LIST_PRICES
        td.or_view = lambda: hand_view()
        clock.advance(21600)
        agent = refresh.startswith("reviewer coding_agent")
        if refresh.startswith("reviewer"):
            axis = "coding_agent" if agent else "intelligence"
            policy.roles["reviewer"] = dataclasses.replace(policy.roles["reviewer"], score=axis)
        td.or_view = lambda: hand_view(at=clock(), agent=agent)
    with when(f"the OpenRouter leg's good refresh at T0 + 21600 s ({refresh}) fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    r = v["rails"]["anthropic"]
    axes = r["axes"]
    if not axes:
        got = "{}"
    else:
        got = "; ".join(f"{a}: " + " · ".join(f"{t} {_abbr(b['tiers'][t]['list'])}" for t in TIERS)
                        + f"; unscored {_abbr(b['unscored'])}; equals_walked "
                        + ("true on every tier" if all(b["tiers"][t]["equals_walked"] for t in TIERS) else "false somewhere")
                        for a, b in axes.items())
    verdict(f"lists = {expected_lists} · axes = {expected_axes}",
            expected_lists={"expected": expected_lists, "actual": _lists(r)},
            expected_axes={"expected": expected_axes, "actual": got},
            store_before={"actual": store_before}, refresh={"actual": refresh})


# ── What a failed input leaves ───────────────────────────────────────────────────────────────
FAIL_ROWS = [
    pytest.param("empty store", "openrouter leg fetch-failed", "none", "none", id="no benched rows, no derivation"),
    pytest.param("a derivation at T0", "openrouter leg fetch-failed at T0 + 21600 s", "T0", "the T0 lists", id="a failed refresh keeps the last good derivation"),
    pytest.param("benched rows present, no Go catalog", "ok", "T0 + 21600 s", "opencode: none; the other rails derived",
                 id="one rail's input missing holds that rail only ⚖"),
    pytest.param("a derivation at T0", "none (restart at T0 + 3600 s)", "T0", "the T0 lists", id="the derivation survives a restart"),
]


@pytest.mark.parametrize(("store_before", "refresh", "expected_derived_at", "expected_lists"), FAIL_ROWS, ids=[p.id for p in FAIL_ROWS])
async def test_failed_input(gw, app, mcp, clock, settings, policy, secrets, reviews, pods, mcp_transport, store_before, refresh,
                            expected_derived_at, expected_lists):
    world(note=f"{WORLD}; the real legs")
    at_t0: dict = {}
    with given(f"store_before = {store_before}"):
        if store_before == "empty store":
            pass
        else:
            if "no Go catalog" in store_before:
                app.state.catalog.snapshots.pop("config")
            else:
                await or_refreshed(app)
                at_t0 = _rails_of(await tiers_view(gw))
                assert at_t0, "the derivation at T0 holds rails"
        clock.advance(3600 if refresh.startswith("none") else 21600)
    second = None
    if refresh.startswith("none"):
        with when("a new gateway starts on the same store (a pod roll) at T0 + 3600 s"):
            second = SecondGateway(settings, policy, secrets, mcp_transport, reviews, pods, clock)
            v = await tiers_view(second.gw)
        await second.close()
    else:
        mcp.mcp = "503" if "fetch-failed" in refresh else "ok"
        await or_refresh(app)
        v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    rails = _rails_of(v)
    if expected_lists == "none":
        actual = "none" if not rails else f"{sorted(rails)}"
    elif expected_lists == "the T0 lists":
        actual = "the T0 lists" if rails == at_t0 else f"differs: {rails} vs {at_t0}"
    else:
        actual = expected_lists if "opencode" not in rails and set(rails) == {"anthropic", "openrouter"} else f"{sorted(rails)}"
    verdict(f"derived_at = {expected_derived_at} · lists = {expected_lists}",
            expected_derived_at={"expected": at_iso(expected_derived_at), "actual": v["derived_at"]},
            expected_lists={"expected": expected_lists, "actual": actual}, store_before={"actual": store_before}, refresh={"actual": refresh})


# ── The manual rows on the derivation ────────────────────────────────────────────────────────
MANUAL_ROWS = [
    pytest.param("a file", "FXE = 90", "claude/fxe 90", "used anthropic/claude-fxe-1.0 · retired none · refused none",
                 id="the derivation scores a manual row for an alias the feed lacks ⚖"),
    pytest.param("a file", "FXD = 95", "claude/fxd 80", "used none · retired anthropic/claude-fxd-1.0 · refused none",
                 id="a row the feed carries is reported retired and does not score ⚖"),
    pytest.param("none", "—", "claude/fxd 80", "used none · retired none · refused none", id="no file, no manual rows"),
    pytest.param("a file", "no source", "claude/fxd 80", "used none · retired none · refused naming source_url",
                 id="a malformed file is refused whole and the derivation runs without it ⚖"),
]


def _manual_doc(cell: str) -> dict:
    row = {"id": "anthropic/claude-fxe-1.0", "intelligence": 90, "coding": None, "agentic": None, "source_url": "https://bench.example/fx",
           "read_at": "2027-01-10", "note": "fx"}
    if cell == "FXD = 95":
        row |= {"id": "anthropic/claude-fxd-1.0", "intelligence": 95}
    if cell == "no source":
        del row["source_url"]
    return {"rows": [row]}


@pytest.mark.parametrize(("file", "manual_row", "expected_anthropic_heavy", "expected_manual"), MANUAL_ROWS, ids=[p.id for p in MANUAL_ROWS])
async def test_manual_rows(gw, app, policy, tmp_path, file, manual_row, expected_anthropic_heavy, expected_manual):
    world(note=f"{WORLD}; a hand-written openrouter view")
    td = app.state.tier_derivation
    with given(f"file = {file} · manual_row = {manual_row}; the policy declares claude/fxa … claude/fxe"):
        _walk(policy, "anthropic")
        policy.rails["anthropic"].models["heavy"] = ("claude/fxd", "claude/fxe")
        td.or_view = lambda: hand_view()
        td.list_prices = lambda: HAND_LIST_PRICES
        if file == "a file":
            path = tmp_path / "benchmarks-manual.json"
            path.write_text(json.dumps(_manual_doc(manual_row)), encoding="utf-8")
            td.manual_path = str(path)
    with when("the OpenRouter leg's good refresh fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    heavy = v["rails"]["anthropic"]["tiers"]["heavy"]
    top = " ".join(f"{i} {heavy['evidence'][i]['score']:g}" for i in heavy["list"])
    m = v["manual"]
    refused = "none" if not m["refused"] else "naming source_url" if "source_url" in m["refused"] else m["refused"]
    cell = f"used {', '.join(m['used']) or 'none'} · retired {', '.join(m['retired']) or 'none'} · refused {refused}"
    verdict(f"anthropic_heavy = {expected_anthropic_heavy} · manual = {expected_manual}",
            expected_anthropic_heavy={"expected": expected_anthropic_heavy, "actual": top},
            expected_manual={"expected": expected_manual, "actual": cell}, file={"actual": file}, manual_row={"actual": manual_row})


# ── The view's shape (tiers) ─────────────────────────────────────────────────────────────────
SHAPE_ROWS = [
    pytest.param("a derivation at T0", "exactly the schema's required keys", id="the view's shape is the schema's"),
    pytest.param("empty store", "`derived_at` null, no rails", id="no derivation is an empty view, never an error"),
]


@pytest.mark.parametrize(("state", "expected_shape"), SHAPE_ROWS, ids=[p.id for p in SHAPE_ROWS])
async def test_view_shape(gw, app, state, expected_shape):
    world(note=f"{WORLD}; the real legs")
    with given(f"state = {state}; catalog.schema.json `tiers_output`, `derived_tier`"):
        if state == "a derivation at T0":
            await or_refreshed(app)
    with when("GET /catalog/tiers"):
        v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    if state == "empty store":
        actual = expected_shape if v["derived_at"] is None and v["rails"] == {} else f"differs: {v}"
    else:
        out = SCHEMA["tiers_output"]
        tier = SCHEMA["$defs"]["derived_tier"]
        ev = tier["properties"]["evidence"]["additionalProperties"]
        want = {"view": sorted(out["required"]), "rail": sorted(out["properties"]["rails"]["additionalProperties"]["required"]),
                "tier": sorted(tier["required"]), "evidence row": sorted(ev["required"]), "manual": sorted(out["properties"]["manual"]["required"])}
        rails = v["rails"].values()
        got = {"view": sorted(v), "rail": sorted({k for r in rails for k in r}), "tier": sorted({k for r in rails for t in r["tiers"].values() for k in t}),
               "evidence row": sorted({k for r in rails for t in r["tiers"].values() for e in t["evidence"].values() for k in e}),
               "manual": sorted(v["manual"])}
        diff = {k: {"schema": want[k], "view": got[k]} for k in want if want[k] != got[k]}
        actual = expected_shape if not diff and rails else f"differs: {diff}"
    verdict(f"shape = {expected_shape}", expected_shape={"expected": expected_shape, "actual": actual}, state={"actual": state})


# ── The walked list is the derived one ───────────────────────────────────────────────────────
WALKED_ROWS = [pytest.param("a derivation at T0", "true on every tier", id="after the cut-over every tier equals what the admission walks ⚖")]


@pytest.mark.real_walk
@pytest.mark.parametrize(("store_state", "expected_equals_walked"), WALKED_ROWS, ids=[p.id for p in WALKED_ROWS])
async def test_the_walked_list_is_the_derived_one(gw, app, store_state, expected_equals_walked):
    world(note=f"{WORLD}; a hand-written openrouter view")
    with given("store = a derivation at T0"):
        app.state.tier_derivation.or_view = lambda: hand_view()
        app.state.tier_derivation.list_prices = lambda: HAND_LIST_PRICES
        assert app.state.tier_derivation.run()
    with when("GET /catalog/tiers"):
        v = await tiers_view(gw)
    attach_json("GET /catalog/tiers", v)
    flags = {f"{r}/{t}": v["rails"][r]["tiers"][t]["equals_walked"] for r in v["rails"] for t in TIERS}
    verdict("equals_walked = true on every tier", expected_equals_walked={"expected": expected_equals_walked,
                                    "actual": "true on every tier" if flags and all(flags.values()) else f"differs: {flags}"},
            store_state={"actual": store_state})


# ── The rulings, over a derivation ───────────────────────────────────────────────────────────
GLM52, UNBENCHED, UNPRICED = "z-ai/glm-5.2", "fx/unbenched", "fx/unpriced"


def ruling_view() -> dict:
    """The tier derivation's world plus the three openrouter models the rulings need (specs/worlds/README.md)."""
    v = hand_view()
    v["benchmarks"][GLM52] = {"intelligence": None, "coding": 70, "agentic": None}
    v["benchmarks"][UNPRICED] = {"intelligence": 49, "coding": None, "agentic": None}
    ep = {"slug": "p", "service_tier": None, "in_price": 0.01, "uptime_1d": 100.0, "rides": {"clean": 0, "judged": 0}}
    v["models"][GLM52] = {"selected": "p", "endpoints": [{**ep, "out_price": 0.05}]}
    v["models"][UNBENCHED] = {"selected": "p", "endpoints": [{**ep, "out_price": 0.01}]}
    v["models"][UNPRICED] = {"selected": None, "endpoints": []}
    return v


class Evidence:
    """The raw evidence the derivation read — the OpenRouter view, the Go view, the policy — read here by the
    page's candidate rule, not through the derivation, so each invariant is a second reading."""

    def __init__(self, orv: dict, gov: dict, policy, list_prices: dict):
        self.orv, self.gov, self.policy, self.list_prices = orv, gov, policy, list_prices
        self.benched = sorted(orv["benchmarks"])
        listed_go = sorted(mid for mid, m in (gov.get("models") or {}).items() if m.get("listed") and m.get("monthly_limit_usd") is not None)
        sub = {r: sorted({pid for t in ("light", "standard", "heavy") for pid in (policy.rails[r].models.get(t, ()) if r in policy.rails else ())})
               for r in SUBSCRIPTION_RAILS}
        sub_aa = [a for r in SUBSCRIPTION_RAILS for pid in sub[r] if (a := join_aa_id(pid, self.benched))]
        self.candidates = {"openrouter": sorted(orv["models"]), **sub,
                           "opencode": [RAIL_PREFIX["opencode"] + mid for mid in listed_go
                                        if not any(same_model(RAIL_PREFIX["opencode"] + mid, a) for a in sub_aa)]}

    def aa(self, pid: str) -> str | None:
        return join_aa_id(pid, self.benched)

    def score(self, pid: str):
        a = self.aa(pid)
        return self.orv["benchmarks"][a].get("intelligence") if a else None

    def price(self, rail: str, pid: str):
        if rail == "openrouter":
            m = self.orv["models"][pid]
            ep = next((e for e in m["endpoints"] if e["slug"] == m.get("selected")), None)
            return ep["out_price"] if ep else None
        if rail == "opencode":
            return (((self.gov.get("pricing") or {}).get("models") or {}).get(pid[len(RAIL_PREFIX["opencode"]):]) or {}).get("out")
        p = list_price(self.aa(pid), self.list_prices)  # a subscription rail: the list price, read by the page's rule
        return p["out"] if p else None

    def pool(self, rail: str) -> dict[str, float]:
        return {pid: float(self.score(pid)) for pid in self.candidates.get(rail, [])
                if isinstance(self.score(pid), int | float) and self.price(rail, pid) is not None}


def _listed(v: dict):
    """(rail, tier, id, its evidence row) for every id of every derived list on the view."""
    return [(rail, t, pid, r["tiers"][t]["evidence"][pid]) for rail, r in v["rails"].items() for t in TIERS for pid in r["tiers"][t]["list"]]


def _ruling_score(v, ev, policy):
    axis = policy.tiers.score
    out = [f"{rail}.{t}:{pid} has no {axis}" for rail, t, pid, e in _listed(v) if not isinstance(e["score"], int | float)]
    for rail, r in v["rails"].items():
        without = sorted(pid for pid in ev.candidates.get(rail, []) if ev.aa(pid) and ev.score(pid) is None)
        out += [f"{rail}:{pid} is benched with no {axis} and `unscored` does not name it" for pid in without if pid not in r["unscored"]]
        out += [f"`unscored` names {rail}:{pid}, which carries {axis} or is unbenched" for pid in r["unscored"] if pid not in without]
    return f"tiers.score: {axis}", out


def _ruling_bands(v, ev, policy):
    out = []
    for rail, t, pid, e in _listed(v):
        top = max(ev.pool(rail).values())
        if e["score"] < policy.tiers.bands[t] * top:
            out.append(f"{rail}.{t}:{pid} {num(e['score'])} < {policy.tiers.bands[t]} × {num(top)}")
    return "tiers.bands", out


def _ruling_cheapest(v, ev, policy):
    out = []
    for rail, r in v["rails"].items():
        if rail in SUBSCRIPTION_RAILS:
            continue
        for t in TIERS:
            ids = r["tiers"][t]["list"]
            costs = [row_cost({"out_price": r["tiers"][t]["evidence"][pid]["price"], "rides": r["tiers"][t]["evidence"][pid]["rides"]}, policy.tiers.cost) for pid in ids]
            if len(ids) > policy.tiers.cap:
                out.append(f"{rail}.{t} has {len(ids)} ids, over the cap")
            if costs != sorted(costs):
                out.append(f"{rail}.{t} not cost-ascending: {costs}")
    return "tiers.cap", out


def _ruling_subscription(v, ev, policy):
    out = []
    for rail in SUBSCRIPTION_RAILS:
        r = v["rails"].get(rail)
        if r is None:
            continue
        for t in TIERS:
            ev_rows = r["tiers"][t]["evidence"]
            out += [f"{rail}.{t}:{pid} priced off {e['basis']}" for pid, e in ev_rows.items() if e["price"] is not None and e["basis"] != "list"]
            costs = [row_cost({"out_price": ev_rows[pid]["price"], "rides": ev_rows[pid]["rides"]}, policy.tiers.cost) for pid in r["tiers"][t]["list"]]
            if costs != sorted(costs):
                out.append(f"{rail}.{t} not cost-ascending: {costs}")
    return "the list price", out


def _ruling_candidates(v, ev, policy):
    out = [f"{rail}.{t}:{pid} is no candidate of its rail" for rail, t, pid, _ in _listed(v) if pid not in ev.candidates.get(rail, [])]
    out += [f"openrouter.{t}:{pid} priced off {e['basis']}" for rail, t, pid, e in _listed(v) if rail == "openrouter" and e["basis"] != "endpoint"]
    out += [f"opencode.{t}:{pid} priced off {e['basis']}" for rail, t, pid, e in _listed(v)
            if rail == "opencode" and e["basis"] not in ("promise", "measured", "unlimited")]
    return "the sources", out


def _ruling_join(v, ev, policy):
    return "the rule", [f"{rail}.{t}:{pid} aa_id {e['aa_id']} ≠ {ev.aa(pid)}" for rail, t, pid, e in _listed(v) if e["aa_id"] != ev.aa(pid)]


def _ruling_unbenched(v, ev, policy):
    out = [f"{rail}.{t}:{pid} has no AA row" for rail, t, pid, e in _listed(v) if e["aa_id"] is None]
    out += [f"{rail}.{t}:{pid} unpriced" for rail, t, pid, e in _listed(v) if e["price"] is None]
    return "derive", out


RULINGS = {
    "every id of a derived list carries `intelligence`; a benched row without it is in no list and is named by `unscored`": _ruling_score,
    "within a rail, every id of a derived list scores ≥ its band × the rail's top score": _ruling_bands,
    "every priced-rail list has ≤ cap ids with non-decreasing cost per clean ride": _ruling_cheapest,
    "every anthropic and codex row with a price carries basis `list`, and each of their lists has non-decreasing cost per clean ride": _ruling_subscription,
    "every id of a derived list is a candidate of its rail's source: openrouter = the OpenRouter view's ids priced at the selected endpoint; "
    "anthropic = the policy's ids (this world declares no codex rail: its candidates are §The codex candidates' rows); "
    "opencode = the Go catalog's listed ids at the Go price, none a subscription rail's twin": _ruling_candidates,
    "every evidence row's `aa_id` is what `join_aa_id` returns over the store's benched ids": _ruling_join,
    "no id in a derived list has a null `aa_id`, nor a null price": _ruling_unbenched,
}
_INV = list(RULINGS)
RULING_ROWS = [
    pytest.param(_INV[0], "tiers.score: intelligence", "none", id="the score is the Artificial Analysis intelligence index ⚖"),
    pytest.param(_INV[1], "tiers.bands", "none", id="a tier is a band of the rail's best ⚖"),
    pytest.param(_INV[2], "tiers.cap", "none", id="each list is cheapest per clean ride first, capped ⚖"),
    pytest.param(_INV[3], "the list price", "none", id="the subscription rail is priced at list ⚖"),
    pytest.param(_INV[4], "the sources", "none", id="the candidates per rail ⚖"),
    pytest.param(_INV[5], "the rule", "none", id="the join to the AA row is a rule, not a table ⚖"),
    pytest.param(_INV[6], "derive", "none", id="unbenched never tiers ⚖"),
]


@pytest.mark.parametrize(("invariant", "expected_knob", "expected_violations"), RULING_ROWS, ids=[p.id for p in RULING_ROWS])
async def test_rulings(gw, app, policy, invariant, expected_knob, expected_violations):
    world(note=f"{WORLD}; a hand-written openrouter view + the rulings' three models")
    td = app.state.tier_derivation
    with given("the tier derivation's world with z-ai/glm-5.2 (no intelligence), fx/unbenched, fx/unpriced; "
               "rails.anthropic.models naming four aliases; one good refresh at T0"):
        _walk(policy, "anthropic")
        orv = ruling_view()
        td.or_view = lambda: orv
        td.list_prices = lambda: HAND_LIST_PRICES
        attach_json("the OpenRouter view (the evidence)", orv)
        app.state.orcatalog.on_refresh()
        v = await tiers_view(gw)
        attach_json("GET /catalog/tiers (the derivation)", v)
    ev = Evidence(orv, td.go_view(), policy, HAND_LIST_PRICES)
    assert v["rails"]["openrouter"]["tiers"]["light"]["list"] and v["rails"]["anthropic"]["tiers"]["heavy"]["list"], "the world derives lists to rule on"
    assert GLM52 in v["rails"]["openrouter"]["unscored"], "the world carries a benched row with no intelligence"
    with when(f"the invariant is evaluated over the derivation and its evidence: {invariant}"):
        knob, violations = RULINGS[invariant](v, ev, policy)
        attach_json("candidates per rail (the page's rule over the raw evidence)", ev.candidates)
    verdict(f"knob = {expected_knob} · violations = {expected_violations}",
            expected_knob={"expected": expected_knob, "actual": knob},
            expected_violations={"expected": expected_violations, "actual": joined(violations)},
            invariant={"actual": invariant})


# ── The evidence age ─────────────────────────────────────────────────────────────────────────
AGE_ROWS = [
    pytest.param("a derivation whose benched set is as of T0 − 600 s", "T0", "600", id="age is seconds since the walked derivation's benched `as_of` ⚖"),
    pytest.param("empty store", "T0", "absent", id="no derivation, no series"),
    pytest.param("a derivation as of T0, refreshes failing", "T0 + 43200 s", "43200", id="a kept derivation ages while refreshes fail"),
    pytest.param("a derivation with no `as_of`, fetched at T0 − 600 s", "T0", "600",
                 id="a benched set with no `as_of` ages from the OpenRouter snapshot's fetch ⚖"),
]


@pytest.mark.parametrize(("store_state", "read_at", "expected_age"), AGE_ROWS, ids=[p.id for p in AGE_ROWS])
async def test_evidence_age(gw, app, mcp, clock, store_state, read_at, expected_age):
    world(note=f"{WORLD}; a hand-written openrouter view, the real OpenRouter leg for the failing refresh")
    td = app.state.tier_derivation
    with given(f"store_state = {store_state}"):
        if store_state != "empty store":
            if "no `as_of`" in store_state:
                view = hand_view(at=T0 - 600, as_of=None)
            elif "T0 − 600 s" in store_state:
                view = hand_view(as_of=iso(T0 - 600))
            else:
                view = hand_view(as_of=iso(T0))
            td.or_view = lambda: view
            td.list_prices = lambda: HAND_LIST_PRICES
            assert td.run()
            attach_json("the derivation's stamps", {k: v for k, v in (td.view()).items() if k != "rails"})
        clock.advance(at_offset(read_at))
        if "refreshes failing" in store_state:
            mcp.mcp = "503"
            with quiet():
                outcome = await app.state.orcatalog.refresh()
            assert outcome != "ok", "the refresh fails"
            attach_json("the failing refresh", {"outcome": outcome, "derived_at": td.view()["derived_at"]})
    with when(f"GET /metrics at {read_at}"):
        text = (await gw.get("/metrics")).text
    m = re.search(r"^gateway_tier_evidence_age_seconds (\S+)$", text, re.M)
    verdict(f"age = {expected_age}", expected_age={"expected": expected_age, "actual": num(float(m.group(1))) if m else "absent"},
            declared={"expected": True, "actual": "# TYPE gateway_tier_evidence_age_seconds gauge" in text}, store_state={"actual": store_state},
            read_at={"actual": read_at})


# ── The derivation as series ─────────────────────────────────────────────────────────────────
SERIES_ROWS = [
    pytest.param("catalogs and benched rows at T0, no derivation", "ok",
                 'gateway_tier_cell{rail="openrouter",tier="light",model="z-ai/glm-5.3-flash",position="1"}', "1",
                 id="a derived list renders one series per model, by position"),
    pytest.param("catalogs and benched rows at T0, no derivation", "ok",
                 'gateway_tier_cell{rail="openrouter",tier="light",model="deepseek/deepseek-v4-flash",position="3"}', "1",
                 id="the list's last model carries the last position"),
    pytest.param("catalogs and benched rows at T0, no derivation", "GLM intelligence null",
                 'gateway_tier_cell{rail="openrouter",model="z-ai/glm-5.3-flash"}', "absent", id="a model in no list has no series ⚖"),
    pytest.param("empty store", "openrouter leg fetch-failed", 'gateway_tier_cell{rail="openrouter"}', "absent",
                 id="a rail with no derivation has no series ⚖"),
]


def _sample_lines(text: str, selector: str) -> list[str]:
    """The sample lines carrying every label of `selector` (a subset of the family's labels reads every such line)."""
    family, _, rest = selector.partition("{")
    want = [kv for kv in rest.rstrip("}").split(",") if kv]
    return [ln for ln in text.splitlines() if ln.startswith(family + "{") and all(kv in ln for kv in want)]


@pytest.mark.parametrize(("store_before", "refresh", "series", "expected_value"), SERIES_ROWS, ids=[p.id for p in SERIES_ROWS])
async def test_the_derivation_as_series(gw, app, mcp, clock, store_before, refresh, series, expected_value):
    world(note=f"{WORLD}; a hand-written openrouter view, the real OpenRouter leg for the failed refresh")
    td = app.state.tier_derivation
    with given(f"store_before = {store_before}"):
        assert td.derived_at is None
        td.or_view = lambda: hand_view()
        td.list_prices = lambda: HAND_LIST_PRICES
        clock.advance(21600)
        if refresh == "GLM intelligence null":
            td.or_view = lambda: hand_view(at=clock(), glm_intelligence="null")
    with when(f"the OpenRouter leg's refresh at T0 + 21600 s ({refresh})"):
        if refresh == "openrouter leg fetch-failed":
            mcp.mcp = "503"
            with quiet():
                await app.state.orcatalog.refresh()
        else:
            app.state.orcatalog.on_refresh()
        text = (await gw.get("/metrics")).text
    lines = _sample_lines(text, series)
    attach_json(f"sample: {series}", lines)
    values = {ln.rsplit(" ", 1)[1] for ln in lines}
    verdict(f"{series} = {expected_value}", expected_value={"expected": expected_value, "actual": ", ".join(sorted(values)) or "absent"},
            declared={"expected": True, "actual": "# TYPE gateway_tier_cell gauge" in text}, store_before={"actual": store_before},
            refresh={"actual": refresh})


# ── The codex candidates ─────────────────────────────────────────────────────────────────────
# the codex rows' world: the five `openai/` rows as (intelligence, out $/M, in $/M) — specs/worlds/README.md
CODEX_MODELS = {"m-a": (60, 40.0, 8.0), "m-b": (54, 10.0, 2.0), "m-c": (47, 5.0, 1.0), "m-o": (None, 12.0, 2.4),
                "fixture-model": (80, 1.0, 0.2)}
CODEX_LIST_PRICES = {**HAND_LIST_PRICES, "openai": {mid: {"in": i, "out": o} for mid, (_, o, i) in CODEX_MODELS.items()}}
CODEX_WORLD = {"policy": "policy-codex", "upstream": "wire-codex · codex-canary"}


def codex_hand_view(at: float, m_o: float | None = None) -> dict:
    v = hand_view(at=at)
    for mid, (score, _, _) in CODEX_MODELS.items():
        v["benchmarks"][f"openai/{mid}"] = {"intelligence": m_o if mid == "m-o" else score, "coding": None, "agentic": None,
                                            "coding_agent": None, "coding_agent_name": None}
    return v


@pytest.fixture
async def codex_app(settings, codex_policy, secrets, codex_transport, clock, codex_store, exchange, store, tmp_path):  # noqa: F811
    canary = tmp_path / "codex-canary.json"
    shutil.copy(DECLARATION, canary)
    client = httpx.AsyncClient(transport=codex_transport)
    s = dataclasses.replace(settings, upstreams={**settings.upstreams, "codex": CODEX_BASE}, codex_canary_path=str(canary),
                            wire_path=str(WIRE))
    yield create_app(s, policy=codex_policy, source=secrets, store=store, client=client, clock=clock,
                     codex_backend=CodexBackend(codex_store, exchange))
    await client.aclose()


async def _codex_tiers(app) -> dict:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c:
        v = await tiers_view(c)
    attach_json("GET /catalog/tiers", v)
    return v


def _view_rows(cell: str) -> list[tuple[str, str, str]]:
    return [] if cell == "none" else [tuple(part.split(" · ")) for part in cell.split(", ")]


def _codex_ids(cell: str) -> list[str]:
    return [] if cell == "none" else [f"codex/{i}" for i in cell.split(", ")]


def _codex_lists(rail: dict) -> str:
    def ids(t: str) -> str:
        return ", ".join(i.removeprefix("codex/") for i in rail["tiers"][t]["list"]) or "none"
    return " · ".join(f"{t} {ids(t)}" for t in TIERS)


def _arrange_states(app, store, rows: list[tuple[str, str, str]], now: float) -> None:
    """`eligible` = one clean judged ride, `excluded` = a struck canary inside its cooldown, `candidate` = no ride."""
    for cid, _, state in rows:
        if state == "eligible":
            _history(store, cid, ["clean"])
        elif state == "excluded":
            app.state.codex_catalog.judge(f"codex/{cid}", "codex", False, "harness-gave-up", now)


ALL_ELIGIBLE = "m-a · list · eligible, m-b · list · eligible, m-c · list · eligible"
ALL_LISTS = "heavy m-b, m-a · standard m-c, m-b, m-a · light m-c, m-b, m-a"
A_C_LISTS = "heavy m-a · standard m-c, m-a · light m-c, m-a"
CODEX_ROWS = [
    pytest.param("codex/fixture-model", ALL_ELIGIBLE, "none", "none", ALL_LISTS, "none", "none",
                 id="the listed, eligible ids are the candidates, not the policy's ⚖"),
    pytest.param("codex/fixture-model", "m-a · list · eligible, m-b · list · candidate, m-c · list · eligible", "none", "none",
                 A_C_LISTS, "none", "none", id="a listed id that has not had its clean turn is no candidate"),
    pytest.param("codex/fixture-model", "m-a · list · eligible, m-b · list · excluded, m-c · list · eligible", "none", "none",
                 A_C_LISTS, "none", "none", id="an excluded id is no candidate"),
    pytest.param("codex/fixture-model", "m-a · list · eligible, m-b · hide · eligible, m-c · list · eligible", ALL_LISTS, "none",
                 A_C_LISTS, "none", "none", id="an id the vendor hides leaves the lists, though it once rode clean ⚖"),
    pytest.param("codex/fixture-model", "m-a · list · eligible, m-c · list · eligible", ALL_LISTS, "none",
                 A_C_LISTS, "none", "none", id="an id the account no longer lists leaves the lists"),
    pytest.param("codex/fixture-model", ALL_ELIGIBLE + ", m-o · list · eligible", "none", "none", ALL_LISTS, "none", "m-o",
                 id="an eligible id without a score is named and in no list ⚖"),
    pytest.param("codex/fixture-model", ALL_ELIGIBLE + ", m-o · list · eligible", "none", "52",
                 "heavy m-b, m-a · standard m-c, m-b, m-o · light m-c, m-b, m-o", "none", "none",
                 id="an older id with a score competes, and the cap drops the dearest ⚖"),
    pytest.param("codex/fixture-model", "m-a · list · candidate, m-b · list · candidate", ALL_LISTS, "none",
                 ALL_LISTS, "heavy, standard, light", "none",
                 id="no eligible id: every tier is undecided and keeps its last derived list ⚖"),
    pytest.param("codex/fixture-model", "none", "none", "none", "no codex rail", "—", "—",
                 id="no codex snapshot: the rail is held, the policy's list stands in for nothing ⚖"),
]


@pytest.mark.parametrize(("policy_ids", "view", "derivation_before", "m_o_score", "expected_lists", "expected_undecided",
                          "expected_unscored"), CODEX_ROWS, ids=[p.id for p in CODEX_ROWS])
async def test_the_codex_candidates(codex_app, codex_policy, codex_upstream, store, clock, policy_ids, view, derivation_before,  # noqa: F811
                                    m_o_score, expected_lists, expected_undecided, expected_unscored):
    world(**CODEX_WORLD, note="a hand-written openrouter view with the five openai/ rows")
    app, td, rows = codex_app, codex_app.state.tier_derivation, _view_rows(view)
    with given(f"policy_ids = {policy_ids} · view = {view} · derivation_before = {derivation_before} · m_o_score = {m_o_score}"):
        for tier in TIERS:
            codex_policy.rails["codex"].models[tier] = (policy_ids,)
        td.list_prices = lambda: CODEX_LIST_PRICES
        if derivation_before != "none":
            real = td.codex_ids
            td.codex_ids = lambda: ["m-a", "m-b", "m-c"]
            td.or_view = lambda: codex_hand_view(T0)
            assert td.run()
            assert _codex_lists(td.view()["rails"]["codex"]) == derivation_before, "the arranged derivation"
            td.codex_ids = real
        _arrange_states(app, store, rows, T0)
        if rows:
            _record(store, T0, [(cid, visibility) for cid, visibility, _ in rows])
            app.state.codex_catalog.snapshot()
        clock.advance(21600)
        td.or_view = lambda: codex_hand_view(clock(), None if m_o_score == "none" else float(m_o_score))
    with when("the OpenRouter leg's good refresh at T0 + 21600 s fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await _codex_tiers(app)
    r = v["rails"].get("codex")
    lists = undecided = unscored = None
    if r is None:
        lists, undecided, unscored = "no codex rail", "—", "—"
    else:
        lists = _codex_lists(r)
        undecided = ", ".join(t for t in TIERS if t in r["undecided"]) or "none"
        unscored = ", ".join(i.removeprefix("codex/") for i in r["unscored"]) or "none"
    verdict(f"lists = {expected_lists} · undecided = {expected_undecided} · unscored = {expected_unscored}",
            expected_lists={"expected": expected_lists, "actual": lists},
            expected_undecided={"expected": expected_undecided, "actual": undecided},
            expected_unscored={"expected": expected_unscored, "actual": unscored},
            derived_at={"expected": at_iso("T0 + 21600 s"), "actual": v["derived_at"]},
            vendor_requests={"expected": 0, "actual": len(codex_upstream.models_requests) + len(codex_upstream.calls)},
            policy_ids={"actual": policy_ids}, view={"actual": view}, derivation_before={"actual": derivation_before},
            m_o_score={"actual": m_o_score})


CODEX_RECORD_ROWS = [
    pytest.param("m-a, m-c, all `list`, fetched T0", "m-a, m-b, m-c, all `list`, fetched T0 + 21000 s", ALL_LISTS,
                 id="a newer record is read by the derivation itself, with nobody opening the view ⚖"),
]


@pytest.mark.parametrize(("snapshot", "record", "expected_lists"), CODEX_RECORD_ROWS, ids=[p.id for p in CODEX_RECORD_ROWS])
async def test_the_derivation_reads_the_codex_record(codex_app, codex_upstream, store, clock, snapshot, record, expected_lists):  # noqa: F811
    world(**CODEX_WORLD, note="a hand-written openrouter view with the five openai/ rows")
    app, td = codex_app, codex_app.state.tier_derivation
    with given(f"snapshot = {snapshot} · record = {record}"):
        td.list_prices = lambda: CODEX_LIST_PRICES
        for cid in ("m-a", "m-b", "m-c"):
            _history(store, cid, ["clean"])
        _record(store, T0, [("m-a", "list"), ("m-c", "list")])
        app.state.codex_catalog.snapshot()
        _record(store, T0 + 21000, [("m-a", "list"), ("m-b", "list"), ("m-c", "list")])
        clock.advance(21600)
        td.or_view = lambda: codex_hand_view(clock())
    with when("the OpenRouter leg's good refresh at T0 + 21600 s fires its hook"):
        app.state.orcatalog.on_refresh()
    v = await _codex_tiers(app)
    verdict(f"lists = {expected_lists}", expected_lists={"expected": expected_lists, "actual": _codex_lists(v["rails"]["codex"])},
            vendor_requests={"expected": 0, "actual": len(codex_upstream.models_requests) + len(codex_upstream.calls)},
            snapshot={"actual": snapshot}, record={"actual": record})
