"""The classification of the open items (SCAN-SIGNAL-CLASS, specs/signals.md).

    python -m scan_island.scan.classes <owner/repo> --default-branch <name> --facts <file>

Reads what a pass printed on standard input, the pass's facts file, and the open issue list and the open pull request list (the two
calls the pass's entries make); for a wait on a pull request also the default branch's rules, at most once. Prints one class row, `<repo> <item> <class> <who> <base>`, for each item that has a class: the issues
in number order, then the pull requests in number order, then the backlog row. Writes nothing. A list or a facts file that cannot be
read: nothing on standard output, `UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field

from .. import renovate
from ..item_facts import Refusal, parse_body
from ..review_reflex import BRANCH_RULES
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
# What makes a pull request one that the loop moves next (**Who ends a wait**).
PR_PARKED = {"agent/blocked", "agent/error", "agent/arbitrate"}
NO_WORKERS = "context-only"  # the pass's report of an issue whose repository runs no workers
SESSION_LINES = ("-worker-live", "-session-in-flight")
REREVIEW = "changes-requested-rereview-pending"
MOVABLE_STATES = ("BEHIND", "BLOCKED", "CLEAN")
CLEAN_CONCLUSIONS = ("SUCCESS", "NEUTRAL", "SKIPPED")
RUNNING_STATUSES = ("QUEUED", "IN_PROGRESS")


@dataclass
class Named:
    """What the pass's lines say of the repository's items."""

    spawned: dict[tuple[str, int], str] = field(default_factory=dict)  # (`issue` | `pr`, number) -> clause
    held: dict[int, tuple[str, str]] = field(default_factory=dict)
    transient: dict[int, tuple[str, str]] = field(default_factory=dict)  # number -> (reason, detail) of its `hold transient` line
    struck: set[int] = field(default_factory=set)
    ci_red: set[int] = field(default_factory=set)
    reports: dict[int, set[str]] = field(default_factory=dict)  # number -> the words after `report` of the lines naming it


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
            found.reports.setdefault(n, set()).add(words[1])
            if words[1] in STRUCK:
                found.struck.add(n)
            elif words[1] == "ci-red-held":
                found.ci_red.add(n)
    return found


class Rules:
    """The contexts the default branch's rules require, read on first use and at most once a run."""

    def __init__(self, slug: str, default_branch: str) -> None:
        self.path = f"repos/{slug}/rules/branches/{default_branch}"
        self._read = False
        self._contexts: set[str] | None = None

    def required(self) -> set[str] | None:
        """None when the read fails or answers a shape the reviewer does not accept (`review_reflex._required_contexts`)."""
        if not self._read:
            self._read, self._contexts = True, self._fetch()
        return self._contexts

    def _fetch(self) -> set[str] | None:
        rules = renovate.read("api", self.path, shape=BRANCH_RULES)
        if rules is None:
            return None
        contexts: set[str] = set()
        for rule in rules:
            if rule["type"] != "required_status_checks":
                continue
            parameters = rule.get("parameters") or {}
            checks = parameters.get("required_status_checks") if isinstance(parameters, dict) else None
            if not isinstance(checks, list) or any(not isinstance(c, dict) or not isinstance(c.get("context"), str) for c in checks):
                return None
            contexts |= {c["context"] for c in checks}
        return contexts


def check_name(check: dict) -> str | None:
    """A commit status has a `context`, a check run a `name`."""
    return check.get("context") if "state" in check else check.get("name")


def checks_move(rollup: list[dict]) -> tuple[bool, bool]:
    """(there is a check and each is clean or running, one of them is running). A cancelled check run that another run of its
    name, not cancelled, outlives is left out."""
    kept = {c.get("name") for c in rollup if "state" not in c and c.get("conclusion") != "CANCELLED"}
    running = False
    counted = 0
    for c in rollup:
        if "state" in c:
            clean, runs = c["state"] == "SUCCESS", c["state"] == "PENDING"
        else:
            if c.get("conclusion") == "CANCELLED" and c.get("name") in kept:
                continue
            clean = c.get("conclusion") in CLEAN_CONCLUSIONS
            runs = c.get("conclusion") == "" and c.get("status") in RUNNING_STATUSES
        if not (clean or runs):
            return False, False
        running, counted = running or runs, counted + 1
    return counted > 0, running


def may_move(pr: dict) -> bool:
    """The worker App wrote it and no label parks it."""
    author = pr["author"]
    worker = os.environ.get("WORKER_AUTHOR", "app/homelab-agents-1234")
    return author is not None and author["login"] == worker and not label_names(pr) & PR_PARKED


