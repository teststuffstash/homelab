"""Serve one recorded kube world (`specs/worlds/<name>/`) to a process through the island's fake `kubectl`.

    w = KubeWorld("kube-workers")
    w.set("get.pods.homelab.agent-session.json", ("items", 0, "status", "phase"), "Pending")
    w.add("get.pods.homelab.agent-session.json", ("items",), copy_of=0, changes={("metadata", "name"): "x"})
    w.fault("get.pods.homelab.agent-session.json", "fail")
    run = w.run([sys.executable, "-m", "scan_island.updater"], gh=World("pr-board"))   # one process reads both

The rules are `tests/world.py`'s: an override changes the value of a field that exists, or adds a list
element copied from a recorded element of the same list, and never removes a field; the world on disk
is never written. A call the world does not hold, or a write the world does not declare, fails the run (`UnrecordedCall`); a declared write is answered with its declared exit status, recorded and never applied.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .world import SCRUB, Run, UnrecordedCall, World

FAKE = Path(__file__).resolve().parent / "fake_kubectl.py"
SCRUB_KUBE = ("KUBECONFIG", "KUBERNETES_SERVICE_HOST", "KUBERNETES_SERVICE_PORT")


class KubeWorld(World):
    def run(  # type: ignore[override]
        self, argv: Sequence[str], env: dict[str, str] | None = None, cwd: Path | None = None, gh: World | None = None,
        kube: KubeWorld | None = None,
    ) -> Run:
        """Run `argv` with the fake `kubectl` first on PATH; with `gh=<World>` the fake `gh` is on PATH too.
        The returned Run's `calls` are the kubectl calls; the gh world's calls are in `gh_run.calls`.
        With `kube=<KubeWorld>` that world's files (with its overrides), reads, writes and faults join this one's served world."""
        with tempfile.TemporaryDirectory(prefix=f"kube-world-{self.name}-") as t:
            tmp = Path(t)
            served = tmp / "world"
            shutil.copytree(self.dir, served)
            worlds = [self] if kube is None else [self, kube]
            for extra in worlds[1:]:
                shutil.copytree(extra.dir, served, dirs_exist_ok=True)
            for w in worlds:
                for file, data in w._answers.items():
                    (served / file).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
            plan = {"world": str(served), "reads": [r for w in worlds for r in w.provenance.get("reads", [])],
                    "writes": [x for w in worlds for x in w.provenance.get("writes", [])],
                    "faults": [f for w in worlds for f in w._faults]}
            (tmp / "plan.json").write_text(json.dumps(plan))
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            shim = bin_dir / "kubectl"
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
            shim.chmod(0o755)
            log = tmp / "calls.jsonl"
            full = {k: v for k, v in os.environ.items() if k not in SCRUB and k not in SCRUB_KUBE}
            full.update(env or {})
            full.update(FAKE_KUBECTL_PLAN=str(tmp / "plan.json"), FAKE_KUBECTL_LOG=str(log), PATH=f"{bin_dir}{os.pathsep}{full.get('PATH', '')}")
            if gh is not None:
                gh_run = gh.run(argv, env=full, cwd=cwd, scrub=SCRUB_KUBE)  # its shim goes first on this PATH, the kubectl shim after it
                rc, out, err = gh_run.rc, gh_run.stdout, gh_run.stderr
            else:
                gh_run = None
                p = subprocess.run(list(argv), env=full, cwd=cwd or tmp, capture_output=True, text=True, check=False)
                rc, out, err = p.returncode, p.stdout, p.stderr
            calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        unrecorded = [c for c in calls if c.get("unrecorded")]
        if unrecorded:
            raise UnrecordedCall(
                f"world {self.name} holds no answer for: " + "; ".join("kubectl " + " ".join(c["argv"]) for c in unrecorded)
                + f"\n--- stderr ---\n{err}"
            )
        run = Run(rc, out, err, calls)
        run.gh_run = gh_run  # type: ignore[attr-defined]
        return run
