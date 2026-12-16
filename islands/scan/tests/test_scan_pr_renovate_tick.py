"""The Renovate rebase tick (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the Renovate rebase tick do for a pull request in conflict?`: the description cell
is the case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's
recorded answers with the row's cells and the table's legend applied as value overrides; the case asserts the writes in
the run's call log, in order, each with its body, against the legend.
"""

from __future__ import annotations

import re
import sys

import pytest

from scan_island.scan.prs import renovate_tick

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import REPO
from .world import World

PAGE = SPECS / "scan-decision.md"
QUESTION = "What does the Renovate rebase tick do for a pull request in conflict?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.renovate_tick", REPO]
LIST = "pr-list.json"
VIEW = "pr-view-3147.commits.json"
PULL_COMMITS = "api.pulls.3147.commits@per_page=100.json"
PULL = "api.pulls.3147.json"
COMMENTS = "api.issues.3147.comments@per_page=100.json"
MARKER = "<!-- agent-summary -->"
MERGE = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
RENOVATE = "homelab-renovate-1234[bot]"
BOX = "If you want to rebase/retry this PR, check this box"
FIRST = 6720285470
TS = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
EVENT = re.compile(r"- `(?P<ts>" + TS + r")` · " + re.escape(renovate_tick.TEXT) + r" <!-- agent-event kind=repair ts=(?P=ts) -->")
FAULTS = {
    "the pull update fails": "update-pull",
    "the comment create fails": "create-comment",
    "the pull-commits read fails": PULL_COMMITS,
    "the pull read fails": PULL,
    "the comments read fails": COMMENTS,
    "the open list read fails": LIST,
}
LABEL_SOURCE = next(i for i, _ in enumerate(World("pr-board").get(LIST, ())) if World("pr-board").get(LIST, (i, "labels")))


def _index(w: World, file: str, key: str, value: object, *path: str) -> int:
    return next(i for i, c in enumerate(w.get(file, path)) if c[key] == value)


def build(author, labels, commits, body, first_comment, fault) -> World:
    w = World("pr-board")
    i = _index(w, LIST, "number", 3147)
    if author == "Renovate":
        w.set(LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    else:
        assert author == "as recorded"
    if labels != "none":
        label = w.get(LIST, (LABEL_SOURCE, "labels", 0))
        w.set(LIST, (i, "labels"), [{**label, "name": name} for name in ticks(labels)])
    if commits != "as recorded":
        kept = MERGE if "another login" in commits else None
        for c, commit in enumerate(w.get(VIEW, ("commits",))):
            if commit["oid"] == kept:
                continue
            for a in range(len(commit["authors"])):
                w.set(VIEW, ("commits", c, "authors", a, "login"), RENOVATE)
        if "a merge by another login" in commits:
            w.add(PULL_COMMITS, (_index(w, PULL_COMMITS, "sha", MERGE), "parents"), copy_of=0)
        if "Merge branch" in commits:
            w.set(VIEW, ("commits", _index(w, VIEW, "oid", MERGE, "commits"), "messageHeadline"), "Merge branch 'master' into spike/agent-loop-subcut")
    recorded = w.get(PULL, ("body",))
    assert MARKER not in recorded and "rebase-check" not in recorded
    if body != "as recorded":
        mark = {"unticked": "[ ]", "ticked": "[x]"}[body]
        w.set(PULL, ("body",), f"{recorded}\n - {mark} <!-- rebase-check -->{BOX}")
    assert w.get(COMMENTS, (0, "id")) == FIRST
    if first_comment != "as recorded":
        assert first_comment == "a summary comment"
        w.set(COMMENTS, (0, "body"), MARKER)
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _check_write(w: World, name: str, call: dict) -> None:
    """One write of the run against the legend's sentence for its name."""
    argv = call["argv"]
    op, _, ref = name.partition(" ")
    assert call["op"] == op and argv[0] == "api", argv
    if op == "update-pull":
        assert argv[argv.index("-X") + 1] == "PATCH" and f"repos/{REPO}/pulls/3147" in argv
        recorded = w.get(PULL, ("body",))
        assert "<!-- rebase-check -->" in recorded and "- [ ] <!-- rebase-check -->" in recorded
        assert _field(argv, "body") == recorded.replace("- [ ] <!-- rebase-check -->", "- [x] <!-- rebase-check -->", 1)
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
def test_renovate_tick(world, author, labels, commits, body, first_comment, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    w = build(author, labels, commits, body, first_comment, fault)
    r = w.run(ARGV)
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
        assert len(errors) == 1 and errors[0].startswith(f"renovate-rebase-tick[{REPO}]: "), r.stderr
    elif expected_standard_error == "unreadable":
        assert len(errors) == 1 and errors[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr
    else:
        assert expected_standard_error == "unreadable list"
        assert len(errors) == 1 and errors[0].startswith("UNREADABLE: "), r.stderr


def test_the_page_holds_the_event_line_the_component_writes():
    assert f"``{renovate_tick.event('<ts>')}``" in PAGE.read_text("utf-8")
    assert EVENT.fullmatch(renovate_tick.event("2026-11-10T10:00:00Z"))


def test_a_call_without_a_repository_is_a_usage_error():
    r = World("pr-board").run(ARGV[:-1])
    assert r.rc == 2 and r.calls == []
