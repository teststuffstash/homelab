"""The no-op-round check of the `changes-requested` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a no-op round hold a changes-requested unit?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
answers with the row's cells and the table's legend applied as value overrides.
"""

from __future__ import annotations

import re

import pytest

from scan_island.grammar import events
from scan_island.scan.prs import noop

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_blocked_on import BODY, COMMENTS, COMMENTS_READ, VIEW, _index
from .test_scan_pr_changes_requested import ARGV, COMMITS, LIST, REPO, WORKER, _heads, run_entry
from .world import World

SOURCE_QUESTION = "Does a directive on the source issue re-run a no-op round?"
SOURCE_NAMES, SOURCE_ROWS = params(tables(SPECS / "scan-decision.md"), SOURCE_QUESTION)
SOURCE_COMMENTS = "api.issues.3491.comments@per_page=100.json"
SOURCE_COMMENTS_READ = f"api repos/{REPO}/issues/3491/comments?per_page=100"
SOURCE_FAULTS = {"the source issue's comments read fails": "fail", "the source issue's first comment lacks `author_association`": "absent"}
QUESTION = "Does a no-op round hold a changes-requested unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
AUTHORS = {"a Bot": ("Bot", "NONE"), "a collaborator": ("User", "COLLABORATOR"), "an outsider": ("User", "NONE")}
NOOP = f"report changes-requested-noop-round {REPO}#3147"
RERUN = f"report changes-requested-noop-rerun {REPO}#3147 round=2"


def _at(hhmm: str) -> str:
    assert re.fullmatch(r"[0-9]{2}:[0-9]{2}", hhmm), hhmm
    return f"2026-11-10T{hhmm}:00Z"


def _events(first_line: str, named: str) -> str:
    lines = [first_line]
    for event in named.split(", "):
        kind, hhmm = event.split(" ")
        assert kind in ("stats", "arbitrate", "noop-rerun"), event
        ts = _at(hhmm)
        lines.append(f"- `{ts}` · run stats <!-- agent-event kind={kind} ts={ts} -->")
    return "\n".join(lines)


def build(newest_content_commit, body, first_comment, later_comment, fault) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), WORKER)
    w.set(LIST, (i, "reviewDecision"), "CHANGES_REQUESTED")
    w.set(VIEW, ("reviews",), w.get(COMMITS, ("reviews",)))
    if newest_content_commit != "as recorded":
        commits = w.get(VIEW, ("commits",))
        k = max(range(len(commits)), key=lambda j: commits[j]["committedDate"])
        w.set(VIEW, ("commits", k, "committedDate"), _at(newest_content_commit))
    if body != "as recorded":
        w.set(BODY, ("body",), ticks(body)[0])
    form = ticks(first_comment)[0] if first_comment.startswith("`") else ""
    if form.startswith("summary: "):
        w.set(COMMENTS, (0, "body"), _events("<!-- agent-summary -->", form.removeprefix("summary: ")))
    elif form.startswith("quoted: "):
        w.set(COMMENTS, (0, "body"), _events("Quoted:", form.removeprefix("quoted: ")))
    elif first_comment != "as recorded":
        m = re.fullmatch(r"at ([0-9:]+), `(.*)`", first_comment)
        w.set(COMMENTS, (0, "created_at"), _at(m[1]))
        w.set(COMMENTS, (0, "body"), m[2])
    if later_comment != "none":
        m = re.fullmatch(r"(a Bot|a collaborator|an outsider), at ([0-9:]+), `(.*)`", later_comment)
        kind, association = AUTHORS[m[1]]
        changes = {("created_at",): _at(m[2]), ("user", "type"): kind, ("author_association",): association, ("body",): m[3]}
        w.add(COMMENTS, (), copy_of=0, changes=changes)
    if fault != "none":
        assert fault == "the first comment lacks `author_association`", fault
        w.fault(COMMENTS, "absent", field=(0, "author_association"))
    return w


