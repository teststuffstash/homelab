"""The goal-ancestor walk — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The walk" (specs/dispatch.md).

`walk(repo, n, read, parse)` climbs the dispatched issue's native parent chain and answers a `Walk`
(the issue the card reads, whether the budget gate reads it, the ancestors climbed past) or a
`Refusal` (exit code 1 and the one stderr line `PREFLIGHT REFUSED: malformed machine block on
<ref>`). `read(call)` answers the parsed JSON of one parent read, or None when the issue has no
parent; `parse(key, ref, body)` answers `(exit code, stdout, stderr)` of the one parser. It prints
nothing and ends no process.

Not built in this leg (no row decides them): a failed parent read; a parent in another repo (every
call uses the dispatched issue's `repo`); a bound on the walk; a refusal for a malformed machine
block on the `task/goal` ancestor itself (the label answers before the parser is called on that
body); and a parser that cannot be started or exits with another code than 0 or 2 (its `out` is
read as after exit 0).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Parse = Callable[[str, str, str], tuple[int, str, str]]


def parent_call(repo: str, n: int) -> str:
    return f"GET /repos/{repo}/issues/{n}/parent"


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass(frozen=True)
class Walk:
    subject: int | None
    gated: bool
    hops: int | None


def walk(repo: str, n: int, read: Callable[[str], Any], parse: Parse) -> Walk | Refusal:
    first = read(parent_call(repo, n))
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
        nxt = read(parent_call(repo, cur["number"]))
        if nxt is None:
            if out.strip():
                return Walk(cur["number"], True, hops)
            return Walk(first["number"], False, None)
        cur = nxt
        hops += 1
