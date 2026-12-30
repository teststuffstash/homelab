"""GW-MODEL-TIERS — the tier lists are derived from benchmark evidence: cost per clean ride, the Go
price, the bands, the id join, the manual benchmark rows, the tiers block (specs/endpoints/catalog.md
§The tier evidence). The rulings over a runtime derivation and the evidence age are test_tiers_runtime.py's.

Worlds: hand-written cells, rails and AA id lists named in each row for the arithmetic (no gateway, no
upstream); `policy-default · openrouter-endpoints` with the Go catalog (catalog-ok + docs-ok, plan go:
fee $10/month; deepseek-v4.1-flash $80/month at list 0.15 in / 0.60 out) for the Go price; the committed
argocd/resources/agent-gateway/benchmarks-manual.json for its one shape row (skipped when absent). No row
reads a committed tier snapshot. The tables are the spec's, verbatim (the header is the parameter list).
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

from agent_gateway.catalog import parse_list_prices
from agent_gateway.config import CostPolicy, Policy, PolicyError, TiersPolicy
from agent_gateway.tiers import (
    AA_SOURCE,
    ManualError,
    build_snapshot,
    clean_rate,
    cost_per_clean_ride,
    derive,
    join_aa_id,
    parse_manual,
    row_cost,
    undecided,
    unscored,
)
from agent_gateway.tierview import TierDerivation

from ._catalog_rows import joined, listed, num, verdict
from .conftest import (
    GO_CATALOG_FIXTURES,
    ISLAND,
    POLICY_FIXTURE,
    attach_json,
    bearer,
    given,
    open_session,
    quiet,
    rule,
    when,
    world,
)

pytestmark = rule("GW-MODEL-TIERS")

DEPLOY = ISLAND.parent / "argocd" / "resources" / "agent-gateway"
MANUAL_BENCHMARKS = DEPLOY / "benchmarks-manual.json"
GO_WORLD = "openrouter-endpoints + the Go catalog"
MESSAGES = "/anthropic/v1/messages"

COST = CostPolicy(0.01, 0.0, 5)  # the worlds' tiers.cost: 10k output tokens a ride, no strike overhead, 5 judged rides
RULES = TiersPolicy("intelligence", {"heavy": 0.9, "standard": 0.75, "light": 0.5}, 3, COST)
BLOCK = {"score": "intelligence", "bands": {"heavy": 0.9, "standard": 0.75, "light": 0.5}, "cap": 3,
         "cost": {"ride_tokens_out_m": 0.01, "strike_overhead_usd": 0, "min_rides": 5}}


def _row(score=None, out=None, inp=None, coding=None, aa=True) -> dict:
    return {"aa_id": "aa/row" if aa else None, "intelligence": score, "coding": coding, "agentic": None,
            "out_price": out, "in_price": inp, "monthly_limit_usd": None}


# rail fx: top 50 → heavy ≥ 45 {top, near}; standard ≥ 37.5 {+mid}; light ≥ 25 {+low}; far 20 out; none unbenched.
FX = {
    "fx/top": _row(50, 2.0, 0.5, coding=10),
    "fx/near": _row(46, 1.0, 0.2, coding=60),
    "fx/mid": _row(40, 0.5, 0.1, coding=55),
    "fx/low": _row(26, 0.1, 0.05, coding=50),
    "fx/far": _row(20, 0.05, 0.01, coding=5),
    "fx/none": _row(None, 0.0, 0.0, aa=False),
}
FXT = {"fxt/a": _row(40, 0.5, 0.2), "fxt/b": _row(44, 0.5, 0.1), "fxt/c": _row(44, 0.5, 0.2)}
SUB = {"claude/fx-a": _row(40, 5, 1), "claude/fx-b": _row(55, 40, 8), "claude/fx-c": _row(60, 20, 4)}
RAILS = {
    "fx": ("fx", FX),
    "fxt": ("fxt", FXT),
    "anthropic": ("anthropic", SUB),
    "fx + fx/mid rides 2 / 6": ("fx", {**FX, "fx/mid": {**FX["fx/mid"], "rides": {"clean": 2, "judged": 6, "prior": 1.0}}}),
    "fx + fx/nopx (49, no price)": ("fx", {**FX, "fx/nopx": _row(49, None, None)}),
    "fx + fx/noscore (no intelligence, coding 70)": ("fx", {**FX, "fx/noscore": _row(None, 0.01, 0.01, coding=70)}),
    "fx-empty": ("fx-empty", {"fx/none": FX["fx/none"]}),
    "fx-unpriced": ("fx-unpriced", {"fx/a": _row(50, None, None)}),
}


def _bench(**rails) -> dict:
    return {"snapshot_at": "2027-01-15T08:00:00Z", "sources": {}, "rails": rails}


# ── Cost per clean ride ──────────────────────────────────────────────────────────────────────
COST_ROWS = [
    pytest.param("0.42", "0 / 0", "1", "0.01 · 0 · 5", "1", "prior", "0.0042", id="a clean cell costs its price for one ride's tokens ⚖"),
    pytest.param("0.42", "2 / 4", "0.9", "0.01 · 0 · 5", "0.9", "prior", "0.004667", id="under min_rides the prior stands ⚖"),
    pytest.param("0.42", "3 / 6", "1", "0.01 · 0 · 5", "0.5", "measured", "0.0084", id="a measured clean rate of one half doubles the cost ⚖"),
    pytest.param("0.42", "3 / 6", "1", "0.01 · 0.1 · 5", "0.5", "measured", "0.1084", id="the strike overhead is paid once per failed ride ⚖"),
    pytest.param("0.42", "0 / 5", "1", "0.01 · 0 · 5", "0", "measured", "inf", id="a cell with no clean ride yet is unaffordable ⚖"),
]


@pytest.mark.parametrize(("out_price", "rides", "prior", "terms", "expected_rate", "expected_basis", "expected_cost"), COST_ROWS,
                         ids=[p.id for p in COST_ROWS])
def test_cost_per_clean_ride(out_price, rides, prior, terms, expected_rate, expected_basis, expected_cost):
    world(note="a hand-written cell")
    clean, judged = (int(x) for x in rides.split(" / "))
    t, o, mr = terms.split(" · ")
    pol = CostPolicy(float(t), float(o), int(mr))
    with given(f"a cell: out_price = {out_price} $/M · rides = {rides} (clean / judged) · prior = {prior}; tiers.cost terms = {terms}"):
        attach_json("cell", {"out_price": float(out_price), "rides": {"clean": clean, "judged": judged, "prior": float(prior)}, "cost": dataclasses.asdict(pol)})
    with when("clean_rate(clean, judged, prior, min_rides), then cost_per_clean_ride(out_price, rate, cost)"):
        r, basis = clean_rate(clean, judged, float(prior), pol.min_rides)
        c = cost_per_clean_ride(float(out_price), r, pol)
    verdict(f"rate = {expected_rate} · basis = {expected_basis} · cost = {expected_cost}",
            expected_rate={"expected": expected_rate, "actual": num(round(r, 6))},
            expected_basis={"expected": expected_basis, "actual": basis.split(" ")[0]},
            expected_cost={"expected": expected_cost, "actual": num(round(c, 6)) if math.isfinite(c) else "inf"},
            out_price={"actual": out_price}, rides={"actual": rides}, prior={"actual": prior}, terms={"actual": terms})


# ── The Go price ─────────────────────────────────────────────────────────────────────────────
NOTHING = "nothing"
RIDE = "one ride at T0 + 2 h: in 1000M, out 100M"
NO_FEES = "the docs snapshot without plan_fees"
PRICE_ROWS = [
    pytest.param(NOTHING, "deepseek-v4.1-flash", "0.125", "promise", "0.075", "0.01875", id="the plan's promise prices an idle rail ⚖"),
    pytest.param(NOTHING, "claude-haiku-5-5", "0.666667", "promise", "0.333333", "0.066667", id="each model's own allowance is its promise ⚖"),
    pytest.param(RIDE, "deepseek-v4.1-flash", "0.047619", "measured", "0.028571", "0.007143", id="a rail drawing past the allowance is priced on the meter ⚖"),
    pytest.param(NOTHING, "longcat-2.5-preview-free", "0", "unlimited", "0", "0", id="an unlimited model prices at 0 ⚖"),
    pytest.param(NO_FEES, "deepseek-v4.1-flash", "none", "none", "none", "none", id="no fee read: no price ⚖"),
]


async def _go_ride(gw, upstreams, usage: dict, tier: str = "light", task: str = "homelab-2743-draw") -> dict:
    with quiet():
        doc = await open_session(gw, role="worker", rail="opencode", tier=tier, task=task)
        up = upstreams["opencode"]
        up.usage = usage
        r = await gw.post(MESSAGES, headers=bearer(doc), json={"max_tokens": 8, "messages": [{"role": "user", "content": "hi"}]})
        up.usage = None
    attach_json(f"arranged Go ride: {doc['model']} usage {usage} → {r.status_code}", {"session": doc["session"]["id"], "usage": usage, "status": r.status_code})
    return doc


def _pricing(app) -> dict:
    return app.state.capacity.go_pricing("opencode", app.state.sessions.clock())


def _r6(v) -> str:
    return "none" if v is None else num(round(v, 6))


@pytest.mark.parametrize(("ledger", "model", "expected_discount", "expected_basis", "expected_out", "expected_in"), PRICE_ROWS, ids=[p.id for p in PRICE_ROWS])
async def test_go_price(gw, app, upstreams, clock, ledger, model, expected_discount, expected_basis, expected_out, expected_in):
    world(upstream="upstream-ok" if ledger == RIDE else None, note=f"{GO_WORLD}; ledger {ledger}")
    with given(f"ledger = {ledger}"):
        if ledger == RIDE:
            clock.advance(7200)
            await _go_ride(gw, upstreams, {"input_tokens": 1_000_000_000, "output_tokens": 100_000_000})
        elif ledger == NO_FEES:
            del app.state.catalog.snapshots["docs"].body["plan_fees"]
    with when(f"capacity.go_pricing(opencode) → models.{model}"):
        p = _pricing(app)
        attach_json("pricing", p)
        row = p["models"][model]
    verdict(f"discount = {expected_discount} · basis = {expected_basis} · out = {expected_out} · in = {expected_in}",
            expected_discount={"expected": expected_discount, "actual": _r6(row["discount"])},
            expected_basis={"expected": expected_basis, "actual": row["basis"] or "none"},
            expected_out={"expected": expected_out, "actual": _r6(row["out"])},
            expected_in={"expected": expected_in, "actual": _r6(row["in"])},
            draw_30d_usd={"actual": p["draw_30d_usd"]}, ledger={"actual": ledger}, model={"actual": model})


VIEW_ROWS = [pytest.param(NOTHING, "10", "0", "out 0.075, in 0.01875, discount 0.125, basis promise, rides 0 / 0", id="the price shows on GET /catalog/opencode ⚖")]


@pytest.mark.parametrize(("ledger", "expected_fee", "expected_draw_30d", "expected_deepseek_v4_1_flash"), VIEW_ROWS, ids=[p.id for p in VIEW_ROWS])
async def test_go_price_view(gw, ledger, expected_fee, expected_draw_30d, expected_deepseek_v4_1_flash):
    world(note=f"{GO_WORLD}; ledger {ledger}")
    with given(f"ledger = {ledger}"):
        pass
    with when("GET /catalog/opencode → pricing"):
        p = (await gw.get("/catalog/opencode")).json()["pricing"]
    m = p["models"]["deepseek-v4.1-flash"]
    cell = f"out {num(m['out'])}, in {num(m['in'])}, discount {num(m['discount'])}, basis {m['basis']}, rides {m['rides']['clean']} / {m['rides']['judged']}"
    verdict(f"fee = {expected_fee} · draw_30d = {expected_draw_30d} · deepseek_v4_1_flash = {expected_deepseek_v4_1_flash}",
            expected_fee={"expected": expected_fee, "actual": num(p["fee_usd_month"])},
            expected_draw_30d={"expected": expected_draw_30d, "actual": num(p["draw_30d_usd"])},
            expected_deepseek_v4_1_flash={"expected": expected_deepseek_v4_1_flash, "actual": cell},
            ledger={"actual": ledger})


# ── The bands, on a hand-written rail ────────────────────────────────────────────────────────
BAND_ROWS = [
    pytest.param("fx", "intelligence", "heavy", "fx/near, fx/top", id="heavy = within 0.90 of the rail's top, cheapest first ⚖"),
    pytest.param("fx", "intelligence", "standard", "fx/mid, fx/near, fx/top", id="standard = within 0.75 ⚖"),
    pytest.param("fx", "intelligence", "light", "fx/low, fx/mid, fx/near", id="light = within 0.50, the cap drops the 4th by price ⚖"),
    pytest.param("fxt", "intelligence", "heavy", "fxt/b, fxt/c, fxt/a", id="a price tie breaks by input price, then score, then id ⚖"),
    pytest.param("fx", "coding", "heavy", "fx/mid, fx/near", id="the axis is the policy's: the same rail under `score: coding`"),
    pytest.param("anthropic", "intelligence", "light · standard · heavy",
                 "claude/fx-a, claude/fx-c, claude/fx-b · claude/fx-c, claude/fx-b · claude/fx-c, claude/fx-b",
                 id="the subscription rail is priced at list: cheapest per clean ride first ⚖"),
    pytest.param("fx + fx/mid rides 2 / 6", "intelligence", "standard", "fx/near, fx/mid, fx/top", id="a measured clean rate reorders a list ⚖"),
]


@pytest.mark.parametrize(("rail", "score", "tier", "expected_list"), BAND_ROWS, ids=[p.id for p in BAND_ROWS])
def test_bands(rail, score, tier, expected_list):
    world(note=f"a hand-written snapshot: rail {rail}")
    name, rows = RAILS[rail]
    rules = TiersPolicy(score, RULES.bands, RULES.cap, COST)
    with given(f"rail = {rail} ({len(rows)} candidates) · score = {score}; bands {rules.bands}, cap {rules.cap}, tiers.cost 0.01 · 0 · 5"):
        attach_json(f"rail {name}", rows)
        if "rides" in rail:
            attach_json("cost per clean ride", {pid: row_cost(r, COST) for pid, r in rows.items() if r["aa_id"]})
    with when(f"derive(snapshot, tiers) → {name}.{tier}"):
        lists = derive(_bench(**{name: rows}), rules)
    got = " · ".join(joined(lists[name][t]) for t in tier.split(" · "))
    verdict(f"list = {expected_list}", expected_list={"expected": expected_list, "actual": got},
            rail={"actual": rail}, score={"actual": score}, tier={"actual": tier})


# ── The coding-agent axis ────────────────────────────────────────────────────────────────────
def _agent_rows(world_name: str) -> dict:
    """The T6 rail through `build_snapshot`: each candidate's `coding_agent` · name · out / in price, joined to the feed."""
    cand = {  # rail: [(policy id, coding_agent, coding_agent_name, out, in, dialect)]
        "anthropic-ca": [("fx-a", 53, "Claude Code", 5, 1), ("fx-b", 58, "Claude Code", 40, 8), ("fx-c", 60, "Codex", 20, 4)],
        "codex-ca": [("fx-d", 55, "Codex", 10, 2), ("fx-e", 52, "Claude Code", 5, 1)],
    }
    rail = world_name.split(" + ")[0]
    cap: list = []
    if rail in ("anthropic-ca", "codex-ca"):
        vendor, prefix = ("anthropic", "claude-") if rail == "anthropic-ca" else ("openai", "")
        rows = list(cand[rail]) + ([("fx-i", 62, "claude code", 10, 2)] if world_name == "anthropic-ca + fx-i" else [])
        prices: dict = {vendor: {}}
        ids = []
        for alias, ca, name, out, inp in rows:
            suffix = "-1" if rail == "anthropic-ca" else ""
            model = f"{prefix}{alias}{suffix}"
            cap.append([f"{vendor}/{model}", AA_SOURCE, 60, None, None, None, ca, name])
            prices[vendor][model] = {"in": inp, "out": out}
            ids.append(f"codex/{alias}" if rail == "codex-ca" else f"claude/{alias}")
        snap = build_snapshot(capability=cap, go_catalog={"models": {}, "sources": {"config": {"fetched_at": None}}},
                              openrouter_catalog={}, anthropic_aliases=ids if rail == "anthropic-ca" else [],
                              codex_candidates=ids if rail == "codex-ca" else [], snapshot_at="2027-01-15T08:00:00Z", list_prices=prices)
        return {"rails": {rail.split("-")[0]: snap["rails"][rail.split("-")[0]]}}
    if rail == "opencode-ca":
        go = {"models": {"fx-f": {"listed": True, "monthly_limit_usd": 10, "dialect": "openai"},
                         "fx-g": {"listed": True, "monthly_limit_usd": 10, "dialect": "anthropic"},
                         "fx-h": {"listed": True, "monthly_limit_usd": 10, "dialect": "openai"}},
              "pricing": {"models": {"fx-f": {"out": 1, "in": 0.2}, "fx-g": {"out": 2, "in": 0.4}, "fx-h": {"out": 0.5, "in": 0.1}}},
              "sources": {"config": {"fetched_at": "2027-01-15T08:00:00Z"}}}
        cap = [["go/fx-f", AA_SOURCE, 60, None, None, None, 40, "OpenCode"], ["go/fx-g", AA_SOURCE, 60, None, None, None, 45, "Claude Code"],
               ["go/fx-h", AA_SOURCE, 60, None, None, None, 44, "Claude Code"]]
        snap = build_snapshot(capability=cap, go_catalog=go, openrouter_catalog={}, anthropic_aliases=[], snapshot_at="2027-01-15T08:00:00Z")
        return {"rails": {"opencode": snap["rails"]["opencode"]}}
    cap = [["or/fx-j", AA_SOURCE, 60, None, None, None, 40, "OpenCode"], ["or/fx-k", AA_SOURCE, 60, None, None, None, 50, "Claude Code"]]
    ep = {"slug": "p", "service_tier": None, "uptime_1d": 100}
    orv = {"models": {"or/fx-j": {"selected": "p", "endpoints": [{**ep, "out_price": 1, "in_price": 0.2}]},
                      "or/fx-k": {"selected": "p", "endpoints": [{**ep, "out_price": 0.5, "in_price": 0.1}]}}}
    snap = build_snapshot(capability=cap, go_catalog={"models": {}, "sources": {"config": {"fetched_at": None}}}, openrouter_catalog=orv,
                          anthropic_aliases=[], snapshot_at="2027-01-15T08:00:00Z")
    return {"rails": {"openrouter": snap["rails"]["openrouter"]}}


