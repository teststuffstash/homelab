"""The review reflex's pick and dispatch (specs/review-reflex.md SCAN-REFLEX-PICK, goal #3878 child 2), over `pr-board`.

Every row of the two SCAN-REFLEX-PICK tables is one `rule()` case: the description cell is the case id verbatim, every
other header cell a parameter (tests/page.py) decoded HERE into value overrides on the recorded world (tests/world.py).
The component runs as a process against the island's fake `gh`; the case asserts what the legend states for `pick?`
and `dispatch?`, and that the run issued no write.

The page's `#n` names stand for recorded items, in the order a row names them (`#101` → 3557, then `#102`/`#201` → 3147):
every printed number is the recorded item's. The recorded open list's other entries are un-armed (not candidates), and every recorded pull request a row does not
name answers the last-edited read `null` (the recorded item 3557 is itself armed, CHANGES_REQUESTED and edited after its verdict).
The tables of the breaker and re-arm requirements are held for shape only here; their cases are the later children's.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field

import allure
import pytest

from .page import params, table, tables, ticks
from .rules import SPECS, rule
from .world import ISLAND, Run, World

PAGE = SPECS / "review-reflex.md"
COMPONENT = [sys.executable, "-m", "scan_island.review_reflex"]
TABLES = tables(PAGE)
WORLD = "pr-board"
QUESTIONS = [
    "Which PR does the lane review next?",
    "What does the dispatch carry?",
    "Does a picked PR trip a breaker?",
    "Is an un-armed worker PR armed?",
    "Does a verdict GitHub moved to a later commit count?",
]
PICK_Q, DISPATCH_Q = QUESTIONS[:2]
MOVED_Q = QUESTIONS[-1]

_PROBE = World(WORLD)
REPO = _PROBE.provenance["repo"]
ITEMS: list[int] = _PROBE.provenance["items"]
_READS = {tuple(r["argv"]): r["file"] for r in _PROBE.provenance["reads"]}
[LIST] = [f for argv, f in _READS.items() if argv[:2] == ("pr", "list") and "all" not in argv]
SNAP: list[dict] = json.loads((_PROBE.dir / LIST).read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(SNAP)}


def _recorded(file: str) -> object:
    return json.loads((_PROBE.dir / file).read_text("utf-8"))


def probe(n: int) -> str:
    return _READS[("pr", "view", str(n), "--repo", REPO, "--json", "commits,reviews")]


def parents_read(n: int) -> str:
    return _READS[("api", f"repos/{REPO}/pulls/{n}/commits?per_page=100")]


def pull(n: int) -> str:
    return _READS[("api", f"repos/{REPO}/pulls/{n}")]


def last_edited(n: int) -> str:
    return next(f for argv, f in _READS.items() if argv[:2] == ("api", "graphql") and "lastEditedAt" in argv[3] and f"number={n}" in argv)


def edits_read(n: int) -> str:
    return next(f for argv, f in _READS.items() if argv[:2] == ("api", "graphql") and "userContentEdits" in argv[3] and f"number={n}" in argv)


def check_runs(n: int) -> str:
    return _READS[("api", f"repos/{REPO}/commits/{SNAP[INDEX[n]]['headRefOid']}/check-runs?per_page=100")]


def status_read(n: int) -> str:
    return _READS[("api", f"repos/{REPO}/commits/{SNAP[INDEX[n]]['headRefOid']}/status")]


RULES_READ = _READS[("api", f"repos/{REPO}/rules/branches/master")]
BOT = "homelab-reviewer"
ARMED = next(e["autoMergeRequest"] for e in SNAP if e["autoMergeRequest"])
LABEL_ELEMENT = next(label for e in SNAP for label in e["labels"])  # a recorded label element, name overridden
COMMIT = _recorded(probe(ITEMS[0]))["commits"][0]  # type: ignore[index]
PARENT = _recorded(parents_read(ITEMS[0]))[0]["parents"][0]  # type: ignore[index]
REVIEW = next(r for r in _recorded(probe(ITEMS[0]))["reviews"] if r["author"]["login"] == BOT)  # type: ignore[index]
CHECK_RUN = _recorded(check_runs(ITEMS[0]))["check_runs"][0]  # type: ignore[index]
EDIT_NODES = ("data", "repository", "pullRequest", "userContentEdits", "nodes")
EDIT = _recorded(edits_read(ITEMS[0]))["data"]["repository"]["pullRequest"]["userContentEdits"]["nodes"][0]  # type: ignore[index]
T = dt.datetime.fromisoformat(COMMIT["committedDate"])
CREATED = dt.datetime.fromisoformat(min(e["createdAt"] for e in SNAP))
HOUR = dt.timedelta(hours=1)
MERGE_HEADLINE = "Merge branch 'master' into <head>"


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _oid(seed: str) -> str:
    return hashlib.sha1(seed.encode()).hexdigest()  # noqa: S324 — a derived 40-hex value, not a security digest


@dataclass
class C:
    """One commit a cell describes: its element of the PR view, and how many parents the pull-commits read lists for it."""

    view: dict
    parents: int = 1


@dataclass
class Board:
    w: World = field(default_factory=lambda: World(WORLD))
    alias: dict[str, int] = field(default_factory=dict)
    added: list[str] = field(default_factory=list)
    free: list[int] = field(default_factory=lambda: list(ITEMS))
    reviewing: list[str] = field(default_factory=list)

    def n(self, page_n: str) -> int:
        return self.alias[page_n]

    def set(self, page_n: str, key: str, value: object) -> Board:
        self.w.set(LIST, (INDEX[self.n(page_n)], key), value)
        return self

    def add(self, page_n: str, armed: bool = True) -> str:
        """A pull request the row names: the next recorded item, armed, CLEAN, never reviewed, green, not a draft.
        An un-armed one is a recorded item whose entry is un-armed as recorded (an override never makes a field null)."""
        assert page_n not in self.alias, f"{page_n} is named twice"
        pool = [n for n in self.free if armed or SNAP[INDEX[n]]["autoMergeRequest"] is None]
        if not pool:
            raise ValueError(f"{page_n}: the world records per-PR reads for {len(ITEMS)} items only")
        self.free.remove(pool[0])
        self.alias[page_n] = n = pool[0]
        self.added.append(page_n)
        if armed:
            self.set(page_n, "autoMergeRequest", ARMED)
        self.set(page_n, "mergeStateStatus", "CLEAN").set(page_n, "reviewDecision", "")
        for key in ("labels", "reviews", "latestReviews"):
            self.set(page_n, key, [])
        self.w.set(pull(n), ("draft",), False).set(probe(n), ("reviews",), [])
        self.runs(page_n, [_run("ci", "success", T)])
        return page_n

    def runs(self, page_n: str, runs: list[dict]) -> None:
        file = check_runs(self.n(page_n))
        self.w.set(file, ("check_runs",), runs).set(file, ("total_count",), len(runs))

    def oid(self, page_n: str, i: int) -> str:
        """The oid of the i-th commit `commits` puts on the pull request: the first is the recorded one."""
        n = self.n(page_n)
        return _recorded(probe(n))["commits"][0]["oid"] if i == 0 else _oid(f"{n}:{i}")  # type: ignore[index]

    def commits(self, page_n: str, commits: list[C]) -> None:
        """The PR view's commits and the pull-commits element of each: the first keeps its recorded element (one parent)."""
        n = self.n(page_n)
        first = self.oid(page_n, 0)
        assert commits[0].parents == 1
        view = [{**c.view, "oid": self.oid(page_n, i)} for i, c in enumerate(commits)]
        self.w.set(probe(n), ("commits",), view)
        assert first in {e["sha"] for e in _recorded(parents_read(n))}, "the recorded first commit has no recorded element"  # type: ignore[union-attr]
        for v, c in list(zip(view, commits, strict=True))[1:]:
            self.w.add(parents_read(n), (), copy_of=0, changes={("sha",): v["oid"], ("parents",): [PARENT] * c.parents})


