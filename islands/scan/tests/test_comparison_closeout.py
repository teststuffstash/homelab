"""The merged-closeout replay families, old member against the merged-closeout entry (Goal #4884, child #4890).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never copied, rule 4).
A differing row passes only with a line in `comparison/closeout.rulings`; a ruling for a row that does not differ fails.
Mechanism and the facts compared: tests/compare_closeout.py.
"""

import allure
import pytest

from .compare_closeout import IDS, TABLE_ROWS, Facts, compared, load_rulings, old_facts, verdict


def test_the_comparison_holds_the_four_actions_families_and_the_table_rows():
    assert len(IDS) == 4 + len(TABLE_ROWS) and len(set(IDS)) == len(IDS) and len(TABLE_ROWS) == 13


@pytest.mark.parametrize("row_id", IDS)
def test_the_old_member_reproduces_its_own_expected_stream(row_id):
    assert old_facts(row_id)[1], f"{row_id}: the old member no longer prints the family's expected stream"


@pytest.mark.parametrize("row_id", IDS)
def test_old_and_new_agree_or_a_ruling_rules_the_difference(row_id):
    rulings = load_rulings(set(IDS))
    with allure.step(f"Given row {row_id}, lifted onto the recorded world closeout"):
        old, new = compared(row_id)
    with allure.step("Then the facts agree, or closeout.rulings rules the difference"):
        result = verdict(old, new, rulings.get(row_id))
        assert result is None, result


def test_the_rulings_file_parses():
    load_rulings(set(IDS))


def test_a_difference_without_a_ruling_fails_and_a_ruling_without_a_difference_fails():
    a, b = Facts(("unit:1",)), Facts(())
    assert verdict(a, b, None) is not None
    assert verdict(a, b, ("new", "why")) is None
    assert verdict(a, a, ("new", "why")) is not None
    assert verdict(a, a, None) is None
