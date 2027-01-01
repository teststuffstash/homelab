"""Gate checks of the arming cases — carry no rule() label."""

from __future__ import annotations

import os

import pytest

import test_arm_cases
import test_arm_lines_cases
import test_arm_open_pr_cases
import test_arm_override_cases
import test_arm_round_lines_cases
from gh_worlds import load_gh_world
from launch.argv import parse_argv
from launch.arm import (
    MAJOR_LINE,
    UNREADABLE_LINE,
    arm_lines,
    base_and_no_arm,
    derive_no_arm,
    fix_round_arming,
    fix_round_no_arm,
    ride_arming,
)
from launch.duplicate import open_prs_call
from page import table_under
from test_arm_cases import CASES, DISPATCH, ROWS

REPO = "teststuffstash/homelab"


def test_every_arming_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 4 and set(CASES) == {r.id for r in ROWS}
    marks = test_arm_cases.test_arm.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)


def test_the_open_pr_table_has_9_rows_and_their_cases() -> None:
    rows = table_under("A fix round's open PR", page=DISPATCH)
    ids = [r.id for r in rows]
    assert len(rows) == 9 and len(set(ids)) == 9 and not set(ids) & set(CASES)
    marks = test_arm_open_pr_cases.test_arm_open_pr.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_open_pr_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"homelab-open-prs"}
    assert set(test_arm_open_pr_cases.MAJOR) | {test_arm_open_pr_cases.UNREADABLE} <= set(ids)
    assert test_arm_open_pr_cases.NOT_READ in ids
    assert sum(1 for r in rows if r["line?"] != "—") == 4


def test_the_fix_round_lines_and_answers() -> None:
    major = MAJOR_LINE.format(branch="b", pr=1)
    unreadable = UNREADABLE_LINE.format(branch="b")
    assert major == "→ --no-arm derived: b is the branch of an UN-ARMED major PR #1 — a fix round never arms the human-merge lane (homelab#2033)"
    assert unreadable == "→ --no-arm derived: could not read the open PR for b (rule #6 — a fix round must not arm what it cannot classify; the coordinator arms a worker PR itself if it should be armed)"

    def arming(prs):
        return fix_round_arming("o/r", "b", "", answer_with({open_prs_call("o/r"): prs}))

    assert arming([pr(1, "b", MAJOR_LABELS)]) == ("1", (major,))
    assert arming([pr(1, "b", MAJOR_LABELS, {"merge_method": "squash"})]) == ("", ())
    assert arming([pr(1, "b", [])]) == ("", ())
    assert arming([]) == ("", ())
    assert arming([pr(1, "b", None)]) == ("1", (unreadable,))
    assert arming({"message": "x"}) == ("1", (unreadable,))
    assert fix_round_arming("o/r", "b", "", answer_with({})) == ("1", (unreadable,))
    assert fix_round_arming("o/r", "", "", answer_with({})) == ("", ())
    assert fix_round_arming("o/r", "b", "1", answer_with({})) == ("1", ())


def test_the_no_arm_is_the_first_part_of_the_arming() -> None:
    for prs in ([pr(1, "b", MAJOR_LABELS)], [pr(1, "b", [])], [pr(1, "b", None)], {"message": "x"}, []):
        read = answer_with({open_prs_call("o/r"): prs})
        assert fix_round_arming("o/r", "b", "", read)[0] == fix_round_no_arm("o/r", "b", "", read)


def test_over_the_recorded_world_unvaried() -> None:
    world = load_gh_world("homelab-open-prs")
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        return world.answer(call)

    assert fix_round_no_arm(REPO, "fix/issue-4222-fix-round-items", "", read) == ""
    assert calls == [open_prs_call(REPO)]
    for branch in ("spike/agent-loop-subcut", "fix/class6-kubernetes-1-37", "exp/kargo-kind", "master"):
        assert fix_round_no_arm(REPO, branch, "", read) == ""


def test_no_read_without_a_work_branch_or_when_the_base_does_not_arm() -> None:
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        raise RuntimeError("boom")

    assert fix_round_no_arm("o/r", "", "", read) == ""
    assert fix_round_no_arm("o/r", "", "1", read) == "1"
    assert fix_round_no_arm("o/r", "b", "1", read) == "1"
    assert calls == []


MAJOR_LABELS = [{"name": "dependencies"}, {"name": "major"}]


def pr(n, head, labels, auto_merge=None):
    return {"number": n, "head": {"ref": head}, "labels": labels, "auto_merge": auto_merge}


def answer_with(pages: dict):
    def read(call: str):
        return pages[call]
    return read


def one_page(prs) -> str:
    return fix_round_no_arm("o/r", "b", "", answer_with({open_prs_call("o/r"): prs}))


