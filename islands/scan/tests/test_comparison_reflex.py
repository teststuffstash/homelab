"""The replay family `c9-rearm`, old member against `scan_island.review_reflex` (goal #3878 child 4).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A differing row passes only with a committed ruling in `comparison/c9-rearm.rulings`; a ruling for a
row that does not differ fails; fewer than three rows with a stream on both sides fails. Mechanism: tests/compare_reflex.py.
"""

import allure
import pytest

from .compare import Outcome, RulingError, load_rulings, parse_rulings, verdict
from .compare_reflex import FLOOR, SPEC, compare, floor_verdict, ran_on_both_sides, rows

ROWS = rows()
IDS = {r.id for r in ROWS}
_OUTCOMES: dict[str, Outcome] = {}


def outcome(row) -> Outcome:
    if row.id not in _OUTCOMES:
        _OUTCOMES[row.id] = compare(row)
    return _OUTCOMES[row.id]


def test_the_family_holds_its_three_rows():
    assert IDS == {"worker-unarmed", "major-not-armed", "awaiting-human-not-armed"}


@pytest.mark.parametrize("row", [pytest.param(r, id=r.id) for r in ROWS])
def test_comparison(row):
    rulings = load_rulings(SPEC, IDS)
    with allure.step(f"Given row {row.id} of the c9-rearm family, lifted onto the recorded world {SPEC.world}"):
        result = outcome(row)
    with allure.step(f"Then old and new agree, or {SPEC.rulings_file.name} rules the difference"):
        problem = verdict(result, rulings.get(row.id))
        assert problem is None, problem


def test_the_floor_every_row_ran_on_both_sides():
    outcomes = [outcome(r) for r in ROWS]
    problem = floor_verdict(outcomes)
    assert problem is None, problem
    assert ran_on_both_sides(outcomes) == len(ROWS) == FLOOR


def test_the_floor_fails_when_fewer_rows_ran():
    outcomes = [outcome(r) for r in ROWS]
    assert "floor is 3" in floor_verdict(outcomes[:2])
    assert "floor is 3" in floor_verdict([*outcomes[:2], Outcome(outcomes[2].old, None, "not liftable: x")])


def test_the_rulings_file_parses():
    load_rulings(SPEC, IDS)


def test_a_difference_without_a_ruling_fails_and_a_ruling_without_a_difference_fails():
    assert "unruled difference" in verdict(Outcome(b"a\n", b"b\n"), None)
    assert "unruled difference" in verdict(Outcome(b"a\n", None, "not liftable: x"), None)
    assert verdict(Outcome(b"a\n", b"b\n"), ("old", "why")) is None
    assert "does not differ" in verdict(Outcome(b"a\n", b"a\n"), ("old", "why"))


def test_a_row_that_cannot_be_lifted_is_a_difference():
    assert Outcome(b"a\n", None, "not liftable: x").differs


@pytest.mark.parametrize(
    ("line", "match"),
    [("worker-unarmed | maybe | a word outside the three", "not one of"), ("no-such-row | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", IDS, "probe.rulings")
