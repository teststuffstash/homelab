"""One module per issue-level clause, found by listing this package (no registry to edit).

A clause module exposes `NAME` and `owns(issue, snapshot, facts) -> bool`; a module whose name starts
with `_` is not a clause, and a module that exposes no `owns` is an entry only (`goal_lane`): it owns no issue state.
"""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType


def load() -> dict[str, ModuleType]:
    found: dict[str, ModuleType] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if hasattr(module, "owns"):
            found[module.NAME] = module
    return found
