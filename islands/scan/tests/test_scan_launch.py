"""SCAN-DISPATCH-ATOMIC and SCAN-DISPATCH-RERUN, the launch of a pass (specs/dispatch.md), rows read from the page.

One case per row of `What does the launch of a pass do?` and of `Which units of a pass are launched, and with what limit?`
(stand-in processes for the launcher, the harvest stage and the signals, the worker pods of the recorded world
`kube-workers` and the open lists of `issue-board`, a double of `POST /coordinate`), of
`Does the launch take back the marker of a unit that did not start?` (the comments read and the delete over `pr-board` or
`goal-checkpoint`, the launcher a stand-in) and of
`What does a no-op re-run launch?` (the recorded world `pr-board`, the launcher a stand-in). The description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). Each runs `python -m scan_island.scan.launch`.
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import allure
import pytest

from .kube_world import KubeWorld
from .page import params, table, tables, ticks
from .rules import SPECS, rule
from .world import World

PAGE = SPECS / "dispatch.md"
TABLES = tables(PAGE)
PASS_Q = "What does the launch of a pass do?"
RERUN_Q = "What does a no-op re-run launch?"
LIMIT_Q = "Which units of a pass are launched, and with what limit?"
BACK_Q = "Does the launch take back the marker of a unit that did not start?"
PASS_ARGS, PASS_ROWS = params(TABLES, PASS_Q)
BACK_ARGS, BACK_ROWS = params(TABLES, BACK_Q)
RERUN_ARGS, RERUN_ROWS = params(TABLES, RERUN_Q)
LIMIT_ARGS, LIMIT_ROWS = params(TABLES, LIMIT_Q)
PASS_CELLS = {r[0]: r for r in table(TABLES, PASS_Q)[1]}
RERUN_CELLS = {r[0]: r for r in table(TABLES, RERUN_Q)[1]}
LETTERS = {
    "B": "spawn queued-dispatch|homelab|issue-3887|build goal/x",
    "C": "spawn merged-closeout|homelab|issue-3448 master",
    "D": "spawn queued-dispatch|homelab|issue-3885|build master",
    "R": "ring teststuffstash/homelab",
}
LIMIT_LETTERS = {
    "E": "spawn queued-dispatch|homelab|issue-3885|build goal/a",
    "F": "spawn queued-dispatch|homelab|issue-3882|build goal/b",
    "G": "spawn queued-dispatch|homelab|issue-3883|build goal/c",
    "K": "spawn queued-dispatch|homelab|issue-3883|goal goal/c",
    "J": "spawn queued-dispatch|homelab|issue-4242|build goal/e",
    "L": "spawn queued-dispatch|homelab|issue-3886|build goal/f",
    "H": "spawn c4c5-redispatch|homelab|issue-3887|build goal/d",
    "P": "spawn merge-conflict|homelab|pr-3901 goal/h",
    "N": "report changes-requested-noop-rerun teststuffstash/homelab#3147 round=2",
    "R": "ring teststuffstash/homelab",
}
BACK_LETTERS = {
    "M": "report unarmed-major-marked teststuffstash/homelab#3147 1d20cae7a2ff",
    "U": "spawn unarmed-major|homelab|pr-3147 master",
    "Mc": "report merge-conflict-marked teststuffstash/homelab#3147 6fe254f288fc",
    "P": "spawn merge-conflict|homelab|pr-3147 master",
    "C": "spawn merged-closeout|homelab|issue-3448 master",
    "Ma": "report assembly-cr-marked teststuffstash/homelab#3270 aaaaaaaaaaaa",
    "G": "spawn goal-checkpoint|homelab|issue-3118 goal/3118-go-headroom assembly=pr-3270",
    "Mb": "report goal-checkpoint-b-marked teststuffstash/homelab#3270 bbbbbbbbbbbb",
    "Gb": "spawn goal-checkpoint|homelab|issue-3118 goal/3118-go-headroom",
}
PODS = "get.pods.homelab.agent-session.json"
STANDIN = Path(__file__).resolve().parent / "launch_standin.py"
STACK = ["--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator",
         "--main-repo", "homelab", "--loop-ns", "platform-agents", "--scan-start", "1000"]
RING_BODY = {"repo": "homelab", "stack": "platform", "loop_ns": "platform-agents", "unit": "-", "source": "scan-pass"}
NUMBERS = {"none": 0, "one": 1, "two": 2}


class Doorbell:
    """A double of `POST /coordinate`: records each body, answers `status`."""

    def __init__(self, status: int = 200) -> None:
        self.bodies: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                outer.bodies.append({"path": self.path, **json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
                self.send_response(status)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def standin_env(tmp_path, exits: str, harvest: str, bell: Doorbell) -> dict[str, str]:
    cmd = lambda who: f"{sys.executable} {STANDIN} {who}"  # noqa: E731
    return {
        "SCAN_ISLAND_LAUNCHER": cmd("launcher"), "SCAN_ISLAND_HARVEST": cmd("harvest"), "SCAN_ISLAND_SIGNALS": cmd("signals"),
        "STANDIN_LOG": str(tmp_path / "standin.jsonl"), "STANDIN_EXITS": exits, "STANDIN_HARVEST": harvest,
        "AGENT_LOOP_WEBHOOK": bell.url, "REPO_MAX_WIP": "", "HTTP_PROXY": "", "HTTPS_PROXY": "", "http_proxy": "", "https_proxy": "",
    }


def recorded(tmp_path, who: str) -> list[dict]:
    log = tmp_path / "standin.jsonl"
    rows = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    return [r for r in rows if r["who"] == who]


def item_of(call: dict) -> str:
    return call["argv"][call["argv"].index("--item") + 1]


def resolve(cell: str, column: int, cells: dict[str, list[str]]) -> str:
    """A cell that reads `as `row``: the named row's cell of the same column."""
    return cells[ticks(cell)[0]][column] if cell.startswith("as `") else cell


