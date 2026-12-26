"""The assembly replay families as a comparison (Goal #4884, child #4889; the mechanism of tests/compare_scan_pr_changes_requested.py).

Families: `assembly-cr-emit`, `-themed-emit`, `-no-trailer`, `-debounced`, `-merge-debounced`, `-dispatch-marker` and every directory of
`assembly-ci-red` (the row id of a directory of that family is `assembly-ci-red/<directory>`).

old — the fixture directory replayed through the adapter (`replay.run_actions_case`).
new — `python -m scan_island.scan.prs.assembly teststuffstash/homelab` over the recorded world `goal-checkpoint`; a `dispatch-marker`
directory: the marker stage `scan_island.scan.prs.conflict_marker` with the `spawn` line of the unit the family's old side marks.

The lift puts the case's one pull request on the world as A (the worlds page's derivation: number 3270, its head the recorded head of #3270,
whose check runs the world records) with the case's body, labels and review decision (the PR view's, else the list's, else REVIEW_REQUIRED);
the case's check runs (CheckRun entries of the list entry or the PR view) replace the recorded head's check runs, its changed files the recorded
files read, its reviews the recorded PR view's reviews and its comments the recorded comments of #3270. A marker comment is lifted as the fixture
holds it (its hash is the old member's, never recomputed). A case that holds none of these keeps the recorded answer.

The facts compared are the decision each side reached — `unit`, `no-trailer`, `debounced`, `settling`, `held` (the `agent/error`/`agent/blocked`
line), `ci-red-report` (the old member's report line for a red assembly on a codeowner path) or `nothing` — and the marker the dispatch writes
(`assembly-cr`, `assembly-ci-red`, or none). The Goal's number and the pull request's are never compared.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .replay import FIXTURES, run_actions_case
from .sequence import derive_open_pr
from .world import World

REPO = "teststuffstash/homelab"
RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "assembly.rulings"
WORLD = "goal-checkpoint"
N = 3270
HEAD = "2c9b66f3a1925d96de3a8823e93e04d83443d752"
LIST = "pr-list.json"
FILES = f"api.pulls.{N}.files@per_page=100&page=1.json"
CHECKS = f"api.commits.{HEAD}.check-runs@per_page=100.json"
VIEW = f"pr-view-{N}.commits,reviews,statusCheckRollup.json"
COMMENTS = f"api.issues.{N}.comments@per_page=100.json"
LABELLED = 2
ENTRY = [sys.executable, "-m", "scan_island.scan.prs.assembly", REPO]
MARKER_STAGE = [sys.executable, "-m", "scan_island.scan.prs.conflict_marker", REPO]
CR = ["assembly-cr-emit", "assembly-cr-themed-emit", "assembly-cr-no-trailer", "assembly-cr-debounced", "assembly-cr-merge-debounced", "assembly-cr-dispatch-marker"]
RED = ["codeowner-path-report-only", "debounced", "dispatch-marker", "emits", "green-nothing", "in-flight-held", "rerun-red-again-rearms", "themed-emits"]
DIRS = {**{n: FIXTURES / n for n in CR}, **{f"assembly-ci-red/{n}": FIXTURES / "assembly-ci-red" / n for n in RED}}
IDS = list(DIRS)
MARKER_IDS = ["assembly-cr-dispatch-marker", "assembly-ci-red/dispatch-marker"]


@dataclass(frozen=True)
class Facts:
    decision: str
    marker: str  # the clause of the marker written, `none` otherwise
    note: str = ""

    def key(self) -> tuple:
        return (self.decision, self.marker)

    def describe(self) -> str:
        return f"decision {self.decision}, marker {self.marker}" + (f" ({self.note})" if self.note else "")


def old_facts(row_id: str) -> tuple[Facts, bool]:
    """(the facts of the old stream, the stream equals the family's expected file)."""
    actual, expected = run_actions_case(DIRS[row_id])
    text = actual.decode("utf-8")
    if "OUT UNIT goal-checkpoint" in text:
        decision = "unit"
    elif "no line-anchored" in text:
        decision = "no-trailer"
    elif "DEBOUNCED" in text:
        decision = "debounced"
    elif "SETTLING" in text:
        decision = "settling"
    elif "has ci-red (FU-143)" in text:
        decision = "ci-red-report"
    else:
        decision = "nothing"
    m = re.search(r"CALL gh pr comment \d+ .*--body 🤖 `state-fp:([a-z-]+):", text)
    return Facts(decision, m[1] if m else "none"), actual == expected


def _read(p: Path):
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def _replace(w: World, file: str, items: list, key: str | None = None) -> None:
    answer = w._answer(file)  # noqa: SLF001 — the lift fills a list the recording holds otherwise
    (answer if key is None else answer[key])[:] = items


def lift(row_id: str) -> World:
    d = DIRS[row_id]
    gh = d / "world" / "gh"
    listed = _read(gh / "pr-list.json")
    view = next((_read(p) for p in sorted(gh.glob("pr-view-*.json"))), None)
    files = next((_read(p) for p in sorted(gh.glob("*-files.json"))), None)
    w = World(WORLD)
    i = len(w.get(LIST, ()))
    derive_open_pr(w)
    w.set(LIST, (i, "headRefOid"), HEAD)
    entry = listed[0] if listed else {}
    # the family's Goal is the world's #3118 (the entry reads the Goal's issue before it prints a unit; the world records that one)
    w.set(LIST, (i, "body"), re.sub(r"(?m)^Assembly-for: #\d+", "Assembly-for: #3118", entry.get("body", w.get(LIST, (i, "body")))))
    decision = (view or {}).get("reviewDecision") or entry.get("reviewDecision") or "REVIEW_REQUIRED"
    w.set(LIST, (i, "reviewDecision"), decision)
    if entry.get("labels"):
        template = w.get(LIST, (LABELLED, "labels", 0))
        w.set(LIST, (i, "labels"), [{**template, "name": x["name"]} for x in entry["labels"]])
    rollup = [r for r in (entry.get("statusCheckRollup") or (view or {}).get("statusCheckRollup") or []) if r["__typename"] == "CheckRun"]
    if rollup:
        t = w.get(CHECKS, ("check_runs", 0))
        _replace(w, CHECKS, [{**t, "name": r["name"], "status": r["status"].lower(), "conclusion": (r["conclusion"] or "").lower() or None, "started_at": r["startedAt"]} for r in rollup], "check_runs")
    if files:
        t = w.get(FILES, (0,))
        _replace(w, FILES, [{**t, "filename": f["filename"], "sha": f["sha"], "status": f["status"]} for f in files])
    if view:
        t = w.get(VIEW, ("reviews", 0))
        w.set(VIEW, ("reviews",), [{**t, "state": r["state"], "submittedAt": r["submittedAt"]} for r in view["reviews"]])
        c = w.get(COMMENTS, (0,))
        _replace(w, COMMENTS, [{**c, "body": x["body"], "created_at": x["createdAt"], "updated_at": x["createdAt"]} for x in view["comments"]])
    elif row_id not in MARKER_IDS:
        c = w.get(COMMENTS, (0,))
        _replace(w, COMMENTS, [{**c, "body": "a comment", "created_at": "2026-11-12T08:00:00Z", "updated_at": "2026-11-12T08:00:00Z"}])
    return w


def new_facts(row_id: str) -> Facts:
    w = lift(row_id)
    if row_id in MARKER_IDS:
        spawn = "spawn goal-checkpoint|homelab|issue-1 master " + ("assembly=pr-3270" if row_id == "assembly-cr-dispatch-marker" else "assembly-ci-red=pr-3270")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "lines.txt"
            f.write_text(spawn + "\n")
            run = w.run(["sh", "-c", 'exec "$@" < "$LINES"', "sh", *MARKER_STAGE], env={"LINES": str(f)})
        if run.rc != 0:
            return Facts("nothing", "none", f"rc {run.rc}: {run.stderr.strip()}")
        m = re.match(r"report ([a-z-]+)-marked ", run.stdout)
        return Facts("nothing", m[1] if m and m[1] in ("assembly-cr", "assembly-ci-red") else "none")
    run = w.run(ENTRY)
    if run.rc != 0:
        return Facts("nothing", "none", f"the component answered rc {run.rc}: {run.stderr.strip()}")
    out = run.stdout.splitlines()
    decision = "nothing"
    for line in out:
        if line.startswith("unit "):
            decision = "unit"
        elif m := re.match(r"report assembly-(?:cr|ci-red)-(no-trailer|debounced|settling|error|blocked) ", line):
            decision = "held" if m[1] in ("error", "blocked") else m[1]
    return Facts(decision, "none")


def compared(row_id: str) -> tuple[Facts, Facts]:
    return old_facts(row_id)[0], new_facts(row_id)


def load_rulings(known: set[str]) -> dict[str, tuple[str, str]]:
    from .compare import parse_rulings

    return parse_rulings(RULINGS_FILE.read_text("utf-8"), known, RULINGS_FILE.name)


def differs(old: Facts, new: Facts) -> bool:
    return bool(new.note) or old.key() != new.key()


def verdict(old: Facts, new: Facts, ruling: tuple[str, str] | None) -> str | None:
    if differs(old, new) and ruling is None:
        return f"unruled difference — old: {old.describe()}; new: {new.describe()}; rule it spec/old/new in {RULINGS_FILE.name}"
    if not differs(old, new) and ruling is not None:
        return f"ruling `{ruling[0]}` for a row that does not differ — remove it"
    return None