def noop_run(newest_content_commit, body, live_workers, first_comment, later_comment, fault):
    w = build(newest_content_commit, body, first_comment, later_comment, fault)
    facts = {"live_workers": [] if live_workers == "empty" else [int(live_workers)], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
    return run_entry(w, ARGV, facts)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_noop_round_check(world, newest_content_commit, body, live_workers, first_comment, later_comment, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = noop_run(newest_content_commit, body, live_workers, first_comment, later_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _row(description: str):
    return noop_run(*next(p for p in ROWS if p.id == description).values[1:7])


def test_the_table_holds_the_three_lines():
    lines = [p.values[7] for p in ROWS]
    assert f"`{NOOP}`" in lines and f"`{RERUN}`" in lines and "`unit changes-requested|homelab|pr-3147 master`" in lines


def test_the_recorded_comment_is_a_collaborators_and_counts_as_nothing():
    [comment] = World("pr-board").get(COMMENTS, ())
    body = comment["body"]
    assert comment["author_association"] == "COLLABORATOR" and comment["user"]["type"] == "User"
    assert not body.startswith(("<!-- agent-summary -->", "ARBITRATE")) and "Agent run stats" not in body


@pytest.mark.parametrize(
    "description",
    ["⚖ two-rounds-no-push", "no-round", "⚖ ruled-since", "⚖ directive-of-an-outsider", "⚖ directive-before-the-round", "⚖ rerun-spent"],
)
def test_the_check_makes_no_read_after_the_comments_read(description):
    r = _row(description)
    heads = _heads(r)
    assert heads[-1] == COMMENTS_READ and heads.count(COMMENTS_READ) == 1


def test_a_directive_is_looked_for_on_the_source_issue():
    r = noop_run("as recorded", "`Closes #3491`", "empty", "`summary: stats 08:00, stats 09:00`", "none", "none")
    assert r.stdout == NOOP + "\n"
    assert _heads(r)[-3:] == [f"api repos/{REPO}/issues/3491", COMMENTS_READ, SOURCE_COMMENTS_READ]


def test_the_round_of_a_re_run_counts_the_comments_that_hold_run_stats():
    comment = {"body": "🤖 Agent run stats", "created_at": "2026-11-10T08:00:00Z", "user": {"type": "Bot"}, "author_association": "NONE"}
    directive = {**comment, "body": "ARBITRATE: push the fix", "created_at": "2026-11-10T08:30:00Z"}
    later = {**comment, "created_at": "2026-11-10T09:00:00Z"}
    assert noop.hold(REPO, 3147, "changes-requested", [comment, directive, later], "") == RERUN
    assert noop.hold(REPO, 3147, "changes-requested", [comment, {**directive, "body": "ARBITRATED"}, later], "") == RERUN
    unsigned = {**directive, "user": {"type": "User"}}
    assert noop.hold(REPO, 3147, "changes-requested", [comment, unsigned, later], "") == NOOP


def test_the_event_reader_reads_a_summary_comment_only():
    line = "- `2026-11-10T08:00:00Z` · run stats <!-- agent-event kind=stats ts=2026-11-10T08:00:00Z -->"
    assert events("<!-- agent-summary -->\n" + line) == [("stats", "2026-11-10T08:00:00Z")]
    assert events("Quoted:\n<!-- agent-summary -->\n" + line) == []


def test_a_live_worker_holds_before_the_comments_read():
    assert COMMENTS_READ not in _heads(_row("⚖ worker-before-the-check"))


def test_a_comment_lacking_the_association_names_the_pull_request():
    assert _row("⚖ association-absent").stderr.startswith(f"UNREADABLE: {REPO}#3147 the comments read")


def source_run(first_comment, later_comment, source_comment, fault):
    w = build("as recorded", "`Closes #3491`", first_comment, later_comment, "none")
    if source_comment != "as recorded":
        m = re.fullmatch(r"(a Bot|a collaborator|an outsider), at ([0-9:]+), `(.*)`", source_comment)
        kind, association = AUTHORS[m[1]]
        for path, value in {("created_at",): _at(m[2]), ("user", "type"): kind, ("author_association",): association, ("body",): m[3]}.items():
            w.set(SOURCE_COMMENTS, (0, *path), value)
    if fault != "none":
        w.fault(SOURCE_COMMENTS, SOURCE_FAULTS[fault], **({"field": (0, "author_association")} if SOURCE_FAULTS[fault] == "absent" else {}))
    facts = {"live_workers": [], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
    return run_entry(w, ARGV, facts)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(SOURCE_NAMES), [p for p in SOURCE_ROWS])
def test_source_directive_rerun(world, first_comment, later_comment, source_comment, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = source_run(first_comment, later_comment, source_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO}#3147 "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr
