"""The review reflex's writes (specs/review-reflex.md SCAN-REFLEX-BREAKER and SCAN-REFLEX-REARM, goal #3878 child 3), over `pr-board`.

Every row of `#### Does a picked PR trip a breaker?` and `#### Is an un-armed worker PR armed?` is one `rule()` case: the
description cell is the case id verbatim, every other header cell a parameter (tests/page.py) decoded here into value
overrides on the recorded world. The breaker rows run the `breaker` entry on `#101`; the arming rows run the tick. The
component runs as a process against the island's fake `gh`; the case asserts the writes in its call log, in order, and
the printed lines, against the legends. `#101` is the recorded item the board hands out first (tests/test_review_reflex.py).
A breaker row's verdicts are one minute apart; its `body edits` cell becomes the entries of `#101`'s body-edits read: the
creation entry, earlier than every verdict, and one entry half a minute after the verdict each listed edit follows.
"""

from __future__ import annotations

import datetime as dt
import re

import allure
import pytest

from .page import params, tables
from .rules import SPECS, rule
from .test_review_reflex import (
    COMPONENT,
    EDIT,
    EDIT_NODES,
    INDEX,
    LIST,
    REPO,
    REVIEW,
    SNAP,
    WORLD,
    Board,
    T,
    _iso,
    _recorded,
    edits_read,
    probe,
    run_component,
)
from .world import Run

BREAKER_Q = "Does a picked PR trip a breaker?"
REARM_Q = "Is an un-armed worker PR armed?"
TABLES = tables(SPECS / "review-reflex.md")
BREAKER_NAMES, BREAKER_PARAMS = params(TABLES, BREAKER_Q)
REARM_NAMES, REARM_PARAMS = params(TABLES, REARM_Q)
WORKER = "app/homelab-agents-1234"
MARKER = "<!-- agent-summary -->"
MINUTE = dt.timedelta(minutes=1)
HALF = dt.timedelta(seconds=30)
LABEL_ELEMENT = next(label for e in SNAP for label in e["labels"])  # a recorded label element, name overridden


def _ops(run: Run) -> list[str]:
    return [c["op"] for c in run.calls if c["kind"] == "write"]


def _writes(run: Run) -> list[list[str]]:
    return [c["argv"] for c in run.calls if c["kind"] == "write"]


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def _rest_only(run: Run) -> None:
    for argv in _writes(run):
        assert argv[0] in ("api", "pr"), argv
        assert argv[:2] != ["pr", "edit"], "a label write went through `gh pr edit` (GraphQL)"
        if argv[0] == "pr":
            assert argv[1] == "merge", argv


def _verdict_states(cell: str) -> list[str]:
    """The states of the row's bot verdicts, in the order they were submitted."""
    m = re.fullmatch(r"(\d+), (APPROVED|CHANGES_REQUESTED)", cell)
    if m:
        return [m[2]] * int(m[1])
    if cell == "2, APPROVED then CHANGES_REQUESTED":
        return ["APPROVED", "CHANGES_REQUESTED"]
    raise ValueError(f"verdicts cell {cell!r}: no decoder")


def _edit_times(cell: str, submitted: list[dt.datetime]) -> tuple[list[dt.datetime], bool]:
    """The edits a `body edits` cell lists (the creation entry is not one of them), and whether the row makes the read.
    `submitted` holds the `submittedAt` of the verdicts at head, oldest first."""
    if cell == "—":
        return [], False
    made = not cell.endswith(" (not read)")
    listed = cell.removesuffix(" (not read)")
    if listed == "none":
        return [], made
    times = []
    for part in listed.split("; "):
        between, after = re.fullmatch(r"between (\d+) and (\d+)", part), re.fullmatch(r"after (\d+)", part)
        if between and int(between[2]) == int(between[1]) + 1 <= len(submitted):
            times.append(submitted[int(between[1]) - 1] + HALF)
        elif after and int(after[1]) == len(submitted):
            times.append(submitted[-1] + HALF)
        else:
            raise ValueError(f"body edits cell {cell!r}: no decoder for {part!r}")
    return times, made