def letters(cell: str, table: dict[str, str] = LETTERS) -> list[str]:
    body = cell.split(";")[0]
    return [table[x.strip()] for x in body.split(",")] if all(x.strip() in table for x in body.split(",")) else ticks(cell)


def run_launch(env: dict[str, str], stdin: str, tmp_path, gh: World | None = None, kube: KubeWorld | None = None):
    """The launch entry over the worker pods of `kube-workers` (the argv's probe), with `gh` served when given.
    `KubeWorld.run` gives no standard input, so the entry is started by a one-line shell that reads it from a file."""
    feed = tmp_path / "feed.txt"
    feed.write_text(stdin)
    script = tmp_path / "feed.sh"
    script.write_text(f'#!/bin/sh\nexec "$@" < "{feed}"\n')
    script.chmod(0o755)
    argv = ["sh", str(script), sys.executable, "-m", "scan_island.scan.launch", "teststuffstash/homelab", *STACK]
    return (kube or KubeWorld("kube-workers")).run(argv, env=env, cwd=tmp_path, gh=gh)


@rule("SCAN-DISPATCH-ATOMIC")
@pytest.mark.parametrize(PASS_ARGS, PASS_ROWS)
def test_launch_of_a_pass(world, pass_output, harvest_prints, launcher_exits, expected_item, expected_signal_calls, expected_rings,
                          expected_lines, expected_exit, request, tmp_path):
    description = request.node.callspec.id
    assert world == "stand-in"
    lines = letters(pass_output)
    exits = "0" if launcher_exits == "none made" else launcher_exits.replace(" ", "")
    harvest = "" if harvest_prints in ("—", "the line unchanged") else ticks(harvest_prints)[0] + "\n"
    bell = Doorbell(500 if "answers 500" in pass_output else 200)
    try:
        with allure.step(f"Given the pass output {lines} and the launcher exiting {launcher_exits}"):
            env = standin_env(tmp_path, exits, harvest, bell)
        with allure.step("When the launch entry runs"):
            run = run_launch(env, "\n".join(lines) + "\n", tmp_path, gh=World("issue-board"))
            stderr, rc, stdout = run.stderr, run.rc, run.stdout
    finally:
        bell.close()
    launches, signals = recorded(tmp_path, "launcher"), [s for s in recorded(tmp_path, "signals") if s["argv"][0] == "dispatch"]
    phases = [s["argv"] for s in recorded(tmp_path, "signals") if s["argv"][0] == "phase"]
    items = [] if expected_item == "none" else ticks(resolve(expected_item, 5, PASS_CELLS))
    with allure.step(f"Then the launcher is called {len(items)} time(s), with the argv's item and `--detach`"):
        assert [item_of(c) for c in launches] == items, run.stderr
        assert all("--detach" in c["argv"] for c in launches)
    with allure.step("And the dispatch signal is made as the row says"):
        count = NUMBERS[expected_signal_calls.split(":")[0].split(",")[0].strip()]
        assert len(signals) == count
        if count:
            joined = [" ".join(s["argv"]) for s in signals]
            assert all(s["argv"][1] == "homelab" and s["argv"][s["argv"].index("--scan-start") + 1] == "1000" for s in signals)
            if "for B" in expected_signal_calls:
                want = ["--clause queued-dispatch --unit build --base goal/x"]
            else:
                want = ticks(expected_signal_calls)
            for w in want:
                if w.startswith("--clause"):
                    assert w in joined[0]
        if description == "second-launch-marked":
            assert "--mark" not in signals[0]["argv"]
            mark = int(signals[1]["argv"][signals[1]["argv"].index("--mark") + 1])
            assert 0 <= signals[0]["t"] - mark <= 1  # the clock second just before the first call, a boundary tolerated
        elif count:
            assert all("--mark" not in s["argv"] for s in signals[:1])
        if launches:
            assert phases == [["phase", "dispatch"], ["phase", "deterministic"]]
        else:
            assert phases == []
    with allure.step("And the doorbell is rung as the row says"):
        rings = NUMBERS[expected_rings.split(",")[0]]
        assert len(bell.bodies) == rings
        assert all(b == {"path": "/coordinate", **RING_BODY} for b in bell.bodies)
    with allure.step("And standard output and the exit are as the row says"):
        want_lines = [] if expected_lines == "none" else (lines if expected_lines == "that line" else ticks(expected_lines))
        assert stdout.splitlines() == want_lines
        assert rc == int(expected_exit)
        if description == "⚖ ring-refused":
            assert len([x for x in stderr.splitlines() if "ring" in x]) == 1


