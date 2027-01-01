"""Where a ride's pod runs — LAUNCH-PLACE-SIZE, LAUNCH-PLACE-NODES and LAUNCH-PLACE-DOCKER (specs/pod-place.md).

`pod_place(size_flag, fixer, harness, docker, knobs)` answers, for a ride the gateway admitted:

- its size class and what the agent container (and, on a Docker ride, the `dind` container) asks for, with the
  lines the launcher prints about it;
- the pod's tolerations, affinity, host aliases, security fields and grace period;
- on a Docker ride, the runtime class, the `dind` sidecar with its volumes, and the agent's six variables
  (`env`), its mount (`volume_mounts`).

The claim's `fixer.rideMemory` sets a container's memory over the class's, and on a Docker ride that sets either the
runtime class is `kata-docker` (LAUNCH-PLACE-SIZE). The class is `size_flag`, else the claim's `fixer.rideSize`, else
`standard` (a claim that could not be read,
`fixer` None, declares none; an empty value counts as not declared). `knobs` is the mapping of the launcher
variables that are set (`AGENT_LARGE_RIDE_NODES`, `AGENT_RIDE_AVOID_NODES`, `AGENT_DIND_IMAGE`, `AGENT_NIX_CACHE_URL`,
`AGENT_MIRROR_DOCKER_IO`, `AGENT_MIRROR_GHCR`, `AGENT_MIRROR_MCR`). Nothing here reads the environment, makes a
call, prints or ends a process.

Standard library and the island only; it parses at Python 3.11's grammar.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

CLASSES = ("standard", "large")
DEFAULT_LARGE_NODES = "nx-01"
DEFAULT_AVOID_NODES = "wk-04"
DEFAULT_DIND_IMAGE = "ghcr.io/k3d-io/k3d:5-dind"
DEFAULT_NIX_CACHE = "http://192.168.40.23"
DEFAULT_MIRROR_DOCKER_IO = "http://192.168.40.20"
DEFAULT_MIRROR_GHCR = "http://192.168.40.21"
DEFAULT_MIRROR_MCR = "http://192.168.40.31"
AVX2_LABEL = "homelab.io/cpu-avx2"
HOSTNAME_LABEL = "kubernetes.io/hostname"

# (CPU request, CPU limit, memory) of a container; the memory request is the memory limit in every class.
_AGENT = {
    (False, "standard"): ("500m", "6", "4Gi"),
    (False, "large"): ("2", "8", "10Gi"),
    (True, "standard"): ("500m", "2", "2Gi"),
    (True, "large"): ("2", "8", "10Gi"),
}
_DIND = {"standard": ("500m", "2", "2560Mi"), "large": ("1", "6", "6Gi")}

KMSG_READER = """guest_kmsg_reader() {   # stdin: /dev/kmsg records → stdout (prefixed) + the file $1
  awk -F, -v out="$1" '/^ / { next } ($2 + 0) > last || NR == 1 { last = $2 + 0; print "guest-kmsg: " $0; print $0 >> out; fflush(); fflush(out) }'
}"""

# The sidecar's script, between `args:` and `volumeMounts:` of the old pod. The two differences from the old text
# are the page's: buildkitd.toml is written where the sidecar mounts a volume (`/run`, the agent's `/docker-run`).
DIND_SCRIPT = """sysctl -w fs.inotify.max_user_watches=524288 fs.inotify.max_user_instances=512 >/dev/null || true
mknod /dev/kmsg c 1 11 2>/dev/null || true
# mount-first, mkfs on failure: busybox blkid exits 0 on a BLANK device, so it can't be the
# "is it formatted" guard. Hard-fail instead of letting dockerd fall back to the virtiofs rootfs.
mkdir -p /var/lib/docker
mount /dev/docker-scratch /var/lib/docker 2>/dev/null \\
  || { mkfs.ext4 -q /dev/docker-scratch && mount /dev/docker-scratch /var/lib/docker; } \\
  || { echo "FATAL: scratch block volume mount failed"; exit 1; }
