"""`c4c5-redispatch` owns an abandoned `agent/in-progress` issue: no live worker pod, no item session pod,
no open PR that strongly links it.

    python -m scan_island.scan.clauses.c4c5_redispatch <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PHANTOM) prints, per abandoned issue in number order, one line:
`unit <unit> <base>` (a goal child that resumes a pushed branch: `unit <unit> <base> work-branch=<branch>`), or
`report c4c5-undecidable <owner/repo>#<n> <cause>` (a goal child held) or `report c4c5-block-malformed <owner/repo>#<n>`, or, for a goal child
the `merged-closeout` entry owns, no line. Before the unit an in-progress issue that no worker or session runs on gets, when it is quiet, the one line
`report c4c5-infeasible <owner/repo>#<n> comment=<id> error=<e>` (the ended ride's `AGENT_INFEASIBLE:` verdict) or `report c4c5-in-review <owner/repo>#<n> pr=<m>`
(an open pull request links it); the relabel stage (`relabel.py`) acts on them. A read that fails or
answers with a `parent_issue_url` that is neither text nor null prints `UNREADABLE: …` on standard error, no line for that issue, and the
exit is 4 at the end. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys

from ... import renovate
from ...grammar import events
from ...item_facts import Refusal, read_and_parse
from ...strict import Nullable, lacking
from ..snapshot import Unreadable as SnapshotUnreadable
from ..snapshot import label_names, read_or_exit, strongly_links
from . import merged_closeout as closeout

NAME = "c4c5-redispatch"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    n = issue["number"]
    if "agent/in-progress" not in names or names & {"agent/error", "agent/blocked"}:
        return False
    if n in facts["live_workers"] or n in facts["session_pods"]:
        return False
    return not any(strongly_links(pr, n) for pr in snapshot.prs)


PERSIST_S = 900  # C4C5_PERSIST_S
BRANCH_NAME = re.compile(r"[A-Za-z0-9._/=-]+")
RESUMABLE = re.compile(r"(?m)^[ \t]*(?:\*\*)?Resumable branch pushed:(?:\*\*)?[ \t]*`?([^\s`]+)`?")
COMMENTS_SHAPE = [{"id": int, "body": Nullable(str), "created_at": str, "user": Nullable({"type": str})}]
VERDICT = "AGENT_INFEASIBLE:"
LATCH = "AGENT_ERROR:"
REFS_SHAPE = [{"ref": str}]
COMPARE_SHAPE = {"ahead_by": int}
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


class Read(Exception):
    """One of the five reads of a goal child failed; the argument names it."""


class Comments:
    """The comments read of each issue (`issues/<n>/comments?per_page=100`), made once: the verdict and a goal child's terminal comment read the same list."""

    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.cache: dict[int, list[dict] | None] = {}

    def get(self, n: int) -> list[dict] | None:
        if n not in self.cache:
            self.cache[n] = renovate.read("api", f"repos/{self.repo}/issues/{n}/comments?per_page=100", shape=COMMENTS_SHAPE)
        return self.cache[n]


