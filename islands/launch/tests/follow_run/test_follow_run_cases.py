"""LAUNCH-OUTCOME-FOLLOW: the rows of the page's two tables, read from the page. A row of "What a follow does"
starts the command as a process; a row of "When a follow ends" calls the run's entry in this process with a clock
and a wait of the case's own, so no case waits in real time. The stand-ins are `follow_run_support.py`'s.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import allure
import pytest
from follow_run_support import CREATED, PAGE, bench, pod_answer, stats, stream

from conftest import rule
from launch import follow_run
from page import table_under

DOES = table_under("What a follow does", page=PAGE)
ENDS = table_under("When a follow ends", page=PAGE)


def cases(table):
    return [pytest.param(r, marks=rule("LAUNCH-OUTCOME-FOLLOW"), id=r.id) for r in table]


def ride_cell(cell: str) -> tuple[list[str], dict[str, str]]:
    words = cell.split()
    env: dict[str, str] = {}
    while words and re.fullmatch(r"[A-Z_]+=[^ ]*", words[0]):
        name, _, value = words.pop(0).partition("=")
        env[name] = value
    return words, env


def log_cell(cell: str) -> str:
    return stats(cell.removeprefix("stats ")) if cell.startswith("stats ") else cell


@pytest.mark.parametrize("row", cases(DOES))
def test_what_a_follow_does(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv, extra = ride_cell(row["ride"])
    pod = "agent-homelab-issue-42-r1" if "--task" in argv else "agent-homelab-120000"
    phase, reason, exits, runtime = (row["pod"].split(", ") + [""] * 4)[:4]
    stays_open = phase == "Running"
    with bench(tmp_path, row["world"], pod, [stream([log_cell(row["log"])], stays_open=stays_open)],
               [pod_answer(phase, reason, exits, runtime)] * 3, log_cell(row["log"]) + "\n") as at:
        env = {**at.env(os.environ["PATH"]), **extra}
        with allure.step(f"when the command is started for the ride {row['ride']}"):
            process = subprocess.Popen([sys.executable, "-m", "launch.follow_run", *at.args(pod, argv)], env=env,
                                       cwd=tmp_path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            try:
                first = ""
                if stays_open:
                    first = process.stdout.readline()  # the stream is open, and the run has read it
                    process.send_signal(signal.SIGTERM)
                out, err = process.communicate(timeout=30)
            finally:
                process.kill()
        with allure.step("then the calls are the ones the row states, in order"):
            expected = [part.strip() for part in row["calls?"].split(" → ")]
            assert at.calls() == [part.split(" ", 1)[0] for part in expected], err
            sent = [json.loads(e["body"]) for e in at.entries() if e["key"] == "POST"]
            stated = [part.removeprefix("POST ") for part in expected if part.startswith("POST ")]
            assert sent == [json.loads(body) for body in stated]
        with allure.step(f"then the answer is {row['outcome?']}, class {row['class?']}, again {row['again?']}"):
            answer = at.answer()
            if row["outcome?"] == "no file":
                assert answer is None, answer
            else:
                wanted = {"OUTCOME": row["outcome?"], "CLASS": row["class?"], "AGAIN": row["again?"]}
                assert answer == {k: v for k, v in wanted.items() if v != "—"}
        with allure.step("then the caller token is on no argv, record or stream"):
            assert len(at.minted()) == sum(part == "mint" for part in expected)
            at.assert_no_token(first + out + err)
    if row.id == "a counted strike asks for another attempt":
        with allure.step("then the outcome's body is the class alone, and no other request reaches the gateway"):
            to_gateway = [e for e in at.entries() if e["argv"][0].startswith("/sessions")]
            assert [e["key"] for e in to_gateway] == ["POST", "DELETE"]
            assert json.loads(to_gateway[0]["body"]) == {"class": "harness-death"}


LINES = {"A": "A", "B": "B", "S": stats('{"exit_status":"clean"}')}


def log_lines(cell: str) -> list[str]:
    return [] if cell == "nothing" else [LINES[word] for word in cell.split()]


def streams_cell(cell: str) -> list[dict]:
    out = []
    for part in cell.split(" / "):
        lines, code = part.rsplit(", ", 1)
        out.append(stream(log_lines(lines), int(code)))
    return out


def pods_cell(cell: str) -> list[dict]:
    out = []
    for part in cell.split(" / "):
        phase, _, times = part.partition(" ×")
        out += [pod_answer(phase)] * int(times or 1)
    return out


@pytest.mark.parametrize("row", cases(ENDS))
def test_when_a_follow_ends(row, tmp_path: Path, monkeypatch, capfd) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    pod = "agent-homelab-issue-42-r1"
    streams, pods = streams_cell(row["streams"]), pods_cell(row["pods"])
    more = None if row["more"] == "—" else "".join(line + "\n" for line in log_lines(row["more"]))
    clock, waits, classed = [float(CREATED)], [], []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        clock[0] += seconds

    def classify(log: str, *rest):
        classed.append(log)
        return real(log, *rest)

    real = follow_run.classify
    monkeypatch.setattr(follow_run, "classify", classify)
    with bench(tmp_path, row["world"], pod, streams, pods, more) as at:
        for name, value in at.env(os.environ["PATH"]).items():
            monkeypatch.setenv(name, value)
        for name in ("AGENT_LOG_DEADLINE_S", "AGENT_GATEWAY_ATTEMPT", "AGENT_GATEWAY_AUTO_ATTEMPTS",
                     "AGENT_GATEWAY_CANARY"):
            monkeypatch.delenv(name, raising=False)
        if row["deadline"] != "—":
            monkeypatch.setenv("AGENT_LOG_DEADLINE_S", row["deadline"])
        with allure.step(f"when the run follows the streams {row['streams']} and the pods {row['pods']}"):
            follow_run.main(at.args(pod, ["--task", "issue-42", "--recipe", ".agents/fix.yaml"]),
                            now=lambda: clock[0], wait=wait)
        out, err = capfd.readouterr()
        with allure.step("then every stream and read the row lists is made, in order, and no other"):
            expected = ["wait", "push", *["logs", "pod"] * len(streams), *["pod"] * (len(pods) - len(streams))]
            expected += ["more"] if more is not None else []
            if row["outcome?"] == "ended":
                expected.append("POST")
            expected.append("phase")
            if pods[-1]["phase"] in ("Succeeded", "Failed", "gone"):
                expected.append("DELETE")
            if row["outcome?"] == "ended":
                expected.append("ring")
            assert at.calls() == expected, err
        with allure.step(f"then OUTCOME is {row['outcome?']}, with no AGAIN"):
            answer = at.answer()
            assert answer is not None and answer["OUTCOME"] == row["outcome?"] and "AGAIN" not in answer
        with allure.step(f"then the kept log holds {row['kept?']}"):
            kept = log_lines(row["kept?"])
            assert out.splitlines() == kept
            assert [log.splitlines() for log in classed] == ([kept] if row["outcome?"] == "ended" else [])
        with allure.step(f"then the run waited {row['waited?']} s"):
            assert sum(waits) == int(row["waited?"])
        at.assert_no_token(out + err)


def test_a_mint_that_fails_sends_the_gateway_nothing_and_still_rings(tmp_path: Path) -> None:
    """The page lists a mint that fails as having a case and no row."""
    pod = "agent-homelab-issue-42-r1"
    with bench(tmp_path, "stack-platform · gw-outcome-clean", pod, [stream([stats('{"exit_status":"clean"}')])],
               [pod_answer("Succeeded")], mint_fails=True) as at:
        env = {**at.env(os.environ["PATH"]), "AGENT_GATEWAY_CALLER_SA": "platform-agents/agentstack-loop"}
        argv = ["--task", "issue-42", "--recipe", ".agents/fix.yaml"]
        done = subprocess.run([sys.executable, "-m", "launch.follow_run", *at.args(pod, argv)], env=env,
                              cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                              check=False)
        assert at.calls() == ["wait", "push", "logs", "pod", "mint", "phase", "mint", "ring"], done.stderr
        assert at.answer() == {"CLASS": "none", "OUTCOME": "ended"}
        at.assert_no_token(done.stdout + done.stderr)