mkdir -p /etc/docker && echo '{"mtu": 1350, "storage-driver": "overlay2", "registry-mirrors": ["__MIRROR_DOCKER_IO__"], "insecure-registries": ["__MIRROR_HOST__", "__MIRROR_GHCR_HOST__", "__MIRROR_MCR_HOST__"]}' > /etc/docker/daemon.json
# BuildKit per-registry mirrors: daemon.json's registry-mirrors is Hub-only, so the agent's client-side
# `docker buildx create --config $BUILDKITD_TOML` reads this file from the shared volume.
printf '%s\\n' \\
  '[registry."docker.io"]' \\
  '  mirrors = ["__MIRROR_HOST__"]' \\
  '[registry."ghcr.io"]' \\
  '  mirrors = ["__MIRROR_GHCR_HOST__"]' \\
  '[registry."mcr.microsoft.com"]' \\
  '  mirrors = ["__MIRROR_MCR_HOST__"]' \\
  '[registry."__MIRROR_HOST__"]' \\
  '  http = true' \\
  '  insecure = true' \\
  '[registry."__MIRROR_GHCR_HOST__"]' \\
  '  http = true' \\
  '  insecure = true' \\
  '[registry."__MIRROR_MCR_HOST__"]' \\
  '  http = true' \\
  '  insecure = true' \\
  > /run/buildkitd.toml
# Guest kernel log: every record to this container's output and to /run/guest-kmsg.log, which the agent
# reads as /docker-run/guest-kmsg.log when a gate is red. The loop re-opens after a ring overrun.
__KMSG_READER__
( while :; do cat /dev/kmsg 2>/dev/null; sleep 5; done | guest_kmsg_reader /run/guest-kmsg.log ) &
exec dockerd-entrypoint.sh dockerd --host=unix:///run/docker.sock --group=1000
"""


@dataclass(frozen=True)
class Place:
    size: str
    lines: tuple[str, ...]  # the WARN line when there is one, then the `→ ride size class` line
    resources: dict[str, Any]  # {"agent": {requests, limits}, "dind": {...} on a Docker ride}
    tolerations: list[dict[str, str]]
    affinity: dict[str, Any] | None
    host_aliases: list[dict[str, Any]] | None
    security_context: dict[str, Any]  # the pod's
    termination_grace_period_seconds: int
    container_security_context: dict[str, Any]  # the agent container's
    runtime_class_name: str | None = None
    init_containers: list[dict[str, Any]] = field(default_factory=list)
    volumes: list[dict[str, Any]] = field(default_factory=list)  # what the Docker ride adds
    env: list[dict[str, str]] = field(default_factory=list)  # the agent's, what the Docker ride adds
    volume_mounts: list[dict[str, str]] = field(default_factory=list)  # the agent's, what the Docker ride adds

    def schema(self) -> dict[str, Any]:
        """The answer in the shape of `pod-place.schema.json`; absent parts are left out."""
        spec: dict[str, Any] = {
            "tolerations": self.tolerations,
            "securityContext": self.security_context,
            "terminationGracePeriodSeconds": self.termination_grace_period_seconds,
        }
        for key, value in (("affinity", self.affinity), ("hostAliases", self.host_aliases),
                           ("runtimeClassName", self.runtime_class_name)):
            if value is not None:
                spec[key] = value
        if self.init_containers:
            spec["initContainers"] = self.init_containers
        if self.volumes:
            spec["volumes"] = self.volumes
        container: dict[str, Any] = {"securityContext": self.container_security_context}
        if self.env:
            container["env"] = self.env
        if self.volume_mounts:
            container["volumeMounts"] = self.volume_mounts
        return {"size": self.size, "resources": self.resources, "lines": list(self.lines), "spec": spec, "container": container}


def _resources(cpu_request: str, cpu_limit: str, memory: str) -> dict[str, dict[str, str]]:
    return {"requests": {"cpu": cpu_request, "memory": memory}, "limits": {"cpu": cpu_limit, "memory": memory}}


def _declared(value: Any) -> str:
    """A declared class as text: absent, null and empty are none."""
    if value is None or value == "":
        return ""
    return value if isinstance(value, str) else str(value)


def size_class(size_flag: str | None, fixer: Mapping[str, Any] | None) -> tuple[str, list[str]]:
    """(the class, the WARN lines): the flag, else the claim's `fixer.rideSize`, else `standard`."""
    declared = _declared(size_flag) or _declared(None if fixer is None else fixer.get("rideSize"))
    if declared in CLASSES:
        return declared, []
    if declared == "":
        return "standard", []
    return "standard", [f"WARN: unknown ride size class '{declared}' (fixer.rideSize / --size) — using standard"]


