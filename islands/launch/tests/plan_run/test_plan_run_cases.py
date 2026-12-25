"""LAUNCH-DISPATCH-PLAN: the rows of the page's three tables — one case per row, each starting the command as a
process. The stand-ins are the dispatch run's (`dispatch_run/test_dispatch_run_cases.py`): `gh` and `kubectl` on PATH
hold answers to reads alone, and one server on 127.0.0.1 is the gateway, the Pushgateway and the registry. Every call
of the plan run is logged, and a case fails on one that is no read; there is no caller token to be read.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import allure
import pytest

from conftest import rule
from dispatch_run import test_dispatch_run_cases as dispatch
from launch.gateway_admit import GatewayAdmit, Reply
from launch.plan_run import REQUIRED
from page import table_under
from volume_registry import VolumeRegistry, serve

PAGE = dispatch.ISLAND / "specs" / "plan-run.md"
SCHEMA = dispatch.ISLAND / "specs" / "plan-run.schema.json"
R = dispatch.R
ANSWERS = table_under("What a plan answers", page=PAGE)
SUPPLIES = table_under("What a plan supplies by itself", page=PAGE)
CALLS = table_under("Which calls a plan makes", page=PAGE)

LEDGER = "GET /metrics"
BIND = "homelab/agentstack-worker/agent-homelab-issue-4300-r1"
CHECKOUT_RULES = "the rules of the checkout"
IMAGES = "argocd/components/agent-images/images.env"
WRITES = ("kubectl create configmap", "kubectl create pod", "kubectl pod uid", "kubectl patch configmap",
          "kubectl delete configmap")  # the dispatch run's answers a plan has no use for
ADMISSION = {
    "GW_SESSION_ID": "s-1", "GW_RAIL": "anthropic", "GW_HARNESS": "claude", "GW_MODEL": "claude/opus",
    "GW_WIRE_MODEL": "opus", "GW_CONTEXT_TOKENS": "200000",
    "GW_ENV_KEYS": "ANTHROPIC_BASE_URL,ANTHROPIC_AUTH_TOKEN,ANTHROPIC_MODEL",
    "GW_PULL_URL": "http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-1/env",
    "GW_PULL_PRELUDE": "true; ", "BIND": BIND,
}


@dataclass
class Plan:
    """The legend's base case; a row changes it."""

    case: dispatch.Case
    admission: dict[str, str] = field(default_factory=lambda: dict(ADMISSION))
    other_rules: bool = False


def base() -> Plan:
    case = dispatch.Case()
    for key in WRITES:
        del case.standins[key]
    return Plan(case)


def _records(pairs) -> bytes:
    return b"".join(f"{name}\0{value}\0".encode() for name, value in pairs)


def _pod_list(phase: str) -> dict:
    pod = {"metadata": {"name": "agent-homelab-issue-4300-r1"}, "status": {"phase": phase}}
    return dispatch.kube(json.dumps({"items": [pod]}))


def _second_pr(plan: Plan) -> None:
    plan.case.standins[R + "/pulls?state=open&per_page=100"] = dispatch.gh(200, [
        {"number": 7, "head": {"ref": "b", "sha": "abc"}, "labels": [], "body": "Fixes #4300"}])


def _over_budget(plan: Plan) -> None:
    url = "https://api.github.com" + R
    parent = {"number": 9, "repository_url": url, "labels": [{"name": "task/goal"}],
              "body": "---\nBudget: $1\n---\n\nx\n"}
    child = {"number": 4300, "state": "open", "labels": [{"name": "agent-budget/md"}], "body": "x",
             "repository_url": url}
    plan.case.standins.update({
        R + "/issues/4300/parent": dispatch.gh(200, parent),
        R + "/issues/9/sub_issues?per_page=100": dispatch.gh(200, [child]),
        R + "/issues/4300/sub_issues?per_page=100": dispatch.gh(200, []),
    })


def _other_rules(plan: Plan) -> None:
    plan.other_rules = True


