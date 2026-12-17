"""The 14 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The gate".

id = the row's description cell; the `goal_state` cell and the table's Legend state the whole
condition, so every case runs in `launcher-vars` without a GitHub or ledger read.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.goal_gate import CountedChild, GoalState, goal_gate
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The gate", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
DISPATCH_KEY = f"{OWNER}/homelab#509"
CAP = Decimal("2")

_LABEL = re.compile(r"(?<![\w/-])goal/[a-z-]+")
_BUDGET = re.compile(r"Budget: \$([0-9]+(?:\.[0-9]+)?)")
_CHILD_SPEND = re.compile(r"([a-z0-9-]+)#([0-9]+) \$([0-9]+(?:\.[0-9]+)?)")
_SUBSCRIPTION_CHILD = re.compile(r"([a-z0-9-]+)#([0-9]+) rode a subscription rail \(\$0\)")
_CHILD_COUNT = re.compile(r"the (two|four) children")
_TERMS = re.compile(
    r"\$([0-9]+(?:\.[0-9]+)?) settled \+ \$([0-9]+(?:\.[0-9]+)?) live caps"
    r" \+ \$([0-9]+(?:\.[0-9]+)?) this dispatch = Σ \$([0-9]+(?:\.[0-9]+)?)"
)


def _state(cell: str) -> GoalState:
    labels = frozenset(_LABEL.findall(cell))
    budget_match = _BUDGET.search(cell)
    budget = Decimal(budget_match.group(1)) if budget_match else None
    ledger_failed = "ledger unreachable" in cell
    descendant_failed = "descendant fetch fails" in cell

    children = [
        CountedChild(f"{OWNER}/{m.group(1)}#{m.group(2)}", Decimal(m.group(3)))
        for m in _CHILD_SPEND.finditer(cell)
    ]
    children.extend(
        CountedChild(f"{OWNER}/{m.group(1)}#{m.group(2)}", Decimal("0"), subscription=True)
        for m in _SUBSCRIPTION_CHILD.finditer(cell)
    )
    if not children and "the one settled child rode a subscription rail" in cell:
        children.append(CountedChild(f"{OWNER}/homelab#1", Decimal("0"), subscription=True))
    if not children and (ledger_failed or descendant_failed):
        count_match = _CHILD_COUNT.search(cell)
        assert count_match, cell
        count = {"two": 2, "four": 4}[count_match.group(1)]
        children = [CountedChild(f"{OWNER}/homelab#{n}", None) for n in range(1, count + 1)]

    settled = None
    if not children and (m := re.search(r"\$([0-9]+(?:\.[0-9]+)?) settled", cell)):
        settled = Decimal(m.group(1))
    return GoalState(
        labels=labels,
        budget=budget,
        children=tuple(children),
        settled=settled,
        ledger_failed=ledger_failed,
        descendant_failed=descendant_failed,
        child_cap=CAP,
        dispatch_key=DISPATCH_KEY,
    )


def _terms(cell: str) -> tuple[Decimal, Decimal, Decimal, Decimal] | None:
    m = _TERMS.search(cell)
    return tuple(Decimal(value) for value in m.groups()) if m else None


@pytest.mark.parametrize(
    "case_id",
    [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS],
)
def test_goal_gate(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the gate reads {row['goal_state']}"):
        result = goal_gate(_state(row["goal_state"]))
    with allure.step(f"then verdict = {row['verdict?']}"):
        assert result.verdict == row["verdict?"]
    with allure.step(f"then rc = {row['rc?']}"):
        assert result.rc == int(row["rc?"])
    terms = _terms(row["goal_state"])
    if terms is not None:
        with allure.step(f"then Σ terms = {row['goal_state'].rsplit(' = Σ ', 1)[1]}"):
            assert (result.settled, result.live_caps, result.this_dispatch, result.total) == terms


# The dispatch child's reservation, charged once (goal-budget.sh: spent + cap). Not rows of the
# page's table — the Legend states #509 is never a counted child, so these states no row names.
# They pin the arbitration's rule: one cap for a dispatch child that is itself counted.


def test_a_live_dispatch_child_is_charged_one_cap() -> None:
    """The dispatch child is counted and live: its cap sits in `live caps`, `this dispatch` $0."""

    state = GoalState(
        labels=frozenset(),
        budget=Decimal("3"),
        children=(CountedChild(DISPATCH_KEY, None),),
        child_cap=CAP,
        dispatch_key=DISPATCH_KEY,
    )
    result = goal_gate(state)
    assert (result.settled, result.live_caps, result.this_dispatch, result.total) == (
        Decimal("0"), Decimal("2"), Decimal("0"), Decimal("2"),
    )
    assert (result.verdict, result.rc) == ("within", 0)


def test_a_counted_dispatch_child_is_charged_one_cap_on_the_degraded_path() -> None:
    """Degraded walk: `child_cap * len(children)` already contains the dispatch child, so no term."""

    state = GoalState(
        labels=frozenset(),
        budget=Decimal("3"),
        children=(CountedChild(DISPATCH_KEY, None),),
        ledger_failed=True,
        child_cap=CAP,
        dispatch_key=DISPATCH_KEY,
    )
    result = goal_gate(state)
    assert (result.settled, result.live_caps, result.this_dispatch, result.total) == (
        Decimal("0"), Decimal("2"), Decimal("0"), Decimal("2"),
    )
    assert (result.verdict, result.rc) == ("within", 0)


def test_a_settled_dispatch_child_is_charged_spent_plus_one_cap() -> None:
    """The dispatch child is counted and settled: its spend plus one cap — never two caps."""

    state = GoalState(
        labels=frozenset(),
        budget=Decimal("3"),
        children=(CountedChild(DISPATCH_KEY, Decimal("1")),),
        child_cap=CAP,
        dispatch_key=DISPATCH_KEY,
    )
    result = goal_gate(state)
    assert (result.settled, result.live_caps, result.this_dispatch, result.total) == (
        Decimal("1"), Decimal("0"), Decimal("2"), Decimal("3"),
    )
    assert (result.verdict, result.rc) == ("within", 0)
