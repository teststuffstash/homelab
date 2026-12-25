"""Gate check of the LAUNCH-OUTCOME-FOLLOW cases — carries no rule() label: a row with no case, or a case with
no row, fails."""

from __future__ import annotations

import pytest
import test_follow_run_cases as mod


@pytest.mark.parametrize(
    ("test", "rows", "count"),
    [(mod.test_what_a_follow_does, mod.DOES, 8), (mod.test_when_a_follow_ends, mod.ENDS, 12)],
)
def test_every_row_has_a_case_and_every_case_a_row(test, rows, count) -> None:
    assert len(rows) == count == len({r.id for r in rows})
    params = [p for m in test.pytestmark if m.name == "parametrize" for p in m.args[1]]
    assert sorted(p.id for p in params) == sorted(r.id for r in rows)
    assert all(any(x.name == "rule" and x.args == ("LAUNCH-OUTCOME-FOLLOW",) for x in p.marks) for p in params)