@rule("SCAN-REFLEX-BREAKER")
@allure.feature("review reflex")
@pytest.mark.parametrize(BREAKER_NAMES, BREAKER_PARAMS)
def test_does_a_picked_pr_trip_a_breaker(world, bot_verdicts_on_the_pr, of_them_at_head, body_edits, fault, expected_outcome) -> None:
    with allure.step(
        f"given {WORLD} with `#101` carrying {bot_verdicts_on_the_pr} bot verdict(s), {of_them_at_head} at head; body edits {body_edits}; fault {fault}"
    ):
        assert world == WORLD
        b = Board()
        pr = b.add("#101")
        n = b.n(pr)
        states = _verdict_states(bot_verdicts_on_the_pr)
        head = _recorded(probe(n))["commits"][-1]["oid"]  # type: ignore[index]
        at_head = int(of_them_at_head)
        assert at_head in (0, len(states)), of_them_at_head
        submitted = [T + (i + 1) * MINUTE for i in range(len(states))]
        verdicts = [
            {**REVIEW, "state": state, "submittedAt": _iso(submitted[i]),
             "commit": {"oid": head if i < at_head else f"{i:040x}"}}
            for i, state in enumerate(states)
        ]
        b.w.set(probe(n), ("reviews",), verdicts)
        edits, read_made = _edit_times(body_edits, submitted[:at_head])
        if body_edits != "—":  # the creation entry, then the listed edits; newest first, as the read answers
            b.w.set(edits_read(n), EDIT_NODES, [{**EDIT, "editedAt": _iso(t)} for t in sorted([T - MINUTE, *edits], reverse=True)])
        if fault == "the `add-labels` call fails":
            b.w.fault("add-labels", "fail")
        elif fault == "the body-edits call exits 1":
            b.w.fault(edits_read(n), "fail")
        else:
            assert fault == "—", fault
    with allure.step("when the breaker entry runs on `#101`"):
        run = b.w.run([*COMPONENT, "breaker", REPO, str(n)])
    with allure.step(f"then the outcome is {expected_outcome}"):
        dispatches = [line for line in run.stdout.splitlines() if line.startswith("dispatch")]
        _rest_only(run)
        writes = _writes(run)
        assert len([a for a in run.argvs if a[:2] == ["api", "graphql"]]) == (1 if read_made else 0), run.argvs
        if expected_outcome == "no-decision":
            assert (run.rc, _ops(run), dispatches) == (4, [], []), run.stdout
            assert len(run.stderr.strip().splitlines()) == 1, run.stderr
            return
        assert run.rc == 0, run.stderr
        if expected_outcome == "dispatch":
            assert (_ops(run), dispatches) == ([], [f"dispatch {REPO} {n}"]), run.stdout
            return
        assert dispatches == [], run.stdout
        label = "agent/error" if expected_outcome.startswith("error") else "agent/arbitrate"
        refused = expected_outcome.endswith("refused")
        if label == "agent/error":
            assert _ops(run) == (["add-labels"] if refused else ["add-labels", "create-comment"])
        else:
            assert _ops(run) == ["create-label", "add-labels"] + ([] if refused else ["create-comment"])
            assert _field(writes[0], "name") == label and _field(writes[0], "color") == "d93f0b"
        add = writes[1] if label == "agent/arbitrate" else writes[0]
        assert f"repos/{REPO}/issues/{n}/labels" in add and f"labels[]={label}" in add, add
        if refused:
            assert len(run.stderr.strip().splitlines()) == 1, run.stderr
        else:
            body = _field(writes[-1], "body")
            assert f"repos/{REPO}/issues/{n}/comments" in writes[-1]
            if label == "agent/error":
                assert body.startswith("AGENT_ERROR:"), body
            else:
                assert re.fullmatch(rf"{re.escape(MARKER)}\n<!-- agent-event kind=arbitrate ts=\d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\dZ -->", body), body


@rule("SCAN-REFLEX-REARM")
@allure.feature("review reflex")
@pytest.mark.parametrize(REARM_NAMES, REARM_PARAMS)
def test_is_an_unarmed_worker_pr_armed(world, pr101_labels, pr101_head, pr101_base, fault, expected_arm) -> None:
    with allure.step(f"given {WORLD} with un-armed `#101` by {WORKER}: labels {pr101_labels}, head {pr101_head}, base {pr101_base}"):
        assert world == WORLD
        b = Board()
        pr = b.add("#101", armed=False)
        n = b.n(pr)
        b.w.set(LIST, (INDEX[n], "author"), {**b.w.get(LIST, (INDEX[n], "author")), "login": WORKER, "is_bot": True})
        names = [] if pr101_labels == "—" else re.findall(r"`([^`]+)`", pr101_labels)
        b.set(pr, "labels", [{**LABEL_ELEMENT, "name": x} for x in names])
        b.set(pr, "headRefName", pr101_head.strip("`")).set(pr, "baseRefName", pr101_base.strip("`"))
        if fault == "`gh pr merge --auto` exits 1":
            b.w.fault("pr-merge-auto", "fail")
        else:
            assert fault == "—", fault
    with allure.step("when the reflex runs for the repo"):
        run = run_component(b)
    with allure.step(f"then `#101` is {expected_arm}"):
        assert run.rc == 0, run.stderr
        _rest_only(run)
        assert not [a for a in _writes(run) if a[0] == "api"], "an arming pass issued a REST write"
        arms = _writes(run)
        assert f"dispatch {REPO} {n}" not in run.stdout.splitlines(), "a PR armed in the pass was picked in it"
        if expected_arm == "not armed":
            assert arms == [], arms
        else:
            assert arms == [["pr", "merge", str(n), "--repo", REPO, "--auto", "--squash"]], arms
            warnings = [line for line in run.stderr.splitlines() if f"#{n}" in line]
            assert len(warnings) == (1 if expected_arm == "arm-failed" else 0), run.stderr
