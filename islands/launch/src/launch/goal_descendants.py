"""The goal's descendants the budget gate is given — LAUNCH-PREFLIGHT-GOAL-BUDGET,
"The descendants the walk gives" (specs/dispatch.md).

`walk_descendants(goal_key, read)` walks the sub-issues of the goal level by level and answers a
`Descendants`: the descendants in the page's order (by `<o>/<r>`, then by number as a whole number),
each as `goal_children.Descendant` with no ledger entry and with the cap `budget_estimate.child_cap` reserves
for its item, and whether a sub-issue read failed — the
two things `count_children` takes, so the answer feeds the gate unchanged. A failed read of the goal's own sub-issues instead answers a
`deferral` (exit 0 and the page's line) and no descendant: the gate is not called. `read(call)` answers the
parsed JSON body of one sub-issue read (`GET /repos/<owner>/<repo>/issues/<k>/sub_issues?per_page=100`)
together with the text of its `Link` header (None when the answer carries none), as `(body, link)`, and
raises when the call gets no answer. An answer whose `Link` header names a `rel="next"` page is a read
that fails. The module makes no read of its own, reads no environment variable,
prints nothing and ends no process.

Not built here (no row decides them): sending a sub-issue read to GitHub, the ledger.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from launch.budget_estimate import child_cap
from launch.goal_children import Descendant

MAX_LEVELS = 6  # a descendant this many levels below the goal still has its sub-issues read

_KEY = re.compile(r"^([^/#\s]+/[^/#\s]+)#([0-9]+)$")
_URL = re.compile(r"/repos/([^/]+/[^/]+)$")
_NEXT = re.compile(r'<[^>]*>\s*;(?:[^,]*;)?\s*rel\s*=\s*"?(?:[^",]*\s)?next(?:\s[^",]*)?"?')


def sub_issues_call(repo: str, n: int) -> str:
    return f"GET /repos/{repo}/issues/{n}/sub_issues?per_page=100"


@dataclass(frozen=True)
class Deferral:
    """The dispatch defers: the exit code and the stderr line the page gives."""

    rc: int
    line: str


@dataclass(frozen=True)
class Descendants:
    descendants: tuple[Descendant, ...]
    descendant_failed: bool
    deferral: Deferral | None = None  # set when the goal's own sub-issue read failed; the gate is not called


def deferral_of(call: str) -> Deferral:
    return Deferral(
        0,
        f"→ dispatch deferred — goal sub-issues unreadable ({call}), "
        "cannot sum the goal's spend — the next pass retries",
    )


class _ReadFailed(Exception):
    pass


def _whole(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _items(read_answer: Any) -> list[tuple[str, int, bool, frozenset[str], Decimal]]:
    if not isinstance(read_answer, tuple) or len(read_answer) != 2:
        raise _ReadFailed
    answer, link = read_answer
    if link is not None and (not isinstance(link, str) or _NEXT.search(link)):
        raise _ReadFailed
    if not isinstance(answer, list):
        raise _ReadFailed
    out = []
    for item in answer:
        if not isinstance(item, dict) or not _whole(item.get("number")):
            raise _ReadFailed
        url = item.get("repository_url")
        m = _URL.search(url) if isinstance(url, str) else None
        labels = item.get("labels")
        if m is None or item.get("state") not in ("open", "closed") or not isinstance(labels, list):
            raise _ReadFailed
        names = frozenset(
            lb["name"] for lb in labels if isinstance(lb, dict) and isinstance(lb.get("name"), str)
        )
        out.append((m.group(1), item["number"], item["state"] == "closed", names, child_cap(item)))
    return out


def walk_descendants(goal_key: str, read: Callable[[str], Any]) -> Descendants:
    m = _KEY.match(goal_key)
    if m is None:
        raise ValueError(goal_key)
    seen = {goal_key}
    given: dict[str, Descendant] = {}
    failed = False
    root = (m.group(1), int(m.group(2)))
    level = [root]
    for _ in range(MAX_LEVELS + 1):
        nxt: list[tuple[str, int]] = []
        for repo, n in level:
            call = sub_issues_call(repo, n)
            try:
                items = _items(read(call))
            except Exception:
                if (repo, n) == root:
                    return Descendants((), False, deferral_of(call))
                failed = True
                continue
            for r, k, closed, labels, cap in items:
                key = f"{r}#{k}"
                if key in seen:
                    continue
                seen.add(key)
                given[key] = Descendant(key, closed, labels, cap=cap)
                nxt.append((r, k))
        level = nxt
    ordered = sorted(given.values(), key=lambda d: (d.key.rsplit("#", 1)[0], int(d.key.rsplit("#", 1)[1])))
    return Descendants(tuple(ordered), failed)
