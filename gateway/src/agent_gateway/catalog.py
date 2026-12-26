"""The Go catalog leg (GW-CATALOG-GO, specs/endpoints/catalog.md).

The opencode rail's vendor facts, read from the vendor on a schedule instead of copied by hand
(docs/spikes/opencode-go-catalog.md, operator rulings 2026-10-17). Two sources, each its own
snapshot:

- **config** — two reads, merged the way the vendor's own client merges them
  (`packages/core/src/plugin/provider/opencode.ts`): the **catalog** read, models.dev's `api.json`
  (public, the vendor's own registry — its `opencode-go` provider's models, their `cost` and
  `cost.tiers`, context/output limits, tool support and the per-model `provider` override the
  `dialect` comes from — `npm: "@ai-sdk/anthropic"` → anthropic, no override → openai; a
  `status: deprecated` row is dropped before the overlay, as the vendor's loader drops it), then the **config** read,
  `GET https://opencode.ai/console/api/v2/config` (the Go key as a bearer and a User-Agent, and no
  `x-opencode-session`: the console answers this key 403 with one — homelab#3538): the workspace's OVERRIDES on that catalog — `disabled: true` unlists a
  model, a `cost`, `limit`, `name`, `family` or `capabilities.tools` present on a row wins. Until
  2026-10-20 the console answer carried the whole catalog; since then it carries the overrides
  only, which is what it always was to the vendor's client.
- **docs** — two reads, both sent at every refresh: the vendor's Go page source (`go.mdx`, fetched
  unauthenticated from the vendor repo) gives each plan's monthly fee (the Plan table — the Go rail's
  price, GW-MODEL-TIERS, divides it by what the plan buys) and the 5h/weekly share of the monthly
  allowance; the Go models list (the limits read, `GET …/inference/go/v1/models`, public) gives each
  model's monthly limit per plan and the peak facts. Parsed strictly: any drift from the shape this
  file knows is a parse failure, never a guess.

A refresh that fails — the fetch, the parse, or an implausible drop in the model count — keeps
the source's last good snapshot (persisted in the gateway's store, so a restart starts from it)
and says so on `/metrics`. Nothing here decides admission; the snapshot is read by it.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from . import __version__
from .config import WEEKDAYS, Policy, PriceRow, wire_model
from .store import SnapshotCache, Store, iso

log = logging.getLogger("gateway.catalog")

SOURCES = ("config", "docs")
WIRE_SOURCES = {"catalog": "go-models-dev", "config": "go-console-config", "docs": "go-docs", "limits": "go-limits"}  # GW-WIRE-RECORD: a read's source name
READS = {"config": ("catalog", "config"), "docs": ("docs", "limits")}  # a source's reads, in order; each read has a URL
OUTCOMES = ("ok", "fetch-failed", "parse-failed", "implausible")
# ⚖ #2933 (operator ruling 2026-10-26): a LISTED model whose dialect the parser does not know is
# dropped from that refresh — counted and logged by the reason, and the rest of the source lands
# (a model the gateway cannot speak cannot be admitted, so dropping loses nothing that worked).
# Whole-source shape failures stay parse failures. The dialect is still never guessed.
DROPPED_REASONS = ("unknown-dialect",)
PLANS = ("go", "go-plus")
PROVIDER = "opencode-go"
# ⚖ a fresh snapshot with fewer than this share of the last good one's models is implausible (a
# vendor outage answering a stub, a truncated page) and is not taken; zero models never is.
MIN_KEPT_SHARE = 0.5
USER_AGENT = f"agent-gateway/{__version__} (go-catalog)"
FETCH_TIMEOUT_S = 30.0


class ParseError(ValueError):
    """The source answered, but not in the shape this parser knows — the snapshot is not taken."""


@dataclass(frozen=True)
class Snapshot:
    source: str
    fetched_at: float
    body: dict

    @property
    def models(self) -> int:
        if self.source == "config":
            return len(self.body["models"])
        return len({m for plan in self.body["plans"].values() for m in plan})


# -- config: models.dev's catalog, then the console's V2 config as the overlay ------------------
def _rate(where: str, v, *, optional: bool = False) -> float | None:
    if v is None and optional:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise ParseError(f"{where} is not a non-negative number: {v!r}")
    return float(v)


def _tier_size(where: str, tier) -> int:
    if not isinstance(tier, dict) or tier.get("type") != "context" or isinstance(tier.get("size"), bool) \
            or not isinstance(tier.get("size"), int):
        raise ParseError(f"{where}.tier is not {{type: context, size: <int>}}")
    return tier["size"]


def _ascending(where: str, tiers: list[dict]) -> None:
    if [t["above_tokens"] for t in tiers] != sorted({t["above_tokens"] for t in tiers}):
        raise ParseError(f"{where} tiers are not strictly ascending by context size")


def _limit(where: str, limit, *, required: bool) -> dict:
    """`limit: {context, output}` → `{context, output}` (ints). An overlay row may carry one of the
    two; a catalog row carries both."""
    if not isinstance(limit, dict):
        raise ParseError(f"{where}.limit is not an object")
    out: dict[str, int] = {}
    for k in ("context", "output"):
        v = limit.get(k)
        if v is None and not required:
            continue
        if isinstance(v, bool) or not isinstance(v, int):
            raise ParseError(f"{where}.limit.{k} is not an integer")
        out[k] = v
    return out


def _flat_cost(where: str, c: dict) -> dict:
    """models.dev's cost row (`input`, `output`, `cache_read`?, `cache_write`?) → the leg's rate row."""
    return {"in": _rate(f"{where}.input", c.get("input")), "out": _rate(f"{where}.output", c.get("output")),
            "cache_read": _rate(f"{where}.cache_read", c.get("cache_read"), optional=True),
            "cache_write": _rate(f"{where}.cache_write", c.get("cache_write"), optional=True)}


def _name_family(where: str, row: dict) -> dict:
    out = {}
    for k in ("name", "family"):
        if k in row:
            if row[k] is not None and not isinstance(row[k], str):
                raise ParseError(f"{where}.{k} is not a string")
            out[k] = row[k]
    return out


# ⚖ the npm packages the gateway can speak, one wire dialect each (GW-CATALOG-GO §The model's
# dialect): no `npm` is the openai one. Any other value is not a dialect — its row is dropped
# (#2933), not guessed and not a whole-source failure.
KNOWN_NPM: dict[str, str] = {"@ai-sdk/anthropic": "anthropic"}


def _dialect(where: str, provider, dropped: list[dict], model: str) -> str | None:
    """The model's wire dialect (GW-CATALOG-GO): the per-model `provider` override's `npm` —
    `@ai-sdk/anthropic` serves the model on the anthropic endpoint only, no override on the openai
    one (the vendor's two Go endpoints). Returns None when the row is DROPPED: any other `npm`
    value is a dialect this parser does not know — recorded `{model, reason: unknown-dialect}` in
    `dropped` (counted and logged by the refresh, #2933), never a guess and never a whole-source
    failure (only the row is lost). A `provider` that is not an object, or an `npm` that is not a
    string, is a shape the parser does not know: still a parse failure of the whole source."""
    if provider is None:
        return "openai"
    if not isinstance(provider, dict):
        raise ParseError(f"{where}.provider is not an object")
    npm = provider.get("npm")
    if npm is None:
        return "openai"
    if npm == "@ai-sdk/anthropic":
        return "anthropic"
    if not isinstance(npm, str):
        raise ParseError(f"{where}.provider.npm is not a string")
    dropped.append({"model": model, "reason": "unknown-dialect"})
    return None


def parse_catalog(doc) -> tuple[dict, list[dict]]:
    """models.dev's `api.json` → (`{models: {id: {name, family, tools, dialect, context, output,
    cost: [{above_tokens, in, out, cache_read, cache_write}]}}}`, the dropped rows) for the
    `opencode-go` provider: the base rows the console overlays. `dialect` is the per-model
    `provider` override's dialect (`_dialect`); a row whose override names a dialect this parser
    does not know is DROPPED — `{model, reason}` into the returned list, counted and logged by the
    refresh, and the other rows land (⇁ #2933). A row whose `status` is `deprecated` is not listed
    (the vendor's own loader drops it before any overlay — `packages/core/src/plugin/models-dev.ts`);
    `cost.tiers[]` rows are the rate above each `tier.size`; a `context_over_200k` (the legacy
    spelling) with no `tiers` beside it is a shape this parser does not know. Any other missing
    field fails the parse — whole-source shape failures stay whole-source."""
    if not isinstance(doc, dict):
        raise ParseError("not an object")
    prov = doc.get(PROVIDER)
    if not isinstance(prov, dict) or not isinstance(prov.get("models"), dict):
        raise ParseError(f"no `{PROVIDER}.models` object")
    out: dict[str, dict] = {}
    dropped: list[dict] = []
    for mid, row in prov["models"].items():
        where = f"{PROVIDER}.models.{mid}"
        if not isinstance(row, dict):
            raise ParseError(f"{where} is not an object")
        status = row.get("status")
        if status is not None and not isinstance(status, str):
            raise ParseError(f"{where}.status is not a string")
        if status == "deprecated":
            continue
        cost = row.get("cost")
        if not isinstance(cost, dict):
            raise ParseError(f"{where}.cost is not an object")
        tiers = [{"above_tokens": 0, **_flat_cost(f"{where}.cost", cost)}]
        extra = cost.get("tiers")
        if extra is not None:
            if not isinstance(extra, list):
                raise ParseError(f"{where}.cost.tiers is not a list")
            for i, c in enumerate(extra):
                if not isinstance(c, dict):
                    raise ParseError(f"{where}.cost.tiers[{i}] is not an object")
                tiers.append({"above_tokens": _tier_size(f"{where}.cost.tiers[{i}]", c.get("tier")),
                              **_flat_cost(f"{where}.cost.tiers[{i}]", c)})
        elif "context_over_200k" in cost:
            raise ParseError(f"{where}.cost carries context_over_200k with no tiers — the legacy spelling alone is not read")
        _ascending(f"{where}.cost", tiers)
        limit = _limit(where, row.get("limit"), required=True)
        tools = row.get("tool_call")
        if not isinstance(tools, bool):
            raise ParseError(f"{where}.tool_call is not a boolean")
        names = _name_family(where, row)
        dialect = _dialect(where, row.get("provider"), dropped, mid)
        if dialect is None:  # drop-and-count (#2933): the row is absent from this refresh
            continue
        out[mid] = {"name": names.get("name"), "family": names.get("family"), "tools": tools,
                    "dialect": dialect, "context": limit["context"], "output": limit["output"], "cost": tiers}
    return {"models": out}, dropped


LIST_PRICE_PROVIDERS = ("anthropic", "openai")  # the models.dev providers the subscription rails' candidates price from


def parse_list_prices(doc) -> dict[str, dict[str, dict[str, float]]]:
    """models.dev's `api.json` → `{provider: {id: {in, out}}}`: the subscription LIST prices
    (GW-CATALOG-GO, GW-MODEL-TIERS §The list price) — per id of `anthropic.models` and `openai.models`, `cost.input`
    and `cost.output` ($ per 1M tokens). LENIENT, unlike the Go listing: a provider that is absent or not
    an object, or a row whose `input` or `output` is not a number, keeps no price for that provider or
    that id — never a parse failure, the Go listing the opencode rail admits by is not put at risk by
    a vendor row it does not use. A row's `status` is not read."""
    out: dict[str, dict[str, dict[str, float]]] = {}
    if not isinstance(doc, dict):
        return out
    for provider in LIST_PRICE_PROVIDERS:
        models = (doc.get(provider) or {}).get("models") if isinstance(doc.get(provider), dict) else None
        if not isinstance(models, dict):
            continue
        rows: dict[str, dict[str, float]] = {}
        for mid, row in models.items():
            cost = row.get("cost") if isinstance(row, dict) else None
            if isinstance(cost, dict) and all(_is_num(cost.get(k)) and cost[k] >= 0 for k in ("input", "output")):
                rows[mid] = {"in": float(cost["input"]), "out": float(cost["output"])}
        if rows:
            out[provider] = rows
    return out


def parse_catalog_read(doc) -> tuple[dict, list[dict]]:
    """The catalog read: `parse_catalog`'s Go listing, and beside it the subscription `list_prices`
    (`parse_list_prices`; absent when the answer holds none). They are not the Go listing: never counted, never listed."""
    body, dropped = parse_catalog(doc)
    prices = parse_list_prices(doc)
    return ({**body, "list_prices": prices} if prices else body), dropped


def _config_cost(where: str, cost) -> list[dict]:
    """The console's `cost` (a list of rows, or one row — the vendor reads both): the base row,
    then each `tier: {type: context, size}` row as the rate above that many tokens."""
    if isinstance(cost, dict):
        cost = [cost]
    if not isinstance(cost, list) or not cost:
        raise ParseError(f"{where}.cost is not a non-empty list")
    tiers = []
    for i, c in enumerate(cost):
        if not isinstance(c, dict):
            raise ParseError(f"{where}.cost[{i}] is not an object")
        tier = c.get("tier")
        if i == 0:
            if tier is not None:
                raise ParseError(f"{where}.cost[0] carries a tier — the base row must not")
            above = 0
        else:
            above = _tier_size(f"{where}.cost[{i}]", tier)
        cache = c.get("cache") or {}
        if not isinstance(cache, dict):
            raise ParseError(f"{where}.cost[{i}].cache is not an object")
        tiers.append({"above_tokens": above, "in": _rate(f"{where}.cost[{i}].input", c.get("input")),
                      "out": _rate(f"{where}.cost[{i}].output", c.get("output")),
                      "cache_read": _rate(f"{where}.cost[{i}].cache.read", cache.get("read"), optional=True),
                      "cache_write": _rate(f"{where}.cost[{i}].cache.write", cache.get("write"), optional=True)})
    _ascending(f"{where}.cost", tiers)
    return tiers


def parse_config(doc) -> dict:
    """`providers["opencode-go"].models` → the workspace OVERRIDES `{overrides: {id: {disabled?,
    name?, family?, tools?, limit?: {context?, output?}, cost?: [...]}}}` — only the fields a row
    carries (the vendor applies each one "if defined" onto the catalog row). A field that is present
    but not of its shape fails the whole parse; an answer without the Go provider is no answer."""
    if not isinstance(doc, dict) or not isinstance(doc.get("providers"), dict):
        raise ParseError("no `providers` object")
    prov = doc["providers"].get(PROVIDER)
    if not isinstance(prov, dict) or not isinstance(prov.get("models"), dict):
        raise ParseError(f"no `providers.{PROVIDER}.models` object")
    out: dict[str, dict] = {}
    for mid, row in prov["models"].items():
        where = f"{PROVIDER}.models.{mid}"
        if not isinstance(row, dict):
            raise ParseError(f"{where} is not an object")
        o: dict = _name_family(where, row)
        if "disabled" in row:
            if not isinstance(row["disabled"], bool):
                raise ParseError(f"{where}.disabled is not a boolean")
            o["disabled"] = row["disabled"]
        if "capabilities" in row:
            caps = row["capabilities"]
            if not isinstance(caps, dict):
                raise ParseError(f"{where}.capabilities is not an object")
            if "tools" in caps:
                if not isinstance(caps["tools"], bool):
                    raise ParseError(f"{where}.capabilities.tools is not a boolean")
                o["tools"] = caps["tools"]
        if "limit" in row:
            o["limit"] = _limit(where, row["limit"], required=False)
        if "cost" in row:
            o["cost"] = _config_cost(where, row["cost"])
        out[mid] = o
    return {"overrides": out}, []  # the overlay never drops a row (drop-and-count reads only the catalog)


def merge(catalog: dict, config: dict, dropped_ids=frozenset()) -> dict:
    """The listing — the config snapshot's body: the catalog's rows with the console's overrides
    applied the vendor's way. `disabled: true` unlists the row; a present `cost` replaces its tiers;
    a present `limit` field, `name`, `family` or `tools` wins. An override naming no catalog row is
    listed only when it is a complete row of its own (a `cost` and both limits; `tools` false
    unless it says so); anything less names nothing to list. `dropped_ids` (#2933) are the rows
    `parse_catalog` dropped this refresh (an unknown dialect): they name no catalog row AND are
    never listed by the complete-row branch — a dropped model comes back with a GUESSED dialect
    there (`openai`), which the drop-and-count ruling forbids."""
    models: dict[str, dict] = {}
    overrides = config["overrides"]
    for mid, row in catalog["models"].items():
        o = overrides.get(mid)
        if o is None:
            models[mid] = row
            continue
        if o.get("disabled") is True:
            continue
        new = dict(row)
        for k in ("name", "family", "tools", "cost"):
            if k in o:
                new[k] = o[k]
        new.update(o.get("limit", {}))
        models[mid] = new
    for mid, o in overrides.items():
        if mid in catalog["models"] or mid in dropped_ids or o.get("disabled") is True:
            continue
        lim = o.get("limit", {})
        if "cost" in o and "context" in lim and "output" in lim:
            # A console-only row carries no models.dev `provider` override: no override → openai
            # (GW-CATALOG-GO), the same default the catalog read gives a row without one.
            models[mid] = {"name": o.get("name"), "family": o.get("family"), "tools": o.get("tools", False),
                           "dialect": "openai", "context": lim["context"], "output": lim["output"],
                           "cost": o["cost"]}
    out = {"models": models}
    if catalog.get("list_prices"):
        out["list_prices"] = catalog["list_prices"]
    return out


# -- docs: the vendor's go.mdx ----------------------------------------------------------------
_FEE_HEADER = ["Plan", "Price", "Included usage"]  # the page's Plan table: `| **Go** | **$10/month** | … |`
_FEE_PLANS = {"**Go**": "go", "**Go Plus**": "go-plus"}
_FEE = re.compile(r"^\*\*\$(?P<usd>[\d.]+)/month\*\*$")
_SHARE_5H = re.compile(r"\*\*5-hour limit\*\* is (?P<n>\d+)% of your monthly allowance")
_SHARE_WEEK = re.compile(r"\*\*weekly limit\*\* is (?P<n>\d+)% of your monthly allowance")
_DAYS = {"Monday": "mon", "Tuesday": "tue", "Wednesday": "wed", "Thursday": "thu", "Friday": "fri", "Saturday": "sat", "Sunday": "sun"}


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    lines = text.splitlines()
    out, i = [], 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|\s*-{3,}", lines[i + 1]):
            header, rows, j = _cells(lines[i]), [], i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append(_cells(lines[j]))
                j += 1
            out.append((header, rows))
            i = j
        else:
            i += 1
    return out


def _hour(where: str, hhmm: str) -> int:
    h, mm = int(hhmm[:2]), int(hhmm[3:])
    if mm != 0 or not 0 <= h <= 24:
        raise ParseError(f"{where}: {hhmm} is not a whole UTC hour")
    return h


def parse_page(text: str) -> dict:
    """The Go page → `{plan_fees: {go: usd, go-plus: usd}, window_shares: {5h, 7d, 30d}}`: the page's
    Plan table (the fees) and its two share bullets; the page carries no model table any more (the
    limits read gives the models). ⚖ A Plan-table row whose name is a plan this leg does not model
    (neither `**Go**` nor `**Go Plus**` — the vendor's **Go Teams** row, #3011) is PASSED OVER with one
    log line naming the row; a row of another shape (a wrong cell count) is a parse failure. A Plan
    table missing `**Go**` or `**Go Plus**`, or a page missing either share bullet, is a failure."""
    if not isinstance(text, str) or not text.strip():
        raise ParseError("empty page")
    fees: dict[str, float] = {}
    for header, rows in _tables(text):
        if header == _FEE_HEADER:
            for r in rows:
                if len(r) != len(_FEE_HEADER):
                    raise ParseError(f"Plan row {r!r}: expected {' | '.join(_FEE_HEADER)}")
                if r[0] not in _FEE_PLANS:
                    log.info("catalog: docs plan row passed over — %s (not a plan this leg models)", r[0])
                    continue
                m = _FEE.match(r[1])
                if not m:
                    raise ParseError(f"Plan row {r[0]}: price cell {r[1]!r} is not **$N/month**")
                fees[_FEE_PLANS[r[0]]] = float(m.group("usd"))
    if set(fees) != set(PLANS):
        raise ParseError(f"no Plan table ({' | '.join(_FEE_HEADER)}) pricing both plans — read {sorted(fees) or 'none'}")
    h5, wk = _SHARE_5H.search(text), _SHARE_WEEK.search(text)
    if not h5 or not wk:
        raise ParseError("no '5-hour limit is N% of your monthly allowance' / 'weekly limit is N% …' bullets")
    return {"plan_fees": fees, "window_shares": {"5h": int(h5["n"]) / 100, "7d": int(wk["n"]) / 100, "30d": 1}}


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _num(where: str, v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise ParseError(f"{where} is not a non-negative number: {v!r}")
    return float(v)


def _peak_when(where: str, when) -> tuple[list[str], list[list[int]]]:
    """A multiplier's `when` holding `utc_days.in` and an `any` of `all: [{utc_hours: {gte}}, {utc_hours: {lt}}]` pairs."""
    try:
        if set(when) != {"utc_days", "any"} or set(when["utc_days"]) != {"in"}:
            raise KeyError
        days = list(when["utc_days"]["in"])
        hours: list[list[int]] = []
        for term in when["any"]:
            conds = term["all"]
            if len(conds) != 2 or set(conds[0]) != {"utc_hours"} or set(conds[1]) != {"utc_hours"}:
                raise KeyError
            lo, hi = conds[0]["utc_hours"], conds[1]["utc_hours"]
            if set(lo) != {"gte"} or set(hi) != {"lt"}:
                raise KeyError
            hours.append([_hour(where, lo["gte"]), _hour(where, hi["lt"])])
    except (KeyError, TypeError, ValueError, IndexError, ParseError):
        raise ParseError(f"{where}: multiplier condition {when!r} is not a peak window the parser knows") from None
    if not days or not hours or any(d not in _DAYS.values() for d in days):
        raise ParseError(f"{where}: multiplier condition {when!r} is not a peak window the parser knows")
    return days, hours


def parse_limits(doc) -> dict:
    """The limits read (`GET …/inference/go/v1/models`) → `{plans: {go: {id: usd | "unlimited"}, go-plus: {…}},
    peak: {id: {in, out, cache_read, cache_write}}, peak_hours_utc, peak_weekdays}`. Per `data[]` row keyed by
    `id`: `go.monthly_usage.go` / `["go-plus"]` (⚖ `null` is unlimited; any other key — `go-teams` — is passed
    over silently); the peak from `cost.multipliers[]` (⚖ a multiplier whose `when` holds only `date` is a dated
    price change, passed over with one log line; ⚖ a peak multiplier whose window differs from another's is a
    parse failure — the snapshot keeps one window). The peak row is the row's own `cost.text` prices × `factor`."""
    if not isinstance(doc, dict) or not isinstance(doc.get("data"), list):
        raise ParseError("the limits answer has no `data` list")
    plans: dict[str, dict] = {p: {} for p in PLANS}
    peak: dict[str, dict] = {}
    window: tuple[list[str], list[list[int]]] | None = None
    for row in doc["data"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ParseError(f"limits row {row!r} has no id")
        mid = row["id"]
        where = f"limits row {mid!r}"
        if mid in plans["go"]:
            raise ParseError(f"{where}: two rows for one model")
        go = row.get("go")
        if not isinstance(go, dict) or "monthly_usage" not in go:
            raise ParseError(f"{where}: no go.monthly_usage")
        mu = go["monthly_usage"]
        if mu is None:
            for p in PLANS:
                plans[p][mid] = "unlimited"
        elif isinstance(mu, dict):
            for p in PLANS:
                if p not in mu:
                    raise ParseError(f"{where}: monthly_usage has no {p!r}")
                plans[p][mid] = _num(f"{where} monthly_usage.{p}", mu[p])
        else:
            raise ParseError(f"{where}: monthly_usage is neither an object nor null")
        cost = row.get("cost")
        for mult in (cost.get("multipliers") if isinstance(cost, dict) else None) or []:
            when = mult.get("when") if isinstance(mult, dict) else None
            if isinstance(when, dict) and set(when) == {"date"}:
                log.info("catalog: docs limits multiplier passed over — %s (a dated price change, not a peak)", mid)
                continue
            if not isinstance(when, dict):
                raise ParseError(f"{where}: multiplier {mult!r} has no condition")
            days, hours = _peak_when(where, when)
            if window is not None and window != (days, hours):
                raise ParseError(f"{where}: its peak window differs from another model's — the snapshot keeps one")
            window = (days, hours)
            factor = _num(f"{where} multiplier factor", mult.get("factor"))
            try:
                text = cost["text"]
                cache = text["input"].get("cache") or {}
                price = {"in": text["input"]["price"], "out": text["output"]["price"],
                         "cache_read": cache.get("read"), "cache_write": cache.get("write")}
            except (KeyError, TypeError, AttributeError):
                raise ParseError(f"{where}: a peak multiplier but no cost.text input/output price") from None
            # a cache price that is not a number (the object spelling, #3533 §Unverified) has no peak cell
            peak[mid] = {k: (round(_num(f"{where} {k}", v) * factor, 10)
                             if v is not None and not (k.startswith("cache") and not _is_num(v)) else None)
                         for k, v in price.items()}
    if not plans["go"]:
        raise ParseError("the limits answer holds no rows")
    return {"plans": plans, "peak": peak, "peak_hours_utc": window[1] if window else [],
            "peak_weekdays": window[0] if window else []}


def build_docs(page: dict, limits: dict) -> dict:
    """The docs snapshot: the page's fees and shares + the limits answer's plans and peak facts; `bonus`
    and `promotion` stay empty maps (the vendor's answer has no such fact; the shape is kept)."""
    return {"plan_fees": page["plan_fees"], "plans": limits["plans"], "bonus": {}, "promotion": {},
            "peak": limits["peak"], "peak_hours_utc": limits["peak_hours_utc"],
            "peak_weekdays": limits["peak_weekdays"], "window_shares": page["window_shares"]}


# each parser returns (body, dropped rows) — `docs` never drops; drop-and-count rides the
# catalog read (#2933)
PARSERS: dict[str, Callable] = {"catalog": lambda r: parse_catalog_read(r.json()), "config": lambda r: parse_config(r.json()),
                                "docs": lambda r: (parse_page(r.text), []), "limits": lambda r: (parse_limits(r.json()), [])}


@dataclass(frozen=True)
class GoModel:
    """What admission reads for one listed Go model (GW-SESSIONS-CAPACITY): its cost tiers
    `((above_tokens, row), …)` ascending, its peak row and the peak hours, its monthly limit under
    the policy's plan (None = unlimited) and the window shares."""
    cost: tuple[tuple[int, PriceRow], ...]
    peak: PriceRow | None
    peak_hours_utc: tuple[tuple[int, int], ...]
    peak_weekdays: frozenset[int]
    monthly_limit: float | None
    shares: dict[str, float]


def _row(d: dict) -> PriceRow:
    return PriceRow(d["in"], d["out"], d.get("cache_read"), d.get("cache_write"))


# GW-LEADER: the leader's latest refresh attempt per source, kept in the store beside the snapshots so a
# follower's view, retry horizon and gauges answer from the same record.
ATTEMPTS_SOURCE = "go-catalog.attempts"


def _parse_snapshot(source: str):
    def parse(fetched_at: float, body: dict) -> Snapshot:
        snap = Snapshot(source, fetched_at, body)
        snap.models  # noqa: B018 — a body of another shape (an older build's) is no snapshot: raises
        return snap

    return parse


# -- the leg ----------------------------------------------------------------------------------
class GoCatalog:
    """The two snapshots, their refresh, and what /metrics and GET /catalog/opencode read."""

    def __init__(self, policy: Policy, store: Store, client: httpx.AsyncClient, urls: dict[str, str],
                 api_key: str | None, clock, refresh_s: float, wire=None):
        self.wire = wire  # GW-WIRE-RECORD: the recorder each read's answer reaches BEFORE the parser
        self.policy = policy
        self.store = store
        self.client = client
        self.urls = urls
        self.api_key = api_key
        self.clock = clock
        self.refresh_s = refresh_s
        self.on_refresh = None  # called after every good refresh of a source (GW-MODEL-TIERS: the derivation runs)
        rail = policy.rails.get("opencode")
        self.plan = rail.plan if rail else None
        ids = ([m for tier in rail.models.values() for m in tier] + list(rail.side_models)) if rail else []
        self.policy_models = tuple(sorted({wire_model("opencode", m) for m in ids}))
        # GW-LEADER §A follower reads the leader's results: the snapshots are the STORE's — a cached parse per
        # source, re-read whenever the row's version moved, so a refresh the leader wrote is what every
        # replica's next read answers by (the per-pod counters below stay per pod).
        self._caches = {s: SnapshotCache(store, s, _parse_snapshot(s), "catalog") for s in SOURCES}
        self._snapshots: dict[str, Snapshot] = {}
        self._attempts = SnapshotCache(store, ATTEMPTS_SOURCE, lambda _at, body: dict(body), "catalog")
        self.refreshes: dict[tuple[str, str], int] = {(s, o): 0 for s in SOURCES for o in OUTCOMES}
        self.dropped: dict[tuple[str, str], int] = {(s, r): 0 for s in SOURCES for r in DROPPED_REASONS}
        self.served_from: float | None = None  # the oldest stored snapshot a restart serves instead of refreshing (startup_delay)
        for s, snap in self.snapshots.items():
            log.info("catalog: %s snapshot loaded from the store (fetched %s, %d models)", s, iso(snap.fetched_at), snap.models)

    @property
    def snapshots(self) -> dict[str, Snapshot]:
        """The last good snapshot per source, as the store holds it now (GW-LEADER §A follower reads the leader's results)."""
        for s, cache in self._caches.items():
            before = cache.version
            snap = cache.get()
            if cache.version != before:  # the row moved: the store's copy replaces this process's
                if snap is None:
                    self._snapshots.pop(s, None)
                else:
                    self._snapshots[s] = snap
        return self._snapshots

    def _attempt_rows(self) -> dict:
        """{source: {"outcome", "at"}} — the leader's latest refresh attempt per source, as the store holds it."""
        return self._attempts.get() or {}

    @property
    def last_outcome(self) -> dict[str, str]:
        return {s: a["outcome"] for s, a in self._attempt_rows().items() if s in SOURCES}

    @property
    def last_attempt(self) -> dict[str, float]:
        return {s: float(a["at"]) for s, a in self._attempt_rows().items() if s in SOURCES}

    def _record_attempt(self, source: str, outcome: str, at: float) -> None:
        rows = {**self._attempt_rows(), source: {"outcome": outcome, "at": at}}
        try:
            self._attempts.put(at, rows, rows)
        except self.store.errors:
            log.warning("catalog: the %s attempt could not be recorded (the store does not answer)", source)

    def _headers(self, read: str) -> dict[str, str]:
        """Per READ: the console read carries the key and a client identity (Cloudflare answers 1010
        to a request without one) and no session header (the console answers this key 403 with one — homelab#3538); the catalog and docs reads carry none."""
        h = {"user-agent": USER_AGENT}
        if read == "config":
            h |= {"authorization": f"Bearer {self.api_key}"}
        return h

    def _wire(self, read: str, status: int | None, r, headers: dict[str, str]) -> None:
        if self.wire is not None:
            self.wire.record(WIRE_SOURCES[read], self.urls[read], status, r.content if r is not None else None, headers,
                             r.headers.get("content-type", "") if r is not None else "",
                             secrets=(self.api_key or "",))

    async def refresh_source(self, source: str) -> str:
        now = self.clock()
        outcome = await self._refresh(source, now)
        self.refreshes[(source, outcome)] += 1
        self._record_attempt(source, outcome, now)
        if outcome == "ok" and self.on_refresh is not None:
            try:
                self.on_refresh()
            except Exception:  # noqa: BLE001 — a hook never fails the refresh
                log.exception("catalog: the post-refresh hook raised")
        return outcome

    async def _refresh(self, source: str, now: float) -> str:
        """The source's reads in order (READS); the first one that fails ends the refresh with its
        outcome, the log line naming the read — no read is a guess for another. The docs source's two
        reads are both sent at every refresh whatever the other's outcome (each is recorded); the
        outcome is the first failure in read order, the page's before the limits'."""
        failed: str | None = None
        if source == "config" and not self.api_key:
            log.error("catalog: %s fetch skipped — no OPENCODE_GO_API_KEY (no request is sent)", source)
            return "fetch-failed"
        parts: dict[str, dict] = {}
        dropped: list[dict] = []
        for read in READS[source]:
            headers = self._headers(read)
            try:
                r = await self.client.get(self.urls[read], headers=headers, timeout=FETCH_TIMEOUT_S)
            except httpx.HTTPError as e:
                self._wire(read, None, None, headers)
                log.warning("catalog: %s fetch failed (%s read: %s) — keeping the last good snapshot", source, read, type(e).__name__)
                failed = failed or "fetch-failed"
                if source != "docs":
                    return failed
                continue
            self._wire(read, r.status_code, r, headers)
            if r.status_code != 200:
                log.warning("catalog: %s fetch answered %d (%s read) — keeping the last good snapshot", source, r.status_code, read)
                failed = failed or "fetch-failed"
                if source != "docs":
                    return failed
                continue
            try:
                parts[read], read_dropped = PARSERS[read](r)
            except Exception as e:  # noqa: BLE001 — ANY drift from the known shape is a parse failure, never a guess
                log.error("catalog: %s parse failed (%s read — %s: %s) — keeping the last good snapshot", source, read, type(e).__name__, e)
                failed = failed or "parse-failed"
                if source != "docs":
                    return failed
                continue
            dropped += read_dropped
        if failed:
            return failed
        if dropped:
            for d in dropped:
                self.dropped[(source, d["reason"])] += 1
            log.info("catalog: %s dropped %d model(s) — %s", source, len(dropped),
                     "; ".join(f"{d['model']} ({d['reason']})" for d in dropped))
        body = merge(parts["catalog"], parts["config"], {d["model"] for d in dropped}) if source == "config" else build_docs(parts["docs"], parts["limits"])
        fresh = Snapshot(source, now, body)
        last = self.snapshots.get(source)
        if fresh.models == 0 or (last is not None and fresh.models < MIN_KEPT_SHARE * last.models):
            log.error("catalog: %s implausible — %d models against the last good %d — keeping the last good snapshot",
                      source, fresh.models, last.models if last else 0)
            return "implausible"
        self._caches[source].put(now, body, fresh)
        self._snapshots[source] = fresh
        missing = self.missing(source)
        log.info("catalog: %s refreshed — %d models%s", source, fresh.models,
                 f"; policy model(s) not covered: {', '.join(missing)}" if missing else "")
        return "ok"

    async def refresh(self) -> dict[str, str]:
        """Both sources, each on its own: one source's failure never skips the other."""
        out: dict[str, str] = {}
        for s in SOURCES:
            try:
                out[s] = await self.refresh_source(s)
            except Exception:  # noqa: BLE001 — refresh_source records every outcome; this is the last net
                log.exception("catalog: %s refresh raised", s)
                out[s] = "fetch-failed"
        return out

    def startup_delay(self, now: float) -> float:
        """Seconds the loop waits before its first refresh: 0 when a source has no stored snapshot,
        there is no schedule, or the oldest snapshot is `refresh_s` old — else the rest of the oldest
        one's interval (both sources refresh together, as every tick does), so a pod roll inside it
        serves the stored snapshots instead of re-reading the vendor. The OpenRouter leg's
        `OpenRouterCatalog.startup_delay` is the same rule (#2775 gap 2)."""
        if self.refresh_s <= 0 or any(s not in self.snapshots for s in SOURCES):
            return 0.0
        oldest = min(self.snapshots[s].fetched_at for s in SOURCES)
        delay = oldest + self.refresh_s - now
        if delay <= 0:
            return 0.0
        self.served_from = oldest
        log.info("catalog: stored snapshots are %.0fs old (the oldest) — next refresh at %s", now - oldest, iso(oldest + self.refresh_s))
        return delay

    async def run(self) -> None:
        """The schedule: the first refresh of both sources after `startup_delay`, then every `refresh_s`."""
        delay = self.startup_delay(self.clock())
        if delay > 0:
            await asyncio.sleep(delay)
        while True:
            try:
                await self.refresh()
            except Exception:  # noqa: BLE001 — the loop must outlive any one bad refresh
                log.exception("catalog: refresh raised — retrying on the next tick")
            await asyncio.sleep(self.refresh_s)

    # -- reads ----------------------------------------------------------------------------------
    def context_for(self, model: str) -> int | None:
        """GW-SESSIONS-ENV's read for a WIRE model id: the catalog's `context` (models.dev's
        `limit.context` under the console's overlay) — the dispatch answer's `context_tokens` on the
        Go rail. None when no config snapshot exists or the model has no row: never a default
        (ruling 5 — the policy holds no copy of this fact, see Policy.from_dict)."""
        cfg = self.snapshots.get("config")
        row = cfg.body["models"].get(model) if cfg is not None else None
        return row["context"] if row is not None else None

    def dialect_for(self, model: str) -> str | None:
        """GW-SESSIONS-ADMIT's dialect read for a WIRE model id: the snapshot's `dialect` — the
        per-model `provider` override's dialect (`@ai-sdk/anthropic` → anthropic, no override →
        openai, GW-CATALOG-GO §The model's dialect) — the Go cell's dialect the walk takes the
        harness from. None when no config snapshot exists, the model has no row, or a snapshot
        written before this build carries none: never a guess (the walk then falls back to the
        rail's dialects; the `not-in-catalog` gate still holds an unlisted cell)."""
        cfg = self.snapshots.get("config")
        row = cfg.body["models"].get(model) if cfg is not None else None
        return row.get("dialect") if row is not None else None

    def go_model(self, model: str) -> GoModel | str:
        """Admission's read for a WIRE model id: its facts, or why it is not in the catalog (the
        `not-in-catalog` defer's detail — ruling 4: never a fallback price)."""
        snaps = self.snapshots
        cfg, docs = snaps.get("config"), snaps.get("docs")
        if cfg is None:
            return "no Go catalog (config) snapshot yet"
        row = cfg.body["models"].get(model)
        if row is None:
            return "not listed by the Go catalog"
        if docs is None:
            return "no Go page snapshot yet (no monthly limit)"
        lim = docs.body["plans"].get(self.plan or "", {}).get(model)
        if lim is None:
            return f"no monthly limit under plan {self.plan}"
        peak = docs.body["peak"].get(model)
        return GoModel(
            cost=tuple((t["above_tokens"], _row(t)) for t in row["cost"]),
            peak=_row(peak) if peak else None,
            peak_hours_utc=tuple((h[0], h[1]) for h in docs.body["peak_hours_utc"]),
            peak_weekdays=frozenset(WEEKDAYS[d] for d in docs.body["peak_weekdays"]),
            monthly_limit=None if lim == "unlimited" else float(lim),
            shares=dict(docs.body["window_shares"]),
        )

    def retry_at(self, now: float, fallback_s: float) -> float:
        """When a `not-in-catalog` verdict may change: the next scheduled refresh — `refresh_s` after
        the leader's last attempt (the store's record, so a follower answers the same), or, before one is
        recorded, after the stored snapshot this process serves (startup_delay) — else `fallback_s`."""
        anchor = max(self.last_attempt.values(), default=self.served_from)
        if anchor is not None and self.refresh_s > 0 and anchor + self.refresh_s > now:
            return anchor + self.refresh_s
        return now + fallback_s  # none scheduled, or the scheduled one is already due (a restart past the interval)

    def plan_fee(self) -> float | None:
        """The policy plan's monthly fee from the docs snapshot's Plan table (GW-MODEL-TIERS: the Go
        rail's price divides it). None = no docs snapshot, or one written before the table was read."""
        docs = self.snapshots.get("docs")
        if docs is None or self.plan is None:
            return None
        fee = (docs.body.get("plan_fees") or {}).get(self.plan)
        return float(fee) if isinstance(fee, (int, float)) else None

    def list_prices(self) -> dict | None:
        """The subscription list prices the config snapshot keeps (`{provider: {id: {in, out}}}`, GW-MODEL-TIERS
        §The list price). None = no config snapshot; {} = a snapshot with none."""
        cfg = self.snapshots.get("config")
        return None if cfg is None else dict(cfg.body.get("list_prices") or {})

    def listed(self) -> list[str]:
        """The config snapshot's listed wire ids ([] = no snapshot)."""
        cfg = self.snapshots.get("config")
        return sorted(cfg.body["models"]) if cfg else []

    def monthly_limit(self, model: str) -> float | str | None:
        """The plan's monthly limit for a WIRE model id: usd, "unlimited", or None (no row)."""
        docs = self.snapshots.get("docs")
        if docs is None or self.plan is None:
            return None
        return docs.body["plans"].get(self.plan, {}).get(model)

    def missing(self, source: str) -> list[str]:
        """Policy Go models the source's snapshot does not cover (config: not listed; docs: no
        monthly-limit row under the policy's plan). [] when the source has no snapshot."""
        snap = self.snapshots.get(source)
        if snap is None:
            return []
        if source == "config":
            return [m for m in self.policy_models if m not in snap.body["models"]]
        return [m for m in self.policy_models if self.monthly_limit(m) is None]

    def view(self, pricing: dict | None = None) -> dict:
        """`GET /catalog/opencode`; `pricing` = the Go rail's price per model (capacity.go_pricing —
        the plan fee over what the plan bought; the app hands it in, this leg holds no ledger)."""
        now = self.clock()
        snaps, outcomes, attempts = self.snapshots, self.last_outcome, self.last_attempt
        cfg, docs = snaps.get("config"), snaps.get("docs")
        listed = cfg.body["models"] if cfg else {}
        plan_rows = docs.body["plans"].get(self.plan, {}) if docs and self.plan else {}
        shares = docs.body["window_shares"] if docs else {}
        models = {}
        for mid in sorted(set(listed) | set(plan_rows)):
            row = listed.get(mid)
            lim = plan_rows.get(mid)
            models[mid] = {
                "listed": row is not None,
                "family": row["family"] if row else None,
                "tools": row["tools"] if row else None,
                "context": row["context"] if row else None,
                "output": row["output"] if row else None,
                "cost": row["cost"] if row else [],
                "peak": docs.body["peak"].get(mid) if docs else None,
                "bonus": docs.body["bonus"].get(mid) if docs else None,
                "promotion": docs.body.get("promotion", {}).get(mid) if docs else None,
                "monthly_limit_usd": lim,
                "windows_usd": ({w: round(lim * s, 6) for w, s in shares.items()} if isinstance(lim, float) else None),
            }
        return {
            "plan": self.plan,
            "plan_fee_usd_month": self.plan_fee(),
            "pricing": pricing if pricing is not None else {"fee_usd_month": None, "draw_30d_usd": 0.0, "models": {}},
            "sources": {s: {"fetched_at": iso(snaps[s].fetched_at) if s in snaps else None,
                            "age_s": round(now - snaps[s].fetched_at, 3) if s in snaps else None,
                            "models": snaps[s].models if s in snaps else 0,
                            "last_outcome": outcomes.get(s),
                            "last_attempt_at": iso(attempts.get(s))} for s in SOURCES},
            "peak_hours_utc": docs.body["peak_hours_utc"] if docs else [],
            "peak_weekdays": docs.body["peak_weekdays"] if docs else [],
            "window_shares": shares,
            "models": models,
            "policy_models": {m: {"listed": m in listed, "monthly_limit_usd": plan_rows.get(m)} for m in self.policy_models},
        }

    def render(self, leader: bool = True) -> list[str]:
        """The `gateway_go_catalog_*` families (GW-CATALOG-GO; declared in metrics.schema.json). The gauges are
        store-derived and render on the leader only; the counters are this process's and render on every pod
        (GW-METRICS §Store-derived gauges come from the leader: the leader's, counters: every pod's)."""
        now = self.clock()
        out: list[str] = []
        if leader:
            snaps, outcomes = self.snapshots, self.last_outcome
            out += ["# HELP gateway_go_catalog_age_seconds Seconds since the source's last good snapshot was fetched (absent: no snapshot yet).",
                    "# TYPE gateway_go_catalog_age_seconds gauge"]
            out += [f'gateway_go_catalog_age_seconds{{source="{s}"}} {now - snaps[s].fetched_at:.0f}' for s in SOURCES if s in snaps]
            out += ["# HELP gateway_go_catalog_models Models in the source's last good snapshot (0: none yet).",
                    "# TYPE gateway_go_catalog_models gauge"]
            out += [f'gateway_go_catalog_models{{source="{s}"}} {snaps[s].models if s in snaps else 0}' for s in SOURCES]
            out += ["# HELP gateway_go_catalog_last_outcome 1 for the outcome of the source's latest refresh attempt, 0 for the others.",
                    "# TYPE gateway_go_catalog_last_outcome gauge"]
            out += [f'gateway_go_catalog_last_outcome{{source="{s}",outcome="{o}"}} {1 if outcomes.get(s) == o else 0}'
                    for s in SOURCES for o in OUTCOMES]
            out += ["# HELP gateway_go_catalog_policy_models_missing Policy Go models the source's snapshot does not cover (absent: no snapshot yet).",
                    "# TYPE gateway_go_catalog_policy_models_missing gauge"]
            out += [f'gateway_go_catalog_policy_models_missing{{source="{s}"}} {len(self.missing(s))}' for s in SOURCES if s in snaps]
        out += ["# HELP gateway_go_catalog_refresh_total Refresh attempts by source and outcome.",
                "# TYPE gateway_go_catalog_refresh_total counter"]
        out += [f'gateway_go_catalog_refresh_total{{source="{s}",outcome="{o}"}} {self.refreshes[(s, o)]}'
                for s in SOURCES for o in OUTCOMES]
        out += ["# HELP gateway_go_catalog_models_dropped_total Listed models the refreshes dropped (#2933: a dialect this parser does not know, drop-and-count), by reason.",
                "# TYPE gateway_go_catalog_models_dropped_total counter"]
        out += [f'gateway_go_catalog_models_dropped_total{{source="{s}",reason="{r}"}} {self.dropped[(s, r)]}'
                for s in SOURCES for r in DROPPED_REASONS]
        return out
