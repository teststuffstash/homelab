"""Gate checks of the exit-vocabulary cases — carry no rule() label."""

from __future__ import annotations

import test_exit_vocabulary_cases as cases
from page import table_under

UNCASED = {"the ride ran"}


def test_every_case_is_a_row_and_carries_the_rule() -> None:
    assert len(cases.ROWS) == 8
    marks = cases.test_exit_vocabulary.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    ids = [p.id for p in params]
    assert ids == cases.CASE_IDS and len(ids) == 7
    assert set(ids) <= {r.id for r in table_under("Which code a verdict carries", page=cases.DISPATCH)}
    assert all(any(m.name == "rule" for m in p.marks) for p in params)


def test_the_uncased_row_is_a_row_and_not_a_case() -> None:
    row_ids = {r.id for r in cases.ROWS}
    assert UNCASED <= row_ids
    assert not UNCASED & set(cases.CASE_IDS)


def test_the_unreadable_directive_row_runs_in_the_recorded_issue_world() -> None:
    assert cases.ROW_BY_ID["an unreadable directive defers"]["world"] == "homelab-1622-issue"


def test_the_second_open_pr_row_runs_in_the_recorded_open_prs_world() -> None:
    assert cases.ROW_BY_ID["a second open PR for the issue"]["world"] == "homelab-open-prs"
