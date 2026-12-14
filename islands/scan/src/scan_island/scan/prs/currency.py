"""The currency gate of a pull request's unit (specs/scan-decision.md §SCAN-CLAUSE-PR; the rule is §SCAN-CLAUSE-DEBOUNCE).

`hold` is called by the `merge-conflict` entry for a pull request whose `unit` line the entry would print and that no
hold on its source issue and no `blocked-on:` marker replaced. It takes the newest `state-fp:<clause>:<hash>` marker of
the entry's clause from the comments the entry read (the island's one marker grammar, `grammar.state_fps`); with one, it
makes the check runs read and the status read of the pull request's head, computes the state fingerprint, and answers
the `report` line that replaces the unit when the two are equal, or None. Writes nothing.
"""

from __future__ import annotations

import hashlib

from ... import renovate
from ...grammar import state_fps

REVIEWS = [{"state": str, "submittedAt": str}]
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")


def fingerprint(repo: str, pr: dict) -> str:
    """The state fingerprint of an open-list entry, 12 hex characters; raises `LookupError(<what>)` when a read of its head's checks is unreadable."""
    oid = pr["headRefOid"]
    runs = renovate.read("api", f"repos/{repo}/commits/{oid}/check-runs?per_page=100", shape=renovate.CHECK_RUNS_READ)
    if runs is None:
        raise LookupError("the check runs read")
    statuses = renovate.read("api", f"repos/{repo}/commits/{oid}/status", shape=renovate.STATUS_READ)
    if statuses is None:
        raise LookupError("the status read")
    checks = [f"{r['name']}={'PENDING' if r['conclusion'] is None else r['conclusion'].upper()}" for r in runs["check_runs"]]
    checks += [f"{s['context']}={s['state'].upper()}" for s in statuses["statuses"]]
    verdict = max((r["submittedAt"] for r in pr["reviews"] if r["state"] in VERDICTS), default="")
    state = f"head={oid}|review={pr['reviewDecision']}|checks={','.join(sorted(checks))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def hold(repo: str, pr: dict, clause: str, comments: list) -> str | None:
    """The `report` line that replaces the unit of the pull request (None: no hold)."""
    recorded = [m["hash"] for m in state_fps([c["body"] or "" for c in comments]) if m["clause"] == clause]
    if not recorded:
        return None
    current = fingerprint(repo, pr)
    return f"report {clause}-debounced {repo}#{pr['number']} {current}" if recorded[-1] == current else None
