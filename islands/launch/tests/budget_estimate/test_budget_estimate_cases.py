"""The 13 labelled LAUNCH-BUDGET-ESTIMATE cases (homelab#5129): one per row of "Estimate and tier" (8) and
of "What a launcher reserves for a child" (5). id = the row's description; the cells are read from the page.
And the 8 cases of "What a child's item gives", each a sub-issue item sized by `child_cap`.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch import budget_estimate
from launch.budget_estimate import RESERVE_PRICE, child_cap, estimate
from page import Row, table_under

BUDGET = Path(__file__).resolve().parents[2] / "specs" / "budget.md"
TIER_ROWS = table_under("Estimate and tier", page=BUDGET)
RESERVE_ROWS = table_under("What a launcher reserves for a child", page=BUDGET)
ROWS = TIER_ROWS + RESERVE_ROWS
CASES = {r.id: r for r in ROWS}
CHILD_ROWS = table_under("What a child's item gives", page=BUDGET)
CHILD_CASES = {r.id: r for r in CHILD_ROWS}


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


def item_of(body: str, labels: str) -> dict:
    """The sub-issue item the `body` and `labels` cells state."""
    names = [] if labels == "none" else labels.split(", ")
    item: dict = {"labels": [{"name": n} for n in names]}
    if body == "absent":
        return item
    if body == "null":
        return item | {"body": None}
    if body == "the number 7":
        return item | {"body": 7}
    m = re.fullmatch(r"a text of ([0-9 ]+) characters", body)
    assert m, body
    return item | {"body": "x" * int(m.group(1).replace(" ", ""))}


@pytest.mark.parametrize(
    "case_id", [pytest.param(i, marks=rule("LAUNCH-BUDGET-ESTIMATE"), id=i) for i in CHILD_CASES]
)
def test_child_item(case_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    row = CHILD_CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    asked: list[tuple[int, Decimal, Decimal, str | None]] = []

    def spy(issue_chars, price=RESERVE_PRICE, cache_hit=Decimal(0), label=None):
        asked.append((issue_chars, price, cache_hit, label))
        return estimate(issue_chars, price, cache_hit, label)

    monkeypatch.setattr(budget_estimate, "estimate", spy)
    with allure.step(f"when the child's item is sized: body {row['body']}, labels {row['labels']}"):
        cap = child_cap(item_of(row["body"], row["labels"]))
    with allure.step(f"then the estimate is asked with {row['issue_chars?']} characters and label {row['label?']}"):
        if row["issue_chars?"] == "—":
            assert row["label?"] == "—" and asked == []
        else:
            label = None if row["label?"] == "none" else row["label?"]
            assert asked == [(int(row["issue_chars?"]), Decimal("0.025"), Decimal(0), label)]
    with allure.step(f"then the gate reserves ${row['cap?']}"):
        assert cap == Decimal(row["cap?"])
