"""The 15 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The goal step of a pre-flight".

id = the row's description cell; every read the row states is answered, and a read it does not
state (or a stated read left out) fails the case.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.goal_children import LedgerEntry
from launch.goal_step import Reads, Writes, goal_step
from launch.goal_walk import parent_call
from page import table_under
from test_base_read_cases import parse_in_place
from test_goal_descendants_cases import reads_of

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The goal step of a pre-flight", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
REPO = f"{OWNER}/homelab"
BODY = "x" * 2000  # the legend's item: reserved $2, unless the item states its own size

# Stated here from the ⚖ paragraph "The refusal the gate states", never built by the component.
MARKER = "<!-- agent-budget-refusal -->"
LAST = (
    "This is a human decision either way: **re-scope the children** so their caps fit, or "
    "**raise the `Budget:` line** on this issue. Until one of those happens the refusal repeats "
    "every scan and no child of this goal dispatches."
)
OLD = f"{MARKER}\nAGENT_BUDGET_REFUSED: Σ(spend + reservations) $1 > Budget $0\nolder"
LISTS = {"none": [(1, "Looks good to me.")], "an older body": [(10, OLD), (11, "Looks good to me.")]}


def body_of(budget: str) -> str:
    if budget == "no Budget: line":
        return "x\n"
    if budget == "a malformed machine block":
        return "---\nBogus: 1\n---\nx\n"
    m = re.fullmatch(r"Budget: (.+)", budget)
    assert m, budget
    return f"---\nBudget: {m.group(1)}\n---\n\nx\n"


def parents_of(cell: str) -> list:
    out: list = []
    for part in cell.split(" → "):
        if part in ("no parent", "the read fails"):
            out.append(part)
            continue
        m = re.fullmatch(r"#([0-9]+) \((.+?); (.+)\)", part)
        assert m, part
        labels = [] if m.group(2) == "no label" else [{"name": x} for x in m.group(2).split(" + ")]
        out.append({"number": int(m.group(1)), "labels": labels, "body": body_of(m.group(3))})
    return out


def ledger_of(cell: str):
    if cell in ("not read", "the read fails"):
        return cell
    out = {}
    for part in cell.split("; "):
        m = re.fullmatch(r"([a-z0-9-]+)#([0-9]+) \$([0-9.]+)", part)
        assert m, part
        out[f"{OWNER}/{m.group(1)}#{m.group(2)}"] = LedgerEntry(Decimal(m.group(3)))
    return out


def sum_of(cell: str) -> tuple[Decimal, ...] | None:
    if cell == "—":
        return None
    m = re.fullmatch(r"\$([0-9.]+) settled \+ \$([0-9.]+) live caps \+ \$([0-9.]+) this dispatch = \$([0-9.]+)", cell)
    assert m, cell
    return tuple(Decimal(g) for g in m.groups())


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_the_goal_step_of_a_preflight(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])

    parents = parents_of(row["parent_reads"])
    remaining = list(parents)
    parent_calls: list[str] = []
    expected_parent_calls: list[str] = []
    at = 509
    for a in parents:
        expected_parent_calls.append(parent_call(REPO, at))
        if isinstance(a, dict):
            at = a["number"]

    def read_parent(call: str):
        parent_calls.append(call)
        if not remaining:
            pytest.fail(f"the row states no further parent read, and the step asked {call}")
        a = remaining.pop(0)
        if a == "the read fails":
            raise RuntimeError("the read fails")
        return None if a == "no parent" else a

    subs = [] if row["sub_issue_reads"] == "not made" else reads_of(row["sub_issue_reads"], BODY)
    sub_answers = dict(subs)
    sub_calls: list[str] = []

    def read_sub(call: str):
        sub_calls.append(call)
        if call not in sub_answers:
            pytest.fail(f"the row states no sub-issue read {call}")
        a = sub_answers[call]
        if isinstance(a, Exception):
            raise a
        return a

    ledger = ledger_of(row["ledger"])
    ledger_calls: list[tuple[str, ...]] = []

    def read_ledger(keys):
        ledger_calls.append(keys)
        if ledger == "not read":
            pytest.fail("the row states no ledger read")
        if ledger == "the read fails":
            raise OSError("the read fails")
        return ledger

    existing = row["existing"]
    comment_calls: list[int] = []

    def list_comments():
        comment_calls.append(1)
        if existing == "not read":
            pytest.fail("the row states no read of the goal's comment list")
        return LISTS[existing]

    created: list[str] = []
    patched: list[tuple[int, str]] = []
    with allure.step(f"when the goal step runs for {REPO}#509"):
        ans = goal_step(
            REPO, 509,
            Reads(read_parent, read_sub, read_ledger, list_comments),
            Writes(created.append, lambda i, b: patched.append((i, b))),
            parse_in_place,
        )

    with allure.step("then it makes the reads the row states, no more and no fewer"):
        assert parent_calls == expected_parent_calls
        assert sub_calls == [c for c, _ in subs]
        assert len(ledger_calls) == (0 if ledger == "not read" else 1)
        assert len(comment_calls) == (0 if existing == "not read" else 1)
    with allure.step(f"then verdict = {row['verdict?']}"):
        assert ans.verdict == (None if row["verdict?"] == "—" else row["verdict?"])
    with allure.step(f"then sum = {row['sum?']}"):
        expected = sum_of(row["sum?"])
        got = None if ans.terms is None else (
            ans.terms.settled, ans.terms.live_caps, ans.terms.this_dispatch, ans.terms.total)
        assert got == expected
    with allure.step(f"then exit {row['rc?']}"):
        assert ans.exit == row["rc?"]
    with allure.step(f"then line = {row['line?']}"):
        assert ans.line == (None if row["line?"] == "—" else row["line?"])
    with allure.step(f"then it writes: {row['action?']}"):
        action = row["action?"]
        if row["refusal_lines?"] == "—":
            assert action == "none" and ans.body is None and created == [] and patched == []
            return
        second, third = re.fullmatch(r"(AGENT_BUDGET_REFUSED: .+?) \+ (\$.+)", row["refusal_lines?"]).groups()
        body = "\n".join([MARKER, second, third, "", LAST])
        assert ans.body == body and not body.endswith("\n")
        if action == "create one":
            assert created == [body] and patched == [] and ans.action == "create"
        else:
            assert action == "patch it in place"
            assert patched == [(10, body)] and created == [] and ans.action == "patch"


def test_the_last_line_is_the_pages() -> None:
    assert f"``{LAST}``" in DISPATCH.read_text(encoding="utf-8")
