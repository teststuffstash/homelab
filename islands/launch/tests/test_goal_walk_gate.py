"""Gate checks of the goal-walk cases — carries no rule() label."""

from __future__ import annotations

import json

import pytest

from gh_worlds import load_gh_world
from launch.directive import Deferral
from launch.goal_walk import (
    NO_PARENT_MESSAGE,
    UNREADABLE_LINE,
    BudgetReads,
    ParentReadFailed,
    Refusal,
    Walk,
    parent_answer,
    parent_read,
    walk,
)
from test_base_read_cases import PARSER
from test_goal_walk_cases import CASE_IDS, CASES, ROWS
from test_goal_walk_chain_cases import url_of

REPO = "teststuffstash/homelab"
URL = url_of("o/r")


def _budgets() -> BudgetReads:
    return BudgetReads(str(PARSER))


def _no_parser() -> BudgetReads:
    """A walk that must read no `Budget:`."""
    return BudgetReads(str(PARSER), _fail)


def test_every_row_of_the_walk_has_its_case() -> None:
    import test_goal_walk_cases as mod

    assert [r.id for r in ROWS] == CASE_IDS == ["bucket-child", "direct-child"]
    labelled = list(getattr(mod.test_walk, "pytestmark", []))
    assert any(m.name == "parametrize" and len(m.args[1]) == 2 and
               all(any(x.name == "rule" for x in p.marks) for p in m.args[1]) for m in labelled)
    assert all(CASES[i]["world"] == "homelab-278-parents" for i in CASE_IDS)


def test_the_chain_cases_are_the_rows_of_the_table() -> None:
    import test_goal_walk_chain_cases as mod

    labelled = list(getattr(mod.test_a_chain_the_row_states, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in mod.ROWS] == mod.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(mod.CASE_IDS)) == 16 and not set(mod.CASE_IDS) & set(CASE_IDS)
    assert all(r["world"] == "launcher-vars" for r in mod.ROWS)
    assert [r["rc?"] for r in mod.ROWS].count("continues") == 13
    assert [r["rc?"] for r in mod.ROWS].count("0 (deferred)") == 3
    assert _budgets().read("o/r#1", mod.BUDGET_BODY).value == "8"
    assert mod.answers_of("#91 (Budget:) → circles#62 (task/goal)", "o/r") == [
        {"number": 91, "repository_url": URL, "labels": [], "body": mod.BUDGET_BODY},
        {"number": 62, "repository_url": url_of("teststuffstash/circles"), "labels": [{"name": "task/goal"}],
         "body": "x\n"}]
    assert mod.answers_of("example/homelab#61 (null body)", "o/r") == [
        {"number": 61, "repository_url": url_of("example/homelab"), "labels": [], "body": None}]
    assert mod.calls_of("o/r", 5, [{"number": 7, "repository_url": URL}, None]) == [
        "GET /repos/o/r/issues/5/parent", "GET /repos/o/r/issues/7/parent"]


def test_a_failed_parent_read_defers() -> None:
    assert UNREADABLE_LINE == ("→ dispatch deferred — parent issue unreadable ({call}), "
                               "cannot walk to the goal — the next pass retries")

    def boom(call: str):
        raise OSError("down")

    assert walk("o/r", 1, boom, _no_parser()) == Deferral(
        0, UNREADABLE_LINE.format(call="GET /repos/o/r/issues/1/parent"))
    seen: list[str] = []

    def second(call: str):
        seen.append(call)
        if len(seen) == 1:
            return {"number": 2, "repository_url": URL, "labels": [], "body": "x"}
        raise OSError("down")

    assert walk("o/r", 1, second, _budgets()) == Deferral(
        0, UNREADABLE_LINE.format(call="GET /repos/o/r/issues/2/parent"))


def _recording(calls: list[str]):
    world = load_gh_world("homelab-278-parents")

    def read(call: str):
        calls.append(call)
        return world.answer(call)

    return read


def test_calls_over_the_world() -> None:
    calls: list[str] = []
    walk(REPO, 291, _recording(calls), _budgets())
    assert calls == [f"GET /repos/{REPO}/issues/291/parent"]
    calls = []
    walk(REPO, 367, _recording(calls), _budgets())
    assert calls == [f"GET /repos/{REPO}/issues/367/parent", f"GET /repos/{REPO}/issues/295/parent"]


def _fail(*_a):
    pytest.fail("the parser must not be called")


