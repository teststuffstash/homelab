"""LAUNCH-SWITCH-RIDE-SHADOW with the real plan run (Acceptance 3 of #5370): the base case of LAUNCH-DISPATCH-PLAN,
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

from ride_support import BASH, ISLAND, kubectl_stub

from conftest import rule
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
