"""RETRO-SWITCH-SELECT (specs/switch-over.md) — no world. One case per row of the two tables: the first runs the real
entry point over a stand-in `python3`, the second over the real commands."""

import shlex

import allure
import pytest
from conftest import rule
from switch_support import Pushgateway, rows, run_entry

pytestmark = rule("RETRO-SWITCH-SELECT")

FIRST = rows("Which command does the entry point start?")
SECOND = rows("Does the real command start?")


def flag_of(cell):
    return {"unset": None, "set, empty": ""}.get(cell, cell)


@pytest.mark.parametrize("row", FIRST, ids=[r["id"] for r in FIRST])
def test_which_command_starts(tmp_path, row):
    allure.dynamic.parameter("world", row["world"])
    quiet = Pushgateway()  # never addressed: the push is off in every row (AGENT_PUSHGATEWAY_URL is set and empty)
    try:
        exits = row["the command exits"]
        run = run_entry(tmp_path, shlex.split(row["arguments"]), flag=flag_of(row["RETRO_ISLAND_FALLBACK"]),
                        python_exit=None if exits == "—" else int(exits), push_url="", push_default=quiet.url)
        assert quiet.requests == []
    finally:
        quiet.close()
    starts = row["starts?"]
    assert run.argv_log == ([] if starts == "nothing" else [starts])
    if starts == "nothing":
        assert "collect" in run.stderr and "accept" in run.stderr and "reconcile" in run.stderr
        assert len(run.stderr.strip().splitlines()) == 1
    else:
        assert run.stderr.splitlines() == [row["stderr line?"]]
    assert run.stdout == ""
    assert run.rc == int(row["exit?"])


@pytest.mark.parametrize("row", SECOND, ids=[r["id"] for r in SECOND])
def test_real_command_starts(tmp_path, row):
    allure.dynamic.parameter("world", row["world"])
    store = tmp_path / "store"
    store.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    if row["the working directory holds"] != "nothing":
        assert row["the working directory holds"] == "another retro_island"
        (outside / "retro_island").mkdir()
        (outside / "retro_island" / "__init__.py").write_text("")
        (outside / "retro_island" / "pipeline.py").write_text('print("the wrong package")\n')
    quiet = Pushgateway()
    try:
        run = run_entry(tmp_path, [*shlex.split(row["arguments"]), "--store", str(store)], flag=flag_of(row["RETRO_ISLAND_FALLBACK"]),
                        python_exit=None, push_url="", push_default=quiet.url, cwd=outside)
        assert quiet.requests == []
    finally:
        quiet.close()
    assert run.stderr.splitlines()[0] == row["stderr line?"]
    assert run.stdout == row["stdout?"] + "\n"
    assert run.rc == int(row["exit?"])
