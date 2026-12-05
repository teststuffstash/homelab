"""How the bundle arrives — LAUNCH-BUNDLE-DELIVERY (specs/context.md).

`deliver(ride, index, create_configmap)` takes the ride's shape, the lines of `index.txt` and an
injected ConfigMap create call (answers True when created), and answers the bundle's mount and the
index lines. It reads no environment, prints nothing and ends no process.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

# `context.schema.json` `delivery.argv_fallback_files` — the `const`.
ARGV_FILES = ("index.txt", "issue.md")
_NO_BUNDLE = ("interactive", "preflight-off")
_REFUSED = "MISSING  argv fallback (ConfigMap create refused)"


@dataclass(frozen=True)
class Delivery:
    mode: str
    argv_files: tuple[str, ...]
    index: tuple[str, ...]


def _rewrite(line: str) -> str:
    name, sep, status = line.partition("  ")
    if sep and status == "OK" and name not in ARGV_FILES:
        return f"{name}  {_REFUSED}"
    return line


def deliver(ride: str, index: list[str], create_configmap: Callable[[], bool]) -> Delivery:
    if ride in _NO_BUNDLE:
        return Delivery("none", (), ())
    if create_configmap():
        return Delivery("configmap", (), tuple(index))
    return Delivery("argv-fallback", ARGV_FILES, tuple(_rewrite(ln) for ln in index))
