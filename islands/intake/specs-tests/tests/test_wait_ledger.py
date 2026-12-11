"""specs/wait-ledger.md — one rule()-labelled case per row (KEY, BAR); every case runs the real script.

A case writes the row's records as one JSON object per line and reads the script's `--json` output. Expected
values are literals, each read off the page's row (the comment names it); nothing is imported from the script.
"""

from __future__ import annotations

import json
from pathlib import Path

import allure
import pytest

import run
from conftest import rule

LEDGER = "intake-wait-ledger.py"
H = "teststuffstash/homelab"
STEP3 = "3. **Does it need the operator?** (ADR-164) Only for an entry"


def _record(n: int, cls: str, rules: list[dict[str, str]], *, writer: str = "intake", day: int | None = None) -> dict:
    # Legend: wait `teststuffstash/homelab#n@2026-11-0nT00:00:00Z/released`; a parked-later record carries the next day.
    d = day if day is not None else n
    return {"wait": f"{H}#{n}@2026-11-0{d}T00:00:00Z/released", "item": f"{H}#{n}", "class": cls,
            "writer": writer, "rules": rules}


def _ledger(tmp_path: Path, records: list[dict], *extra: str) -> dict:
    f = tmp_path / "records.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    r = run.script(LEDGER, "--records", str(f), "--json", *extra)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ── INTAKE-WAIT-LEDGER-KEY ─────────────────────────────────────────────────────────────────────

INTAKE = "islands/intake/rules/intake.md"
KEY_ROWS = [
    # (description, file, mark, words, key?)
    ("plain-line", INTAKE, "caused", STEP3,
     f"{INTAKE}|caused|3 does it need the operator adr-164 only"),
    ("retyped-without-markdown", INTAKE, "caused",
     "3. Does it need the operator? ADR-164 only for an entry of this closed list",
     f"{INTAKE}|caused|3 does it need the operator adr-164 only"),
    ("path-before-the-move", "gateway/intake.md", "caused", STEP3,
     f"{INTAKE}|caused|3 does it need the operator adr-164 only"),
    ("mark-separates-keys", INTAKE, "missing", STEP3,
     f"{INTAKE}|missing|3 does it need the operator adr-164 only"),
    ("list-dash-is-a-word", INTAKE, "missing", "- **(a) access or money** — a credential or login the island",
     f"{INTAKE}|missing|- a access or money a credential or"),
]


@pytest.mark.parametrize(
    ("desc", "file", "mark", "words", "key"),
    [pytest.param(*row, marks=rule("INTAKE-WAIT-LEDGER-KEY"), id=row[0]) for row in KEY_ROWS],
)
def test_key(tmp_path: Path, desc: str, file: str, mark: str, words: str, key: str) -> None:
    allure.dynamic.title(desc)
    led = _ledger(tmp_path, [_record(1, "R", [{"file": file, "mark": mark, "words": words}])])
    assert [k["key"] for k in led["keys"]] == [key]


# ── INTAKE-WAIT-LEDGER-BAR ─────────────────────────────────────────────────────────────────────

def _bar_records(desc: str) -> list[dict]:
    r = [{"file": INTAKE, "mark": "caused", "words": STEP3}]
    if desc == "two-parkings-of-one-item":
        return [_record(1, "R", r), _record(1, "R", r, day=2), _record(2, "H", r)]
    if desc == "two-items-reach-the-bar":
        return [_record(1, "R", r), _record(1, "R", r, day=2), _record(2, "H", r), _record(4, "O", r)]
    if desc == "bar-of-one":
        return [_record(1, "R", r), _record(1, "R", r, day=2), _record(2, "H", r)]
    if desc == "other-writer-counted-apart":
        return [_record(1, "R", r), _record(3, "R", r, writer="lane")]
    if desc == "same-wait-id-later-wins":
        return [_record(1, "R", r), _record(1, "H", r)]
    if desc == "unsure-never-toward-the-bar":
        return [_record(1, "R", r), _record(5, "U", r)]
    if desc == "unknown-class-is-invalid":
        return [_record(1, "R", r), _record(7, "Z", r)]
    raise AssertionError(desc)


def _items(*ns: int) -> list[str]:
    return [f"{H}#{n}" for n in ns]


BAR_ROWS = [
    # (description, bar, counted?, other?, invalid?, items?, false_items?, at_bar?)
    ("two-parkings-of-one-item", 2, 3, 0, 0, _items(1, 2), _items(1), False),
    ("two-items-reach-the-bar", 2, 4, 0, 0, _items(1, 2, 4), _items(1, 4), True),
    ("bar-of-one", 1, 3, 0, 0, _items(1, 2), _items(1), True),
    ("other-writer-counted-apart", 2, 1, 1, 0, _items(1), _items(1), False),
    ("same-wait-id-later-wins", 2, 1, 0, 0, _items(1), [], False),
    ("unsure-never-toward-the-bar", 2, 2, 0, 0, _items(1, 5), _items(1), False),
    ("unknown-class-is-invalid", 2, 1, 0, 1, _items(1), _items(1), False),
]


@pytest.mark.parametrize(
    ("desc", "bar", "counted", "other", "invalid", "items", "false_items", "at_bar"),
    [pytest.param(*row, marks=rule("INTAKE-WAIT-LEDGER-BAR"), id=row[0]) for row in BAR_ROWS],
)
def test_bar(tmp_path: Path, desc: str, bar: int, counted: int, other: int, invalid: int,
             items: list[str], false_items: list[str], at_bar: bool) -> None:
    allure.dynamic.title(desc)
    led = _ledger(tmp_path, _bar_records(desc), "--bar", str(bar))
    assert led["records"] == counted
    assert led["other_writers"]["records"] == other
    assert led["invalid"] == invalid
    (entry,) = led["keys"]
    assert entry["items"] == items
    assert entry["false_items"] == false_items
    assert entry["at_bar"] is at_bar
