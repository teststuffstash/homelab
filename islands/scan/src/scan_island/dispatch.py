"""The item argv of the launcher, from a unit and the repo's worker pods (specs/dispatch.md §SCAN-DISPATCH-ITEM).

    python -m scan_island.dispatch argv --stack <name> --repos "<repos>" --main-repo <repo> [--loop-ns <ns>]
        --unit "<clause|repo|item[|class[|parent]]>" [--work-branch <ref>]

Exit 0 prints one JSON array of strings — the argv that follows the launcher's name. Exit 2 refuses the unit
(one line on stderr, nothing on stdout, no read). The one read is the repo's worker pods; nothing is written
and no launcher is started.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime

TOKEN = re.compile(r"[A-Za-z0-9._/=-]+")
ITEM = re.compile(r"(issue|pr)-[0-9]+")
CLAUSES = ("c4c5-redispatch", "arbitrate", "changes-requested", "merge-conflict", "unarmed-major", "infra-enrich", "ci-red",
           "merged-closeout", "goal-checkpoint", "goal-decompose", "queued-dispatch", "noop-rerun")
CLASSES = ("fix", "build", "goal", "research")
CEILING = 10
YOUNG_S = 30
PROBE_FAILED = "scan-island: dispatch: worker-pod probe failed"


def refuse(why: str) -> int:
    print(f"scan-island: dispatch: unit refused: {why}", file=sys.stderr)
    return 2


def parse_unit(unit: str) -> tuple[dict[str, str], str | None]:
    """The unit's tokens (in item order) or the reason it is refused."""
    f = unit.split("|")
    if not 3 <= len(f) <= 5:
        return {}, f"{len(f)} fields"
    clause, repo, item = f[:3]
    cls = f[3] if len(f) > 3 else ""
    parent = f[4] if len(f) > 4 else ""
    if not TOKEN.fullmatch(repo):
        return {}, f"repo {repo!r} is not one token"
    if not ITEM.fullmatch(item):
        return {}, f"item {item!r} is not issue-<n> or pr-<n>"
    if clause not in CLAUSES:
        return {}, f"clause {clause!r} is unknown"
    if cls and cls not in CLASSES:
        return {}, f"class {cls!r} is unknown"
    if parent and not re.fullmatch(r"[0-9]+", parent):
        return {}, f"parent {parent!r} is not digits"
    tokens = {"repo": repo, "item": item, "clause": clause}
    if cls:
        tokens["class"] = cls
    if parent:
        tokens["parent"] = parent
    return tokens, None


def _age_s(pod: dict) -> float | None:
    ts = pod.get("metadata", {}).get("creationTimestamp")
    try:
        return (datetime.now(UTC) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds()
    except (AttributeError, ValueError):
        return None


def live(pod: dict) -> bool:
    """SCAN-HOLD-TRANSIENT's live worker."""
    status = pod.get("status", {})
    phase = status.get("phase")
    if phase in ("Succeeded", "Failed"):
        return False
    for c in status.get("containerStatuses", []):
        if c.get("name") == "agent" and "terminated" in (c.get("state") or {}):
            return False
    if phase == "Pending":
        unschedulable = any(
            c.get("type") == "PodScheduled" and c.get("status") == "False" and c.get("reason") == "Unschedulable"
            for c in status.get("conditions", [])
        )
        age = _age_s(pod)
        if unschedulable and age is not None and age >= YOUNG_S:
            return False
    return True


def live_workers(repo: str) -> int | None:
    """The repo's live worker count, or None when the read fails or its answer is not a pod list."""
    argv = ["kubectl", "-n", repo, "get", "pods", "-l", f"app=agent-session,project={repo}",
            "--field-selector=status.phase!=Succeeded,status.phase!=Failed", "-o", "json"]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError:
        return None
    if p.returncode:
        return None
    try:
        items = json.loads(p.stdout)["items"]
        return sum(1 for pod in items if live(pod))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def ceiling() -> int:
    try:
        n = int(os.environ.get("REPO_MAX_WIP", ""))
    except ValueError:
        return CEILING
    return n if n >= 1 else CEILING


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="scan_island.dispatch")
    ap.add_argument("mode", choices=["argv"])
    ap.add_argument("--stack", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--main-repo", required=True)
    ap.add_argument("--loop-ns")
    ap.add_argument("--unit", required=True)
    ap.add_argument("--work-branch")
    a = ap.parse_args(argv)

    tokens, why = parse_unit(a.unit)
    if why:
        return refuse(why)
    repo = tokens["repo"]

    if a.work_branch:
        if TOKEN.fullmatch(a.work_branch):
            tokens["work-branch"] = a.work_branch
        else:
            print(f"scan-island: dispatch: work branch refused: {a.work_branch!r}", file=sys.stderr)

    count = live_workers(repo)
    if count is None:
        print(f"{PROBE_FAILED}: {repo}", file=sys.stderr)
        wip = 1
    else:
        wip = min(count + 1, ceiling())

    out = ["--stack", a.stack, "--repos", a.repos, "--main-repo", a.main_repo]
    if a.loop_ns:
        out += ["--loop-ns", a.loop_ns]
    out += ["--wip", str(wip), "--detach", "--item", " ".join(f"{k}={v}" for k, v in tokens.items())]
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
