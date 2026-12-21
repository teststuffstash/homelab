"""The labelled LAUNCH-CARD-FACTS / LAUNCH-CARD-SPECS-PROCESS cases of the card, whole.

- the 9 rows of "The card's lines in their order" (the card's text from a row's default ride + changes),
- the `env-card-machine-markers/env-card-machine-markers-capture` row of "Which lines a ride's card carries",
- the 3 rows of "The spec-process line".
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch import card as card_mod
from launch.card import (
    HEADING,
    SPEC_PROCESS_MOUNTED,
    SPEC_PROCESS_UNMOUNTED,
    CardParts,
    card,
    specs_process_line,
)
from launch.goal_card import goal_card
from launch.ground_rules import UNAVAILABLE
from page import table_under
from test_card_facts_cases import assert_line, inputs_of, lines_of, volume_entry

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
SCHEMA = CONTEXT.with_name("context.schema.json")
ORDER_ROWS = table_under("The card's lines in their order", page=CONTEXT)
SPEC_ROWS = table_under("The spec-process line", page=CONTEXT)
MARKERS = {r.id: r for r in table_under("Which lines a ride's card carries", page=CONTEXT)}
MARKERS_ID = "env-card-machine-markers/env-card-machine-markers-capture"

# The Legend's default ride (names and values of "A fact's line"'s legend).
DEFAULT_RIDE = inputs_of(
    "docker: no; context_repos: none; task: (not set); preflight: on; mcp_endpoint: not set; harness: claude; "
    "model: m1; base_image: (not set); egress: enforced; profile: (not declared); round: 1; rounds_max: 3; "
    "recipe: fix; base: master; armed: no; proxy_vars: (not set); image_volumes: (none)"
)
DEFAULT_RULES = "- rule one\n- rule two\n"
GOAL = {"number": 62, "title": "Goal: a goal", "body": "## Acceptance\na"}
SCHEMA_CARD = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["card"]["properties"]


def card_of(inputs: dict[str, str], ground_rules: str, goal: bool, specs: str) -> tuple[CardParts, dict[str, str]]:
    one = {fact: lines_of(fact, inputs) for fact in (
        "Package proxies", "Context repos", "Docker", "Egress", "Web research", "Round", "Write scope",
        "Base branch", "Issue context", "Image volumes", "Feedback tool")}
    names: dict[str, str] = {}
    vols = one["Image volumes"]
    cell = inputs["image_volumes"]
    if cell == "(unreadable)":
        names["image volumes unreadable"] = vols[0]
    elif cell != "(none)":
        for part, line in zip(cell.split(", "), vols, strict=True):
            names[f"image volume {volume_entry(part)[0]}"] = line

    def first(fact: str) -> str | None:
        return one[fact][0] if one[fact] else None

    parts = CardParts(
        ground_rules=ground_rules,
        package_proxies=one["Package proxies"][0],
        docker=one["Docker"][0],
        egress=one["Egress"][0],
        web_research=one["Web research"][0],
        round=one["Round"][0],
        write_scope=one["Write scope"][0],
        context_repos=first("Context repos"),
        base=first("Base branch"),
        goal=goal_card(GOAL) if goal else None,
        issue_context=first("Issue context"),
        image_volumes=vols,
        specs_process=specs,
        feedback=one["Feedback tool"],
    )
    texts = {
        "ground rules": ground_rules, "package proxies": parts.package_proxies,
        "context repos": parts.context_repos or "", "Docker": parts.docker, "egress": parts.egress,
        "web research": parts.web_research, "round": parts.round, "write scope": parts.write_scope,
        "base branch": parts.base or "", "goal lines": parts.goal or "",
        "issue context": parts.issue_context or "", "spec process": specs_process_line(specs) or "",
        "feedback tool": one["Feedback tool"][0] if one["Feedback tool"] else "",
        "version skew": one["Feedback tool"][1] if one["Feedback tool"] else "",
        **names,
    }
    return parts, texts


def ended(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-FACTS"), id=r.id) for r in ORDER_ROWS])
def test_the_cards_lines_in_their_order(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    changes = {} if row["changes"] == "—" else inputs_of(row["changes"])
    ground = {"unavailable": UNAVAILABLE, "no line break at its end": "- rule one\n- rule two"}.get(
        changes.pop("ground_rules", ""), DEFAULT_RULES)
    goal = changes.pop("goal", "") == "#62"
    specs = changes.pop("specs_process", "")
    inputs = {**DEFAULT_RIDE, **changes}
    with allure.step("when the row's ride's lines are put into a card"):
        parts, texts = card_of(inputs, ground, goal, specs)
        out = card(parts)
    expected = HEADING + "\n\n" + "".join(
        "" if name == "heading" else ended(texts[name]) for name in row["card?"].split(" + ") if name != "heading")
    with allure.step("then the card is the named parts in order, each ended by one line break"):
        assert out == expected
        assert out.endswith("\n") and not out.endswith("\n\n")


@pytest.mark.parametrize("case_id", [pytest.param(MARKERS_ID, marks=rule("LAUNCH-CARD-FACTS"), id=MARKERS_ID)])
def test_no_issue_link_id_or_date_in_a_fact_line(case_id: str) -> None:
    row = MARKERS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    m = re.fullmatch(r"the default claim \(claude, egress enforced, no Docker\): (.*)", row["knob"])
    assert m, f"knob cell not understood: {row['knob']!r}"
    inputs = {**inputs_of(m.group(1)), "harness": "claude", "egress": "enforced", "docker": "no", "model": "m1"}
    with allure.step("when the default claim's card is put together"):
        parts, _ = card_of(inputs, DEFAULT_RULES, False, "")
        out = card(parts)
    after = out.split(DEFAULT_RULES, 1)[1].splitlines()
    with allure.step("then 6 lines follow the ground rules, each a list item without a link, an id or a date"):
        assert len(after) == 6
        for line in after:
            assert line.startswith("- ")
            assert not re.search(r"#\d|github\.com/|FU-\d|ADR-\d|\d{4}-\d{2}-\d{2}", line), line


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-SPECS-PROCESS"), id=r.id) for r in SPEC_ROWS])
def test_the_spec_process_line(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    state = row["specs_process"].replace('"', "")
    with allure.step("when the line of the state is asked for"):
        line = specs_process_line(state)
    with allure.step("then it has the row's pieces, or none"):
        if row["line?"] == "—":
            assert line is None
        else:
            assert line is not None
            assert_line(line, row["line?"])


def test_the_constants_equal_their_schema_texts() -> None:
    assert HEADING == SCHEMA_CARD["heading"]["const"]
    assert SPEC_PROCESS_MOUNTED == SCHEMA_CARD["specs_process"]["x-line-mounted"]
    assert SPEC_PROCESS_UNMOUNTED == SCHEMA_CARD["specs_process"]["x-line-unmounted"]
    with pytest.raises(ValueError):
        specs_process_line("other")
    assert card_mod.specs_process_line("") is None


def test_the_tables_have_their_rows_in_launcher_vars() -> None:
    assert len(ORDER_ROWS) == 9 and len(SPEC_ROWS) == 3
    assert {r["world"] for r in ORDER_ROWS + SPEC_ROWS} == {"launcher-vars"}
