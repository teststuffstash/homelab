"""The classification of the open items (SCAN-SIGNAL-CLASS, specs/signals.md).

    python -m scan_island.scan.classes <owner/repo> --default-branch <name> --facts <file>

Reads what a pass printed on standard input, the pass's facts file, and the open issue list and the open pull request list (the two
calls the pass's entries make). Prints one class row, `<repo> <item> <class> <who> <base>`, for each item that has a class: the issues
in number order, then the pull requests in number order, then the backlog row. Writes nothing. A list or a facts file that cannot be
read: nothing on standard output, `UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field

from ..item_facts import Refusal, parse_body
from ..strict import Nullable, lacking
from .__main__ import read_facts
from .snapshot import label_names, read_or_exit, strongly_links

# The (class, who) pairs this entry can print.
CONTAINER = ("container", "machine")
ABANDONED = ("phantom", "machine")
QUEUED_READY = ("queued-ready", "machine")
RIDING = ("riding", "machine")
MALFORMED_BLOCK = ("queued-held-malformed-block", "operator")
PARKED_BLOCKED = ("parked-blocked", "operator")
PARKED_BLOCKED_MOVING = ("parked-blocked", "machine")  # the loop moves every blocker (**Who ends a wait**)
HELD_BY_GHOST = ("queued-held-by-ghost", "operator")
FOOTPRINT_HELD = ("footprint-held", "operator")
CAP_HELD = ("cap-held", "operator")
DEFERRED = ("deferred-capacity", "machine")
GUARDED_PATH = ("guarded-path", "operator")
STRIKE_HELD = ("strike-held", "operator")
REVIEW_WITHOUT_PR = ("phantom", "operator")
ARBITRATE_STANDING = ("arbitrate-standing", "operator")
CI_RED_HELD = ("ci-red-held", "machine")
BACKLOG = ("backlog-aggregate", "operator")
PRINTED = (
    CONTAINER, ABANDONED, QUEUED_READY, RIDING, MALFORMED_BLOCK, PARKED_BLOCKED, PARKED_BLOCKED_MOVING, HELD_BY_GHOST, FOOTPRINT_HELD, CAP_HELD, DEFERRED,
    GUARDED_PATH, STRIKE_HELD, REVIEW_WITHOUT_PR, ARBITRATE_STANDING, CI_RED_HELD, BACKLOG,
)

SPAWNED = {"c4c5-redispatch": ABANDONED, "queued-dispatch": QUEUED_READY}  # any other clause: riding
HELD = {
    "body-block-malformed": MALFORMED_BLOCK,
    "queued-blocked": PARKED_BLOCKED,
    "queued-held-by-ghost": HELD_BY_GHOST,
    "footprint": FOOTPRINT_HELD,
    "pr-cap-per-base": CAP_HELD,
    "wip-ceiling": DEFERRED,
    "item-session-in-flight": DEFERRED,
}
# The labels that keep an issue from being moved, and the transient holds of a queued issue that the loop ends by itself.
UNMOVED = {"agent/blocked", "agent/error", "direction-change", "task/goal"}
ENDS_ITSELF = ("wip-ceiling", "item-session-in-flight")
STRUCK = ("c4c5-undecidable", "c4c5-block-malformed")


@dataclass
class Named:
    """What the pass's lines say of the repository's items."""

    spawned: dict[tuple[str, int], str] = field(default_factory=dict)  # (`issue` | `pr`, number) -> clause
    held: dict[int, tuple[str, str]] = field(default_factory=dict)
    transient: dict[int, tuple[str, str]] = field(default_factory=dict)  # number -> (reason, detail) of its `hold transient` line
    struck: set[int] = field(default_factory=set)
    ci_red: set[int] = field(default_factory=set)


def named(slug: str, text: str) -> Named:
    found = Named()

    def number(ref: str) -> int | None:
        m = re.fullmatch(rf"{re.escape(slug)}#([0-9]+)", ref)
        return int(m[1]) if m else None

    for line in text.splitlines():
        words = line.split(" ")
        if words[0] == "spawn" and len(words) > 1:
            unit = words[1].split("|")
            if len(unit) > 2 and (m := re.fullmatch(r"(issue|pr)-([0-9]+)", unit[2])):
                found.spawned.setdefault((m[1], int(m[2])), unit[0])
        elif words[0] == "hold" and len(words) > 3 and (n := number(words[3])) is not None:
            pair = GUARDED_PATH if words[1] == "structural" else HELD.get(words[2])
            if pair:
                found.held.setdefault(n, pair)
            if words[1] == "transient":
                found.transient.setdefault(n, (words[2], " ".join(words[4:])))
        elif words[0] == "report" and len(words) > 2 and (n := number(words[2])) is not None:
            if words[1] in STRUCK:
                found.struck.add(n)
            elif words[1] == "ci-red-held":
                found.ci_red.add(n)
    return found


def moves_all(n: int, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, path: frozenset[int] = frozenset()) -> bool:
    """Whether the loop moves every issue that `n`'s `queued-blocked` line waits on (specs/signals.md §Who ends a wait).

    `issues` is the open list by number, `path` the issues already waiting on the way to `n`. A line that cannot be read, a
    blocker of another repository (`<owner/repo>#<n>`) among them, is no.
    """
    reason, detail = lines.transient.get(n, ("", ""))
    m = re.fullmatch(r"waiting=(#[0-9]+(?:,#[0-9]+)*)", detail)
    if reason != "queued-blocked" or not m:
        return False
    path = path | {n}
    return all(moves(int(ref[1:]), lines, issues, prs, facts, path) for ref in m[1].split(","))


def moves(n: int, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, path: frozenset[int]) -> bool:
    """Whether the loop moves the blocker `n` next."""
    if n in path or n not in issues:
        return False
    names = label_names(issues[n])
    if names & UNMOVED or any(strongly_links(pr, n) for pr in prs):
        return False
    spawned = lines.spawned.get(("issue", n))
    if "agent/queued" in names:
        if spawned == "queued-dispatch" or lines.transient.get(n, ("", ""))[0] in ENDS_ITSELF:
            return True
        if moves_all(n, lines, issues, prs, facts, path):
            return True
    if names & {"agent/in-progress", "agent/review"}:
        return spawned is not None or n in facts["live_workers"] or n in facts["session_pods"]
    return False


def of_issue(issue: dict, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict) -> tuple[str, str] | None:
    n, names = issue["number"], label_names(issue)
    if "task/goal" in names:
        return CONTAINER if "agent/queued" in names else None
    if ("issue", n) in lines.spawned:
        return SPAWNED.get(lines.spawned[("issue", n)], RIDING)
    if n in lines.held:
        if lines.held[n] == PARKED_BLOCKED and moves_all(n, lines, issues, prs, facts):
            return PARKED_BLOCKED_MOVING
        return lines.held[n]
    if n in lines.struck:
        return STRIKE_HELD
    if names & {"agent/error", "agent/blocked"}:
        return None
    linked = any(strongly_links(pr, n) for pr in prs)
    if "agent/in-progress" in names:
        return RIDING if linked or n in facts["live_workers"] or n in facts["session_pods"] else ABANDONED
    if "agent/review" in names:
        return None if linked else REVIEW_WITHOUT_PR
    return QUEUED_READY if "agent/queued" in names else None


def of_pr(pr: dict, lines: Named) -> tuple[str, str] | None:
    n = pr["number"]
    if ("pr", n) in lines.spawned:
        return RIDING
    if "agent/arbitrate" in label_names(pr):
        return ARBITRATE_STANDING
    return CI_RED_HELD if n in lines.ci_red else None


def base_of(slug: str, issue: dict, default_branch: str) -> str:
    """The block's `Base:` up to the first blank; the default branch when it declares none or does not parse."""
    try:
        keys, _stderr = parse_body(f"{slug}#{issue['number']}", issue["body"] or "")
    except Refusal:
        return default_branch
    words = str(keys.get("Base") or "").split()
    return words[0] if words else default_branch


