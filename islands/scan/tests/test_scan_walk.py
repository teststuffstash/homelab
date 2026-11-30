"""SCAN-LANE-WALK (specs/scan-decision.md): which unit each lane dispatches, over the recorded world `issue-board`.

One case per row of the page's table; the description cell is the case id verbatim, every other header cell a
parameter read through tests/page.py and decoded here. A case feeds the row's units on stdin, builds the lost
dispatches by overriding the body of one recorded comment of #3448 to an `agent-summary` comment holding that
many `agent-event` lines newer than #3461's recorded `agent/queued` event, and runs `python -m scan_island.scan.walk`.
"""

from __future__ import annotations

import re
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
COMMENTS_3448 = "api.issues.3448.comments@per_page=100.json"
EVENTS_3461 = "api.issues.3461.events@per_page=100.json"
NEWER = "2026-11-30T01:00:00Z"  # after #3461's `agent/queued` event (2026-11-29T22:30:14Z)

ARGS, ROWS = params(TABLES, "What does a pass dispatch?")


def decode_units(cell: str) -> str:
    lines = []
    for part in cell.split(";"):
        m = re.fullmatch(r"\s*`([a-z0-9-]+)` ((?:issue|pr)-\d+) → (.+?)\s*", part)
        assert m, part
        base = ticks(m[3])[0] if "`" in m[3] else m[3]
        lines.append(f"{m[1]} {m[2]} {base}")
    return "\n".join(lines) + "\n"


def numbers(cell: str) -> list[str]:
    return re.findall(r"#(\d+)", cell)


def expected_reads(cell: str) -> list[str]:
    if cell == "none":
        return []
    out = []
    for part in cell.split(", "):
        m = re.fullmatch(r"#(\d+)'s (events|comments)", part)
        assert m, part
        out.append(f"repos/{REPO}/issues/{m[1]}/{m[2]}?per_page=100")
    return out


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(ARGS, ROWS)
def test_what_does_a_pass_dispatch(world, units_in_input_order_clause_item_base, lost_dispatches, fault, aging_reads, expected_spawns, expected_report, tmp_path):
    assert world == WORLD
    w = World(WORLD)
    if lost_dispatches not in ("—", ""):
        body = "<!-- agent-summary -->\n" + "".join(f"- run <!-- agent-event kind=dispatch ts={NEWER} -->\n" for _ in range(int(lost_dispatches)))
        w.set(COMMENTS_3448, (0, "body"), body)
    if fault != "—":
        assert fault == "the events read for #3461 fails"
        w.fault(EVENTS_3461, "fail", occurrence=None)
    units = tmp_path / "units.txt"
    units.write_text(decode_units(units_in_input_order_clause_item_base), "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    run = w.run(argv, env={"UNITS": str(units)})
    assert run.rc == 0, run.stderr
    spawns = [m[1] for line in run.stdout.splitlines() if (m := re.fullmatch(r"spawn \S+ \S+#(\d+) base=\S+", line))]
    assert len(spawns) == len(run.stdout.splitlines())
    assert spawns == numbers(expected_spawns)
    reports = [x for x in run.stderr.splitlines() if x.startswith("aging:")]
    if expected_report == "—":
        assert reports == []
    else:
        assert len(reports) == 1 and f"#{numbers(expected_report)[0]} " in reports[0]
    assert [a[1] for a in run.argvs if a[:1] == ["api"]] == expected_reads(aging_reads)


def test_the_default_lane_prints_the_default_branch_name(tmp_path):
    units = tmp_path / "u.txt"
    units.write_text("queued-dispatch issue-3461 -\nqueued-dispatch issue-3448 master\n", "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    run = World(WORLD).run(argv, env={"UNITS": str(units)})
    assert run.stdout == f"spawn queued-dispatch {REPO}#3461 base=master\n"


def test_a_line_naming_another_clause_is_an_error(tmp_path):
    units = tmp_path / "u.txt"
    units.write_text("bogus issue-1 master\n", "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    run = World(WORLD).run(argv, env={"UNITS": str(units)})
    assert run.rc == 2 and "bogus issue-1 master" in run.stderr and run.stdout == ""
