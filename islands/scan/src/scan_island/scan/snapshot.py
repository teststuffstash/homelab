"""The scan pass's reads: the open issue list and the open pull request list, read strictly.

A list entry that lacks a field the pass reads makes the snapshot unreadable: one warning on standard
error, nothing on standard output, exit 4. No default is substituted.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass

from .. import gh
from ..strict import Nullable, lacking

ISSUE_FIELDS = "number,title,labels,body,createdAt,updatedAt,author"
PR_FIELDS = (
    "number,createdAt,updatedAt,mergeStateStatus,autoMergeRequest,reviewDecision,labels,headRefOid,"
    "latestReviews,baseRefName,reviews,author,headRefName,body,statusCheckRollup"
)
ISSUE_LIMIT = 200
PR_LIMIT = 100

# The fields the pass reads of each entry.
ISSUE_SHAPE = {"number": int, "labels": [{"name": str}]}
PR_SHAPE = {
    "number": int,
    "body": Nullable(str),
    "labels": [{"name": str}],
    "autoMergeRequest": Nullable({}),
    "reviewDecision": str,
    "mergeStateStatus": str,
    "statusCheckRollup": [{}],
}
GREEN = ("SUCCESS", "NEUTRAL", "SKIPPED")


class Unreadable(Exception):
    """A read failed or answered a shape the pass does not accept."""


@dataclass(frozen=True)
class Snapshot:
    repo: str
    issues: list[dict]
    prs: list[dict]


def _list(repo: str, argv: list[str], shape: object, what: str, limit: int) -> list[dict]:
    result = gh.run(*argv)
    if result.returncode:
        tail = result.stderr[-200:].replace("\n", " ").rstrip() or "no stderr"
        raise Unreadable(f"the {what} read failed: {tail}")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise Unreadable(f"the {what} read returned no parseable list") from None
    missing = lacking(data, [shape])
    if missing:
        raise Unreadable(f"the {what} read answered {missing}")
    if len(data) >= limit:
        raise Unreadable(f"the {what} read answered {limit} entries — the limit may have cut it")
    return data


def read(repo: str) -> Snapshot:
    issues = _list(
        repo,
        ["issue", "list", "--repo", repo, "--state", "open", "--limit", str(ISSUE_LIMIT), "--json", ISSUE_FIELDS],
        ISSUE_SHAPE,
        "open issue list",
        ISSUE_LIMIT,
    )
    prs = _list(
        repo,
        ["pr", "list", "--repo", repo, "--state", "open", "--limit", str(PR_LIMIT), "--json", PR_FIELDS],
        PR_SHAPE,
        "open pull request list",
        PR_LIMIT,
    )
    return Snapshot(repo, sorted(issues, key=lambda i: i["number"]), prs)


def read_or_exit(repo: str) -> Snapshot:
    try:
        return read(repo)
    except Unreadable as e:
        print(f"UNREADABLE: {repo} {e}", file=sys.stderr)
        raise SystemExit(4) from None


def label_names(entry: dict) -> set[str]:
    return {label["name"] for label in entry["labels"]}


def strongly_links(pr: dict, n: int) -> bool:
    """The PR's body holds `implements|close[sd]?|fix(e[sd])?|resolve[sd]?`, spaces or tabs, `#<n>` with no digit after it
    (any letter case, not directly after a letter), or a line starting `issue:` then `#<n>` (the `Issue: #<n>` trailer)."""
    body = pr["body"] or ""
    words = rf"(?i)(?<![a-z])(implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#{n}(?![0-9])"
    trailer = rf"(?im)^[ \t]*issue:[ \t]*#{n}(?![0-9])"
    return re.search(words, body) is not None or re.search(trailer, body) is not None


def is_frozen(pr: dict, n: int) -> bool:
    """The PR names `#<n>` at a word boundary, is armed, APPROVED, BEHIND, and every check concluded green."""
    if not re.search(rf"(?<!\w)#{n}\b", pr["body"] or ""):
        return False
    checks_green = all((c.get("conclusion") or c.get("state")) in GREEN for c in pr["statusCheckRollup"])
    return (
        pr["autoMergeRequest"] is not None
        and pr["reviewDecision"] == "APPROVED"
        and pr["mergeStateStatus"] == "BEHIND"
        and checks_green
    )


def has_frozen_pr(issue: dict, snapshot: Snapshot) -> bool:
    """An issue wearing `agent/error` or `agent/blocked` has no frozen PR."""
    if label_names(issue) & {"agent/error", "agent/blocked"}:
        return False
    return any(is_frozen(pr, issue["number"]) for pr in snapshot.prs)
