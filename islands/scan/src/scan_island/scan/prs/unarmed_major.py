"""`unarmed-major` owns an un-armed pull request labelled `major`.

    python -m scan_island.scan.prs.unarmed_major <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order (the `major` label,
no auto-merge request, none of `LEFT_OUT`; any author), one line: `unit unarmed-major|<repo>|pr-<n> <base>`, or — in the
unit's place, while the pull request carries an unresolved `blocked-on:` marker — `report unarmed-major-blocked-on
<owner/repo>#<n> <marker>` (`marker.hold`, tested first), or, once five rides are recorded since the newest `arbitrate`
event, `report unarmed-major-rides-exhausted <owner/repo>#<n>`, or — in the unit's place, while `<k>` checks of the head are in
flight and younger than 30 minutes at the time of the run (`currency.settling`, on the check runs read and the status read the
entry makes for every pull request that reaches this test) — `report unarmed-major-settling <owner/repo>#<n> pending=<k>`, or — last,
in the unit's place, while the pull request's state fingerprint (`currency.unarmed_fingerprint`) is the one its newest
`state-fp:unarmed-major:` marker records — `report unarmed-major-debounced <owner/repo>#<n> <hash>`, or, in that line's place, once
the newest comment that holds that marker is a day old at the time of the run (`currency.marker_age`, `currency.NOOP_S`) —
`report unarmed-major-noop-ride <owner/repo>#<n>`: the ride changed nothing. A ride is a comment of the pull request's comments read that has a line starting with an
`unarmed-major` dispatch marker, `state-fp:unarmed-major:<hash>` (the island's one marker grammar, `grammar.state_fps`). A read that fails prints
`UNREADABLE: …` on standard error and the exit is 4 (an unreadable facts file or open list stops the entry before any
line). Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from ... import gh, review_reflex
from ...grammar import events, state_fps
from ...strict import lacking
from ...updater import LIST_FIELDS
from ..__main__ import read_facts
from . import currency, marker, source

NAME = "unarmed-major"
RIDES = 5
LEFT_OUT = {"major/awaiting-human", "agent/error", "agent/arbitrate", "merge-conflict"}


def in_scope(pr: dict) -> bool:
    names = {label["name"] for label in pr["labels"]}
    return "major" in names and pr["autoMergeRequest"] is None and not names & LEFT_OUT


def rides(comments: list) -> int:
    """The comments with an `unarmed-major` dispatch marker created later than the newest `arbitrate` event (every one, without such an event)."""
    since = max((ts for c in comments for kind, ts in events(c["body"] or "") if kind == "arbitrate"), default="")
    return sum(1 for c in comments if c["created_at"] > since and any(m["clause"] == NAME for m in state_fps([c["body"] or ""])))


def decide(repo: str, pr: dict) -> str:
    """The one line for a pull request in scope; raises `LookupError(<what>)` when the comments read, the check runs read or the status read is unreadable."""
    n = pr["number"]
    comments = marker.read(repo, n)
    held = marker.hold(repo, n, NAME, comments)
    if held:
        return held
    if rides(comments) >= RIDES:
        return f"report {NAME}-rides-exhausted {repo}#{n}"
    checks = currency.checks_read(repo, pr["headRefOid"])
    pending = currency.settling(checks, time.time())
    if pending:
        return f"report {NAME}-settling {repo}#{n} pending={pending}"
    gate = currency.hold(repo, pr, NAME, comments, lambda r, p: currency.unarmed_fingerprint(r, p, checks))
    if gate:
        age = currency.marker_age(comments, NAME, gate.rsplit(" ", 1)[1], time.time())
        if age is not None and age >= currency.NOOP_S:
            return f"report {NAME}-noop-ride {repo}#{n}"
        return gate
    return f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.unarmed_major")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    read_facts(args.facts, source.FACTS_SHAPE)
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        what = "read failed"
    else:
        try:
            prs = json.loads(listing.stdout)
        except ValueError:
            what = "answered no parseable JSON"
        else:
            missing = lacking(prs, [{**review_reflex.OPEN_LIST_ENTRY, "reviews": currency.REVIEWS}])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not in_scope(pr):
            continue
        try:
            line = decide(repo, pr)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
