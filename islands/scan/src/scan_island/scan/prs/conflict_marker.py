"""The conflict marker, the pass's marker stage: the `state-fp:<clause>:` write for a spawned unit (specs/scan-decision.md §SCAN-LANE-WALK, §SCAN-CLAUSE-DEBOUNCE, §SCAN-CLAUSE-PR).

    python -m scan_island.scan.prs.conflict_marker <owner/repo>

Reads the pass's `spawn` lines on standard input and acts on each line `spawn merge-conflict|<name>|pr-<n> <lane>` or
`spawn unarmed-major|<name>|pr-<n> <lane>` or `spawn ci-red|<name>|pr-<n> <lane>` or `spawn arbitrate|<name>|pr-<n> <lane>` (the unarmed-major one with or without its last token `bump-class=deps-review|automerge`), or on each line
`spawn goal-checkpoint|<name>|issue-<g> <lane> assembly=pr-<n>` (the `assembly-cr` leg's unit: its marker `state-fp:assembly-cr:<hash>`, the glossary's
fingerprint of `assembly.fingerprint`, goes on pull request `<n>`) or `… assembly-ci-red=pr-<n>` (the `assembly-ci-red` leg's: its marker, the `ci-red`
fingerprint of `assembly.ci_red_fp`, goes on pull request `<n>`), whose `<name>` is the repository's name. A `goal-checkpoint` spawn also writes the marker of
each reason the goal entry's `report goal-checkpoint-due <owner/repo>#<g> <reasons>; …` line (fed to the stage ahead of the spawns) names for its Goal:
(b), `child-set complete pre-launch`, through `checkpoint_b`'s own dispatch decision (a write on the open assembly pull request without the (b) marker,
`report goal-checkpoint-b-marked <owner/repo>#<n> <hash>`, nowhere else), and (c), `members <k> undispositioned`, on the Goal issue over the set the goal
entry's own code reads again (`report goal-checkpoint-c-marked <owner/repo>#<g> <hash>`; an empty set writes nothing). A read that fails or a create that is
refused prints `report goal-checkpoint-b-unmarked|goal-checkpoint-c-unmarked <owner/repo>#<g>` and one warning. A due line without a `goal-checkpoint` spawn
of its Goal, and a spawn that carries no token and has no due line, write nothing. Every other line gets no read, no write and no line. Before the first such line it reads the open pull request list (once); for each it takes the pull
request's entry, makes the check runs read and the status read of its head, computes the clause's state fingerprint
(`currency.fingerprint` for `merge-conflict`; `currency.unarmed_fingerprint` for `unarmed-major`, which also reads the
files; `currency.ci_red_fingerprint` for `ci-red`, over `checks_read` of the head; `currency.arbitrate_fingerprint` for `arbitrate`) and creates one comment whose first line is the marker. Prints `report <clause>-marked <owner/repo>#<n> <hash>`, or
`report <clause>-unmarked <owner/repo>#<n>` with one warning on standard error when a read cannot be read or
the write is refused: a missing marker costs the debounce, never the ride. Always exits 0 (2 on a usage error).
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from ... import checkpoint_b, gh, review_reflex
from ...strict import lacking
from ...updater import LIST_FIELDS
from ..clauses import goal_lane
from . import assembly, currency

NAME = "merge-conflict"
UNARMED = "unarmed-major"
ASSEMBLY = assembly.CLAUSE
ASSEMBLY_CI_RED = assembly.RED_CLAUSE
CI_RED = "ci-red"
ARBITRATE = "arbitrate"
CLAUSES = (NAME, UNARMED, CI_RED, ARBITRATE)
C_CLAUSE = "goal-checkpoint-c"
TEXT = (
    "deterministic scan dispatching a `merge-conflict` unit.\n\n"
    "Machine-readable debounce marker (homelab#198), written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — head sha, every check's conclusion, `reviewDecision`, and the newest verdict's "
    "timestamp. While the hash is unchanged the `merge-conflict` clause prints a report line instead of another unit; any "
    "real movement on this pull request changes it and the clause re-arms by itself."
)
UNARMED_TEXT = (
    "deterministic scan dispatching an `unarmed-major` unit.\n\n"
    "Machine-readable ride marker, written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — the content of the changed files, the settled checks that did not pass, "
    "`reviewDecision`, and the newest verdict's timestamp. While the hash is unchanged the `unarmed-major` clause prints "
    "a report line instead of another unit, and each such comment counts as one ride."
)
ASSEMBLY_TEXT = (
    "deterministic scan dispatching a `goal-checkpoint` unit for this assembly pull request's CHANGES_REQUESTED.\n\n"
    "Machine-readable debounce marker (homelab#198), written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — head sha, every check's conclusion, `reviewDecision`, and the newest verdict's "
    "timestamp. While the hash is unchanged the `assembly-cr` leg prints a report line instead of another unit; any "
    "real movement on this pull request changes it and the leg re-arms by itself."
)
CI_RED_TEXT = (
    "deterministic scan dispatching a `ci-red` unit.\n\n"
    "Machine-readable round marker, written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — the head, every check with the time it started, `reviewDecision`, and the newest "
    "bot verdict's timestamp. Once the hash is unchanged and a round has completed since, the `ci-red` clause prints a report line "
    "instead of another unit; a rerun of a check moves it and the clause re-arms by itself."
)
ASSEMBLY_CI_RED_TEXT = (
    "deterministic scan dispatching a `goal-checkpoint` unit for this assembly pull request's red `ci`.\n\n"
    "Machine-readable debounce marker, written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — the head, every check with the time it started, `reviewDecision`, and the newest "
    "bot verdict's timestamp. While the hash is unchanged the `assembly-ci-red` leg prints a report line instead of another unit; "
    "a rerun of a check moves it and the leg re-arms by itself."
)
C_TEXT = (
    "deterministic scan dispatching a `goal-checkpoint` unit for this Goal's undispositioned members (trigger c).\n\n"
    "Machine-readable set marker, written by the scan island's pass, not by the session that follows. "
    "It hashes the numbers of the undispositioned members. While the hash equals the current set the goal entry reports the set held "
    "instead of waking the checkpoint again; a member ruled, added or removed moves it."
)
ARBITRATE_TEXT = (
    "deterministic scan dispatching an `arbitrate` unit.\n\n"
    "Machine-readable ride marker, written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — the newest commit that is no merge, every check's conclusion, `reviewDecision`, and the newest "
    "verdict's timestamp. While the hash is unchanged and no round has completed since, the `arbitrate` clause prints a report line "
    "instead of another unit; a ruling by an App answers the ride, and the escalation then takes the label off."
)
ENTRY = {"number": int, "headRefOid": str, "reviewDecision": str, "reviews": currency.REVIEWS_BY}


def _warn(repo: str, text: str) -> None:
    print(f"conflict-marker[{repo}]: {text}", file=sys.stderr)


def body(fp: str, clause: str = NAME) -> str:
    """The marker comment's text."""
    text = {NAME: TEXT, UNARMED: UNARMED_TEXT, CI_RED: CI_RED_TEXT, ARBITRATE: ARBITRATE_TEXT, ASSEMBLY: ASSEMBLY_TEXT, ASSEMBLY_CI_RED: ASSEMBLY_CI_RED_TEXT, C_CLAUSE: C_TEXT}[clause]
    return f"🤖 `state-fp:{clause}:{fp}` — {text}"


