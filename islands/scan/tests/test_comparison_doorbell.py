"""The replay family `doorbell`, old member against `scan_island.scan.wake.collapse` and `scan_island.scan.wake.switchboard` (homelab#4891).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no ruling
passes. A differing case passes only with a ruling in `comparison/doorbell.rulings`. Mechanism: tests/compare_doorbell.py.
"""

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_doorbell import (
    CASES,
    DIFFERS,
    FAMILY,
    FLOOR,
    Result,
    compare,
    floor_verdict,
    load_rulings,
    verdict,
)

IDS = set(CASES)
_RESULTS: dict[str, Result] = {}


def result(case: str) -> Result:
    if case not in _RESULTS:
        _RESULTS[case] = compare(case)
    return _RESULTS[case]


def test_the_family_holds_its_eight_fixtures_and_the_shared_bridge():
    held = {d.name for d in FAMILY.iterdir() if d.is_dir()}
    assert held == IDS
    assert {d for d in held if (FAMILY / d / "fixture.yaml").is_file()} == IDS - {"switchboard-shared"}


@pytest.mark.parametrize("case", [pytest.param(c, id=c) for c in CASES])
def test_comparison(case):
    rulings = load_rulings(IDS)
    with allure.step(f"Given case {case} of the doorbell family, the old member's directory and the components' runs"):
        res = result(case)
    with allure.step("Then both sides decided, and doorbell.rulings rules the difference"):
        problem = verdict(res, rulings.get(case))
        assert problem is None, problem


def test_the_goal_fast_path_is_ruled_new_and_the_fanout_old():
    rulings = load_rulings(IDS)
    assert rulings["goal-fast-path"][0] == "new"
    assert result("goal-fast-path").new == "not built"
    assert rulings["fanout"][0] == "old"
    assert set(rulings) == {c for c in CASES if result(c).differs}


def test_the_floor_every_case_was_decided_on_both_sides():
    results = [result(c) for c in CASES]
    assert floor_verdict(results) is None
    assert sum(1 for r in results if r.decided) == len(CASES) == FLOOR


def test_the_floor_fails_when_fewer_cases_were_decided():
    results = [result(c) for c in CASES]
    assert f"floor is {FLOOR}" in floor_verdict(results[:-1])


def test_the_rulings_file_parses():
    load_rulings(IDS)


def test_an_undecided_case_is_red_whatever_its_ruling():
    r = result("collapse")
    undecided = Result(r.case, r.old, None, "the collapse exited 1: boom")
    assert "failed comparison" in verdict(undecided, ("old", "any"))
    assert "failed comparison" in verdict(undecided, None)


def test_a_difference_without_a_ruling_is_red_and_a_ruling_must_state_both_decisions():
    r = result("switchboard-routed")
    differing = Result(r.case, r.old, "1: ring {}")
    assert "unruled difference" in verdict(differing, None)
    assert "does not start" in verdict(differing, ("old", f"{differing.text()}: why"))
    assert "does not state both decisions" in verdict(differing, ("old", f"{DIFFERS} why"))
    assert verdict(differing, ("old", f"{DIFFERS} {differing.text()}: why")) is None


def test_a_ruling_for_an_equal_case_fails():
    r = result("switchboard-routed")
    assert "does not differ" in verdict(r, ("old", "why"))


@pytest.mark.parametrize(
    ("line", "match"),
    [("fanout | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", IDS, "probe.rulings")