AGENT_ROWS = [
    pytest.param("anthropic-ca", "coding_agent", "standard", "claude/fx-a, claude/fx-b", "claude/fx-c",
                 id="a candidate measured in its rail's harness is scored, one measured in another is unscored ⚖"),
    pytest.param("anthropic-ca", "coding_agent", "heavy", "claude/fx-a, claude/fx-b", "claude/fx-c",
                 id="the band is of the top scored candidate, not of an unscored one ⚖"),
    pytest.param("anthropic-ca + fx-i", "coding_agent", "heavy", "claude/fx-a, claude/fx-b", "claude/fx-c, claude/fx-i",
                 id="a name spelled otherwise than the harness's is unscored ⚖"),
    pytest.param("codex-ca", "coding_agent", "heavy", "codex/fx-d", "codex/fx-e", id="the codex rail's harness is Codex"),
    pytest.param("opencode-ca", "coding_agent", "standard", "opencode-go/fx-f, opencode-go/fx-g", "opencode-go/fx-h",
                 id="a Go cell runs its model's dialect's harness ⚖"),
    pytest.param("openrouter-ca", "coding_agent", "heavy", "or/fx-j", "or/fx-k", id="an openrouter cell is scored in OpenCode ⚖"),
]


@pytest.mark.parametrize(("rail", "score", "tier", "expected_list", "expected_unscored"), AGENT_ROWS, ids=[p.id for p in AGENT_ROWS])
def test_coding_agent_axis(rail, score, tier, expected_list, expected_unscored):
    world(note=f"a hand-written snapshot: rail {rail}")
    with given(f"rail = {rail} · score = {score}; bands 0.9 / 0.75 / 0.5, cap 3, tiers.cost 0.01 · 0 · 5"):
        snap = _agent_rows(rail)
        attach_json("snapshot", snap)
    rules = TiersPolicy(score, RULES.bands, RULES.cap, COST)
    with when(f"derive(snapshot, tiers) and unscored(snapshot, tiers) → {tier}"):
        name = next(iter(snap["rails"]))
        got = derive(snap, rules)[name][tier]
        unsc = unscored(snap, rules).get(name, [])
    verdict(f"list = {expected_list} · unscored = {expected_unscored}",
            expected_list={"expected": expected_list, "actual": joined(got)},
            expected_unscored={"expected": expected_unscored, "actual": joined(unsc)},
            rail={"actual": rail}, score={"actual": score}, tier={"actual": tier})


