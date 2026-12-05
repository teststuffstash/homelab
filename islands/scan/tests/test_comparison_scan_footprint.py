"""The scan's replay families `scan-touches-footprint-hold`, `footprint-hold-goal-exempt` and `footprint-hold-writerless`
(against `scan_island.scan.holds.footprint`), old member against new entry (homelab#4136).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_scan_footprint.py.
"""

import re
import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_scan_footprint import (
    CASE_NAMES,
    CASES,
    DIFFERS,
    EXEMPT_FAMILY,
    FAMILIES,
    FLOOR,
    TOUCHES_DIR,
    WRITERLESS_FAMILY,
    Case,
    Result,
    actions_stream,
    compare,
    exempt_cases,
    load_rulings,
    touches_calls,
    verdict,
    writerless_stream,
)
from .replay import load_family, load_rows

_RESULTS: dict[tuple[str, str], Result] = {}


def result(case: Case) -> Result:
    key = (case.family, case.name)
    if key not in _RESULTS:
        _RESULTS[key] = compare(case)
    return _RESULTS[key]


def _case(family: str, name: str) -> Case:
    return next(c for c in CASES[family] if c.name == name)


# ── the adapter's positive control: the old side reproduces its own expected stream ──────────────────


def test_the_adapter_drives_the_touches_case_as_it_stands():
    assert actions_stream(TOUCHES_DIR)


def test_the_adapter_drives_the_goal_exempt_case_as_it_stands():
    assert actions_stream(EXEMPT_FAMILY)


@pytest.mark.parametrize("row", CASE_NAMES["footprint-hold-writerless"])
def test_the_adapter_drives_the_writerless_rows_as_they_stand(row):
    assert writerless_stream(row)


def test_the_case_sets_are_exactly_the_floors():
    lines = (TOUCHES_DIR / "test.sh").read_text("utf-8").splitlines()
    assert [i for i, ln in enumerate(lines, 1) if "fp_conflict_multi" in ln and ln.lstrip().startswith(("if ", "if !"))] == [7, 16, 24]
    assert len(touches_calls()) == 3
    assert list(exempt_cases()) == ["822a", "822b", "822c", "822d"]
    assert [r.id for r in load_rows(load_family(WRITERLESS_FAMILY))] == CASE_NAMES["footprint-hold-writerless"]
    for f in FAMILIES:
        assert len(CASES[f]) == FLOOR[f]


# ── the comparison ───────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for f in FAMILIES for c in CASES[f]])
def test_comparison(case):
    rulings = load_rulings(case.family)
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step(f"Then both sides decided, and {case.family}.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


@pytest.mark.parametrize("family", FAMILIES)
def test_the_floor_every_case_was_decided_on_both_sides(family):
    assert len([c for c in CASES[family] if result(c).decided]) == FLOOR[family] == {"scan-touches-footprint-hold": 3, "footprint-hold-goal-exempt": 4, "footprint-hold-writerless": 6}[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_the_decisions_are_the_computed_ones():
    got = {(c.family, c.name): (result(c).old, result(c).new) for f in FAMILIES for c in CASES[f]}
    equal = {
        ("scan-touches-footprint-hold", "test-1"): ("overlap",) * 2,
        ("scan-touches-footprint-hold", "test-2"): ("disjoint",) * 2,
        ("scan-touches-footprint-hold", "test-3"): ("overlap",) * 2,
        ("footprint-hold-goal-exempt", "822a"): ("dispatched",) * 2,
        ("footprint-hold-goal-exempt", "822b"): ("held",) * 2,
        ("footprint-hold-goal-exempt", "822c"): ("dispatched",) * 2,
        ("footprint-hold-goal-exempt", "822d"): ("dispatched",) * 2,
        ("footprint-hold-writerless", "no-writer-releases"): ("released, dispatched",) * 2,
        ("footprint-hold-writerless", "running-worker-holds"): ("not released, held",) * 2,
        ("footprint-hold-writerless", "open-pr-holds"): ("not released, held",) * 2,
        ("footprint-hold-writerless", "recent-holds"): ("not released, held",) * 2,
        ("footprint-hold-writerless", "error-label-holds"): ("not released, held",) * 2,
    }
    assert got == {**equal, ("footprint-hold-writerless", "session-probe-fail-holds"): ("not released, held", "not released, stops")}


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
PRINTS_UNIT_822B = [sys.executable, "-c", "print('unit queued-dispatch|homelab|issue-3887|fix -')"]


@pytest.mark.parametrize(
    "case",
    [_case("scan-touches-footprint-hold", "test-2"), _case("footprint-hold-goal-exempt", "822a"), _case("footprint-hold-writerless", "no-writer-releases")],
    ids=lambda c: c.family,
)
def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes(case):
    res = compare(case, EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_stand_in_that_prints_the_unit_on_822b_differs_and_passes_only_with_a_ruling():
    res = compare(_case("footprint-hold-goal-exempt", "822b"), PRINTS_UNIT_822B)
    assert res.decided and res.differs
    assert res.decision_text() == "old held; new dispatched"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", res.decision_text()))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} nothing"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("footprint-hold-writerless", "no-writer-releases"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_the_ruled_case_states_both_decisions_as_computed():
    res = result(_case("footprint-hold-writerless", "session-probe-fail-holds"))
    assert res.differs
    word, reason = load_rulings("footprint-hold-writerless")["session-probe-fail-holds"]
    assert word == "old" and reason.startswith(DIFFERS) and res.decision_text() in reason


@pytest.mark.parametrize(
    ("line", "match"),
    [("test-1 | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", {c.name for c in CASES["scan-touches-footprint-hold"]}, "probe.rulings")


def test_the_family_names_are_literal_fixtures_references():
    src = (re.sub(r"\s", "", open(__file__.replace("test_comparison_", "compare_")).read()))
    for f in FAMILIES:
        assert f'FIXTURES/"{f}"' in src
