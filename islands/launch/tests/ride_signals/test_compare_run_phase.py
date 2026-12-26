"""The `run-phase-metric` replay family as a COMPARISON — the old launcher's `REPLAY:run-phase-metric` clause
vs `run_phase.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

The family's one stream runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`run-phase-adapter.sh`) at that path.
What is compared is the address and the samples of each push, and how many warning lines were printed (the
`# TYPE` / `# HELP` lines are the component's own text and are not). The old side holds its recorded
expectations before it is compared. `compare/run-phase-metric.rulings.tsv` rules every differing line.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams
from test_compare import check_rulings, ledger

HERE = Path(__file__).resolve().parent
MEMBER = "agents/agent-session.sh"
FAMILY = "run-phase-metric"
FIXTURE = f"{FAMILY}/{FAMILY}"
RULINGS = COMPARE / "run-phase-metric.rulings.tsv"
CONTROL = "# >>>REPLAY:run-phase-metric>>>\nrun_phase() { return 0; }\n# <<<REPLAY:run-phase-metric<<<\n"


def pushes(stream: list[str]) -> list[str]:
    """`PUSH <address>` and `SAMPLE <phase> <seconds>` lines in order, then `WARNINGS <n>`."""
    out: list[str] = []
    warnings = 0
    for ln in stream:
        if m := re.match(r"^CALL curl .* (\S+)$", ln):
            out.append(f"PUSH {m[1]}")
        elif m := re.match(r'^STDIN agent_run_phase_seconds\{phase="(\S+)"\} (\d+)$', ln):
            out.append(f"SAMPLE {m[1]} {m[2]}")
        elif ln.startswith("ERR "):
            warnings += 1
    return [*out, f"WARNINGS {warnings}"]


@pytest.fixture(scope="module")
def env():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("RIDE_SIGNALS_DIR", str(HERE))
        yield


@pytest.fixture(scope="module")
def old(env) -> tuple[int, list[str]]:
    rc, stream = action_streams(REPO / MEMBER, [FIXTURE], MEMBER, ground_rules=None)[FIXTURE]
    return rc, stream


@pytest.fixture(scope="module")
def new(env) -> list[str]:
    return action_streams(HERE / "run-phase-adapter.sh", [FIXTURE], MEMBER, ground_rules=None)[FIXTURE][1]


def test_the_old_launcher_side_holds_before_it_is_compared(env) -> None:
    rc, _ = action_streams(REPO / MEMBER, [FIXTURE], MEMBER, empty=False, ground_rules=None)[FIXTURE]
    assert rc == 0


def test_the_old_launchers_stream_is_the_recorded_one(old) -> None:
    got = pushes(old[1])
    assert got.count("PUSH http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/agent_run_phase/"
                     "project/openrouter-operator/issue/42/round/2/role/worker") == 7
    assert got[-1] == "WARNINGS 4"
    assert "SAMPLE pod-spinup 34" in got


def test_every_difference_is_ruled_and_every_ruling_has_a_difference(old, new) -> None:
    o, n = pushes(old[1]), pushes(new)
    report = f"{FAMILY}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}"
    allure.attach(report, name=f"comparison {FAMILY}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    rulings = ledger(RULINGS)
    unruled, stale = check_rulings({FAMILY: (o, n)}, rulings)
    assert not unruled, f"differences with no ruling in {RULINGS.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{RULINGS.name} lines with no difference:\n" + "\n".join(stale)
    assert set(rulings) <= {FAMILY}
    assert (o != n) == (FAMILY in rulings)


def test_control_that_sends_nothing_differs_from_the_old_launcher(tmp_path: Path, old, env) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = pushes(action_streams(control, [FIXTURE], MEMBER, ground_rules=None)[FIXTURE][1])
    assert stub == ["WARNINGS 0"] and stub != pushes(old[1])


def test_the_reader_reads_pushes_samples_and_warnings() -> None:
    stream = ["CALL curl -fsS --max-time 5 --data-binary @- http://p.test/x", "STDIN # TYPE a gauge",
              'STDIN agent_run_phase_seconds{phase="dispatch-gates"} 7', "ERR run_phase: a", "OUT RETURN 0"]
    assert pushes(stream) == ["PUSH http://p.test/x", "SAMPLE dispatch-gates 7", "WARNINGS 1"]


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("run-phase-adapter.sh", "run-phase-adapter.py")
                   for ln in (HERE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("metrics/job", "unknown phase", "unreachable", "agent_run_phase_seconds{"):
        assert word not in text, word
    assert os.environ is not None
