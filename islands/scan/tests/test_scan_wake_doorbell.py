"""SCAN-WAKE-DOORBELL (specs/scan-decision.md): the collapse over the recorded world `kube-workflows`, the switchboard over a stack file.

One case per row of `What does the collapse delete?` and of `What does a ring cause?`; the description cell is the case id
verbatim, every other header cell a parameter read through tests/page.py and decoded here. The collapse rows run
`python -m scan_island.scan.wake.collapse` over `kube-workflows` and a `gh` world no row may call; the switchboard rows
run `python -m scan_island.scan.wake.switchboard` over the stack file the row's `stacks` cell states, its ring a double
of `POST /coordinate` that records each body. Nothing reaches the EventSource or the cluster.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import allure
import pytest

from .kube_world import KubeWorld
from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
COLLAPSE_Q = "What does the collapse delete?"
RING_Q = "What does a ring cause?"
NS = "platform-agents"
SELF = "coordinate-perstack-bhj9j"
SELECTOR = "workflows.argoproj.io/completed!=true"
COLLAPSE = [sys.executable, "-m", "scan_island.scan.wake.collapse"]
SWITCHBOARD = [sys.executable, "-m", "scan_island.scan.wake.switchboard"]
COLLAPSE_NAMES, COLLAPSE_CASES = params(TABLES, COLLAPSE_Q)
RING_NAMES, RING_CASES = params(TABLES, RING_Q)
COLLAPSE_ROWS = {row[0]: row for row in next(r for q, h, r in TABLES if q == COLLAPSE_Q)}


def lines_of(cell: str, rows: dict[str, list[str]] = COLLAPSE_ROWS, col: int = 6) -> list[str]:
    """The `lines?` cell as the report lines it states: `…` abbreviates the first line's prefix, `as `row`` is that row's lines."""
    if cell == "none":
        return []
    if cell.startswith("as `"):
        return lines_of(rows[ticks(cell)[0]][col - 1], rows, col)
    first = ticks(cell)[0]
    prefix = first.rsplit(" ", 1)[0]
    return [first] + [t.replace("…", prefix, 1) for t in ticks(cell)[1:]]


# ── the collapse ─────────────────────────────────────────────────────────────────────────────────────────


@rule("SCAN-WAKE-DOORBELL")
@pytest.mark.parametrize(COLLAPSE_NAMES, COLLAPSE_CASES, ids=[c.id for c in COLLAPSE_CASES])
def test_collapse(world, ring, fault, expected_deletes, expected_lines):
    me = next((t.removeprefix("--self ") for t in ticks(ring) if t.startswith("--self ")), SELF)
    unit = next((t.removeprefix("unit: ") for t in ticks(ring) if t.startswith("unit: ")), None)
    argv = [*COLLAPSE, NS, "--self", me, *(["--unit", unit] if unit is not None else [])]
    with allure.step(f"Given the recorded world {world}, the ring `{ring}` and the fault: {fault}"):
        w = KubeWorld(world)
        if fault.startswith("the workflow list read fails"):
            w.fault("get.workflows.platform-agents.json", "fail")
        elif fault.startswith("the delete of"):
            assert ticks(fault)[0] == ticks(expected_deletes)[0]  # the first delete of the case
            w.fault("delete-workflow", "fail", occurrence=1)
        else:
            assert fault == "none"
    with allure.step("When the collapse runs"):
        run = w.run(argv, gh=World("pr-board"))
    expected = ticks(expected_deletes)
    with allure.step(f"Then it deletes {expected or 'nothing'}, prints {lines_of(expected_lines)} and exits 0"):
        deletes = [c["name"] for c in run.calls if c.get("op") == "delete-workflow"]
        assert deletes == expected
        assert run.stdout.splitlines() == lines_of(expected_lines)
        assert run.rc == 0, run.stderr
    with allure.step("And it makes no GitHub call"):
        assert run.gh_run.calls == []  # type: ignore[attr-defined]
    reads = [c["argv"] for c in run.calls if c.get("kind") != "write"]
    with allure.step("And its read of the workflows is the label-selected list"):
        assert all(["get", "workflows", "-l", SELECTOR] == a[2:6] for a in reads)
        assert len(reads) == (0 if unit not in (None, "-") else 1)  # a unit scan reads nothing


def test_the_collapse_table_holds_the_rows_the_issue_names():
    assert list(COLLAPSE_ROWS) == [
        "collapse-deletes-pending", "dash-unit-is-full", "self-kept", "unit-scan-no-collapse", "⚖ collapse-list-unreadable",
        "⚖ collapse-delete-refused",
    ]


# ── the switchboard ──────────────────────────────────────────────────────────────────────────────────────


class Ring:
    """A double of the EventSource's `POST /coordinate`: records each body, refuses the stacks it is told to."""

    def __init__(self, refuse: tuple[str, ...] = ()) -> None:
        self.bodies: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.bodies.append({"path": self.path, **body})
                self.send_response(500 if body.get("stack") in refuse else 200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Ring:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"


def stack(name: str, graduated: bool, *repos: str) -> dict:
    return {"name": name, "graduated": graduated, "repos": list(repos)}


# per row: the switchboard's arguments (the ring cell), the stack file (the stacks cell), the stacks the double refuses,
# the bodies rung, the stdout and whether the no-scan-path warning is printed (the expect cell)
CIRCLES = stack("circles", True, "circles-iac", "circles")
SLEEP = stack("sleep", True, "sleep-iac", "sleep-tracking", "snore-recorder")
NEWBORN = stack("newborn", False, "newborn-app")
FULL = lambda s: {"stack": s, "loop_ns": f"{s}-agents", "unit": "-"}  # noqa: E731
ROWS = {
    "switchboard-capacity": (["--source", "capacity", "--rail", "go"], [CIRCLES, NEWBORN], (),
                             [{"source": "capacity", "rail": "go", "stack": "circles", "loop_ns": "circles-agents"}], [], False),
    "⚖ switchboard-fanout": (["--repo", "all"], [CIRCLES, NEWBORN], (), [FULL("circles")], [], True),
    "switchboard-routed": (["--repo", "all", "--loop-ns", "circles-agents"], [CIRCLES], (), [], [], False),
    "switchboard-unit": (["--unit", "changes-requested|circles-iac|pr-9"], [CIRCLES, NEWBORN], (),
                         [{"stack": "circles", "loop_ns": "circles-agents", "unit": "changes-requested|circles-iac|pr-9"}], [], False),
    "fanout": (["--repo", "all"], [CIRCLES, SLEEP], (), [FULL("circles"), FULL("sleep")], [], False),
    "⚖ switchboard-unit-unrouted": (["--unit", "changes-requested|elsewhere|pr-1"], [CIRCLES], (), [],
                                     ["report switchboard-unrouted elsewhere"], False),
    "⚖ switchboard-ring-refused": (["--repo", "all"], [CIRCLES, SLEEP], ("sleep",), [FULL("circles"), FULL("sleep")],
                                    ["report switchboard-ring-refused sleep"], False),
}
SWITCHBOARD_IDS = [i for i in ROWS if i != "collapse"]


def run_switchboard(args, stacks, tmp_path, refuse=()):
    f = tmp_path / "stacks.json"
    f.write_text(json.dumps({"stacks": stacks}))
    with Ring(refuse) as r:
        env = {**os.environ, "SCAN_ISLAND_STACKS_FILE": str(f), "AGENT_LOOP_WEBHOOK": r.url}
        for k in ("GH_TOKEN", "GITHUB_TOKEN", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env.pop(k, None)
        p = subprocess.run([*SWITCHBOARD, *args], env=env, capture_output=True, text=True, check=False, cwd=tmp_path)
    return p, r.bodies


@rule("SCAN-WAKE-DOORBELL")
@pytest.mark.parametrize(RING_NAMES, RING_CASES, ids=[c.id for c in RING_CASES])
def test_ring(world, ring, stacks, expected_expect, request, tmp_path):
    description = request.node.callspec.id
    if description == "collapse":
        with allure.step(f"Given the recorded world {world} and a full ring (no `unit`)"):
            w = KubeWorld(world)
        with allure.step("When the collapse runs"):
            run = w.run([*COLLAPSE, NS, "--self", SELF], gh=World("pr-board"))
        with allure.step("Then the siblings are deleted and no GitHub call is made"):
            assert [c["name"] for c in run.calls if c.get("op") == "delete-workflow"] == [
                "coordinate-perstack-nk26h", "coordinate-perstack-pm9cg"]
            assert run.gh_run.calls == [] and run.rc == 0  # type: ignore[attr-defined]
        return
    args, file, refuse, bodies, stdout, warned = ROWS[description]
    with allure.step(f"Given the ring {args} over the stack file {[(s['name'], s['graduated']) for s in file]}"):
        names = {s["name"] for s in file}
        assert all(t in names for t in ticks(stacks) if t not in ("elsewhere",)), stacks  # the cell names the file's stacks
    with allure.step("When the switchboard runs"):
        p, rung = run_switchboard(args, file, tmp_path, refuse)
    with allure.step(f"Then it rings {len(bodies)} time(s), prints {stdout} and exits 0"):
        assert p.returncode == 0, p.stderr
        assert [{k: v for k, v in b.items() if k != "path"} for b in rung] == bodies
        assert all(b["path"] == "/coordinate" for b in rung)
        assert [line for line in p.stdout.splitlines() if line.startswith("report ")] == stdout
    with allure.step(f"And the no-scan-path warning is {'printed' if warned else 'not printed'}"):
        assert (re.search(r"stack newborn is NOT graduated", p.stderr) is not None) == warned


def test_every_ring_row_has_a_case():
    described = {c.id for c in RING_CASES}
    assert described == set(ROWS) | {"collapse"}
