"""The escalation's stamp repair (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for a stamp repair?`: the description cell is the case id verbatim, every other header cell a
parameter (tests/page.py). Each row's state is #3147's recorded comments read and its reviews read with the row's cells applied as value overrides, as the
table's legend says; the row's line is the run's standard input.
"""

from __future__ import annotations

import re

import pytest

from scan_island.scan.prs import escalate

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import REPO
from .test_scan_pr_escalate import ARGV, run
from .world import World

PAGE = SPECS / "scan-decision.md"
QUESTION = "What does the escalation write for a stamp repair?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
COMMENTS = "api.issues.3147.comments@per_page=100.json"
REVIEWS = "api.pulls.3147.reviews@per_page=100.json"
OTHER_REVIEWS = "api.pulls.3557.reviews@per_page=100.json"
I = "PRR_kwDODboMws8AAAABZLK_gQ"  # noqa: E741
MARKER = "<!-- agent-summary -->"
SUMMARY = f"{MARKER}\n- `2026-11-10T08:00:00Z` · run stats <!-- agent-event kind=stats ts=2026-11-10T08:00:00Z -->"
FIRST = 6720285470
WHAT = {
    "stamp": "the automerge stamp's approval was dismissed",
    "label": "the label automerge was removed",
    "both": "the automerge stamp's approval was dismissed and the label automerge was removed",
}
MESSAGE = "stamp repair: this approval is the automerge stamp's, on an un-armed major pull request; it is dismissed so that the migration lens can review."
EVENT = re.compile(r"- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` · \*\*stamp repair\*\* — (?P<what>.*); the migration lens can review this un-armed major pull request now\. <!-- agent-event kind=repair ts=(?P=ts) -->")
FAULTS = {
    "the comments read fails": (COMMENTS, "fail"),
    "the reviews read fails": (REVIEWS, "fail"),
    "the dismissal is refused": ("dismiss-review", "status"),
    "the label is absent": ("remove-label", "status"),
    "the label remove fails": ("remove-label", "fail"),
    "the comment update fails": ("update-comment", "fail"),
}


def line_of(cell: str) -> str:
    m = re.fullmatch(r"in\((I|-), (automerge|-)\)", cell)
    if not m:
        return cell
    return f"report unarmed-major-stamp {REPO}#3147 review={I if m[1] == 'I' else '-'} label={m[2]}"


def build(first_comment: str, reviews_read: str, fault: str) -> World:
    w = World("pr-board")
    assert w.get(COMMENTS, (0, "id")) == FIRST
    if first_comment == "summary":
        w.set(COMMENTS, (0, "body"), SUMMARY)
    else:
        assert first_comment == "as recorded" and not w.get(COMMENTS, (0, "body")).startswith(MARKER)
    if reviews_read != "empty":
        state = {"R": "APPROVED", "R, dismissed": "DISMISSED"}[reviews_read]
        w.add(REVIEWS, (), copy_of=3, source=OTHER_REVIEWS, changes={("state",): state})
        assert w.get(REVIEWS, (0, "node_id")) == I and w.get(REVIEWS, (0, "id")) == 5984403329
    if fault != "none":
        target, kind = FAULTS[fault]
        if kind == "status":
            w.fault(target, "status", status=422 if target == "dismiss-review" else 404)
        else:
            w.fault(target, kind)
    return w


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _check_write(w: World, name: str, call: dict) -> None:
    """One write of the run against the legend's sentence for its name."""
    argv = call["argv"]
    op, _, what = name.partition("[")
    what = what.removesuffix("]")
    assert call["op"] == op and argv[0] == "api", argv
    method = argv[argv.index("-X") + 1]
    if op == "dismiss-review":
        assert method == "PUT" and f"repos/{REPO}/pulls/3147/reviews/5984403329/dismissals" in argv
        assert _field(argv, "message") == MESSAGE and _field(argv, "event") == "DISMISS"
    elif op == "remove-label":
        assert method == "DELETE" and f"repos/{REPO}/issues/3147/labels/automerge" in argv
    elif op == "update-comment":
        assert method == "PATCH" and f"repos/{REPO}/issues/comments/{FIRST}" in argv
        old = w.get(COMMENTS, (0, "body"))
        body = _field(argv, "body")
        assert body.startswith(old + "\n"), body
        m = EVENT.fullmatch(body.removeprefix(old + "\n"))
        assert m and m["what"] == WHAT[what], body
    else:
        assert op == "create-comment" and f"repos/{REPO}/issues/3147/comments" in argv
        body = _field(argv, "body")
        assert body.startswith(MARKER + "\n")
        m = EVENT.fullmatch(body.removeprefix(MARKER + "\n"))
        assert m and m["what"] == WHAT[what], body


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation_of_a_stamp_repair(tmp_path, world, standard_input, first_comment, reviews_read, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    w = build(first_comment, reviews_read, fault)
    r = run(w, tmp_path, line_of(ticks(standard_input)[0]) + "\n")
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else ticks(expected_writes)
    assert [c["op"] for c in writes] == [n.partition("[")[0] for n in named], r.argvs
    for name, call in zip(named, writes, strict=True):
        _check_write(w, name, call)
    words = {"repaired": "report unarmed-major-stamp-repaired", "failed": "report unarmed-major-stamp-failed"}
    assert r.stdout == ("" if expected_line == "none" else f"{words[expected_line]} {REPO}#3147\n")
    errors = r.stderr.splitlines()
    if expected_standard_error == "empty":
        assert errors == []
    elif expected_standard_error == "a warning":
        assert len(errors) == 1 and errors[0].startswith(f"escalate[{REPO}]: "), r.stderr
    else:
        assert expected_standard_error == "unreadable"
        assert len(errors) == 1 and errors[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr


def test_the_table_has_its_fifteen_rows():
    assert len(ROWS) == 15 and NAMES[0] == "world"


def test_the_page_holds_the_event_line_the_component_writes():
    line = escalate.repair_event("<ts>", "<what>")
    assert f"``{line}``" in PAGE.read_text("utf-8")
    assert EVENT.fullmatch(escalate.repair_event("2026-11-10T10:00:00Z", WHAT["both"]))


def test_a_line_that_names_nothing_but_the_comments_read_writes_nothing(tmp_path):
    r = run(build("summary", "empty", "none"), tmp_path, line_of("in(-, -)") + "\n")
    assert [c["kind"] for c in r.calls] == ["read"] and r.stdout == ""


def test_a_stamp_line_with_the_label_alone_makes_no_reviews_read(tmp_path):
    r = run(build("summary", "empty", "none"), tmp_path, line_of("in(-, automerge)") + "\n")
    assert not [a for a in r.argvs if any("/reviews" in x for x in a)]


def test_a_line_of_another_stage_is_none_of_the_stamp_repair(tmp_path):
    r = run(build("summary", "empty", "none"), tmp_path, f"report unarmed-major-stamp-repaired {REPO}#3147\n")
    assert r.calls == [] and ARGV
