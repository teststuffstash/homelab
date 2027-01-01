#!/usr/bin/env python3
"""Record one GitHub world of the scan island whole (specs/worlds/README.md §Recorded worlds).

    uv run --frozen python scripts/record_world.py <world> <pr> [<pr> …] [--rest-description <commit>]

A world is the set of GitHub reads one surface makes. For each read the recorder runs the real
`gh` (on PATH) and writes its stdout to one file under `specs/worlds/<world>/`, byte for byte — no
field removed, no header kept, no token kept. `provenance.yaml` beside the files names the repo,
the items, every read (its `gh` argv and its file), the recording time and the recorder's commit.

    uv run --frozen python scripts/record_world.py goal-checkpoint <goal> <assembly-pr>

`goal-checkpoint` records the reads the trigger (b) hold makes: the Goal issue and its comments, the
open pull request list, and the assembly pull request's REST read, `gh pr view` (commits, reviews,
status check rollup) and comments. Its two writes, `create-comment` and `delete-comment`, are declared like any other.

    uv run --frozen python scripts/record_world.py <world> --add pull-commits

`--add pull-commits` adds, for each item of an already recorded world, the pull-commits read
(`gh api repos/<repo>/pulls/<n>/commits?per_page=100`, which carries each commit's `parents`): it writes
each answer file and appends one entry per read to `provenance.yaml`'s `reads`, with that entry's own
`recorded_at` and `recorder_commit`; no existing line changes and no recorded read is performed again.
Naming pull requests after it (`--add pull-commits <pr> …`) reads those instead of the recorded items, as `--add pull-files` does:
a world whose items hold an issue (`goal-checkpoint`: #3118) answers 404 on that issue's read.

    uv run --frozen python scripts/record_world.py <world> --add base-ci

`--add base-ci` adds the one read of the base's head, `master`'s
(`gh api repos/<repo>/commits/heads/master/check-runs?per_page=100`): it writes the answer file and appends
one entry to `provenance.yaml`'s `reads`, with its own `recorded_at` and `recorder_commit`, as
`--add pull-commits` does; no recorded read is performed again.

    uv run --frozen python scripts/record_world.py <world> --add branch-rules

`--add branch-rules` adds the read of the default branch's rules (`gh api repos/<repo>/rules/branches/master`), and

    uv run --frozen python scripts/record_world.py <world> --add issue-comments

`--add issue-comments` adds, for each recorded item (or, naming pull requests after it, for each of those: the open pull requests the `ci-red` fleet hold reads), the read `gh api repos/<repo>/issues/<n>/comments?per_page=100`;
both are added as `--add base-ci` is: the answer file written, one entry per read appended to `provenance.yaml`'s
`reads` with its own `recorded_at` and `recorder_commit`, no recorded read performed again.

    uv run --frozen python scripts/record_world.py <world> --add last-edited

`--add last-edited` adds, for each recorded item, the pull request's body edit time (`gh api graphql`, one query
naming `number` and `lastEditedAt`); added as `--add base-ci` is. A graphql answer file is named
`api.graphql.<key>.json`, `<key>` the first twelve hex characters of the SHA-1 of the arguments after `graphql`
joined by newlines; the recorder refuses to write one file name twice in a run. Naming pull requests after it
(`--add last-edited <pr> …`) reads those instead of the recorded items.

    uv run --frozen python scripts/record_world.py <world> --add body-edits

`--add body-edits` adds, for each recorded item, the times of the pull request's body edits (`gh api graphql`, one query
naming `number` and `userContentEdits(first:100){nodes{editedAt}}`); added as `--add last-edited` is.

    uv run --frozen python scripts/record_world.py pr-board --add writes

`--add writes` performs no read. It appends to `provenance.yaml`'s `writes` the declarations the world lacks
(`ADDED_WRITES[<world>]`) and extracts each one's response schemas into `schemas/`, from the REST description at
the commit `provenance.yaml` already names (`--description-file` is a local copy of it). It is the one way a write
declaration reaches a world that is already recorded; the answers in `writes/` stay hand-written.

The repo's visibility is read first: a repo GitHub reports as private is refused before any other
read. A read the token may not make (HTTP 403) is recorded unauthenticated over the public REST API
and marked `auth: none`.

    uv run --frozen python scripts/record_world.py goal-tree <goal> <theme-member> <theme-branch>

`goal-tree` records an open pre-launch Goal as the goal entry (`scan_island.scan.clauses.goal_lane`) reads it: the open issue
list, the tree read (`gh issue list --state all --limit 300 --json number,title,state,closedAt,parent,labels`), the Goal's issue
read and comments, the open pull request list, and, for the named `theme:` candidate member, its issue read and
`gh pr list --head <theme-branch> --state all --json number`. It declares no write. The open issue list fails the
recording when it answers 200 entries (the limit may have cut it); the tree read is the newest 300 issues of every state, as the old member reads it.

    uv run --frozen python scripts/record_world.py goal-tree --add merged-heads <branch> [<branch> …]

`--add merged-heads` adds, for each named head branch, the read of its merged pull requests
(`gh pr list --head <branch> --state merged --json number,body,mergedAt`, the goal entry's read of a Goal's `Base:`; the file is
`pr-list.head.<branch>.merged.json`), written as `--add base-ci` is. With `--add writes` it brings the world's `add-labels` write.

    uv run --frozen python scripts/record_world.py goal-tree --add tree-sub-issues <issue> [<issue> …]

`--add tree-sub-issues` adds, for each named issue, the sub-issues read of a validated Goal's tree (`gh api repos/<repo>/issues/<n>/sub_issues?per_page=100`,
one page; the entry reads it with `--paginate --slurp`): one answer file (`api.issues.<n>.sub_issues@per_page=100.json`) and one `reads` entry per issue, as `--add sub-issues` writes them.
`goal-tree --add pull-events 4884` and `--add source-issue 4906` bring the Goal's events and the bucket's issue read; `--add writes` brings `update-issue`
(`PATCH repos/<repo>/issues/{issue_number}`, 200 and 403).

    uv run --frozen python scripts/record_world.py issue-board <issue> [<issue> …]

`issue-board` records the scan pass's two lists — the open issues and the open pull requests — and,
for each named issue, its comments and its events. It declares no write. It fails when the issue list
answers 200 entries (the `--limit`: the list may have been cut).

    uv run --frozen python scripts/record_world.py issue-board --add issue-reads <issue> [<issue> …]

`--add issue-reads` adds, for each named issue, the issue read (`gh api repos/<repo>/issues/<n>`) and the
dependency read (`gh api repos/<repo>/issues/<n>/dependencies/blocked_by?per_page=100`): one file per read,
one entry per read in `provenance.yaml`'s `reads` with its own `recorded_at` and `recorder_commit`; no existing
line changes and no recorded read is performed again. It fails, writing nothing, when a dependency read
answers an empty list.

    uv run --frozen python scripts/record_world.py pr-board --add source-issue <issue> [<issue> …]

`--add source-issue` adds, for each named issue, the issue read alone (`gh api repos/<repo>/issues/<n>`) — the
read a pull request entry makes of a pull request's source issue (specs/scan-decision.md §SCAN-CLAUSE-PR): one file
and one `reads` entry per issue, as `--add issue-reads` writes them; no dependency read is made.

    uv run --frozen python scripts/record_world.py pr-board --add source-comments <issue> [<issue> …]

`--add source-comments` adds, for each named issue, the comments read alone (`gh api repos/<repo>/issues/<n>/comments?per_page=100`) —
the read a pull request entry makes of a pull request's source issue for a no-op round (specs/scan-decision.md §SCAN-CLAUSE-PR):
one file and one `reads` entry per issue, written through the same path as `--add source-issue`.

    uv run --frozen python scripts/record_world.py pr-board --add pull-reviews

`--add pull-reviews` adds, for each recorded item, the reviews read (`gh api repos/<repo>/pulls/<n>/reviews?per_page=100`, one page), the read the
stamp repair makes before it dismisses a review (specs/scan-decision.md §SCAN-CLAUSE-PR): one answer file and one `reads` entry per item, written
through the same path as `--add source-comments` (`_add_reads`). The write `dismiss-review` is declared by `pr-board --add writes`.

    uv run --frozen python scripts/record_world.py pr-board --add pull-files <pr> [<pr> …]

`--add pull-files` adds, for each named pull request, the files read (`gh api repos/<repo>/pulls/<n>/files?per_page=100&page=<k>`)
from `<k>` 1 until a page holds fewer than 100 entries: one answer file and one `reads` entry per page, written through the
same path as `--add source-comments` (`_add_reads`).

    uv run --frozen python scripts/record_world.py goal-checkpoint --add head-checks <pr> [<pr> …]

`--add head-checks` adds, for each named pull request, the check runs read of its head (`gh api repos/<repo>/commits/<oid>/check-runs?per_page=100`),
`<oid>` the head sha of the world's recorded pull read (`api.pulls.<pr>.json`, `head.sha`): one answer file and one `reads` entry per pull
request, written through the same path as `--add source-comments` (`_add_reads`).

    uv run --frozen python scripts/record_world.py goal-checkpoint --add head-status <pr> [<pr> …]

`--add head-status` adds, for each named pull request, the status read of its head (`gh api repos/<repo>/commits/<oid>/status`), `<oid>` taken as
`--add head-checks` takes it: one answer file (`api.commits.<oid>.status.json`) and one `reads` entry per pull request (`_add_reads`).

    uv run --frozen python scripts/record_world.py remote-guard

`remote-guard` records the reads the structural hold makes for a repository other than the checkout's
(`scan_island.scan.holds.structural`): for each of `teststuffstash/agent-runtime` and `teststuffstash/openrouter-operator`,
the open issue list, the open pull request list and `.github/workflows/ci.yaml` through the contents API
(`gh api repos/<repo>/contents/.github/workflows/ci.yaml`). Each answer file is prefixed with its repository's name
(`agent-runtime.issue-list.json`); `provenance.yaml`'s `repo` is the first, `repos` both. It takes no item and declares no write.

    uv run --frozen python scripts/record_world.py closeout

`closeout` records the reads the `merged-closeout` entry (`scan_island.scan.clauses.merged_closeout`) makes: the closed issues of each lifecycle label
(`gh issue list --state closed --label agent/in-progress|agent/review --limit 30`, the old member's two reads), the open issues labelled
`agent/review`, the merged pull requests of `master` with their bodies (`--limit 200`, as the old member reads them) and the open pull requests with
their bodies. It declares no write. The closed lists are recorded whole, whatever their age: the entry's 21-day window is the entry's.

    uv run --frozen python scripts/record_world.py closeout --add goal-child <base> <pr> <child> <blocker>

`closeout --add goal-child` adds the reads of the goal-child leg of the `merged-closeout` entry: the open issues labelled `agent/in-progress` and
`agent/blocked` (`--limit 200`), the merged pull requests of the Goal's branch `<base>` (`--limit 100`, with `headRefName`), the comments of the merged
pull request `<pr>`, the events of the child `<child>` and the issue read of its blocker `<blocker>`; added as `--add base-ci` is.

    uv run --frozen python scripts/record_world.py issue-board --add goal-child <base> <child> <other> <pushed> <branch>

`issue-board --add goal-child` adds the reads of the `c4c5-redispatch` entry for an abandoned goal child (SCAN-CLAUSE-PHANTOM): the comments and the events of
`<child>`, the merged pull requests of the Goal's branch `<base>` (`--limit 100`, with `headRefName`), the origin branches of `<child>`, of `<other>` and of
`<pushed>` (`gh api repos/<repo>/git/matching-refs/heads/fix/issue-<n>-`) and the compare read of `<branch>` against `<base>`
(`gh api repos/<repo>/compare/<base>...<branch>`); added as `--add base-ci` is.

    uv run --frozen python scripts/record_world.py closeout --add issue-labels <issue> [<issue> …]

`closeout --add issue-labels` adds the labels read of each named issue (`gh api repos/<repo>/issues/<n>/labels`), the read the relabel stage
(SCAN-CLAUSE-PHANTOM) makes after its writes; added as `--add base-ci` is. Its three writes (`add-labels`, `remove-label`, `create-comment`) are declared by
`closeout --add writes`.

    uv run --frozen python scripts/record_world.py goal-checkpoint --add sub-issues <goal> [<goal> …]

`--add sub-issues` adds, for each named Goal, the sub-issues read (`gh api repos/<repo>/issues/<goal>/sub_issues`) the harvest stage makes to find
a Goal's `post-launch:` bucket: one answer file and one `reads` entry per Goal, written through the same path as `--add source-issue`.

    uv run --frozen python scripts/record_world.py pr-board --add marker-targets <marker> [<marker> …]

`--add marker-targets` adds the read each `blocked-on:` marker value of another repository names: for `issue=<owner>/<repo>#<n>`
the issue read, for `pr=<owner>/<repo>#<n>` the pull read. Each named repository's visibility is read first, as the world's
own repository's is; the answer file is prefixed with the repository's name (`agent-runtime.api.issues.181.json`).

    uv run --frozen python scripts/record_world.py pr-board --add dead-run <head-sha> <run-id>

`--add dead-run` adds the two reads of the updater's dead-run leg (SCAN-UPDATER-DEADRUN): the workflow runs of the head
(`gh api repos/<repo>/actions/runs?head_sha=<sha>&per_page=100`) and the jobs of the run
(`gh api repos/<repo>/actions/runs/<run-id>/jobs?per_page=100`), written as `--add base-ci` is. It also declares the leg's
two re-runs (`gh run rerun`, whole and `--failed`) as `gh` writes answered by an exit status, when the world lacks them.

    uv run --frozen python scripts/record_world.py pr-board --add pr-list-all

`--add pr-list-all` adds the one read of the repository's pull requests in every state
(`gh pr list --repo <repo> --state all --limit 100 --json number,headRefName,body,comments`) — the read the `ci-red` entry makes
to count the rounds over every pull request that names a source issue (specs/scan-decision.md §SCAN-CLAUSE-PR): `pr-list-all.json`.

    uv run --frozen python scripts/record_world.py pr-board --add pull-events <pr> [<pr> …]

`--add pull-events` adds, for each named pull request, the events read (`gh api repos/<repo>/issues/<n>/events?per_page=100`, one page)
the escalation makes to release a ruled `agent/arbitrate` (specs/scan-decision.md §SCAN-CLAUSE-PR): `api.issues.<n>.events@per_page=100.json`,
written through the same path as `--add source-comments` (`_add_reads`).

    uv run --frozen python scripts/record_world.py pr-board --add runs <pr>

`--add runs` adds, for the named pull request's recorded head `<oid>` (its entry of `pr-list.json`), the reads the `ci-red` entry's
fleet hold makes: the newest failed `ci` runs of the head (`gh run list --commit <oid> --workflow ci --status failure --json
databaseId,conclusion,createdAt,headSha,status`), the `ci` runs of the head of any status (the same read without `--status`, the
newest runs where the head has no failed one), `master`'s newest completed `ci` run (`gh run list --branch master --workflow ci
--status completed --limit 1 --json …`), and the jobs read (`gh run view <id> --json jobs`) of every run those lists answer.

A world's writes are never performed. The recorder only declares them in `provenance.yaml` and
extracts each one's response schemas from GitHub's published REST description (the
github/rest-api-description repo, at a named commit) into `schemas/`. The answers in `writes/` are
hand-written and are left untouched here; tests/test_world_writes.py validates them.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ISLAND = Path(__file__).resolve().parent.parent
WORLDS = ISLAND / "specs" / "worlds"
REPO = "teststuffstash/homelab"
DESCRIPTION_REPO = "github/rest-api-description"
# The OpenAPI 3.1 description for the REST API version gh talks when it names none (2022-11-28).
DESCRIPTION_FILE = "descriptions-next/api.github.com/api.github.com.2022-11-28.json"

# The `--json` field list the updater's `gh pr list` snapshot asks for (scan_island/updater.py).
BOARD_LIST_FIELDS = (
    "number,createdAt,mergeStateStatus,autoMergeRequest,reviewDecision,labels,headRefOid,"
    "latestReviews,baseRefName,reviews,author,headRefName"
)
# The `--json` field list of the scan's open-PR fetch (agents/coordinator-scan.sh `prsjson`) — what the (b) hold reads.
CHECKPOINT_LIST_FIELDS = "number,title,labels,reviewDecision,autoMergeRequest,mergeStateStatus,author,headRefName,body,baseRefName,headRefOid"


# The `--json` field lists of the scan pass's two open lists (scan_island/scan/snapshot.py reads both).
ISSUE_BOARD_ISSUE_FIELDS = "number,title,labels,body,createdAt,updatedAt,author"
ISSUE_BOARD_PR_FIELDS = (
    "number,createdAt,updatedAt,mergeStateStatus,autoMergeRequest,reviewDecision,labels,headRefOid,"
    "latestReviews,baseRefName,reviews,author,headRefName,body,statusCheckRollup"
)
ISSUE_LIST_LIMIT = 200


@dataclass(frozen=True)
class Write:
    """One write the world's surface issues: answered by hand-written files, never performed."""

    op: str
    method: str  # an HTTP method, or "gh" for a gh command that prints no JSON
    path: str  # REST path template (owner/repo filled), or the gh argv joined by spaces
    operation_id: str = ""  # the REST description's operationId ("" for a gh command)
    statuses: tuple[str, ...] = ()  # the answer statuses written by hand under writes/<op>.<status>.json
    after: str = ""  # for a read answered differently after a write: that write's op
    exit: int | None = None  # for a gh command: the exit status that is its answer


