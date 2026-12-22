"""The `ci-red` replay families and the `arbitrate` family's `no-op-after-directive-cired-*` cases, old member against the `ci-red` entry and the escalation (`SCAN-CLAUSE-PR`).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/ci-red.rulings`.
Mechanism: tests/compare_scan_pr_ci_red.py.
"""

import sys

import allure
import pytest

from .compare_scan_pr_ci_red import (
    CASES,
    DIFFERS,
    FLOOR,
    Case,
    Result,
    compare,
    load_rulings,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(name: str) -> Case:
    return next(c for c in CASES if c.name == name)


def test_the_case_set_is_every_row_of_the_families_and_the_three_arbitrate_cases():
    assert len(CASES) == FLOOR == 34
    by_family: dict[str, int] = {}
    for c in CASES:
        by_family[c.family] = by_family.get(c.family, 0) + 1
    assert by_family == {
        "ci-red-fleet-hold": 13,
        "ci-red-arbitrate-belt": 7,
        "ci-red-human-ruling-hold": 3,
        "ci-red-goal-head-excluded": 1,
        "ci-red-rounds-sibling-mention": 1,
        "ci-red-stale-sha-escalates": 1,
        "ci-red-stale-sha-hold": 1,
        "ci-red-rounds-two-channels": 4,
        "arbitrate": 3,
    }


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_the_old_side_reproduces_its_own_expected_stream(case):
    actual, expected = old_stream(case)
    assert actual == expected


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name}, and the entry and the escalation as two processes over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and ci-red.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_families():
    load_rulings()


def test_the_differing_cases_are_exactly_the_ruled_ones():
    assert sorted(c.name for c in CASES if result(c).differs) == sorted(load_rulings())


def test_the_decisions_of_the_cases_the_old_member_does_not_hold():
    assert {c.id: (result(c).old, result(c).new) for c in CASES if c.family == "arbitrate"} == {
        "no-op-after-directive-cired-first": ("re-run 3", "re-run 3"),
        "no-op-after-directive-cired-second": ("escalate", "escalate"),
        "no-op-after-directive-cired-undirected": ("escalate", "escalate"),
    }


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]
UNIT = [sys.executable, "-c", "print('unit ci-red|homelab|pr-3557 goal/3490-scan-island-worlds')"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("ci-red-goal-head-excluded/ci-red-goal-head-excluded"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_stand_in_that_prints_a_unit_where_the_old_member_holds_is_an_unruled_difference():
    res = compare(_case("ci-red-goal-head-excluded/ci-red-goal-head-excluded"), UNIT)
    assert res.decided and res.differs and res.decision_text() == "old: nothing; new: unit"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_silent_stand_in_differs_from_every_case_that_prints_a_decision():
    res = compare(_case("ci-red-fleet-hold/content-negative"), SILENT)
    assert res.decided and res.differs and res.decision_text() == "old: unit; new: nothing"


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("ci-red-fleet-hold/content-negative"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
