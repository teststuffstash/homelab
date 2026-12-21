"""RETRO-ACCEPT-QUEUE (specs/findings.md): one run of `accept` over a series' store — merge the decisions, plan every finding, and with `apply` run the act on each.

Reads and writes nothing itself: the store is the `store` the caller gives (`get(key, default)`, `put(key, value)`) and GitHub is the port `gh`.
"""

from __future__ import annotations

from retro_island.accept_act import act
from retro_island.accept_queue import AcceptRefused, plan
from retro_island.findings_reconcile import ReconcileRefused, reconcile


def accept(series: str, given: dict, store, gh, block, batch_url: str | None, apply: bool, now: str) -> dict:
    answer = {"plan": None, "writes": [], "error": None}
    state = store.get(series + "/findings.json", None)
    findings = [] if state is None else state["findings"]
    decisions = dict(store.get(series + "/decisions.json", {}))
    decisions.update(given)
    receipts = dict(store.get(series + "/acceptance-receipts.json", {}))

    def lay():
        for key in receipts:
            if key in decisions:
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
