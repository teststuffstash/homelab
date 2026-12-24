"""The goal-budget gate — LAUNCH-PREFLIGHT-GOAL-BUDGET, "The gate" (specs/dispatch.md).

`goal_gate(state)` answers the gate's verdict, exit code and the four terms of Σ for one stated
goal state. A counted child with no settled spend is live; a riding child (a ride of it in flight)
is charged its recorded spend and one cap; a settled child on a subscription rail
costs $0; a child's cap is its own (`CountedChild.cap`); a child named twice is counted once, as its first entry states it. A failed ledger read or descendant fetch charges every counted child its cap. The
dispatch's own reservation is charged once: a counted dispatch child's cap sits only in `live
caps` while its spend is unknown (its recorded spend + cap once it is settled), and the degraded
path adds no dispatch term at all. The module reads no environment variable, makes no read,
prints nothing and ends no process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

TERMINAL_LABELS = frozenset({"goal/validated", "goal/reverted", "goal/abandoned"})
ZERO = Decimal("0")


@dataclass(frozen=True)
class CountedChild:
    """One counted descendant, keyed by its owner/repo#number identity."""

    key: str
    spend: Decimal | None
    subscription: bool = False
    riding: bool = False
    cap: Decimal = field(kw_only=True)  # what is reserved for this child


@dataclass(frozen=True)
class GoalState:
    """The goal state a row of "The gate" states, with no I/O seams.

    The Legend states either per-child spends (`children`) or one aggregate figure (`settled`),
    never both: the gate adds them up when both are set, so a caller must set exactly one.
    """

    labels: frozenset[str]
    budget: Decimal | None
    children: tuple[CountedChild, ...] = ()
    settled: Decimal | None = None
    ledger_failed: bool = False
    descendant_failed: bool = False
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
    children: dict[str, CountedChild] = {}
    for child in state.children:
        children.setdefault(child.key, child)  # a child named twice is kept once, as its first entry
    if state.ledger_failed or state.descendant_failed:
        # Degraded: every counted child is charged its cap once — a counted dispatch child
        # included — so there is no separate dispatch term (goal-budget.sh's degraded branch).
        return ZERO, sum((c.cap for c in children.values()), ZERO), ZERO

    settled = state.settled if state.settled is not None else ZERO
    live_caps = ZERO
    for child in children.values():
        if child.spend is None or child.riding:
            live_caps += child.cap
        if child.spend is not None and not child.subscription:
            settled += child.spend

    # The dispatch's reservation is charged exactly once (goal-budget.sh: spent + cap).
    dispatch_child = children.get(state.dispatch_key)
    if dispatch_child is None:
        this_dispatch = ZERO
    elif dispatch_child.spend is None or dispatch_child.riding:
        this_dispatch = ZERO  # live or riding: its cap is already inside live_caps
    else:
        this_dispatch = dispatch_child.cap  # settled: the cap rides with its recorded spend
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
