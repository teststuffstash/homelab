"""`queued-dispatch` owns an `agent/queued` issue (the class and `agent-fix` are not read).

    python -m scan_island.scan.clauses.queued_dispatch <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-QUEUED) prints, per queued issue in number order, one line:
`unit <unit> <base>`, or `hold <kind> <reason> <owner/repo>#<n> <detail>`; a queued issue of class `goal` gets no line
(`scan.clauses.goal_lane` decides it). A read that fails or answers without a field the clause reads (other than
`parent_issue_url`, which may be absent) prints `UNREADABLE: …` on standard error, prints no line for that issue and
exits 4 at the end; no default is substituted. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import sys

from ... import gh
from ...item_facts import Refusal, read_and_parse
from ...strict import lacking
from ..snapshot import label_names, read_or_exit

NAME = "queued-dispatch"

ISSUE_SHAPE = {"issue_dependencies_summary": {"blocked_by": int, "total_blocked_by": int}}
BLOCKER_SHAPE = [{"number": int, "state": str, "repository_url": str, "issue_dependencies_summary": {"blocked_by": int}}]


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    return "agent/queued" in names and not names & {"agent/error", "agent/blocked"}


class Unreadable(Exception):
    pass


def parent_lacking(data: dict) -> str | None:
    """`parent_issue_url` is optional: absent or null is no parent; any other non-text value is unreadable."""
    parent = data.get("parent_issue_url")
    return None if parent is None or isinstance(parent, str) else "with `parent_issue_url` not a str"


def _class(keys: dict, issue: dict) -> str:
    if keys.get("Class"):
        return keys["Class"]
    tasks = [n.removeprefix("task/") for n in (label["name"] for label in issue["labels"]) if n.startswith("task/")]
    return tasks[0] if tasks else "fix"


def _blockers(repo: str, n: int) -> list[dict]:
    result = gh.run("api", f"repos/{repo}/issues/{n}/dependencies/blocked_by?per_page=100")
    if result.returncode:
        tail = result.stderr[-200:].replace("\n", " ").rstrip() or "no stderr"
        raise Unreadable(f"the dependency read failed: {tail}")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise Unreadable("the dependency read returned no parseable list") from None
    missing = lacking(data, BLOCKER_SHAPE)
    if missing:
        raise Unreadable(f"the dependency read answered {missing}")
    return data


def _ref(repo: str, blocker: dict) -> str:
    """`#<n>`, with the repository before it when the blocker is another repository's."""
    other = "/".join(blocker["repository_url"].rstrip("/").split("/")[-2:])
    return f"#{blocker['number']}" if other == repo else f"{other}#{blocker['number']}"


def decide(repo: str, issue: dict) -> str | None:
    """The one line for a queued issue, or None for a queued issue of class `goal` (the goal lane's entry decides it);
    raises `Unreadable` (or `Refusal` code 4)."""
    n = issue["number"]
    item = f"{repo}#{n}"
    try:
        data, keys, _stderr, _body = read_and_parse(repo, str(n))
    except Refusal as r:
        if r.code == 3:
            return f"hold fail-closed body-block-malformed {item}"
        raise Unreadable(r.line.removeprefix(f"UNREADABLE: {item} ")) from None
    if _class(keys, issue) == "goal":
        return None
    missing = lacking(data, ISSUE_SHAPE) or parent_lacking(data)
    if missing:
        raise Unreadable(f"the issue read answered {missing}")
    if data["issue_dependencies_summary"]["total_blocked_by"] > 0:
        blockers = _blockers(repo, n)
        waiting = sorted((b for b in blockers if b["state"] == "open"), key=lambda b: b["number"])
        if waiting:
            return f"hold transient queued-blocked {item} waiting=" + ",".join(_ref(repo, b) for b in waiting)
        ghosts = sorted(b["number"] for b in blockers if b["issue_dependencies_summary"]["blocked_by"] > 0)
        if ghosts:
            return f"hold transient queued-held-by-ghost {item} ghost=" + ",".join(f"#{g}" for g in ghosts)
    unit = f"{NAME}|{repo.split('/')[-1]}|issue-{n}|{_class(keys, issue)}"
    parent = data.get("parent_issue_url")
    if parent is not None:
        unit += "|" + parent.rstrip("/").rsplit("/", 1)[-1]
    return f"unit {unit} {keys.get('Base') or '-'}"


def main(argv: list[str]) -> int:
    from ..__main__ import read_facts  # the facts file is read as the ownership pass reads it

    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.queued_dispatch")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts)
    snap = read_or_exit(args.repo)
    rc = 0
    for issue in snap.issues:
        if not owns(issue, snap, facts) or "direction-change" in label_names(issue):
            continue
        try:
            line = decide(args.repo, issue)
            if line is not None:
                print(line)
        except Unreadable as e:
            print(f"UNREADABLE: {args.repo}#{issue['number']} {e}", file=sys.stderr)
            rc = 4
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
