"""The 8 labelled LAUNCH-PREFLIGHT-ARM cases: the rows of "The base and the overrides".

id = the row's description cell; the flags, the declaration and the recipe are the row's whole condition.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.argv import Params, parse_argv
from launch.arm import base_and_no_arm
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The base and the overrides", page=DISPATCH)
ROW_BY_ID = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASE_IDS])
def test_arm_override(case_id: str) -> None:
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
        base, no_arm = base_and_no_arm(params.ref, declared, row["recipe"], params.no_arm)
    expected = "" if row["no_arm?"] == "empty (armed)" else row["no_arm?"]
    with allure.step(f"then the base is {row['base?']} and NO_ARM is {row['no_arm?']}"):
        assert base == row["base?"]
        assert no_arm == expected
