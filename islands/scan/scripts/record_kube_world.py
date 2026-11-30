#!/usr/bin/env python3
"""Record one kube world of the scan island whole (specs/worlds/README.md §Recorded kube worlds).

    devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-workers
    KUBECONFIG=<repo>/tofu/kubeconfig devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-sessions

Run from the repository root in the root devbox (it provides `kubectl` and Python); standard library
only. `kubectl` reads `$KUBECONFIG`; the recorder passes no `--kubeconfig`. Exactly two worlds are
accepted, and one optional `--out <dir>` (the directory that receives the world's directory, in place of
`specs/worlds`). Any other argument, none, or more than one world exits 2 before any read.

`kube-workers` (run from a ride; `$HOSTNAME` is required) has one read, the scan's worker-pod list:

    kubectl -n homelab get pods -l app=agent-session,project=homelab \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

`kube-sessions` (run from the seat; `$HOSTNAME` is not read) has two reads, in this order: the pods of
`platform-agents` carrying `app=agent-coordinator`, all of them, then the live ones:

    kubectl -n platform-agents get pods -l app=agent-coordinator -o json
    kubectl -n platform-agents get pods -l app=agent-coordinator \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

It reads no Secret and no ConfigMap, and writes each stdout to `<out>/<world>/<file>` with these changes
only, each keeping its field: every `env[].value`, `args[]` element and `command[]` element of every
container, init container and ephemeral container becomes "", and so does a pod's
`kubectl.kubernetes.io/last-applied-configuration` annotation (it repeats the manifest, values included).
`provenance.yaml` names the namespace, the
reads' argv and file, the recording time, the recorder's commit, the blanked fields and, for
`kube-workers` only, `recorded_by_pod`. Nothing is written when a read fails, when the live list of
`kube-sessions` is empty (exit 3), or when after blanking an `env` value, `args` or `command` string
survives anywhere in an answer (exit 4).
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
SELECTOR_FIELD = "--field-selector=status.phase!=Succeeded,status.phase!=Failed"
WORLD_DEFS = {
    "kube-workers": {
        "namespace": "homelab",
        "reads": [
            ("get.pods.homelab.agent-session.json",
             ["-n", "homelab", "get", "pods", "-l", "app=agent-session,project=homelab", SELECTOR_FIELD, "-o", "json"]),
        ],
    },
    "kube-sessions": {
        "namespace": "platform-agents",
        "reads": [
            ("get.pods.platform-agents.agent-coordinator.json",
             ["-n", "platform-agents", "get", "pods", "-l", "app=agent-coordinator", "-o", "json"]),
            ("get.pods.platform-agents.agent-coordinator.live.json",
             ["-n", "platform-agents", "get", "pods", "-l", "app=agent-coordinator", SELECTOR_FIELD, "-o", "json"]),
        ],
    },
}
LAST_APPLIED = "kubectl.kubernetes.io/last-applied-configuration"
BLANKED = ["env[].value", "args[]", "command[]", f"metadata.annotations[{LAST_APPLIED}]"]
CONTAINER_LISTS = ("containers", "initContainers", "ephemeralContainers")


def blank(doc: dict) -> dict:
    """Blank every env value, args element and command element of every container, and the
    last-applied annotation (a second copy of the pod's manifest, values included); keep each field."""
    for pod in doc.get("items", []):
        annotations = (pod.get("metadata") or {}).get("annotations") or {}
        if LAST_APPLIED in annotations:
            annotations[LAST_APPLIED] = ""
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


def unblanked(node: object, key: str | None = None) -> str | None:
    """The first non-blank env value, args or command string found at any depth, or None."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == LAST_APPLIED and v:
                return "last-applied annotation"
            if k == "env" and isinstance(v, list):
                for e in v:
                    if isinstance(e, dict) and isinstance(e.get("value"), str) and e["value"]:
                        return "env value"
            found = unblanked(v, k)
            if found:
                return found
    elif isinstance(node, list):
        if key in ("args", "command") and any(isinstance(x, str) and x for x in node):
            return f"{key} string"
        for v in node:
            found = unblanked(v, None)
            if found:
                return found
    return None


def commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ISLAND).stdout.strip()


def parse(argv: list[str]) -> tuple[str, Path] | None:
    args = list(argv)
    out = WORLDS
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            return None
        out = Path(args[i + 1])
        del args[i : i + 2]
    if len(args) != 1 or args[0] not in WORLD_DEFS:
        return None
    return args[0], out


def main(argv: list[str]) -> int:
    parsed = parse(argv)
    if parsed is None:
        print(f"record_kube_world.py: usage: record_kube_world.py {{{'|'.join(WORLD_DEFS)}}} [--out <dir>]; got {argv}", file=sys.stderr)
        return 2
    world, root = parsed
    cfg = WORLD_DEFS[world]
    pod = ""
    if world == "kube-workers":
        pod = os.environ.get("HOSTNAME", "")
        if not pod:
            print("record_kube_world.py: $HOSTNAME (the recording pod's name) is not set", file=sys.stderr)
            return 2
    docs: list[dict] = []
    for _file, argv_ in cfg["reads"]:
        p = subprocess.run(["kubectl", *argv_], capture_output=True, text=True, check=False)
        if p.returncode != 0:
            sys.stderr.write(p.stderr)
            return p.returncode or 1
        docs.append(blank(json.loads(p.stdout)))
    if world == "kube-sessions" and not docs[-1].get("items"):
        print("record_kube_world.py: the live pod list is empty; a world with no live pod gives a row nothing to copy", file=sys.stderr)
        return 3
    for (file, _a), doc in zip(cfg["reads"], docs, strict=True):
        what = unblanked(doc)
        if what:
            print(f"record_kube_world.py: refusing to publish: a non-blank {what} survives in {file}", file=sys.stderr)
            return 4
    recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = root / world
    out.mkdir(parents=True, exist_ok=True)
    for (file, _a), doc in zip(cfg["reads"], docs, strict=True):
        (out / file).write_text(json.dumps(doc, indent=4, ensure_ascii=False, sort_keys=True) + "\n", "utf-8")
    lines = [
        "# Written by scripts/record_kube_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).",
        f"world: {json.dumps(world)}",
        f"namespace: {json.dumps(cfg['namespace'])}",
        f"recorded_at: {json.dumps(recorded_at)}",
        'recorder: "islands/scan/scripts/record_kube_world.py"',
        f"recorder_commit: {json.dumps(commit())}",
    ]
    if pod:
        lines.append(f"recorded_by_pod: {json.dumps(pod)}")
    lines += [f"blanked: {json.dumps(BLANKED)}", "reads:"]
    for file, argv_ in cfg["reads"]:
        lines += [f"  - argv: {json.dumps(['kubectl', *argv_])}", f"    file: {json.dumps(file)}"]
    lines.append("")
    (out / "provenance.yaml").write_text("\n".join(lines), "utf-8")
    print(f"recorded {len(docs[-1].get('items', []))} pod(s) into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
