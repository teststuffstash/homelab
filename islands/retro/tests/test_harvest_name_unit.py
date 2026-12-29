"""Unlabelled (no table row names these): the legend's gateway lines against the line's contract, and the inputs the
page marks `Unverified — expected to hold; no row`."""

import json
import re

from conftest import SPECS
from test_harvest_name import CELL_LINE, DEFER_LINE, GW_LINE, NAMING, OLD_LINE, PAGE, QUOTED_LINE, lines_of

from retro_island.harvest_name import Leg, name_legs

DISPATCH = "→ gateway(sessions): dispatch "


def legend() -> str:
    section = PAGE.read_text(encoding="utf-8").split("\n## RETRO-HARVEST-NAME\n", 1)[1].split("\n## ", 1)[0]
    return section.split("\nLegend: `harness A`", 1)[1].split("\n#### ", 1)[0]


def test_every_gateway_line_of_the_legend_matches_the_dispatch_line_pattern():
    pattern = json.loads((SPECS / "cell.schema.json").read_text(encoding="utf-8"))["$defs"]["dispatch_line"]["pattern"]
    written = re.findall(rf"`({re.escape(DISPATCH)}[^`]*)`", legend())
    assert sorted(written) == sorted([GW_LINE, QUOTED_LINE])
    built = [
        line
        for row in NAMING
        for leg in "AB"
        if row[f"harness {leg}"] != "—"
        for line in lines_of(row[f"log {leg}"], row[f"harness {leg}"]) or []
        if line.startswith(DISPATCH)
    ]
    assert built
    for line in written + built:
        assert re.search(pattern, line), line


def test_the_built_lines_are_the_legend_s():
    text = legend()
    for line in (CELL_LINE, OLD_LINE, GW_LINE, DEFER_LINE, QUOTED_LINE):
        assert f"`{line}`" in text, line


OLD = "→ oracle r3 cell goose:old-model — brief /tmp/b.md (1 bytes)\n"
GATEWAY = f"{DISPATCH}new-model [rail=r]\n"


def test_the_gateway_line_wins_wherever_it_stands():
    for log in (OLD + GATEWAY, GATEWAY + OLD):
        a, b = name_legs(Leg("goose", log))
        assert (a.served, a.slug, b) == ("goose:new-model", "new-model", None)


def test_the_leg_s_own_harness_is_used():
    a, _ = name_legs(Leg("claude", OLD))
    assert a.served == "claude:old-model"


def test_a_single_unserved_leg_is_unserved():
    for harness_b in (None, Leg("", None)):
        a, b = name_legs(Leg("claude", None), harness_b)
        assert (a.served, a.slug, b) == ("claude:unserved", "unserved", None)
