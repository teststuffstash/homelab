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
    lines = [x for x in run.stdout.splitlines() if x != f"ring {REPO}"]  # a `ring` line is no decision of its own (the ring table)
    spawns = [m[1] for line in lines if (m := re.fullmatch(r"spawn \S+ \S+#(\d+) base=\S+", line))]
    assert len(spawns) == len(lines)
    assert spawns == numbers(expected_spawns)
    reports = [x for x in run.stderr.splitlines() if x.startswith("aging:")]
    if expected_report == "—":
        assert reports == []
    else:
        assert len(reports) == 1 and f"#{numbers(expected_report)[0]} " in reports[0]
    assert _reads(run) == expected_reads(aging_reads)


def _reads(run) -> list[str]:
    return [a[-1] for a in run.argvs if a[:1] == ["api"]]


def test_the_default_lane_prints_the_default_branch_name(tmp_path):
    units = tmp_path / "u.txt"
    units.write_text("queued-dispatch issue-3461 -\nqueued-dispatch issue-3448 master\n", "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    run = World(WORLD).run(argv, env={"UNITS": str(units)})
    assert run.stdout == f"spawn queued-dispatch {REPO}#3461 base=master\nring {REPO}\n"


def test_a_line_naming_another_clause_is_an_error(tmp_path):
    units = tmp_path / "u.txt"
    units.write_text("bogus issue-1 master\n", "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    run = World(WORLD).run(argv, env={"UNITS": str(units)})
    assert run.rc == 2 and "bogus issue-1 master" in run.stderr and run.stdout == ""


COMMENTS_3461 = "api.issues.3461.comments@per_page=100.json"


def _walk(w: World, text: str, tmp_path):
    units = tmp_path / "u.txt"
    units.write_text(text, "utf-8")
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.walk", REPO, "--default-branch", "master"]
    return w.run(argv, env={"UNITS": str(units)})


def _summary(n: int, ts: str = NEWER) -> str:
    return "<!-- agent-summary -->\n" + "".join(f"- run <!-- agent-event kind=dispatch ts={ts} -->\n" for _ in range(n))


def test_a_unit_does_not_count_its_own_items_dispatches(tmp_path):
    w = World(WORLD)
    w.set(COMMENTS_3461, (3, "body"), _summary(3))
    w.set(COMMENTS_3448, (0, "body"), _summary(0))
    run = _walk(w, "changes-requested pr-3448 master\ngoal-decompose issue-3461 master\ngoal-checkpoint issue-3461 master\n", tmp_path)
    assert run.rc == 0, run.stderr
    assert run.stdout == f"spawn changes-requested {REPO}#3448 base=master\nring {REPO}\n"
    assert _reads(run) == [f"repos/{REPO}/issues/3461/events?per_page=100", f"repos/{REPO}/issues/3448/comments?per_page=100"]


@pytest.mark.parametrize("ts", ["not-a-time", "2026-11-30T01:00:00"], ids=["unparsable-ts", "tz-less-ts"])
def test_a_malformed_marker_is_an_unreadable_probe(ts, tmp_path):
    w = World(WORLD)
    w.set(COMMENTS_3448, (0, "body"), _summary(3, ts))
    run = _walk(w, "changes-requested pr-3448 master\ngoal-decompose issue-3461 master\n", tmp_path)
    assert run.rc == 0, run.stderr
    assert run.stdout == f"spawn changes-requested {REPO}#3448 base=master\nring {REPO}\n"
    assert len([x for x in run.stderr.splitlines() if x.startswith("aging:")]) == 1


def test_an_event_without_a_usable_created_at_is_an_unreadable_probe(tmp_path):
    w = World(WORLD)
    w.set(EVENTS_3461, (5, "created_at"), None)
    run = _walk(w, "changes-requested pr-3448 master\ngoal-decompose issue-3461 master\n", tmp_path)
    assert run.rc == 0, run.stderr
    assert run.stdout == f"spawn changes-requested {REPO}#3448 base=master\nring {REPO}\n"
    assert len([x for x in run.stderr.splitlines() if x.startswith("aging:")]) == 1


def test_the_newest_queued_event_on_a_later_page_sets_the_count(tmp_path):
    w = World(WORLD)
    w.set(COMMENTS_3448, (0, "body"), _summary(3))  # 3 lost since the recorded queued event, none since the page-2 one
    for _ in range(100):
        w.add(EVENTS_3461, (), 0)
    w.add(EVENTS_3461, (), 5, {("created_at",): "2026-11-30T03:00:00Z"})
    run = _walk(w, "changes-requested pr-3448 master\ngoal-decompose issue-3461 master\n", tmp_path)
    assert run.rc == 0, run.stderr
    assert run.stdout == f"spawn changes-requested {REPO}#3448 base=master\nring {REPO}\n"
    assert not [x for x in run.stderr.splitlines() if x.startswith("aging:")]
    assert all(a[1:3] == ["--paginate", "--slurp"] for a in run.argvs if a[:1] == ["api"])


RING_ARGS, RING_ROWS = params(TABLES, "Does a pass ring for the units it leaves?")


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(RING_ARGS, RING_ROWS)
def test_does_a_pass_ring_for_the_units_it_leaves(world, units_in_input_order_clause_item_base, expected_spawns, expected_ring, tmp_path):
    assert world == WORLD
    text = "" if units_in_input_order_clause_item_base == "none" else decode_units(units_in_input_order_clause_item_base)
    run = _walk(World(WORLD), text, tmp_path)
    assert run.rc == 0, run.stderr
    lines = run.stdout.splitlines()
    spawns = [m[1] for line in lines if (m := re.fullmatch(r"spawn \S+ \S+#(\d+) base=\S+", line))]
    assert spawns == numbers(expected_spawns)
    rings = lines[len(spawns):]
    assert rings == ([] if expected_ring == "none" else [ticks(expected_ring)[0]])
    assert [x for x in run.stderr.splitlines() if x.startswith("aging:")] == []
    assert _reads(run) == []
