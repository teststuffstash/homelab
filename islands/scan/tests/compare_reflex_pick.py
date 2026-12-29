"""The review reflex's `review-pick` and `assembly-review-dispatch` replay families as a ruled comparison (homelab#3933).

Old: the family case (a `mode: actions` fixture directory) replayed through the adapter (`replay.run_actions_case`).
New: the tick `scan_island.review_reflex teststuffstash/homelab` as a process against the island's fake `gh`, over the
recorded world `pr-board`, on the case's answers lifted onto it. Unlike `compare.py`'s `lift_row`, the lift here is the
case's own: a fixture holds its own `world/gh/pr-list.json` (and a bridge's `required_json`), and a case's pull
requests carry no `headRefOid`, commit `oid` or parents, so those are derived (below). `compare.py`, `compare_reflex.py`,
`old_subjects.py` and `old_subjects_reflex.py` are not edited.

A compared case is one BOTH sides decided: the old stream exists and the new tick exited 0 (and, for an
`assembly-review-dispatch` case, printed a `dispatch` line for the overridden head). Any other new side — another exit
code, a crash, an unrecorded read, an unlifted case — is a failed comparison no ruling passes. The decision is computed
from both streams (never written): the set of (number, base) picked, or the rubric / model decision of a dispatch.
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
from dataclasses import dataclass
from pathlib import Path

from .compare import MERGE_SHAPES, RULINGS, RulingError, _provenance_text
from .compare import parse_rulings as _parse_rulings
from .replay import FIXTURES, ReplayRed, build_stream, load_family, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"  # the repo of `pr-board`: no bridge of these families sets a slug
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
PICK_DIR = FIXTURES / "review-pick"
DISPATCH_DIR = FIXTURES / "assembly-review-dispatch"
RUBRIC = "--rubric .agents/review-goal.md"
DIFFERS = "decision differs:"
# case name → `not comparable: <field>`: a case whose fixture cannot express a field the component requires and for
# which the lift has no derivation. None at intake.
NOT_COMPARABLE: dict[str, str] = {}
NEW = [sys.executable, "-m", "scan_island.review_reflex", REPO]
DISPATCH_PR = 101  # the one pickable pull request of an `assembly-review-dispatch` case


class NotLifted(Exception):
    """The case cannot be lifted onto the recorded world."""


@dataclass(frozen=True)
class Case:
    family: str  # review-pick | assembly-review-dispatch
    dir: Path

    @property
    def name(self) -> str:
        return self.dir.name


def cases(family: str) -> list[Case]:
    root = {"review-pick": PICK_DIR, "assembly-review-dispatch": DISPATCH_DIR}[family]
    return [Case(family, d) for d in sorted(root.iterdir()) if (d / "fixture.yaml").is_file()]


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str, names: set[str]) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), names, f.name)


# ── the lift ───────────────────────────────────────────────────────────────────────────────────────


def _sha(seed: str) -> str:
    return hashlib.sha1(seed.encode()).hexdigest()  # noqa: S324 — a derived 40-hex value, not a security digest


def _required(case: Case) -> list[str]:
    """The required contexts the case's bridge sets in `required_json` (none when it sets none: `${required_json:-[]}`)."""
    fam = load_family(case.dir)
    for part in fam.lists["parts"]:
        kind, _, name = part.partition(":")
        if kind == "file":
            m = re.search(r"^required_json='(.*)'\s*$", (case.dir / name).read_text("utf-8"), re.MULTILINE)
            if m:
                return json.loads(m[1])
    return []


def _env(case: Case) -> dict[str, str]:
    return dict(e.partition("=")[::2] for e in load_family(case.dir).lists.get("env", []))


