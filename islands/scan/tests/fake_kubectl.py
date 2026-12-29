"""The island's fake `kubectl`: serves ONE recorded kube world to a process (specs/worlds/README.md §Recorded kube worlds).

Put first on PATH as `kubectl` by `tests/kube_world.py` (never run by hand). It reads the serving plan
the helper wrote (`$FAKE_KUBECTL_PLAN`: the world dir, its reads, the case's faults) and appends one
JSON line per call to `$FAKE_KUBECTL_LOG`.

- The key of a read is its verb and resource (`get pods`) and the values of `-n`/`--namespace`,
  `-l`/`--selector`, `--field-selector` and `-o`/`--output`. Flag order, and whether a flag stands before
  or after the verb, do not matter; `--kubeconfig` and `--context` are ignored.
- A call whose key equals a recorded read's is answered with that read's file bytes.
- A label-selected list of workflows (`get workflows -l <selector>`) that no read holds is answered from the recorded
  unselected list of the same namespace and output (`get workflows.argoproj.io`) with the selector applied to its
  items: `key!=value`, `key=value`, `key==value`, `key` and `!key`, joined by commas; an item without the label
  matches `key!=value`, as on a cluster. The call is logged with that read's file.
- Any other call exits 2 and names the read; the helper fails the case.
- A write verb (`WRITE_VERBS`) is answered only when the world declares it (`writes` of the plan: an `op`, the
  `kubectl` argv with `{name}` for the object's name, an `exit`). A call is the declared write whose argv has the
  same first positional word, the same `-n` value and the same number of further positional words, each equal
  to the call's or written `{name}`; `-f` and `--filename` take a value, and a declaration holding `-f -` is
  matched only by a call holding `-f -`. No other flag is compared.
- A declared write prints nothing on stdout and exits with the declaration's `exit` (for `-f -` it first reads
  standard input to the end). It is recorded as `{"argv", "kind": "write", "op"}` plus `name` (a `{name}`) and
  `stdin` (a `-f -`). A `fail` fault naming the op replaces its `occurrence`-th answer: stderr text, exit 1.
- `wait` is in `WRITE_VERBS`: it writes nothing, but no world records its answer, so a world declares it like a write
  and the fake answers it by the declared exit status. A declaration word holding `{name}` with other text around
  it (`pod/{name}`) matches a call word with the same text before and after; the rest of that word is the name
  (`pod/x` matches, `pods/x` and `pod/` do not).
- A write nothing declares exits 2, is recorded with `"unrecorded": true` and named on stderr, in any world.
- Nothing is applied: a read after a write is answered with the recorded bytes.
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
WRITE_VERBS = ("create", "apply", "delete", "patch", "label", "annotate", "replace", "edit", "scale", "exec", "wait")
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


VALUE_FLAGS = ("-n", "--namespace", "-l", "--selector", "-o", "--output", "--kubeconfig", "--context", "-f", "--filename",
               "--field-selector")


def write_shape(argv: list[str]) -> tuple[list[str], str, bool]:
    """(positional words, the -n value, whether the call holds `-f -`) of one call."""
    positional: list[str] = []
    ns = ""
    stdin = False
    it = iter(argv)
    for a in it:
        if a in VALUE_FLAGS:
            v = next(it, "")
            if a in ("-n", "--namespace"):
                ns = v
            elif a in ("-f", "--filename") and v == "-":
                stdin = True
        elif a.startswith("--"):
            name, eq, v = a.partition("=")
            if eq and name == "--namespace":
                ns = v
            elif eq and name == "--filename" and v == "-":
                stdin = True
        elif a.startswith("-n") and len(a) > 2:
            ns = a[2:]
        elif a == "-f-":
            stdin = True
        elif not a.startswith("-"):
            positional.append(a)
    return positional, ns, stdin


def match_write(plan: dict, argv: list[str]) -> tuple[dict, str | None] | None:
    """The declared write this call is, with the word that matched `{name}`, or None."""
    pos, ns, stdin = write_shape(argv)
    for w in plan.get("writes", []):
        dpos, dns, dstdin = write_shape(w["argv"][1:])
        if dpos[:1] != pos[:1] or dns != ns or len(dpos) != len(pos) or (dstdin and not stdin):
            continue
        name = None
        ok = True
        for d, c in zip(dpos[1:], pos[1:], strict=True):
            if d == "{name}":
                name = c
            elif "{name}" in d:
                pre, _, post = d.partition("{name}")
                rest = c[len(pre) : len(c) - len(post)] if post else c[len(pre):]
                if len(c) > len(pre) + len(post) and c.startswith(pre) and c.endswith(post):
                    name = rest
                else:
                    ok = False
            elif d != c:
                ok = False
        if ok:
            return w, name
    return None


def matches(labels: dict, selector: str) -> bool:
    """Whether an object's labels satisfy a label selector of equality-based terms and bare keys."""
    for term in (t.strip() for t in selector.split(",") if t.strip()):
        if "!=" in term:
            k, _, v = term.partition("!=")
            ok = labels.get(k.strip()) != v.strip()
        elif "=" in term:
            k, _, v = term.partition("==" if "==" in term else "=")
            ok = labels.get(k.strip()) == v.strip()
        elif term.startswith("!"):
            ok = term[1:] not in labels
        else:
            ok = term in labels
        if not ok:
            return False
    return True


