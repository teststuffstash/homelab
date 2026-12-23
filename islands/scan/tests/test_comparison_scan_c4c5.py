"""The scan's replay families `c4c5-open-pr-link` and `c4c5-pod-liveness`, old member against `scan_island.scan.clauses.c4c5_redispatch` (homelab#4290).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_scan_c4c5.py.
"""

import sys
import tempfile
from pathlib import Path

import allure
import pytest

from .compare_scan_c4c5 import (
    CASES,
    DIFFERS,
    FAMILIES,
    FAMILY_DIR,
    FLOOR,
    Case,
    Result,
    compare,
    family_issue,
    has_pod,
    load_rulings,
    verdict,
)
from .compare_scan_queued import old_table_stream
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


@pytest.mark.parametrize(
    ("family", "row"),
    [("c4c5-open-pr-link", r) for r in ("bare-mention", "strong-link", "trailer", "no-pr")] + [("c4c5-pod-liveness", "both-issues")],
)
def test_the_adapter_drives_the_rows_as_they_stand(family, row):
    assert old_table_stream(FAMILY_DIR[family], row)


def test_the_case_sets_are_exactly_the_floors():
    assert [r.id for r in load_rows(load_family(FAMILY_DIR["c4c5-open-pr-link"]))] == ["bare-mention", "strong-link", "trailer", "no-pr"]
    assert {r.id for r in load_rows(load_family(FAMILY_DIR["c4c5-pod-liveness"]))} >= {"both-issues"}
    for f in FAMILIES:
        assert len(CASES[f]) == FLOOR[f]
    assert [c.name for c in CASES["c4c5-pod-liveness"]] == ["both-issues/100", "both-issues/101"]


def test_the_family_inputs_are_as_the_comparison_reads_them():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        names = [x["name"] for x in family_issue(_case("c4c5-open-pr-link", "no-pr"), tmp / "a")["labels"]]
        assert "agent/in-progress" in names and "agent/error" not in names and "agent/blocked" not in names
        assert has_pod(_case("c4c5-pod-liveness", "both-issues/100"), tmp / "b")
        assert not has_pod(_case("c4c5-pod-liveness", "both-issues/101"), tmp / "c")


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
    assert len([c for c in CASES[family] if result(c).decided]) == FLOOR[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_the_decisions_are_the_predicted_ones():
    got = {(c.family, c.name): (result(c).old, result(c).new) for f in FAMILIES for c in CASES[f]}
    assert got == {
        ("c4c5-open-pr-link", "bare-mention"): ("unit fix",) * 2,
        ("c4c5-open-pr-link", "strong-link"): ("no unit", "in review"),
        ("c4c5-open-pr-link", "trailer"): ("no unit", "in review"),
        ("c4c5-open-pr-link", "no-pr"): ("unit fix",) * 2,
        ("c4c5-pod-liveness", "both-issues/100"): ("not abandoned",) * 2,
        ("c4c5-pod-liveness", "both-issues/101"): ("abandoned",) * 2,
    }


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("c4c5-open-pr-link", "no-pr"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling():
    res = compare(_case("c4c5-open-pr-link", "no-pr"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit fix; new: no unit"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("c4c5-open-pr-link", "bare-mention"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
