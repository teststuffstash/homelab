"""The updater's dead-run leg (specs/updater.md SCAN-UPDATER-DEADRUN), its rows read from the page over `pr-board`.

Every row of `#### Is a run that died at an armed PR's head started again?` is one case: the description cell is the case
id verbatim, every other header cell a parameter (tests/page.py). The cells are decoded here into value overrides on the
recording, against the section's World line and legend; the component runs as a process against the island's fake `gh`,
and the case asserts the reads, the writes and the lines the row states. The other four tables of the page run with the
leg off (tests/test_updater.py).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess

import allure
import pytest

from scan_island import updater_deadrun
from scan_island.grammar import EVENT, SUMMARY

from .page import params, table, ticks
from .rules import rule
from .test_updater import (
    _READS,
    ARMED,
    LABEL,
    PICK_Q,
    RENOVATE_Q,
    REPO,
    SCHEMA,
    SNAP,
    SNAPSHOT,
    TABLES,
    Board,
    _iso,
    _recorded,
    _row,
    _validate,
    line_matches,
    run,
    schema_paths,
    shape_paths,
)
from .world import Run

Q = "Is a run that died at an armed PR's head started again?"
HEAD = "c6908ec1324322ce356f607e5dc2fae9ddf95b0c"  # the World line: #101's head, whose runs read the world holds
RUN_ID = {"A": 51516047001, "B": 51516047172}
RUNS = _READS[("api", f"repos/{REPO}/actions/runs?head_sha={HEAD}&per_page=100")]
JOBS = _READS[("api", f"repos/{REPO}/actions/runs/{RUN_ID['B']}/jobs?per_page=100")]
STEP = _recorded(JOBS)["jobs"][0]["steps"][0]  # the recorded step a `jobs` cell's one step copies
NOW = dt.datetime(2026, 12, 25, tzinfo=dt.UTC)  # the pass's clock, given as `--now`
TOKEN = "label-token"
SENTENCE = "the run died with no failed step, which is not a verdict on this diff (ADR-162)."


def comments_read(n: int) -> str:
    return _READS[("api", f"repos/{REPO}/issues/{n}/comments?per_page=100")]


def _run_index(run_id: int) -> int:
    return next(i for i, r in enumerate(_recorded(RUNS)["workflow_runs"]) if r["id"] == run_id)


def _ago(seconds: int) -> str:
    return _iso(NOW - dt.timedelta(seconds=seconds))


# ── the decoders: one cell → overrides on the board ───────────────────────────────────────────────


def dead_board() -> Board:
    """The World line: `#101` → master, armed, BLOCKED, APPROVED, not Renovate-authored, at the head the runs read is of."""
    b = Board()
    b.env = {"UPDATER_LABEL_TOKEN": TOKEN}  # the leg on: no UPDATER_DEADRUN
    pr = b.add("#101")
    b.set(pr, "autoMergeRequest", ARMED).set(pr, "mergeStateStatus", "BLOCKED").set(pr, "reviewDecision", "APPROVED")
    b.set(pr, "baseRefName", "master").set(pr, "headRefOid", HEAD)
    assert not SNAP[b.idx(pr)]["author"]["login"].startswith(("homelab-renovate", "app/homelab-renovate"))
    return b


def ci_runs(b: Board, cell: str) -> None:
    parts = cell.split("; ")
    assert [p[0] for p in parts] == ["A", "B"], cell
    for part in parts:
        m = re.fullmatch(r"([AB]) `(\w+)`(?:, (\d+) s)?", part)
        if not m:
            raise ValueError(f"CI runs cell {cell!r}: no decoder")
        state, at = m[2], ("workflow_runs", _run_index(RUN_ID[m[1]]))
        running = state == "in_progress"
        b.w.set(RUNS, (*at, "status"), "in_progress" if running else "completed")
        b.w.set(RUNS, (*at, "conclusion"), None if running else state)
        if m[3]:
            b.w.set(RUNS, (*at, "updated_at"), _ago(int(m[3])))


def jobs(b: Board, cell: str) -> None:
    if cell == "—":
        return
    m = re.fullmatch(r"one job, `(\w+)`, (?:no step|(?:its )?one step `(\w+)`)", cell)
    if not m:
        raise ValueError(f"jobs cell {cell!r}: no decoder")
    b.w.set(JOBS, ("jobs", 0, "conclusion"), m[1])
    b.w.set(JOBS, ("jobs", 0, "steps"), [{**STEP, "conclusion": m[2]}] if m[2] else [])


def summary_body(stamps: list[str]) -> str:
    lines = [f"- `{ts}` · CI-RETRY {k}/3 at head `{HEAD[:12]}` — `CI` (failure, run {RUN_ID['B']} re-run): {SENTENCE} "
             f"<!-- agent-event kind=ci-retry ts={ts} -->" for k, ts in enumerate(stamps, 1)]
    return "\n".join([SUMMARY, *lines])


def add_summary(b: Board, body: str) -> None:
    """One comment on `#101` (recorded: an empty list), a copy of #3147's recorded comment (worlds/README.md)."""
    b.w.add(comments_read(b.n("#101")), (), copy_of=0, changes={("body",): body}, source=comments_read(3147))


