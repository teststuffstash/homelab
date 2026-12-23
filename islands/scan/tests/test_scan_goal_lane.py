"""SCAN-CLAUSE-GOAL (specs/scan-decision.md): the Goal issue's own units — `goal-decompose` and the checkpoint triggers (a), (c), (e).

One case per row of the two tables, id = the description cell verbatim; every other header cell is a parameter read through
tests/page.py and decoded HERE into value overrides on the recorded world the row names. The goal entry runs as a process:
`python -m scan_island.scan.clauses.goal_lane teststuffstash/homelab`.

`goal-tree` rows (`#### Does the Goal's tree wake its checkpoint?`; the table's `open-pre` rows are the old member's and are not run here):
the recorded Goal is #4884, its members #4888 (open, `agent/in-progress`), #4889 and #4890 (open, `agent/queued`); "the tree" closes
#4889 and #4890 beside a `post-launch:` bucket and leaves the counted open member #4888 for the rows that name one, which is
closed in the rows that do not. Every other open Goal of the recorded list reads as `task/build` (the entry reads the tree of one Goal).
`issue-board` rows (`#### Does a queued Goal decompose?`): #3461 is added to the open list as a queued Goal.
`goal-tree` rows of `#### When is a Goal assembly-complete?` (the goal entry on the Goal's `Base:`, whose merged list is recorded) and of
`#### What does the midpoint stage write?` (`python -m scan_island.scan.clauses.goal_midpoint`, standard input from the row).
"""

from __future__ import annotations

import hashlib
import re
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
TREE_WORLD = "goal-tree"
BOARD_WORLD = "issue-board"
REPO = World(TREE_WORLD).provenance["repo"]
COMPONENT = [sys.executable, "-m", "scan_island.scan.clauses.goal_lane", REPO]
G = 4884
COUNTED, QUEUED_MEMBER, THEME = 4888, 4889, 4890
LIST, TREE, COMMENTS, GOAL_READ, THEME_READ = (
    "issue-list.json",
    "issue-list.all.json",
    f"api.issues.{G}.comments@per_page=100.json",
    f"api.issues.{G}.json",
    f"api.issues.{THEME}.json",
)
COMMENT_SOURCE = 2  # a recorded prose comment, the element a derived marker comment is copied from
STORE = 1  # the recorded findings store comment
ISSUE_URL = f"https://github.com/{REPO}/issues/"
BUILT_BRANCH, EMPTY_BRANCH = "goal/4884-scan-goal-lane", "goal/4884-x"  # the two recorded merged lists: one assembly pull request (#4940), none
MERGED = {b: f"pr-list.head.{b.replace('/', '.')}.merged.json" for b in (BUILT_BRANCH, EMPTY_BRANCH)}


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def only_goal(w: World, keep: int) -> None:
    """Every other open Goal of the recorded list is a `task/build` issue: the entry reads one Goal's tree."""
    for i, e in enumerate(w.get(LIST, ())):
        names = [x["name"] for x in e["labels"]]
        if "task/goal" in names and e["number"] != keep:
            w.set(LIST, (i, "labels"), labelled(e, ["task/build" if x == "task/goal" else x for x in names]))


# ── the Goal's tree ──────────────────────────────────────────────────────────────────────────────────


class Tree:
    """The world's tree list as a case builds it: members by number, derived elements appended as copies of recorded ones."""

    def __init__(self, w: World) -> None:
        self.w = w
        self.index = {e["number"]: i for i, e in enumerate(w.get(TREE, ()))}
        self.source = self.index[QUEUED_MEMBER]

    def state(self, n: int, state: str) -> None:
        self.w.set(TREE, (self.index[n], "state"), state)

    def add(self, n: int, title: str, state: str, parent: int = G, labels: list[str] | None = None) -> None:
        entry = self.w.get(TREE, (self.source,))
        changes = {("number",): n, ("title",): title, ("state",): state, ("parent", "number"): parent, ("parent", "url"): f"{ISSUE_URL}{parent}"}
        changes[("labels",)] = labelled(entry, labels) if labels else []
        self.w.add(TREE, (), copy_of=self.source, changes=changes)
        self.index[n] = len(self.index)

    def the_tree(self, counted_open: bool) -> None:
        """Every member closed (the counted open member #4888 stays open when the row names one) plus the `post-launch:` bucket."""
        self.state(QUEUED_MEMBER, "CLOSED")
        self.state(THEME, "CLOSED")
        if not counted_open:
            self.state(COUNTED, "CLOSED")
        self.add(9000, "post-launch: later work", "OPEN")


