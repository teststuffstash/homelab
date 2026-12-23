"""The launch of a pass's output (specs/dispatch.md §SCAN-DISPATCH-ATOMIC, §SCAN-DISPATCH-RERUN).

    python -m scan_island.scan.launch <owner/repo> --stack <s> --repos "<names>" --main-repo <name> --loop-ns <ns> --scan-start <epoch>

Reads a pass's standard output on standard input and acts on it: one launcher call per `spawn <unit> <lane>` line (the last
token `bump-class=<c>` becomes `--bump-class`, `work-branch=<b>` becomes `--work-branch`; the two `assembly` tokens are dropped), the dispatch signal after each launch
that exited 0, one launcher-direct re-run per `report <clause>-noop-rerun <owner/repo>#<n> round=<k>` line (before the
`spawn` lines, no lane), and one doorbell ring for a `ring <owner/repo>` line when no launch exited other than 0. Every other
line is printed through. The three processes it starts are named by `SCAN_ISLAND_LAUNCHER` (default `bash
<checkout>/agents/coordinator-session.sh`), `SCAN_ISLAND_HARVEST` (default `python -m scan_island.harvest`) and
`SCAN_ISLAND_SIGNALS` (default `python -m scan_island.signals`), each split as a shell word list.
Exit 0, or the exit of the first launch that failed (neither 0 nor 3).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import gh, renovate
from ..grammar import SUMMARY
from ..strict import Nullable
from .prs.source import source_issue
from .wake.switchboard import DEFAULT_WEBHOOK

ROOT = Path(__file__).resolve().parents[5]
HARVESTED = ("merged-closeout", "arbitrate", "changes-requested", "goal-checkpoint")
RERUN = re.compile(r"report [a-z-]+-noop-rerun ([^\s#]+)#([0-9]+) round=([0-9]+)$")
PULL = {"body": Nullable(str), "head": {"ref": str}}
ISSUE = {"labels": [{"name": str}]}
COMMENTS = [{"id": int, "body": Nullable(str)}]


def words(var: str, default: list[str]) -> list[str]:
    return shlex.split(os.environ[var]) if os.environ.get(var) else default


def warn(msg: str) -> None:
    print(f"scan-island: launch: {msg}", file=sys.stderr)


def py(module: str) -> list[str]:
    return [sys.executable, "-m", module]


class Launch:
    def __init__(self, a: argparse.Namespace) -> None:
        self.a = a
        self.stack_args = ["--stack", a.stack, "--repos", a.repos, "--main-repo", a.main_repo, "--loop-ns", a.loop_ns]
        self.launcher = words("SCAN_ISLAND_LAUNCHER", ["bash", str(ROOT / "agents" / "coordinator-session.sh")])
        self.harvest = words("SCAN_ISLAND_HARVEST", py("scan_island.harvest"))
        self.signals = words("SCAN_ISLAND_SIGNALS", py("scan_island.signals"))
        self.mark: int | None = None

    def argv(self, unit: str, extra: list[str]) -> list[str] | None:
        p = subprocess.run([*py("scan_island.dispatch"), "argv", *self.stack_args, "--unit", unit, *extra],
                           capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        return json.loads(p.stdout) if p.returncode == 0 else None

    def call(self, argv: list[str]) -> int:
        return subprocess.run([*self.launcher, *argv], check=False, stdout=sys.stderr).returncode

    # --- the spawn lines ---------------------------------------------------------------------------------------------

    def flags(self, unit: str, lane: str, last: str | None) -> list[str]:
        out: list[str] = []
        if unit.split("|")[0] in HARVESTED:
            p = subprocess.run([*self.harvest, self.a.repo], input=f"unit {unit} {lane}\n", capture_output=True, text=True, check=False)
            sys.stderr.write(p.stderr)
            for line in p.stdout.splitlines():
                if line.startswith("unit "):
                    for tok in line.split()[3:]:
                        k, _, v = tok.partition("=")
                        if k in ("goal", "bucket", "harvest"):
                            out += [f"--{k}", v]
        if last and last.startswith("bump-class="):
            out += ["--bump-class", last.removeprefix("bump-class=")]
        if last and last.startswith("work-branch="):
            out += ["--work-branch", last.removeprefix("work-branch=")]
        return out

    def stamp(self, unit: str, lane: str) -> None:
        clause, _, rest = unit.partition("|")
        fields = unit.split("|")
        now = int(time.time())
        cmd = [*self.signals, "dispatch", self.a.main_repo, "--scan-start", str(self.a.scan_start)]
        if self.mark is not None:
            cmd += ["--mark", str(self.mark)]
        cmd += ["--clause", clause]
        if len(fields) > 3 and fields[3]:
            cmd += ["--unit", fields[3]]
        cmd += ["--base", lane]
        subprocess.run(cmd, check=False, stdout=sys.stderr)
        self.mark = now

    def spawns(self, lines: list[list[str]]) -> tuple[int, bool]:
        """(the exit, whether every launch exited 0); stops at the first failure."""
        if not lines:
            return 0, True
        clean = True
        refused: set[str] = set()
        signals = lambda phase: subprocess.run([*self.signals, "phase", phase], check=False, stdout=sys.stderr)  # noqa: E731
        signals("dispatch")
        try:
            for unit, lane, last in lines:
                if lane in refused:
                    continue
                argv = self.argv(unit, self.flags(unit, lane, last))
                if argv is None:
                    print(f"report launch-failed {unit} exit=2")
                    return 2, False
                rc = self.call(argv)
                if rc == 0:
                    self.stamp(unit, lane)
                elif rc == 3:
                    print(f"report launch-refused {unit}")
                    refused.add(lane)
                    clean = False
                else:
                    print(f"report launch-failed {unit} exit={rc}")
                    return rc, False
        finally:
            signals("deterministic")
        return 0, clean

    # --- the no-op re-runs -------------------------------------------------------------------------------------------

    def rerun(self, slug: str, n: int, round_: int) -> None:
        name = slug.split("/")[-1]
        refused = f"report noop-rerun-refused {slug}#{n}"
        pull = renovate.read("api", f"repos/{slug}/pulls/{n}", shape=PULL)
        if pull is None:
            print(refused)
            return
        key, cls = f"pr-{n}", "fix"
        issue = source_issue(pull["body"])
        if issue is not None:
            read = renovate.read("api", f"repos/{slug}/issues/{issue}", shape=ISSUE)
            if read is None:
                print(refused)
                return
            key = f"issue-{issue}"
            cls = next((x["name"].removeprefix("task/") for x in read["labels"] if x["name"].startswith("task/")), "fix")
        item = self.argv(f"noop-rerun|{name}|{key}", [])
        p = subprocess.run([*py("scan_island.dispatch"), "launch", "--repo", name, "--task", key, "--round", str(round_),
                            "--work-branch", pull["head"]["ref"], "--class", cls], capture_output=True, text=True, check=False)
        if item is None or p.returncode:
            sys.stderr.write(p.stderr)
            print(refused)
            return
        if self.call([*item, *json.loads(p.stdout)]) != 0:
            print(refused)
            return
        self.event(slug, n)

    def event(self, slug: str, n: int) -> None:
        ts = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"- `{ts}` · **no-op re-run** <!-- agent-event kind=noop-rerun ts={ts} -->"
        comments = renovate.read("api", f"repos/{slug}/issues/{n}/comments?per_page=100", shape=COMMENTS)
        if comments is None:
            warn(f"the no-op re-run event of {slug}#{n} was not written: the comments read failed")
            return
        mine = next((c for c in comments if (c["body"] or "").startswith(SUMMARY)), None)
        if mine is None:
            w = gh.run("api", "-X", "POST", f"repos/{slug}/issues/{n}/comments", "-f", f"body={SUMMARY}\n{line}")
        else:
            w = gh.run("api", "-X", "PATCH", f"repos/{slug}/issues/comments/{mine['id']}", "-f", f"body={mine['body']}\n{line}")
        if w.returncode:
            warn(f"the no-op re-run event of {slug}#{n} was refused: {w.stderr.strip() or 'gh gave no output'}")

    # --- the ring ------------------------------------------------------------------------------------------------------

    def ring(self, slug: str) -> None:
        body = {"repo": slug.split("/")[-1], "stack": self.a.stack, "loop_ns": self.a.loop_ns, "unit": "-", "source": "scan-pass"}
        url = os.environ.get("AGENT_LOOP_WEBHOOK") or DEFAULT_WEBHOOK
        req = urllib.request.Request(f"{url}/coordinate", data=json.dumps(body, separators=(",", ":")).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
                ok = 200 <= r.status < 300
        except (urllib.error.URLError, OSError):
            ok = False
        if not ok:
            warn(f"the ring for {slug} was refused")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.launch")
    ap.add_argument("repo")
    for flag in ("stack", "repos", "main-repo", "loop-ns"):
        ap.add_argument(f"--{flag}", required=True)
    ap.add_argument("--scan-start", type=int, required=True)
    a = ap.parse_args(argv)
    run = Launch(a)
    spawns: list[list[str]] = []
    reruns: list[tuple[str, int, int]] = []
    rings: list[str] = []
    for raw in sys.stdin.read().splitlines():
        line = raw.rstrip()
        f = line.split()
        if f[:1] == ["spawn"] and 3 <= len(f) <= 4:
            spawns.append([f[1], f[2], f[3] if len(f) == 4 else ""])
            continue
        if f[:1] == ["ring"] and len(f) == 2:
            rings.append(f[1])
            continue
        m = RERUN.fullmatch(line)
        if m:
            reruns.append((m[1], int(m[2]), int(m[3])))
        print(line)
    for slug, n, round_ in reruns:
        run.rerun(slug, n, round_)
    rc, clean = run.spawns(spawns)
    if rc == 0 and clean:
        for slug in rings:
            run.ring(slug)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
