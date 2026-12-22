"""The escalation of exhausted rounds (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for exhausted rounds?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
comments read with the row's cells and the table's legend applied as value overrides; the row's line is the run's
standard input, and the case asserts the writes in the run's call log, in order, against the legend. The world is
built and run by the helpers of tests/test_scan_pr_escalate.py, the no-op round's table.
"""

from __future__ import annotations

import re

import pytest

from scan_island.scan.prs import escalate

from .page import params, tables, ticks
from .rules import rule
from .test_scan_pr_blocked_on import COMMENTS, COMMENTS_READ
from .test_scan_pr_changes_requested import REPO, _heads
from .test_scan_pr_escalate import FIRST, MARKER, PAGE, build, run

QUESTION = "What does the escalation write for exhausted rounds?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
LINE = f"report ci-red-rounds-exhausted {REPO}#3147"
NOOP_TEXT = escalate.KINDS["ci-red-noop-round"][1]


def event_re(text: str) -> re.Pattern[str]:
    return re.compile(r"- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` · " + re.escape(text) + r" <!-- agent-event kind=arbitrate ts=(?P=ts) -->")


EVENT = event_re(escalate.ROUNDS_TEXT)


def rounds_run(tmp_path, standard_input, first_comment, fault):
    w = build(first_comment, "none", fault)
    return w, run(w, tmp_path, ticks(standard_input)[0] + "\n")


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _check_write(w, name: str, call: dict, event: re.Pattern[str]) -> None:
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
        assert body.startswith(old + "\n") and event.fullmatch(body.removeprefix(old + "\n")), body
    else:
        assert op == "create-comment" and f"repos/{REPO}/issues/3147/comments" in argv
        body = _field(argv, "body")
        assert body.startswith(MARKER + "\n") and event.fullmatch(body.removeprefix(MARKER + "\n")), body


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation_of_exhausted_rounds(tmp_path, world, standard_input, first_comment, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    w, r = rounds_run(tmp_path, standard_input, first_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else ticks(expected_writes)
    assert [c["op"] for c in writes] == [name.partition(" ")[0] for name in named], r.argvs
    for name, call in zip(named, writes, strict=True):
        _check_write(w, name, call, event_re(NOOP_TEXT) if "noop-round" in standard_input else EVENT)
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
    return rounds_run(tmp_path, *next(p for p in ROWS if p.id == description).values[1:4])[1]


def test_the_table_has_its_thirteen_rows():
    assert len(ROWS) == 13 and NAMES[0] == "world"


def test_the_page_holds_the_event_line_of_exhausted_rounds_twice_in_prose_and_legend():
    line = escalate.event("<ts>", escalate.ROUNDS_TEXT)
    assert PAGE.read_text("utf-8").count(f"``{line}``") == 2
    assert EVENT.fullmatch(escalate.event("2026-11-10T10:00:00Z", escalate.ROUNDS_TEXT))


def test_the_comments_read_is_the_first_call_and_the_only_read(tmp_path):
    r = _row(tmp_path, "⚖ rounds-exhausted-escalated")
    assert [c["kind"] for c in r.calls] == ["read", "write", "write", "write"] and _heads(r)[0] == COMMENTS_READ


@pytest.mark.parametrize("description", ["⚖ line-with-a-hash", "blocked-on-line", "unit-line", "⚖ another-repository"])
def test_a_line_that_is_not_acted_on_makes_no_call(tmp_path, description):
    assert _row(tmp_path, description).calls == []