@dataclass
class Read:
    argv: list[str]
    file: str
    auth: str = "token"
    status: str = "ok"
    recorded_at: str = ""  # set only on a read added after the whole recording (--add)
    recorder_commit: str = ""


@dataclass
class Plan:
    reads: list[Read] = field(default_factory=list)
    writes: list[Write] = field(default_factory=list)


def file_for(argv: list[str]) -> str:
    """The answer file a read is stored in — derived from the argv, one file per read."""
    if argv[:2] == ["pr", "list"]:
        if "--head" in argv:  # the pull requests of one branch, in the state the argv names (`merged`: the file says so)
            merged = ".merged" if "--state" in argv and argv[argv.index("--state") + 1] == "merged" else ""
            return "pr-list.head." + argv[argv.index("--head") + 1].replace("/", ".") + merged + ".json"
        if "--base" in argv:  # the list of one state and one base: `pr-list.merged.master.json`
            return f"pr-list.{argv[argv.index('--state') + 1]}.{argv[argv.index('--base') + 1].replace('/', '.')}.json"
        return "pr-list-all.json" if "all" in argv else "pr-list.json"
    if argv[:2] == ["run", "list"]:
        where = f"commit.{argv[argv.index('--commit') + 1]}" if "--commit" in argv else f"branch.{argv[argv.index('--branch') + 1]}"
        status = f".status-{argv[argv.index('--status') + 1]}" if "--status" in argv else ""
        return f"run-list.{where}{status}.json"
    if argv[:2] == ["run", "view"]:
        return f"run-view-{argv[2]}.{argv[argv.index('--json') + 1]}.json"
    if argv[:2] == ["issue", "list"]:
        state = argv[argv.index("--state") + 1]
        if "--label" in argv:  # a list of one state and one label: `issue-list.closed.agent.review.json`
            return f"issue-list.{state}." + argv[argv.index("--label") + 1].replace("/", ".") + ".json"
        return "issue-list.all.json" if state == "all" else "issue-list.json"
    if argv[:2] == ["pr", "view"]:
        return f"pr-view-{argv[2]}.{argv[argv.index('--json') + 1]}.json"
    if argv[:2] == ["api", "graphql"]:
        # every graphql read has argv[1] == "graphql": the name carries a key of the arguments after it
        key = hashlib.sha1("\n".join(argv[2:]).encode()).hexdigest()[:12]
        return f"api.graphql.{key}.json"
    if argv[0] == "api":
        path = argv[1].removeprefix(f"repos/{REPO}/")
        prefix = ""
        if m := re.fullmatch(r"repos/[^/]+/([^/]+)/(.+)", path):  # another repository's read: its name first, as `remote-guard`'s files
            prefix, path = f"{m[1]}.", m[2]
        return prefix + "api." + path.replace("/", ".").replace("?", "@") + ".json"
    raise ValueError(f"no file rule for read: gh {' '.join(argv)}")


