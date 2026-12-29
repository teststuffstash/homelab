"""The scan's `ci-red` replay families as a ruled comparison against the `ci-red` entry and the escalation (`SCAN-CLAUSE-PR`, homelab#4886).

Cases: every row of `ci-red-fleet-hold`, `ci-red-arbitrate-belt` and `ci-red-human-ruling-hold`; the one case of each of `ci-red-goal-head-excluded`,
`ci-red-rounds-sibling-mention`, `ci-red-stale-sha-escalates` and `ci-red-stale-sha-hold`; the four cases of `ci-red-rounds-two-channels`; and the
cases `no-op-after-directive-cired-{first,second,undirected}` of the `arbitrate` family.

Old: the family replayed through the adapter (`replay.run_actions_case`, or `replay.run_row` for a `mode: table` row over the family's own clause
parts), each stream equal to its expected file. New: `python -m scan_island.scan.prs.ci_red teststuffstash/homelab --facts <file>` (`WORKER_AUTHOR`
scrubbed) and, over the same world, `python -m scan_island.scan.prs.escalate teststuffstash/homelab` fed the entry's lines — two processes over one
lifted world: the recorded world `pr-board` (a copy) with pull request #3557 made the case's pull request by this module's `lift`:

* the case's head ref, labels, review decision, reviews (the reviewer's), comments (REST shape, from the old view or the old REST answer), commits
  (a commit whose headline says merge has two parents), the check runs of its head, and its source issue — the old member's issue renumbered to #3491
  in every branch name, body and read (the renumbering is stated per case by `ISSUE`);
* the old member's rounds bound is `RED_MAX` (3 in the families that set it, else the default 5), the entry's is five: a case whose pull request has
  rounds is given `5 - RED_MAX` more, dated before every commit, so a pull request at the old bound is at the entry's;
* a `state-fp:` marker of the old text (no clause) is lifted as the entry's marker (`state-fp:ci-red:<hash>`) over the state it was equal to;
* the fleet reads: the old member's run lists and run views, the repository's other open pull requests' comments, and `master`'s newest run.
The facts file names no live worker and no item session.

The decision is computed from each side's own run, never written, over this vocabulary: `unit`; `held <arm> <job>/<step>`; `debounced`;
`re-run <k>`; `escalate` (the label `agent/arbitrate` added and one `arbitrate` event written); `nothing`. The old stream's decision is read from its
`OUT` lines and its `CALL` lines (writes), the new side's from the entry's last line and the escalation's writes; lines of the entry that name no
decision (`ci-red-sibling-list-unreadable`, `ci-red-fleet-unreadable`) are no decision. A compared case is one BOTH sides decided.
`tests/replay.py`, `tests/compare.py`, `tests/compare_scan_pr_changes_requested.py`, `tests/compare_scan_pr_noop.py` and `tests/world.py` are imported, not edited.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from scan_island.grammar import events

from .compare import MERGE_SHAPES, _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result
from .compare_scan_pr_noop import lift_comments
from .replay import (
    FIXTURES,
    ROOT,
    ReplayRed,
    compose_actions,
    load_family,
    load_rows,
    run_actions_case,
    run_row,
)
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
RULINGS_NAME = "ci-red.rulings"
LABEL = "agent/arbitrate"
ENTRY = [sys.executable, "-m", "scan_island.scan.prs.ci_red", REPO]
ESCALATE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.escalate", REPO]
HEAD = "3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4"  # #3557's head, as pr-board records it
WORKER = "app/homelab-agents-1234"
RUN_AT = "2026-09-10T00:00:00Z"  # the fleet-hold family's cutoff (`CI_HOLD_CUTOFF`) plus 24 hours: its window is the entry's
EARLY = "2026-01-01T00:00:00Z"
ISSUE = 3491  # the one source issue pr-board records
ARBITRATE = FIXTURES / "arbitrate"
FAMILIES = ("ci-red-fleet-hold", "ci-red-arbitrate-belt", "ci-red-human-ruling-hold")
SINGLES = ("ci-red-goal-head-excluded", "ci-red-rounds-sibling-mention", "ci-red-stale-sha-escalates", "ci-red-stale-sha-hold")
TWO_CHANNELS = ("ci-red-rounds-two-channels", "ci-red-rerun-wake", "ci-red-rerun-wake-dispatch", "ci-red-deferred-then-debounced")
CIRED = tuple(f"no-op-after-directive-cired-{s}" for s in ("first", "second", "undirected"))


@dataclass(frozen=True)
class Case:
    family: str
    id: str
    kind: str  # "table" | "actions"
    dir: Path
    ref: str = ""  # the row id (table)

    @property
    def name(self) -> str:
        return f"{self.family}/{self.id}"


def _cases() -> list[Case]:
    out: list[Case] = []
    for f in FAMILIES:
        d = FIXTURES / f
        out += [Case(f, r.id, "table", d, r.id) for r in load_rows(load_family(d))]
    out += [Case(f, f, "actions", FIXTURES / f) for f in SINGLES]
    out += [Case("ci-red-rounds-two-channels", c, "actions", FIXTURES / "ci-red-rounds-two-channels" / c) for c in TWO_CHANNELS]
    out += [Case("arbitrate", c, "actions", ARBITRATE / c) for c in CIRED]
    return out


CASES = _cases()
FLOOR = len(CASES)


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_stream(case: Case) -> tuple[bytes, bytes]:
    if case.kind == "actions":
        return run_actions_case(case.dir)
    fam = load_family(case.dir)
    [row] = [r for r in load_rows(fam) if r.id == case.ref]
    with tempfile.TemporaryDirectory() as t:
        script = Path(t) / "clause.sh"
        script.write_text(compose_actions(fam), "utf-8")
        return run_row(fam, row, ["bash", str(script)])


def red_max(case: Case) -> int:
    fam = load_family(case.dir)
    for e in fam.lists.get("env", []):
        if e.startswith("RED_ROUNDS_MAX="):
            return int(e.split("=")[1])
    m = re.search(r"^RED_MAX=([0-9]+)", (case.dir / "bridge.sh").read_text("utf-8") if (case.dir / "bridge.sh").exists() else "", re.M)
    return int(m[1]) if m else 5


def old_decision(case: Case, stream: bytes) -> str | None:
    text = stream.decode()
    lines = text.splitlines()
    rerun = [m[1] for ln in lines if (m := re.search(r"OUT → noop-rerun .*--round ([0-9]+) ", ln))]
    if len(rerun) == 1:
        return f"re-run {rerun[0]}"
    held = sorted({m[1] + " " + m[2] for m in re.finditer(r"ci-red HELD \(([a-z-]+)\) — PR #[0-9]+: (\S[^\\\n]*?)(?:\\n|$)", text)})
    if held:
        return "held " + "; held ".join(held)
    label = any(re.fullmatch(r"CALL gh api -X POST repos/[^ ]+/issues/[0-9]+/labels -f labels\[\]=agent/arbitrate", ln) for ln in lines)
    event = any(ln.startswith("CALL gh api --method ") and "agent-event kind=arbitrate" in ln for ln in lines)
    if label and event:
        return "escalate"
    if label != event:
        return None
    if "ci-red DEBOUNCED" in text:
        return "debounced"
    if any(re.fullmatch(r"OUT UNITS .*\S.*", ln) for ln in lines):
        return "unit"
    if case.family == "ci-red-rounds-two-channels" or case.id == "ci-red-rounds-sibling-mention":
        noop = re.search(r"^OUT NOOP (\S+)$", text, re.M)
        rounds = re.search(r"^OUT RED_ROUNDS ([0-9]+)$", text, re.M)
        if noop and noop[1] != "<none>":
            return "escalate"
        if rounds:
            return "escalate" if int(rounds[1]) >= red_max(case) else "unit"
        if case.id == "ci-red-deferred-then-debounced":
            return "unit"  # the stream ends at the gate, which did not hold
    return "nothing"


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Scenario:
    head_ref: str = "fix/issue-3491-x"
    labels: list[str] = field(default_factory=list)
    review_decision: str = "REVIEW_REQUIRED"
    reviews: list[tuple[str, str]] = field(default_factory=list)  # (state, submittedAt), by the reviewer
    checks: list[tuple[str, str | None, str]] = field(default_factory=lambda: [("ci", "failure", "2026-09-09T09:00:00Z")])  # (name, conclusion, started_at)
    comments: list[dict] = field(default_factory=list)  # body, created_at, login, type, association, id
    commits: list[tuple[str, bool]] = field(default_factory=lambda: [("2026-09-09T08:00:00Z", False)])  # (date, merge)
    source: bool = True
    source_comments: list[dict] = field(default_factory=list)
    siblings: list[dict] = field(default_factory=list)  # number, headRefName, body, comments: [body]
    sibling_fail: bool = False
    own_run: list[dict] | None = None  # jobs of the newest failed run of the head
    master: list[dict] | str | None = None  # jobs of master's failed run; "ok"; "fail"
    own_fail: bool = False
    others: list[dict] = field(default_factory=list)  # number, comments
    others_fail: bool = False
    extra_rounds: int = 0
    marker: str | None = None  # `current` | `earlier` | None: a `state-fp:ci-red:` marker over this state
    marker_at: str = "2026-09-09T09:30:00Z"


def _j(p: Path) -> object:
    return json.loads(p.read_text("utf-8"))


def _w(p: Path, v: object) -> None:
    p.write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")


def fp_of(s: Scenario, shift_hours: int = 0) -> str:
    """The entry's fingerprint text (the page's), computed here from the scenario, as the gates test does from the world."""
    rec = WORLDS / "pr-board"
    statuses = _j(rec / f"api.commits.{HEAD}.status.json")["statuses"]  # type: ignore[index]
    folded = []
    for name, conclusion, started in s.checks:
        at = (datetime.strptime(started, "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=shift_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        folded.append(f"{name}={(conclusion or 'pending').upper()}@{at}")
    folded += [f"{x['context']}={x['state'].upper()}@{x['created_at']}" for x in statuses]
    verdict = max((at for _, at in s.reviews), default="")
    text = f"head={HEAD}|review={s.review_decision}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def lift(s: Scenario, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    out = tmp / "lifted" / "pr-board"
    shutil.copytree(rec, out)
    reads: list[dict] = list(prov["reads"])

    def serve(argv: Sequence[str], name: str, body: object) -> None:
        _w(out / name, body)
        reads[:] = [r for r in reads if r["argv"] != list(argv)] + [{"argv": list(argv), "file": name, "auth": "token"}]

    # the list entry of #3557
    entries = _j(out / "pr-list.json")
    e = next(x for x in entries if x["number"] == 3557)  # type: ignore[union-attr]
    e["author"] = {**e["author"], "login": WORKER}
    e["headRefName"], e["reviewDecision"] = s.head_ref, s.review_decision
    e["labels"] = [{**e["labels"][0], "name": n} for n in s.labels]
    tpl_review = next(r for r in e["reviews"] if r["author"]["login"] == "homelab-reviewer")
    e["reviews"] = [{**copy.deepcopy(tpl_review), "state": st, "submittedAt": at} for st, at in s.reviews]
    others = [x for x in entries if x["number"] != 3557]  # type: ignore[union-attr]
    for o in s.others:
        others.append({**copy.deepcopy(others[0]), "number": o["number"]})
    _w(out / "pr-list.json", [e, *others])
    list_argv = next(r["argv"] for r in reads if r["file"] == "pr-list.json")
    # the pull read: the body names the source issue
    pull = _j(out / "api.pulls.3557.json")
    pull["body"] = f"Fixes #{ISSUE}" if s.source else "No issue is named here."  # type: ignore[index]
    _w(out / "api.pulls.3557.json", pull)
    # the check runs of the head
    runs = _j(out / f"api.commits.{HEAD}.check-runs@per_page=100.json")
    tpl = runs["check_runs"][0]  # type: ignore[index]
    runs["check_runs"] = [{**copy.deepcopy(tpl), "name": n, "conclusion": c, "status": "completed" if c else "in_progress", "started_at": at} for n, c, at in s.checks]  # type: ignore[index]
    _w(out / f"api.commits.{HEAD}.check-runs@per_page=100.json", runs)
    # the comments of #3557 (REST shape)
    tpl_c = copy.deepcopy(_j(out / "api.issues.3147.comments@per_page=100.json")[0])  # type: ignore[index]

    def comment(c: dict, i: int) -> dict:
        user = None if c.get("type") is None else {**copy.deepcopy(tpl_c["user"]), "login": c.get("login") or "someone", "type": c["type"]}
        return {**copy.deepcopy(tpl_c), "id": c.get("id", 7000 + i), "body": c["body"], "created_at": c["created_at"], "updated_at": c["created_at"],
                "user": user, "author_association": c.get("association") or "NONE"}

    mine = [{"body": "Agent run stats", "created_at": f"{EARLY[:4]}-01-{i + 1:02d}T00:00:00Z", "type": "User", "association": "COLLABORATOR"} for i in range(s.extra_rounds)]
    mine += s.comments
    if s.marker:
        mine.append({"body": f"🤖 `state-fp:ci-red:{fp_of(s, 1 if s.marker == 'earlier' else 0)}`", "created_at": s.marker_at, "type": "User", "association": "COLLABORATOR"})
    mine.sort(key=lambda c: c["created_at"])
    _w(out / "api.issues.3557.comments@per_page=100.json", [comment(c, i) for i, c in enumerate(mine)])
    _w(out / f"api.issues.{ISSUE}.comments@per_page=100.json", [comment(c, 8000 + i) for i, c in enumerate(s.source_comments)])
    # the commits: the PR view and the pull-commits read
    view = _j(out / "pr-view-3557.commits.json")
    parents = _j(out / "api.pulls.3557.commits@per_page=100.json")
    rc, rp = view["commits"][0], next(x for x in parents if len(x["parents"]) == 1)  # type: ignore[index]
    vc, pc = [], []
    for i, (date, merge) in enumerate(s.commits):
        oid = hashlib.sha1(f"{date}/{i}".encode()).hexdigest()  # noqa: S324
        vc.append({**copy.deepcopy(rc), "committedDate": date, "oid": oid, "messageHeadline": "Merge branch master" if merge else "fix"})
        pc.append({**copy.deepcopy(rp), "sha": oid, "parents": [copy.deepcopy(rp["parents"][0]) for _ in range(2 if merge else 1)]})
    _w(out / "pr-view-3557.commits.json", {**view, "commits": vc})  # type: ignore[dict-item]
    _w(out / "api.pulls.3557.commits@per_page=100.json", pc)
    # the siblings
    allp = _j(out / "pr-list-all.json")
    tpl_p = copy.deepcopy(allp[0])  # type: ignore[index]
    tpl_cm = copy.deepcopy(tpl_p["comments"][0])
    sib = []
    for x in s.siblings:
        sib.append({**copy.deepcopy(tpl_p), "number": x["number"], "headRefName": x["headRefName"], "body": x["body"],
                    "comments": [{**copy.deepcopy(tpl_cm), "body": b} for b in x["comments"]]})
    _w(out / "pr-list-all.json", sib)
    # the fleet reads
    if s.own_run is not None:
        failed = [{"conclusion": "failure", "createdAt": RUN_AT, "databaseId": 44627741717, "headSha": HEAD, "status": "completed"}]
        _w(out / f"run-list.commit.{HEAD}.status-failure.json", failed)
        _w(out / "run-view-44627741717.jobs.json", {"jobs": s.own_run})
    if isinstance(s.master, list):
        _w(out / "run-list.branch.master.status-completed.json", [{"conclusion": "failure", "createdAt": RUN_AT, "databaseId": 51129404310, "headSha": "0" * 40, "status": "completed"}])
        _w(out / "run-view-51129404310.jobs.json", {"jobs": s.master})
    elif s.master == "ok" or s.master == "fail":
        _w(out / "run-list.branch.master.status-completed.json", [{"conclusion": "success", "createdAt": RUN_AT, "databaseId": 51129404310, "headSha": "0" * 40, "status": "completed"}])
    for o in s.others:
        body = [{**copy.deepcopy(tpl_c), "id": 9000 + i, "body": c["body"], "created_at": c["created_at"], "updated_at": c["created_at"],
                 "user": {**copy.deepcopy(tpl_c["user"]), "login": "homelab-agents-1234[bot]", "type": "Bot"}} for i, c in enumerate(o["comments"])]
        serve(["api", f"repos/{REPO}/issues/{o['number']}/comments?per_page=100"], f"lifted.issues.{o['number']}.comments.json", body)
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": prov["writes"]}), "utf-8")
    w = World("pr-board", root=out.parent)
    if s.sibling_fail:
        w.fault("pr-list-all.json", "fail")
    if s.own_fail:
        w.fault(f"run-list.commit.{HEAD}.status-failure.json", "fail")
    if s.master == "fail":
        w.fault("run-list.branch.master.status-completed.json", "fail")
    if s.others_fail:
        for f in [f"api.issues.{n}.comments@per_page=100.json" for n in (3147, 3056, 2798)] + [f"lifted.issues.{o['number']}.comments.json" for o in s.others]:
            w.fault(f, "fail")
    del list_argv
    return w


# ── the scenarios, from each family's old world ───────────────────────────────────────────────────────


def _gh(root: Path, name: str) -> object:
    return json.loads((root / "gh" / name).read_text("utf-8"))


def _rename(text: str, old_issue: str | None) -> str:
    return text if not old_issue else re.sub(rf"(?<![0-9]){old_issue}(?![0-9])", str(ISSUE), text)


def view_comments(view: dict, types: dict[str, str], tpl: dict, old_issue: str | None) -> list[dict]:
    rec = {**tpl, "user": {"login": "x", "type": "User"}}
    return [
        {"body": _rename(c["body"], old_issue), "created_at": c["created_at"], "login": (c["user"] or {}).get("login"), "type": (c["user"] or {}).get("type"),
         "association": c["author_association"]}
        for c in lift_comments(rec, view["comments"], types)
    ]


def _types(root: Path) -> dict[str, str]:
    types: dict[str, str] = {}
    for f in (root / "gh").glob("api-repos-*-comments.json"):
        types |= {c["node_id"]: c["user"]["type"] for c in json.loads(f.read_text("utf-8")) if c.get("node_id")}
    return types


def scenario(case: Case, root: Path, max_: int) -> Scenario:
    """The case's one pull request as a scenario, from the old world `root` (the directory with `gh/`)."""
    tpl = {"body": "", "created_at": "", "updated_at": "", "author_association": "NONE"}
    s = Scenario(extra_rounds=0)
    fam, cid = case.family, case.id
    if fam == "ci-red-goal-head-excluded":
        s.head_ref = "goal/281-delta-redesign"
        s.source = False
        return s
    if fam == "ci-red-fleet-hold":
        return fleet(case, root, s)
    if fam in ("ci-red-arbitrate-belt", "ci-red-human-ruling-hold", "ci-red-stale-sha-escalates", "ci-red-stale-sha-hold") or cid.startswith("ci-red-stale"):
        checks = _gh(root, "api-repos-teststuffstash-oracle-fleet-commits-5b353fe9abcdef0123456789abcdef0123456789-check-runs.json")["check_runs"]  # type: ignore[index]
        s.checks = [(c["name"], c["conclusion"], "2026-09-09T09:00:00Z") for c in checks]
        s.head_ref, s.source = "fix/issue-1515-something", False
        s.comments = [{"body": "Agent run stats", "created_at": f"2026-09-0{i}T10:00:00Z", "type": "User", "association": "COLLABORATOR"} for i in range(1, 4)]
        s.extra_rounds = 5 - max_
        s.commits = [("2026-09-09T08:00:00Z", False)]
        return s
    view = _gh(root, "pr-view-43.json") if (root / "gh" / "pr-view-43.json").exists() else _gh(root, "pr-view-1540.json")
    old_issue = None
    if fam == "arbitrate":
        old_issue = "1530"
        entry = next(x for x in _gh(root, "pr-list.json") if x["number"] == 1540)  # type: ignore[union-attr]
        s.head_ref = _rename(entry["headRefName"], old_issue)
        types = _types(root)
        s.comments = view_comments(view, types, tpl, old_issue)  # type: ignore[arg-type]
        src = _gh(root, "issue-view-1530.json")
        s.source_comments = view_comments({"comments": src["comments"]}, types, tpl, old_issue)  # type: ignore[index]
        s.commits = [(c["committedDate"], c["messageHeadline"].startswith(MERGE_SHAPES)) for c in view["commits"]]  # type: ignore[index]
        s.extra_rounds = 5 - max_
        return s
    # the circles pull request #43 (two-channels, sibling-mention)
    types = _types(root)
    s.comments = view_comments(view, types, tpl, None)  # type: ignore[arg-type]
    s.commits = [(c["committedDate"], c["messageHeadline"].startswith(MERGE_SHAPES)) for c in view["commits"] if c.get("committedDate")]  # type: ignore[index]
    s.head_ref = {"ci-red-rounds-sibling-mention": "fix/issue-19-thing", "ci-red-rounds-two-channels": "fix/issue-19-thing"}.get(cid, "fix/issue-1108-ci-red-rerun-wake")
    s.extra_rounds = 5 - max_
    if "statusCheckRollup" in view:
        s.checks = [(c["name"], c["conclusion"].lower() if c["conclusion"] else None, c["startedAt"]) for c in view["statusCheckRollup"]]  # type: ignore[index]
        s.review_decision = view["reviewDecision"]  # type: ignore[index]
        s.reviews = [(r["state"], r["submittedAt"]) for r in view["reviews"]]  # type: ignore[index]
    is_marked = [c for c in s.comments if re.search(r"`state-fp:[0-9a-f]+`", c["body"])]
    s.comments = [c for c in s.comments if c not in is_marked]
    if is_marked:
        s.marker_at = is_marked[0]["created_at"]
        s.marker = "earlier" if cid == "ci-red-rerun-wake-dispatch" else "current"
    s.source = False
    if (root / "gh" / "pr-list-all.json").exists() and cid != "ci-red-rounds-two-channels":
        listed = _gh(root, "pr-list-all.json")
        s.source = True
        s.siblings = [
            {"number": x["number"], "headRefName": _rename(x["headRefName"], "19"), "body": _rename(x["body"], "19"), "comments": [c["body"] for c in x["comments"]]}
            for x in listed  # type: ignore[union-attr]
            if x["number"] != 43
        ] if cid == "ci-red-rounds-sibling-mention" else []
        if cid == "ci-red-rounds-sibling-mention":
            s.comments = [{**c, "body": c["body"]} for c in s.comments]
    return s


