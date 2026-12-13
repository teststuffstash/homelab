"""SCAN-CLAUSE-PHANTOM (specs/scan-decision.md): the `c4c5-redispatch` entry's line for an abandoned in-progress issue, over the
recorded world `issue-board`.

One case per row of `#### What does the clause's entry print for an in-progress issue?`, id = the description cell verbatim;
every other header cell is a parameter read through tests/page.py and decoded here. #3887 is the one issue the row states
(its list entry and issue read are overridden by value); #3884 and #3886 carry `agent/blocked` in place of `agent/in-progress`.
The entry runs as a process.
"""

from __future__ import annotations

import json
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
N = 3887
OTHERS = (3884, 3886)
ISSUE_READ = f"api.issues.{N}.json"
COMPONENT = [sys.executable, "-m", "scan_island.scan.clauses.c4c5_redispatch", REPO]
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
ENTRY = INDEX[N]
SCRUB = ("SCAN_ISSUE_BODY",)


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def board(labels: list[str]) -> World:
    w = World(WORLD)
    for n in OTHERS:
        entry = RECORDED[INDEX[n]]
        names = ["agent/blocked" if x["name"] == "agent/in-progress" else x["name"] for x in entry["labels"]]
        w.set("issue-list.json", (INDEX[n], "labels"), labelled(entry, names))
    w.set("issue-list.json", (ENTRY, "labels"), labelled(RECORDED[ENTRY], labels))
    return w


def body_of(block: list[str]) -> str:
    return "".join(f"{line}\n" for line in ["---", *block, "---"])


def run_entry(w: World, tmp_path, facts: dict):
    f = tmp_path / "facts.json"
    f.write_text(json.dumps(facts))
    return w.run([*COMPONENT, "--facts", str(f)], scrub=SCRUB)


def facts_of(live_workers: str, session_pods: str) -> dict:
    out = {}
    for key, cell in (("live_workers", live_workers), ("session_pods", session_pods)):
        if cell != "absent":
            out[key] = [] if cell == "empty" else [int(cell)]
    return out


def abandoned(block=("Class: build",)) -> World:
    w = board(["agent/in-progress"])
    w.set(ISSUE_READ, ("body",), body_of(list(block)))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    return w


ARGS, ROWS = params(TABLES, "What does the clause's entry print for an in-progress issue?")


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(ARGS, ROWS)
def test_what_does_the_clauses_entry_print_for_an_in_progress_issue(
    world, labels, block, parent_issue_url, live_workers, session_pods, open_pr_linking_pr3887, fault, expected_line, expected_exit, tmp_path
):
    assert world == WORLD
    w = board(ticks(labels))
    w.set(ISSUE_READ, ("body",), body_of(ticks(block)))
    [parent] = ticks(parent_issue_url)
    w.set(ISSUE_READ, ("parent_issue_url",), None if parent == "null" else parent)
    if open_pr_linking_pr3887 in ("one", "trailer"):
        body = f"Implements #{N}\n" if open_pr_linking_pr3887 == "one" else f"Issue: #{N}\n"
        w.add("pr-list.json", (), copy_of=0, changes={("number",): 900002, ("body",): body})
    else:
        assert open_pr_linking_pr3887 == "none"
    if fault == "the issue read fails":
        w.fault(ISSUE_READ, "fail")
    elif fault == "the open pull request list read fails":
        w.fault("pr-list.json", "fail")
    else:
        assert fault == "none"
    run = run_entry(w, tmp_path, facts_of(live_workers, session_pods))
    assert run.rc == int(expected_exit), run.stderr
    lines = run.stdout.splitlines()
    if expected_line == "unreadable":
        assert lines == []
        assert len([x for x in run.stderr.splitlines() if x.startswith("UNREADABLE: ")]) == 1, run.stderr
    elif expected_line == "none":
        assert lines == [] and "UNREADABLE" not in run.stderr
    else:
        assert lines == ticks(expected_line) and "UNREADABLE" not in run.stderr


UNIT = f"unit c4c5-redispatch|homelab|issue-{N}|build -"


def test_a_parent_url_the_issue_read_lacks_is_unreadable(tmp_path):
    w = abandoned().fault(ISSUE_READ, "absent", field=("parent_issue_url",))
    run = run_entry(w, tmp_path, facts_of("empty", "empty"))
    assert run.stdout == "" and run.rc == 4
    [line] = run.stderr.splitlines()
    assert line.startswith(f"UNREADABLE: {REPO}#{N} ")


def test_a_queued_issue_is_not_decided(tmp_path):
    w = board(["agent/queued"])
    w.set(ISSUE_READ, ("body",), body_of(["Class: build"]))
    run = run_entry(w, tmp_path, facts_of("empty", "empty"))
    assert run.stdout == "" and run.rc == 0


def test_direction_change_is_not_read(tmp_path):
    w = board(["agent/in-progress", "direction-change"])
    w.set(ISSUE_READ, ("body",), body_of(["Class: build"]))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    run = run_entry(w, tmp_path, facts_of("empty", "empty"))
    assert run.stdout == UNIT + "\n" and run.rc == 0


def test_the_entry_makes_three_calls(tmp_path):
    run = run_entry(abandoned(), tmp_path, facts_of("empty", "empty"))
    assert run.rc == 0
    assert len(run.argvs) == 3
    for argv in run.argvs:
        joined = " ".join(argv)
        assert joined.startswith(("issue list", "pr list", f"api repos/{REPO}/issues/{N}")), joined


NO_CLASS_UNIT = f"unit c4c5-redispatch|homelab|issue-{N}|fix -"


def no_class_with_pr(body: str) -> World:
    w = board(["agent/in-progress"])
    w.set(ISSUE_READ, ("body",), body_of(["Touches: a.md"]))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    w.add("pr-list.json", (), copy_of=0, changes={("number",): 900002, ("body",): body})
    return w


@pytest.mark.parametrize(
    "body",
    [
        "Prose about the seam, with no verb keyword anywhere.\n\nIssue: #3887\n",
        "x\n  ISSUE:#3887",
        "Close #3887",
        "resolve #3887",
    ],
)
def test_a_body_that_strongly_links_the_issue_prints_nothing(body, tmp_path):
    run = run_entry(no_class_with_pr(body), tmp_path, facts_of("empty", "empty"))
    assert run.stdout == "" and run.rc == 0, run.stderr


@pytest.mark.parametrize(
    "body",
    [
        "see Issue: #3887",
        "Issue: #38871",
        "fixe #3887",
        "prefix #3887",
        "Fixes #38871",
        "Coverage map: #3887 is the scan clause.",
    ],
)
def test_a_body_that_does_not_strongly_link_the_issue_prints_the_unit(body, tmp_path):
    run = run_entry(no_class_with_pr(body), tmp_path, facts_of("empty", "empty"))
    assert run.stdout == NO_CLASS_UNIT + "\n" and run.rc == 0, run.stderr
