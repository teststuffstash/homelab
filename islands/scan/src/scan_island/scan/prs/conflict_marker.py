"""The conflict marker, the pass's marker stage: the `state-fp:<clause>:` write for a spawned unit (specs/scan-decision.md §SCAN-LANE-WALK, §SCAN-CLAUSE-DEBOUNCE, §SCAN-CLAUSE-PR).

    python -m scan_island.scan.prs.conflict_marker <owner/repo>

Reads the pass's `spawn` lines on standard input and acts on each line `spawn merge-conflict|<name>|pr-<n> <lane>` or
`spawn unarmed-major|<name>|pr-<n> <lane>` or `spawn ci-red|<name>|pr-<n> <lane>` or `spawn arbitrate|<name>|pr-<n> <lane>` (the unarmed-major one with or without its last token `bump-class=deps-review|automerge`), or on each line
`spawn goal-checkpoint|<name>|issue-<g> <lane> assembly=pr-<n>` (the `assembly-cr` leg's unit: its marker `state-fp:assembly-cr:<hash>`, the glossary's
fingerprint of `assembly.fingerprint`, goes on pull request `<n>`; a `goal-checkpoint` spawn without the token gets no read, no write and no line), whose `<name>` is the repository's name; every other line gets no read, no
write and no line. Before the first such line it reads the open pull request list (once); for each it takes the pull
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

from ... import gh, review_reflex
from ...strict import lacking
from ...updater import LIST_FIELDS
from . import assembly, currency

NAME = "merge-conflict"
UNARMED = "unarmed-major"
ASSEMBLY = assembly.CLAUSE
CI_RED = "ci-red"
ARBITRATE = "arbitrate"
CLAUSES = (NAME, UNARMED, CI_RED, ARBITRATE)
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
    text = {NAME: TEXT, UNARMED: UNARMED_TEXT, CI_RED: CI_RED_TEXT, ARBITRATE: ARBITRATE_TEXT, ASSEMBLY: ASSEMBLY_TEXT}[clause]
    return f"🤖 `state-fp:{clause}:{fp}` — {text}"


def numbers(repo: str, lines: list[str]) -> list[tuple[str, int]]:
    """The `(clause, pull request number)` of the `spawn` lines this stage acts on, in order."""
    want = re.compile(rf"spawn ({'|'.join(CLAUSES)})\|{re.escape(repo.split('/')[-1])}\|pr-([0-9]+) \S+(?: bump-class=(?:deps-review|automerge))?")
    leg = re.compile(rf"spawn goal-checkpoint\|{re.escape(repo.split('/')[-1])}\|issue-[0-9]+ \S+ assembly=pr-([0-9]+)")
    found = []
    for x in lines:
        if m := want.fullmatch(x):
            found.append((m[1], int(m[2])))
        elif m := leg.fullmatch(x):
            found.append((ASSEMBLY, int(m[1])))
    return found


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
    todo = numbers(repo, sys.stdin.read().splitlines())
    if not todo:
        return 0
    lists: dict[bool, list | None] = {}
    for clause, n in todo:
        leg = clause == ASSEMBLY
        if leg not in lists:  # each list read once; the assembly leg's list has its own fields
            lists[leg] = assembly.open_list(repo) if leg else open_list(repo)
        print(mark(repo, clause, n, lists[leg]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
