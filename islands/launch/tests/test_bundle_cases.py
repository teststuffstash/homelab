"""The 7 labelled LAUNCH-BUNDLE-DIRECTIVE cases: the rows of "What the index lists", in `launcher-vars`.

id = the row's description cell. What each read left is the row's whole condition.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.bundle import Bundle, assemble
from launch.ci_red import CiFailure
from launch.directive import Deferral, Directive
from launch.fix_round import FixRound
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("What the index lists", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]


def text_of(name: str) -> str:
    return f"the text of {name}\n"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-DIRECTIVE"), id=i) for i in CASE_IDS])
def test_bundle_index(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])

    d_cell = row["directive"]
    assert d_cell in ("read", "deferred")
    directive = (
        Directive(text_of("issue.md")) if d_cell == "read" else Deferral(0, "the directive's reads deferred")
    )

    fr_cell = row["fix_round"]
    if fr_cell in ("—", "not read"):
        fix_round = None
    elif fr_cell == "deferred":
        fix_round = Deferral(0, "the fix round's reads deferred")
    else:
        lines = tuple(fr_cell.split(" + "))
        assert len(lines) == 3
        assert [ln.split("  ")[0] for ln in lines] == ["pr.md", "reviews.md", "arbitration.md"]
        assert lines[1] == "reviews.md  OK"
        fix_round = FixRound(
            text_of("pr.md") if lines[0] == "pr.md  OK" else None,
            text_of("reviews.md"),
            text_of("arbitration.md") if lines[2] == "arbitration.md  OK" else None,
            lines,
        )

    ci_cell = row["ci_red"]
    if ci_cell in ("—", "not read"):
        ci_red = None
    elif ci_cell == "deferred":
        ci_red = Deferral(0, "the ci-red read deferred")
    else:
        ci_red = CiFailure(text_of("ci-failure.md") if ci_cell == "ci-failure.md  OK" else None, ci_cell)

    got = assemble(directive, fix_round, ci_red)

    if row["rc?"] == "0 (deferred)":
        assert row["index?"] == "—"
        assert row["files?"] == "—"
        inputs = [directive, fix_round, ci_red]
        deferred = [x for x in inputs if isinstance(x, Deferral)]
        assert len(deferred) == 1
        assert got == deferred[0]
        assert got.rc == 0
    else:
        assert row["rc?"] == "—"
        assert isinstance(got, Bundle)
        assert got.index == tuple(row["index?"].split(" + "))
        assert [n for n, _ in got.files] == row["files?"].split(", ")
        assert got.files[0] == ("index.txt", "".join(f"{ln}\n" for ln in got.index))
        for name, text in got.files[1:]:
            assert text == text_of(name)