def fleet(case: Case, root: Path, s: Scenario) -> Scenario:
    env = dict(e.split("=", 1) for e in re.findall(r"[A-Z_a-z0-9]+=\S+", [r for r in load_rows(load_family(case.dir)) if r.id == case.ref][0].env))
    first = env["IN_PRS"].split(",")[0]
    s.head_ref, s.source = f"fix/issue-{first}-x", False
    rl = _gh(root, f"run-list-fix-issue-{first}-x-ci-failure.json")
    s.own_run = _gh(root, f"run-view-{rl[0]['databaseId']}.json")["jobs"]  # type: ignore[index]
    m = _gh(root, "run-list-master-ci.json")[0]  # type: ignore[index]
    if env.get("STUB_GH_run_list_master_ci") == "fail":
        s.master = "fail"
    elif m["conclusion"] == "failure":
        s.master = _gh(root, f"run-view-{m['databaseId']}.json")["jobs"]  # type: ignore[index,assignment]
    else:
        s.master = "ok"
    s.others = [
        {"number": x["number"], "comments": [{"body": c["body"], "created_at": c["createdAt"]} for c in x["comments"]]}
        for x in _gh(root, "pr-list-open.json")  # type: ignore[union-attr]
        if x["number"] not in {int(p) for p in env["IN_PRS"].split(",")}
    ]
    s.own_fail = "STUB_GH_run_list_fix_issue_1540_x_ci_failure" in env
    s.others_fail = "STUB_GH_pr_list_open" in env
    return s


