"""Gate check of the recipe cases — carries no rule() label."""

from __future__ import annotations

from test_recipe_cases import CASES, ROWS


def test_every_recipe_row_has_a_case_and_every_case_a_row() -> None:
    import test_recipe_cases as mod

    assert len(ROWS) == 6 and set(CASES) == {r.id for r in ROWS}
    labelled = [
        m for m in getattr(mod.test_recipe_selection_and_splice, "pytestmark", [])
    ]
    assert any(m.name == "parametrize" and len(m.args[1]) == 6 and
               all(any(x.name == "rule" for x in p.marks) for p in m.args[1]) for m in labelled)
