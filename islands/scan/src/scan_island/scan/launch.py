"""The launch of a pass's output (specs/dispatch.md §SCAN-DISPATCH-ATOMIC, §SCAN-DISPATCH-RERUN).

    python -m scan_island.scan.launch <owner/repo> --stack <s> --repos "<names>" --main-repo <name> --loop-ns <ns> --scan-start <epoch>

Reads a pass's standard output on standard input and acts on it. Before its first launcher call it decides which `spawn
queued-dispatch` lines it launches (a line is held, with one `report launch-held` line, when its issue's footprint overlaps that of
another launch of the run that writes files, or when the ceiling leaves no room), counts the repo's live workers once and
gives every launcher call the same `--wip`: the live workers plus the launches decided, at most the ceiling. One launcher call per
launched `spawn <unit> <lane>` line (the last
token `bump-class=<c>` becomes `--bump-class`, `work-branch=<b>` becomes `--work-branch`; the two `assembly` tokens are dropped), the dispatch signal after each launch
that exited 0, and, after the last launcher call, the delete of the `state-fp` marker comment of each `report
<clause>-marked <owner/repo>#<n> <hash>` line whose `spawn` line no launcher call exited 0 for, one launcher-direct re-run per `report <clause>-noop-rerun <owner/repo>#<n> round=<k>` line (before the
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

from .. import dispatch, gh, renovate
from ..grammar import SUMMARY
from ..strict import Nullable
from . import snapshot
from .holds.footprint import footprint_of, footprint_script, overlaps
from .prs.assembly import goal_of
from .prs.source import source_issue
from .wake.switchboard import DEFAULT_WEBHOOK

ROOT = Path(__file__).resolve().parents[5]
QUEUED = "queued-dispatch"
WRITERS = ("c4c5-redispatch", "changes-requested", "merge-conflict", "unarmed-major", "infra-enrich", "ci-red")
HARVESTED = ("merged-closeout", "arbitrate", "changes-requested", "goal-checkpoint")
RERUN = re.compile(r"report [a-z-]+-noop-rerun ([^\s#]+)#([0-9]+) round=([0-9]+)$")
PULL = {"body": Nullable(str), "head": {"ref": str}}
ISSUE = {"labels": [{"name": str}]}
COMMENTS = [{"id": int, "body": Nullable(str)}]
MARKED = re.compile(r"report (merge-conflict|unarmed-major|ci-red|arbitrate|assembly-cr|assembly-ci-red|goal-checkpoint-c|goal-checkpoint-b)"
                    r"-marked ([^\s#]+)#([0-9]+) (\S+)$")
MARKER_PAGES = [[{"id": int, "body": Nullable(str), "user": Nullable({"type": str})}]]  # `--paginate --slurp`: a list of pages
ASSEMBLY_PULL = {"body": Nullable(str)}


def words(var: str, default: list[str]) -> list[str]:
    return shlex.split(os.environ[var]) if os.environ.get(var) else default


def warn(msg: str) -> None:
    print(f"scan-island: launch: {msg}", file=sys.stderr)


def is_goal(unit: str) -> bool:
    f = unit.split("|")
    return len(f) > 3 and f[3] == "goal"


def item_of_unit(unit: str) -> tuple[str, int]:
    """(`issue` or `pr`, the number) of the unit's item field."""
    kind, _, num = unit.split("|")[2].partition("-")
    return kind, int(num)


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
        self.wip: str | None = None
        self.started: list[list[str]] = []  # the `spawn` lines a launcher call exited 0 for

    def argv(self, unit: str, extra: list[str]) -> list[str] | None:
        if self.wip is not None:
            extra = [*extra, "--wip", self.wip]
        p = subprocess.run([*py("scan_island.dispatch"), "argv", *self.stack_args, "--unit", unit, *extra],
                           capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        return json.loads(p.stdout) if p.returncode == 0 else None

    def call(self, argv: list[str]) -> int:
        return subprocess.run([*self.launcher, *argv], check=False, stdout=sys.stderr).returncode

    # --- what the run launches ---------------------------------------------------------------------------------------

    def decide(self, spawns: list[list[str]], reruns: list[tuple[str, int, int]], order: dict) -> tuple[list[list[str]], list[str]]:
        """(the `spawn` lines to launch, in their order; the `report launch-held` lines). Sets `self.wip` for every launcher call."""
        flight = [s for s in spawns if s[0].split("|")[0] != QUEUED]
        queued = [s for s in spawns if s[0].split("|")[0] == QUEUED]
        if not (reruns or spawns):
            return [], []
        name = self.a.repo.split("/")[-1]
        live = dispatch.live_workers(name)
        if live is None:
            warn_line = f"{dispatch.PROBE_FAILED}: {name}"
            print(warn_line, file=sys.stderr)
        ceiling = dispatch.ceiling()
        ahead = len(reruns) + len(flight)
        taken: list[list[str]] = []
        held: list[str] = []
        if queued:
            testable = [q for q in queued if not is_goal(q[0])]
            writers = [("pr", n, i) for (_, n, _), i in zip(reruns, order["reruns"], strict=True)]
            writers += [(*item_of_unit(f[0]), order[id(f)]) for f in flight if f[0].split("|")[0] in WRITERS and not is_goal(f[0])]
            compare = bool(testable) and (bool(writers) or len(testable) > 1)
            board = self.board() if compare else None
            cache: dict[tuple[str, str], bool] = {}
            script = footprint_script()
            holders: list[tuple[str, str | None]] = []  # (the name printed, the footprint; None = cannot be known)
            for kind, n, _i in sorted(writers, key=lambda w: w[2]):
                got = self.resolve(board, f"{kind}-{n}")
                if got is not None and got not in holders:
                    holders.append(got)
            for q in queued:
                unit = q[0]
                hits: list[str] = []
                mine: tuple[str, str | None] | None = None
                if compare and not is_goal(unit):
                    mine = self.resolve(board, item_of_unit(unit)[0] + "-" + str(item_of_unit(unit)[1]))
                    for hname, hprint in holders:
                        if mine is None:
                            break
                        if mine[1] is None or hprint is None:
                            same = True
                        else:
                            key = (mine[1], hprint)
                            if key not in cache:
                                try:
                                    cache[key] = overlaps(self.a.repo, script, *key)
                                except SystemExit:
                                    cache[key] = True
                            same = cache[key]
                        if same and hname not in hits:
                            hits.append(hname)
                if hits:
                    held.append(f"report launch-held {unit} overlaps=" + ",".join(hits))
                    continue
                if live is None:
                    held.append(f"report launch-held {unit} live=unreadable")
                    continue
                if live + ahead >= ceiling:
                    held.append(f"report launch-held {unit} live={live} ahead={ahead} ceiling={ceiling}")
                    continue
                taken.append(q)
                ahead += 1
                if mine is not None and not is_goal(unit) and mine not in holders:
                    holders.append(mine)
        launches = len(reruns) + len(flight) + len(taken)
        self.wip = str(1 if live is None else min(live + launches, ceiling))
        keep = [s for s in spawns if any(s is x for x in (*flight, *taken))]
        return keep, held

    def board(self) -> snapshot.Snapshot | None:
        """The open issue list and the open pull request list, once; None (one line on standard error) when either cannot be read."""
        try:
            return snapshot.read(self.a.repo)
        except snapshot.Unreadable as e:
            warn(f"the footprints were not compared: {e}")
            return None

    def resolve(self, board: snapshot.Snapshot | None, key: str) -> tuple[str, str | None] | None:
        """(the name the hold line prints, the footprint — None when it cannot be known) of an item the run launches, or None when it holds nothing."""
        kind, _, num = key.partition("-")
        n = int(num)
        if board is None:
            return key, None
        if kind == "pr":
            pull = next((p for p in board.prs if p["number"] == n), None)
            if pull is None:
                return key, None
            src = source_issue(pull["body"])
            if src is None:
                return None
            n = src
        issue = next((i for i in board.issues if i["number"] == n), None)
        if issue is None:
            return f"issue-{n}", "*"
        try:
            return f"issue-{n}", footprint_of(self.a.repo, issue)
        except SystemExit:
            return f"issue-{n}", None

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
            for spawn in lines:
                unit, lane, last = spawn
                if lane in refused:
                    continue
                argv = self.argv(unit, self.flags(unit, lane, last))
                if argv is None:
                    print(f"report launch-failed {unit} exit=2")
                    return 2, False
                rc = self.call(argv)
                if rc == 0:
                    self.started.append(spawn)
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

    # --- the markers of the rides that did not start -------------------------------------------------------------------

    def take_back(self, marked: list[re.Match[str]], spawns: list[list[str]]) -> None:
        """Deletes the marker of each `-marked` line whose `spawn` line did not start, in the order of the `-marked` lines."""
        unstarted_checkpoint = any(s[0].startswith("goal-checkpoint|") and s not in self.started for s in spawns)
        for m in marked:
            clause, slug, n, digest = m[1], m[2], int(m[3]), m[4]
            name = slug.split("/")[-1]
            if clause in ("assembly-cr", "assembly-ci-red"):
                token = f"{'assembly' if clause == 'assembly-cr' else clause}=pr-{n}"
                mine = [s for s in spawns if s[0].split("|")[:2] == ["goal-checkpoint", name] and s[2] == token]
            elif clause == "goal-checkpoint-b":
                if not unstarted_checkpoint:
                    continue
                pull = renovate.read("api", f"repos/{slug}/pulls/{n}", shape=ASSEMBLY_PULL)
                if pull is None:
                    self.kept(clause, slug, n, digest, "the pull request read failed")
                    continue
                goal = goal_of({"body": pull["body"] or ""})
                mine = [s for s in spawns if s[0].split("|")[:3] == ["goal-checkpoint", name, f"issue-{goal}"]]
            else:
                unit = ["goal-checkpoint", name, f"issue-{n}"] if clause == "goal-checkpoint-c" else [clause, name, f"pr-{n}"]
                mine = [s for s in spawns if s[0].split("|")[:3] == unit]
            if mine and not any(s in self.started for s in mine):
                self.withdraw(clause, slug, n, digest)

    def withdraw(self, clause: str, slug: str, n: int, digest: str) -> None:
        pages = renovate.read("api", "--paginate", "--slurp", f"repos/{slug}/issues/{n}/comments?per_page=100", shape=MARKER_PAGES)
        if pages is None:
            self.kept(clause, slug, n, digest, "the comments read failed")
            return
        marker = f"🤖 `state-fp:{clause}:{digest}`"
        found = [c for page in pages for c in page
                 if (c["body"] or "").startswith(marker) and c["user"] is not None and c["user"]["type"] == "Bot"]
        if not found:
            self.kept(clause, slug, n, digest, "no comment of the App starts with the marker")
            return
        w = gh.run("api", "-X", "DELETE", f"repos/{slug}/issues/comments/{found[-1]['id']}")  # oldest first: the last is the newest
        if w.returncode:
            self.kept(clause, slug, n, digest, f"the delete was refused: {' '.join(w.stderr.split()) or 'gh gave no output'}")
            return
        print(f"report {clause}-marker-withdrawn {slug}#{n} {digest}")

    def kept(self, clause: str, slug: str, n: int, digest: str, why: str) -> None:
        print(f"report {clause}-marker-kept {slug}#{n} {digest}")
        warn(f"the {clause} marker of {slug}#{n} was kept: {why}")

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
    marked: list[re.Match[str]] = []
    order: dict = {"reruns": []}  # the place of each line among the launches of work in flight
    for at, raw in enumerate(sys.stdin.read().splitlines()):
        line = raw.rstrip()
        f = line.split()
        if f[:1] == ["spawn"] and 3 <= len(f) <= 4:
            spawns.append([f[1], f[2], f[3] if len(f) == 4 else ""])
            order[id(spawns[-1])] = at
            continue
        if f[:1] == ["ring"] and len(f) == 2:
            rings.append(f[1])
            continue
        m = RERUN.fullmatch(line)
        if m:
            reruns.append((m[1], int(m[2]), int(m[3])))
            order["reruns"].append(at)
        if mark := MARKED.fullmatch(line):
            marked.append(mark)
        print(line)
    launched, held = run.decide(spawns, reruns, order)
    for slug, n, round_ in reruns:
        run.rerun(slug, n, round_)
    for line in held:
        print(line)
    rc, clean = run.spawns(launched)
    run.take_back(marked, spawns)
    if rc == 0 and clean:
        for slug in rings:
            run.ring(slug)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
