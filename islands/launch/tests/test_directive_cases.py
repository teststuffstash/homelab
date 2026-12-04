"""The 4 labelled LAUNCH-BUNDLE-DIRECTIVE cases: one per row of "The required reads".

id = the row's description cell; the world is the recorded `homelab-1622-issue`, read by the strict
reader. The `issue_read` / `comments_read` cells are prose, so the case carrying the row's id sets up
what they describe.
"""

from __future__ import annotations

import copy
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.directive import Deferral, Directive, comments_call, issue_call, read_directive
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("The required reads", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
REPO, N = "teststuffstash/homelab", 1622


def _read_for(case_id: str, world):
    def read(call: str):
        if case_id == "the issue read fails" and call == issue_call(REPO, N):
            raise RuntimeError("boom")
        if case_id == "the comments read fails" and call == comments_call(REPO, N):
            raise RuntimeError("boom")
        answer = world.answer(call)
        if case_id == "context-prefetch-nolabels" and call == issue_call(REPO, N):
            answer = copy.deepcopy(answer)
            answer["labels"] = []
        return answer
    return read


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-DIRECTIVE"), id=i) for i in CASES])
def test_required_reads(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    world = load_gh_world(row["world"])
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the issue read is {row['issue_read']} and the comments read is {row['comments_read']}"):
        result = read_directive(REPO, N, _read_for(case_id, world))
    rc_cell = row["rc?"]
    with allure.step(f"then the dispatch ends with {rc_cell}"):
        if rc_cell == "— (continues)":
            assert isinstance(result, Directive)
        else:
            assert isinstance(result, Deferral)
            assert result.rc == int(rc_cell.split()[0])
            failed = issue_call if case_id == "the issue read fails" else comments_call
            assert result.line.startswith("→ dispatch deferred — directive unreadable (" + failed(REPO, N))
    md_cell = row["issue_md?"]
    with allure.step(f"then issue.md carries {md_cell}"):
        if md_cell == "—":
            return
        assert isinstance(result, Directive)
        md_lines = result.issue_md.splitlines()
        if md_cell == "no **Labels:** line":
            assert not any(ln.startswith("**Labels:**") for ln in md_lines)
            return
        body = world.answer(issue_call(REPO, N))["body"]
        pos = -1
        for item in md_cell.split(", "):
            if item == "body":
                at = result.issue_md.index(body)
                assert result.issue_md.index("**Labels:**") < at < result.issue_md.index("## Comments")
                continue
            assert item in md_lines
            assert md_lines.index(item) > pos
            pos = md_lines.index(item)
