"""The scan's replay families `pr-cap-per-base` (against `scan_island.scan.holds.pr_cap`), `session-belt` (against
`scan_island.scan.facts` + `holds.item_session` and the ownership entry) and `live-worker-pod` (against `scan_island.scan.facts`),
old member against new entry (homelab#4137).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_scan_holds.py.
"""

import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_scan_holds import (
    BELT_DIRS,
    BELT_FAMILY,
    CAP_DIRS,
    CAP_FAMILY,
    CASES,
    DIFFERS,
    FAMILIES,
    FLOOR,
    POD_FAMILY,
    POD_ROWS,
    Case,
    Result,
    actions_stream,
    compare,
    load_rulings,
    pod_stream,
    verdict,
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


@pytest.mark.parametrize("d", [pytest.param(d, id=str(d.relative_to(CAP_FAMILY))) for d in CAP_DIRS.values()])
def test_the_adapter_drives_the_pr_cap_directories_as_they_stand(d):
    assert actions_stream(d)


@pytest.mark.parametrize("name", ["queued", "c4c5"])
def test_the_adapter_drives_the_session_belt_directories_as_they_stand(name):
    assert actions_stream(BELT_FAMILY / name)


@pytest.mark.parametrize("row", POD_ROWS)
def test_the_adapter_drives_the_live_worker_pod_rows_as_they_stand(row):
    assert pod_stream(row)


def test_the_case_sets_are_exactly_the_floors():
    assert sorted(d.name for d in CAP_DIRS.values()) == ["collision", "counts", "jq-extraction", "pr-cap-per-base"]
    assert all((d / "expected" / "actions.txt").is_file() for d in CAP_DIRS.values())
    assert {d.name for d in BELT_FAMILY.iterdir() if d.is_dir()} == set(BELT_DIRS)
    assert [r.id for r in load_rows(load_family(POD_FAMILY))] == POD_ROWS
    for f in FAMILIES:
        assert len(CASES[f]) == FLOOR[f]


# ── the comparison ───────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for f in FAMILIES for c in CASES[f]])
def test_comparison(case):
    rulings = load_rulings(case.family)
    with allure.step(f"Given the old member's run of case {case.name} and the entry as a process over the recorded world"):
        res = result(case)
    with allure.step(f"Then both sides decided, and {case.family}.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


@pytest.mark.parametrize("family", FAMILIES)
def test_the_floor_every_case_was_decided_on_both_sides(family):
    assert len([c for c in CASES[family] if result(c).decided]) == FLOOR[family] == {"pr-cap-per-base": 9, "session-belt": 2, "live-worker-pod": 9}[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_only_the_collision_case_differs():
    assert [(c.family, c.name) for f in FAMILIES for c in CASES[f] if result(c).differs] == [("pr-cap-per-base", "collision")]
    res = result(_case("pr-cap-per-base", "collision"))
    assert res.decision_text() == "old: held; new: dispatched"


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT4 = [sys.executable, "-c", "import sys; sys.exit(4)"]
ECHO = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
CONTROLS = [_case("pr-cap-per-base", "849a"), _case("session-belt", "queued"), _case("session-belt", "c4c5"), _case("live-worker-pod", "running-agent-alive")]


@pytest.mark.parametrize("case", CONTROLS, ids=lambda c: f"{c.family}/{c.name}")
def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes(case):
    res = compare(case, EXIT4)
    assert not res.decided and "exited 4" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_stand_in_that_prints_the_unit_unchanged_differs_and_passes_only_with_a_ruling():
    res = compare(_case("pr-cap-per-base", "849a"), ECHO)
    assert res.decided and res.differs
    assert res.decision_text() == "old: held; new: dispatched"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} nothing printed"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("live-worker-pod", "succeeded-phase"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_rulings_grammar_refuses():
    with pytest.raises(RulingError, match="not a row of the family"):
        parse_rulings("no-such-case | old | x\n", {c.name for c in CASES["pr-cap-per-base"]}, "probe.rulings")
