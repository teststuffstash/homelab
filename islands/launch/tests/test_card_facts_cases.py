"""The labelled LAUNCH-CARD-FACTS cases: the 41 rows of "A fact's line".

A row's `lines?` cell gives each line by its pieces (the legend of the table); the whole text of a
line is a key of its fact in `context.schema.json`.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.card_facts import (
    base_line,
    context_repos_line,
    docker_line,
    docker_not_reached_line,
    egress_line,
    feedback_lines,
    image_volume_lines,
    issue_context_line,
    package_proxies_line,
    round_line,
    web_research_line,
    write_scope_line,
)
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("A fact's line", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


def inputs_of(cell: str) -> dict[str, str]:
    return dict(item.split(": ", 1) for item in cell.split("; "))


VOLUME_ENTRY = re.compile(r"(.*) at (\S+) from (\S+) → (mounted|not served|outside the fence|name collides|path collides)")


def volume_entry(text: str) -> tuple[str, str, str, str]:
    m = VOLUME_ENTRY.fullmatch(text)
    assert m, f"image volume entry not understood: {text!r}"
    name, path, reference, outcome = m.groups()
    return ("" if name == "(empty)" else name, path, reference, outcome)


def lines_of(fact: str, inputs: dict[str, str]) -> list[str]:
    if fact == "Docker":
        assert inputs["docker"] in ("yes", "no", "not reached")
        if inputs["docker"] == "not reached":
            return [docker_not_reached_line(inputs["docker_paths"].split(", "))]
        assert "docker_paths" not in inputs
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
    if fact == "Egress":
        assert inputs["egress"] in ("enforced", "monitored")
        profile = inputs.get("profile", "")
        if profile == "(not declared)":
            profile = ""
        return [egress_line(inputs["egress"] == "enforced", profile)]
    if fact == "Web research":
        return [web_research_line(inputs["harness"])]
    if fact == "Round":
        limit = None if inputs["rounds_max"] == "(not set)" else inputs["rounds_max"]
        return [round_line(int(inputs["round"]), limit)]
    if fact == "Write scope":
        assert inputs["recipe"] in ("fix", "research")
        return [write_scope_line(inputs["recipe"] == "research")]
    if fact == "Base branch":
        assert inputs["armed"] in ("yes", "no")
        line = base_line(inputs["base"], inputs["armed"] == "yes")
        return [] if line is None else [line]
    if fact == "Package proxies":
        assert inputs["egress"] in ("enforced", "monitored")
        cell = inputs["proxy_vars"]
        env = {} if cell == "(not set)" else dict(part.split("=", 1) for part in cell.split(", "))
        return [package_proxies_line(inputs["egress"] == "enforced", env)]
    if fact == "Image volumes":
        cell = inputs["image_volumes"]
        if cell == "(none)":
            return image_volume_lines([])
        if cell == "(unreadable)":
            return image_volume_lines(None)
        return image_volume_lines([volume_entry(part) for part in cell.split(", ")])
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
