"""The merged-closeout entry (specs/scan-decision.md §SCAN-CLAUSE-GOAL): the issues whose work merged.

    python -m scan_island.scan.clauses.merged_closeout <owner/repo> [--default-branch <name>] --facts <file>

Leg 3 (IL-G06): an open `agent/review` issue, neither `agent/error` nor `agent/blocked`, not based on a `goal/**` branch, with a pull request merged
into `master` in the last 21 days that links it strongly (`Implements #<n>`, a closing keyword, or the line-anchored `Issue: #<n>`) and no open pull
request referencing it, prints `unit merged-closeout|<repo>|issue-<n> <Base>`; a bare mention prints `report merged-closeout-mention-held
<owner/repo>#<n> pr=<m>`. Leg 1: a closed issue still carrying `agent/in-progress` or `agent/review`, neither `agent/error` nor `agent/done`,
updated in the last 21 days, prints the unit. `<Base>` is the issue's `Base:`, `master` when it declares none. A list read that fails or answers
a shape the entry does not read prints nothing on standard output, one `UNREADABLE: <owner/repo> …` line on standard error, and exits 4.
Writes nothing to GitHub. After its other lines it prints, for a closed issue of leg 1 that does not carry `agent/blocked`, that no live worker or item session
runs on and that a pull request of `master`'s merged list strongly links, `report merged-closeout-done <owner/repo>#<n> pr=<m>` (`<m>` the one merged
last), the line the relabel stage acts on (SCAN-CLAUSE-PHANTOM). Last come, only when `--default-branch` is `master`, for an open candidate of leg 3 based on `master` that got no line, that no open pull request mentions, that no
live worker or item session runs on and that was updated 21 days ago or more, `report merged-closeout-review-stale <owner/repo>#<n> pr=<m>` (`<m>` the
pull request of the merged list that mentions it, merged last; `-` when none does), which the relabel stage parks on. The goal-child leg (SCAN-CLAUSE-GOAL, world `closeout`): an open issue labelled `agent/review`,
`agent/in-progress` or `agent/blocked` whose `Base:` is `goal/<x>` and that no live worker (the facts file) runs on gets the unit when a pull request
merged into that base delivers it, or the one `report merged-closeout-…` line that says why not; see `goal_leg`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys

from ... import gh, renovate
from ...grammar import newest_blocked_on
from ...item_facts import Refusal, parse_body
from ...strict import Nullable, lacking
from ..prs import marker
from ..snapshot import Unreadable, label_names, strongly_links

NAME = "merged-closeout"
WINDOW_DAYS = 21
BASE = "master"
CLOSED_LIMIT = 30
OPEN_LIMIT = 200
MERGED_LIMIT = 200
OPEN_PR_LIMIT = 100
ISSUE_FIELDS = "number,title,labels,updatedAt,body"
ISSUE_SHAPE = {"number": int, "labels": [{"name": str}], "updatedAt": str, "body": Nullable(str)}
MERGED_FIELDS = "number,body,baseRefName,mergedAt"
MERGED_SHAPE = {"number": int, "body": Nullable(str), "baseRefName": str, "mergedAt": str}
OPEN_PR_SHAPE = {"number": int, "body": Nullable(str)}
GOAL_MERGED_LIMIT = 100
GOAL_MERGED_FIELDS = "number,body,baseRefName,headRefName,mergedAt"
GOAL_MERGED_SHAPE = {**MERGED_SHAPE, "headRefName": str}
EVENTS_SHAPE = [{"event": str, "created_at": str}]
LINE_START_LINK = (
    r"(?im)^[ \t]*(?:(?:[-*+]|[0-9]+[.)])[ \t]+)?(?:(?:implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#{n}(?![0-9])|issue:[ \t]*#{n}(?![0-9]))"
)


def _read(argv: list[str], shape: object, what: str) -> list[dict]:
    result = gh.run(*argv)
    if result.returncode:
        raise Unreadable(f"the {what} read failed: {result.stderr[-200:].replace(chr(10), ' ').strip() or 'no stderr'}")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise Unreadable(f"the {what} read returned no parseable list") from None
    missing = lacking(data, [shape])
    if missing:
        raise Unreadable(f"the {what} read answered {missing}")
    return data


def _stamp(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def mentions(body: str, n: int) -> bool:
    return bool(re.search(rf"#{n}\b", body))


def base_of(slug: str, issue: dict) -> str | None:
    """The issue's `Base:` (`master` when it declares none); a block the parser holds reads as no `Base:`."""
    try:
        keys, _stderr = parse_body(f"{slug}#{issue['number']}", issue["body"] or "")
    except Refusal as r:
        if r.code == 3:
            return BASE
        raise Unreadable(r.line.removeprefix("UNREADABLE: ")) from None
    return (keys.get("Base") or "").split()[0] if (keys.get("Base") or "").strip() else BASE


