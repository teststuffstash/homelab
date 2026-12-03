"""Gate check of the refusal-comment cases — carries no rule() label."""

from __future__ import annotations

from test_budget_refusal_cases import CASES, ROWS


def test_every_refusal_row_has_a_case_and_every_case_a_row() -> None:
    import test_budget_refusal_cases as mod

    assert len(ROWS) == 5 and set(CASES) == {r.id for r in ROWS}
    labelled = list(getattr(mod.test_refusal_comment, "pytestmark", []))
    assert any(m.name == "parametrize" and len(m.args[1]) == 5 and
               all(any(x.name == "rule" for x in p.marks) for p in m.args[1]) for m in labelled)