_MEMORY = re.compile(r"^[1-9][0-9]*(Mi|Gi)$")


def ride_memory(fixer: Mapping[str, Any] | None) -> tuple[dict[str, str], list[str]]:
    """(the claim's `fixer.rideMemory` values that hold `<n>Mi` / `<n>Gi`, by container; the WARN lines for the rest)."""
    declared = None if fixer is None else fixer.get("rideMemory")
    if not isinstance(declared, Mapping):
        return {}, []
    found: dict[str, str] = {}
    warnings: list[str] = []
    for name in ("agent", "dind"):
        value = declared.get(name)
        if not isinstance(value, str) or value == "":
            continue
        if _MEMORY.match(value):
            found[name] = value
        else:
            warnings.append(f"WARN: fixer.rideMemory.{name} is not <n>Mi or <n>Gi — using the class's")
    return found, warnings


def _egress(fixer: Mapping[str, Any] | None) -> tuple[bool, str]:
    egress = None if fixer is None else fixer.get("egress")
    if not isinstance(egress, Mapping):
        return False, ""
    profile = egress.get("profile")
    return egress.get("enforce") is True, profile if isinstance(profile, str) else ""


def _term(harness: str, size: str, knobs: Mapping[str, str]) -> list[dict[str, Any]]:
    expressions: list[dict[str, Any]] = []
    if harness == "opencode":
        expressions.append({"key": AVX2_LABEL, "operator": "In", "values": ["true"]})
    if size == "large":
        nodes = knobs.get("AGENT_LARGE_RIDE_NODES", "").split() or [DEFAULT_LARGE_NODES]
        expressions.append({"key": HOSTNAME_LABEL, "operator": "In", "values": nodes})
    avoided = knobs.get("AGENT_RIDE_AVOID_NODES", DEFAULT_AVOID_NODES).split()  # a set, empty list lifts the rule
    if avoided:
        expressions.append({"key": HOSTNAME_LABEL, "operator": "NotIn", "values": avoided})
    return expressions


def _host_aliases(harness: str, fixer: Mapping[str, Any] | None) -> list[dict[str, Any]] | None:
    enforced, profile = _egress(fixer)
    if not enforced:
        return None
    entries: list[list[str]] = []
    if harness == "opencode":
        entries.append(["models.dev", "models.opencode.ai"])
    if profile != "node":
        entries.append(["registry.npmjs.org"])
    entries.append(["prometheus-community.github.io", "kyverno.github.io"])
    return [{"ip": "127.0.0.1", "hostnames": names} for names in entries]


def _size_line(size: str, agent: tuple[str, str, str], dind: tuple[str, str, str] | None) -> str:
    text = f"agent {agent[1]} CPU, {agent[2]}"
    if dind is not None:
        text += f"; dind {dind[1]} CPU, {dind[2]}"
    return f"→ ride size class: {size} ({text})"


def _after(url: str, prefix: str) -> str:
    return url[len(prefix):] if url.startswith(prefix) else url


def dind_script(mirror_docker_io: str, mirror_ghcr: str, mirror_mcr: str) -> str:
    """The sidecar's script with the three mirror addresses in it; the hosts are the addresses without `http://`."""
    text = DIND_SCRIPT.replace("__KMSG_READER__", KMSG_READER)
    for placeholder, value in (
        ("__MIRROR_DOCKER_IO__", mirror_docker_io),
        ("__MIRROR_HOST__", _after(mirror_docker_io, "http://")),
        ("__MIRROR_GHCR_HOST__", _after(mirror_ghcr, "http://")),
        ("__MIRROR_MCR_HOST__", _after(mirror_mcr, "http://")),
    ):
        text = text.replace(placeholder, value)
    return text


