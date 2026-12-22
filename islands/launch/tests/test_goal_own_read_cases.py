"""The 4 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The goal's own sub-issue read".

id = the row's description cell; the `sub_issue_reads` cell states every read the walk makes.
"""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from launch.goal_descendants import walk_descendants
from page import table_under
from test_goal_descendants_cases import DISPATCH, GOAL, reads_of

ROWS = table_under("The goal's own sub-issue read", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_the_goal_s_own_sub_issue_read(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    reads = reads_of(row["sub_issue_reads"])
    answers = dict(reads)
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        if call not in answers:
            pytest.fail(f"the row states no answer for {call}")
        a = answers[call]
        if isinstance(a, Exception):
            raise a
        return a

    with allure.step(f"when the walk reads the sub-issues of {GOAL}"):
        result = walk_descendants(GOAL, read)
    with allure.step("then it makes the reads the cell states, no more and no fewer"):
        assert asked == [c for c, _ in reads]
    if row["rc?"] == "0 (deferred)":
        with allure.step(f"then it defers: exit 0 and {row['line?']}"):
            assert result.deferral is not None
            assert (result.deferral.rc, result.deferral.line) == (0, row["line?"])
        with allure.step("then it gives the gate no descendant"):
            assert result.descendants == ()
    else:
        with allure.step("then it defers nothing"):
            assert result.deferral is None
            assert row["line?"] == "—"
