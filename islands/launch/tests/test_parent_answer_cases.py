"""The 17 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "What a parent read answers": the rows in `launcher-vars`.

id = the row's description cell; the `status` and `body` cells state the HTTP answer of the one parent read.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.directive import Deferral
from launch.goal_walk import BudgetReads, Walk, parent_call, parent_read, walk
from page import table_under
from test_base_read_cases import PARSER

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("What a parent read answers", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/circles"
ISSUE = 88


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_what_a_parent_read_answers(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    calls: list[str] = []

    def get(call: str) -> tuple[int, str]:
        calls.append(call)
        if row["status"] == "(none)":
            assert row["body"] == "(none)"
            raise OSError("no HTTP answer")
        return int(row["status"]), row["body"]

    with allure.step("when the launcher walks the parents of circles#88"):
        result = walk(REPO, ISSUE, parent_read(get), BudgetReads(str(PARSER)))
    assert calls == [parent_call(REPO, ISSUE)]
    if row["rc?"] == "0 (deferred)":
        assert row["gate_subject?"] == "—" and row["hops?"] == "—"
        assert result == Deferral(0, row["line?"])
        return
    assert row["rc?"] == "continues" and row["line?"] == "—"
    gs = row["gate_subject?"]
    if gs == "none (no card, no gate)":
        assert row["hops?"] == "—" and result == Walk(None, False, None)
    else:
        m = re.fullmatch(r"#([0-9]+)", gs)
        assert m, gs
        assert result == Walk(f"{REPO}#{m.group(1)}", True, int(row["hops?"]))
