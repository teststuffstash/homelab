"""Record a GitHub world for the review island: one `gh` call per file, the answer stored as printed.

`gh` is the one on PATH and needs its own login. In an agent ride the root `devbox run` puts a `gh`
without one first, and the visibility read then fails; run the file with a python 3.11+ outside it.

From the repo root, the world `own-verdict`:

    python3 islands/review/scripts/record_world.py own-verdict teststuffstash/homelab \
        --pr 4673 --pr 4687 \
        --diff fd3da0d0f70ecfb37f47735c3a41c02f8671f4ff \
        --diff 1d860ca4c2f49ccf3c55ba55e4634556c9507333 \
        --diff c3622af9882c3429bbdd7f4cddf133ecbf25ef2f

Each `--pr` gives three reads (the `gh pr view`, the REST commit list, the body's edit times); each
`--diff` gives the compare diff of `master...<oid>` as text. The repository's visibility is read first
and is not stored. Every answer is read and checked before anything is written, and a world is never
recorded over an existing one. The rules for using a world: specs/worlds/README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

RECORDER = "islands/review/scripts/record_world.py"
WORLDS = Path(__file__).resolve().parent.parent / "specs" / "worlds"
PAGE = 100
EDITS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){number userContentEdits(first:100){nodes{editedAt}}}}}"
)

_WORLD = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$")
_OID = re.compile(r"^[0-9a-f]{40}$")
# Installation tokens carry `_` and `.` after the prefix, so the class is wider than letters and digits.
_TOKEN = re.compile(rb"gh[pousr]_[A-Za-z0-9_.-]{20,}|github_pat_")

Run = Callable[[list[str]], "tuple[int, bytes]"]


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Read:
    file: str
    argv: list[str]  # the whole command, `gh` included

    @property
    def is_text(self) -> bool:
        return self.file.endswith(".diff")


def reads_for(repo: str, prs: list[int], oids: list[str]) -> list[Read]:
    owner, name = repo.split("/")
    reads = []
    for n in prs:
        view = ["gh", "pr", "view", str(n), "--repo", repo, "--json", "baseRefName,commits,reviews"]
        commits = ["gh", "api", f"repos/{repo}/pulls/{n}/commits?per_page={PAGE}"]
        edits = ["gh", "api", "graphql", "-f", f"query={EDITS_QUERY}",
                 "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={n}"]  # fmt: skip
        reads += [
            Read(f"pr-view.{n}.json", view),
            Read(f"pulls.{n}.commits.json", commits),
            Read(f"graphql.user-content-edits.{n}.json", edits),
        ]
    for oid in oids:
        accept = "Accept: application/vnd.github.diff"
        argv = ["gh", "api", "-H", accept, f"repos/{repo}/compare/master...{oid}"]
        reads.append(Read(f"compare.master...{oid}.diff", argv))
    return reads


def _full_list(data: object) -> bool:
    """A list answer, or a GraphQL `nodes` list, that fills its page."""
    if isinstance(data, list):
        return len(data) >= PAGE
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            nodes = node.get("nodes")
            if isinstance(nodes, list) and len(nodes) >= PAGE:
                return True
            stack.extend(node.values())
    return False


def _answer(read: Read, run: Run) -> bytes:
    shown = " ".join(read.argv)
    rc, out = run(read.argv)
    if rc != 0:
        raise Refused(f"the read failed (exit {rc}): {shown}")
    if read.is_text:
        if not out:
            raise Refused(f"the text read answered nothing: {shown}")
    else:
        try:
            data = json.loads(out)
        except ValueError:
            raise Refused(f"the answer is not JSON: {shown}") from None
        # `gh pr view` pages its lists itself and names no page size.
        if read.argv[1] == "api" and _full_list(data):
            raise Refused(f"the answer fills its page and may be cut: {shown}")
    if _TOKEN.search(out):
        raise Refused(f"the answer holds a GitHub token: {shown}")
    return out


def record(
    world_id: str,
    repo: str,
    prs: list[int],
    oids: list[str],
    root: Path,
    run: Run,
    clock: Callable[[], str],
) -> dict:
    if not _WORLD.match(world_id):
        raise Refused(f"bad world id: {world_id!r}")
    if not _REPO.match(repo):
        raise Refused(f"not an <owner>/<repo>: {repo!r}")
    if not prs:
        raise Refused("no pull request given")
    if any(not _OID.match(oid) for oid in oids):
        raise Refused("a --diff takes a full 40-character commit id")
    if len(set(prs)) != len(prs) or len(set(oids)) != len(oids):
        raise Refused("a pull request or a commit is named twice")
    target = Path(root) / world_id

    # The visibility read comes before every other read.
    rc, out = run(["gh", "api", f"repos/{repo}"])
    try:
        info = json.loads(out) if rc == 0 else None
    except ValueError:
        info = None
    if not isinstance(info, dict) or info.get("private") is not False:
        raise Refused(f"repo {repo} is not reported as public")
    if target.exists():
        raise Refused(f"the world exists: {world_id}")

    answers = []
    for read in reads_for(repo, prs, oids):
        at = clock()
        answers.append((read, at, _answer(read, run)))

    calls = [
        {"file": read.file, "argv": read.argv, "read_at": at, "sha256": hashlib.sha256(out).hexdigest()}
        for read, at, out in answers
    ]
    provenance = {"repo": repo, "recorder": RECORDER, "reads": calls}

    # Written beside the target and renamed, so a failed write leaves no half world.
    Path(root).mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{world_id}.", dir=root))
    try:
        for read, _, out in answers:
            (staging / read.file).write_bytes(out)
        (staging / "provenance.json").write_text(
            json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        staging.chmod(0o755)
        staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return provenance


def _gh(argv: list[str]) -> tuple[int, bytes]:
    try:
        proc = subprocess.run(argv, capture_output=True)
    except OSError:
        return 127, b""
    return proc.returncode, proc.stdout


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str], root: Path = WORLDS, run: Run = _gh) -> int:
    parser = argparse.ArgumentParser(prog="record_world.py", description="record a review-island world")
    parser.add_argument("world")
    parser.add_argument("repo", help="<owner>/<repo>, public only")
    parser.add_argument("--pr", type=int, action="append", default=[], help="a pull request (repeat)")
    parser.add_argument("--diff", action="append", default=[], help="a commit id to compare with master")
    args = parser.parse_args(argv)
    try:
        prov = record(args.world, args.repo, args.pr, args.diff, root, run, _now)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"recorded {args.world}: {len(prov['reads'])} reads")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
