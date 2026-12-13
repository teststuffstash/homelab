"""The 11 labelled LAUNCH-PREFLIGHT-ARM cases: the rows of "What the arming says".

id = the row's description cell; the flags, the declaration and the recipe are the row's whole condition.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.argv import Params, parse_argv
from launch.arm import arm_lines
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("What the arming says", page=DISPATCH)
ROW_BY_ID = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASE_IDS])
def test_arm_lines(case_id: str) -> None:
    row = ROW_BY_ID[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["no_arm_flag"] in ("passed", "—")
    flags: list[str] = []
    if row["ref"] != "—":
        flags += ["--ref", row["ref"]]
    if row["no_arm_flag"] == "passed":
        flags.append("--no-arm")
    with allure.step(f"when the launcher is called with {flags}"):
        params = parse_argv(flags)
        assert isinstance(params, Params)
        declared = "" if row["declared"] == "—" else row["declared"]
        got = arm_lines(params.ref, declared, row["recipe"], params.no_arm, 1460)
    expected = () if row["lines?"] == "—" else tuple(row["lines?"].split(" + "))
    with allure.step(f"then the lines are {expected}"):
        assert got == expected