def test_the_list_decides() -> None:
    assert one_page([pr(1, "b", MAJOR_LABELS)]) == "1"
    assert one_page([pr(1, "b", MAJOR_LABELS, {"merge_method": "squash"})]) == ""
    assert one_page([pr(1, "b", [{"name": "majority"}, {"name": "Major"}])]) == ""
    assert one_page([pr(1, "a", MAJOR_LABELS), "x", {"number": 2}, pr(3, "b", [])]) == "1"
    assert one_page([pr(1, "b", []), pr(2, "b", MAJOR_LABELS)]) == "1"
    assert one_page([pr(1, "b", MAJOR_LABELS), pr(2, "b", [])]) == "1"
    assert one_page([pr(1, "b", None)]) == "1"
    assert one_page([{"number": 1, "head": {"ref": "b"}, "labels": MAJOR_LABELS}]) == "1"
    assert one_page([]) == ""


def test_an_unreadable_list_is_not_armed() -> None:
    assert one_page({"message": "x"}) == "1"
    assert fix_round_no_arm("o/r", "b", "", answer_with({})) == "1"
    full = [pr(i, f"x{i}", []) for i in range(100)]
    both = {open_prs_call("o/r"): full, open_prs_call("o/r", 2): [pr(100, "b", MAJOR_LABELS)]}
    assert fix_round_no_arm("o/r", "b", "", answer_with(both)) == "1"
    assert fix_round_no_arm("o/r", "b", "", answer_with({open_prs_call("o/r"): full})) == "1"


def test_the_stated_answers() -> None:
    assert derive_no_arm("feature-x", "research") == "1"
    assert derive_no_arm("goal/7-x", "build") == ""
    assert derive_no_arm("masterx", "fix") == "1"


def test_no_environment_read_and_no_output(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for key in list(os.environ):
        monkeypatch.delenv(key)
    assert derive_no_arm("master", "fix") == ""
    assert derive_no_arm("feature-x", "fix") == "1"
    assert fix_round_no_arm("o/r", "b", "", answer_with({open_prs_call("o/r"): [pr(1, "b", MAJOR_LABELS)]})) == "1"
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_the_override_table_has_8_rows_and_their_cases() -> None:
    rows = table_under("The base and the overrides", page=DISPATCH)
    ids = [r.id for r in rows]
    other = {r.id for r in table_under("A fix round's open PR", page=DISPATCH)}
    assert len(rows) == 8 and len(set(ids)) == 8 and not set(ids) & (set(CASES) | other)
    marks = test_arm_override_cases.test_arm_override.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_override_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"launcher-vars"}


def test_the_flags_parse_as_the_cases_need() -> None:
    assert parse_argv([]).ref is None
    assert parse_argv([]).no_arm is False
    assert parse_argv(["--ref", "master"]).ref == "master"
    assert parse_argv(["--no-arm"]).no_arm is True


def test_the_stated_base_and_arming() -> None:
    assert base_and_no_arm(None, "", "fix", False) == ("master", "")
    assert base_and_no_arm(None, "feature-x", "fix", False) == ("feature-x", "1")
    assert base_and_no_arm("feature-y", "", "fix", False) == ("feature-y", "1")
    assert base_and_no_arm("master", "master", "research", False) == ("master", "1")
    assert base_and_no_arm("goal/1-a", "feature-x", "research", True) == ("goal/1-a", "1")
    assert base_and_no_arm("", "goal/1-a", "fix", False) == ("", "1")


def test_without_the_flag_the_arming_is_the_bases() -> None:
    for ref, declared, recipe in ((None, "", "fix"), ("goal/1-a", "", "research"), (None, "feature-x", "fix")):
        base, no_arm = base_and_no_arm(ref, declared, recipe, False)
        assert no_arm == derive_no_arm(base, recipe)


def test_no_arm_flag_reads_no_list() -> None:
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        raise RuntimeError("boom")

    _, no_arm = base_and_no_arm(None, "", "fix", True)
    assert fix_round_no_arm("o/r", "b", no_arm, read) == "1"
    assert calls == []


def test_the_lines_table_has_17_rows_and_their_cases() -> None:
    rows = table_under("What the arming says", page=DISPATCH)
    ids = [r.id for r in rows]
    other = {r.id for r in table_under("The base and the overrides", page=DISPATCH)}
    other |= set(CASES) | {r.id for r in table_under("A fix round's open PR", page=DISPATCH)}
    assert len(rows) == 17 and len(set(ids)) == 17 and not set(ids) & other
    marks = test_arm_lines_cases.test_arm_lines.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_lines_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"launcher-vars"}
    assert all(r["lines?"] == "—" or len(r["lines?"].split(" + ")) in (1, 2) for r in rows)