def numbers(repo: str, lines: list[str]) -> list[tuple[str, int]]:
    """The `(clause, pull request number)` of the `spawn` lines this stage acts on, in order."""
    want = re.compile(rf"spawn ({'|'.join(CLAUSES)})\|{re.escape(repo.split('/')[-1])}\|pr-([0-9]+) \S+(?: bump-class=(?:deps-review|automerge))?")
    leg = re.compile(rf"spawn goal-checkpoint\|{re.escape(repo.split('/')[-1])}\|issue-[0-9]+ \S+ (assembly|assembly-ci-red)=pr-([0-9]+)")
    found = []
    for x in lines:
        if m := want.fullmatch(x):
            found.append((m[1], int(m[2])))
        elif m := leg.fullmatch(x):
            found.append((ASSEMBLY if m[1] == "assembly" else ASSEMBLY_CI_RED, int(m[2])))
    return found


def reasons_due(repo: str, lines: list[str]) -> dict[int, list[str]]:
    """The reasons of each `report goal-checkpoint-due <repo>#<g> <reasons>; …` line, by Goal."""
    due = re.compile(rf"report goal-checkpoint-due {re.escape(repo)}#([0-9]+) ([^;]*);.*")
    return {int(m[1]): m[2].split(" + ") for x in lines if (m := due.fullmatch(x))}