class Goal:
    """The decision for an abandoned goal child (SCAN-CLAUSE-PHANTOM); one merged read for each base."""

    def __init__(self, repo: str, comments: Comments | None = None) -> None:
        self.repo = repo
        self.merged: dict[str, list[dict]] = {}
        self.comments = comments or Comments(repo)

    def merged_of(self, base: str) -> list[dict]:
        if base not in self.merged:
            argv = ["pr", "list", "--repo", self.repo, "--state", "merged", "--base", base, "--limit", str(closeout.GOAL_MERGED_LIMIT), "--json", closeout.GOAL_MERGED_FIELDS]
            try:
                self.merged[base] = closeout._read(argv, closeout.GOAL_MERGED_SHAPE, f"merged pull request list of {base}")
            except SnapshotUnreadable:
                raise Read("merged") from None
        return self.merged[base]

    def read(self, what: str, path: str, shape: object) -> object:
        data = renovate.read("api", f"repos/{self.repo}/{path}", shape=shape)
        if data is None:
            raise Read(what)
        return data

    def newest_terminal(self, n: int) -> str | None:
        comments = self.comments.get(n)
        if comments is None:
            raise Read("comments")
        terminal = [c for c in comments if (c["body"] or "").startswith(("AGENT_STRIKE:", "AGENT_REPORT:")) and c["user"] is not None and c["user"]["type"] == "Bot"]
        if not terminal:
            return None
        last = terminal[0]
        for c in terminal[1:]:
            if closeout._stamp(c["created_at"]) >= closeout._stamp(last["created_at"]):
                last = c
        return last["body"]

    def origin_branch(self, n: int, base: str) -> str | None:
        refs = self.read("branches", f"git/matching-refs/heads/fix/issue-{n}-", REFS_SHAPE)
        best, ahead = None, 0
        for ref in refs:
            name = ref["ref"].removeprefix("refs/heads/")
            count = self.read("compare", f"compare/{base}...{name}", COMPARE_SHAPE)["ahead_by"]
            if count > ahead:
                best, ahead = name, count
        return best

    def decide(self, issue: dict, base: str) -> tuple[str, str | None]:
        """("unit", the branch to resume or None), ("hold", the cause) or ("closeout", None): the child is the `merged-closeout` entry's."""
        n = issue["number"]
        merged = self.merged_of(base)
        if hits := [p for p in merged if closeout.delivers(p, n)]:
            last = closeout.newest(hits)
            later = closeout.claimed_later(self.repo, n, closeout._stamp(last["mergedAt"]))
            if later is None:
                raise Read("events")
            return ("hold", f"claimed-after-merge pr={last['number']}") if later else ("closeout", None)
        if own := [p for p in merged if closeout.own_head(p, n)]:
            return "hold", f"merged-unlinked pr={own[0]['number']}"
        terminal = self.newest_terminal(n)
        if terminal is not None:
            if m := RESUMABLE.search(terminal):
                return ("unit", m[1]) if BRANCH_NAME.fullmatch(m[1]) else ("hold", "branch-name")
            if terminal.startswith("AGENT_REPORT:"):
                return "hold", "report-without-branch"
        updated = dt.datetime.fromisoformat(issue["updatedAt"].replace("Z", "+00:00"))
        if (dt.datetime.now(dt.UTC) - updated).total_seconds() < PERSIST_S:
            return "hold", "recent"
        if len(merged) >= closeout.GOAL_MERGED_LIMIT:
            return "hold", "merged-page-full"
        if cited := [p for p in merged if not closeout.other_issue_head(p, n) and closeout.mentions(p["body"] or "", n)]:
            return "hold", f"cited pr={cited[0]['number']}"
        branch = self.origin_branch(n, base)
        if branch is not None and not BRANCH_NAME.fullmatch(branch):
            return "hold", "branch-name"
        return "unit", branch


def newest(comments: list[dict]) -> dict:
    """The comment created last; a tie names the later of the list."""
    last = comments[0]
    for c in comments[1:]:
        if closeout._stamp(c["created_at"]) >= closeout._stamp(last["created_at"]):
            last = c
    return last


def by_app(c: dict) -> bool:
    return c["user"] is not None and c["user"]["type"] == "Bot"


def verdict_of(comments: list[dict]) -> dict | None:
    """The ended ride's verdict: the newest comment by an App that starts `AGENT_INFEASIBLE:` and was created after the newest `dispatch` event of the
    `agent-summary` comment (any such comment when there is no dispatch event)."""
    dispatched = [closeout._stamp(ts) for c in comments for kind, ts in events(c["body"] or "") if kind == "dispatch"]
    found = [c for c in comments if by_app(c) and (c["body"] or "").startswith(VERDICT) and (not dispatched or closeout._stamp(c["created_at"]) > max(dispatched))]
    return newest(found) if found else None


