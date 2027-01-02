"""SCAN-WAKE-DOORBELL (specs/scan-decision.md): the collapse over the recorded world `kube-workflows`, the switchboard over a stack file.

One case per row of `What does the collapse delete?` and of `What does a ring cause?`; the description cell is the case id
verbatim, every other header cell a parameter read through tests/page.py and decoded here. The collapse rows run
`python -m scan_island.scan.wake.collapse` over `kube-workflows` and a `gh` world no row may call; the switchboard rows
run `python -m scan_island.scan.wake.switchboard` over the stack file the row's `stacks` cell states, its ring a double
of `POST /coordinate` that records each body. Nothing reaches the EventSource or the cluster. The rows of
`Which ring starts the switchboard?` run the Sensor's own filter, lifted out of `coordinate-argo.yaml`, in Lua 5.1.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import allure
import pytest

from .kube_world import KubeWorld
from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule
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


def stack(name: str, graduated: bool | None, *repos: str) -> dict:
    """A stacks-file entry; `None` leaves the `graduated` key out."""
    return {"name": name, **({} if graduated is None else {"graduated": graduated}), "repos": list(repos)}


HOLDS = {"graduated: true": True, "graduated: false": False, "no graduated key": None}
ENTRY = re.compile(r"`([^`]+)` \(`?(graduated: true|graduated: false|no graduated key)`?\) owning ((?:`[^`]+`(?:, )?)+)")
RUNG = re.compile(r"`([^`]+)` rung with `(\{[^`]*\})`")


def stacks_of(cell: str) -> list[dict]:
    """The stack file the `stacks` cell states: its stacks, in the cell's order, and no other."""
    found = [stack(name, HOLDS[holds], *ticks(repos)) for name, holds, repos in ENTRY.findall(cell)]
    assert found and len(found) == cell.count(" owning "), cell
    return found


# per row: the switchboard's arguments, as its `ring` cell states them; the stack file and the outcome are read off the cells
ARGS = {
    "⚖ switchboard-capacity": ["--source", "capacity", "--rail", "go"],
    "⚖ switchboard-fanout": ["--repo", "all"],
    "switchboard-routed": ["--repo", "all", "--loop-ns", "circles-agents"],
    "switchboard-unit": ["--unit", "changes-requested|circles|pr-9"],
    "⚖ switchboard-unit-not-graduated": ["--unit", "changes-requested|newborn-app|pr-4"],
    "fanout": ["--repo", "all"],
    "⚖ switchboard-no-graduated-key": ["--repo", "all"],
    "⚖ switchboard-unit-unrouted": ["--unit", "changes-requested|elsewhere|pr-1"],
    "⚖ switchboard-ring-refused": ["--repo", "all"],
    "⚖ switchboard-full-ring-names-repo": ["--repo", "snore-recorder"],
    "⚖ switchboard-full-ring-unrouted": ["--repo", "elsewhere"],
}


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
    args = ARGS[description]
    with allure.step(f"Given the ring {args} over the stack file of the cell: {stacks}"):
        # `—` in `stacks`: the outcome does not read the list, so any readable file serves
        file = [stack("circles", True, "circles-iac", "circles")] if stacks == "—" else stacks_of(stacks)
    refuse = tuple(re.findall(r"the ring to `([^`]+)` refused", stacks))
    cell = expected_expect
    rung_cells = [(name, json.loads(body)) for name, body in RUNG.findall(cell)]
    bodies = [body for _, body in rung_cells]
    assert [name for name, _ in rung_cells] == [body["stack"] for body in bodies], cell
    assert bodies or "nothing rung" in cell, cell
    stdout = [t for t in ticks(cell) if t.startswith("report ")]
    with allure.step("When the switchboard runs"):
        p, rung = run_switchboard(args, file, tmp_path, refuse)
    with allure.step(f"Then it rings {bodies}, prints {stdout} and exits 0"):
        assert p.returncode == 0, p.stderr
        assert [{k: v for k, v in b.items() if k != "path"} for b in rung if b["stack"] not in refuse] == bodies
        assert [b["stack"] for b in rung] == [*(b["stack"] for b in bodies), *refuse]
        assert all(b["path"] == "/coordinate" for b in rung)
        assert [line for line in p.stdout.splitlines() if line.startswith("report ")] == stdout
    if "no warning" in cell:
        with allure.step("And standard error names no stack"):
            assert not [line for line in p.stderr.splitlines() if any(s["name"] in line for s in file)], p.stderr