def goal_base(slug: str, issue: dict) -> str | None:
    """The `goal/<x>` an issue is based on (`<x>` non-empty; the value ends at its first blank), None for any other `Base:`."""
    base = base_of(slug, issue)
    return base if base.startswith("goal/") and len(base) > len("goal/") else None


def own_head(pr: dict, n: int) -> bool:
    return pr["headRefName"].startswith(f"fix/issue-{n}-")


def delivers(pr: dict, n: int) -> bool:
    """The pull request delivers child `n`: its own `fix/issue-<n>-*` head and a strong link, or from any head a strong link that starts a line."""
    if own_head(pr, n):
        return strongly_links(pr, n)
    return re.search(LINE_START_LINK.replace("{n}", str(n)), pr["body"] or "") is not None


def other_issue_head(pr: dict, n: int) -> bool:
    return re.match(r"fix/issue-[0-9]+-", pr["headRefName"]) is not None and not own_head(pr, n)


def newest(prs: list[dict]) -> dict:
    """The pull request merged last; a tie names the first of the list."""
    best = prs[0]
    for p in prs[1:]:
        if _stamp(p["mergedAt"]) > _stamp(best["mergedAt"]):
            best = p
    return best


def claimed_later(slug: str, n: int, merged_at: dt.datetime) -> bool | None:
    """The child's newest `agent/in-progress` label event (every page of its events) is later than the merge; None when the events cannot be read."""
    pages = renovate.read("api", "--paginate", "--slurp", f"repos/{slug}/issues/{n}/events?per_page=100", shape=[EVENTS_SHAPE])
    if pages is None:
        return None
    events = [e for page in pages for e in page]  # every page: GitHub answers oldest first, so the newest claim is on the last
    stamps = []
    for e in events:
        if e["event"] != "labeled":
            continue
        label = e.get("label")
        if not isinstance(label, dict) or not isinstance(label.get("name"), str):
            return None
        if label["name"] == "agent/in-progress":
            stamps.append(_stamp(e["created_at"]))
    return bool(stamps) and max(stamps) > merged_at


def blocked_line(slug: str, repo: str, n: int, pr: dict, base: str) -> str:
    """An `agent/blocked` child that a merged pull request delivers: the unit when the newest marker of that pull request is resolved."""
    m = pr["number"]
    try:
        comments = marker.read(slug, m)
    except LookupError:
        return f"report merged-closeout-blocked {slug}#{n} pr={m} unreadable"
    found = newest_blocked_on([c["body"] or "" for c in comments])
    if found is None or found[1] is None:
        return f"report merged-closeout-blocked {slug}#{n} pr={m} no-marker"
    held = marker.hold(slug, n, NAME, comments)
    return held if held else f"unit {NAME}|{repo}|issue-{n} {base}"


def goal_leg(slug: str, facts: dict, children: list[tuple[dict, str]], open_prs: list[dict]) -> list[str]:
    """The goal-child leg: one line at most for each child, in number order. `children` are the open issues (and their goal bases) of the three lists."""
    repo = slug.split("/")[-1]
    merged_by_base: dict[str, list[dict]] = {}
    lines: list[str] = []
    for issue, base in sorted(children, key=lambda c: c[0]["number"]):
        n, names = issue["number"], label_names(issue)
        if "agent/error" in names or n in facts["live_workers"]:
            continue
        kind = "blocked" if "agent/blocked" in names else "in-progress" if "agent/in-progress" in names else "review"
        if base not in merged_by_base:
            argv = ["pr", "list", "--repo", slug, "--state", "merged", "--base", base, "--limit", str(GOAL_MERGED_LIMIT), "--json", GOAL_MERGED_FIELDS]
            merged_by_base[base] = _read(argv, GOAL_MERGED_SHAPE, f"merged pull request list of {base}")
        merged = merged_by_base[base]
        hits = [p for p in merged if delivers(p, n)]
        if hits:
            if any(strongly_links(p, n) for p in open_prs):
                continue
            last = newest(hits)
            later = claimed_later(slug, n, _stamp(last["mergedAt"]))
            if later is None or later:
                if kind != "in-progress":
                    lines.append(f"report merged-closeout-claimed-later {slug}#{n} pr={last['number']}" + (" unreadable" if later is None else ""))
            elif kind == "blocked":
                lines.append(blocked_line(slug, repo, n, last, base))
            else:
                lines.append(f"unit {NAME}|{repo}|issue-{n} {base}")
        elif kind == "review":
            if own := [p for p in merged if own_head(p, n)]:
                lines.append(f"report merged-closeout-unlinked {slug}#{n} pr={own[0]['number']}")
            elif cited := [p for p in merged if not other_issue_head(p, n) and mentions(p["body"] or "", n)]:
                lines.append(f"report merged-closeout-mention-held {slug}#{n} pr={cited[0]['number']}")
            elif len(merged) >= GOAL_MERGED_LIMIT:
                lines.append(f"report merged-closeout-page-full {slug}#{n} base={base}")
    return lines


