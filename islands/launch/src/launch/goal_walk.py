"""The goal-ancestor walk — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The walk", "A chain the row states" and "What a parent read answers" (specs/dispatch.md).

`walk(repo, n, read, parse)` climbs the dispatched issue's native parent chain and answers a `Walk`
(the issue the card reads, whether the budget gate reads it, the ancestors climbed past), a
`Refusal` (exit code 1 and the one stderr line `PREFLIGHT REFUSED: malformed machine block on
<ref>`) or a `Deferral` (exit 0 and the one line of `UNREADABLE_LINE`) for a parent read that fails.
`read(call)` answers the parsed JSON of one parent read, or None when the issue has no parent, and
raises when the read fails; `parse(key, ref, body)` answers `(exit code, stdout, stderr)` of the one
parser.

`parent_answer(status, body)` reads the HTTP answer of one parent read: it answers the parent (status
200 and a body that is a JSON object with a whole number as its `number` and a list as its `labels`),
or None for GitHub's answer that the issue has no parent (status 404 and a JSON object whose `message`
is `NO_PARENT_MESSAGE`), and raises `ParentReadFailed` for every other answer. `parent_read(get)`
answers a `read` for `walk`: `get(call)` answers `(status, body)` of the call and raises when the call
gets no HTTP answer. The module prints nothing and ends no process.

Not built here (no row decides them): sending a parent read to GitHub (`get` is the caller's); calling
the walk from a pre-flight; a parent whose label is not an object or that has no `body`; a parent in
another repo (every call uses the dispatched issue's `repo`); a bound on the walk; a refusal for a
malformed machine block on the `task/goal` ancestor itself (the label answers before the parser is
called on that body); and a parser that cannot be started or exits with another code than 0 or 2 (its
`out` is read as after exit 0).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from launch.directive import Deferral

UNREADABLE_LINE = "→ dispatch deferred — parent issue unreadable ({call}), cannot walk to the goal — the next pass retries"

NO_PARENT_MESSAGE = "No parent issue found"

Parse = Callable[[str, str, str], tuple[int, str, str]]


def parent_call(repo: str, n: int) -> str:
    return f"GET /repos/{repo}/issues/{n}/parent"


class ParentReadFailed(Exception):
    pass


def parent_answer(status: int, body: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body)
    except ValueError:
        raise ParentReadFailed from None
    if status == 200 and isinstance(parsed, dict):
        number = parsed.get("number")
        if isinstance(number, int) and not isinstance(number, bool) and isinstance(parsed.get("labels"), list):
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
    subject: int | None
    gated: bool
    hops: int | None


def _read(read: Callable[[str], Any], call: str) -> tuple[bool, Any]:
    try:
        return True, read(call)
    except Exception:
        return False, None


def walk(repo: str, n: int, read: Callable[[str], Any], parse: Parse) -> Walk | Refusal | Deferral:
    call = parent_call(repo, n)
    ok, first = _read(read, call)
    if not ok:
        return Deferral(0, UNREADABLE_LINE.format(call=call))
    if first is None:
        return Walk(None, False, None)
    cur = first
    hops = 0
    while True:
        if any(label["name"] == "task/goal" for label in cur["labels"]):
            return Walk(cur["number"], True, hops)
        rc, out, _ = parse("Budget", f"{repo}#{cur['number']}", cur["body"] or "")
        if rc == 2:
            return Refusal(1, f"PREFLIGHT REFUSED: malformed machine block on {repo}#{cur['number']}")
        call = parent_call(repo, cur["number"])
        ok, nxt = _read(read, call)
        if not ok:
            return Deferral(0, UNREADABLE_LINE.format(call=call))
        if nxt is None:
            if out.strip():
                return Walk(cur["number"], True, hops)
            return Walk(first["number"], False, None)
        cur = nxt
        hops += 1
