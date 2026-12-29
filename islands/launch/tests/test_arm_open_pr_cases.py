"""The 9 labelled LAUNCH-PREFLIGHT-ARM cases: the rows of "A fix round's open PR".

id = the row's description cell; the world is the recorded `homelab-open-prs`. The `work_branch_pr`
cell says which recorded PR's labels a row replaces, or that the list read fails.
"""

from __future__ import annotations

import copy
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.arm import derive_no_arm, fix_round_arming
from launch.duplicate import open_prs_call
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("A fix round's open PR", page=DISPATCH)
ROW_BY_ID = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"
MAJOR = {"major-arm-guard-armed-major": 4226, "major-arm-guard-unarmed-major": 3056,
         "an un-armed major PR under a base that does not arm": 3056}
NOT_READ = "an un-armed major PR under a base that does not arm"
UNREADABLE = "major-arm-guard-unreadable"


LABELS_NULL = "#4226 with its labels replaced by null; auto-merge armed"
NOT_A_LIST = "the list's answer is a JSON object"


def read_for(case_id: str, world, calls: list, cell: str = ""):
    def read(call: str):
        calls.append(call)
        if case_id == UNREADABLE and call == open_prs_call(REPO):
            raise RuntimeError("boom")
        answer = world.answer(call)
        if call == open_prs_call(REPO) and cell == NOT_A_LIST:
            return {}
        if call == open_prs_call(REPO) and cell == LABELS_NULL:
            answer = copy.deepcopy(answer)
            (pr,) = [p for p in answer if p["number"] == 4226]
            pr["labels"] = None
        if case_id in MAJOR and call == open_prs_call(REPO):
            answer = copy.deepcopy(answer)
            (pr,) = [p for p in answer if p["number"] == MAJOR[case_id]]
            pr["labels"] = [{"name": "major"}]
        return answer
    return read


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASE_IDS])
def test_arm_open_pr(case_id: str) -> None:
    row = ROW_BY_ID[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    if case_id in MAJOR:
        assert f"#{MAJOR[case_id]} with its labels replaced" in row["work_branch_pr"]
    with allure.step(f"when the work branch is {row['work_branch']} and {row['work_branch_pr']}"):
        calls: list[str] = []
        got, lines = fix_round_arming(
            REPO, row["work_branch"], derive_no_arm(row["base"], row["recipe"]), read_for(case_id, world, calls, row["work_branch_pr"])
        )
    expected = "" if row["no_arm?"] == "empty (armed)" else row["no_arm?"]
    with allure.step(f"then NO_ARM is {row['no_arm?']}"):
        assert got == expected
    expected_lines = () if row["line?"] == "—" else (row["line?"],)
    with allure.step(f"then the lines are {expected_lines}"):
        assert lines == expected_lines
    with allure.step("then the list is read only when it can change the arming"):
        assert calls == ([] if case_id == NOT_READ else [open_prs_call(REPO)])
