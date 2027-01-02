"""Has this reviewer already judged this content? The own-verdict check (specs/own-verdict.md).

    python -m review_island.own_verdict <owner/repo> <pr> [--reviewer <login>]

It makes the page's four reads with the `gh` on PATH, writes nothing and prints one JSON object. The
shapes of the reads are the ones in specs/own-verdict.schema.json, loaded from there.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

SCHEMA = Path(__file__).resolve().parents[2] / "specs" / "own-verdict.schema.json"
REVIEWER = "homelab-reviewer"
EDITS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number userContentEdits(first:100){nodes{editedAt}}}}}"
)


class Unreadable(Exception):
    """A read that failed, is not JSON, or lacks what the schema requires."""


def when(text: str) -> datetime:
    return datetime.fromisoformat(text)


def warn(message: str) -> None:
    print("warning: " + " ".join(message.split()), file=sys.stderr)


_FORMATS = FormatChecker(formats=())


@_FORMATS.checks("date-time", raises=ValueError)
def _is_time(value: object) -> bool:
    return not isinstance(value, str) or when(value).tzinfo is not None


def _check(shape: str, value: object) -> None:
    schema = json.loads(SCHEMA.read_text("utf-8"))
    registry = Registry().with_resource(schema["$id"], Resource.from_contents(schema))
    target = {"$ref": f"{schema['$id']}#/properties/reads/properties/{shape}"}
    validator = Draft202012Validator(target, registry=registry, format_checker=_FORMATS)
    error = next(validator.iter_errors(value), None)
    if error is not None:
        where = "/".join(str(p) for p in error.absolute_path) or "the answer"
        raise Unreadable(f"{shape}: {where} fails the schema's `{error.validator}`")


def _gh(shape: str, argv: list[str]) -> bytes:
    try:
        done = subprocess.run(["gh", *argv], capture_output=True, check=False)
    except OSError as error:
        raise Unreadable(f"{shape}: gh did not run ({error.strerror})") from None
    if done.returncode != 0:
        raise Unreadable(f"{shape}: the call failed (exit {done.returncode})")
    return done.stdout


def _json(shape: str, argv: list[str]):
    try:
        value = json.loads(_gh(shape, argv))
    except ValueError:
        raise Unreadable(f"{shape}: the answer is not JSON") from None
    _check(shape, value)
    return value


@dataclass(frozen=True)
class Pull:
    base: str
    committed: dict[str, datetime]  # every commit of the view
    content: str
    reviews: list[dict]


def read_pull(repo: str, pr: int) -> Pull:
    """The view and the pull-commits read; both are always made."""
    faults: list[Unreadable] = []
    answers = []
    for shape, argv in (
        ("view", ["pr", "view", str(pr), "--repo", repo, "--json", "baseRefName,commits,reviews"]),
        ("pull_commits", ["api", f"repos/{repo}/pulls/{pr}/commits?per_page=100"]),
    ):
        try:
            answers.append(_json(shape, argv))
        except Unreadable as fault:
            faults.append(fault)
    if faults:
        raise faults[0]
    view, listed = answers
    parents = {commit["sha"]: len(commit["parents"]) for commit in listed}
    missing = [c["oid"] for c in view["commits"] if c["oid"] not in parents]
    if missing:
        raise Unreadable(f"commit {missing[0]} has no entry in the pull-commits answer")
    # The view lists a commit after its parents, so of equal times the one listed last wins.
    content = None
    for commit in view["commits"]:
        if parents[commit["oid"]] < 2 and (
            content is None or when(commit["committedDate"]) >= when(content["committedDate"])
        ):
            content = commit
    if content is None:
        raise Unreadable("the pull request has no content commit")
    committed = {c["oid"]: when(c["committedDate"]) for c in view["commits"]}
    return Pull(view["baseRefName"], committed, content["oid"], view["reviews"])


def read_edits(repo: str, pr: int) -> list[str] | None:
    """The body's edit times, oldest first; None when unreadable."""
    owner, name = repo.split("/")
    argv = ["api", "graphql", "-f", f"query={EDITS_QUERY}",
            "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={pr}"]  # fmt: skip
    try:
        answer = _json("body_edits", argv)
    except Unreadable as fault:
        warn(f"the body edits are unreadable: {fault}")
        return None
    nodes = answer["data"]["repository"]["pullRequest"]["userContentEdits"]["nodes"]
    return sorted((node["editedAt"] for node in nodes), key=when)


