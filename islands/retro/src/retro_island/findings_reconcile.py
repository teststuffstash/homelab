"""RETRO-FINDINGS-RECONCILE (specs/findings.md): one finding's disposition from the seat's decision and the
reads of its URLs. Standard library only; it writes nothing and makes no read of its own — the caller gives
`fetch`."""

from __future__ import annotations

import json
import re
from datetime import datetime

_REF = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/(issues|pull)/([0-9]+)")


class ReconcileRefused(ValueError):
    """The decision cannot be reconciled."""


def api_path(url: str) -> str:
    m = _REF.fullmatch(url) if isinstance(url, str) else None
    if m is None:
        raise ReconcileRefused("not a canonical GitHub reference")
    kind = "pulls" if m.group(2) == "pull" else "issues"
    return f"/repos/{m.group(1)}/{kind}/{m.group(3)}"


def read_answer(status: int | None, body: str | None) -> dict:
    if status is None or body is None:
        return {"error": "no answer"}
    if status != 200:
        return {"error": f"status {status}"}
    try:
        data = json.loads(body)
    except ValueError:
        return {"error": "no state"}
    if not isinstance(data, dict) or data.get("state") not in ("open", "closed"):
        return {"error": "no state"}
    return {
        "state": data["state"],
        "merged_at": data.get("merged_at"),
        "updated_at": data.get("updated_at"),
        "labels": [label["name"] for label in data.get("labels", [])],
    }


def _canonical(value: object, kinds: tuple[str, ...] = ("issues", "pull")) -> bool:
    m = _REF.fullmatch(value) if isinstance(value, str) else None
    return m is not None and m.group(2) in kinds


def _instant(value: object) -> datetime | None:
    """The instant an ISO 8601 date and time with a UTC offset names, else None."""
    if not isinstance(value, str) or "T" not in value:  # `fromisoformat` takes any separator, and a date alone
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return at if at.utcoffset() is not None else None


def _merged_after(merged_at: str | None, accepted_at: datetime | None) -> bool:
    """A merge holds an acceptance back unless both name instants and the merge is not the later one."""
    if not merged_at:
        return False
    merged = _instant(merged_at)
    return accepted_at is None or merged is None or merged > accepted_at


def reconcile(related_work: list[str], decision: dict | None, fetch, now: str) -> dict:
    if decision is None:
        decision = {}
    if not isinstance(decision, dict):
        raise ReconcileRefused("decision must be an object")
    evidence = decision.get("evidence", [])
    if not isinstance(evidence, list) or not all(isinstance(e, str) and e.startswith("https://") for e in evidence):
        raise ReconcileRefused("decision evidence must be URLs")
    matched = decision.get("matched_work", [])
    if not isinstance(matched, list) or not all(_canonical(m) for m in matched):
        raise ReconcileRefused("matched_work must contain canonical GitHub references")
    canonical = decision.get("canonical_issue")
    if canonical is not None and not _canonical(canonical, ("issues",)):
        raise ReconcileRefused("canonical_issue must be a GitHub issue URL")

    urls = set(related_work) | set(matched)
    if canonical is not None:
        urls.add(canonical)
    work = {url: fetch(url) for url in sorted(urls)}

    requested = decision.get("disposition")
    reads = [work[u] for u in matched]
    if requested in ("verified", "disproved") and evidence:
        disposition, reason = requested, "the decision says so, with evidence"
    elif any("error" in r for r in reads):
        disposition, reason = "insufficient_evidence", "matched work could not be read"
    elif matched and evidence:
        if any(r.get("merged_at") is not None for r in reads):
            disposition, reason = "implemented_unverified", "a matched pull request merged"
        elif any(r.get("state") == "open" for r in reads):
            disposition, reason = "covered_by_existing_work", "matched work is open"
        else:
            disposition, reason = "insufficient_evidence", "matched work closed without a merge"
    elif requested == "new_work_needed" and evidence:
        accepted_at = _instant(decision.get("accepted_at"))
        if any(_merged_after(work[u].get("merged_at"), accepted_at) for u in related_work):
            disposition, reason = "insufficient_evidence", "a related pull request merged after acceptance"
        else:
            disposition, reason = "new_work_needed", "the decision asks for new work, with evidence"
    else:
        disposition, reason = "insufficient_evidence", "no decision with evidence decides it"

    accepted = bool(decision.get("accepted_by") and decision.get("accepted_at") and canonical and evidence)
    queue_prepared = (
        disposition == "new_work_needed"
        and accepted
        and work[canonical].get("state") == "open"
        and not any("error" in r for r in work.values())
    )
    return {
        "checked_at": now,
        "disposition": disposition,
        "reason": reason,
        "evidence": list(evidence),
        "work": work,
        "accepted": accepted,
        "canonical_issue": canonical,
        "queue_prepared": queue_prepared,
        "queue_action": "recheck immediately before queueing" if queue_prepared else None,
    }
