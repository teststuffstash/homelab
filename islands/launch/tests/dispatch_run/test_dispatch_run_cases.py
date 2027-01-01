"""LAUNCH-DISPATCH-RUN: the rows of the page's tables — one case per row, each starting the command as a
process. `gh` and `kubectl` are stand-ins on PATH; the gateway and the Pushgateway are one stand-in server on
127.0.0.1; all of them write to one log, so the order of the calls is the log's. A case is the legend's base case
changed by its row's `differs` cell; a call that no stand-in has an answer for fails it.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import allure
import pytest

from conftest import REPO, rule
from gh_worlds import world_answers
from launch.dispatch_run import _kubectl
from launch.pod_gate import Kubectl, PodGate
from page import table_under
from worlds import load_stack_world, load_world

ISLAND = REPO / "islands" / "launch"
PAGE = ISLAND / "specs" / "dispatch-run.md"
R = "/repos/teststuffstash/homelab"
GH_SECRET = "ghp_standin-secret-token-0123456789"
CALLER_SECRET = "caller-standin-secret-0123456789"
FILES = ("issue_body.py", "footprint.sh", "recipe-lint.sh", "pr-open.sh")
MARKER = "{{PLATFORM_ENV_CARD}}"

ANSWERS = table_under("What a run answers", page=PAGE)
CALLS = table_under("Which calls a dispatch makes", page=PAGE)
REACHES = table_under("What reaches the pod", page=PAGE)
VOLUMES = table_under("A claim's image volumes", page=PAGE)
COMMANDS = table_under("A command of the caller's own", page=PAGE)
ENTRY = {"name": "corpus", "mountPath": "/corpus",
         "reference": "registry.teststuff.net/oracle-fleet/ert-corpus@sha256:"
                      "d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0"}
MANIFEST_CALL = "HEAD /v2/oracle-fleet/ert-corpus/manifests/" + ENTRY["reference"].partition("@")[2]

STAND_IN = """#!{python}
import json, os, sys, time
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
world = json.load(open(os.environ["STANDIN_WORLD"]))
stdin = None
key = None
any_bytes = name == "gh" and args[3:] == ["--allow-escape-sequences"]
if name == "gh" and (len(args) == 3 or any_bytes) and args[:2] == ["api", "--include"]:
    key = args[2]
elif name == "kubectl" and args == ["get", "agentstacks.platform.teststuff.net", "-o", "json"]:
    key = "claims"
elif name == "kubectl" and args[:1] == ["-n"]:
    ns, verb = args[1], args[2:]
    pod = "agent-" + ns + "-"
    if verb == ["get", "pods", "-l", "app=agent-session,project=" + ns, "-o", "json"]:
        key = "pods"
    elif verb == ["create", "-f", "-"]:
        stdin = sys.stdin.read()
        key = "create configmap" if json.loads(stdin)["kind"] == "ConfigMap" else "create pod"
    elif verb == ["get", "pvc", "agent-uv-cache"]:
        key = "uv claim"
    elif verb[:2] == ["get", "pod"] and verb[2].startswith(pod) and verb[-1] == "jsonpath={{.status.phase}}":
        key = "phase"
    elif verb[:2] == ["get", "pod"] and verb[2].startswith(pod) and verb[-1].endswith("/gateway-session}}"):
        key = "phase and session"
    elif verb[:2] == ["get", "pod"] and verb[2].startswith(pod) and verb[-1] == "jsonpath={{.metadata.uid}}":
        key = "pod uid"
    elif verb[:2] == ["patch", "configmap"]:
        key = "patch configmap"
    elif verb[:2] == ["delete", "configmap"]:
        key = "delete configmap"
answer = world.get(key if name == "gh" else "kubectl " + str(key))
with open(os.environ["STANDIN_LOG"]) as handle:
    before = sum(1 for line in handle if json.loads(line)["key"] == key)
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"key": key, "argv": [name, *args], "stdin": stdin, "stated": answer is not None}}) + "\\n")
if answer is None:
    sys.exit(99)
if isinstance(answer, list):
    answer = answer[min(before, len(answer) - 1)]
if answer.get("hang"):
    time.sleep(60)
if name == "gh":
    if answer["status"] is not None:
        extra = bytes.fromhex(answer.get("hex", ""))  # bytes no JSON string holds
        if b"\\x1b" in extra and not any_bytes:  # as gh does: the status and the headers, no body, exit 1
            sys.stdout.write("HTTP/2.0 %d Status\\r\\nContent-Type: application/json\\r\\n\\r\\n" % answer["status"])
            sys.exit(1)
        sys.stdout.write("HTTP/2.0 %d Status\\r\\nContent-Type: application/json\\r\\n\\r\\n%s" % (answer["status"], answer["body"]))
        sys.stdout.flush()
        sys.stdout.buffer.write(extra)
