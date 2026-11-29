#!/usr/bin/env python3
"""Record one kube world of the scan island whole (specs/worlds/README.md §Recorded kube worlds).

    devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-workers

Run from the repository root in the root devbox (it provides `kubectl` and Python); standard library
only. The one world accepted is `kube-workers` and its one read is the scan's worker-pod list:

    kubectl -n homelab get pods -l app=agent-session,project=homelab \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

It authenticates as the pod's own service account, reads no Secret and no ConfigMap, and writes the
stdout to `specs/worlds/kube-workers/get.pods.homelab.agent-session.json` with these changes only,
each keeping its field: every `env[].value`, `args[]` element and `command[]` element of every
container and init container becomes "". `provenance.yaml` names the namespace, the read's argv and
file, the recording time, the recorder's commit, `recorded_by_pod` and the blanked fields.
Any other argument exits 2 before any read.
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

ISLAND = Path(__file__).resolve().parent.parent
WORLDS = ISLAND / "specs" / "worlds"
WORLD = "kube-workers"
NAMESPACE = "homelab"
FILE = "get.pods.homelab.agent-session.json"
ARGV = [
    "-n", NAMESPACE, "get", "pods",
    "-l", "app=agent-session,project=homelab",
    "--field-selector=status.phase!=Succeeded,status.phase!=Failed",
    "-o", "json",
]
BLANKED = ["env[].value", "args[]", "command[]"]
CONTAINER_LISTS = ("containers", "initContainers", "ephemeralContainers")


def blank(doc: dict) -> dict:
    """Blank every env value, args element and command element of every container; keep each field."""
    for pod in doc.get("items", []):
        spec = pod.get("spec") or {}
        for key in CONTAINER_LISTS:
            for c in spec.get(key) or []:
                for e in c.get("env") or []:
                    if "value" in e:
                        e["value"] = ""
                for field in ("args", "command"):
                    if field in c:
                        c[field] = [""] * len(c[field] or [])
    return doc


def commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ISLAND).stdout.strip()


def main(argv: list[str]) -> int:
    if argv != [WORLD]:
        print(f"record_kube_world.py: the one world this recorder records is `{WORLD}`; got {argv}", file=sys.stderr)
        return 2
    pod = os.environ.get("HOSTNAME", "")
    if not pod:
        print("record_kube_world.py: $HOSTNAME (the recording pod's name) is not set", file=sys.stderr)
        return 2
    p = subprocess.run(["kubectl", *ARGV], capture_output=True, text=True, check=False)
    if p.returncode != 0:
        sys.stderr.write(p.stderr)
        return p.returncode or 1
    doc = blank(json.loads(p.stdout))
    recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = WORLDS / WORLD
    out.mkdir(parents=True, exist_ok=True)
    (out / FILE).write_text(json.dumps(doc, indent=4, ensure_ascii=False, sort_keys=True) + "\n", "utf-8")
    lines = [
        "# Written by scripts/record_kube_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).",
        f"world: {json.dumps(WORLD)}",
        f"namespace: {json.dumps(NAMESPACE)}",
        f"recorded_at: {json.dumps(recorded_at)}",
        'recorder: "islands/scan/scripts/record_kube_world.py"',
        f"recorder_commit: {json.dumps(commit())}",
        f"recorded_by_pod: {json.dumps(pod)}",
        f"blanked: {json.dumps(BLANKED)}",
        "reads:",
        f"  - argv: {json.dumps(['kubectl', *ARGV])}",
        f"    file: {json.dumps(FILE)}",
        "",
    ]
    (out / "provenance.yaml").write_text("\n".join(lines), "utf-8")
    print(f"recorded {len(doc.get('items', []))} pod(s) into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
