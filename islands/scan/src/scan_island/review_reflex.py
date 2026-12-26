"""The review reflex's pick (specs/review-reflex.md SCAN-REFLEX-PICK, goal #3878): which armed pull request each lane
reviews next, and the dispatch it prints.

    python -m scan_island.review_reflex <owner/repo> [--reviewing <n>[,<n>…]]
    python -m scan_island.review_reflex breaker <owner/repo> <pr>

It reads through `gh` only, strictly (`strict.lacking`): an open list lacking a field the schema requires is
unreadable and gives no decision (exit 4, nothing printed). It starts no reviewer: for each lane with a pick it prints
`pick <owner/repo> #<n> base=<base>` and then `dispatch <owner/repo> <n>` (the argv the review island's launcher takes;
`--rubric .agents/review-goal.md` appended for a `goal/**` head), never a model.
The pull requests that already have a live reviewer pod are an argument (`--reviewing`), not a read.

Its writes (SCAN-REFLEX-REARM, SCAN-REFLEX-BREAKER), all REST through `gh api` except the arm: before the pick it arms
each un-armed worker PR (`gh pr merge <n> --auto --squash`; a PR armed in the pass is not picked in it, the pick reads
the list the pass started with); before a pick's `dispatch` line the two breakers stand, and a trip writes its label and
comment and prints no `dispatch` line. The `breaker` entry applies the same function to one named PR.
"""

import argparse
import datetime as dt
import itertools
import json
import os
import subprocess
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
    "author": Nullable({"login": str}),
    "headRefOid": str,
    "baseRefName": str,
    "headRefName": str,
}
# The scan pass's entries (scan/prs/) read the probe without a review's `commit`; the pick and the breakers read VERDICT_PROBE.
COMMIT_REVIEW_PROBE = {
    "commits": [{"oid": str, "committedDate": str}],
    "reviews": [{"author": Nullable({"login": str}), "state": str, "submittedAt": str}],
}
LAST_EDITED = {"data": {"repository": {"pullRequest": {"number": int, "lastEditedAt": Nullable(str)}}}}
LAST_EDITED_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number lastEditedAt}}}"
)
PULL_COMMITS = merges.PULL_COMMITS_READ
VERDICT_PROBE = {
    "commits": [{"oid": str, "committedDate": str}],
    "reviews": [{"author": Nullable({"login": str}), "state": str, "submittedAt": str, "commit": Nullable({"oid": str})}],
}
BODY_EDITS = {"data": {"repository": {"pullRequest": {"number": int, "userContentEdits": {"nodes": [{"editedAt": str}]}}}}}
BODY_EDITS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number userContentEdits(first:100){nodes{editedAt}}}}}"
)
PULL = {"draft": bool}
PULL_HEAD = {"head": {"ref": str}}
COMMENTS = [{"body": str}]
ARBITRATE_COLOUR = "d93f0b"
ARBITRATE_DESCRIPTION = "rounds exhausted / flip-flop — coordinator tie-break (merge-path escalation table)"
SUMMARY_MARKER = "<!-- agent-summary -->"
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


def _shown_on_content(probe: dict, bot: str) -> set[str]:
    """The states of the bot's verdicts GitHub shows on a commit of the PR not older than its newest non-merge commit: such a
    verdict counts as newer than that commit, whatever its `submittedAt` (GitHub moves a verdict onto a later commit)."""
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    newest = {c["oid"] for c in probe["commits"] if c["committedDate"] >= content}
    return {
        r["state"] for r in probe["reviews"]
        if _bot(r, bot) and r["state"] in VERDICTS and r["commit"] is not None and r["commit"]["oid"] in newest
    }


def _last_edited(slug: str, n: int) -> str | None:
    """The pull request's `lastEditedAt` ("" for a body never edited); None when the read is unreadable (a failing call,
    a non-JSON answer, a non-empty `errors`, or an answer without the PR's `number` or the key `lastEditedAt`)."""
    owner, name = slug.split("/", 1)
    answer = renovate.read(
        "api", "graphql", "-f", f"query={LAST_EDITED_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={n}",
        shape=LAST_EDITED,
    )
    if answer is None or answer.get("errors"):
        return None
    return answer["data"]["repository"]["pullRequest"]["lastEditedAt"] or ""


def _body_edits(slug: str, n: int) -> list[str] | None:
    """The `editedAt` of each entry of the pull request's `userContentEdits` (the 100 newest; its creation is one of
    them); None when the read is unreadable (a failing call, a non-JSON answer, a non-empty `errors`, or an answer
    without the PR's `number`, its `userContentEdits.nodes` or an entry's `editedAt`)."""
    owner, name = slug.split("/", 1)
    answer = renovate.read(
        "api", "graphql", "-f", f"query={BODY_EDITS_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={n}",
        shape=BODY_EDITS,
    )
    if answer is None or answer.get("errors"):
        return None
    return [e["editedAt"] for e in answer["data"]["repository"]["pullRequest"]["userContentEdits"]["nodes"]]


