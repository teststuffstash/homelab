"""The `no-op-after-directive-cr-*` cases of the scan's `arbitrate` replay family as a ruled comparison against the no-op-round check of the `changes-requested` entry (`SCAN-CLAUSE-PR`).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`): the old member's `changes-requested`
gate, which on a no-op round either launches the re-run (`→ noop-rerun … --round <k>`) or labels the pull request `agent/arbitrate`.
New: `python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>` run by `World.run` (`WORKER_AUTHOR` scrubbed)
on the recorded world `pr-board` with the case's one pull request lifted onto it by this module's own `lift`: the list entry carries the
case's number, review decision, head, author and labels; the commit and review probe and the pull-commits read the commits and reviews of
the case's PR view; the last-edited read the directory's `api-graphql.json` answer; the pull read the body of the case's list entry; the
issue read of each issue of the case's open issue list (`world/gh/openall.json`) an open issue with its labels; the comments read the
view's comments (`lift_comments`); and the comments read of the source issue the pull request's body names (the six `no-op-after-directive-cr-*`
pull requests name `Fixes #1200`) the comments of the directory's `world/gh/issue-view-1200.json`, lifted by `lift_comments` too. The facts file names no live worker and no item session.

A lifted comment carries the author type the directory's REST comments answer gives its node id (`Bot` or `User`; a comment that answer
does not hold, or that has no author, has a null author) and the `authorAssociation` of the view (`NONE` where the view gives none): the
two inputs of the trust rule, each from the read the old member takes it from.

The decision is computed from each side's own run, never written: `re-run <k>` (the first no-op round since a directive, `<k>` the round
to run again) or `no re-run` (any other no-op round). The entry reports and writes nothing; the old member's launch and its label are
what it does with the same decision, and are not compared. A compared case is one BOTH sides decided.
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

from .compare import MERGE_SHAPES, _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

REPO = "teststuffstash/homelab"
RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
FAMILY = FIXTURES / "arbitrate"
PREFIX = "no-op-after-directive-cr-"
DIRECTORIES = tuple(PREFIX + name for name in ("first", "second", "outsider", "outsider-late", "rerun-spent", "stale-directive"))
NUMBER = 1208
FLOOR = 6
NEW = [sys.executable, "-m", "scan_island.scan.prs.changes_requested", REPO]
RULINGS_NAME = "arbitrate-no-op-cr.rulings"


@dataclass(frozen=True)
class Case:
    directory: str
    number: int = NUMBER

    @property
    def name(self) -> str:
        return f"{self.directory}/{self.number}"

    @property
    def dir(self) -> Path:
        return FAMILY / self.directory


CASES = [Case(d) for d in DIRECTORIES]


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def _gh(case: Case, name: str) -> object:
    return json.loads((case.dir / "world" / "gh" / name).read_text("utf-8"))


def family_entry(case: Case) -> dict:
    [e] = [x for x in _gh(case, "pr-list.json") if x["number"] == case.number]  # type: ignore[union-attr]
    return e


def family_view(case: Case) -> dict:
    return _gh(case, f"pr-view-{case.number}.json")  # type: ignore[return-value]


def family_types(case: Case) -> dict[str, str]:
    """The author type of each comment of the directory's REST comments answer, by node id."""
    listed = _gh(case, f"api-repos-teststuffstash-homelab-issues-{case.number}-comments.json")
    return {c["node_id"]: c["user"]["type"] for c in listed if c.get("node_id")}  # type: ignore[union-attr]


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    lines = stream.decode().splitlines()
    n = case.number
    reruns = [m[1] for ln in lines if (m := re.fullmatch(rf"OUT → noop-rerun homelab PR #{n}: launcher-direct re-run .* --round ([0-9]+) .*", ln))]
    labelled = [ln for ln in lines if ln.startswith(f"OUT ORPHANS [homelab] ⚠ changes-requested NO-OP round → agent/arbitrate: PR #{n} ")]
    if len(reruns) == 1 and not labelled:
        return f"re-run {reruns[0]}"
    if len(labelled) == 1 and not reruns:
        return "no re-run"
    return None


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