def _docker(dind: tuple[str, str, str], knobs: Mapping[str, str], runtime: str) -> dict[str, Any]:
    nix = knobs.get("AGENT_NIX_CACHE_URL", DEFAULT_NIX_CACHE)
    hub = knobs.get("AGENT_MIRROR_DOCKER_IO", DEFAULT_MIRROR_DOCKER_IO)
    ghcr = knobs.get("AGENT_MIRROR_GHCR", DEFAULT_MIRROR_GHCR)
    mcr = knobs.get("AGENT_MIRROR_MCR", DEFAULT_MIRROR_MCR)
    sidecar = {
        "name": "dind",
        "image": knobs.get("AGENT_DIND_IMAGE") or DEFAULT_DIND_IMAGE,
        "restartPolicy": "Always",
        "securityContext": {"privileged": True},
        "command": ["sh", "-c"],
        "args": [dind_script(hub, ghcr, mcr)],
        "volumeMounts": [{"name": "docker-run", "mountPath": "/run"}],
        "volumeDevices": [{"name": "docker-lib", "devicePath": "/dev/docker-scratch"}],
        "resources": _resources(*dind),
    }
    return {
        "runtime_class_name": runtime,
        "init_containers": [sidecar],
        "volumes": [
            {"name": "docker-run", "emptyDir": {"medium": "Memory"}},
            {"name": "docker-lib", "ephemeral": {"volumeClaimTemplate": {"spec": {
                "accessModes": ["ReadWriteOnce"], "volumeMode": "Block", "storageClassName": "longhorn-scratch",
                "resources": {"requests": {"storage": "20Gi"}}}}}},
        ],
        "env": [
            {"name": "DOCKER_HOST", "value": "unix:///docker-run/docker.sock"},
            {"name": "BUILDKITD_TOML", "value": "/docker-run/buildkitd.toml"},
            {"name": "NIX_CACHE_URL", "value": nix},
            {"name": "REGISTRY_MIRROR_DOCKER_IO", "value": hub},
            {"name": "REGISTRY_MIRROR_GHCR", "value": ghcr},
            {"name": "REGISTRY_MIRROR_MCR", "value": mcr},
        ],
        "volume_mounts": [{"name": "docker-run", "mountPath": "/docker-run"}],
    }


def pod_place(size_flag: str | None, fixer: Mapping[str, Any] | None, harness: str, docker: bool,
              knobs: Mapping[str, str] | None = None) -> Place:
    knobs = knobs or {}
    size, warnings = size_class(size_flag, fixer)
    memory, memory_warnings = ride_memory(fixer)
    agent = _AGENT[(docker, size)]
    if "agent" in memory:
        agent = (agent[0], agent[1], memory["agent"])
    dind = _DIND[size] if docker else None
    if dind is not None and "dind" in memory:
        dind = (dind[0], dind[1], memory["dind"])
    runtime = "kata-docker" if docker and ("agent" in memory or "dind" in memory) else "kata"
    resources: dict[str, Any] = {"agent": _resources(*agent)}
    if dind is not None:
        resources["dind"] = _resources(*dind)
    expressions = _term(harness, size, knobs)
    affinity = ({"nodeAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": {
        "nodeSelectorTerms": [{"matchExpressions": expressions}]}}} if expressions else None)
    extra = _docker(dind, knobs, runtime) if dind is not None else {}
    return Place(
        size=size,
        lines=(*warnings, *memory_warnings, _size_line(size, agent, dind)),
        resources=resources,
        tolerations=[{"key": "homelab.io/ephemeral", "operator": "Equal", "value": "true", "effect": "NoSchedule"}],
        affinity=affinity,
        host_aliases=_host_aliases(harness, fixer),
        security_context={"fsGroup": 1000},
        termination_grace_period_seconds=5,
        container_security_context={
            "runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000, "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]}, "seccompProfile": {"type": "RuntimeDefault"}},
        **extra,
    )
