"""The 4 labelled LAUNCH-PREFLIGHT-ARM cases: one per row of "Arming by base and recipe".

id = the row's description cell; `base`, `recipe` and `no_arm?` are read from the page at collection.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.arm import derive_no_arm
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Arming by base and recipe", page=DISPATCH)
CASES = {r.id: r for r in ROWS}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASES])
def test_arm(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    expected = "" if row["no_arm?"] == "empty (armed)" else row["no_arm?"]
    with allure.step(f"when {row['recipe']} meets base {row['base']}"):
        got = derive_no_arm(row["base"], row["recipe"])
    with allure.step(f"then NO_ARM is {row['no_arm?']}"):
        assert got == expected
