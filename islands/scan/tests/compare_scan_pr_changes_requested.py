"""The scan's `changes-requested` replay family as a ruled comparison against the `changes-requested` entry (`SCAN-CLAUSE-PR`, homelab#4385).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`).
New: `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>` run by `World.run` (`WORKER_AUTHOR` scrubbed)
on the recorded world `pr-board` with the case's one pull request lifted onto it (as `compare_reflex_pick.lift` builds one); the facts
file names no live worker and no item session, the lifted pull read carries the body of the case's list entry, null where the entry holds none,
and the lifted comments read carries the comments of the case's PR view (`lift_comments`), an empty list where the directory holds no view of it.
A commit the case's view gives no `committedDate` is not lifted: the old member reads such a commit as no content date (`newest_commit_at` is `""`), and so does the entry over a view without it.
The lifted last-edited read answers the directory's `api-graphql.json` entry for the pull request and, where the directory holds none (`blocked-held`), `lastEditedAt: null` — a body never edited, as every other directory answers for these pull requests.
`tests/replay.py`, `tests/compare.py`, `tests/compare_reflex_pick.py`, `tests/world.py` are imported, not edited.

The decision is computed from each side's own run, never written: `unit`, `re-review pending`, `blocked-on <marker>` (the marker as that side's own line names it), `blocked` (new side only) or `no line`.
A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes.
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

from .compare import MERGE_SHAPES, _provenance_text
from .compare import parse_rulings as _parse_rulings
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILY = FIXTURES / "changes-requested"
DIRECTORIES = ("dispatched", "blocked-held", "blocked-on-human-still-blocked", "body-edit-held", "body-edit-specs-reviewer-held", "reviewable-again-held")
FLOOR = 10
NEW = [sys.executable, "-m", "scan_island.scan.prs.changes_requested", REPO]
RULINGS_NAME = "changes-requested.rulings"
NO_ONE = {"live_workers": [], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}


class NotLifted(Exception):
    """The case cannot be lifted onto the recorded world."""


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


CASES = [
    Case("dispatched", 1095),
    Case("blocked-held", 1094),
    Case("reviewable-again-held", 1096),
    Case("body-edit-held", 1097),
    Case("body-edit-specs-reviewer-held", 1097),
    Case("dispatched", 1098),
    Case("reviewable-again-held", 1099),
    Case("blocked-held", 1100),
    Case("blocked-on-human-still-blocked", 456),
    Case("blocked-on-human-still-blocked", 457),
]


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def _gh(case: Case, name: str) -> Path:
    return case.dir / "world" / "gh" / name


def family_entry(case: Case) -> dict:
    [e] = [x for x in json.loads(_gh(case, "pr-list.json").read_text("utf-8")) if x["number"] == case.number]
    return e


def family_view(case: Case) -> dict | None:
    f = _gh(case, f"pr-view-{case.number}.json")
    return json.loads(f.read_text("utf-8")) if f.is_file() else None


def family_edited(case: Case) -> dict | None:
    f = _gh(case, "api-graphql.json")
    if not f.is_file():
        return None
    return json.loads(f.read_text("utf-8"))["data"]["repository"].get(f"p{case.number}")


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    lines = stream.decode().splitlines()
    n = case.number
    if f"OUT UNIT changes-requested|homelab|pr-{n}" in lines:
        return "unit"
    for i, ln in enumerate(lines[:-1]):
        if ln.startswith("OUT ORPHAN [homelab] ⏳ changes-requested held (re-review pending") and lines[i + 1] == f"OUT ORPHAN   PR #{n}":
            return "re-review pending"
    for ln in lines:
        m = re.fullmatch(rf"OUT ORPHAN \[homelab\] ⏳ changes-requested BLOCKED-ON — PR #{n}: a terminal ruling recorded `blocked-on: (\S+)` and the blocker is still unresolved .*", ln)
        if m:
            return f"blocked-on {m.group(1)}"
    for ln in lines:
        if ln.startswith(("OUT UNIT ", "OUT ORPHAN ")) and (f"pr-{n}" in ln or f"PR #{n}" in ln):
            return None
    return "no line"


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


APPS = ("homelab-agents-1234", "homelab-reviewer")


def lift_comments(rec_comment: dict, listed: list[dict]) -> list[dict]:
    """The comments of a case's PR view as the comments read answers them, oldest first: each a copy of the recorded
    comment with the case's body, time and author. The worker App and the reviewer are `Bot`s, any other login a `User`;
    a null author stays null."""
    out = []
    for c in sorted(listed, key=lambda c: c["createdAt"]):
        login = (c.get("author") or {}).get("login")
        user = None if login is None else {**copy.deepcopy(rec_comment["user"]), "login": login, "type": "Bot" if login in APPS else "User"}
        out.append({**copy.deepcopy(rec_comment), "body": c["body"], "created_at": c["createdAt"], "updated_at": c["createdAt"], "user": user})
    return out


def _oid(case: Case, i: int) -> str:
    return hashlib.sha1(f"{case.name}/{i}".encode()).hexdigest()  # noqa: S324 — a derived 40-hex value, not a security digest


def lift(case: Case, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO

    def recorded(argv_head: Sequence[str], pick: str = "") -> tuple[list[str], object]:
        for r in prov["reads"]:
            if r["argv"][: len(argv_head)] == list(argv_head) and pick in " ".join(r["argv"]):
                return r["argv"], json.loads((rec / r["file"]).read_text("utf-8"))
        raise NotLifted(f"the recorded world pr-board holds no read {list(argv_head)} {pick}")

    list_argv, rec_list = recorded(["pr", "list"])
    _, rec_view = recorded(["pr", "view", "3557"], "commits,reviews")
    _, rec_parents = recorded(["api", f"repos/{REPO}/pulls/3557/commits?per_page=100"])
    edited_argv, rec_edited = recorded(["api", "graphql"], "number=3557")
    [rec_entry] = [e for e in rec_list if e["number"] == 3557]  # type: ignore[union-attr]
    rec_commit = rec_view["commits"][0]  # type: ignore[index]
    rec_review = next(r for r in rec_view["reviews"] if r["state"] == "CHANGES_REQUESTED")  # type: ignore[index]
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

    n = case.number
    e = family_entry(case)
    element = copy.deepcopy(rec_entry)
    for k in ("number", "reviewDecision", "headRefName"):
        element[k] = copy.deepcopy(e[k])
    element["author"] = {**element["author"], "login": e["author"]["login"]}
    element["labels"] = [{**copy.deepcopy(rec_entry["labels"][0]), "name": lb["name"]} for lb in e["labels"]]
    serve(list_argv, "lifted.list.json", [element])
    _, rec_pull = recorded(["api", f"repos/{REPO}/pulls/3557"])
    serve(["api", f"repos/{REPO}/pulls/{n}"], "lifted.pull.json", {**copy.deepcopy(rec_pull), "number": n, "body": e.get("body")})  # type: ignore[dict-item]

    view = family_view(case)
    _, rec_comments = recorded(["api", f"repos/{REPO}/issues/3147/comments?per_page=100"])
    listed_comments = [] if view is None else view.get("comments", [])
    serve(["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"], "lifted.comments.json", lift_comments(rec_comments[0], listed_comments))  # type: ignore[index]
    if view is not None:
        commits = [c for c in view["commits"] if "committedDate" in c]
        view_commits, listed = [], []
        for i, c in enumerate(commits):
            oid = _oid(case, i)
            view_commits.append({**copy.deepcopy(rec_commit), "messageHeadline": c["messageHeadline"], "committedDate": c["committedDate"], "oid": oid})
            parents = [copy.deepcopy(rec_element["parents"][0]) for _ in range(2 if c["messageHeadline"].startswith(MERGE_SHAPES) else 1)]
            listed.append({**copy.deepcopy(rec_element), "sha": oid, "parents": parents})
        reviews = [
            {**copy.deepcopy(rec_review), "state": r["state"], "submittedAt": r["submittedAt"], "author": {**rec_review["author"], "login": r["author"]["login"]}}
            for r in view["reviews"]
        ]
        serve(["pr", "view", str(n), "--repo", REPO, "--json", "commits,reviews"], "lifted.view.json", {"commits": view_commits, "reviews": reviews})
        serve(["api", f"repos/{REPO}/pulls/{n}/commits?per_page=100"], "lifted.parents.json", listed)

    edited = family_edited(case)
    body = copy.deepcopy(rec_edited)
    pr = body["data"]["repository"]["pullRequest"]  # type: ignore[index]
    pr["number"], pr["lastEditedAt"] = n, None if edited is None else edited["lastEditedAt"]
    serve([f"number={n}" if a == "number=3557" else a for a in edited_argv], "lifted.edited.json", body)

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
    if re.fullmatch(rf"unit changes-requested\|homelab\|pr-{n} \S+\n", out):
        return "unit"
    if out == f"report changes-requested-rereview-pending {REPO}#{n}\n":
        return "re-review pending"
    if out == f"report changes-requested-blocked {REPO}#{n}\n":
        return "blocked"
    m = re.fullmatch(rf"report changes-requested-blocked-on {re.escape(REPO)}#{n} (\S+)\n", out)
    if m:
        return f"blocked-on {m.group(1)}"
    return None


# ── the result ───────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Result:
    case: Case
    old: str | None
    new: str | None
    failure: str | None = None

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        return f"old: {self.old}; new: {self.new}"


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
