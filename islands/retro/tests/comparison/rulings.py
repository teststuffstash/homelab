"""The standing differences between the old member and the new component (rulings*.json, split by page).

An entry: requirement, case, old, new, ruling (`spec` | `old`), why. The comparison is red on a
difference with no entry and on an entry with no difference.
"""

import json
from pathlib import Path

RULINGS = Path(__file__).parent
FIELDS = {"requirement", "case", "old", "new", "ruling", "why"}


def load() -> list[dict]:
    """Every entry of every rulings*.json; one entry per (requirement, case) across all of them."""
    out: list[dict] = []
    seen: dict[tuple[str, str], str] = {}
    for path in sorted(RULINGS.glob("rulings*.json")):
        entries = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(entries, list), f"{path.name} is no list"
        for e in entries:
            assert set(e) == FIELDS, f"{path.name} entry fields {sorted(e)} != {sorted(FIELDS)}"
            assert e["ruling"] in ("spec", "old"), f"{path.name}: ruling must be spec|old: {e['case']!r}"
            key = (e["requirement"], e["case"])
            assert key not in seen, f"two rulings for {key[0]} {key[1]!r}: {seen[key]} and {path.name}"
            seen[key] = path.name
            out.append(e)
    return out


def check(requirement: str, case: str, old: str, new: str) -> None:
    """Assert old/new agree, or agree with exactly one ruled entry for (requirement, case)."""
    entries = [e for e in load() if e["requirement"] == requirement and e["case"] == case]
    if old == new:
        assert not entries, f"ruling for {requirement} {case!r} but old == new == {old!r}: remove the entry"
    else:
        assert entries, f"unruled difference {requirement} {case!r}: old {old!r} new {new!r}"
        assert (entries[0]["old"], entries[0]["new"]) == (old, new), f"ruling for {case!r} states old/new that differ from the run: {old!r} / {new!r}"


def check_known(requirement: str, cases: set[str]) -> None:
    for e in load():
        if e["requirement"] == requirement:
            assert e["case"] in cases, f"ruling for unknown {requirement} case {e['case']!r}"
