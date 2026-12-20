"""The replay family `reflex-breaker` as a ruled comparison (homelab#3934; the mechanism of tests/compare_reflex.py).

Old: the family's eight `mode: table` rows through the replay adapter, the old subject composed from the family's `parts:`
as `old_subjects_reflex.old_rearm` composes `c9-rearm`'s (imported). New: `python -m scan_island.review_reflex breaker
<repo> <pr>` over the recorded world `pr-board`, on `#101` as `test_review_reflex_writes.py` hands it out, the row's
environment lifted onto the reviews of `#101` (the lift, below). `compare.py`, `compare_reflex.py`, `old_subjects.py`,
`replay.py` and `test_comparison_reflex.py` are not edited.

A compared row is one BOTH sides decided: the new `breaker` entry exited 0. Any other new side (another exit code, a
crash, an unrecorded call, a row that cannot be lifted) is a failed comparison no ruling passes. The outcome literal of
each side is computed (old: the row's `expect` cell, `-drained` read off; new: the calls it issued and whether it printed a
`dispatch` line, by the page's legend), never written.

The lift (the bridge reads its counts from the row's environment): `IN_V_TOTAL` (default 1) bot verdicts on `#101`, of
which `IN_V_HEAD` (default 0) at the head commit, `IN_V_HEAD_APPROVED` (default 0) of those APPROVED and the rest
CHANGES_REQUESTED; every verdict not at head is CHANGES_REQUESTED on an older commit. `IN_ROUNDS_TOTAL` other than the
verdict total is that many CHANGES_REQUESTED verdicts, none at head (the bridge's count is issue-keyed; the component's is
the pull request's own: the page's `⚑ gap`). `STUB_GH_..._issues_500_labels=fail` is the fault "the `add-labels` call
fails"; `STUB_GH_GRAPHQL=drained` has no counterpart (the component issues no GraphQL write). The family's rows know no body
edit: `#101`'s body-edits read answers the creation entry alone, earlier than every verdict.
"""

from __future__ import annotations

import datetime as dt
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .compare import RulingError, call_lines
from .compare import parse_rulings as _parse_rulings
from .old_subjects_reflex import old_rearm
from .replay import FIXTURES, ReplayRed, Row, build_stream, env_entries, load_family, load_rows, run_row
from .test_review_reflex import (
    COMPONENT,
    EDIT,
    EDIT_NODES,
    REPO,
    REVIEW,
    Board,
    T,
    _iso,
    _recorded,
    edits_read,
    probe,
)
from .world import UnrecordedCall

FAMILY_DIR = FIXTURES / "reflex-breaker"
RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "reflex-breaker.rulings"
FLOOR = 8
DIFFERS = "decision differs:"
MINUTE = dt.timedelta(minutes=1)
LABELS_FAULT = re.compile(r"STUB_GH_api_repos_[a-z0-9_]+_issues_\d+_labels")
KNOWN_IN = {"IN_V_TOTAL", "IN_V_HEAD", "IN_V_HEAD_APPROVED", "IN_ROUNDS_TOTAL"}


class NotLifted(Exception):
    """The row cannot be lifted onto the recorded world."""


def rows() -> list[Row]:
    return load_rows(load_family(FAMILY_DIR))


def load_rulings(ids: set[str]) -> dict[str, tuple[str, str]]:
    return _parse_rulings(RULINGS_FILE.read_text("utf-8"), ids, RULINGS_FILE.name)


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────


def lift(row: Row) -> tuple[Board, int]:
    """`#101` carrying the row's verdicts and its fault, on the recorded `pr-board`; returns the board and `#101`'s number."""
    env = dict(e.partition("=")[::2] for e in env_entries(load_family(FAMILY_DIR), row))
    verdicts = {k: int(v) for k, v in env.items() if k in KNOWN_IN}
    total = verdicts.get("IN_V_TOTAL", 1)
    at_head = verdicts.get("IN_V_HEAD", 0)
    approved = verdicts.get("IN_V_HEAD_APPROVED", 0)
    rounds = verdicts.get("IN_ROUNDS_TOTAL", total)
    fault = False
    for k, v in env.items():
        if k in KNOWN_IN or k == "MC_NOW":
            continue
        if LABELS_FAULT.fullmatch(k) and v == "fail":
            fault = True
        elif (k, v) == ("STUB_GH_GRAPHQL", "drained"):
            continue  # no counterpart: the component issues no GraphQL write
        else:
            raise NotLifted(f"the row's condition {k}={v} has no counterpart on the component")
    if approved > at_head or at_head > total:
        raise NotLifted(f"IN_V_HEAD_APPROVED={approved} / IN_V_HEAD={at_head} / IN_V_TOTAL={total} are not nested")
    states = ["APPROVED"] * approved + ["CHANGES_REQUESTED"] * (total - approved)
    heads = [True] * at_head + [False] * (total - at_head)
    if rounds != total:
        if at_head:
            raise NotLifted("IN_ROUNDS_TOTAL differs from the verdict total on a row with verdicts at head")
        states, heads = ["CHANGES_REQUESTED"] * rounds, [False] * rounds
    b = Board()
    pr = b.add("#101")
    n = b.n(pr)
    head = _recorded(probe(n))["commits"][-1]["oid"]  # type: ignore[index]
    reviews = [
        {**REVIEW, "state": s, "submittedAt": _iso(T + (i + 1) * MINUTE), "commit": {"oid": head if h else f"{i:040x}"}}
        for i, (s, h) in enumerate(zip(states, heads, strict=True))
    ]
    b.w.set(probe(n), ("reviews",), reviews)
    b.w.set(edits_read(n), EDIT_NODES, [{**EDIT, "editedAt": _iso(T - MINUTE)}])
    if fault:
        b.w.fault("add-labels", "fail")
    return b, n


