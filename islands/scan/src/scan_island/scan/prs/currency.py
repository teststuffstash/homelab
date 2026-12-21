"""The currency gate of a pull request's unit (specs/scan-decision.md §SCAN-CLAUSE-PR; the rule is §SCAN-CLAUSE-DEBOUNCE).

`hold` is called by the `merge-conflict` entry for a pull request whose `unit` line the entry would print and that no
hold on its source issue and no `blocked-on:` marker replaced. It takes the newest `state-fp:<clause>:<hash>` marker of
the entry's clause from the comments the entry read (the island's one marker grammar, `grammar.state_fps`); with one, it
makes the check runs read and the status read of the pull request's head, computes the state fingerprint, and answers
the `report` line that replaces the unit when the two are equal, or None. Writes nothing. The `merge-conflict` entry's
fingerprint is `fingerprint` (the head commit and every check); the `unarmed-major` entry's is `unarmed_fingerprint`
(the old member's text: the content id, the settled checks that did not pass, the verdict), which also reads the
pull request's files page by page.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable

from ... import renovate
from ...grammar import state_fps
from ...strict import Nullable

REVIEWS = [{"state": str, "submittedAt": str}]
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")
# What the `unarmed-major` fingerprint reads of the check runs and the status of the head: the times too (specs/scan-decision.md §SCAN-CLAUSE-PR).
TIMED_RUNS = {"check_runs": [{"name": str, "status": str, "conclusion": Nullable(str), "started_at": Nullable(str)}]}
TIMED_STATUS = {"statuses": [{"context": str, "state": str, "created_at": str}]}
FILES_PAGE = 100
UNCOUNTED = {"PENDING", "SUCCESS", "SKIPPED", "NEUTRAL"}
SENTINEL = "management-sentinel"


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


def content_id(repo: str, n: int) -> str | None:
    """The changed files' `<filename>@<sha>@<status>`, sorted and joined by `,`, read page by page; None when a page fails, a file has no `sha` or an empty one, or no file is read."""
    files: list[dict] = []
    page = 1
    while True:
        read = renovate.read("api", f"repos/{repo}/pulls/{n}/files?per_page={FILES_PAGE}&page={page}", shape=[{"filename": str}])
        if read is None:
            return None
        files += read
        if len(read) < FILES_PAGE:
            break
        page += 1
    if not files or any(not f.get("sha") for f in files):
        return None
    return ",".join(sorted(f"{f['filename']}@{f['sha']}@{f.get('status') or ''}" for f in files))


def unarmed_fingerprint(repo: str, pr: dict) -> str:
    """The `unarmed-major` entry's state fingerprint, 12 hex characters (the old member's text, `STATE_FP_JQ_UNARMED`); raises `LookupError(<what>)` when the check runs read or the status read is unreadable."""
    oid = pr["headRefOid"]
    runs = renovate.read("api", f"repos/{repo}/commits/{oid}/check-runs?per_page=100", shape=TIMED_RUNS)
    if runs is None:
        raise LookupError("the check runs read")
    statuses = renovate.read("api", f"repos/{repo}/commits/{oid}/status", shape=TIMED_STATUS)
    if statuses is None:
        raise LookupError("the status read")
    settled = [(r["name"], r["conclusion"].upper(), r["started_at"] or "") for r in runs["check_runs"] if r["conclusion"] is not None]
    settled += [(s["context"], s["state"].upper(), s["created_at"]) for s in statuses["statuses"]]
    checks = [f"{name}={state}" + (f"@{at}" if name == SENTINEL else "") for name, state, at in settled if state not in UNCOUNTED]
    content = content_id(repo, pr["number"])
    head = f"content={content}" if content else f"head={oid}"
    verdict = max((r["submittedAt"] for r in pr["reviews"] if r["state"] in VERDICTS), default="")
    state = f"{head}|review={pr['reviewDecision'] or 'NONE'}|checks={','.join(sorted(checks))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def hold(repo: str, pr: dict, clause: str, comments: list, fp: Callable[[str, dict], str] = fingerprint) -> str | None:
    """The `report` line that replaces the unit of the pull request (None: no hold); `fp` is the clause's fingerprint function."""
    recorded = [m["hash"] for m in state_fps([c["body"] or "" for c in comments]) if m["clause"] == clause]
    if not recorded:
        return None
    current = fp(repo, pr)
    return f"report {clause}-debounced {repo}#{pr['number']} {current}" if recorded[-1] == current else None
