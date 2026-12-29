"""The goal-ancestor walk — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The walk", "A chain the row states" and "What a parent read answers" (specs/dispatch.md).

`walk(repo, n, read, budgets)` climbs the dispatched issue's native parent chain and answers a `Walk`
(the key and the parent answer of the issue the card reads, whether the budget gate reads it, the ancestors
climbed past), a `Refusal` (exit code 1 and the line of the `Budget:` read that refuses) or a `Deferral`
(exit 0 and the one line of `UNREADABLE_LINE`) for a parent read that fails. Every ancestor is the issue its
own `repository_url` and `number` name, and every later read about it is made under that key. A chain that
comes back to an issue it already holds ends with no goal. `read(call)` answers the parsed JSON of one parent
read, or None when the issue has no parent, and raises when the read fails. `budgets` is the `BudgetReads`
that reads each ancestor's `Budget:` through the launcher's body read (`base_read.read_key`) and keeps the
lines of those reads in their order; the walk prints none of them.

`parent_answer(status, body)` reads the HTTP answer of one parent read: it answers the parent (status
200 and a body that is a JSON object with a whole number as its `number`, a `repository_url` that ends
`/repos/<o>/<r>`, a list as its `labels` and a `body` that is a text, null or left out), or None for GitHub's
answer that the issue has no parent (status 404 and a JSON object whose `message` is `NO_PARENT_MESSAGE`), and
raises `ParentReadFailed` for every other answer. `parent_read(get)` answers a `read` for `walk`: `get(call)`
answers `(status, body)` of the call and raises when the call gets no HTTP answer. The module prints nothing
and ends no process.

Not built here: sending a parent read to GitHub (`get` is the caller's); calling the walk from a pre-flight.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from launch.base_read import KeyRead, Run, read_key, run_process
from launch.base_read import Refusal as KeyRefusal
from launch.directive import Deferral

UNREADABLE_LINE = "→ dispatch deferred — parent issue unreadable ({call}), cannot walk to the goal — the next pass retries"

NO_PARENT_MESSAGE = "No parent issue found"

_REPO_URL = re.compile(r"/repos/([^/#\s]+/[^/#\s]+)\Z")


def parent_call(repo: str, n: int) -> str:
    return f"GET /repos/{repo}/issues/{n}/parent"


class ParentReadFailed(Exception):
    pass


def _repo_of(issue: Mapping[str, Any]) -> str | None:
    url = issue.get("repository_url")
    m = _REPO_URL.search(url) if isinstance(url, str) else None
    return None if m is None else m.group(1)


def issue_key(issue: Mapping[str, Any]) -> str:
    """`<owner>/<repo>#<n>` of a parent answer, by the repo its own `repository_url` names."""
    return f"{_repo_of(issue)}#{issue['number']}"


def label_names(issue: Mapping[str, Any]) -> frozenset[str]:
    """The labels a parent answer carries; an item with no name that is a text names none."""
    return frozenset(
        lb["name"] for lb in issue["labels"] if isinstance(lb, dict) and isinstance(lb.get("name"), str)
    )


def _is_issue(parsed: Mapping[str, Any]) -> bool:
    number, body = parsed.get("number"), parsed.get("body")
    return (
        isinstance(number, int) and not isinstance(number, bool) and number >= 0
        and _repo_of(parsed) is not None
        and isinstance(parsed.get("labels"), list)
        and (body is None or isinstance(body, str))
    )


def parent_answer(status: int, body: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body)
    except ValueError:
        raise ParentReadFailed from None
    if status == 200 and isinstance(parsed, dict) and _is_issue(parsed):
        return parsed
    if status == 404 and isinstance(parsed, dict) and parsed.get("message") == NO_PARENT_MESSAGE:
        return None
    raise ParentReadFailed


def parent_read(get: Callable[[str], tuple[int, str]]) -> Callable[[str], dict[str, Any] | None]:
    def read(call: str) -> dict[str, Any] | None:
        status, body = get(call)
        return parent_answer(status, body)

    return read


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass(frozen=True)
class Walk:
    subject: str | None  # <owner>/<repo>#<n>
    gated: bool
    hops: int | None
    issue: Mapping[str, Any] | None = field(default=None, compare=False)  # the subject's parent answer


@dataclass
class BudgetReads:
    """The `Budget:` reads of one dispatch: each issue is read once, and `lines` holds the lines of those reads
    in their order (a line stands once, however many bodies it was answered for)."""

    parser: str  # the path the launcher looks for the body parser at
    run: Run = run_process
    lines: list[str] = field(default_factory=list)
    _seen: dict[str, KeyRead | KeyRefusal] = field(default_factory=dict)

    def read(self, ref: str, body: str) -> KeyRead | Refusal:
        got = self._seen.get(ref)
        if got is None:
            got = self._seen[ref] = read_key("Budget", ref, body, self.parser, self.run)
            if isinstance(got, KeyRead):
                self.lines += [ln for ln in got.stderr if ln not in self.lines]
        return Refusal(got.rc, got.stderr) if isinstance(got, KeyRefusal) else got


def _read(read: Callable[[str], Any], call: str) -> tuple[bool, Any]:
    try:
        return True, read(call)
    except Exception:
        return False, None


def walk(repo: str, n: int, read: Callable[[str], Any], budgets: BudgetReads) -> Walk | Refusal | Deferral:
    call = parent_call(repo, n)
    ok, first = _read(read, call)
    if not ok:
        return Deferral(0, UNREADABLE_LINE.format(call=call))
    if first is None:
        return Walk(None, False, None)
    card_only = Walk(issue_key(first), False, None, first)
    held = {f"{repo}#{n}"}
    cur = first
    hops = 0
    while True:
        key = issue_key(cur)
        if key in held:  # the chain came back: every issue of it was read, and none is a goal
            return card_only
        held.add(key)
        if "task/goal" in label_names(cur):
            return Walk(key, True, hops, cur)
        budget = budgets.read(key, cur.get("body") or "")
        if isinstance(budget, Refusal):
            return budget
        call = parent_call(_repo_of(cur), cur["number"])
        ok, nxt = _read(read, call)
        if not ok:
            return Deferral(0, UNREADABLE_LINE.format(call=call))
        if nxt is None:
            return Walk(key, True, hops, cur) if budget.value else card_only
        cur = nxt
        hops += 1
