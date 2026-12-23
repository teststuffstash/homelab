"""The scan's replay family `unarmed-major`, old member against `scan_island.scan.prs.unarmed_major` — its un-armed `major` cases and its armed `deps-review` / `automerge` cases.

No case here carries a `rule()` label: a comparison is not evidence. A case counts as compared only when both sides
decided; any other new side is a failed comparison no ruling passes. A differing case passes only with a ruling in
`comparison/unarmed-major.rulings`. Mechanism: tests/compare_scan_pr_unarmed_major.py.
"""

import re
import sys

import allure
import pytest

from .compare_scan_pr_unarmed_major import (
    CASES,
    DIFFERS,
    DIRECTORIES,
    FAMILY,
    FLOOR,
    Case,
    Result,
    _pr_list,
    case_clock,
    compare,
    family_entry,
    family_view,
    load_rulings,
    new_run,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}

NAMES = [
    "blocked-on-human/30",
    "content-push-rearms/31",
    "cr-emits/30",
    "debounced/30",
    "files-unreadable/31",
    "heartbeat-debounced/30",
    "noop-ride-arbitrates/30",
    "rebase-debounced/31",
    "rejudge-rearms/30",
    "settling-held/31",
    "settling-unreadable-age/31",
    "automerge-active-skips/2919",
    "automerge-green-skips/2919",
    "automerge-pending-skips/2919",
    "automerge-red-emits/2919",
    "automerge-red-settling-held/2919",
    "automerge-stale-emits/2919",
    "deps-review-cr-emits/191",
    "deps-review-green-reflexs/191",
    "deps-review-red-emits/191",
    "deps-review-rides-exhausted/191",
    "deps-review-rides-reset-after-arbitrate/191",
]
UNARMED = DIRECTORIES[:11]
NOT_COMPARED = {"lane-item"}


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


def test_the_case_set_is_the_un_armed_major_pull_requests_of_the_family():
    names = [f"{d}/{e['number']}" for d in DIRECTORIES for e in _pr_list(d)]
    assert names == NAMES
    assert [c.name for c in CASES] == NAMES
    assert len(CASES) == FLOOR == 22
    assert {p.name for p in FAMILY.iterdir() if p.is_dir()} == set(DIRECTORIES) | NOT_COMPARED


def test_the_family_inputs_are_as_the_comparison_reads_them():
    for c in CASES:
        e = family_entry(c)
        names = [x["name"] for x in e["labels"]]
        assert e["author"] == {"login": "app/homelab-renovate-1234"}
        assert not {"major/awaiting-human", "agent/error", "agent/arbitrate", "merge-conflict"} & set(names)
        assert family_view(c) is not None
        if c.directory in UNARMED:
            assert "major" in names and e["autoMergeRequest"] is None
        else:
            assert "major" not in names and e["autoMergeRequest"] is not None
            assert ("deps-review" if c.directory.startswith("deps-review") else "automerge") in names


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and unarmed-major.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {
        "blocked-on-human/30": ("blocked-on", "blocked-on"),
        "content-push-rearms/31": ("unit", "unit"),
        "cr-emits/30": ("unit", "unit"),
        "debounced/30": ("debounced", "debounced"),
        "files-unreadable/31": ("unit", "unit"),
        "heartbeat-debounced/30": ("debounced", "debounced"),
        "noop-ride-arbitrates/30": ("ride changed nothing", "ride changed nothing"),
        "rebase-debounced/31": ("debounced", "debounced"),
        "rejudge-rearms/30": ("unit", "unit"),
        "settling-held/31": ("settling", "settling"),
        "settling-unreadable-age/31": ("settling", "settling"),
        "automerge-active-skips/2919": ("no line", "no line"),
        "automerge-green-skips/2919": ("no line", "no line"),
        "automerge-pending-skips/2919": ("no line", "no line"),
        "automerge-red-emits/2919": ("unit automerge", "unit automerge"),
        "automerge-red-settling-held/2919": ("settling", "settling"),
        "automerge-stale-emits/2919": ("unit automerge", "unit automerge"),
        "deps-review-cr-emits/191": ("unit deps-review", "unit deps-review"),
        "deps-review-green-reflexs/191": ("no line", "no line"),
        "deps-review-red-emits/191": ("unit deps-review", "unit deps-review"),
        "deps-review-rides-exhausted/191": ("rides exhausted", "rides exhausted"),
        "deps-review-rides-reset-after-arbitrate/191": ("unit deps-review", "unit deps-review"),
    }


