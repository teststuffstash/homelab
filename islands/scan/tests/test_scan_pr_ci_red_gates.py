"""The no-op round, the currency gate, the source issue's rounds and the fleet hold of the `ci-red` entry of SCAN-CLAUSE-PR
(specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a no-op round replace the ci-red entry's unit?`, `#### Does an unchanged state hold a ci-red unit?`,
`#### Does the bound of the rounds count the source issue's other pull requests?` and `#### Does a fleet fault hold the ci-red entry's unit?`:
the description cell is the case id verbatim, every other header cell a parameter (tests/page.py). Each row is pull request #3557 as the
legend of `#### Does a hold replace the ci-red entry's unit?` gives it, its head's `ci` check run concluded `failure`, with the row's cells applied
as value overrides, as the legends say.
"""

from __future__ import annotations

import hashlib
import re
import sys
from datetime import UTC, datetime, timedelta

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import COMMITS, LIST, REPO, WORKER, run_entry
from .test_scan_pr_ci_red import HEADS
from .test_scan_pr_ci_red_holds import COMMENTS, OTHER_COMMENTS
from .test_scan_pr_unarmed_major import _index
from .world import World

PAGE = SPECS / "scan-decision.md"
ARGV = [sys.executable, "-m", "scan_island.scan.prs.ci_red", REPO]
HEAD = HEADS[3557]
RUNS = f"api.commits.{HEAD}.check-runs@per_page=100.json"
STATUS = f"api.commits.{HEAD}.status.json"
FAILED_LIST = f"run-list.commit.{HEAD}.status-failure.json"
ANY_LIST = f"run-list.commit.{HEAD}.json"
MASTER_LIST = "run-list.branch.master.status-completed.json"
OWN_VIEW = "run-view-44627741717.jobs.json"
MASTER_VIEW = "run-view-51129404310.jobs.json"
ALL = "pr-list-all.json"
RUN_AT = "2026-11-19T22:20:49Z"
FACTS = {"live_worker_pods": 0, "live_workers": [], "session_pods": [], "pr_session_pods": []}
UNIT = "unit ci-red|homelab|pr-3557 goal/3490-scan-island-worlds"
STEP = "OpenTofu formatting"


def _stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(hhmm: str) -> str:
    assert re.fullmatch(r"[0-9]{2}:[0-9]{2}", hhmm), hhmm
    return f"2026-11-10T{hhmm}:00Z"


def base() -> World:
    """#3557 as the worker App's, its head's `ci` check run concluded `failure`."""
    w = World("pr-board")
    w.set(LIST, (_index(3557), "author", "login"), WORKER)
    k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
    w.set(RUNS, ("check_runs", k, "conclusion"), "failure")
    return w


def add_comment(w: World, body: str, created_at: str, user_type: str = "User", association: str | None = None) -> None:
    changes = {("body",): body, ("created_at",): created_at, ("user", "type"): user_type}
    if association is not None:
        changes[("author_association",)] = association
    w.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes=changes)


def fill(w: World, cell: str) -> None:
    """The comments of a cell: `, ` separates them; `stats HH:MM`, `stats ×<k>`, `ARBITRATE: …` by an App at HH:MM, `state-fp:<clause>:<fp>` at HH:MM."""
    cell = cell.replace(" computed with the recorded `started_at`,", "")
    for part in re.split(r"[;,] (?=stats|`|[0-9]{2}:)", cell):
        if part == "none":
            continue
        if re.fullmatch(r"[0-9]{2}:[0-9]{2}", part):
            part = f"stats {part}"
        if m := re.fullmatch(r"stats ([0-9:]+)", part):
            add_comment(w, "Agent run stats", _at(m[1]))
        elif m := re.fullmatch(r"stats ×([0-9]+)", part):
            start = datetime(2026, 11, 10, 8, 0, tzinfo=UTC)
            for i in range(1, int(m[1]) + 1):
                add_comment(w, "Agent run stats", _stamp(start + timedelta(minutes=10 * i)))
        elif m := re.fullmatch(r"`(ARBITRATE: [^`]*)` by an App at ([0-9:]+)", part):
            add_comment(w, m[1], _at(m[2]), "Bot", "NONE")
        elif m := re.fullmatch(r"`state-fp:([a-z-]+):<fp>` at ([0-9:]+)", part):
            add_comment(w, f"🤖 `state-fp:{m[1]}:{FP[0]}`", _at(m[2]))
        else:
            raise AssertionError(part)