def _run(name: str, state: str, at: dt.datetime) -> dict:
    status, conclusion = ("completed", state) if state != "in progress" else ("in_progress", None)
    return {**CHECK_RUN, "name": name, "status": status, "conclusion": conclusion, "started_at": _iso(at), "completed_at": _iso(at + HOUR)}


def content_commit(at: dt.datetime) -> C:
    return C({**COMMIT, "committedDate": _iso(at)})


def merge_commit(at: dt.datetime, headline: str, parents: int) -> C:
    """A commit headed `headline` with `parents` parents: two or more is a merge commit, one is content."""
    return C({**COMMIT, "messageHeadline": headline, "committedDate": _iso(at)}, parents)


# ── the decoders: one cell → overrides on the board ───────────────────────────────────────────────


def open_prs(b: Board, cell: str) -> None:
    """`#101` → master; `#201` → `goal/x` … each optionally `, created HH:MM`, `, named in `--reviewing``, `, not armed`, `, a draft`, `, labelled `agent/blocked``."""
    day = CREATED.replace(minute=0, second=0, microsecond=0)
    for i, part in enumerate(cell.split("; ")):
        m = re.fullmatch(r"`(#\d+)` → (?:`([\w/.-]+)`|([\w/.-]+))((?:, (?:created \d\d:00|named in `--reviewing`|not armed|a draft|labelled `[\w/-]+`))*)", part)
        if not m:
            raise ValueError(f"open-PRs cell {part!r}: no decoder")
        pr = b.add(m[1], armed="not armed" not in m[4])
        b.set(pr, "baseRefName", m[2] or m[3]).set(pr, "createdAt", _iso(CREATED + (i + 1) * HOUR))
        for opt in m[4].split(", ")[1:]:
            if opt.startswith("created "):
                b.set(pr, "createdAt", _iso(day.replace(hour=int(opt[8:10]))))
            elif opt.startswith("labelled "):
                b.set(pr, "labels", [{**LABEL_ELEMENT, "name": opt[10:-1]}])
            elif opt == "a draft":
                b.w.set(pull(b.n(pr)), ("draft",), True)
            elif opt != "not armed":
                b.reviewing.append(pr)


