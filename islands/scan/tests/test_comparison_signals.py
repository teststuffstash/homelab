"""The signal replay families `scan-phase-marker`, `dispatch-phase` (its `scan` fixture), `item-class` and `item-class-batch`,
old member against `python -m scan_island.signals`, one case per leg (homelab#3969).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. The decision is computed from both sides; a differing case passes only with a ruling in
`comparison/<family>.rulings`. Mechanism: tests/compare_signals.py.
"""

import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_signals import (
    CASES,
    DIFFERS,
    FAMILIES,
    FAMILY_HOLDS,
    FIXTURE_DIRS,
    FLOOR,
    Case,
    Result,
    compare,
    control,
    legs,
    load_rulings,
    old_run,
    run_old,
    table_markers,
    verdict,
)
from .replay import FIXTURES, run_actions_case

_RESULTS: dict[tuple[str, str], Result] = {}


def result(case: Case) -> Result:
    key = (case.family, case.name)
    if key not in _RESULTS:
        _RESULTS[key] = compare(case)
    return _RESULTS[key]


def _case(family: str, name: str) -> Case:
    return next(c for c in CASES[family] if c.name == name)


@pytest.mark.parametrize("family", FAMILIES)
def test_the_adapter_drives_the_fixture_as_it_stands(family):
    stream, expected = run_actions_case(FIXTURE_DIRS[family])
    assert stream == expected


@pytest.mark.parametrize("family", FAMILIES)
def test_the_fixtures_markers_are_exactly_the_tables_and_end(family):
    assert [m for m, _ in legs(old_run(family).actions)] == table_markers(family), "a fixture that moved reds the comparison"


@pytest.mark.parametrize("family", FAMILIES)
def test_the_family_directory_holds_exactly_its_fixtures(family):
    held = {d.name for d in (FIXTURES / family).iterdir() if d.is_dir()}
    assert held == FAMILY_HOLDS[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_the_interleaved_run_is_the_same_run_in_another_order(family):
    assert control(old_run(family)) == []


def test_control_one_changed_line_of_expected_fails_the_interleaved_run(tmp_path):
    family = "scan-phase-marker"
    lines = (FIXTURE_DIRS[family] / "expected" / "actions.txt").read_text("utf-8").splitlines()
    i = next(i for i, ln in enumerate(lines) if ln.startswith("STDIN agent_scan_in_deterministic"))
    lines[i] += "0"
    copy = tmp_path / "actions.txt"
    copy.write_text("\n".join(lines) + "\n", "utf-8")
    assert control(run_old(family), copy)


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for f in FAMILIES for c in CASES[f]])
def test_comparison(case):
    rulings = load_rulings(case.family)
    with allure.step(f"Given the leg of case {case.name} in the old member's file, and the entry as one process over the recorded worlds"):
        res = result(case)
    with allure.step(f"Then both sides decided, and {case.family}.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


@pytest.mark.parametrize("family", FAMILIES)
def test_the_floor_every_case_was_decided_on_both_sides(family):
    decided = [c for c in CASES[family] if result(c).decided]
    assert len(decided) == FLOOR[family] == {"scan-phase-marker": 5, "dispatch-phase": 14, "item-class": 8, "item-class-batch": 3}[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_the_equal_cases_compare_requests_not_nothing():
    """The decisions are not equal by both sides being empty: the pushing cases hold the request on both sides."""
    for family, name in (("scan-phase-marker", "dispatch-transition"), ("dispatch-phase", "edge-goal-lane"), ("item-class-batch", "scenario-2")):
        res = result(_case(family, name))
        assert res.old == res.new and res.old[1], (family, name)


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────────


def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("scan-phase-marker", "dispatch-transition"), [sys.executable, "-c", "import sys; sys.exit(4)"])
    assert not res.decided and "exited 4" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_new_side_with_no_request_differs_and_passes_only_with_a_ruling_stating_both_decisions():
    res = compare(_case("scan-phase-marker", "dispatch-transition"), [sys.executable, "-c", "pass"])
    assert res.decided and res.differs
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} the new side makes none"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None
    assert res.decision_text().startswith("old: return 0, POST /metrics/job/agent_scan_phase/namespace/circles-agents; new: return 0, no request")


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("scan-phase-marker", "dispatch-transition"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_control_a_difference_in_body_lines_only_lists_the_lines_the_other_side_lacks():
    from .compare_signals import describe

    old = (0, (("POST", "/p", ("a", "b")),))
    new = (0, (("POST", "/p", ("a", "c")),))
    text = describe(old, new)
    assert "lacks-on-other-side ['b']" in text and "lacks-on-other-side ['c']" in text


@pytest.mark.parametrize(
    ("line", "match"),
    [("dispatch-transition | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", {c.name for c in CASES["scan-phase-marker"]}, "probe.rulings")
