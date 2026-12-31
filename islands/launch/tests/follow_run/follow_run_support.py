"""The stand-ins of the follow run's cases: `kubectl` on PATH and one server on 127.0.0.1 that is the gateway, the
Pushgateway and the doorbell. All write to one log, so the order of the calls is the log's. A call a case does not
state is answered with a failure and marked, and the case fails on it.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from worlds import load_stack_world, load_world

ISLAND = Path(__file__).resolve().parent.parent.parent
PAGE = ISLAND / "specs" / "follow-run.md"
NAMESPACE = "homelab"
SESSION = "0123abcd"
TOKEN = "standin-caller-token-0123456789"
CREATED = 1000

# `streams` and `pods` are consumed in order; the phase read answers what the last whole-pod read answered
KUBECTL = """#!{python}
import json, os, sys, time
args = sys.argv[1:]
world_path = os.environ["STANDIN_WORLD"]
world = json.load(open(world_path))
pod = world["pod"]
head = ["-n", "homelab"]
read = head + ["get", "pod", pod, "--ignore-not-found", "-o"]
key = None
if args == head + ["wait", "--for=condition=Ready", "pod/" + pod, "--timeout=600s"]:
    key = "wait"
elif args == head + ["logs", "-f", pod]:
    key = "logs" if world["streams"] else None
elif args == head + ["logs", pod]:
    key = "more" if world["more"] is not None else None
elif args == read + ["json"]:
    key = "pod" if world["pods"] else None
elif args == read + ["jsonpath={{.status.phase}}"]:
    key = "phase"
elif args == ["-n", "platform-agents", "create", "token", "agentstack-loop", "--audience", "agent-gateway",
              "--duration", "10m"]:
    key = "mint"
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"key": key or "unstated", "argv": ["kubectl", *args], "body": None}}) + "\\n")


def save():
    with open(world_path, "w") as handle:
        json.dump(world, handle)


if key is None:
    sys.exit(99)
if key == "mint":
    if world["mint_fails"]:
        sys.exit(1)
    world["minted"].append("standin-minted-token-%d" % (len(world["minted"]) + 1))
    save()
    print(world["minted"][-1])
elif key == "logs":
    stream = world["streams"].pop(0)
    save()
    sys.stdout.write(stream["text"])
    sys.stdout.flush()
    if stream["open"]:
        time.sleep(60)
    sys.exit(stream["exit"])
elif key == "more":
    sys.stdout.write(world["more"])
elif key == "pod":
    answer = world["pods"].pop(0)
    world["last"] = answer
    save()
    if answer["phase"] == "unreadable":
        sys.exit(1)
    if answer["phase"] != "gone":
        status = {{"phase": answer["phase"]}}
        if answer["agent_reason"]:
            term = {{"reason": answer["agent_reason"]}}
            if answer.get("agent_exit"):
                term["exitCode"] = int(answer["agent_exit"])
            status["containerStatuses"] = [{{"name": "agent", "state": {{"terminated": term}}}}]
        if answer.get("dind_exit"):
            dind = {{"terminated": {{"reason": "Error", "exitCode": int(answer["dind_exit"])}}}}
            status["initContainerStatuses"] = [{{"name": "dind", "state": dind}}]
        found = {{"kind": "Pod", "status": status}}
        if answer.get("runtime"):
            found["spec"] = {{"runtimeClassName": answer["runtime"]}}
        print(json.dumps(found))
elif key == "phase":
    phase = (world["last"] or world["pods"][0])["phase"]
    if phase == "unreadable":
        sys.exit(1)
    if phase != "gone":
        sys.stdout.write(phase)
"""


def stats(payload: str) -> str:
    return f"AGENT_RUN_STATS {payload}"


def pod_answer(phase: str, agent_reason: str = "", exits: str = "", runtime: str = "") -> dict:
    """`exits` = `<agent exit>/<dind exit>` ('' = none recorded); `runtime` = the pod's runtime class."""
    agent_exit, _, dind_exit = exits.partition("/")
    return {"phase": phase, "agent_reason": agent_reason, "agent_exit": agent_exit, "dind_exit": dind_exit,
            "runtime": runtime}


