"""The labelled LAUNCH-DISPATCH-ARGV cases of "What each flag leaves" and "An argument the parse refuses"."""

from __future__ import annotations

import shlex
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.argv import Params, Refusal, parse_argv
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
LEAVES = {r.id: r for r in table_under("What each flag leaves", page=DISPATCH)}
REFUSES = {r.id: r for r in table_under("An argument the parse refuses", page=DISPATCH)}

# `params?` name → attribute of Params
_ATTR = {"task": "task", "round": "round", "recipe": "recipe", "run": "run", "work_branch": "work_branch",
         "ref": "ref", "context_repo": "context_repo", "harness": "harness", "model": "model",
         "docker": "docker", "size": "size", "no_arm": "no_arm", "openrouter_secret": "openrouter_secret",
         "no_attach": "no_attach"}


def parse_params_cell(cell: str) -> dict[str, object]:
    out: dict[str, object] = {}
    for part in cell.split("; "):
        name, _, value = part.partition(": ")
        if name == "context_repo":
            out[name] = value.split(", ")
        elif value == "true":
            out[name] = True
        elif value == "''":
            out[name] = ""
        else:
            out[name] = value
    return out


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-ARGV"), id=i) for i in LEAVES])
def test_what_each_flag_leaves(case_id: str) -> None:
    row = LEAVES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the parse meets {row['argv']}"):
        result = parse_argv(shlex.split(row["argv"]))
    with allure.step(f"then exit {row['rc?']} and stderr {row['stderr?']}"):
        assert isinstance(result, Params) and row["rc?"] == "0" and row["stderr?"] == "—"
    expected = parse_params_cell(row["params?"])
    base = Params()
    with allure.step(f"then the params are {row['params?']}, every other as in a parse of no flag"):
        for name, attr in _ATTR.items():
            want = expected.get(name, getattr(base, attr))
            assert getattr(result, attr) == want, name
    with allure.step("then neither cap is exported"):
        assert result.goose_max_turns is None and result.claude_max_turns is None


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-ARGV"), id=i) for i in REFUSES])
def test_an_argument_the_parse_refuses(case_id: str) -> None:
    row = REFUSES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the parse meets {row['argv']}"):
        result = parse_argv(shlex.split(row["argv"]))
    with allure.step(f"then exit {row['rc?']} and the one line {row['stderr?']}"):
        assert isinstance(result, Refusal)
        assert result.rc == int(row["rc?"]) and result.stderr == row["stderr?"].replace("<empty>", "")
    with allure.step("then no dispatch param and no cap is answered"):
        assert not isinstance(result, Params) and not hasattr(result, "goose_max_turns")
        assert not hasattr(result, "task") and not hasattr(result, "round")