def latch_of(comments: list[dict]) -> str:
    """`error=` of a park: the id of the newest comment that starts `AGENT_ERROR:`, `none` when there is none."""
    found = [c for c in comments if (c["body"] or "").startswith(LATCH)]
    return str(newest(found)["id"]) if found else "none"


def quiet(issue: dict, snapshot, facts: dict) -> bool:
    """Updated at least `PERSIST_S` ago, and no open pull request that strongly links the issue has a session."""
    if not isinstance(issue.get("updatedAt"), str):
        raise Unreadable("the issue list entry has no `updatedAt`")
    age = (dt.datetime.now(dt.UTC) - closeout._stamp(issue["updatedAt"])).total_seconds()
    n = issue["number"]
    return age >= PERSIST_S and not any(strongly_links(pr, n) and pr["number"] in facts["pr_session_pods"] for pr in snapshot.prs)


def move_of(repo: str, issue: dict, snapshot, facts: dict, comments: Comments) -> tuple[str | None, bool]:
    """(the report line of a verdict or an open pull request, whether the issue is decided here): `(None, False)` goes on to the unit."""
    n = issue["number"]
    names = label_names(issue)
    read = comments.get(n)
    if read is None:
        print(f"warning: {repo}#{n}: the comments read failed — decided as if the issue had no verdict", file=sys.stderr)
    verdict = verdict_of(read) if read is not None else None
    if verdict is not None:
        if not quiet(issue, snapshot, facts):
            return None, True
        error = latch_of(read) if "agent/error" in names else "-"
        return f"report c4c5-infeasible {repo}#{n} comment={verdict['id']} error={error}", True
    if "agent/error" in names:
        return None, True
    linking = [pr for pr in snapshot.prs if strongly_links(pr, n)]
    if linking:
        return (f"report c4c5-in-review {repo}#{n} pr={linking[0]['number']}" if quiet(issue, snapshot, facts) else None), True
    return None, False


def decide(repo: str, issue: dict, goal: Goal | None = None) -> str | None:
    """The one line for an abandoned issue, None when it has none; raises `Unreadable`."""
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
    resume = None
    if base.startswith("goal/") and len(base) > len("goal/"):
        try:
            kind, value = (goal or Goal(repo)).decide(issue, base)
        except Read as r:
            kind, value = "hold", f"unreadable={r}"
        if kind == "hold":
            return f"report c4c5-undecidable {item} {value}"
        if kind == "closeout":
            return None
        resume = value
    unit = f"{NAME}|{repo.split('/')[-1]}|issue-{n}|{_class(keys, issue)}"
    parent = data.get("parent_issue_url")
    if parent is not None:
        unit += "|" + parent.rstrip("/").rsplit("/", 1)[-1]
    return f"unit {unit} {base or '-'}" + (f" work-branch={resume}" if resume else "")


def main(argv: list[str]) -> int:
    from ..__main__ import FACTS_SHAPE, read_facts  # the facts file is read as the ownership pass reads it

    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.c4c5_redispatch")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts, {**FACTS_SHAPE, "pr_session_pods": [int]})
    snap = read_or_exit(args.repo)
    rc = 0
    comments = Comments(args.repo)
    goal = Goal(args.repo, comments)
    for issue in sorted(snap.issues, key=lambda i: i["number"]):
        n = issue["number"]
        names = label_names(issue)
        if "agent/in-progress" not in names or "agent/blocked" in names or n in facts["live_workers"] or n in facts["session_pods"]:
            continue
        try:
            line, decided = move_of(args.repo, issue, snap, facts, comments)
            if not decided:
                line = decide(args.repo, issue, goal) if owns(issue, snap, facts) else None
            if line is not None:
                print(line)
        except Unreadable as e:
            print(f"UNREADABLE: {args.repo}#{issue['number']} {e}", file=sys.stderr)
            rc = 4
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
