"""The scan's `merge-conflict` replay family as a ruled comparison against the `merge-conflict` entry (`SCAN-CLAUSE-PR`, homelab#4484).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`).
New: `python -m scan_island.scan.prs.merge_conflict teststuffstash/homelab --facts <file>` run by `World.run` (`WORKER_AUTHOR` scrubbed)
on the recorded world `pr-board` with the case's one pull request lifted onto it by this module's own `lift`; the facts file names no
live worker and no item session, the lifted pull read carries the body of the case's list entry, null where the entry holds none, the lifted
comments read carries the comments of the case's PR view (an empty list where the directory holds no view of it), the lifted list
entry carries that view's head and reviews and the check runs read and the status read of that head carry its `statusCheckRollup`
(check runs only; the status read answers no status), and each
issue of the case's open issue list (`world/gh/issues-list.json`, where the directory holds one) is served as an open issue with its labels.
The decision is computed from each side's own run, never written. A compared case is one BOTH sides decided.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .compare import _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result, lift_comments
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
FAMILY = FIXTURES / "merge-conflict"
DIRECTORIES = ("clause", "debounced", "null-author", "source-issue-blocked")
FLOOR = 7
NEW = [sys.executable, "-m", "scan_island.scan.prs.merge_conflict", REPO]
RULINGS_NAME = "merge-conflict.rulings"
REC_HEAD = "3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4"  # #3557's head, as pr-board records it


@dataclass(frozen=True)
class Case:
    directory: str
    number: int

    @property
    def name(self) -> str:
        return f"{self.directory}/{self.number}"

    @property
    def dir(self) -> Path:
        return FAMILY / self.directory


def _pr_list(directory: str) -> list[dict]:
    return json.loads((FAMILY / directory / "world" / "gh" / "pr-list.json").read_text("utf-8"))


def family_cases() -> list[Case]:
    return [Case(d, e["number"]) for d in DIRECTORIES for e in _pr_list(d)]


CASES = family_cases()


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def family_entry(case: Case) -> dict:
    [e] = [x for x in _pr_list(case.directory) if x["number"] == case.number]
    return e


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    lines = stream.decode().splitlines()
    n = case.number
    pre = "OUT ORPHAN [homelab] "
    if f"OUT UNIT merge-conflict|homelab|pr-{n}" in lines:
        return "unit"
    if any(ln.startswith(f"{pre}⚠ merge-conflict PR #{n} is seat-authored") for ln in lines):
        return "seat-authored"
    if any(ln.startswith(f"{pre}⚠ merge-conflict PR #{n} has a NULL author") for ln in lines):
        return "null author"
    if any(ln.startswith(f"{pre}⏳ merge-conflict DEBOUNCED — PR #{n}:") for ln in lines):
        return "debounced"
    for i, ln in enumerate(lines[:-1]):
        if ln.startswith(f"{pre}⏳ merge-conflict held — source issue #") and lines[i + 1] == f"OUT ORPHAN   PR #{n}":
            return "source issue blocked"
    for ln in lines:
        if ln.startswith(("OUT UNIT ", "OUT ORPHAN ")) and (f"pr-{n}" in ln or re.search(rf"PR #{n}(?!\d)", ln)):
            return None
    return "no line"


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


def lift_checks(rec: Path, prov: dict, out: Path, view: dict) -> list[dict]:
    """The check runs read and the status read of the view's head, as copies of #3557's recorded ones: one check run per
    `CheckRun` of the view's `statusCheckRollup`, its status and conclusion in lower case, and no status."""
    oid = view["headRefOid"]
    runs_read = next((r for r in prov["reads"] if r["argv"][0] == "api" and r["argv"][1].endswith(f"{REC_HEAD}/check-runs?per_page=100")), None)
    status_read = next((r for r in prov["reads"] if r["argv"] == ["api", f"repos/{REPO}/commits/{REC_HEAD}/status"]), None)
    if runs_read is None or status_read is None:
        raise NotLifted("the recorded world pr-board holds no check runs read or no status read of #3557's head")
    rec_runs = json.loads((rec / runs_read["file"]).read_text("utf-8"))
    rollup = view.get("statusCheckRollup", [])
    if any(c["__typename"] != "CheckRun" for c in rollup):
        raise NotLifted("the view's statusCheckRollup holds an entry that is no CheckRun")
    runs = [
        {**copy.deepcopy(rec_runs["check_runs"][0]), "name": c["name"], "status": c["status"].lower(), "conclusion": c["conclusion"].lower() if c["conclusion"] else None}
        for c in rollup
    ]
    (out / "lifted.check-runs.json").write_text(json.dumps({**rec_runs, "total_count": len(runs), "check_runs": runs}, ensure_ascii=False) + "\n", "utf-8")
    status = {**json.loads((rec / status_read["file"]).read_text("utf-8")), "sha": oid, "statuses": []}
    (out / "lifted.status.json").write_text(json.dumps(status, ensure_ascii=False) + "\n", "utf-8")
    return [
        {"argv": ["api", f"repos/{REPO}/commits/{oid}/check-runs?per_page=100"], "file": "lifted.check-runs.json", "auth": "token"},
        {"argv": ["api", f"repos/{REPO}/commits/{oid}/status"], "file": "lifted.status.json", "auth": "token"},
    ]


