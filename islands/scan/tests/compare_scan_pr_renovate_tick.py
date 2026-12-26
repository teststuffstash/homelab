"""The four `renovate-rebase-tick-*` replay families of the scan as a ruled comparison against the Renovate rebase tick (`SCAN-CLAUSE-PR`).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`): the old member's
`renovate-rebase-tick` block, run over the directory's open pull request list.
New: `python -m scan_island.scan.prs.renovate_tick teststuffstash/homelab` run by `World.run` on the recorded world `pr-board`
with the case's one pull request lifted onto it by this module's `lift`: the open list holds one entry, a copy of #3147's with the
case's number, author login and labels (each a copy of #3557's one recorded label with the name in its place); the PR view of
`commits` holds one commit per commit of the directory's PR view, a copy of #3147's first with the case's headline and author logins
and an `oid` of its own; the pull-commits read holds one element per commit, a copy of #3147's first with that `sha`, and one parent
— two, each a copy of the recorded one, for a commit whose headline starts `Merge branch ` (the fixture records no parents); the
pull read is #3147's with the case's number and the body of the directory's PR view; the comments read is the directory's REST
comments answer, where it holds one.

The decision is computed from each side's own run, never written: `adapted`, `rebase already requested`, `no rebase checkbox`,
`box ticked; repair event in a new agent-summary comment`, or `nothing` (no line and no call naming the pull request). A compared
case is one BOTH sides decided.

Not compared: the words of the lines; the old member's body read (`gh pr view --json body,commits`) against the pull read; the
old member's `gh pr edit` against the update of the pull request; the order of the comments read and the tick (the page's ⚖ — the
tick reads first); the lines of the created comment between the marker and the event (the old member writes a header line and an
empty line there, the tick none — the page's create body is the marker, a line end and the event line); the event's words and time.
`tests/replay.py`, `tests/compare.py`, `tests/compare_scan_pr_changes_requested.py` and `tests/world.py` are imported, not edited.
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

from scan_island.grammar import events

from .compare import _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NotLifted, Result
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
PREFIX = "renovate-rebase-tick-"
DIRECTORIES = (
    FIXTURES / "renovate-rebase-tick-adapted",
    FIXTURES / "renovate-rebase-tick-already-ticked",
    FIXTURES / "renovate-rebase-tick-no-checkbox",
    FIXTURES / "renovate-rebase-tick-unticked",
)
FLOOR = 5
NEW = [sys.executable, "-m", "scan_island.scan.prs.renovate_tick", REPO]
RULINGS_NAME = "renovate-rebase-tick.rulings"
MARKER = "<!-- agent-summary -->"
BOX_OFF = "- [ ] <!-- rebase-check -->"
BOX_ON = "- [x] <!-- rebase-check -->"
MERGE_HEADLINE = "Merge branch "
ADAPTED = "adapted"
REQUESTED = "rebase already requested"
NO_BOX = "no rebase checkbox"
TICKED = "box ticked; repair event in a new agent-summary comment"
NOTHING = "nothing"


@dataclass(frozen=True)
class Case:
    directory: str
    number: int

    @property
    def name(self) -> str:
        return f"{self.directory}/{self.number}"

    @property
    def dir(self) -> Path:
        return FIXTURES / self.directory


def _gh(case: Case, file: str) -> object:
    return json.loads((case.dir / "world" / "gh" / file).read_text("utf-8"))


def family_list(directory: str) -> list[dict]:
    return json.loads((FIXTURES / directory / "world" / "gh" / "pr-list-openall.json").read_text("utf-8"))


def family_cases() -> list[Case]:
    return [Case(d.name, e["number"]) for d in DIRECTORIES for e in family_list(d.name)]


CASES = family_cases()


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def family_entry(case: Case) -> dict:
    [e] = [x for x in family_list(case.directory) if x["number"] == case.number]
    return e


def family_view(case: Case) -> dict | None:
    f = case.dir / "world" / "gh" / f"pr-view-{case.number}.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else None


def family_comments(case: Case) -> list[dict] | None:
    f = case.dir / "world" / "gh" / f"api-repos-teststuffstash-homelab-issues-{case.number}-comments.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else None


def ticked(body: str) -> str:
    return "\n".join(line.replace(BOX_OFF, BOX_ON, 1) for line in body.split("\n"))


def created_event(body: str) -> str | None:
    """The kind of the one event a created comment's body holds as its last line, the body starting with the marker line; else None."""
    if not body.startswith(MARKER + "\n"):
        return None
    found = events(body)
    if len(found) != 1 or not re.search(r"<!-- agent-event kind=[a-z-]+ ts=[^ ]+ -->$", body.rsplit("\n", 1)[1]):
        return None
    return found[0][0]


