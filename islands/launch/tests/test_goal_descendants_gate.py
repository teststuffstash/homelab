"""Gate checks of the descendant-walk cases — carries no rule() label."""

from __future__ import annotations

import pytest

import test_goal_children_cases as children
import test_goal_descendants_cases as mod
from launch.goal_children import Descendant, count_children
from launch.goal_descendants import Descendants, sub_issues_call, walk_descendants


def test_every_row_has_its_case_and_every_case_its_row() -> None:
    labelled = list(getattr(mod.test_the_descendants_the_walk_gives, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in mod.ROWS] == mod.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(mod.CASE_IDS)) == 9
    assert all(r["world"] == "launcher-vars" for r in mod.ROWS)


def test_the_gate_table_has_21_rows() -> None:
    assert len(children.ROWS) == 21


def test_a_read_the_cell_does_not_state_fails_its_case() -> None:
    row = mod.CASES["a goal with no sub-issue"]
    answers = dict(mod.reads_of(row["sub_issue_reads"]))
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        if call not in answers:
            raise AssertionError(call)
        return answers[call]

    assert walk_descendants(mod.GOAL, read) == Descendants((), False)
    assert asked == [sub_issues_call("teststuffstash/homelab", 600)]


def test_the_answer_feeds_the_gate_unchanged() -> None:
    d = Descendants((Descendant("o/r#1", True, frozenset()),), True)
    assert count_children(d.descendants, None, descendant_failed=d.descendant_failed)[0].key == "o/r#1"


@pytest.mark.parametrize("answer", [
    {"a": 1}, [1], [{"number": True, "state": "open", "labels": [], "repository_url": "https://x/repos/o/r"}],
    [{"number": 2, "state": "OPEN", "labels": [], "repository_url": "https://x/repos/o/r"}],
    [{"number": 2, "state": "open", "labels": [], "repository_url": "https://x/nope"}],
    [{"number": 2, "state": "open", "labels": [], "repository_url": 3}],
])
def test_other_answers_fail_the_read(answer) -> None:
    assert walk_descendants("o/r#1", lambda c: answer) == Descendants((), True)


def test_a_call_that_gets_no_answer_fails() -> None:
    def boom(c: str):
        raise OSError("down")

    assert walk_descendants("o/r#1", boom) == Descendants((), True)
