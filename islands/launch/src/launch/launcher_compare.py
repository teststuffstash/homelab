"""The launcher shadow's comparison — LAUNCH-SWITCH-RIDE-SHADOW (specs/launcher-switch.md).

Run by `islands/launch/bin/launcher.sh` as `python3 -m launch.launcher_compare --out FILE --ride KIND
--old-answer VALUE --old OLD_JSON --plan PLAN_FILE --admission ADMISSION_FILE`: whether the launch has a `--run`
(`command`) or not (`recipe`), the old launcher's answer (`pod` or its exit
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
TASK_VARIABLE = "AGENT_TASK"
_ADHOC = re.compile(r"adhoc-[0-9]{8}T[0-9]{6}Z")
TOML_OLD, TOML_NEW = "/docker-run/buildkitd.toml", "/run/buildkitd.toml"
BASE_LINE = "- **Base branch: "
OLD_WORDS = "mkdir -p /work/context;"
NEW_WORDS = "OPENCODE_CONFIG=/tmp/opencode-session.json"
NEW_EXPORT = f"export {NEW_WORDS}; "
# the island's frame around a command ride's text: the first `{ ` inside the logged group, to its last close
_FRAME = re.compile(r"(set \+e; \{ .*?)\{ (.*) ; \} </dev/null( ; \} 2>&1 \| tee /tmp/run\.log)", re.DOTALL)

PLACEMENT = ("affinity", "tolerations", "nodeSelector", "runtimeClassName", "hostAliases")
REQUIRED = "requiredDuringSchedulingIgnoredDuringExecution"
HOSTNAME_LABEL = "kubernetes.io/hostname"
_OPERATORS = "();<>|&\n"
# a quoted one of these is another thing to the shell than a bare one
_SPECIAL = frozenset(_OPERATORS + "*?[]{}~#$`")
_RESERVED = frozenset("! { } [[ ]] case coproc do done elif else esac fi for function if in select then time until while"
                      .split())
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


def _one_term(affinity: Any) -> list[dict[str, Any]]:
    """The expressions of the one required node selector term; none when there are more terms, which mean "or"."""
    node = (affinity or {}).get("nodeAffinity") or {}
    terms = (node.get(REQUIRED) or {}).get("nodeSelectorTerms") or []
    return (terms[0].get("matchExpressions") or []) if len(terms) == 1 else []


def _keeps_off(expression: dict[str, Any]) -> bool:
    return expression.get("key") == HOSTNAME_LABEL and expression.get("operator") == "NotIn"


def _without_avoided(affinity: dict[str, Any]) -> dict[str, Any] | None:
    """The affinity without the expression that keeps off the avoided nodes, and without what that leaves empty."""
    out = copy.deepcopy(affinity)
    node = out["nodeAffinity"]
    term = node[REQUIRED]["nodeSelectorTerms"][0]
    term["matchExpressions"] = [e for e in term["matchExpressions"] if not _keeps_off(e)]
    if not term["matchExpressions"]:
        del term["matchExpressions"]
    if not term:
        del node[REQUIRED]
    if not node:
        del out["nodeAffinity"]
    return out or None


def _placement(old: dict[str, Any], new: dict[str, Any]) -> Sides:
    a, b = ({k: p["spec"].get(k) or None for k in PLACEMENT} for p in (old, new))
    for side, pod in ((a, old), (b, new)):
        for k in ("tolerations", "hostAliases"):
            side[k] = _unordered(pod["spec"].get(k))
    ruled = False
    if any(map(_keeps_off, _one_term(b["affinity"]))) and not any(map(_keeps_off, _one_term(a["affinity"]))):
        b["affinity"] = _without_avoided(b["affinity"])
        ruled = True
    return a, b, ruled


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


def _env(old: dict[str, Any], new: dict[str, Any], command_ride: bool) -> Sides:
    a, b = _variables(old), _variables(new)
    ruled = False
    for name in OLD_VARIABLES:
        if name in a and name not in b:
            del a[name]
            ruled = True
    if CONFIG_VARIABLE in a and CONFIG_VARIABLE not in b:
        value = a[CONFIG_VARIABLE][-1].get("value")
        script, setting = _script(new)[1], f"{CONFIG_VARIABLE}={value}"
        if f"{setting} " in script or (command_ride and f"export {setting};" in script):
            del a[CONFIG_VARIABLE]
            ruled = True
    if CLOCK in a and CLOCK in b and a[CLOCK] != b[CLOCK]:
        del a[CLOCK], b[CLOCK]
        ruled = True
    if TASK_VARIABLE in a and TASK_VARIABLE in b and a[TASK_VARIABLE] != b[TASK_VARIABLE]:
        if all(_ADHOC.fullmatch(side[TASK_VARIABLE][-1].get("value") or "") for side in (a, b)):
            del a[TASK_VARIABLE], b[TASK_VARIABLE]
            ruled = True
    return a, b, ruled


def _mounts(pod: dict[str, Any]) -> dict[str, Any]:
    """`container path` → what is mounted there: the mount, its volume's source and the other `container path`s
    that mount the same volume. The volume's name is not held."""
    sources = {v["name"]: {k: x for k, x in v.items() if k != "name"} for v in pod["spec"].get("volumes") or []}
    out: dict[str, Any] = {}
    volumes: dict[str, list[str]] = {}
    for _kind, container in _containers(pod):
        for field, path in (("volumeMounts", "mountPath"), ("volumeDevices", "devicePath")):
            for mount in container.get(field) or []:
                source = copy.deepcopy(sources.get(mount["name"]))
                if source and "image" in source:
                    source["image"]["reference"] = _reference(source["image"].get("reference"))
                key = f"{container.get('name')} {mount[path]}"
                volumes.setdefault(mount["name"], []).append(key)
                out[key] = {"mount": {k: v for k, v in mount.items() if k not in ("name", path)},
                            "as": field, "source": source}
    for keys in volumes.values():
        for key in keys:
            out[key]["shared with"] = sorted(k for k in keys if k != key)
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