def events(b: Board, cell: str) -> None:
    if cell in ("—", "none"):
        assert _recorded(comments_read(b.n("#101"))) == [], "the recorded comments read of #101 is not empty"
        return
    m = re.fullmatch(r"(one|two|three), (?:its|the newest's) `ts` (\d+) s before the clock \((later|earlier) than B's `updated_at`\)", cell)
    if not m:
        raise ValueError(f"events cell {cell!r}: no decoder")
    newest = int(m[2])
    updated = b.w.get(RUNS, ("workflow_runs", _run_index(RUN_ID["B"]), "updated_at"))
    assert (_ago(newest) > updated) == (m[3] == "later"), cell
    count = {"one": 1, "two": 2, "three": 3}[m[1]]
    add_summary(b, summary_body([_ago(newest + 3600 * i) for i in reversed(range(count))]))


def fault(b: Board, cell: str) -> None:
    if cell == "the runs read for `#101`'s head answers an error":
        b.w.fault(RUNS, "fail")
    elif cell == "the re-run of B's failed jobs fails: `gh` exits 1":
        b.w.fault("run-rerun-failed", "fail")
    elif cell != "—":
        raise ValueError(f"fault cell {cell!r}: no decoder")


def env(b: Board, cell: str) -> None:
    if cell == "—":
        return
    [assignment] = ticks(cell)
    assert assignment == "UPDATER_DEADRUN=0", cell
    b.env["UPDATER_DEADRUN"] = "0"


def row_board(world: str, labels: str, runs_cell: str, jobs_cell: str, events_cell: str, fault_cell: str, env_cell: str) -> Board:
    assert world == "pr-board", world
    b = dead_board()
    if labels != "—":
        [name] = ticks(labels)
        b.set("#101", "labels", [{**LABEL, "name": name}])
    ci_runs(b, runs_cell)
    jobs(b, jobs_cell)
    events(b, events_cell)
    fault(b, fault_cell)
    env(b, env_cell)
    return b


# ── what the process issued ───────────────────────────────────────────────────────────────────────


def _field(argv: list[str], key: str) -> str:
    [value] = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return value


def go(b: Board) -> Run:
    b.now = int(NOW.timestamp())
    with allure.step(f"When the updater runs on {REPO}"):
        r = run(b)
        allure.attach(r.stdout + r.stderr, "output", allure.attachment_type.TEXT)
    return r


def reads_of(b: Board, r: Run) -> list[str]:
    """The leg's reads in order; any other read after the snapshot is a failure."""
    names = {RUNS: "runs", JOBS: "jobs", comments_read(b.n("#101")): "comments"}
    reads = [c for c in r.calls if c["kind"] == "read"]
    assert reads[0]["file"] == SNAPSHOT, r.calls
    return [names[c["file"]] for c in reads[1:]]


