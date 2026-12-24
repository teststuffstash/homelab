"""Command-line shim from the `context-prefetch` clause's ConfigMap part to `bundle_run.py`.

`bundle-run-adapter.py <out> <namespace> <pod> <index> <issue.md> <pr.md> <reviews.md> <arbitration.md>
<ci-failure.md>` (an empty text = the item was not fetched) makes the bundle the old clause's reads left,
runs `BundleRun.create` over the harness's `kubectl` and the real clock, prints the component's lines on
standard output, and writes `PF_CONTEXT_PRELUDE` to <out> as a shell assignment.

The one translation of an answer: the replay world records the old launcher's read of a ConfigMap's owner and
age as `<owner>|<creationTimestamp>`, and the island reads `-o json`; the answer of the stub is put in the
JSON's shape (an empty answer stays empty). It translates only: it decides nothing about the bundle.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

from launch.bundle import Bundle
from launch.bundle_run import BundleRun
from launch.pod_gate import Kubectl

ITEMS = ("pr.md", "reviews.md", "arbitration.md", "ci-failure.md")


def kubectl(argv, stdin) -> Kubectl:
    proc = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, check=False)
    out = proc.stdout
    if proc.returncode == 0 and "configmap" in argv and "get" in argv and out.strip():
        owner, _, born = out.strip().partition("|")
        meta: dict = {"creationTimestamp": born}
        if owner:
            meta["ownerReferences"] = [{"kind": "Pod", "name": owner}]
        out = json.dumps({"metadata": meta})
    return Kubectl(proc.returncode, out, proc.stderr)


def main(argv: list[str]) -> int:
    out, namespace, pod, index, issue_md, *optional = argv
    lines = tuple(ln for ln in index.splitlines() if ln)
    files = [("index.txt", "".join(f"{ln}\n" for ln in lines)), ("issue.md", issue_md)]
    files += [(name, text) for name, text in zip(ITEMS, optional, strict=True) if text]
    created = BundleRun(kubectl, time.time).create(namespace, pod, Bundle(lines, tuple(files)))
    for line in created.lines:
        print(line, flush=True)
    Path(out).write_text(f"PF_CONTEXT_PRELUDE={shlex.quote(created.command_text)}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