@rule("SCAN-DISPATCH-RERUN")
@pytest.mark.parametrize(RERUN_ARGS, RERUN_ROWS)
def test_noop_rerun_launch(world, pull_request, launcher_exits, expected_item, expected_launch, expected_writes,
                           expected_lines_after_the_report_line, expected_exit, tmp_path):
    n = int(pull_request.split()[0].removeprefix("#").rstrip(","))
    gh = World(world)
    if "its pull read fails" in pull_request:
        gh.fault(f"api.pulls.{n}.json", "fail")
    report = f"report changes-requested-noop-rerun teststuffstash/homelab#{n} round=2"
    bell = Doorbell()
    try:
        env = standin_env(tmp_path, "0" if launcher_exits == "none made" else launcher_exits, "", bell)
        with allure.step(f"Given {world}: pull request #{n} and the report line"):
            pass
        with allure.step("When the launch entry runs"):
            run = run_launch(env, report + "\n", tmp_path, gh=gh)
    finally:
        bell.close()
    launches = recorded(tmp_path, "launcher")
    want_item = resolve(expected_item, 4, RERUN_CELLS)
    want_launch = resolve(expected_launch, 5, RERUN_CELLS)
    with allure.step("Then the launcher is called as the row says"):
        if want_item == "none":
            assert launches == []
        else:
            [call] = launches
            assert item_of(call) == ticks(want_item)[0]
            assert call["argv"][call["argv"].index("--launch") + 1] == ticks(want_launch)[0]
    with allure.step("And the event is written as the row says, with no dispatch signal and no ring"):
        posts = [c for c in run.gh_run.calls if c.get("kind") == "write"]
        if expected_writes == "none":
            assert posts == []
        else:
            [post] = posts
            assert post["op"] == "create-comment"
            assert f"issues/{expected_writes.split('#')[-1].rstrip('`')}/comments" in " ".join(post["argv"])
            assert any(a.startswith("body=") and "kind=noop-rerun" in a for a in post["argv"])
        assert [s for s in recorded(tmp_path, "signals") if s["argv"][0] == "dispatch"] == []
        assert bell.bodies == []
    with allure.step("And standard output and the exit are as the row says"):
        after = [] if expected_lines_after_the_report_line == "none" else ticks(expected_lines_after_the_report_line)
        assert run.stdout.splitlines() == [report, *after]
        assert run.rc == int(expected_exit)


def wip_of(call: dict) -> str:
    return call["argv"][call["argv"].index("--wip") + 1]


@rule("SCAN-DISPATCH-ATOMIC")
@pytest.mark.parametrize(LIMIT_ARGS, LIMIT_ROWS)
def test_units_of_a_pass_and_their_limit(world, pass_output, repo_max_wip, fault, launcher_exits, expected_launches, expected_rings,
                                         expected_lines, request, tmp_path):
    lines = letters(pass_output, LIMIT_LETTERS)
    assert world.startswith("stand-in + kube-workers + issue-board")
    gh = World("issue-board", also="pr-board") if "pr-board" in world else World("issue-board")
    kube = KubeWorld("kube-workers")
    bell = Doorbell()
    try:
        with allure.step(f"Given the pass output {lines}, REPO_MAX_WIP {repo_max_wip}, fault {fault}, the launcher exiting {launcher_exits}"):
            env = standin_env(tmp_path, "0" if launcher_exits == "none made" else launcher_exits.replace(" ", ""), "", bell)
            env["REPO_MAX_WIP"] = "" if repo_max_wip == "—" else ticks(repo_max_wip)[0]
            if fault == "the open issue list read":
                gh.fault("issue-list.json", "fail")
            elif fault == "the comparison":
                env["SCAN_FOOTPRINT_SH"] = str(tmp_path / "no-such-footprint.sh")
            elif fault == "the worker pod read":
                kube.fault(PODS, "fail")
            else:
                assert fault == "—", fault
        with allure.step("When the launch entry runs"):
            run = run_launch(env, "\n".join(lines) + "\n", tmp_path, gh=gh, kube=kube)
    finally:
        bell.close()
    launches = recorded(tmp_path, "launcher")
    want = [] if expected_launches == "none" else [x.strip() for x in expected_launches.split(";")]
    with allure.step("Then each launcher call carries the row's item and the one limit"):
        got = [f"`{item_of(c).split()[1].removeprefix('item=')}` at {wip_of(c)}" for c in launches]
        assert got == want, run.stderr
    with allure.step("And the held lines, the doorbell and the exit are as the row says"):
        printed = [x for x in run.stdout.splitlines() if x != LIMIT_LETTERS["N"]]
        assert printed == ([] if expected_lines == "none" else ticks(expected_lines))
        assert len(bell.bodies) == NUMBERS[expected_rings]
        assert run.rc == 0, run.stderr
    with allure.step("And the pods and the lists are read once"):
        assert len([c for c in run.calls if c["argv"][:3] == ["-n", "homelab", "get"]]) == 1
        issue_lists = [c for c in run.gh_run.calls if c["argv"][:2] == ["issue", "list"]]
        assert len(issue_lists) <= 1