def run(slug: str, facts: dict, default_branch: str | None) -> list[str]:
    repo = slug.split("/")[-1]
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(days=WINDOW_DAYS)
    closed: dict[int, dict] = {}
    for label in ("agent/in-progress", "agent/review"):
        argv = ["issue", "list", "--repo", slug, "--state", "closed", "--label", label, "--limit", str(CLOSED_LIMIT), "--json", ISSUE_FIELDS]
        for issue in _read(argv, ISSUE_SHAPE, f"closed {label} issue list"):
            closed[issue["number"]] = issue
    argv = ["issue", "list", "--repo", slug, "--state", "open", "--label", "agent/review", "--limit", str(OPEN_LIMIT), "--json", ISSUE_FIELDS]
    candidates = _read(argv, ISSUE_SHAPE, "open agent/review issue list")
    children: dict[int, tuple[dict, str]] = {}
    for label, group in (("agent/review", candidates), ("agent/in-progress", None), ("agent/blocked", None)):
        if group is None:
            argv = ["issue", "list", "--repo", slug, "--state", "open", "--label", label, "--limit", str(OPEN_LIMIT), "--json", ISSUE_FIELDS]
            group = _read(argv, ISSUE_SHAPE, f"open {label} issue list")
        for issue in group:
            if (base := goal_base(slug, issue)) is not None:
                children[issue["number"]] = (issue, base)
    argv = ["pr", "list", "--repo", slug, "--state", "merged", "--base", BASE, "--limit", str(MERGED_LIMIT), "--json", MERGED_FIELDS]
    merged = _read(argv, MERGED_SHAPE, "merged pull request list")
    argv = ["pr", "list", "--repo", slug, "--state", "open", "--limit", str(OPEN_PR_LIMIT), "--json", "number,body"]
    open_prs = _read(argv, OPEN_PR_SHAPE, "open pull request list")
    open_bodies = [p["body"] or "" for p in open_prs]
    recent = [p for p in merged if p["baseRefName"] == BASE and _stamp(p["mergedAt"]) >= cutoff]

    lines: list[str] = []
    stale: list[str] = []
    for issue in sorted(candidates, key=lambda i: i["number"]):  # leg 3, IL-G06
        n, names = issue["number"], label_names(issue)
        if names & {"agent/error", "agent/blocked"}:
            continue
        base = base_of(slug, issue)
        if base.startswith("goal/"):
            continue
        hits = [p for p in recent if strongly_links(p, n)]
        open_mention = any(mentions(b, n) for b in open_bodies)
        if hits and not open_mention:
            lines.append(f"unit {NAME}|{repo}|issue-{n} {base}")
        elif not hits and (held := [p for p in recent if mentions(p["body"] or "", n)]):
            lines.append(f"report merged-closeout-mention-held {slug}#{n} pr={held[0]['number']}")
        elif default_branch == BASE == base and not open_mention and n not in facts["live_workers"] and n not in facts["session_pods"] and _stamp(issue["updatedAt"]) <= cutoff:
            cited = [p for p in merged if p["baseRefName"] == BASE and mentions(p["body"] or "", n)]
            stale.append(f"report merged-closeout-review-stale {slug}#{n} pr={newest(cited)['number'] if cited else '-'}")
    lines += goal_leg(slug, facts, list(children.values()), open_prs)  # the goal-child leg
    done: list[str] = []
    for n in sorted(closed, reverse=True):  # leg 1
        issue, names = closed[n], label_names(closed[n])
        if names & {"agent/error", "agent/done"} or _stamp(issue["updatedAt"]) < cutoff:
            continue
        lines.append(f"unit {NAME}|{repo}|issue-{n} {base_of(slug, issue)}")
        if "agent/blocked" in names or n in facts["live_workers"] or n in facts["session_pods"]:
            continue
        if hits := [p for p in merged if p["baseRefName"] == BASE and strongly_links(p, n)]:
            done.append(f"report merged-closeout-done {slug}#{n} pr={newest(hits)['number']}")
    return lines + done + stale


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.merged_closeout")
    ap.add_argument("repo")
    ap.add_argument("--default-branch")  # without it no review-stale line: the park needs to know the merged list it read is the right one
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    slug = args.repo
    from ..__main__ import read_facts  # the facts file is read as the ownership pass reads it

    facts = read_facts(args.facts)
    try:
        lines = run(slug, facts, args.default_branch)
    except Unreadable as e:
        print(f"UNREADABLE: {slug} {e}", file=sys.stderr)
        return 4
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
