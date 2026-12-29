"""SCAN-CLAUSE-GOAL, SCAN-CLAUSE-DEBOUNCE (specs/scan-decision.md): the assembly pull request's legs, `assembly-cr` and `assembly-ci-red`.

One case per row of `#### Does an assembly pull request wake its Goal's checkpoint?` and of the rows of `#### Does an unchanged condition
re-emit?` that name the recorded world `goal-checkpoint`: the description cell is the case id verbatim, every other header cell a parameter
(tests/page.py) decoded HERE into value overrides on the recorded world. A is #3270 as the worlds page derives it: an element of the
open list copied from a recorded one, its number, head branch and body from the recorded pull read, its head the recorded head of #3270 (the
one whose check runs the world records). The entry runs as a process: `python -m scan_island.scan.prs.assembly teststuffstash/homelab`; the
marker stage as `python -m scan_island.scan.prs.conflict_marker`, the spawn line on its standard input.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import sys

import allure
import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .sequence import derive_open_pr
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "goal-checkpoint"
REPO = World(WORLD).provenance["repo"]
ENTRY = [sys.executable, "-m", "scan_island.scan.prs.assembly", REPO]
MARKER_STAGE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.conflict_marker", REPO]
N, GOAL = 3270, 3118
HEAD = "2c9b66f3a1925d96de3a8823e93e04d83443d752"
LIST = "pr-list.json"
PULL = f"api.pulls.{N}.json"
FILES = f"api.pulls.{N}.files@per_page=100&page=1.json"
CHECKS = f"api.commits.{HEAD}.check-runs@per_page=100.json"
STATUS = f"api.commits.{HEAD}.status.json"
VIEW = f"pr-view-{N}.commits,reviews,statusCheckRollup.json"
PULL_COMMITS = f"api.pulls.{N}.commits@per_page=100.json"
LAST_EDITED = "api.graphql.6cf6b608f291.json"
COMMENTS = f"api.issues.{N}.comments@per_page=100.json"
GOAL_READ = f"api.issues.{GOAL}.json"
LABELLED = 2  # a recorded open-list element that carries a label: the template of a label override
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")

QUESTION = "Does an assembly pull request wake its Goal's checkpoint?"
NAMES, ROWS = params(TABLES, QUESTION)
DEBOUNCE = "Does an unchanged condition re-emit?"
GOAL_ROWS = ("goal-", "due-")  # the rows of the (b) and (c) markers: tests/test_scan_goal_marker.py
[(DEBOUNCE_HEADER, DEBOUNCE_ROWS)] = [(h, [r for r in rows if r[1] == WORLD and not r[0].removeprefix("⚖ ").startswith(GOAL_ROWS)]) for q, h, rows in TABLES if q == DEBOUNCE and h[0] == "description" and any(r[1] == WORLD for r in rows)]
DEBOUNCE_PARAMS = [pytest.param(*r[1:], id=r[0]) for r in DEBOUNCE_ROWS]


def derived(w: World, decision: str = "REVIEW_REQUIRED") -> int:
    """Derive A in the open list; the index of A."""
    i = len(w.get(LIST, ()))
    derive_open_pr(w)
    w.set(LIST, (i, "headRefOid"), HEAD)
    w.set(LIST, (i, "reviewDecision"), decision)
    return i


def fingerprint(w: World, decision: str) -> str:
    """A's state fingerprint as the glossary defines it, computed from the world's own answers."""
    runs = w.get(CHECKS, ("check_runs",))
    checks = sorted(f"{r['name']}={'PENDING' if r['conclusion'] is None else r['conclusion'].upper()}" for r in runs)
    verdict = max((r["submittedAt"] for r in w.get(VIEW, ("reviews",)) if r["state"] in VERDICTS), default="")
    state = f"head={HEAD}|review={decision}|checks={','.join(checks)}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def ci_fingerprint(w: World, decision: str = "REVIEW_REQUIRED") -> str:
    """A's `ci-red` fingerprint as §SCAN-CLAUSE-DEBOUNCE defines it (every check with the time it started, the newest bot review), from the world's own answers."""
    folded = [f"{r['name']}={'PENDING' if r['conclusion'] is None else r['conclusion'].upper()}@{r['started_at'] or ''}" for r in w.get(CHECKS, ("check_runs",))]
    folded += [f"{x['context']}={x['state'].upper()}@{x['created_at']}" for x in w.get(STATUS, ("statuses",))]
    verdict = max((r["submittedAt"] for r in w.get(VIEW, ("reviews",)) if (r["author"] or {}).get("login", "").startswith("homelab-reviewer")), default="")
    state = f"head={HEAD}|review={decision}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def red(w: World) -> None:
    """A's `ci` check run concluded `failure`, no check run in flight."""
    ci = next(k for k, r in enumerate(w.get(CHECKS, ("check_runs",))) if r["name"] == "ci")
    w.set(CHECKS, ("check_runs", ci, "conclusion"), "failure")


