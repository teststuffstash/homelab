"""The 2 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "A write of the refusal comment that fails".

id = the row's description cell; the `existing` and `write` cells state the case. The goal is homelab#600,
over its budget; the write fails with an error that is no `OSError`.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.gh_read import ReadFailed
from launch.goal_children import LedgerEntry
from launch.goal_step import Reads, Writes, goal_step
from page import table_under
from test_base_read_cases import PARSER
from test_goal_descendants_cases import reads_of
from test_goal_step_cases import BODY, LISTS, REPO, parents_of

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("A write of the refusal comment that fails", page=DISPATCH)
CASES = {r.id: r for r in ROWS}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASES])
def test_a_write_of_the_refusal_comment_that_fails(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    goal = parents_of("#600 (task/goal; Budget: 1)")[0]
    subs = dict(reads_of("homelab#600 → homelab#1001 (closed, agent/done); homelab#1001 → none", BODY))
    sent: list[str] = []

    def create(_goal: str, _text: str) -> None:
        sent.append("one create")
        if row["write"] == "the create fails":
            raise ReadFailed(row["write"])

    def patch(_goal: str, _id: int, _text: str) -> None:
        sent.append("one patch")
        if row["write"] == "the patch fails":
            raise ReadFailed(row["write"])

    with allure.step(f"when the goal is over its budget and {row['write']}"):
        ans = goal_step(
            REPO, 509,
            Reads(lambda _call: goal, subs.__getitem__,
                  lambda keys: {k: LedgerEntry(Decimal("3")) for k in keys}, lambda _goal: LISTS[row["existing"]]),
            Writes(create, patch),
            str(PARSER),
        )

    with allure.step(f"then it sends {row['sent?']} and no other write, and the refusal stands"):
        assert sent == row["sent?"].split(", ")
        assert ans.verdict == "exhausted" and ans.exit == row["rc?"]
        assert ans.lines == (row["line?"],)
