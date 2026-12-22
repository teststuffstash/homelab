"""The merged-closeout entry (specs/scan-decision.md §SCAN-CLAUSE-GOAL): the issues whose work merged.

    python -m scan_island.scan.clauses.merged_closeout <owner/repo>

Leg 3 (IL-G06): an open `agent/review` issue, neither `agent/error` nor `agent/blocked`, not based on a `goal/**` branch, with a pull request merged
into `master` in the last 21 days that links it strongly (`Implements #<n>`, a closing keyword, or the line-anchored `Issue: #<n>`) and no open pull
request referencing it, prints `unit merged-closeout|<repo>|issue-<n> <Base>`; a bare mention prints `report merged-closeout-mention-held
<owner/repo>#<n> pr=<m>`. Leg 1: a closed issue still carrying `agent/in-progress` or `agent/review`, neither `agent/error` nor `agent/done`,
updated in the last 21 days, prints the unit. `<Base>` is the issue's `Base:`, `master` when it declares none. A list read that fails or answers
a shape the entry does not read prints nothing on standard output, one `UNREADABLE: <owner/repo> …` line on standard error, and exits 4.
Writes nothing to GitHub. The goal-child leg is not built.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys

from ... import gh
from ...item_facts import Refusal, parse_body
from ...strict import Nullable, lacking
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


def run(slug: str) -> list[str]:
    repo = slug.split("/")[-1]
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(days=WINDOW_DAYS)
    closed: dict[int, dict] = {}
    for label in ("agent/in-progress", "agent/review"):
        argv = ["issue", "list", "--repo", slug, "--state", "closed", "--label", label, "--limit", str(CLOSED_LIMIT), "--json", ISSUE_FIELDS]
        for issue in _read(argv, ISSUE_SHAPE, f"closed {label} issue list"):
            closed[issue["number"]] = issue
    argv = ["issue", "list", "--repo", slug, "--state", "open", "--label", "agent/review", "--limit", str(OPEN_LIMIT), "--json", ISSUE_FIELDS]
    candidates = _read(argv, ISSUE_SHAPE, "open agent/review issue list")
    argv = ["pr", "list", "--repo", slug, "--state", "merged", "--base", BASE, "--limit", str(MERGED_LIMIT), "--json", MERGED_FIELDS]
    merged = _read(argv, MERGED_SHAPE, "merged pull request list")
    argv = ["pr", "list", "--repo", slug, "--state", "open", "--limit", str(OPEN_PR_LIMIT), "--json", "number,body"]
    open_bodies = [p["body"] or "" for p in _read(argv, OPEN_PR_SHAPE, "open pull request list")]
    recent = [p for p in merged if p["baseRefName"] == BASE and _stamp(p["mergedAt"]) >= cutoff]

    lines: list[str] = []
    for issue in sorted(candidates, key=lambda i: i["number"]):  # leg 3, IL-G06
        n, names = issue["number"], label_names(issue)
        if names & {"agent/error", "agent/blocked"}:
            continue
        base = base_of(slug, issue)
        if base.startswith("goal/"):
            continue
        hits = [p for p in recent if strongly_links(p, n)]
        if hits and not any(mentions(b, n) for b in open_bodies):
            lines.append(f"unit {NAME}|{repo}|issue-{n} {base}")
        elif not hits and (held := [p for p in recent if mentions(p["body"] or "", n)]):
            lines.append(f"report merged-closeout-mention-held {slug}#{n} pr={held[0]['number']}")
    for n in sorted(closed, reverse=True):  # leg 1
        issue, names = closed[n], label_names(closed[n])
        if names & {"agent/error", "agent/done"} or _stamp(issue["updatedAt"]) < cutoff:
            continue
        lines.append(f"unit {NAME}|{repo}|issue-{n} {base_of(slug, issue)}")
    return lines


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.merged_closeout")
    ap.add_argument("repo")
    slug = ap.parse_args(argv).repo
    try:
        lines = run(slug)
    except Unreadable as e:
        print(f"UNREADABLE: {slug} {e}", file=sys.stderr)
        return 4
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
