"""Gate checks of the goal-card case — carries no rule() label."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from gh_worlds import load_gh_world
from launch.goal_card import FIRST_LINE, goal_card
from test_goal_card_cases import CASE_IDS, CASES, ROWS
from test_goal_card_cases import test_goal_lines as _case

SCHEMA = Path(__file__).resolve().parent.parent / "specs" / "context.schema.json"


def test_every_card_row_is_counted_and_the_case_has_its_row_and_mark() -> None:
    assert len(ROWS) == 7
    assert CASE_IDS == ["direct-child"]
    assert "direct-child" in CASES
    params = [m for m in _case.pytestmark if m.name == "parametrize"]
    assert len(params) == 1
    (param,) = params[0].args[1]
    assert param.id == "direct-child"
    assert any(m.name == "rule" for m in param.marks)


def test_the_row_names_the_recorded_world() -> None:
    assert CASES["direct-child"]["world"] == "homelab-278-parents"


def test_first_line_is_the_schemas() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert FIRST_LINE == schema["properties"]["card"]["properties"]["facts"]["properties"]["goal_card"]["x-first-line"]


def test_recorded_world_digest() -> None:
    world = load_gh_world("homelab-278-parents")
    text = goal_card(world.answer("GET /repos/teststuffstash/homelab/issues/291/parent"))
    assert hashlib.sha256(text.encode()).hexdigest() == "7a7857f203f46a615c0a16edb60dc75d719042d7bec709abe7dd6c05d9712fd1"
    assert len(text.removesuffix("\n").split("\n")) == 7


def test_made_by_hand() -> None:
    f = FIRST_LINE
    assert goal_card({"number": 7, "title": "T", "body": "intro\n## Goal\ng1\n\n## Other\nx\n### acceptance criteria\na1\n"}) == (
        f + "\n  > #7 — T\n  > ## Goal\n  > g1\n  > \n  > \n  > ### acceptance criteria\n  > a1\n  > \n")
    bare = f + "\n  > #7 — T\n"
    assert goal_card({"number": 7, "title": "T", "body": "nothing here"}) == bare
    assert goal_card({"number": 7, "title": "T", "body": None}) == bare
    assert goal_card({"number": 7, "title": "T", "body": "## Acceptance\na\n## Goal\ng"}) == (
        f + "\n  > #7 — T\n  > ## Acceptance\n  > a\n  > \n  > ## Goal\n  > g\n")


def test_a_missing_key_raises() -> None:
    with pytest.raises(KeyError):
        goal_card({"number": 7, "body": "x"})
