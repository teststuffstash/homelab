"""The plan run — LAUNCH-DISPATCH-PLAN (specs/plan-run.md).

`python3 -m launch.plan_run --out <file> --checkout <dir> --admission <file> -- <launcher argv…>` says which pod a
dispatch would have got, and writes nothing anywhere. It is the dispatch run (`dispatch_run.py`) with its admission
read from the caller's file and its writes left out; the steps and their order are that run's. What a launcher
supplies by itself is `launch_run.py`'s.

The answer is the `--out` file: records `NAME NUL VALUE NUL`, `OUTCOME` last, put in place whole; the exit code says
nothing. No token is read, minted or written.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import os
import re
import sys
import time
from collections.abc import Mapping
from dataclasses import replace

from launch.bundle import Bundle
from launch.bundle_run import BundleRun, Created
from launch.dispatch_run import DispatchRun, End, Given, Stop, command
from launch.gateway_admit import Admission
from launch.launch_run import supplied_argv, supplied_env
from launch.launcher_admission import _TASKED, Asked, LauncherAdmission
from launch.launcher_admission import Refusal as AdmissionRefusal
from launch.pod_gate import Kubectl
from launch.preflight_run import split_args

OPTIONS = ("--out", "--checkout", "--admission")
# schema `x-admission`: the names that must be there, in the order a missing one is named
REQUIRED = ("GW_SESSION_ID", "GW_RAIL", "GW_HARNESS", "GW_MODEL", "GW_WIRE_MODEL", "GW_ENV_KEYS", "GW_PULL_URL",
            "GW_PULL_PRELUDE", "BIND")
_CLOCK = re.compile(r"[0-9]{6}\Z")  # the end of the name of a clock-named pod
_UNUSED = "no-caller-token"  # the admission's rule wants one before it names the pod; no request carries it


def read_admission(path: str) -> dict[str, str]:
    """The caller's records; a file that cannot be read holds none, and a record that is not ended is none."""
    try:
        with open(path, "rb") as handle:
            parts = handle.read().decode("utf-8", errors="replace").split("\0")[:-1]
    except OSError:
        return {}
    return dict(zip(parts[0::2], parts[1::2], strict=False))


def _missing(name: str) -> End:
    return End("refused", 2, f"launch-plan: the admission file has no {name}")


class PlanRun(DispatchRun):
    done = "planned"
    keeps_comment = False

    def __init__(self, checkout: str, argv: list[str], env: Mapping[str, str], stop: Stop, admission: str) -> None:
        super().__init__(checkout, supplied_argv(argv), supplied_env(checkout, env), stop)
        self.admission_file = admission
        self.answer: dict[str, str] = {}

    def given(self) -> Given:
        """Step 1, then the look at the admission file: both before any read."""
        g = super().given()
        self.answer = read_admission(self.admission_file)
        for name in REQUIRED:
            if not self.answer.get(name):
                raise _missing(name)
        if not _TASKED.match(g.task) and not _CLOCK.search(self.answer["BIND"]):
            raise _missing("BIND")
        return g

    def admit(self, g: Given) -> Asked:
        """The caller's answer as a dispatch, under the island's own bind. Nothing is asked, and nothing is held:
        `self.asked` stays unset, so there is nothing to give back."""
        knobs = {k: v for k, v in self.env.items() if k != "AGENT_GATEWAY_FALLBACK_EXIT"}
        p = g.launch.params
        found = _CLOCK.search(self.answer["BIND"])
        admitted = LauncherAdmission(
            self.transport, lambda _path: _UNUSED, lambda _sa: _UNUSED, lambda: found[0] if found else "",
        ).admit(knobs, g.stack, g.launch.repo, g.task, round=p.round, run=p.run, recipe=p.recipe, harness=p.harness)
        if isinstance(admitted, AdmissionRefusal):
            raise End("refused", admitted.rc, admitted.stderr)
        return Asked(0, Admission(0, dict(self.answer)), admitted)

    def make_bundle(self, namespace: str, pod: str, bundle: Bundle) -> Created:
        """The bundle as one made at the first try, with no call and no line."""
        made = BundleRun(lambda _argv, _stdin: Kubectl(0), time.time).create(namespace, pod, bundle)
        return replace(made, lines=())

    def send(self, g: Given, asked: Asked, manifest: str) -> list[tuple[str, str]]:
        keys = [] if self.bundle is None else sorted(self.bundle.configmap["data"])
        return [("MANIFEST", manifest), ("BUNDLE", ",".join(keys))]


def main(args: list[str]) -> int:
    given = split_args(args, OPTIONS)
    if given is None:
        sys.stderr.write("usage: plan_run --out F --checkout D --admission F -- ARGV\n")
        return 2
    opts, argv = given
    return command(opts["--out"],
                   lambda stop: PlanRun(opts["--checkout"], argv, os.environ, stop, opts["--admission"]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
