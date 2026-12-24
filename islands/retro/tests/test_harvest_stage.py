"""RETRO-HARVEST-PARTIAL (specs/harvest.md) — no world. One case per row of the page's table: the cells are read from the
page, and a leg's log is built from the lines the legend gives."""

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_name import BEGIN, CELL_LINE, END, GW_LINE, STREAM, thread

from retro_island.harvest_name import Leg
from retro_island.harvest_stage import stage_reports

pytestmark = rule("RETRO-HARVEST-PARTIAL")

PAGE = SPECS / "harvest.md"
ROWS = rows("Which reports are staged, and which cells are named dead?", PAGE)

HARNESS_A = "claude"
PREPARED_AT, SERIES, RUN_ID = "2026-12-21T05:00:41Z", "platform", "r17"
NOTE_WORDS = "one cell's view, not the cross-checked pair"


def lines_of(cell: str, harness: str) -> list[str] | None:
    """The lines of the log a `log A` / `log B` cell names; None = `no file`."""
    if cell == "no file":
        return None
    kind, model = cell.split(" ", 1)
    head = [CELL_LINE.replace("<h>", harness), GW_LINE.replace("<h>", harness).replace("<m>", model), STREAM]
    if kind == "dead":
        return head
    count = {"report": 20, "short": 19}[kind]
    return [*head, BEGIN, *["x"] * count, END]


def leg_of(harness: str, cell: str) -> Leg:
    lines = lines_of(cell, harness)
    return Leg(harness, None if lines is None else "".join(line + "\n" for line in lines))


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_reports_are_staged(row, tmp_path):
    thread(row)
    leg_a = leg_of(HARNESS_A, row["log A"])
    if row["harness B"] == "—":
        assert row["log B"] == "—"
        leg_b = None
    else:
        leg_b = leg_of(row["harness B"], row["log B"])
    with allure.step("When: the reports are staged"):
        staged = stage_reports(leg_a, leg_b, prepared_at=PREPARED_AT, series=SERIES, run_id=RUN_ID, directory=tmp_path)
        written = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
        allure.attach(f"leg A {leg_a!r}\nleg B {leg_b!r}", "the legs and their logs")
        allure.attach(f"{staged!r}\nnote: {staged.note!r}\nthe directory: {written!r}", "what was staged")

    with allure.step(f"Then: expected_reports = {row['reports?']}"):
        assert len(written) == int(row["reports?"])
    slugs = [] if row["staged?"] == "—" else row["staged?"].split(", ")
    names = [f"2026-12-21-platform-r17-{slug}.md" for slug in slugs]
    with allure.step(f"Then: expected_staged = {row['staged?']}"):
        assert list(staged.files) == names
        assert written == {name: b"x\n" * 20 for name in names}
    with allure.step(f"Then: expected_pr_body_names = {row['pr_body_names?']}"):
        if row["pr_body_names?"] == "—":
            assert staged.note is None
        else:
            assert f"⚠ **PARTIAL RUN — no report from: {row['pr_body_names?']}.**" in staged.note
            assert NOTE_WORDS in staged.note
    with allure.step(f"Then: expected_harvest = {row['harvest?']}"):
        assert {True: "fails", False: "goes on"}[staged.failed] == row["harvest?"]