def goals(repo: str, lines: list[str]) -> list[int]:
    """The Goals of the `spawn goal-checkpoint|…` lines, each once, in order."""
    spawn = re.compile(rf"spawn goal-checkpoint\|{re.escape(repo.split('/')[-1])}\|issue-([0-9]+) \S+(?: .*)?")
    found: dict[int, None] = {}
    for x in lines:
        if m := spawn.fullmatch(x):
            found[int(m[1])] = None
    return list(found)


def mark_b(repo: str, g: int) -> str | None:
    """Trigger (b)'s marker through `checkpoint_b`'s dispatch decision; the line to print, None when it writes nothing."""
    unmarked = f"report goal-checkpoint-b-unmarked {repo}#{g}"
    decision = checkpoint_b.decide(repo, str(g))  # warns itself when the open list is unreadable
    if decision is None:
        return unmarked
    if decision.pr is None or not decision.eligible:
        return None
    if not checkpoint_b.write_marker(repo, str(g), decision.pr):  # warns itself
        return unmarked
    return f"report goal-checkpoint-b-marked {repo}#{decision.pr} {checkpoint_b.marker(decision.pr).split(':')[-1].rstrip('`')}"


def mark_c(repo: str, g: int) -> str | None:
    """Trigger (c)'s marker on the Goal issue over the set the goal entry's code reads again; None when the set is empty."""
    unmarked = f"report {C_CLAUSE}-unmarked {repo}#{g}"
    try:
        members = goal_lane.undispositioned(repo, g)
    except goal_lane.Held as e:
        _warn(repo, f"{e} — Goal #{g} dispatches unmarked (c)")
        return unmarked
    if not members:
        return None
    digest = goal_lane.members_digest(members)
    written = review_reflex._rest(repo, f"issues/{g}/comments", f"body={body(digest, C_CLAUSE)}")
    if written.returncode:
        _warn(repo, f"the marker write on #{g} was refused — {written.stderr.strip() or 'gh gave no output'} — it dispatches unmarked")
        return unmarked
    return f"report {C_CLAUSE}-marked {repo}#{g} {digest}"


def open_list(repo: str) -> list | None:
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        return None
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        return None
    return None if lacking(prs, [ENTRY]) else prs


def mark(repo: str, clause: str, n: int, prs: list | None) -> str:
    unmarked = f"report {clause}-unmarked {repo}#{n}"
    if prs is None:
        _warn(repo, f"the open pull request list cannot be read — #{n} dispatches unmarked")
        return unmarked
    pr = next((p for p in prs if p["number"] == n), None)
    if pr is None:
        _warn(repo, f"#{n} is not in the open pull request list — it dispatches unmarked")
        return unmarked
    try:
        if clause == CI_RED:
            fp = currency.ci_red_fingerprint(pr, currency.checks_read(repo, pr["headRefOid"]))
        elif clause == ARBITRATE:
            fp = currency.arbitrate_fingerprint(repo, pr)
        elif clause == ASSEMBLY:
            fp = assembly.fingerprint(repo, pr)
        elif clause == ASSEMBLY_CI_RED:
            fp = assembly.ci_red_fp(repo, pr)
        else:
            fp = (currency.fingerprint if clause == NAME else currency.unarmed_fingerprint)(repo, pr)
    except LookupError as e:
        _warn(repo, f"{e} of #{n} cannot be read — it dispatches unmarked")
        return unmarked
    written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={body(fp, clause)}")
    if written.returncode:
        _warn(repo, f"the marker write on #{n} was refused — {written.stderr.strip() or 'gh gave no output'} — it dispatches unmarked")
        return unmarked
    return f"report {clause}-marked {repo}#{n} {fp}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.conflict_marker")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    lines = sys.stdin.read().splitlines()
    todo = numbers(repo, lines)
    lists: dict[bool, list | None] = {}
    for clause, n in todo:
        leg = clause in (ASSEMBLY, ASSEMBLY_CI_RED)
        if leg not in lists:  # each list read once; the assembly legs' list has its own fields
            lists[leg] = assembly.open_list(repo) if leg else open_list(repo)
        print(mark(repo, clause, n, lists[leg]))
    due = reasons_due(repo, lines)
    for g in goals(repo, lines):
        reasons = due.get(g, [])
        if "child-set complete pre-launch" in reasons and (line := mark_b(repo, g)):
            print(line)
        if any(re.fullmatch(r"members [0-9]+ undispositioned", r) for r in reasons) and (line := mark_c(repo, g)):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
