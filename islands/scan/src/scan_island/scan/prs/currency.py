"""The currency gate of a pull request's unit (specs/scan-decision.md §SCAN-CLAUSE-PR; the rule is §SCAN-CLAUSE-DEBOUNCE).

`hold` is called by the `merge-conflict` entry for a pull request whose `unit` line the entry would print and that no
hold on its source issue and no `blocked-on:` marker replaced. It takes the newest `state-fp:<clause>:<hash>` marker of
the entry's clause from the comments the entry read (the island's one marker grammar, `grammar.state_fps`); with one, it
makes the check runs read and the status read of the pull request's head, computes the state fingerprint, and answers
the `report` line that replaces the unit when the two are equal, or None. Writes nothing. The `merge-conflict` entry's
fingerprint is `fingerprint` (the head commit and every check); the `unarmed-major` entry's is `unarmed_fingerprint`
(the old member's text: the content id, the settled checks that did not pass, the verdict), which also reads the
pull request's files page by page. That entry makes the two reads of the head's checks itself (`checks_read`), once, for
its settle hold — `settling`, the checks in flight that are younger than `SETTLE_S` — and hands them to its fingerprint.
`marker_age` is the age of the newest comment that holds a given marker, which that entry tests against `NOOP_S` for a ride
that changed nothing.
"""

from __future__ import annotations

import calendar
import hashlib
import time
from collections.abc import Callable

from ... import renovate
from ...grammar import state_fps
from ...strict import Nullable

REVIEWS = [{"state": str, "submittedAt": str}]
REVIEWS_BY = [{"author": Nullable({"login": str}), "state": str, "submittedAt": str}]  # the `ci-red` entry also reads who wrote a review
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")
# What the `unarmed-major` fingerprint reads of the check runs and the status of the head: the times too (specs/scan-decision.md §SCAN-CLAUSE-PR).
TIMED_RUNS = {"check_runs": [{"name": str, "status": str, "conclusion": Nullable(str), "started_at": Nullable(str)}]}
TIMED_STATUS = {"statuses": [{"context": str, "state": str, "created_at": str}]}
FILES_PAGE = 100
UNCOUNTED = {"PENDING", "SUCCESS", "SKIPPED", "NEUTRAL"}
SENTINEL = "management-sentinel"
SETTLE_S = 1800  # a check in flight holds an `unarmed-major` unit while it is younger than this, in seconds
NOOP_S = 86400  # an `unarmed-major` ride changed nothing once its marker's comment is this old over an equal fingerprint, in seconds


def fingerprint(repo: str, pr: dict, head: str | None = None) -> str:
    """The state fingerprint of an open-list entry, 12 hex characters; `head` is the commit it names (the entry's `headRefOid` unless given); raises `LookupError(<what>)` when a read of its head's checks is unreadable."""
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
    state = f"head={head or oid}|review={pr['reviewDecision']}|checks={','.join(sorted(checks))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def arbitrate_fingerprint(repo: str, pr: dict) -> str:
    """The `arbitrate` entry's state fingerprint: the glossary's (`fingerprint`, no check's start time) whose `head` is the newest commit that is no
    merge — the PR view of `commits` with the pull-commits read's parents, as the old member folds it (an updater's merge of the base is no state a
    ride reads); the head's own when the view holds no commit that is no merge. Raises `LookupError(<what>)` when a read is unreadable."""
    probe = renovate.commit_probe(repo, pr["number"], "commits", renovate.COMMIT_PROBE)
    if probe is None:
        raise LookupError("the commits read")
    newest = [c["oid"] for c in probe["commits"] if not c["merge"]]
    return fingerprint(repo, pr, newest[-1] if newest else None)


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


def checks_read(repo: str, oid: str) -> tuple[dict, dict]:
    """The check runs read and the status read of the head `oid`, with their times; raises `LookupError(<what>)` when one is unreadable."""
    runs = renovate.read("api", f"repos/{repo}/commits/{oid}/check-runs?per_page=100", shape=TIMED_RUNS)
    if runs is None:
        raise LookupError("the check runs read")
    statuses = renovate.read("api", f"repos/{repo}/commits/{oid}/status", shape=TIMED_STATUS)
    if statuses is None:
        raise LookupError("the status read")
    return runs, statuses


