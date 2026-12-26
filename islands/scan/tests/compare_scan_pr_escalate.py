"""The `no-op-after-directive-cr-*` cases of the scan's `arbitrate` replay family as a ruled comparison against the escalation of a no-op round (`SCAN-CLAUSE-PR`).

Old: each fixture directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`): the old member's `changes-requested`
gate, which on a no-op round that is no re-run case adds the label `agent/arbitrate` and appends an `arbitrate` event to the pull request's
`agent-summary` comment.
New: two processes over one lifted world, the first's standard output the second's standard input:
`python -m scan_island.scan.prs.changes_requested teststuffstash/homelab --facts <file>` (`WORKER_AUTHOR` scrubbed), then
`python -m scan_island.scan.prs.escalate teststuffstash/homelab`. The world is `compare_scan_pr_noop.lift`'s — the recorded world `pr-board`
with the case's one pull request lifted onto it — with one more value from the directory: a lifted comment whose body is the body of a comment
of the directory's REST comments answer carries that comment's `id` (the summary comment's, 901208); every other lifted comment carries its
position in the read, counted from 1.

The decision is computed from each side's own writes, never written: `label agent/arbitrate on #<n>; arbitrate event appended to comment <id>`,
or `nothing` (no label and no `arbitrate` event: the re-run cases). On the old side a write is a `CALL` line of the stream; on the new side a
call of the run's call log. An event is appended when the body written is the comment's body, one line break, and one line the island's
grammar reads as an `arbitrate` event. A compared case is one BOTH sides decided.

Not compared, each stated by the page (`specs/scan-decision.md` §SCAN-CLAUSE-PR): the label create (the escalation creates the label before it
adds it; the old member adds it only); the order of the comments read and the label add (the escalation reads first); the text and the time of
the event line; the old member's `noop-rerun` event and its launch in a re-run case, which are the dispatch's (`SCAN-DISPATCH-RERUN`).
`tests/replay.py`, `tests/compare.py`, `tests/compare_scan_pr_changes_requested.py`, `tests/compare_scan_pr_noop.py` and `tests/world.py` are
imported, not edited.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from scan_island.grammar import events

from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result
from .compare_scan_pr_noop import CASES, NEW, REPO, RULINGS_DIR, Case, _gh, lift
from .replay import ReplayRed, run_actions_case
from .world import UnrecordedCall, World

FLOOR = 6
LABEL = "agent/arbitrate"
ESCALATE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.escalate", REPO]
RULINGS_NAME = "arbitrate-no-op-cr-escalate.rulings"
COMMENTS = "lifted.comments.json"
NOTHING = "nothing"


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def family_comments(case: Case) -> list[dict]:
    """The directory's REST comments answer: the read the old member appends its event from."""
    return _gh(case, f"api-repos-teststuffstash-homelab-issues-{case.number}-comments.json")  # type: ignore[return-value]


def appended(before: str, after: str) -> str | None:
    """The kind of the one event `after` appends to `before`; None when `after` is not `before`, one line break and one event line."""
    if not after.startswith(before + "\n"):
        return None
    line = after.removeprefix(before + "\n")
    if "\n" in line or len(events(after)) != len(events(before)) + 1:
        return None
    return events(after)[-1][0]


def decision(n: int, labels: list[str], appends: list[tuple[int, str | None]]) -> str | None:
    """The decision of one side from the labels it added to pull request `n` and the events it appended (comment id, kind)."""
    arbitrations = [cid for cid, kind in appends if kind == "arbitrate"]
    if any(kind is None for _, kind in appends):
        return None
    if labels == [LABEL] and len(arbitrations) == 1:
        return f"label {LABEL} on #{n}; arbitrate event appended to comment {arbitrations[0]}"
    if not labels and not arbitrations:
        return NOTHING
    return None


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_decision(case: Case, stream: bytes) -> str | None:
    n = case.number
    bodies = {c["id"]: c["body"] for c in family_comments(case)}
    labels, appends = [], []
    for ln in stream.decode().splitlines():
        m = re.fullmatch(rf"CALL gh api -X POST repos/{re.escape(REPO)}/issues/{n}/labels -f labels\[\]=(.+)", ln)
        if m:
            labels.append(m[1])
        m = re.fullmatch(rf"CALL gh api --method PATCH repos/{re.escape(REPO)}/issues/comments/([0-9]+) -f body=(.*)", ln)
        if m:
            cid = int(m[1])
            appends.append((cid, appended(bodies[cid], m[2].replace("\\n", "\n")) if cid in bodies else None))
    return decision(n, labels, appends)


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def lift_ids(case: Case, tmp: Path) -> World:
    """`compare_scan_pr_noop.lift`'s world, each lifted comment with its id (module docstring)."""
    w = lift(case, tmp)
    ids = {c["body"]: c["id"] for c in family_comments(case)}
    for i, c in enumerate(w.get(COMMENTS, ())):  # type: ignore[arg-type]
        w.set(COMMENTS, (i, "id"), ids.get(c["body"], i + 1))
    return w


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    """The entry's run and the escalation's run on its lines; the escalation's is None when the entry failed."""
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    w = lift_ids(case, tmp)
    entry = w.run([*NEW, "--facts", str(facts)], scrub=("WORKER_AUTHOR",))
    if entry.rc != 0:
        return w, entry, None
    lines = tmp / "lines.txt"
    lines.write_text(entry.stdout)
    return w, entry, w.run(subject or ESCALATE, env={"LINES": str(lines)})


def _field(argv: list[str], key: str) -> str | None:
    values = [a.removeprefix(f"{key}=") for a in argv if a.startswith(f"{key}=")]
    return values[0] if len(values) == 1 else None


def new_decision(case: Case, w: World, run) -> str | None:
    n = case.number
    if run.rc != 0:
        return None
    bodies = {c["id"]: c["body"] for c in w.get(COMMENTS, ())}  # type: ignore[union-attr]
    labels, appends = [], []
    for call in run.calls:
        if call["kind"] != "write":
            continue
        argv = call["argv"]
        if call["op"] == "add-labels" and f"repos/{REPO}/issues/{n}/labels" in argv:
            labels.append(_field(argv, "labels[]") or "")
        elif call["op"] == "update-comment":
            [path] = [a for a in argv if a.startswith(f"repos/{REPO}/issues/comments/")]
            cid = int(path.rsplit("/", 1)[1])
            appends.append((cid, appended(bodies[cid], _field(argv, "body") or "") if cid in bodies else None))
        elif call["op"] != "create-label":
            return None
    return decision(n, labels, appends)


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
            w, entry, run = new_run(case, tmp, subject)
        except (NotLifted, UnrecordedCall) as e:
            return Result(case, old, None, f"not lifted or unrecorded: {e}")
        if run is None:
            return Result(case, old, None, f"the entry exited {entry.rc}: {(entry.stdout + entry.stderr).strip()[:200]}")
        new = new_decision(case, w, run)
    if new is None:
        failure = f"the escalation exited {run.rc} or its writes are no decision: {run.argvs} {(run.stdout + run.stderr).strip()[:200]}"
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
