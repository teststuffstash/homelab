"""The labelled LAUNCH-PREFLIGHT-BODY cases of the three tables that follow "The `Base:` read":
"A malformed block", "What a read answers", "A parser the read cannot use" (homelab#4964).

id = the row's description cell; `key`, `rc?`, `stderr?`, `value?`, `meter?` and `parser` are read from
the page at collection. The `body` cell is prose: the case with the row's id sets up the body it
describes. In the first two tables the parser is `agents/issue_body.py` called in place; in the third it
is the one the row's `parser` cell states.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.base_read import KeyRead, Refusal, read_key, run_process
from page import table_under

HERE = Path(__file__).resolve().parent
DISPATCH = HERE.parent / "specs" / "dispatch.md"
PARSER = HERE.parent.parent.parent / "agents" / "issue_body.py"
REF = "teststuffstash/homelab#1460"
STAND_IN_THAT_SLEEPS = "import time\ntime.sleep(5)\n"
MALFORMED = {r.id: r for r in table_under("A malformed block", page=DISPATCH)}
ANSWERS = {r.id: r for r in table_under("What a read answers", page=DISPATCH)}
UNUSABLE = {r.id: r for r in table_under("A parser the read cannot use", page=DISPATCH)}


def block(*lines: str, below: tuple[str, ...] = (), closed: bool = True) -> str:
    out = "---\n" + "".join(f"{ln}\n" for ln in lines)
    if closed:
        out += "---\n"
    return out + "\nFix it.\n" + "".join(f"\n{ln}\n" for ln in below)


def legacy(*lines: str) -> str:
    return "Fix it.\n" + "".join(f"\n{ln}\n" for ln in lines)


def after_empty_line(body: str) -> str:
    return "\n" + body


def after_prose(body: str) -> str:
    return "Fix it.\n" + body


def cannot_start(argv: Sequence[str], stdin: str) -> tuple[int, str, str]:
    """A starter that fails before any process runs."""
    raise OSError("the start of the parser's process fails")


MALFORMED_BODIES = {k.replace('`', ''): v for k, v in {
    "an unknown key: the refusal is one line": block("Base: goal/12-slug", "Nope: x"),
    "an indented line": block("  Base: goal/12-slug"),
    "a duplicate key": block("Base: goal/12-slug", "Base: goal/13-other"),
    "an unterminated fence": block("Base: goal/12-slug", closed=False),
    "a line that is no `key: value` line": block("Base: goal/12-slug", "junk"),
    "a legacy line under a malformed block does not rescue the read": block("Nope: x", below=("Base: goal/12-slug",)),
    "a `Touches:` read refuses with the same line": block("Touches: a/b", "Nope: x"),
    "a `Budget:` read refuses with the same line": block("Budget: 30", "Nope: x"),
    "a malformed block refuses a read of a key it does not declare": block("Base: goal/12-slug", "Nope: x"),
    "an empty line before a malformed block does not hide it": after_empty_line(block("Nope: x")),
}.items()}
ANSWER_BODIES = {k.replace('`', ''): v for k, v in {
    "no block and no legacy line": "Fix it.\n",
    "a block that does not declare the key": block("Touches: a/b"),
    "the block wins over a legacy line of its key": block("Base: goal/12-slug", below=("Base: goal/99-x",)),
    "a block without the key falls through to the legacy line": block("Touches: a/b", below=("Base: goal/12-slug",)),
    "a legacy `base:` in lower case": legacy("base: goal/12-slug"),
    "an indented legacy `Base:` line declares nothing": legacy("  Base: goal/12-slug"),
    "a legacy `BASE:` declares nothing": legacy("BASE: goal/12-slug"),
    "white space inside a legacy `Base:` value is removed": legacy("Base: goal/12 -slug"),
    "the first of two legacy `Base:` lines, metered once": legacy("Base: goal/12-slug", "Base: goal/13-other"),
    "`Touches:` from the block, as written": block("Touches: a/b, c/d.md"),
    "a legacy `Touches:` line is metered under its key": legacy("Touches: a/b"),
    "`Budget:` from the block": block("Budget: 30"),
    "a legacy `Budget:` line is metered under its key": legacy("Budget: 30"),
    "a key the block declares with no value reads as absent": block("Base:"),
    "a legacy line does not fill a key the block declares with no value": block("Base:", below=("Base: goal/12-slug",)),
    "a `Budget:` the block declares with no value reads as absent": block("Budget:"),
    "white space at the end of a block value is no part of it": block("Touches: a/b  "),
    "a fence under a line of prose is no block: its `Base:` line is a legacy line": after_prose(block("Base: goal/12-slug")),
    "a fence under a line of prose is no block: its unknown key refuses nothing": after_prose(block("Nope: x")),
    "an empty line before the fence leaves it the block": after_empty_line(block("Base: goal/12-slug")),
    "a legacy `touches:` in lower case": legacy("touches: a/b"),
    "a legacy `TOUCHES:` in upper case": legacy("TOUCHES: a/b"),
    "an indented legacy `Touches:` line declares the key": legacy("  Touches: a/b"),
    "two legacy `Touches:` lines are one value, metered once": legacy("Touches: a/b", "Touches: c/d"),
    "a legacy `budget:` in lower case": legacy("budget: 30"),
    "a legacy `BUDGET:` declares nothing": legacy("BUDGET: 30"),
    "an indented legacy `Budget:` line declares nothing": legacy("  Budget: 30"),
    "the first of two legacy `Budget:` lines, metered once": legacy("Budget: 30", "Budget: 40"),
    "a legacy `Budget:` value loses what stands before its first digit": legacy("Budget: $30"),
    "a legacy `Budget:` value with a decimal part is kept": legacy("Budget: 30.5"),
    "a legacy `Budget:` value with text after its number declares nothing": legacy("Budget: 30 USD"),
    "a legacy `Budget:` value with no digit declares nothing": legacy("Budget: thirty"),
    "a first legacy `Budget:` line that is no number is not passed over for a later one": legacy(
        "Budget: thirty", "Budget: 40"
    ),
    "a legacy `Touches:` line after a tab declares the key": legacy("\tTouches: a/b"),
    "three legacy `Touches:` lines are one value, metered once": legacy("Touches: a/b", "Touches: c/d", "Touches: e/f"),
    "white space at the end of a legacy `Touches:` line is no part of its value": legacy("Touches: a/b  "),
    "white space at the end of a legacy `Budget:` line is no part of its value": legacy("Budget: 30  "),
    "white space at the end of a legacy `Base:` line is removed with the rest": legacy("Base: goal/12-slug  "),
    "a block line with no space after its colon declares the key": block("Base:goal/12-slug"),
    "two spaces after a block line's colon are no part of the value": block("Base:  goal/12-slug"),
    "a legacy `Touches:` line with no space after its colon declares the key": legacy("Touches:a/b"),
    "two spaces after a legacy `Touches:` line's colon are no part of the value": legacy("Touches:  a/b"),
    "a legacy `Budget:` line with no space after its colon declares the key": legacy("Budget:30"),
    "a legacy `Base:` line with no space after its colon declares the key": legacy("Base:goal/12-slug"),
    "a sign before a legacy `Budget:` value's first digit is dropped": legacy("Budget: -30"),
    "a dot before a legacy `Budget:` value's first digit is dropped": legacy("Budget: .5"),
    "a text before a legacy `Budget:` value's first digit is dropped": legacy("Budget: TBD, max 5"),
    "white space between two digits of a legacy `Budget:` value joins them": legacy("Budget: 30 40"),
    "white space before the dot of a legacy `Budget:` value is removed": legacy("Budget: 30 .5"),
    "a block's `Budget:` value that is no bare number is answered as written": block("Budget: $30"),
    "two spaces after a legacy `Budget:` line's colon are no part of the value": legacy("Budget:  30"),
    "two spaces after a legacy `Base:` line's colon are removed with the rest": legacy("Base:  goal/12-slug"),
    "a block line with a tab after its colon declares the key": block("Base:\tgoal/12-slug"),
    "a block's `Touches:` line with a tab after its colon declares the key": block("Touches:\ta/b"),
    "a block's `Budget:` line with a tab after its colon declares the key": block("Budget:\t30"),
    "a legacy `Touches:` line with a tab after its colon declares the key": legacy("Touches:\ta/b"),
    "a legacy `Budget:` line with a tab after its colon declares the key": legacy("Budget:\t30"),
    "a legacy `Base:` line with a tab after its colon declares the key": legacy("Base:\tgoal/12-slug"),
    "a legacy `Base:` line that ends at its colon declares nothing": legacy("Base:"),
    "a legacy `Base:` line that ends at its colon hides a later one": legacy("Base:", "Base: goal/12-slug"),
    "a legacy `Budget:` line that ends at its colon declares nothing": legacy("Budget:"),
    "a legacy `Budget:` line that ends at its colon hides a later one": legacy("Budget:", "Budget: 40"),
    "a legacy `Touches:` line that ends at its colon declares nothing": legacy("Touches:"),
    "a legacy `Touches:` line that ends at its colon is passed over": legacy("Touches: a/b", "Touches:", "Touches: c/d"),
}.items()}
UNUSABLE_BODIES = {k.replace('`', ''): v for k, v in {
    "an unreachable parser degrades loudly": block("Base: goal/12-slug"),
    "the degrade names the key read": block("Touches: a/b"),
    "an unreachable parser refuses no malformed block": block("Base: goal/12-slug", "Nope: x"),
    "a parser that ends with another code refuses": block("Base: goal/12-slug"),
    "a parser that cannot be started refuses": block("Base: goal/12-slug"),
    "the degrade of a `Budget:` read": block("Budget: 30"),
    "a `Touches:` read of a parser that ends with another code refuses": block("Touches: a/b"),
    "a `Budget:` read of a parser that ends with another code refuses": block("Budget: 30"),
    "a value printed before another exit code is not taken": block("Base: goal/12-slug"),
    "a parser that does not end is ended and refuses": block("Base: goal/12-slug"),
    "a `Touches:` read of a parser that does not end refuses": block("Touches: a/b"),
    "a `Budget:` read of a parser that does not end refuses": block("Budget: 30"),
}.items()}


def _params(rows: dict) -> list:
    return [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-BODY"), id=i) for i in rows]


def _expect_refusal(result: object, row) -> None:
    with allure.step(f"then exit {row['rc?']} and the one line {row['stderr?']}"):
        assert isinstance(result, Refusal)
        assert result.rc == int(row["rc?"])
        assert result.stderr == row["stderr?"]


@pytest.mark.parametrize("case_id", _params(MALFORMED))
def test_malformed_block(case_id: str) -> None:
    row = MALFORMED[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the launcher reads {row['key']}: from {row['body']} on {REF}"):
        result = read_key(row["key"], REF, MALFORMED_BODIES[case_id], str(PARSER))
    _expect_refusal(result, row)


@pytest.mark.parametrize("case_id", _params(ANSWERS))
def test_read_answers(case_id: str) -> None:
    row = ANSWERS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the launcher reads {row['key']}: from {row['body']} on {REF}"):
        result = read_key(row["key"], REF, ANSWER_BODIES[case_id], str(PARSER))
    assert isinstance(result, KeyRead)
    with allure.step(f"then value {row['value?']}"):
        assert result.value == (None if row["value?"] == "absent" else row["value?"])
    with allure.step(f"then meter {row['meter?']}, and no other line on stderr"):
        want = [] if row["meter?"] == "none" else [row["meter?"]]
        assert result.meter == want
        assert result.stderr == want


@pytest.mark.parametrize("case_id", _params(UNUSABLE))
def test_parser_the_read_cannot_use(case_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    row = UNUSABLE[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    start = run_process
    if row["parser"].startswith("no file at "):
        parser = row["parser"].removeprefix("no file at ")
        assert not Path(parser).exists()
    else:
        printed = re.fullmatch(r"prints (\S+), then ends with exit 1", row["parser"])
        assert printed or row["parser"] in ("ends with exit 1", "cannot be started", "is started and does not end")
        script = tmp_path / "issue_body.py"
        say = f"print({printed[1]!r})\n" if printed else ""
        script.write_text(f"import sys\n{say}sys.exit(1)\n", encoding="utf-8")
        parser = str(script)
        if row["parser"] == "is started and does not end":
            # the real starter, its bound cut to a fraction of a second; unbounded, the stand-in ends 0
            script.write_text(STAND_IN_THAT_SLEEPS, encoding="utf-8")
            monkeypatch.setattr("launch.base_read.PARSER_TIMEOUT", 0.2)
        if row["parser"] == "cannot be started":
            start = cannot_start  # the failing start is the starter's, whatever the file holds
    with allure.step(f"when the launcher reads {row['key']}: from {row['body']} with the parser {row['parser']}"):
        result = read_key(row["key"], REF, UNUSABLE_BODIES[case_id], parser, start)
    if row["value?"] == "—":
        _expect_refusal(result, row)
        return
    assert isinstance(result, KeyRead)
    with allure.step(f"then value {row['value?']}, exit {row['rc?']}, the one line {row['stderr?']}"):
        assert result.value is None and row["value?"] == "absent" and int(row["rc?"]) == 0
        assert result.stderr == [row["stderr?"]]