# ── The list price ───────────────────────────────────────────────────────────────────────────
# the world's list prices = what the Go leg keeps from `catalog-ok` (tests/fixtures/go-catalog/models-dev.json)
WORLD_LIST_PRICES = parse_list_prices(json.loads((GO_CATALOG_FIXTURES / "models-dev.json").read_text(encoding="utf-8")))
AA_ROWS = ("anthropic/claude-opus-5.6", "anthropic/claude-fable-5.2", "anthropic/claude-haiku-5.5", "openai/gpt-6.3-astra")
LIST_ROWS = [
    pytest.param("anthropic", "claude/opus", "anthropic/claude-opus-5.6", "the world's", "20", "4", "list",
                 id="a subscription candidate is priced at its list price ⚖"),
    pytest.param("anthropic", "claude/fable", "anthropic/claude-fable-5.2", "the world's", "40", "8", "list",
                 id="a dotted version joins the dashed registry id ⚖"),
    pytest.param("codex", "codex/gpt-6.3-astra", "openai/gpt-6.3-astra", "the world's", "40", "8", "list",
                 id="a codex candidate is priced at the openai provider's list price"),
    pytest.param("anthropic", "claude/haiku", "anthropic/claude-haiku-5.5", "the world's", "none", "none", "none",
                 id="an id the registry does not list is unpriced ⚖"),
    pytest.param("anthropic", "claude/opus", "anthropic/claude-opus-5.6", "none", "none", "none", "none",
                 id="no config snapshot: every subscription candidate is unpriced"),
]


