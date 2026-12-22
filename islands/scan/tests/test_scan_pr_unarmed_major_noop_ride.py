"""A ride that changed nothing, at the `unarmed-major` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a ride that changed nothing end the debounce?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
answers with the row's cells and the table's legend applied as value overrides; the cells are decoded here. A time a
cell gives as hours or minutes before is taken from the machine's clock when the world is built, the clock the entry reads.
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
    FILES_READ,
    RUNS,
    RUNS_READ,
    STATUS_READ,
    _body,
)
from .world import World

QUESTION = "Does a ride that changed nothing end the debounce?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
STAMP = "%Y-%m-%dT%H:%M:%SZ"
UNITS = {"hours before": 3600, "minutes before": 60}


def _time(what: str) -> str:
    """The time a cell names: hours or minutes before now, or a text that is not a time."""
    if what == "not a time":
        return "soon"
    count, _, unit = what.partition(" ")
    return time.strftime(STAMP, time.gmtime(time.time() - UNITS[unit] * int(count)))


def _comment(part: str) -> dict:
    """The changes one comment of a `comments` cell asks for: its body and its time."""
    what, _, when = part.rpartition(", ")
    when_t = _time(when)
    if what == "a ruling":
        body = f"<!-- agent-summary -->\n- `{when_t}` · ruling <!-- agent-event kind=arbitrate ts={when_t} -->"
    else:
        body = what if what == "blocked-on: human" else _body(ticks(what)[0])
    return {("body",): body, ("created_at",): when_t}


def build(ci_check_run, comments) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "major"}])
    if ci_check_run != "as recorded":
        assert ci_check_run.startswith("in flight, "), ci_check_run
        k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
        w.set(RUNS, ("check_runs", k, "status"), "in_progress")
        w.set(RUNS, ("check_runs", k, "conclusion"), None)
        w.set(RUNS, ("check_runs", k, "started_at"), _time(ci_check_run.partition(", ")[2]))
    if comments.startswith("five rides, the last "):
        _rides(w)
        w.set(COMMENTS, (5, "body"), w.get(COMMENTS, (5, "body")).replace("000000000005", ticks(comments)[0]))
    else:
        first, *more = comments.split(", then ")
        for path, value in _comment(first).items():
            w.set(COMMENTS, (0, *path), value)
        for part in more:
            w.add(COMMENTS, (), copy_of=0, changes=_comment(part))
    return w


def noop_run(ci_check_run, comments):
    return run_entry(build(ci_check_run, comments), ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_ride_that_changed_nothing(world, ci_check_run, comments, expected_line, expected_exit):
    assert world == "pr-board"
    r = noop_run(ci_check_run, comments)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    assert r.stdout == ticks(expected_line)[0] + "\n" and r.stderr == ""


def _row(description: str):
    return noop_run(*next(p for p in ROWS if p.id == description).values[1:3])


def test_the_table_has_its_ten_rows():
    assert len(ROWS) == 10 and NAMES[0] == "world"


@pytest.mark.parametrize("description", ["⚖ day-old-marker-noop-ride", "⚖ young-marker-debounced"])
def test_the_line_is_decided_after_the_gate_s_reads_and_no_other_read_is_made(description):
    assert _heads(_row(description))[1:] == [COMMENTS_READ, RUNS_READ, STATUS_READ, *(FILES_READ.format(k=k) for k in (1, 2, 3))]


def test_the_bound_is_86400_seconds_and_a_comment_exactly_that_old_has_reached_it():
    assert currency.NOOP_S == 86400
    at = 1_800_000_000
    made = time.strftime(STAMP, time.gmtime(at))
    marker = {"body": "🤖 `state-fp:unarmed-major:1d20cae7a2ff`", "created_at": made}
    assert currency.marker_age([marker], "unarmed-major", "1d20cae7a2ff", at + 86400) == 86400
    assert currency.marker_age([marker], "unarmed-major", "1d20cae7a2ff", at + 86399) < currency.NOOP_S
    assert currency.marker_age([marker], "unarmed-major", "1d20cae7a2ff", at - 60) == -60
    assert currency.marker_age([marker], "unarmed-major", "000000000000", at) is None
    assert currency.marker_age([marker], "merge-conflict", "1d20cae7a2ff", at) is None
    assert currency.marker_age([{**marker, "created_at": "soon"}], "unarmed-major", "1d20cae7a2ff", at) is None
    assert currency.marker_age([{**marker, "created_at": "soon"}, marker], "unarmed-major", "1d20cae7a2ff", at + 5) == 5
    later = {**marker, "created_at": time.strftime(STAMP, time.gmtime(at + 100))}
    assert currency.marker_age([marker, later], "unarmed-major", "1d20cae7a2ff", at + 150) == 50
    assert currency.marker_age([later, marker], "unarmed-major", "1d20cae7a2ff", at + 150) == 50
    quoted = {**marker, "body": "> 🤖 `state-fp:unarmed-major:1d20cae7a2ff`"}
    assert currency.marker_age([quoted], "unarmed-major", "1d20cae7a2ff", at) is None


def test_a_marker_s_comment_later_than_the_run_keeps_the_debounced_line():
    ahead = time.strftime(STAMP, time.gmtime(time.time() + 3600))
    w = build("as recorded", "a marker `unarmed-major:1d20cae7a2ff`, 3 hours before")
    w.set(COMMENTS, (0, "created_at"), ahead)
    r = run_entry(w, ARGV)
    assert r.stdout == f"report unarmed-major-debounced {REPO}#3147 1d20cae7a2ff\n" and r.rc == 0
