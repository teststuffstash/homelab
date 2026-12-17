"""The conflict marker: the `state-fp:merge-conflict:` write at dispatch (specs/scan-decision.md §SCAN-LANE-WALK, §SCAN-CLAUSE-DEBOUNCE).

    python -m scan_island.scan.prs.conflict_marker <owner/repo>

Reads the pass's `spawn` lines on standard input and acts on each line `spawn merge-conflict|<name>|pr-<n> <lane>`
whose `<name>` is the repository's name; every other line gets no read, no write and no line. Before the first such
line it reads the open pull request list (once); for each it takes the pull request's entry, makes the check runs read
and the status read of its head, computes the state fingerprint as the currency gate does (`currency.fingerprint`) and
creates one comment whose first line is the marker. Prints `report merge-conflict-marked <owner/repo>#<n> <hash>`, or
`report merge-conflict-unmarked <owner/repo>#<n>` with one warning on standard error when a read cannot be read or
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
from . import currency

NAME = "merge-conflict"
TEXT = (
    "deterministic scan dispatching a `merge-conflict` unit.\n\n"
    "Machine-readable debounce marker (homelab#198), written by the scan island's pass, not by the session that follows. "
    "It hashes the state that ride reads — head sha, every check's conclusion, `reviewDecision`, and the newest verdict's "
    "timestamp. While the hash is unchanged the `merge-conflict` clause prints a report line instead of another unit; any "
    "real movement on this pull request changes it and the clause re-arms by itself."
)
ENTRY = {"number": int, "headRefOid": str, "reviewDecision": str, "reviews": currency.REVIEWS}


def _warn(repo: str, text: str) -> None:
    print(f"conflict-marker[{repo}]: {text}", file=sys.stderr)


def body(fp: str) -> str:
    """The marker comment's text."""
    return f"🤖 `state-fp:{NAME}:{fp}` — {TEXT}"


def numbers(repo: str, lines: list[str]) -> list[int]:
    """The pull request numbers of the `spawn` lines this stage acts on, in order."""
    want = re.compile(rf"spawn {NAME}\|{re.escape(repo.split('/')[-1])}\|pr-([0-9]+) \S+")
    return [int(m[1]) for m in (want.fullmatch(x) for x in lines) if m]


def open_list(repo: str) -> list | None:
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        return None
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        return None
    return None if lacking(prs, [ENTRY]) else prs


def mark(repo: str, n: int, prs: list | None) -> str:
    unmarked = f"report {NAME}-unmarked {repo}#{n}"
    if prs is None:
        _warn(repo, f"the open pull request list cannot be read — #{n} dispatches unmarked")
        return unmarked
    pr = next((p for p in prs if p["number"] == n), None)
    if pr is None:
        _warn(repo, f"#{n} is not in the open pull request list — it dispatches unmarked")
        return unmarked
    try:
        fp = currency.fingerprint(repo, pr)
    except LookupError as e:
        _warn(repo, f"{e} of #{n} cannot be read — it dispatches unmarked")
        return unmarked
    written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={body(fp)}")
    if written.returncode:
        _warn(repo, f"the marker write on #{n} was refused — {written.stderr.strip() or 'gh gave no output'} — it dispatches unmarked")
        return unmarked
    return f"report {NAME}-marked {repo}#{n} {fp}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.conflict_marker")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    todo = numbers(repo, sys.stdin.read().splitlines())
    if not todo:
        return 0
    prs = open_list(repo)
    for n in todo:
        print(mark(repo, n, prs))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
