"""`c4c5-redispatch` owns an abandoned `agent/in-progress` issue: no live worker pod, no item session pod,
no open PR that strongly links it.

    python -m scan_island.scan.clauses.c4c5_redispatch <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PHANTOM) prints, per abandoned issue in number order, one line:
`unit <unit> <base>`, or `report c4c5-undecidable|c4c5-block-malformed <owner/repo>#<n>`. A read that fails or
answers with a `parent_issue_url` that is neither text nor null prints `UNREADABLE: …` on standard error, no line for that issue, and the
exit is 4 at the end. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import sys

from ...item_facts import Refusal, read_and_parse
from ...strict import lacking
from ..snapshot import label_names, read_or_exit, strongly_links

NAME = "c4c5-redispatch"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    n = issue["number"]
    if "agent/in-progress" not in names or names & {"agent/error", "agent/blocked"}:
        return False
    if n in facts["live_workers"] or n in facts["session_pods"]:
        return False
    return not any(strongly_links(pr, n) for pr in snapshot.prs)


ISSUE_SHAPE: dict = {}  # `parent_issue_url` is optional: absent or null is no parent


def parent_lacking(data: dict) -> str | None:
    parent = data.get("parent_issue_url")
    return None if parent is None or isinstance(parent, str) else "with `parent_issue_url` not a str"


class Unreadable(Exception):
    pass


def _class(keys: dict, issue: dict) -> str:
    if keys.get("Class"):
        return keys["Class"]
    tasks = [n.removeprefix("task/") for n in (label["name"] for label in issue["labels"]) if n.startswith("task/")]
    return tasks[0] if tasks else "fix"


def decide(repo: str, issue: dict) -> str:
    """The one line for an abandoned issue; raises `Unreadable`."""
    n = issue["number"]
    item = f"{repo}#{n}"
    try:
        data, keys, _stderr, _body = read_and_parse(repo, str(n))
    except Refusal as r:
        if r.code == 3:
            return f"report c4c5-block-malformed {item}"
        raise Unreadable(r.line.removeprefix(f"UNREADABLE: {item} ")) from None
    missing = lacking(data, ISSUE_SHAPE) or parent_lacking(data)
    if missing:
        raise Unreadable(f"the issue read answered {missing}")
    base = (keys.get("Base") or "").split()[0] if (keys.get("Base") or "").strip() else ""  # the value ends at its first blank
    if base.startswith("goal/") and len(base) > len("goal/"):
        return f"report c4c5-undecidable {item}"
    unit = f"{NAME}|{repo.split('/')[-1]}|issue-{n}|{_class(keys, issue)}"
    parent = data.get("parent_issue_url")
    if parent is not None:
        unit += "|" + parent.rstrip("/").rsplit("/", 1)[-1]
    return f"unit {unit} {base or '-'}"


def main(argv: list[str]) -> int:
    from ..__main__ import read_facts  # the facts file is read as the ownership pass reads it

    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.c4c5_redispatch")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts)
    snap = read_or_exit(args.repo)
    rc = 0
    for issue in sorted(snap.issues, key=lambda i: i["number"]):
        if not owns(issue, snap, facts):
            continue
        try:
            print(decide(args.repo, issue))
        except Unreadable as e:
            print(f"UNREADABLE: {args.repo}#{issue['number']} {e}", file=sys.stderr)
            rc = 4
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