def findings(w: World, cell: str) -> int:
    """`6 total, 1 dispositioned` → the store comment; the number of undispositioned findings."""
    if cell == "—":
        return 0
    total, done = (int(x) for x in re.fullmatch(r"(\d+) total, (\d+) dispositioned", cell).groups())
    body = f"<!-- goal-findings v1 -->\ndispositioned-through: {done}\nburn-down: 0 open / 3 closed of 3 descendants\n"
    body += "".join(f"{i}. origin=#{COUNTED} surface=islands/scan class=child — finding {i}\n" for i in range(1, total + 1))
    w.set(COMMENTS, (STORE, "body"), body)
    return total - done


def members_hash(numbers: list[int]) -> str:
    return hashlib.sha256(("members=" + ",".join(str(n) for n in sorted(numbers))).encode()).hexdigest()[:12]


def marker_comment(w: World, numbers: list[int]) -> str:
    digest = members_hash(numbers)
    w.add(
        COMMENTS,
        (),
        copy_of=COMMENT_SOURCE,
        changes={
            ("body",): f"🤖 `state-fp:goal-checkpoint-c:{digest}` — deterministic scan dispatching a `goal-checkpoint` for Goal #{G} (trigger c)",
            ("id",): 7999999999,
            ("created_at",): "2026-12-22T19:00:00Z",
        },
    )
    return digest


def decode_members(w: World, cell: str) -> dict:
    """The `members` cell → the tree on the world; returns what the row's expectation needs (the marker hash, the theme)."""
    out: dict = {}
    tree = Tree(w)
    if cell.startswith("the Goal's tree read fails"):
        w.fault(TREE, "fail", occurrence=None)
        return out
    if cell.startswith("the Goal reads `Base: master`; "):
        body = w.get(GOAL_READ, ("body",))
        w.set(GOAL_READ, ("body",), re.sub(r"(?m)^Base:.*$", "Base: master", body))
        out["base"] = "master"
        cell = cell.removeprefix("the Goal reads `Base: master`; ")
    if "`theme:` member" in cell:
        tree.the_tree(counted_open=False)
        tree.state(THEME, "OPEN")
        w.set(TREE, (tree.index[THEME], "title"), "theme: the scan lane")
        tree.add(9100, "a descendant of the theme", "CLOSED", parent=THEME)
        w.set(THEME_READ, ("body",), re.sub(r"(?m)^Base:.*$", f"Base: goal/{G}-x", w.get(THEME_READ, ("body",))))
        out["theme"] = THEME
        if cell.endswith("the Goal's comments read fails"):
            w.fault(COMMENTS, "fail", occurrence=None)
        return out
    counted = "one counted open member" in cell
    tree.the_tree(counted_open=counted)
    unruled = [9001, 9002] if "two open members, unruled and unlabelled" in cell else [9001] if "one open member, unruled and unlabelled" in cell else []
    for n in unruled:
        tree.add(n, f"an unruled member {n}", "OPEN")
    if "the Goal carries `state-fp:goal-checkpoint-c:<hash>` for that one member" in cell:
        out["hash"] = marker_comment(w, unruled)
    elif "for the first of them only" in cell:
        out["hash"] = marker_comment(w, unruled[:1])
    elif cell not in ("the tree", "the tree plus one counted open member", "the tree plus one open member, unruled and unlabelled"):
        raise ValueError(f"members cell {cell!r}: no decoder")
    return out


def set_base(w: World, base: str) -> None:
    """The Goal's issue read declares `Base: <base>`."""
    w.set(GOAL_READ, ("body",), re.sub(r"(?m)^Base:.*$", f"Base: {base}", w.get(GOAL_READ, ("body",))))


def lines(text: str) -> list[str]:
    return text.splitlines()


