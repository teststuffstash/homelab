"""Which outcome each entry of a claim's `fixer.imageVolumes` has (LAUNCH-CARD-FACTS).

Pure: reads no environment variable, prints nothing, makes no read and ends no process. The
registry is the injected `served(reference)` predicate. The answer is the value
`card_facts.image_volume_lines` takes: `None` for a list that cannot be read, else one
`(name, mountPath, reference, outcome)` per entry, in the claim's order.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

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


__all__: Sequence[str] = ["image_volume_outcomes"]