@pytest.mark.parametrize(
    ("args", "rung"),
    [
        pytest.param([], ["circles", "sleep"], id="missing-repo"),
        pytest.param(["--repo", ""], ["circles", "sleep"], id="empty-repo"),
        pytest.param(["--repo", "elsewhere", "--source", "capacity", "--rail", "go"], ["circles", "sleep"], id="capacity-ignores-repo"),
        pytest.param(["--repo", "circles", "--unit", "changes-requested|snore-recorder|pr-7"], ["sleep"], id="unit-ignores-repo"),
    ],
)
def test_what_repo_does_not_decide(args, rung, tmp_path):
    stacks = [stack("circles", True, "circles"), stack("sleep", True, "snore-recorder")]
    p, bodies = run_switchboard(args, stacks, tmp_path)
    assert p.returncode == 0, p.stderr
    assert [b["stack"] for b in bodies] == rung


def test_every_ring_row_has_a_case():
    described = {c.id for c in RING_CASES}
    assert described == set(ARGS) | {"collapse"}


# ── the Sensor's filter ──────────────────────────────────────────────────────────────────────────────────

MANIFEST = ISLAND.parent.parent / "agents" / "coordinator" / "coordinate-argo.yaml"
FILTER_Q = "Which ring starts the switchboard?"
FILTER_NAMES, FILTER_CASES = params(TABLES, FILTER_Q)
# as argo-events runs it: the script is a chunk with the global `event`, and its last value decides; no boolean, no ring
LUA = """
local chunk = assert(loadstring(io.read("*a")))
local function pack(...) return select("#", ...), {...} end
local n, values = pack(chunk())
if n == 0 or type(values[n]) ~= "boolean" then error("the last value is not true or false") end
io.write(tostring(values[n]))
"""


def filter_script(manifest: str) -> str:
    """`filters.script` of the Sensor's dependency `coordinate-dep`, read by indentation (the island has no YAML reader)."""
    [sensor] = [d for d in re.split(r"(?m)^---$", manifest) if re.search(r"(?m)^kind: Sensor$", d)]
    found = re.search(r"(?m)^    - name: coordinate-dep\n((?:(?:      .*| *#.*|)\n)*)", sensor)
    assert found, "the Sensor has no dependency `coordinate-dep`"
    block = re.search(r"(?m)^      filters:\n(?:        .*\n|\n)*?        script: \|\n((?:          .*\n|\n)+)", found[1])
    assert block, "`coordinate-dep` has no `filters.script`"
    return textwrap.dedent(block[1])


def lua_value(value: object) -> str:
    """A JSON value as the Lua literal argo-events hands the script: a `null` key is left out of its table."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"[{json.dumps(k)}] = {lua_value(v)}" for k, v in value.items() if v is not None) + "}"
    assert isinstance(value, str), value
    return json.dumps(value)


def run_filter(script: str, event: dict) -> subprocess.CompletedProcess[str]:
    harness = f"event = {lua_value(event)}\n{LUA}"
    return subprocess.run(["lua", "-e", harness], input=script, capture_output=True, text=True, check=False)


@rule("SCAN-WAKE-DOORBELL")
@pytest.mark.parametrize(FILTER_NAMES, FILTER_CASES, ids=[c.id for c in FILTER_CASES])
def test_which_ring_starts_the_switchboard(world, event, expected_starts):
    assert world == "—"
    [text] = ticks(event)
    with allure.step(f"Given the filter of `coordinate-dep` in {MANIFEST.name} and the event {text}"):
        script = filter_script(MANIFEST.read_text("utf-8"))
    with allure.step("When the filter runs"):
        p = run_filter(script, json.loads(text))
    with allure.step(f"Then the switchboard starts: {expected_starts}"):
        assert p.returncode == 0, p.stderr
        assert p.stdout == {"yes": "true", "no": "false"}[expected_starts]


@pytest.mark.parametrize(
    "script",
    [
        pytest.param("return event.body.loop_ns ==", id="does-not-parse"),
        pytest.param("return event.body.loop_ns == nil", id="raises-without-a-body"),
        pytest.param("local ns = event.body", id="returns-nothing"),
        pytest.param('return "yes"', id="returns-no-boolean"),
    ],
)
def test_control_a_broken_filter_fails(script):
    assert run_filter(script, {}).returncode != 0


def test_control_a_manifest_without_a_script_fails():
    bare = re.sub(r"(?m)^        script: \|$", "        other: |", MANIFEST.read_text("utf-8"))
    with pytest.raises(AssertionError, match="no `filters.script`"):
        filter_script(bare)
