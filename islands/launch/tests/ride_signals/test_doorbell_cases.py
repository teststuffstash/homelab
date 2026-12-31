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
from launch.follow_run import _stack_of
from page import Row, table_under
from worlds import load_stack_world

OUTCOME = Path(__file__).resolve().parents[2] / "specs" / "outcome.md"
ROWS = table_under("Who is rung, and with what", page=OUTCOME)
CASES = {r.id: r for r in ROWS}
WEBHOOK = "http://doorbell.test"


def stack_rows(row: Row) -> list[dict]:
    """The stacks file of the case. It always holds the recorded `platform` row (`stack-platform`); a `stack` cell
    `<name>, …` adds a row that lists the repo, with `graduated` false or without the key, as the cell says."""
    rows = [load_stack_world("stack-platform").get("row")]
    cell = row["stack"]
    if cell == "the world":
        assert row["world"] == "stack-platform", row.id
    elif cell != "none":
        name, _, state = cell.partition(", ")
        key = {"graduated false": {"graduated": False}, "no graduated key": {}}[state]
        rows.append({"name": name, "repos": [row["repo"]], **key})
    return rows


def stack_of(row: Row, root: Path) -> StackRow | None:
    """The stack row as the launcher reads it from its `--stacks` file."""
    path = root / "stacks.json"
    path.write_text(json.dumps({"stacks": stack_rows(row)}), encoding="utf-8")
    return _stack_of(str(path), row["repo"])


def task_of(row: Row) -> str:
    return row["ride"].split(",")[0].split(" at ")[0]


def webhook_of(row: Row) -> str | None:
    return None if "AGENT_LOOP_WEBHOOK unset" in row["ride"] else WEBHOOK


def runs_again(row: Row) -> bool:
    return "runs itself again" in row["ride"] and "at attempt 2" in row["ride"]


def sent_by(row: Row, root: Path, post=None) -> tuple[Ring | None, list[Ring]]:
    posts: list[Ring] = []

    def record(r: Ring) -> None:
        posts.append(r)
        if post:
            post(r)

    got = ring(record, task_of(row), row["repo"], stack_of(row, root), webhook_of(row), runs_again(row))
    return got, posts


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-OUTCOME-DOORBELL"), id=i) for i in CASES])
def test_doorbell(case_id: str, tmp_path: Path) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the ride {row['ride']} of {row['repo']} has ended"):
        got, posts = sent_by(row, tmp_path)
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