@pytest.mark.parametrize(("rail", "policy_id", "aa_id", "list_prices", "expected_price", "expected_in", "expected_basis"), LIST_ROWS,
                         ids=[p.id for p in LIST_ROWS])
def test_list_price(rail, policy_id, aa_id, list_prices, expected_price, expected_in, expected_basis):
    world(note="hand-written AA rows; the Go catalog's list prices as `catalog-ok` keeps them")
    prices = WORLD_LIST_PRICES if list_prices == "the world's" else None
    capability = [[i, "artificial-analysis", 50, None, None, 1_800_000_000.0] for i in AA_ROWS]
    with given(f"rail = {rail} · policy_id = {policy_id} · list_prices = {list_prices}"):
        attach_json("list_prices", prices)
    with when("build_snapshot(capability, …, list_prices) → the candidate's row, and derive over it"):
        snap = build_snapshot(capability=capability, go_catalog={"models": {}, "sources": {"config": {"fetched_at": None}}}, openrouter_catalog={},
                              anthropic_aliases=[policy_id] if rail == "anthropic" else [], codex_candidates=[policy_id] if rail == "codex" else [],
                              snapshot_at="2027-01-15T08:00:00Z", list_prices=prices)
        row = snap["rails"][rail][policy_id]
        attach_json("snapshot row", row)
        listed_in = {pid for ids in derive(snap, RULES)[rail].values() for pid in ids}
    cell = lambda v: "none" if v is None else num(v)  # noqa: E731
    verdict(f"aa_id = {aa_id} · price = {expected_price} · in = {expected_in} · basis = {expected_basis}",
            expected_aa_id={"expected": aa_id, "actual": row["aa_id"]},
            expected_price={"expected": expected_price, "actual": cell(row["out_price"])},
            expected_in={"expected": expected_in, "actual": cell(row["in_price"])},
            expected_basis={"expected": expected_basis, "actual": row["price_basis"] or "none"},
            rail={"actual": rail}, policy_id={"actual": policy_id}, list_prices={"actual": list_prices})
    assert (policy_id in listed_in) == (expected_basis == "list"), "a candidate with no list price is in no list"


