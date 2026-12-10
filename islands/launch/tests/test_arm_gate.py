"""Gate checks of the arming cases — carry no rule() label."""

from __future__ import annotations

import os

import pytest

import test_arm_cases
import test_arm_open_pr_cases
from gh_worlds import load_gh_world
from launch.arm import derive_no_arm, fix_round_no_arm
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


def test_the_open_pr_table_has_6_rows_and_their_cases() -> None:
    rows = table_under("A fix round's open PR", page=DISPATCH)
    ids = [r.id for r in rows]
    assert len(rows) == 6 and len(set(ids)) == 6 and not set(ids) & set(CASES)
    marks = test_arm_open_pr_cases.test_arm_open_pr.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    assert [p.id for p in params] == ids == test_arm_open_pr_cases.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"homelab-open-prs"}
    assert set(test_arm_open_pr_cases.MAJOR) | {test_arm_open_pr_cases.UNREADABLE} <= set(ids)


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
    assert one_page([pr(1, "a", MAJOR_LABELS), "x", {"number": 2}, pr(3, "b", [])]) == ""
    assert one_page([pr(1, "b", []), pr(2, "b", MAJOR_LABELS)]) == ""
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
