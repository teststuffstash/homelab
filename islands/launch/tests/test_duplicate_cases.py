"""The 7 labelled LAUNCH-PREFLIGHT-DUPLICATE cases: 7 of the 9 rows of "Duplicates and the cap".

id = the row's description cell; the world is the recorded `homelab-open-prs`. The `open_prs` cell says
which one recorded body a row replaces (or that the list read fails), so `read_for` varies the answer
by the case id. The two `launcher-vars` rows are the cases of `test_wip_cap_cases.py`.
"""

from __future__ import annotations

import copy
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.directive import Deferral
from launch.duplicate import Clear, Refusal, check_duplicate, open_prs_call
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Duplicates and the cap", page=DISPATCH)
ROW_BY_ID = {r.id: r for r in ROWS}
CASE_IDS = [
    "MENTION_ONLY", "STRONG_LINK", "RESUME_MATCH", "RESUME_MISMATCH", "MIDWORD_MENTION", "DUPLICATE_PRS",
    "the list read fails",
]
REPO = "teststuffstash/homelab"
REPLACED = {"MIDWORD_MENTION": "unresolved #1988", "DUPLICATE_PRS": "Fixes #4222"}


def read_for(case_id: str, world):
    def read(call: str):
        if case_id == "the list read fails" and call == open_prs_call(REPO):
            raise RuntimeError("boom")
        answer = world.answer(call)
        if case_id in REPLACED and call == open_prs_call(REPO):
            answer = copy.deepcopy(answer)
            (pr,) = [p for p in answer if p["number"] == 3056]
            pr["body"] = REPLACED[case_id]
        return answer
    return read


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-DUPLICATE"), id=i) for i in CASE_IDS])
def test_duplicates(case_id: str) -> None:
    row = ROW_BY_ID[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    issue = int(row["issue"].removeprefix("#"))
    work_branch = "" if row["work_branch"] == "—" else row["work_branch"].split(", ")[0]
    assert row["running"] == "—"
    with allure.step(f"when {row['open_prs']} and the work branch is {row['work_branch']}"):
        result = check_duplicate(REPO, issue, work_branch, read_for(case_id, world))
    rc_cell = row["rc?"]
    with allure.step(f"then the pre-flight answers {rc_cell}"):
        if rc_cell == "continues":
            assert isinstance(result, Clear)
        elif rc_cell == "0 (deferred)":
            assert isinstance(result, Deferral) and result.rc == 0
        else:
            assert isinstance(result, Refusal) and result.rc == int(rc_cell)
    line_cell = row["line?"]
    with allure.step(f"then the line is {line_cell}"):
        line = result.stderr if isinstance(result, Refusal) else result.line
        assert line is None if line_cell == "—" else line == line_cell
