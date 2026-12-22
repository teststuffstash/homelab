"""The unit fast path's replay families, old member against `scan_island.scan.wake.fast_path` (#4892).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/unit-fast-path.rulings`.
Mechanism: tests/compare_wake_fast_path.py.
"""

import sys

import allure
import pytest

from .compare_wake_fast_path import (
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


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES if c.leg == 0])
def test_the_old_side_reproduces_its_own_expected_stream(case):
    actual, expected = old_stream(case)
    assert actual == expected


def test_the_case_set_is_every_leg_of_the_five_fixtures():
    assert [c.name for c in CASES] == [
        "unit-fast-path-author/396",
        "unit-fast-path-blocked-on/396",
        "unit-fast-path-blocked-on/397",
        "unit-fast-path-blocked-on/398",
        "unit-fast-path-blocked-on/399",
        "unit-fast-path-blocked-on/400",
        "unit-fast-path-blocked-on/401",
        "fu143-fast-path-goal-head/309",
        "session-belt/fast-path/396",
        "session-belt/fast-path-probe-fail/396",
    ]
    assert len(CASES) == FLOOR


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and the fast path as one process over the recorded worlds"):
        res = result(case)
    with allure.step("Then both sides decided, and unit-fast-path.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_families():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new, result(c).doubt) for c in CASES} == {
        "unit-fast-path-author/396": ("settled", "fall through", "author"),
        "unit-fast-path-blocked-on/396": ("held", "fall through", "blocked-on"),
        "unit-fast-path-blocked-on/397": ("dispatch", "dispatch", ""),
        "unit-fast-path-blocked-on/398": ("dispatch", "dispatch", ""),
        "unit-fast-path-blocked-on/399": ("settled", "fall through", "breaker"),
        "unit-fast-path-blocked-on/400": ("held", "fall through", "source-blocked"),
        "unit-fast-path-blocked-on/401": ("dispatch", "dispatch", ""),
        "fu143-fast-path-goal-head/309": ("fall through", "fall through", "goal-head"),
        "session-belt/fast-path/396": ("held", "held", ""),
        "session-belt/fast-path-probe-fail/396": ("dispatch", "fall through", "probe-failed"),
    }


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]
SPAWN = [sys.executable, "-c", "print('spawn changes-requested|homelab|pr-3557 master')"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("unit-fast-path-blocked-on/397"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_is_a_failed_comparison():
    res = compare(_case("fu143-fast-path-goal-head/309"), SILENT)
    assert not res.decided


def test_control_a_stand_in_that_dispatches_a_human_authored_pull_request_is_an_unruled_difference():
    res = compare(_case("unit-fast-path-author/396"), SPAWN)
    assert res.decided and res.differs
    assert res.decision_text() == "old: settled; new: dispatch"
    assert "unruled difference" in verdict(res, None)


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("session-belt/fast-path/396"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_control_without_its_ruling_a_difference_is_unruled():
    res = result(_case("unit-fast-path-blocked-on/396"))
    assert res.differs
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
