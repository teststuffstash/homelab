"""RETRO-GUARD-LEDGER comparison (unlabelled): for the replay family rows `prepare-ok` and `prepare-fails`, the old clause's
recorded `OUT QUIET:` and `RC` lines and the new decision for the row's `PREP_RC`. A difference needs a rulings.json entry.
The floor is compared by test_prepare_cli_comparison.py."""

import re

import pytest
from conftest import FIXTURES
from old_member import old_family_row
from rulings import check, check_known

from retro_island.guard_ledger import decide

REQ = "RETRO-GUARD-LEDGER"
FAMILY = FIXTURES / "retro-quiet-guard"
ROWS = ["prepare-ok", "prepare-fails"]
CASES = {f"{row} ({what})" for row in ROWS for what in ("family row", "QUIET", "RC")}


def prep_rc(row: str) -> int:
    """`PREP_RC` of the family row in rows.psv."""
    (line,) = [ln for ln in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row]
    return int(re.search(r"\bPREP_RC=(\d+)", line).group(1))


def old_lines(row: str) -> tuple[str, str]:
    """(`OUT QUIET:` value, `RC` value) of the row's expected file."""
    text = (FAMILY / "expected" / f"{row}.txt").read_text(encoding="utf-8")
    (quiet,) = re.findall(r"^OUT QUIET: (.*)$", text, re.MULTILINE)
    (rc,) = re.findall(r"^RC (\d+)$", text, re.MULTILINE)
    return quiet, rc


@pytest.mark.parametrize("row", ROWS)
def test_family_row_green(row):
    check(REQ, f"{row} (family row)", old_family_row(row), "green")


@pytest.mark.parametrize("row", ROWS)
def test_step_decision(row):
    old_quiet, old_rc = old_lines(row)
    new = decide(prep_rc(row))
    check(REQ, f"{row} (QUIET)", old_quiet, "<unset>" if new.quiet is None else str(new.quiet).lower())
    check(REQ, f"{row} (RC)", old_rc, str(new.rc))


def test_no_ruling_for_an_unknown_case():
    check_known(REQ, CASES)
