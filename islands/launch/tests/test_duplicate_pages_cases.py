"""The 31 labelled LAUNCH-PREFLIGHT-DUPLICATE cases of "A list the row states".

Each row states the answers of the open-PR list's page reads (`pages`), the `--work-branch`, the pages the
guard reads (`reads?`), the exit code and the one line; no row reads GitHub.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.directive import Deferral
from launch.duplicate import Clear, Refusal, check_duplicate, open_prs_call
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("A list the row states", page=DISPATCH)
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"
_ITEM = re.compile(
    r"(\d+) unlinked|#(\(none\)|true|-?[\d.]+) \(([^;()]*); ([^()]*)\)|(null)|\"(text)\"|\b(7)\b|(\[\])"
)


def _pr(number: str, body: str, head: str) -> dict:
    pr: dict = {"body": body.replace("␣", " ").replace("⏎", "\n")}
    if number != "(none)":
        pr["number"] = True if number == "true" else float(number) if "." in number else int(number)
    if head == "no head":
        pass
    elif head == "head null":
        pr["head"] = None
    elif head == "ref null":
        pr["head"] = {"ref": None}
    else:
        pr["head"] = {"ref": head}
    return pr


def page_answer(cell: str, next_number: list[int]):
    """One page of the `pages` cell: the answer its read gives, or an Exception for `the read fails`.

    `next_number` holds the number the next `unlinked` PR takes; it runs on across the pages of a row.
    """
    if cell == "the read fails":
        return RuntimeError("the read fails")
    if cell == "empty":
        return []
    items: list = []
    pos = 0
    while pos < len(cell):
        m = _ITEM.match(cell, pos)
        assert m, f"unknown pages cell {cell!r} at {pos}"
        if m[1]:
            for n in range(next_number[0], next_number[0] + int(m[1])):
                items.append({"number": n, "body": "Refs #4222", "head": {"ref": f"b-{n}"}})
            next_number[0] += int(m[1])
        elif m[2]:
            items.append(_pr(m[2], m[3], m[4]))
        elif m[5]:
            items.append(None)
        elif m[6]:
            items.append("text")
        elif m[7]:
            items.append(7)
        else:
            items.append([])
        pos = m.end()
        if cell[pos : pos + 2] == ", ":
            pos += 2
    assert items, f"unknown pages cell {cell!r}"
    return items


@pytest.mark.parametrize(
    "case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-DUPLICATE"), id=i) for i in CASE_IDS]
)
def test_a_list_the_row_states(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["world"] == "launcher-vars"
    counter = [1001]
    answers = [page_answer(c, counter) for c in row["pages"].split(" → ")]
    issue = int(row["issue"].removeprefix("#"))
    work_branch = "" if row["work_branch"] == "—" else row["work_branch"]
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        k = len(calls)
        if k > len(answers):
            raise AssertionError(f"read of a page the row does not state: {call}")
        if call != open_prs_call(REPO, k):
            raise AssertionError(f"pages are read in order: {call}")
        answer = answers[k - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    with allure.step(f"when the guard reads {row['pages']} with the work branch {row['work_branch']}"):
        result = check_duplicate(REPO, issue, work_branch, read)
    reads = [int(k) for k in row["reads?"].split(", ")]
    with allure.step(f"then it reads the pages {row['reads?']}"):
        assert calls == [open_prs_call(REPO, k) for k in reads]
    rc_cell = row["rc?"]
    with allure.step(f"then the guard answers {rc_cell}"):
        if rc_cell == "continues":
            assert isinstance(result, Clear)
        elif rc_cell == "0 (deferred)":
            assert isinstance(result, Deferral) and result.rc == 0
        else:
            assert isinstance(result, Refusal) and result.rc == int(rc_cell)
    line_cell = row["line?"]
    with allure.step(f"then the line is {line_cell}"):
        line = result.stderr if isinstance(result, Refusal) else result.line
        assert line is None if line_cell == "—" else line == line_cell