def decision(line: str | None, edited: list[str], created: list[str], body: str) -> str | None:
    """The decision of one side: the kind of line it gave the pull request (or None), the bodies it wrote to the pull request,
    and the bodies of the comments it created on it."""
    if line in (ADAPTED, REQUESTED, NO_BOX, None) and not edited and not created:
        return NOTHING if line is None else line
    if line == TICKED and edited == [ticked(body)] and ticked(body) != body and len(created) == 1 and created_event(created[0]) == "repair":
        return TICKED
    return None


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    n = case.number
    pre = "OUT [homelab] "
    lines = stream.decode().splitlines()
    kinds = {
        f"{pre}⏳ merge-conflict Renovate PR #{n} carries a non-Renovate commit": ADAPTED,
        f"{pre}⏳ merge-conflict Renovate PR #{n}: rebase already requested": REQUESTED,
        f"{pre}⚠ merge-conflict Renovate PR #{n} has no rebase checkbox": NO_BOX,
        f"{pre}✓ merge-conflict Renovate PR #{n}: rebase requested via the checkbox": TICKED,
    }
    said = [kind for ln in lines for start, kind in kinds.items() if ln.startswith(start)]
    if len(said) > 1:
        return None
    named = [ln for ln in lines if ln.startswith("OUT ") and re.search(rf"#{n}(?!\d)", ln)]
    if len(named) != len(said):
        return None
    edited, created = [], []
    for ln in lines:
        m = re.fullmatch(rf"CALL gh pr edit {n} --repo {re.escape(REPO)} --body (.*)", ln)
        if m:
            edited.append(m[1].replace("\\n", "\n"))
        m = re.fullmatch(rf"CALL gh api --method POST repos/{re.escape(REPO)}/issues/{n}/comments -f body=(.*)", ln)
        if m:
            created.append(m[1].replace("\\n", "\n"))
        if ln.startswith("CALL ") and re.search(rf"(?:/|pr \w+ ){n}(?:/|\s|$)", ln) and not (m or ln.startswith(f"CALL gh pr edit {n} ")):
            if not re.fullmatch(rf"CALL gh (?:pr view {n} --repo {re.escape(REPO)} --json body,commits|api repos/{re.escape(REPO)}/issues/{n}/comments --paginate)", ln):
                return None
    view = family_view(case)
    body = "" if view is None else view["body"]
    return decision(said[0] if said else None, edited, created, body)


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


def _read(prov: dict, argv: list[str]) -> dict:
    r = next((r for r in prov["reads"] if r["argv"] == argv), None)
    if r is None:
        raise NotLifted(f"the recorded world pr-board holds no read {' '.join(argv)}")
    return r


