"""Which old units each clause entry of the pass answers for (SCAN-SWITCH-SHADOW, "Not built").

Keyed by the entries of `scan_island.scan.run.ENTRIES`, the ownership entry (`scan_island.scan`) excepted: the pull request
that adds an entry to the pass adds its old clauses here, and tests/test_shadow.py fails until it does.
"""

from __future__ import annotations

CARRIED: dict[str, tuple[str, ...]] = {
    "scan_island.scan.clauses.c4c5_redispatch": ("c4c5-redispatch",),
    "scan_island.scan.prs.changes_requested": ("changes-requested",),
    "scan_island.scan.prs.merge_conflict": ("merge-conflict",),
    "scan_island.scan.prs.unarmed_major": ("unarmed-major",),
    "scan_island.scan.clauses.queued_dispatch": ("queued-dispatch",),
}

CLAUSES = frozenset(c for names in CARRIED.values() for c in names)
