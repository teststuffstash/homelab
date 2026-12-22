"""The marker stage for a spawned `unarmed-major` unit (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the marker stage write for a spawned unit?`: the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). The row's line is the run's standard input; the case
asserts the writes in the run's call log in their order, the first line of the created comment's body, the printed line,
standard error and the exit. The marker the stage writes is then given to the entry, which reads it (acceptance 2).
"""

from __future__ import annotations

import sys
import time

import pytest

from scan_island.scan.prs import conflict_marker

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_arbitrate import fingerprint as arbitrate_fingerprint
from .test_scan_pr_changes_requested import LIST, REPO, run_entry
from .test_scan_pr_ci_red_gates import fingerprint
from .test_scan_pr_unarmed_major import ARGV as ENTRY_ARGV
from .test_scan_pr_unarmed_major import COMMENTS, _index
from .world import World

QUESTION = "What does the marker stage write for a spawned unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.conflict_marker", REPO]
HEAD = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
FAULTS = {
    "the open list read fails": (LIST, "fail"),
    "the check runs read fails": (f"api.commits.{HEAD}.check-runs@per_page=100.json", "fail"),
    "the status read fails": (f"api.commits.{HEAD}.status.json", "fail"),
    "page 1 of the files read fails": ("api.pulls.3147.files@per_page=100&page=1.json", "fail"),
    "the create is refused": ("create-comment", "status"),
}


def build(fault: str) -> World:
    w = World("pr-board")
    if fault != "none":
        target, kind = FAULTS[fault]
        if kind == "status":
            w.fault(target, "status", status=403)
        else:
            w.fault(target, "fail")
    return w


def run(w: World, tmp_path, line: str):
    f = tmp_path / "lines.txt"
    f.write_text(line + "\n")
    return w.run(ARGV, env={"LINES": str(f)})


def _first_line(call: dict) -> str:
    [body] = [a.removeprefix("body=") for a in call["argv"] if a.startswith("body=")]
    return body.split("\n")[0]


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_marker_stage(tmp_path, world, standard_input, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    r = run(build(fault), tmp_path, ticks(standard_input)[0])
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    assert [c["op"] for c in writes] == ([] if expected_writes == "none" else [n for n in ticks(expected_writes)]), r.argvs
    clause = ticks(standard_input)[0].split(" ")[1].split("|")[0]
    fixed = {"ci-red": fingerprint, "arbitrate": arbitrate_fingerprint}.get(clause, lambda _w: "1d20cae7a2ff")(World("pr-board"))  # #3557's `ci-red`, #3147's `arbitrate` fingerprint, as recorded
    printed = "" if expected_line == "none" else ticks(expected_line)[0].replace("<fp>", fixed)
    assert r.stdout == (printed + "\n" if printed else "")
    for call in writes:
        assert f"repos/{REPO}/issues/{3557 if clause == 'ci-red' else 3147}/comments" in call["argv"]
        fp = printed.split(" ")[-1] if printed.startswith(f"report {clause}-marked") else fixed
        assert _first_line(call).startswith(f"🤖 `state-fp:{clause}:{fp}` — ")
    errors = r.stderr.splitlines()
    if expected_standard_error == "empty":
        assert errors == []
    else:
        assert expected_standard_error == "a warning"
        assert len(errors) == 1 and errors[0].startswith(f"conflict-marker[{REPO}]: "), r.stderr


def _written_body(tmp_path) -> str:
    r = run(build("none"), tmp_path, "spawn unarmed-major|homelab|pr-3147 master")
    [write] = [c for c in r.calls if c["kind"] == "write"]
    return next(a for a in write["argv"] if a.startswith("body=")).removeprefix("body=")


def _entry_state(body: str, count: int, age_h: int = 3) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "major"}])
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age_h * 3600))
    w.set(COMMENTS, (0, "body"), body)
    w.set(COMMENTS, (0, "created_at"), stamp)
    for _ in range(count - 1):
        w.add(COMMENTS, (), copy_of=0)
    return w


def test_the_marker_written_is_read_as_a_ride_and_debounces(tmp_path):
    body = _written_body(tmp_path)
    r = run_entry(_entry_state(body, 1), ENTRY_ARGV)
    assert (r.stdout, r.rc) == (f"report unarmed-major-debounced {REPO}#3147 1d20cae7a2ff\n", 0)


def test_five_comments_with_the_marker_are_five_rides(tmp_path):
    body = _written_body(tmp_path)
    r = run_entry(_entry_state(body, 5), ENTRY_ARGV)
    assert (r.stdout, r.rc) == (f"report unarmed-major-rides-exhausted {REPO}#3147\n", 0)


def test_the_text_after_the_marker_holds_no_time():
    import re

    assert not re.search(r"[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}:[0-9]{2}", conflict_marker.UNARMED_TEXT)


@pytest.mark.parametrize("line", ["spawn unarmed-major|homelab|pr-3147 master ", "spawn unarmed-major|homelab|pr-3147"])
def test_a_line_not_whole_is_not_acted_on(tmp_path, line):
    assert run(build("none"), tmp_path, line).calls == []


def test_the_arbitrate_marker_written_is_read_by_the_arbitrate_entry_as_a_debounce(tmp_path):
    import sys

    from .test_scan_pr_arbitrate import COMMENTS as ARBITRATE_COMMENTS
    from .test_scan_pr_arbitrate import add_comment

    r = run(build("none"), tmp_path, "spawn arbitrate|homelab|pr-3147 master")
    [write] = [c for c in r.calls if c["kind"] == "write"]
    body = next(a for a in write["argv"] if a.startswith("body=")).removeprefix("body=")
    w = World("pr-board")
    w.set(LIST, (_index(3147), "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "agent/arbitrate"}])
    add_comment(w, 0, body, "Bot")
    assert ARBITRATE_COMMENTS
    out = w.run([sys.executable, "-m", "scan_island.scan.prs.arbitrate", REPO], scrub=("WORKER_AUTHOR",))
    assert out.stdout == f"report arbitrate-debounced {REPO}#3147 {arbitrate_fingerprint(World('pr-board'))}\n"
