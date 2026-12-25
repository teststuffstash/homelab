"""The launcher shadow's comparison — LAUNCH-SWITCH-RIDE-SHADOW (specs/launcher-switch.md).

Run by `islands/launch/bin/launcher.sh` as `python3 -m launch.launcher_compare --out FILE --old-answer VALUE
--old OLD_JSON --plan PLAN_FILE --admission ADMISSION_FILE`: the old launcher's answer (`pod` or its exit
code), its manifest as JSON, the plan run's answer file and the admission file the plan run was given.
Standard library and this island only; it parses at Python 3.11's grammar.

The two pods are compared by fact. A difference an island page has ruled is taken out before the two sides of
a fact are held together, and the fact is named as ruled. The answer goes back in the `--out` file as records
`NAME NUL VALUE NUL`: `RESULT` (`match`, `differs`, `no-plan` or `unreadable`), `FACTS`, `RULED`, any number
of `LINE` (a `difference` line each) and `END` last. A file without `END` is no answer.
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
import os
import re
import shlex
import sys
from typing import Any

from launch.gateway_admit import PULL_PRELUDE
from launch.launch_run import read_answer
from launch.plan_run import read_admission

# schema `shadow.facts`: the order they are named in
FACTS = ("outcome", "name", "labels", "placement", "containers", "image", "env", "mounts", "files", "command",
         "other")

AGENT = "agent"
SIDECAR = "dind"
RECIPE = "/tmp/fix-recipe.yaml"
# schema `shadow.ruled`
OLD_LABELS = ("homelab.teststuff.net/subscription-session", "homelab.teststuff.net/rail")
OLD_VARIABLES = ("AGENT_REPORT_URL", "AGENT_SESSION_KEY", "OPENROUTER_KEY_HASH")
CONFIG_VARIABLE = "OPENCODE_CONFIG"
CLOCK = "AGENT_DISPATCH_EPOCH"
TOML_OLD, TOML_NEW = "/docker-run/buildkitd.toml", "/run/buildkitd.toml"
BASE_LINE = "- **Base branch: "
OLD_WORDS = "mkdir -p /work/context;"
NEW_WORDS = "OPENCODE_CONFIG=/tmp/opencode-session.json"

PLACEMENT = ("affinity", "tolerations", "nodeSelector", "runtimeClassName", "hostAliases")
_WRITE = re.compile(r"printf '%s' '([A-Za-z0-9+/=]*)' \| base64 -d > ([^\s;&|]+)(?:;[ \t]*)?")

# fact → (the old side, the island's side, whether a ruled difference was taken out)
Sides = tuple[Any, Any, bool]


def _key(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _unordered(items: list[Any] | None) -> list[Any]:
    return sorted(items or [], key=_key)


def _reference(ref: str | None) -> str | None:
    """An image reference with a digest is its repository and digest; the tag between them says nothing."""
    if not ref or "@" not in ref:
        return ref
    name, digest = ref.split("@", 1)
    head, slash, last = name.rpartition("/")
    return f"{head}{slash}{last.split(':', 1)[0]}@{digest}"


def _containers(pod: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    spec = pod["spec"]
    return [(kind, c) for kind in ("initContainers", "containers") for c in spec.get(kind) or []]


def _agent(pod: dict[str, Any]) -> dict[str, Any]:
    return next((c for c in pod["spec"].get("containers") or [] if c.get("name") == AGENT), {})


def _labels(old: dict[str, Any], new: dict[str, Any]) -> Sides:
    a, b = ({"labels": dict(p["metadata"].get("labels") or {}),
             "annotations": dict(p["metadata"].get("annotations") or {})} for p in (old, new))
    ruled = False
    for name in OLD_LABELS:
        if name in a["labels"] and name not in b["labels"]:
            del a["labels"][name]
            ruled = True
    return a, b, ruled


def _placement(pod: dict[str, Any]) -> dict[str, Any]:
    spec = pod["spec"]
    out = {k: spec.get(k) or None for k in PLACEMENT}
    for k in ("tolerations", "hostAliases"):
        out[k] = _unordered(spec.get(k))
    return out


def _sidecar_script(script: str) -> tuple[list[str], list[str]]:
    """(the lines that are commands, the lines that are a comment)."""
    lines = script.splitlines()
    return ([ln for ln in lines if not ln.lstrip().startswith("#")],
            [ln for ln in lines if ln.lstrip().startswith("#")])


def _other_containers(pod: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {kind: [c.get("name") for c in pod["spec"].get(kind) or []]
                           for kind in ("initContainers", "containers")}
    for kind, container in _containers(pod):
        if kind == "containers" and container.get("name") == AGENT:
            continue
        one = {k: v for k, v in container.items() if k not in ("volumeMounts", "volumeDevices")}
        if "image" in one:
            one["image"] = _reference(one["image"])
        if "env" in one:
            one["env"] = _unordered(one["env"])
        out[f"{kind}/{container.get('name')}"] = one
    return out


def _sidecar(old: dict[str, Any], new: dict[str, Any]) -> Sides:
    a, b = _other_containers(old), _other_containers(new)
    key = f"initContainers/{SIDECAR}"
    ruled = False
    if a.get(key, {}).get("args") and b.get(key, {}).get("args"):
        old_script, new_script = a[key]["args"][0], b[key]["args"][0]
        if TOML_OLD in old_script and TOML_OLD not in new_script and TOML_NEW in new_script:
            old_script = old_script.replace(TOML_OLD, TOML_NEW)
            ruled = True
        old_lines, old_comments = _sidecar_script(old_script)
        new_lines, new_comments = _sidecar_script(new_script)
        ruled = ruled or old_comments != new_comments
        a[key] = {**a[key], "args": [old_lines, *a[key]["args"][1:]]}
        b[key] = {**b[key], "args": [new_lines, *b[key]["args"][1:]]}
    return a, b, ruled


def _variables(pod: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for entry in _agent(pod).get("env") or []:
        out.setdefault(entry["name"], []).append({k: v for k, v in entry.items() if k != "name"})
    return out


def _env(old: dict[str, Any], new: dict[str, Any]) -> Sides:
    a, b = _variables(old), _variables(new)
    ruled = False
    for name in OLD_VARIABLES:
        if name in a and name not in b:
            del a[name]
            ruled = True
    if CONFIG_VARIABLE in a and CONFIG_VARIABLE not in b:
        value = a[CONFIG_VARIABLE][-1].get("value")
        if f"{CONFIG_VARIABLE}={value} " in _script(new)[1]:
            del a[CONFIG_VARIABLE]
            ruled = True
    if CLOCK in a and CLOCK in b and a[CLOCK] != b[CLOCK]:
        del a[CLOCK], b[CLOCK]
        ruled = True
    return a, b, ruled


def _mounts(pod: dict[str, Any]) -> dict[str, Any]:
    """`container path` → what is mounted there: the mount and its volume's source, the volume's name apart."""
    sources = {v["name"]: {k: x for k, x in v.items() if k != "name"} for v in pod["spec"].get("volumes") or []}
    out: dict[str, Any] = {}
    for _kind, container in _containers(pod):
        for field, path in (("volumeMounts", "mountPath"), ("volumeDevices", "devicePath")):
            for mount in container.get(field) or []:
                source = copy.deepcopy(sources.get(mount["name"]))
                if source and "image" in source:
                    source["image"]["reference"] = _reference(source["image"].get("reference"))
                out[f"{container.get('name')} {mount[path]}"] = {
                    "mount": {k: v for k, v in mount.items() if k not in ("name", path)},
                    "as": field, "source": source}
    return out


def _script(pod: dict[str, Any]) -> tuple[list[str], str]:
    """The `agent`'s argument words before its script, and the script (the word after `-c`)."""
    agent = _agent(pod)
    words = [*(agent.get("command") or []), *(agent.get("args") or [])]
    if len(words) >= 2 and words[-2] == "-c":
        return words[:-1], words[-1]
    return words, ""