def test_no_parent() -> None:
    assert walk("o/r", 1, lambda call: None, _no_parser()) == Walk(None, False, None)


def _reader(parents: dict, asked: list[str] | None = None):
    def read(call: str):
        if asked is not None:
            asked.append(call)
        k = int(call.split("/")[-2])
        return parents[k]

    return read


def _p(k: int, labels: list[str], body: str) -> dict:
    return {"number": k, "repository_url": URL, "labels": [{"name": x} for x in labels], "body": body}


def test_fallback_to_the_direct_parent() -> None:
    parents = {88: _p(61, [], "x"), 61: None}
    assert walk("o/r", 88, _reader(parents), _budgets()) == Walk("o/r#61", False, None)


def test_budget_on_a_top_ancestor() -> None:
    parents = {90: _p(62, [], "Budget: 8\n\nx"), 62: None}
    assert walk("o/r", 90, _reader(parents), _budgets()) == Walk("o/r#62", True, 0)


def test_climbs_past_a_work_item_to_the_label() -> None:
    asked: list[str] = []
    parents = {92: _p(91, [], "Budget: 1\n\nx"), 91: _p(62, ["task/goal"], "x")}
    assert walk("o/r", 92, _reader(parents, asked), _budgets()) == Walk("o/r#62", True, 1)
    assert "GET /repos/o/r/issues/62/parent" not in asked


def test_malformed_block_refuses() -> None:
    parents = {1: _p(2, [], "---\nBudget: 1\nNope: x\n---\n")}
    assert walk("o/r", 1, _reader(parents), _budgets()) == Refusal(
        1, "PREFLIGHT REFUSED: malformed machine block on o/r#2")


def test_missing_labels_raises() -> None:
    with pytest.raises(KeyError):
        walk("o/r", 1, lambda call: {"number": 2, "repository_url": URL, "body": "x"}, _budgets())


def test_the_parent_answer_cases_are_the_rows_of_the_table() -> None:
    import test_parent_answer_cases as mod

    labelled = list(getattr(mod.test_what_a_parent_read_answers, "pytestmark", []))
    params = [p for m in labelled if m.name == "parametrize" for p in m.args[1]]
    assert [p.id for p in params] == [r.id for r in mod.ROWS] == mod.CASE_IDS
    assert all(any(x.name == "rule" for x in p.marks) for p in params)
    assert len(set(mod.CASE_IDS)) == 17
    assert all(r["world"] == "launcher-vars" for r in mod.ROWS)
    assert [r["rc?"] for r in mod.ROWS].count("continues") == 4
    assert [r["rc?"] for r in mod.ROWS].count("0 (deferred)") == 13
    assert [r["status"] for r in mod.ROWS] == ["200", "404", "404", "500", "(none)", "200", "200", "404", "200", "200", "200", "404", "301", "200", "200", "200", "200"]


def test_parent_answer_by_hand() -> None:
    assert NO_PARENT_MESSAGE == "No parent issue found"
    issue = {"number": 2, "repository_url": URL, "labels": [], "body": "x"}
    assert parent_answer(200, json.dumps(issue)) == issue
    assert parent_answer(200, json.dumps({**issue, "body": None})) == {**issue, "body": None}
    assert parent_answer(404, '{"message": "No parent issue found"}') is None
    for status, body in [
        (403, '{"message": "No parent issue found"}'),
        (200, '{"message": "No parent issue found"}'),
        (404, json.dumps(issue)),
        (200, json.dumps({**issue, "number": True})),
        (200, json.dumps({**issue, "number": 2.0})),
        (200, json.dumps({**issue, "number": -2})),
        (200, json.dumps({**issue, "labels": {}})),
        (200, json.dumps({**issue, "repository_url": 5})),
        (200, json.dumps({**issue, "repository_url": URL + "/issues"})),
        (200, json.dumps({**issue, "repository_url": url_of("o/r#1")})),
        (200, json.dumps({**issue, "repository_url": URL + "\n"})),
        (200, "[1]"),
        (200, ""),
    ]:
        with pytest.raises(ParentReadFailed):
            parent_answer(status, body)
    call = "GET /repos/o/r/issues/1/parent"
    assert parent_read(lambda c: (200, json.dumps(issue)))(call) == issue

    def boom(c: str):
        raise OSError("down")

    with pytest.raises(OSError):
        parent_read(boom)(call)
