"""LAUNCH-SWITCH-RIDE-SHADOW with the real plan run (Acceptance 3 of #5370 and of #5417): the base case of LAUNCH-DISPATCH-PLAN,
an earlier plan's manifest as the old one, its namespace left out. `gh`, the server and every read are the plan run
cases' stand-ins; `kubectl` answers the glue's dry run and hands every other call to theirs."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import allure
import pytest
from ride_support import BASH, GW, ISLAND, Case, agent, kubectl_stub, planned

from card_switch.card_support import Server
from conftest import rule
from dispatch_run import test_dispatch_run_cases as dispatch
from launch.gateway_admit import GatewayAdmit, Reply
from plan_run import test_plan_run_cases as plans

pytestmark = rule("LAUNCH-SWITCH-RIDE-SHADOW")


def test_the_real_plan_of_the_base_case_matches_an_earlier_one(tmp_path: Path) -> None:
    plan = plans.base()
    root = tmp_path / "checkout"
    root.mkdir()
    plans._checkout(plan, root)
    bin_dir = root / "islands" / "launch" / "bin"
    bin_dir.mkdir(parents=True)
    for name in ("member.sh", "launcher.sh"):
        shutil.copy(ISLAND / "bin" / name, bin_dir / name)
    (bin_dir.parent / "src").symlink_to(ISLAND / "src")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    wrapper = kubectl_stub(tmp_path / "wrapper")
    held = wrapper.with_name("kubectl-dry-run")
    wrapper.rename(held)
    wrapper.write_text(f'#!/bin/sh\ncase " $* " in *" --dry-run=client "*) exec "{held}" "$@" ;; esac\n'
                       f'exec "{root / "bin" / "kubectl"}" "$@"\n')
    wrapper.chmod(0o755)

    server = plans._server(root / "calls.log")
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        env = {
            "PATH": os.pathsep.join([str(wrapper.parent), str(root / "bin"), str(Path(sys.executable).parent),
                                     os.environ["PATH"]]),
            "HOME": str(root), "TMPDIR": str(scratch), "PYTHONPATH": str(ISLAND / "src"),
            "STANDIN_LOG": str(root / "calls.log"), "STANDIN_WORLD": str(root / "world.json"), "STUB_DIR": str(tmp_path),
            "AGENT_GATEWAY": "sessions", "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(root / "token"), "AGENT_GATEWAY_URL": url,
            "AGENT_PUSHGATEWAY_URL": "", "LAUNCH_ISLAND_REGISTRY_URL": url,
            "GH_TOKEN": plans.dispatch.GH_SECRET, "GITHUB_TOKEN": plans.dispatch.GH_SECRET,
            **plan.case.env,
        }
        (root / "admission").write_bytes(plans._records(plan.admission.items()))
        subprocess.run([sys.executable, "-m", "launch.plan_run", "--out", str(root / "earlier"), "--checkout", str(root),
                        "--admission", str(root / "admission"), "--", *plan.case.argv],
                       env=env, cwd=root, check=True, timeout=60)
        parts = (root / "earlier").read_bytes().decode().split("\0")[:-1]
        earlier = dict(zip(parts[0::2], parts[1::2], strict=False))
        assert earlier["OUTCOME"] == "planned", earlier
        old = json.loads(earlier["MANIFEST"])
        del old["metadata"]["namespace"]
        (root / "old.yaml").write_text(json.dumps(old), encoding="utf-8")

        outputs = {k: v for k, v in plan.admission.items() if k != "BIND"}
        outputs["GW_POD"] = plan.admission["BIND"].rsplit("/", 1)[1]
        driver = 'set -euo pipefail; source "$1"; shift; ' + "".join(
            f'{k}="${{SET_{k}}}"; ' for k in outputs) + 'launch_island_ride_shadow pod "$@"'
        done = subprocess.run([BASH, "-c", driver, "driver", str(bin_dir / "launcher.sh"), str(root / "old.yaml"),
                               *plan.case.argv],
                              env={**env, **{f"SET_{k}": v for k, v in outputs.items()}}, cwd=root,
                              capture_output=True, text=True, check=True, timeout=90)
    finally:
        server.shutdown()
        server.server_close()
    assert re.fullmatch(r"launch-shadow: ride repo=homelab task=issue-4300 result=match( ruled=env)?\n", done.stderr), \
        done.stderr


# one row of each harness of the dispatch run's table "A command of the caller's own" → what the shadow says
COMMAND_PAIRS = {
    "an entry canary": "result=match ruled=env,command",
    "a codex canary": "result=match ruled=command",
    "a series that ends in a pull request": "result=match ruled=command",
}
EXPORT = "export OPENCODE_CONFIG=/tmp/opencode-session.json; "


@pytest.mark.parametrize("name", [pytest.param(n, id=n) for n in COMMAND_PAIRS])
def test_the_real_plan_of_a_command_matches_the_old_launchers_form(name: str, tmp_path: Path) -> None:
    (row,) = [r for r in dispatch.COMMANDS if r.id.removesuffix(" ⚖") == name]
    allure.dynamic.parameter("world", row["world"])
    command = dispatch.command_case(row)
    status, body = command.gateway
    bind = "homelab/agentstack-worker/agent-homelab-000000"
    admission = GatewayAdmit(lambda _request: Reply(status, body), lambda: "t").admit(
        ["--stack", "platform", "--role", "worker", "--task", "t", "--round", "1", "--bind", bind,
         "--harnesses", body["harness"]])
    assert admission.rc == 0, admission.stderr
    for key in plans.WRITES:
        command.standins.pop(key)
    with allure.step(f"given the plan run's manifest of {row['argv']}"):
        result = plans.run(plans.Plan(command, {**admission.outputs, "BIND": bind}))
        assert result.one("OUTCOME") == "planned", (result.records, result.stderr)
        manifest = json.loads(result.one("MANIFEST"))

    old = json.loads(result.one("MANIFEST"))
    text = command.argv[command.argv.index("--run") + 1]
    script = agent(old)["args"][2]
    framed = "{ " + text + " ; } </dev/null"
    assert script.count(framed) == 1
    script = script.replace(framed, text)
    if body["harness"] == "opencode":
        assert script.count(EXPORT) == 1
        script = script.replace(EXPORT, "")
        agent(old)["env"].append({"name": "OPENCODE_CONFIG", "value": "/tmp/opencode-session.json"})
    agent(old)["args"][2] = script

    case = Case(tmp_path)
    case.env.update(command.env)
    case.env["AGENT_GATEWAY"] = "sessions"
    case.preset = {**GW, "GW_POD": bind.rsplit("/", 1)[1]}
    case.plan_records = planned(manifest)
    (tmp_path / "old.yaml").write_text(json.dumps(old), encoding="utf-8")
    push = Server()
    try:
        with allure.step("when the shadow is given the same pod with the text unframed, as the old launcher runs it"):
            run = case.run("launch_island_ride_shadow", ["pod", str(tmp_path / "old.yaml"), *command.argv], push)
    finally:
        push.close()
    with allure.step(f"then {COMMAND_PAIRS[name]}"):
        task = command.argv[command.argv.index("--task") + 1]
        assert run.stderr == f"launch-shadow: ride repo=homelab task={task} {COMMAND_PAIRS[name]}\n"
