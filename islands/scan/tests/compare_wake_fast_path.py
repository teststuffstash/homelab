"""The unit fast path's replay families as a ruled comparison against `scan_island.scan.wake.fast_path` (`SCAN-WAKE-FASTPATH`, #4892).

Old: the fixture directories `unit-fast-path-author`, `unit-fast-path-blocked-on`, `fu143-fast-path-goal-head` and the
`fast-path` and `fast-path-probe-fail` cases of `session-belt` (`mode: actions`), replayed through the adapter
(`replay.run_actions_case`); one case per leg of a drive (`REACHED:` line), the old stream's own leg read for its decision.
New: `python -m scan_island.scan.wake.fast_path teststuffstash changes-requested|homelab|pr-3557` run by `KubeWorld.run`
over the recorded worlds `pr-board`, `kube-workers` and `kube-sessions` with the case lifted onto pull request #3557: its
open-list entry takes the family view's review decision, labels, author and head (the recorded head and author where the view has
none), the pull read its body (a `#<n>` link rewritten to #3491, the recorded source issue, whose state and labels are the
view of issue `<n>` where the family holds one), the comments read the view's comments (typed as the island's lift types
them), the session-pod read the family's pods renamed to the homelab namespace and #3557, the worker-pod read empty; a fixture
whose env says `STUB_KUBECTL=fail` has both pod reads fail.

The decision is computed from each side's own run, never written: `dispatch`, `held`, `fall through` (the full scan runs) or
`settled` (old only: the unit ends with no dispatch and no full scan). A compared case is one BOTH sides decided; any other
new side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import lift_comments
from .kube_world import KubeWorld
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World

OWNER = "teststuffstash"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
RULINGS_NAME = "unit-fast-path.rulings"
DIFFERS = "decision differs:"
NEW = [sys.executable, "-m", "scan_island.scan.wake.fast_path", OWNER]
UNIT = "changes-requested|homelab|pr-3557"
WORKER = "app/homelab-agents-1234"
FLOOR = 10
LIST = "pr-list.json"
PULL = "api.pulls.3557.json"
SOURCE = "api.issues.3491.json"
COMMENTS = "api.issues.3557.comments@per_page=100.json"
OTHER_COMMENTS = "api.issues.3147.comments@per_page=100.json"
WORKERS = "get.pods.homelab.agent-session.json"
SESSIONS = "get.pods.platform-agents.agent-coordinator.live.json"
APPS = ("homelab-agents-1234", "homelab-reviewer")


@dataclass(frozen=True)
class Case:
    family: str  # the replay family the case belongs to
    directory: Path  # the fixture directory the old member runs
    leg: int  # which `REACHED:` leg of its drive, from 0
    number: int  # the pull request of the leg

    @property
    def name(self) -> str:
        return f"{self.family}/{self.number}"

    @property
    def world(self) -> Path:
        return self.directory / "world"


AUTHOR = FIXTURES / "unit-fast-path-author" / "unit-fast-path-author"
BLOCKED_ON = FIXTURES / "unit-fast-path-blocked-on"
GOAL_HEAD = FIXTURES / "fu143-fast-path-goal-head"
BELT = FIXTURES / "session-belt"

CASES = [
    Case("unit-fast-path-author", AUTHOR, 0, 396),
    *(Case("unit-fast-path-blocked-on", BLOCKED_ON, i, n) for i, n in enumerate(range(396, 402))),
    Case("fu143-fast-path-goal-head", GOAL_HEAD, 0, 309),
    Case("session-belt/fast-path", BELT / "fast-path", 0, 396),
    Case("session-belt/fast-path-probe-fail", BELT / "fast-path-probe-fail", 0, 396),
]


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def view(case: Case) -> dict:
    return json.loads((case.world / "gh" / f"pr-view-{case.number}.json").read_text("utf-8"))


def kube_pods(case: Case) -> list[dict]:
    f = case.world / "kubectl" / "get-pods.json"
    return json.loads(f.read_text("utf-8"))["items"] if f.is_file() else []


def kube_fails(case: Case) -> bool:
    return re.search(r"(?m)^\s*-\s*STUB_KUBECTL=fail\s*$", (case.directory / "fixture.yaml").read_text("utf-8")) is not None


# ── the old side ───────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    """The decision of the case's leg of the old stream: the lines between its `REACHED:` line and the next one."""
    legs: list[list[str]] = []
    for ln in stream.decode().splitlines():
        if ln.startswith("OUT REACHED: end"):
            break
        if ln.startswith("OUT REACHED: "):
            legs.append([])
        elif ln.startswith("OUT ") and legs:
            legs[-1].append(ln[4:])
    if case.leg >= len(legs):
        return None
    leg = legs[case.leg]
    if any(ln.startswith("→ unit fast-path dispatch") for ln in leg):
        return "dispatch"
    if "RETURN 1" in leg:
        return "fall through"
    if any(ln.startswith("unit fast-path: held —") for ln in leg):
        return "held"
    return "settled" if "RETURN 0" in leg else None


