#!/usr/bin/env python3
"""Record one kube world of the scan island whole (specs/worlds/README.md §Recorded kube worlds).

    devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-workers
    KUBECONFIG=<repo>/tofu/kubeconfig devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-sessions
    KUBECONFIG=<repo>/tofu/kubeconfig devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-workflows
    KUBECONFIG=<repo>/tofu/kubeconfig devbox run -- python3 islands/scan/scripts/record_kube_world.py kube-reviewers

Run from the repository root in the root devbox (it provides `kubectl` and Python); standard library
only. `kubectl` reads `$KUBECONFIG`; the recorder passes no `--kubeconfig`. Exactly four worlds (`kube-workers`,
`kube-sessions`, `kube-workflows`, `kube-reviewers`) are accepted, and one optional `--out <dir>` (the directory that receives the world's directory, in place of
`specs/worlds`). `kube-sessions --add writes`, `kube-reviewers --add writes` and `kube-workflows --add writes` write the world's declarations (its writes and its wait) as the last block of its `provenance.yaml`, replacing the block it finds there, and performs no read. Any other argument, none, or more than one world exits 2 before any read.

`kube-workers` (run from a ride; `$HOSTNAME` is required) has one read, the scan's worker-pod list:

    kubectl -n homelab get pods -l app=agent-session,project=homelab \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

`kube-sessions` (run from the seat; `$HOSTNAME` is not read) has two reads, in this order: the pods of
`platform-agents` carrying `app=agent-coordinator`, all of them, then the live ones:

    kubectl -n platform-agents get pods -l app=agent-coordinator -o json
    kubectl -n platform-agents get pods -l app=agent-coordinator \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

`kube-workflows` (run from the seat; `$HOSTNAME` is not read) has one read, the Argo Workflow objects of
`platform-agents` as one list, written to `get.workflows.platform-agents.json`, and declares one write, the delete of a
workflow by name (`delete-workflow`, `--add writes`):

    kubectl -n platform-agents get workflows.argoproj.io -o json

`kube-reviewers` (run from the seat; `$HOSTNAME` is not read) has one read, the live reviewer pods of `platform-agents` as the review reflex's run lists them, and declares one write, the reap of finished reviewer pods (`--add writes`):

    kubectl -n platform-agents get pods -l app=agent-reviewer \
        --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json

Besides the pod-world blanking (the last-applied annotation of every item) it blanks, keeping each field and
list length, the env values, args, command, script source, podSpecPatch, resource manifest and parameter
values of every template (`spec.templates`, `status.storedWorkflowTemplateSpec.templates`,
`status.storedTemplates`), `spec.podSpecPatch`, the stored spec's podSpecPatch and argument values,
`status.message` and each node's `message`, `outputs.result` and parameter values. `spec.arguments.parameters`
is kept as read. Exit 3 when the list holds no cron-submitted item (label `workflows.argoproj.io/cron-workflow`)
or no Sensor-submitted one (label `events.argoproj.io/sensor`); exit 4 when a non-empty `source`,
`podSpecPatch`, `manifest`, `message` or `result` string, or a `parameters[]` value or default outside
the item's own `spec.arguments`, survives anywhere.

It reads no Secret and no ConfigMap, and writes each stdout to `<out>/<world>/<file>` with these changes
only, each keeping its field: every `env[].value`, `args[]` element and `command[]` element of every
container, init container and ephemeral container becomes "", and so does a pod's
`kubectl.kubernetes.io/last-applied-configuration` annotation (it repeats the manifest, values included).
`provenance.yaml` names the namespace, the
reads' argv and file, the recording time, the recorder's commit, the blanked fields, for
`kube-workers` only `recorded_by_pod`, and for `kube-sessions`, `kube-reviewers` and `kube-workflows` the declared writes (`writes`). Nothing is written when a read fails, when the live list of
`kube-sessions` or `kube-reviewers` is empty (exit 3), or when after blanking an `env` value, `args` or `command` string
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
    "kube-reviewers": {
        "namespace": "platform-agents",
        "reads": [
            ("get.pods.platform-agents.agent-reviewer.live.json",
             ["-n", "platform-agents", "get", "pods", "-l", "app=agent-reviewer", SELECTOR_FIELD, "-o", "json"]),
        ],
    },
    "kube-workflows": {
        "namespace": "platform-agents",
        "reads": [
            ("get.workflows.platform-agents.json",
             ["-n", "platform-agents", "get", "workflows.argoproj.io", "-o", "json"]),
        ],
    },
}
WRITES = {
    "kube-workflows": [
        ("delete-workflow", ["kubectl", "-n", "platform-agents", "delete", "workflow", "{name}", "--ignore-not-found"]),
    ],
    "kube-reviewers": [
        ("reap-finished", ["kubectl", "-n", "platform-agents", "delete", "pod", "-l", "app=agent-reviewer", "--field-selector", "status.phase==Succeeded", "--ignore-not-found"]),
    ],
    "kube-sessions": [
        ("create-pod", ["kubectl", "-n", "platform-agents", "create", "-f", "-"]),
        ("delete-pod", ["kubectl", "-n", "platform-agents", "delete", "pod", "{name}", "--ignore-not-found"]),
        ("wait-ready", ["kubectl", "-n", "platform-agents", "wait", "--for=condition=Ready", "pod/{name}", "--timeout=180s"]),
    ],
}
LAST_APPLIED = "kubectl.kubernetes.io/last-applied-configuration"
BLANKED = ["env[].value", "args[]", "command[]", f"metadata.annotations[{LAST_APPLIED}]"]
WORKFLOW_BLANKED = [
    "env[].value", "args[]", "command[]", f"metadata.annotations[{LAST_APPLIED}]", "script.source", "podSpecPatch",
    "resource.manifest", "templates.inputs/outputs.parameters[].value|default",
    "status.storedWorkflowTemplateSpec.arguments.parameters[].value", "status.message", "status.nodes.*.message",
    "status.nodes.*.outputs.result", "status.nodes.*.inputs/outputs.parameters[].value|default",
]
CONTAINER_LISTS = ("containers", "initContainers", "ephemeralContainers")
CRON_LABEL = "workflows.argoproj.io/cron-workflow"
SENSOR_LABEL = "events.argoproj.io/sensor"
SECRET_STRING_KEYS = ("source", "podSpecPatch", "manifest", "message", "result")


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


def _blank_key(d: object, key: str) -> None:
    if isinstance(d, dict) and key in d:
        d[key] = ""


def _blank_params(d: object) -> None:
    for e in (d or {}).get("parameters") or [] if isinstance(d, dict) else []:
        _blank_key(e, "value")
        _blank_key(e, "default")


def _blank_container(c: object) -> None:
    if not isinstance(c, dict):
        return
    for e in c.get("env") or []:
        _blank_key(e, "value")
    for field in ("args", "command"):
        if field in c:
            c[field] = [""] * len(c[field] or [])


def _blank_template(t: object) -> None:
    if not isinstance(t, dict):
        return
    for key in ("container", "script"):
        _blank_container(t.get(key))
    _blank_key(t.get("script"), "source")
    for key in ("initContainers", "sidecars"):
        for c in t.get(key) or []:
            _blank_container(c)
    _blank_key(t, "podSpecPatch")
    _blank_key(t.get("resource"), "manifest")
    _blank_params(t.get("inputs"))
    _blank_params(t.get("outputs"))


def blank_workflows(doc: dict) -> dict:
    """`blank()`, then the Workflow places: templates, spec, status (see the module docstring); keep each field."""
    blank(doc)
    for wf in doc.get("items", []):
        spec = wf.get("spec") or {}
        for t in spec.get("templates") or []:
            _blank_template(t)
        _blank_key(spec, "podSpecPatch")
        status = wf.get("status") or {}
        for t in (status.get("storedTemplates") or {}).values():
            _blank_template(t)
        stored = status.get("storedWorkflowTemplateSpec") or {}
        for t in stored.get("templates") or []:
            _blank_template(t)
        _blank_key(stored, "podSpecPatch")
        for e in ((stored.get("arguments") or {}).get("parameters") or []):
            _blank_key(e, "value")
        _blank_key(status, "message")
        for n in (status.get("nodes") or {}).values():
            _blank_key(n, "message")
            _blank_key(n.get("outputs"), "result")
            _blank_params(n.get("inputs"))
            _blank_params(n.get("outputs"))
    return doc


def unblanked_workflows(node: object, key: str | None = None, path: tuple = ()) -> str | None:
    """The first surviving source/podSpecPatch/manifest/message/result string or parameter value, at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in SECRET_STRING_KEYS and isinstance(v, str) and v:
                return f"{k} string"
            found = unblanked_workflows(v, k, (*path, k))
            if found:
                return found
    elif isinstance(node, list):
        if key == "parameters" and path != ("items", "spec", "arguments", "parameters"):
            for e in node:
                if isinstance(e, dict) and any(isinstance(e.get(f), str) and e[f] for f in ("value", "default")):
                    return "parameter value"
        for v in node:
            found = unblanked_workflows(v, None, path)
            if found:
                return found
    return None


