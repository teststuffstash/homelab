"""Gate check of the specs-process cases — carries no rule() label."""

from __future__ import annotations

from test_specs_process_cases import CASES, ROWS


def test_every_specs_process_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 5
    assert set(CASES) == {r.id for r in ROWS}