GOAL_ARGS, GOAL_ROWS = params(TABLES, "Does the Goal's tree wake its checkpoint?")
GOAL_ROWS = [r for r in GOAL_ROWS if r.values[0] == TREE_WORLD]


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(GOAL_ARGS, GOAL_ROWS)
def test_does_the_goals_tree_wake_its_checkpoint(world, members, findings_store, queued, expected_expect):
    assert world == TREE_WORLD and queued == "—"
    w = World(TREE_WORLD)
    only_goal(w, G)
    row = decode_members(w, members)
    findings(w, findings_store)
    if "base" not in row:  # the legend: a branch whose merged pull request list is recorded and empty
        set_base(w, EMPTY_BRANCH)
    base = row.get("base") or EMPTY_BRANCH
    run = w.run(COMPONENT)
    assert run.rc == 0, run.stderr
    assert "UNREADABLE" not in run.stderr, run.stderr
    out, err = lines(run.stdout), lines(run.stderr)
    expected = [t.replace("<g>", str(G)).replace("<b>", base).replace("<t>", str(THEME)).replace("<hash>", row.get("hash", "")) for t in ticks(expected_expect)]
    unit = next((t for t in expected if t.startswith("unit ")), None)
    if unit is None and expected_expect.startswith("one unit line"):
        unit, expected = f"unit goal-checkpoint|homelab|issue-{G} {base}", ["", *expected]
    if unit is None:
        assert not [x for x in out if x.startswith("unit ")], out
        held = [t for t in expected if t.startswith("report ")]
        assert out == held, out
    else:
        reasons = expected[1]
        total = int(findings_store.split()[0]) if findings_store != "—" else 0
        done = int(re.search(r"(\d+) dispositioned", findings_store).group(1)) if findings_store != "—" else 0
        assert out == [unit, f"report goal-checkpoint-due {REPO}#{G} {reasons}; store {total} total / {done} dispositioned"], out
    if "three warning lines" in expected_expect:
        assert len(err) == 3 and all(x.startswith("warning:") for x in err), err
        assert [t for t in "ace" if sum(f"({t})" in x for x in err) == 1] == ["a", "c", "e"], err
    elif "one warning line" in expected_expect:
        assert len(err) == 1 and err[0].startswith("warning:"), err
    else:
        assert err == [], err


# ── the queued Goal ──────────────────────────────────────────────────────────────────────────────────

BOARD = World(BOARD_WORLD)
BOARD_LIST = BOARD.get(LIST, ())
SOURCE = next(i for i, e in enumerate(BOARD_LIST) if e["number"] == 3887)
QUEUED_GOAL = 3461
EVENTS = f"api.issues.{QUEUED_GOAL}.events@per_page=100.json"


def body_of(block: list[str]) -> str:
    return "".join(f"{line}\n" for line in ["---", "Touches: islands/scan/x", *block, "---"])


DECOMPOSE_ARGS, DECOMPOSE_ROWS = params(TABLES, "Does a queued Goal decompose?")


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(DECOMPOSE_ARGS, DECOMPOSE_ROWS)
def test_does_a_queued_goal_decompose(world, queued_goal, who_applied_agent_queued, expected_expect):
    assert world == BOARD_WORLD
    w = World(BOARD_WORLD)
    only_goal(w, 0)
    entry = BOARD_LIST[SOURCE]
    block = ticks(queued_goal)
    w.add(
        LIST,
        (),
        copy_of=SOURCE,
        changes={
            ("number",): QUEUED_GOAL,
            ("title",): "Goal: a queued Goal",
            ("labels",): labelled(entry, ["task/goal", "agent/queued"]),
            ("body",): body_of(block),
        },
    )
    events = w.get(EVENTS, ())
    queued_event = max(i for i, e in enumerate(events) if e["event"] == "labeled" and (e.get("label") or {}).get("name") == "agent/queued")
    assert events[queued_event]["actor"]["type"] == "User"  # as recorded
    if who_applied_agent_queued == "a `Bot`":
        w.set(EVENTS, (queued_event, "actor", "type"), "Bot")
    elif who_applied_agent_queued == "the events read fails":
        w.fault(EVENTS, "fail", occurrence=None)
    else:
        assert who_applied_agent_queued == "as recorded"
    run = w.run(COMPONENT)
    assert run.rc == 0, run.stderr
    assert run.stderr == ""
    out = lines(run.stdout)
    if expected_expect.startswith("`unit "):
        assert out == ticks(expected_expect), out
    else:
        assert not [x for x in out if x.startswith("unit ")], out
        [refusal] = out
        assert refusal.startswith(f"report goal-decompose-refused {REPO}#{QUEUED_GOAL} "), refusal
        if "no `Base:` line" in queued_goal:
            assert "`Base: master`" in refusal and "`Base: goal/<branch>`" in refusal
        else:
            assert "breaker #1" in refusal


