"""Gate check of the ground-rules cases — carries no rule() label."""

from __future__ import annotations

from test_ground_rules_cases import CASES, READS, ROWS


def test_every_ground_rules_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 4
    assert set(CASES) == {r.id for r in ROWS}
    assert {r["file"] for r in ROWS} == set(READS)
