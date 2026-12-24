"""LAUNCH-CARD-SWITCH-SHADOW: the 18 rows of "What does a card shadow say?" — one case per row.

The old and the new card start from `K` (`card_support.k_lines`) and are changed only as the row's `old card`
and `new card` cells say; a cell the table does not know fails the case."""

from __future__ import annotations

from pathlib import Path

import allure
import pytest
from card_support import PUSH, Case, Server, answer, k_lines, k_text, rows

from conftest import rule
from launch.card_facts import (
    BASE_NOT_ARMED,
    DOCKER_YES,
    round_line,
)

ROWS = {r.id: r for r in rows("What does a card shadow say?")}
ARGV = ["homelab", "--task", "issue-291", "--round", "1"]
HUMAN_BASE = BASE_NOT_ARMED.replace("<base>", "goal/12-slug")


def _swap(lines: list[str], start: str, new: str | None) -> list[str]:
    out = [ln for ln in lines if not ln.startswith(start)] if new is None else [new if ln.startswith(start) else ln for ln in lines]
    assert out != lines
    return out


def _text(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def _goal_end(lines: list[str], last: str) -> list[str]:
    i = lines.index("  > 1. done")
    return [*lines[:i], last, *lines[i + 1:]]


def _order_swap(lines: list[str]) -> list[str]:
    i = next(k for k, ln in enumerate(lines) if ln.startswith("- **Egress: "))
    return [*lines[:i], lines[i + 1], lines[i], *lines[i + 2:]]


def _after_round(lines: list[str], extra: str) -> list[str]:
    i = next(k for k, ln in enumerate(lines) if ln.startswith("- **Round "))
    return [*lines[:i + 1], extra, *lines[i + 1:]]


def _ground_more(lines: list[str]) -> list[str]:
    i = lines.index("- ground rule two")
    return [*lines[:i + 1], "- ground rule three", *lines[i + 1:]]


# an `old card` cell → (the old card's text, the extra environment the cell sets)
OLD = {
    "K": lambda: _text(k_lines()),
    "the base line says human-gated": lambda: _text(_swap(k_lines(), "- **Base branch: ", HUMAN_BASE)),
    "the base line says human-gated and names goal/13-other": lambda: _text(
        _swap(k_lines(), "- **Base branch: ", HUMAN_BASE.replace("goal/12-slug", "goal/13-other"))),
    "the Goal's quote ends in   > 1. not done": lambda: _text(_goal_end(k_lines(), "  > 1. not done")),
    "the Docker line is the one of a ride with a daemon": lambda: _text(_swap(k_lines(), "- **Docker: ", DOCKER_YES)),
    "the base line says human-gated; the round line says round 2": lambda: _text(
        _swap(_swap(k_lines(), "- **Base branch: ", HUMAN_BASE), "- **Round ", round_line(2, "5"))),
    "K has no issue-context line": lambda: k_text(issue_context=None),
    "the ground-rules block has one more line": lambda: _text(_ground_more(k_lines())),
    "the line - **New: fact.** stands after the round line": lambda: _text(_after_round(k_lines(), "- **New: fact.**")),
    "the egress and the web-research line change places": lambda: _text(_order_swap(k_lines())),
    "an empty file": lambda: "",
    "the Docker line is the one of a ride with a daemon; LAUNCH_ISLAND_CARD_SHADOW=0": lambda: _text(
        _swap(k_lines(), "- **Docker: ", DOCKER_YES)),
}


def _new_card(cell: str) -> str | None:
    if cell == "K":
        return _text(k_lines())
    if cell.startswith("one more line"):
        return _text(_with_empty_quote(k_lines()))
    if cell == "the base line says human-gated":
        return _text(_swap(k_lines(), "- **Base branch: ", HUMAN_BASE))
    if cell == "the run gives no card":
        return None
    raise AssertionError(cell)


def _with_empty_quote(lines: list[str]) -> list[str]:
    i = lines.index("  > 1. done")
    return [*lines[:i + 1], "  > ", *lines[i + 1:]]


def build(case: Case, row) -> None:
    old = OLD[row["old card"]]()
    case.old_card.write_text(old, encoding="utf-8")
    new = _new_card(row["new card"])
    if row["old card"].endswith("LAUNCH_ISLAND_CARD_SHADOW=0"):
        case.env["LAUNCH_ISLAND_CARD_SHADOW"] = "0"
    if new is None:
        case.stub_records = answer(None, "unknown arg: --bogus", outcome="no-card")
    else:
        case.stub_records = answer(new, "WARN: ignored")


def no_arm(cell: str) -> str:
    return "" if cell == "empty" else cell


def shadow_args(case: Case, row) -> list[str]:
    return [str(case.old_card), no_arm(row["old NO_ARM"]), "", "claude", "claude/opus", *ARGV]


def _run(row, tmp_path) -> None:
    case = Case(tmp_path)
    build(case, row)
    push = Server()
    try:
        with allure.step(f"when launch_island_card_shadow with old NO_ARM {row['old NO_ARM']}; old card: {row['old card']}; new card: {row['new card']}"):
            run = case.run("launch_island_card_shadow", shadow_args(case, row), push)
        assert run.reached and run.rc == 0, "the caller's shell went on"
        assert run.same, "no variable of the caller changed"
        lines = [ln for ln in run.stderr.splitlines() if ln.startswith("launch-shadow: card ")]
        assert "WARN: ignored" not in run.stderr
        want = row["result?"]
        if want == "no line":
            assert lines == [] and run.stderr == ""
            return
        assert lines == [f"launch-shadow: card repo=homelab task=issue-291 {want}"]
        if want.startswith("result=differs"):
            facts = want.split("facts=")[1].split(" ")[0].split(",")
            seen = [ln.split(" ")[2] for ln in run.stderr.splitlines() if ln.startswith("launch-shadow: difference ")]
            assert seen == facts
        else:
            assert "launch-shadow: difference" not in run.stderr
        if want == "result=no-card":
            assert "unknown arg: --bogus" in run.stderr.splitlines()
        assert Path(case.old_card).exists()
        assert any(p.startswith(PUSH + "card-shadow/") for p, _b in run.pushes)
    finally:
        push.close()


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SWITCH-SHADOW"), id=i) for i in ROWS])
def test_shadow_case(case_id: str, tmp_path) -> None:
    _run(ROWS[case_id], tmp_path)
