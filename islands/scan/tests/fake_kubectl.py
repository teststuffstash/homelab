"""The island's fake `kubectl`: serves ONE recorded kube world to a process (specs/worlds/README.md §Recorded kube worlds).

Put first on PATH as `kubectl` by `tests/kube_world.py` (never run by hand). It reads the serving plan
the helper wrote (`$FAKE_KUBECTL_PLAN`: the world dir, its reads, the case's faults) and appends one
JSON line per call to `$FAKE_KUBECTL_LOG`.

- The key of a read is its verb and resource (`get pods`) and the values of `-n`/`--namespace`,
  `-l`/`--selector`, `--field-selector` and `-o`/`--output`. Flag order, and whether a flag stands before
  or after the verb, do not matter; `--kubeconfig` and `--context` are ignored.
- A call whose key equals a recorded read's is answered with that read's file bytes.
- Any other call exits 2 and names the read; the helper fails the case.
- Any write verb exits 2: the world declares no write.
- A fault the case injected replaces the answer: a failing call, a non-JSON body, or the answer with one
  named field absent.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

UNRECORDED = 2
NON_JSON_BODY = "upstream connect error or disconnect/reset before headers\n"
FAIL_STDERR = "Unable to connect to the server: dial tcp: i/o timeout\n"
WRITE_VERBS = ("create", "apply", "delete", "patch", "label", "annotate", "replace", "edit", "scale", "exec")
IGNORED = ("--kubeconfig", "--context")  # flags that take a value and are not part of the key
KEYED = {"-n": "namespace", "--namespace": "namespace", "-l": "selector", "--selector": "selector",
         "--field-selector": "field_selector", "-o": "output", "--output": "output"}


def read_key(argv: list[str]) -> tuple[str, ...]:
    """(verb, resource, namespace, selector, field-selector, output) of one call, in any flag order."""
    vals = {"namespace": "", "selector": "", "field_selector": "", "output": ""}
    positional: list[str] = []
    it = iter(argv)
    for a in it:
        name, eq, inline = a.partition("=")
        if a.startswith("--") and eq:
            if name in KEYED:
                vals[KEYED[name]] = inline
            continue
        if a in KEYED:
            vals[KEYED[a]] = next(it, "")
        elif a in IGNORED:
            next(it, None)
        elif a.startswith("-n") and len(a) > 2 and not a.startswith("--"):
            vals["namespace"] = a[2:]
        elif a.startswith("-l") and len(a) > 2 and not a.startswith("--"):
            vals["selector"] = a[2:]
        elif a.startswith("-o") and len(a) > 2 and not a.startswith("--"):
            vals["output"] = a[2:]
        elif not a.startswith("-"):
            positional.append(a)
    verb, resource = (positional + ["", ""])[:2]
    return (verb, resource, vals["namespace"], vals["selector"], vals["field_selector"], vals["output"])


def log(path: str, entry: dict) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def main(argv: list[str]) -> int:
    plan = json.loads(Path(os.environ["FAKE_KUBECTL_PLAN"]).read_text("utf-8"))
    logfile = os.environ["FAKE_KUBECTL_LOG"]
    key = read_key(argv)
    entry: dict = {"argv": argv}
    if key[0] in WRITE_VERBS:
        log(logfile, {**entry, "unrecorded": True})
        print(f"fake kubectl: `kubectl {' '.join(argv)}` is a write; the world declares no write", file=sys.stderr)
        return UNRECORDED
    read = next((r for r in plan["reads"] if read_key(r["argv"][1:]) == key), None)
    if read is None:
        log(logfile, {**entry, "unrecorded": True})
        print(f"fake kubectl: the world holds no answer for `kubectl {' '.join(argv)}`", file=sys.stderr)
        return UNRECORDED
    file = read["file"]
    seen = sum(1 for line in Path(logfile).read_text().splitlines() if json.loads(line).get("file") == file) + 1 if Path(logfile).exists() else 1
    log(logfile, {**entry, "file": file})
    body = (Path(plan["world"]) / file).read_text("utf-8")
    for f in plan["faults"]:
        if f["target"] != file or f["occurrence"] not in (None, seen):
            continue
        if f["kind"] == "fail":
            sys.stderr.write(f["stderr"] if f.get("stderr") is not None else FAIL_STDERR)
            return 1
        if f["kind"] == "non-json":
            body = NON_JSON_BODY
        elif f["kind"] == "absent":
            data = json.loads(body)
            node = data
            for k in f["field"][:-1]:
                node = node[k]
            del node[f["field"][-1]]
            body = json.dumps(data, separators=(",", ":")) + "\n"
    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
