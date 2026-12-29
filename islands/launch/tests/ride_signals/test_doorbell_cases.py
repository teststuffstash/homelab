"""The labelled LAUNCH-OUTCOME-DOORBELL cases (homelab#5128): one per row of "Who is rung, and with what".
id = the row's description; the cells are read from the page at collection.
"""

from __future__ import annotations

import json
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.doorbell import DEFAULT_BASE, Ring, StackRow, ring
from page import Row, table_under

OUTCOME = Path(__file__).resolve().parents[2] / "specs" / "outcome.md"
ROWS = table_under("Who is rung, and with what", page=OUTCOME)
CASES = {r.id: r for r in ROWS}
WEBHOOK = "http://doorbell.test"


def stack_of(row: Row) -> StackRow | None:
    """The row's `stack` cell: `the world` = the world's own row (`stack-platform`: platform, graduated)."""
    cell = row["stack"]
    if cell == "none":
        return None
    if cell == "the world":
        assert row["world"] == "stack-platform", row.id
        return StackRow("platform", True)
    name, _, state = cell.partition(", ")
    return StackRow(name, state != "not graduated")


def task_of(row: Row) -> str:
    return row["ride"].split(",")[0].split(" at ")[0]


def webhook_of(row: Row) -> str | None:
    return None if "AGENT_LOOP_WEBHOOK unset" in row["ride"] else WEBHOOK


def runs_again(row: Row) -> bool:
    return "runs itself again" in row["ride"] and "at attempt 2" in row["ride"]


def sent_by(row: Row, post=None) -> tuple[Ring | None, list[Ring]]:
    posts: list[Ring] = []

    def record(r: Ring) -> None:
        posts.append(r)
        if post:
            post(r)

    got = ring(record, task_of(row), row["repo"], stack_of(row), webhook_of(row), runs_again(row))
    return got, posts


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-OUTCOME-DOORBELL"), id=i) for i in CASES])
def test_doorbell(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the ride {row['ride']} of {row['repo']} has ended"):
        got, posts = sent_by(row)
    with allure.step("then it is rung as the row says, or not at all"):
        if row["rung?"] == "no":
            assert got is None and posts == []
            assert row["body?"] == "—"
            return
        assert len(posts) == 1 and posts[0] == got
        assert got.url == row["rung?"]
        assert json.loads(got.body) == json.loads(row["body?"])
        assert got.headers == {"Content-Type": "application/json"} and got.timeout == 5


def test_the_default_address_is_the_pages() -> None:
    assert DEFAULT_BASE + "/coordinate" == CASES["the default address"]["rung?"]
