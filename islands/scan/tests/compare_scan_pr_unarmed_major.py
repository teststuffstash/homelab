"""The scan's `unarmed-major` replay family as a ruled comparison against the `unarmed-major` entry (`SCAN-CLAUSE-PR`).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`).
New: `python -m scan_island.scan.prs.unarmed_major teststuffstash/homelab --facts <file>` run by `World.run` on the
recorded world `pr-board` with the case's one pull request lifted onto it by this module's own `lift`: the list entry is
a copy of #3147's — recorded un-armed, base `master` — with the case entry's number, review decision, author login and
labels (each a copy of #3557's recorded label with the case's name) and the case view's `headRefOid` and `reviews` (each
its `state` and `submittedAt`), and the comments read carries the comments of the case's PR view (`lift_comments`), each
with its time moved by the difference between the machine's clock and the case's (`IN_NOW` in its `fixture.yaml`), so that
a comment is as old at the entry's run as at the old member's (`shifted`). A time written inside a comment's body — the
`ts` of an `arbitrate` event, which the entry compares with a ride's `created_at` — moves by the same difference
(`shift_events`), so that each ride stands on the same side of the ruling on both sides. An armed case's list entry
carries the `autoMergeRequest` of #3557, the one armed pull request the world records.
For that head the lifted world serves the check runs read and the status read built from the view's `statusCheckRollup`
(an entry with a `name` is a check run `{name, status, conclusion, started_at}` — `completed` and the `conclusion` in
lower case, or `in_progress` and a null `conclusion` when the entry's `conclusion` is empty or absent — an entry with a
`context` a status `{context, state, created_at}` with the `state` in lower case; the time is the entry's `startedAt` —
for a check in flight, that time moved by the difference between the machine's clock and the case's (`IN_NOW` in its
`fixture.yaml`), so that the check is as old at the entry's run as at the old member's (`in_flight`, `moved`)),
and page 1 of the files read from the case's `world/gh/api-repos-teststuffstash-homelab-pulls-<n>-files.json`, or, where
the case holds no such file (`files-unreadable`), page 1 with a `fail` fault. `new_decision` reads the line
`report unarmed-major-debounced <owner/repo>#<n> <12 hex characters>` as `debounced` and the line
`report unarmed-major-settling <owner/repo>#<n> pending=<k>` as `settling`, and the line
`report unarmed-major-noop-ride <owner/repo>#<n>` as `ride changed nothing`. The facts file names no live worker
and no item session.
The cases are the directories whose one pull request is an un-armed `major` or an armed `deps-review` / `automerge`
bump (22); `lane-item` is a dispatch case: it holds no pull request the entry decides.
A `unit` decision names the class: `unit` for no class, `unit deps-review` or `unit automerge` — on the old side from the
`OUT LANE <repo>:pr-<n>:<class>` line (`<repo>` the case's `IN_REPO`, as for the unit), on the new side from the token
`bump-class=<class>` that ends the line.
The decision is computed from each side's own run, never written. A compared case is one BOTH sides decided.
"""

from __future__ import annotations

import calendar
import copy
import json
import re
import sys
import tempfile
import time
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
FAMILY = FIXTURES / "unarmed-major"
DIRECTORIES = (
    "blocked-on-human",
    "content-push-rearms",
    "cr-emits",
    "debounced",
    "files-unreadable",
    "heartbeat-debounced",
    "noop-ride-arbitrates",
    "rebase-debounced",
    "rejudge-rearms",
    "settling-held",
    "settling-unreadable-age",
    "automerge-active-skips",
    "automerge-green-skips",
    "automerge-pending-skips",
    "automerge-red-emits",
    "automerge-red-settling-held",
    "automerge-stale-emits",
    "deps-review-cr-emits",
    "deps-review-green-reflexs",
    "deps-review-red-emits",
    "deps-review-rides-exhausted",
    "deps-review-rides-reset-after-arbitrate",
)
FLOOR = 22
NEW = [sys.executable, "-m", "scan_island.scan.prs.unarmed_major", REPO]
RULINGS_NAME = "unarmed-major.rulings"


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


def family_view(case: Case) -> dict | None:
    f = case.dir / "world" / "gh" / f"pr-view-{case.number}.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else None


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


OLD_LINES = (
    ("⏳ unarmed-major held — PR #{n} is blocked-on: ", "blocked-on"),
    ("⏳ unarmed-major DEBOUNCED — PR #{n}:", "debounced"),
    ("⏳ unarmed-major SETTLING — PR #{n}:", "settling"),
    ("⚠ unarmed-major RIDES EXHAUSTED → agent/arbitrate: PR #{n} ", "rides exhausted"),
    ("⚠ unarmed-major RIDE CHANGED NOTHING → agent/arbitrate: PR #{n} ", "ride changed nothing"),
)