def lift_comments(rec_comment: dict, listed: list[dict], types: dict[str, str]) -> list[dict]:
    """The comments of a case's PR view as the comments read answers them, oldest first: each a copy of the recorded comment
    with the case's body, time, author type and association."""
    out = []
    for c in sorted(listed, key=lambda c: c["createdAt"]):
        kind = types.get(c.get("id") or "")
        login = (c.get("author") or {}).get("login")
        user = None if kind is None or login is None else {**copy.deepcopy(rec_comment["user"]), "login": login, "type": kind}
        lifted = {**copy.deepcopy(rec_comment), "body": c["body"], "created_at": c["createdAt"], "updated_at": c["createdAt"], "user": user}
        lifted["author_association"] = c.get("authorAssociation") or "NONE"
        out.append(lifted)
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
    _, rec_pull = recorded(["api", f"repos/{REPO}/pulls/3557"])
    _, rec_comments = recorded(["api", f"repos/{REPO}/issues/3147/comments?per_page=100"])
    _, rec_issue = recorded(["api", f"repos/{REPO}/issues/3491"])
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
    serve(["api", f"repos/{REPO}/pulls/{n}"], "lifted.pull.json", {**copy.deepcopy(rec_pull), "number": n, "body": e.get("body")})  # type: ignore[dict-item]
    for listed in _gh(case, "openall.json"):  # type: ignore[union-attr]
        labels = [{**copy.deepcopy(rec_issue["labels"][0]), "name": lb["name"]} for lb in listed["labels"]]  # type: ignore[index]
        issue = {**copy.deepcopy(rec_issue), "number": listed["number"], "state": "open", "labels": labels}  # type: ignore[dict-item]
        serve(["api", f"repos/{REPO}/issues/{listed['number']}"], f"lifted.issue.{listed['number']}.json", issue)

    view = family_view(case)
    comments = lift_comments(rec_comments[0], view["comments"], family_types(case))  # type: ignore[index]
    serve(["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"], "lifted.comments.json", comments)
    source_view = _gh(case, "issue-view-1200.json")
    if source_view["comments"]:  # type: ignore[index]
        raise NotLifted(f"{case.name}: the source issue's view holds a comment — not lifted")
    serve(["api", f"repos/{REPO}/issues/1200/comments?per_page=100"], "lifted.source-comments.json", [])
    view_commits, listed_commits = [], []
    for i, c in enumerate(view["commits"]):
        oid = _oid(case, i)
        view_commits.append({**copy.deepcopy(rec_commit), "messageHeadline": c["messageHeadline"], "committedDate": c["committedDate"], "oid": oid})
        parents = [copy.deepcopy(rec_element["parents"][0]) for _ in range(2 if c["messageHeadline"].startswith(MERGE_SHAPES) else 1)]
        listed_commits.append({**copy.deepcopy(rec_element), "sha": oid, "parents": parents})
    reviews = [{**copy.deepcopy(rec_review), "state": r["state"], "submittedAt": r["submittedAt"]} for r in view["reviews"]]
    serve(["pr", "view", str(n), "--repo", REPO, "--json", "commits,reviews"], "lifted.view.json", {"commits": view_commits, "reviews": reviews})
    serve(["api", f"repos/{REPO}/pulls/{n}/commits?per_page=100"], "lifted.parents.json", listed_commits)

    edited = _gh(case, "api-graphql.json")["data"]["repository"][f"p{n}"]  # type: ignore[index]
    body = copy.deepcopy(rec_edited)
    pr = body["data"]["repository"]["pullRequest"]  # type: ignore[index]
    pr["number"], pr["lastEditedAt"] = n, edited["lastEditedAt"]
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
    item = f"{re.escape(REPO)}#{case.number}"
    m = re.fullmatch(rf"report changes-requested-noop-rerun {item} round=([0-9]+)\n", run.stdout)
    if m:
        return f"re-run {m[1]}"
    if re.fullmatch(rf"report changes-requested-noop-round {item}\n", run.stdout):
        return "no re-run"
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
        failure = f"the new side exited {run.rc} or printed no no-op line: {(run.stdout + run.stderr).strip()[:200]}"
        return Result(case, old, None, failure)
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