def set_merge_state(b: Board, cell: str) -> None:
    for pr in b.added:
        b.set(pr, "mergeStateStatus", cell)


def set_status(b: Board, page_n: str, context: str, state: str) -> None:
    file = status_read(b.n(page_n))
    [k] = [i for i, s in enumerate(b.w.get(file, ("statuses",))) if s["context"] == context]
    b.w.set(file, ("statuses", k, "state"), state)


def set_checks(b: Board, cell: str) -> None:
    for pr in b.added:
        ci = _run("ci", "success", T)
        if cell == "green":
            continue
        if cell == "the required context `ci` has no run at head":
            b.runs(pr, [])
        elif cell == "`ci`: one run, CANCELLED":
            b.runs(pr, [_run("ci", "cancelled", T)])
        elif cell == "`ci`: one run CANCELLED, another run of `ci` SUCCESS":
            b.runs(pr, [_run("ci", "cancelled", T), {**ci, "started_at": _iso(T + 2 * HOUR)}])
        elif m := re.fullmatch(r"`ci`: one run, (FAILURE|NEUTRAL|SKIPPED|in progress)", cell):
            b.runs(pr, [_run("ci", m[1] if m[1] == "in progress" else m[1].lower(), T)])
        elif cell == "the commit status `iac-sentinel` is FAILURE":
            set_status(b, pr, "iac-sentinel", "failure")
        else:
            raise ValueError(f"checks cell {cell!r}: no decoder")


