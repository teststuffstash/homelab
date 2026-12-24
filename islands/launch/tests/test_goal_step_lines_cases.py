"""The 12 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "What the goal step's body reads print".

id = the row's description cell; the `parent_reads` and `parser` cells state the case. Where the parser
`answers` it is `agents/issue_body.py`, called in place.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.base_read import run_process
from launch.goal_step import Reads, Writes, goal_step
from page import table_under
from test_base_read_cases import PARSER
from test_goal_step_cases import REPO, parent_calls_of, parents_of

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("What the goal step's body reads print", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
NO_FILE = "/launcher/agents/issue_body.py"


def _not_started(argv, stdin):
    raise OSError("the start of the process fails")


def _never(argv, stdin):
    pytest.fail(f"a parser was started where no file is: {argv}")


def parser_of(state: str, tmp_path: Path):
    """`(path, run)` of one `parser` cell."""
    if state == "answers":
        return str(PARSER), run_process
    if state == "ends with exit 1":
        stand_in = tmp_path / "issue_body.py"
        stand_in.write_text("raise SystemExit(1)\n", encoding="utf-8")
        return str(stand_in), run_process
    if state == "cannot be started":
        return str(PARSER), _not_started
    assert state == f"no file at {NO_FILE}" and not Path(NO_FILE).exists(), state
    return NO_FILE, _never


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASES])
def test_what_the_goal_steps_body_reads_print(case_id: str, tmp_path: Path) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    parents = parents_of(row["parent_reads"])
    remaining = list(parents)
    asked: list[str] = []
    bodies_read: list[str] = []
    path, start = parser_of(row["parser"], tmp_path)

    def run(argv, stdin):
        bodies_read.append(argv[argv.index("--ref") + 1])
        return start(argv, stdin)

    def read_parent(call: str):
        asked.append(call)
        if not remaining:
            pytest.fail(f"the row states no further parent read, and the step asked {call}")
        a = remaining.pop(0)
        if a == "the read fails":
            raise RuntimeError(a)
        return None if a == "no parent" else a

    def no_comment(*args) -> None:
        pytest.fail(f"no row asks for the goal's comments: {args}")

    with allure.step(f"when the goal step runs for {REPO}#509, the parser: {row['parser']}"):
        ans = goal_step(
            REPO, 509,
            Reads(read_parent, lambda _call: ([], None), lambda _keys: {}, no_comment),
            Writes(no_comment, no_comment),
            path, run,
        )

    with allure.step("then it makes the parent reads the row states and reads each body once"):
        assert asked == parent_calls_of(parents)
        assert len(bodies_read) == len(set(bodies_read))
    with allure.step(f"then verdict = {row['verdict?']}, exit {row['rc?']}"):
        assert ans.verdict == (None if row["verdict?"] == "—" else row["verdict?"])
        assert ans.exit == row["rc?"]
    with allure.step(f"then lines = {row['lines?']}"):
        want = [] if row["lines?"] == "—" else row["lines?"].split(" + ")
        assert list(ans.lines) == want
