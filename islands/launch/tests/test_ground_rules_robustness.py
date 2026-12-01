"""Bytes that do not decode as UTF-8 degrade loudly (the section's ⚖) — no rule() label."""

from __future__ import annotations

from launch.ground_rules import UNAVAILABLE, ground_rules

PATH = "/launch/ground-rules.md"


def test_undecodable_bytes_take_the_degrade_and_raise_nothing() -> None:
    result = ground_rules(PATH, lambda _p: b"\xff\xfe\x00bad")
    assert result.block == UNAVAILABLE
    assert result.stderr == f"WARN: ground-rules file missing/empty/unreadable: {PATH} — env card degraded (FU-117)"
