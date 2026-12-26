"""The 16 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "A chain the row states": the rows in `launcher-vars`.

id = the row's description cell; the `parent_reads` cell states the answer of every read the walk makes.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.directive import Deferral
from launch.goal_walk import BudgetReads, Walk, parent_call, walk
from page import table_under
from test_base_read_cases import PARSER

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


def url_of(repo: str) -> str:
    """The `repository_url` GitHub sends on an issue of `<owner>/<repo>`."""
    return f"https://api.github.com/repos/{repo}"


def ref_of(ref: str, dispatched_repo: str) -> tuple[str, int]:
    """The repo and number of `#<k>`, `<repo>#<k>` or `<owner>/<repo>#<k>`."""
    m = re.fullmatch(r"(?:(?:([a-z0-9-]+)/)?([a-z0-9-]+))?#([0-9]+)", ref)
    assert m, ref
    owner, name, n = m.groups()
    return f"{owner or OWNER}/{name}" if name else dispatched_repo, int(n)


def answers_of(cell: str, dispatched_repo: str = f"{OWNER}/homelab") -> list:
    """The answers of a `parent_reads` cell: `#<k>` is an issue of the dispatched issue's repo, `<repo>#<k>`
    one of `teststuffstash/<repo>`, `<owner>/<repo>#<k>` one of `<owner>/<repo>`."""
    out: list = []
    for part in cell.split(" → "):
        if part == "no parent":
            out.append(None)
        elif part == "the read fails":
            out.append("the read fails")
        else:
            ref, sep, carries = part.partition(" (")
            assert sep and carries in ("task/goal)", "Budget:)", "nothing)", "no body)", "null body)"), part
            carries = carries.removesuffix(")")
            repo, n = ref_of(ref, dispatched_repo)
            answer = {
                "number": n,
                "repository_url": url_of(repo),
                "labels": [{"name": "task/goal"}] if carries == "task/goal" else [],
            }
            if carries == "null body":
                answer["body"] = None
            elif carries != "no body":
                answer["body"] = BUDGET_BODY if carries == "Budget:" else "x\n"
            out.append(answer)
    return out


def calls_of(repo: str, n: int, answers: list) -> list[str]:
    calls: list[str] = []
    at = (repo, n)
    for a in answers:
        calls.append(parent_call(*at))
        if isinstance(a, dict):
            at = (a["repository_url"].split("/repos/")[1], a["number"])
    return calls


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_a_chain_the_row_states(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    repo, n = issue_of(row["issue"])
    answers = answers_of(row["parent_reads"], repo)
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
        result = walk(repo, n, read, BudgetReads(str(PARSER)))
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
        assert row["hops?"] == "—" and result == Walk(f"{repo}#{m.group(1)}", False, None)
    else:
        subject, k = ref_of(gs, repo)
        assert result == Walk(f"{subject}#{k}", True, int(row["hops?"]))