else:
    sys.stdout.write(answer.get("out", ""))
    sys.stderr.write(answer.get("err", ""))
sys.exit(answer["exit"])
"""


def gh(status: int, body) -> dict:
    return {"status": status, "body": body if isinstance(body, str) else json.dumps(body),
            "exit": 0 if status < 300 else 1}


def kube(out: str = "", exit_: int = 0, err: str = "") -> dict:
    return {"out": out, "exit": exit_, "err": err}


def issue(n: int, body: str = "x", labels: tuple[str, ...] = ()) -> dict:
    return {"number": n, "title": "t", "state": "open", "labels": [{"name": x} for x in labels], "body": body}


def claims(fixer: dict) -> dict:
    return kube(json.dumps({"items": [{"spec": {"repos": [{"name": "homelab", "fixer": fixer}]}}]}))


def recipe_text(title: str) -> str:
    return f'version: "1.0.0"\ntitle: {title}\ninstructions: |\n  {MARKER}\n  The {title} recipe.\n'


def gateway_reply(world_id: str) -> tuple[int, dict]:
    world = load_world(world_id)
    return world.get("status"), world.get("body")


@dataclass
class Case:
    """The legend's base case; a row changes it."""

    argv: list[str] = field(default_factory=lambda: ["homelab", "--task", "issue-4300", "--recipe", ".agents/fix.yaml"])
    env: dict[str, str] = field(default_factory=lambda: {"AGENT_STACK_CACHE": "0"})
    standins: dict = field(default_factory=lambda: {
        R + "/issues/4300": gh(200, issue(4300)),
        R + "/issues/4300/comments?per_page=100": gh(200, []),
        R + "/issues/4300/parent": gh(404, {"message": "No parent issue found"}),
        R + "/pulls?state=open&per_page=100": gh(200, []),
        "kubectl pods": kube('{"items": []}'),
        "kubectl claims": claims({}),
        "kubectl uv claim": kube(exit_=1),
        "kubectl phase": kube(),
        "kubectl phase and session": kube(),
        "kubectl create configmap": kube(),
        "kubectl create pod": kube(),
        "kubectl pod uid": kube("u-1"),
        "kubectl patch configmap": kube(),
        "kubectl delete configmap": kube(),
    })
    gateway: tuple[int, dict] | None = None
    recipes: dict[str, str] = field(default_factory=lambda: {"fix.yaml": recipe_text("fix")})
    missing: str | None = None  # a file the checkout lacks
    lint: str | None = None  # the parse check's stand-in
    stop_at: str | None = None  # the call during which the run is told to stop
    manifest: int | None = None  # the status of the LAN registry's manifest answer; None = it is to be asked nothing


def _argv(case: Case, argv: str) -> None:
    case.argv = argv.split()


def _claim_read_fails(case: Case) -> None:
    case.standins["kubectl claims"] = kube(exit_=1)


def _held(case: Case) -> None:
    _, envelope = case.gateway
    case.gateway = (409, {"error": {**envelope["error"], "code": "held"}})


def _live(case: Case) -> None:
    pod = {"metadata": {"name": "agent-homelab-issue-4300-r1"}, "status": {"phase": "Running"}}
    case.standins["kubectl pods"] = kube(json.dumps({"items": [pod]}))


def _lint_fails(case: Case) -> None:
    case.lint = '#!/usr/bin/env bash\necho "recipe-lint: FAIL x" >&2\nexit 1\n'


def _label(case: Case) -> None:
    case.standins[R + "/issues/4300"] = gh(200, issue(4300, labels=("task/build",)))
    case.recipes["build.yaml"] = recipe_text("build")


def _fix_round(case: Case) -> None:
    case.argv = ["homelab", "--task", "issue-4191", "--work-branch", "fix/issue-4191-extra-specs",
                 "--recipe", ".agents/fix.yaml"]
    recorded = world_answers("homelab-4193-fix-round")
    case.standins.update(recorded)
    head = json.loads(recorded[R + "/pulls/4193"]["body"])["head"]
    case.standins[R + "/issues/4191/parent"] = gh(404, {"message": "No parent issue found"})
    case.standins[R + "/pulls?state=open&per_page=100"] = gh(200, [
        {"number": 4193, "head": {"ref": head["ref"], "sha": head["sha"]}, "labels": [], "body": "Fixes #4191"}])
    case.standins[R + f"/commits/{head['sha']}/check-runs?per_page=100"] = gh(200, {"check_runs": []})


def _beside(case: Case, session: str) -> None:
    """A create that fails, and from then on a `Running` pod of the name that carries `session`'s label."""
    case.standins.update({"kubectl create pod": kube(exit_=1, err="error: quota\n"),
                          "kubectl phase": [kube(), kube("Running")],
                          "kubectl phase and session": kube(f"Running\n{session}")})


