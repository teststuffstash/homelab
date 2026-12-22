"""`ci-red` owns an armed worker pull request whose head is red.

    python -m scan_island.scan.prs.ci_red <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order (the worker App's author,
armed, a head that does not start with `goal/`, none of `LEFT_OUT`) whose head is red (the `unarmed-major` entry's red), the lines of its tests in order:
the other PR entries' holds (`report ci-red-blocked|…-session-in-flight|…-worker-live|…-source-blocked|…-blocked-on`), the no-op round
(`report ci-red-noop-round|ci-red-noop-rerun`, over the newest content commit of the PR view of `commits`), the bound of five rounds over the pull request and every
other pull request that names its source issue (`report ci-red-rounds-exhausted`; an unreadable list prints `report ci-red-sibling-list-unreadable` and goes on),
the fleet hold (`fleet.py`: `report ci-red-held … <arm> <job>/<step>`; an unreadable read prints `report ci-red-fleet-unreadable` and goes on), the currency
gate (`report ci-red-debounced <repo>#<n> <fp>`, equal to the newest `state-fp:ci-red:` marker and a round since it), else `unit ci-red|<repo>|pr-<n> <base>`.
A pull request out of scope gets no line and no read. A read that fails prints `UNREADABLE: …` on standard error and the exit is 4. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from ... import gh, renovate, review_reflex
from ...grammar import state_fps
from ...strict import Nullable, lacking
from ...updater import LIST_FIELDS
from ..__main__ import read_facts
from . import currency, fleet, marker, noop, source
from .unarmed_major import red

NAME = "ci-red"
ROUNDS_MAX = 5
SIBLINGS = [{"number": int, "headRefName": str, "body": Nullable(str), "comments": [{"body": Nullable(str)}]}]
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


def closes(body: str | None, issue: int) -> bool:
    """The body holds a closing keyword (`close`, `fix`, `resolve` and their forms) and `#<issue>`; a bare mention is none."""
    return re.search(rf"(?i)(?<![a-z])(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#{issue}(?![0-9])", body or "") is not None


def sibling(entry: dict, issue: int) -> bool:
    return re.match(rf"(?:.*/)?issue-{issue}-", entry["headRefName"]) is not None or closes(entry["body"], issue)


def sibling_rounds(repo: str, n: int, issue: int) -> int | None:
    """The completed rounds of every other pull request, in any state, that names `issue`; None when the list read is unreadable."""
    listing = gh.run("pr", "list", "--repo", repo, "--state", "all", "--limit", "100", "--json", "number,headRefName,body,comments")
    if listing.returncode:
        return None
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        return None
    if lacking(prs, SIBLINGS):
        return None
    return sum(noop.rounds([{"body": c["body"]} for c in p["comments"]]) for p in prs if p["number"] != n and sibling(p, issue))


def debounced(repo: str, pr: dict, comments: list, checks: tuple[dict, dict]) -> str | None:
    """The currency gate: the fingerprint equals the newest `state-fp:ci-red:` marker and a round completed after that marker's comment."""
    marked = [(c["created_at"], m["hash"]) for c in comments for m in state_fps([c["body"] or ""]) if m["clause"] == NAME]
    if not marked:
        return None
    at, recorded = marked[-1]
    fp = currency.ci_red_fingerprint(pr, checks)
    if fp != recorded or not [ts for ts in noop.round_times(comments) if ts > at]:
        return None
    return f"report {NAME}-debounced {repo}#{pr['number']} {fp}"


def decide(repo: str, pr: dict, facts: dict, others: list[int]) -> list[str]:
    """The lines for a pull request in scope (empty: its head is not red); the last is the unit or the hold that replaces it; raises `LookupError(<what>)` when a read is unreadable."""
    checks = currency.checks_read(repo, pr["headRefOid"])
    if not red(checks):
        return []
    n = pr["number"]
    item = f"{repo}#{n}"
    if "agent/blocked" in {label["name"] for label in pr["labels"]}:
        return [f"report {NAME}-blocked {item}"]
    line, issue = source.find(repo, n, NAME, facts)
    if line:
        return [line]
    comments = marker.read(repo, n)
    line = marker.hold(repo, n, NAME, comments)
    if line:
        return [line]
    probe = renovate.commit_probe(repo, n, "commits", renovate.COMMIT_PROBE)
    if probe is None:
        raise LookupError("the commits read")
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    named = None if issue is None else lambda: marker.read(repo, issue, f"the source issue's comments read of #{issue}")
    line = noop.hold(repo, n, NAME, comments, content, named)
    if line:
        return [line]
    out: list[str] = []
    count = noop.rounds(comments)
    if count < ROUNDS_MAX and issue is not None:
        more = sibling_rounds(repo, n, issue)
        if more is None:
            out.append(f"report {NAME}-sibling-list-unreadable {item}")
        else:
            count += more
    if count >= ROUNDS_MAX:
        return [f"report {NAME}-rounds-exhausted {item}"]
    held, unreadable = fleet.hold(repo, pr, others)
    if held:
        return out + [held]
    if unreadable:
        out.append(f"report {NAME}-fleet-unreadable {item}")
    line = debounced(repo, pr, comments, checks)
    return out + [line or f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"]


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
            missing = lacking(prs, [{**review_reflex.OPEN_LIST_ENTRY, "reviews": currency.REVIEWS_BY}])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not in_scope(pr, worker):
            continue
        try:
            lines = decide(repo, pr, facts, [p["number"] for p in prs if p["number"] != pr["number"]])
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        for line in lines:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
