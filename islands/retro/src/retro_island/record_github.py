"""The GitHub recorder: ONE `gh api -i` read per run (one issue or pull request, the sub-issues of one issue, one issue search, or one page of a list read: the changed or open items, a timeline, reviews, commits, check runs), one entry holding the whole answer.

    python3 islands/retro/src/retro_island/record_github.py --path /repos/teststuffstash/homelab/issues/3730 \
        --out islands/retro/specs/worlds/github-refs/issue-open.json --recorded-by "<who>"
    python3 islands/retro/src/retro_island/record_github.py --path /search/issues \
        --query 'q=repo:teststuffstash/homelab is:issue in:body "retro-finding:rf-1"' --query per_page=100 \
        --out islands/retro/specs/worlds/github-lookups/marked-one.json --recorded-by "<who>"

One read per run; any HTTP status is an answer; no header is kept and no credential is stored; an entry is
never recorded over an existing file; never run by a test or `ci.sh` against the live surface.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

_PATH = re.compile(r"^/repos/([^/\s?]+/[^/\s?]+)/(?:issues|pulls)/[0-9]+$")
_SUBS = re.compile(r"^/repos/([^/\s?]+/[^/\s?]+)/issues/[0-9]+/sub_issues$")
_REPO = r"([^/\s?]+/[^/\s?]+)"
_N = r"[0-9]+"
_PAGE = re.compile(r"^[1-9][0-9]*$")
_SINCE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_LIST_ISSUES = re.compile(rf"^/repos/{_REPO}/issues$")
_PAGED = re.compile(
    rf"^/repos/{_REPO}/(?:issues/{_N}/timeline|pulls/{_N}/(?:reviews|commits)|commits/[0-9a-f]{{40}}/check-runs)$"
)
_REPOQ = re.compile(r"^repo:([^/\s?]+/[^/\s?]+)$")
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


def _find_repo(path: str, query: dict) -> str:
    m = _PATH.match(path)
    if m:
        if query != {}:
            raise Refused("an issue or pull request read takes no query")
        return m.group(1)
    m = _LIST_ISSUES.match(path)
    if m:
        keys = set(query)
        if keys == {"state", "since", "sort", "direction", "per_page", "page"}:
            ok = (
                query["state"] == "all"
                and _SINCE.match(query["since"])
                and query["sort"] == "updated"
                and query["direction"] == "asc"
            )
        elif keys == {"state", "per_page", "page"}:
            ok = query["state"] == "open"
        else:
            ok = False
        if not (ok and query["per_page"] == "100" and _PAGE.match(query["page"])):
            raise Refused("an issue list read takes exactly the changed-items or the open-items query")
        return m.group(1)
    m = _PAGED.match(path)
    if m:
        want = {"per_page", "page"} | ({"filter"} if path.endswith("/check-runs") else set())
        if (
            set(query) != want
            or query["per_page"] != "100"
            or not _PAGE.match(query["page"])
            or query.get("filter", "all") != "all"
        ):
            raise Refused("a paged read takes per_page=100 and page=<N> (check runs also filter=all) and no other")
        return m.group(1)
    m = _SUBS.match(path)
    if m:
        if query != {"per_page": "100"}:
            raise Refused('a sub-issues read takes the query {"per_page": "100"} and no other')
        return m.group(1)
    if path == "/search/issues":
        if set(query) != {"q", "per_page"} or query["per_page"] != "100":
            raise Refused("an issue search takes exactly q and per_page=100")
        q = query["q"]
        low = q.lower()
        if re.search(r"[^\S ]", q):
            raise Refused("the search q holds a whitespace character other than the space")
        if low.count("repo:") != 1:
            raise Refused("the search q must hold repo: exactly once")
        if any(k in low for k in ("org:", "user:", "owner:")):
            raise Refused("the search q holds an org:, user: or owner: qualifier")
        words = [w for w in q.split(" ") if _REPOQ.match(w)]
        if len(words) != 1:
            raise Refused("the search q must hold exactly one repo:<owner>/<name> word")
        return _REPOQ.match(words[0]).group(1)
    raise Refused(f"not the path of a read this recorder makes: {path}")


def record(path: str, run, now: str, recorded_by: str, query: dict | None = None) -> dict:
    query = dict(query) if query else {}
    repo = _find_repo(path, query)
    rc, out = run(["api", f"repos/{repo}"])
    try:
        info = json.loads(out) if rc == 0 else None
    except ValueError:
        info = None
    if not isinstance(info, dict) or info.get("private") is not False:
        raise Refused(f"GitHub does not report {repo} as public")
    _, raw = run(["api", "-i", path[1:] + ("?" + urllib.parse.urlencode(query) if query else "")])
    status, body = split_answer(raw)
    if _SECRET.search(body):
        raise Refused("the body holds what looks like a credential")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("the body is not UTF-8") from None
    return {
        "surface": "github",
        "request": {"method": "GET", "path": path, "query": query},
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
    ap.add_argument("--query", action="append", default=[])
    a = ap.parse_args(argv)
    query: dict = {}
    for item in a.query:
        key, sep, value = item.partition("=")
        if not sep or not key or key in query:
            print(f"REFUSED: a --query value is KEY=VALUE with a key given once: {item}", file=sys.stderr)
            return 2
        query[key] = value
    out = Path(a.out)
    if out.exists():
        print(f"REFUSED: the entry exists: {a.out}", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        entry = record(a.path, run, now, a.recorded_by, query)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"recorded {out.name}: {entry['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