def old_root(case: Case, tmp: Path) -> Path:
    if case.kind == "actions":
        return case.dir / "world"
    from .replay import materialise

    fam = load_family(case.dir)
    [row] = [r for r in load_rows(fam) if r.id == case.ref]
    return materialise(fam, row, tmp) / "world"


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_decision(w: World, entry, escalation) -> str | None:
    if entry.rc != 0:
        return None
    lines = [ln for ln in entry.stdout.splitlines() if not re.match(r"report ci-red-(sibling-list|fleet)-unreadable ", ln)]
    if not lines:
        return "nothing"
    last = lines[-1]
    if last.startswith("unit ci-red|"):
        return "unit"
    if m := re.fullmatch(r"report ci-red-held \S+ (\S+) (.+)", last):
        return f"held {m[1]} {m[2]}"
    if last.startswith("report ci-red-debounced "):
        return "debounced"
    if m := re.fullmatch(r"report ci-red-noop-rerun \S+ round=([0-9]+)", last):
        return f"re-run {m[1]}"
    if re.fullmatch(r"report ci-red-(noop-round|rounds-exhausted) \S+", last):
        if escalation is None or escalation.rc != 0:
            return None
        writes = [c for c in escalation.calls if c["kind"] == "write"]
        label = [c for c in writes if c["op"] == "add-labels" and "labels[]=agent/arbitrate" in c["argv"]]
        event = [c for c in writes if c["op"] in ("update-comment", "create-comment") and any(a.startswith("body=") and "kind=arbitrate" in a for a in c["argv"])]
        return "escalate" if len(label) == 1 and len(event) == 1 else None
    return None


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    root = old_root(case, tmp / "old")
    s = scenario(case, root, red_max(case))
    w = lift(s, tmp)
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    entry = w.run([*(subject or ENTRY), "--facts", str(facts)], scrub=("WORKER_AUTHOR",))
    esc = None
    if entry.rc == 0 and re.search(r"^report ci-red-(noop-round|rounds-exhausted) ", entry.stdout, re.M):
        lines = tmp / "lines.txt"
        lines.write_text(entry.stdout)
        esc = w.run(ESCALATE, env={"LINES": str(lines)})
    return w, entry, esc


def compare(case: Case, subject: Sequence[str] | None = None) -> Result:
    try:
        stream, expected = old_stream(case)
    except ReplayRed as e:
        return Result(case, None, None, f"the old member did not replay: {e}")  # type: ignore[arg-type]
    if stream != expected:
        return Result(case, None, None, "the old member's stream is not its expected file")  # type: ignore[arg-type]
    old = old_decision(case, stream)
    if old is None:
        return Result(case, None, None, "the old stream holds no decision")  # type: ignore[arg-type]
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            w, entry, esc = new_run(case, tmp, subject)
        except (NotLifted, UnrecordedCall) as e:
            return Result(case, old, None, f"not lifted or unrecorded: {e}")  # type: ignore[arg-type]
        new = new_decision(w, entry, esc)
    if new is None:
        return Result(case, old, None, f"the new side exited {entry.rc} or its lines are no decision: {(entry.stdout + entry.stderr).strip()[:300]}")  # type: ignore[arg-type]
    return Result(case, old, new)  # type: ignore[arg-type]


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


_ = (os, ROOT, events)
