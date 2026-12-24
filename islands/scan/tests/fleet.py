"""The fleet clause's test rig (specs/scan-decision.md §SCAN-CLAUSE-FLEET): a replay-family world served to a component process.

The family worlds under `agents/replay/fixtures/` are read-only: a run copies one into a temp dir, lays the answers a component's
write needs over the copy (the REST create of a filing answers its number), and drives the component with the harness's own `gh`
stub (`agents/replay/stubs/gh`) first on PATH — the way `tests/replay.py` drives the old member. The cooled-cell read is answered by
a local HTTP server standing for Prometheus: `Prometheus.samples` is what `gateway_cell_cooled_until_seconds` holds, `Prometheus.fails`
makes the query fail.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .replay import FIXTURES, ROOT, STUBS, UNSET

FAMILY = FIXTURES / "fleet-reader-rekey"
NOW = 1788285600  # the family's DATE_TS (2026-09-01T18:00:00Z)
SLUG = "teststuffstash/homelab"
FILING = 4001
LIST_SHIM = r'''#!/usr/bin/env python3
"""The fleet rig's `gh`: a list read is answered by the world's recording of that list, whatever call made it; every other call goes to the harness stub."""
import json, os, sys
a = sys.argv[1:]
if a[:2] in (["issue", "list"], ["pr", "list"]):
    def opt(name):
        return a[a.index(name) + 1] if name in a else None
    open(os.environ["REPLAY_ACTIONS"], "a").write("CALL gh " + " ".join(a) + "\n")
    if a[0] == "pr":
        name, key = "pr-list-openall.json", "prs-open"
    elif "--search" in a:
        name, key = ("issue-list-closed.json" if opt("--state") == "closed" else "issue-list.json"), "filings"
    else:
        name, key = os.environ.get("FLEET_OPEN_ISSUES", "issue-list-openall.json"), "issues-open"
    path = os.path.join(os.environ["REPLAY_WORLD"], "gh", name)
    if key in os.environ.get("FLEET_LIST_FAILS", "").split(",") or (a[0] == "pr" and not os.path.exists(path)):
        sys.stderr.write("gh: list read failed\n")
        sys.exit(1)
    data = json.load(open(path)) if os.path.exists(path) else []  # a world holding no open issue list answers empty
    fields = opt("--json").split(",")
    print(json.dumps([{k: e.get(k) for k in fields} for e in data]))
    sys.exit(0)
os.execv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gh-stub"), ["gh-stub", *a])
'''
CREATE = f"gh/api-repos-{SLUG.replace('/', '-')}-issues.json"


class Prometheus:
    """A stand-in for the query endpoint: answers `/api/v1/query` with the samples, or fails."""

    def __init__(self) -> None:
        self.samples: list[tuple[str, str, str, float]] = []  # rail, model, provider, value
        self.fails = False
        self.queries: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.queries.append(self.path)
                if outer.fails:
                    self.send_response(500)
                    self.end_headers()
                    return
                result = [{"metric": {"__name__": "gateway_cell_cooled_until_seconds", "rail": r, "model": m, "provider": p},
                           "value": [NOW, str(v)]} for r, m, p, v in outer.samples]
                body = json.dumps({"status": "success", "data": {"resultType": "vector", "result": result}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):  # noqa: D102
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@dataclass
class Out:
    rc: int
    lines: list[str]
    stderr: str
    calls: list[str] = field(default_factory=list)

    @property
    def writes(self) -> list[str]:
        return [c for c in self.calls if " -X POST " in c or " -X DELETE " in c or " -X PATCH " in c or c.startswith(("CALL gh issue create", "CALL gh issue comment", "CALL gh pr comment"))]


def env_for(world: Path, actions: Path, bin_dir: Path, extra: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in UNSET}
    env.update(REPLAY_WORLD=str(world), REPLAY_ACTIONS=str(actions), REPLAY_STUB_DIR=str(STUBS), REPLAY_ROOT=str(ROOT),
               PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}", **extra)
    return env


def run_component(world_dir: Path, module: str, args: list[str], *, env: dict[str, str] | None = None, create: bool = True) -> Out:
    """Run `python -m <module> <args>` over a copy of the replay world, with `{world}` in `args` the copy's path."""
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        world = tmp / "world"
        shutil.copytree(world_dir, world)
        if create:
            (world / CREATE).write_text(json.dumps({"number": FILING}))
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        shutil.copy(STUBS / "gh", bin_dir / "gh-stub")
        (bin_dir / "gh").write_text(LIST_SHIM, "utf-8")
        for f in ("gh", "gh-stub"):
            (bin_dir / f).chmod(0o755)
        actions = tmp / "actions"
        actions.write_bytes(b"")
        p = subprocess.run([sys.executable, "-m", module, *[a.replace("{world}", str(world)) for a in args]],
                           capture_output=True, text=True, env=env_for(world, actions, bin_dir, env or {}), restore_signals=False)
        return Out(p.returncode, p.stdout.splitlines(), p.stderr, actions.read_text("utf-8").splitlines())


