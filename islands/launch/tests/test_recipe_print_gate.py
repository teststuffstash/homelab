"""Gate check of the "The class and the marker" / "What a choice prints" cases — carries no rule() label."""

from __future__ import annotations

import test_recipe_print_cases as mod


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    for table, fn, n in (("The class and the marker", mod.test_recipe_class_and_marker, 6),
                         ("What a choice prints", mod.test_recipe_what_a_choice_prints, 9)):
        ids = [mod._id(r) for r in mod.raw_table(table)]
        params = next(m for m in fn.pytestmark if m.name == "parametrize").args[1]
        assert len(ids) == n and len(set(ids)) == n
        assert [p.id for p in params] == ids
        assert all(any(x.name == "rule" for x in p.marks) for p in params)