def _entries(case: Case) -> list[dict]:
    """The case's open list: the fixture's own `world/gh/pr-list.json`; for a dispatch case, the one pickable pull request."""
    if case.family == "review-pick":
        return json.loads((case.dir / "world" / "gh" / "pr-list.json").read_text("utf-8"))
    return [
        {
            "number": DISPATCH_PR, "createdAt": "2026-08-19T09:00:00Z", "isDraft": False, "mergeStateStatus": "CLEAN",
            "reviewDecision": "REVIEW_REQUIRED", "autoMergeRequest": {"enabledAt": "2026-08-19T09:01:00Z"},
            "statusCheckRollup": [{"conclusion": "SUCCESS"}], "reviews": [],
            "commits": [{"messageHeadline": "feat: dispatch", "committedDate": "2026-08-19T09:00:00Z"}],
            "labels": [], "author": {"login": "app/homelab-agents-1234"}, "headRefName": _env(case)["phead"],
            "baseRefName": "master", "body": "",
        }
    ]


def _check_run(rec: dict, entry: dict, head: str) -> dict:
    """One rollup entry as one check run at the head: its `name` or `context` (else `ci`) is the run's name."""
    value = (entry.get("conclusion") or entry.get("state") or "").upper()
    run = copy.deepcopy(rec)
    run["name"], run["head_sha"] = entry.get("name") or entry.get("context") or "ci", head
    if value in ("PENDING", "EXPECTED", "IN_PROGRESS", "QUEUED", ""):
        run["status"], run["conclusion"] = "in_progress", None
    else:
        run["status"], run["conclusion"] = "completed", value.lower()
    return run


def _shown_on(review: dict, commits: list[dict], oids: list[str], newest: str) -> str | None:
    """The lifted oid GitHub would show the review on; None: on no commit. A fixture's `commit.oid` goes onto that commit's
    lifted oid, and one that is none of the fixture's commits stays as given (no lifted oid). A review with no oid is placed
    by time: after the newest non-merge commit onto the head, else onto the newest commit at or before it."""
    given = (review.get("commit") or {}).get("oid")
    if given:
        return next((o for c, o in zip(commits, oids, strict=True) if c.get("oid") == given), given)
    before = [o for c, o in zip(commits, oids, strict=True) if c["committedDate"] <= review["submittedAt"]]
    if commits and not before:
        return None
    if review["submittedAt"] > newest:
        return oids[-1] if oids else None
    return before[-1]


