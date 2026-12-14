"""The source issue of a pull request, and the holds of a pull request's unit that read the facts file.

`hold` is called by the `changes-requested` and the `merge-conflict` entry (specs/scan-decision.md §SCAN-CLAUSE-PR)
for a pull request whose `unit` line the entry would print: it makes the pull read, takes the source issue from the
body, and answers the `report` line that replaces the unit, or None. Writes nothing.
"""

from __future__ import annotations

import re

from ... import renovate
from ...strict import Nullable

PULL_BODY = {"body": Nullable(str)}
LINK = re.compile(r"(?im)(?<![a-z])(?:implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#([0-9]+)|^[ \t]*issue:[ \t]*#([0-9]+)")


def source_issue(body: str | None) -> int | None:
    """The issue of the first strong link in the body (`snapshot.strongly_links` words, or the `Issue: #<n>` trailer); None without one."""
    m = LINK.search(body or "")
    return None if m is None else int(m[1] or m[2])


def hold(repo: str, n: int, clause: str, facts: dict) -> str | None:
    """The `report` line that replaces the unit of pull request `n` (None: no hold); raises `LookupError(<what>)` when the pull read is unreadable."""
    pull = renovate.read("api", f"repos/{repo}/pulls/{n}", shape=PULL_BODY)
    if pull is None:
        raise LookupError("the pull read")
    issue = source_issue(pull["body"])
    if issue is None:
        return None
    if issue in facts["live_workers"]:
        return f"report {clause}-worker-live {repo}#{n} source=#{issue}"
    if issue in facts["session_pods"]:
        return f"report {clause}-session-in-flight {repo}#{n} source=#{issue}"
    return None
