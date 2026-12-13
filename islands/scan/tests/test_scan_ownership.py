"""SCAN-CLAUSE-OWNERSHIP (specs/scan-decision.md): which clause owns each open issue, over the recorded world `issue-board`.

One case per row of the page's table; the description cell is the case id verbatim, every other header cell a
parameter read through tests/page.py and decoded here. A case derives its issue as an element of the recorded
open issue list (copied; number, labels and body overridden) and its PR as an element of the recorded open PR
list (copied; fields overridden), runs `python -m scan_island.scan` as a process and asserts that issue's `owner` line.
No exit code is asserted: the recorded board may hold a conflict of its own.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import ISLAND, World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
COMPONENT = [sys.executable, "-m", "scan_island.scan", REPO]
ISSUE = 900001  # a number the recorded board does not hold
PR = 900002
RECORDED_ISSUES = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
RECORDED_PRS = json.loads((World(WORLD).dir / "pr-list.json").read_text("utf-8"))
LABEL = next(label for i in RECORDED_ISSUES for label in i["labels"])


def element(entries: list[dict], keep) -> int:
    return next(i for i, e in enumerate(entries) if keep(e))


ARMED = element(RECORDED_PRS, lambda p: p["autoMergeRequest"] is not None and any(c.get("conclusion") == "SUCCESS" for c in p["statusCheckRollup"]))
UNARMED = element(RECORDED_PRS, lambda p: p["autoMergeRequest"] is None)
SUCCESS_CHECK = next(c for c in RECORDED_PRS[ARMED]["statusCheckRollup"] if c.get("conclusion") == "SUCCESS")


def decode_pr(cell: str) -> dict[tuple, object] | None:
    """The PR cell as value overrides on a copied recorded element, or None for `none`."""
    if cell == "none":
        return None
    armed = "not armed" not in cell and "armed" in cell
    decision = re.search(r"`reviewDecision` (APPROVED|empty)", cell)
    state = re.search(r"\b(BEHIND|CLEAN)\b", cell)
    body = re.search(r"\bbody `([^`]*)`", cell)[1].replace("<the issue>", str(ISSUE))
    changes: dict[tuple, object] = {
        ("number",): PR,
        ("body",): f"{body}\n",
        ("reviewDecision",): "APPROVED" if decision and decision[1] == "APPROVED" else "",
        ("mergeStateStatus",): state[1] if state else "CLEAN",
    }
    if "every check SUCCESS" in cell:
        changes[("statusCheckRollup",)] = [SUCCESS_CHECK]
    return {"armed": armed, "changes": changes}  # type: ignore[return-value]


def derive(labels: list[str], cls: str, pods: str, pr_cell: str, tmp: Path) -> tuple[World, list[str]]:
    w = World(WORLD)
    w.add(
        "issue-list.json",
        (),
        copy_of=0,
        changes={
            ("number",): ISSUE,
            ("labels",): [{**LABEL, "name": n} for n in labels],
            ("body",): f"Touches: islands/scan/x\nClass: {cls}\n",
        },
    )
    pr = decode_pr(pr_cell)
    if pr:
        w.add("pr-list.json", (), copy_of=ARMED if pr["armed"] else UNARMED, changes=pr["changes"])
    facts = tmp / "facts.json"
    facts.write_text(json.dumps({"live_workers": [ISSUE] if "live worker" in pods else [], "session_pods": []}))
    return w, [*COMPONENT, "--facts", str(facts)]


def owner_line(stdout: str, n: int = ISSUE) -> str:
    [line] = [x for x in stdout.splitlines() if x.startswith(f"owner {REPO}#{n} ")]
    return line


ARGS, ROWS = params(TABLES, "Which clause owns this issue state?")


@rule("SCAN-CLAUSE-OWNERSHIP")
@pytest.mark.parametrize(ARGS, ROWS)
def test_which_clause_owns_this_issue_state(world, labels, class_in_the_body_s_block, live_worker_or_session_pod, the_issue_s_open_pr, expected_owners, tmp_path):
    assert world == WORLD
    w, argv = derive(ticks(labels), class_in_the_body_s_block, live_worker_or_session_pod, the_issue_s_open_pr, tmp_path)
    run = w.run(argv)
    assert run.stderr == "" or "UNREADABLE" not in run.stderr, run.stderr
    owners = ticks(expected_owners) or [expected_owners]
    assert owner_line(run.stdout) == f"owner {REPO}#{ISSUE} {owners[0]}"


def test_a_clause_added_as_one_module_is_found_with_no_other_file_edited(tmp_path):
    package = tmp_path / "pkg" / "scan_island"
    shutil.copytree(ISLAND / "src" / "scan_island", package, ignore=shutil.ignore_patterns("__pycache__"))
    (package / "scan" / "clauses" / "always.py").write_text(
        'NAME = "always"\n\n\ndef owns(issue, snapshot, facts):\n    return "agent/blocked" in {l["name"] for l in issue["labels"]}\n'
    )
    row = next(r for r in ROWS if r.id == "blocked")
    cells = [*row.values]
    w, argv = derive(ticks(cells[1]), cells[2], cells[3], cells[4], tmp_path)
    run = w.run(argv, env={"PYTHONPATH": str(tmp_path / "pkg")})
    assert owner_line(run.stdout) == f"owner {REPO}#{ISSUE} always"


def test_a_list_entry_lacking_a_field_the_pass_reads_makes_the_snapshot_unreadable(tmp_path):
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"live_workers": [], "session_pods": []}))
    w = World(WORLD).fault("issue-list.json", "absent", field=(0, "labels"), occurrence=None)
    run = w.run([*COMPONENT, "--facts", str(facts)])
    assert run.rc == 4 and run.stdout == "" and run.stderr.count("UNREADABLE") == 1


@pytest.mark.parametrize(("file", "limit"), [("issue-list.json", 200), ("pr-list.json", 100)])
def test_a_list_read_at_its_limit_is_unreadable(tmp_path, file, limit):
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"live_workers": [], "session_pods": []}))
    w = World(WORLD)
    have = len(w._answer(file))
    for _ in range(limit - have):
        w.add(file, (), copy_of=0)
    run = w.run([*COMPONENT, "--facts", str(facts)])
    assert run.rc == 4 and run.stdout == "" and run.stderr.count("UNREADABLE") == 1


def test_a_missing_facts_file_is_unreadable(tmp_path):
    run = World(WORLD).run([*COMPONENT, "--facts", str(tmp_path / "none.json")])
    assert run.rc == 4 and run.stdout == ""