def writes_of(r: Run) -> list[tuple]:
    out: list[tuple] = []
    for c in r.calls:
        if c["kind"] != "write":
            continue
        op, argv = c["op"], c["argv"]
        path = next((a for a in argv if a.startswith("repos/")), "")
        if op in ("run-rerun", "run-rerun-failed"):
            out.append(("rerun", int(argv[2]), "failed" if op == "run-rerun-failed" else "whole"))
        elif op == "add-labels":
            out.append(("add-label", int(path.split("/")[-2]), _field(argv, "labels[]")))
        elif op == "remove-label":
            out.append(("remove-label", int(path.split("/")[-3]), path.split("/")[-1]))
        elif op == "create-comment":
            out.append(("create", int(path.split("/")[-2]), _field(argv, "body")))
        elif op == "update-comment":
            out.append(("update", int(path.split("/")[-1]), _field(argv, "body")))
        else:
            out.append(("other", argv))
    return out


_COMMENT = re.compile(r"(one comment holding|the update of that comment, holding) the line ``(.+)`` with its `ci-retry` event")


def check_writes(b: Board, cell: str, events_cell: str, r: Run) -> None:
    n, got = b.n("#101"), writes_of(r)
    if cell == "none":
        assert got == [], got
        return
    if cell == "the re-run of B's failed jobs, refused; no comment":
        assert got == [("rerun", RUN_ID["B"], "failed")], got
        assert [c["rc"] for c in r.calls if c["kind"] == "write"] == [1], r.calls
        return
    act, _, comment = cell.partition("; then ")
    want = {
        "the re-run of B, whole": [("rerun", RUN_ID["B"], "whole")],
        "the re-run of B's failed jobs": [("rerun", RUN_ID["B"], "failed")],
        "the label `ci-retry` added to `#101`, then removed": [("add-label", n, "ci-retry"), ("remove-label", n, "ci-retry")],
    }[act]
    assert got[:-1] == want, got
    m = _COMMENT.fullmatch(comment)
    if not m:
        raise ValueError(f"writes cell {cell!r}: no decoder")
    created = m[1] == "one comment holding"
    assert created == (events_cell == "none"), cell  # the legend: created when the read holds no comment
    kind, target, body = got[-1]
    line = body.split("\n")[-1]
    ts = _iso(NOW)
    assert line == f"- `{ts}` · {m[2].replace('…', SENTENCE)} <!-- agent-event kind=ci-retry ts={ts} -->", line
    assert EVENT.findall(line) == [("ci-retry", ts)]
    if created:
        assert (kind, target) == ("create", n), got[-1]
        assert body == f"{SUMMARY}\n{line}", body
    else:
        [held] = b.w.get(comments_read(n), ())
        assert (kind, target) == ("update", held["id"]), got[-1]
        assert body == f"{held['body']}\n{line}", body


ARGS, ROWS = params(TABLES, Q)


@rule("SCAN-UPDATER-DEADRUN")
@pytest.mark.parametrize(ARGS, ROWS)
def test_dead_run(world, labels, ci_runs, jobs, events, fault, env, expected_reads, expected_writes, expected_line):
    with allure.step(f"Given {world}: #101 labels {labels}; CI runs {ci_runs}; jobs {jobs}; events {events}; fault {fault}; env {env}"):
        b = row_board(world, labels, ci_runs, jobs, events, fault, env)
    r = go(b)
    with allure.step(f"Then the leg reads {expected_reads}"):
        want = [] if expected_reads == "none" else expected_reads.removesuffix(" (fails)").split(", ")
        assert reads_of(b, r) == want, r.calls
    with allure.step(f"And it writes {expected_writes}"):
        check_writes(b, expected_writes, events, r)
    with allure.step(f"And it prints {expected_line}"):
        n = f"#{b.n('#101')}"
        if expected_line == "none":
            assert n not in r.stdout, r.stdout
        else:
            [phrase] = ticks(expected_line)
            # a trailing `…` takes the space before it: the row writes `HOLDING …`, the page's printed line `HOLDING, not re-run`
            assert line_matches(re.sub(r" …$", "…", phrase).replace("#101", n), r.stdout), r.stdout
        assert "dead-run" not in r.stdout, r.stdout
        assert line_matches("no armed+BEHIND PR to update", r.stdout) and r.rc == 0, r.stdout + r.stderr


