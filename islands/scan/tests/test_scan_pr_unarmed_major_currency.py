"""The currency gate of the `unarmed-major` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does an unchanged state hold an unarmed-major unit?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
answers with the row's cells and the table's legend applied as value overrides; the cells are decoded here.
"""

from __future__ import annotations

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, run_entry
from .test_scan_pr_unarmed_major import ARGV, COMMENTS, _index, _rides
from .world import World

QUESTION = "Does an unchanged state hold an unarmed-major unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
OID = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
RUNS = f"api.commits.{OID}.check-runs@per_page=100.json"
STATUS = f"api.commits.{OID}.status.json"
RUNS_READ = f"api repos/{REPO}/commits/{OID}/check-runs?per_page=100"
STATUS_READ = f"api repos/{REPO}/commits/{OID}/status"
COMMENTS_READ = f"api repos/{REPO}/issues/3147/comments?per_page=100"
PAGE = "api.pulls.3147.files@per_page=100&page={k}.json"
FILES_READ = "api repos/" + REPO + "/pulls/3147/files?per_page=100&page={k}"
FAULTS = {
    "the check runs read": RUNS,
    "the status read": STATUS,
    "page 1 of the files read": PAGE.format(k=1),
    "page 3 of the files read": PAGE.format(k=3),
}
LATER = "2026-11-17T23:00:00Z"


def _body(quoted: str) -> str:
    return quoted if quoted.startswith("blocked-on: ") else f"🤖 `state-fp:{quoted}`"


def build(ci_check_run, management_sentinel_status, comments, fault) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "major"}])
    k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
    if ci_check_run == "in flight":
        w.set(RUNS, ("check_runs", k, "status"), "in_progress")
        w.set(RUNS, ("check_runs", k, "conclusion"), None)
    elif ci_check_run != "as recorded":
        w.set(RUNS, ("check_runs", k, "conclusion"), ticks(ci_check_run)[0])
    if management_sentinel_status != "as recorded":
        s = next(j for j, st in enumerate(w.get(STATUS, ("statuses",))) if st["context"] == "management-sentinel")
        w.set(STATUS, ("statuses", s, "state"), "failure")
        if "posted later" in management_sentinel_status:
            w.set(STATUS, ("statuses", s, "created_at"), LATER)
    if comments.startswith("five rides, the last "):
        _rides(w, count=4)
        w.add(COMMENTS, (), copy_of=0, changes={("created_at",): "2026-11-09T05:00:00Z", ("body",): _body(f"unarmed-major:{ticks(comments)[0].split(':')[-1]}")})
    elif comments != "as recorded":
        said = [(ticks(part)[0] if "`" in part else part) for part in comments.split(", then ")]
        for n, quoted in enumerate(said, 1):
            body = quoted if quoted.startswith("blocked-on: ") else _body(quoted)
            w.add(COMMENTS, (), copy_of=0, changes={("created_at",): f"2026-11-08T1{n}:00:00Z", ("body",): body})
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def gate_run(ci_check_run, management_sentinel_status, comments, fault):
    return run_entry(build(ci_check_run, management_sentinel_status, comments, fault), ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_currency_gate(world, ci_check_run, management_sentinel_status, comments, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = gate_run(ci_check_run, management_sentinel_status, comments, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr
