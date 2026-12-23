"""The labelled LAUNCH-DISPATCH-ARGV cases of "The repo" and "The task of a dispatch"."""

from __future__ import annotations

import shlex
from datetime import datetime
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.argv import Launch, Refusal, parse_argv, parse_launch, task
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
REPOS = {r.id: r for r in table_under("The repo", page=DISPATCH)}
TASKS = {r.id: r for r in table_under("The task of a dispatch", page=DISPATCH)}


def split(cell: str) -> list[str]:
    return [] if cell == "(none)" else shlex.split(cell)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-ARGV"), id=i) for i in REPOS])
def test_the_repo(case_id: str) -> None:
    row = REPOS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the launcher is given {row['args']}"):
        result = parse_launch(split(row["args"]))
    with allure.step(f"then exit {row['rc?']}, the repo {row['repo?']} and the line {row['stderr?']}"):
        if isinstance(result, Refusal):
            assert (result.rc, row["repo?"], result.stderr) == (int(row["rc?"]), "—", row["stderr?"])
        else:
            assert isinstance(result, Launch)
            assert (0, result.repo, "—") == (int(row["rc?"]), row["repo?"], row["stderr?"])


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-ARGV"), id=i) for i in TASKS])
def test_the_task_of_a_dispatch(case_id: str) -> None:
    row = TASKS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    params = parse_argv(split(row["argv"]))
    assert not isinstance(params, Refusal)
    now = datetime.strptime(row["now"], "%Y-%m-%dT%H:%M:%SZ")
    with allure.step(f"when the dispatch {row['argv']} is taken at {row['now']}"):
        got = task(params, now)
    with allure.step(f"then its task is {row['task?']}"):
        assert got == row["task?"]