def _candidate(slug: str, pr: dict, bot: str, required: list[str]) -> bool | None:
    """True when the PR is reviewable now, False when not, None when one of its own reads is unreadable."""
    n = pr["number"]
    probe = renovate.commit_probe(slug, n, "commits,reviews", VERDICT_PROBE)
    if probe is None:
        return None
    shown = _shown_on_content(probe, bot)
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    verdicts = [r["submittedAt"] for r in probe["reviews"] if r["state"] in VERDICTS]
    if pr["reviewDecision"] == "CHANGES_REQUESTED" and ("CHANGES_REQUESTED" in shown or not content > max(verdicts, default="")):
        # no newer content: reviewable again only when the body was edited after the newest verdict
        edited = _last_edited(slug, n)
        if edited is None:
            _warn(slug, f"#{n} last-edited read unreadable — not reviewable again this pass")
            return False
        if not edited > max(verdicts, default=""):
            return False
    approved = max((r["submittedAt"] for r in probe["reviews"] if _bot(r, bot) and r["state"] == "APPROVED"), default="")
    if "APPROVED" in shown or approved > content:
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
        and not {"automerge", "agent/error", "agent/arbitrate", "agent/blocked"} & set(_names(pr))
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


def dispatch_line(slug: str, n: int, head: str) -> str:
    line = f"dispatch {slug} {n}"
    return f"{line} --rubric {RUBRIC}" if head.startswith("goal/") else line


def _warn(slug: str, text: str) -> None:
    print(f"review-reflex[{slug}]: {text}", file=sys.stderr)


def _rest(slug: str, path: str, *fields: str) -> subprocess.CompletedProcess[str]:
    """One REST write through `gh api` (never `gh pr edit`: GraphQL), POST, each field as `-f`."""
    args = ["api", "-X", "POST", f"repos/{slug}/{path}"]
    for f in fields:
        args += ["-f", f]
    return gh.run(*args)


def _trip(slug: str, n: int, label: str, comment: str, *, create: bool) -> None:
    """The writes of a trip, in order: [create the label (a failure, e.g. 422 exists, is no fault)], add it, then the comment.
    A refused label add is one warning and no comment."""
    if create:
        _rest(slug, "labels", f"name={label}", f"color={ARBITRATE_COLOUR}", f"description={ARBITRATE_DESCRIPTION}")
    added = _rest(slug, f"issues/{n}/labels", f"labels[]={label}")
    if added.returncode:
        _warn(slug, f"could not add {label} to #{n} — {added.stderr.strip() or 'gh gave no output'} — dispatch still skipped")
        return
    posted = _rest(slug, f"issues/{n}/comments", f"body={comment}")
    if posted.returncode:
        _warn(slug, f"the {label} comment on #{n} failed — {posted.stderr.strip() or 'gh gave no output'}")


