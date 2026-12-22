"""The goal step of a pre-flight — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The goal step of a pre-flight"
(specs/dispatch.md).

`goal_step(repo, n, child_cap, reads, writes, parse)` answers the goal step for the dispatched issue
`<repo>#<n>`, making the reads in the page's order and stopping at the first answer that settles the
dispatch: the walk to the goal (`goal_walk.walk`), the goal's labels (terminal ends the step), the
goal's `Budget:` through the one parser (malformed refuses, no amount ends the step), the goal's
descendants (`goal_descendants.walk_descendants`), the ledger read, once, then `goal_gate.goal_gate`
over the entries `goal_children.count_children` gives. An exhausted goal keeps its refusal comment
(`budget_refusal.keep_refusal`) and refuses with exit 1.

The goal's labels and body are those of the parent read the walk handed its answer from: the step keeps
the answer of each parent read and takes the one whose number the walk gives as its subject, so no
parent read is made twice. The reads and writes are the caller's: `read_parent(call)` as in
`goal_walk.walk`; `read_sub_issues(call)` as in `goal_descendants.walk_descendants`;
`read_ledger(keys)` answers `{key: LedgerEntry}` for the descendants the ledger holds an entry for, or
raises; `list_comments()`, `create(body)` and `patch(id, body)` as in `budget_refusal.keep_refusal`.
The module makes no read of its own, reads no environment variable, prints nothing and ends no process.

Not built here (no row decides them): sending a read or a write to GitHub, the ledger, the estimator's
cap, calling the step from a pre-flight that runs the other guards.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from launch.budget_refusal import MARKER, keep_refusal
from launch.directive import Deferral
from launch.goal_children import Descendant, LedgerEntry, count_children
from launch.goal_descendants import walk_descendants
from launch.goal_gate import GoalState, goal_gate
from launch.goal_walk import Parse, Refusal, Walk, walk

REFUSED_LINE = "PREFLIGHT REFUSED: the decomposition of goal #{n} overruns its Budget."
ADVICE = (
    "This is a human decision either way: **re-scope the children** so their caps fit, or "
    "**raise the `Budget:` line** on this issue. Until one of those happens the refusal repeats "
    "every scan and no child of this goal dispatches."
)

_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]+)?")


@dataclass(frozen=True)
class Terms:
    settled: Decimal
    live_caps: Decimal
    this_dispatch: Decimal
    total: Decimal


@dataclass(frozen=True)
class GoalStepAnswer:
    verdict: str | None  # terminal | no-budget | within | exhausted; None = no verdict
    rc: int  # 0 or 1
    deferred: bool
    line: str | None
    terms: Terms | None  # None where no sum is made
    action: str  # none | create | patch
    body: str | None  # the refusal comment's body, when the step states one

    @property
    def exit(self) -> str:
        return "1" if self.rc == 1 else ("0 (deferred)" if self.deferred else "continues")


@dataclass(frozen=True)
class Reads:
    read_parent: Callable[[str], Any]
    read_sub_issues: Callable[[str], Any]
    read_ledger: Callable[[tuple[str, ...]], Mapping[str, LedgerEntry]]
    list_comments: Callable[[], list[tuple[int, str]]]


@dataclass(frozen=True)
class Writes:
    create: Callable[[str], None]
    patch: Callable[[int, str], None]


def budget_amount(value: str) -> Decimal | None:
    """The old line reader's grammar: everything before the first digit and all whitespace left out;
    a bare number left is the amount (read as dollars), anything else leaves none."""
    m = re.search(r"[0-9]", value)
    if m is None:
        return None
    rest = re.sub(r"\s+", "", value[m.start():])
    return Decimal(rest) if _AMOUNT.fullmatch(rest) else None


def money(d: Decimal) -> str:
    return "$" + format(d.normalize(), "f")


def refusal_body(budget: Decimal, t: Terms) -> str:
    return "\n".join([
        MARKER,
        f"AGENT_BUDGET_REFUSED: Σ(spend + reservations) {money(t.total)} > Budget {money(budget)}",
        f"{money(t.settled)} settled + {money(t.live_caps)} live caps + "
        f"{money(t.this_dispatch)} this dispatch = {money(t.total)}",
        "",
        ADVICE,
    ])


def _end(verdict: str | None = None, rc: int = 0, line: str | None = None) -> GoalStepAnswer:
    return GoalStepAnswer(verdict, rc, False, line, None, "none", None)


def goal_step(
    repo: str, n: int, child_cap: Decimal, reads: Reads, writes: Writes, parse: Parse
) -> GoalStepAnswer:
    answered: list[dict[str, Any]] = []

    def read_parent(call: str) -> Any:
        a = reads.read_parent(call)
        if a is not None:
            answered.append(a)
        return a

    found = walk(repo, n, read_parent, parse)
    if isinstance(found, Deferral):
        return GoalStepAnswer(None, 0, True, found.line, None, "none", None)
    if isinstance(found, Refusal):
        return _end(rc=found.rc, line=found.stderr)
    assert isinstance(found, Walk)
    if not found.gated or found.subject is None:
        return _end()
    goal = next(a for a in answered if a["number"] == found.subject)
    labels = frozenset(lb["name"] for lb in goal["labels"])
    if goal_gate(GoalState(labels, None)).verdict == "terminal":
        return _end("terminal")

    goal_ref = f"{repo}#{found.subject}"
    rc, out, _ = parse("Budget", goal_ref, goal["body"] or "")
    if rc == 2:
        return _end(rc=1, line=f"PREFLIGHT REFUSED: malformed machine block on {goal_ref}")
    budget = budget_amount(out)
    if budget is None:
        return _end("no-budget")

    tree = walk_descendants(goal_ref, reads.read_sub_issues)
    if tree.deferral is not None:
        return GoalStepAnswer(None, tree.deferral.rc, True, tree.deferral.line, None, "none", None)
    try:
        held = reads.read_ledger(tuple(d.key for d in tree.descendants))
        ledger_failed = False
    except Exception:
        held, ledger_failed = {}, True
    given: tuple[Descendant, ...] = tuple(
        replace(d, ledger=held.get(d.key)) for d in tree.descendants
    )
    children = count_children(given, f"{repo}#{n}", ledger_failed, tree.descendant_failed)
    result = goal_gate(GoalState(
        labels, budget, children,
        ledger_failed=ledger_failed, descendant_failed=tree.descendant_failed,
        child_cap=child_cap, dispatch_key=f"{repo}#{n}",
    ))
    terms = Terms(result.settled, result.live_caps, result.this_dispatch, result.total)
    if result.verdict != "exhausted":
        return GoalStepAnswer(result.verdict, 0, False, None, terms, "none", None)
    body = refusal_body(budget, terms)
    action = keep_refusal(body, reads.list_comments, writes.create, writes.patch)
    return GoalStepAnswer(
        "exhausted", 1, False, REFUSED_LINE.format(n=found.subject), terms, action, body
    )
