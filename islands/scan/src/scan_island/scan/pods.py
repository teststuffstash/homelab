"""The pod stage (SCAN-LANE-WALK, specs/scan-decision.md §Which finished pod does the pod stage delete?).

    python -m scan_island.scan.pods <LOOP_NS> <name> [<name> …]

Reads the ride pods of each repository in order, then the coordinator's session pods in `<LOOP_NS>`, and deletes each finished one
whose main container ended longer ago than its grace, and each session pod that has been `Pending` for more than an hour, without
waiting for it to be gone. Prints one
`report pod-deleted <namespace>/<pod>` line per delete that exited 0. A list that cannot be read or a delete that is refused is one
warning on standard error; the others go on and the stage exits 4, otherwise 0. `kubectl` is `$KUBECTL` with `$KUBE`.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from datetime import UTC, datetime, timedelta

RIDE_GRACE = {"Succeeded": timedelta(minutes=30), "Failed": timedelta(hours=1)}
SESSION_GRACE = {"Succeeded": timedelta(hours=24), "Failed": timedelta(hours=24), "Pending": timedelta(hours=1)}


def warn(msg: str) -> None:
    print(f"scan-island: pods: {msg}", file=sys.stderr, flush=True)


def kubectl(*args: str) -> subprocess.CompletedProcess[str] | None:
    argv = shlex.split(os.environ.get("KUBECTL") or "kubectl") + shlex.split(os.environ.get("KUBE") or "")
    try:
        return subprocess.run([*argv, *args], capture_output=True, text=True, check=False)
    except OSError:
        return None


def read(namespace: str, selector: str) -> list[dict] | None:
    """The `items` of one pod list; None when the read fails or does not answer a list of named pods."""
    p = kubectl("-n", namespace, "get", "pods", "-l", selector, "-o", "json")
    if p is None or p.returncode:
        return None
    try:
        items = json.loads(p.stdout)["items"]
        if not isinstance(items, list) or not all(isinstance(i["metadata"]["name"], str) for i in items):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    return items


def ended(pod: dict, container: str) -> str | None:
    """When the pod's age counts from: its main container's end, else the pod's start, else its creation."""
    status = pod.get("status") or {}
    for c in status.get("containerStatuses") or []:
        if c.get("name") == container:
            at = ((c.get("state") or {}).get("terminated") or {}).get("finishedAt")
            if at:
                return at
    return status.get("startTime") or pod["metadata"].get("creationTimestamp")


def due(pod: dict, container: str, graces: dict[str, timedelta], now: datetime) -> bool:
    grace = graces.get((pod.get("status") or {}).get("phase"))
    at = ended(pod, container)
    return grace is not None and at is not None and now - datetime.fromisoformat(at) > grace


def sweep(namespace: str, selector: str, container: str, graces: dict[str, timedelta]) -> int:
    """Delete the due pods of one list; 4 when the list was not read or a delete failed, else 0."""
    items = read(namespace, selector)
    if items is None:
        warn(f"the pod list of {namespace} was not read")
        return 4
    code = 0
    now = datetime.now(UTC)
    for pod in items:
        if not due(pod, container, graces, now):
            continue
        name = pod["metadata"]["name"]
        done = kubectl("-n", namespace, "delete", "pod", name, "--ignore-not-found", "--wait=false")
        if done is None or done.returncode:
            warn(f"the delete of {namespace}/{name} failed")
            code = 4
        else:
            print(f"report pod-deleted {namespace}/{name}", flush=True)
    return code


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print("usage: python -m scan_island.scan.pods <LOOP_NS> <name> [<name> …]", file=sys.stderr)
        return 2
    loop_ns, names = args[0], args[1:]
    codes = [sweep(name, f"app=agent-session,project={name}", "agent", RIDE_GRACE) for name in names]
    codes.append(sweep(loop_ns, "app=agent-coordinator", "coordinator", SESSION_GRACE))
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())
