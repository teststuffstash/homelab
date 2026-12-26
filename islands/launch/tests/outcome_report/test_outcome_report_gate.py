"""Gate check of the LAUNCH-OUTCOME-GATEWAY cases — carries no rule() label: a row with no case, or a case with
no row, fails."""

from __future__ import annotations

import pytest
import test_late_report_cases as late
import test_outcome_report_cases as mod


@pytest.mark.parametrize(
    ("test", "rows"),
    [(mod.test_what_is_sent_and_whether_the_round_is_tried_again, mod.ROWS), (late.test_what_a_late_report_sends, late.ROWS)],
)
def test_every_row_has_a_case_and_every_case_a_row(test, rows) -> None:
    assert rows and len({r.id for r in rows}) == len(rows)
    params = [p for m in test.pytestmark
              if m.name == "parametrize" for p in m.args[1]]
    assert sorted(p.id for p in params) == sorted(r.id for r in rows)
    assert all(any(x.name == "rule" and x.args == ("LAUNCH-OUTCOME-GATEWAY",) for x in p.marks) for p in params)
