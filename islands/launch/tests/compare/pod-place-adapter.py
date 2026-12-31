"""Command-line shim from the `ride-size`, `opencode-hostaliases` and `guest-kmsg` replay clauses to the island.

  size <out> <docker> <size> <nodes-set> <nodes> <opencode> [<agent-memory> <daemon-memory>]
        the clause's inputs: `docker` is `1` for a Docker ride, `size` the class as the launcher holds it (the flag's
        place), `nodes-set` is `1` when `AGENT_LARGE_RIDE_NODES` is set and `nodes` its value, `opencode` is `1` when
        the pod's affinity already carries the AVX2 rule; the two memories are the claim's `fixer.rideMemory` values (agent, then daemon)
        (empty = not declared). Prints the lines the component gives and writes to <out> shell assignments:
        `RIDE_SIZE`, `AGENT_REQUESTS`, `AGENT_LIMITS`, `DIND_REQUESTS`, `DIND_LIMITS`, `AFFINITY`, `KATA_RUNTIME` (the
        runtime class, empty on a ride without a daemon)
  hostaliases <out> <harness> <enforce> <profile>
        writes `HOST_ALIASES`; `enforce` is the text the old variable holds, `true` or not, `profile` its text
  kmsg <out>
        writes the sidecar's kernel log reader function, as the component's script holds it

The layout of the assignments is this file's (the old launcher's variables hold YAML flow text); every value and every
line is the component's. It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import Any

from launch.pod_place import dind_script, pod_place


def _flow(entry: dict[str, str]) -> str:
    return f'{{ cpu: "{entry["cpu"]}", memory: "{entry["memory"]}" }}'


def _affinity(affinity: dict[str, Any] | None) -> str:
    if affinity is None:
        return ""
    term = affinity["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"][0]
    lines = ["  affinity:", "    nodeAffinity:", "      requiredDuringSchedulingIgnoredDuringExecution:",
             "        nodeSelectorTerms:", "          - matchExpressions:"]
    for e in term["matchExpressions"]:
        values = ", ".join(f'"{v}"' for v in e["values"])
        lines.append(f"              - {{ key: {e['key']}, operator: {e['operator']}, values: [{values}] }}")
    return "\n".join(lines)


def _host_aliases(aliases: list[dict[str, Any]] | None) -> str:
    if aliases is None:
        return ""
    lines = ["  hostAliases:"]
    for entry in aliases:
        lines += [f'    - ip: "{entry["ip"]}"', "      hostnames:"] + [f'        - "{n}"' for n in entry["hostnames"]]
    return "\n".join(lines)


def _assign(out: str, values: dict[str, str]) -> None:
    Path(out).write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in values.items()), encoding="utf-8")


def _size(out: str, docker: str, size: str, nodes_set: str, nodes: str, opencode: str, agent_memory: str = "",
          dind_memory: str = "") -> None:
    knobs = {"AGENT_LARGE_RIDE_NODES": nodes} if nodes_set == "1" else {}
    memory = {k: v for k, v in (("agent", agent_memory), ("dind", dind_memory)) if v}
    fixer = {"rideMemory": memory} if memory else None
    place = pod_place(size, fixer, "opencode" if opencode == "1" else "claude", docker == "1", knobs)
    for line in place.lines:
        print(line)
    agent, dind = place.resources["agent"], place.resources.get("dind")
    _assign(out, {
        "RIDE_SIZE": place.size,
        "AGENT_REQUESTS": _flow(agent["requests"]), "AGENT_LIMITS": _flow(agent["limits"]),
        "DIND_REQUESTS": _flow(dind["requests"]) if dind else "", "DIND_LIMITS": _flow(dind["limits"]) if dind else "",
        "AFFINITY": _affinity(place.affinity),
        "KATA_RUNTIME": place.runtime_class_name or "",
    })


def _hostaliases(out: str, harness: str, enforce: str, profile: str) -> None:
    egress: dict[str, Any] = {"enforce": enforce == "true"}
    if profile:
        egress["profile"] = profile
    _assign(out, {"HOST_ALIASES": _host_aliases(pod_place(None, {"egress": egress}, harness, False).host_aliases)})


def _kmsg(out: str) -> None:
    lines = dind_script("", "", "").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("guest_kmsg_reader()"))
    end = next(i for i in range(start, len(lines)) if lines[i] == "}")
    Path(out).write_text("\n".join(lines[start:end + 1]) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    mode, *rest = argv
    {"size": _size, "hostaliases": _hostaliases, "kmsg": _kmsg}[mode](*rest)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
