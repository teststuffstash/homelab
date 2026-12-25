"""The rows of LAUNCH-POD-HARNESS-CMD — one case per row of the page's four tables, id = the row's
description. Every cell is read from the page at collection. What a case compares with the row is read
back out of the command the component built: the files by decoding them, the harness's command by cutting
it between the recipe and the end of the group, the harness by what the command runs. A command ride's command is matched part after part, its files are decoded
from it, and one case hands its group to a real bash."""

from __future__ import annotations

import base64
import inspect
import os
import re
import subprocess
from pathlib import Path

import allure
import pytest
from pod_command_rows import (
    COMMAND_ROWS,
    ISSUE,
    ORDER_ROWS,
    RECIPE,
    RUN_ROWS,
    WHICH_ROWS,
    WRITE,
    harness_of,
    parts,
    prompt,
    word,
)

from conftest import rule
from launch import pod_command as pc
from launch.gateway_admit import PULL_PRELUDE
from launch.pod_command import Dispatch, PodCommand, Refusal, pod_command

NONE = "—"


def _opt(cell: str) -> str | None:
    return None if cell == NONE else cell


def _build(harness: str, wire_model: str = "m", ctx: str = NONE, mcp: str = NONE, turns: str = NONE,
           base: str = "master", caller: str = NONE, pr_open: Path | None = None) -> PodCommand | Refusal:
    d = Dispatch(harness, wire_model, None if ctx == NONE else int(ctx))
    kw = {} if pr_open is None else {"pr_open": pr_open}
    return pod_command(d, RECIPE, ISSUE, base, _opt(mcp), "" if caller == NONE else caller, _opt(turns), **kw)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-HARNESS-CMD"), id=i) for i in COMMAND_ROWS])
def test_command_per_harness(case_id: str) -> None:
    row = COMMAND_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given a {row['harness']} ride on {row['wire_model']}, ctx {row['ctx']}, mcp {row['mcp']}, turns {row['turns']}"):
        built = _build(row["harness"], row["wire_model"], row["ctx"], row["mcp"], row["turns"])
    assert isinstance(built, PodCommand)
    got = parts(built.command)
    with allure.step(f"then the config file is {row['config_file?']}"):
        files = [(p, c) for p, c in got.writes if p not in ("/work/bin/pr-open", "/tmp/fix-recipe.yaml")]
        cell = row["config_file?"]
        if cell == "none":
            assert files == []
        else:
            path, content = cell.split(": ", 1)
            assert files == [(path, content)]
        assert got.writes[-1] == ("/tmp/fix-recipe.yaml", RECIPE)
    with allure.step("then the harness's command is the row's, whole"):
        expected = row["command?"].replace("<P>", word(prompt(row["harness"])))
        assert got.harness_cmd == expected


def _pr_open(cell: str, tmp_path: Path) -> Path | None:
    if cell == "there":
        return None  # the checkout's own agents/pr-open.sh, read in place
    path = tmp_path / "pr-open.sh"
    if cell == "empty":
        path.write_text("", encoding="utf-8")
    return path  # `absent`: a path with no file