# `differs` cells this page has and the dispatch run's page has not (backticks dropped)
DIFFERS = {
    f"the BIND is {BIND[:-1]}9": lambda p: p.admission.update({"BIND": BIND[:-1] + "9"}),
    "the pod list holds agent-homelab-issue-4300-r1, Succeeded": lambda p: p.case.standins.update(
        {"kubectl pods": _pod_list("Succeeded")}),
    "one open PR, #7 with the head branch b, says Fixes #4300": _second_pr,
    "the parent is the goal #9, labelled task/goal, with Budget: $1; #4300 is its one sub-issue, open and labelled "
    "agent-budget/md, a cap of $2; the ledger has no entry, so the sum is $0 settled + $2 live caps + $0 this "
    "dispatch = $2": _over_budget,
    "the admission file has no GW_SESSION_ID": lambda p: p.admission.pop("GW_SESSION_ID"),
    "AGENT_BASE_IMAGE=r/base:0": lambda p: p.case.env.update({"AGENT_BASE_IMAGE": "r/base:0"}),
    "GROUND_RULES_FILE names a file that is the line other rules": _other_rules,
    "the task is issue-4191 with --work-branch fix/issue-4191-extra-specs; the issue has no parent; the open-PR list "
    "holds #4193 alone, with that head branch, no label and the text Fixes #4191; the head's check runs are an empty "
    "list": lambda p: dispatch._fix_round(p.case),
}


def changed(row) -> Plan:
    plan = base()
    if row["differs"] in DIFFERS:
        DIFFERS[row["differs"]](plan)
    else:
        dispatch.DIFFERS[row["differs"]](plan.case)
    return plan


