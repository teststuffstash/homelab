"""The escalation of exhausted rides (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for exhausted rides?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
comments read with the row's cells and the table's legend applied as value overrides; the row's line is the run's
standard input, and the case asserts the writes in the run's call log, in order, against the legend. The world is
built and run by the helpers of tests/test_scan_pr_escalate.py, the no-op round's table.
"""

from __future__ import annotations

import re

import pytest

from scan_island.grammar import events
from scan_island.scan.prs import escalate, unarmed_major

from .page import params, tables, ticks
from .rules import rule
from .test_scan_pr_blocked_on import COMMENTS, COMMENTS_READ
from .test_scan_pr_changes_requested import REPO, _heads
from .test_scan_pr_escalate import FIRST, MARKER, PAGE, build, run

QUESTION = "What does the escalation write for exhausted rides?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
LINE = f"report unarmed-major-rides-exhausted {REPO}#3147"
EVENT = re.compile(r"- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` · " + re.escape(escalate.RIDES_TEXT) + r" <!-- agent-event kind=arbitrate ts=(?P=ts) -->")


def rides_run(tmp_path, standard_input, first_comment, fault):
    w = build(first_comment, "none", fault)
    return w, run(w, tmp_path, ticks(standard_input)[0] + "\n")


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _check_write(w, name: str, call: dict) -> None:
    """One write of the run against the legend's sentence for its name."""
    argv = call["argv"]
    op, _, ref = name.partition(" ")
    assert call["op"] == op and argv[0] == "api", argv
    if op == "create-label":
        assert f"repos/{REPO}/labels" in argv and _field(argv, "name") == "agent/arbitrate" and _field(argv, "color") == "d93f0b"
    elif op == "add-labels":
        assert f"repos/{REPO}/issues/3147/labels" in argv and _field(argv, "labels[]") == "agent/arbitrate"
    elif op == "update-comment":
        assert int(ref) == FIRST and argv[argv.index("-X") + 1] == "PATCH" and f"repos/{REPO}/issues/comments/{ref}" in argv
        old = w.get(COMMENTS, (0, "body"))
        body = _field(argv, "body")
        assert body.startswith(old + "\n") and EVENT.fullmatch(body.removeprefix(old + "\n")), body
    else:
        assert op == "create-comment" and f"repos/{REPO}/issues/3147/comments" in argv
        body = _field(argv, "body")
        assert body.startswith(MARKER + "\n") and EVENT.fullmatch(body.removeprefix(MARKER + "\n")), body


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation_of_exhausted_rides(tmp_path, world, standard_input, first_comment, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    w, r = rides_run(tmp_path, standard_input, first_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else ticks(expected_writes)
    assert [c["op"] for c in writes] == [name.partition(" ")[0] for name in named], r.argvs
    for name, call in zip(named, writes, strict=True):
        _check_write(w, name, call)
    assert r.stdout == ("" if expected_line == "none" else ticks(expected_line)[0] + "\n")
    errors = r.stderr.splitlines()
    if expected_standard_error == "empty":
        assert errors == []
    elif expected_standard_error == "a warning":
        assert len(errors) == 1 and errors[0].startswith(f"escalate[{REPO}]: "), r.stderr
    else:
        assert expected_standard_error == "unreadable"
        assert len(errors) == 1 and errors[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr


def _row(tmp_path, description: str):
    return rides_run(tmp_path, *next(p for p in ROWS if p.id == description).values[1:4])[1]


def test_the_table_has_its_eleven_rows():
    assert len(ROWS) == 11 and NAMES[0] == "world"


def test_the_page_holds_the_event_line_of_exhausted_rides_twice_in_prose_and_legend():
    line = escalate.event("<ts>", escalate.RIDES_TEXT)
    assert PAGE.read_text("utf-8").count(f"``{line}``") == 2
    assert EVENT.fullmatch(escalate.event("2026-11-10T10:00:00Z", escalate.RIDES_TEXT))
    assert escalate.RIDES_TEXT != escalate.TEXT


def test_the_comments_read_is_the_first_call_and_the_only_read(tmp_path):
    r = _row(tmp_path, "⚖ rides-exhausted-escalated")
    assert [c["kind"] for c in r.calls] == ["read", "write", "write", "write"] and _heads(r)[0] == COMMENTS_READ


@pytest.mark.parametrize("description", ["debounced-line", "blocked-on-line", "unit-line", "⚖ another-repository"])
def test_a_line_that_is_not_acted_on_makes_no_call(tmp_path, description):
    assert _row(tmp_path, description).calls == []


def test_an_unreadable_comments_read_issues_no_write(tmp_path):
    r = _row(tmp_path, "⚖ comments-read-fails")
    assert [c["kind"] for c in r.calls] == ["read"] and "the comments read" in r.stderr


def test_the_event_written_is_a_ruling_that_reopens_the_rides():
    """The body the escalation appends, read back by the entry's count of rides: five rides before it, none after."""
    summary = {"body": MARKER, "created_at": "2026-11-08T10:20:17Z"}
    rides = [{"body": f"🤖 `state-fp:unarmed-major:00000000000{j}` — dispatching an `unarmed-major` unit", "created_at": f"2026-11-09T0{j}:00:00Z"} for j in range(1, 6)]
    assert unarmed_major.rides([summary, *rides]) == unarmed_major.RIDES
    after = {**summary, "body": summary["body"] + "\n" + escalate.event("2026-11-10T10:00:00Z", escalate.RIDES_TEXT)}
    assert events(after["body"])[-1] == ("arbitrate", "2026-11-10T10:00:00Z")
    assert unarmed_major.rides([after, *rides]) == 0


def test_a_rides_line_and_a_no_op_line_in_one_input_are_each_acted_on_in_the_input_order(tmp_path):
    w = build("`summary: stats 08:00, stats 09:00`", "none", "none")
    r = run(w, tmp_path, f"{LINE}\nreport changes-requested-noop-round {REPO}#3147\n{LINE} \n")
    assert r.rc == 0 and r.stdout == f"report unarmed-major-arbitrated {REPO}#3147\nreport changes-requested-arbitrated {REPO}#3147\n"
    bodies = [_field(c["argv"], "body") for c in r.calls if c["kind"] == "write" and c["op"] == "update-comment"]
    assert [escalate.RIDES_TEXT in b for b in bodies] == [True, False] and [escalate.TEXT in b for b in bodies] == [False, True]
