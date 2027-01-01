"""The fix round's three bundle items — LAUNCH-BUNDLE-FIX-ROUND (specs/context.md).

`read_fix_round(repo, pr, issue_comments, read)` takes the issue's comments (as the directive's
comments read answered them) and an injected `read(call)` that answers the parsed JSON of one REST
call (raising on failure), and answers a `FixRound` (`pr.md`, `reviews.md`, `arbitration.md` and their
`index.txt` lines) or a `Deferral` (exit 0, one line). It prints nothing and ends no process.

This leg does not build: knowing that a ride is a fix round and which PR is its open PR,
`ci-failure.md` (LAUNCH-BUNDLE-CI-RED), and the delivery of the files (`delivery.py`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from launch.directive import PAGE, Deferral, login_of, trusted

Read = Callable[[str], Any]


@dataclass(frozen=True)
class FixRound:
    pr_md: str | None
    reviews_md: str
    arbitration_md: str | None
    index: tuple[str, ...]


def pr_call(repo: str, pr: int) -> str:
    return f"GET /repos/{repo}/pulls/{pr}"


def _paged(call: str, page: int) -> str:
    return call if page == 1 else f"{call}&page={page}"


def commits_call(repo: str, pr: int, page: int = 1) -> str:
    return _paged(f"GET /repos/{repo}/pulls/{pr}/commits?per_page={PAGE}", page)


def reviews_call(repo: str, pr: int, page: int = 1) -> str:
    return _paged(f"GET /repos/{repo}/pulls/{pr}/reviews?per_page={PAGE}", page)


def inline_call(repo: str, pr: int, page: int = 1) -> str:
    return _paged(f"GET /repos/{repo}/pulls/{pr}/comments?per_page={PAGE}", page)


def conversation_call(repo: str, pr: int, page: int = 1) -> str:
    return _paged(f"GET /repos/{repo}/issues/{pr}/comments?per_page={PAGE}", page)


def _deferral(what: str) -> Deferral:
    return Deferral(0, f"→ dispatch deferred — directive unreadable ({what}) — the next pass retries")


def _read_list(fn: Callable[..., str], repo: str, pr: int, read: Read) -> tuple[list[Any], str | None]:
    """The list, and the call it failed at (None when the read succeeded).

    A failed read has no items: the pages before the failed one are not kept."""
    items: list[Any] = []
    page = 1
    while True:
        call = fn(repo, pr, page)
        try:
            answer = read(call)
        except Exception:
            return [], call
        if not isinstance(answer, list):
            return [], call
        items.extend(answer)
        if len(answer) != PAGE:
            return items, None
        page += 1


def _text(item: Any, key: str) -> str:
    """The text a line names; `unknown` where the answer lacks it."""
    value = item.get(key) if isinstance(item, dict) else None
    return value if isinstance(value, str) else "unknown"


def _where(c: dict[str, Any]) -> str:
    path = _text(c, "path")
    if c.get("line") is not None:
        return f"{path}:{c.get('line')}"
    if c.get("original_line") is not None:
        return f"{path}:{c.get('original_line')}, outdated"
    return path


def _time(r: Any, key: str) -> str:
    """The sort key of an item's time: one with no time is the oldest."""
    if not isinstance(r, dict):
        return ""
    t = r.get(key)
    return t if isinstance(t, str) else ""


def _newest_reviews_first(reviews: list[Any]) -> list[Any]:
    """Reviews of one time keep the answer's order; those with no time stand last, the later read first."""
    timed = [r for r in reviews if _time(r, "submitted_at")]
    untimed = [r for r in reviews if not _time(r, "submitted_at")]
    return sorted(timed, key=lambda r: _time(r, "submitted_at"), reverse=True) + untimed[::-1]


def _commit_line(c: Any) -> str:
    sha = _text(c, "sha")[:8]
    commit = c.get("commit") if isinstance(c, dict) else None
    return f"{sha} {_text(commit, 'message').split(chr(10))[0]}"


def _pr_md(repo: str, pr: int, read: Read) -> str | None:
    try:
        p = read(pr_call(repo, pr))
    except Exception:
        return None
    if not isinstance(p, dict):
        return None
    commits, failed = _read_list(commits_call, repo, pr, read)
    if failed is not None or not commits:
        log = ["_(no commits, or the commits read failed)_"]
    else:
        log = [_commit_line(c) for c in commits]
    lines = [
        f"# PR #{pr}: {_text(p, 'title')}",
        "",
        p.get("body") or "",
        "",
        f"## Commits ({_text(p.get('base'), 'ref')}...{_text(p.get('head'), 'ref')})",
        *log,
    ]
    return "\n".join(lines) + "\n"


def read_fix_round(repo: str, pr: int, issue_comments: Sequence[Any], read: Read) -> FixRound | Deferral:
    pr_md = _pr_md(repo, pr, read)

    reviews, failed = _read_list(reviews_call, repo, pr, read)
    if failed is not None:
        return _deferral(failed)
    lines = ["## Reviews (newest first)"]
    # an empty list is an answer: the PR has no review, and there is no verdict to require
    if not reviews:
        lines += ["", "_(no review on this PR)_"]
    else:
        # an entry that is no object is no review; an answer with none of them names no review
        objects = [r for r in reviews if isinstance(r, dict)]
        if not objects:
            return _deferral(reviews_call(repo, pr))
        by_time = sorted(objects, key=lambda r: _time(r, "submitted_at"))
        state = by_time[-1].get("state")
        if not isinstance(state, str) or not state:
            return _deferral(f"newest review verdict unparseable for PR #{pr}")

    for r in _newest_reviews_first([r for r in reviews if trusted(r)]):
        lines += ["", f"### {login_of(r)} — {_text(r, 'state')} ({_text(r, 'submitted_at')})", "", r.get("body") or ""]
    inline, _ = _read_list(inline_call, repo, pr, read)
    shown = [c for c in inline if trusted(c)]
    if shown:
        lines += ["", "## Inline comments (file:line)"]
        for c in shown:
            lines += ["", f"- **{login_of(c)}** at {_where(c)} ({_text(c, 'created_at')})"]
            lines += ["  " + ln for ln in str(c.get("body") or "").splitlines()]
    reviews_md = "\n".join(lines) + "\n"

    conversation, _ = _read_list(conversation_call, repo, pr, read)
    candidates = [
        c
        for c in [*issue_comments, *conversation]
        if trusted(c) and isinstance(c.get("body"), str) and re.match(r"ARBITRATE\b", c["body"])
    ]
    arbitration_md: str | None = None
    if candidates:
        a = sorted(candidates, key=lambda c: _time(c, "created_at"))[-1]
        arbitration_md = f"## Coordinator Ruling ({login_of(a)}, {_text(a, 'created_at')})\n\n{a['body']}\n"

    index = (
        "pr.md  OK" if pr_md is not None else f"pr.md  MISSING  HTTP error or empty response from pulls/{pr}",
        "reviews.md  OK",
        "arbitration.md  OK"
        if arbitration_md is not None
        else "arbitration.md  MISSING  No ARBITRATE marker found on issue or PR comments",
    )
    return FixRound(pr_md, reviews_md, arbitration_md, index)