def _positions(command: str, caller: str, config_path: str | None) -> list[str]:
    """The parts of a command in the order they stand, found by matching them one after the other."""
    steps = [
        ("pull", re.escape(PULL_PRELUDE)),
        ("set +e", re.escape("set +e; ")),
        ("{", re.escape("{ ")),
        ("pr-open", r"mkdir -p /work/bin; printf '%s' '[A-Za-z0-9+/=]+' \| base64 -d > /work/bin/pr-open; "
                    r"chmod \+x /work/bin/pr-open; export PATH=/work/bin:\$PATH PR_OPEN_BASE='(?:[^']|'\\'')*'; "),
        *([("caller", re.escape(caller))] if caller else []),
        *([("config", rf"printf '%s' '[A-Za-z0-9+/=]+' \| base64 -d > {re.escape(config_path)}; ")] if config_path else []),
        ("recipe", r"printf '%s' '[A-Za-z0-9+/=]+' \| base64 -d > /tmp/fix-recipe\.yaml; "),
        ("harness", r".*?(?=" + re.escape(" ; } 2>&1 | tee /tmp/run.log; ") + ")"),
        ("}", re.escape(" ; } 2>&1 | tee /tmp/run.log; ")),
        ("finalize", re.escape(pc.FINALIZE) + r"$"),
    ]
    at, seen = 0, []
    for name, pattern in steps:
        m = re.compile(pattern, re.DOTALL).match(command, at)
        assert m, f"{name} does not stand at {at}: {command[at:at + 80]!r}"
        seen.append(name)
        at = m.end()
    return seen


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-HARNESS-CMD"), id=i) for i in ORDER_ROWS])
def test_order_of_the_command(case_id: str, tmp_path: Path) -> None:
    row = ORDER_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given a {row['harness']} ride on {row['base']}, caller text {row['caller_text']!r}, pr-open {row['pr_open']}"):
        built = _build(row["harness"], "m", mcp=row["mcp"], base=row["base"], caller=row["caller_text"],
                       pr_open=_pr_open(row["pr_open"], tmp_path))
    rc = int(row["rc?"])
    if row["order?"] == NONE:
        with allure.step(f"then no command is built: exit {rc}, the line {row['line?']}"):
            assert built == Refusal(rc, row["line?"]) and row["PR_OPEN_BASE?"] == NONE
        return
    assert isinstance(built, PodCommand) and rc == 0 and row["line?"] == "none"
    caller = "" if row["caller_text"] == NONE else row["caller_text"]
    with allure.step(f"then the parts stand in the order {row['order?']}"):
        config = {"claude": "/tmp/mcp-config.json", "opencode": "/tmp/opencode-session.json"}.get(row["harness"])
        config = config if (row["harness"] != "claude" or row["mcp"] != NONE) else None
        want = [c for c in row["order?"].split(", ")]
        assert _positions(built.command, caller, config) == want
    with allure.step(f"then PR_OPEN_BASE is exported as {row['PR_OPEN_BASE?']}"):
        exported = parts(built.command).pr_open_base
        assert exported is not None and exported[1:-1].replace("'\\''", "'") == row["PR_OPEN_BASE?"]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-HARNESS-CMD"), id=i) for i in WHICH_ROWS])
def test_which_harness_runs(case_id: str) -> None:
    row = WHICH_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given a dispatch of {row['dispatch']} on a claim with egress {row['egress']}, --harness {row['explicit']}"):
        # neither the claim's egress nor `--harness` is an input of the component: there is nothing to hand on
        assert set(inspect.signature(pod_command).parameters) == {
            "dispatch", "recipe", "issue", "base", "mcp", "caller_text", "max_turns", "pr_open", "run", "agent_pr_open"}
        built = _build(row["dispatch"])
    assert isinstance(built, PodCommand)
    with allure.step(f"then the command runs {row['harness?']}, read from the command"):
        assert harness_of(built.command) == row["harness?"]


def _build_run(row, tmp_path: Path) -> PodCommand | Refusal:
    asked = None if row["AGENT_PR_OPEN"] == NONE else row["AGENT_PR_OPEN"].replace("''", "")
    kw = {} if row["pr_open"] == "there" else {"pr_open": _pr_open(row["pr_open"], tmp_path)}
    return pod_command(Dispatch(row["harness"], "m"), None, None, "master", _opt(row["mcp"]), "", None,
                       run=row["run"], agent_pr_open=asked, **kw)


def _run_parts(command: str, run: str) -> list[str]:
    """The parts of a command ride's command in the order they stand, each matched where the last one ended; the
    command's text is matched byte for byte."""
    write = r"printf '%s' '[A-Za-z0-9+/=]+' \| base64 -d > "
    steps = [
        ("pull", re.escape(PULL_PRELUDE)),
        ("set +e", re.escape("set +e; ")),
        ("{", re.escape("{ ")),
        ("pr-open", r"mkdir -p /work/bin; " + write + r"/work/bin/pr-open; chmod \+x /work/bin/pr-open; "
                    r"export PATH=/work/bin:\$PATH PR_OPEN_BASE='[^']*'; "),
        ("config", write + r"/tmp/opencode-session\.json; export OPENCODE_CONFIG=/tmp/opencode-session\.json; "),
        ("run", re.escape("{ " + run + " ; } </dev/null")),
        ("}", re.escape(" ; } 2>&1 | tee /tmp/run.log; ")),
        ("finalize", re.escape(pc.FINALIZE) + r"$"),
    ]
    at, seen = 0, []
    for name, pattern in steps:
        m = re.compile(pattern).match(command, at)
        if m is None:
            assert name in ("pr-open", "config"), f"{name} does not stand at {at}: {command[at:at + 80]!r}"
            continue
        seen.append(name)
        at = m.end()
    assert at == len(command)
    return seen