def unclaimed(issue: dict) -> bool:
    """An `agent-fix` issue that no `agent/` label has taken up."""
    names = label_names(issue)
    return "agent-fix" in names and not any(x.startswith("agent/") for x in names)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.classes")
    ap.add_argument("repo")
    ap.add_argument("--default-branch", required=True)
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    slug, default_branch = args.repo, args.default_branch
    text = sys.stdin.read()
    facts = read_facts(args.facts)
    snap = read_or_exit(slug)
    missing = lacking(snap.issues, [{"body": Nullable(str)}]) or lacking(snap.prs, [{"baseRefName": str}])
    if missing:
        print(f"UNREADABLE: {slug} an open list answered {missing}", file=sys.stderr)
        return 4
    lines = named(slug, text)
    repo = slug.split("/", 1)[-1]
    rows = []
    open_issues = {issue["number"]: issue for issue in snap.issues}
    for issue in snap.issues:
        if pair := of_issue(issue, lines, open_issues, snap.prs, facts):
            rows.append((repo, f"issue-{issue['number']}", *pair, base_of(slug, issue, default_branch)))
    for pr in sorted(snap.prs, key=lambda p: p["number"]):
        if pair := of_pr(pr, lines):
            rows.append((repo, f"pr-{pr['number']}", *pair, pr["baseRefName"]))
    if any(unclaimed(issue) for issue in snap.issues):
        rows.append((repo, "aggregate", *BACKLOG, default_branch))
    for row in rows:
        print(" ".join(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
