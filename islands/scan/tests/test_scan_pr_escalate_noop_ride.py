"""The escalation of a ride that changed nothing (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for a ride that changed nothing?`: the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). The world is built and run by the helpers of
tests/test_scan_pr_escalate.py; the writes are checked as the cases of exhausted rides check them, against this table's
event line.
"""

from __future__ import annotations

import re

import pytest

from scan_island.scan.prs import escalate

from . import test_scan_pr_escalate_rides as rides
from .page import params, tables, ticks
from .rules import rule
from .test_scan_pr_blocked_on import COMMENTS_READ
from .test_scan_pr_changes_requested import REPO, _heads
from .test_scan_pr_escalate import PAGE, build, run

QUESTION = "What does the escalation write for a ride that changed nothing?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
EVENT = re.compile(r"- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` · " + re.escape(escalate.NOOP_RIDE_TEXT) + r" <!-- agent-event kind=arbitrate ts=(?P=ts) -->")


def noop_run(tmp_path, standard_input, first_comment, fault):
    w = build(first_comment, "none", fault)
    return w, run(w, tmp_path, ticks(standard_input)[0] + "\n")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation_of_a_ride_that_changed_nothing(tmp_path, world, standard_input, first_comment, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    saved = rides.EVENT
    rides.EVENT = EVENT
    try:
        w, r = noop_run(tmp_path, standard_input, first_comment, fault)
        assert r.rc == int(expected_exit), r.stdout + r.stderr
        writes = [c for c in r.calls if c["kind"] == "write"]
        named = [] if expected_writes == "none" else ticks(expected_writes)
        assert [c["op"] for c in writes] == [name.partition(" ")[0] for name in named], r.argvs
        for name, call in zip(named, writes, strict=True):
            rides._check_write(w, name, call)
    finally:
        rides.EVENT = saved
    assert r.stdout == ("" if expected_line == "none" else ticks(expected_line)[0] + "\n")
    errors = r.stderr.splitlines()
    if expected_standard_error == "empty":
        assert errors == []
    elif expected_standard_error == "a warning":
        assert len(errors) == 1 and errors[0].startswith(f"escalate[{REPO}]: "), r.stderr
    else:
        assert expected_standard_error == "unreadable"
        assert len(errors) == 1 and errors[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr


def test_the_table_has_its_ten_rows():
    assert len(ROWS) == 10 and NAMES[0] == "world"


def test_the_page_holds_the_event_line_of_a_ride_that_changed_nothing_twice_in_prose_and_legend():
    line = escalate.event("<ts>", escalate.NOOP_RIDE_TEXT)
    assert PAGE.read_text("utf-8").count(f"``{line}``") == 2
    assert EVENT.fullmatch(escalate.event("2026-11-10T10:00:00Z", escalate.NOOP_RIDE_TEXT))


def test_the_comments_read_is_the_first_call_and_the_only_read(tmp_path):
    _, r = noop_run(tmp_path, *next(p for p in ROWS if p.id == "⚖ noop-ride-escalated").values[1:4])
    assert [c["kind"] for c in r.calls] == ["read", "write", "write", "write"] and _heads(r)[0] == COMMENTS_READ
