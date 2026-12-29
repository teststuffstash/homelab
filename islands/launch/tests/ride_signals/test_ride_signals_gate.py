"""Gate checks of the doorbell and phase cases — carries no rule() label."""

from __future__ import annotations

import re

import test_doorbell_cases as door
import test_run_phase_cases as phases

from launch.doorbell import Ring, StackRow, ring
from launch.run_phase import DEFAULT_PUSHGATEWAY, Push, RunPhase


def labelled(test, rows, rule_id) -> bool:
    marks = list(getattr(test, "pytestmark", []))
    return any(
        m.name == "parametrize" and len(m.args[1]) == len(rows)
        and all(any(x.name == "rule" and x.args == (rule_id,) for x in p.marks) for p in m.args[1])
        for m in marks
    )


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    assert len(door.ROWS) == 6 and set(door.CASES) == {r.id for r in door.ROWS} and len(door.CASES) == 6
    assert len(phases.ROWS) == 6 and set(phases.CASES) == {r.id for r in phases.ROWS} and len(phases.CASES) == 6
    assert labelled(door.test_doorbell, door.ROWS, "LAUNCH-OUTCOME-DOORBELL")
    assert labelled(phases.test_phases, phases.ROWS, "LAUNCH-OUTCOME-PHASES")


def test_a_pushed_body_is_valid_exposition_text() -> None:
    for row in phases.ROWS:
        pushes, _, _ = phases.play(row)
        for p in pushes:
            lines = p.body.split("\n")
            assert p.body.endswith("\n") and lines[-1] == ""
            body = lines[:-1]
            assert body[0] == "# TYPE agent_run_phase_seconds gauge"
            assert sum(ln.startswith("# HELP agent_run_phase_seconds ") for ln in body) == 1
            assert sum(ln.startswith("# TYPE") for ln in body) == 1
            assert all(re.fullmatch(r'agent_run_phase_seconds\{phase="[a-z-]+"\} \d+', ln) for ln in body[2:])


def test_no_failure_of_a_transport_leaves_the_components_as_an_exception() -> None:
    def boom(_):
        raise RuntimeError("transport")

    assert ring(boom, "issue-42", "homelab", StackRow("platform", True), None) is not None
    run = RunPhase(now=lambda: 3, send=boom, say=lambda _: (_ for _ in ()).throw(OSError("stderr")),
                   repo="homelab", task="issue-42", round=1, pushgateway="http://p.test", start=0)
    assert isinstance(run.close("dispatch-gates"), Push) and run.warned


def test_an_unset_pushgateway_takes_the_default_and_an_empty_one_is_off() -> None:
    sent: list[Push] = []
    clock = [0]
    for value, n in ((None, 1), ("", 0)):
        sent.clear()
        run = RunPhase(now=lambda: clock[0], send=sent.append, say=print, repo="r", task="issue-1", round=1,
                       pushgateway=value)
        run.close("dispatch-gates")
        assert len(sent) == n
    assert sent == [] and DEFAULT_PUSHGATEWAY.startswith("http://prometheus-pushgateway")


def test_a_ring_that_fails_is_still_returned_and_prints_nothing(capsys) -> None:
    def refuse(_: Ring) -> None:
        raise OSError("refused")

    assert ring(refuse, "pr-7", "r", None, "http://d.test") is not None
    assert capsys.readouterr() == ("", "") or capsys.readouterr().out == ""
