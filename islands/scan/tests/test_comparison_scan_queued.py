"""The scan's replay families `queued-body-tsv` and `queued-derivation` (against `scan_island.scan.clauses.queued_dispatch`)
and `scan-lane-walk` (against `scan_island.scan.walk`), old member against new entry (homelab#4135).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_scan_queued.py.
"""

import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_scan_queued import (
    BODY_FAMILY,
    CASES,
    DERIVATION_DIR,
    DERIVATION_FAMILY,
    DIFFERS,
    FAMILIES,
    FLOOR,
    WALK_FAMILY,
    Case,
    Result,
    compare,
    derivation_stream,
    load_rulings,
    old_table_stream,
    verdict,
    walk_row_ids,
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


def _rows(path):
    return [r.id for r in load_rows(load_family(path))]


# ── the adapter's positive control: the old side reproduces its own expected stream ──────────────────


@pytest.mark.parametrize("row", ["block-authored", "legacy-line", "block-malformed"])
def test_the_adapter_drives_the_body_rows_as_they_stand(row):
    assert old_table_stream(BODY_FAMILY, row)


@pytest.mark.parametrize("row", ["two-lanes", "aged", "not-yet", "probe-unreadable"])
def test_the_adapter_drives_the_walk_rows_as_they_stand(row):
    assert old_table_stream(WALK_FAMILY, row)


def test_the_adapter_drives_the_derivation_case_as_it_stands():
    assert derivation_stream()


def test_the_case_sets_are_exactly_the_floors():
    assert _rows(BODY_FAMILY) == ["block-authored", "legacy-line", "block-malformed"]
    assert {d.name for d in DERIVATION_FAMILY.iterdir() if d.is_dir()} == {"no-agent-fix"} == {DERIVATION_DIR.name}
    assert _rows(WALK_FAMILY) == ["two-lanes", "aged", "not-yet", "probe-unreadable"]
    for f in FAMILIES:
        assert len(CASES[f]) == FLOOR[f]


def test_every_compared_walk_id_is_a_row_of_the_page():
    assert {c.name for c in CASES["scan-lane-walk"]} <= set(walk_row_ids())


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
    assert len([c for c in CASES[family] if result(c).decided]) == FLOOR[family] == {"queued-body-tsv": 3, "queued-derivation": 1, "scan-lane-walk": 4}[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_the_decisions_are_the_computed_ones():
    got = {(c.family, c.name): (result(c).old, result(c).new) for f in FAMILIES for c in CASES[f]}
    if not any(result(c).differs for f in FAMILIES for c in CASES[f]):
        assert got == {
            ("queued-body-tsv", "block-authored"): ("unit build goal/12-slug",) * 2,
            ("queued-body-tsv", "legacy-line"): ("unit build goal/12-slug",) * 2,
            ("queued-body-tsv", "block-malformed"): ("fail-closed",) * 2,
            ("queued-derivation", "no-agent-fix"): ("queued",) * 2,
            ("scan-lane-walk", "two-lanes"): ("changes-requested pr-3448; queued-dispatch issue-3461",) * 2,
            ("scan-lane-walk", "aged"): ("goal-decompose issue-3461",) * 2,
            ("scan-lane-walk", "not-yet"): ("changes-requested pr-3448",) * 2,
            ("scan-lane-walk", "probe-unreadable"): ("changes-requested pr-3448",) * 2,
        }


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT4 = [sys.executable, "-c", "import sys; sys.exit(4)"]
SILENT = [sys.executable, "-c", "pass"]


@pytest.mark.parametrize("case", [_case("queued-body-tsv", "block-authored"), _case("queued-derivation", "no-agent-fix"), _case("scan-lane-walk", "not-yet")], ids=lambda c: c.family)
def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes(case):
    res = compare(case, EXIT4)
    assert not res.decided and "exited 4" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling():
    res = compare(_case("queued-body-tsv", "block-authored"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit build goal/12-slug; new: no line"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} nothing printed"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("scan-lane-walk", "not-yet"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


@pytest.mark.parametrize(
    ("line", "match"),
    [("block-authored | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", {c.name for c in CASES["queued-body-tsv"]}, "probe.rulings")
