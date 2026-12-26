"""RETRO-HARVEST-PARTIAL comparison (unlabelled): the staging on the committed logs of the replay family `retro-harvest`,
read-only, beside the dead cell its `rows.psv` names for the old clause. A difference needs a rulings.json entry."""

import pytest
from rulings import check, check_known
from test_harvest_name_comparison import FAMILY, family_env, log

from retro_island.harvest_name import Leg
from retro_island.harvest_stage import stage_reports

REQ = "RETRO-HARVEST-PARTIAL"
ROWS = ("one-cell-dead", "cell-errored")
CASES = ("dead cell", "staged reports")


def row_env(row_id: str) -> dict[str, str]:
    """The family's env with the row's own over it."""
    (line,) = [ln for ln in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row_id]
    return family_env() | dict(e.split("=", 1) for e in line.split("|")[3].split())


def test_the_rulings_name_known_cases():
    check_known(REQ, {f"{row} {case}" for row in ROWS for case in CASES})


@pytest.mark.parametrize("row", ROWS)
def test_old_vs_new(row, tmp_path):
    env = row_env(row)
    staged = stage_reports(
        Leg(env["HARNESS_A"], log(env["LOG_A_NAME"])),
        Leg(env["HARNESS_B"], log(env["LOG_B_NAME"])),
        prepared_at=f"{env['DATE']}T05:00:00Z",
        series=env["STACK"],
        run_id=env["RUN"],
        directory=tmp_path,
    )
    check(REQ, f"{row} dead cell", env["DEAD_CELL"], str(staged.dead_cell))
    check(REQ, f"{row} staged reports", "1", str(len(list(tmp_path.iterdir()))))