def test_a_queued_issue_of_class_goal_gets_no_line_from_the_queued_clauses_entry(tmp_path):
    """The goal entry decides a queued issue of class `goal`; the queued clause's entry leaves it out (the other queued issues stay its own)."""
    w = World(BOARD_WORLD)
    w.set("api.issues.3887.json", ("body",), body_of(["Class: goal", "Base: master"]))
    w.set("api.issues.3887.json", ("parent_issue_url",), None)
    w.set("api.issues.3887.json", ("issue_dependencies_summary", "total_blocked_by"), 0)
    for n in (3877, 3882, 3883, 3885):
        i = next(i for i, e in enumerate(BOARD_LIST) if e["number"] == n)
        w.set(LIST, (i, "labels"), labelled(BOARD_LIST[i], ["agent/blocked"]))
    facts = tmp_path / "facts.json"
    facts.write_text('{"live_workers": [], "session_pods": []}')
    run = w.run([sys.executable, "-m", "scan_island.scan.clauses.queued_dispatch", REPO, "--facts", str(facts)])
    assert run.rc == 0, run.stderr
    assert run.stdout == ""


# ── the assembled Goal ───────────────────────────────────────────────────────────────────────────────

MIDPOINT = [sys.executable, "-m", "scan_island.scan.clauses.goal_midpoint", REPO]
ASSEMBLY_PR = 4940
TRAILER = f"Assembly-for: #{G}"


def with_label(w: World, name: str) -> None:
    """The Goal's entry of the open list carries `name` beside `task/goal`: a copy of a recorded `goal/post-launch` label, its name replaced."""
    template = next(x for e in w.get(LIST, ()) for x in e["labels"] if x["name"] == "goal/post-launch")
    entry = next(i for i, e in enumerate(w.get(LIST, ())) if e["number"] == G)
    w.set(LIST, (entry, "labels"), [*w.get(LIST, (entry, "labels")), {**template, "name": name}])


def merged_reads(argvs: list[list[str]]) -> list[list[str]]:
    return [a for a in argvs if a[:2] == ["pr", "list"] and "merged" in a]


ASSEMBLED_ARGS, ASSEMBLED_ROWS = params(TABLES, "When is a Goal assembly-complete?")


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(ASSEMBLED_ARGS, ASSEMBLED_ROWS)
def test_when_is_a_goal_assembly_complete(world, goal_s_base, members, findings_store, verdict_or_midpoint_label, merged_pull_request, expected_lines, expected_warnings):
    assert world == TREE_WORLD
    [base] = ticks(goal_s_base)
    w = World(TREE_WORLD)
    only_goal(w, G)
    decode_members(w, members)
    findings(w, findings_store)
    set_base(w, base)
    if verdict_or_midpoint_label != "none":
        [label] = ticks(verdict_or_midpoint_label)
        with_label(w, label)
    if merged_pull_request == "read fails":
        w.fault(MERGED[base], "fail", occurrence=None)
    elif merged_pull_request == f"#{ASSEMBLY_PR}, no trailer":
        body = w.get(MERGED[base], (0, "body"))
        assert TRAILER in body
        w.set(MERGED[base], (0, "body"), "\n".join(x for x in body.splitlines() if x != TRAILER))
    else:
        assert merged_pull_request in (f"#{ASSEMBLY_PR}", "none", "—")
    run = w.run(COMPONENT)
    assert run.rc == 0, run.stderr
    held = int(findings_store.split()[2]) if findings_store != "—" else 0
    names = {"complete": f"report goal-assembly-complete {REPO}#{G} pr={ASSEMBLY_PR}", "unit": f"unit goal-checkpoint|homelab|issue-{G} {base}"}
    expected: list[str] = []
    for t in ticks(expected_lines):
        if t.startswith("due("):
            expected.append(f"report goal-checkpoint-due {REPO}#{G} {t.removeprefix('due(').removesuffix(')')}; store 6 total / {held} dispositioned")
        else:
            expected.append(names.get(t) or t.replace("<r>", REPO).replace("<g>", str(G)))
    assert sorted(run.stdout.splitlines()) == sorted(expected), run.stdout
    err = run.stderr.splitlines()
    assert len(err) == int(expected_warnings) and all(x.startswith("warning:") for x in err), err
    assert (len(merged_reads(run.argvs)) == 0) == (merged_pull_request == "—"), run.argvs  # a row of no merged read makes none
    assert not [c for c in run.calls if c["kind"] == "write"]


