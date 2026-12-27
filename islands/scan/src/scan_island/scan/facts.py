"""The facts file's writer (SCAN-HOLD-TRANSIENT, specs/scan-decision.md).

    python -m scan_island.scan.facts <owner/repo>

Makes the page's two kube reads — the repo's worker pods, then the coordinator's session pods, in the namespace
`LOOP_NS` names (unset or empty: `platform-agents`) — and prints
one line, the JSON object `{"live_workers": [...], "session_pods": [...], "live_worker_pods": <k>, "pr_session_pods": [...]}`.
A read that fails, or whose answer is not a JSON object with an `items` list: nothing on standard output,
`UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

from ..dispatch import live

SELECT = "--field-selector=status.phase!=Succeeded,status.phase!=Failed"


def read(argv: list[str]) -> list[dict]:
    """The `items` of one kubectl read; SystemExit(4) when it fails or does not answer a pod list."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as e:
        print(f"UNREADABLE: {' '.join(argv)}: {e}", file=sys.stderr)
        raise SystemExit(4) from None
    if p.returncode:
        print(f"UNREADABLE: {' '.join(argv)} exited {p.returncode}", file=sys.stderr)
        raise SystemExit(4)
    try:
        items = json.loads(p.stdout)["items"]
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise TypeError("items is not a list of objects")
    except (ValueError, KeyError, TypeError) as e:
        print(f"UNREADABLE: {' '.join(argv)}: not a pod list ({e})", file=sys.stderr)
        raise SystemExit(4) from None
    return items


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or "/" not in args[0]:
        print("usage: python -m scan_island.scan.facts <owner/repo>", file=sys.stderr)
        return 2
    repo = args[0].split("/", 1)[1]
    workers = read(["kubectl", "-n", repo, "get", "pods", "-l", f"app=agent-session,project={repo}", SELECT, "-o", "json"])
    sessions = read(["kubectl", "-n", os.environ.get("LOOP_NS") or "platform-agents", "get", "pods", "-l", "app=agent-coordinator", SELECT, "-o", "json"])
    alive = [p for p in workers if live(p)]
    worker_name = re.compile(rf"agent-{re.escape(repo)}-issue-([0-9]+)-r[0-9]+")
    session_name = re.compile(rf"coordinator-{re.escape(repo)}-issue-([0-9]+)")
    pr_session_name = re.compile(rf"coordinator-{re.escape(repo)}-pr-([0-9]+)")
    issues, in_flight, pr_in_flight = set(), set(), set()
    for p in alive:
        m = worker_name.fullmatch(str(p.get("metadata", {}).get("name", "")))
        if m:
            issues.add(int(m[1]))
    for p in sessions:
        if p.get("status", {}).get("phase") != "Running":
            continue
        name = str(p.get("metadata", {}).get("name", ""))
        if m := session_name.fullmatch(name):
            in_flight.add(int(m[1]))
        elif m := pr_session_name.fullmatch(name):
            pr_in_flight.add(int(m[1]))
    print(json.dumps({
        "live_workers": sorted(issues),
        "session_pods": sorted(in_flight),
        "live_worker_pods": len(alive),
        "pr_session_pods": sorted(pr_in_flight),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