HOLD_ROWS = [
    pytest.param("fx", "fx/near", "heavy, light, standard", "fx/near, fx/top", id="a model sits in several tiers"),
    pytest.param("fx", "fx/none", "none", "fx/near, fx/top", id="an unbenched candidate never tiers, however cheap ⚖"),
    pytest.param("fx + fx/nopx (49, no price)", "fx/nopx", "none", "fx/near, fx/top", id="an unpriced candidate on a priced rail never tiers ⚖"),
    pytest.param("fx + fx/noscore (no intelligence, coding 70)", "fx/noscore", "none", "fx/near, fx/top",
                 id="a benched candidate with no value on the score axis never tiers, however cheap ⚖"),
]


@pytest.mark.parametrize(("rail", "candidate", "expected_tiers", "expected_heavy"), HOLD_ROWS, ids=[p.id for p in HOLD_ROWS])
def test_which_tiers_hold(rail, candidate, expected_tiers, expected_heavy):
    world(note=f"a hand-written snapshot: rail {rail}")
    name, rows = RAILS[rail]
    with given(f"rail = {rail} · candidate = {candidate}: {rows[candidate]}"):
        attach_json(f"rail {name}", rows)
    with when("derive(snapshot, tiers)"):
        lists = derive(_bench(**{name: rows}), RULES)
    verdict(f"tiers = {expected_tiers} · heavy = {expected_heavy}",
            expected_tiers={"expected": expected_tiers, "actual": joined(sorted(t for t, ids in lists[name].items() if candidate in ids))},
            expected_heavy={"expected": expected_heavy, "actual": joined(lists[name]["heavy"])},
            rail={"actual": rail}, candidate={"actual": candidate})


EMPTY_ROWS = [
    pytest.param("fx-empty", "[] · [] · []", "light, standard, heavy", id="no benched candidate: empty lists, every tier undecided"),
    pytest.param("fx-unpriced", "[] · [] · []", "light, standard, heavy", id="a tier with no priced candidate is undecided ⚖"),
]


@pytest.mark.parametrize(("rail", "expected_derived", "expected_undecided"), EMPTY_ROWS, ids=[p.id for p in EMPTY_ROWS])
def test_empty_and_undecided(rail, expected_derived, expected_undecided):
    world(note=f"hand-written candidate rows: rail {rail}")
    name, rows = RAILS[rail]
    with given(f"rail = {rail}: {rows}"):
        attach_json(f"rail {name}", rows)
    with when("derive, undecided"):
        bench = _bench(**{name: rows})
        lists = derive(bench, RULES)
        und = undecided(bench, RULES)
        attach_json("result", {"derived": lists, "undecided": und})
    verdict(f"derived = {expected_derived} · undecided = {expected_undecided}",
            expected_derived={"expected": expected_derived, "actual": " · ".join(f"[{', '.join(lists[name][t])}]" for t in ("light", "standard", "heavy"))},
            expected_undecided={"expected": expected_undecided, "actual": joined(und.get(name, []))},
            rail={"actual": rail})


# ── The id join ──────────────────────────────────────────────────────────────────────────────
HAIKU = "anthropic/claude-haiku-5.5, anthropic/claude-haiku-4.5"
GLM = "z-ai/glm-5.3, z-ai/glm-5.3-flash"
OPUS = "anthropic/claude-opus-5, anthropic/claude-opus-5.5, anthropic/claude-opus-4.1"
JOIN_ROWS = [
    pytest.param("opencode-go/claude-haiku-5-5", HAIKU, "anthropic/claude-haiku-5.5", id="a Go id joins the dotted AA id ⚖"),
    pytest.param("opencode-go/glm-5.3", GLM, "z-ai/glm-5.3", id="a dotted Go id joins as is"),
    pytest.param("opencode-go/beam-free", f"{HAIKU}, {GLM}", "none", id="a Go id the table lacks is unbenched"),
    pytest.param("opencode-go/hy3", "tencent/hy3-preview", "none", id="a suffix is not a match"),
    pytest.param("opencode-go/gpt-6-luna", "openai/gpt-6-luna, other/gpt-6-luna", "none", id="two vendors' rows for one bare id: unbenched ⚖"),
    pytest.param("claude/opus", OPUS, "anthropic/claude-opus-5.5", id="an alias joins the newest row of its family by version ⚖"),
    pytest.param("claude/haiku", OPUS, "none", id="an alias with no row of its family is unbenched"),
    pytest.param("deepseek/deepseek-v4-flash", "deepseek/deepseek-v4-flash, other/deepseek-v4-flash", "deepseek/deepseek-v4-flash", id="an openrouter id keeps its vendor"),
    pytest.param("inclusionai/ling-3.0-flash:free", "inclusionai/ling-3.0-flash", "inclusionai/ling-3.0-flash", id="a `:free` variant joins its family ⚖"),
]


