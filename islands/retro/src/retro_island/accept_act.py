"""RETRO-ACCEPT-QUEUE (specs/findings.md): the acceptance act for one finding — find or file, receipt, bind, queue.

Reads and writes nothing itself: every read and write goes through the port `gh` the caller gives, and the
receipts through `save`. The decisions are `accept_queue`'s (`plan`, `filing_parent`, `queue_labels`) and the
reconciliation is `findings_reconcile.reconcile`. Same order of writes as `apply` of the old member
`agents/retro_queue.py`.
"""

from __future__ import annotations

from retro_island.accept_queue import AcceptRefused, filing_parent, plan, queue_labels
from retro_island.findings_reconcile import reconcile


def marker(finding_id: str) -> str:
    return "<!-- retro-finding:" + finding_id + " -->"


def act(finding_id: str, related_work: list[str], decision: dict | None, receipts: dict, batch_url: str | None, gh, block, save, now: str) -> dict:
    answer = {"plan": None, "writes": [], "canonical_issue": None, "parent": None, "error": None}
    d = dict(decision or {})
    if finding_id in receipts:
        d["canonical_issue"] = receipts[finding_id]

    def replan():
        reconciliation = reconcile(related_work, d, gh.read, now)
        return plan(finding_id, d, reconciliation, block), reconciliation

    try:
        first, reconciliation = replan()
        answer["plan"] = first
        if first["action"] == "skip":
            return answer
        if d.get("issue"):
            batch = gh.read(batch_url) if batch_url and not d.get("origin_issue") else None
            parent = filing_parent(d, batch_url, batch)
            if first["action"] == "create-and-queue":
                found = gh.marked(first["repo"], marker(finding_id))
                if len(found) > 1:
                    raise AcceptRefused("duplicate finding issues require disposition")
                if found:
                    url = found[0]
                else:
                    url = gh.create(first["repo"], first["title"], first["body"] + "\n\n" + marker(finding_id), first["labels"])
                    answer["writes"].append("create")
                save({**receipts, finding_id: url})
                answer["writes"].append("receipt")
                d["canonical_issue"] = url
            answer["canonical_issue"] = d["canonical_issue"]
            if d["canonical_issue"] not in gh.children(parent):
                gh.bind(parent, d["canonical_issue"])
                answer["writes"].append("bind")
                answer["parent"] = parent
            second, reconciliation = replan()
            if second["action"] != "queue":
                return answer
        answer["canonical_issue"] = d["canonical_issue"]
        issue = reconciliation["work"][d["canonical_issue"]]
        labels = queue_labels(issue["state"], issue["labels"], block(issue.get("body") or "").get("Touches"))
        if labels:
            gh.label(d["canonical_issue"], labels)
            answer["writes"].append("labels")
    except AcceptRefused as e:
        answer["error"] = str(e)
    return answer
