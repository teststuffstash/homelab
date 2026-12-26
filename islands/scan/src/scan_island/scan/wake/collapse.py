"""The doorbell's collapse (SCAN-WAKE-DOORBELL, specs/scan-decision.md).

    python -m scan_island.scan.wake.collapse <namespace> --self <workflow> [--unit <unit>]

A full scan (no `--unit`, or `--unit -`) deletes every pending sibling `coordinate*` workflow of `<namespace>`: the
workflows of the label-selected list `workflows.argoproj.io/completed!=true` whose name starts `coordinate`, is not
`--self`, and whose phase is Pending or unset. A unit scan collapses nothing and reads nothing. Prints one
`report doorbell-collapse-deleted <ns> <workflow>` line per delete; an unreadable list deletes nothing and prints
`report doorbell-collapse-unreadable <ns>`; a refused delete prints `report doorbell-collapse-refused <ns> <workflow>`
and the others are still made. It never reads GitHub, and exits 0 whatever the collapse did.
"""

from __future__ import annotations

import argparse
import json
import subprocess

SELECTOR = "workflows.argoproj.io/completed!=true"
PREFIX = "coordinate"


def full_scan(unit: str | None) -> bool:
    return unit in (None, "", "-")


def pending_siblings(doc: object, me: str) -> list[str] | None:
    """The names to delete from one list answer; None when the answer is not a workflow list."""
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) and isinstance((i.get("metadata") or {}).get("name"), str) for i in items):
        return None
    names = []
    for item in items:
        name = item["metadata"]["name"]
        phase = (item.get("status") or {}).get("phase") or "Pending"
        if name.startswith(PREFIX) and name != me and phase == "Pending":
            names.append(name)
    return names


def kubectl(argv: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["kubectl", *argv], capture_output=True, text=True, check=False)
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.wake.collapse")
    ap.add_argument("namespace")
    ap.add_argument("--self", dest="me", required=True)
    ap.add_argument("--unit", default=None)
    args = ap.parse_args(argv)
    ns = args.namespace
    if not full_scan(args.unit):
        return 0
    read = kubectl(["-n", ns, "get", "workflows", "-l", SELECTOR, "-o", "json"])
    names = None
    if read is not None and read.returncode == 0:
        try:
            names = pending_siblings(json.loads(read.stdout), args.me)
        except ValueError:
            names = None
    if names is None:
        print(f"report doorbell-collapse-unreadable {ns}")
        return 0
    for name in names:
        done = kubectl(["-n", ns, "delete", "workflow", name, "--ignore-not-found"])
        verb = "deleted" if done is not None and done.returncode == 0 else "refused"
        print(f"report doorbell-collapse-{verb} {ns} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
