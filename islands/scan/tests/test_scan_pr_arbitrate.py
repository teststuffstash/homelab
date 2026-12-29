"""The `arbitrate` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the arbitrate entry print for a pull request?`: the description cell is the case id verbatim, every other
header cell a parameter (tests/page.py). Each row is pull request #3147 as recorded with the row's cells applied as value overrides, as the
table's legend says.
"""

from __future__ import annotations

import hashlib
import re
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO
from .test_scan_pr_unarmed_major import _index
from .world import World

PAGE = SPECS / "scan-decision.md"
QUESTION = "What does the arbitrate entry print for a pull request?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.arbitrate", REPO]
HEAD = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
RUNS = f"api.commits.{HEAD}.check-runs@per_page=100.json"
STATUS = f"api.commits.{HEAD}.status.json"
VIEW = "pr-view-3147.commits.json"
PULL_COMMITS = "api.pulls.3147.commits@per_page=100.json"
COMMENTS = "api.issues.3147.comments@per_page=100.json"
UNIT = "unit arbitrate|homelab|pr-3147 master"
FAULTS = {
    "the comments read fails": COMMENTS,
    "the PR view of `commits` fails": VIEW,
    "the check runs read fails": RUNS,
    "the status read fails": STATUS,
    "the open list read fails": LIST,
}


def fingerprint(w: World) -> str:
    """#3147's `arbitrate` fingerprint under the text the page pins, computed from the world's own answers."""
    parents = {c["sha"]: len(c["parents"]) for c in w.get(PULL_COMMITS, ())}
    newest = [c["oid"] for c in w.get(VIEW, ("commits",)) if parents[c["oid"]] < 2][-1]
    folded = [f"{r['name']}={(r['conclusion'] or 'pending').upper()}" for r in w.get(RUNS, ("check_runs",))]
    folded += [f"{s['context']}={s['state'].upper()}" for s in w.get(STATUS, ("statuses",))]
    reviews = w.get(LIST, (_index(3147), "reviews"))
    verdict = max((r["submittedAt"] for r in reviews if r["state"] in ("APPROVED", "CHANGES_REQUESTED")), default="")
    state = f"head={newest}|review={w.get(LIST, (_index(3147), 'reviewDecision'))}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def add_comment(w: World, n: int, body: str, user_type: str = "User", login: str | None = None) -> str:
    """A copy of the recorded comment, the `n`th added, created at 09:00 plus `n` hours; returns its `created_at`."""
    at = f"2026-11-10T{9 + n:02d}:00:00Z"
    changes = {("body",): body, ("created_at",): at, ("user", "type"): user_type}
    if login is not None:
        changes[("user", "login")] = login
    w.add(COMMENTS, (), copy_of=0, changes=changes)
    return at


def fill(w: World, cell: str, fp: str) -> None:
    """The comments a cell names, in order."""
    if cell == "as recorded":
        return
    parts = re.split(r", then |, (?=then )|, (?=`state-fp)", cell)
    n = 0
    for part in parts:
        part = part.removeprefix("then ")
        if part == "as recorded":
            continue
        n += 1
        if m := re.fullmatch(r"`state-fp:arbitrate:(<fp>|<fp′>)`", part):
            add_comment(w, n, f"🤖 `state-fp:arbitrate:{fp if m[1] == '<fp>' else '0123456789ab'}`")
        elif m := re.fullmatch(r"`(ARBITRATE: [a-z ]+)` by an App( with `(blocked-on: [a-z]+)`)?", part):
            add_comment(w, n, m[1] + (f"\n{m[3]}" if m[3] else ""), "Bot")
        elif m := re.fullmatch(r"`(ARBITRATE: [a-z ]+)` by `RasmusSoot`", part):
            add_comment(w, n, m[1], "User", "RasmusSoot")
        elif part == "a Bot's completed-round comment":
            add_comment(w, n, "Agent run stats", "Bot")
        elif part == "a Bot's `Round deferred (capacity)`":
            add_comment(w, n, "Round deferred (capacity)", "Bot")
        elif part == "a summary with a `stats` and an `arbitrate` event":
            at = f"2026-11-10T{9 + n:02d}:00:00Z"
            add_comment(w, n, f"<!-- agent-summary -->\n- `{at}` · run stats <!-- agent-event kind=stats ts={at} -->\n- `{at}` · escalated <!-- agent-event kind=arbitrate ts={at} -->", "Bot")
        else:
            raise AssertionError(part)


def build(labels: str, armed_review_decision: str, comments: str, fault: str) -> World:
    w = World("pr-board")
    i = _index(3147)
    fp = fingerprint(w)  # as recorded: the row's cells move the comments, never the reads the fingerprint folds, except `review decision`
    if labels != "none":
        template = w.get(LIST, (_index(3557), "labels", 0))
        w.set(LIST, (i, "labels"), [{**template, "name": name} for name in ticks(labels)])
    if armed_review_decision != "as recorded":
        armed, decision = armed_review_decision.split(" · ")
        assert armed == "armed", armed
        w.set(LIST, (i, "autoMergeRequest"), w.get(LIST, (_index(3557), "autoMergeRequest")))
        w.set(LIST, (i, "reviewDecision"), decision)
        fp = fingerprint(w)
    fill(w, comments, fp)
    if fault != "none":
        assert fault in FAULTS, fault
        w.fault(FAULTS[fault], "fail")
    return w


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_arbitrate_entry(world, labels, armed_review_decision, comments, fault, expected_line, expected_exit):
    assert world == "pr-board"
    w = build(labels, armed_review_decision, comments, fault)
    fp = fingerprint(World("pr-board")) if "armed" not in armed_review_decision else fingerprint(build(labels, armed_review_decision, "as recorded", "none"))
    r = w.run(ARGV, scrub=("WORKER_AUTHOR",))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    assert not [c for c in r.calls if c["kind"] == "write"]
    if "armed" in armed_review_decision and armed_review_decision.endswith("APPROVED"):  # a landing pull request: the list and the comments read, nothing of the head
        assert not [a for a in r.argvs if a[0] == "pr" and a[1] == "view" or "/commits" in " ".join(a) or "/status" in " ".join(a)], r.argvs
        assert not [c for c in r.calls if "unit" in c.get("stdout", "")]
    if expected_line == "unreadable":
        assert r.stdout == ""
        errors = r.stderr.splitlines()
        assert len(errors) == 1 and errors[0].startswith("UNREADABLE: "), r.stderr
        if fault != "the open list read fails":
            assert errors[0].startswith(f"UNREADABLE: {REPO}#3147 ")
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert "UNREADABLE" not in r.stderr
        assert r.stdout == ticks(expected_line)[0].replace("<fp>", fp) + "\n"


def test_the_table_has_its_twenty_five_rows():
    assert len(ROWS) == 25 and NAMES[0] == "world"


def test_a_pull_request_out_of_scope_makes_no_read_but_the_open_list():
    r = build("`agent/arbitrate`, `agent/error`", "as recorded", "as recorded", "none").run(ARGV, scrub=("WORKER_AUTHOR",))
    assert [c["kind"] for c in r.calls] == ["read"] and r.stdout == ""


def test_an_unready_head_in_the_mark_is_the_fingerprint_text_the_page_pins():
    w = World("pr-board")
    assert re.fullmatch(r"[0-9a-f]{12}", fingerprint(w))
