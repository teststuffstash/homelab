"""The 11 labelled LAUNCH-PREFLIGHT-ARM cases: the rows of "The lines of a fix round".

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
from launch.argv import Params, parse_argv
from launch.arm import ride_arming
from launch.duplicate import open_prs_call
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The lines of a fix round", page=DISPATCH)
ROW_BY_ID = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"
ISSUE = 1460
MAJOR_CELL = "#3056 with its labels replaced by the one label major; not armed (auto_merge null)"
FAILS_CELL = "the list read fails"


def read_for(cell: str, world, calls: list):
    def read(call: str):
        calls.append(call)
        if call == open_prs_call(REPO) and cell == FAILS_CELL:
            raise RuntimeError("boom")
        answer = world.answer(call)
        if call == open_prs_call(REPO) and cell == MAJOR_CELL:
            answer = copy.deepcopy(answer)
            (pr,) = [p for p in answer if p["number"] == 3056]
            pr["labels"] = [{"name": "major"}]
        return answer
    return read


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASE_IDS])
def test_arm_round_lines(case_id: str) -> None:
    row = ROW_BY_ID[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    assert row["no_arm_flag"] in ("passed", "—")
    flags: list[str] = []
    if row["ref"] != "—":
        flags += ["--ref", row["ref"]]
    if row["no_arm_flag"] == "passed":
        flags.append("--no-arm")
    flags += ["--work-branch", row["work_branch"]]
    with allure.step(f"when the launcher is called with {flags} and {row['work_branch_pr']}"):
        params = parse_argv(flags)
        assert isinstance(params, Params)
        declared = "" if row["declared"] == "—" else row["declared"]
        calls: list[str] = []
        _, no_arm, lines = ride_arming(
            REPO,
            params.ref,
            declared,
            row["recipe"],
            params.no_arm,
            ISSUE,
            params.work_branch,
            read_for(row["work_branch_pr"], world, calls),
        )
    expected = "" if row["no_arm?"] == "empty (armed)" else row["no_arm?"]
    with allure.step(f"then NO_ARM is {row['no_arm?']}"):
        assert no_arm == expected
    expected_lines = () if row["lines?"] == "—" else tuple(row["lines?"].split(" + "))
    with allure.step(f"then the lines are {expected_lines}"):
        assert lines == expected_lines
    assert row["list_read?"] in ("yes", "no")
    with allure.step(f"then the list is read: {row['list_read?']}"):
        assert calls == ([open_prs_call(REPO)] if row["list_read?"] == "yes" else [])
