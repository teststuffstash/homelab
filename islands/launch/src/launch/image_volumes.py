"""Which outcome each entry of a claim's `fixer.imageVolumes` has (LAUNCH-CARD-FACTS).

Pure: reads no environment variable, prints nothing, makes no read and ends no process. The
registry is the injected `served(reference)` predicate. The answer is the value
`card_facts.image_volume_lines` takes: `None` for a list that cannot be read, else one
`(name, mountPath, reference, outcome)` per entry, in the claim's order.

`asked_once(served)` is that predicate asking each reference once for one launch, and
`image_volume_log(entries)` answers the lines the launcher prints for those entries ("The lines of the
entries"): the caller prints them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from launch.card_facts import refused_name

MOUNTED = "→ image volume {name}: mounting {reference} at {path} (read-only, ADR-135)"
NOT_SERVED = (
    "WARN: image volume '{name}' NOT mounted — {reference} is not anonymously served (HTTP 200) by its registry "
    "(dangling digest? private package?); cold ride without it (ADR-135 probe-then-mount)")
OUTSIDE = (
    "WARN: image volume '{name}' REFUSED — name/reference/mountPath outside the ADR-135 fence (digest-pinned, "
    "registry.teststuff.net or ghcr.io/teststuffstash, mountPath under /corpus|/data|/mnt, no dot-led path "
    "segment); ride continues WITHOUT it")
COLLIDES = (
    "WARN: image volume '{name}' at {path} REFUSED — duplicate {clash} (or a mountPath nested in another "
    "entry's) in the claim; ride continues WITHOUT this entry")
UNREADABLE = (
    "WARN: fixer.imageVolumes is unreadable (not a JSON list of objects) — ride continues with NO image volumes "
    "(ADR-135)")

NAME = re.compile(r"[a-z]([a-z0-9-]{0,30}[a-z0-9])?")
REFERENCE = re.compile(
    r"(registry\.teststuff\.net|ghcr\.io/teststuffstash)(/[a-z0-9]+([._-][a-z0-9]+)*)+@sha256:[a-f0-9]{64}")
MOUNT_PATH = re.compile(r"/(corpus|data|mnt)(/[A-Za-z0-9][A-Za-z0-9._-]*)*")


def _text(entry: Any, key: str) -> str:
    value = entry.get(key) if isinstance(entry, dict) else None
    return value if isinstance(value, str) else ""


def _paths_collide(a: str, b: str) -> bool:
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def image_volume_outcomes(
    fixer: dict[str, Any] | None, served: Callable[[str], bool],
) -> list[tuple[str, str, str, str]] | None:
    if not isinstance(fixer, dict):
        return []
    entries = fixer.get("imageVolumes")
    if not isinstance(entries, list):
        return []
    if any(e is not None and not isinstance(e, dict) for e in entries):
        return None
    out: list[tuple[str, str, str, str]] = []
    kept: list[tuple[str, str]] = []
    for entry in entries:
        name, reference, path = _text(entry, "name"), _text(entry, "reference"), _text(entry, "mountPath")
        if not (NAME.fullmatch(name) and REFERENCE.fullmatch(reference) and MOUNT_PATH.fullmatch(path)):
            outcome = "outside the fence"
        elif any(name == n for n, _ in kept):
            outcome = "name collides"
        elif any(_paths_collide(path, p) for _, p in kept):
            outcome = "path collides"
        else:
            kept.append((name, path))
            outcome = "mounted" if served(reference) else "not served"
        out.append((name, path, reference, outcome))
    return out


def asked_once(served: Callable[[str], bool]) -> Callable[[str], bool]:
    answers: dict[str, bool] = {}

    def once(reference: str) -> bool:
        if reference not in answers:
            answers[reference] = served(reference)
        return answers[reference]

    return once


def _line(name: str, path: str, reference: str, outcome: str) -> str:
    if outcome == "outside the fence":
        return OUTSIDE.format(name=refused_name(name))
    if outcome == "mounted":
        return MOUNTED.format(name=name, reference=reference, path=path)
    if outcome == "not served":
        return NOT_SERVED.format(name=name, reference=reference)
    return COLLIDES.format(name=name, path=path, clash="name" if outcome == "name collides" else "path")


def image_volume_log(entries: Sequence[tuple[str, str, str, str]] | None) -> list[str]:
    if entries is None:
        return [UNREADABLE]
    return [_line(*entry) for entry in entries]


__all__: Sequence[str] = ["asked_once", "image_volume_log", "image_volume_outcomes"]
