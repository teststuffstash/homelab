"""The unit a clause emits: which clause, which item, which base lane (specs/scan-decision.md)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Unit:
    clause: str
    item: str  # `issue-<n>` or `pr-<n>`
    base: str