def _server(log: Path) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _send(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            what = self.command + " " + self.path
            status = 200 if what == LEDGER else 404
            with log.open("a") as handle:
                handle.write(json.dumps({"key": what, "argv": [], "stdin": None, "stated": what == LEDGER}) + "\n")
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _send

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _checkout(plan: Plan, root: Path) -> None:
    dispatch._setup(plan.case, root)
    (root / "token").unlink()  # no caller token is there to be read
    (root / "agents" / "ground-rules.md").write_text(f"- {CHECKOUT_RULES}\n", encoding="utf-8")
    (root / IMAGES).parent.mkdir(parents=True)
    (root / IMAGES).write_text("AGENT_BASE_IMAGE=r/base:1\n", encoding="utf-8")
    (root / "other-rules.md").write_text("- other rules\n", encoding="utf-8")


def run(plan: Plan) -> dispatch.Result:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _checkout(plan, root)
        (root / "admission").write_bytes(_records(plan.admission.items()))
        log = root / "calls.log"
        server = _server(log)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        env = {
            "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
            "HOME": str(root),
            "PYTHONPATH": str(dispatch.ISLAND / "src"),
            "STANDIN_LOG": str(log),
            "STANDIN_WORLD": str(root / "world.json"),
            "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(root / "token"),
            "AGENT_GATEWAY_URL": url,
            "AGENT_PUSHGATEWAY_URL": url,
            "LAUNCH_ISLAND_REGISTRY_URL": url,
            "LAUNCH_ISLAND_LAN_REGISTRY_URL": url,
            "GH_TOKEN": dispatch.GH_SECRET,
            "GITHUB_TOKEN": dispatch.GH_SECRET,
            **plan.case.env,
        }
        if plan.other_rules:
            env["GROUND_RULES_FILE"] = str(root / "other-rules.md")
        cmd = [sys.executable, "-m", "launch.plan_run", "--out", str(root / "out"), "--checkout", str(root),
               "--admission", str(root / "admission"), "--", *plan.case.argv]
        try:
            done = subprocess.run(cmd, env=env, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  check=False, timeout=60)
        finally:
            server.shutdown()
            server.server_close()
        records = None
        if (root / "out").exists():
            parts = (root / "out").read_bytes().decode("utf-8").split("\0")
            assert parts.pop() == ""
            records = list(zip(parts[0::2], parts[1::2], strict=True))
        entries = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    result = dispatch.Result(records, entries, done.stdout, done.stderr)
    _only_reads(result)
    return result


def _writes(result: dispatch.Result) -> list[str]:
    """The calls of the run that are not a read: a read is a `gh` GET by path, a `kubectl get` or the ledger read."""
    found = []
    for entry in result.entries:
        argv = entry["argv"]
        if argv[:1] == ["gh"]:
            read = argv[:3] == ["gh", "api", "--include"] and len(argv) == 4 and argv[3].startswith("/")
        elif argv[:1] == ["kubectl"]:
            read = argv[3 if argv[1] == "-n" else 1] == "get"
        else:
            read = entry["key"] == LEDGER
        if not read:
            found.append(entry["key"])
    return found


def _only_reads(result: dispatch.Result) -> None:
    dispatch._holds_for_every_run(result)  # every call has an answer, each path once, no token anywhere
    assert _writes(result) == []


def agent(result: dispatch.Result) -> dict:
    return json.loads(result.one("MANIFEST"))["spec"]["containers"][0]


def recipe_written(command: str) -> str:
    written = re.search(r"printf '%s' '([A-Za-z0-9+/=]+)' \| base64 -d > /tmp/fix-recipe.yaml; ", command)
    return base64.b64decode(written[1]).decode()


def cases(table):
    return [pytest.param(r, marks=rule("LAUNCH-DISPATCH-PLAN"), id=r.id) for r in table]


@pytest.mark.parametrize("row", cases(ANSWERS))
def test_what_a_plan_answers(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the plan is started: {row['differs']}"):
        result = run(changed(row))
    with allure.step(f"then OUTCOME is {row['outcome?']} and EXIT {row['exit?']}"):
        assert result.records and result.records[-1] == ("OUTCOME", row["outcome?"]), (result.records, result.stderr)
        assert result.one("EXIT") == (None if row["exit?"] == "—" else row["exit?"])
    with allure.step(f"then the pod is {row['pod?']}"):
        manifest = result.one("MANIFEST")
        assert (None if manifest is None else json.loads(manifest)["metadata"]["name"]) == (
            None if row["pod?"] == "—" else row["pod?"])
    with allure.step(f"then the bundle is {row['bundle?']}"):
        assert result.one("BUNDLE") == {"—": None, "empty": ""}.get(row["bundle?"], row["bundle?"])
    with allure.step(f"then the writes are {row['writes?']}"):
        assert _writes(result) == ([] if row["writes?"] == "none" else row["writes?"].split(","))
    with allure.step(f"then the last line is {row['last_line?']}"):
        if row["last_line?"] != "not stated":
            wanted = row["last_line?"].split(", <n> being")[0]
            found = re.fullmatch(re.escape(wanted).replace("<n>", "([0-9]+)"), result.all("LINE")[-1])
            assert found, result.all("LINE")
            if found.groups():
                assert int(found[1]) >= 131072


@pytest.mark.parametrize("row", cases(SUPPLIES))
def test_what_a_plan_supplies_by_itself(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the plan is started: {row['differs']}"):
        result = run(changed(row))
    assert result.one("OUTCOME") == "planned", (result.records, result.stderr)
    with allure.step(f"then the image of agent is {row['image?']}"):
        assert agent(result)["image"] == row["image?"]
    with allure.step(f"then the card's ground rules are {row['rules?']}"):
        text = recipe_written(agent(result)["args"][2])
        held = [name for name in (CHECKOUT_RULES, "other rules") if name in text]
        assert held == [row["rules?"]], text


@pytest.mark.parametrize("row", cases(CALLS))
def test_which_calls_a_plan_makes(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the plan is started: {row['differs']}"):
        result = run(changed(row))
    with allure.step("then the calls are the ones the row states, in order, and no other"):
        assert result.one("OUTCOME") == "planned", (result.records, result.stderr)
        assert result.calls == dispatch.calls_cell(row["calls?"])


# Below: cases of no row of this page.


def _without_epoch(manifest: str | dict) -> dict:
    """The pod without the dispatch's epoch; the port of each run's own stand-in server is written as one."""
    text = manifest if isinstance(manifest, str) else json.dumps(manifest)
    pod = json.loads(re.sub(r"(127\.0\.0\.1):[0-9]+", r"\1:0", text))
    for container in [*pod["spec"].get("initContainers", []), *pod["spec"]["containers"]]:
        container["env"] = [e for e in container.get("env", []) if e["name"] != "AGENT_DISPATCH_EPOCH"]
    return pod


def _admission_of(world: str) -> dict[str, str]:
    """The records a caller holds after the gateway answered that world: the admission component's own outputs."""
    status, body = dispatch.gateway_reply(world)
    admission = GatewayAdmit(lambda _request: Reply(status, body), lambda: "t").admit(
        ["--stack", "platform", "--role", "worker", "--task", "issue-4300", "--round", "1", "--bind", BIND])
    assert admission.rc == 0, admission.stderr
    return {**admission.outputs, "BIND": BIND}


@pytest.mark.parametrize("row", [pytest.param(r, id=r.id) for r in dispatch.REACHES])
def test_the_planned_pod_is_the_one_the_dispatch_run_creates(row, monkeypatch) -> None:
    """The dispatch run's table "What reaches the pod", both runs: one dispatch, one admission, one set of the values
    a plan supplies by itself. Both checkouts hold the same files."""
    case = dispatch.changed(row)
    admission = _admission_of("gw-dispatch-bound")
    task = case.argv[case.argv.index("--task") + 1]
    admission["BIND"] = BIND.replace("issue-4300", task)
    setup = dispatch._setup

    def supplied(one: dispatch.Case, root: Path) -> None:
        setup(one, root)
        (root / "ground-rules.md").write_text(f"- {CHECKOUT_RULES}\n", encoding="utf-8")

    monkeypatch.setattr(dispatch, "_setup", supplied)
    case.env["AGENT_BASE_IMAGE"] = "r/base:1"
    created = dispatch.run(case)
    monkeypatch.setattr(dispatch, "_setup", setup)
    assert created.one("OUTCOME") == "created", (created.records, created.stderr)
    (sent,) = created.sent("create pod")

    for key in WRITES:
        case.standins.pop(key)
    del case.env["AGENT_BASE_IMAGE"]
    planned = run(Plan(case, admission))
    assert planned.one("OUTCOME") == "planned", (planned.records, planned.stderr)
    assert _without_epoch(planned.one("MANIFEST")) == _without_epoch(sent)
    maps = created.sent("create configmap")
    assert planned.one("BUNDLE") == (",".join(sorted(maps[0]["data"])) if maps else "")


@pytest.mark.parametrize("row", [pytest.param(r, id=r.id) for r in dispatch.COMMANDS])
def test_the_planned_pod_of_a_command_is_the_one_the_dispatch_run_creates(row, monkeypatch) -> None:
    """The dispatch run's table "A command of the caller's own", both runs: one launch, one admission."""
    case = dispatch.command_case(row)
    status, body = case.gateway
    setup = dispatch._setup

    def supplied(one: dispatch.Case, root: Path) -> None:
        setup(one, root)
        (root / "ground-rules.md").write_text(f"- {CHECKOUT_RULES}\n", encoding="utf-8")

    monkeypatch.setattr(dispatch, "_setup", supplied)
    case.env["AGENT_BASE_IMAGE"] = "r/base:1"
    created = dispatch.run(case)
    monkeypatch.setattr(dispatch, "_setup", setup)
    assert created.one("OUTCOME") == "created", (created.records, created.stderr)
    (sent,) = created.sent("create pod")
    admission = GatewayAdmit(lambda _request: Reply(status, body), lambda: "t").admit(
        ["--stack", "platform", "--role", "worker", "--task", "t", "--round", "1",
         "--bind", created.one("BIND"), "--harnesses", body["harness"]])
    assert admission.rc == 0, admission.stderr

    for key in WRITES:
        case.standins.pop(key)
    del case.env["AGENT_BASE_IMAGE"]
    planned = run(Plan(case, {**admission.outputs, "BIND": created.one("BIND")[:-6] + "000000"}))
    assert planned.one("OUTCOME") == "planned", (planned.records, planned.stderr)

    def compared(manifest: str | dict) -> dict:
        pod = _without_epoch(manifest)
        pod["metadata"].pop("name")
        if "--task" not in case.argv:
            for container in pod["spec"]["containers"]:
                container["env"] = [e for e in container["env"] if e["name"] != "AGENT_TASK"]
        return pod

    assert compared(planned.one("MANIFEST")) == compared(sent)
    assert planned.one("BUNDLE") == ""


def test_the_names_that_must_be_there_are_the_schema_s() -> None:
    records = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["arguments"]["properties"]["admission"]
    assert records["x-admission"] == [*REQUIRED, "GW_CONTEXT_TOKENS"]


def test_a_claim_with_an_image_volume_is_planned_with_its_volume() -> None:
    """A case of no row of this page: the plan run asks the registry as the dispatch run does."""
    case = dispatch.Case()
    case.standins["kubectl claims"] = dispatch.claims({"imageVolumes": [dispatch.ENTRY]})
    for key in WRITES:
        case.standins.pop(key)
    registry = VolumeRegistry()
    server = serve(registry)
    case.env["LAUNCH_ISLAND_LAN_REGISTRY_URL"] = registry.url
    try:
        result = run(Plan(case, _admission_of("gw-dispatch-bound")))
    finally:
        server.shutdown()
        server.server_close()
    assert result.one("OUTCOME") == "planned", (result.records, result.stderr)
    assert registry.requests == [dispatch.MANIFEST_CALL]
    volumes = json.loads(result.one("MANIFEST"))["spec"]["volumes"]
    assert [v["image"]["reference"] for v in volumes if v["name"] == "iv-corpus"] == [dispatch.ENTRY["reference"]]
