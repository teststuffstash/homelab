"""The replay family `stale-armed-retry`, the old scan's block against the updater's dead-run leg (homelab#5255).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). Equality is not the acceptance: a differing case passes only with a ruling in
`comparison/stale-armed-retry.rulings` that states both sides' decisions. Mechanism: tests/compare_updater_deadrun.py.
"""

import sys

import allure
import pytest

from .compare_updater_deadrun import CASES, DIFFERS, Result, compare, load_rulings, verdict

_RESULTS: dict[str, Result] = {}


def result(case: str) -> Result:
    if case not in _RESULTS:
        _RESULTS[case] = compare(case)
    return _RESULTS[case]


def test_the_family_holds_its_seven_cases():
    assert CASES == ["failed-step-left", "fresh-death-held", "live-board", "parked-skipped", "rerun-refused",
                     "retries-exhausted", "runs-unreadable"]


@pytest.mark.parametrize("case", CASES)
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given case {case} of the stale-armed-retry family, lifted onto the recorded world pr-board"):
        res = result(case)
    with allure.step("Then both sides decided, and stale-armed-retry.rulings rules the difference"):
        problem = verdict(res, rulings.get(case))
        assert problem is None, problem


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────────


def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes():
    res = compare("live-board", [sys.executable, "-c", "import sys; sys.exit(4)"])
    assert res.failure is not None and "exited 4" in res.failure
    assert "failed comparison" in verdict(res, ("spec", res.text()))


def test_control_a_leg_that_acts_on_nothing_differs_in_decision_and_needs_the_prefix():
    res = compare("live-board", [sys.executable, "-c", "pass"])
    assert res.decisions_differ and "new: nothing" in res.text()
    assert "exactly when" in verdict(res, ("spec", res.text()))
    assert verdict(res, ("new", f"{DIFFERS} {res.text()}")) is None


def test_control_equal_decisions_refuse_the_prefix_and_a_reason_must_state_them():
    res = result("live-board")
    assert not res.decisions_differ
    assert "exactly when" in verdict(res, ("spec", f"{DIFFERS} {res.text()}"))
    assert "does not state the decision" in verdict(res, ("spec", "same acts"))


def test_control_a_ruling_for_a_case_that_does_not_differ_fails():
    res = result("live-board")
    same = Result(res.case, res.old, res.old)
    assert "does not differ" in verdict(same, ("spec", "why"))
