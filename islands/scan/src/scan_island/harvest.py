"""The harvest stage (specs/scan-decision.md §SCAN-CLAUSE-GOAL): a unit's Goal, its `post-launch:` bucket and its harvest disposition.

    python -m scan_island.harvest <owner/repo>      # `unit <unit> <base>` lines on standard input

Each line is printed unchanged; a `merged-closeout`, `arbitrate`, `changes-requested` or `goal-checkpoint` unit whose item has a Goal
ancestor gets `goal=<g> bucket=<b> harvest=<store|inert>` appended as last tokens (a `goal-checkpoint` unit carries no `harvest=`). The
Goal is the item itself or the first issue up its native parent chain (the issue read's `parent_issue_url`, six hops at most) that
carries `task/goal`. The bucket is the Goal's sub-issue titled `post-launch: …`; when there is none it is created (`create-issue`, body
through the one parser's writer and re-read) and linked under the Goal (`add-sub-issue`). A link the API refuses leaves the line without
`bucket=` and prints one warning on standard error. A read that fails gives that unit's line unchanged and one warning; exit 0.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

from . import gh
from .item_facts import Refusal, _parser, parse_body
from .strict import Nullable, lacking

MAX_HOPS = 6
CLAUSES = ("merged-closeout", "arbitrate", "changes-requested", "goal-checkpoint")
BUCKET = "post-launch:"
ISSUE = {"number": int, "id": int, "title": str, "state": str, "labels": [{"name": str}]}
SUBS = [{"number": int, "title": str}]
CREATED = {"number": int, "id": int}
STRONG = re.compile(r"(?i)(?:^|[^a-z])(?:implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#(?P<n>[0-9]+)")


class Held(Exception):
    """A read or write the stage could not complete for this unit: the message is the warning."""


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def read(slug: str, path: str, shape: object, what: str) -> object:
    result = gh.run("api", f"repos/{slug}/{path}")
    if result.returncode:
        raise Held(f"the {what} read failed: " + (result.stderr[-200:].replace("\n", " ").strip() or "no stderr"))
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise Held(f"the {what} read answered no parseable JSON") from None
    missing = lacking(data, shape)
    if missing:
        raise Held(f"the {what} read answered {missing}")
    return data


def parent_of(slug: str, issue: dict) -> int | None:
    url = issue.get("parent_issue_url")  # absent on an issue with no parent
    if not url:
        return None
    m = re.fullmatch(rf"https://api\.github\.com/repos/{re.escape(slug)}/issues/([0-9]+)", url)
    return int(m[1]) if m else None  # a parent of another repository is not walked


def ancestor(slug: str, n: int) -> dict | None:
    """The Goal issue (its read) of issue `n`, `n` itself included; None when none lies within the bound."""
    current: int | None = n
    for _hop in range(MAX_HOPS + 1):
        if current is None:
            return None
        issue = read(slug, f"issues/{current}", ISSUE, f"issue #{current}")
        if "task/goal" in {x["name"] for x in issue["labels"]}:  # type: ignore[index]
            return issue  # type: ignore[return-value]
        current = parent_of(slug, issue)  # type: ignore[arg-type]
    return None


def bucket_body(slug: str, goal: int) -> str:
    prose = (
        f"Post-launch bucket for goal #{goal} — created by the scan's harvest stage, not by a session (ADR-102).\n\n"
        "**What lands here.** Every sprout harvested from a review of a PR descended from this goal.\n\n"
        "**Children base `master`.** The goal branch dies at the assembly squash; goal identity is this issue plus its `Budget:` line.\n\n"
        "Closing this issue does not close the goal, and closing the goal kills this tree with it (ADR-102 terminals).\n"
    )
    ref = f"{slug}#{goal}"
    done = subprocess.run([sys.executable, str(_parser()), "set", f"Origin={ref}"], input=prose, capture_output=True, text=True, check=False)
    if done.returncode:
        raise Held(f"the bucket body of goal #{goal} could not be written through the parser — nothing created")
    try:
        parse_body(ref, done.stdout)  # the writer's own re-read is the gate
    except Refusal as r:
        raise Held(f"the bucket body of goal #{goal} does not survive its own re-read ({r.line}) — nothing created") from None
    return done.stdout


def bucket(slug: str, goal: dict) -> int | None:
    """The Goal's bucket number: found, or created and linked; None when it could not be linked (one warning)."""
    g = goal["number"]
    subs = read(slug, f"issues/{g}/sub_issues", SUBS, f"sub-issues of goal #{g}")
    found = sorted(s["number"] for s in subs if s["title"].startswith(BUCKET))  # type: ignore[union-attr]
    if found:
        return found[0]
    body = bucket_body(slug, g)
    made = gh.run("api", "-X", "POST", f"repos/{slug}/issues", "-f", f"title={BUCKET} {goal['title']}", "-f", f"body={body}")
    try:
        created = json.loads(made.stdout) if made.returncode == 0 else None
    except ValueError:
        created = None
    if not isinstance(created, dict) or lacking(created, CREATED):
        raise Held(f"the bucket of goal #{g} could not be created — the next pass retries")
    linked = gh.run("api", "-X", "POST", f"repos/{slug}/issues/{g}/sub_issues", "-F", f"sub_issue_id={created['id']}")
    if linked.returncode:
        warn(f"bucket #{created['number']} created but NOT linked under goal #{g} — its children would escape the budget walk; link it by hand")
        return None
    return created["number"]


def item_issue(slug: str, item: str) -> int | None:
    """The issue the unit's item resolves its ancestry from: `issue-<n>` itself, `pr-<n>` through its body's strong link."""
    if m := re.fullmatch(r"issue-([0-9]+)", item):
        return int(m[1])
    if m := re.fullmatch(r"pr-([0-9]+)", item):
        pull = read(slug, f"pulls/{m[1]}", {"body": Nullable(str)}, f"pull request #{m[1]}")
        link = STRONG.search(pull["body"] or "")  # type: ignore[index]
        return int(link["n"]) if link else None
    return None


def disposition(slug: str, clause: str, item: str) -> str:
    """The fields appended to the unit's line ('' when the item has no Goal ancestor)."""
    n = item_issue(slug, item)
    goal = ancestor(slug, n) if n is not None else None
    if goal is None:
        return ""
    b = bucket(slug, goal)
    out = f" goal={goal['number']}" + (f" bucket={b}" if b is not None else "")
    if clause != "goal-checkpoint":
        out += " harvest=" + ("store" if goal["state"] == "open" else "inert")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m scan_island.harvest <owner/repo>", file=sys.stderr)
        return 2
    slug = argv[0]
    for raw in sys.stdin.read().splitlines():
        line = raw.rstrip()
        m = re.match(r"unit ([a-z-]+)\|([^|]+)\|(\S+)( |$)", line)
        extra = ""
        if m and m[1] in CLAUSES:
            try:
                extra = disposition(slug, m[1], m[3])
            except Held as e:
                warn(f"{m[1]} {m[3]}: {e} — the unit carries no harvest disposition this pass")
        if extra and " goal=" in line:
            extra = ""  # already resolved
        print(line + extra)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