def test_the_stated_lines() -> None:
    weave = "→ --no-arm derived from research recipe into {} (human-gated PR — the weave, FU-105)"
    assert arm_lines(None, "", "fix", False, 7) == ()
    assert arm_lines("goal/1-a", "", "fix", False, 7) == ()
    assert arm_lines("master", "", "research", False, 7) == (weave.format("master"),)
    assert arm_lines("feature-y", "", "research", False, 7) == (weave.format("feature-y"),)
    assert arm_lines("feature-y", "", "fix", True, 7) == ()
    assert arm_lines("feature-y", "goal/1-a", "fix", True, 7) == (
        "→ Base: goal/1-a declared on #7 but --ref feature-y was passed — the explicit flag wins",
    )
    assert arm_lines(None, "feature-x", "research", True, 7) == (
        "→ Base: feature-x (declared on #7) — forking from it, PR opens against it, "
        "auto-merge NOT armed (base is not a protected goal/** or master branch)",
    )


def test_the_base_line_names_the_arming_the_ride_has() -> None:
    for declared in ("master", "goal/1-a", "feature-x"):
        for recipe in ("fix", "research"):
            for flag in (False, True):
                _, no_arm = base_and_no_arm(None, declared, recipe, flag)
                first = arm_lines(None, declared, recipe, flag, 7)[0]
                assert ("auto-merge ARMED (" in first) == (no_arm == "")
                assert ("auto-merge NOT armed (" in first) == (no_arm == "1")


def test_the_round_lines_table_has_13_rows_and_their_cases() -> None:
    rows = table_under("The lines of a fix round", page=DISPATCH)
    ids = [r.id for r in rows]
    other = {r.id for r in table_under("The base and the overrides", page=DISPATCH)}
    other |= set(CASES) | {r.id for r in table_under("A fix round's open PR", page=DISPATCH)}
    other |= {r.id for r in table_under("What the arming says", page=DISPATCH)}
    assert len(rows) == 13 and len(set(ids)) == 13 and not set(ids) & other
    marks = test_arm_round_lines_cases.test_arm_round_lines.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_round_lines_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"homelab-open-prs"}
    assert sum(1 for r in rows if r["no_arm?"] == "1") == 9
    assert all(r["lines?"] == "—" or len(r["lines?"].split(" + ")) in (1, 2, 3) for r in rows)
    assert sum(1 for r in rows if r["work_branch_pr"] == test_arm_round_lines_cases.MAJOR_CELL) == 8
    no_read = [r for r in rows if r["list_read?"] == "no"]
    assert len(no_read) == 4 and all(r["no_arm?"] == "1" for r in no_read)


def test_the_ride_arming() -> None:
    major = MAJOR_LINE.format(branch="b", pr=1)
    unreadable = UNREADABLE_LINE.format(branch="b")
    read = answer_with({open_prs_call("o/r"): [pr(1, "b", MAJOR_LABELS)]})
    base_line = (
        "→ Base: goal/1-a (declared on #7) — forking from it, PR opens against it, "
        "auto-merge ARMED (protected integration branch)"
    )
    assert ride_arming("o/r", None, "goal/1-a", "fix", False, 7, "b", read) == ("goal/1-a", "1", (base_line, major))
    assert ride_arming("o/r", None, "", "fix", False, 7, "b", read) == ("master", "1", (major,))
    assert ride_arming("o/r", None, "", "fix", False, 7, "", read) == ("master", "", ())
    assert ride_arming("o/r", None, "", "fix", False, 7, "b", answer_with({})) == ("master", "1", (unreadable,))
    for ref, declared, recipe, flag in (
        (None, "feature-x", "fix", False),
        ("feature-y", "", "fix", False),
        (None, "goal/1-a", "fix", True),
        (None, "", "research", False),
    ):
        calls: list[str] = []

        def recording(call: str, calls=calls):
            calls.append(call)
            raise RuntimeError("boom")

        base, no_arm, lines = ride_arming("o/r", ref, declared, recipe, flag, 7, "b", recording)
        assert (base, no_arm) == base_and_no_arm(ref, declared, recipe, flag)
        assert no_arm == "1"
        assert lines == arm_lines(ref, declared, recipe, flag, 7)
        assert calls == []


def test_the_pages_table_has_14_rows_and_their_cases() -> None:
    import test_arm_pages_cases

    rows = table_under("The pages of a fix round's list", page=DISPATCH)
    ids = [r.id for r in rows]
    assert len(rows) == 14 and len(set(ids)) == 14
    marks = test_arm_pages_cases.test_the_pages_of_a_fix_rounds_list.pytestmark[0]
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_pages_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"launcher-vars"}
