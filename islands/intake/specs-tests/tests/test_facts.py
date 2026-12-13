"""specs/facts.md — one rule()-labelled case per row; every case runs the real script.

Expected values are literals, each read off the page's row (the comment names it).
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

import run
from conftest import rule

CHECK = "facts-check.sh"

TITLE = "# Island facts"
SHAPE = "Body shape: spec"
SOURCES = ["## Sources", "| question | read | note |", "|---|---|---|", "| What the page says | the page | — |"]
RIDE = ["## What a ride can do", "- Recipe: the fix recipe."]

L_ABSENT = "the facts file does not exist (or is empty)"
L_SHAPE = "no single `Body shape: spec|edit` line"
L_SRC_HEAD = "no `## Sources` heading"
L_SRC_TABLE = "`## Sources` has no `| question | read | note |` table"
L_SRC_ROW = "`## Sources` table has no row"
L_RIDE_HEAD = "no `## What a ride can do` heading"
L_RIDE_EMPTY = "`## What a ride can do` is empty"
USAGE = "facts-check: usage: facts-check.sh [--sections] <facts file>"


def _whole(shape=(SHAPE,), sources=SOURCES, ride=RIDE) -> str:
    parts = [[TITLE], list(shape), list(sources), list(ride)]
    return "\n\n".join("\n".join(p) for p in parts if p) + "\n"


def _case(desc: str):
    return pytest.param(desc, marks=rule("INTAKE-FACTS-USABLE"), id=desc)


# description → (file text or None for "no file" / "" for empty, printed lines, exit)
CASES: dict[str, tuple[str | None, list[str], int]] = {
    # row complete
    "complete": (_whole(), [], 0),
    # row missing-file
    "missing-file": (None, [L_ABSENT], 1),
    # row empty-file
    "empty-file": ("", [L_ABSENT], 1),
    # row no-body-shape
    "no-body-shape": (_whole(shape=()), [L_SHAPE], 1),
    # row two-body-shapes
    "two-body-shapes": (_whole(shape=(SHAPE, "Body shape: edit")), [L_SHAPE], 1),
    # row body-shape-unknown-value
    "body-shape-unknown-value": (_whole(shape=("Body shape: prose",)), [L_SHAPE], 1),
    # row no-sources-heading
    "no-sources-heading": (_whole(sources=()), [L_SRC_HEAD], 1),
    # row sources-without-table
    "sources-without-table": (_whole(sources=("## Sources", "Nothing tabulated here.")), [L_SRC_TABLE], 1),
    # row sources-two-column-header
    "sources-two-column-header": (
        _whole(sources=("## Sources", "| question | read |", "|---|---|", "| What the page says | the page |")),
        [L_SRC_TABLE], 1),
    # row sources-table-without-row
    "sources-table-without-row": (_whole(sources=SOURCES[:3]), [L_SRC_ROW], 1),
    # row sources-row-read-empty
    "sources-row-read-empty": (
        _whole(sources=(*SOURCES[:3], "| What the page says |  | — |")), [L_SRC_ROW], 1),
    # row no-ride-heading
    "no-ride-heading": (_whole(ride=()), [L_RIDE_HEAD], 1),
    # row ride-section-empty
    "ride-section-empty": (_whole(ride=RIDE[:1]), [L_RIDE_EMPTY], 1),
    # row three-parts-missing
    "three-parts-missing": (TITLE + "\n", [L_SHAPE, L_SRC_HEAD, L_RIDE_HEAD], 1),
}


@pytest.mark.parametrize("desc", [_case(d) for d in CASES])
def test_facts_check_prints(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    text, printed, code = CASES[desc]
    f = tmp_path / "facts.md"
    if text is not None:
        f.write_text(text, encoding="utf-8")
    r = run.script(CHECK, str(f))
    assert r.stdout.splitlines() == printed
    assert r.stderr == ""  # every row but no-file-argument: stderr —
    assert r.returncode == code


@pytest.mark.parametrize("desc", [_case("no-file-argument")])
def test_no_file_argument(desc: str) -> None:
    # row no-file-argument: nothing on stdout, the usage line on stderr, exit 2.
    allure.dynamic.title(desc)
    r = run.script(CHECK)
    assert r.stdout == ""
    assert r.stderr.splitlines() == [USAGE]
    assert r.returncode == 2


@pytest.mark.parametrize("desc", [pytest.param("every-listed-island-usable", marks=rule("INTAKE-FACTS-LISTED"),
                                               id="every-listed-island-usable")])
def test_every_listed_island_usable(desc: str) -> None:
    # row every-listed-island-usable: the list exits 0 and prints >= 1 name; each name's facts file prints
    # nothing and exits 0.
    allure.dynamic.title(desc)
    listed = run.script("intake-select.sh", "--list-islands")
    assert listed.returncode == 0, f"--list-islands exited {listed.returncode}: {listed.stderr}"
    names = listed.stdout.split()
    assert names, "--list-islands printed no name"
    bad = []
    for name in names:
        r = run.script(CHECK, f"docs/intake/{name}.md")
        if r.stdout != "" or r.returncode != 0:
            bad.append(f"{name}: exit {r.returncode}, printed {r.stdout!r}")
    assert not bad, "islands without a usable facts file: " + "; ".join(bad)