# ── the midpoint stage ───────────────────────────────────────────────────────────────────────────────

MIDPOINT_ARGS, MIDPOINT_ROWS = params(TABLES, "What does the midpoint stage write?")


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(MIDPOINT_ARGS, MIDPOINT_ROWS)
def test_what_the_midpoint_stage_writes(world, standard_input, fault, expected_writes, expected_lines, expected_warnings):
    assert world == TREE_WORLD
    w = World(TREE_WORLD)
    if fault == "the label add":
        w.fault("add-labels", "fail", occurrence=None)
    elif fault == "the comment create":
        w.fault("create-comment", "status", occurrence=None, status=403)
    else:
        assert fault == "none"
    [line] = ticks(standard_input)
    run = w.run(MIDPOINT, stdin=line.replace("<r>", REPO) + "\n")
    assert run.rc == 0, run.stderr
    issued = []
    for c in (c for c in run.calls if c["kind"] == "write"):
        argv = c["argv"]
        assert argv[:3] == ["api", "-X", "POST"] and argv[3].startswith(f"repos/{REPO}/issues/{G}/"), argv
        if c["op"] == "add-labels":
            assert argv[4:] == ["-f", "labels[]=goal/post-launch"], argv
            issued.append("label")
        else:
            assert c["op"] == "create-comment", c
            [field] = [a for a in argv[4:] if a.startswith("body=")]
            issued.append("comment(" + field.removeprefix("body=").splitlines()[0].removeprefix("🤖 **assembly-complete** — ") + ")")
            assert field.startswith("body=🤖 **assembly-complete** — assembly PR #"), field
    assert issued == ([] if expected_writes == "none" else expected_writes.split("; ")), issued
    assert run.stdout.splitlines() == [t.replace("<r>", REPO) for t in ticks(expected_lines)]
    err = run.stderr.splitlines()
    assert len(err) == int(expected_warnings) and all(x.startswith("warning:") for x in err), err


# ── a ruled Goal ─────────────────────────────────────────────────────────────────────────────────────

EVENTS_READ = f"api.issues.{G}.events@per_page=100.json"
SUBS = f"api.issues.{G}.sub_issues@per_page=100.json"
BUCKET = 4906
OPENED_BELOW = 5001
OTHER_REPO = "teststuffstash/agent-runtime"
RECORDED_SUB = 0  # a recorded element of the Goal's sub-issues without sub-issues: the template of an element a row adds


def subs_argv(n: int) -> list[str]:
    return ["api", f"repos/{REPO}/issues/{n}/sub_issues?per_page=100"]


