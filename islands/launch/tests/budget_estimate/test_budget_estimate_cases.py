"""The 13 labelled LAUNCH-BUDGET-ESTIMATE cases (homelab#5129): one per row of "Estimate and tier" (8) and
of "What a launcher reserves for a child" (5). id = the row's description; the cells are read from the page.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.budget_estimate import RESERVE_PRICE, estimate
from page import Row, table_under

BUDGET = Path(__file__).resolve().parents[2] / "specs" / "budget.md"
TIER_ROWS = table_under("Estimate and tier", page=BUDGET)
RESERVE_ROWS = table_under("What a launcher reserves for a child", page=BUDGET)
ROWS = TIER_ROWS + RESERVE_ROWS
CASES = {r.id: r for r in ROWS}


def inputs(row: Row) -> tuple[int, Decimal, Decimal, str | None]:
    price = Decimal(row["price"]) if "price" in row.cells else RESERVE_PRICE
    cache = Decimal(row["cache_hit"]) if "cache_hit" in row.cells else Decimal(0)
    label = None if row["label"] == "—" else row["label"]
    return int(row["issue_chars"]), price, cache, label


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUDGET-ESTIMATE"), id=i) for i in CASES])
def test_estimate(case_id: str) -> None:
    row = CASES[case_id]
    chars, price, cache, label = inputs(row)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when {chars} characters are sized at ${price}/M, cache hit {cache}, label {label}"):
        if row["tier?"] == "error":
            with pytest.raises(ValueError):
                estimate(chars, price, cache, label)
            for cell in ("rpr?", "estimate?", "cap?", "escalate?"):
                assert row[cell] == "error"
            return
        got = estimate(chars, price, cache, label)
    with allure.step("then the estimate and the pick are the row's"):
        assert got.requests_per_round == int(row["rpr?"])
        assert got.estimate_usd == Decimal(row["estimate?"])
        assert got.tier == row["tier?"]
        assert got.cap_usd == Decimal(row["cap?"])
        assert got.escalate == (row["escalate?"] == "true")