# ── unlabelled: the World line, the strict reads and the sentences no row proves ──────────────────


def test_the_table_holds_its_seventeen_rows_and_no_two_share_every_input():
    rows = table(TABLES, Q)[1]
    assert len(rows) == 17
    inputs = [tuple(r[1:8]) for r in rows]
    assert len(set(inputs)) == len(inputs)


def test_the_world_line_holds_on_the_recording():
    """Four runs, two of the workflow CI created in the same second, B the newer by id; the other two `success`."""
    runs = _recorded(RUNS)["workflow_runs"]
    by_id = {r["id"]: r for r in runs}
    a, b = by_id[RUN_ID["A"]], by_id[RUN_ID["B"]]
    assert len(runs) == 4 and a["name"] == b["name"] == "CI" and a["workflow_id"] == b["workflow_id"]
    assert a["created_at"] == b["created_at"] and b["id"] > a["id"]
    others = [r for r in runs if r["id"] not in RUN_ID.values()]
    assert [r["conclusion"] for r in others] == ["success", "success"]
    assert a["workflow_id"] not in {r["workflow_id"] for r in others}
    assert dead_board().n("#101") == 3557


@pytest.mark.parametrize(("part", "shape"), [
    ("workflow_runs_read", updater_deadrun.WORKFLOW_RUNS_READ),
    ("run_jobs_read", updater_deadrun.RUN_JOBS_READ),
    ("comments_read", updater_deadrun.COMMENTS_READ),
])
def test_component_requires_exactly_the_schema_list(part, shape):
    assert sorted(map(str, shape_paths(shape))) == sorted(map(str, schema_paths(SCHEMA["properties"][part])))


def test_the_recording_satisfies_the_schema():
    _validate(_recorded(RUNS), "workflow_runs_read")
    _validate(_recorded(JOBS), "run_jobs_read")
    _validate(_recorded(comments_read(3147)), "comments_read")


def _cells(rid: str) -> list[str]:
    [cells] = [r[1:8] for r in table(TABLES, Q)[1] if r[0] == rid]
    return cells


def _by_id(rid: str) -> Board:
    return row_board(*_cells(rid))


def _paths(part: str) -> list[tuple]:
    return [p for p, _t, _n in schema_paths(SCHEMA["properties"][part])]


STRICT = [
    *[("lone-death-after-the-hour-rerun", "workflow_runs_read", p) for p in _paths("workflow_runs_read")],
    *[("lone-death-after-the-hour-rerun", "run_jobs_read", p) for p in _paths("run_jobs_read")],
    *[("died-again-rerun-2-of-3", "comments_read", p) for p in _paths("comments_read")],
]


@pytest.mark.parametrize(("rid", "part", "path"), STRICT, ids=[f"{part}.{'.'.join(map(str, p))}" for _r, part, p in STRICT])
def test_a_read_lacking_a_required_field_holds(rid, part, path):
    b = _by_id(rid)
    file, what = {
        "workflow_runs_read": (RUNS, "workflow runs"),
        "run_jobs_read": (JOBS, f"jobs of run {RUN_ID['B']}"),
        "comments_read": (comments_read(b.n("#101")), "comments"),
    }[part]
    b.w.fault(file, "absent", field=path)
    r = go(b)
    assert line_matches(f"#{b.n('#101')} {what} unreadable — HOLDING, not re-run", r.stdout), r.stdout
    assert writes_of(r) == [] and r.rc == 0, r.calls


@pytest.mark.parametrize(("target", "what"), [("jobs", f"jobs of run {RUN_ID['B']}"), ("comments", "comments")])
def test_a_failing_jobs_or_comments_read_holds(target, what):
    b = _by_id("lone-death-after-the-hour-rerun")
    b.w.fault(JOBS if target == "jobs" else comments_read(b.n("#101")), "fail")
    r = go(b)
    assert line_matches(f"#{b.n('#101')} {what} unreadable — HOLDING", r.stdout) and writes_of(r) == [] and r.rc == 0, r.stdout


