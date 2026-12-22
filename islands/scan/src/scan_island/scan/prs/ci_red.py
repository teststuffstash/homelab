"""`ci-red` owns an armed worker pull request whose head is red (the first, read-only part of the clause).

    python -m scan_island.scan.prs.ci_red <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order (the worker App's author,
armed, a head that does not start with `goal/`, none of `LEFT_OUT`) whose head is red (the `unarmed-major` entry's red), one line:
`unit ci-red|<repo>|pr-<n> <base>`, or in its place a `report ci-red-blocked|…-session-in-flight|…-worker-live|…-source-blocked|…-blocked-on` hold line (the other PR entries' holds), or `report ci-red-rounds-exhausted <repo>#<n>` once the comments hold five completed rounds. A pull request out of scope gets no line and no read. A read that fails prints
`UNREADABLE: …` on standard error and the exit is 4. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ... import gh, review_reflex
from ...strict import lacking
from ...updater import LIST_FIELDS
from ..__main__ import read_facts
from . import currency, marker, noop, source
from .unarmed_major import red

NAME = "ci-red"
ROUNDS_MAX = 5
LEFT_OUT = {"major", "major/awaiting-human", "agent/error", "agent/arbitrate"}


def in_scope(pr: dict, worker: str) -> bool:
    author = pr["author"]
    return (
        author is not None
        and author["login"] == worker
        and pr["autoMergeRequest"] is not None
        and not pr["headRefName"].startswith("goal/")
        and not {label["name"] for label in pr["labels"]} & LEFT_OUT
    )


def decide(repo: str, pr: dict, facts: dict) -> str | None:
    """The one line for a pull request in scope (None: its head is not red); raises `LookupError(<what>)` when a check read is unreadable."""
    if not red(currency.checks_read(repo, pr["headRefOid"])):
        return None
    n = pr["number"]
    if "agent/blocked" in {label["name"] for label in pr["labels"]}:
        return f"report {NAME}-blocked {repo}#{n}"
    line = source.hold(repo, n, NAME, facts)
    if line:
        return line
    comments = marker.read(repo, n)
    line = marker.hold(repo, n, NAME, comments)
    if line:
        return line
    if noop.rounds(comments) >= ROUNDS_MAX:
        return f"report {NAME}-rounds-exhausted {repo}#{n}"
    return f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.ci_red")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    facts = read_facts(args.facts, source.FACTS_SHAPE)
    worker = os.environ.get("WORKER_AUTHOR", "app/homelab-agents-1234")
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        what = "read failed"
    else:
        try:
            prs = json.loads(listing.stdout)
        except ValueError:
            what = "answered no parseable JSON"
        else:
            missing = lacking(prs, [review_reflex.OPEN_LIST_ENTRY])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not in_scope(pr, worker):
            continue
        try:
            line = decide(repo, pr, facts)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line is not None:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
