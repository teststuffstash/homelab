"""The stack's run (SCAN-LANE-WALK, specs/scan-decision.md §What does one run of a stack start?).

    python -m scan_island.scan.stack --spawn

The environment is the old script's: `SCAN_STACK`, `LOOP_NS`, `SCAN_UNIT`, `HOSTNAME`, `SCAN_JANITOR`.

`SCAN_JANITOR=1` is the janitor call: after the claim's read it starts one process, the launcher with `--janitor --detach`, and exits with its
code (other than 0: one warning); a stack whose claim does not enable the coordinator gets none. What follows is said of a run that is not one.

A full run (`SCAN_UNIT` empty or `-`) starts with
the doorbell's collapse; a unit ring runs the fast path first (a `spawn` line goes to the launch and the run ends, a `fast-path-held`
line ends it, a `fast-path-fallthrough` line or a failed fast path goes on to the full run). Then, for each repository of the stack's claim in order, the
dead-ride record, the default branch, the facts, the pass, the launch and, after a launch that exited 0, the classification
(`python -m scan_island.scan.classes <owner/repo> …`, the pass's output on standard input; one that exits other than 0 is one warning); then,
when every repository was classified, one push of all the class rows (`python -m scan_island.signals board --reads-ok`, its exit not counted);
then, for each repository of the claim in order, the two fleet stages
(`python -m scan_island.scan.fleet.strike <owner/repo>`, then `...unlatch <owner/repo>`; a stage that exits other than 0 is one warning and stops
nothing); then the pod stage (`python -m scan_island.scan.pods <LOOP_NS> <name> …`), once, with every repository of the claim in its order (one
warning when it exits other than 0). No process of the old script is started: a full run ends with the pod stage. A stack whose claim does not
enable the coordinator runs the collapse only and the run exits 0. A full run exits with the first code other than 0 it met: a stopped
repository's, a launch's, a classification's, a fleet stage's, else the pod stage's.

Every launch is given `SCAN_RINGS_ABSORBED`, the number of `report doorbell-collapse-deleted` lines the run's collapse printed, `0` when
it ran none before the launch or the collapse deleted nothing; an inherited value is replaced.

A repository whose claim entry has no `fixer` block runs no workers: its pass is given `--context-only`. The mirror does not say, so a run that uses
it gives no pass the flag.

Three of the processes it starts are named by the environment: `SCAN_ISLAND_LAUNCHER` (the janitor call's, default
`bash <checkout>/agents/coordinator-session.sh`), `SCAN_ISLAND_RIDE_ENDED` (default `bash <checkout>/agents/ride-ended.sh`)
and `SCAN_ISLAND_SIGNALS` (default `python -m scan_island.signals`), each split as a shell word list; the stack's claim is read with
`$KUBECTL` (default `kubectl`) and the mirror is `SCAN_ISLAND_STACKS_FILE` (default `agents/stacks.json`).
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
OWNER = "teststuffstash"
CLAIMS = "agentstacks.platform.teststuff.net"


def words(var: str, default: list[str]) -> list[str]:
    return shlex.split(os.environ[var]) if os.environ.get(var) else default


def warn(msg: str) -> None:
    print(f"scan-island: stack: {msg}", file=sys.stderr, flush=True)


def py(module: str) -> list[str]:
    return [sys.executable, "-m", module]


class Stack:
    def __init__(self, name: str, repos: list[str], main_repo: str, enabled: bool, context_only: frozenset[str] = frozenset()) -> None:
        self.name, self.repos, self.main_repo, self.enabled = name, repos, main_repo, enabled
        self.context_only = context_only  # the repositories that run no workers


def from_claim(name: str) -> Stack | None:
    kubectl = words("KUBECTL", ["kubectl"]) + words("KUBE", [])
    try:
        p = subprocess.run([*kubectl, "get", CLAIMS, "-o", "json"], capture_output=True, text=True, check=False)
        if p.returncode:
            return None
        for item in json.loads(p.stdout).get("items") or []:
            if item["metadata"]["name"] == name:
                spec = item["spec"]
                return Stack(name, [r["name"] for r in spec["repos"]], spec.get("mainRepo") or "homelab",
                             ((spec.get("coordinator") or {}).get("enabled")) is True,
                             frozenset(r["name"] for r in spec["repos"] if "fixer" not in r))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return None


def from_mirror(name: str) -> Stack | None:
    path = Path(os.environ.get("SCAN_ISLAND_STACKS_FILE") or ROOT / "agents" / "stacks.json")
    try:
        for s in json.loads(path.read_text("utf-8"))["stacks"]:
            if s["name"] == name:
                return Stack(name, list(s["repos"]), s.get("mainRepo") or "homelab", s.get("coordinatorEnabled") is True)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def read_stack(name: str) -> Stack | None:
    found = from_claim(name)
    if found is None:
        found = from_mirror(name)
        if found is not None:
            warn(f"the claim of {name} was not read; using its entry in agents/stacks.json")
    return found


class Run:
    def __init__(self, stack: Stack, loop_ns: str) -> None:
        self.stack, self.loop_ns = stack, loop_ns
        self.start = int(time.time())
        self.rings = 0  # the pending rings this run's collapse deleted
        self.ride_ended = words("SCAN_ISLAND_RIDE_ENDED", ["bash", str(ROOT / "agents" / "ride-ended.sh")])
        self.signals = words("SCAN_ISLAND_SIGNALS", py("scan_island.signals"))

    def launch(self, name: str, text: str) -> int:
        a = [*py("scan_island.scan.launch"), f"{OWNER}/{name}", "--stack", self.stack.name, "--repos", " ".join(self.stack.repos),
             "--main-repo", self.stack.main_repo, "--loop-ns", self.loop_ns, "--scan-start", str(self.start)]
        sys.stdout.flush()
        env = {**os.environ, "SCAN_RINGS_ABSORBED": str(self.rings)}
        return subprocess.run(a, input=text, text=True, env=env, check=False).returncode

    def default_branch(self, slug: str) -> str | None:
        p = subprocess.run(["gh", "api", f"repos/{slug}", "--jq", ".default_branch"], capture_output=True, text=True, check=False)
        branch = p.stdout.strip()
        if p.returncode or not branch:
            sys.stderr.write(p.stderr)
            return None
        return branch

    def repo(self, name: str, tmp: Path) -> tuple[int, bool, str | None]:
        """(the first exit other than 0 of this repository's steps or 0, whether its launch failed, its class rows or None when not classified)."""
        slug = f"{OWNER}/{name}"
        if subprocess.run([*self.ride_ended, name], check=False).returncode:
            warn(f"the dead-ride record of {name} failed; the next pass retries")
        branch = self.default_branch(slug)
        if branch is None:
            return self.stopped(slug, 1), False, None
        facts = tmp / f"facts-{name}.json"
        f = subprocess.run([*py("scan_island.scan.facts"), slug], capture_output=True, text=True, check=False)
        if f.returncode:
            sys.stderr.write(f.stderr)
            return self.stopped(slug, f.returncode), False, None
        facts.write_text(f.stdout, "utf-8")
        p = subprocess.run([*py("scan_island.scan.run"), slug, "--default-branch", branch, "--facts", str(facts),
                            *(["--context-only"] if name in self.stack.context_only else [])],
                           capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        if p.returncode:
            return self.stopped(slug, p.returncode), False, None
        rc = self.launch(name, p.stdout)
        if rc:
            return rc, True, None
        rc, rows = self.classes(name, branch, facts, p.stdout)
        return rc, False, rows

    def classes(self, name: str, branch: str, facts: Path, passed: str) -> tuple[int, str | None]:
        """The classification of one repository (SCAN-SIGNAL-CLASS): (its exit, its class rows or None when it failed)."""
        a = [*py("scan_island.scan.classes"), f"{OWNER}/{name}", "--default-branch", branch, "--facts", str(facts)]
        p = subprocess.run(a, input=passed, capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        if p.returncode:
            warn(f"the classes of {name} exited {p.returncode}; the board keeps its rows")
            return p.returncode, None
        return 0, p.stdout

    def board(self, rows: str) -> None:
        """The one push of the run's class rows; `--reads-ok` because every repository was classified."""
        sys.stdout.flush()
        subprocess.run([*self.signals, "board", "--reads-ok"], input=rows, text=True, check=False)

    def janitor(self) -> int:
        """The janitor call (SCAN-LANE-WALK): the stack's janitor session and no scan."""
        launcher = words("SCAN_ISLAND_LAUNCHER", ["bash", str(ROOT / "agents" / "coordinator-session.sh")])
        sys.stdout.flush()
        rc = subprocess.run([*launcher, "--stack", self.stack.name, "--repos", " ".join(self.stack.repos), "--main-repo", self.stack.main_repo,
                             "--loop-ns", self.loop_ns, "--janitor", "--detach"], check=False).returncode
        if rc:
            warn(f"the janitor launch exited {rc}")
        return rc

    @staticmethod
    def stopped(slug: str, rc: int) -> int:
        print(f"report repo-stopped {slug} exit={rc}", flush=True)
        return rc

    def collapse(self, unit: str) -> None:
        cmd = [*py("scan_island.scan.wake.collapse"), self.loop_ns, "--self", os.environ.get("HOSTNAME", "")]
        if unit not in ("", "-"):
            cmd += ["--unit", unit]
        sys.stdout.flush()
        out = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, check=False).stdout
        print(out, end="", flush=True)
        self.rings = sum(x.startswith("report doorbell-collapse-deleted ") for x in out.splitlines())

    def fast(self, unit: str) -> tuple[bool, int]:
        """(whether the run ends here, its exit)."""
        p = subprocess.run([*py("scan_island.scan.wake.fast_path"), OWNER, unit], capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        if p.returncode:
            warn(f"the fast path exited {p.returncode}; going on to the full run")
            return False, 0
        lines = [x for x in p.stdout.splitlines() if x]
        for line in lines:
            if line.startswith("spawn "):
                unit_name = line.split()[1].split("|")
                return True, self.launch(unit_name[1], line + "\n")
            print(line, flush=True)
        return not any(x.startswith("report fast-path-fallthrough") for x in lines), 0

    def fleet(self) -> int:
        """The fleet stages (SCAN-CLAUSE-FLEET) of every repository of the claim, in its order; the first exit other than 0 met."""
        code = 0
        for name in self.stack.repos:
            for stage in ("strike", "unlatch"):
                sys.stdout.flush()
                rc = subprocess.run([*py(f"scan_island.scan.fleet.{stage}"), f"{OWNER}/{name}"], check=False).returncode
                if rc:
                    warn(f"the fleet {stage} of {name} exited {rc}")
                    code = code or rc
        return code

    def pods(self) -> int:
        """The pod stage (SCAN-LANE-WALK): the finished ride and session pods of the claim's repositories."""
        sys.stdout.flush()
        rc = subprocess.run([*py("scan_island.scan.pods"), self.loop_ns, *self.stack.repos], check=False).returncode
        if rc:
            warn(f"the pod stage exited {rc}")
        return rc

    def full(self) -> int:
        code = 0
        classified: list[str] = []
        with tempfile.TemporaryDirectory(prefix="scan-stack-") as d:
            for name in self.stack.repos:
                rc, launch_failed, rows = self.repo(name, Path(d))
                code = code or rc
                if rows is not None:
                    classified.append(rows)
                if launch_failed:
                    break
        if len(classified) == len(self.stack.repos):  # a push replaces the whole board: never a part of it
            self.board("".join(classified))
        return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.stack")
    ap.add_argument("--spawn", action="store_true", required=True)
    ap.parse_args(argv)
    name = os.environ.get("SCAN_STACK", "")
    stack = read_stack(name) if name else None
    if stack is None:
        print(f"scan-island: stack: no stack {name!r} in the claims or agents/stacks.json", file=sys.stderr)
        return 2
    run = Run(stack, os.environ.get("LOOP_NS") or "agent-coordinator")
    if os.environ.get("SCAN_JANITOR") == "1":
        return run.janitor() if stack.enabled else 0
    unit = os.environ.get("SCAN_UNIT", "")
    if not stack.enabled:
        run.collapse(unit)
        return 0
    if unit not in ("", "-"):
        ended, rc = run.fast(unit)
        if ended:
            return rc
    run.collapse(unit)
    code = run.full()
    fleet = run.fleet()
    pods = run.pods()
    return code or fleet or pods


if __name__ == "__main__":
    sys.exit(main())
