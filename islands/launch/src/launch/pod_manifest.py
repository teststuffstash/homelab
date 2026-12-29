"""The whole pod — every part in one manifest — LAUNCH-MANIFEST-WHOLE (specs/pod-manifest.md).

`pod_manifest(identity, access, command, place, setup, bundle, knobs)` joins the parts of a ride the gateway admitted
and that has a recipe, and answers a `Manifest`: the `Pod` (`text` is what the create gate takes), the exit code and
the lines.

- `identity(size)` answers the ride's `PodIdentity` (`pod_identity`) for the size class `place` chose the resources by;
- `access` is the model's and git's half (`pod_env`), `place` is `pod_place`, `setup` is `pod_setup`;
- `command` is the ride's `PodCommand` (`pod_command`), built with no caller's text: the join puts that text in — the
  bundle's first (`bundle`, the `bundle_run.Created`, or `None`), then `setup`'s clones. A ride `pod_command` refused
  has no command to join: that exit is the caller's, before the join;
- `knobs` is the mapping of the launcher variables that are set (`HARNESS_IMAGE`, `AGENT_BASE_IMAGE`).

The exit codes: 0 the launch goes on; 2 the command is too long to start (no manifest). A variable, a volume or a
mount path given twice raises `NameTwice`.

`command_length(pod, command, limit)` is the measure alone. Nothing here reads the environment, makes a call, prints or
ends a process.

Standard library and the island only; it parses at Python 3.11's grammar.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from launch.bundle_run import Created
from launch.pod_command import PodCommand
from launch.pod_env import PodEnv
from launch.pod_identity import PodIdentity
from launch.pod_place import Place
from launch.pod_setup import PodSetup

ARGUMENT_LIMIT = 131072  # Linux's limit for one argument, its closing zero byte counted
WARN_PERCENT = 80
DEFAULT_IMAGE = "registry.teststuff.net/agent-base:latest"
CONTAINER = "agent"


class NameTwice(ValueError):
    """Two parts give the same variable, volume or mount path: an error of the island."""

    def __init__(self, kind: str, name: str) -> None:
        super().__init__(f"the {kind} {name} is given twice")
        self.kind = kind
        self.name = name


@dataclass(frozen=True)
class Manifest:
    manifest: dict[str, Any] | None
    rc: int
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        """The manifest as `kubectl create -f -` takes it."""
        if self.manifest is None:
            raise ValueError("no manifest was answered")
        return json.dumps(self.manifest) + "\n"


def image(knobs: Mapping[str, str]) -> str:
    """`HARNESS_IMAGE`, else `AGENT_BASE_IMAGE`, else the default; an empty one counts as not set."""
    return knobs.get("HARNESS_IMAGE") or knobs.get("AGENT_BASE_IMAGE") or DEFAULT_IMAGE


def command_length(pod: str, command: str, limit: int = ARGUMENT_LIMIT) -> tuple[int, tuple[str, ...]]:
    """(the exit code, the lines) of a command of this pod: its length in UTF-8 against the limit of one argument."""
    n = len(command.encode("utf-8"))
    if n >= limit:
        return 2, (f"PREFLIGHT REFUSED: the pod command for {pod} is {n} bytes — at or over the {limit}-byte limit "
                   "of one argument; no pod was created",)
    percent = n * 100 // limit
    if percent >= WARN_PERCENT:
        return 0, (f"⚠ the pod command for {pod} is {n} bytes — {percent}% of the {limit}-byte limit of one argument",)
    return 0, ()


def _once(kind: str, names: Iterable[str]) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise NameTwice(kind, name)
        seen.add(name)


def _token(access: PodEnv) -> tuple[dict[str, Any], dict[str, Any]]:
    """The projected ServiceAccount token: (the pod's volume, the agent's mount)."""
    t = access.token_volume
    source = {"audience": t["audience"], "expirationSeconds": t["expirationSeconds"], "path": t["path"]}
    return (
        {"name": t["name"], "projected": {"sources": [{"serviceAccountToken": source}]}},
        {"name": t["name"], "mountPath": t["mountPath"], "readOnly": t["readOnly"]},
    )


def pod_manifest(
    identity: Callable[[str], PodIdentity],
    access: PodEnv,
    command: PodCommand,
    place: Place,
    setup: PodSetup,
    bundle: Created | None,
    knobs: Mapping[str, str] | None = None,
) -> Manifest:
    if command.caller:
        raise ValueError("the command already holds a caller's text: the join is what puts one in")
    built = replace(command, caller=(bundle.command_text if bundle else "") + setup.clones)
    who = identity(place.size)

    env = [*setup.env_entries(), *({"name": k, "value": v} for k, v in access.env().items()), *place.env]
    token_volume, token_mount = _token(access)
    volumes = [token_volume, *place.volumes, *setup.volumes]
    mounts = [token_mount, *place.volume_mounts, *setup.mounts]
    _once("variable", (e["name"] for e in env))
    _once("volume", (v["name"] for v in volumes))
    _once("path", (m["mountPath"] for m in mounts))

    rc, lines = command_length(who.name, built.command)
    if rc != 0:
        return Manifest(None, rc, lines)

    agent = {
        "name": CONTAINER,
        "image": image(knobs or {}),
        "args": ["bash", "-c", built.command],
        "env": env,
        "securityContext": place.container_security_context,
        "resources": place.resources[CONTAINER],
        "volumeMounts": mounts,
    }
    spec: dict[str, Any] = {
        **who.spec(),
        "terminationGracePeriodSeconds": place.termination_grace_period_seconds,
        "tolerations": place.tolerations,
        "securityContext": place.security_context,
    }
    for key, value in (("affinity", place.affinity), ("hostAliases", place.host_aliases),
                       ("runtimeClassName", place.runtime_class_name), ("initContainers", place.init_containers)):
        if value:
            spec[key] = value
    spec["containers"] = [agent]
    spec["volumes"] = volumes
    manifest = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {**who.metadata(), "annotations": dict(setup.annotations)},
        "spec": spec,
    }
    return Manifest(manifest, rc, lines)