def lift(case: Case, tmp: Path) -> tuple[World, dict[str, str]]:
    """The case's world: the recorded `pr-board` with its reads replaced by the case's, derived as the issue states."""
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO

    def recorded(argv_head: Sequence[str], pick: str = "") -> tuple[list[str], object]:
        for r in prov["reads"]:
            if r["argv"][: len(argv_head)] == list(argv_head) and pick in " ".join(r["argv"]):
                return r["argv"], json.loads((rec / r["file"]).read_text("utf-8"))
        raise NotLifted(f"the recorded world pr-board holds no read {list(argv_head)} {pick}")

    list_argv, rec_list = recorded(["pr", "list"])
    _, rec_pull = recorded(["api", f"repos/{REPO}/pulls/3557"])
    _, rec_view = recorded(["pr", "view", "3557"], "commits,reviews")
    _, rec_parents = recorded(["api", f"repos/{REPO}/pulls/3557/commits?per_page=100"])
    _, rec_runs = recorded(["api", f"repos/{REPO}/commits/3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4/check-runs?per_page=100"])
    _, rec_status = recorded(["api", f"repos/{REPO}/commits/3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4/status"])
    edited_argv, rec_edited = recorded(["api", "graphql"], "number=3557")
    rules_argv, rec_rules = recorded(["api", f"repos/{REPO}/rules/branches/master"])
    rec_commit, rec_review = rec_view["commits"][0], next(r for r in rec_view["reviews"] if r["author"]["login"] == "homelab-reviewer")  # type: ignore[index]
    rec_element = next(e for e in rec_parents if len(e["parents"]) == 1)  # type: ignore[union-attr]

    out = tmp / "lifted" / "pr-board"
    out.mkdir(parents=True)
    for sub in ("writes", "schemas"):
        if (rec / sub).is_dir():
            shutil.copytree(rec / sub, out / sub)
    reads: list[dict] = []

    def serve(argv: Sequence[str], name: str, body: object) -> None:
        (out / name).write_text(json.dumps(body, ensure_ascii=False) + "\n", "utf-8")
        reads.append({"argv": list(argv), "file": name, "auth": "token"})

    entries = _entries(case)
    open_list = []
    for e in entries:
        n = e["number"]
        head = _sha(f"{case.dir}/{n}/head")
        element = copy.deepcopy(rec_list[0])  # type: ignore[index]
        for k in ("number", "createdAt", "mergeStateStatus", "autoMergeRequest", "reviewDecision", "labels", "author", "headRefName", "baseRefName", "reviews"):
            if k not in e:
                raise NotLifted(f"#{n}: the fixture's entry has no `{k}`")
            element[k] = copy.deepcopy(e[k])
        element["headRefOid"] = head
        open_list.append(element)

        commits = e["commits"]
        oids = [_sha(f"{case.dir}/{n}/{i}") for i in range(len(commits))]
        if oids:
            oids[-1] = head
        view_commits, listed = [], []
        for c, oid in zip(commits, oids, strict=True):
            view_commits.append({**copy.deepcopy(rec_commit), "messageHeadline": c["messageHeadline"], "committedDate": c["committedDate"], "oid": oid})
            parents = [copy.deepcopy(rec_element["parents"][0]) for _ in range(2 if c["messageHeadline"].startswith(MERGE_SHAPES) else 1)]
            listed.append({**copy.deepcopy(rec_element), "sha": oid, "parents": parents})
        newest = max((c["committedDate"] for c in commits if not c["messageHeadline"].startswith(MERGE_SHAPES)), default="")
        view_reviews = []
        for r in e["reviews"]:
            at = _shown_on(r, commits, oids, newest)
            shown = None if at is None else {"oid": at}
            view_reviews.append({**copy.deepcopy(rec_review), "author": {**rec_review["author"], **r["author"]}, "state": r["state"], "submittedAt": r["submittedAt"], "commit": shown})
        serve(["pr", "view", str(n), "--repo", REPO, "--json", "commits,reviews"], f"lifted.view.{n}.json", {"commits": view_commits, "reviews": view_reviews})
        serve(["api", f"repos/{REPO}/pulls/{n}/commits?per_page=100"], f"lifted.parents.{n}.json", listed)
        serve(["api", f"repos/{REPO}/pulls/{n}"], f"lifted.pull.{n}.json", {**copy.deepcopy(rec_pull), "number": n, "draft": e["isDraft"]})
        runs = [_check_run(rec_runs["check_runs"][0], x, head) for x in e["statusCheckRollup"]]  # type: ignore[index]
        serve(["api", f"repos/{REPO}/commits/{head}/check-runs?per_page=100"], f"lifted.runs.{n}.json", {**rec_runs, "total_count": len(runs), "check_runs": runs})  # type: ignore[dict-item]
        serve(["api", f"repos/{REPO}/commits/{head}/status"], f"lifted.status.{n}.json", {**rec_status, "statuses": []})  # type: ignore[dict-item]
        if e["reviewDecision"] == "CHANGES_REQUESTED":
            argv = [f"number={n}" if a == "number=3557" else a for a in edited_argv]
            body = copy.deepcopy(rec_edited)
            pr = body["data"]["repository"]["pullRequest"]  # type: ignore[index]
            pr["number"], pr["lastEditedAt"] = n, e.get("lastEditedAt")
            serve(argv, f"lifted.edited.{n}.json", body)

    serve(list_argv, "lifted.list.json", open_list)
    required = _required(case)
    rules = [r for r in rec_rules if r["type"] != "required_status_checks"]  # type: ignore[union-attr]
    if required:
        shape = next(r for r in rec_rules if r["type"] == "required_status_checks")  # type: ignore[union-attr]
        shape = copy.deepcopy(shape)
        checks = shape["parameters"]["required_status_checks"]
        shape["parameters"]["required_status_checks"] = [{**checks[0], "context": c} for c in required]
        rules.append(shape)
    serve(rules_argv, "lifted.rules.json", rules)
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": prov["writes"]}), "utf-8")
    env = {k: v for k, v in _env(case).items() if k != "phead"}
    return World("pr-board", root=out.parent), env


