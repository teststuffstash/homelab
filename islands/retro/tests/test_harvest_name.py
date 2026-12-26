"""RETRO-HARVEST-NAME (specs/harvest.md) — no world. One case per row of the page's two tables: the cells are read from the
page, and a leg's log is built from the lines the legend gives."""

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows

from retro_island.harvest_name import Leg, name_legs, report_file_name

pytestmark = rule("RETRO-HARVEST-NAME")

PAGE = SPECS / "harvest.md"
NAMING = rows("How are the two legs named?", PAGE)
FILES = rows("What is a report's file called?", PAGE)

BEGIN, END = "BEGIN-RETRO-REPORT", "END-RETRO-REPORT"
STREAM = "→ streaming pod log"
CELL_LINE = "→ oracle r3 cell <h> (role retro — the gateway serves the model) — brief /tmp/b.md (1 bytes)"
OLD_LINE = "→ oracle r3 cell <h>:<m> — brief /tmp/b.md (1 bytes)"
GW_LINE = "→ gateway(sessions): dispatch <m> [rail=r,harness=<h>,session=s,context_tokens=null] (task=retro-r3, round=1)"
DEFER_LINE = "→ gateway(sessions): defer — [gateway-unreachable] retry_after=?s"
QUOTED_LINE = "→ gateway(sessions): dispatch claude/haiku [rail=anthropic,harness=claude,session=q]"


def lines_of(cell: str, harness: str) -> list[str] | None:
    """The lines of the log a `log A` / `log B` cell names; None = `no file`."""
    cell_line = CELL_LINE.replace("<h>", harness)
    if cell == "no file":
        return None
    if cell == "quoted":
        return [cell_line, STREAM, BEGIN, QUOTED_LINE, END]
    if cell.startswith("deferred, then "):
        return [cell_line, DEFER_LINE, *lines_of(cell.removeprefix("deferred, then "), harness)]
    if cell.startswith("old "):
        h, model = cell.removeprefix("old ").split(":", 1)
        return [OLD_LINE.replace("<h>", h).replace("<m>", model), STREAM, BEGIN, "x", END]
    assert cell.startswith("gw "), f"no such log in the legend: {cell!r}"
    model = cell.removeprefix("gw ").removesuffix(", no report")
    full = [cell_line, GW_LINE.replace("<h>", harness).replace("<m>", model), STREAM, BEGIN, "x", END]
    return full[:3] if cell.endswith(", no report") else full


def log_of(cell: str, harness: str) -> str | None:
    lines = lines_of(cell, harness)
    return None if lines is None else "".join(line + "\n" for line in lines)


def thread(row):
    """Each column as the parameter of the report the join reads (`name?` → `expected_name`); the given step names the inputs."""
    inputs = []
    for header, value in row.items():
        if header in ("id", "description"):
            continue
        if header.endswith("?"):
            allure.dynamic.parameter(f"expected_{header[:-1]}", value)
        else:
            allure.dynamic.parameter(header, value)
            inputs.append(f"{header} = {value}")
    with allure.step("Given: row " + " · ".join(inputs)):
        pass


@pytest.mark.parametrize("row", NAMING, ids=[r["id"] for r in NAMING])
def test_legs_are_named(row):
    thread(row)
    harness_a, harness_b = row["harness A"], row["harness B"]
    leg_a = Leg(harness_a, log_of(row["log A"], harness_a))
    if harness_b == "—":
        assert row["log B"] == "—"
        leg_b = None
    else:
        leg_b = Leg(harness_b, log_of(row["log B"], harness_b))
    with allure.step("When: the legs are named"):
        a, b = name_legs(leg_a, leg_b)
        allure.attach(f"leg A {leg_a!r}\nleg B {leg_b!r}\nnamed: {a!r} {b!r}", "the legs and their names")
    answers = {"a_served?": a.served, "b_served?": "—" if b is None else b.served, "a_dest?": a.slug, "b_dest?": "—" if b is None else b.slug}
    for column, answer in answers.items():
        with allure.step(f"Then: expected_{column[:-1]} = {row[column]}"):
            assert answer == row[column]


@pytest.mark.parametrize("row", FILES, ids=[r["id"] for r in FILES])
def test_report_file_name(row):
    thread(row)
    with allure.step("When: the report's file is named"):
        name = report_file_name(row["prepared_at"], row["series"], row["run_id"], row["slug"])
        allure.attach(name, "the file name")
    with allure.step(f"Then: expected_file = {row['file?']}"):
        assert name == row["file?"]