def _json(proc: subprocess.CompletedProcess[bytes], what: str) -> object:
    if proc.returncode:
        raise SystemExit(f"record_world: {what} failed: {proc.stderr.decode(errors='replace').strip()}")
    return json.loads(proc.stdout)


def gh(*argv: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["gh", *argv], capture_output=True, check=False)


def pull_commits_read(n: str) -> list[str]:
    """The read that carries each commit's `parents` (glossary.md merge commit); costs no GraphQL."""
    return ["api", f"repos/{REPO}/pulls/{n}/commits?per_page=100"]


def plan_pr_handoff(prs: list[str]) -> Plan:
    """One pull request as the major handoff reads it: the PR view, the issue labels, the REST pull."""
    if len(prs) != 1:
        raise SystemExit("record_world: pr-handoff records exactly one pull request")
    n = prs[0]
    reads = [
        ["pr", "view", n, "--repo", REPO, "--json", "state,labels,reviews,commits"],
        pull_commits_read(n),
        ["api", f"repos/{REPO}/issues/{n}/labels"],
        ["api", f"repos/{REPO}/pulls/{n}"],
    ]
    base = f"repos/{REPO}/issues/{{issue_number}}/labels"
    writes = [
        Write("add-labels", "POST", base, "issues/add-labels", ("200",)),
        Write("remove-label", "DELETE", base + "/{name}", "issues/remove-label", ("200", "404")),
        Write("pr-merge-auto", "gh", f"pr merge {{pull_number}} --repo {REPO} --auto --squash", exit=0),
        Write("get-pull-after-arm", "GET", f"repos/{REPO}/pulls/{{pull_number}}", "pulls/get", ("200",), after="pr-merge-auto"),
    ]
    return Plan([Read(r, file_for(r)) for r in reads], writes)


def plan_pr_board(prs: list[str]) -> Plan:
    """The open-PR snapshot as the updater reads it, plus the per-PR reads for the named PRs."""
    if not prs:
        raise SystemExit("record_world: pr-board needs the pull requests whose per-PR reads to record")
    snapshot = ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json", BOARD_LIST_FIELDS]
    return Plan(
        [Read(snapshot, file_for(snapshot))],
        [
            Write("update-branch", "PUT", f"repos/{REPO}/pulls/{{pull_number}}/update-branch", "pulls/update-branch", ("202", "422")),
            Write("create-label", "POST", f"repos/{REPO}/labels", "issues/create-label", ("201", "422")),
            Write("add-labels", "POST", f"repos/{REPO}/issues/{{issue_number}}/labels", "issues/add-labels", ("200",)),
            Write("remove-label", "DELETE", f"repos/{REPO}/issues/{{issue_number}}/labels/{{name}}", "issues/remove-label", ("200", "404")),
            Write("update-pull", "PATCH", f"repos/{REPO}/pulls/{{pull_number}}", "pulls/update", ("200",)),
            DELETE_COMMENT,
        ],
    )


def plan_pr_merges(prs: list[str]) -> Plan:
    """The commits of one pull request as the PR view and the pull-commits read list them. Declares no write."""
    if len(prs) != 1:
        raise SystemExit("record_world: pr-merges records exactly one pull request")
    n = prs[0]
    reads = [["pr", "view", n, "--repo", REPO, "--json", "commits"], pull_commits_read(n)]
    return Plan([Read(r, file_for(r)) for r in reads], [])


def base_ci_read() -> list[str]:
    """The read of the check runs at the head of the base branch `master` (`heads/<branch>` is a ref the REST read takes)."""
    return ["api", f"repos/{REPO}/commits/heads/master/check-runs?per_page=100"]


def branch_rules_read() -> list[str]:
    """The read of the rules that apply to the default branch `master` (answers 200 without a token)."""
    return ["api", f"repos/{REPO}/rules/branches/master"]


LAST_EDITED_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number lastEditedAt}}}"
)


def last_edited_read(n: str) -> list[str]:
    """The read of one pull request's body edit time (`lastEditedAt`; `null` for a body never edited)."""
    owner, name = REPO.split("/")
    return ["api", "graphql", "-f", f"query={LAST_EDITED_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={n}"]


BODY_EDITS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number userContentEdits(first:100){nodes{editedAt}}}}}"
)


def body_edits_read(n: str) -> list[str]:
    """The read of the times of one pull request's body edits (`userContentEdits`, the 100 newest; its creation is an entry)."""
    owner, name = REPO.split("/")
    return ["api", "graphql", "-f", f"query={BODY_EDITS_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={n}"]


def issue_comments_read(n: str) -> list[str]:
    return ["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"]


# The delete of a `state-fp` marker comment the launch entry takes back (specs/dispatch.md §SCAN-DISPATCH-ATOMIC).
DELETE_COMMENT = Write("delete-comment", "DELETE", f"repos/{REPO}/issues/comments/{{comment_id}}", "issues/delete-comment", ("204",))


def schema_statuses(w: Write) -> list[str]:
    """The statuses whose answer has a schema: a 204 has no content, so no file under `schemas/` or `writes/`."""
    return [s for s in w.statuses if s != "204"]