def marker_comments(gh: World, file: str, cell: str) -> list[int]:
    """Puts the row's `comments` cell on the recorded comments read; the ids of the comments it adds or changes, in order."""
    ids: list[int] = []
    for i, part in enumerate(cell.split(", then ")):
        who = part.split()[1]
        assert who in ("Bot", "User"), cell
        body = f"🤖 `state-fp:{ticks(part)[0]}` — dispatching"
        count = len(gh.get(file, ()))
        if "3147" in file and i == 0:  # the one recorded comment, changed in place
            gh.set(file, (0, "body"), body)
            if who == "Bot":
                gh.set(file, (0, "user", "type"), "Bot")
            ids.append(gh.get(file, (0, "id")))
        else:  # a copy of the newest, added after it
            new_id = gh.get(file, (count - 1, "id")) + 1
            gh.add(file, (), copy_of=count - 1, changes={("id",): new_id, ("created_at",): f"2027-01-01T00:00:0{i}Z",
                                                         ("body",): body, ("user", "type"): who})
            ids.append(new_id)
    return ids


@rule("SCAN-DISPATCH-ATOMIC")
@pytest.mark.parametrize(BACK_ARGS, BACK_ROWS)
def test_the_marker_of_a_unit_that_did_not_start(world, pass_output, launcher_exits, comments, fault, expected_comments_read,
                                                expected_writes, expected_lines, expected_warnings, expected_exit, tmp_path):
    lines = letters(pass_output, BACK_LETTERS)
    recorded_world = world.removeprefix("stand-in + ")
    assert recorded_world in ("pr-board", "goal-checkpoint"), world
    gh = World(recorded_world)
    item = 3147 if recorded_world == "pr-board" else 3270
    read = f"api.issues.{item}.comments@per_page=100.json"
    bell = Doorbell()
    try:
        with allure.step(f"Given the pass output {lines}, comments {comments}, fault {fault}, the launcher exiting {launcher_exits}"):
            ids = marker_comments(gh, read, comments)
            if fault == "the comments read fails":
                gh.fault(read, "fail")
            elif fault == "the delete fails":
                gh.fault("delete-comment", "fail")
            else:
                assert fault == "none", fault
            env = standin_env(tmp_path, launcher_exits.replace(" ", ""), "", bell)
        with allure.step("When the launch entry runs"):
            run = run_launch(env, "\n".join(lines) + "\n", tmp_path, gh=gh)
    finally:
        bell.close()
    with allure.step(f"Then it reads the comments {expected_comments_read} time(s)"):
        reads = [c for c in run.gh_run.calls if c["kind"] == "read" and c["file"] == read]
        assert len(reads) == int(expected_comments_read), run.stderr
        assert all("--paginate" in c["argv"] for c in reads)
    with allure.step(f"And it writes {expected_writes}"):
        writes = [c for c in run.gh_run.calls if c["kind"] == "write"]
        if expected_writes == "none":
            assert writes == []
        else:
            wanted = {"`delete-comment`": ids[0], "`delete-comment (the second)`": ids[-1]}[expected_writes]
            [write] = writes
            assert write["op"] == "delete-comment"
            assert write["argv"][-1] == f"repos/teststuffstash/homelab/issues/comments/{wanted}"
    with allure.step("And standard output, the warnings and the exit are as the row says"):
        want = [BACK_LETTERS[x] if x in BACK_LETTERS else ticks(x)[0] for x in (y.strip() for y in expected_lines.split("; "))]
        assert run.stdout.splitlines() == want, run.stderr
        assert len(run.stderr.splitlines()) == int(expected_warnings), run.stderr
        assert run.rc == int(expected_exit)