def review_and_commits(b: Board, review_cell: str, commits_cell: str) -> None:
    for pr in b.added:
        if review_cell == "never reviewed":
            assert commits_cell == "—", commits_cell
            continue
        if review_cell == "another reviewer's APPROVED, and the review decision is APPROVED":
            assert commits_cell == "none", commits_cell
            other = {**REVIEW, "author": {**REVIEW["author"], "login": "another-reviewer"}, "state": "APPROVED"}
            verdict = {**other, "submittedAt": _iso(T + HOUR), "commit": {"oid": b.oid(pr, 0)}}
            b.set(pr, "reviewDecision", "APPROVED").w.set(probe(b.n(pr)), ("reviews",), [verdict])
            b.commits(pr, [content_commit(T)])
            continue
        if review_cell != "the reviewer bot's CHANGES_REQUESTED":
            raise ValueError(f"review cell {review_cell!r}: no decoder")
        # shown on the newest commit made before it: the first, at T
        verdict = {**REVIEW, "state": "CHANGES_REQUESTED", "submittedAt": _iso(T + HOUR), "commit": {"oid": b.oid(pr, 0)}}
        b.set(pr, "reviewDecision", "CHANGES_REQUESTED").w.set(probe(b.n(pr)), ("reviews",), [verdict])
        commits = [content_commit(T)]
        if commits_cell == "one commit with two parents":
            commits.append(merge_commit(T + 2 * HOUR, "Merge pull request #1 from x/y", 2))
        elif m := re.fullmatch(r"one commit with one parent(?:, headline `([^`]+)`)?", commits_cell):
            commits.append(merge_commit(T + 2 * HOUR, m[1] or "Fix the thing", 1))
        elif commits_cell != "none":
            raise ValueError(f"commits cell {commits_cell!r}: no decoder")
        b.commits(pr, commits)


def set_body_edit(b: Board, cell: str) -> None:
    """`after`/`before` the newest verdict's `submittedAt` (T + 1h), or `never` (null); `—` leaves the read unserved-as-recorded."""
    if cell == "—":
        return
    at = {"after": _iso(T + 2 * HOUR), "before": _iso(T), "never": None}
    if cell not in at:
        raise ValueError(f"body edit cell {cell!r}: no decoder")
    for pr in b.added:
        b.w.set(last_edited(b.n(pr)), ("data", "repository", "pullRequest", "lastEditedAt"), at[cell])


SHOWN_ON = {"the older commit": 0, "the commit with one parent": 1, "the commit with two parents": 2}


def moved_verdict(b: Board, review_cell: str, commits_cell: str, shown_cell: str) -> None:
    """One bot verdict at T + 1h on `#101`: a commit at T before it, the cell's commits after it, and the one it is shown on."""
    states = {"the reviewer bot's APPROVED": ("APPROVED", "REVIEW_REQUIRED"), "the reviewer bot's CHANGES_REQUESTED": ("CHANGES_REQUESTED",) * 2}
    since = {
        "one commit with one parent": [content_commit(T + 2 * HOUR)],
        "one commit with one parent, then one commit with two parents": [
            content_commit(T + 2 * HOUR), merge_commit(T + 3 * HOUR, "Merge pull request #1 from x/y", 2),
        ],
    }
    if review_cell not in states or commits_cell not in since or shown_cell not in SHOWN_ON:
        raise ValueError(f"cells {review_cell!r}, {commits_cell!r}, {shown_cell!r}: no decoder")
    state, decision = states[review_cell]
    commits = [content_commit(T), *since[commits_cell]]
    assert SHOWN_ON[shown_cell] < len(commits), shown_cell
    for pr in b.added:
        b.commits(pr, commits)
        verdict = {**REVIEW, "state": state, "submittedAt": _iso(T + HOUR), "commit": {"oid": b.oid(pr, SHOWN_ON[shown_cell])}}
        b.set(pr, "reviewDecision", decision).w.set(probe(b.n(pr)), ("reviews",), [verdict])


