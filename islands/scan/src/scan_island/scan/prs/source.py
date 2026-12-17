"""The source issue of a pull request, and the holds of a pull request's unit that read the facts file or that issue.

`hold` is called by the `changes-requested` and the `merge-conflict` entry (specs/scan-decision.md §SCAN-CLAUSE-PR)
for a pull request whose `unit` line the entry would print: it tests the facts file's `pr_session_pods` for the pull
request's own item session first (and then makes no read), else makes the pull read, takes the source issue from the
body, tests the facts file's two lists and then — only when neither lists the issue — makes the source issue read,
and answers the `report` line that replaces the unit, or None. Writes nothing.
"""

from __future__ import annotations

import re

from ... import renovate
from ...strict import Nullable
from ..__main__ import FACTS_SHAPE as ISSUE_FACTS_SHAPE

PULL_BODY = {"body": Nullable(str)}
SOURCE_ISSUE = {"state": str, "labels": [{"name": str}]}
FACTS_SHAPE = {**ISSUE_FACTS_SHAPE, "pr_session_pods": [int]}  # the two PR entries also require the pull requests' own sessions
LINK = re.compile(r"(?im)(?<![a-z])(?:implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#([0-9]+)|^[ \t]*issue:[ \t]*#([0-9]+)")


def source_issue(body: str | None) -> int | None:
    """The issue of the first strong link in the body (`snapshot.strongly_links` words, or the `Issue: #<n>` trailer); None without one."""
    m = LINK.search(body or "")
    return None if m is None else int(m[1] or m[2])


def hold(repo: str, n: int, clause: str, facts: dict) -> str | None:
    """The `report` line that replaces the unit of pull request `n` (None: no hold); raises `LookupError(<what>)` when the pull read or the source issue read is unreadable."""
    return find(repo, n, clause, facts)[0]


def find(repo: str, n: int, clause: str, facts: dict) -> tuple[str | None, int | None]:
    """`hold`'s line and the source issue the body names (None without one, or when the pull request's own session holds)."""
    if n in facts["pr_session_pods"]:
        return f"report {clause}-session-in-flight {repo}#{n} item=pr-{n}", None
    pull = renovate.read("api", f"repos/{repo}/pulls/{n}", shape=PULL_BODY)
    if pull is None:
        raise LookupError("the pull read")
    issue = source_issue(pull["body"])
    if issue is None:
        return None, None
    if issue in facts["live_workers"]:
        return f"report {clause}-worker-live {repo}#{n} source=#{issue}", issue
    if issue in facts["session_pods"]:
        return f"report {clause}-session-in-flight {repo}#{n} source=#{issue}", issue
    read = renovate.read("api", f"repos/{repo}/issues/{issue}", shape=SOURCE_ISSUE)
    if read is None:
        raise LookupError(f"the source issue read of #{issue}")
    if read["state"] == "open" and "agent/blocked" in {label["name"] for label in read["labels"]}:
        return f"report {clause}-source-blocked {repo}#{n} source=#{issue}", issue
    return None, issue
