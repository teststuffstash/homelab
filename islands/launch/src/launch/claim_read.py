"""The ride's part of the claims answer — LAUNCH-CARD-RUN, "The claim's part" (specs/card-run.md).

`read_claims(path)` reads the file that holds the answer of the launcher's one claim read: a JSON object
with an `items` list, else `None` (a read that failed; so is a path that is `None`, a file that cannot be
read and one that is no JSON). `ride_claim(claims, name)` answers the ride's `Claim` — the first
`spec.repos` entry, in the answer's order, whose `name` is `name`: its `fixer`, `specs` and `extraSpecs`
and the `spec.mcp.endpoint` of the claim that holds it. A repo no entry names is a claim that declares
nothing. A `specs` that is not an object with a `root` and a `tests` text is absent; an `extraSpecs`
entry that is not an object with a `root` text is dropped. The module reads nothing but the one file.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Claim:
    fixer: dict[str, Any] = field(default_factory=dict)
    mcp_endpoint: Any = None
    specs: dict[str, str] | None = None
    extra_specs: tuple[dict[str, str], ...] = ()


def read_claims(path: str | None) -> list[Any] | None:
    if path is None:
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return claim_items(handle.read())
    except (OSError, ValueError):
        return None


def claim_items(text: str) -> list[Any] | None:
    """The `items` of the claim read's printed answer; `None` for a text that is no such object."""
    try:
        answer = json.loads(text)
    except ValueError:
        return None
    items = answer.get("items") if isinstance(answer, dict) else None
    return items if isinstance(items, list) else None


def _texts(entry: Any, keys: tuple[str, ...]) -> dict[str, str] | None:
    if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in keys):
        return None
    return {k: v for k, v in entry.items() if isinstance(v, str)}


def ride_claim(items: list[Any], name: str) -> Claim:
    for item in items:
        spec = item.get("spec") if isinstance(item, dict) else None
        repos = spec.get("repos") if isinstance(spec, dict) else None
        if not isinstance(repos, list):
            continue
        for entry in repos:
            if not isinstance(entry, dict) or entry.get("name") != name:
                continue
            fixer = entry.get("fixer")
            mcp = spec.get("mcp")
            extra = entry.get("extraSpecs")
            return Claim(
                fixer if isinstance(fixer, dict) else {},
                mcp.get("endpoint") if isinstance(mcp, dict) else None,
                _texts(entry.get("specs"), ("root", "tests")),
                tuple(e for e in (_texts(x, ("root",)) for x in extra) if e is not None)
                if isinstance(extra, list) else (),
            )
    return Claim()
