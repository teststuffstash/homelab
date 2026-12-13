"""The GitHub recorder: ONE `gh api -i` read of one issue or pull request per run, one entry holding the whole answer.

    python3 islands/retro/src/retro_island/record_github.py --path /repos/teststuffstash/homelab/issues/3730 \
        --out islands/retro/specs/worlds/github-refs/issue-open.json --recorded-by "<who>"

One read per run; any HTTP status is an answer; no header is kept and no credential is stored; an entry is
never recorded over an existing file; never run by a test or `ci.sh` against the live surface.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_PATH = re.compile(r"^/repos/([^/\s?]+/[^/\s?]+)/(?:issues|pulls)/[0-9]+$")
_STATUS = re.compile(rb"^HTTP/[0-9.]+ ([0-9]{3})(?: .*)?$")
_SECRET = re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_")


class Refused(Exception):
    pass


def split_answer(raw: bytes) -> tuple[int, bytes]:
    head, sep, body = raw.partition(b"\r\n\r\n")
    if not sep:
        raise Refused("the answer holds no empty line after its headers")
    line = head.split(b"\n", 1)[0]
    if line.endswith(b"\r"):
        line = line[:-1]
    m = _STATUS.match(line)
    if not m:
        raise Refused("the answer's first line is not an HTTP status line")
    return int(m.group(1)), body


def record(path: str, run, now: str, recorded_by: str) -> dict:
    m = _PATH.match(path)
    if not m:
        raise Refused(f"not the path of one issue or pull request: {path}")
    repo = m.group(1)
    rc, out = run(["api", f"repos/{repo}"])
    try:
        info = json.loads(out) if rc == 0 else None
    except ValueError:
        info = None
    if not isinstance(info, dict) or info.get("private") is not False:
        raise Refused(f"GitHub does not report {repo} as public")
    _, raw = run(["api", "-i", path[1:]])
    status, body = split_answer(raw)
    if _SECRET.search(body):
        raise Refused("the body holds what looks like a credential")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("the body is not UTF-8") from None
    return {
        "surface": "github",
        "request": {"method": "GET", "path": path, "query": {}},
        "recorded_at": now,
        "recorded_by": recorded_by,
        "status": status,
        "body": text,
    }


def _gh(argv: list[str]) -> tuple[int, bytes]:
    try:
        p = subprocess.run(["gh", *argv], capture_output=True, check=False)
    except OSError:
        return 127, b""
    return p.returncode, p.stdout


def main(argv: list[str] | None = None, run=_gh) -> int:
    ap = argparse.ArgumentParser(prog="record_github")
    ap.add_argument("--path", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--recorded-by", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        print(f"REFUSED: the entry exists: {a.out}", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        entry = record(a.path, run, now, a.recorded_by)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"recorded {out.name}: {entry['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
