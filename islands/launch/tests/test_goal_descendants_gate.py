"""Gate checks of the descendant-walk cases — carries no rule() label."""

from __future__ import annotations

import pytest

import test_goal_children_cases as children
import test_goal_descendants_cases as mod
from launch.goal_children import Descendant, count_children
from launch.goal_descendants import Descendants, deferral_of, walk_descendants


def test_every_row_has_its_case_and_every_case_its_row() -> None:
    labelled = list(getattr(mod.test_the_descendants_the_walk_gives, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in mod.ROWS] == mod.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(mod.CASE_IDS)) == 9
    assert all(r["world"] == "launcher-vars" for r in mod.ROWS)


def test_every_own_read_row_has_its_case_and_every_case_its_row() -> None:
    import test_goal_own_read_cases as own

    labelled = list(getattr(own.test_the_goal_s_own_sub_issue_read, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in own.ROWS] == own.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(own.CASE_IDS)) == 4
    assert all(r["world"] == "launcher-vars" for r in own.ROWS)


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
    assert asked == ["GET /repos/teststuffstash/homelab/issues/600/sub_issues?per_page=100"]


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
    goal_call = "GET /repos/o/r/issues/1/sub_issues?per_page=100"
    # the goal's own read: a deferral, no descendant
    assert walk_descendants("o/r#1", lambda c: (answer, None)) == Descendants((), False, deferral_of(goal_call))
    # below the goal: the other reads' descendants, descendant_failed set
    ok = [{"number": 2, "state": "open", "labels": [], "repository_url": "https://x/repos/o/r"}]
    got = walk_descendants("o/r#1", lambda c: (ok, None) if c == goal_call else (answer, None))
    assert got == Descendants((Descendant("o/r#2", False, frozenset()),), True)


def test_a_call_that_gets_no_answer_fails() -> None:
    def boom(c: str):
        raise OSError("down")

    goal_call = "GET /repos/o/r/issues/1/sub_issues?per_page=100"
    assert walk_descendants("o/r#1", boom) == Descendants((), False, deferral_of(goal_call))
    ok = [{"number": 2, "state": "open", "labels": [], "repository_url": "https://x/repos/o/r"}]

    def below(c: str):
        if c == goal_call:
            return ok, None
        raise OSError("down")

    assert walk_descendants("o/r#1", below) == Descendants((Descendant("o/r#2", False, frozenset()),), True)


def test_every_pages_row_has_its_case_and_every_case_its_row() -> None:
    import test_goal_pages_cases as pages

    labelled = list(getattr(pages.test_a_sub_issue_answer_s_pages, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in pages.ROWS] == pages.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(pages.CASE_IDS)) == 3
    assert all(r["world"] == "launcher-vars" for r in pages.ROWS)


def test_a_call_without_per_page_is_not_a_stated_read() -> None:
    row = mod.CASES["a goal with no sub-issue"]
    stated = [c for c, _ in mod.reads_of(row["sub_issue_reads"])]
    assert stated == ["GET /repos/teststuffstash/homelab/issues/600/sub_issues?per_page=100"]


@pytest.mark.parametrize("link", [
    '<https://x/y?page=2>; rel="next"',
    '<https://x/y?page=1>; rel="prev", <https://x/y?page=3>; rel="next", <https://x/y?page=9>; rel="last"',
    '<https://x/y?page=2>; rel=next',
])
def test_a_link_header_naming_next_fails_the_read(link) -> None:
    goal_call = "GET /repos/o/r/issues/1/sub_issues?per_page=100"
    assert walk_descendants("o/r#1", lambda c: ([], link)) == Descendants((), False, deferral_of(goal_call))


@pytest.mark.parametrize("link", [None, '<https://x/y?page=1>; rel="prev", <https://x/y?page=1>; rel="first"'])
def test_a_link_header_naming_no_next_is_whole(link) -> None:
    assert walk_descendants("o/r#1", lambda c: ([], link)) == Descendants((), False)
