"""The 5 labelled LAUNCH-BUNDLE-DIRECTIVE cases: the rows of "A ride's reads, one after the other".

id = the row's description cell. Each case loads the row's recorded world and runs `read_bundle`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.bundle import Bundle, read_bundle
from launch.ci_red import check_runs_call
from launch.directive import Deferral, comments_call, issue_call, read_directive
from launch.fix_round import pr_call, read_fix_round, reviews_call
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("A ride's reads, one after the other", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"
ISSUES = {"homelab-1622-issue": 1622, "homelab-4193-fix-round": 4191}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-DIRECTIVE"), id=i) for i in CASE_IDS])
def test_reads_one_after_the_other(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    issue = ISSUES[row["world"]]

    work_branch = "" if row["work_branch"] == "—" else row["work_branch"]
    pr = None if row["open_pr"] == "—" else int(row["open_pr"].split("#")[1])
    varied = row["varied"]
    assert varied in ("as recorded", "the issue's comments read fails", "the reviews read answers an empty list")

    calls: list[str] = []

    def read(call: str) -> Any:
        calls.append(call)
        if varied == "the issue's comments read fails" and call == comments_call(REPO, issue):
            raise RuntimeError(call)
        if varied == "the reviews read answers an empty list" and pr is not None and call == reviews_call(REPO, pr):
            return []
        return world.answer(call)

    def read_text(call: str) -> str:
        pytest.fail(f"read_text called: {call}")

    got = read_bundle(REPO, issue, work_branch, pr, read, read_text)

    expected = row["reads?"].split(", ")
    made = []
    if issue_call(REPO, issue) in calls:
        made.append("directive")
    if pr is not None and reviews_call(REPO, pr) in calls:
        made.append("fix round")
    if pr is not None:
        sha = world.answer(pr_call(REPO, pr))["head"]["sha"]
        if check_runs_call(REPO, sha) in calls:
            made.append("ci-red")
    assert made == expected

    if row["rc?"] == "0 (deferred)":
        assert row["index?"] == "—"
        assert row["files?"] == "—"
        failed = comments_call(REPO, issue) if varied == "the issue's comments read fails" else reviews_call(REPO, pr)
        assert isinstance(got, Deferral)
        assert got.rc == 0
        assert got.line == f"→ dispatch deferred — directive unreadable ({failed}) — the next pass retries"
        assert calls[-1] == failed
    else:
        assert row["rc?"] == "—"
        assert isinstance(got, Bundle)
        assert got.index == tuple(row["index?"].split(" + "))
        assert [n for n, _ in got.files] == row["files?"].split(", ")
        files = dict(got.files)
        assert files["index.txt"] == "".join(f"{ln}\n" for ln in got.index)
        assert files["issue.md"] == read_directive(REPO, issue, world.answer).issue_md
        if "fix round" in expected:
            fr = read_fix_round(REPO, pr, world.answer(comments_call(REPO, issue)), world.answer)
            assert files["pr.md"] == fr.pr_md
            assert files["reviews.md"] == fr.reviews_md
            assert files["arbitration.md"] == fr.arbitration_md
