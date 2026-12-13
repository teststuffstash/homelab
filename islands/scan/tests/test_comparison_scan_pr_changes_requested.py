"""The scan's replay family `changes-requested`, old member against `scan_island.scan.prs.changes_requested` (homelab#4385).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/changes-requested.rulings`.
Mechanism: tests/compare_scan_pr_changes_requested.py.
"""

import sys

import allure
import pytest

from .compare_scan_pr_changes_requested import (
    CASES,
    DIFFERS,
    DIRECTORIES,
    FAMILY,
    FLOOR,
    Case,
    Result,
    compare,
    family_edited,
    family_entry,
    family_view,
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


@pytest.mark.parametrize("directory", DIRECTORIES)
def test_the_old_side_reproduces_its_own_expected_stream(directory):
    actual, expected = old_stream(Case(directory, 0))
    assert actual == expected


def test_the_case_set_is_exactly_the_floor():
    assert [c.name for c in CASES] == ["dispatched/1095", "blocked-held/1094", "reviewable-again-held/1096", "body-edit-held/1097", "body-edit-specs-reviewer-held/1097"]
    assert len(CASES) == FLOOR == 5
    assert {p.name for p in FAMILY.iterdir() if p.is_dir()} == set(DIRECTORIES)


def test_the_family_inputs_are_as_the_comparison_reads_them():
    assert [x["name"] for x in family_entry(_case("blocked-held/1094"))["labels"]] == ["agent/blocked"]
    d = _case("dispatched/1095")
    v = family_view(d)
    assert [c["committedDate"] for c in v["commits"]] == ["2026-08-26T17:27:15Z"]
    assert [r["submittedAt"] for r in v["reviews"]] == ["2026-08-26T17:31:00Z"]
    assert family_edited(d)["lastEditedAt"] is None
    v = family_view(_case("reviewable-again-held/1096"))
    assert max(c["committedDate"] for c in v["commits"]) == "2026-08-26T17:31:42Z"
    assert v["reviews"][0]["submittedAt"] == "2026-08-26T17:23:07Z"
    for name in ("body-edit-held/1097", "body-edit-specs-reviewer-held/1097"):
        c = _case(name)
        v = family_view(c)
        [newer] = [x for x in v["commits"] if x["committedDate"] == "2026-08-26T17:40:00Z"]
        assert newer["messageHeadline"].startswith("Merge branch ")
        assert v["reviews"][0]["submittedAt"] < "2026-08-26T17:40:00Z"
        assert family_edited(c)["lastEditedAt"] == "2026-08-26T17:30:00Z"


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and changes-requested.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {
        "dispatched/1095": ("unit", "unit"),
        "blocked-held/1094": ("no line", "blocked"),
        "reviewable-again-held/1096": ("re-review pending", "re-review pending"),
        "body-edit-held/1097": ("re-review pending", "re-review pending"),
        "body-edit-specs-reviewer-held/1097": ("re-review pending", "re-review pending"),
    }


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("dispatched/1095"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling():
    res = compare(_case("dispatched/1095"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit; new: no line"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("reviewable-again-held/1096"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_control_without_its_ruling_blocked_held_is_an_unruled_difference():
    res = result(_case("blocked-held/1094"))
    assert res.differs
    assert "unruled difference" in verdict(res, None)
