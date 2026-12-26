"""The 2 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The walk": the rows over `homelab-278-parents`.

id = the row's description cell; `world`, `issue`, `gate_subject?` and `hops?` are read from the page.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.goal_walk import BudgetReads, Walk, walk
from page import table_under
from test_base_read_cases import PARSER

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The walk", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = ["bucket-child", "direct-child"]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_walk(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    prefix = "homelab#"
    assert row["issue"].startswith(prefix) and row["issue"][len(prefix):].isdigit(), row["issue"]
    repo, n = "teststuffstash/homelab", int(row["issue"][len(prefix):])
    with allure.step(f"when the launcher walks the parents of {row['issue']}"):
        result = walk(repo, n, world.answer, BudgetReads(str(PARSER)))
    with allure.step(f"then the gate reads {row['gate_subject?']} after {row['hops?']} hops"):
        assert isinstance(result, Walk) and result.gated
        assert result.subject == repo + row["gate_subject?"]
        assert result.hops == int(row["hops?"])