def test_without_the_label_token_the_leg_makes_no_call_and_says_so():
    b = _by_id("twin-cancelled-rerun ⚖")
    b.env = {}
    r = go(b)
    assert reads_of(b, r) == [] and writes_of(r) == [] and r.rc == 0, r.calls
    assert f"updater[{REPO}]: dead-run leg skipped — UPDATER_LABEL_TOKEN unset" in r.stdout.splitlines()


def test_two_workflows_dead_at_startup_are_one_refired_event_and_one_line_each_named():
    b = _by_id("startup-failure-refired")
    other = next(i for i, x in enumerate(_recorded(RUNS)["workflow_runs"]) if x["id"] not in RUN_ID.values())
    b.w.set(RUNS, ("workflow_runs", other, "conclusion"), "startup_failure").set(RUNS, ("workflow_runs", other, "updated_at"), _ago(7200))
    r = go(b)
    got = writes_of(r)
    assert [w[0] for w in got] == ["add-label", "remove-label", "create"], got
    assert got[-1][2].count("`labeled` event re-fired") == 2, got[-1]


def test_the_events_of_every_comments_page_are_counted():
    b = _by_id("retries-exhausted")
    [summary] = b.w.get(comments_read(b.n("#101")), ())
    for i in range(100):  # a first page of prose in front of the summary comment
        b.w.add(comments_read(b.n("#101")), (), copy_of=0, changes={("body",): f"prose {i}"}, front=True)
    assert b.w.get(comments_read(b.n("#101")), (100, "body")) == summary["body"]
    r = go(b)
    assert line_matches("ci-retry EXHAUSTED — 3 re-runs", r.stdout) and writes_of(r) == [], r.stdout


def test_every_call_of_the_leg_rides_the_label_token(monkeypatch, capsys):
    """⚖ Identity (no row can see a token): the reads and the writes, the re-run and the re-fire alike."""
    b = _by_id("startup-failure-refired")
    runs = {"workflow_runs": b.w.get(RUNS, ("workflow_runs",))}
    lone = next(i for i, x in enumerate(runs["workflow_runs"]) if x["id"] not in RUN_ID.values())
    runs["workflow_runs"][lone] |= {"conclusion": "cancelled", "updated_at": _ago(7200)}
    seen: list[tuple[tuple[str, ...], str | None]] = []

    def fake(*args: str, token: str | None = None) -> subprocess.CompletedProcess[str]:
        seen.append((args, token))
        path = args[1] if args[0] == "api" else ""
        body: object = {}
        if "head_sha=" in path:
            body = runs
        elif path.endswith("/jobs?per_page=100"):
            body = {"jobs": []}
        elif path.endswith("/comments?per_page=100"):
            body = [[]]
        return subprocess.CompletedProcess(args, 0, json.dumps(body), "")

    monkeypatch.setattr(updater_deadrun.gh, "run", fake)
    monkeypatch.setenv("UPDATER_LABEL_TOKEN", TOKEN)
    monkeypatch.delenv("UPDATER_DEADRUN", raising=False)
    snapshot = [{**SNAP[b.idx("#101")], "autoMergeRequest": ARMED, "mergeStateStatus": "BLOCKED", "headRefOid": HEAD, "labels": []}]
    updater_deadrun.leg(REPO, snapshot, set(), NOW)
    assert {token for _args, token in seen} == {TOKEN}
    assert sum(args[0] == "run" for args, _t in seen) == 1 and sum("DELETE" in args for args, _t in seen) == 1, seen
    assert "ci-retry 1/3" in capsys.readouterr().out


@pytest.mark.parametrize(("question", "rid"), [
    (PICK_Q, "bot-approved-head-update"),
    (RENOVATE_Q, "renovate-updater-merged-red-handback"),
])
def test_an_entry_the_pass_updated_or_handed_back_is_not_asked(question, rid):
    """With the leg on: the one entry it could ask is the one the pass just moved, so it makes no runs read
    (the world holds none for that head: a read would fail the run)."""
    b = _row(question, rid)
    b.env = {"UPDATER_LABEL_TOKEN": TOKEN}
    r = run(b)
    assert [c for c in r.calls if c["kind"] == "write"], r.stdout
    assert not [c for c in r.calls if "/actions/runs" in " ".join(c["argv"])], r.calls