def decode_tree(w: World, cell: str) -> None:
    """The `tree` cell of the ruled-Goal table as overrides on the sub-issues reads of the world."""
    index = {e["number"]: i for i, e in enumerate(w.get(SUBS, ()))}
    if cell in ("as recorded", "—"):
        return
    if cell == "#4906 is closed":
        w.set(SUBS, (index[BUCKET], "state"), "closed")
    elif cell == "#4890 is open":
        w.set(SUBS, (index[THEME], "state"), "open")
    elif cell.startswith("#4906's title is "):
        w.set(SUBS, (index[BUCKET], "title"), ticks(cell)[0])
    elif cell == "#4906's `user.type` is `User`":
        w.set(SUBS, (index[BUCKET], "user", "type"), "User")
    elif m := re.fullmatch(r"an open (?:`([\w/-]+)#(\d+)`|#(\d+)) below #(\d+)", cell):
        repo, n = (m[1], int(m[2])) if m[1] else (REPO, int(m[3]))
        parent = int(m[4])
        element = {**w.get(SUBS, (RECORDED_SUB,)), "number": n, "state": "open", "repository_url": f"https://api.github.com/repos/{repo}"}
        if parent == G:
            w.add(SUBS, (), copy_of=RECORDED_SUB, changes={(k,): v for k, v in element.items() if k in ("number", "state", "repository_url")})
            return
        w.set(SUBS, (index[parent], "sub_issues_summary", "total"), 1)  # the parent's summary counts the one it holds
        w.copy_read(SUBS, subs_argv(parent), f"api.issues.{parent}.sub_issues@per_page=100.json", answer=[element])
    else:
        raise ValueError(f"tree cell {cell!r}: no decoder")


def ruled_world(labels: str, applied_by: str, authority: str, tree: str, fault: str) -> World:
    w = World(TREE_WORLD)
    only_goal(w, G)
    findings(w, "6 total, 1 dispositioned")
    for name in ["goal/post-launch", *ticks(labels)]:
        with_label(w, name)
    body = w.get(GOAL_READ, ("body",))
    if authority == "none":
        body = "".join(x for x in body.splitlines(True) if not x.startswith("Verdict-authority:"))
    elif authority not in ("`human`", "—"):
        body = re.sub(r"(?m)^Verdict-authority:.*$", f"Verdict-authority: {ticks(authority)[0]}", body)
    w.set(GOAL_READ, ("body",), body)
    if applied_by.startswith("`") and "goal/validated" in labels:
        events = w.get(EVENTS_READ, ())
        template = next(i for i, e in enumerate(events) if e["event"] == "labeled" and e["label"]["name"] == "goal/post-launch")
        w.add(EVENTS_READ, (), copy_of=template, changes={("label", "name"): "goal/validated", ("actor", "type"): ticks(applied_by)[0]})
    else:
        assert applied_by in ("no event", "—")
    decode_tree(w, tree)
    if fault.startswith("the sub-issues read of #"):
        n = int(fault.removeprefix("the sub-issues read of #"))
        w.fault(SUBS if n == G else f"api.issues.{n}.sub_issues@per_page=100.json", "fail", occurrence=None)
    elif fault == "the events read":
        w.fault(EVENTS_READ, "fail", occurrence=None)
    else:
        assert fault == "none"
    return w


def ruled_line(cell: str) -> str:
    """`validated(4906)` → the line it names; `open(<r>#4906,<r>#5001)`; `refused(bot)`."""
    kind, arg = re.fullmatch(r"(\w+)\((.*)\)", cell).groups()  # type: ignore[union-attr]
    arg = arg.replace("<r>", REPO)
    return {
        "validated": f"report goal-validated {REPO}#{G} bucket={arg}",
        "open": f"report goal-validated-open {REPO}#{G} {arg}",
        "refused": f"report goal-verdict-refused {REPO}#{G} {arg}",
    }[kind]


RULED_ARGS, RULED_ROWS = params(TABLES, "What does the goal entry print for a ruled Goal?")


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(RULED_ARGS, RULED_ROWS)
def test_what_the_goal_entry_prints_for_a_ruled_goal(world, labels, applied_by, authority, tree, fault, expected_lines, expected_warnings):
    assert world == TREE_WORLD
    w = ruled_world(labels, applied_by, authority, tree, fault)
    run = w.run(COMPONENT)
    assert run.rc == 0, run.stderr
    assert run.stdout.splitlines() == ([] if expected_lines == "none" else [ruled_line(ticks(expected_lines)[0])]), run.stdout
    err = run.stderr.splitlines()
    assert len(err) == int(expected_warnings) and all(x.startswith("warning:") for x in err), err
    assert not [c for c in run.calls if c["kind"] == "write"]
    assert not [a for a in run.argvs if a[:3] == ["issue", "list", "--repo"] and "all" in a], run.argvs  # a ruled Goal's 300-issue tree is not read
    assert not [a for a in run.argvs if a[:2] == ["api", f"repos/{REPO}/issues/{G}/comments?per_page=100"] or a[-1].endswith(f"issues/{G}/comments?per_page=100")], run.argvs