def _summary_exists(slug: str, n: int) -> bool:
    comments = renovate.read("api", f"repos/{slug}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    return comments is not None and any(SUMMARY_MARKER in c["body"] for c in comments)


def breakers(slug: str, n: int, bot: str, cap: int) -> bool | None:
    """Apply the two breakers to PR `n`: True when neither trips (dispatch), False when one tripped (its writes issued),
    None when the commit and review probe or the body-edits read is unreadable (no decision). The count is the PR's own
    bot verdicts. With no APPROVED at head, a verdict at head is unanswered when no body edit is later than it and earlier
    than the next verdict at head (the newest needs no answer); the body-edits read is made for two or more at head only."""
    probe = renovate.commit_probe(slug, n, "commits,reviews", VERDICT_PROBE)
    if probe is None:
        _warn(slug, f"#{n} commit/review probe unreadable — no decision")
        return None
    head = probe["commits"][-1]["oid"] if probe["commits"] else ""
    verdicts = [
        r for r in probe["reviews"]
        if r["author"] is not None and r["author"]["login"].startswith(bot) and r["state"] in VERDICTS
    ]
    at_head = sorted((r for r in verdicts if r["commit"] is not None and r["commit"]["oid"] == head), key=lambda r: r["submittedAt"])
    approved = [r for r in at_head if r["state"] == "APPROVED"]
    unanswered = 0
    if not approved and len(at_head) >= 2:
        edits = _body_edits(slug, n)
        if edits is None:
            _warn(slug, f"#{n} body-edits read unreadable — no decision")
            return None
        unanswered = sum(
            1 for earlier, later in itertools.pairwise(at_head)
            if not any(earlier["submittedAt"] < e < later["submittedAt"] for e in edits)
        )
    if approved or unanswered:
        _trip(slug, n, "agent/error", (
            f"AGENT_ERROR: review-reflex circuit breaker tripped — this PR was selected for review with an impossible state "
            f"(bot verdicts: {len(verdicts)} total, {len(at_head)} at head, {len(approved)} of those approvals, "
            f"{unanswered} at head with no body edit before the next one). "
            "Automation now skips this PR. A human: inspect the review thread + reflex logic, then remove the `agent/error` label to resume."
        ), create=False)
        return False
    if len(verdicts) >= cap:
        if _summary_exists(slug, n):
            _warn(slug, f"#{n} already has an agent-summary comment — appending to it is not built, writing a new comment")
        ts = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        _trip(slug, n, "agent/arbitrate", f"{SUMMARY_MARKER}\n<!-- agent-event kind=arbitrate ts={ts} -->", create=True)
        return False
    return True


def rearm(slug: str, prs: list[dict], worker: str, default: str) -> None:
    """Arm each un-armed worker PR that is not a draft, carries none of `agent/error`/`major`/`major/awaiting-human`,
    has no `research/` head and is based on the default branch or a `goal/**` branch. A failed arm is one warning."""
    for pr in prs:
        names = set(_names(pr))
        author = pr["author"]
        if (
            pr["autoMergeRequest"] is not None
            or author is None or author["login"] != worker
            or {"agent/error", "major", "major/awaiting-human"} & names
            or pr["headRefName"].startswith("research/")
            or not (pr["baseRefName"] == default or pr["baseRefName"].startswith("goal/"))
        ):
            continue
        n = pr["number"]
        pull = renovate.read("api", f"repos/{slug}/pulls/{n}", shape=PULL)
        if pull is None:
            _warn(slug, f"#{n} draft read unreadable — not armed this pass")
            continue
        if pull["draft"]:
            continue
        armed = gh.run("pr", "merge", str(n), "--repo", slug, "--auto", "--squash")
        if armed.returncode:
            _warn(slug, f"arm of #{n} FAILED (non-fatal) — {armed.stderr.strip() or 'gh gave no output'}")


def _cap() -> int:
    return int(os.environ.get("REVIEW_ROUNDS_MAX", "12"))


def breaker_main(slug: str, n: int) -> int:
    """The `breaker` entry: the two breakers on one named PR, no pick; one `dispatch` line when neither trips."""
    bot = os.environ.get("REVIEWER_LOGIN", "homelab-reviewer")
    pull = renovate.read("api", f"repos/{slug}/pulls/{n}", shape=PULL_HEAD)
    if pull is None:
        _warn(slug, f"#{n} pull read unreadable — no decision")
        return UNREADABLE
    verdict = breakers(slug, n, bot, _cap())
    if verdict is None:
        return UNREADABLE
    if verdict:
        print(dispatch_line(slug, n, pull["head"]["ref"]))
    return 0


def main(slug: str, reviewing: set[int]) -> int:
    bot = os.environ.get("REVIEWER_LOGIN", "homelab-reviewer")
    worker = os.environ.get("WORKER_AUTHOR", "app/homelab-agents-1234")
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
    rearm(slug, prs, worker, default)
    for pr, base in pick(slug, prs, reviewing, bot, default):
        print(f"pick {slug} #{pr['number']} base={base}")
        if breakers(slug, pr["number"], bot, _cap()):
            print(dispatch_line(slug, pr["number"], pr["headRefName"]))
    return 0


def _numbers(text: str) -> set[int]:
    try:
        return {int(x) for x in text.split(",") if x}
    except ValueError:
        raise argparse.ArgumentTypeError(f"--reviewing wants <n>[,<n>…], not {text!r}") from None


if __name__ == "__main__":
    if sys.argv[1:2] == ["breaker"]:
        entry = argparse.ArgumentParser(prog="python -m scan_island.review_reflex breaker")
        entry.add_argument("repo", metavar="<owner/repo>")
        entry.add_argument("pr", type=int, metavar="<pr>")
        parsed = entry.parse_args(sys.argv[2:])
        sys.exit(breaker_main(parsed.repo, parsed.pr))
    parser = argparse.ArgumentParser(prog="python -m scan_island.review_reflex")
    parser.add_argument("repo", metavar="<owner/repo>")
    parser.add_argument("--reviewing", type=_numbers, default=set(), metavar="<n>[,<n>…]")
    args = parser.parse_args()
    sys.exit(main(args.repo, args.reviewing))