def lift(case: Case, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO
    list_read = next((r for r in prov["reads"] if r["argv"][:2] == ["pr", "list"]), None)
    if list_read is None:
        raise NotLifted("the recorded world pr-board holds no `pr list` read")
    rec_list = json.loads((rec / list_read["file"]).read_text("utf-8"))
    [rec_entry] = [e for e in rec_list if e["number"] == 3557]

    out = tmp / "lifted" / "pr-board"
    out.mkdir(parents=True)
    for sub in ("writes", "schemas"):
        if (rec / sub).is_dir():
            shutil.copytree(rec / sub, out / sub)

    e = family_entry(case)
    element = copy.deepcopy(rec_entry)
    for k in ("number", "reviewDecision"):
        element[k] = copy.deepcopy(e[k])
    element["author"] = None if e["author"] is None else {**element["author"], "login": e["author"]["login"]}
    element["labels"] = [{**copy.deepcopy(rec_entry["labels"][0]), "name": lb["name"]} for lb in e["labels"]]
    view_file = case.dir / "world" / "gh" / f"pr-view-{case.number}.json"
    view = json.loads(view_file.read_text("utf-8")) if view_file.is_file() else None
    reads = [{"argv": list(list_read["argv"]), "file": "lifted.list.json", "auth": "token"}]
    if view is not None:
        rec_review = rec_entry["reviews"][0]
        element["headRefOid"] = view["headRefOid"]
        element["reviews"] = [{**copy.deepcopy(rec_review), "state": r["state"], "submittedAt": r["submittedAt"]} for r in view["reviews"]]
        reads += lift_checks(rec, prov, out, view)
    (out / "lifted.list.json").write_text(json.dumps([element], ensure_ascii=False) + "\n", "utf-8")
    pull_argv = ["api", f"repos/{REPO}/pulls/3557"]
    pull_read = next((r for r in prov["reads"] if r["argv"] == pull_argv), None)
    if pull_read is None:
        raise NotLifted("the recorded world pr-board holds no pull read of #3557")
    pull = {**json.loads((rec / pull_read["file"]).read_text("utf-8")), "number": case.number, "body": e.get("body")}
    (out / "lifted.pull.json").write_text(json.dumps(pull, ensure_ascii=False) + "\n", "utf-8")
    reads.append({"argv": ["api", f"repos/{REPO}/pulls/{case.number}"], "file": "lifted.pull.json", "auth": "token"})
    comments_read = next((r for r in prov["reads"] if r["argv"] == ["api", f"repos/{REPO}/issues/3147/comments?per_page=100"]), None)
    if comments_read is None:
        raise NotLifted("the recorded world pr-board holds no comments read of #3147")
    rec_comment = json.loads((rec / comments_read["file"]).read_text("utf-8"))[0]
    listed_comments = [] if view is None else view.get("comments", [])
    (out / "lifted.comments.json").write_text(json.dumps(lift_comments(rec_comment, listed_comments), ensure_ascii=False) + "\n", "utf-8")
    reads.append({"argv": ["api", f"repos/{REPO}/issues/{case.number}/comments?per_page=100"], "file": "lifted.comments.json", "auth": "token"})
    issues_file = case.dir / "world" / "gh" / "issues-list.json"
    if issues_file.is_file():
        issue_read = next((r for r in prov["reads"] if r["argv"] == ["api", f"repos/{REPO}/issues/3491"]), None)
        if issue_read is None:
            raise NotLifted("the recorded world pr-board holds no issue read of #3491")
        rec_issue = json.loads((rec / issue_read["file"]).read_text("utf-8"))
        for listed in json.loads(issues_file.read_text("utf-8")):
            labels = [{**copy.deepcopy(rec_issue["labels"][0]), "name": lb["name"]} for lb in listed["labels"]]
            name = f"lifted.issue.{listed['number']}.json"
            (out / name).write_text(json.dumps({**rec_issue, "number": listed["number"], "state": "open", "labels": labels}, ensure_ascii=False) + "\n", "utf-8")
            reads.append({"argv": ["api", f"repos/{REPO}/issues/{listed['number']}"], "file": name, "auth": "token"})
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": prov["writes"]}), "utf-8")
    return World("pr-board", root=out.parent)


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    return lift(case, tmp).run([*(subject or NEW), "--facts", str(facts)], scrub=("WORKER_AUTHOR",))


def new_decision(case: Case, run) -> str | None:
    if run.rc != 0:
        return None
    n = case.number
    out = run.stdout
    if out == "":
        return "no line"
    if re.fullmatch(rf"unit merge-conflict\|homelab\|pr-{n} \S+\n", out):
        return "unit"
    if out == f"report merge-conflict-blocked {REPO}#{n}\n":
        return "blocked"
    if out == f"report merge-conflict-seat-authored {REPO}#{n}\n":
        return "seat-authored"
    if out == f"report merge-conflict-null-author {REPO}#{n}\n":
        return "null author"
    if re.fullmatch(rf"report merge-conflict-source-blocked {re.escape(REPO)}#{n} source=#[0-9]+\n", out):
        return "source issue blocked"
    if re.fullmatch(rf"report merge-conflict-debounced {re.escape(REPO)}#{n} [0-9a-f]{{12}}\n", out):
        return "debounced"
    return None


# ── the result ───────────────────────────────────────────────────────────────────────────────────────

def old_stream(case: Case) -> tuple[bytes, bytes]:
    return run_actions_case(case.dir)


def compare(case: Case, subject: Sequence[str] | None = None) -> Result:
    try:
        stream, expected = old_stream(case)
    except ReplayRed as e:
        return Result(case, None, None, f"the old member did not replay: {e}")
    if stream != expected:
        return Result(case, None, None, "the old member's stream is not its expected/actions.txt")
    old = old_decision(case, stream)
    if old is None:
        return Result(case, None, None, "the old stream holds no decision")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            run = new_run(case, tmp, subject)
        except (NotLifted, UnrecordedCall) as e:
            return Result(case, old, None, f"not lifted or unrecorded: {e}")
    new = new_decision(case, run)
    if new is None:
        return Result(case, old, None, f"the new side exited {run.rc} or printed a line no decision reads: {run.stderr.strip()[:200]}")
    return Result(case, old, new)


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
