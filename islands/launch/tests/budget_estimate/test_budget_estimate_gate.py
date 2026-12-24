"""Gate check of the estimate cases — carries no rule() label."""

from __future__ import annotations

from test_budget_estimate_cases import CASES, ROWS


def test_every_estimate_row_has_a_case_and_every_case_a_row() -> None:
    import test_budget_estimate_cases as mod

    assert len(ROWS) == 13 and set(CASES) == {r.id for r in ROWS} and len(CASES) == len(ROWS)
    labelled = list(getattr(mod.test_estimate, "pytestmark", []))
    assert any(m.name == "parametrize" and len(m.args[1]) == len(ROWS) and
               all(any(x.name == "rule" for x in p.marks) for p in m.args[1]) for m in labelled)


def test_every_child_item_row_has_a_case_and_every_case_a_row() -> None:
    import test_budget_estimate_cases as mod

    assert len(mod.CHILD_ROWS) == 8 and list(mod.CHILD_CASES) == [r.id for r in mod.CHILD_ROWS]
