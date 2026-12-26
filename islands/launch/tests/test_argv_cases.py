"""The 4 labelled LAUNCH-DISPATCH-ARGV cases (homelab#3962): one per row of "What the parse leaves behind".

id = the row's description cell; `argv`, the two caps, `rc?` and `stderr?` are read from the page at
collection. `(none)` is the empty list; `<unset>` = the params carry no cap; `—` = a refusal.
"""

from __future__ import annotations

import shlex
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.argv import Params, Refusal, parse_argv
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("What the parse leaves behind", page=DISPATCH)
CASES = {r.id: r for r in ROWS}


def _flags(cell: str) -> list[str]:
    return [] if cell == "(none)" else shlex.split(cell)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-ARGV"), id=i) for i in CASES])
def test_argv_parse(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the parse meets {row['argv']}"):
        result = parse_argv(_flags(row["argv"]))
    refused = isinstance(result, Refusal)
    with allure.step(f"then exit {row['rc?']}"):
        assert (result.rc if isinstance(result, Refusal) else 0) == int(row["rc?"])
    with allure.step(f"then the caps are {row['goose_max_turns?']} / {row['claude_max_turns?']}"):
        if row["goose_max_turns?"] == "—":
            assert refused and row["claude_max_turns?"] == "—"
        else:
            assert isinstance(result, Params)
            for cell, got in ((row["goose_max_turns?"], result.goose_max_turns),
                              (row["claude_max_turns?"], result.claude_max_turns)):
                assert got == (None if cell == "<unset>" else cell)
    with allure.step(f"then stderr {row['stderr?']}"):
        assert (result.stderr if isinstance(result, Refusal) else "—") == row["stderr?"]