# ── the decision, computed from each stream ───────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> object:
    text = stream.decode()
    if case.family == "review-pick":
        return frozenset((int(m[1]), m[2]) for m in re.finditer(r"^OUT PICK (\d+) .* (\S+)$", text, re.MULTILINE))
    m = re.search(r"^OUT extra='(.*)'$", text, re.MULTILINE)
    extra = m[1] if m else None
    return None if extra is None else (RUBRIC in extra, _names_model(extra))


def new_decision(case: Case, stream: bytes) -> object:
    text = stream.decode()
    if case.family == "review-pick":
        return frozenset((int(m[1]), m[2]) for m in re.finditer(r"^OUT pick \S+ #(\d+) base=(\S+)$", text, re.MULTILINE))
    m = re.search(rf"^OUT (dispatch {re.escape(REPO)} {DISPATCH_PR}\b.*)$", text, re.MULTILINE)
    return None if m is None else (RUBRIC in m[1], _names_model(m[1]))


def _names_model(text: str) -> bool:
    return "--model" in text or "opus" in text


def describe(case: Case, decision: object) -> str:
    if decision is None:
        return "none"
    if case.family == "review-pick":
        return ", ".join(f"#{n}@{b}" for n, b in sorted(decision)) or "no pick"  # type: ignore[arg-type]
    rubric, model = decision  # type: ignore[misc]
    return f"{'rubric review-goal.md' if rubric else 'no rubric'}, {'a model named' if model else 'no model named'}"


# ── the comparison ─────────────────────────────────────────────────────────────────────────────────


@dataclass
class Result:
    case: Case
    old: bytes
    new: bytes | None
    old_decision: object
    new_decision: object
    failure: str | None = None  # the new side did not decide: a failed comparison no ruling passes

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    @property
    def decisions_differ(self) -> bool:
        return self.old_decision != self.new_decision

    def decision_text(self) -> str:
        return f"old: {describe(self.case, self.old_decision)}; new: {describe(self.case, self.new_decision)}"


def compare(case: Case, subject: Sequence[str] | None = None) -> Result:
    if case.name in NOT_COMPARABLE:
        raise ValueError(f"{case.name} is named not comparable: {NOT_COMPARABLE[case.name]}")
    fam = load_family(case.dir)
    try:
        old, expected = run_actions_case(case.dir)
    except ReplayRed as e:
        return Result(case, b"", None, None, None, f"the old member did not replay: {e}")
    if old != expected:
        return Result(case, old, None, old_decision(case, old), None, "the old member's stream is not its expected/actions.txt")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            world, env = lift(case, tmp)
        except (NotLifted, ReplayRed) as e:
            return Result(case, old, None, old_decision(case, old), None, f"not lifted: {e}")
        try:
            run = world.run(list(subject or NEW), env=env)
        except UnrecordedCall as e:
            return Result(case, old, None, old_decision(case, old), None, f"unrecorded: {e}")
        new = build_stream(fam, b"", run.stdout.encode(), run.stderr.encode(), run.rc, tmp)
    decision = new_decision(case, new)
    failure = None
    if run.rc != 0:
        failure = f"the new side exited {run.rc}: {run.stderr.strip()}"
    elif case.family == "assembly-review-dispatch" and decision is None:
        failure = "the new side printed no `dispatch` line for the overridden head"
    return Result(case, old, new, old_decision(case, old), decision, failure)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes. A failed comparison never passes; a differing case needs a ruling; the decision is
    computed (a decision that differs needs a reason starting `decision differs:`, an equal one must not)."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {rulings_file(result.case.family).name}:\n{result.old.decode()}\n--- new ---\n{(result.new or b'').decode()}"
    word, reason = ruling
    if result.decisions_differ and not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if not result.decisions_differ and reason.startswith(DIFFERS):
        return f"the decisions are equal ({result.decision_text()}) and the ruling's reason starts `{DIFFERS}`"
    if result.decision_text() not in reason:
        return f"the ruling's reason does not state the decision on both sides as computed: `{result.decision_text()}`"
    return None


__all__ = ["Case", "Result", "cases", "compare", "verdict", "load_rulings", "NOT_COMPARABLE", "RULINGS", "RulingError", "DIFFERS", "PICK_DIR", "DISPATCH_DIR"]
