"""The two escalated cases of the replay family `unarmed-major` as a ruled comparison of the escalation's writes against the old member's (`SCAN-CLAUSE-PR`).

Cases: `noop-ride-arbitrates` (pull request #30) and `deps-review-rides-exhausted` (#191) — the two in which the old member escalates.
Old: each fixture directory replayed through the adapter (`replay.run_actions_case`); its stream equals `expected/actions.txt` or the
comparison fails.
New: two processes over one lifted world, the first's standard output the second's standard input:
`python -m scan_island.scan.prs.unarmed_major teststuffstash/homelab --facts <file>`, then `python -m scan_island.scan.prs.escalate teststuffstash/homelab`.
The world is `compare_scan_pr_unarmed_major.lift`'s with the writes `pr-board` declares carried through.

The decision is computed from each side's own writes, never written, in one of three forms:
`label agent/arbitrate on #<n>; arbitrate event in a new comment` (the label added is exactly `agent/arbitrate`; one comment is created on the pull
request whose body starts with the line `<!-- agent-summary -->` and holds exactly one line the island's grammar reads as an event, of kind `arbitrate`),
`label agent/arbitrate on #<n>; arbitrate event appended to comment <id>`, or `nothing` (no label and no `arbitrate` event).

Not compared, each stated by the page (`specs/scan-decision.md` §SCAN-CLAUSE-PR): the label create; the order of the comments read and the label
add; the words and the time of the event line; the lines between the marker and the event in a created comment; the line each side prints after
its writes; the repository's name. `tests/compare_scan_pr_unarmed_major.py` and `tests/compare_scan_pr_escalate.py` are imported, not edited.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from scan_island.grammar import events

from .compare import _provenance_text
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result
from .compare_scan_pr_escalate import ESCALATE, LABEL, NOTHING, appended
from .compare_scan_pr_unarmed_major import CASES as FAMILY_CASES
from .compare_scan_pr_unarmed_major import NEW, REPO, RULINGS_DIR, Case, family_view, lift
from .replay import ReplayRed, run_actions_case
from .world import WORLDS, UnrecordedCall, World, parse_provenance

DIRECTORIES = ("noop-ride-arbitrates", "deps-review-rides-exhausted")
CASES = [c for c in FAMILY_CASES if c.directory in DIRECTORIES]
FLOOR = 2
MARKER = "<!-- agent-summary -->"
RULINGS_NAME = "unarmed-major-escalate.rulings"


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def created_kind(body: str) -> str | None:
    """The kind of the one event of a created comment's body; None unless it starts with the marker line and holds exactly one event line."""
    found = events(body)
    if not body.startswith(MARKER + "\n") or len(found) != 1:
        return None
    return found[0][0]


def appended_kind(bodies: Sequence[str], after: str) -> str | None:
    return next((k for b in bodies if (k := appended(b, after)) is not None), None)


def decision(
    n: int, labels: list[str], creates: list[str | None], appends: list[tuple[int, str | None]]
) -> str | None:
    """One side's decision from the labels it added to pull request `n`, the event kind of each comment it created (None: no one event) and
    each comment id it appended to with the event kind appended (None: not an event appended)."""
    if any(k is None for k in creates) or any(k is None for _, k in appends):
        return None
    arbitrations = [k for k in creates if k == "arbitrate"]
    appended_to = [cid for cid, k in appends if k == "arbitrate"]
    if labels == [LABEL] and len(arbitrations) == 1 and not appends and len(creates) == 1:
        return f"label {LABEL} on #{n}; arbitrate event in a new comment"
    if labels == [LABEL] and len(appended_to) == 1 and len(appends) == 1 and not creates:
        return f"label {LABEL} on #{n}; arbitrate event appended to comment {appended_to[0]}"
    if not labels and not creates and not appends:
        return NOTHING
    return None


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────

SLUG = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"


def old_decision(case: Case, stream: bytes) -> str | None:
    n = case.number
    bodies = [c["body"] for c in (family_view(case) or {}).get("comments", [])]
    labels, creates, appends = [], [], []
    for ln in stream.decode().splitlines():
        if m := re.fullmatch(rf"CALL gh api -X POST repos/{SLUG}/issues/{n}/labels -f labels\[\]=(.+)", ln):
            labels.append(m[1])
        if m := re.fullmatch(rf"CALL gh api --method POST repos/{SLUG}/issues/{n}/comments -f body=(.*)", ln):
            creates.append(created_kind(m[1].replace("\\n", "\n")))
        if m := re.fullmatch(
            rf"CALL gh api --method PATCH repos/{SLUG}/issues/comments/([0-9]+) -f body=(.*)", ln
        ):
            appends.append((int(m[1]), appended_kind(bodies, m[2].replace("\\n", "\n"))))
    return decision(n, labels, creates, appends)


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def lift_writes(case: Case, tmp: Path) -> World:
    """`compare_scan_pr_unarmed_major.lift`'s world with the writes of the recorded `pr-board` carried through."""
    lift(case, tmp)
    rec = WORLDS / "pr-board"
    out = tmp / "lifted" / "pr-board"
    prov = parse_provenance((out / "provenance.yaml").read_text("utf-8"))
    rec_prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    for sub in ("writes", "schemas"):
        if (rec / sub).is_dir():
            shutil.copytree(rec / sub, out / sub)
    (out / "provenance.yaml").write_text(_provenance_text({**prov, "writes": rec_prov["writes"]}), "utf-8")
    world = World("pr-board", root=out.parent)
    if not list(
        (case.dir / "world" / "gh").glob(f"api-repos-teststuffstash-*-pulls-{case.number}-files.json")
    ):
        world.fault("lifted.files.json", "fail")  # as the lift of the entry's comparison does
    return world


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    """The entry's run and the escalation's run on its lines; the escalation's is None when the entry failed."""
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    w = lift_writes(case, tmp)
    entry = w.run([*NEW, "--facts", str(facts)])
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
    bodies = [c["body"] for c in w.get("lifted.comments.json", ())]  # type: ignore[union-attr]
    labels, creates, appends = [], [], []
    for call in run.calls:
        if call["kind"] != "write":
            continue
        argv = call["argv"]
        if call["op"] == "add-labels" and f"repos/{REPO}/issues/{n}/labels" in argv:
            labels.append(_field(argv, "labels[]") or "")
        elif call["op"] == "create-comment" and f"repos/{REPO}/issues/{n}/comments" in argv:
            creates.append(created_kind(_field(argv, "body") or ""))
        elif call["op"] == "update-comment":
            [path] = [a for a in argv if a.startswith(f"repos/{REPO}/issues/comments/")]
            appends.append((int(path.rsplit("/", 1)[1]), appended_kind(bodies, _field(argv, "body") or "")))
        elif call["op"] != "create-label":
            return None
    return decision(n, labels, creates, appends)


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
            return Result(
                case, old, None, f"the entry exited {entry.rc}: {(entry.stdout + entry.stderr).strip()[:200]}"
            )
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
