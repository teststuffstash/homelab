"""The `goal` replay family's decompose and trigger (a), (c), (e) rows, old member against the goal entry (Goal #4884, child #4888).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never copied, rule 4).
A differing row passes only with a line in `comparison/goal-lane.rulings`; a ruling for a row that does not differ fails.
Mechanism and the facts compared: tests/compare_goal_lane.py.
"""

import allure
import pytest

from .compare_goal_lane import (
    DECOMPOSE_IDS,
    IDS,
    TRIGGER_IDS,
    Facts,
    compared,
    load_rulings,
    old_facts,
    verdict,
)
from .page import params, tables
from .rules import SPECS

PAGE = tables(SPECS / "scan-decision.md")
PAGE_TRIGGER = {r.id.removeprefix("⚖ ") for r in params(PAGE, "Does the Goal's tree wake its checkpoint?")[1]}
PAGE_DECOMPOSE = {r.id.removeprefix("⚖ ") for r in params(PAGE, "Does a queued Goal decompose?")[1]}


def test_the_comparison_holds_twenty_one_rows():
    assert len(IDS) == 21 and len(set(IDS)) == 21
    assert len(TRIGGER_IDS) == 19 and DECOMPOSE_IDS == ["base-master-pass", "base-required"]


@pytest.mark.parametrize("row_id", IDS)
def test_the_old_member_reproduces_its_own_expected_stream(row_id):
    assert old_facts(row_id)[1], f"{row_id}: the composed old clause no longer prints expected/{row_id}.txt"


@pytest.mark.parametrize("row_id", ["base-required"])
def test_a_decompose_row_of_the_family_is_a_row_of_the_page(row_id):
    assert row_id in PAGE_DECOMPOSE, PAGE_DECOMPOSE


@pytest.mark.parametrize("row_id", IDS)
def test_old_and_new_agree_or_a_ruling_rules_the_difference(row_id):
    rulings = load_rulings(set(IDS))
    with allure.step(f"Given row {row_id} of the goal family, lifted onto its recorded world"):
        old, new = compared(row_id)
    with allure.step("Then the facts agree, or goal-lane.rulings rules the difference"):
        result = verdict(old, new, rulings.get(row_id))
        assert result is None, result


def test_the_rulings_file_parses():
    load_rulings(set(IDS))


def test_a_difference_without_a_ruling_fails_and_a_ruling_without_a_difference_fails():
    a = Facts(frozenset({"goal-checkpoint"}), ("findings 5",), False, False, False, False)
    b = Facts(frozenset(), (), False, False, False, False)
    assert "unruled difference" in verdict(a, b, None)
    assert "unruled difference" in verdict(a, Facts(frozenset(), (), False, False, False, False, "not liftable: x"), None)
    assert verdict(a, b, ("old", "why")) is None
    assert "does not differ" in verdict(a, a, ("old", "why"))
