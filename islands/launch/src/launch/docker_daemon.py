"""Which ride has a Docker daemon, and which Docker line its card carries (LAUNCH-CARD-FACTS).

`docker_daemon(docker_flag, fixer, task, preflight, touches, reaches)` follows the derivation on
`specs/context.md`: the explicit flag and a claim's JSON `true` decide first, then its valid
`fixer.dockerPaths` entries and the issue's `Touches:`. `fixer` is None when the claim read fails;
`touches` is None when the issue declares none. The scan's footprint predicate is injected as
`reaches(touches, paths)`. This module reads no environment, prints nothing and ends no process.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._*-]*(/[A-Za-z0-9*][A-Za-z0-9._*-]*)*")
_TASK = re.compile(r"issue-[0-9]+")


@dataclass(frozen=True)
class DockerDaemon:
    daemon: bool
    line: str  # x-line-yes, x-line-no or x-line-not-reached
    paths: tuple[str, ...] = ()  # the entries an x-line-not-reached names


def _docker_paths(fixer: Mapping[str, object]) -> tuple[str, ...]:
    declared = fixer.get("dockerPaths")
    if not isinstance(declared, list):
        return ()
    entries = tuple(entry for entry in declared if isinstance(entry, str))
    if not entries or any(_PATH.fullmatch(entry) is None for entry in entries):
        return ()
    return entries


def docker_daemon(
    docker_flag: bool,
    fixer: Mapping[str, object] | None,
    task: str,
    preflight: bool,
    touches: str | None,
    reaches: Callable[[str, str], bool],
) -> DockerDaemon:
    if docker_flag:
        return DockerDaemon(True, "x-line-yes")
    if fixer is None:
        return DockerDaemon(False, "x-line-no")
    if fixer.get("docker") is True:
        return DockerDaemon(True, "x-line-yes")

    entries = _docker_paths(fixer)
    if not entries:
        return DockerDaemon(False, "x-line-no")
    if not preflight or _TASK.fullmatch(task) is None:
        return DockerDaemon(False, "x-line-no")
    if touches is None or touches == "":
        return DockerDaemon(True, "x-line-yes")
    if reaches(touches, ", ".join(entries)):
        return DockerDaemon(True, "x-line-yes")
    return DockerDaemon(False, "x-line-not-reached", entries)