# The write declarations `--add writes` appends to an already recorded world (same declarations as goal-checkpoint / pr-handoff).
ADDED_WRITES = {
    "goal-tree": [
        Write("create-comment", "POST", f"repos/{REPO}/issues/{{issue_number}}/comments", "issues/create-comment", ("201", "403")),
        Write("add-labels", "POST", f"repos/{REPO}/issues/{{issue_number}}/labels", "issues/add-labels", ("200",)),
        Write("update-issue", "PATCH", f"repos/{REPO}/issues/{{issue_number}}", "issues/update", ("200", "403")),
    ],
    "goal-checkpoint": [
        Write("create-issue", "POST", f"repos/{REPO}/issues", "issues/create", ("201",)),
        Write("add-sub-issue", "POST", f"repos/{REPO}/issues/{{issue_number}}/sub_issues", "issues/add-sub-issue", ("201", "403")),
        DELETE_COMMENT,
    ],
    "closeout": [  # the relabel stage (SCAN-CLAUSE-PHANTOM): add the new label, remove the old ones, comment once the labels read proves the end state
        Write("add-labels", "POST", f"repos/{REPO}/issues/{{issue_number}}/labels", "issues/add-labels", ("200",)),
        Write("remove-label", "DELETE", f"repos/{REPO}/issues/{{issue_number}}/labels/{{name}}", "issues/remove-label", ("200", "404")),
        Write("create-comment", "POST", f"repos/{REPO}/issues/{{issue_number}}/comments", "issues/create-comment", ("201", "403")),
    ],
    "pr-board": [
        Write("create-comment", "POST", f"repos/{REPO}/issues/{{issue_number}}/comments", "issues/create-comment", ("201", "403")),
        Write("pr-merge-auto", "gh", f"pr merge {{pull_number}} --repo {REPO} --auto --squash", exit=0),
        Write("update-comment", "PATCH", f"repos/{REPO}/issues/comments/{{comment_id}}", "issues/update-comment", ("200",)),
        DELETE_COMMENT,
        Write("dismiss-review", "PUT", f"repos/{REPO}/pulls/{{pull_number}}/reviews/{{review_id}}/dismissals", "pulls/dismiss-review", ("200", "422")),
    ],
}


def board_per_pr(n: str, oid: str) -> list[list[str]]:
    return [
        ["pr", "view", n, "--repo", REPO, "--json", "commits"],
        ["pr", "view", n, "--repo", REPO, "--json", "commits,reviews"],
        pull_commits_read(n),
        ["api", f"repos/{REPO}/commits/{oid}/check-runs?per_page=100"],
        ["api", f"repos/{REPO}/commits/{oid}/status"],
        ["api", f"repos/{REPO}/pulls/{n}"],
    ]


def plan_goal_checkpoint(prs: list[str]) -> Plan:
    """A Goal and its assembly pull request as the checkpoint (b) hold reads them. Items: [goal, assembly-pr]."""
    if len(prs) != 2:
        raise SystemExit("record_world: goal-checkpoint records <goal> <assembly-pr>")
    goal, pr = prs
    open_list = ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json", CHECKPOINT_LIST_FIELDS]
    reads = [
        ["api", f"repos/{REPO}/issues/{goal}"],
        ["api", f"repos/{REPO}/issues/{goal}/comments?per_page=100"],
        open_list,
        ["api", f"repos/{REPO}/pulls/{pr}"],
        ["pr", "view", pr, "--repo", REPO, "--json", "commits,reviews,statusCheckRollup"],
        ["api", f"repos/{REPO}/issues/{pr}/comments?per_page=100"],
    ]
    writes = [Write("create-comment", "POST", f"repos/{REPO}/issues/{{issue_number}}/comments", "issues/create-comment", ("201", "403")), DELETE_COMMENT]
    return Plan([Read(r, file_for(r)) for r in reads], writes)


def plan_issue_board(items: list[str]) -> Plan:
    """The open issue list and open PR list as the scan pass reads them, plus the comments and events of the named issues. Declares no write."""
    if not items:
        raise SystemExit("record_world: issue-board needs the issues whose comments and events to record")
    reads = [
        ["issue", "list", "--repo", REPO, "--state", "open", "--limit", str(ISSUE_LIST_LIMIT), "--json", ISSUE_BOARD_ISSUE_FIELDS],
        ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json", ISSUE_BOARD_PR_FIELDS],
    ]
    for n in items:
        reads += [["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"], ["api", f"repos/{REPO}/issues/{n}/events?per_page=100"]]
    return Plan([Read(r, file_for(r)) for r in reads], [])


# The `--json` field list of the Goal's tree read (the old member's `kidsall`, agents/coordinator-scan.sh), and its limit.
GOAL_TREE_FIELDS = "number,title,state,closedAt,parent,labels"
GOAL_TREE_LIMIT = 300


def plan_goal_tree(items: list[str]) -> Plan:
    """An open pre-launch Goal as the goal entry reads it: the open issue list, the tree read (every issue in every state), the
    Goal's issue read and comments, the open pull request list, and for one `theme:` member the theme's issue read and the
    pull requests of its branch in every state. Items: [goal, theme member, theme branch]. Declares no write."""
    if len(items) != 3:
        raise SystemExit("record_world: goal-tree records <goal> <theme-member> <theme-branch>")
    goal, theme, branch = items
    reads = [
        ["issue", "list", "--repo", REPO, "--state", "open", "--limit", str(ISSUE_LIST_LIMIT), "--json", ISSUE_BOARD_ISSUE_FIELDS],
        ["issue", "list", "--repo", REPO, "--state", "all", "--limit", str(GOAL_TREE_LIMIT), "--json", GOAL_TREE_FIELDS],
        ["api", f"repos/{REPO}/issues/{goal}"],
        ["api", f"repos/{REPO}/issues/{goal}/comments?per_page=100"],
        ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json", CHECKPOINT_LIST_FIELDS],
        ["api", f"repos/{REPO}/issues/{theme}"],
        ["pr", "list", "--repo", REPO, "--head", branch, "--state", "all", "--json", "number"],
    ]
    return Plan([Read(r, file_for(r)) for r in reads], [])


# The `--json` field lists of the `merged-closeout` entry's reads (scan_island/scan/clauses/merged_closeout.py).
CLOSEOUT_CLOSED_FIELDS = "number,title,labels,updatedAt,body"
CLOSEOUT_OPEN_FIELDS = "number,title,labels,updatedAt,body"
CLOSEOUT_MERGED_FIELDS = "number,body,baseRefName,mergedAt"
CLOSEOUT_PR_LIMIT = 200


def plan_closeout(items: list[str]) -> Plan:
    """The reads of the `merged-closeout` entry. Takes no item; declares no write."""
    if items:
        raise SystemExit("record_world: closeout takes no item")
    reads = [
        ["issue", "list", "--repo", REPO, "--state", "closed", "--label", "agent/in-progress", "--limit", "30", "--json", CLOSEOUT_CLOSED_FIELDS],
        ["issue", "list", "--repo", REPO, "--state", "closed", "--label", "agent/review", "--limit", "30", "--json", CLOSEOUT_CLOSED_FIELDS],
        ["issue", "list", "--repo", REPO, "--state", "open", "--label", "agent/review", "--limit", str(ISSUE_LIST_LIMIT), "--json", CLOSEOUT_OPEN_FIELDS],
        ["pr", "list", "--repo", REPO, "--state", "merged", "--base", "master", "--limit", str(CLOSEOUT_PR_LIMIT), "--json", CLOSEOUT_MERGED_FIELDS],
        ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json", "number,body"],
    ]
    return Plan([Read(r, file_for(r)) for r in reads], [])


# `remote-guard`: the structural hold's reads of another repository (scan_island.scan.holds.structural) — for each of two public
# repositories, the open issue list, the open pull request list (the pass's snapshot) and `ci.yaml` through the contents API.
REMOTE_GUARD_REPOS = ("teststuffstash/agent-runtime", "teststuffstash/openrouter-operator")
REMOTE_CI = ".github/workflows/ci.yaml"


def plan_remote_guard(items: list[str]) -> Plan:
    """The reads of the structural hold for two other repositories; each answer file is prefixed with its repository's name. Takes no item; declares no write."""
    if items:
        raise SystemExit("record_world: remote-guard takes no item")
    reads = []
    for repo in REMOTE_GUARD_REPOS:
        name = repo.split("/")[1]
        reads += [
            Read(["issue", "list", "--repo", repo, "--state", "open", "--limit", str(ISSUE_LIST_LIMIT), "--json", ISSUE_BOARD_ISSUE_FIELDS], f"{name}.issue-list.json"),
            Read(["pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", ISSUE_BOARD_PR_FIELDS], f"{name}.pr-list.json"),
            Read(["api", f"repos/{repo}/contents/{REMOTE_CI}"], f"{name}.ci.yaml.json"),
        ]
    return Plan(reads, [])


PLANS = {"remote-guard": plan_remote_guard, "closeout": plan_closeout, "goal-tree": plan_goal_tree, "issue-board": plan_issue_board, "pr-handoff": plan_pr_handoff, "pr-board": plan_pr_board, "pr-merges": plan_pr_merges, "goal-checkpoint": plan_goal_checkpoint}


def refuse_private(repo: str) -> str:
    """Read the repo's visibility first; a repo GitHub reports as private ends the recording."""
    meta = _json(gh("api", f"repos/{repo}"), f"the visibility read of {repo}")
    if not isinstance(meta, dict) or "private" not in meta:
        raise SystemExit(f"record_world: the visibility read of {repo} carries no `private` field — refusing")
    if meta["private"] is not False:
        raise SystemExit(f"record_world: {repo} is private — a recorded world is recorded from public repos only")
    return str(meta.get("visibility", "public"))