def has_session(pr: dict, blocker: int, lines: Named, facts: dict) -> bool:
    n = pr["number"]
    if ("pr", n) in lines.spawned or blocker in facts["live_workers"] or blocker in facts["session_pods"]:
        return True
    return any(word.endswith(SESSION_LINES) for word in lines.reports.get(n, ()))


def step_without_session(pr: dict, lines: Named) -> bool:
    """Whether the reviewer, the updater or GitHub takes the next step, the required checks aside."""
    reports = lines.reports.get(pr["number"], set())
    state = pr["mergeStateStatus"]
    if pr["autoMergeRequest"] is None or label_names(pr) or reports - {REREVIEW} or state not in MOVABLE_STATES:
        return False
    moving, running = checks_move(pr["statusCheckRollup"])
    if not moving:
        return False
    decision = pr["reviewDecision"]
    if decision == "REVIEW_REQUIRED":
        return all(review["state"] == "DISMISSED" for review in pr["latestReviews"])
    if decision == "CHANGES_REQUESTED":
        return REREVIEW in reports
    return decision == "APPROVED" and (state != "BLOCKED" or running)


def moves_all_prs(blocker: int, linked: list[dict], lines: Named, facts: dict, rules: Rules) -> bool:
    """Whether the loop moves each of these pull requests next. The rules are read only when nothing else decides."""
    if not all(may_move(pr) for pr in linked):
        return False
    waiting = [pr for pr in linked if not has_session(pr, blocker, lines, facts)]
    if not all(step_without_session(pr, lines) for pr in waiting):
        return False
    if not waiting:
        return True
    required = rules.required()
    return required is not None and all(required <= {check_name(c) for c in pr["statusCheckRollup"]} for pr in waiting)


def moves_all(
    n: int, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, rules: Rules, path: frozenset[int] = frozenset()
) -> bool:
    """Whether the loop moves every issue that `n`'s `queued-blocked` line waits on (specs/signals.md §Who ends a wait).

    `issues` is the open list by number, `path` the issues already waiting on the way to `n`. A line that cannot be read, a
    blocker of another repository (`<owner/repo>#<n>`) among them, is no.
    """
    reason, detail = lines.transient.get(n, ("", ""))
    m = re.fullmatch(r"waiting=(#[0-9]+(?:,#[0-9]+)*)", detail)
    if reason != "queued-blocked" or not m:
        return False
    path = path | {n}
    return all(moves(int(ref[1:]), lines, issues, prs, facts, rules, path) for ref in m[1].split(","))


def moves(n: int, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, rules: Rules, path: frozenset[int]) -> bool:
    """Whether the loop moves the blocker `n` next: the issue itself, and every open pull request that strongly links it."""
    if n in path or n not in issues:
        return False
    names = label_names(issues[n])
    if names & UNMOVED:
        return False
    linked = [pr for pr in prs if strongly_links(pr, n)]
    return issue_moves(n, names, bool(linked), lines, issues, prs, facts, rules, path) and moves_all_prs(n, linked, lines, facts, rules)


def issue_moves(
    n: int, names: set[str], linked: bool, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, rules: Rules,
    path: frozenset[int],
) -> bool:
    spawned = lines.spawned.get(("issue", n))
    if "agent/queued" in names:
        if spawned == "queued-dispatch" or lines.transient.get(n, ("", ""))[0] in ENDS_ITSELF:
            return True
        if moves_all(n, lines, issues, prs, facts, rules, path):
            return True
    if names & {"agent/in-progress", "agent/review"}:
        return linked or spawned is not None or n in facts["live_workers"] or n in facts["session_pods"]
    return False


def of_issue(
    issue: dict, lines: Named, issues: dict[int, dict], prs: list[dict], facts: dict, rules: Rules
) -> tuple[str, str] | None:
    n, names = issue["number"], label_names(issue)
    if NO_WORKERS in lines.reports.get(n, ()):
        return None
    if "task/goal" in names:
        return CONTAINER if "agent/queued" in names else None
    if ("issue", n) in lines.spawned:
        return SPAWNED.get(lines.spawned[("issue", n)], RIDING)
    if n in lines.held:
        if lines.held[n] == PARKED_BLOCKED and moves_all(n, lines, issues, prs, facts, rules):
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
    missing = lacking(snap.issues, [{"body": Nullable(str)}]) or lacking(
        snap.prs, [{"baseRefName": str, "author": Nullable({"login": str}), "latestReviews": [{"state": str}]}]
    )
    if missing:
        print(f"UNREADABLE: {slug} an open list answered {missing}", file=sys.stderr)
        return 4
    lines = named(slug, text)
    repo = slug.split("/", 1)[-1]
    rows = []
    open_issues = {issue["number"]: issue for issue in snap.issues}
    rules = Rules(slug, default_branch)
    for issue in snap.issues:
        if pair := of_issue(issue, lines, open_issues, snap.prs, facts, rules):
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
