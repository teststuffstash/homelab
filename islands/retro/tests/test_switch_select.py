"""RETRO-SWITCH-SELECT (specs/switch-over.md) — no world. One case per row of the four tables: the first runs the real
entry point over a stand-in `python3`, the second over the real commands; the third runs the two verdict commands over a
stand-in `python3` and `bash`, the fourth over the real ones."""

import shlex

import allure
import pytest
from conftest import rule
from switch_support import Pushgateway, rows, run_entry, run_verdict

pytestmark = rule("RETRO-SWITCH-SELECT")

FIRST = rows("Which command does the entry point start?")
SECOND = rows("Does the real command start?")
THIRD = rows("Which verdict command starts?")
FOURTH = rows("Do both implementations answer through the verdict commands?")

REPORT = "x\n" * 20
INPUTS = {
    "fires": '{"status": "success", "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]}}',
    "nothing": "",
    "a report": f"BEGIN-RETRO-REPORT\n{REPORT}END-RETRO-REPORT\n",
    "no report": "x\n",
}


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


def thread(row):
    """Each column as the parameter of the report the join reads (`name?` → `expected_name`); the given step names the inputs."""
    inputs = []
    for header, value in row.items():
        if header in ("id", "description"):
            continue
        if header.endswith("?"):
            allure.dynamic.parameter(f"expected_{header[:-1]}", value)
        else:
            allure.dynamic.parameter(header, value)
            inputs.append(f"{header} = {value}")
    with allure.step("Given: row " + " · ".join(inputs)):
        pass


@pytest.mark.parametrize("row", THIRD, ids=[r["id"] for r in THIRD])
def test_which_verdict_command_starts(tmp_path, row):
    thread(row)
    with allure.step(f"When: {row['command']} runs"):
        run = run_verdict(tmp_path, shlex.split(row["command"]), flag=flag_of(row["RETRO_ISLAND_FALLBACK"]),
                          stub_exit=int(row["the command exits"]))
        allure.attach(f"started: {run.argv_log}\nstdout: {run.stdout!r}\nstderr: {run.stderr!r}\nexit: {run.rc}", "the run")
    with allure.step(f"Then: expected_starts = {row['starts?']}"):
        assert run.argv_log == [row["starts?"]]
    with allure.step("Then: the script itself prints nothing on stdout and stderr"):
        assert (run.stdout, run.stderr) == ("", "")
    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert run.rc == int(row["exit?"])


def assert_stream(stream, cell):
    if cell == "—":
        assert stream == ""
    elif cell.startswith("one line starting "):
        assert len(stream.splitlines()) == 1 and stream.startswith(cell.removeprefix("one line starting "))
    else:
        assert stream == cell + "\n"


@pytest.mark.parametrize("row", FOURTH, ids=[r["id"] for r in FOURTH])
def test_both_implementations_answer(tmp_path, row):
    thread(row)
    command = shlex.split(row["command"])
    content = INPUTS[row["input"]]
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    is_guard = command[0] == "guard-expr.sh"
    if not is_guard:
        (outside / "in.log").write_text(content)
    with allure.step(f"When: {row['command']} runs on the input {row['input']}"):
        run = run_verdict(tmp_path, command, flag=flag_of(row["RETRO_ISLAND_FALLBACK"]), stdin=content if is_guard else "", cwd=outside)
        out = outside / "out.md"
        written = out.read_text() if out.exists() else None
        allure.attach(f"stdout: {run.stdout!r}\nstderr: {run.stderr!r}\nout.md: {written!r}\nexit: {run.rc}", "the run")
    with allure.step(f"Then: expected_stdout = {row['stdout?']}"):
        assert_stream(run.stdout, row["stdout?"])
    with allure.step(f"Then: expected_stderr = {row['stderr?']}"):
        assert_stream(run.stderr, row["stderr?"])
    with allure.step(f"Then: expected_out = {row['out?']}"):
        if row["out?"] == "—":
            assert written is None
        else:
            assert row["out?"] == "the report"
            assert written == REPORT
    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert run.rc == int(row["exit?"])