@pytest.mark.parametrize(("policy_id", "aa_ids", "expected_joins"), JOIN_ROWS, ids=[p.id for p in JOIN_ROWS])
def test_join(policy_id, aa_ids, expected_joins):
    world(note="a hand-written AA id list")
    with given(f"policy_id = {policy_id} · aa_ids = {aa_ids}"):
        attach_json("aa ids", listed(aa_ids))
    with when(f"join_aa_id({policy_id!r}, aa_ids)"):
        got = join_aa_id(policy_id, listed(aa_ids)) or "none"
    verdict(f"joins = {expected_joins}", expected_joins={"expected": expected_joins, "actual": got}, policy_id={"actual": policy_id}, aa_ids={"actual": aa_ids})


# ── The id join — a held version ─────────────────────────────────────────────────────────────
OPUS_56 = "anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55"
FABLE_2 = "anthropic/claude-fable-5.2 = 62, anthropic/claude-fable-5.1 = —"
HELD_ROWS = [
    pytest.param("claude/opus", "intelligence", OPUS_56, "claude-opus-5-6", "anthropic/claude-opus-5.5", "55", "—",
                 id="a held version is passed over: the family is scored as the one before ⚖"),
    pytest.param("claude/opus", "intelligence", OPUS_56, "claude-opus-5-5", "anthropic/claude-opus-5.6", "65", "—",
                 id="a hold on an older version changes nothing"),
    pytest.param("claude/fable", "intelligence", FABLE_2, "claude-fable-5-2", "anthropic/claude-fable-5.2", "62", "—",
                 id="the version before has no score: the family keeps its newest row ⚖"),
    pytest.param("claude/opus", "intelligence", OPUS_56, "claude-opus-5-6, claude-opus-5-5", "anthropic/claude-opus-5.6", "65", "—",
                 id="every version held: the family keeps its newest row ⚖"),
    pytest.param("claude/opus", "intelligence", "anthropic/claude-opus-5.6 = 65, anthropic/claude-opus-5.5 = 55 (no price)", "claude-opus-5-6",
                 "anthropic/claude-opus-5.6", "65", "—", id="the version before has no list price: the family keeps its newest row ⚖"),
    pytest.param("claude/fable", "intelligence, coding_agent", "anthropic/claude-fable-5.2 = 62, 58; anthropic/claude-fable-5.1 = —, 52",
                 "claude-fable-5-2", "anthropic/claude-fable-5.2", "62", "58", id="a value on one of two axes is not enough: one row serves both ⚖"),
]


def _held_world(axes: str, benched: str) -> tuple[list, dict]:
    """The `benched` cell as capability rows (`id = intelligence[, coding_agent]`, `—` = none; rows split by `;` when
    two axes, else by `,`) and the list prices of every row not marked `(no price)`."""
    cells = [c.strip() for c in benched.split(";" if ";" in benched else ",")]
    cap, prices = [], {}
    for cell in cells:
        priced = not cell.endswith("(no price)")
        aa, _, vals = cell.removesuffix("(no price)").strip().partition(" = ")
        nums = [None if v.strip() == "—" else float(v) for v in vals.split(",")]
        cap.append([aa, AA_SOURCE, nums[0], None, None, None, nums[1] if len(nums) > 1 else None, "Claude Code"])
        if priced:
            prices[aa.partition("/")[2].replace(".", "-")] = {"in": 1.0, "out": 5.0}
    return cap, {"anthropic": prices}


@pytest.mark.parametrize(("policy_id", "axes", "benched", "held", "expected_joins", "expected_score", "expected_coding_agent"), HELD_ROWS, ids=[p.id for p in HELD_ROWS])
def test_held_version(policy_id, axes, benched, held, expected_joins, expected_score, expected_coding_agent):
    world(note="a hand-written benched set and list prices; no gateway")
    cap, prices = _held_world(axes, benched)
    with given(f"policy_id = {policy_id} · axes = {axes} · benched = {benched} · held = {held}"):
        attach_json("capability rows", cap)
    with when("build_snapshot(capability, …, held, axes) → the candidate's row"):
        snap = build_snapshot(capability=cap, go_catalog={"models": {}, "sources": {"config": {"fetched_at": None}}}, openrouter_catalog={},
                              anthropic_aliases=[policy_id], snapshot_at="2027-01-15T08:00:00Z", list_prices=prices,
                              held=[h.strip() for h in held.split(",")], axes=[a.strip() for a in axes.split(",")])
        row = snap["rails"]["anthropic"][policy_id]
        attach_json("snapshot row", row)
    verdict(f"joins = {expected_joins} · score = {expected_score} · coding_agent = {expected_coding_agent}",
            expected_joins={"expected": expected_joins, "actual": row["aa_id"]},
            expected_score={"expected": expected_score, "actual": num(row["intelligence"])},
            expected_coding_agent={"expected": expected_coding_agent, "actual": "—" if row["coding_agent"] is None else num(row["coding_agent"])},
            policy_id={"actual": policy_id}, axes={"actual": axes}, benched={"actual": benched}, held={"actual": held})


# ── The manual benchmark rows ────────────────────────────────────────────────────────────────
MANUAL_URL, MANUAL_READ = "https://bench.example/fx", "2027-01-10"
FEED_51 = "anthropic/claude-fx-5.1 = 50"
MANUAL_ROWS = [
    # the feed lacks 5.2 → the alias joins the newest id, the manual one, and takes ITS score (65), marked
    pytest.param(FEED_51, "anthropic/claude-fx-5.2 = 65", "claude/fx", "anthropic/claude-fx-5.2", "65",
                 f"manual · {MANUAL_URL} · {MANUAL_READ}", "none", id="a manual row scores an id the feed lacks ⚖"),
    # the feed carries 5.2 at 63 → the feed's 63 stands (not the manual 65), unmarked; the manual id is retired
    pytest.param(f"{FEED_51}, anthropic/claude-fx-5.2 = 63", "anthropic/claude-fx-5.2 = 65", "claude/fx", "anthropic/claude-fx-5.2", "63",
                 "feed", "anthropic/claude-fx-5.2", id="the feed wins the moment it carries the id: the manual row is retired ⚖"),
    pytest.param(FEED_51, "none", "claude/fx", "anthropic/claude-fx-5.1", "50", "feed", "none", id="no manual file: the feed alone scores"),
    pytest.param(FEED_51, "anthropic/claude-fy-2.0 = 65", "claude/fx", "anthropic/claude-fx-5.1", "50", "feed", "none",
                 id="a manual row for another family marks no row"),
    # the join rule is untouched: newest by version is the FEED's 5.2, so the manual 5.1 scores nothing
    pytest.param("anthropic/claude-fx-5.2 = 63", "anthropic/claude-fx-5.1 = 65", "claude/fx", "anthropic/claude-fx-5.2", "63", "feed", "none",
                 id="a manual row older than the feed's newest does not score: the join is still newest-by-version"),
]