def test_the_two_settling_cases_run_the_entry_on_a_check_as_old_as_the_old_member_saw_it(tmp_path):
    """`settling-held`: `ci` in flight, started 158 seconds before the case's clock; `settling-unreadable-age`: `ci` in flight with no time."""
    held, unreadable = _case("settling-held/31"), _case("settling-unreadable-age/31")
    assert case_clock(held) == case_clock(unreadable) == 1790789400  # 2026-09-30T17:30:00Z
    for case, sub in ((held, "a"), (unreadable, "b")):
        (tmp_path / sub).mkdir()
        run = new_run(case, tmp_path / sub)
        assert run.stdout == "report unarmed-major-settling teststuffstash/homelab#31 pending=1\n" and run.rc == 0
        assert [a[1].rsplit("/", 1)[-1].split("?")[0] for a in run.argvs[2:]] == ["check-runs", "status"]


def test_the_two_cases_of_one_marker_run_the_entry_on_a_comment_as_old_as_the_old_member_saw_it(tmp_path):
    """`debounced` and `noop-ride-arbitrates` hold the same pull request, whose one comment, the marker's, was created at
    2026-09-28T09:10:00Z: 2 h 50 min before the clock of the first case and 25 h before the clock of the second."""
    young, old = _case("debounced/30"), _case("noop-ride-arbitrates/30")
    assert case_clock(young) == 1790596800  # 2026-09-28T12:00:00Z, the family's clock
    assert case_clock(old) == 1790676600  # 2026-09-29T10:10:00Z
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    run = new_run(young, tmp_path / "a")
    assert run.stdout == "report unarmed-major-debounced teststuffstash/homelab#30 33966ccac27f\n" and run.rc == 0
    run = new_run(old, tmp_path / "b")
    assert run.stdout == "report unarmed-major-noop-ride teststuffstash/homelab#30\n" and run.rc == 0
    assert [a[1].rsplit("/", 1)[-1].split("?")[0] for a in run.argvs[2:]] == ["check-runs", "status", "files"]


def test_no_case_differs_and_no_ruling_is_held():
    assert [c.name for c in CASES if result(c).differs] == []
    assert load_rulings() == {}
    assert result(_case("automerge-stale-emits/2919")).new == "unit automerge"


def test_a_time_inside_a_comment_body_moves_with_the_comment(tmp_path):
    """`deps-review-rides-reset-after-arbitrate`: five rides, then the `arbitrate` event; each ride is older than the ruling on both sides."""
    case = _case("deps-review-rides-reset-after-arbitrate/191")
    run = new_run(case, tmp_path)
    assert run.stdout == "unit unarmed-major|homelab|pr-191 master bump-class=deps-review\n" and run.rc == 0


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("cr-emits/30"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_silent_stand_in_differs_and_passes_only_with_a_ruling():
    res = compare(_case("cr-emits/30"), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == "old: unit; new: no line"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("cr-emits/30"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_the_new_side_reads_the_list_the_comments_and_the_gate_s_three_reads_of_the_one_pull_request(tmp_path):
    run = new_run(_case("debounced/30"), tmp_path)
    assert re.fullmatch(r"report unarmed-major-debounced teststuffstash/homelab#30 33966ccac27f\n", run.stdout) and run.rc == 0
    assert [a[:2] for a in run.argvs[:2]] == [["pr", "list"], ["api", "repos/teststuffstash/homelab/issues/30/comments?per_page=100"]]
    assert [a[1].rsplit("/", 1)[-1].split("?")[0] for a in run.argvs[2:]] == ["check-runs", "status", "files"]


def test_the_five_armed_unit_cases_carry_a_lane_line_and_the_four_un_armed_ones_none():
    armed = {"automerge-red-emits", "automerge-stale-emits", "deps-review-cr-emits", "deps-review-red-emits", "deps-review-rides-reset-after-arbitrate"}
    for c in CASES:
        decision = result(c).old
        if decision is not None and decision.startswith("unit"):
            assert (c.directory in armed) == (" " in decision)
            lanes = [x for x in (c.dir / "expected" / "actions.txt").read_text("utf-8").splitlines() if x.startswith("OUT LANE ")]
            assert len(lanes) == (c.directory in armed)
    assert [c.directory for c in CASES if result(c).old == "unit"] == ["content-push-rearms", "cr-emits", "files-unreadable", "rejudge-rearms"]
