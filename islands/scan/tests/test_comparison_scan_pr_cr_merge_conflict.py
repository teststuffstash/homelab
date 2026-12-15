"""The scan's replay family `cr-merge-conflict-deadlock`, old member against the two pull request entries of `SCAN-CLAUSE-PR`.

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/cr-merge-conflict-deadlock.rulings`.
Mechanism: tests/compare_scan_pr_cr_merge_conflict.py.
"""

import json
import sys

import allure
import pytest

from .compare_scan_pr_cr_merge_conflict import (
    CASES,
    DIFFERS,
    DIRECTORIES,
    FAMILY,
    FLOOR,
    SIDES,
    Case,
    Result,
    _pr_list,
    compare,
    load_rulings,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}

NAMES = [
    "merge-conflict-side/610",
    "merge-conflict-side/611",
    "merge-conflict-side/612",
    "merge-conflict-side/613",
    "merge-conflict-side/614",
    "changes-requested-side/1110",
    "changes-requested-side/1111",
]
WORKER = {"login": "app/homelab-agents-1234"}
VERDICT = "2026-12-12T02:00:00Z"


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(name: str) -> Case:
    return next(c for c in CASES if c.name == name)


def _entry(name: str) -> dict:
    c = _case(name)
    [e] = [x for x in _pr_list(c.directory) if x["number"] == c.number]
    return e


def _view(name: str) -> dict | None:
    c = _case(name)
    f = c.dir / "world" / "gh" / f"pr-view-{c.number}.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else None


def _edited(name: str) -> str | None:
    c = _case(name)
    return json.loads((c.dir / "world" / "gh" / "api-graphql.json").read_text("utf-8"))["data"]["repository"][f"p{c.number}"]["lastEditedAt"]


@pytest.mark.parametrize("directory", DIRECTORIES)
def test_the_old_side_reproduces_its_own_expected_stream(directory):
    actual, expected = old_stream(Case(directory, 0))
    assert actual == expected


def test_the_case_set_is_the_pull_requests_of_the_two_lists():
    assert [c.name for c in CASES] == NAMES
    assert len(CASES) == FLOOR == 7
    assert {p.name for p in FAMILY.iterdir() if p.is_dir()} == set(DIRECTORIES)


def test_each_directory_is_compared_with_the_entry_of_its_clause():
    assert {d: side.NEW[-2] for d, side in SIDES.items()} == {
        "merge-conflict-side": "scan_island.scan.prs.merge_conflict",
        "changes-requested-side": "scan_island.scan.prs.changes_requested",
    }


def test_the_family_inputs_are_as_the_comparison_reads_them():
    for name in NAMES:
        e = _entry(name)
        assert e["reviewDecision"] == "CHANGES_REQUESTED" and e["author"] == WORKER
        # no body names a source issue, so neither side tests a hold on one
        assert "#" not in e.get("body", "")
        v = _view(name)
        if v is not None:
            # no comment: no `blocked-on:` marker, no `state-fp:` marker and no completed round on either side
            assert v["comments"] == []
            assert [(r["state"], r["submittedAt"]) for r in v["reviews"]] == [("CHANGES_REQUESTED", VERDICT)]
    labels = {name: [x["name"] for x in _entry(name)["labels"]] for name in NAMES}
    assert labels.pop("merge-conflict-side/613") == ["merge-conflict", "agent/blocked"]
    assert set(map(tuple, labels.values())) == {("merge-conflict",)}
    heads = {name: _entry(name)["headRefName"] for name in NAMES}
    assert heads.pop("merge-conflict-side/614") == "goal/4400-fixture"
    assert not [h for h in heads.values() if h.startswith("goal/")]
    # the one pull request with no view: the old member's selector drops a blocked CHANGES_REQUESTED pull request before any read
    assert [name for name in NAMES if _view(name) is None] == ["merge-conflict-side/613"]

    def content(name: str) -> str:
        return max(c["committedDate"] for c in _view(name)["commits"] if not c["messageHeadline"].startswith("Merge branch "))

    # reviewable again by a content commit: #610 and #1110, and the assembly pull request #614
    for name in ("merge-conflict-side/610", "merge-conflict-side/614", "changes-requested-side/1110"):
        assert content(name) > VERDICT
    # nothing newer than the verdict: #611 (its newer commit is a merge commit, its body edited before the verdict) and #1111
    assert content("merge-conflict-side/611") < VERDICT and _edited("merge-conflict-side/611") < VERDICT
    assert max(c["committedDate"] for c in _view("merge-conflict-side/611")["commits"]) > VERDICT
    assert content("changes-requested-side/1111") < VERDICT and _edited("changes-requested-side/1111") is None
    # reviewable again by a body edit only: #612
    assert content("merge-conflict-side/612") < VERDICT < _edited("merge-conflict-side/612")


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and its clause's entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and cr-merge-conflict-deadlock.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {
        "merge-conflict-side/610": ("unit", "unit"),
        "merge-conflict-side/611": ("no line", "no line"),
        "merge-conflict-side/612": ("unit", "unit"),
        "merge-conflict-side/613": ("no line", "no line"),
        "merge-conflict-side/614": ("no line", "no line"),
        "changes-requested-side/1110": ("no line", "no line"),
        "changes-requested-side/1111": ("unit", "unit"),
    }


def test_no_case_of_the_family_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("merge-conflict-side/610"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


@pytest.mark.parametrize("name", ["merge-conflict-side/610", "merge-conflict-side/612", "changes-requested-side/1111"])
def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling(name):
    res = compare(_case(name), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit; new: no line"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("merge-conflict-side/611", "unit merge-conflict|homelab|pr-611 master"),
        ("merge-conflict-side/613", "unit merge-conflict|homelab|pr-613 master"),
        ("merge-conflict-side/614", "unit merge-conflict|homelab|pr-614 master"),
        ("changes-requested-side/1110", "report changes-requested-rereview-pending teststuffstash/homelab#1110"),
    ],
)
def test_control_a_stand_in_that_prints_a_line_for_a_pull_request_the_old_member_leaves_is_an_unruled_difference(name, line):
    res = compare(_case(name), [sys.executable, "-c", f"print({line!r})"])
    assert res.decided and res.differs
    assert res.decision_text().startswith("old: no line; new: ")
    assert "unruled difference" in verdict(res, None)


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("merge-conflict-side/610"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
