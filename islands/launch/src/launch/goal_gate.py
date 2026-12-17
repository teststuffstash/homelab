"""The goal-budget gate — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The gate" (specs/dispatch.md).

`goal_gate(state)` answers the gate's verdict, exit code and the four terms of Σ for one stated
goal state. A counted child with no settled spend is live; a settled child on a subscription rail
costs $0. A failed ledger read or descendant fetch charges every counted child its cap. The
module reads no environment variable, makes no read, prints nothing and ends no process.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

TERMINAL_LABELS = frozenset({"goal/validated", "goal/reverted", "goal/abandoned"})
ZERO = Decimal("0")


@dataclass(frozen=True)
class CountedChild:
    """One counted descendant, keyed by its owner/repo#number identity."""

    key: str
    spend: Decimal | None
    subscription: bool = False


@dataclass(frozen=True)
class GoalState:
    """The goal state a row of "The gate" states, with no I/O seams."""

    labels: frozenset[str]
    budget: Decimal | None
    children: tuple[CountedChild, ...] = ()
    settled: Decimal | None = None
    ledger_failed: bool = False
    descendant_failed: bool = False
    child_cap: Decimal = Decimal("2")
    dispatch_key: str | None = None


@dataclass(frozen=True)
class GateResult:
    verdict: str
    rc: int
    settled: Decimal
    live_caps: Decimal
    this_dispatch: Decimal
    total: Decimal


def _terms(state: GoalState) -> tuple[Decimal, Decimal, Decimal]:
    children = {child.key: child for child in state.children}
    this_dispatch = state.child_cap if state.dispatch_key in children else ZERO
    if state.ledger_failed or state.descendant_failed:
        return ZERO, state.child_cap * len(children), this_dispatch

    settled = state.settled if state.settled is not None else ZERO
    live_caps = ZERO
    for child in children.values():
        if child.spend is None:
            live_caps += state.child_cap
        elif not child.subscription:
            settled += child.spend
    return settled, live_caps, this_dispatch


def goal_gate(state: GoalState) -> GateResult:
    """Answer the gate over one goal state, without reading or writing the outside world."""

    if TERMINAL_LABELS.intersection(state.labels):
        return GateResult("terminal", 0, ZERO, ZERO, ZERO, ZERO)

    settled, live_caps, this_dispatch = _terms(state)
    total = settled + live_caps + this_dispatch
    if state.budget is None:
        return GateResult("no-budget", 0, settled, live_caps, this_dispatch, total)
    exhausted = total > state.budget
    return GateResult(
        "exhausted" if exhausted else "within",
        1 if exhausted else 0,
        settled,
        live_caps,
        this_dispatch,
        total,
    )
