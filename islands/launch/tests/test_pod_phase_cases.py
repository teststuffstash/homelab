"""The four LAUNCH-ADMIT-LAUNCHER rows of "What the pod read answers" (homelab#5212).

One case per page row; id = the row's description cell. `world`, `kubectl_rc`, `stdout` and `answer?` are
read from the page at collection. The `kubectl` call is injected and answers the row's exit code and text; the
case asserts the one call sent and the answer `read_pod_phase` gives, which is what `ExitRelease` is given.
"""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from launch.pod_gate import Kubectl
from launch.pod_phase import PodReadError, read_pod_phase
from page import table_under

ROWS = {r.id: r for r in table_under("What the pod read answers")}
CASE_IDS = [
    "a pod with a phase",
    "no text is no such pod",
    "a read that fails is not no such pod",
    "a read that fails is not believed, whatever it printed",
]
CASES = {i: ROWS[i] for i in CASE_IDS if i in ROWS}
POD, NAMESPACE = "agent-homelab-issue-42-r1", "homelab"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-ADMIT-LAUNCHER"), id=i) for i in CASES])
def test_pod_read(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    calls: list[list[str]] = []

    def kubectl(argv, stdin):
        calls.append(list(argv))
        assert stdin is None
        return Kubectl(int(row["kubectl_rc"]), "" if row["stdout"] == "(empty)" else row["stdout"])

    with allure.step(f"given kubectl answering {row['kubectl_rc']} with {row['stdout']}"):
        try:
            phase = read_pod_phase(kubectl, NAMESPACE, POD)
            got = "none" if phase is None else phase
        except PodReadError:
            got = "unreadable"
    with allure.step("then one read was sent"):
        assert calls == [["kubectl", "-n", NAMESPACE, "get", "pod", POD, "--ignore-not-found",
                          "-o", "jsonpath={.status.phase}"]]
    with allure.step(f"then the answer is {row['answer?']}"):
        assert got == row["answer?"]


def test_white_space_around_a_phase_is_left_out() -> None:
    """Unlabelled (the page says `unverified — no row`)."""
    assert read_pod_phase(lambda _a, _i: Kubectl(0, " Running\n"), NAMESPACE, POD) == "Running"
