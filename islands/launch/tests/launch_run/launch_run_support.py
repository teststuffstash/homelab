"""The stand-ins of the launch run's cases.

`run_standins` starts the command with a `launch` package in front of the island's whose `dispatch_run` and
`follow_run` record how they were started and leave what the case says; every other module is the island's.
`run_both` starts it with the island's own two runs, a `gh` and a `kubectl` on PATH and one server on 127.0.0.1
that is the gateway, the Pushgateway and the doorbell. In both, a call of `gh` or `kubectl` by the command itself
and a file it leaves behind fail the case. `AGENT_PUSHGATEWAY_URL` is empty unless a case names a stand-in.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from conftest import REPO
from worlds import load_stack_world, load_world

ISLAND = REPO / "islands" / "launch"
PAGE = ISLAND / "specs" / "launch-run.md"
GH_SECRET = "ghp_standin-secret-token-0123456789"
CALLER_SECRET = "caller-standin-secret-0123456789"
NAMED = ("GROUND_RULES_FILE", "AGENT_BASE_IMAGE", "AGENT_DIND_IMAGE", "AGENT_GATEWAY_ATTEMPT")
PINS = "AGENT_BASE_IMAGE=r/base:1\nAGENT_DIND_IMAGE=r/dind:1\n"
BASE_ARGV = ["homelab", "--task", "issue-42", "--round", "2", "--recipe", ".agents/fix.yaml"]

STAND_IN_RUN = """import json, os, signal, stat, sys, time

NAME = {name!r}
args = sys.argv[1:]
cut = args.index("--")
opts = dict(zip(args[:cut:2], args[1:cut:2]))
log, root = os.environ["STANDIN_LOG"], os.environ["STANDIN_ROOT"]


def note(entry):
    with open(log, "a") as handle:
        handle.write(json.dumps(entry) + "\\n")


with open(log) as handle:
    before = sum(1 for line in handle if json.loads(line)["name"] == NAME)
step = json.loads(os.environ["STANDIN_PLAN"])[NAME][before]


def stopped(signum, _frame):
    note({{"name": "signal", "signum": signum}})
    os._exit(0)


signal.signal(signal.SIGTERM, stopped)
signal.signal(signal.SIGINT, stopped)
note({{"name": NAME, "argv": args[cut + 1:], "opts": opts, "env": {{k: os.environ.get(k) for k in {named!r}}},
      "mode": stat.S_IMODE(os.stat(os.path.dirname(opts["--out"])).st_mode)}})
sys.stderr.write(step.get("stderr", ""))
sys.stderr.flush()
sys.stdout.write(step.get("stdout", ""))
sys.stdout.flush()
if step.get("until"):
    while not os.path.exists(os.path.join(root, step["until"])):
        time.sleep(0.02)
if step.get("records") is not None and step.get("stop") != "before":
    with open(opts["--out"], "w") as handle:
        handle.write("".join(n + "\\0" + v + "\\0" for n, v in step["records"]))
if step.get("stop"):
    open(os.path.join(root, "ready"), "w").close()
    time.sleep(60)
    sys.exit(3)
