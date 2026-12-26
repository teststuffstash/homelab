"""The scan's `arbitrate` replay family as a ruled comparison against the `arbitrate` entry and the escalation (`SCAN-CLAUSE-PR`, homelab#4887).

Cases: every case of the family `arbitrate` except the six `no-op-after-directive-cr-*` (compared by `compare_scan_pr_noop.py`) and the three
`no-op-after-directive-cired-*` (compared by `compare_scan_pr_ci_red.py`): 22 cases.

Old: the case replayed through the adapter (`replay.run_actions_case`), its stream equal to its expected file. New: `python -m scan_island.scan.prs.arbitrate
teststuffstash/homelab` (`WORKER_AUTHOR` scrubbed) and, over the same world, when the entry prints `report arbitrate-ruled …`, `python -m
scan_island.scan.prs.escalate teststuffstash/homelab` fed the entry's lines — two processes over one lifted world: the recorded world `pr-board` (a copy)
with pull request #3147 made the case's pull request by this module's `lift`:

* the case's labels, `reviewDecision` (the list entry's, else the view's), armed state (the list entry's `autoMergeRequest`), reviews, check runs (the
  view's roll-up), comments (REST shape: an author named `homelab-agents-1234` is an App, `type` `Bot`; any other or none a `User`) and commits (a
  commit whose headline says merge has two parents);
* a `state-fp:` marker of the old text (no clause, or `arbitrate:`, a hex hash) is lifted as the entry's marker over the state it was written for:
  the hash is the entry's fingerprint of the lifted state, computed here from the page's text;
* the `blocked-on: issue=<n>` / `pr=<n>` targets the old world holds are served as the target's `state` (lower case); one it holds none of is a read that fails;
* the events read of #3147 is the old world's events file, an empty list where it holds none; `STUB_GH=fail` is the comments read and the PR view of
  `commits` failing. The case's other pull requests (the old list's) are lifted as list entries carrying their labels.

The decision is computed from each side's own run, never written, over this vocabulary: `unit`; `blocked-on <marker>`; `debounced`; `nothing`;
`released` (the label `agent/arbitrate` removed: the old belt's `DELETE`, the escalation's `remove-label`; the old member prints its `unit` too, so `unit + released`);
`ruled, label kept` (the entry printed `arbitrate-ruled` and the escalation wrote nothing); `unreadable` (the new side only: exit 4); `no-op round <result>`
(the old `NOOP_ROUND_JQ` fixtures, which pin no clause of the new component); `harvest store` (the old member's goal-child harvest). A compared case is
one BOTH sides decided. `tests/replay.py`, `tests/compare.py`, `tests/compare_scan_pr_changes_requested.py`, `tests/compare_scan_pr_noop.py`,
`tests/compare_scan_pr_ci_red.py` and `tests/world.py` are imported, not edited.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .compare import MERGE_SHAPES, _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NotLifted, Result
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
RULINGS_NAME = "arbitrate.rulings"
LABEL = "agent/arbitrate"
FAMILY = FIXTURES / "arbitrate"
EXCLUDED = re.compile(r"no-op-after-directive-(cr|cired)-")
ENTRY = [sys.executable, "-m", "scan_island.scan.prs.arbitrate", REPO]
ESCALATE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.escalate", REPO]
HEAD = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"  # #3147's head, as pr-board records it
APP = "homelab-agents-1234"
FU147 = ("fu147-refire-blocked", "fu147-refire-blocked-agent-summary", "quoted-mid-body")
PR = 3147


@dataclass(frozen=True)
class Case:
    id: str
    family: str = "arbitrate"

    @property
    def name(self) -> str:
        return f"{self.family}/{self.id}"

    @property
    def dir(self) -> Path:
        return FAMILY / self.id


CASES = [Case(d.name) for d in sorted(FAMILY.iterdir()) if d.is_dir() and not EXCLUDED.match(d.name)]
FLOOR = len(CASES)


def load_rulings() -> dict[str, tuple[str, str]]:
    f = RULINGS_DIR / RULINGS_NAME
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_stream(case: Case) -> tuple[bytes, bytes]:
    return run_actions_case(case.dir)


def old_decision(case: Case, stream: bytes) -> str | None:
    text = stream.decode()
    lines = text.splitlines()
    if case.id in FU147:
        m = re.search(r"^OUT NOOP_RESULT=(.*)$", text, re.M)
        return None if m is None else f"no-op round {m[1] or 'none'}"
    if "harvest=store" in text:
        return "harvest store"
    removed = any(re.fullmatch(r"CALL gh api -X DELETE repos/[^ ]+/issues/[0-9]+/labels/agent%2Farbitrate", ln) for ln in lines)
    if m := re.search(r"arbitrate BLOCKED-ON — PR #[0-9]+: a terminal ruling recorded `blocked-on: ([^`]+)`", text):
        return f"blocked-on {m[1]}"
    if "arbitrate DEBOUNCED" in text:
        return "debounced"
    if any(re.fullmatch(r"OUT UNIT arbitrate\|.*", ln) for ln in lines):
        return "unit + released" if removed else "unit"
    return "released" if removed else "nothing"


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Scenario:
    labels: list[str] = field(default_factory=lambda: [LABEL])
    others: list[tuple[int, list[str]]] = field(default_factory=list)
    armed: bool = False
    review_decision: str = "REVIEW_REQUIRED"
    reviews: list[tuple[str, str]] = field(default_factory=list)
    checks: list[tuple[str, str | None]] | None = None  # None: the recorded check runs
    comments: list[dict] = field(default_factory=list)  # body, created_at, login
    commits: list[tuple[str, bool]] = field(default_factory=list)  # (headline, merge)
    events: list[dict] = field(default_factory=list)
    targets: dict[str, str | None] = field(default_factory=dict)  # `issues/489` → state, None: unreadable
    fail: bool = False  # every read of the pull request fails (STUB_GH=fail)


def _j(p: Path) -> object:
    return json.loads(p.read_text("utf-8"))


def _w(p: Path, v: object) -> None:
    p.write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")


MARKER = re.compile(r"state-fp:(?:arbitrate:)?([0-9a-f]{6,64})")


def _oid(i: int, headline: str) -> str:
    return hashlib.sha1(f"{i}/{headline}".encode()).hexdigest()  # noqa: S324 — a derived 40-hex value, not a security digest


def fp_of(s: Scenario) -> str:
    """The entry's fingerprint text (the page's), computed here from the scenario and the recorded reads."""
    rec = WORLDS / "pr-board"
    runs = _j(rec / f"api.commits.{HEAD}.check-runs@per_page=100.json")["check_runs"]  # type: ignore[index]
    statuses = _j(rec / f"api.commits.{HEAD}.status.json")["statuses"]  # type: ignore[index]
    folded = [f"{n}={(c or 'pending').upper()}" for n, c in s.checks] if s.checks is not None else [f"{r['name']}={(r['conclusion'] or 'pending').upper()}" for r in runs]
    folded += [f"{x['context']}={x['state'].upper()}" for x in statuses]
    heads = [_oid(i, h) for i, (h, merge) in enumerate(s.commits) if not merge]
    verdict = max((at for st, at in s.reviews if st in ("APPROVED", "CHANGES_REQUESTED")), default="")
    text = f"head={heads[-1] if heads else HEAD}|review={s.review_decision}|checks={','.join(sorted(folded))}|verdict={verdict}"
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def lift(s: Scenario, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    out = tmp / "lifted" / "pr-board"
    shutil.copytree(rec, out)
    reads: list[dict] = list(prov["reads"])
    # the list
    entries = _j(out / "pr-list.json")
    own = next(x for x in entries if x["number"] == PR)  # type: ignore[union-attr]
    tpl_label = copy.deepcopy(next(x for x in entries if x["number"] == 3557)["labels"][0])  # type: ignore[union-attr]
    tpl_review = copy.deepcopy(next(x for x in entries if x["number"] == 3557)["reviews"][0])  # type: ignore[union-attr]
    armed = copy.deepcopy(next(x for x in entries if x["number"] == 3557)["autoMergeRequest"])  # type: ignore[union-attr]
    own["labels"] = [{**tpl_label, "name": n} for n in s.labels]
    own["autoMergeRequest"] = armed if s.armed else None
    own["reviewDecision"] = s.review_decision
    own["reviews"] = [{**copy.deepcopy(tpl_review), "state": st, "submittedAt": at} for st, at in s.reviews]
    rest = [x for x in entries if x["number"] not in (PR,)]  # type: ignore[union-attr]
    for number, names in s.others:
        rest.append({**copy.deepcopy(own), "number": number, "labels": [{**tpl_label, "name": n} for n in names]})
    _w(out / "pr-list.json", [*rest, own])
    # the check runs
    runs_file = out / f"api.commits.{HEAD}.check-runs@per_page=100.json"
    if s.checks is not None:
        runs = _j(runs_file)
        tpl = runs["check_runs"][0]  # type: ignore[index]
        runs["check_runs"] = [{**copy.deepcopy(tpl), "name": n, "conclusion": c, "status": "completed" if c else "in_progress"} for n, c in s.checks]  # type: ignore[index]
        _w(runs_file, runs)
    # the comments (REST shape)
    tpl_c = copy.deepcopy(_j(out / "api.issues.3147.comments@per_page=100.json")[0])  # type: ignore[index]
    lifted = []
    for i, c in enumerate(sorted(s.comments, key=lambda c: c["created_at"])):
        login = c.get("login")
        kind = "Bot" if login == APP else "User"
        body = c["body"]
        if MARKER.search(body) and not body.startswith("blocked-on"):
            body = f"🤖 `state-fp:arbitrate:{fp_of(s)}`"
        lifted.append({**copy.deepcopy(tpl_c), "id": 7000 + i, "body": body, "created_at": c["created_at"], "updated_at": c["created_at"],
                       "user": {**copy.deepcopy(tpl_c["user"]), "login": login or "someone", "type": kind}, "author_association": "NONE"})
    _w(out / "api.issues.3147.comments@per_page=100.json", lifted)
    # the commits
    view = _j(out / "pr-view-3147.commits.json")
    parents = _j(out / "api.pulls.3147.commits@per_page=100.json")
    rc, rp = view["commits"][0], next(x for x in parents if len(x["parents"]) == 1)  # type: ignore[index]
    vc, pc = [], []
    for i, (headline, merge) in enumerate(s.commits):
        oid = _oid(i, headline)
        vc.append({**copy.deepcopy(rc), "committedDate": "2026-09-09T08:00:00Z", "oid": oid, "messageHeadline": headline})
        pc.append({**copy.deepcopy(rp), "sha": oid, "parents": [copy.deepcopy(rp["parents"][0]) for _ in range(2 if merge else 1)]})
    _w(out / "pr-view-3147.commits.json", {**view, "commits": vc})  # type: ignore[dict-item]
    _w(out / "api.pulls.3147.commits@per_page=100.json", pc)
    # the events and the blocked-on targets
    _w(out / "api.issues.3147.events@per_page=100.json", s.events)
    served: dict[str, str] = {}
    for path, state in s.targets.items():
        name = f"lifted.{path.replace('/', '.')}.json"
        _w(out / name, {"state": (state or "open").lower()})
        reads.append({"argv": ["api", f"repos/{REPO}/{path}"], "file": name, "auth": "token"})
        served[path] = name
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": prov["writes"]}), "utf-8")
    w = World("pr-board", root=out.parent)
    for path, state in s.targets.items():
        if state is None:
            w.fault(served[path], "fail")
    if s.fail:
        w.fault("api.issues.3147.comments@per_page=100.json", "fail")
        w.fault("pr-view-3147.commits.json", "fail")
    return w


def scenario(case: Case) -> Scenario:
    """The case's one pull request as a scenario, from the old world."""
    gh = case.dir / "world" / "gh"
    s = Scenario()
    if "STUB_GH=fail" in (case.dir / "fixture.yaml").read_text("utf-8"):
        s.fail = True
    listed = _j(gh / "pr-list.json") if (gh / "pr-list.json").exists() else []
    views = sorted(gh.glob("pr-view*.json"))
    view_file = next((v for v in views if v.name in ("pr-view.json",) or re.fullmatch(r"pr-view-(234|235|236|237)\.json", v.name)), None)
    view = _j(view_file) if view_file else {}
    if listed:
        first = listed[0]
        s.labels = [x["name"] for x in first["labels"]]
        s.armed = first.get("autoMergeRequest") is not None
        s.review_decision = first.get("reviewDecision") or view.get("reviewDecision") or "REVIEW_REQUIRED"  # type: ignore[union-attr]
        s.others = [(x["number"], [y["name"] for y in x["labels"]]) for x in listed[1:]]
    else:
        s.review_decision = view.get("reviewDecision") or "REVIEW_REQUIRED"  # type: ignore[union-attr]
    s.reviews = [(r["state"], r["submittedAt"]) for r in view.get("reviews", [])]  # type: ignore[union-attr]
    if "statusCheckRollup" in view:
        s.checks = [(c["name"], (c.get("conclusion") or None) and c["conclusion"].lower()) for c in view["statusCheckRollup"]]  # type: ignore[index]
    s.comments = [{"body": c["body"], "created_at": c["createdAt"], "login": (c.get("author") or {}).get("login")} for c in view.get("comments", [])]  # type: ignore[union-attr]
    s.commits = [(c["messageHeadline"], c["messageHeadline"].startswith(MERGE_SHAPES)) for c in view.get("commits", [])]  # type: ignore[union-attr]
    events = next(iter(gh.glob("*issues-*-events.json")), None)
    s.events = _j(events) if events else []  # type: ignore[assignment]
    for c in s.comments:
        for kind, ref in re.findall(r"blocked-on: (issue|pr)=([0-9]+)", c["body"]):
            path = f"{'issues' if kind == 'issue' else 'pulls'}/{ref}"
            target = gh / f"{'issue' if kind == 'issue' else 'pr'}-view-{ref}.json"
            s.targets[path] = _j(target)["state"] if target.exists() else None  # type: ignore[index]
    return s


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_decision(entry, escalation) -> str | None:
    if entry.rc == 4:
        errors = entry.stderr.splitlines()
        return "unreadable" if entry.stdout == "" and len(errors) == 1 and errors[0].startswith("UNREADABLE: ") else None
    if entry.rc != 0:
        return None
    lines = entry.stdout.splitlines()
    if not lines:
        return "nothing"
    if len(lines) != 1:
        return None
    line = lines[0]
    if line.startswith("unit arbitrate|"):
        return "unit"
    if line.startswith("report arbitrate-debounced "):
        return "debounced"
    if m := re.fullmatch(r"report arbitrate-blocked-on \S+ (.+)", line):
        return f"blocked-on {m[1]}"
    if re.fullmatch(r"report arbitrate-ruled \S+", line):
        if escalation is None or escalation.rc != 0:
            return None
        removed = [c for c in escalation.calls if c["kind"] == "write" and c["op"] == "remove-label"]
        return "released" if len(removed) == 1 and escalation.stdout.startswith("report arbitrate-released ") else "ruled, label kept"
    return None


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    s = scenario(case)
    w = lift(s, tmp)
    entry = w.run(subject or ENTRY, scrub=("WORKER_AUTHOR",))
    esc = None
    if entry.rc == 0 and re.search(r"^report arbitrate-ruled ", entry.stdout, re.M):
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
            _, entry, esc = new_run(case, tmp, subject)
        except (NotLifted, UnrecordedCall) as e:
            return Result(case, old, None, f"not lifted or unrecorded: {e}")  # type: ignore[arg-type]
        new = new_decision(entry, esc)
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