FP: list[str] = [""]


def fingerprint(w: World) -> str:
    """#3557's `ci-red` fingerprint under the text the page pins, computed from the world's own answers."""
    folded = [f"{r['name']}={(r['conclusion'] or 'pending').upper()}@{r['started_at'] or ''}" for r in w.get(RUNS, ("check_runs",))]
    folded += [f"{s['context']}={s['state'].upper()}@{s['created_at']}" for s in w.get(STATUS, ("statuses",))]
    reviews = w.get(LIST, (_index(3557), "reviews"))
    verdict = max((r["submittedAt"] for r in reviews if r["author"]["login"] == "homelab-reviewer"), default="")
    state = f"head={HEAD}|review={w.get(LIST, (_index(3557), 'reviewDecision'))}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def expect(r, line: str, code: str) -> None:
    assert r.rc == int(code), r.stdout + r.stderr
    assert not [c for c in r.calls if c["kind"] == "write"]
    if line.strip("`") == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO}#3557 "), r.stderr
    else:
        assert "UNREADABLE" not in r.stderr
        want = "".join(t + "\n" for t in ticks(line))
        assert r.stdout == want.replace("<fp>", FP[0])


# ---- the no-op round -----------------------------------------------------------------------------------------------

NOOP_NAMES, NOOP_ROWS = params(tables(PAGE), "Does a no-op round replace the ci-red entry's unit?")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NOOP_NAMES), [p for p in NOOP_ROWS])
def test_ci_red_noop_round(world, newest_content_commit, comments, expected_line, expected_exit):
    assert world == "pr-board"
    w = base()
    fault_first = "the first without `author_association`" in comments
    comments = comments.replace(", the first without `author_association`", "")
    if newest_content_commit.startswith("the PR view"):
        w.fault(COMMITS.replace(",reviews", ""), "fail")
    else:
        view = "pr-view-3557.commits.json"
        commits = w.get(view, ("commits",))
        for k in range(len(commits)):  # the newest content commit is the cell's: every commit of the view is that old at the newest
            w.set(view, ("commits", k, "committedDate"), ticks(newest_content_commit)[0])
    fill(w, comments)
    if fault_first:
        w.fault(COMMENTS, "absent", field=(0, "author_association"))
    expect(run_entry(w, ARGV, FACTS), expected_line, expected_exit)


# ---- the currency gate ---------------------------------------------------------------------------------------------

CURRENCY_NAMES, CURRENCY_ROWS = params(tables(PAGE), "Does an unchanged state hold a ci-red unit?")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(CURRENCY_NAMES), [p for p in CURRENCY_ROWS])
def test_ci_red_currency(world, ci_started, comments, expected_line, expected_exit):
    assert world == "pr-board"
    w = base()
    FP[0] = fingerprint(w)  # with the recorded `started_at`
    if ci_started != "as recorded":
        assert ci_started == "one hour after the recorded `started_at`", ci_started
        k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
        t = datetime.strptime(w.get(RUNS, ("check_runs", k, "started_at")), "%Y-%m-%dT%H:%M:%SZ")
        w.set(RUNS, ("check_runs", k, "started_at"), _stamp(t + timedelta(hours=1)))
    fill(w, comments)
    expect(run_entry(w, ARGV, FACTS), expected_line, expected_exit)


# ---- the source issue's other pull requests ------------------------------------------------------------------------

