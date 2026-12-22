"""The escalation's release of a ruled arbitration (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the escalation write for a ruled arbitration?`: the description cell is the case id verbatim, every other
header cell a parameter (tests/page.py). Each row's state is #3147's recorded comments read with the ruling added and its recorded events read with
a `labeled` event added, as the table's legend says; the row's line is the run's standard input.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from .page import params, tables, ticks
from .rules import rule
from .test_scan_pr_arbitrate import COMMENTS, add_comment
from .test_scan_pr_changes_requested import REPO
from .test_scan_pr_escalate import ARGV, PAGE, run
from .world import World

QUESTION = "What does the escalation write for a ruled arbitration?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
EVENTS = "api.issues.3147.events@per_page=100.json"
OTHER_EVENTS = "api.issues.3557.events@per_page=100.json"
FAULTS = {"the events read fails": EVENTS, "the comments read fails": COMMENTS}
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def build(label_event: str, fault: str) -> World:
    w = World("pr-board")
    ruling = add_comment(w, 0, "ARBITRATE: land it", "Bot")
    offset = {"one hour before the ruling": -1, "one hour after the ruling": 1}[label_event]
    at = (datetime.strptime(ruling, STAMP) + timedelta(hours=offset)).strftime(STAMP)
    w.add(EVENTS, (), copy_of=0, source=OTHER_EVENTS, changes={("created_at",): at, ("label", "name"): "agent/arbitrate"})
    if fault == "the label remove is refused":
        w.fault("remove-label", "status", status=404)
    elif fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_escalation_of_a_ruled_arbitration(tmp_path, world, standard_input, label_event, fault, expected_writes, expected_line, expected_standard_error, expected_exit):
    assert world == "pr-board"
    r = run(build(label_event, fault), tmp_path, ticks(standard_input)[0] + "\n")
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    assert [c["op"] for c in writes] == ([] if expected_writes == "none" else ticks(expected_writes)), r.argvs
    for call in writes:
        argv = call["argv"]
        assert argv[:3] == ["api", "-X", "DELETE"] and argv[3] == f"repos/{REPO}/issues/3147/labels/agent%2Farbitrate", argv
    assert r.stdout == ("" if expected_line == "none" else ticks(expected_line)[0] + "\n")
    errors = r.stderr.splitlines()
    if expected_standard_error == "empty":
        assert errors == []
    else:
        assert expected_standard_error == "a warning"
        assert len(errors) == 1 and errors[0].startswith(f"escalate[{REPO}]: "), r.stderr


def test_the_table_has_its_six_rows():
    assert len(ROWS) == 6 and NAMES[0] == "world"


def test_a_ruled_line_with_a_hash_makes_no_call(tmp_path):
    r = run(build("one hour before the ruling", "none"), tmp_path, f"report arbitrate-ruled {REPO}#3147 1d20cae7a2ff\n")
    assert r.calls == []


def test_the_events_read_is_paged_and_follows_the_comments_read(tmp_path):
    r = run(build("one hour before the ruling", "none"), tmp_path, f"report arbitrate-ruled {REPO}#3147\n")
    assert [c["kind"] for c in r.calls] == ["read", "read", "write"]
    assert r.calls[1]["argv"] == ["api", "--paginate", f"repos/{REPO}/issues/3147/events?per_page=100"]


def test_the_entry_and_the_escalation_agree_on_a_ruling(tmp_path):
    """The entry prints `arbitrate-ruled` for the state the first row builds; the escalation acts on exactly that line."""
    import sys

    w = build("one hour before the ruling", "none")
    from .test_scan_pr_arbitrate import ARGV as ENTRY
    from .test_scan_pr_arbitrate import LIST
    from .test_scan_pr_unarmed_major import _index

    w.set(LIST, (_index(3147), "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "agent/arbitrate"}])
    printed = w.run([sys.executable, *ENTRY[1:]], scrub=("WORKER_AUTHOR",)).stdout
    assert printed == f"report arbitrate-ruled {REPO}#3147\n"
    assert run(w, tmp_path, printed).stdout == f"report arbitrate-released {REPO}#3147\n"
    assert ARGV