def marker_comment(w: World, fp: str, at: str, clause: str = "assembly-cr") -> None:
    n = len(w.get(COMMENTS, ()))
    w.add(COMMENTS, (), copy_of=0, changes={("body",): f"🤖 `state-fp:{clause}:{fp}` — a marker written after the recorded ones", ("created_at",): at, ("updated_at",): at})
    assert len(w.get(COMMENTS, ())) == n + 1


def new_review(w: World, at: str) -> None:
    w.add(VIEW, ("reviews",), copy_of=0, changes={("state",): "CHANGES_REQUESTED", ("submittedAt",): at})


def minutes_ago(m: int) -> str:
    return (dt.datetime.now(dt.UTC) - dt.timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")


def aged(w: World, ages: str) -> None:
    """The row's `ages` cell as value overrides: the newest CHANGES_REQUESTED review, the newest content commit and the body's last edit, in minutes
    before the run; A's newest merge commit 5 and `homelab-reviewer`'s newest APPROVED review 3 minutes old."""
    if ages == "—":
        return
    if ages.startswith("as recorded; the "):
        w.fault(PULL_COMMITS if "pull-commits" in ages else LAST_EDITED, "fail", occurrence=None)
        return
    if ages == "as recorded":
        return
    given = {k: int(v) for k, v in (x.split() for x in ages.split(", "))}
    commits = w.get(VIEW, ("commits",))
    merges = {c["sha"] for c in w.get(PULL_COMMITS, ()) if len(c["parents"]) >= 2}
    content = max((k for k, c in enumerate(commits) if c["oid"] not in merges), key=lambda k: commits[k]["committedDate"])
    merge = max((k for k, c in enumerate(commits) if c["oid"] in merges), key=lambda k: commits[k]["committedDate"])
    w.set(VIEW, ("commits", content, "committedDate"), minutes_ago(given["commit"]))
    w.set(VIEW, ("commits", merge, "committedDate"), minutes_ago(5))
    reviews = w.get(VIEW, ("reviews",))
    asked = max((k for k, r in enumerate(reviews) if r["state"] == "CHANGES_REQUESTED"), key=lambda k: reviews[k]["submittedAt"])
    approved = max((k for k, r in enumerate(reviews) if r["state"] == "APPROVED" and r["author"]["login"] == "homelab-reviewer"), key=lambda k: reviews[k]["submittedAt"])
    w.set(VIEW, ("reviews", asked, "submittedAt"), minutes_ago(given["cr"]))
    w.set(VIEW, ("reviews", approved, "submittedAt"), minutes_ago(3))
    w.set(LAST_EDITED, ("data", "repository", "pullRequest", "lastEditedAt"), minutes_ago(given["edit"]))


def build(body: str, decision: str, checks: str, changed: str, labels: str, ages: str = "—") -> World:
    w = World(WORLD)
    i = derived(w, decision)
    if body == "as recorded; the Goal carries `goal/validated`":  # a copy of a recorded label of the Goal, its name replaced
        labels_of_goal = w.get(GOAL_READ, ("labels",))
        w.set(GOAL_READ, ("labels",), [*labels_of_goal, {**labels_of_goal[-1], "name": "goal/validated"}])
    elif body == "as recorded; the Goal's issue read fails":
        w.fault(GOAL_READ, "fail", occurrence=None)
    elif body != "as recorded":
        assert body == "no `Assembly-for:` line, no closing keyword"
        w.set(LIST, (i, "body"), "A goal assembly pull request, nothing more.")
    if labels != "none":
        template = w.get(LIST, (LABELLED, "labels", 0))
        w.set(LIST, (i, "labels"), [{**template, "name": ticks(labels)[0]}])
    ci = next(k for k, r in enumerate(w.get(CHECKS, ("check_runs",))) if r["name"] == "ci")
    if checks.startswith("`ci` failure"):
        w.set(CHECKS, ("check_runs", ci, "conclusion"), "failure")
        if "null conclusion" in checks:
            w.add(CHECKS, ("check_runs",), copy_of=0, changes={("conclusion",): None, ("status",): "in_progress", ("name",): "e2e"})
    elif checks == "the check runs read fails":
        w.fault(CHECKS, "fail")
    else:
        assert checks == "as stated"
    if changed != "as recorded":
        assert changed.startswith("one file under `agents/`")
        w.set(FILES, (0, "filename"), "agents/coordinator-scan.sh")
    aged(w, ages)
    return w


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(", ".join(NAMES), ROWS)
def test_the_assembly_entry(world, a_s_body, review_decision, checks, changed_files, labels, ages, expected_line, expected_exit):
    assert world == WORLD
    w = build(a_s_body, review_decision, checks, changed_files, labels, ages)
    with allure.step(f"Given A with review decision {review_decision}, checks {checks!r}, labels {labels}"):
        pass
    with allure.step("When the assembly entry runs on the recorded world"):
        r = w.run(ENTRY)
    with allure.step(f"Then the line is {expected_line} and the exit {expected_exit}"):
        assert r.rc == int(expected_exit), r.stdout + r.stderr
        assert [c for c in r.calls if c["kind"] == "write"] == []
        if expected_line.startswith("none (standard output empty)"):
            assert r.stdout == ""
            assert re.fullmatch(rf"UNREADABLE: {REPO}#{N} .+\n", r.stderr), r.stderr
        else:
            assert r.stderr == ""
            assert r.stdout == ("" if expected_line == "none" else "".join(x + "\n" for x in ticks(expected_line)))


def _debounce_world(state: str) -> tuple[World, str]:
    """The world of a debounce row, and the fingerprint its marker or its report line names."""
    w = World(WORLD)
    if "REVIEW_REQUIRED and red" in state or "`⚖ assembly-ci-red-marker-equal`" in state:
        derived(w, "REVIEW_REQUIRED")
        red(w)
        if state.startswith("A REVIEW_REQUIRED and red; a comment added after the 19 recorded") or "`⚖ assembly-ci-red-marker-equal`" in state:
            marker_comment(w, ci_fingerprint(w), "2026-12-22T10:00:00Z", "assembly-ci-red")
        if "one hour later" in state:
            ci = next(k for k, r in enumerate(w.get(CHECKS, ("check_runs",))) if r["name"] == "ci")
            w.set(CHECKS, ("check_runs", ci, "started_at"), "2026-11-12T18:45:32Z")
        return w, ci_fingerprint(w)
    derived(w, "CHANGES_REQUESTED")
    fp = fingerprint(w, "CHANGES_REQUESTED")
    if state.startswith("A CHANGES_REQUESTED; a comment added after the 19 recorded"):
        marker_comment(w, fp, "2026-12-22T10:00:00Z")
    if "then a CHANGES_REQUESTED review submitted" in state:
        new_review(w, "2026-12-22T11:00:00Z")
    return w, fp


@rule("SCAN-CLAUSE-DEBOUNCE")
@pytest.mark.parametrize(", ".join(["world", "state_since_last_marker", "expected_expect"]), DEBOUNCE_PARAMS)
def test_the_assembly_debounce(tmp_path, world, state_since_last_marker, expected_expect):
    assert world == WORLD
    w, fp = _debounce_world(state_since_last_marker)
    if "standard input" in state_since_last_marker:
        line = ticks(state_since_last_marker)[0]
        lines = tmp_path / "lines.txt"
        lines.write_text(line + "\n")
        with allure.step(f"When the marker stage reads {line!r}"):
            r = w.run(MARKER_STAGE, env={"LINES": str(lines)})
        writes = [c for c in r.calls if c["kind"] == "write"]
        with allure.step("Then it writes the marker, or nothing"):
            assert r.rc == 0, r.stderr
            if expected_expect == "no write, no line":
                assert writes == [] and r.stdout == "" and r.stderr == ""
                return
            [write] = writes
            [printed] = re.findall(r"`(report (assembly-[a-z-]+)-marked [^`]+)`", expected_expect)
            assert write["op"] == "create-comment" and f"repos/{REPO}/issues/{N}/comments" in write["argv"]
            [body] = [a.removeprefix("body=") for a in write["argv"] if a.startswith("body=")]
            assert body.split("\n")[0].startswith(f"🤖 `state-fp:{printed[1]}:{fp}`")
            assert r.stdout == printed[0].replace("<fp>", fp).replace("<ci-fp>", fp) + "\n"
        return
    with allure.step("When the assembly entry runs"):
        r = w.run(ENTRY)
    with allure.step("Then it prints the report line, or the unit"):
        assert r.rc == 0 and r.stderr == "", r.stdout + r.stderr
        assert [c for c in r.calls if c["kind"] == "write"] == []
        assert r.stdout == ticks(expected_expect)[0].replace("<fp>", fp).replace("<ci-fp>", fp) + "\n"
