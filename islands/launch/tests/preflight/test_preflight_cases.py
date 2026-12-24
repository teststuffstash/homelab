"""LAUNCH-PREFLIGHT-ORDER: the 18 rows of "What the pre-flight answers" — one case per row.

id = the row's description cell. The reads and writes answer from the recorded world and from the row; a
call that is in no `calls?` cell fails the case, a stated call that is not made fails it, and so does a
write the row does not state.
"""

from __future__ import annotations

import re
import shlex
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.argv import Launch, parse_launch
from launch.duplicate import open_prs_call
from launch.goal_children import LedgerEntry
from launch.goal_step import Reads, Writes
from launch.preflight import Env, preflight
from page import table_under
from test_base_read_cases import PARSER

PAGE = Path(__file__).resolve().parent.parent.parent / "specs" / "preflight.md"
ROWS = {r.id: r for r in table_under("What the pre-flight answers", page=PAGE)}
REPO = "teststuffstash/homelab"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
BODY = "x" * 2000  # the legend's item of homelab#1001: reserved $2
OWN = "agent-homelab-issue-4300-r1"


def issue_of(cell: str) -> object:
    bodies = {
        "no block": "Plain issue text.\n",
        "a block with the unknown key Nope: x": "---\nNope: x\n---\n\nx\n",
    }
    if cell == "the read fails":
        return RuntimeError(cell)
    m = re.fullmatch(r"Base: (\S+)", cell)
    body = f"---\nBase: {m.group(1)}\n---\n\nx\n" if m else bodies[cell]
    return {"number": 4300, "title": "t", "body": body, "labels": []}


def pods_of(cell: str, own: str) -> dict:
    items = []
    if cell != "none":
        name, phase = cell.rsplit(" ", 1)
        name = own if name == "own" else OWN if name == "r1" else name
        items.append({"metadata": {"name": name}, "status": {"phase": phase}})
    return {"items": items}


def classify(call: str) -> str:
    if call.startswith("kubectl "):
        return "pods"
    if "/pulls?" in call:
        return "pulls"
    if call.endswith("/parent"):
        return "parent"
    if "/sub_issues" in call:
        return "sub-issues"
    if re.fullmatch(r"GET /repos/\S+/issues/[0-9]+", call):
        return "issue"
    raise AssertionError(f"a call no `calls?` cell names: {call}")


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-ORDER"), id=i) for i in ROWS])
def test_preflight_order(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])

    argv, _, extra = row["argv"].partition(", with ")
    tokens = [] if argv == "(none)" else shlex.split(argv)
    if "--recipe" not in tokens:
        tokens += ["--recipe", ".agents/fix.yaml"]
    launch = parse_launch([REPO, *tokens])
    assert isinstance(launch, Launch), launch
    env = Env("homelab", None, extra != "AGENT_PREFLIGHT=0")
    expected = [] if row["calls?"] == "—" else row["calls?"].split(", ")
    got: list[str] = []

    world = load_gh_world(row["world"]) if row["world"] == "homelab-open-prs" else None
    own = f"agent-homelab-{launch.params.task}-r{launch.params.round}"
    issue = issue_of(row["issue"]) if row["issue"] != "—" else None
    pods = pods_of(row["pods"], own) if row["pods"] != "—" else None
    goal = row["goal"]
    parent = None
    if goal.startswith("#"):
        bodies = {"#600, $3 of $1": "---\nBudget: 1\n---\n\nx\n", "#600, $3 of $5, a legacy line": "Budget: 5\n\nx\n"}
        parent = {"number": 600, "repository_url": f"https://api.github.com/repos/{REPO}",
                  "labels": [{"name": "task/goal"}], "body": bodies[goal]}

    def read(call: str):
        got.append(classify(call))
        kind = got[-1]
        if kind == "issue":
            assert issue is not None, "the row states no issue"
            if isinstance(issue, Exception):
                raise issue
            return issue
        if kind == "pods":
            assert pods is not None, "the row states no pods"
            return pods
        assert kind == "pulls" and call == open_prs_call(REPO), call
        assert world is not None
        return world.answer(call)

    def read_parent(call: str):
        got.append(classify(call))
        assert goal != "—", "the row states no goal"
        return parent

    def read_sub(call: str):
        got.append(classify(call))
        n = int(re.search(r"/issues/([0-9]+)/sub_issues", call).group(1))
        if n == 600:
            return ([{"number": 1001, "state": "closed", "labels": [], "body": BODY,
                      "repository_url": "https://api.github.com/repos/teststuffstash/homelab"}], None)
        return ([], None)

    def read_ledger(keys):
        got.append("ledger")
        return {k: LedgerEntry(Decimal("3")) for k in keys}

    def list_comments(_goal: str):
        got.append("comments")
        return []

    def create(_goal: str, _body: str) -> None:
        got.append("comment")

    def patch(_goal: str, _id: int, _body: str) -> None:
        got.append("comment")

    with allure.step(f"when the pre-flight runs for {row['argv']}"):
        ans = preflight(
            launch, NOW, env, read,
            Reads(read_parent, read_sub, read_ledger, list_comments), Writes(create, patch),
            str(PARSER),
        )

    with allure.step(f"then it makes the calls the row states, in order: {row['calls?']}"):
        assert got == expected
    with allure.step(f"then exit {row['exit?']}"):
        assert ans.exit == row["exit?"]
    with allure.step(f"then lines = {row['lines?']}"):
        want = [] if row["lines?"] == "—" else row["lines?"].split(" + ")
        assert list(ans.lines) == want
    with allure.step(f"then base {row['base?']} and NO_ARM {row['no_arm?']}"):
        if row["base?"] == "—":
            assert ans.base is None and ans.no_arm is None
        else:
            assert ans.base == row["base?"]
            assert ans.no_arm == ("" if row["no_arm?"] == "empty (armed)" else row["no_arm?"])
