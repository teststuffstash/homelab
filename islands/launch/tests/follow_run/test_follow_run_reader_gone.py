"""A reader of the run's lines that has gone changes nothing about the end of the ride: every `say` raises here,
and the run still rings, writes its answer and releases the session. No row of the page states it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from follow_run_support import CREATED, bench, pod_answer, stats, stream

from launch import follow_run

POD = "agent-homelab-issue-42-r1"
ARGV = ["--task", "issue-42", "--recipe", ".agents/fix.yaml"]


def follow(at, monkeypatch, say) -> None:
    for name, value in at.env(os.environ["PATH"]).items():
        monkeypatch.setenv(name, value)
    for name in ("AGENT_GATEWAY_ATTEMPT", "AGENT_GATEWAY_AUTO_ATTEMPTS", "AGENT_GATEWAY_CANARY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_LOG_DEADLINE_S", "5")
    monkeypatch.setattr(follow_run, "say", say)
    clock = [float(CREATED)]

    def wait(seconds: float) -> None:
        clock[0] += seconds

    follow_run.main(at.args(POD, ARGV), now=lambda: clock[0], wait=wait)


@pytest.mark.parametrize(
    ("gateway", "exit_status", "answer", "last"),
    [
        ("gw-outcome-clean", "clean", {"CLASS": "none", "OUTCOME": "ended"}, "ring"),
        ("gw-outcome-strike", "harness-death", {"CLASS": "harness-death", "AGAIN": "2", "OUTCOME": "ended"}, "DELETE"),
    ],
)
def test_a_report_line_nobody_reads_keeps_the_end(gateway, exit_status, answer, last, tmp_path: Path,
                                                  monkeypatch) -> None:
    said: list[str] = []

    def broken(line: str) -> None:
        said.append(line)
        raise BrokenPipeError

    log = stats(json.dumps({"exit_status": exit_status}))
    with bench(tmp_path, f"stack-platform · {gateway}", POD, [stream([log])], [pod_answer("Succeeded")]) as at:
        follow(at, monkeypatch, broken)
        assert said  # a line was due
        assert at.calls()[-1] == last
        assert at.answer() == answer


def test_a_give_up_line_nobody_reads_keeps_the_release(tmp_path: Path, monkeypatch) -> None:
    said: list[str] = []

    def broken(line: str) -> None:
        said.append(line)
        world = tmp_path / "world.json"  # the pod goes between the last read and the exit rule's
        world.write_text(json.dumps({**json.loads(world.read_text()), "last": pod_answer("gone")}))
        raise BrokenPipeError

    with bench(tmp_path, "stack-platform", POD, [stream([], 1)] * 2, [pod_answer("Pending")] * 2) as at:
        follow(at, monkeypatch, broken)
        assert said[0].startswith("→ gave up following")
        assert at.calls()[-2:] == ["phase", "DELETE"]
        assert at.answer() == {"OUTCOME": "left"}