# ── the outcome literals, computed ────────────────────────────────────────────────────────────────


def old_literal(row: Row) -> str:
    return row.expect.removesuffix("-drained")


def _field(argv: list[str], key: str) -> str | None:
    """The value of the `-f key=value` field of a write argv (None when absent)."""
    for i, a in enumerate(argv[:-1]):
        if a == "-f" and argv[i + 1].startswith(key + "="):
            return argv[i + 1].partition("=")[2]
    return None


def new_literal(ops: list[str], args: list[list[str]], stdout: str) -> str:
    """By the page's legend, from the writes issued (`op`, argv) and whether a `dispatch` line was printed. The label
    written and the comment body are read from the argv: a wrong label or body is `unclassified`."""
    dispatched = any(line.startswith("dispatch") for line in stdout.splitlines())
    if dispatched:
        return "dispatch" if not ops else "unclassified"
    by = dict(zip(ops, args, strict=True)) if len(set(ops)) == len(ops) else {}
    if not by:
        return "unclassified"
    body = _field(by["create-comment"], "body") if "create-comment" in by else None
    if ops in (["add-labels"], ["add-labels", "create-comment"]):
        if _field(by["add-labels"], "labels[]") != "agent/error":
            return "unclassified"
        if body is None:
            return "error-refused"
        return "error-trip" if body.startswith("AGENT_ERROR:") else "unclassified"
    if ops in (["create-label", "add-labels"], ["create-label", "add-labels", "create-comment"]):
        if _field(by["create-label"], "name") != "agent/arbitrate" or _field(by["add-labels"], "labels[]") != "agent/arbitrate":
            return "unclassified"
        if body is None:
            return "arbitrate-refused"
        return "arbitrate-trip" if "<!-- agent-event kind=arbitrate " in body and not body.startswith("AGENT_ERROR:") else "unclassified"
    return "unclassified"


@dataclass
class Result:
    row: Row
    old: bytes
    new: bytes | None
    old_lit: str
    new_lit: str | None
    failure: str | None = None  # the new side did not decide: a failed comparison no ruling passes

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def decisions_differ(self) -> bool:
        return self.old_lit != self.new_lit

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def text(self) -> str:
        old = f"{self.old_lit} with its comment write failed" if self.row.expect.endswith("-drained") else self.old_lit
        return f"old: {old}; new: {self.new_lit}"


def compare(row: Row) -> Result:
    fam = load_family(FAMILY_DIR)
    try:
        old, expected = run_row(fam, row, old_rearm(fam, row))
    except ReplayRed as e:
        return Result(row, b"", None, old_literal(row), None, f"the old member did not replay: {e}")
    if old != expected:
        return Result(row, old, None, old_literal(row), None, "the old member's stream is not the family's expected stream")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            board, n = lift(row)
        except NotLifted as e:
            return Result(row, old, None, old_literal(row), None, f"not lifted: {e}")
        try:
            run = board.w.run([*COMPONENT, "breaker", REPO, str(n)])
        except UnrecordedCall as e:
            return Result(row, old, None, old_literal(row), None, f"unrecorded: {e}")
        writes = [c for c in run.calls if c["kind"] == "write"]
        new = build_stream(fam, call_lines(run.argvs, tmp), run.stdout.encode(), run.stderr.encode(), run.rc, tmp)
    lit = new_literal([c["op"] for c in writes], [c["argv"] for c in writes], run.stdout)
    failure = None
    if run.rc != 0:
        failure = f"the new side exited {run.rc}: {run.stderr.strip()}"
    elif lit == "unclassified":
        failure = f"the new side's calls and lines are none of the page's literals: {[c['op'] for c in writes]}"
    return Result(row, old, new, old_literal(row), lit, failure)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the row passes: both sides decided, and a differing row ruled (a literal that differs needs a reason
    starting `decision differs:`, an equal one must not)."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a row that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {RULINGS_FILE.name}:\n{result.old.decode()}\n--- new ---\n{(result.new or b'').decode()}"
    word, reason = ruling
    if result.decisions_differ and not reason.startswith(DIFFERS):
        return f"the outcomes differ ({result.text()}) and the ruling's reason does not start `{DIFFERS}`"
    if not result.decisions_differ and reason.startswith(DIFFERS):
        return f"the outcomes are equal ({result.text()}) and the ruling's reason starts `{DIFFERS}`"
    if result.text() not in reason:
        return f"the ruling's reason does not state the outcome on both sides as computed: `{result.text()}`"
    return None


def floor_verdict(results: list[Result]) -> str | None:
    n = sum(1 for r in results if r.decided)
    return None if n >= FLOOR else f"only {n} of the family's rows were decided on both sides; the floor is {FLOOR}"


__all__ = ["compare", "rows", "verdict", "floor_verdict", "load_rulings", "Result", "RulingError", "FLOOR", "DIFFERS", "new_literal"]