def has_label(doc: dict, label: str) -> bool:
    return any(label in ((i.get("metadata") or {}).get("labels") or {}) for i in doc.get("items", []))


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


def write_lines(world: str) -> list[str]:
    lines = ["writes:"]
    for op, argv_ in WRITES.get(world, []):
        lines += [f"  - op: {json.dumps(op)}", f"    argv: {json.dumps(argv_)}", "    exit: 0"]
    return lines


def add_writes(world: str, root: Path) -> int:
    path = root / world / "provenance.yaml"
    if not path.is_file():
        print(f"record_kube_world.py: {path} is absent; record the world first", file=sys.stderr)
        return 1
    text = path.read_text("utf-8")
    kept: list[str] = []
    for line in text.splitlines():
        if line == "writes:":
            break
        kept.append(line)
    path.write_text("".join(f"{line}\n" for line in kept) + "\n".join(write_lines(world)) + "\n", "utf-8")
    return 0


def parse(argv: list[str]) -> tuple[str, Path, bool] | None:
    args = list(argv)
    out = WORLDS
    add = False
    if "--add" in args:
        i = args.index("--add")
        if i + 1 >= len(args) or args[i + 1] != "writes":
            return None
        add = True
        del args[i : i + 2]
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            return None
        out = Path(args[i + 1])
        del args[i : i + 2]
    if len(args) != 1 or args[0] not in WORLD_DEFS:
        return None
    if add and args[0] not in WRITES:
        return None
    return args[0], out, add


