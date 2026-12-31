"""LAUNCH-DISPATCH-WHOLE: the rows of the page's four tables — one case per row, each starting the command as a
process, its cells read from the page. The stand-ins are `launch_run_support.py`'s. Below the rows: cases of what
the page states without a row.
"""

from __future__ import annotations

import json
import re
import signal
import sys
from pathlib import Path

import allure
import pytest

from conftest import rule
from dispatch_run import test_dispatch_run_cases as dispatch
from launch_run.launch_run_support import (
    BASE_ARGV,
    PAGE,
    PINS,
    Pushgateway,
    created,
    ended_dispatch,
    followed,
    run_both,
    run_standins,
    stop_when_ready,
)
from page import table_under

ENDS = table_under("How a launch ends", page=PAGE)
GIVEN = table_under("What the two runs are given", page=PAGE)
BOTH = table_under("With both runs", page=PAGE)
REPORTS = table_under("What a launch reports", page=PAGE)
END_PATH = "/metrics/job/launch_island_member/member/ride-end/repo/homelab"
PUSH_FAILED = "launch-island: signal push failed"


def cases(table):
    return [pytest.param(r, marks=rule("LAUNCH-DISPATCH-WHOLE"), id=r.id) for r in table]


def _step(cell: str) -> dict:
    found = re.fullmatch(r"(.*?)(?: \((stopped|stopped late|stopped by INT)\))?", cell)
    words, stop = found[1].split(), found[2]
    if words == ["nothing"]:
        step = {"records": None}
    elif words == ["created"]:
        step = created()
    elif words[0] in ("refused", "deferred"):
        step = ended_dispatch(words[0], words[1])
    elif words[0] == "again":
        step = followed(again=words[1])
    else:
        step = followed(words[0])
    if stop:
        step["stop"] = "late" if stop == "stopped late" else "before"
    return step


def _steps(cell: str) -> list[dict]:
    return [] if cell == "—" else [_step(part.strip()) for part in cell.split(" / ")]


