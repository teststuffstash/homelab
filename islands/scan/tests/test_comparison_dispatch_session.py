"""The launcher's `dispatch-phase/session` fixture, old launcher against `python -m scan_island.dispatch create`, one case per leg (homelab#4139).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/dispatch-phase-session.rulings`.
Mechanism: tests/compare_dispatch_session.py.
"""

import sys

import allure
import pytest

from .compare_dispatch_session import (
    CASES,
    FIXTURE,
    FLOOR,
    HOLDS,
    MARKERS,
    compare,
    load_rulings,
    old_run,
)
from .compare_signals import DIFFERS, Result, control, legs, verdict
from .replay import FIXTURES

_RESULTS: dict[str, Result] = {}


def result(name: str) -> Result:
    if name not in _RESULTS:
        _RESULTS[name] = compare(next(c for c in CASES if c.name == name))
    return _RESULTS[name]


def test_the_family_directory_holds_exactly_scan_and_session():
    assert {d.name for d in (FIXTURES / "dispatch-phase").iterdir() if d.is_dir()} == HOLDS == {"scan", "session"}


def test_the_fixtures_markers_are_exactly_the_runs_in_order():
    assert [m for m, _ in legs(old_run().actions)] == MARKERS, "a fixture that moved reds the comparison"


def test_the_interleaved_run_is_the_same_run_in_another_order():
    assert control(old_run(), FIXTURE / "expected" / "actions.txt") == []


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the leg {case.markers[0]!r} in the old launcher's file, and `create` as one process over the recorded worlds"):
        res = result(case.name)
    with allure.step("Then both sides decided, and dispatch-phase-session.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c.name).decided]) == FLOOR == 4


def test_a_ruling_names_a_case_of_the_fixture():
    load_rulings()


def test_the_ready_case_compares_a_request_not_nothing():
    res = result("ready")
    assert res.old == res.new or res.differs
    assert res.old[1] and res.new[1]


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────────


def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes():
    res = compare(CASES[0], [sys.executable, "-c", "import sys; sys.exit(4)"])
    assert not res.decided and "exited 4" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_new_side_with_no_request_differs_and_passes_only_with_a_ruling_stating_both_decisions():
    case = CASES[0]
    res = compare(case, [sys.executable, "-c", "print('created platform-agents/coordinator-homelab-issue-4242')"])
    assert res.decided and res.differs
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} the new side makes none"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None
    assert "new: return 0, no request" in res.decision_text()


def test_control_a_ruling_for_an_equal_case_fails():
    res = result("no-project")
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
