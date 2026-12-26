"""The unit fast path (SCAN-WAKE-FASTPATH, specs/scan-decision.md).

    python -m scan_island.scan.wake.fast_path <owner> <unit>

`<unit>` is a unit ring, `<clause>|<repo>|<item>`. The fast path re-validates that one item and prints exactly one
line, exit 0 — a dispatch `spawn changes-requested|<repo>|pr-<n> <base>`, a hold `report fast-path-held <owner/repo>#<n>
item=pr-<n>`, or a fall-through `report fast-path-fallthrough <owner/repo>#<n> <doubt>` (`-` in place of
`<owner/repo>#<n>` for a unit that does not parse), after which the caller runs the full pass. Every doubt falls through,
never settles. Writes nothing; makes no full scan. The reads: the open pull request list, the two pod lists
(`scan.facts`), and — for a unit still undoubted — the pull read, the source issue read and the comments read.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys

from ... import gh, review_reflex
from ...dispatch import ceiling
from ...strict import lacking
from ...updater import LIST_FIELDS
from .. import facts as scan_facts
from ..prs import marker, source

CLAUSE = "changes-requested"
UNIT = re.compile(r"([a-z][a-z0-9-]*)\|([A-Za-z0-9._-]+)\|(pr|issue)-([1-9][0-9]*)")
BREAKERS = {"agent/blocked", "agent/error"}


def fallthrough(item: str, doubt: str) -> str:
    return f"report fast-path-fallthrough {item} {doubt}"


def read_facts(slug: str) -> dict | None:
    """`scan.facts`' object for the pull request's repo, or None when either pod read fails (its UNREADABLE line stays on standard error)."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            rc = scan_facts.main([slug])
        return json.loads(out.getvalue()) if rc == 0 else None
    except (SystemExit, ValueError):
        return None


def open_entry(slug: str, n: int) -> dict | None | bool:
    """The pull request's entry of the open list; None when it is not listed, False when the list is unreadable."""
    listing = gh.run("pr", "list", "--repo", slug, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        return False
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        return False
    if lacking(prs, [review_reflex.OPEN_LIST_ENTRY]):
        return False
    return next((p for p in prs if p["number"] == n), None)


def decide(owner: str, unit: str) -> str:
    m = UNIT.fullmatch(unit)
    if m is None:
        return fallthrough("-", "malformed")
    clause, repo, kind, number = m[1], m[2], m[3], int(m[4])
    slug = f"{owner}/{repo}"
    item = f"{slug}#{number}"
    if clause != CLAUSE:
        return fallthrough(item, "not-whitelisted")
    if kind != "pr":
        return fallthrough("-", "malformed")
    pr = open_entry(slug, number)
    if pr is False:
        return fallthrough(item, "probe-failed")
    if pr is None:
        return fallthrough(item, "not-open")
    if pr["reviewDecision"] != "CHANGES_REQUESTED":
        return fallthrough(item, "verdict-moved")
    if pr["headRefName"].startswith("goal/"):
        return fallthrough(item, "goal-head")
    author = pr["author"]
    if author is None or author["login"] != os.environ.get("WORKER_AUTHOR", "app/homelab-agents-1234"):
        return fallthrough(item, "author")
    if {label["name"] for label in pr["labels"]} & BREAKERS:
        return fallthrough(item, "breaker")
    facts = read_facts(slug)
    if facts is None:
        return fallthrough(item, "probe-failed")
    if facts["live_worker_pods"] >= ceiling():
        return fallthrough(item, "wip")
    if number in facts["pr_session_pods"]:
        return f"report fast-path-held {item} item=pr-{number}"
    try:
        line, _ = source.find(slug, number, CLAUSE, facts)
        if line:
            return fallthrough(item, "source-blocked" if "-source-blocked " in line else "source-busy")
        if marker.hold(slug, number, CLAUSE, marker.read(slug, number)):
            return fallthrough(item, "blocked-on")
    except LookupError:
        return fallthrough(item, "probe-failed")
    return f"spawn {CLAUSE}|{repo}|pr-{number} {pr['baseRefName']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.wake.fast_path")
    ap.add_argument("owner")
    ap.add_argument("unit")
    args = ap.parse_args(argv)
    print(decide(args.owner, args.unit))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
