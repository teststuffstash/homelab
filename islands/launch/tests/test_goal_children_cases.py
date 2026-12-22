"""The 21 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "Which descendants the gate counts".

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
from launch.goal_children import Descendant, LedgerEntry, count_children
from launch.goal_gate import CountedChild, GoalState, goal_gate
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Which descendants the gate counts", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
DISPATCH_KEY = f"{OWNER}/homelab#509"
CAP = Decimal("2")

_BUDGET = re.compile(r"Budget: \$([0-9]+(?:\.[0-9]+)?)")
_DESC = re.compile(r"^([a-z0-9-]+)#([0-9]+) (open|closed), (.+?), (no entry|\$([0-9]+(?:\.[0-9]+)?)( \(subscription rail\))?)$")
_CHILD = re.compile(r"^([a-z0-9-]+)#([0-9]+) (riding, )?(live|settled \$([0-9]+(?:\.[0-9]+)?)( \(subscription rail\))?)$")


def _amount(cell: str) -> Decimal:
    assert cell.startswith("$"), cell
    return Decimal(cell[1:])


def _descendants(row) -> tuple[Descendant, ...]:
    out = []
    for entry in row["descendants"].split("; "):
        m = _DESC.match(entry.strip())
        assert m, entry
        labels = frozenset() if m.group(4) == "no label" else frozenset(m.group(4).split(" + "))
        ledger = None if m.group(5) == "no entry" else LedgerEntry(Decimal(m.group(6)), m.group(7) is not None)
        out.append(Descendant(f"{OWNER}/{m.group(1)}#{m.group(2)}", m.group(3) == "closed", labels, ledger))
    return tuple(out)


def _entries(cell: str) -> tuple[CountedChild, ...]:
    if cell == "—":
        return ()
    out = []
    for entry in cell.split("; "):
        m = _CHILD.match(entry.strip())
        assert m, entry
        key = f"{OWNER}/{m.group(1)}#{m.group(2)}"
        riding = m.group(3) is not None
        if m.group(4) == "live":
            out.append(CountedChild(key, None, riding=riding))
        else:
            out.append(CountedChild(key, Decimal(m.group(5)), subscription=m.group(6) is not None, riding=riding))
    return tuple(out)


@pytest.mark.parametrize(
    "case_id",
    [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS],
)
def test_which_descendants_the_gate_counts(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    budget = _BUDGET.search(row["budget"])
    assert budget, row["budget"]
    failed = row["failed_read"]
    with allure.step(f"given {row['descendants']} under {row['budget']}, failed read {failed}"):
        descendants = _descendants(row)
    with allure.step("when the component answers the entries"):
        entries = count_children(
            descendants, DISPATCH_KEY, ledger_failed=failed == "the ledger", descendant_failed=failed == "a descendant fetch"
        )
    with allure.step(f"then entries = {row['entries?']}"):
        assert entries == _entries(row["entries?"])
    with allure.step("when the gate reads the entries"):
        result = goal_gate(
            GoalState(
                labels=frozenset(),
                budget=Decimal(budget.group(1)),
                children=entries,
                ledger_failed=failed == "the ledger",
                descendant_failed=failed == "a descendant fetch",
                child_cap=CAP,
                dispatch_key=DISPATCH_KEY,
            )
        )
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
