"""The escalation of a no-op round (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for a no-op round?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
comments read with the row's cells and the table's legend applied as value overrides; the row's line is the run's
standard input, and the case asserts the writes in the run's call log, in order, against the legend.
"""

from __future__ import annotations

import re
import sys

import pytest

from scan_island.grammar import events
from scan_island.scan.prs import escalate, noop

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_blocked_on import COMMENTS, COMMENTS_READ
from .test_scan_pr_changes_requested import REPO, _heads
from .world import WORLDS, World, parse_provenance

PAGE = SPECS / "scan-decision.md"
QUESTION = "What does the escalation write for a no-op round?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
ARGV = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.escalate", REPO]
MARKER = "<!-- agent-summary -->"
FIRST, SECOND = 6720285470, 6720285471
EVENT = re.compile(r"- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` · " + re.escape(escalate.TEXT) + r" <!-- agent-event kind=arbitrate ts=(?P=ts) -->")
FAULTS = {
    "the label exists": ("create-label", "status"),
    "the label add fails": ("add-labels", "fail"),
    "the comment update fails": ("update-comment", "fail"),
    "the comment create fails": ("create-comment", "fail"),
    "the comments read fails": (COMMENTS, "fail"),
    "the first comment lacks `id`": (COMMENTS, "absent"),
}


def _summary(named: str) -> str:
    lines = [MARKER]
    for event in named.split(", "):
        kind, hhmm = event.split(" ")
        assert kind == "stats" and re.fullmatch(r"[0-9]{2}:[0-9]{2}", hhmm), event
        ts = f"2026-11-10T{hhmm}:00Z"
        lines.append(f"- `{ts}` · run stats <!-- agent-event kind=stats ts={ts} -->")
    return "\n".join(lines)


def build(first_comment, later_comment, fault) -> World:
    w = World("pr-board")
    assert w.get(COMMENTS, (0, "id")) == FIRST
    if first_comment == "a quoted marker":
        w.set(COMMENTS, (0, "body"), f"Quoted:\n{MARKER}")
    elif first_comment != "as recorded":
        w.set(COMMENTS, (0, "body"), _summary(ticks(first_comment)[0].removeprefix("summary: ")))
    if later_comment != "none":
        assert later_comment == "a summary comment", later_comment
        w.add(COMMENTS, (), copy_of=0, changes={("id",): SECOND, ("created_at",): "2026-11-10T09:30:00Z", ("body",): MARKER})
    if fault != "none":
        target, kind = FAULTS[fault]
        if kind == "status":
            w.fault(target, "status", status=422)
        elif kind == "absent":
            w.fault(target, "absent", field=(0, "id"))
        else:
            w.fault(target, "fail")
    return w


def run(w: World, tmp_path, lines: str):
    f = tmp_path / "lines.txt"
    f.write_text(lines)
    return w.run(ARGV, env={"LINES": str(f)})


