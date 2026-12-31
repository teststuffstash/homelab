"""The labelled LAUNCH-PREFLIGHT-ARM cases of "The pages of a fix round's list".

Each row states the answers of the open-PR list's page reads (`pages`), the pages the launcher reads
(`reads?`), the derived `NO_ARM` and the line; no row reads GitHub.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.arm import ride_arming
from launch.duplicate import open_prs_call
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The pages of a fix round's list", page=DISPATCH)
CASE_IDS = [r.id for r in ROWS]
REPO = "teststuffstash/homelab"
_ITEM = re.compile(r"(\d+) others|#(\d+|\(none\)) \(([^;()]*); ([^;()]*); ([^;()]*)\)|(null)")
_LABELS = {"no label": [], "major": [{"name": "major"}], "labels null": None}


def page_answer(cell: str, next_number: list[int]):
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
                items.append({"number": n, "head": {"ref": f"b-{n}"}, "labels": [], "auto_merge": None})
            next_number[0] += int(m[1])
        elif m[2]:
            pr = {
                "number": None if m[2] == "(none)" else int(m[2]),
                "head": {"ref": m[3]},
                "labels": _LABELS[m[4]],
                "auto_merge": {"merge_method": "squash"} if m[5] == "armed" else None,
            }
            if m[2] == "(none)":
                del pr["number"]
            if m[3] == "no head":
                del pr["head"]
            items.append(pr)
        else:
            items.append(None)
        pos = m.end()
        if cell[pos : pos + 2] == ", ":
            pos += 2
    return items


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ARM"), id=i) for i in CASE_IDS])
def test_the_pages_of_a_fix_rounds_list(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["world"] == "launcher-vars"
    counter = [1001]
    answers = [page_answer(c, counter) for c in row["pages"].split(" → ")]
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

    with allure.step(f"when a fix round on {row['work_branch']} reads {row['pages']}"):
        _base, no_arm, lines = ride_arming(REPO, None, "", "fix", False, 1460, row["work_branch"], read)
    reads = [int(k) for k in row["reads?"].split(", ")]
    with allure.step(f"then it reads the pages {row['reads?']}"):
        assert calls == [open_prs_call(REPO, k) for k in reads]
    with allure.step(f"then NO_ARM is {row['no_arm?']}"):
        assert no_arm == ("" if row["no_arm?"] == "empty (armed)" else row["no_arm?"])
    with allure.step(f"then the line is {row['line?']}"):
        assert lines == (() if row["line?"] == "—" else (row["line?"],))