def _closing(script: str, at: int, end: str) -> int:
    """The index after the `end` that closes what is open at `at`, nested quotes and substitutions passed over."""
    while at < len(script):
        char = script[at]
        if char == end:
            return at + 1
        if char == "\\":
            at += 2
        elif end != "`" and script[at:at + 2] in ("$(", "${"):
            at = _closing(script, at + 2, ")" if script[at + 1] == "(" else "}")
        elif end != "`" and char == "`":
            at = _closing(script, at + 1, "`")
        elif end in ")}" and char == "'":
            at = script.index("'", at + 1) + 1
        elif end in ")}" and char == '"':
            at = _closing(script, at + 1, '"')
        elif end == ")" and char == "(":
            at = _closing(script, at + 1, ")")
        else:
            at += 1
    raise ValueError("not closed")


def _double_quoted(body: str) -> tuple[str, bool]:
    """(the text between double quotes, whether the shell expands anything in it)."""
    text, active, at = "", False, 0
    while at < len(body):
        char = body[at]
        if char == "\\" and body[at + 1:at + 2] and body[at + 1] in '$`"\\\n':
            text += body[at + 1].replace("\n", "")
            at += 2
            continue
        active = active or char in "$`"
        text += char
        at += 1
    return text, active


def _word(script: str, at: int) -> tuple[Any, int]:
    """The word at `at` and the index after it. A word the shell expands (`$`, a backtick) stays as written; one
    whose quoting changes what it is says where; any other is its text, however it was quoted."""
    start, value, marks, quoted, expands, assigns = at, "", [], False, False, False
    while at < len(script) and script[at] not in " \t\r" + _OPERATORS:
        char = script[at]
        if char == "\\":
            text, at = script[at + 1:at + 2].replace("\n", ""), at + 2
        elif char == "'":
            end = script.index("'", at + 1)
            text, at = script[at + 1:end], end + 1
        elif char == '"':
            end = _closing(script, at + 1, '"')
            text, active = _double_quoted(script[at + 1:end - 1])
            expands, at = expands or active, end
        else:
            expands = expands or char in "$`"
            if char == "=" and not assigns:
                assigns = True
                if quoted and value.isidentifier():  # `'A'=1` is a command, `A=1` sets a variable
                    marks.append(len(value))
            value, at = value + char, at + 1
            continue
        quoted = True
        for one in text:
            if one in _SPECIAL or (one == "=" and not assigns and value.isidentifier()):
                marks.append(len(value))
            value += one
    if expands:
        return {"as written": script[start:at]}, at
    descriptor = value.isdigit() and script[at:at + 1] in ("<", ">")  # `'2'>x` is a word, `2>x` a descriptor
    if marks or (quoted and (value in _RESERVED or descriptor)):
        return {"quoted": value, "at": marks}, at
    return value, at


