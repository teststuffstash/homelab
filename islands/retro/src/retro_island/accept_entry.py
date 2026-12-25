"""RETRO-ACCEPT-QUEUE (specs/findings.md): one run of `accept` over a series' store — merge the decisions, plan every finding, and with `apply` run the act on each.

Reads and writes nothing itself: the store is the `store` the caller gives (`get(key, default)`, `put(key, value)`) and GitHub is the port `gh`.
"""

from __future__ import annotations

from retro_island.accept_act import act
from retro_island.accept_queue import AcceptRefused, plan
from retro_island.findings_reconcile import ReconcileRefused, reconcile


_ABSENT = object()


def _finding(f) -> bool:
    return isinstance(f, dict) and isinstance(f.get("id"), str) and isinstance(f.get("related_work"), list) and all(isinstance(u, str) for u in f["related_work"])


def _findings(state) -> list:
    if state is _ABSENT:
        return []
    findings = state.get("findings") if isinstance(state, dict) else None
    if not isinstance(findings, list) or not all(_finding(f) for f in findings):
        raise ValueError("the finding state is not an object whose findings each hold a text id and a list of related_work texts")
    return findings


def _object(value, name: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"the stored {name} is not a JSON object")
    return dict(value)


def accept(series: str, given: dict, store, gh, block, batch_url: str | None, apply: bool, now: str) -> dict:
    answer = {"plan": None, "writes": [], "error": None}
    state = store.get(series + "/findings.json", _ABSENT)
    stored = store.get(series + "/decisions.json", {})
    held = store.get(series + "/acceptance-receipts.json", {})
    findings = _findings(state)
    decisions = _object(stored, "decisions.json")
    decisions.update(given)
    receipts = _object(held, "acceptance-receipts.json")

    def lay():
        for key in receipts:
            if key not in decisions:
                continue
            if not isinstance(decisions[key], dict):  # `null` included: the reconciliation reads it as `{}`
                raise AcceptRefused("decision must be an object")
            decisions[key] = {**decisions[key], "canonical_issue": receipts[key]}

    def save(values):
        nonlocal receipts
        store.put(series + "/acceptance-receipts.json", values)
        receipts = dict(values)

    try:
        ids = {f["id"] for f in findings}
        if any(key not in ids for key in decisions):
            raise AcceptRefused("decision IDs must name existing findings")
        lay()
        answer["plan"] = [plan(f["id"], decisions.get(f["id"]), reconcile(f["related_work"], decisions.get(f["id"]), gh.read, now), block) for f in findings]
        if not apply:
            return answer
        for entry, f in zip(answer["plan"], findings):
            d = decisions.get(f["id"])
            if entry["action"] == "create-and-queue" and not (d or {}).get("origin_issue") and not batch_url:
                raise AcceptRefused("new findings require a --batch or origin_issue before filing")
        store.put(series + "/decisions.json", decisions)
        answer["writes"].append("decisions")
        for f in findings:
            result = act(f["id"], f["related_work"], decisions.get(f["id"]), receipts, batch_url, gh, block, save, now)
            answer["writes"].extend(f["id"] + " " + w for w in result["writes"])
            if result["error"] is not None:
                raise AcceptRefused(result["error"])
        lay()
        store.put(series + "/decisions.json", decisions)
        answer["writes"].append("decisions")
        store.put(series + "/acceptance.json", {"checked_at": now, "actions": answer["plan"], "receipts": receipts})
        answer["writes"].append("acceptance")
        return answer
    except (AcceptRefused, ReconcileRefused) as e:
        answer["error"] = str(e)
        return answer
