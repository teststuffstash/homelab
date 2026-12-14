"""The 6 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "A chain the row states": the rows in `launcher-vars`.

id = the row's description cell; the `parent_reads` cell states the answer of every read the walk makes.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.directive import Deferral
from launch.goal_walk import Walk, parent_call, walk
from page import table_under
from test_base_read_cases import parse_in_place

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("A chain the row states", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
BUDGET_BODY = "---\nBudget: 8\n---\n\nx\n"


def issue_of(cell: str) -> tuple[str, int]:
    m = re.fullmatch(r"([a-z0-9-]+)#([0-9]+)", cell)
    assert m, cell
    return f"{OWNER}/{m.group(1)}", int(m.group(2))


def answers_of(cell: str) -> list:
    out: list = []
    for part in cell.split(" → "):
        if part == "no parent":
            out.append(None)
        elif part == "the read fails":
            out.append("the read fails")
        else:
            m = re.fullmatch(r"#([0-9]+) \((task/goal|Budget:|nothing)\)", part)
            assert m, part
            out.append({
                "number": int(m.group(1)),
                "labels": [{"name": "task/goal"}] if m.group(2) == "task/goal" else [],
                "body": BUDGET_BODY if m.group(2) == "Budget:" else "x\n",
            })
    return out


def calls_of(repo: str, n: int, answers: list) -> list[str]:
    calls: list[str] = []
    at = n
    for a in answers:
        calls.append(parent_call(repo, at))
        if isinstance(a, dict):
            at = a["number"]
    return calls


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_a_chain_the_row_states(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    repo, n = issue_of(row["issue"])
    answers = answers_of(row["parent_reads"])
    asked: list[str] = []
    remaining = list(answers)

    def read(call: str):
        asked.append(call)
        if not remaining:
            pytest.fail(f"the row states no further answer for {call}")
        a = remaining.pop(0)
        if a == "the read fails":
            raise RuntimeError("the read fails")
        return a

    with allure.step(f"when the launcher walks the parents of {row['issue']}"):
        result = walk(repo, n, read, parse_in_place)
    assert asked == calls_of(repo, n, answers)
    if row["rc?"] == "0 (deferred)":
        assert row["gate_subject?"] == "—" and row["hops?"] == "—"
        assert result == Deferral(0, row["line?"])
        return
    assert row["rc?"] == "continues" and row["line?"] == "—"
    gs = row["gate_subject?"]
    if gs == "none (no card, no gate)":
        assert row["hops?"] == "—" and result == Walk(None, False, None)
    elif (m := re.fullmatch(r"#([0-9]+) \(card only, no gate\)", gs)):
        assert row["hops?"] == "—" and result == Walk(int(m.group(1)), False, None)
    else:
        m = re.fullmatch(r"#([0-9]+)", gs)
        assert m, gs
        assert result == Walk(int(m.group(1)), True, int(row["hops?"]))
