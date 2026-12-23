"""The settle hold of the `unarmed-major` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a head in flight hold an unarmed-major unit?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
answers with the row's cells and the table's legend applied as value overrides; the cells are decoded here. A time a
cell gives as minutes before is taken from the machine's clock when the world is built, the clock the entry reads.
"""

from __future__ import annotations

import time

import pytest

from scan_island.scan.prs import currency

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, _heads, run_entry
from .test_scan_pr_unarmed_major import ARGV, COMMENTS, _index, _rides
from .test_scan_pr_unarmed_major_currency import (
    COMMENTS_READ,
    FAULTS,
    FILES_READ,
    RUNS,
    RUNS_READ,
    STATUS,
    STATUS_READ,
    _body,
)
from .world import World

QUESTION = "Does a head in flight hold an unarmed-major unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _time(cell: str) -> str | None:
    """The time a cell names after its comma: minutes before now, a null, or a text that is not a time."""
    what = cell.partition(", ")[2]
    if what == "no time":
        return None
    if what == "not a time":
        return "soon"
    minutes, _, rest = what.partition(" ")
    assert rest == "minutes before", cell
    return time.strftime(STAMP, time.gmtime(time.time() - 60 * int(minutes)))


def build(ci_check_run, iac_sentinel_status, comments, fault) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "major"}])
    if ci_check_run != "as recorded":
        k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
        if ci_check_run.startswith("in flight, "):
            w.set(RUNS, ("check_runs", k, "status"), "in_progress")
            w.set(RUNS, ("check_runs", k, "conclusion"), None)
        else:
            assert ci_check_run.startswith("failure, ") and w.get(RUNS, ("check_runs", k, "conclusion")) == "failure"
        w.set(RUNS, ("check_runs", k, "started_at"), _time(ci_check_run))
    if iac_sentinel_status != "as recorded":
        assert iac_sentinel_status.startswith("pending, ")
        s = next(j for j, st in enumerate(w.get(STATUS, ("statuses",))) if st["context"] == "iac-sentinel")
        w.set(STATUS, ("statuses", s, "state"), "pending")
        w.set(STATUS, ("statuses", s, "created_at"), _time(iac_sentinel_status))
    if comments == "five rides":
        _rides(w)
    elif comments == "blocked-on: human":
        w.set(COMMENTS, (0, "body"), comments)
    elif comments != "as recorded":
        w.set(COMMENTS, (0, "body"), _body(ticks(comments)[0]))
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def settle_run(ci_check_run, iac_sentinel_status, comments, fault):
    return run_entry(build(ci_check_run, iac_sentinel_status, comments, fault), ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_settle_hold(world, ci_check_run, iac_sentinel_status, comments, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = settle_run(ci_check_run, iac_sentinel_status, comments, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _row(description: str):
    return settle_run(*next(p for p in ROWS if p.id == description).values[1:5])


def test_the_table_has_its_thirteen_rows():
    assert len(ROWS) == 13 and NAMES[0] == "world"


def test_a_head_that_settles_makes_no_files_read_though_its_marker_is_the_fingerprint():
    r = _row("⚖ settling-before-currency")
    assert _heads(r)[1:] == [COMMENTS_READ, RUNS_READ, STATUS_READ]


def test_a_head_out_of_the_bound_goes_on_to_the_currency_gate_with_the_two_reads_made_once():
    """The marker's comment keeps its recorded time, 2026-11-08, more than a day before the run: the gate holds and the ride changed nothing."""
    r = settle_run("in flight, 31 minutes before", "as recorded", "a marker `unarmed-major:a9e8997aeb25`", "none")
    assert r.stdout == f"report unarmed-major-noop-ride {REPO}#3147\n" and r.rc == 0
    assert _heads(r)[1:] == [COMMENTS_READ, RUNS_READ, STATUS_READ, *(FILES_READ.format(k=k) for k in (1, 2, 3))]


@pytest.mark.parametrize("description", ["⚖ marker-before-settling", "⚖ rides-before-settling"])
def test_a_marker_or_exhausted_rides_make_no_read_of_the_checks(description):
    assert _heads(_row(description))[1:] == [COMMENTS_READ]


def test_the_bound_is_1800_seconds_and_a_check_exactly_that_old_does_not_hold():
    assert currency.SETTLE_S == 1800
    at = 1_800_000_000
    run = {"name": "ci", "status": "in_progress", "conclusion": None, "started_at": time.strftime(STAMP, time.gmtime(at))}
    checks = ({"check_runs": [run]}, {"statuses": []})
    assert currency.settling(checks, at + 1799) == 1
    assert currency.settling(checks, at + 1800) == 0
    assert currency.settling(checks, at - 5) == 1
    assert currency.settling(({"check_runs": [{**run, "conclusion": "failure"}]}, {"statuses": []}), at + 1) == 0
    assert currency.settling(({"check_runs": []}, {"statuses": []}), at) == 0
    status = {"context": "s", "state": "pending", "created_at": "soon"}
    assert currency.settling(({"check_runs": []}, {"statuses": [status, {**status, "state": "failure"}, {**status, "state": "error"}]}), at) == 1
