"""SCAN-CLAUSE-PHANTOM (specs/scan-decision.md): the `c4c5-redispatch` entry's line for an abandoned in-progress issue, over the
recorded world `issue-board`.

One case per row of `#### What does the clause's entry print for an in-progress issue?`, id = the description cell verbatim;
every other header cell is a parameter read through tests/page.py and decoded here. #3887 is the one issue the row states
(its list entry and issue read are overridden by value); #3884 and #3886 carry `agent/blocked` in place of `agent/in-progress`.
The entry runs as a process.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time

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


def facts_of(live_workers: str, session_pods: str, pr_session_pods: list[int] | None = None) -> dict:
    out: dict = {"pr_session_pods": pr_session_pods or []}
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
    if parent_issue_url == "absent":
        w.fault(ISSUE_READ, "absent", field=("parent_issue_url",))
    else:
        [parent] = ticks(parent_issue_url)
        w.set(ISSUE_READ, ("parent_issue_url",), None if parent == "null" else parent)
    if open_pr_linking_pr3887 in ("one", "trailer"):
        body = f"Implements #{N}\n" if open_pr_linking_pr3887 == "one" else f"Issue: #{N}\n"
        w.add("pr-list.json", (), copy_of=0, changes={("number",): 4001, ("body",): body})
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


def test_the_entry_makes_four_calls(tmp_path):
    run = run_entry(abandoned(), tmp_path, facts_of("empty", "empty"))
    assert run.rc == 0
    assert len(run.argvs) == 4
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
def test_a_body_that_strongly_links_the_issue_prints_the_move_to_review_and_no_unit(body, tmp_path):
    run = run_entry(no_class_with_pr(body), tmp_path, facts_of("empty", "empty"))
    assert run.stdout == f"report c4c5-in-review {REPO}#{N} pr=900002\n" and run.rc == 0, run.stderr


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


# --- SCAN-CLAUSE-PHANTOM: an abandoned goal child, `#### What does the entry decide for an abandoned goal child?` ---

GOAL_QUESTION = "What does the entry decide for an abandoned goal child?"
GOAL_ARGS, GOAL_ROWS = params(TABLES, GOAL_QUESTION)
BASE = "goal/4944-scan-pass"
COMMENTS = f"api.issues.{N}.comments@per_page=100.json"
EVENTS = f"api.issues.{N}.events@per_page=100.json"
MERGED = "pr-list.merged.goal.4944-scan-pass.json"
REFS = f"api.git.matching-refs.heads.fix.issue-{N}-.json"
REFS_SOURCE = "api.git.matching-refs.heads.fix.issue-4473-.json"
COMPARE_SOURCE = "api.compare.goal.4944-scan-pass...fix.issue-4473-store-outage-cache.json"
SIBLING = 4955
UNRELATED = "A pull request that says nothing of the child."
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def goal_child(updated_s: int) -> World:
    w = abandoned(("Class: build", f"Base: {BASE}"))
    w.set("issue-list.json", (ENTRY, "updatedAt"), time.strftime(STAMP, time.gmtime(time.time() - updated_s)))
    return w


def add_terminal(w: World, cell: str) -> None:
    """`S(<b>)`, `S` and `R`, each a comment by an App after the recorded ones, in the order the cell gives them; `by a user` after one makes its author a user."""
    users = {i for i, piece in enumerate(re.split(r", then ", cell)) if piece.endswith(" by a user")}
    for k, t in enumerate(ticks(cell)):
        text = "AGENT_REPORT: x" if t == "R" else "AGENT_STRIKE: x"
        if t.startswith("S(") or t == "S":
            if t.startswith("S("):
                text += f"\n\n**Resumable branch pushed:** `{t[2:-1]}` — the next round can resume"
        w.add(COMMENTS, (), copy_of=0, changes={("body",): text, ("created_at",): f"2026-12-01T00:00:0{k}Z", ("user", "type"): "User" if k in users else "Bot", ("user", "login"): "someone" if k in users else "homelab-agents-1234[bot]"})


def decode_merged(w: World, cell: str) -> None:
    at = next(i for i, p in enumerate(w.get(MERGED, ())) if p["number"] == SIBLING)
    full = cell.startswith("silent; the list holds 100")
    if cell.startswith("silent"):
        if full:
            for k in range(100 - len(w.get(MERGED, ()))):
                w.add(MERGED, (), copy_of=at, changes={("number",): 9000 + k, ("headRefName",): "fix/unrelated", ("body",): UNRELATED})
        return
    quoted = ticks(cell)
    head, body = (quoted[0], quoted[1]) if cell.startswith("head ") else (None, quoted[0])
    w.set(MERGED, (at, "body"), body)
    if head:
        w.set(MERGED, (at, "headRefName"), head)
    if "merged before the newest claim" in cell:
        w.set(MERGED, (at, "mergedAt"), "2026-11-30T01:00:00Z")


def decode_branches(w: World, cell: str) -> dict[str, str]:
    """The origin branches `fix/issue-3887-*` and, for each, a compare file of its own; the files by branch."""
    files: dict[str, str] = {}
    for name, ahead in re.findall(r"`([^`]+)` ([0-9]+)", cell):
        w.add(REFS, (), copy_of=0, source=REFS_SOURCE, changes={("ref",): f"refs/heads/{name}"})
        files[name] = f"api.compare.{BASE.replace('/', '.')}...{name.replace('/', '.')}.json"
        w.copy_read(COMPARE_SOURCE, ["api", f"repos/{REPO}/compare/{BASE}...{name}"], files[name], {("ahead_by",): int(ahead)})
    return files


def goal_line(cell: str) -> list[str]:
    if cell == "none":
        return []
    [text] = ticks(cell)
    kind, _, rest = text.partition(" ")
    head = f"report c4c5-undecidable {REPO}#{N}"
    unit = f"unit c4c5-redispatch|homelab|issue-{N}|build {BASE}"
    assert kind in ("U", "H"), text
    return [(unit if kind == "U" else head) + (f" {rest}" if rest else "")]


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(GOAL_ARGS, GOAL_ROWS)
def test_what_does_the_entry_decide_for_an_abandoned_goal_child(
    world, updated, terminal_comments, merged_pr4955, branches, fault, expected_line, expected_exit, tmp_path
):
    assert world == WORLD
    w = goal_child(int(updated.removesuffix(" s")))
    if terminal_comments != "none":
        add_terminal(w, terminal_comments)
    decode_merged(w, merged_pr4955)
    files = {} if branches == "none" else decode_branches(w, branches)
    if fault != "none":
        target = {
            "the events read of #3887 fails": EVENTS,
            "the merged list fails": MERGED,
            "the comments read fails": COMMENTS,
            "the branches read fails": REFS,
            "the compare read fails": files.get("fix/issue-3887-a"),
        }[fault]
        w.fault(target, "fail")
    run = run_entry(w, tmp_path, facts_of("empty", "empty"))
    assert run.rc == int(expected_exit), run.stderr
    assert run.stdout.splitlines() == goal_line(expected_line)
    assert "UNREADABLE" not in run.stderr
    assert [c for c in run.calls if c["kind"] == "write"] == []


# --- SCAN-CLAUSE-PHANTOM: `#### Does an ended ride or an open pull request move the label?` ---

MOVE_ARGS, MOVE_ROWS = params(TABLES, "Does an ended ride or an open pull request move the label?")
DISPATCH = "2026-11-30T02:08:21Z"  # the newest `kind=dispatch` event of the recorded `agent-summary` comment of #3887
PR_NUMBER = 4001
CLASS_BUILD = "Class: build"


def dated(seconds: int) -> str:
    return time.strftime(STAMP, time.gmtime(time.time() - seconds))


def comment_at(w: World, cid: int, body: str, created: str, user_type: str) -> None:
    w.add(COMMENTS, (), copy_of=0, changes={("id",): cid, ("body",): body, ("created_at",): created, ("user", "type"): user_type, ("user", "login"): "homelab-agents-1234[bot]" if user_type == "Bot" else "someone"})


def add_verdict(w: World, cell: str) -> None:
    """`V` and its variants (the legend of the table): the verdict comment with the id 9001."""
    at = dt.datetime.strptime(DISPATCH, STAMP) + dt.timedelta(minutes=-1 if "before the dispatch" in cell else 1)
    body = "> AGENT_INFEASIBLE: agents/x.sh" if "quoted" in cell else "AGENT_INFEASIBLE: agents/x.sh"
    comment_at(w, 9001, body, at.strftime(STAMP), "User" if "by a user" in cell else "Bot")


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(MOVE_ARGS, MOVE_ROWS)
def test_does_an_ended_ride_or_an_open_pull_request_move_the_label(
    world, labels, base, verdict, latch, updated, live_workers, open_pr, pr_session_pods, fault, expected_line, expected_warnings, tmp_path
):
    assert world == WORLD
    w = board(ticks(labels))
    block = [CLASS_BUILD] if base == "none" else [CLASS_BUILD, f"Base: {ticks(base)[0]}"]
    w.set(ISSUE_READ, ("body",), body_of(block))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    w.set("issue-list.json", (ENTRY, "updatedAt"), dated(int(updated.removesuffix(" s"))))
    if verdict != "none":
        add_verdict(w, verdict)
    if latch != "none":
        comment_at(w, int(latch), "AGENT_ERROR: x", "2026-11-30T03:00:00Z", "Bot")
    if open_pr == "one":
        w.add("pr-list.json", (), copy_of=0, changes={("number",): PR_NUMBER, ("body",): f"Implements #{N}\n"})
    else:
        assert open_pr == "none"
    if fault != "none":
        assert fault == "the comments read of #3887 fails"
        w.fault(COMMENTS, "fail")
    facts = facts_of("empty" if live_workers == "empty" else live_workers, "empty", [] if pr_session_pods == "empty" else [int(pr_session_pods)])
    run = run_entry(w, tmp_path, facts)
    assert run.rc == 0, run.stderr
    named = {
        "none": [],
        "U": [f"unit c4c5-redispatch|homelab|issue-{N}|build -"],
        "in-review": [f"report c4c5-in-review {REPO}#{N} pr={PR_NUMBER}"],
    }
    cell = expected_line.strip("`")
    if cell.startswith("parked("):
        want = [f"report c4c5-infeasible {REPO}#{N} comment=9001 error={cell[7:-1]}"]
    else:
        want = named[cell]
    assert run.stdout.splitlines() == want
    assert len([x for x in run.stderr.splitlines() if x.startswith("warning:")]) == int(expected_warnings)
    assert [c for c in run.calls if c["kind"] == "write"] == []