def old_decision(case: Case, stream: bytes) -> str | None:
    lines = stream.decode().splitlines()
    n = case.number
    repo = re.findall(r"^  - IN_REPO=(\S+)$", (case.dir / "fixture.yaml").read_text("utf-8"), re.M)[0]
    pre = f"OUT ORPHAN [{repo}] "
    if f"OUT UNIT unarmed-major|{repo}|pr-{n}" in lines:
        lane = re.compile(rf"OUT LANE {re.escape(repo)}:pr-{n}:(deps-review|automerge)")
        classes = [m[1] for m in map(lane.fullmatch, lines) if m]
        return f"unit {classes[0]}" if classes else "unit"
    for start, decision in OLD_LINES:
        if any(ln.startswith(pre + start.format(n=n)) for ln in lines):
            return decision
    for ln in lines:
        if ln.startswith(("OUT UNIT ", "OUT ORPHAN ")) and (re.search(rf"pr-{n}(?!\d)", ln) or re.search(rf"PR #{n}(?!\d)", ln)):
            return None
    return "no line"


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────────


STAMP = "%Y-%m-%dT%H:%M:%SZ"
FAMILY_CLOCK = "2026-09-28T12:00:00Z"  # the default of `um_now` in the family's bridge.sh


def case_clock(case: Case) -> int:
    """The old member's clock in the case, in seconds: the `IN_NOW` of its `fixture.yaml`, or the family's (`bridge.sh`) where the case names none."""
    found = re.findall(r"^  - IN_NOW=(\S+)$", (case.dir / "fixture.yaml").read_text("utf-8"), re.M)
    return calendar.timegm(time.strptime(found[0] if found else FAMILY_CLOCK, STAMP))


def in_flight(entry: dict) -> bool:
    """A rollup entry the old member's settle hold counts: no conclusion and no state, or `PENDING` or `EXPECTED`."""
    return (entry.get("conclusion") or entry.get("state") or "") in ("", "PENDING", "EXPECTED")


def moved(entry: dict, by: int) -> str | None:
    """The entry's `startedAt`, moved by `by` seconds when the entry is in flight and the time is one; as it is otherwise."""
    at = entry.get("startedAt")
    if not in_flight(entry):
        return at
    try:
        return time.strftime(STAMP, time.gmtime(calendar.timegm(time.strptime(at or "", STAMP)) + by))
    except ValueError:
        return at


def shifted(at: str, by: int) -> str:
    """The time `at` moved by `by` seconds; as it is when it is not a time."""
    try:
        return time.strftime(STAMP, time.gmtime(calendar.timegm(time.strptime(at, STAMP)) + by))
    except ValueError:
        return at


EVENT_TS = re.compile(r"(<!-- agent-event kind=[a-z-]+ ts=)([^ ]+)( -->)")


def shift_events(body: str | None, by: int) -> str | None:
    """The body with the `ts` of each `agent-event` in it moved by `by` seconds, as a comment's `created_at` is."""
    return None if body is None else EVENT_TS.sub(lambda m: m[1] + shifted(m[2], by) + m[3], body)


def check_run(entry: dict, by: int = 0, every: bool = False) -> dict:
    """A rollup entry with a `name` as the check run the REST read answers; `by` moves the time of one in flight (every time, `every`)."""
    conclusion = entry.get("conclusion") or ""
    done = conclusion != ""
    return {
        "name": entry["name"],
        "status": "completed" if done else "in_progress",
        "conclusion": conclusion.lower() if done else None,
        "started_at": shifted(entry["startedAt"], by) if every and entry.get("startedAt") else moved(entry, by),
        "completed_at": shifted(entry["completedAt"], by) if every and entry.get("completedAt") else entry.get("completedAt"),
    }


