"""The `rule()` marker: a requirement id, checked against the `### REVIEW-…` headings under specs/."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import allure
import pytest

SPECS = Path(__file__).resolve().parent.parent / "specs"
_HEADING = re.compile(r"^#{2,4}[ \t]+(REVIEW-[A-Z0-9][A-Z0-9-]*)[ \t]*$", re.MULTILINE)
RULE_IDS = frozenset(i for page in SPECS.rglob("*.md") for i in _HEADING.findall(page.read_text("utf-8")))


def rule(rule_id: str) -> Callable[[Any], Any]:
    """Labels a case with its requirement; a label naming no heading fails at collection."""
    if rule_id not in RULE_IDS:
        raise ValueError(f"rule({rule_id!r}): no `### {rule_id}` heading under {SPECS}")

    def apply(fn: Any) -> Any:
        return allure.story(rule_id)(pytest.mark.rule(rule_id)(fn))

    return apply
