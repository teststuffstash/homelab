"""The directive's two required reads and `issue.md` — LAUNCH-BUNDLE-DIRECTIVE (specs/context.md).

`read_directive(repo, n, read)` takes an injected `read(call)` that answers the parsed JSON of one REST
call (raising on failure) and answers a `Directive` (the `issue.md` text) or a `Deferral` (exit 0, one
line). It prints nothing and ends no process.

`read_directive_and_comments(repo, n, read)` makes the same reads in the same order and answers a pair:
what `read_directive` answers, and — beside a `Directive` — every item of every page of the comments
answer as a tuple, in the answer's order, trusted or not (beside a `Deferral`, the empty tuple).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Read = Callable[[str], Any]

PAGE = 100
TRUSTED_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")


@dataclass(frozen=True)
class Directive:
    issue_md: str


@dataclass(frozen=True)
class Deferral:
    rc: int
    line: str


def issue_call(repo: str, n: int) -> str:
    return f"GET /repos/{repo}/issues/{n}"


def comments_call(repo: str, n: int, page: int = 1) -> str:
    call = f"GET /repos/{repo}/issues/{n}/comments?per_page={PAGE}"
    return call if page == 1 else f"{call}&page={page}"


def trusted(comment: Any) -> bool:
    """A `Bot` user, or an `OWNER` / `MEMBER` / `COLLABORATOR`; a missing term is judged on the other."""
    if not isinstance(comment, dict):
        return False
    user = comment.get("user")
    if isinstance(user, dict) and user.get("type") == "Bot":
        return True
    return comment.get("author_association") in TRUSTED_ASSOCIATIONS


def _deferral(call: str) -> Deferral:
    return Deferral(0, f"→ dispatch deferred — directive unreadable ({call}) — the next pass retries")


def login_of(item: dict[str, Any]) -> Any:
    """The login a line names for the item; `unknown` where the answer names none."""
    user = item.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    return "unknown" if login is None else login


def read_directive(repo: str, n: int, read: Read) -> Directive | Deferral:
    return read_directive_and_comments(repo, n, read)[0]


def read_directive_and_comments(repo: str, n: int, read: Read) -> tuple[Directive | Deferral, tuple[Any, ...]]:
    call = issue_call(repo, n)
    try:
        issue = read(call)
    except Exception:
        return _deferral(call), ()
    if not isinstance(issue, dict):
        return _deferral(call), ()

    comments: list[Any] = []
    page = 1
    while True:
        call = comments_call(repo, n, page)
        try:
            answer = read(call)
        except Exception:
            return _deferral(call), ()
        if not isinstance(answer, list):
            return _deferral(call), ()
        comments.extend(answer)
        if len(answer) != PAGE:
            break
        page += 1

    lines = [f"# Issue #{n}", f"## {issue.get('title')}"]
    labels = [lb.get("name") if isinstance(lb, dict) else lb for lb in issue.get("labels") or []]
    if labels:
        lines += ["", "**Labels:** " + ", ".join(str(x) for x in labels)]
    lines += ["", issue.get("body") or "", "", "## Comments"]
    withheld = 0
    for c in comments:
        if trusted(c):
            lines += ["", f"### {login_of(c)} ({c.get('created_at')})", "", c.get("body") or ""]
        else:
            withheld += 1
    if withheld:
        lines += ["", f"_({withheld} comment(s) by non-collaborators withheld — untrusted input, never a directive.)_"]
    return Directive("\n".join(lines) + "\n"), tuple(comments)