def _words(script: str) -> list[Any] | str:
    """The script as shell words and operators. A text that cannot be split, or one with a here-document, whose
    quoting means something else, stays a text."""
    words: list[Any] = []
    at = 0
    try:
        while at < len(script):
            char = script[at]
            if char in " \t\r":
                at += 1
            elif script[at:at + 2] == "\\\n":
                at += 2
            elif char == "#":
                end = script.find("\n", at)
                end = len(script) if end < 0 else end
                words.append({"comment": script[at:end]})
                at = end
            elif char in _OPERATORS:
                end = at
                while end < len(script) and script[end] in _OPERATORS:
                    end += 1
                operator = script[at:end]
                if "<<" in operator and "<<<" not in operator:
                    return script
                words.append(operator)
                at = end
            else:
                word, at = _word(script, at)
                words.append(word)
    except ValueError:
        return script
    return words


def _command(old: dict[str, Any], new: dict[str, Any], prelude: str, command_ride: bool) -> Sides:
    (old_argv, a), (new_argv, b) = _script(old), _script(new)
    a, b = _WRITE.sub("", a), _WRITE.sub("", b)
    ruled = False
    if OLD_WORDS in a and OLD_WORDS not in b:
        a = a.replace(OLD_WORDS, "")
        ruled = True
    if f"{NEW_WORDS} " in b and NEW_WORDS not in a:
        b = b.replace(NEW_WORDS + " ", "")
        ruled = True
    if prelude and prelude != PULL_PRELUDE and prelude in a and PULL_PRELUDE in b and PULL_PRELUDE not in a:
        a, b = a.replace(prelude, "", 1), b.replace(PULL_PRELUDE, "", 1)
        ruled = True
    # counted by occurrence: the caller's own text, on both sides, may set the variable too
    if command_ride and b.count(NEW_EXPORT) > a.count(NEW_EXPORT):
        b = b.replace(NEW_EXPORT, "", 1)
        ruled = True
    # sides that are alike need nothing taken out, though the caller's text may look like the frame
    if command_ride and a != b and _FRAME.search(b):
        b = _FRAME.sub(r"\1\2\3", b, count=1)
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


def sides(old: dict[str, Any], new: dict[str, Any], prelude: str, command_ride: bool = False) -> dict[str, Sides]:
    """Every fact of two manifests but `outcome`."""
    name = tuple([p["metadata"].get("name"), p["metadata"].get("namespace")] for p in (old, new))
    return {
        "name": (name[0], name[1], False),
        "labels": _labels(old, new),
        "placement": _placement(old, new),
        "containers": _sidecar(old, new),
        "image": (_reference(_agent(old).get("image")), _reference(_agent(new).get("image")), False),
        "env": _env(old, new, command_ride),
        "mounts": (_mounts(old), _mounts(new), False),
        "files": _written(old, new),
        "command": _command(old, new, prelude, command_ride),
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


def compare(ride: str, old_answer: str, old_file: str, plan_file: str, admission_file: str) -> Answer:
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
        prelude = read_admission(admission_file).get("GW_PULL_PRELUDE", "")
        found = sides(old, json.loads(plan["MANIFEST"]), prelude, ride == "command")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return "unreadable", [], [], {}
    counted = [f for f in FACTS[1:] if found[f][0] != found[f][1]]
    ruled = [f for f in FACTS[1:] if found[f][2]]
    return ("differs" if counted else "match"), counted, ruled, {f: _detail(found[f][0], found[f][1]) for f in counted}


def run(out: str, ride: str, old_answer: str, old_file: str, plan_file: str, admission_file: str) -> None:
    result, counted, ruled, detail = compare(ride, old_answer, old_file, plan_file, admission_file)
    records = [("RESULT", result), ("FACTS", ",".join(counted)), ("RULED", ",".join(ruled))]
    records += [("LINE", f"launch-shadow: difference {f} old={detail[f][0]} new={detail[f][1]}") for f in counted]
    records.append(("END", "1"))
    part = out + ".part"
    with open(part, "wb") as handle:
        for name, value in records:
            handle.write(name.encode() + b"\0" + value.encode("utf-8", errors="replace") + b"\0")
    os.replace(part, out)


OPTIONS = ("--out", "--ride", "--old-answer", "--old", "--plan", "--admission")


def main(args: list[str]) -> int:
    given = dict(zip(args[0::2], args[1::2], strict=False))
    if len(args) != 2 * len(OPTIONS) or set(given) != set(OPTIONS):
        print("usage: launcher_compare --out F --ride K --old-answer V --old F --plan F --admission F", file=sys.stderr)
        return 2
    run(*(given[name] for name in OPTIONS))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
