"""The labelled LAUNCH-CARD-FACTS cases: the 11 rows of "A fact's line".

A row's `lines?` cell gives each line by its pieces (the legend of the table); the whole text of a
line is its fact's `x-line` in `context.schema.json`.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.card_facts import context_repos_line, docker_line, feedback_lines, issue_context_line
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("A fact's line", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


def inputs_of(cell: str) -> dict[str, str]:
    return dict(item.split(": ", 1) for item in cell.split("; "))


def lines_of(fact: str, inputs: dict[str, str]) -> list[str]:
    if fact == "Docker":
        assert inputs["docker"] in ("yes", "no")
        return [docker_line(inputs["docker"] == "yes")]
    if fact == "Context repos":
        urls = [] if inputs["context_repos"] == "none" else inputs["context_repos"].split(", ")
        line = context_repos_line(urls)
        return [] if line is None else [line]
    if fact == "Issue context":
        assert inputs["preflight"] in ("on", "off")
        line = issue_context_line(inputs["task"], inputs["preflight"] == "on")
        return [] if line is None else [line]
    if fact == "Feedback tool":
        assert inputs["mcp_endpoint"] in ("set", "not set")
        endpoint = "https://mcp.example.test/mcp" if inputs["mcp_endpoint"] == "set" else ""
        return feedback_lines(endpoint, inputs["harness"], inputs["model"], inputs["base_image"])
    pytest.fail(f"fact cell not understood: {fact!r}")


def assert_line(line: str, cell: str) -> None:
    plain = line.replace("`", "")
    open_end = cell.endswith(" …")
    pieces = cell.removesuffix(" …").split(" … ")
    assert plain.startswith("- " + pieces[0])
    at = 0
    for piece in pieces:
        found = plain.find(piece, at)
        assert found >= 0, f"piece not found after {at}: {piece!r}"
        at = found + len(piece)
    if not open_end:
        assert at == len(plain)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-FACTS"), id=i) for i in CASE_IDS])
def test_a_facts_line(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step("when the fact's lines are built from the row's inputs"):
        out = lines_of(row["fact"], inputs_of(row["inputs"]))
    cell = row["lines?"]
    if cell == "—":
        with allure.step("then the card carries no line of that fact"):
            assert out == []
        return
    cells = cell.split(" + ")
    with allure.step("then each line has the row's pieces"):
        assert len(out) == len(cells)
        assert not any("\n" in line for line in out)
        for line, one in zip(out, cells, strict=True):
            assert_line(line, one)