"""

FORBIDDEN = """#!{python}
import json, os, sys
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"name": "forbidden", "argv": sys.argv}}) + "\\n")
sys.exit(99)
"""


def created() -> dict:
    return {"records": [["LINE", "x"], ["BIND", "homelab/sa/pod"], ["SESSION", "s-1"], ["GATEWAY", "http://gw"],
                        ["HARNESS", "claude"], ["RAIL", "anthropic"], ["CREATED", "1000"], ["GATES", "7"],
                        ["OUTCOME", "created"]]}


def ended_dispatch(outcome: str, rc: str) -> dict:
    return {"records": [["LINE", "x"], ["EXIT", rc], ["OUTCOME", outcome]]}


def followed(outcome: str = "ended", again: str | None = None) -> dict:
    records = [["CLASS", "clean"]] + ([["AGAIN", again]] if again else [])
    return {"records": [*records, ["OUTCOME", outcome]]}


@dataclass
class Result:
    rc: int
    stdout: str
    stderr: str
    entries: list[dict]
    root: Path

    def of(self, name: str) -> list[dict]:
        return [e for e in self.entries if e["name"] == name]


def _write_script(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _finish(cmd: list[str], env: dict[str, str], root: Path, during: Callable | None) -> tuple[int, str, str]:
    process = subprocess.Popen(cmd, env=env, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    try:
        first = during(process) if during else ""
        stdout, stderr = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    return process.returncode, (first or "") + stdout, stderr


def _env(root: Path, path: str) -> dict[str, str]:
    (root / "tmp").mkdir()
    (root / "token").write_text(CALLER_SECRET + "\n", encoding="utf-8")
    (root / "calls.log").touch()
    return {
        "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
        "HOME": str(root),
        "TMPDIR": str(root / "tmp"),
        "PYTHONPATH": path,
        "PYTHONDONTWRITEBYTECODE": "1",
        "STANDIN_LOG": str(root / "calls.log"),
        "STANDIN_ROOT": str(root),
        "GH_TOKEN": GH_SECRET,
        "GITHUB_TOKEN": GH_SECRET,
        "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(root / "token"),
        "AGENT_PUSHGATEWAY_URL": "",  # no report leaves a case that names no stand-in for it
    }


def _result(root: Path, rc: int, stdout: str, stderr: str) -> Result:
    entries = [json.loads(x) for x in (root / "calls.log").read_text().splitlines()]
    assert [e for e in entries if e["name"] == "forbidden"] == [], stderr
    assert list((root / "tmp").iterdir()) == [], "a file is left behind"
    said = [stdout, stderr, *(word for e in entries for word in e.get("argv", []))]
    assert not [s for s in said if GH_SECRET in s or CALLER_SECRET in s]
    return Result(rc, stdout, stderr, entries, root)


def stop_when_ready(signum: int = signal.SIGTERM) -> Callable:
    def during(process) -> None:
        ready = Path(process.args[process.args.index("--checkout") + 1]) / "ready"
        deadline = time.monotonic() + 60
        while not ready.exists():
            assert time.monotonic() < deadline and process.poll() is None, "no run waited to be stopped"
            time.sleep(0.02)
        process.send_signal(signum)

    return during


def run_standins(root: Path, dispatch: list[dict], follow: list[dict], argv: list[str] | None = None,
                 env: dict[str, str] | None = None, images: str | None = PINS, during: Callable | None = None,
                 command: list[str] | None = None, launcher: list[str] | None = None) -> Result:
    """`root` is the checkout and holds everything the case makes. `launcher` = the whole command line before the
    launcher's argv, in place of the launch run's own."""
    package = root / "standins" / "launch"
    package.mkdir(parents=True)
    real = str(ISLAND / "src" / "launch")
    (package / "__init__.py").write_text(f"__path__.append({real!r})\n")
    for name, module in (("dispatch", "dispatch_run"), ("follow", "follow_run")):
        (package / f"{module}.py").write_text(STAND_IN_RUN.format(name=name, named=NAMED))
    (root / "bin").mkdir()
    for name in ("gh", "kubectl"):
        _write_script(root / "bin" / name, FORBIDDEN.format(python=sys.executable))
    if images is not None:
        (root / "argocd" / "components" / "agent-images").mkdir(parents=True)
        (root / "argocd" / "components" / "agent-images" / "images.env").write_text(images)
    full = {**_env(root, str(root / "standins")), **(env or {}),
            "STANDIN_PLAN": json.dumps({"dispatch": dispatch, "follow": follow})}
    given = BASE_ARGV if argv is None else argv
    start = [sys.executable, "-m", "launch.launch_run",
             *(["--checkout", str(root), "--"] if command is None else command)]
    cmd = [*(start if launcher is None else launcher), *given]
    return _result(root, *_finish(cmd, full, root, during))


class Pushgateway:
    """A stand-in Pushgateway that records each request and answers `status`."""

    def __init__(self, status: int = 200) -> None:
        self.requests: list[tuple[str, str, str]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def _record(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                outer.requests.append((self.command, self.path, body))
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = do_PUT = do_DELETE = _record

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self) -> Pushgateway:
        return self

    def __exit__(self, *_exc) -> None:
        self.server.shutdown()
        self.server.server_close()


# ── with both runs ──────────────────────────────────────────────────────────────────────────────

BOTH_GH = """#!{python}
import json, os, sys
if "launch.launch_run" in open("/proc/%d/cmdline" % os.getppid()).read():
    key = None
    name = "forbidden"
else:
    key = sys.argv[3] if sys.argv[1:3] == ["api", "--include"] else None
    name = "gh"
answer = json.load(open(os.environ["STANDIN_WORLD"])).get(key)
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"name": name, "argv": sys.argv[1:], "stated": answer is not None}}) + "\\n")
if answer is None:
    sys.exit(99)
sys.stdout.write("HTTP/2.0 %d Status\\r\\nContent-Type: application/json\\r\\n\\r\\n%s" % (answer["status"], answer["body"]))
sys.exit(answer["exit"])
"""

BOTH_KUBECTL = """#!{python}
import json, os, sys
args = sys.argv[1:]
named = [a for a in args if a.startswith("agent-homelab-")]  # the ride's pod, whichever name it has
state_path = os.path.join(os.environ["STANDIN_ROOT"], "state.json")
state = json.load(open(state_path))
own = "launch.launch_run" in open("/proc/%d/cmdline" % os.getppid()).read()
pod = named[0] if named else "agent-homelab-issue-4300-r1"
key, out, rc = None, "", 0
if args == ["get", "agentstacks.platform.teststuff.net", "-o", "json"]:
    key, out = "claims", json.dumps({{"items": [{{"spec": {{"repos": [{{"name": "homelab", "fixer": {{}}}}]}}}}]}})