def inject_fault(b: Board, cell: str) -> None:
    if cell == "`#101`'s last-edited call exits 1":
        for pr in b.added:
            b.w.fault(last_edited(b.n(pr)), "fail")
        return
    if cell == "—":
        return
    if cell == "the read of the default branch's rules exits 1":
        b.w.fault(RULES_READ, "fail")
        return
    m = re.fullmatch(r"the open list's entry for `(#\d+)` has no `(\w+)` field", cell)
    if not m:
        raise ValueError(f"fault cell {cell!r}: no decoder")
    b.w.fault(LIST, "absent", field=(INDEX[b.n(m[1])], m[2]))


def run_component(b: Board, *argv: str) -> Run:
    for n in ITEMS:  # a recorded pull request the case does not name answers the last-edited read null
        if n not in b.alias.values():
            b.w.set(last_edited(n), ("data", "repository", "pullRequest", "lastEditedAt"), None)
    args = list(argv)
    if b.reviewing:
        args += ["--reviewing", ",".join(str(b.n(p)) for p in b.reviewing)]
    return b.w.run([*COMPONENT, REPO, *args])


# ── the cases ─────────────────────────────────────────────────────────────────────────────────────

PICK_NAMES, PICK_PARAMS = params(TABLES, PICK_Q)
DISPATCH_NAMES, DISPATCH_PARAMS = params(TABLES, DISPATCH_Q)
MOVED_NAMES, MOVED_PARAMS = params(TABLES, MOVED_Q)


def _lines(run: Run, kind: str) -> list[str]:
    return [line for line in run.stdout.splitlines() if line.split(" ", 1)[0] == kind]


def assert_pick(b: Board, run: Run, expected_pick: str) -> None:
    """What the legend states for `pick?`, and no write."""
    assert not [c for c in run.calls if c["kind"] == "write"], "the reflex issued a write"
    picks, dispatches = _lines(run, "pick"), _lines(run, "dispatch")
    if expected_pick == "unreadable":
        assert (picks, dispatches, run.rc) == ([], [], 4), run.stdout
        assert len(run.stderr.strip().splitlines()) == 1, run.stderr
        return
    assert run.rc == 0, run.stderr
    wanted = [b.n(p) for p in ticks(expected_pick)] if not expected_pick.startswith("none") else []
    if expected_pick.endswith("(warning)"):
        assert len(run.stderr.strip().splitlines()) == 1, run.stderr
    got = [int(re.fullmatch(rf"pick {re.escape(REPO)} #(\d+) base=\S+", line)[1]) for line in picks]  # type: ignore[index]
    assert got == wanted, run.stdout  # the cell's order is the lane order
    bases = [line.rsplit("base=", 1)[1] for line in picks]
    assert bases == sorted(bases), "lanes are printed in lane order (by base name)"
    # one dispatch line directly after each pick line, naming the same PR
    lines = run.stdout.splitlines()
    assert len(lines) == 2 * len(wanted), run.stdout
    for i, n in enumerate(got):
        assert lines[2 * i + 1].startswith(f"dispatch {REPO} {n}"), run.stdout
    assert dispatches == lines[1::2]


@rule("SCAN-REFLEX-PICK")
@allure.feature("review reflex")
@pytest.mark.parametrize(PICK_NAMES, PICK_PARAMS)
def test_which_pr_does_the_lane_review_next(
    world, open_prs_number_base_created, merge_state, checks_at_head, review, commits_since_the_newest_verdict, body_edit, fault, expected_pick
) -> None:
    with allure.step(f"given {WORLD} with {open_prs_number_base_created}; {merge_state}; checks {checks_at_head}; {review}"):
        assert world == WORLD
        b = Board()
        open_prs(b, open_prs_number_base_created)
        set_merge_state(b, merge_state)
        set_checks(b, checks_at_head)
        review_and_commits(b, review, commits_since_the_newest_verdict)
        set_body_edit(b, body_edit)
        inject_fault(b, fault)
    with allure.step("when the reflex runs for the repo"):
        run = run_component(b)
    with allure.step(f"then the pick is {expected_pick}"):
        assert_pick(b, run, expected_pick)