def _patch_id(diff: bytes) -> bytes:
    done = subprocess.run(["git", "patch-id", "--verbatim"], input=diff, capture_output=True, check=False)
    # The second column is a commit id, which a bare diff does not have.
    ids = [line.split()[0] for line in done.stdout.splitlines()]
    if done.returncode != 0 or not ids:
        raise Unreadable("compare: git gives the diff no patch id")
    return b" ".join(ids)


def same_patch(repo: str, base: str, older: str, content: str) -> bool:
    """Both compare reads; whitespace counts."""
    ids, faults = [], []
    for commit in (older, content):
        try:
            diff = _gh("compare", ["api", "-H", "Accept: application/vnd.github.diff",
                                   f"repos/{repo}/compare/{base}...{commit}"])  # fmt: skip
            _check("compare", diff.decode("utf-8", "surrogateescape"))
            ids.append(_patch_id(diff))
        except Unreadable as fault:
            faults.append(fault)
    if faults:
        warn(f"a diff is unreadable: {faults[0]}")
        return False
    return ids[0] == ids[1]


def standing(repo: str, pull: Pull, reviewer: str) -> tuple[list[dict], str | None]:
    """The own verdicts that stand, oldest first, and the commit matched by patch."""
    own = sorted(
        (
            r
            for r in pull.reviews
            if r["author"]["login"] == reviewer and r["state"] in ("APPROVED", "CHANGES_REQUESTED")
        ),
        key=lambda r: when(r["submittedAt"]),
    )
    made = pull.committed[pull.content]

    def shown(review: dict) -> str | None:
        return review["commit"] and review["commit"]["oid"]

    def stands(review: dict) -> bool:
        moved_to = pull.committed.get(shown(review))
        return when(review["submittedAt"]) >= made or (moved_to is not None and moved_to >= made)

    by_time_or_place = [r for r in own if stands(r)]
    if by_time_or_place or not own:
        return by_time_or_place, None
    older = shown(own[-1])
    if older is None or not same_patch(repo, pull.base, older, pull.content):
        return [], None
    return [r for r in own if shown(r) == older], older


def check(repo: str, pr: int, reviewer: str = REVIEWER) -> dict:
    result = {"answer": "review", "content_commit": None, "matched_commit": None,
              "floor": None, "body_edit": "unread"}  # fmt: skip

    def edits_read() -> list[str] | None:
        edits = read_edits(repo, pr)
        if edits is not None:
            result["body_edit"] = edits[-1] if edits else "never"
        return edits

    try:
        pull = read_pull(repo, pr)
    except Unreadable as fault:
        warn(f"the pull request is unreadable: {fault}")
        edits_read()
        return result
    result["content_commit"] = pull.content
    verdicts, result["matched_commit"] = standing(repo, pull, reviewer)
    if not verdicts:
        return result
    *earlier, newest = verdicts
    if any(v["state"] == "APPROVED" for v in earlier):
        return result | {"answer": "anomaly"}  # an approval is never answered: the edits are not read
    result["answer"] = "skip"
    if all(v["state"] == "APPROVED" for v in verdicts):
        return result
    edits = edits_read()
    if edits is None:
        return result
    times = [when(e) for e in edits]
    for verdict, following in zip(earlier, verdicts[1:], strict=True):
        if not any(when(verdict["submittedAt"]) < e < when(following["submittedAt"]) for e in times):
            return result | {"answer": "anomaly"}
    if newest["state"] == "CHANGES_REQUESTED" and times and times[-1] > when(newest["submittedAt"]):
        result |= {"answer": "re-review", "floor": edits[-1]}
    return result


def _repo(text: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", text):
        raise argparse.ArgumentTypeError(f"not <owner/repo>: {text!r}")
    return text


def _number(text: str) -> int:
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise argparse.ArgumentTypeError(f"not a pull request number: {text!r}")
    return int(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m review_island.own_verdict", allow_abbrev=False)
    parser.add_argument("repo", type=_repo, metavar="<owner/repo>")
    parser.add_argument("pr", type=_number, metavar="<pr>")
    parser.add_argument("--reviewer", default=REVIEWER, metavar="<login>")
    args = parser.parse_args(argv)  # exits 2 on wrong arguments
    print(json.dumps(check(args.repo, args.pr, args.reviewer)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