def _seconds(ts: str | None) -> int | None:
    """The time `YYYY-MM-DDThh:mm:ssZ` in seconds; None for a null and for any other text."""
    try:
        return calendar.timegm(time.strptime(ts or "", "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return None


def settling(checks: tuple[dict, dict], now: float) -> int:
    """How many checks of `checks` (the answer of `checks_read`) are in flight and hold at the time `now`, in seconds: a check run whose
    `conclusion` is null, by its `started_at`, and a status whose `state` is `pending`, by its `created_at` — each when that time is
    less than `SETTLE_S` before `now`, or cannot be read."""
    runs, statuses = checks
    times = [r["started_at"] for r in runs["check_runs"] if r["conclusion"] is None]
    times += [s["created_at"] for s in statuses["statuses"] if s["state"].upper() == "PENDING"]
    began = [_seconds(ts) for ts in times]
    return sum(1 for at in began if at is None or now - at < SETTLE_S)


def marker_age(comments: list, clause: str, fp: str, now: float) -> float | None:
    """The age, in seconds at the time `now`, of the newest of `comments` that hold a `state-fp:<clause>:<fp>` marker — by the latest
    `created_at` of theirs that can be read; None when none of them has a time that can be read."""
    at = [_seconds(c["created_at"]) for c in comments if any(m["clause"] == clause and m["hash"] == fp for m in state_fps([c["body"] or ""]))]
    read = [a for a in at if a is not None]
    return now - max(read) if read else None


def unarmed_fingerprint(repo: str, pr: dict, checks: tuple[dict, dict] | None = None) -> str:
    """The `unarmed-major` entry's state fingerprint, 12 hex characters (the old member's text, `STATE_FP_JQ_UNARMED`); `checks` is the answer of
    `checks_read` for the head, read here when the caller gives none; raises `LookupError(<what>)` when the check runs read or the status read is unreadable."""
    oid = pr["headRefOid"]
    runs, statuses = checks or checks_read(repo, oid)
    settled = [(r["name"], r["conclusion"].upper(), r["started_at"] or "") for r in runs["check_runs"] if r["conclusion"] is not None]
    settled += [(s["context"], s["state"].upper(), s["created_at"]) for s in statuses["statuses"]]
    checks = [f"{name}={state}" + (f"@{at}" if name == SENTINEL else "") for name, state, at in settled if state not in UNCOUNTED]
    content = content_id(repo, pr["number"])
    head = f"content={content}" if content else f"head={oid}"
    verdict = max((r["submittedAt"] for r in pr["reviews"] if r["state"] in VERDICTS), default="")
    state = f"{head}|review={pr['reviewDecision'] or 'NONE'}|checks={','.join(sorted(checks))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def is_reviewer(login: str | None) -> bool:
    """The login is the bot reviewer's (`homelab-reviewer`, in the `app/` or `[bot]` forms too)."""
    return (login or "").removeprefix("app/").removesuffix("[bot]").startswith("homelab-reviewer")


def ci_red_fingerprint(pr: dict, checks: tuple[dict, dict]) -> str:
    """The `ci-red` entry's state fingerprint, 12 hex characters; `checks` is the answer of `checks_read` for the head. The text is
    `head=<headRefOid>|review=<reviewDecision>|checks=<name>=<CONCLUSION>@<started_at>,…|verdict=<newest bot review's submittedAt, or empty>`: a check run
    folds its `started_at` (empty when null; `PENDING` while it has no conclusion), a status its `created_at`, names sorted — so a rerun of the same head
    moves it. The verdict is the newest review whose author is the bot reviewer, whatever its state. The `assembly-ci-red` leg's fingerprint is this one
    (`assembly.ci_red_fp`), over the PR view's reviews."""
    runs, statuses = checks
    folded = [f"{r['name']}={'PENDING' if r['conclusion'] is None else r['conclusion'].upper()}@{r['started_at'] or ''}" for r in runs["check_runs"]]
    folded += [f"{s['context']}={s['state'].upper()}@{s['created_at']}" for s in statuses["statuses"]]
    verdict = max((r["submittedAt"] for r in pr["reviews"] if r["author"] is not None and is_reviewer(r["author"]["login"])), default="")
    state = f"head={pr['headRefOid']}|review={pr['reviewDecision']}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def hold(repo: str, pr: dict, clause: str, comments: list, fp: Callable[[str, dict], str] = fingerprint) -> str | None:
    """The `report` line that replaces the unit of the pull request (None: no hold); `fp` is the clause's fingerprint function."""
    recorded = [m["hash"] for m in state_fps([c["body"] or "" for c in comments]) if m["clause"] == clause]
    if not recorded:
        return None
    current = fp(repo, pr)
    return f"report {clause}-debounced {repo}#{pr['number']} {current}" if recorded[-1] == current else None
