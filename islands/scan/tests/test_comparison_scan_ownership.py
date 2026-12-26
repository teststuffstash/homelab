"""The scan's replay family `clause-coverage` (against `python -m scan_island.scan`, the ownership entry), old member
against new entry (homelab#4179).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/clause-coverage.rulings`. Mechanism: tests/compare_scan_ownership.py.
"""

import re
import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_scan_ownership import (
    CASES,
    DIFFERS,
    FAMILY_DIR,
    FIXTURES,
    FLOOR,
    ROW_BY_ID,
    STATES,
    Case,
    Result,
    agent_labels,
    compare,
    family_issue,
    family_prs,
    load_rulings,
    old_lines,
    old_stream,
    verdict,
)
from .test_scan_ownership import ticks

_RESULTS: dict[str, Result] = {}


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(name: str) -> Case:
    return next(c for c in CASES if c.name == name)


# ── the adapter's positive control and the inputs ────────────────────────────────────────────────────


def test_the_adapter_drives_the_family_case_as_it_stands():
    assert old_stream()
    assert FAMILY_DIR == FIXTURES / "clause-coverage"


def test_the_old_stream_holds_exactly_the_nine_states_once_each():
    assert [s for s, _n, _o in old_lines(old_stream())] == STATES
    assert len(CASES) == FLOOR == 9


@pytest.mark.parametrize("state", STATES)
def test_the_family_issue_carries_the_page_row_s_agent_labels(state):
    [(_s, n, _o)] = [x for x in old_lines(old_stream()) if x[0] == state]
    assert agent_labels(family_issue(n)) == sorted(t for t in ticks(ROW_BY_ID[state].values[1]) if t.startswith("agent/"))


def test_the_frozen_family_pr_is_the_page_row_s_pr_cell():
    [(_s, n, _o)] = [x for x in old_lines(old_stream()) if x[0] == "review-frozen"]
    assert n == 85
    [pr] = family_prs()
    assert re.search(rf"#{n}\b", pr["body"])
    assert pr["autoMergeRequest"] is not None
    assert pr["reviewDecision"] == "APPROVED" and pr["mergeStateStatus"] == "BEHIND"
    assert pr["statusCheckRollup"] and all(c["conclusion"] == "SUCCESS" for c in pr["statusCheckRollup"])
    cell = ROW_BY_ID["review-frozen"].values[4]
    assert "armed" in cell and "APPROVED" in cell and "BEHIND" in cell and "every check SUCCESS" in cell


# ── the comparison ───────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of state {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and clause-coverage.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR == 9


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_computed_ones():
    got = {c.name: (result(c).old, result(c).new) for c in CASES}
    owners = {
        "queued": "queued-dispatch",
        "queued-goal": "queued-dispatch",
        "in-progress": "c4c5-redispatch",
        "review": "review-phantom",
        "review-no-fix": "review-phantom",
        "review-frozen": "frozen-open-pr",
        "blocked": "none",
        "error": "none",
        "done": "none",
    }
    assert got == {k: (v, v) for k, v in owners.items()}


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
NONE_LINE = [sys.executable, "-c", "print('owner teststuffstash/homelab#900001 none')"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("queued"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_stand_in_printing_none_for_queued_differs_and_passes_only_with_a_ruling():
    res = compare(_case("queued"), NONE_LINE)
    assert res.decided and res.differs
    assert res.decision_text() == "old: queued-dispatch; new: none"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} nothing"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_the_equal_state_done_fails():
    res = result(_case("done"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


@pytest.mark.parametrize(
    ("line", "match"),
    [("queued | maybe | a word outside the three", "not one of"), ("no-such-state | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", set(STATES), "probe.rulings")