def _scored(cell: str) -> dict[str, float]:
    """`id = score, id = score` → {id: score}; `none` → {}."""
    return {} if cell == "none" else {k.strip(): float(v) for k, v in (pair.split(" = ") for pair in cell.split(", "))}


def _manual_doc(cell: str) -> dict | None:
    if cell == "none":
        return None
    return {"rows": [{"id": i, "intelligence": s, "coding": None, "agentic": None, "source_url": MANUAL_URL, "read_at": MANUAL_READ, "note": "fx"}
                     for i, s in _scored(cell).items()]}


@pytest.mark.parametrize(("feed", "manual", "policy_id", "expected_aa_id", "expected_intelligence", "expected_score_source", "expected_retired"),
                         MANUAL_ROWS, ids=[p.id for p in MANUAL_ROWS])
def test_manual_rows(feed, manual, policy_id, expected_aa_id, expected_intelligence, expected_score_source, expected_retired):
    world(note="a hand-written feed and manual file; empty Go and OpenRouter catalogs")
    capability = [[i, "artificial-analysis", s, None, None, 1_800_000_000.0] for i, s in _scored(feed).items()]
    doc = _manual_doc(manual)
    with given(f"feed = {feed} · manual = {manual} · policy_id = {policy_id}"):
        attach_json("capability rows", capability)
        attach_json("manual file", doc)
    with when(f"build_snapshot(capability, …, anthropic_aliases=[{policy_id!r}], manual) → rails.anthropic.{policy_id}"):
        snap = build_snapshot(capability=capability, go_catalog={"models": {}, "sources": {"config": {"fetched_at": None}}}, openrouter_catalog={},
                              anthropic_aliases=[policy_id], snapshot_at="2027-01-15T08:00:00Z", manual=doc)
        row = snap["rails"]["anthropic"][policy_id]
        attach_json("snapshot row", row)
        attach_json("sources.capability", snap["sources"]["capability"])
    marks = [row.get(k) for k in ("score_source", "score_source_url", "score_read_at")]
    source = "feed" if not any(k.startswith("score_") for k in row) else " · ".join(str(m) for m in marks)
    hand = snap["sources"]["capability"].get("manual")
    assert (hand is None) == (doc is None), "sources.capability.manual is present exactly when a manual file was read"
    verdict(f"aa_id = {expected_aa_id} · intelligence = {expected_intelligence} · score_source = {expected_score_source} · retired = {expected_retired}",
            expected_aa_id={"expected": expected_aa_id, "actual": row["aa_id"]},
            expected_intelligence={"expected": expected_intelligence, "actual": num(row["intelligence"])},
            expected_score_source={"expected": expected_score_source, "actual": source},
            expected_retired={"expected": expected_retired, "actual": joined((hand or {}).get("retired", []))},
            feed={"actual": feed}, manual={"actual": manual}, policy_id={"actual": policy_id})


COMMITTED = "the committed file"
MANUAL_SHAPE_ROWS = [
    pytest.param(COMMITTED, "loads", id="the committed file loads"),
    pytest.param("as is", "loads", id="a complete row loads"),
    pytest.param("rows.0.source_url dropped", "refused, naming source_url", id="a score with no source is refused ⚖"),
    pytest.param('rows.0.read_at = "last week"', "refused, naming rows[0].read_at", id="a score with no date read is refused ⚖"),
    pytest.param("rows.0.intelligence = null", "refused, naming no score", id="a row with no score is refused"),
    pytest.param('rows.0.intelligence = "65"', "refused, naming rows[0].intelligence", id="a score that is not a number is refused"),
    pytest.param('rows.0.id = "fx"', "refused, naming rows[0].id", id="an id that is not vendor/model is refused"),
    pytest.param("rows.0 twice", "refused, naming duplicate", id="one id twice is refused"),
    pytest.param("rows.0.weight = 2", "refused, naming weight", id="an unknown key is refused"),
    pytest.param("scores = []", "refused, naming scores", id="an unknown top-level key is refused"),
]


@pytest.mark.parametrize(("manual", "expected_load"), MANUAL_SHAPE_ROWS, ids=[p.id for p in MANUAL_SHAPE_ROWS])
def test_manual_shape(manual, expected_load):
    world(note="a hand-written manual file" if manual != COMMITTED else "against the committed manual file")
    if manual == COMMITTED:
        if not MANUAL_BENCHMARKS.exists():
            pytest.skip("deploy manifests absent (service-only checkout)")
        doc = json.loads(MANUAL_BENCHMARKS.read_text(encoding="utf-8"))
    else:
        doc = _manual_doc("anthropic/claude-fx-5.2 = 65")
    with given(f"manual = {manual}"):
        if manual == "rows.0 twice":
            doc["rows"].append(dict(doc["rows"][0]))
        elif manual not in (COMMITTED, "as is"):
            dropped = manual.endswith(" dropped")
            path, raw = (manual[: -len(" dropped")], None) if dropped else manual.split(" = ", 1)
            node = doc
            *parents, leaf = path.split(".")
            for k in parents:
                node = node[int(k)] if k.isdigit() else node[k]
            if dropped:
                del node[leaf]
            else:
                node[leaf] = json.loads(raw)
        attach_json("manual file", doc)
    with when("parse_manual(the document)"):
        try:
            rows, error = parse_manual(doc), None
        except ManualError as e:
            rows, error = None, str(e)
        attach_json("result", {"rows": rows, "error": error})
    if error is None:
        assert rows and set(rows) == {r["id"] for r in doc["rows"]}, "a loaded file yields every row, keyed by id"
    verdict(f"load = {expected_load}", expected_load={"expected": expected_load, "actual": _load_cell(error, expected_load, "loads")}, manual={"actual": manual})


