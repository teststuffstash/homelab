"""Gate check of the LAUNCH-OUTCOME-GATEWAY cases — carries no rule() label: a row with no case, or a case with
no row, fails."""

from __future__ import annotations

import test_outcome_report_cases as mod


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    rows = mod.ROWS
    assert rows and len({r.id for r in rows}) == len(rows)
    params = [p for m in mod.test_what_is_sent_and_whether_the_round_is_tried_again.pytestmark
              if m.name == "parametrize" for p in m.args[1]]
    assert sorted(p.id for p in params) == sorted(r.id for r in rows)
    assert all(any(x.name == "rule" and x.args == ("LAUNCH-OUTCOME-GATEWAY",) for x in p.marks) for p in params)