@rule("SCAN-REFLEX-PICK")
@allure.feature("review reflex")
@pytest.mark.parametrize(MOVED_NAMES, MOVED_PARAMS)
def test_does_a_verdict_github_moved_to_a_later_commit_count(
    world, review, commits_since_the_newest_verdict, shown_on, body_edit, expected_pick
) -> None:
    with allure.step(f"given {WORLD} with `#101` → master; {review} shown on {shown_on}; since it {commits_since_the_newest_verdict}"):
        assert world == WORLD
        b = Board()
        b.add("#101")
        b.set("#101", "baseRefName", "master")
        moved_verdict(b, review, commits_since_the_newest_verdict, shown_on)
        set_body_edit(b, body_edit)
    with allure.step("when the reflex runs for the repo"):
        run = run_component(b)
    with allure.step(f"then the pick is {expected_pick}"):
        assert_pick(b, run, expected_pick)


def test_a_review_without_the_key_commit_makes_the_probe_unreadable_for_the_pick():
    b = Board()
    pr = b.add("#101")
    b.w.set(probe(b.n(pr)), ("reviews",), [REVIEW])
    b.w.fault(probe(b.n(pr)), "absent", field=("reviews", 0, "commit"))
    run = run_component(b)
    assert (run.rc, _lines(run, "pick"), _lines(run, "dispatch")) == (0, [], []), run.stderr
    assert f"#{b.n(pr)} read unreadable" in run.stderr


@rule("SCAN-REFLEX-PICK")
@allure.feature("review reflex")
@pytest.mark.parametrize(DISPATCH_NAMES, DISPATCH_PARAMS)
def test_what_does_the_dispatch_carry(world, head_branch, base, expected_dispatch) -> None:
    with allure.step(f"given {WORLD} with `#101` headed {head_branch}, based on {base}, armed, green, never reviewed"):
        assert world == WORLD
        b = Board()
        pr = b.add("#101")
        b.set(pr, "baseRefName", base.strip("`")).set(pr, "headRefName", ticks(head_branch)[0])
    with allure.step("when the reflex runs for the repo"):
        run = run_component(b)
    with allure.step(f"then the lines are `pick …` and `dispatch {expected_dispatch}`"):
        assert run.rc == 0, run.stderr
        assert not [c for c in run.calls if c["kind"] == "write"]
        [argv] = [c for c in ticks(expected_dispatch) if "<pr>" in c]
        n = b.n(pr)
        assert run.stdout.splitlines() == [f"pick {REPO} #{n} base={base.strip('`')}", "dispatch " + argv.replace("<owner/repo>", REPO).replace("<pr>", str(n))]
        assert "model" not in run.stdout.lower()
        if "no rubric" in expected_dispatch:
            assert "--rubric" not in run.stdout


# ── the shape of the other requirements' tables (their cases are the later children's) ────────────


def test_the_reflex_tables_name_their_world_in_every_row():
    found = {q: (h, rows) for q, h, rows in TABLES if q in QUESTIONS}
    assert sorted(found) == sorted(QUESTIONS)
    for question, (header, rows) in found.items():
        assert header[0] == "description", question
        assert "world" in header and rows, question
        at = header.index("world")
        assert {r[at] for r in rows} == {"pr-board"}, question


def test_the_pick_tables_are_held_by_the_parameter_names_of_this_file():
    # the argnames of the page's header cells are this file's parameters (CONVENTIONS § The intent column)
    assert PICK_NAMES == [
        "world", "open_prs_number_base_created", "merge_state", "checks_at_head", "review",
        "commits_since_the_newest_verdict", "body_edit", "fault", "expected_pick",
    ]
    assert table(TABLES, DISPATCH_Q)[0][0] == "description" and ISLAND.name == "scan"
