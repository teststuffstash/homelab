"""GW-MODEL-VERSION (specs/endpoints/catalog-anthropic.md): the policy names a Claude *family* (`claude/<family>`);
a session runs one *version* of it, and the gateway names that version at admission.

A family's versions are the `anthropic/claude-<family>-<version>` ids among the ids the tier derivation joins to
(the benched set the store holds, and the manual rows where a file is mounted), newest first. The exact id the
session is given is the id without its vendor and with the dot written as `-` (`anthropic/claude-<family>-5.6` →
`claude-<family>-5-6`). One rule, no table. `GET /catalog/anthropic` shows each family's versions and who did not run
the one dispatched.
"""

from __future__ import annotations

import re

from starlette.requests import Request
from starlette.responses import JSONResponse

from .store import iso
from .tiers import ALIAS_PREFIX, ALIAS_VENDOR

_NUMBER = re.compile(r"\d+(?:\.\d+)?")  # a version is one number, or two joined by a dot
_NAMED = re.compile(r"(\d+)(?:-(\d{1,2}))?(?:-\d{8})?")  # a request's version: `5-6`, `6`, either with `-YYYYMMDD`


def family_of(policy_id: str) -> str | None:
    return policy_id[len(ALIAS_PREFIX):] if policy_id.startswith(ALIAS_PREFIX) and len(policy_id) > len(ALIAS_PREFIX) else None


def exact_id(aa_id: str) -> str:
    """`anthropic/claude-<family>-5.6` → `claude-<family>-5-6` (the spelling the list price already uses)."""
    return aa_id.partition("/")[2].replace(".", "-")


def versions_of(family: str, aa_ids) -> list[tuple[str, str]]:
    """The family's versions among `aa_ids`, newest first: (exact id, benchmark row id). Ordered by number."""
    prefix = f"{ALIAS_VENDOR}/claude-{family}-"
    found: list[tuple[tuple[int, ...], str]] = []
    for aa in set(aa_ids):
        if aa.startswith(prefix) and _NUMBER.fullmatch(aa[len(prefix):]):
            found.append((tuple(int(x) for x in aa[len(prefix):].split(".")), aa))
    found.sort(reverse=True)
    return [(exact_id(aa), aa) for _, aa in found]


def named_version(family: str, asked: object) -> str | None:
    """The exact id (no date) a request's `model` names a version of `family` as; None for a bare alias or another family."""
    prefix = f"claude-{family}-"
    if not isinstance(asked, str) or not asked.startswith(prefix):
        return None
    m = _NAMED.fullmatch(asked[len(prefix):])
    if m is None:
        return None
    return prefix + (f"{m.group(1)}-{m.group(2)}" if m.group(2) else m.group(1))


_CLI = re.compile(r"claude-cli/(\S{1,64})(?!\S)")  # the bound keeps the store's key (`cli_seen`) small


def cli_version(user_agent: str | None) -> str | None:
    """GW-MODEL-REFUSAL: the Claude Code version a request's `User-Agent` names (`claude-cli/<version>`), else None —
    a version over 64 characters included ⚖."""
    m = _CLI.match(user_agent or "")
    return m.group(1) if m else None


def _ended(hold: dict, seen: dict[str, float], now: float, ttl: float) -> bool:
    """A hold ends when another Claude Code version was seen since it began and the refusing one's last request is `ttl` old."""
    c = hold["cli_version"]
    if not any(at > hold["since"] for k, at in seen.items() if k != c):
        return False
    last = seen.get(c, hold["since"]) if c is not None else hold["since"]
    return now - last >= ttl


def active_holds(store, now: float, ttl: float) -> dict[str, dict]:
    """The versions held now, {version: {cli_version, since}}; the holds that ended are dropped from the store."""
    holds = store.held_versions()
    if not holds:
        return {}
    seen = store.cli_seen()
    for v in [v for v, h in holds.items() if _ended(h, seen, now, ttl)]:
        store.unhold_version(v)
        del holds[v]
    return holds


def dispatch_version(versions: list[tuple[str, str]], holds: dict[str, dict]) -> str | None:
    """The newest version that is not held; None when every one is (the bare alias)."""
    return next((i for i, _ in versions if i not in holds), None)


def observe(store, row, ran: str, status: int, cli: str | None, now: float, ttl: float) -> None:
    """One relayed answer on the session's family that names version `ran`: a 2xx rescues the ride and ends a hold
    the same Claude Code made; a 404 on the dispatched version holds it."""
    if 200 <= status < 300:
        store.set_refused_ok(row.id)
        h = store.held_versions().get(ran)
        if h is not None and cli is not None and h["cli_version"] == cli:
            store.unhold_version(ran)
    elif status == 404 and row.version == ran:
        store.set_refused(row.id, now)
        active_holds(store, now, ttl)  # an ended hold on it is gone before this one is placed
        store.hold_version(ran, cli, now)


def families(policy) -> list[str]:
    """The policy ids a list of `rails.anthropic.models` names, sorted."""
    rail = policy.rails.get("anthropic")
    ids = {pid for lst in (rail.models.values() if rail else ()) for pid in lst if family_of(pid)}
    return sorted(ids)


def not_run(store, policy) -> dict[str, list[dict]]:
    """Per policy id: who did not run what was dispatched. A (caller, role)'s latest judged session decides."""
    side = set(policy.rails["anthropic"].side_models) if "anthropic" in policy.rails else set()
    latest: dict[tuple, tuple[str, str]] = {}
    for caller, role, model, version, ran in store.version_runs():
        if model in side:
            continue
        latest[(model, caller, role)] = (version, ran)
    out: dict[str, list[dict]] = {}
    for (model, caller, role), (version, ran) in latest.items():
        if ran != version:
            out.setdefault(model, []).append({"caller": caller, "role": role, "id": ran})
    return out


def view(svc) -> dict:
    td = svc.tier_derivation
    runs = not_run(svc.store, svc.policy)
    holds = active_holds(svc.store, svc.clock(), svc.policy.session_ttl_s)
    rows = []
    for pid in families(svc.policy):
        vs = td.versions(pid) if td is not None else []
        rows.append({"policy_id": pid, "dispatches": dispatch_version(vs, holds) or pid[len(ALIAS_PREFIX):],
                     "versions": [{"id": i, "aa_id": a, "held": ({"cli_version": holds[i]["cli_version"], "since": iso(holds[i]["since"])}
                                                                 if i in holds else None)} for i, a in vs],
                     "not_run": runs.get(pid, [])})
    return {"families": rows}


async def catalog_anthropic(request: Request) -> JSONResponse:
    """GW-MODEL-VERSION's read-only view: no upstream read, no credential asked, none returned."""
    return JSONResponse(view(request.app.state.sessions))
