"""The labelled LAUNCH-CARD-FACTS case: the `direct-child` row of "Which lines a ride's card carries".

The row's `world` and `knob` cells are read from the page at collection; the four expected strings
are literals (the `card_line?` cell gives each line's lead without its prefix).
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.goal_card import goal_card
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Which lines a ride's card carries", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = ["direct-child"]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-FACTS"), id=i) for i in CASE_IDS])
def test_goal_lines(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    m = re.match(r"^--task issue-(\d+) on (\S+): ", row["knob"])
    assert m, f"knob cell not understood: {row['knob']!r}"
    n, repo = m.groups()
    with allure.step(f"when the card's goal lines are built from the parent of {repo}#{n}"):
        out = goal_card(world.answer(f"GET /repos/{repo}/issues/{n}/parent")).split("\n")
    with allure.step("then the bullet, the title line and the quoted Acceptance section are there"):
        assert out[0].startswith("- **This issue is one child of a GOAL.** ")
        assert out[1].startswith("  > #278 — Goal: platform FU build-out ")
        assert "  > ## Acceptance" in out
        assert not any(line.startswith("  > ## Goal") for line in out)
    with allure.step("then every line after the bullet is quoted and the answer ends in a line break"):
        assert all(line.startswith("  > ") for line in out[1:-1])
        assert out[-1] == ""
