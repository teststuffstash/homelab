"""The 2 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The descendants of a recorded goal tree":
the walk over the recorded world `homelab-3480-sub-issues`, through the strict reader.

id = the row's description cell; `world`, `goal`, `descendants?`, `failed_read?`, `rc?` and `line?` are read from the page.
"""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.goal_descendants import walk_descendants
from page import table_under
from test_goal_descendants_cases import DISPATCH, descendants_of

ROWS = table_under("The descendants of a recorded goal tree", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_a_recorded_goal_tree(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    prefix = "homelab#"
    assert row["goal"].startswith(prefix) and row["goal"][len(prefix):].isdigit(), row["goal"]
    goal = f"{REPO}#{row['goal'][len(prefix):]}"
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        if call not in world.answers:  # a call the world does not name is a read that fails
            raise RuntimeError(f"the world records no answer for {call}")
        return (world.answer(call), None)

    with allure.step(f"when the walk reads the sub-issues of {goal}"):
        result = walk_descendants(goal, read)
    if row["rc?"] == "0 (deferred)":
        with allure.step(f"then it defers: exit 0 and {row['line?']}"):
            assert result.deferral is not None
            assert (result.deferral.rc, result.deferral.line) == (0, row["line?"])
    else:
        with allure.step("then it defers nothing"):
            assert result.deferral is None
            assert row["line?"] == "—"
    with allure.step(f"then descendants = {row['descendants?']}"):
        assert result.descendants == descendants_of(row["descendants?"])
    with allure.step(f"then failed_read = {row['failed_read?']}"):
        assert result.descendant_failed == (row["failed_read?"] == "a descendant fetch")
        assert (result.deferral is not None) == (row["failed_read?"] == "the goal's own read")
    if row["descendants?"] != "—":
        with allure.step("then the walk made exactly the calls the world's provenance names, each once"):
            assert sorted(asked) == sorted(e["call"] for e in world.provenance["calls"])