def unauthenticated(path: str) -> bytes:
    req = urllib.request.Request(f"https://api.github.com/{path}", headers={"Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 — a fixed https host
        return resp.read()


def perform(read: Read) -> bytes:
    proc = gh(*read.argv)
    if proc.returncode == 0:
        return proc.stdout
    err = proc.stderr.decode(errors="replace")
    if read.argv[0] == "api" and "(HTTP 403)" in err:
        read.auth = "none"
        try:
            return unauthenticated(read.argv[1])
        except urllib.error.URLError as e:
            raise SystemExit(f"record_world: gh {' '.join(read.argv)} answered 403 and the unauthenticated read failed: {e}") from e
    raise SystemExit(f"record_world: gh {' '.join(read.argv)} failed: {err.strip()}")


# --- the REST description: response schemas for the world's writes -------------------------------

_REF = re.compile(r"^#/components/(schemas|responses)/(.+)$")


def description_head() -> str:
    proc = gh("api", f"repos/{DESCRIPTION_REPO}/commits/main", "--jq", ".sha")
    sha = proc.stdout.decode().strip()
    if proc.returncode or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit(f"record_world: could not read {DESCRIPTION_REPO}'s head: {proc.stderr.decode(errors='replace').strip()}")
    return sha


def description(commit: str) -> dict:
    url = f"https://raw.githubusercontent.com/{DESCRIPTION_REPO}/{commit}/{DESCRIPTION_FILE}"
    with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310 — a fixed https host
        return json.load(resp)


def _operation(desc: dict, operation_id: str) -> dict:
    for item in desc["paths"].values():
        for op in item.values():
            if isinstance(op, dict) and op.get("operationId") == operation_id:
                return op
    raise SystemExit(f"record_world: operationId {operation_id} not in the REST description")


def _response_schema(desc: dict, response: dict) -> dict:
    ref = response.get("$ref")
    if ref:
        m = _REF.match(ref)
        if not m or m.group(1) != "responses":
            raise SystemExit(f"record_world: unexpected response ref {ref}")
        response = desc["components"]["responses"][m.group(2)]
    return response["content"]["application/json"]["schema"]


def _nullable_ref(node: object) -> int:
    """NULLABLE_REF: the 3.1 description renders a nullable `$ref` (OpenAPI 3.0 `nullable` + `allOf`) as
    `{"allOf": [<ref>], "type": ["null"]}`, which no value satisfies — not even the `null` GitHub sends
    (a label's `archived_by`). Each such node is read as its own description says: the ref, or null.
    The one correction the extraction makes; every node it touches is counted in the schema's `$comment`."""
    count = 0
    if isinstance(node, dict):
        if node.get("type") == ["null"] and isinstance(node.get("allOf"), list):
            node["anyOf"] = [*node.pop("allOf"), {"type": "null"}]
            del node["type"]
            count += 1
        for v in node.values():
            count += _nullable_ref(v)
    elif isinstance(node, list):
        for v in node:
            count += _nullable_ref(v)
    return count


def schema_for(desc: dict, operation_id: str, status: str) -> dict:
    """The response schema of one operation and status, its component refs bundled under `$defs`."""
    op = _operation(desc, operation_id)
    if status not in op["responses"]:
        raise SystemExit(f"record_world: {operation_id} documents no {status} response")
    root = json.loads(json.dumps(_response_schema(desc, op["responses"][status])))
    defs: dict[str, dict] = {}

    def rewrite(node: object) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                m = _REF.match(ref)
                if not m or m.group(1) != "schemas":
                    raise SystemExit(f"record_world: unexpected schema ref {ref}")
                name = m.group(2)
                node["$ref"] = f"#/$defs/{name}"
                if name not in defs:
                    defs[name] = json.loads(json.dumps(desc["components"]["schemas"][name]))
                    rewrite(defs[name])
            for v in node.values():
                rewrite(v)
        elif isinstance(node, list):
            for v in node:
                rewrite(v)

    rewrite(root)
    fixed = sum(_nullable_ref(n) for n in (root, *defs.values()))
    note = f"; {fixed} `allOf` + `type: [null]` node(s) read as `anyOf [<ref>, null]` (NULLABLE_REF)" if fixed else ""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$comment": f"{operation_id} {status} — extracted from {DESCRIPTION_REPO}@{{commit}} {DESCRIPTION_FILE}{note}",
        **root,
        **({"$defs": dict(sorted(defs.items()))} if defs else {}),
    }


# --- provenance.yaml: block YAML whose every value is a JSON scalar or flow list ------------------


def _y(v: object) -> str:
    return json.dumps(v, ensure_ascii=False)


def read_lines(r: Read) -> list[str]:
    lines = [f"  - argv: {_y(r.argv)}", f"    file: {_y(r.file)}", f"    auth: {_y(r.auth)}"]
    if r.recorded_at:
        lines += [f"    recorded_at: {_y(r.recorded_at)}", f"    recorder_commit: {_y(r.recorder_commit)}"]
    return lines


def provenance_text(meta: dict, reads: list[Read], writes: list[Write]) -> str:
    out = [
        "# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).",
        *(f"{k}: {_y(v)}" for k, v in meta.items()),
        "reads:",
    ]
    for r in reads:
        out += read_lines(r)
    out.append("writes:")
    for w in writes:
        out += write_lines(w)
    return "\n".join(out) + "\n"


def write_lines(w: Write) -> list[str]:
    out = [f"  - op: {_y(w.op)}", f"    method: {_y(w.method)}", f"    path: {_y(w.path)}"]
    if w.operation_id:
        out.append(f"    operation_id: {_y(w.operation_id)}")
    if w.statuses:
        out.append(f"    statuses: {_y(list(w.statuses))}")
    if w.after:
        out.append(f"    after: {_y(w.after)}")
    if w.exit is not None:
        out.append(f"    exit: {_y(w.exit)}")
    return out


def recorder_commit() -> str:
    """HEAD of the recorder's checkout; `-dirty` when the recorder itself has uncommitted changes."""
    me = Path(__file__).resolve()
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ISLAND, check=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", str(me)], capture_output=True, text=True, cwd=ISLAND, check=True)
    return head + ("-dirty" if dirty.stdout.strip() else "")


def add_pull_commits(args: argparse.Namespace) -> int:
    """`--add pull-commits`: the pull-commits read for each recorded item; nothing already recorded is read again."""
    if args.prs:  # named pull requests, as `--add pull-files` takes them
        return _add_reads(args, "pull-commits", lambda _items: [pull_commits_read(str(n)) for n in args.prs])
    world = Path(args.out) / args.world
    prov_path = world / "provenance.yaml"
    if not prov_path.is_file():
        raise SystemExit(f"record_world: {args.world} is not recorded — nothing to add to")
    text = prov_path.read_text("utf-8")
    items = _recorded_items(text)
    refuse_private(REPO)  # before any other read
    commit = recorder_commit()
    reads = [Read(pull_commits_read(str(n)), "") for n in items]
    for r in reads:
        r.file = file_for(r.argv)
        if (world / r.file).exists() or f"file: {_y(r.file)}" in text:
            raise SystemExit(f"record_world: {args.world} already holds {r.file}")
    answers: list[bytes] = []  # every read first: a failing read leaves the world untouched
    for r in reads:
        answers.append(perform(r))
        r.recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        r.recorder_commit = commit
    for r, body in zip(reads, answers, strict=True):
        (world / r.file).write_bytes(body)
    lines = text.split("\n")
    at = lines.index("writes:")  # the reads list ends where the writes list begins
    added = [line for r in reads for line in read_lines(r)]
    prov_path.write_text("\n".join([*lines[:at], *added, *lines[at:]]), "utf-8")
    print(f"record_world: {args.world} — {len(reads)} read(s) added → {world}")
    return 0


def _add_reads(args: argparse.Namespace, label: str, make: Callable, follow: Callable | None = None) -> int:
    """Add reads to a recorded world: the visibility read first, then each new read once; nothing recorded is read again.

    `follow(read, answer)`, when given, returns the argvs of the reads that answer calls for next (a paged read's next page)."""
    world = Path(args.out) / args.world
    prov_path = world / "provenance.yaml"
    if not prov_path.is_file():
        raise SystemExit(f"record_world: {args.world} is not recorded — nothing to add to")
    text = prov_path.read_text("utf-8")
    refuse_private(REPO)  # before any other read
    commit = recorder_commit()
    names: set[str] = set()

    def prepare(argv: list[str]) -> Read:
        r = Read(argv, "")
        r.file = file_for(r.argv)
        if (world / r.file).exists() or f"file: {_y(r.file)}" in text:
            raise SystemExit(f"record_world: {args.world} already holds {r.file}")
        if r.file in names:
            raise SystemExit(f"record_world: this run would write {r.file} twice")
        names.add(r.file)
        return r

    reads = [prepare(argv) for argv in make(_recorded_items(text))]
    answers: list[bytes] = []  # every read first: a failing read leaves the world untouched
    while len(answers) < len(reads):
        r = reads[len(answers)]
        body = perform(r)
        answers.append(body)
        r.recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        r.recorder_commit = commit
        if follow:
            reads.extend(prepare(argv) for argv in follow(r, body))
    for r, body in zip(reads, answers, strict=True):
        (world / r.file).write_bytes(body)
    lines = text.split("\n")
    at = lines.index("writes:")
    prov_path.write_text("\n".join([*lines[:at], *[line for r in reads for line in read_lines(r)], *lines[at:]]), "utf-8")
    print(f"record_world: {args.world} — {len(reads)} read(s) added ({label}) → {world}")
    return 0


def add_base_ci(args: argparse.Namespace) -> int:
    """`--add base-ci`: the one read of `master`'s head check runs; nothing already recorded is read again."""
    if args.prs:
        raise SystemExit("record_world: --add base-ci takes no pull request: it reads master's head")
    return _add_reads(args, "base-ci", lambda items: [base_ci_read()])


def add_branch_rules(args: argparse.Namespace) -> int:
    """`--add branch-rules`: the one read of the default branch's rules."""
    if args.prs:
        raise SystemExit("record_world: --add branch-rules takes no pull request: it reads master's rules")
    return _add_reads(args, "branch-rules", lambda items: [branch_rules_read()])


def add_issue_comments(args: argparse.Namespace) -> int:
    """`--add issue-comments [<pr> …]`: the comments read for each recorded item, or for each pull request named (an open pull request the world lists but did not record as an item)."""
    return _add_reads(args, "issue-comments", lambda items: [issue_comments_read(str(n)) for n in (args.prs or items)])


def add_issue_labels(args: argparse.Namespace) -> int:
    """`--add issue-labels <issue> …`: the labels read (`gh api repos/<repo>/issues/<n>/labels`) of each named issue (the relabel stage's read after its writes)."""
    if not args.prs:
        raise SystemExit("record_world: --add issue-labels names the issues whose labels to record")
    return _add_reads(args, "issue-labels", lambda _items: [["api", f"repos/{REPO}/issues/{n}/labels"] for n in args.prs])


def add_last_edited(args: argparse.Namespace) -> int:
    """`--add last-edited`: the body-edit-time read (`gh api graphql`) for each recorded item."""
    if args.prs:  # named pull requests, as `--add pull-files` takes them
        return _add_reads(args, "last-edited", lambda _items: [last_edited_read(str(n)) for n in args.prs])
    return _add_reads(args, "last-edited", lambda items: [last_edited_read(str(n)) for n in items])


def add_body_edits(args: argparse.Namespace) -> int:
    """`--add body-edits`: the body-edit-times read (`gh api graphql`) for each recorded item."""
    if args.prs:
        raise SystemExit("record_world: --add body-edits takes no pull request: it reads the world's recorded items")
    return _add_reads(args, "body-edits", lambda items: [body_edits_read(str(n)) for n in items])


def add_writes(args: argparse.Namespace) -> int:
    """`--add writes`: no read; declare the writes the world lacks and extract their schemas at the named description commit."""
    if args.prs:
        raise SystemExit("record_world: --add writes takes no pull request")
    world = Path(args.out) / args.world
    prov_path = world / "provenance.yaml"
    if not prov_path.is_file():
        raise SystemExit(f"record_world: {args.world} is not recorded — nothing to add to")
    if args.world not in ADDED_WRITES:
        raise SystemExit(f"record_world: no write declarations to add to {args.world}")
    text = prov_path.read_text("utf-8")
    m = re.search(r'^rest_description: (\{.*\})$', text, re.M)
    if m:
        desc_commit = json.loads(m.group(1))["commit"]
    else:  # a world recorded without a write (`goal-tree`): the description commit is named now, `--rest-description` or the head
        desc_commit = args.rest_description or description_head()
        line = "rest_description: " + json.dumps({"repo": DESCRIPTION_REPO, "commit": desc_commit, "file": DESCRIPTION_FILE})
        text = re.sub(r"^(recorder_commit: .*)$", lambda mm: mm.group(1) + "\n" + line, text, count=1, flags=re.M)
        (world / "schemas").mkdir(exist_ok=True)
        (world / "writes").mkdir(exist_ok=True)
    have = set(re.findall(r'^  - op: "([^"]+)"$', text, re.M))
    new = [w for w in ADDED_WRITES[args.world] if w.op not in have]
    if not new:
        raise SystemExit(f"record_world: {args.world} already declares every write of this addition")
    if args.description_file:
        desc = json.loads(Path(args.description_file).read_text("utf-8"))
    else:
        desc = description(desc_commit)
    schemas = {}
    for w in new:
        for status in schema_statuses(w):
            schema = schema_for(desc, w.operation_id, status)
            schema["$comment"] = schema["$comment"].replace("{commit}", desc_commit)
            schemas[f"{w.op}.{status}.json"] = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    for name, body in schemas.items():
        (world / "schemas" / name).write_text(body)
    body = text if text.endswith("\n") else text + "\n"
    prov_path.write_text(body + "\n".join(line for w in new for line in write_lines(w)) + "\n", "utf-8")
    print(f"record_world: {args.world} — {len(new)} write(s) declared, {len(schemas)} schema(s) → {world}")
    return 0


def issue_reads(n: str) -> list[list[str]]:
    """The issue read (`parent_issue_url`, `issue_dependencies_summary`) and the dependency read of one issue."""
    return [["api", f"repos/{REPO}/issues/{n}"], ["api", f"repos/{REPO}/issues/{n}/dependencies/blocked_by?per_page=100"]]


def add_issue_reads(args: argparse.Namespace) -> int:
    """`--add issue-reads <issue> …`: the issue read and the dependency read of each named issue; nothing recorded is read again."""
    if not args.prs:
        raise SystemExit("record_world: --add issue-reads names the issues whose reads to record")
    world = Path(args.out) / args.world
    prov_path = world / "provenance.yaml"
    if not prov_path.is_file():
        raise SystemExit(f"record_world: {args.world} is not recorded — nothing to add to")
    text = prov_path.read_text("utf-8")
    refuse_private(REPO)  # before any other read
    commit = recorder_commit()
    reads = [Read(argv, "") for n in args.prs for argv in issue_reads(n)]
    for r in reads:
        r.file = file_for(r.argv)
        if (world / r.file).exists() or f"file: {_y(r.file)}" in text:
            raise SystemExit(f"record_world: {args.world} already holds {r.file}")
    answers: list[bytes] = []  # every read first: a failing read leaves the world untouched
    for r in reads:
        answers.append(perform(r))
        r.recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        r.recorder_commit = commit
        if r.argv[1].endswith("/dependencies/blocked_by?per_page=100") and json.loads(answers[-1]) == []:
            raise SystemExit(f"record_world: {r.argv[1]} answers an empty list — a row has no blocker to copy; nothing recorded")
    for r, body in zip(reads, answers, strict=True):
        (world / r.file).write_bytes(body)
    lines = text.split("\n")
    at = lines.index("writes:")
    added = [line for r in reads for line in read_lines(r)]
    prov_path.write_text("\n".join([*lines[:at], *added, *lines[at:]]), "utf-8")
    print(f"record_world: {args.world} — {len(reads)} read(s) added → {world}")
    return 0


def add_source_issue(args: argparse.Namespace) -> int:
    """`--add source-issue <issue> …`: the issue read of each named issue, and no other read of it."""
    if not args.prs:
        raise SystemExit("record_world: --add source-issue names the issues whose issue read to record")
    return _add_reads(args, "source-issue", lambda _items: [issue_reads(n)[0] for n in args.prs])


def add_source_comments(args: argparse.Namespace) -> int:
    """`--add source-comments <issue> …`: the comments read of each named issue, and no other read of it."""
    if not args.prs:
        raise SystemExit("record_world: --add source-comments names the issues whose comments read to record")
    return _add_reads(args, "source-comments", lambda _items: [issue_comments_read(n) for n in args.prs])


MARKER_TARGET = re.compile(r"(issue|pr)=([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#([0-9]+)")


def add_marker_targets(args: argparse.Namespace) -> int:
    """`--add marker-targets <marker> …`: for each `issue=<owner>/<repo>#<n>` the issue read and for each `pr=<owner>/<repo>#<n>` the pull read."""
    named = [MARKER_TARGET.fullmatch(value) for value in args.prs]
    if not named or not all(named):
        raise SystemExit("record_world: --add marker-targets names `issue=<owner>/<repo>#<n>` and `pr=<owner>/<repo>#<n>` values")
    for repo in sorted({m[2] for m in named}):
        refuse_private(repo)
    reads = [["api", f"repos/{m[2]}/{'issues' if m[1] == 'issue' else 'pulls'}/{m[3]}"] for m in named]
    return _add_reads(args, "marker-targets", lambda _items: reads)


def sub_issues_read(n: str) -> list[str]:
    return ["api", f"repos/{REPO}/issues/{n}/sub_issues"]


def add_sub_issues(args: argparse.Namespace) -> int:
    """`--add sub-issues <goal> …`: the sub-issues read of each named Goal, and no other read of it."""
    if not args.prs:
        raise SystemExit("record_world: --add sub-issues names the Goals whose sub-issues read to record")
    return _add_reads(args, "sub-issues", lambda _items: [sub_issues_read(n) for n in args.prs])


PAGE = 100


def tree_sub_issues_read(n: str) -> list[str]:
    return ["api", f"repos/{REPO}/issues/{n}/sub_issues?per_page={PAGE}"]


def add_tree_sub_issues(args: argparse.Namespace) -> int:
    """`goal-tree --add tree-sub-issues <issue> …`: the sub-issues read of each named issue as the goal entry makes it for a validated Goal's tree (`?per_page=100`, one page)."""
    if not args.prs:
        raise SystemExit("record_world: --add tree-sub-issues names the issues whose sub-issues read to record")
    return _add_reads(args, "tree-sub-issues", lambda _items: [tree_sub_issues_read(n) for n in args.prs])


def pull_files_read(n: str, page: int) -> list[str]:
    return ["api", f"repos/{REPO}/pulls/{n}/files?per_page={PAGE}&page={page}"]


def add_pull_files(args: argparse.Namespace) -> int:
    """`--add pull-files <pr> …`: the files read of each named pull request, page by page until a page holds fewer than 100 entries."""
    if not args.prs:
        raise SystemExit("record_world: --add pull-files names the pull requests whose files read to record")

    def follow(read: Read, body: bytes) -> list[list[str]]:
        n, page = re.fullmatch(rf"api repos/.*?/pulls/(\d+)/files\?per_page={PAGE}&page=(\d+)", " ".join(read.argv)).groups()
        entries = json.loads(body)
        return [pull_files_read(n, int(page) + 1)] if len(entries) >= PAGE else []

    return _add_reads(args, "pull-files", lambda _items: [pull_files_read(str(n), 1) for n in args.prs], follow)


def add_head_checks(args: argparse.Namespace) -> int:
    """`--add head-checks <pr> …`: the check runs read of the head of each named pull request, the head taken from the world's recorded pull read."""
    if not args.prs:
        raise SystemExit("record_world: --add head-checks names the pull requests whose head check runs to record")

    def make(_items: list[int]) -> list[list[str]]:
        reads = []
        for n in args.prs:
            pulled = Path(args.out) / args.world / f"api.pulls.{n}.json"
            if not pulled.is_file():
                raise SystemExit(f"record_world: {args.world} holds no pull read of #{n} ({pulled.name}) — the head is not known")
            reads.append(["api", f"repos/{REPO}/commits/{json.loads(pulled.read_text('utf-8'))['head']['sha']}/check-runs?per_page=100"])
        return reads

    return _add_reads(args, "head-checks", make)


def add_head_status(args: argparse.Namespace) -> int:
    """`--add head-status <pr> …`: the status read of the head of each named pull request, the head taken from the world's recorded pull read."""
    if not args.prs:
        raise SystemExit("record_world: --add head-status names the pull requests whose head status to record")

    def make(_items: list[int]) -> list[list[str]]:
        reads = []
        for n in args.prs:
            pulled = Path(args.out) / args.world / f"api.pulls.{n}.json"
            if not pulled.is_file():
                raise SystemExit(f"record_world: {args.world} holds no pull read of #{n} ({pulled.name}) — the head is not known")
            reads.append(["api", f"repos/{REPO}/commits/{json.loads(pulled.read_text('utf-8'))['head']['sha']}/status"])
        return reads

    return _add_reads(args, "head-status", make)


CLOSEOUT_GOAL_FIELDS = "number,body,baseRefName,headRefName,mergedAt"


def add_goal_child(args: argparse.Namespace) -> int:
    """`--add goal-child`: by world, `closeout`'s goal-child leg or `issue-board`'s abandoned goal child."""
    return add_issue_board_goal_child(args) if args.world == "issue-board" else add_closeout_goal(args)


def add_closeout_goal(args: argparse.Namespace) -> int:
    """`closeout --add goal-child <base> <pr> <child> <blocker>`: the reads of the goal-child leg of `merged-closeout` — the open issues labelled
    `agent/in-progress` and `agent/blocked`, the merged pull requests of the Goal's branch `<base>` (`--limit 100`), the comments of the merged
    pull request `<pr>`, the events of the child `<child>` and the issue read of its blocker `<blocker>`."""
    if args.world != "closeout" or len(args.prs) != 4:
        raise SystemExit("record_world: --add goal-child is `closeout --add goal-child <base> <pr> <child> <blocker>`")
    base, pr, child, blocker = args.prs
    reads = [
        ["issue", "list", "--repo", REPO, "--state", "open", "--label", "agent/in-progress", "--limit", "200", "--json", CLOSEOUT_OPEN_FIELDS],
        ["issue", "list", "--repo", REPO, "--state", "open", "--label", "agent/blocked", "--limit", "200", "--json", CLOSEOUT_OPEN_FIELDS],
        ["pr", "list", "--repo", REPO, "--state", "merged", "--base", base, "--limit", "100", "--json", CLOSEOUT_GOAL_FIELDS],
        issue_comments_read(pr),
        pull_events_read(child),
        ["api", f"repos/{REPO}/issues/{blocker}"],
    ]
    return _add_reads(args, "goal-child", lambda _items: reads)


def add_issue_board_goal_child(args: argparse.Namespace) -> int:
    """`issue-board --add goal-child <base> <child> <other> <pushed> <branch>`: the reads of the `c4c5-redispatch` entry for an abandoned goal child."""
    if args.world != "issue-board" or len(args.prs) != 5:
        raise SystemExit("record_world: --add goal-child is `issue-board --add goal-child <base> <child> <other> <pushed> <branch>`")
    base, child, other, pushed, branch = args.prs
    reads = [
        issue_comments_read(child),
        pull_events_read(child),
        ["pr", "list", "--repo", REPO, "--state", "merged", "--base", base, "--limit", "100", "--json", CLOSEOUT_GOAL_FIELDS],
        *(["api", f"repos/{REPO}/git/matching-refs/heads/fix/issue-{n}-"] for n in (child, other, pushed)),
        ["api", f"repos/{REPO}/compare/{base}...{branch}"],
    ]
    return _add_reads(args, "goal-child", lambda _items: reads)


def pull_reviews_read(n: str) -> list[str]:
    return ["api", f"repos/{REPO}/pulls/{n}/reviews?per_page={PAGE}"]


def add_pull_reviews(args: argparse.Namespace) -> int:
    """`--add pull-reviews`: the reviews read of each recorded item (one page of 100), the read the stamp repair's dismissal makes."""
    if args.prs:
        raise SystemExit("record_world: --add pull-reviews takes no pull request: it reads the world's recorded items")
    return _add_reads(args, "pull-reviews", lambda items: [pull_reviews_read(str(n)) for n in items])


def pull_events_read(n: str) -> list[str]:
    return ["api", f"repos/{REPO}/issues/{n}/events?per_page={PAGE}"]


def add_pull_events(args: argparse.Namespace) -> int:
    """`--add pull-events <pr> …`: the events read of each named pull request (one page of 100)."""
    if not args.prs:
        raise SystemExit("record_world: --add pull-events names the pull requests whose events read to record")
    return _add_reads(args, "pull-events", lambda _items: [pull_events_read(str(n)) for n in args.prs])


PR_LIST_ALL_FIELDS = "number,headRefName,body,comments"
RUN_LIST_FIELDS = "databaseId,conclusion,createdAt,headSha,status"


def pr_list_all_read() -> list[str]:
    return ["pr", "list", "--repo", REPO, "--state", "all", "--limit", "100", "--json", PR_LIST_ALL_FIELDS]


def merged_head_read(branch: str) -> list[str]:
    """The merged pull requests of one head branch, as the goal entry reads them for a Goal's `Base:` (SCAN-CLAUSE-GOAL)."""
    return ["pr", "list", "--repo", REPO, "--head", branch, "--state", "merged", "--json", "number,body,mergedAt"]


def add_merged_heads(args: argparse.Namespace) -> int:
    """`--add merged-heads <branch> …`: the merged pull requests of each named head branch; nothing recorded is read again."""
    if not args.prs:
        raise SystemExit("record_world: --add merged-heads names the head branches whose merged pull requests to record")
    return _add_reads(args, "merged-heads", lambda _items: [merged_head_read(b) for b in args.prs])


def run_list_read(where: list[str], status: str = "", limit: str = "") -> list[str]:
    return ["run", "list", "--repo", REPO, *where, "--workflow", "ci", *(["--status", status] if status else []), *(["--limit", limit] if limit else []), "--json", RUN_LIST_FIELDS]


def run_view_read(run_id: int) -> list[str]:
    return ["run", "view", str(run_id), "--repo", REPO, "--json", "jobs"]


def add_pr_list_all(args: argparse.Namespace) -> int:
    """`--add pr-list-all`: the one read of the pull requests in every state."""
    if args.prs:
        raise SystemExit("record_world: --add pr-list-all takes no pull request")
    return _add_reads(args, "pr-list-all", lambda _items: [pr_list_all_read()])


def add_runs(args: argparse.Namespace) -> int:
    """`--add runs <pr>`: the `ci` run lists of the pull request's recorded head and of `master`, then the jobs read of each run listed."""
    if len(args.prs) != 1:
        raise SystemExit("record_world: --add runs names the one pull request whose head's runs to record")
    pr_list = json.loads((Path(args.out) / args.world / "pr-list.json").read_text("utf-8"))
    oid = next((p["headRefOid"] for p in pr_list if str(p["number"]) == args.prs[0]), None)
    if oid is None:
        raise SystemExit(f"record_world: #{args.prs[0]} is not in {args.world}'s open list")
    first = [run_list_read(["--commit", oid], "failure"), run_list_read(["--commit", oid]), run_list_read(["--branch", "master"], "completed", "1")]

    def follow(read: Read, body: bytes) -> list[list[str]]:
        if read.argv[:2] != ["run", "list"]:
            return []
        seen = {r["databaseId"] for r in json.loads(body)}
        return [run_view_read(i) for i in sorted(seen - _viewed)]

    _viewed: set[int] = set()
    # a run listed by two lists is viewed once: the file name would repeat, and `prepare` refuses a name twice
    def follow_once(read: Read, body: bytes) -> list[list[str]]:
        out = follow(read, body)
        _viewed.update(int(a[2]) for a in out)
        return out

    return _add_reads(args, "runs", lambda _items: first, follow_once)


def workflow_runs_read(sha: str) -> list[str]:
    """The workflow runs of one head SHA (updater.md SCAN-UPDATER-DEADRUN's runs read); `--add runs` records `gh run list`, another read."""
    return ["api", f"repos/{REPO}/actions/runs?head_sha={sha}&per_page={PAGE}"]


def run_jobs_read(run_id: str) -> list[str]:
    return ["api", f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page={PAGE}"]


# The dead-run leg's two writes: gh commands that print no JSON, answered by an exit status.
DEAD_RUN_WRITES = [
    Write("run-rerun", "gh", f"run rerun {{run_id}} --repo {REPO}", exit=0),
    Write("run-rerun-failed", "gh", f"run rerun {{run_id}} --repo {REPO} --failed", exit=0),
]


def add_dead_run(args: argparse.Namespace) -> int:
    """`pr-board --add dead-run <head-sha> <run-id>`: the runs read of the head and the jobs read of the run, and the two re-run writes."""
    if args.world != "pr-board" or len(args.prs) != 2:
        raise SystemExit("record_world: --add dead-run is `pr-board --add dead-run <head-sha> <run-id>`")
    sha, run_id = args.prs
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not run_id.isdigit():
        raise SystemExit("record_world: --add dead-run takes a 40-hex head SHA and a run id")
    _add_reads(args, "dead-run", lambda _items: [workflow_runs_read(sha), run_jobs_read(run_id)])
    prov_path = Path(args.out) / args.world / "provenance.yaml"
    text = prov_path.read_text("utf-8")
    have = set(re.findall(r'^  - op: "([^"]+)"$', text, re.M))
    new = [line for w in DEAD_RUN_WRITES if w.op not in have for line in write_lines(w)]
    if new:
        prov_path.write_text(text.rstrip("\n") + "\n" + "\n".join(new) + "\n", "utf-8")
    return 0


def _recorded_items(text: str) -> list[int]:
    m = re.search(r"^items: (\[.*\])$", text, re.M)
    if not m:
        raise SystemExit("record_world: provenance.yaml names no items")
    return [int(n) for n in json.loads(m.group(1))]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("world", choices=sorted(PLANS))
    ap.add_argument("prs", nargs="*")
    ap.add_argument("--add", choices=["pull-commits", "base-ci", "branch-rules", "issue-comments", "last-edited", "body-edits", "writes", "issue-reads", "source-issue", "source-comments", "pull-files", "pr-list-all", "runs", "pull-events", "head-checks", "head-status", "sub-issues", "goal-child", "merged-heads", "issue-labels", "tree-sub-issues", "pull-reviews", "dead-run", "marker-targets"], help="add a read to an already recorded world, for its recorded items")
    ap.add_argument("--rest-description", default="", help="github/rest-api-description commit (default: main's head)")
    ap.add_argument("--description-file", default="", help="a local copy of the description at that commit (no download)")
    ap.add_argument("--out", default=str(WORLDS), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    adders = {"base-ci": add_base_ci, "branch-rules": add_branch_rules, "issue-comments": add_issue_comments, "last-edited": add_last_edited, "body-edits": add_body_edits, "writes": add_writes, "issue-reads": add_issue_reads, "source-issue": add_source_issue, "source-comments": add_source_comments, "pull-files": add_pull_files, "pr-list-all": add_pr_list_all, "runs": add_runs, "pull-events": add_pull_events, "head-checks": add_head_checks, "head-status": add_head_status, "sub-issues": add_sub_issues, "goal-child": add_goal_child, "merged-heads": add_merged_heads, "issue-labels": add_issue_labels, "tree-sub-issues": add_tree_sub_issues, "pull-reviews": add_pull_reviews, "dead-run": add_dead_run, "marker-targets": add_marker_targets}
    if args.add in adders:
        return adders[args.add](args)
    if args.add:
        return add_pull_commits(args)
    if not args.prs and args.world not in ("closeout", "remote-guard"):
        raise SystemExit("record_world: name the pull request(s) to record")

    repos = REMOTE_GUARD_REPOS if args.world == "remote-guard" else (REPO,)
    visibilities = [refuse_private(r) for r in repos]  # before any other read
    visibility = visibilities[0]
    commit = recorder_commit()
    plan = PLANS[args.world](args.prs)
    answers: dict[str, bytes] = {}  # each read is performed ONCE; its bytes are the file
    if args.world == "pr-board":
        # the snapshot that names the heads is the snapshot recorded: per-PR reads follow ITS headRefOid
        answers[plan.reads[0].file] = perform(plan.reads[0])
        snapshot = json.loads(answers[plan.reads[0].file].decode())
        oids = {str(pr["number"]): pr["headRefOid"] for pr in snapshot}
        missing = [n for n in args.prs if n not in oids]
        if missing:
            raise SystemExit(f"record_world: PR(s) {', '.join(missing)} are not in the open-PR snapshot")
        plan.reads += [Read(r, file_for(r)) for n in args.prs for r in board_per_pr(n, oids[n])]

    world = Path(args.out) / args.world
    staging = world.with_name(world.name + ".recording")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for read in plan.reads:
        if read.file not in answers:
            answers[read.file] = perform(read)
        if read.argv[:2] == ["issue", "list"] and "open" in read.argv and len(json.loads(answers[read.file])) >= ISSUE_LIST_LIMIT:
            shutil.rmtree(staging, ignore_errors=True)
            raise SystemExit(f"record_world: the open issue list answered {ISSUE_LIST_LIMIT} entries — the limit may have cut it; nothing recorded")
        (staging / read.file).write_bytes(answers[read.file])

    desc_commit = ""
    if plan.writes:  # a plan with no write reads no REST description and writes no schemas/
        desc_commit = args.rest_description or description_head()
        if args.description_file:
            if not args.rest_description:
                raise SystemExit("record_world: --description-file needs --rest-description, the commit it is a copy of")
            desc = json.loads(Path(args.description_file).read_text("utf-8"))
        else:
            desc = description(desc_commit)
        (staging / "schemas").mkdir()
        for w in plan.writes:
            for status in schema_statuses(w):
                schema = schema_for(desc, w.operation_id, status)
                schema["$comment"] = schema["$comment"].replace("{commit}", desc_commit)
                (staging / "schemas" / f"{w.op}.{status}.json").write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n")

    meta = {
        "world": args.world,
        "repo": repos[0],
        **({"repos": list(repos)} if len(repos) > 1 else {}),
        "visibility": visibility,
        "items": [int(n) for n in (args.prs[:2] if args.world == "goal-tree" else args.prs)],
        "recorded_at": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "recorder": "islands/scan/scripts/record_world.py",
        "recorder_commit": commit,
        **({"rest_description": {"repo": DESCRIPTION_REPO, "commit": desc_commit, "file": DESCRIPTION_FILE}} if plan.writes else {}),
    }
    (staging / "provenance.yaml").write_text(provenance_text(meta, plan.reads, plan.writes))
    if (world / "writes").is_dir():  # the hand-written answers survive a re-record
        shutil.copytree(world / "writes", staging / "writes")
    shutil.rmtree(world, ignore_errors=True)
    staging.rename(world)
    print(f"record_world: {args.world} — {len(plan.reads)} reads, {sum(len(schema_statuses(w)) for w in plan.writes)} schemas → {world}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
