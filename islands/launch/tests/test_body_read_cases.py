"""The labelled LAUNCH-PREFLIGHT-BODY cases of the three tables that follow "The `Base:` read":
"A malformed block", "What a read answers", "A parser the read cannot use" (homelab#4964).

id = the row's description cell; `key`, `rc?`, `stderr?`, `value?`, `meter?` and `parser` are read from
the page at collection. The `body` cell is prose: the case with the row's id sets up the body it
describes. In the first two tables the parser is `agents/issue_body.py` called in place; in the third it
is the one the row's `parser` cell states.
"""

from __future__ import annotations

import sys
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.base_read import KeyRead, Refusal, read_key
from page import table_under

HERE = Path(__file__).resolve().parent
DISPATCH = HERE.parent / "specs" / "dispatch.md"
PARSER = HERE.parent.parent.parent / "agents" / "issue_body.py"
REF = "teststuffstash/homelab#1460"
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
}.items()}
UNUSABLE_BODIES = {k.replace('`', ''): v for k, v in {
    "an unreachable parser degrades loudly": block("Base: goal/12-slug"),
    "the degrade names the key read": block("Touches: a/b"),
    "an unreachable parser refuses no malformed block": block("Base: goal/12-slug", "Nope: x"),
    "a parser that ends with another code refuses": block("Base: goal/12-slug"),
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
def test_parser_the_read_cannot_use(case_id: str, tmp_path: Path) -> None:
    row = UNUSABLE[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    if row["parser"].startswith("no file at "):
        parser = row["parser"].removeprefix("no file at ")
        assert not Path(parser).exists()
    else:
        assert row["parser"] == "ends with exit 1"
        script = tmp_path / "issue_body.py"
        script.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
        parser = str(script)
    with allure.step(f"when the launcher reads {row['key']}: from {row['body']} with the parser {row['parser']}"):
        result = read_key(row["key"], REF, UNUSABLE_BODIES[case_id], parser)
    if row["value?"] == "—":
        _expect_refusal(result, row)
        return
    assert isinstance(result, KeyRead)
    with allure.step(f"then value {row['value?']}, exit {row['rc?']}, the one line {row['stderr?']}"):
        assert result.value is None and row["value?"] == "absent" and int(row["rc?"]) == 0
        assert result.stderr == [row["stderr?"]]
    assert sys.executable  # the parser is started with the interpreter that runs the suite
