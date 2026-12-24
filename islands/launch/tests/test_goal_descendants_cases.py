"""The 9 labelled LAUNCH-PREFLIGHT-GOAL-BUDGET cases of "The descendants the walk gives".

id = the row's description cell; the `sub_issue_reads` cell states the answer of every read the walk makes.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.goal_children import Descendant
from launch.goal_descendants import walk_descendants
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("The descendants the walk gives", page=DISPATCH)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
OWNER = "teststuffstash"
GOAL = f"{OWNER}/homelab#600"

_ITEM = re.compile(r"([a-z0-9-]+)#([0-9]+) \((open|closed), (.+?)\)(?:, |$)")
_DESC = re.compile(r"^([a-z0-9-]+)#([0-9]+) (open|closed), (.+)$")
# an item's own size, and the note of the cap it is reserved (no input of the row)
_SIZE = re.compile(r"(.+); a body of ([0-9 ]+) characters: cap \$[0-9.]+")
_NEXT_READ = re.compile(r"; (?=[a-z0-9-]+#[0-9]+ → )")  # an item's size holds a "; " of its own


def _labels(cell: str):
    if cell == "labels not a list":
        return None
    return [] if cell == "no label" else [{"name": x} for x in cell.split(" + ")]


NEXT_LINK = '<https://api.github.com/repositories/1/issues/1/sub_issues?per_page=100&page=2>; rel="next", <https://api.github.com/repositories/1/issues/1/sub_issues?per_page=100&page=3>; rel="last"'


def call_of(repo: str, k: int) -> str:
    """The Legend's call text, written out here — never built by the component's code."""
    return f"GET /repos/{OWNER}/{repo}/issues/{k}/sub_issues?per_page=100"


def item_of(repo: str, number: int, state: str, rest: str, default_body: str | None) -> dict:
    """One sub-issue item: its labels, and the body the cell states or else `default_body` (None = no `body`)."""
    sized = _SIZE.fullmatch(rest)
    labels = sized.group(1) if sized else rest
    body = "x" * int(sized.group(2).replace(" ", "")) if sized else default_body
    out = {"number": number, "state": state, "labels": _labels(labels),
           "repository_url": f"https://api.github.com/repos/{OWNER}/{repo}"}
    return out if body is None else out | {"body": body}


def reads_of(cell: str, default_body: str | None = None) -> list[tuple[str, object]]:
    """(call, answer) in the order the cell states them; the answer is (parsed JSON, Link text or None), or an Exception."""
    out: list[tuple[str, object]] = []
    for part in _NEXT_READ.split(cell):
        m = re.fullmatch(r"([a-z0-9-]+)#([0-9]+) → (.*)", part)
        assert m, part
        call = call_of(m.group(1), int(m.group(2)))
        body = m.group(3)
        link = None
        if body.endswith(" (next page)"):
            body, link = body[: -len(" (next page)")], NEXT_LINK
        if body == "the read fails":
            out.append((call, RuntimeError("the read fails")))
        elif body == "none":
            out.append((call, ([], link)))
        else:
            items = list(_ITEM.finditer(body))
            assert ", ".join(i.group(0).rstrip(", ") for i in items) == body, body
            out.append((call, ([
                item_of(i.group(1), int(i.group(2)), i.group(3), i.group(4), default_body) for i in items
            ], link)))
    return out


def descendants_of(cell: str) -> tuple[Descendant, ...]:
    if cell == "—":
        return ()
    out = []
    for entry in cell.split("; "):
        m = _DESC.match(entry)
        assert m, entry
        labels = frozenset() if m.group(4) == "no label" else frozenset(m.group(4).split(" + "))
        out.append(Descendant(f"{OWNER}/{m.group(1)}#{m.group(2)}", m.group(3) == "closed", labels))
    return tuple(out)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-GOAL-BUDGET"), id=i) for i in CASE_IDS])
def test_the_descendants_the_walk_gives(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    reads = reads_of(row["sub_issue_reads"])
    answers = dict(reads)
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        if call not in answers:
            pytest.fail(f"the row states no answer for {call}")
        a = answers[call]
        if isinstance(a, Exception):
            raise a
        return a

    with allure.step(f"when the walk reads the sub-issues of {GOAL}"):
        result = walk_descendants(GOAL, read)
    with allure.step("then it makes the reads the cell states, no more and no fewer"):
        assert asked == [c for c, _ in reads]
    with allure.step(f"then descendants = {row['descendants?']}"):
        assert result.descendants == descendants_of(row["descendants?"])
    with allure.step(f"then failed_read = {row['failed_read?']}"):
        assert result.descendant_failed == (row["failed_read?"] == "a descendant fetch")
    with allure.step("then it defers only on the goal's own read"):
        assert (result.deferral is not None) == (row["failed_read?"] == "the goal's own read")
