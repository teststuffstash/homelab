"""RETRO-HARVEST-NAME comparison (unlabelled): the naming on the committed logs of the replay family `retro-harvest`, read-only,
beside the cells its `rows.psv` pins for the old clause. A difference needs a rulings.json entry."""

import pytest
from conftest import FIXTURES
from rulings import check, check_known

from retro_island.harvest_name import Leg, name_legs

REQ = "RETRO-HARVEST-NAME"
FAMILY = FIXTURES / "retro-harvest"
COLUMNS = ("a_served", "b_served", "a_dest", "b_dest")


def family_env() -> dict[str, str]:
    """The `env:` list of the family's `fixture.yaml`."""
    lines = (FAMILY / "fixture.yaml").read_text(encoding="utf-8").splitlines()
    env = {}
    for line in lines[lines.index("env:") + 1 :]:
        if not line.startswith("  - "):
            break
        key, value = line.removeprefix("  - ").split("=", 1)
        env[key] = value
    return env


def pinned_rows() -> dict[str, tuple[dict[str, str], dict[str, str]]]:
    """row id → (the family's env with the row's own over it, the naming cells the row pins); rows that pin none are left out."""
    out = {}
    for line in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        row_id, _world, _patch, env, _expect, params = (c.strip() for c in line.split("|"))
        cells = dict(p.split("=", 1) for p in params.split())
        pinned = {k: v for k, v in cells.items() if k in COLUMNS}
        if pinned:
            out[row_id] = (family_env() | dict(e.split("=", 1) for e in env.split()), pinned)
    return out


ROWS = pinned_rows()


def log(name: str) -> str | None:
    path = FAMILY / "logs" / name
    return path.read_text(encoding="utf-8") if path.exists() else None


def test_the_rows_compared():
    assert len(ROWS) == 8
    assert not {"one-cell-dead", "cell-errored"} & set(ROWS)
    assert {row: len(pinned) for row, (_env, pinned) in ROWS.items()} == {row: 2 if row == "single-cell" else 4 for row in ROWS}
    check_known(REQ, {f"{row} {column}" for row, (_env, pinned) in ROWS.items() for column in pinned})


@pytest.mark.parametrize("row", ROWS)
def test_old_vs_new(row):
    env, pinned = ROWS[row]
    leg_b = Leg(env["HARNESS_B"], log(env["LOG_B_NAME"])) if env["HARNESS_B"] else None
    a, b = name_legs(Leg(env["HARNESS_A"], log(env["LOG_A_NAME"])), leg_b)
    new = {"a_served": a.served, "a_dest": a.slug}
    if b is not None:
        new |= {"b_served": b.served, "b_dest": b.slug}
    for column, old in pinned.items():
        check(REQ, f"{row} {column}", old, new[column])