def workflow_resource(resource: str) -> bool:
    return resource in ("workflows", "workflows.argoproj.io")


def selected_read(plan: dict, key: tuple[str, ...]) -> dict | None:
    """The recorded unselected workflow list a label-selected `get workflows` is answered from, or None."""
    verb, resource, ns, selector, field_selector, output = key
    if verb != "get" or not workflow_resource(resource) or not selector or field_selector:
        return None
    for r in plan["reads"]:
        v, res, n, sel, fsel, out = read_key(r["argv"][1:])
        if (v, n, out) == (verb, ns, output) and workflow_resource(res) and not sel and not fsel:
            return r
    return None


def log(path: str, entry: dict) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def main(argv: list[str]) -> int:
    plan = json.loads(Path(os.environ["FAKE_KUBECTL_PLAN"]).read_text("utf-8"))
    logfile = os.environ["FAKE_KUBECTL_LOG"]
    key = read_key(argv)
    entry: dict = {"argv": argv}
    if write_shape(argv)[0][:1] and write_shape(argv)[0][0] in WRITE_VERBS:
        hit = match_write(plan, argv)
        if hit is None:
            log(logfile, {**entry, "kind": "write", "unrecorded": True})
            print(f"fake kubectl: `kubectl {' '.join(argv)}` is a write; the world declares no such write", file=sys.stderr)
            return UNRECORDED
        decl, name = hit
        rec = {**entry, "kind": "write", "op": decl["op"]}
        if name is not None:
            rec["name"] = name
        if write_shape(decl["argv"][1:])[2]:
            rec["stdin"] = sys.stdin.read()
        seen_w = 1
        if Path(logfile).exists():
            seen_w += sum(1 for line in Path(logfile).read_text().splitlines() if json.loads(line).get("op") == decl["op"])
        log(logfile, rec)
        for f in plan["faults"]:
            if f["target"] == decl["op"] and f["kind"] == "fail" and f["occurrence"] in (None, seen_w):
                sys.stderr.write(f["stderr"] if f.get("stderr") is not None else FAIL_STDERR)
                return 1
        return int(decl["exit"])
    read = next((r for r in plan["reads"] if read_key(r["argv"][1:]) == key), None)
    selector = ""
    if read is None:
        read = selected_read(plan, key)
        selector = key[3] if read is not None else ""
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
    if selector:
        data = json.loads(body)
        data["items"] = [i for i in data["items"] if matches((i.get("metadata") or {}).get("labels") or {}, selector)]
        body = json.dumps(data, separators=(",", ":")) + "\n"
    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
