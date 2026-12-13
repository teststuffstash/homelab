"""Gate checks of the card-facts cases — carries no rule() label."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from launch.card_facts import (
    CONTEXT_REPOS,
    DOCKER_NO,
    DOCKER_YES,
    FEEDBACK_TOOL,
    ISSUE_CONTEXT,
    VERSION_SKEW,
    context_repos_line,
    docker_line,
    feedback_lines,
    issue_context_line,
)
from test_card_facts_cases import CASE_IDS, ROWS, assert_line
from test_card_facts_cases import test_a_facts_line as _case

SCHEMA = Path(__file__).resolve().parent.parent / "specs" / "context.schema.json"


def test_the_cases_are_the_rows_in_order_with_their_marks() -> None:
    params = [m for m in _case.pytestmark if m.name == "parametrize"]
    assert len(params) == 1
    ps = params[0].args[1]
    assert [p.id for p in ps] == CASE_IDS == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in ps)
    assert len(set(CASE_IDS)) == 11
    assert all(r["world"] == "launcher-vars" for r in ROWS)
    assert sum(r["fact"] == "Docker" for r in ROWS) == 2
    assert sum(r["lines?"] == "—" for r in ROWS) == 4


def test_the_constants_are_the_schemas_lines() -> None:
    facts = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["card"]["properties"]["facts"]["properties"]
    assert DOCKER_YES == facts["docker"]["x-line-yes"]
    assert DOCKER_NO == facts["docker"]["x-line-no"]
    assert CONTEXT_REPOS == facts["context_repos"]["x-line"]
    assert ISSUE_CONTEXT == facts["issue_context"]["x-line"]
    assert FEEDBACK_TOOL == facts["feedback_tool"]["x-line"]
    assert VERSION_SKEW == facts["version_skew"]["x-line"]


def test_made_by_hand() -> None:
    assert docker_line(True) == DOCKER_YES
    assert docker_line(False) == DOCKER_NO
    assert context_repos_line([]) is None
    assert context_repos_line(["https://x.test/o/a.git", "https://x.test/o/b"]) == CONTEXT_REPOS.replace("<names>", "a, b")
    assert issue_context_line("issue-7", True) == ISSUE_CONTEXT
    assert issue_context_line("issue-7", False) is None
    assert issue_context_line("research-7-x", True) is None
    assert feedback_lines("", "h", "m", "r/i:t") == []
    assert feedback_lines("https://e.test/mcp", "h", "m", "r.test:5000/i:t") == [
        FEEDBACK_TOOL.replace("<harness>", "h").replace("<model>", "m"),
        VERSION_SKEW.replace("<pin>", "t"),
    ]


def test_assert_line_reads_a_cell_as_the_legend_does() -> None:
    line = "- a `b` c d"
    assert_line(line, "a b … d")
    assert_line(line, "a b …")
    for cell in ("a b … c", "b …", "a … x …", "d … a …"):
        with pytest.raises(AssertionError):
            assert_line(line, cell)
