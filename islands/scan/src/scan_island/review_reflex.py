"""The review reflex's pick (specs/review-reflex.md SCAN-REFLEX-PICK, goal #3878): which armed pull request each lane
reviews next, and the dispatch it prints.

    python -m scan_island.review_reflex <owner/repo> [--reviewing <n>[,<n>…]]

It reads through `gh` only, strictly (`strict.lacking`): an open list lacking a field the schema requires is
unreadable and gives no decision (exit 4, nothing printed). It issues no write and starts no reviewer: for each lane
with a pick it prints `pick <owner/repo> #<n> base=<base>` and then `dispatch <owner/repo> <n>` (the argv the review
island's launcher takes; `--rubric .agents/review-goal.md` appended for a `goal/**` head), never a model.
The pull requests that already have a live reviewer pod are an argument (`--reviewing`), not a read.
"""

import argparse
import json
import os
import sys

from . import gh, merges, renovate
from .strict import Nullable, lacking
from .updater import LIST_FIELDS

UNREADABLE = 4  # the open list answered without a field the schema requires: no decision
RUBRIC = ".agents/review-goal.md"
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")

# The fields review-reflex.schema.json requires of each read (`/properties/reads/properties/<name>`), as `strict.lacking` shapes.
OPEN_LIST_ENTRY = {
    "number": int,
    "createdAt": str,
    "mergeStateStatus": str,
    "autoMergeRequest": Nullable(dict),
    "reviewDecision": str,
    "labels": [{"name": str}],
    "headRefOid": str,
    "baseRefName": str,
    "headRefName": str,
}
COMMIT_REVIEW_PROBE = {
    "commits": [{"oid": str, "committedDate": str}],
    "reviews": [{"author": Nullable({"login": str}), "state": str, "submittedAt": str}],
}
PULL_COMMITS = merges.PULL_COMMITS_READ
PULL = {"draft": bool}
CHECK_RUNS = renovate.CHECK_RUNS_READ
STATUS = renovate.STATUS_READ
BRANCH_RULES = [{"type": str}]


def _names(pr: dict) -> list[str]:
    return [label["name"] for label in pr["labels"]]


def _required_contexts(slug: str, default: str) -> list[str]:
    """The `context` values of the default branch's required_status_checks rules; an unreadable read is none (fail-open)."""
    rules = renovate.read("api", f"repos/{slug}/rules/branches/{default}", shape=BRANCH_RULES)
    contexts: list[str] = []
    for rule in rules or []:
        if rule["type"] != "required_status_checks":
            continue
        checks = ((rule.get("parameters") or {}).get("required_status_checks"))
        if not isinstance(checks, list) or any(not isinstance(c, dict) or not isinstance(c.get("context"), str) for c in checks):
            rules = None
            break
        contexts += [c["context"] for c in checks]
    if rules is None:
        print(f"review-reflex[{slug}]: required-contexts read unreadable — treating none as required", file=sys.stderr)
        return []
    return sorted(set(contexts))


def _bot(review: dict, bot: str) -> bool:
    author = review["author"]
    return author is not None and author["login"].removesuffix("[bot]") == bot


def _candidate(slug: str, pr: dict, bot: str, required: list[str]) -> bool | None:
    """True when the PR is reviewable now, False when not, None when one of its own reads is unreadable."""
    n = pr["number"]
    probe = renovate.commit_probe(slug, n, "commits,reviews", COMMIT_REVIEW_PROBE)
    if probe is None:
        return None
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    verdicts = [r["submittedAt"] for r in probe["reviews"] if r["state"] in VERDICTS]
    if pr["reviewDecision"] == "CHANGES_REQUESTED" and not content > max(verdicts, default=""):
        return False
    if max((r["submittedAt"] for r in probe["reviews"] if _bot(r, bot) and r["state"] == "APPROVED"), default="") > content:
        return False
    pull = renovate.read("api", f"repos/{slug}/pulls/{n}", shape=PULL)
    if pull is None:
        return None
    if pull["draft"]:
        return False
    runs = renovate.read("api", f"repos/{slug}/commits/{pr['headRefOid']}/check-runs?per_page=100", shape=CHECK_RUNS)
    if runs is None:
        return None
    statuses = renovate.read("api", f"repos/{slug}/commits/{pr['headRefOid']}/status", shape=STATUS)
    if statuses is None:
        return None
    rollup = [(r["name"], (r["conclusion"] if r["conclusion"] is not None else r["status"]).upper()) for r in runs["check_runs"]]
    rollup += [(s["context"], s["state"].upper()) for s in statuses["statuses"]]
    return renovate.green({"rollup": rollup}) and all(c in {k for k, _ in rollup} for c in required)


def pick(slug: str, prs: list[dict], reviewing: set[int], bot: str, default: str) -> list[tuple[dict, str]]:
    """Each lane's pick as (the PR, its base), in lane order (jq `group_by` sorts by base name)."""
    pool = [
        pr for pr in prs
        if pr["autoMergeRequest"] is not None
        and not {"automerge", "agent/error", "agent/arbitrate"} & set(_names(pr))
        and pr["mergeStateStatus"] != "DIRTY"
        and pr["reviewDecision"] != "APPROVED"
    ]
    lanes: dict[str, list[dict]] = {}
    for pr in pool:
        lanes.setdefault(pr["baseRefName"], []).append(pr)
    required: list[str] | None = None
    out = []
    for base, members in sorted(lanes.items()):
        for pr in sorted(members, key=lambda p: p["createdAt"]):
            if required is None:
                required = _required_contexts(slug, default)
            verdict = _candidate(slug, pr, bot, required)
            if verdict is None:
                print(f"review-reflex[{slug}]: #{pr['number']} read unreadable — not picked this pass", file=sys.stderr)
            elif verdict:
                if pr["number"] not in reviewing:  # the lane's oldest candidate has a live reviewer: reviews run one at a time
                    out.append((pr, base))
                break
    return out


def dispatch_line(slug: str, pr: dict) -> str:
    line = f"dispatch {slug} {pr['number']}"
    return f"{line} --rubric {RUBRIC}" if pr["headRefName"].startswith("goal/") else line


def main(slug: str, reviewing: set[int]) -> int:
    bot = os.environ.get("REVIEWER_LOGIN", "homelab-reviewer")
    default = os.environ.get("DEFAULT_BRANCH", "master")
    listing = gh.run("pr", "list", "--repo", slug, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        sys.stderr.write(listing.stderr)
        return listing.returncode
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        print(f"review-reflex[{slug}]: open list unreadable — gh pr list answered no parseable JSON — no decision", file=sys.stderr)
        return UNREADABLE
    missing = lacking(prs, [OPEN_LIST_ENTRY])
    if missing:
        print(f"review-reflex[{slug}]: open list unreadable — gh pr list answered {missing} — no decision", file=sys.stderr)
        return UNREADABLE
    for pr, base in pick(slug, prs, reviewing, bot, default):
        print(f"pick {slug} #{pr['number']} base={base}")
        print(dispatch_line(slug, pr))
    return 0


def _numbers(text: str) -> set[int]:
    try:
        return {int(x) for x in text.split(",") if x}
    except ValueError:
        raise argparse.ArgumentTypeError(f"--reviewing wants <n>[,<n>…], not {text!r}") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m scan_island.review_reflex")
    parser.add_argument("repo", metavar="<owner/repo>")
    parser.add_argument("--reviewing", type=_numbers, default=set(), metavar="<n>[,<n>…]")
    args = parser.parse_args()
    sys.exit(main(args.repo, args.reviewing))