# ── a stateful `gh` for the second-run checks ─────────────────────────────────────────────────────

FAKE = r'''#!/usr/bin/env python3
import json, sys
S = "%(state)s"
st = json.load(open(S))
a = sys.argv[1:]
open("%(log)s", "a").write(json.dumps(a) + "\n")
def save(): json.dump(st, open(S, "w"))
def ok(x=None):
    if x is not None: print(json.dumps(x))
    save(); sys.exit(0)
fields = {}
i = 0
while i < len(a):
    if a[i] == "-f": k, _, v = a[i + 1].partition("="); fields.setdefault(k, []).append(v); i += 2
    else: i += 1
if a[0] == "api":
    path = [x for x in a[1:] if x.startswith("repos/")][0].split("?")[0]
    post = "-X" in a and a[a.index("-X") + 1] == "POST"
    parts = path.split("/")[3:]  # after repos/o/r
    if parts == ["issues"] and post:
        n = max(map(int, st["issues"])) + 1
        st["issues"][str(n)] = {"title": fields["title"][0], "labels": fields.get("labels[]", []), "comments": [], "open": True}
        ok({"number": n})
    n = parts[1]
    if parts[2:] == ["comments"] and post:
        st["issues"][n]["comments"].append({"body": fields["body"][0], "created_at": "2026-09-01T17:00:00Z"}); ok()
    if parts[2:] == ["comments"]:
        ok(st["issues"][n]["comments"])
    if parts[2:] == ["labels"] and post:
        st["issues"][n]["labels"] += [x for x in fields["labels[]"] if x not in st["issues"][n]["labels"]]; ok()
if a[:2] == ["issue", "list"]:
    filing = lambda v: v["title"][:10] in ("fleet-stri", "model-nomi")
    if "--search" in a:
        ok([{"number": int(n), "title": v["title"], "closedAt": v.get("closedAt")} for n, v in st["issues"].items()
            if v["open"] == (a[a.index("--state") + 1] == "open") and filing(v)])
    ok([{"number": int(n), "labels": [{"name": x} for x in v["labels"]]} for n, v in st["issues"].items() if v["open"] and not filing(v)])
sys.stderr.write("unfaked: %%s\n" %% a); sys.exit(1)
'''


class Stateful:
    """A `gh` that holds issues, labels and comments between runs: the strike comments of a replay world to begin with."""

    def __init__(self, tmp: Path, world: Path) -> None:
        self.tmp, self.world = tmp, world
        issues = {}
        for e in json.loads((world / "gh" / "issue-list-openall.json").read_text("utf-8")):
            n = e["number"]
            comments = json.loads((world / "gh" / f"api-repos-{SLUG.replace('/', '-')}-issues-{n}-comments-per-page-100.json").read_text("utf-8"))
            issues[str(n)] = {"title": e["title"], "labels": [x["name"] for x in e["labels"]], "comments": comments, "open": True}
        self.state, self.log = tmp / "state.json", tmp / "log"
        self.state.write_text(json.dumps({"issues": issues}))
        self.log.write_text("")
        self.bin = tmp / "bin"
        self.bin.mkdir()
        (self.bin / "gh").write_text(FAKE % {"state": self.state, "log": self.log})
        (self.bin / "gh").chmod(0o755)

    def run(self, module: str, args: list[str], env: dict[str, str]) -> list[str]:
        """One run; the calls it made that wrote."""
        before = len(self.log.read_text("utf-8").splitlines())
        env = {k: v for k, v in os.environ.items() if k not in UNSET} | {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", **env}
        p = subprocess.run([sys.executable, "-m", module, *args], capture_output=True, text=True, env=env)
        assert p.returncode == 0, p.stderr
        calls = [" ".join(json.loads(line)) for line in self.log.read_text("utf-8").splitlines()[before:]]
        return [c for c in calls if "-X POST" in c]
