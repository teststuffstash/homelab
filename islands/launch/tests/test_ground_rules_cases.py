"""The 5 labelled LAUNCH-CARD-GROUND-RULES cases: one per row of "The ground-rules block".

id = the row's description cell; `file`, `card_block?` and `stderr?` are read from the page at
collection. The read is injected (a root process reads a mode-000 file, so a real one would not refuse).
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.ground_rules import UNAVAILABLE, ground_rules
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("The ground-rules block", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
PATH = "/launch/ground-rules.md"
TEXT = "\n# Ground rules  \nFirst — rule.\nSecond rule.\n"


def _raise(exc: OSError):
    def read(_path: str) -> bytes:
        raise exc
    return read


READS = {
    "present": lambda _path: TEXT.encode("utf-8"),
    "absent": _raise(FileNotFoundError(PATH)),
    "zero bytes": lambda _path: b"",
    "unreadable (read refused)": _raise(PermissionError(PATH)),
    "not UTF-8": lambda _path: b"\xff\xfe\x00bad",
}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-GROUND-RULES"), id=i) for i in CASES])
def test_ground_rules_block(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the ground-rules file is {row['file']} at {PATH}"):
        result = ground_rules(PATH, READS[row["file"]])
    block_cell, stderr_cell = row["card_block?"], row["stderr?"]
    with allure.step(f"then the card carries {block_cell}"):
        if block_cell == "the file's text verbatim":
            assert result.block == TEXT
        elif block_cell.endswith(" …"):
            assert result.block.startswith(block_cell.removesuffix(" …"))
            assert result.block == UNAVAILABLE
        else:
            assert block_cell == "the same WARN line"
            assert result.block == UNAVAILABLE
    with allure.step(f"then stderr carries {stderr_cell}"):
        if stderr_cell == "—":
            assert result.stderr is None
        else:
            line = CASES["env-card-ground-rules/missing"]["stderr?"] if stderr_cell == "the same" else stderr_cell
            assert result.stderr == line.replace("<path>", PATH)