def main(argv: list[str]) -> int:
    parsed = parse(argv)
    if parsed is None:
        print(f"record_kube_world.py: usage: record_kube_world.py {{{'|'.join(WORLD_DEFS)}}} [--add writes] [--out <dir>]; got {argv}", file=sys.stderr)
        return 2
    world, root, add = parsed
    if add:
        return add_writes(world, root)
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
        docs.append((blank_workflows if world == "kube-workflows" else blank)(json.loads(p.stdout)))
    if world in ("kube-sessions", "kube-reviewers") and not docs[-1].get("items"):
        print("record_kube_world.py: the live pod list is empty; a world with no live pod gives a row nothing to copy", file=sys.stderr)
        return 3
    if world == "kube-workflows" and not (has_label(docs[0], CRON_LABEL) and has_label(docs[0], SENSOR_LABEL)):
        print(f"record_kube_world.py: the list lacks an item labelled {CRON_LABEL} or one labelled {SENSOR_LABEL}; a row has nothing to copy", file=sys.stderr)
        return 3
    for (file, _a), doc in zip(cfg["reads"], docs, strict=True):
        what = unblanked(doc) or (unblanked_workflows(doc) if world == "kube-workflows" else None)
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
    lines += [f"blanked: {json.dumps(WORKFLOW_BLANKED if world == 'kube-workflows' else BLANKED)}", "reads:"]
    for file, argv_ in cfg["reads"]:
        lines += [f"  - argv: {json.dumps(['kubectl', *argv_])}", f"    file: {json.dumps(file)}"]
    lines += write_lines(world) if world in WRITES else []
    lines.append("")
    (out / "provenance.yaml").write_text("\n".join(lines), "utf-8")
    print(f"recorded {len(docs[-1].get('items', []))} {'workflow' if world == 'kube-workflows' else 'pod'}(s) into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
