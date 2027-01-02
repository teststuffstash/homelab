"""RETRO-ACCEPT-QUEUE (specs/findings.md): the three decisions of the acceptance act and their order.

Pure: reads nothing and writes nothing. The caller gives the reconciliation (`findings_reconcile.reconcile`),
the machine-block parser `block`, and the canonical issue's state, labels and `Touches`. Sending the GitHub
writes is not here. Same decisions as the old member `agents/retro_queue.py` `plan` and `apply`.
"""

from __future__ import annotations

import re

QUEUE_LABELS = ("agent-fix", "agent/queued")
_ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([0-9]+)")


class AcceptRefused(ValueError):
    """The refusal's text and nothing else."""


def plan(finding_id: str, decision: dict | None, reconciliation: dict, block) -> dict:
    decision = decision or {}

    def skip(reason):
        return {"id": finding_id, "action": "skip", "reason": reason}

    if not decision.get("accepted_by") or not decision.get("accepted_at"):
        return skip("not accepted")
    canonical = decision.get("canonical_issue")
    matched = decision.get("matched_work", [])
    work = reconciliation["work"]
    pr_open = any(u in matched and "/pull/" in u and work[u].get("state") == "open" for u in work)
    open_matched_issue = (
        reconciliation["disposition"] == "covered_by_existing_work"
        and canonical is not None
        and canonical in matched
        and not pr_open
    )
    if reconciliation["disposition"] != "new_work_needed" and not open_matched_issue:
        return skip(reconciliation["reason"])
    if any("error" in r for r in work.values()):
        return skip("a read errored")
    if canonical is not None:
        if work[canonical].get("state") != "open":
            return skip("the canonical issue is closed")
        m = _ISSUE.fullmatch(canonical)
        return {"id": finding_id, "action": "queue", "repo": m.group(1), "number": int(m.group(2))}
    issue = decision.get("issue") or {}
    if not isinstance(issue, dict) or not all(isinstance(issue.get(k), str) and issue[k] for k in ("repo", "title", "body")):
        raise AcceptRefused("accepted new work requires issue repo/title/body")
    fields = block(issue["body"])
    if not fields.get("Touches") or fields.get("Base") != "master":
        raise AcceptRefused("new ordinary work requires machine-block Touches and Base: master")
    labels = issue.get("labels") or []
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels) or not any(label.startswith("task/") for label in labels):
        raise AcceptRefused("new work requires a task/* classification")
    if any(label.startswith("agent/") or label == "task/goal" for label in labels):
        raise AcceptRefused("acceptance cannot manufacture Goal or lifecycle labels")
    return {"id": finding_id, "action": "create-and-queue", "repo": issue["repo"], "title": issue["title"], "body": issue["body"], "labels": list(labels)}


def named_origin(decision: dict) -> str | None:
    """The decision's `origin_issue`; `None` = it names none. A named value that is no issue URL is refused."""
    origin = decision.get("origin_issue")
    if origin is not None and not (isinstance(origin, str) and _ISSUE.fullmatch(origin)):
        raise AcceptRefused("origin_issue must be a GitHub issue URL")
    return origin


def filing_parent(decision: dict, batch_url: str | None, batch: dict | None) -> str:
    origin = named_origin(decision)
    if origin is not None:
        return origin
    if not batch_url:
        raise AcceptRefused("new findings require a --batch or origin_issue before filing")
    if batch is None or batch.get("state") != "open" or not str(batch.get("title") or "").startswith("retro-batch:"):
        raise AcceptRefused("batch must be an open retro-batch container")
    return batch_url


def queue_labels(state: str, labels: list[str], touches: str | None) -> list[str]:
    if state != "open" or any(label.startswith("agent/") for label in labels):
        return []
    if not touches:
        raise AcceptRefused("cannot queue issue without Touches")
    return list(QUEUE_LABELS)


def decide(finding_id, decision, reconciliation, block, apply, issue, batch_url, batch) -> dict:
    answer = {"plan": None, "labels": [], "parent": None, "error": None}
    try:
        answer["plan"] = plan(finding_id, decision, reconciliation, block)
        action = answer["plan"]["action"]
        if apply and action == "queue":
            answer["labels"] = queue_labels(issue["state"], issue["labels"], issue["touches"])
        elif apply and action == "create-and-queue":
            answer["parent"] = filing_parent(decision or {}, batch_url, batch)
    except AcceptRefused as e:
        answer["error"] = str(e)
    return answer
