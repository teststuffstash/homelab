"""Record a GitHub world into the launch island: one `gh api` read per path.

Example, from the repo root:

    devbox run -- python3 islands/launch/scripts/record_gh_world.py homelab-4193-fix-round \
        /repos/teststuffstash/homelab/issues/4191 \
        '/repos/teststuffstash/homelab/issues/4191/comments?per_page=100' \
        /repos/teststuffstash/homelab/pulls/4193 \
        '/repos/teststuffstash/homelab/pulls/4193/commits?per_page=100' \
        '/repos/teststuffstash/homelab/pulls/4193/reviews?per_page=100' \
        '/repos/teststuffstash/homelab/pulls/4193/comments?per_page=100' \
        '/repos/teststuffstash/homelab/issues/4193/comments?per_page=100'

One path is one read and one page (no `--paginate`); a world is never recorded over an existing
one; no header is kept.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

RECORDER = "islands/launch/scripts/record_gh_world.py"

_PATH = re.compile(r"^/repos/([^/\s?]+/[^/\s?]+)/(\S+)$")
_WORLD = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_TOKEN = re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_")
_PER_PAGE = re.compile(r"(?:^|&)per_page=(\d+)(?:&|$)")


class Refused(Exception):
    pass


def file_name(path: str) -> str:
    m = _PATH.match(path)
    if not m:
        raise Refused(f"not a /repos/<owner>/<repo>/... path: {path!r}")
    return m.group(2).replace("/", ".").replace("?", "@") + ".json"


def record(world_id: str, paths: list[str], root: Path, run, now: str) -> dict:
    if not _WORLD.match(world_id):
        raise Refused(f"bad world id: {world_id!r}")
    if not paths:
        raise Refused("no paths given")
    repos = set()
    names: set[str] = set()
    for path in paths:
        name = file_name(path)
        repos.add(_PATH.match(path).group(1))
        if name in names:
            raise Refused(f"two paths give the file name {name}")
        names.add(name)
    if len(repos) != 1:
        raise Refused(f"paths name more than one repo: {sorted(repos)}")
    (repo,) = repos
    target = Path(root) / world_id
    if target.exists():
        raise Refused(f"the world exists: {world_id}")

    rc, out = run(["api", f"repos/{repo}"])
    try:
        info = json.loads(out) if rc == 0 else None
    except ValueError:
        info = None
    if not isinstance(info, dict) or info.get("private") is not False:
        raise Refused(f"repo {repo} is not reported as public")

    answers: list[bytes] = []
    for path in paths:
        rc, out = run(["api", path[1:]])
        if rc != 0:
            raise Refused(f"the read failed (exit {rc}): {path}")
        try:
            data = json.loads(out)
        except ValueError:
            raise Refused(f"the answer is not JSON: {path}") from None
        query = path.partition("?")[2]
        m = _PER_PAGE.search(query)
        if m and isinstance(data, list) and len(data) >= int(m.group(1)):
            raise Refused(f"the answer fills its page and may be cut: {path}")
        if _TOKEN.search(out):
            raise Refused(f"the answer holds a GitHub token: {path}")
        answers.append(out)

    target.mkdir(parents=True)
    calls = []
    for path, out in zip(paths, answers):
        (target / file_name(path)).write_bytes(out)
        calls.append(
            {"call": "GET " + path, "file": file_name(path), "sha256": hashlib.sha256(out).hexdigest()}
        )
    prov = {
        "recorded_at": now,
        "source": f"api.github.com via gh api, a read of the public repo {repo}, made by {RECORDER}",
        "credentials": "none: the answers of a public repo's issues and pull requests carry no credential",
        "recorder": RECORDER,
        "calls": calls,
    }
    (target / "provenance.json").write_text(
        json.dumps(prov, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return prov


def _gh(argv: list[str]) -> tuple[int, bytes]:
    try:
        proc = subprocess.run(["gh", *argv], capture_output=True)
    except OSError:
        return 127, b""
    return proc.returncode, proc.stdout


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: record_gh_world.py <world-id> <path> [<path> ...]", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parent.parent / "specs" / "worlds" / "github"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        prov = record(argv[0], argv[1:], root, _gh, now)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"recorded {argv[0]}: {len(prov['calls'])} calls")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