SIBLING_NAMES, SIBLING_ROWS = params(tables(PAGE), "Does the bound of the rounds count the source issue's other pull requests?")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(SIBLING_NAMES), [p for p in SIBLING_ROWS])
def test_ci_red_siblings(world, comments, pull_requests_naming_pr3491, expected_line, expected_exit):
    assert world == "pr-board"
    w = base()
    fill(w, comments)
    cell = pull_requests_naming_pr3491
    if cell == "the list read fails":
        w.fault(ALL, "fail")
    else:
        m = re.fullmatch(r"one closed, (?:body `(?P<body>[^`]*)`|head `(?P<head>[^`]*)`, no keyword), stats ×(?P<k>[0-9]+)", cell)
        assert m, cell
        w.add(ALL, (), copy_of=0)
        index = len(w.get(ALL, ())) - 1
        for key, value in (("number", 4001), ("headRefName", m["head"] or "fix/other"), ("body", m["body"] or "")):
            w.set(ALL, (index, key), value)
        # its comments: the one recorded comment of the copied entry, with the body `Agent run stats`, copied to `k`
        w.set(ALL, (index, "comments", 0, "body"), "Agent run stats")
        for _ in range(int(m["k"]) - 1):
            w.add(ALL, (index, "comments"), copy_of=0, changes={("body",): "Agent run stats"})
    expect(run_entry(w, ARGV, FACTS), expected_line, expected_exit)


# ---- the fleet hold ------------------------------------------------------------------------------------------------

FLEET_NAMES, FLEET_ROWS = params(tables(PAGE), "Does a fleet fault hold the ci-red entry's unit?")


def failing_steps(w: World, view: str, name: str) -> None:
    """The job `ci` of the run view `view` carries a failed step `name` (copied from the recorded run's job)."""
    if not w.get(view, ("jobs",)):
        w.add(view, ("jobs",), copy_of=0, source=OWN_VIEW)
    w.set(view, ("jobs", 0, "conclusion"), "failure")
    w.set(view, ("jobs", 0, "steps", 0, "name"), name)
    w.set(view, ("jobs", 0, "steps", 0, "conclusion"), "failure")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(FLEET_NAMES), [p for p in FLEET_ROWS])
def test_ci_red_fleet(world, master_s_newest_ci_run, ci_cause_marker_on_pr3147, comments, expected_line, expected_exit):
    assert world == "pr-board"
    w = base()
    FP[0] = fingerprint(w)
    w.add(FAILED_LIST, (), copy_of=0, source=ANY_LIST)
    w.set(FAILED_LIST, (0, "conclusion"), "failure")
    failing_steps(w, OWN_VIEW, STEP)
    if m := re.fullmatch(r"failed at `ci/([^`]+)`", master_s_newest_ci_run):
        w.set(MASTER_LIST, (0, "conclusion"), "failure")
        failing_steps(w, MASTER_VIEW, m[1])
    elif master_s_newest_ci_run == "succeeded":
        w.set(MASTER_LIST, (0, "conclusion"), "success")
    else:
        assert master_s_newest_ci_run == "the run read fails", master_s_newest_ci_run
        w.fault(MASTER_LIST, "fail")
    if ci_cause_marker_on_pr3147 != "none":
        m = re.fullmatch(r"`class=([a-z]+)`, ([0-9]+) hours? before the run(, by `RasmusSoot` in place of the App)?", ci_cause_marker_on_pr3147)
        assert m, ci_cause_marker_on_pr3147
        run_at = datetime.strptime(RUN_AT, "%Y-%m-%dT%H:%M:%SZ")
        w.set(OTHER_COMMENTS, (0, "body"), f"ci-cause: ci/{STEP} class={m[1]} basis=observed")
        w.set(OTHER_COMMENTS, (0, "created_at"), _stamp(run_at - timedelta(hours=int(m[2]))))
        if not m[3]:
            w.set(OTHER_COMMENTS, (0, "user", "login"), "homelab-agents-1234[bot]")
            w.set(OTHER_COMMENTS, (0, "user", "type"), "Bot")
    fill(w, comments)
    expect(run_entry(w, ARGV, FACTS), expected_line, expected_exit)


def test_the_four_tables_have_their_rows():
    assert [len(NOOP_ROWS), len(CURRENCY_ROWS), len(SIBLING_ROWS), len(FLEET_ROWS)] == [7, 6, 5, 8]
