"""The scan's replay family `merge-conflict`, old member against `scan_island.scan.prs.merge_conflict` (homelab#4484).

No case here carries a `rule()` label: a comparison is not evidence. A case counts as compared only when both sides
decided; any other new side is a failed comparison no ruling passes. A differing case passes only with a ruling in
`comparison/merge-conflict.rulings`. Mechanism: tests/compare_scan_pr_merge_conflict.py.
"""

import sys

import allure
import pytest

from .compare_scan_pr_merge_conflict import (
    CASES,
    DIFFERS,
    DIRECTORIES,
    FAMILY,
    FLOOR,
    Case,
    Result,
    _pr_list,
    compare,
    family_entry,
    load_rulings,
    new_run,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}

NAMES = ["clause/502", "clause/600", "clause/601", "clause/602", "debounced/600", "null-author/603", "source-issue-blocked/700"]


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


def test_the_case_set_is_the_pull_requests_of_the_four_lists():
    names = [f"{d}/{e['number']}" for d in DIRECTORIES for e in _pr_list(d)]
    assert names == NAMES
    assert [c.name for c in CASES] == NAMES
    assert len(CASES) == FLOOR == 7
    assert {p.name for p in FAMILY.iterdir() if p.is_dir()} == set(DIRECTORIES)


def test_the_family_inputs_are_as_the_comparison_reads_them():
    for c in CASES:
        e = family_entry(c)
        assert e["reviewDecision"] == "REVIEW_REQUIRED"
        assert "merge-conflict" in [x["name"] for x in e["labels"]]
        assert "headRefName" not in e and "baseRefName" not in e
    assert family_entry(_case("clause/502"))["author"] == {"login": "RasmusSoot"}
    assert family_entry(_case("null-author/603"))["author"] is None
    for n in ("clause/600", "clause/601", "clause/602", "debounced/600", "source-issue-blocked/700"):
        assert family_entry(_case(n))["author"] == {"login": "app/homelab-agents-1234"}
    labels = {c.name: [x["name"] for x in family_entry(c)["labels"]] for c in CASES}
    assert labels["clause/601"] == ["merge-conflict", "agent/arbitrate"]
    assert labels["clause/602"] == ["merge-conflict", "agent/error"]
    for n in ("clause/502", "clause/600", "debounced/600", "null-author/603", "source-issue-blocked/700"):
        assert labels[n] == ["merge-conflict"]


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and merge-conflict.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {
        "clause/502": ("seat-authored", "seat-authored"),
        "clause/600": ("unit", "unit"),
        "clause/601": ("no line", "no line"),
        "clause/602": ("no line", "no line"),
        "debounced/600": ("debounced", "debounced"),
        "null-author/603": ("null author", "null author"),
        "source-issue-blocked/700": ("source issue blocked", "source issue blocked"),
    }


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("clause/600"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling():
    res = compare(_case("clause/600"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit; new: no line"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("clause/600"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_control_a_silent_stand_in_on_debounced_is_an_unruled_difference():
    res = compare(_case("debounced/600"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: debounced; new: no line"
    assert "unruled difference" in verdict(res, None)


def test_the_entry_computes_the_fingerprint_the_old_member_recorded(tmp_path):
    run = new_run(_case("debounced/600"), tmp_path)
    assert run.stdout == "report merge-conflict-debounced teststuffstash/homelab#600 a10d92af08ec\n" and run.rc == 0
    view = (FAMILY / "debounced" / "world" / "gh" / "pr-view-600.json").read_text("utf-8")
    assert "state-fp:merge-conflict:a10d92af08ec" in view


def test_no_case_of_the_family_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]