def lift(case: Case, tmp: Path) -> World:
    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO
    list_read = next((r for r in prov["reads"] if r["argv"][:2] == ["pr", "list"]), None)
    comments_read = next((r for r in prov["reads"] if r["argv"] == ["api", f"repos/{REPO}/issues/3147/comments?per_page=100"]), None)
    if list_read is None or comments_read is None:
        raise NotLifted("the recorded world pr-board holds no `pr list` read or no comments read of #3147")
    rec_list = json.loads((rec / list_read["file"]).read_text("utf-8"))
    [rec_entry] = [e for e in rec_list if e["number"] == 3147]
    [label] = next(e for e in rec_list if e["number"] == 3557)["labels"]
    rec_comment = json.loads((rec / comments_read["file"]).read_text("utf-8"))[0]

    out = tmp / "lifted" / "pr-board"
    out.mkdir(parents=True)
    e = family_entry(case)
    element = copy.deepcopy(rec_entry)
    for k in ("number", "reviewDecision"):
        element[k] = copy.deepcopy(e[k])
    element["author"] = None if e["author"] is None else {**element["author"], "login": e["author"]["login"]}
    element["labels"] = [{**copy.deepcopy(label), "name": lb["name"]} for lb in e["labels"]]
    by = int(time.time()) - case_clock(case)
    # an armed `automerge` bump's every time the stale test reads is moved by the difference of the two clocks (`every`)
    names = {lb["name"] for lb in e["labels"]}
    every = e.get("autoMergeRequest") is not None and "automerge" in names and "deps-review" not in names
    if e.get("autoMergeRequest") is not None:
        armed = next(x for x in rec_list if x["number"] == 3557)["autoMergeRequest"]
        if armed is None:
            raise NotLifted("the recorded world pr-board holds no armed pull request (#3557)")
        element["autoMergeRequest"] = copy.deepcopy(armed)
        if every and e["autoMergeRequest"].get("enabledAt"):
            element["autoMergeRequest"]["enabledAt"] = shifted(e["autoMergeRequest"]["enabledAt"], by)
    view = family_view(case)
    if view is not None:
        element["headRefOid"] = view["headRefOid"]
        element["reviews"] = [
            {"state": r["state"], "submittedAt": shifted(r["submittedAt"], by) if every else r["submittedAt"]} for r in view.get("reviews", [])
        ]
    listed = [] if view is None else view.get("comments", [])
    (out / "lifted.list.json").write_text(json.dumps([element], ensure_ascii=False) + "\n", "utf-8")
    comments = [
        {**c, "created_at": shifted(c["created_at"], by), "body": shift_events(c["body"], by)} for c in lift_comments(rec_comment, listed)
    ]
    (out / "lifted.comments.json").write_text(json.dumps(comments, ensure_ascii=False) + "\n", "utf-8")
    oid = element["headRefOid"]
    rollup = [] if view is None else view.get("statusCheckRollup", [])
    runs = [check_run(x, by, every) for x in rollup if "name" in x]
    statuses = []
    for x in rollup:
        if "context" in x:
            at = shifted(x["startedAt"], by) if every and x.get("startedAt") else moved(x, by)
            statuses.append({"context": x["context"], "state": x["state"].lower(), "created_at": at, "updated_at": at})
    commits = {"commits": [{"committedDate": shifted(c["committedDate"], by) if every else c["committedDate"]} for c in ([] if view is None else view.get("commits", []))]}
    (out / "lifted.commits.json").write_text(json.dumps(commits) + "\n", "utf-8")
    [slug] = {m for m in re.findall(r"^  - IN_SLUG=teststuffstash/(\S+)$", (case.dir / "fixture.yaml").read_text("utf-8"), re.M)} or {"homelab"}
    files = case.dir / "world" / "gh" / f"api-repos-teststuffstash-{slug}-pulls-{case.number}-files.json"
    (out / "lifted.runs.json").write_text(json.dumps({"check_runs": runs}) + "\n", "utf-8")
    (out / "lifted.status.json").write_text(json.dumps({"statuses": statuses}) + "\n", "utf-8")
    (out / "lifted.files.json").write_text(files.read_text("utf-8") if files.is_file() else "[]\n", "utf-8")
    reads = [
        {"argv": list(list_read["argv"]), "file": "lifted.list.json", "auth": "token"},
        {"argv": ["api", f"repos/{REPO}/issues/{case.number}/comments?per_page=100"], "file": "lifted.comments.json", "auth": "token"},
        {"argv": ["api", f"repos/{REPO}/commits/{oid}/check-runs?per_page=100"], "file": "lifted.runs.json", "auth": "token"},
        {"argv": ["api", f"repos/{REPO}/commits/{oid}/status"], "file": "lifted.status.json", "auth": "token"},
        {"argv": ["pr", "view", str(case.number), "--repo", REPO, "--json", "commits"], "file": "lifted.commits.json", "auth": "token"},
        {"argv": ["api", f"repos/{REPO}/pulls/{case.number}/files?per_page=100&page=1"], "file": "lifted.files.json", "auth": "token"},
    ]
    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": REPO, "reads": reads, "writes": []}), "utf-8")
    world = World("pr-board", root=out.parent)
    if not files.is_file():
        world.fault("lifted.files.json", "fail")
    return world


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    return lift(case, tmp).run([*(subject or NEW), "--facts", str(facts)])


def new_decision(case: Case, run) -> str | None:
    if run.rc != 0:
        return None
    n = case.number
    out = run.stdout
    if out == "":
        return "no line"
    if re.fullmatch(rf"report unarmed-major-debounced {re.escape(REPO)}#{n} [0-9a-f]{{12}}\n", out):
        return "debounced"
    if m := re.fullmatch(rf"unit unarmed-major\|homelab\|pr-{n} \S+(?: bump-class=(deps-review|automerge))?\n", out):
        return f"unit {m[1]}" if m[1] else "unit"
    if re.fullmatch(rf"report unarmed-major-settling {re.escape(REPO)}#{n} pending=[1-9][0-9]*\n", out):
        return "settling"
    if out == f"report unarmed-major-rides-exhausted {REPO}#{n}\n":
        return "rides exhausted"
    if out == f"report unarmed-major-noop-ride {REPO}#{n}\n":
        return "ride changed nothing"
    if re.fullmatch(rf"report unarmed-major-blocked-on {re.escape(REPO)}#{n} (human|issue=\d+|pr=\d+)\n", out):
        return "blocked-on"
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