def flow(cell: str):
    """A claim's `{…}` as the page writes it."""
    marks = ("{", "}", "[", "]", ", ", ": ")
    parts = re.split(r"(\{|\}|\[|\]|, |: )", cell)
    return json.loads("".join(p if p in marks or p in ("", "true") else json.dumps(p) for p in parts))


# `differs` cells, as the page writes them (backticks dropped)
DIFFERS: dict[str, Callable[[Case], object]] = {
    "—": lambda c: None,
    'the gateway answers 503 with the body {"error":{"code":"tokenreview-transient","message":"TokenReview '
    'unavailable; retry"}}, the answer of gw-error': lambda c: None,
    "the argv is homelab --task retro-r12 --run true, and RETRO_GH_SECRET is retro-git": lambda c: (
        _argv(c, "homelab --task retro-r12 --run true"), c.env.update({"RETRO_GH_SECRET": "retro-git"})),
    "the argv is homelab --task retro-r12 --run true, AGENT_PR_OPEN is 1, and the checkout has no agents/pr-open.sh":
        lambda c: (_argv(c, "homelab --task retro-r12 --run true"), c.env.update({"AGENT_PR_OPEN": "1"}),
                   setattr(c, "missing", "pr-open.sh")),
    "the argv is homelab --task retro-r12 --run true, and the checkout has no agents/pr-open.sh": lambda c: (
        _argv(c, "homelab --task retro-r12 --run true"), setattr(c, "missing", "pr-open.sh")),
    "the argv is homelab --task issue-4300 --run true": lambda c: _argv(c, "homelab --task issue-4300 --run true"),
    "the argv is homelab --task issue-4300": lambda c: _argv(c, "homelab --task issue-4300"),
    "the argv ends with --model x": lambda c: c.argv.extend(["--model", "x"]),
    "the task is pr-7": lambda c: c.argv.__setitem__(2, "pr-7"),
    "--recipe .agents/none.yaml": lambda c: c.argv.__setitem__(4, ".agents/none.yaml"),
    "the checkout has no agents/issue_body.py": lambda c: setattr(c, "missing", "issue_body.py"),
    "the first argument is nowhere": lambda c: c.argv.__setitem__(0, "nowhere"),
    "the checkout has no agents/pr-open.sh": lambda c: setattr(c, "missing", "pr-open.sh"),
    "the pod list holds agent-homelab-issue-4300-r1, Running; the gateway answers 409 with the error code held, in "
    "that world's envelope": lambda c: (_live(c), _held(c)),
    "the pod list holds agent-homelab-issue-4300-r1, Running, and the read of the phase answers Running": lambda c: (
        _live(c), c.standins.update({"kubectl phase": kube("Running")})),
    "the parse check exits 1 on .agents/fix.yaml with the first stderr line recipe-lint: FAIL x": _lint_fails,
    "the read of the comments answers 502": lambda c: c.standins.update(
        {R + "/issues/4300/comments?per_page=100": gh(502, {})}),
    "the gateway answers 409 with the error code held, in that world's envelope": _held,
    ".agents/fix.yaml is 110000 bytes long": lambda c: c.recipes.update(
        {"fix.yaml": recipe_text("fix") + "#" * (110000 - len(recipe_text("fix")) - 1) + "\n"}),
    "the create gate's read of the phase answers Running": lambda c: c.standins.update(
        {"kubectl phase": kube("Running")}),
    "the pod's create exits 1 with error: quota, and every read of the phase answers no pod": lambda c: (
        c.standins.update({"kubectl create pod": kube(exit_=1, err="error: quota\n")})),
    "the pod's create exits 1 with error: quota, and every read after it answers Running, with the label of this "
    "run's own session s-coord-1": lambda c: _beside(c, "s-coord-1"),
    "the pod's create exits 1 with error: quota, and every read after it answers Running, with the label of another "
    "session, s-other": lambda c: _beside(c, "s-other"),
    "the run is sent SIGTERM while the read of agent-uv-cache has not answered": lambda c: (
        c.standins.update({"kubectl uv claim": {"hang": True, "exit": 1}}), setattr(c, "stop_at", "uv claim")),
    "AGENT_PREFLIGHT=0": lambda c: c.env.update({"AGENT_PREFLIGHT": "0"}),
    "the issue has the label task/build, and .agents/build.yaml is there, parses and holds the card's marker": _label,
    "the issue's text is a machine block that declares Base: goal/12-slug": lambda c: c.standins.update(
        {R + "/issues/4300": gh(200, issue(4300, "---\nBase: goal/12-slug\n---\n\nx\n"))}),
    "the claim read exits 1": _claim_read_fails,
    "the task is issue-4191 with --work-branch fix/issue-4191-extra-specs; the issue has no parent and declares no "
    "Base:; the open-PR list holds #4193 alone, with that head branch, no label and the text Fixes #4191; the head's check runs are an empty "
    "list": _fix_round,
}