def escalation_run(tmp_path, standard_input, first_comment, later_comment, fault):
    w = build(first_comment, later_comment, fault)
    return w, run(w, tmp_path, ticks(standard_input)[0] + "\n")


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _check_write(w: World, name: str, call: dict) -> None:
    """One write of the run against the legend's sentence for its name."""
    argv = call["argv"]
    op, _, ref = name.partition(" ")
    assert call["op"] == op and argv[0] == "api", argv
    if op == "create-label":
        assert f"repos/{REPO}/labels" in argv and _field(argv, "name") == "agent/arbitrate" and _field(argv, "color") == "d93f0b"
    elif op == "add-labels":
        assert f"repos/{REPO}/issues/3147/labels" in argv and _field(argv, "labels[]") == "agent/arbitrate"
    elif op == "update-comment":
        assert argv[argv.index("-X") + 1] == "PATCH" and f"repos/{REPO}/issues/comments/{ref}" in argv
        [old] = [c["body"] for c in w.get(COMMENTS, ()) if c["id"] == int(ref)]
        body = _field(argv, "body")
        assert body.startswith(old + "\n") and EVENT.fullmatch(body.removeprefix(old + "\n")), body
    else:
        assert op == "create-comment" and f"repos/{REPO}/issues/3147/comments" in argv
        body = _field(argv, "body")
        assert body.startswith(MARKER + "\n") and EVENT.fullmatch(body.removeprefix(MARKER + "\n")), body


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation(tmp_path, world, standard_input, first_comment, later_comment, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    w, r = escalation_run(tmp_path, standard_input, first_comment, later_comment, fault)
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
    return escalation_run(tmp_path, *next(p for p in ROWS if p.id == description).values[1:5])[1]


def test_the_page_holds_the_event_line_the_component_writes():
    line = escalate.event("<ts>")
    assert f"``{line}``" in PAGE.read_text("utf-8")
    assert EVENT.fullmatch(escalate.event("2026-11-10T10:00:00Z"))


def test_the_recorded_comment_holds_the_marker_inside_a_line_and_does_not_start_with_it():
    body = World("pr-board").get(COMMENTS, (0, "body"))
    assert MARKER in body and not body.startswith(MARKER) and not any(line.startswith(MARKER) for line in body.split("\n"))


def test_the_comments_read_is_the_first_call_and_the_only_read(tmp_path):
    r = _row(tmp_path, "appended-to-the-summary-comment")
    assert [c["kind"] for c in r.calls] == ["read", "write", "write", "write"] and _heads(r)[0] == COMMENTS_READ


@pytest.mark.parametrize("description", ["rerun-line", "unit-line", "⚖ another-repository"])
def test_a_line_that_is_not_acted_on_makes_no_call(tmp_path, description):
    assert _row(tmp_path, description).calls == []


def test_an_unreadable_comments_read_issues_no_write(tmp_path):
    for description in ("⚖ comments-read-fails", "⚖ id-absent"):
        r = _row(tmp_path, description)
        assert [c["kind"] for c in r.calls] == ["read"] and "the comments read" in r.stderr


def test_the_event_written_is_an_arbitration_the_no_op_check_reads():
    """The body the escalation appends, read back by the no-op-round check: the round is no no-op round any more."""
    stats = [f"- `{ts}` · run stats <!-- agent-event kind=stats ts={ts} -->" for ts in ("2026-11-10T08:00:00Z", "2026-11-10T09:00:00Z")]
    comment = {"body": "\n".join([MARKER, *stats]), "created_at": "2026-11-08T10:20:17Z", "user": {"type": "Bot"}, "author_association": "NONE"}
    assert noop.hold(REPO, 3147, "changes-requested", [comment], "") == f"report changes-requested-noop-round {REPO}#3147"
    after = {**comment, "body": comment["body"] + "\n" + escalate.event("2026-11-10T10:00:00Z")}
    assert events(after["body"])[-1] == ("arbitrate", "2026-11-10T10:00:00Z")
    assert noop.hold(REPO, 3147, "changes-requested", [after], "") is None


def test_two_lines_are_acted_on_in_the_input_order_and_other_lines_between_them_are_not(tmp_path):
    w = build("`summary: stats 08:00, stats 09:00`", "none", "none")
    line = f"report changes-requested-noop-round {REPO}#3147"
    r = run(w, tmp_path, f"{line}\nunit changes-requested|homelab|pr-3557 master\n{line} \n{line}\n")
    assert r.rc == 0 and r.stdout == f"report changes-requested-arbitrated {REPO}#3147\n" * 2
    assert [c["op"] for c in r.calls if c["kind"] == "write"] == ["create-label", "add-labels", "update-comment"] * 2


def test_pr_board_declares_the_update_of_a_comment_and_answers_it_as_it_answers_a_create():
    prov = parse_provenance((WORLDS / "pr-board" / "provenance.yaml").read_text("utf-8"))
    [update] = [x for x in prov["writes"] if x["op"] == "update-comment"]
    assert (update["method"], update["path"], update["operation_id"], update["statuses"]) == (
        "PATCH", "repos/teststuffstash/homelab/issues/comments/{comment_id}", "issues/update-comment", ["200"])
    writes = WORLDS / "pr-board" / "writes"
    assert (writes / "update-comment.200.json").read_bytes() == (writes / "create-comment.201.json").read_bytes()


def test_a_call_without_a_repository_is_a_usage_error(tmp_path):
    f = tmp_path / "lines.txt"
    f.write_text("")
    r = World("pr-board").run(ARGV[:-1], env={"LINES": str(f)})
    assert r.rc == 2 and r.calls == []