def lift(case: Case, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO
    list_read = next((r for r in prov["reads"] if r["argv"][:2] == ["pr", "list"]), None)
    if list_read is None:
        raise NotLifted("the recorded world pr-board holds no `pr list` read")
    rec_list = json.loads((rec / list_read["file"]).read_text("utf-8"))
    [rec_entry] = [e for e in rec_list if e["number"] == 3147]
    [rec_label] = [e for e in rec_list if e["number"] == 3557][0]["labels"]
    view_read = _read(prov, ["pr", "view", "3147", "--repo", REPO, "--json", "commits"])
    rec_commit = json.loads((rec / view_read["file"]).read_text("utf-8"))["commits"][0]
    pc_read = _read(prov, ["api", f"repos/{REPO}/pulls/3147/commits?per_page=100"])
    rec_pc = json.loads((rec / pc_read["file"]).read_text("utf-8"))[0]
    pull_read = _read(prov, ["api", f"repos/{REPO}/pulls/3147"])
    rec_pull = json.loads((rec / pull_read["file"]).read_text("utf-8"))
    comments_read = _read(prov, ["api", f"repos/{REPO}/issues/3147/comments?per_page=100"])
    rec_comment = json.loads((rec / comments_read["file"]).read_text("utf-8"))[0]

    out = tmp / "lifted" / "pr-board"
    out.mkdir(parents=True)
    for sub in ("writes", "schemas"):
        if (rec / sub).is_dir():
            shutil.copytree(rec / sub, out / sub)

    n = case.number
    e = family_entry(case)
    element = copy.deepcopy(rec_entry)
    element["number"] = n
    element["author"] = None if e["author"] is None else {**element["author"], "login": e["author"]["login"]}
    element["labels"] = [{**copy.deepcopy(rec_label), "name": lb["name"]} for lb in e["labels"]]
    files = {"lifted.list.json": [element]}
    reads = [{"argv": list(list_read["argv"]), "file": "lifted.list.json", "auth": "token"}]
    view = family_view(case)
    if view is not None:
        commits, listed = [], []
        for i, c in enumerate(view["commits"]):
            oid = hashlib.sha1(f"{case.name}/{i}".encode()).hexdigest()
            authors = [{**copy.deepcopy(rec_commit["authors"][0]), "login": a["login"]} for a in c["authors"]]
            commits.append({**copy.deepcopy(rec_commit), "oid": oid, "messageHeadline": c["messageHeadline"], "authors": authors})
            parents = 2 if c["messageHeadline"].startswith(MERGE_HEADLINE) else 1
            listed.append({**copy.deepcopy(rec_pc), "sha": oid, "parents": [copy.deepcopy(rec_pc["parents"][0]) for _ in range(parents)]})
        files["lifted.view.json"] = {"commits": commits}
        files["lifted.pull-commits.json"] = listed
        files["lifted.pull.json"] = {**copy.deepcopy(rec_pull), "number": n, "body": view["body"]}
        reads += [
            {"argv": ["pr", "view", str(n), "--repo", REPO, "--json", "commits"], "file": "lifted.view.json", "auth": "token"},
            {"argv": ["api", f"repos/{REPO}/pulls/{n}/commits?per_page=100"], "file": "lifted.pull-commits.json", "auth": "token"},
            {"argv": ["api", f"repos/{REPO}/pulls/{n}"], "file": "lifted.pull.json", "auth": "token"},
        ]
    answer = family_comments(case)
    if answer is not None:
        files["lifted.comments.json"] = [{**copy.deepcopy(rec_comment), "id": c["id"], "body": c["body"]} for c in answer]
        reads.append({"argv": ["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"], "file": "lifted.comments.json", "auth": "token"})
    for name, data in files.items():
        (out / name).write_text(json.dumps(data, ensure_ascii=False) + "\n", "utf-8")
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": prov["writes"]}), "utf-8")
    return World("pr-board", root=out.parent)


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    return lift(case, tmp).run(list(subject or NEW))


def _field(argv: list[str], key: str) -> str | None:
    values = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return values[0] if len(values) == 1 else None


def new_decision(case: Case, run) -> str | None:
    if run.rc != 0:
        return None
    n = case.number
    lines = {
        f"report renovate-rebase-adapted {REPO}#{n}\n": ADAPTED,
        f"report renovate-rebase-requested {REPO}#{n}\n": REQUESTED,
        f"report renovate-rebase-no-checkbox {REPO}#{n}\n": NO_BOX,
        f"report renovate-rebase-ticked {REPO}#{n}\n": TICKED,
        "": None,
    }
    if run.stdout not in lines:
        return None
    edited, created = [], []
    for call in run.calls:
        if call["kind"] != "write":
            continue
        argv = call["argv"]
        if call["op"] == "update-pull" and f"repos/{REPO}/pulls/{n}" in argv:
            edited.append(_field(argv, "body") or "")
        elif call["op"] == "create-comment" and f"repos/{REPO}/issues/{n}/comments" in argv:
            created.append(_field(argv, "body") or "")
        else:
            return None
    view = family_view(case)
    return decision(lines[run.stdout], edited, created, "" if view is None else view["body"])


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
        return Result(case, old, None, f"the tick exited {run.rc} or its run is no decision: {run.argvs} {(run.stdout + run.stderr).strip()[:200]}")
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