def changed(row) -> Case:
    case = Case()
    worlds = [w.strip() for w in row["world"].split("·")]
    assert worlds[0] == "stack-platform", row["world"]
    for world in worlds[1:]:
        if world.startswith("gw-"):
            case.gateway = gateway_reply(world)
    claim = "the claim's fixer is "
    if row["differs"].startswith(claim):
        case.standins["kubectl claims"] = claims(flow(row["differs"].removeprefix(claim)))
    else:
        DIFFERS[row["differs"]](case)
    return case


@dataclass
class Result:
    records: list[tuple[str, str]] | None  # None = no answer file
    entries: list[dict]
    stdout: str
    stderr: str

    @property
    def calls(self) -> list[str]:
        return [e["key"] for e in self.entries]

    def all(self, name: str) -> list[str]:
        return [v for k, v in self.records or [] if k == name]

    def one(self, name: str) -> str | None:
        values = self.all(name)
        assert len(values) <= 1, self.records
        return values[0] if values else None

    def sent(self, key: str) -> list[dict]:
        return [json.loads(e["stdin"]) for e in self.entries if e["key"] == key]


def _server(case: Case, log: Path) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _send(self) -> None:
            sent = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            what = self.command + " " + self.path
            status, body = 404, {}
            if what == "POST /sessions" and case.gateway is not None:
                status, body = case.gateway
            elif self.command == "DELETE" and self.path.startswith("/sessions/"):
                status = 200
            elif self.command == "POST" and self.path.startswith("/metrics/job/agent_run_phase/"):
                status, what = 200, "push"
            stated = status != 404
            if what == MANIFEST_CALL and case.manifest is not None:  # the LAN registry is this server too
                status, stated = case.manifest, True
            with log.open("a") as handle:
                entry = {"key": what, "argv": [], "stdin": None, "stated": stated}
                if what == "POST /sessions":
                    entry["body"] = sent
                handle.write(json.dumps(entry) + "\n")
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_DELETE = do_HEAD = _send

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _setup(case: Case, root: Path) -> None:
    (root / "agents").mkdir()
    for name in FILES:
        shutil.copy(REPO / "agents" / name, root / "agents" / name)
    (root / "agents" / "stacks.json").write_text(
        json.dumps({"stacks": [load_stack_world("stack-platform").get("row")]}), encoding="utf-8")
    if case.lint is not None:
        (root / "agents" / "recipe-lint.sh").write_text(case.lint, encoding="utf-8")
    if case.missing is not None:
        (root / "agents" / case.missing).unlink()
    (root / ".agents").mkdir()
    for name, text in case.recipes.items():
        (root / ".agents" / name).write_text(text, encoding="utf-8")
    (root / "bin").mkdir()
    for name in ("gh", "kubectl"):
        (root / "bin" / name).write_text(STAND_IN.format(python=sys.executable), encoding="utf-8")
        (root / "bin" / name).chmod(0o755)
    (root / "world.json").write_text(json.dumps(case.standins), encoding="utf-8")
    (root / "calls.log").touch()
    (root / "ground-rules.md").write_text("- ground rules\n", encoding="utf-8")
    (root / "token").write_text(CALLER_SECRET + "\n", encoding="utf-8")


