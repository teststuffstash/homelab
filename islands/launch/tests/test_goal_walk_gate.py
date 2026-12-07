"""Gate checks of the goal-walk cases — carries no rule() label."""

from __future__ import annotations

import pytest

from gh_worlds import load_gh_world
from launch.goal_walk import Refusal, Walk, walk
from test_base_read_cases import parse_in_place
from test_goal_walk_cases import CASE_IDS, CASES, ROWS

REPO = "teststuffstash/homelab"


def test_every_case_has_a_row_and_the_rest_are_uncased() -> None:
    import test_goal_walk_cases as mod

    assert len(ROWS) == 5 and CASE_IDS == ["bucket-child", "direct-child"]
    assert all(i in CASES for i in CASE_IDS)
    for other in ("none-fallback", "unlabelled-budget", "child-with-budget-and-parent"):
        assert other in {r.id.split(" ")[0] for r in ROWS} and other not in CASE_IDS
    labelled = list(getattr(mod.test_walk, "pytestmark", []))
    assert any(m.name == "parametrize" and len(m.args[1]) == 2 and
               all(any(x.name == "rule" for x in p.marks) for p in m.args[1]) for m in labelled)
    assert all(CASES[i]["world"] == "homelab-278-parents" for i in CASE_IDS)


def _recording(calls: list[str]):
    world = load_gh_world("homelab-278-parents")

    def read(call: str):
        calls.append(call)
        return world.answer(call)

    return read


def test_calls_over_the_world() -> None:
    calls: list[str] = []
    walk(REPO, 291, _recording(calls), parse_in_place)
    assert calls == [f"GET /repos/{REPO}/issues/291/parent"]
    calls = []
    walk(REPO, 367, _recording(calls), parse_in_place)
    assert calls == [f"GET /repos/{REPO}/issues/367/parent", f"GET /repos/{REPO}/issues/295/parent"]


def _fail(*_a):
    pytest.fail("the parser must not be called")


def test_no_parent() -> None:
    assert walk("o/r", 1, lambda call: None, _fail) == Walk(None, False, None)


def _reader(parents: dict, asked: list[str] | None = None):
    def read(call: str):
        if asked is not None:
            asked.append(call)
        k = int(call.split("/")[-2])
        return parents[k]

    return read


def _p(k: int, labels: list[str], body: str) -> dict:
    return {"number": k, "labels": [{"name": x} for x in labels], "body": body}


def test_fallback_to_the_direct_parent() -> None:
    parents = {88: _p(61, [], "x"), 61: None}
    assert walk("o/r", 88, _reader(parents), parse_in_place) == Walk(61, False, None)


def test_budget_on_a_top_ancestor() -> None:
    parents = {90: _p(62, [], "Budget: 8\n\nx"), 62: None}
    assert walk("o/r", 90, _reader(parents), parse_in_place) == Walk(62, True, 0)


def test_climbs_past_a_work_item_to_the_label() -> None:
    asked: list[str] = []
    parents = {92: _p(91, [], "Budget: 1\n\nx"), 91: _p(62, ["task/goal"], "x")}
    assert walk("o/r", 92, _reader(parents, asked), parse_in_place) == Walk(62, True, 1)
    assert "GET /repos/o/r/issues/62/parent" not in asked


def test_malformed_block_refuses() -> None:
    parents = {1: _p(2, [], "---\nBudget: 1\nNope: x\n---\n")}
    assert walk("o/r", 1, _reader(parents), parse_in_place) == Refusal(
        1, "PREFLIGHT REFUSED: malformed machine block on o/r#2")


def test_missing_labels_raises() -> None:
    with pytest.raises(KeyError):
        walk("o/r", 1, lambda call: {"number": 2, "body": "x"}, parse_in_place)
