"""Gate checks of the Base: read cases — carry no rule() label."""

from __future__ import annotations

from launch.base_read import BaseRead, read_base
from test_base_read_cases import BODIES, CASES, PARSER, ROWS


def test_every_base_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 3 and set(CASES) == set(BODIES) == {r.id for r in ROWS}


def test_a_block_without_base_answers_master_and_arms() -> None:
    r = read_base("teststuffstash/homelab#1460", "---\nTouches: a\n---\n\nx\n", str(PARSER))
    assert r == BaseRead("master", True, [])


def test_a_declared_non_goal_base_does_not_arm() -> None:
    r = read_base("o/r#1", "", str(PARSER), lambda argv, stdin: (0, "feature/x\n", ""))
    assert isinstance(r, BaseRead) and r.base == "feature/x" and not r.arm