_STAND_IN = """#!/usr/bin/env bash
printf '%s\\0' "$@" > "$SEEN/words"
printf '%s' "${OPENCODE_CONFIG-}" > "$SEEN/variable"
if [ -n "${OPENCODE_CONFIG-}" ]; then cat "$OPENCODE_CONFIG" > "$SEEN/config"; fi
cat > "$SEEN/stdin"
echo answered
"""

_REAL_BASH = [i for i in RUN_ROWS if i == next(iter(RUN_ROWS)) or RUN_ROWS[i]["harness"] == "opencode"]


def _run_in_bash(row, built: PodCommand, tmp_path: Path) -> None:
    """The group of the built command in a real bash, a stand-in in the harness's place on PATH."""
    program = row["run"].split()[0]
    with allure.step(f"given a stand-in for {program} on PATH, which reads its standard input to the end"):
        stand_in = tmp_path / "bin" / program
        stand_in.parent.mkdir()
        stand_in.write_text(_STAND_IN, encoding="utf-8")
        stand_in.chmod(0o755)
        # the pod's /tmp is this case's own directory, so that no run meets another's file
        group = built.group.replace("/tmp/", f"{tmp_path}/")
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_MAX_TURNS", "OPENCODE_CONFIG")}
        env |= {"PATH": f"{stand_in.parent}:{env['PATH']}", "SEEN": str(tmp_path)}
    with allure.step("when bash runs the group, its own standard input a pipe nobody closes"):
        read_end, write_end = os.pipe()
        try:
            done = subprocess.run(["bash", "-c", f"set +e; {{ {group} ; }} 2>&1"], stdin=read_end, env=env,
                                  capture_output=True, text=True, timeout=20, check=False)
        finally:
            os.close(read_end)
            os.close(write_end)
    with allure.step("then the stand-in answered, having read an empty standard input"):
        assert done.returncode == 0 and done.stdout == "answered\n", done.stdout
        assert (tmp_path / "stdin").read_bytes() == b""
    with allure.step("then it got the words bash reads out of the row's run"):
        script = 'printf "%s\\0" ' + row["run"].removeprefix(program)
        words = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout
        assert (tmp_path / "words").read_text(encoding="utf-8") == words
    if row["harness"] == "opencode":
        with allure.step("then it found OPENCODE_CONFIG set and the file there"):
            path, content = row["config_file?"].split(": ", 1)
            assert (tmp_path / "variable").read_text(encoding="utf-8") == path.replace("/tmp/", f"{tmp_path}/")
            assert (tmp_path / "config").read_text(encoding="utf-8") == content


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-HARNESS-CMD"), id=i) for i in RUN_ROWS])
def test_command_of_a_command_ride(case_id: str, tmp_path: Path) -> None:
    row = RUN_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given a {row['harness']} command ride, mcp {row['mcp']}, AGENT_PR_OPEN {row['AGENT_PR_OPEN']}, "
                     f"pr-open {row['pr_open']}, --run {row['run']!r}"):
        built = _build_run(row, tmp_path)
    rc = int(row["rc?"])
    if row["order?"] == NONE:
        with allure.step(f"then no command is built: exit {rc}, the line {row['line?']}"):
            assert built == Refusal(rc, row["line?"])
            assert row["PR_OPEN_BASE?"] == NONE and row["config_file?"] == NONE
        return
    assert isinstance(built, PodCommand) and rc == 0 and row["line?"] == "none"
    with allure.step(f"then the parts stand in the order {row['order?']}"):
        assert _run_parts(built.command, row["run"]) == row["order?"].split(", ")
    writes = {m[2]: base64.b64decode(m[1]).decode("utf-8") for m in WRITE.finditer(built.command)}
    with allure.step(f"then PR_OPEN_BASE is exported as {row['PR_OPEN_BASE?']}"):
        exported = re.search(r"PR_OPEN_BASE='([^']*)'", built.command)
        assert (exported[1] if exported else NONE) == row["PR_OPEN_BASE?"]
    with allure.step(f"then the config file is {row['config_file?']}"):
        writes.pop("/work/bin/pr-open", None)
        cell = row["config_file?"]
        assert writes == ({} if cell == "none" else dict([cell.split(": ", 1)]))
    if case_id in _REAL_BASH:
        _run_in_bash(row, built, tmp_path)
