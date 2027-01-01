"""SCAN-CLAUSE-GOAL (specs/scan-decision.md): the goal-child leg of the merged-closeout entry, `#### Does a goal child merged into its Goal's branch get a merged-closeout unit?`.

One case per row: the description cell is the case id verbatim, every other header cell a parameter (tests/page.py) decoded HERE into value overrides on
the recorded world `closeout`. The entry runs as a process: `python -m scan_island.scan.clauses.merged_closeout teststuffstash/homelab --facts <file>`.
The child is #4892 (recorded open, `Base: goal/4885-scan-wake`, in the `agent/review` list); a row whose label is another stands the child in that
label's list and nowhere else (the review list's element becomes an issue of `master`, #999001).
"""

from __future__ import annotations

import allure
import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_closeout import FACTS, REPO, WORLD, ago, neutral, run_entry
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "Does a goal child merged into its Goal's branch get a merged-closeout unit?"
NAMES, ROWS = params(TABLES, QUESTION)
REVIEW = "issue-list.open.agent.review.json"
LISTS = {"agent/in-progress": "issue-list.open.agent.in-progress.json", "agent/blocked": "issue-list.open.agent.blocked.json"}
MERGED = "pr-list.merged.goal.4885-scan-wake.json"
OPEN_PRS = "pr-list.json"
COMMENTS = "api.issues.4932.comments@per_page=100.json"
EVENTS = "api.issues.4892.events@per_page=100.json"
CHILD, PR = 4892, 4932
MERGED_AT = "2026-12-22T22:16:41Z"
UNRELATED = "A pull request that says nothing of the child."


def decode_labels(cell: str) -> list[str]:
    return ticks(cell)


def stand_child_in(w: World, labels: list[str]) -> None:
    """The child stands in the open list of its first label and in no other; a further label is carried by its entry."""
    first = labels[0]
    if first != "agent/review":
        w.add(LISTS[first], (), copy_of=0, source=REVIEW, changes={("labels", 1, "name"): first})
        w.set(REVIEW, (0, "number"), 999001)
        w.set(REVIEW, (0, "body"), "An issue of the default branch: no `Base:` line.")
        w.set(REVIEW, (0, "updatedAt"), ago(1))
    file = REVIEW if first == "agent/review" else LISTS[first]
    at = len(w.get(file, ())) - 1 if first != "agent/review" else 0
    for extra in labels[1:]:
        w.add(file, (at, "labels"), copy_of=0, changes={("name",): extra})


def decode_merged(w: World, cell: str) -> None:
    head, body = "fix/issue-4892-scan-wake-fastpath", None
    if cell.startswith("the list holds 100"):
        w.set(MERGED, (0, "headRefName"), "fix/unrelated")
        w.set(MERGED, (0, "body"), UNRELATED)
        for k in range(98):
            w.add(MERGED, (), copy_of=0, changes={("number",): 9000 + k})
        return
    if cell != "as recorded":
        ts = ticks(cell)
        if cell.startswith("head as recorded"):
            body = ts[0]
        else:
            head, body = ts
    if body is not None:
        w.set(MERGED, (0, "body"), body)
    w.set(MERGED, (0, "headRefName"), head)


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(", ".join(NAMES), ROWS)
def test_the_goal_child_leg_of_the_merged_closeout_entry(
    tmp_path, world, label, live_workers, open_pr4932, merged_pr4932, claimed, marker, fault, expected_line, expected_exit
):
    assert world == WORLD and REPO == "teststuffstash/homelab"
    w = World(WORLD)
    neutral(w, keep=CHILD)
    assert w.get(MERGED, (0, "number")) == PR and w.get(MERGED, (1, "number")) == 4927 and w.get(REVIEW, (0, "number")) == CHILD
    stand_child_in(w, decode_labels(label))
    for i, p in enumerate(w.get(OPEN_PRS, ())):
        if p["number"] == PR and open_pr4932 != "links":
            w.set(OPEN_PRS, (i, "body"), UNRELATED if open_pr4932 == "silent" else ticks(open_pr4932)[0])
    decode_merged(w, merged_pr4932)
    if claimed.startswith("after"):
        last = max(i for i, e in enumerate(w.get(EVENTS, ())) if e["event"] == "labeled" and e["label"]["name"] == "agent/in-progress")
        w.set(EVENTS, (last, "created_at"), "2026-12-22T22:30:00Z")
    if claimed.endswith("page 2"):  # 100 events in front of the recorded ones: every label event is on the second page
        for _ in range(100):
            w.add(EVENTS, (), copy_of=1, changes={("created_at",): "2026-12-22T17:33:00Z"}, front=True)
    if marker.startswith("`blocked-on:"):
        text = ticks(marker)[0]
        w.add(COMMENTS, (), copy_of=2, changes={("body",): text, ("created_at",): "2026-12-22T22:20:00Z"})
    if fault.startswith("the events"):
        w.fault(EVENTS, "fail")
    elif fault.startswith("the comments"):
        w.fault(COMMENTS, "fail")
    elif fault.startswith("the merged list"):
        w.fault(MERGED, "fail")
    facts = {**FACTS, "live_workers": [] if live_workers == "empty" else [int(live_workers)]}
    with allure.step(f"Given #{CHILD} on `agent/review`-family label {label}, merged #{PR} {merged_pr4932!r}, claimed {claimed}, marker {marker!r}, fault {fault!r}"):
        pass
    with allure.step("When the merged-closeout entry runs with the facts file"):
        r = run_entry(w, tmp_path, facts)
    with allure.step(f"Then the line is {expected_line} and the exit {expected_exit}"):
        assert r.rc == int(expected_exit), r.stdout + r.stderr
        assert [c for c in r.calls if c["kind"] == "write"] == []
        if expected_line == "`unreadable`":
            assert r.stdout == ""
            assert r.stderr.startswith(f"UNREADABLE: {REPO} ") and r.stderr.count("\n") == 1, r.stderr
        else:
            assert r.stderr == ""
            assert r.stdout == ("" if expected_line == "none" else ticks(expected_line)[0] + "\n")