@pytest.mark.parametrize("row", cases(ENDS))
def test_how_a_launch_ends(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    dispatched, follows = _steps(row["dispatch"]), _steps(row["follow"])
    by_int = "(stopped by INT)" in row["follow"]
    stops = "(stopped" in row["dispatch"] + row["follow"]
    signum = signal.SIGINT if by_int else signal.SIGTERM
    with allure.step(f"when the runs leave: dispatch {row['dispatch']}, follow {row['follow']}"):
        result = run_standins(tmp_path, dispatched, follows, during=stop_when_ready(signum) if stops else None)
    with allure.step("then each run is started as often as the row says, and a stop reaches the one going"):
        assert (len(result.of("dispatch")), len(result.of("follow"))) == (len(dispatched), len(follows))
        assert [e["signum"] for e in result.of("signal")] == ([signum] if stops else [])
    with allure.step(f"then it exits {row['rc?']}"):
        assert result.rc == int(row["rc?"]), result.stderr
    with allure.step(f"then stderr is {row['stderr?']}"):
        wanted = [] if row["stderr?"] == "none" else row["stderr?"].split(" + ")
        assert result.stderr.splitlines() == wanted


CIRCLES_OWN = "https://github.com/x/y.git"
# `case` cells, as the page writes them (backticks dropped): (environment, images.env, argv added, first AGAIN)
CASES: dict[str, tuple[dict[str, str], str | None, list[str], str | None]] = {
    "—": ({}, PINS, [], None),
    "GROUND_RULES_FILE=/g.md": ({"GROUND_RULES_FILE": "/g.md"}, PINS, [], None),
    "GROUND_RULES_FILE=": ({"GROUND_RULES_FILE": ""}, PINS, [], None),
    "AGENT_BASE_IMAGE=r/base:0": ({"AGENT_BASE_IMAGE": "r/base:0"}, PINS, [], None),
    "images.env is # AGENT_BASE_IMAGE=r/base:2 and AGENT_DIND_IMAGE=r/dind:1":
        ({}, "# AGENT_BASE_IMAGE=r/base:2\nAGENT_DIND_IMAGE=r/dind:1\n", [], None),
    "there is no images.env; AGENT_BASE_IMAGE=r/base:0": ({"AGENT_BASE_IMAGE": "r/base:0"}, None, [], None),
    f"the argv has --context-repo {CIRCLES_OWN}": ({}, PINS, ["--context-repo", CIRCLES_OWN], None),
    "again 2": ({}, PINS, [], "2"),
    "AGENT_GATEWAY_ATTEMPT=2, and the first follow run answers again 3 in place of again 2":
        ({"AGENT_GATEWAY_ATTEMPT": "2"}, PINS, [], "3"),
}


@pytest.mark.parametrize("row", cases(GIVEN))
def test_what_the_two_runs_are_given(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    env, images, added, again = CASES[row["case"]]
    argv = [row["repo"], "--task", "issue-42", "--recipe", ".agents/fix.yaml", *added]
    rounds = 2 if again else 1
    follows = ([followed(again=again)] if again else []) + [followed()]
    with allure.step(f"when the ride of {row['repo']} is started: {row['case']}"):
        result = run_standins(tmp_path, [created()] * rounds, follows, argv=argv, env=env, images=images)
    assert result.rc == 0, result.stderr
    starts = [e for e in result.entries if e["name"] in ("dispatch", "follow")]
    assert [e["name"] for e in starts] == ["dispatch", "follow"] * rounds
    for part in row["given?"].split("; "):
        with allure.step(f"then both runs are given: {part}"):
            if part.startswith("argv + "):
                extra = part.removeprefix("argv + ")
                wanted = argv + ([] if extra == "nothing" else extra.split())
                assert [e["argv"] for e in starts] == [wanted] * len(starts)
            elif part.startswith("attempts "):
                values = [None if v == "unset" else v for v in part.removeprefix("attempts ").split(" / ")]
                if len(values) < rounds:
                    values = values * rounds
                assert [e["env"]["AGENT_GATEWAY_ATTEMPT"] for e in starts] == [v for v in values for _ in range(2)]
            elif part.endswith(" unset"):
                assert [e["env"][part.removesuffix(" unset")] for e in starts] == [None] * len(starts)
            else:
                name, _, value = part.partition("=")
                value = re.sub(r"^/c/", f"{tmp_path}/", value)
                assert [e["env"][name] for e in starts] == [value] * len(starts)


def _listed(cell: str) -> list[str]:
    return [] if cell in ("none", "—") else [part.strip() for part in cell.split(",")]


@pytest.mark.parametrize("row", cases(BOTH))
def test_with_both_runs(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    stack, *gateway = [w.strip() for w in row["world"].split("·")]
    assert stack == "stack-platform"
    logs = [] if row["log"] == "—" else row["log"].split(" / ")
    base = dispatch.Case()
    with allure.step(f"when the base ride is started, its pods' logs ending {row['log']}"):
        result = run_both(tmp_path, base.argv, gateway, logs, base.standins, base.recipes["fix.yaml"])
    with allure.step(f"then it exits {row['rc?']}"):
        assert result.rc == int(row["rc?"]), result.stderr
    with allure.step(f"then the admissions' attempts are {row['admissions?']}"):
        attempts = [str(json.loads(e["body"]).get("attempt", 1)) for e in result.of("admission")]
        assert attempts == _listed(row["admissions?"])
    with allure.step(f"then {row['pods?']} pods are created"):
        assert [e["key"] for e in result.of("kubectl")].count("create Pod") == int(row["pods?"]), result.stderr
    with allure.step(f"then the outcomes sent are {row['outcomes?']}"):
        assert [json.loads(e["body"])["class"] for e in result.of("outcome")] == _listed(row["outcomes?"])
    with allure.step(f"then {row['released?']} sessions are released and the doorbell rings {row['rings?']} times"):
        assert (len(result.of("release")), len(result.of("ring"))) == (int(row["released?"]), int(row["rings?"]))


def _gauges(body: str) -> dict[str, int]:
    lines = [line.split(" ") for line in body.splitlines() if not line.startswith("#")]
    return {name: int(value) for name, value in lines}


def _in_a_pod(root: Path, url: str) -> dict[str, str]:
    """The two variables under which an unset address is the stand-in's (LAUNCH-SWITCH-REPORT)."""
    (root / "namespace").write_text("homelab", encoding="utf-8")
    return {"LAUNCH_ISLAND_POD_NAMESPACE_FILE": str(root / "namespace"), "LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT": url}


@pytest.mark.parametrize("row", cases(REPORTS))
def test_what_a_launch_reports(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    dispatched, follows = _steps(row["dispatch"]), _steps(row["follow"])
    stops = "(stopped" in row["dispatch"] + row["follow"]
    with Pushgateway(500 if row["pushgateway"] == "refuses" else 200) as push:
        # `off` stands in a pod whose default is the stand-in, so reading empty as unset would send there
        env = {**_in_a_pod(tmp_path, push.url), "AGENT_PUSHGATEWAY_URL": "" if row["pushgateway"] == "off" else push.url}
        with allure.step(f"given a Pushgateway that {row['pushgateway']}"):
            pass
        with allure.step(f"when the runs leave: dispatch {row['dispatch']}, follow {row['follow']}"):
            result = run_standins(tmp_path, dispatched, follows, env=env,
                                  during=stop_when_ready() if stops else None)
        with allure.step(f"then it exits {row['rc?']}"):
            assert result.rc == int(row["rc?"]), result.stderr
        with allure.step(f"then the report is {row['report?']}"):
            if row["report?"] == "none":
                assert push.requests == []
            else:
                ((method, path, body),) = push.requests
                assert (method, path) == ("PUT", END_PATH)
                gauges = _gauges(body)
                assert gauges.pop("launch_island_ride_last_end_timestamp_seconds") > 0
                code, erred = re.fullmatch(r"exit (\d+), erred ([01])", row["report?"]).groups()
                assert gauges == {"launch_island_ride_last_exit_code": int(code),
                                  "launch_island_ride_erred": int(erred)}
        with allure.step(f"then stderr holds the push-failed line: {row['line?']}"):
            assert (PUSH_FAILED in result.stderr.splitlines()) == (row["line?"] == "yes"), result.stderr


# Below: cases of no row of the page — what it states and marks as unverified there.


def test_a_canary_s_strike_is_reported_and_not_run_again(tmp_path: Path) -> None:
    """The dispatch run's row "an entry canary", its ride ending in a harness death."""
    (row,) = [r for r in dispatch.COMMANDS if r.id == "an entry canary"]
    case = dispatch.command_case(row)
    status, body = case.gateway
    result = run_both(tmp_path, case.argv, ["gw-dispatch-bound", "gw-outcome-strike"], ["harness-death"],
                      dispatch.Case().standins, "", admitted={"status": status, "body": body}, extra=case.env)
    assert result.rc == 0, result.stderr
    assert [json.loads(e["body"])["class"] for e in result.of("outcome")] == ["harness-death"]
    assert (len(result.of("admission")), len(result.of("release")), len(result.of("ring"))) == (1, 1, 0)
    assert [e["key"] for e in result.of("kubectl")].count("create Pod") == 1


def test_the_follow_run_is_given_the_dispatch_runs_records_and_the_stacks_file(tmp_path: Path) -> None:
    result = run_standins(tmp_path, [created()], [followed()])
    (follow,) = result.of("follow")
    opts = dict(follow["opts"])
    assert opts.pop("--out")
    assert opts == {"--bind": "homelab/sa/pod", "--session": "s-1", "--gateway": "http://gw", "--rail": "anthropic",
                    "--harness": "claude", "--created": "1000", "--gates": "7",
                    "--stacks": str(tmp_path / "agents" / "stacks.json")}
    assert follow["mode"] == 0o700


def test_what_the_dispatch_run_wrote_to_stderr_follows_its_lines(tmp_path: Path) -> None:
    result = run_standins(tmp_path, [{**ended_dispatch("refused", "2"), "stderr": "noise\n"}], [])
    assert (result.rc, result.stderr) == (2, "x\nnoise\n")


def test_an_answer_without_its_last_record_is_none(tmp_path: Path) -> None:
    result = run_standins(tmp_path, [{"records": [["LINE", "x"]]}], [])
    assert result.rc == 1 and result.stderr.startswith("launch: the dispatch run ended without an answer")


def test_a_ride_s_log_appears_while_the_ride_goes_on(tmp_path: Path) -> None:
    def during(process) -> str:
        line = process.stdout.readline()  # the follow run waits for the file below until this is read
        assert process.poll() is None
        (tmp_path / "seen").touch()
        return line

    result = run_standins(tmp_path, [created()], [{**followed(), "stdout": "a line\n", "until": "seen"}],
                          during=during)
    assert (result.rc, result.stdout) == (0, "a line\n")


def test_of_two_pins_for_one_name_the_last_counts(tmp_path: Path) -> None:
    result = run_standins(tmp_path, [created()], [followed()],
                          images="AGENT_BASE_IMAGE=r/base:1\nAGENT_BASE_IMAGE=r/base:2\n")
    assert [e["env"]["AGENT_BASE_IMAGE"] for e in result.of("dispatch")] == ["r/base:2"]


@pytest.mark.parametrize("command", [[], ["--"], ["--checkout", "."]], ids=["nothing", "no checkout", "no dashes"])
def test_a_command_line_that_is_not_the_commands_starts_nothing(command: list[str], tmp_path: Path) -> None:
    result = run_standins(tmp_path, [], [], argv=BASE_ARGV, command=command)
    assert (result.rc, result.entries) == (2, [])
    assert result.stderr == "usage: launch_run --checkout D -- ARGV\n"


@pytest.mark.parametrize("in_a_pod", [True, False], ids=["in a pod", "outside one"])
def test_an_unset_address_is_the_pushgateways_of_a_pod_only(in_a_pod: bool, tmp_path: Path) -> None:
    """LAUNCH-SWITCH-REPORT's address. The support sets the variable empty, so it is taken out on the way."""
    with Pushgateway() as push:
        env = _in_a_pod(tmp_path, push.url)
        if not in_a_pod:
            env["LAUNCH_ISLAND_POD_NAMESPACE_FILE"] = str(tmp_path / "no-such-file")
        unset = [sys.executable, "-c", "import os, sys; del os.environ['AGENT_PUSHGATEWAY_URL']; "
                 "os.execv(sys.executable, [sys.executable, '-m', 'launch.launch_run', *sys.argv[1:]])",
                 "--checkout", str(tmp_path), "--"]
        result = run_standins(tmp_path, [created()], [followed()], env=env, launcher=unset)
        assert result.rc == 0, result.stderr
        assert [path for _, path, _ in push.requests] == ([END_PATH] if in_a_pod else [])