def run(case: Case) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _setup(case, root)
        log = root / "calls.log"
        server = _server(case, log)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        env = {
            "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
            "HOME": str(root),
            "PYTHONPATH": str(ISLAND / "src"),
            "STANDIN_LOG": str(log),
            "STANDIN_WORLD": str(root / "world.json"),
            "GROUND_RULES_FILE": str(root / "ground-rules.md"),
            "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(root / "token"),
            "AGENT_GATEWAY_URL": url,
            "AGENT_PUSHGATEWAY_URL": url,
            "LAUNCH_ISLAND_REGISTRY_URL": url,
            "LAUNCH_ISLAND_LAN_REGISTRY_URL": url,
            "GH_TOKEN": GH_SECRET,
            "GITHUB_TOKEN": GH_SECRET,
            **case.env,
        }
        cmd = [sys.executable, "-m", "launch.dispatch_run", "--out", str(root / "out"), "--checkout", str(root),
               "--", *case.argv]
        try:
            process = subprocess.Popen(cmd, env=env, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            try:
                if case.stop_at is not None:
                    deadline = time.monotonic() + 60
                    while f'"key": "{case.stop_at}"' not in log.read_text():
                        assert time.monotonic() < deadline and process.poll() is None, "the call was never made"
                        time.sleep(0.02)
                    process.send_signal(signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=60)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        finally:
            server.shutdown()
            server.server_close()
        records = None
        if (root / "out").exists():
            raw = (root / "out").read_bytes()
            assert raw.endswith(b"\0"), raw
            parts = raw.decode("utf-8").split("\0")[:-1]
            records = list(zip(parts[0::2], parts[1::2], strict=True))
        entries = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    result = Result(records, entries, stdout, stderr)
    _holds_for_every_run(result)
    return result


def _holds_for_every_run(result: Result) -> None:
    assert [e for e in result.entries if not e["stated"]] == [], result.stderr
    paths = [e["key"] for e in result.entries if e["argv"][:1] == ["gh"]]
    assert len(paths) == len(set(paths)), paths
    said = [result.stdout, result.stderr, *(v for _, v in result.records or []),
            *(word for e in result.entries for word in e["argv"])]
    assert not [s for s in said if GH_SECRET in s or CALLER_SECRET in s]


def calls_cell(cell: str) -> list[str]:
    return [re.sub(r"^R/", R + "/", part.strip()) for part in cell.split(" → ")]


def cases(table):
    return [pytest.param(r, marks=rule("LAUNCH-DISPATCH-RUN"), id=r.id) for r in table]


@pytest.mark.parametrize("row", cases(ANSWERS))
def test_what_a_run_answers(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    case = changed(row)
    with allure.step(f"when the command is started with {' '.join(case.argv)}: {row['differs']}"):
        result = run(case)
    with allure.step(f"then OUTCOME is {row['outcome?']} and EXIT {row['exit?']}"):
        if row["outcome?"] == "no file":
            assert result.records is None, result.records
        else:
            assert result.records and result.records[-1] == ("OUTCOME", row["outcome?"]), (result.records, result.stderr)
            assert result.one("EXIT") == (None if row["exit?"] == "—" else row["exit?"])
    with allure.step(f"then the last line is {row['last_line?']}"):
        lines = result.all("LINE")
        if row["last_line?"] == "—":
            assert lines == []
        elif row["last_line?"] != "not stated":
            wanted = row["last_line?"].split(", <n> being")[0]
            found = re.fullmatch(re.escape(wanted).replace("<n>", "([0-9]+)"), lines[-1])
            assert found, lines
            if found.groups():
                assert int(found[1]) >= 131072
    with allure.step(f"then the session is {row['session?']}"):
        given = "POST /sessions" in result.calls and case.gateway is not None and case.gateway[0] == 200 \
            and case.gateway[1]["decision"] == "dispatch"
        deletes = result.calls.count("DELETE /sessions/s-coord-1")
        assert {"none": (False, 0), "released": (True, 1), "kept": (True, 0)}[row["session?"]] == (given, deletes)
    with allure.step(f"then the ConfigMap is {row['configmap?']}"):
        seen = tuple(result.calls.count(k) for k in ("create configmap", "delete configmap", "patch configmap"))
        assert {"none": (0, 0, 0), "removed": (1, 1, 0), "stays": (1, 0, 0), "the pod's": (1, 0, 1)}[
            row["configmap?"]] == seen
    if row["differs"].startswith("the pod list holds"):
        with allure.step("then the only gh call is the read of the issue"):
            assert [e["key"] for e in result.entries if e["argv"][:1] == ["gh"]] == [R + "/issues/4300"]
    if row["outcome?"] == "created":
        with allure.step("then the follow run is given what it needs"):
            name = "[0-9]{6}" if "--run" in case.argv else "issue-4300-r1"
            assert re.fullmatch("homelab/agentstack-worker/agent-homelab-" + name, result.one("BIND"))
            assert (result.one("SESSION"), result.one("HARNESS"), result.one("RAIL")) == (
                "s-coord-1", "claude", "anthropic")
            assert result.one("GATEWAY", ).startswith("http://127.0.0.1:")
            assert result.one("CREATED").isdigit() and result.one("GATES").isdigit()


@pytest.mark.parametrize("row", cases(CALLS))
def test_which_calls_a_dispatch_makes(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the base case is started: {row['differs']}"):
        result = run(changed(row))
    with allure.step("then the calls are the ones the row states, in order, and no other"):
        assert result.one("OUTCOME") == "created", (result.records, result.stderr)
        assert result.calls == calls_cell(row["calls?"])


def _listed(cell: str) -> list[str]:
    return [x.strip() for x in cell.split(",")]


@pytest.mark.parametrize("row", cases(REACHES))
def test_what_reaches_the_pod(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    case = changed(row)
    with allure.step(f"when the dispatch goes through: {row['differs']}"):
        result = run(case)
    assert result.one("OUTCOME") == "created", (result.records, result.stderr)
    (pod,) = result.sent("create pod")
    agent = pod["spec"]["containers"][0]
    command = agent["args"][2]
    with allure.step(f"then the command writes {row['recipe?']} with the card at its marker"):
        written = re.search(r"printf '%s' '([A-Za-z0-9+/=]+)' \| base64 -d > /tmp/fix-recipe.yaml; ", command)
        text = base64.b64decode(written[1]).decode()
        allure.attach(text, name="recipe", attachment_type=allure.attachment_type.TEXT)
        before, after = case.recipes[row["recipe?"]].split(f"  {MARKER}\n")
        assert text.startswith(before) and text.endswith(after) and MARKER not in text
        assert len(text) > len(before) + len(after)
    with allure.step(f"then BASE_REF and PR_OPEN_BASE are {row['base?']}"):
        env = {e["name"]: e.get("value") for e in agent["env"]}
        assert env["BASE_REF"] == row["base?"]
        assert f"PR_OPEN_BASE='{row['base?']}'; " in command
    with allure.step(f"then the bundle is {row['bundle?']}"):
        maps = result.sent("create configmap")
        volumes = [v["name"] for v in pod["spec"]["volumes"]]
        if row["bundle?"] == "none":
            assert maps == [] and "context-bundle" not in volumes
        else:
            (configmap,) = maps
            assert sorted(configmap["data"]) == sorted(_listed(row["bundle?"]))
            assert "context-bundle" in volumes
    with allure.step(f"then the containers are {row['containers?']}"):
        names = [c["name"] for c in [*pod["spec"].get("initContainers", []), *pod["spec"]["containers"]]]
        assert names == _listed(row["containers?"])
    with allure.step(f"then the WARN lines are {row['warns?']}"):
        warns = [line for line in result.all("LINE") if line.startswith("WARN:")]
        assert warns == ([] if row["warns?"] == "—" else [row["warns?"]])


@pytest.mark.parametrize("row", cases(VOLUMES))
def test_a_claims_image_volumes(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    assert row["differs"] == "the claim's fixer is {imageVolumes: [E]}"
    case = Case(manifest=int(row["manifest"]))
    case.gateway = gateway_reply("gw-dispatch-bound")
    case.standins["kubectl claims"] = claims({"imageVolumes": [ENTRY]})
    with allure.step(f"when the dispatch goes through and the LAN registry answers {row['manifest']}"):
        result = run(case)
    assert result.one("OUTCOME") == "created", (result.records, result.stderr)
    (pod,) = result.sent("create pod")
    agent = pod["spec"]["containers"][0]
    with allure.step(f"then the volume is {row['volume?']}"):
        volumes = [v for v in pod["spec"]["volumes"] if v["name"] == "iv-corpus"]
        mounts = [m for m in agent["volumeMounts"] if m["name"] == "iv-corpus"]
        if row["volume?"] == "none":
            assert volumes == [] and mounts == []
        else:
            assert row["volume?"] == "iv-corpus, mounted read-only at /corpus"
            assert [v["image"]["reference"] for v in volumes] == [ENTRY["reference"]]
            assert mounts == [{"name": "iv-corpus", "mountPath": "/corpus", "readOnly": True}]
    with allure.step(f"then the card in the recipe has the {row['card_line?']}"):
        written = re.search(r"printf '%s' '([A-Za-z0-9+/=]+)' \| base64 -d > /tmp/fix-recipe.yaml; ", agent["args"][2])
        text = base64.b64decode(written[1]).decode()
        schema = json.loads((ISLAND / "specs" / "context.schema.json").read_text(encoding="utf-8"))
        line = schema["properties"]["card"]["properties"]["facts"]["properties"]["image_volumes"][row["card_line?"]]
        for name, value in ENTRY.items():
            line = line.replace(f"<{name}>", value)
        assert line in [x.strip() for x in text.splitlines()]
    with allure.step("then the one line about the entry is the row's"):
        about = [x for x in result.all("LINE") if "image volume" in x]
        assert about == [row["line?"].replace(" R ", f" {ENTRY['reference']} ")]
    with allure.step(f"then the registry is asked {row['asked?']}"):
        assert row["asked?"] == "once, before POST /sessions"
        assert result.calls.count(MANIFEST_CALL) == 1
        assert result.calls.index(MANIFEST_CALL) < result.calls.index("POST /sessions")


MODEL_KEYS = {"claude": "ANTHROPIC_MODEL", "opencode": "OPENCODE_CONFIG_CONTENT", "codex": "CODEX_MODEL"}


def command_case(row) -> Case:
    """A row of "A command of the caller's own": the base case's stand-ins under the row's argv, variables and
    gateway answer."""
    case = Case()
    case.argv = ["homelab", *shlex.split(row["argv"])]
    if row["variables"] != "—":
        case.env.update(dict(part.split("=", 1) for part in row["variables"].split(", ")))
    harness, rail, model = (part.strip() for part in row["dispatch"].split(","))
    status, body = gateway_reply("gw-dispatch-bound")
    keys = [MODEL_KEYS[harness] if key == "ANTHROPIC_MODEL" else key for key in body["env_keys"]]
    case.gateway = (status, {**body, "harness": harness, "rail": rail, "model": model, "env_keys": keys})
    return case


def _request(cell: str, task: str) -> dict:
    """The role, task and canary a `request?` cell states; `task` stands for `adhoc-<stamp>`."""
    parts = dict(part.split(" ", 1) for part in cell.split("; "))
    wanted = {"role": parts["role"], "task": task if parts["task"] == "adhoc-<stamp>" else parts["task"]}
    if "canary" in parts:
        found = re.fullmatch(r"\{model: (.+), provider: (.+)\}", parts["canary"])
        wanted["canary"] = {"model": found[1], "provider": found[2]}
    return wanted


def _group(command: str, run_text: str) -> list[str]:
    """The parts between the command's braces, by name; the text left over fails the case."""
    group = command.split("set +e; { ", 1)[1].rsplit(" ; } 2>&1 | tee /tmp/run.log; ", 1)[0]
    write = r"printf '%s' '[A-Za-z0-9+/=]+' \| base64 -d > "
    parts = (
        ("pr-open", r"mkdir -p /work/bin; " + write + r"/work/bin/pr-open; chmod \+x /work/bin/pr-open; "
                    r"export PATH=/work/bin:\$PATH PR_OPEN_BASE='[^']*'; "),
        ("config", write + r"(/tmp/opencode-session\.json); export OPENCODE_CONFIG=\1; "),
        ("run", re.escape("{ " + run_text + " ; } </dev/null")),
    )
    found = []
    for name, pattern in parts:
        match = re.match(pattern, group)
        if match:
            found.append(name)
            group = group[match.end():]
    assert group == "", command
    return found


@pytest.mark.parametrize("row", cases(COMMANDS))
def test_a_command_of_the_callers_own(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    case = command_case(row)
    with allure.step(f"when the command is started with {row['argv']} and {row['variables']}"):
        result = run(case)
    assert result.one("OUTCOME") == "created", (result.records, result.stderr)
    (pod,) = result.sent("create pod")
    with allure.step("then the pod is clock-named, has one container and no ConfigMap"):
        assert re.fullmatch("agent-homelab-[0-9]{6}", pod["metadata"]["name"])
        assert [c["name"] for c in [*pod["spec"].get("initContainers", []), *pod["spec"]["containers"]]] == ["agent"]
        assert "context-bundle" not in [v["name"] for v in pod["spec"]["volumes"]]
    agent = pod["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in agent["env"]}
    (body,) = [json.loads(e["body"]) for e in result.entries if e["key"] == "POST /sessions"]
    with allure.step(f"then the request is {row['request?']}"):
        wanted = _request(row["request?"], body["task"])
        assert {k: body[k] for k in ("role", "task", "canary") if k in body} == wanted
        if "--task" not in case.argv:
            assert re.fullmatch("adhoc-[0-9]{8}T[0-9]{6}Z", body["task"])
    with allure.step(f"then the group is {row['group?']}"):
        run_text = case.argv[case.argv.index("--run") + 1]
        assert _group(agent["args"][2], run_text) == _listed(row["group?"])
    with allure.step(f"then AGENT_TASK is {row['task?']}"):
        assert env["AGENT_TASK"] == (body["task"] if row["task?"] == "the task of request?" else row["task?"])
    with allure.step("then the calls are the four of the legend, in order"):
        assert result.calls == ["claims", "POST /sessions", "uv claim", "create pod"]


# Below: cases of no row of the page — what a run does where its rows state nothing.


def test_a_job_log_that_is_not_utf8_still_reaches_the_bundle() -> None:
    case = Case()
    case.gateway = gateway_reply("gw-dispatch-bound")
    _fix_round(case)
    sha = json.loads(case.standins[R + "/pulls/4193"]["body"])["head"]["sha"]
    branch = "fix/issue-4191-extra-specs"
    case.standins.update({
        R + f"/commits/{sha}/check-runs?per_page=100": gh(200, {"check_runs": [
            {"name": "ci", "conclusion": "failure", "html_url": "https://example.invalid/ci"}]}),
        R + f"/actions/runs?branch={branch}&per_page=100": gh(200, {"workflow_runs": [
            {"id": 7, "conclusion": "failure", "head_sha": sha}]}),
        R + "/actions/runs/7/jobs?per_page=100": gh(200, {"jobs": [{"id": 8, "conclusion": "failure"}]}),
        R + "/actions/jobs/8/logs": {**gh(200, "before "), "hex": b"\xff after\n".hex()},
    })
    result = run(case)
    assert result.one("OUTCOME") == "created", (result.records, result.stderr)
    (configmap,) = result.sent("create configmap")
    assert "before \ufffd after" in configmap["data"]["ci-failure.md"]


def test_a_job_log_with_colour_codes_still_reaches_the_bundle() -> None:
    case = Case()
    case.gateway = gateway_reply("gw-dispatch-bound")
    _fix_round(case)
    sha = json.loads(case.standins[R + "/pulls/4193"]["body"])["head"]["sha"]
    branch = "fix/issue-4191-extra-specs"
    case.standins.update({
        R + f"/commits/{sha}/check-runs?per_page=100": gh(200, {"check_runs": [
            {"name": "ci", "conclusion": "failure", "html_url": "https://example.invalid/ci"}]}),
        R + f"/actions/runs?branch={branch}&per_page=100": gh(200, {"workflow_runs": [
            {"id": 7, "conclusion": "failure", "head_sha": sha}]}),
        R + "/actions/runs/7/jobs?per_page=100": gh(200, {"jobs": [{"id": 8, "conclusion": "failure"}]}),
        R + "/actions/jobs/8/logs": {**gh(200, "before "), "hex": b"\x1b[31m after\x1b[0m\n".hex()},
    })
    result = run(case)
    assert result.one("OUTCOME") == "created", (result.records, result.stderr)
    (configmap,) = result.sent("create configmap")
    assert "before \x1b[31m after\x1b[0m" in configmap["data"]["ci-failure.md"]
    (log,) = [e["argv"] for e in result.entries if e["key"] == R + "/actions/jobs/8/logs"]
    assert log == ["gh", "api", "--include", R + "/actions/jobs/8/logs", "--allow-escape-sequences"]
    others = [e["argv"] for e in result.entries if e["argv"][:1] == ["gh"] and e["argv"] != log]
    assert others and all(len(argv) == 4 for argv in others)  # every other read is `gh api --include <path>`


def test_a_stop_after_the_create_still_gives_the_pod_the_bundle() -> None:
    case = Case()
    case.gateway = gateway_reply("gw-dispatch-bound")
    case.standins["kubectl phase"] = [kube(), kube("Running")]
    case.standins["kubectl pod uid"] = [{"hang": True, "exit": 1}, kube("u-1")]
    case.stop_at = "pod uid"
    result = run(case)
    assert result.records is None, result.records
    assert result.calls.count("patch configmap") == 1, result.calls
    assert result.calls.count("delete configmap") == 0, result.calls
    assert result.calls.count("DELETE /sessions/s-coord-1") == 0, result.calls


@pytest.mark.parametrize(("phase", "world", "outcome", "rc", "last"), [
    (kube(), "gw-dispatch-bound", "refused", "1", "was live and could not be found so again"),
    (kube("Succeeded"), "gw-dispatch-bound", "refused", "1", "was live and could not be found so again"),
    (kube(exit_=1), "gw-dispatch-bound", "refused", "1", "was live and could not be found so again"),
    (kube(), "gw-defer", "deferred", "1", "→ gateway(sessions): defer"),
], ids=["gone", "finished", "unreadable", "the gateway defers"])
def test_an_own_ride_that_is_not_refused_as_live(phase, world, outcome, rc, last) -> None:
    case = Case()
    case.gateway = gateway_reply(world)
    _live(case)
    case.standins["kubectl phase"] = phase
    result = run(case)
    assert (result.one("OUTCOME"), result.one("EXIT")) == (outcome, rc), (result.records, result.stderr)
    assert last in result.all("LINE")[-1]
    assert result.calls.count("create pod") == 0 and result.calls.count("create configmap") == 0
    assert result.calls.count("DELETE /sessions/s-coord-1") == (1 if outcome == "refused" else 0)


@pytest.mark.parametrize("text", ["", "  \n "], ids=["empty", "blank"])
def test_a_command_with_no_text_is_refused_before_any_read(text: str) -> None:
    case = Case()
    case.argv = ["homelab", "--task", "retro-r12", "--run", text]
    result = run(case)
    assert (result.one("OUTCOME"), result.one("EXIT")) == ("refused", "2"), (result.records, result.stderr)
    assert result.all("LINE") == [
        "PREFLIGHT REFUSED: an interactive ride needs --run or --recipe under AGENT_GATEWAY=sessions"]
    assert result.calls == []


@pytest.mark.parametrize(("argv", "why"), [
    (["sleep", "5"], "kubectl: TimeoutExpired"),
    (["/nonexistent/kubectl"], "kubectl: FileNotFoundError"),
])
def test_a_kubectl_call_with_no_answer_says_why(argv: list[str], why: str) -> None:
    def cut_off(call, stdin):
        return _kubectl(argv, stdin, 0.1) if call[3] == "create" else Kubectl(0)

    gate = PodGate(cut_off).create("homelab", "agent-x", "issue-4300", "{}")
    assert gate.lines == (f"PREFLIGHT REFUSED (atomic): pod homelab/agent-x was not created — {why}",)