def _files(script: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for found in _WRITE.finditer(script):
        try:
            text = base64.b64decode(found[1], validate=True).decode("utf-8", errors="surrogateescape")
        except (binascii.Error, ValueError):
            text = found[1]
        out.setdefault(found[2], []).append(text)
    return out


def _recipe(text: str) -> tuple[list[str], list[str]]:
    """(the lines that count, what of the recipe is ruled: the lines taken out and the blanks at a line's end)."""
    kept: list[str] = []
    ruled: list[str] = []
    for line in text.split("\n"):
        bare = line.rstrip()
        if bare.strip() in ("", ">") or bare.lstrip().startswith(BASE_LINE):
            ruled.append(line)
            continue
        if bare != line:
            ruled.append(line[len(bare):])
        kept.append(bare)
    return kept, ruled


def _written(old: dict[str, Any], new: dict[str, Any]) -> Sides:
    a: dict[str, Any] = _files(_script(old)[1])
    b: dict[str, Any] = _files(_script(new)[1])
    ruled = False
    if RECIPE in a and RECIPE in b and a[RECIPE] != b[RECIPE]:
        old_sides = [_recipe(t) for t in a[RECIPE]]
        new_sides = [_recipe(t) for t in b[RECIPE]]
        a[RECIPE] = [kept for kept, _ in old_sides]
        b[RECIPE] = [kept for kept, _ in new_sides]
        ruled = a[RECIPE] == b[RECIPE] or [r for _, r in old_sides] != [r for _, r in new_sides]
    return a, b, ruled


def _words(script: str) -> list[str] | str:
    """The script as shell words; a text the splitter cannot read stays a text."""
    lexer = shlex.shlex(script, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return script


def _command(old: dict[str, Any], new: dict[str, Any], prelude: str) -> Sides:
    (old_argv, a), (new_argv, b) = _script(old), _script(new)
    a, b = _WRITE.sub("", a), _WRITE.sub("", b)
    ruled = False
    if OLD_WORDS in a and OLD_WORDS not in b:
        a = a.replace(OLD_WORDS, "")
        ruled = True
    if NEW_WORDS in b and NEW_WORDS not in a:
        b = b.replace(NEW_WORDS + " ", "")
        ruled = True
    if prelude and prelude != PULL_PRELUDE and prelude in a and PULL_PRELUDE in b and PULL_PRELUDE not in a:
        a, b = a.replace(prelude, "", 1), b.replace(PULL_PRELUDE, "", 1)
        ruled = True
    return [old_argv, _words(a)], [new_argv, _words(b)], ruled


def _other(pod: dict[str, Any]) -> dict[str, Any]:
    """The manifest without everything another fact names."""
    rest = copy.deepcopy(pod)
    for name in ("name", "namespace", "labels", "annotations"):
        rest["metadata"].pop(name, None)
    spec = rest["spec"]
    for name in (*PLACEMENT, "initContainers", "containers", "volumes"):
        spec.pop(name, None)
    agent = copy.deepcopy(_agent(pod))
    for name in ("name", "image", "env", "volumeMounts", "volumeDevices", "args", "command"):
        agent.pop(name, None)
    mounted = {m["name"] for _k, c in _containers(pod)
               for m in [*(c.get("volumeMounts") or []), *(c.get("volumeDevices") or [])]}
    loose = [{k: v for k, v in vol.items() if k != "name"}
             for vol in pod["spec"].get("volumes") or [] if vol["name"] not in mounted]
    return {**rest, AGENT: agent, "unmounted volumes": _unordered(loose)}


def sides(old: dict[str, Any], new: dict[str, Any], prelude: str) -> dict[str, Sides]:
    """Every fact of two manifests but `outcome`."""
    name = tuple([p["metadata"].get("name"), p["metadata"].get("namespace")] for p in (old, new))
    return {
        "name": (name[0], name[1], False),
        "labels": _labels(old, new),
        "placement": (_placement(old), _placement(new), False),
        "containers": _sidecar(old, new),
        "image": (_reference(_agent(old).get("image")), _reference(_agent(new).get("image")), False),
        "env": _env(old, new),
        "mounts": (_mounts(old), _mounts(new), False),
        "files": _written(old, new),
        "command": _command(old, new, prelude),
        "other": (_other(old), _other(new), False),
    }


def _one_line(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    return text.replace("\r", " ").replace("\n", " ⏎ ").replace("\0", " ")[:300]


def _detail(old: Any, new: Any) -> tuple[str, str]:
    """Of two mappings only the entries that differ, so the cut text shows the difference."""
    if isinstance(old, dict) and isinstance(new, dict):
        keys = [k for k in {**old, **new} if old.get(k) != new.get(k) or (k in old) != (k in new)]
        old, new = ({k: side[k] for k in keys if k in side} for side in (old, new))
    return _one_line(old), _one_line(new)


Answer = tuple[str, list[str], list[str], dict[str, tuple[str, str]]]


def compare(old_answer: str, old_file: str, plan_file: str, admission_file: str) -> Answer:
    """(result, counted facts, ruled facts, counted fact → (old text, new text))."""
    records = read_answer(plan_file)
    if records is None:
        return "no-plan", [], [], {}
    plan = dict(records)
    planned, pod = plan["OUTCOME"] == "planned", old_answer == "pod"
    if pod != planned or (not pod and plan.get("EXIT") != old_answer):
        new = "planned" if planned else f"{plan['OUTCOME']} {plan.get('EXIT', '')}"
        return "differs", ["outcome"], [], {"outcome": (old_answer, new)}
    if not pod:
        return "match", [], [], {}
    try:
        with open(old_file, encoding="utf-8") as handle:
            old = json.load(handle)
        found = sides(old, json.loads(plan["MANIFEST"]), read_admission(admission_file).get("GW_PULL_PRELUDE", ""))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return "unreadable", [], [], {}
    counted = [f for f in FACTS[1:] if found[f][0] != found[f][1]]
    ruled = [f for f in FACTS[1:] if found[f][2]]
    return ("differs" if counted else "match"), counted, ruled, {f: _detail(found[f][0], found[f][1]) for f in counted}


def run(out: str, old_answer: str, old_file: str, plan_file: str, admission_file: str) -> None:
    result, counted, ruled, detail = compare(old_answer, old_file, plan_file, admission_file)
    records = [("RESULT", result), ("FACTS", ",".join(counted)), ("RULED", ",".join(ruled))]
    records += [("LINE", f"launch-shadow: difference {f} old={detail[f][0]} new={detail[f][1]}") for f in counted]
    records.append(("END", "1"))
    part = out + ".part"
    with open(part, "wb") as handle:
        for name, value in records:
            handle.write(name.encode() + b"\0" + value.encode("utf-8", errors="replace") + b"\0")
    os.replace(part, out)


OPTIONS = ("--out", "--old-answer", "--old", "--plan", "--admission")


def main(args: list[str]) -> int:
    given = dict(zip(args[0::2], args[1::2], strict=False))
    if len(args) != 2 * len(OPTIONS) or set(given) != set(OPTIONS):
        print("usage: launcher_compare --out F --old-answer V --old F --plan F --admission F", file=sys.stderr)
        return 2
    run(*(given[name] for name in OPTIONS))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