def old_stream(case: Case) -> tuple[bytes, bytes]:
    return run_actions_case(case.directory)


# ── the lift ───────────────────────────────────────────────────────────────────────────────────


def lift(case: Case) -> tuple[World, KubeWorld, KubeWorld]:
    g, w, k = World("pr-board"), KubeWorld("kube-workers"), KubeWorld("kube-sessions")
    board = json.loads((WORLDS / "pr-board" / LIST).read_text("utf-8"))
    i = next(j for j, pr in enumerate(board) if pr["number"] == 3557)
    v = view(case)
    g.set(LIST, (i, "reviewDecision"), v["reviewDecision"])
    g.set(LIST, (i, "author", "login"), v["author"]["login"])
    if "headRefName" in v:
        g.set(LIST, (i, "headRefName"), v["headRefName"])
    first = g.get(LIST, (i, "labels", 0))
    g.set(LIST, (i, "labels"), [{**first, "name": lb["name"]} for lb in v["labels"]])
    link = re.search(r"#([0-9]+)", v.get("body") or "")
    g.set(PULL, ("body",), re.sub(r"#[0-9]+", "#3491", v["body"]) if v.get("body") else "")
    if link:
        held = case.world / "gh" / f"issue-view-{link[1]}.json"
        if held.is_file():
            issue = json.loads(held.read_text("utf-8"))
            g.set(SOURCE, ("state",), issue["state"].lower())
            lab = g.get(SOURCE, ("labels", 0))
            g.set(SOURCE, ("labels",), [{**lab, "name": lb["name"]} for lb in issue["labels"]])
    if v.get("comments"):
        rec = g.get(OTHER_COMMENTS, (0,))
        for c in lift_comments(rec, v["comments"]):  # type: ignore[arg-type]
            g.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes={
                ("body",): c["body"], ("created_at",): c["created_at"], ("updated_at",): c["updated_at"],
                ("user", "login"): c["user"]["login"], ("user", "type"): c["user"]["type"],
            })
    w.set(WORKERS, ("items",), [])
    pods = kube_pods(case)
    if pods:
        k.set(SESSIONS, ("items", 0, "metadata", "name"), re.sub(r"^coordinator-[a-z-]+?-(pr-|issue-)", r"coordinator-homelab-\1", pods[0]["metadata"]["name"]).replace(f"pr-{case.number}", "pr-3557"))
        k.set(SESSIONS, ("items", 0, "status", "phase"), pods[0]["status"]["phase"])
    else:
        k.set(SESSIONS, ("items",), [])
    if kube_fails(case):
        w.fault(WORKERS, "fail")
        k.fault(SESSIONS, "fail")
    return g, w, k


def new_run(case: Case, subject: Sequence[str] | None = None):
    g, w, k = lift(case)
    return w.run([*(subject or NEW), UNIT], env={"REPO_MAX_WIP": ""}, gh=g, kube=k)


def new_decision(run) -> str | None:
    if run.rc != 0:
        return None
    out = run.stdout
    if re.fullmatch(r"spawn changes-requested\|homelab\|pr-3557 \S+\n", out):
        return "dispatch"
    if re.fullmatch(rf"report fast-path-held {re.escape(OWNER)}/homelab#3557 item=pr-3557\n", out):
        return "held"
    if re.fullmatch(rf"report fast-path-fallthrough {re.escape(OWNER)}/homelab#3557 \S+\n", out):
        return "fall through"
    return None


def new_doubt(run) -> str:
    return run.stdout.split()[-1]


# ── the result ─────────────────────────────────────────────────────────────────────────────────


@dataclass
class Result:
    case: Case
    old: str | None
    new: str | None
    failure: str | None = None
    doubt: str = ""

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        return f"old: {self.old}; new: {self.new}"


def compare(case: Case, subject: Sequence[str] | None = None) -> Result:
    try:
        stream, expected = old_stream(case)
    except ReplayRed as e:
        return Result(case, None, None, f"the old member did not replay: {e}")
    if stream != expected:
        return Result(case, None, None, "the old member's stream is not its expected/actions.txt")
    old = old_decision(case, stream)
    if old is None:
        return Result(case, None, None, "the old stream holds no decision for the leg")
    try:
        run = new_run(case, subject)
    except UnrecordedCall as e:
        return Result(case, old, None, f"unrecorded: {e}")
    new = new_decision(run)
    if new is None:
        return Result(case, old, None, f"the new side exited {run.rc} or printed a line no decision reads: {run.stderr.strip()[:200]}")
    return Result(case, old, new, doubt=new_doubt(run) if new == "fall through" else "")


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes. A failed comparison never passes; a differing case needs a ruling whose reason starts
    `decision differs:` and states both decisions as computed; a ruling for an equal case fails."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {RULINGS_NAME}: {result.decision_text()}"
    _, reason = ruling
    if not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.decision_text() not in reason:
        return f"the ruling's reason does not state both decisions as computed: `{result.decision_text()}`"
    return None