# ── the midpoint stage's close of a validated Goal ───────────────────────────────────────────────────

CLOSE_FIRST = "🤖 **validated** — closed on the verdict a person gave."
BUCKET_READ = f"api.issues.{BUCKET}.json"

CLOSE_ARGS, CLOSE_ROWS = params(TABLES, "What does the midpoint stage write for a validated Goal?")


def close_world(line: str, goal_read: str, bucket_read: str, fault: str) -> World:
    w = World(TREE_WORLD)
    named_buckets = 0 if "bucket=-" in line else 1
    if goal_read != "—":
        if goal_read != "no `goal/validated`":
            template = w.get(GOAL_READ, ("labels", 0))
            w.set(GOAL_READ, ("labels",), [*w.get(GOAL_READ, ("labels",)), {**template, "name": "goal/validated"}])
        done = 3
        open_below = {"ready": named_buckets, "no `goal/validated`": named_buckets, "two open sub-issues": 2}.get(goal_read)
        if goal_read == "fails":
            w.fault(GOAL_READ, "fail", occurrence=None)
        else:
            w.set(GOAL_READ, ("sub_issues_summary",), {**w.get(GOAL_READ, ("sub_issues_summary",)), "total": done + open_below, "completed": done})
    if bucket_read == "one open sub-issue":
        w.set(BUCKET_READ, ("sub_issues_summary",), {**w.get(BUCKET_READ, ("sub_issues_summary",)), "total": 1, "completed": 0})
    else:
        assert bucket_read in ("ready", "—")
    if fault.startswith("the close of #"):
        w.fault("update-issue", "status", occurrence=1, status=403)
    elif fault == "the comment create":
        w.fault("create-comment", "status", occurrence=None, status=403)
    else:
        assert fault == "none"
    return w


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(CLOSE_ARGS, CLOSE_ROWS)
def test_what_the_midpoint_stage_writes_for_a_validated_goal(world, standard_input, goal_read, bucket_read, fault, expected_writes, expected_lines, expected_warnings):
    assert world == TREE_WORLD
    [line] = ticks(standard_input)
    w = close_world(line, goal_read, bucket_read, fault)
    run = w.run(MIDPOINT, stdin=line.replace("<r>", REPO) + "\n")
    assert run.rc == 0, run.stderr
    issued = []
    for c in (c for c in run.calls if c["kind"] == "write"):
        argv = c["argv"]
        if c["op"] == "update-issue":
            assert argv[:3] == ["api", "-X", "PATCH"] and argv[4:] == ["-f", "state=closed", "-f", "state_reason=completed"], argv
            issued.append("close(" + argv[3].removeprefix(f"repos/{REPO}/issues/") + ")")
        else:
            assert c["op"] == "create-comment" and argv[:4] == ["api", "-X", "POST", f"repos/{REPO}/issues/{G}/comments"], c
            [field] = [a for a in argv[4:] if a.startswith("body=")]
            first = field.removeprefix("body=").splitlines()[0]
            assert first.startswith(CLOSE_FIRST), first
            rest = first.removeprefix(CLOSE_FIRST)
            issued.append("comment" if not rest else "comment(" + re.fullmatch(r" Its empty bucket #(\d+) is closed too\.", rest)[1] + ")")  # type: ignore[index]
    assert issued == ([] if expected_writes == "none" else expected_writes.split("; ")), issued
    assert run.stdout.splitlines() == [t.replace("<r>", REPO) for t in ticks(expected_lines)]
    err = run.stderr.splitlines()
    assert len(err) == int(expected_warnings) and all(x.startswith("warning:") for x in err), err
    if goal_read == "—":
        assert run.calls == []
