"""Which descendants the goal-budget gate counts — LAUNCH-PREFLIGHT-GOAL-BUDGET,
"Which descendants the gate counts" (specs/dispatch.md).

`count_children(...)` takes a goal's descendants — each with its state, its labels, its cap and what the
ledger holds for it — the read that failed, if one did, and the dispatched issue's key, and
answers the entries `goal_gate` is given. The module reads no environment variable, makes no
read, prints nothing and ends no process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from launch.budget_estimate import UNSIZED_CAP
from launch.goal_gate import CountedChild

RIDDEN_LABELS = frozenset(
    {"agent/in-progress", "agent/review", "agent/done", "agent/error", "agent/blocked"}
)
RIDING_LABEL = "agent/in-progress"


@dataclass(frozen=True)
class LedgerEntry:
    """What the ledger holds for one descendant: its recorded spend, or a subscription ride."""

    spend: Decimal
    subscription: bool = False


@dataclass(frozen=True)
class Descendant:
    key: str  # <owner>/<repo>#<number>
    closed: bool
    labels: frozenset[str]
    ledger: LedgerEntry | None = None  # None = the ledger holds no entry
    # What is reserved for the child; no part of which descendant this is, so not compared. A
    # descendant built with no item cannot be sized.
    cap: Decimal = field(default=UNSIZED_CAP, compare=False)


def has_ridden(d: Descendant) -> bool:
    return d.closed or bool(RIDDEN_LABELS & d.labels)


def count_children(
    descendants: tuple[Descendant, ...],
    dispatch_key: str | None,
    ledger_failed: bool = False,
    descendant_failed: bool = False,
) -> tuple[CountedChild, ...]:
    """The entries the gate is given, in the descendants' order."""

    degraded = ledger_failed or descendant_failed
    out: list[CountedChild] = []
    for d in descendants:
        riding = RIDING_LABEL in d.labels
        if ledger_failed or d.ledger is None:
            if degraded or has_ridden(d) or d.key == dispatch_key:
                out.append(CountedChild(d.key, None, riding=riding, cap=d.cap))
            continue
        out.append(
            CountedChild(d.key, d.ledger.spend, subscription=d.ledger.subscription, riding=riding, cap=d.cap)
        )
    return tuple(out)
