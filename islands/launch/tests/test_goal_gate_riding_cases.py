"""The 12 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "A riding child and a child named twice".

id = the row's description cell; the row's input cells and the table's Legend state the whole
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
ROWS = table_under("A riding child and a child named twice", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
DISPATCH_KEY = f"{OWNER}/homelab#509"
CAP = Decimal("2")

_BUDGET = re.compile(r"Budget: \$([0-9]+(?:\.[0-9]+)?)")
_CHILD = re.compile(r"^([a-z0-9-]+)#([0-9]+) (riding, )?(live|settled \$([0-9]+(?:\.[0-9]+)?)( \(subscription rail\))?)$")


def _amount(cell: str) -> Decimal:
    assert cell.startswith("$"), cell
    return Decimal(cell[1:])


def _state(row) -> GoalState:
    budget_match = _BUDGET.search(row["budget"])
    assert budget_match, row["budget"]
    children = []
    for entry in row["children"].split("; "):
        m = _CHILD.match(entry.strip())
        assert m, entry
        key = f"{OWNER}/{m.group(1)}#{m.group(2)}"
        riding = m.group(3) is not None
        if m.group(4) == "live":
            children.append(CountedChild(key, None, riding=riding, cap=CAP))
        else:
            children.append(
                CountedChild(
                    key,
                    Decimal(m.group(5)),
                    subscription=m.group(6) is not None,
                    riding=riding,
                    cap=CAP,
                )
            )
    failed = row["failed_read"]
    return GoalState(
        labels=frozenset(),
        budget=Decimal(budget_match.group(1)),
        children=tuple(children),
        ledger_failed=failed == "the ledger",
        descendant_failed=failed == "a descendant fetch",
        dispatch_key=DISPATCH_KEY,
    )


@pytest.mark.parametrize(
    "case_id",
    [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS],
)
def test_riding_and_named_twice(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given {row['children']} under {row['budget']}, failed read {row['failed_read']}"):
        state = _state(row)
    with allure.step("when the gate reads the goal state"):
        result = goal_gate(state)
    for cell, got in (
        ("settled?", result.settled),
        ("live_caps?", result.live_caps),
        ("this_dispatch?", result.this_dispatch),
        ("sigma?", result.total),
    ):
        with allure.step(f"then {cell} = {row[cell]}"):
            assert got == _amount(row[cell])
    with allure.step(f"then verdict = {row['verdict?']}"):
        assert result.verdict == row["verdict?"]
    with allure.step(f"then rc = {row['rc?']}"):
        assert result.rc == int(row["rc?"])