def stream(lines: list[str], code: int = 0, stays_open: bool = False) -> dict:
    return {"text": "".join(line + "\n" for line in lines), "exit": code, "open": stays_open}


class Bench:
    """The files and the server of one run."""

    def __init__(self, root: Path, url: str) -> None:
        self.root, self.url = root, url
        self.log = root / "calls.log"
        self.out = root / "out"

    def entries(self) -> list[dict]:
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []

    def calls(self) -> list[str]:
        return [e["key"] for e in self.entries()]

    def env(self, path: str) -> dict[str, str]:
        return {
            "PATH": str(self.root / "bin") + ":" + path,
            "HOME": str(self.root),
            "PYTHONPATH": str(ISLAND / "src"),
            "STANDIN_LOG": str(self.log),
            "STANDIN_WORLD": str(self.root / "world.json"),
            "AGENT_PUSHGATEWAY_URL": self.url,
            "AGENT_LOOP_WEBHOOK": self.url,
            "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(self.root / "token"),
        }

    def args(self, pod: str, argv: list[str]) -> list[str]:
        return ["--out", str(self.out), "--bind", f"{NAMESPACE}/agent/{pod}", "--session", SESSION,
                "--gateway", self.url, "--rail", "opencode", "--harness", "opencode", "--created", str(CREATED),
                "--gates", "7", "--stacks", str(self.root / "stacks.json"), "--", NAMESPACE, *argv]

    def answer(self) -> dict[str, str] | None:
        """The records of the answer file; None = there is no file."""
        if not self.out.exists():
            return None
        raw = self.out.read_bytes()
        assert raw.endswith(b"\0"), raw
        parts = raw.decode().split("\0")[:-1]
        records = list(zip(parts[0::2], parts[1::2], strict=True))
        assert records[-1][0] == "OUTCOME" and len(dict(records)) == len(records), records
        return dict(records)

    def minted(self) -> list[str]:
        return json.loads((self.root / "world.json").read_text())["minted"]

    def assert_no_token(self, streams: str) -> None:
        for token in (TOKEN, *self.minted()):
            assert token not in streams
            assert all(token not in word for e in self.entries() for word in e["argv"])
            assert not self.out.exists() or token.encode() not in self.out.read_bytes()


@contextmanager
def bench(root: Path, world_cell: str, pod: str, streams: list[dict], pods: list[dict],
          more: str | None = None, mint_fails: bool = False) -> Iterator[Bench]:
    stack, _, gateway = (part.strip() for part in world_cell.partition("·"))
    assert stack == "stack-platform", world_cell
    reply = load_world(gateway) if gateway else None
    log = root / "calls.log"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            key, status, payload = "unstated", 404, {}
            if self.command == "POST" and self.path.startswith("/metrics/job/agent_run_phase/"):
                key, status = "push", 200
            elif self.command == "POST" and self.path == "/coordinate":
                key, status = "ring", 200
            elif self.command == "POST" and self.path == f"/sessions/{SESSION}/outcome" and reply:
                key, status, payload = "POST", reply.get("status"), reply.get("body")
            elif self.command == "DELETE" and self.path == f"/sessions/{SESSION}":
                key, status = "DELETE", 200
            # the token of a request: the one minted just before it, or the file's where nothing was minted
            minted = json.loads((root / "world.json").read_text())["minted"]
            token = minted[-1] if minted else TOKEN
            if key in ("POST", "DELETE") and self.headers.get("Authorization") != f"Bearer {token}":
                key = "unstated"
            with log.open("a") as handle:
                handle.write(json.dumps({"key": key, "argv": [self.path], "body": body}) + "\n")
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_DELETE = do_GET = answer

    (root / "bin").mkdir()
    (root / "bin" / "kubectl").write_text(KUBECTL.format(python=sys.executable))
    (root / "bin" / "kubectl").chmod(0o755)
    (root / "token").write_text(TOKEN + "\n")
    (root / "stacks.json").write_text(json.dumps({"stacks": [load_stack_world(stack).get("row")]}))
    (root / "world.json").write_text(json.dumps(
        {"pod": pod, "streams": streams, "pods": pods, "more": more, "last": None,
         "minted": [], "mint_fails": mint_fails}))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield Bench(root, f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        server.shutdown()
        server.server_close()