# ── The tiers block ──────────────────────────────────────────────────────────────────────────
BLOCK_ROWS = [
    pytest.param("the world's", "loads; Policy.tiers = the world's block", id="the block loads"),
    pytest.param("foo = 1", "refused, naming tiers", id="an unknown key refuses the load"),
    pytest.param('score = "vibes"', "refused, naming tiers.score", id="an unknown score axis refuses the load"),
    pytest.param("bands.light dropped", "refused, naming light", id="a missing tier band refuses the load"),
    pytest.param("cap = 0", "refused, naming tiers.cap", id="a non-positive cap refuses the load"),
    pytest.param('score = "coding_agent"', "loads; Policy.tiers.score = coding_agent", id="the coding-agent axis loads"),
    pytest.param("bands.heavy = 1.5", "refused, naming tiers.bands.heavy", id="a band above 1 refuses the load"),
    pytest.param("bands.light = 0", "refused, naming tiers.bands.light", id="a zero band refuses the load"),
    pytest.param("bands.standard = 0.95", "refused, naming heavy >= standard >= light", id="bands out of order refuse the load"),
    pytest.param("cost dropped", "refused, naming tiers.cost", id="no cost terms refuse the load ⚖"),
    pytest.param("cost.ride_tokens_out_m = 0", "refused, naming tiers.cost.ride_tokens_out_m", id="a non-positive ride size refuses the load"),
    pytest.param("cost.min_rides = 0", "refused, naming tiers.cost.min_rides", id="a non-positive min_rides refuses the load"),
]
DROP = object()


def _apply_edit(doc: dict, edit: str) -> None:
    """`<path> = <json value>` sets, `<path> dropped` deletes, under `tiers`."""
    if edit.endswith(" dropped"):
        path, value = edit[: -len(" dropped")], DROP
    else:
        path, raw = edit.split(" = ", 1)
        value = json.loads(raw)
    node = doc["tiers"]
    *parents, leaf = path.split(".")
    for k in parents:
        node = node[k]
    if value is DROP:
        del node[leaf]
    else:
        node[leaf] = value


def _load(doc: dict) -> tuple[Policy | None, str | None]:
    try:
        return Policy.from_dict(doc), None
    except PolicyError as e:
        return None, str(e)


def _load_cell(error: str | None, expected: str, loads_text: str) -> str:
    if error is None:
        return loads_text
    if expected.startswith("refused, naming ") and expected[len("refused, naming "):] in error:
        return expected
    return f"refused: {error}"


@pytest.mark.parametrize(("tiers", "expected_load"), BLOCK_ROWS, ids=[p.id for p in BLOCK_ROWS])
def test_tiers_block(tiers, expected_load):
    world()
    doc = json.loads(POLICY_FIXTURE.read_text(encoding="utf-8"))
    with given(f"policy-default with tiers = {tiers}"):
        if tiers != "the world's":
            _apply_edit(doc, tiers)
        attach_json("tiers", doc["tiers"])
    with when("the policy loads"):
        loaded, error = _load(doc)
        attach_json("load result", {"loaded": loaded is not None, "error": error})
    if loaded is None:
        loads_text = ""
    elif loaded.tiers == TiersPolicy(BLOCK["score"], BLOCK["bands"], BLOCK["cap"], COST):
        loads_text = "loads; Policy.tiers = the world's block"
    elif expected_load.startswith("loads; Policy.tiers.score = "):
        loads_text = f"loads; Policy.tiers.score = {loaded.tiers.score}"
    else:
        loads_text = f"loads; Policy.tiers = {loaded.tiers!r}"
    verdict(f"load = {expected_load}", expected_load={"expected": expected_load, "actual": _load_cell(error, expected_load, loads_text)}, tiers={"actual": tiers})


NO_BLOCK_ROWS = [pytest.param("absent", "loads; Policy.tiers None", "none", id="no block: the policy loads with no rules, and the gateway derives nothing ⚖")]
BENCHED = {"fx/top": {"intelligence": 50, "coding": None, "agentic": None}}


@pytest.mark.parametrize(("tiers", "expected_load", "expected_derived"), NO_BLOCK_ROWS, ids=[p.id for p in NO_BLOCK_ROWS])
def test_no_block(store, clock, tiers, expected_load, expected_derived):
    world(note="policy-default without its tiers block; a benched set of one row")
    doc = json.loads(POLICY_FIXTURE.read_text(encoding="utf-8"))
    with given(f"policy-default with tiers = {tiers}; the OpenRouter leg's view carries a benched set"):
        del doc["tiers"]
        attach_json("benched set", BENCHED)
    with when("the policy loads, then the derivation runs as a good refresh would"):
        loaded, error = _load(doc)
        derived = None
        if loaded is not None:
            td = TierDerivation(loaded, store, lambda: {"models": {}, "sources": {"config": {"fetched_at": None}}},
                                lambda: {"benchmarks": BENCHED, "models": {}, "sources": {}}, clock, codex_ids=lambda: None)
            ran = td.run()
            derived = td.view()["derived_at"]
            attach_json("result", {"tiers": loaded.tiers, "ran": ran, "derived_at": derived})
    verdict(f"load = {expected_load} · derived = {expected_derived}",
            expected_load={"expected": expected_load, "actual": f"loads; Policy.tiers {loaded.tiers!r}" if loaded is not None else f"refused: {error}"},
            expected_derived={"expected": expected_derived, "actual": "none" if derived is None else derived},
            tiers={"actual": tiers})