elif args[:2] == ["-n", "homelab"]:
    verb = args[2:]
    read = ["get", "pod", pod, "--ignore-not-found", "-o"]
    if verb[:2] == ["get", "pods"]:
        items = [{{"metadata": {{"name": pod}}, "status": {{"phase": "Succeeded"}}}}] if state["pod"] else []
        key, out = "pods", json.dumps({{"items": items}})
    elif verb == ["create", "-f", "-"]:
        kind = json.loads(sys.stdin.read())["kind"]
        key = "create " + kind
        if kind == "Pod":
            state["pod"], state["made"] = True, state["made"] + 1
    elif verb[:2] == ["get", "pvc"]:
        key, rc = "uv claim", 1
    elif verb == read + ["jsonpath={{.status.phase}}"]:
        key, out = "phase", "Succeeded" if state["pod"] else ""
    elif verb == ["get", "pod", pod, "-o", "jsonpath={{.metadata.uid}}"]:
        key, out = "pod uid", "u-1"
    elif verb == read + ["json"]:
        key, out = "pod", json.dumps({{"kind": "Pod", "status": {{"phase": "Succeeded"}}}}) if state["pod"] else ""
    elif verb[:2] in (["patch", "configmap"], ["delete", "configmap"]):
        key = " ".join(verb[:2])
    elif verb[:2] == ["delete", "pod"]:
        key, state["pod"] = "delete pod", False
    elif verb[:1] == ["wait"]:
        key = "wait"
    elif verb[0] == "logs" and verb[-1] == pod and state["pod"]:
        status = state["logs"][state["made"] - 1]
        key, out = "logs", "AGENT_RUN_STATS " + json.dumps({{"exit_status": status}}) + "\\n"
json.dump(state, open(state_path, "w"))
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"name": "forbidden" if own else "kubectl", "key": key, "argv": args,
                             "stated": key is not None}}) + "\\n")
if key is None:
    sys.exit(99)
sys.stdout.write(out)
sys.exit(rc)
"""


def run_both(root: Path, argv: list[str], gateway: list[str], logs: list[str], gh: dict, recipe: str,
             admitted: dict | None = None, extra: dict[str, str] | None = None) -> Result:
    """`gateway` = the world of each admission, then the worlds of the outcomes, in turn; `gh` = the answer of
    each path; `recipe` = the text of `.agents/fix.yaml`; `admitted` = the admission's answer in place of the
    first world's; `extra` = further variables."""
    admit, outcomes = admitted or load_world(gateway[0]), [load_world(w) for w in gateway[1:]]
    log = root / "calls.log"
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _send(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            name, status, payload = "unstated", 404, {}
            if self.command == "POST" and self.path == "/sessions":
                name, status, payload = "admission", admit.get("status"), admit.get("body")
            elif self.command == "POST" and self.path == "/sessions/s-coord-1/outcome" and outcomes:
                reply = outcomes[min(len(sent), len(outcomes) - 1)]
                sent.append(reply)
                name, status, payload = "outcome", reply.get("status"), reply.get("body")
            elif self.command == "DELETE" and self.path == "/sessions/s-coord-1":
                name, status = "release", 200
            elif self.command == "POST" and self.path == "/coordinate":
                name, status = "ring", 200
            elif self.command == "POST" and self.path.startswith("/metrics/job/agent_run_phase/"):
                name, status = "push", 200
            elif self.command == "PUT" and self.path == "/metrics/job/launch_island_member/member/ride-end/repo/homelab":
                name, status = "report", 200
            with log.open("a") as handle:
                handle.write(json.dumps({"name": name, "body": body if name in ("admission", "outcome") else ""}) + "\n")
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_DELETE = do_PUT = _send

    (root / "agents").mkdir()
    for name in ("issue_body.py", "footprint.sh", "recipe-lint.sh", "pr-open.sh", "ground-rules.md"):
        shutil.copy(REPO / "agents" / name, root / "agents" / name)
    (root / "agents" / "stacks.json").write_text(json.dumps({"stacks": [load_stack_world("stack-platform").get("row")]}))
    (root / ".agents").mkdir()
    (root / ".agents" / "fix.yaml").write_text(recipe)
    (root / "bin").mkdir()
    _write_script(root / "bin" / "gh", BOTH_GH.format(python=sys.executable))
    _write_script(root / "bin" / "kubectl", BOTH_KUBECTL.format(python=sys.executable))
    (root / "world.json").write_text(json.dumps(gh))
    (root / "state.json").write_text(json.dumps({"pod": False, "made": 0, "logs": logs}))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    env = {**_env(root, str(ISLAND / "src")), "STANDIN_WORLD": str(root / "world.json"), "AGENT_STACK_CACHE": "0",
           "AGENT_GATEWAY_URL": url, "AGENT_PUSHGATEWAY_URL": url, "AGENT_LOOP_WEBHOOK": url,
           "LAUNCH_ISLAND_REGISTRY_URL": url, **(extra or {})}
    cmd = [sys.executable, "-m", "launch.launch_run", "--checkout", str(root), "--", *argv]
    try:
        done = _finish(cmd, env, root, None)
    finally:
        server.shutdown()
        server.server_close()
    result = _result(root, *done)
    bad = [e for e in result.entries if e["name"] == "unstated" or e.get("stated") is False]
    assert bad == [], (bad, result.stderr)
    return result
