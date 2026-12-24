"""The stamp repair of the `unarmed-major` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a stamp or a leaked label replace the unarmed-major entry's line?`: the description cell is the case id verbatim,
every other header cell a parameter (tests/page.py). Each row is pull request #3147 as the table's legend records it, with the labels and the
`reviews` of the row's cells applied as value overrides.
"""

from __future__ import annotations

import re

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, _heads
from .test_scan_pr_unarmed_major import _index, build, run
from .world import World

QUESTION = "Does a stamp or a leaked label replace the unarmed-major entry's line?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
STAMP_ID = "PRR_kwDODboMws8AAAABZLK_gQ"
STAMP_BODY = "Auto-approved: Renovate automerge dep bump lane — a Renovate/deploy App version bump; CI is the gate (in-cluster automerge stamp, docs/agents/merge-path.md MP-T15)."
VIEW = "pr-view-3147.commits.json"
UNIT = "unit unarmed-major|homelab|pr-3147 master"
AUTHOR = "`app/homelab-renovate-1234`"


def stamp_element(w: World, cell: str) -> dict:
    """`S`, with the changes the cell's words after `S,` make to that one element."""
    element = w.get(LIST, (_index(3557), "reviews", 3))
    assert element["id"] == STAMP_ID and element["author"]["login"] == "homelab-reviewer"
    element |= {"state": "APPROVED", "submittedAt": "2026-11-09T00:00:00Z", "body": STAMP_BODY}
    rest = cell.removeprefix("S").removeprefix(", ")
    if rest == "before the head":
        element["submittedAt"] = "2026-11-08T12:00:00Z"
    elif rest.startswith("by "):
        element["author"] = {**element["author"], "login": rest.removeprefix("by ")}
    elif rest == "CHANGES_REQUESTED":
        element["state"] = rest
    elif rest:
        element["body"] = ticks(rest)[0]
    return element


def make(labels: str, reviews: str, comments: str, fault: str) -> World:
    w = build("#3147", AUTHOR, labels, "as recorded", comments, "none")
    if reviews != "none":
        assert reviews == "S" or reviews.startswith("S, "), reviews
        w.set(LIST, (_index(3147), "reviews"), [stamp_element(w, reviews)])
    if fault != "none":
        assert fault == "the PR view of `commits` fails", fault
        w.fault(VIEW, "fail")
    return w


def line_of(cell: str) -> str:
    cell = cell.strip("`") if cell == "`U`" else cell
    if cell == "U":
        return UNIT
    m = re.fullmatch(r"`stamp\((I|-), (automerge|-)\)`", cell)
    assert m, cell
    return f"report unarmed-major-stamp {REPO}#3147 review={STAMP_ID if m[1] == 'I' else '-'} label={m[2]}"


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_a_stamp_or_a_leaked_label_replaces_the_line(world, labels, reviews, comments, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run(make(labels, reviews, comments, fault))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        errors = r.stderr.splitlines()
        assert len(errors) == 1 and errors[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == line_of(expected_line.strip()) + "\n" and "UNREADABLE" not in r.stderr
    assert not [c for c in r.calls if c["kind"] == "write"]


def test_the_table_has_its_sixteen_rows():
    assert len(ROWS) == 16 and NAMES[0] == "world"


def test_a_leaked_label_alone_makes_the_list_read_and_nothing_else():
    r = run(make("`major`, `automerge`", "none", "as recorded", "none"))
    assert len(_heads(r)) == 1 and r.stdout.endswith("label=automerge\n")


def test_a_stamp_at_head_makes_the_view_of_commits_then_the_pull_commits_read_before_the_comments_read():
    r = run(make("`major`", "S", "as recorded", "none"))
    calls = _heads(r)
    assert calls[1].startswith(f"pr view 3147 --repo {REPO} --json commits")
    assert calls[2] == f"api repos/{REPO}/pulls/3147/commits?per_page=100"
    assert len(calls) == 3 and r.stdout.endswith("label=-\n")


def test_a_stamp_at_head_without_an_id_is_unreadable_for_that_pull_request_alone():
    w = make("`major`", "S", "as recorded", "none")
    w.set(LIST, (_index(3147), "reviews", 0, "id"), "")
    r = run(w)
    assert r.stdout == "" and r.rc == 4
    assert r.stderr.startswith(f"UNREADABLE: {REPO}#3147 ")


def test_a_review_without_a_body_is_no_stamp_and_makes_no_read():
    w = make("`major`", "S", "as recorded", "none")
    w.set(LIST, (_index(3147), "reviews", 0, "body"), "")
    r = run(w)
    assert r.stdout == UNIT + "\n"
