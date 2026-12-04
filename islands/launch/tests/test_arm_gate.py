"""Gate checks of the arming cases — carry no rule() label."""

from __future__ import annotations

import os

import pytest

import test_arm_cases
from launch.arm import derive_no_arm
from page import table_under
from test_arm_cases import CASES, DISPATCH, ROWS


def test_every_arming_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 4 and set(CASES) == {r.id for r in ROWS}
    marks = test_arm_cases.test_arm.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)


def test_the_open_pr_table_has_4_rows_and_no_case() -> None:
    rows = table_under("A fix round's open PR", page=DISPATCH)
    assert len(rows) == 4 and not {r.id for r in rows} & set(CASES)


def test_the_stated_answers() -> None:
    assert derive_no_arm("feature-x", "research") == "1"
    assert derive_no_arm("goal/7-x", "build") == ""
    assert derive_no_arm("masterx", "fix") == "1"


def test_no_environment_read_and_no_output(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for key in list(os.environ):
        monkeypatch.delenv(key)
    assert derive_no_arm("master", "fix") == ""
    assert derive_no_arm("feature-x", "fix") == "1"
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""
