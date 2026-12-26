"""The 6 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases (homelab#4055): one per row of "The refusal comment".

id = the row's description cell; `existing` and `action?` are read from the page at collection.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.budget_refusal import keep_refusal
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The refusal comment", page=DISPATCH)
CASES = {r.id: r for r in ROWS}

BODY = "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: goal #278 — $3.0 settled + $0 live caps + $0 this dispatch = $3.0 over Budget: $1"
OLD = "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: goal #278 — $2.0 settled + $0 live caps + $0 this dispatch = $2.0 over Budget: $1"
LISTS = {
    "none": [(1, "Looks good to me.")],
    "an older body, other comments since": [(10, OLD), (11, "Looks good to me.")],
    "a legacy AGENT_BUDGET_REFUSED: comment without the marker, an older body": [
        (20, "AGENT_BUDGET_REFUSED: goal #278 — $2.0 over Budget: $1")],
    "the same body": [(30, BODY), (31, "Looks good to me.")],
    "an older body, and a later refusal comment": [
        (40, OLD), (41, "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: a later one")],
}
PATCHED = {"interleaved": 10, "legacy": 20, "two-refusals": 40}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASES])
def test_refusal_comment(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    created: list[str] = []
    patched: list[tuple[int, str]] = []

    def list_comments() -> list[tuple[int, str]]:
        if row["existing"] == "the comment list read fails":
            raise OSError("HTTP 502")
        return LISTS[row["existing"]]

    with allure.step(f"when the goal's comments are: {row['existing']}"):
        answer = keep_refusal(BODY, list_comments, created.append, lambda i, b: patched.append((i, b)))
    with allure.step(f"then the launcher writes: {row['action?']}"):
        action = row["action?"]
        if action == "create one":
            assert answer == "create" and created == [BODY] and patched == []
        elif action == "patch it in place":
            assert answer == "patch" and patched == [(PATCHED[case_id], BODY)] and created == []
        else:
            assert action == "none"
            assert answer == "none" and created == [] and patched == []
