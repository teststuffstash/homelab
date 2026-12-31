"""The six LAUNCH-ADMIT-LAUNCHER rows of "What the pod read answers" (homelab#5212).

One case per page row; id = the row's description cell. `world`, `kubectl_rc`, `stdout` and `answer?` are
read from the page at collection. The `kubectl` call is injected and answers the row's exit code and text; the
case asserts the one call sent and the answer the read gives, which is what `ExitRelease` is given. A row whose
`stdout` is two lines is the read after a create that failed (`read_pod_phase_and_session`).
"""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from launch.pod_gate import Kubectl
from launch.pod_phase import PodReadError, read_pod_phase, read_pod_phase_and_session
from page import table_under

ROWS = {r.id: r for r in table_under("What the pod read answers")}
CASE_IDS = [
    "a pod with a phase",
    "no text is no such pod",
    "a read that fails is not no such pod",
    "a read that fails is not believed, whatever it printed",
    "the read after a failed create answers the pod's session",
    "a pod with no session label after a failed create",
]
CASES = {i: ROWS[i] for i in CASE_IDS if i in ROWS}
POD, NAMESPACE = "agent-homelab-issue-42-r1", "homelab"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-ADMIT-LAUNCHER"), id=i) for i in CASES])
def test_pod_read(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    calls: list[list[str]] = []

    first, two_lines, second = row["stdout"].partition(", then ")
    printed = "".join(("" if line == "(empty)" else line) + end
                      for line, end in ((first, "\n" if two_lines else ""), (second, "")))

    def kubectl(argv, stdin):
        calls.append(list(argv))
        assert stdin is None
        return Kubectl(int(row["kubectl_rc"]), printed)

    with allure.step(f"given kubectl answering {row['kubectl_rc']} with {row['stdout']}"):
        try:
            if two_lines:
                phase, session = read_pod_phase_and_session(kubectl, NAMESPACE, POD)
                got = f"{phase}, of " + ("no session" if session is None else f"session {session}")
            else:
                phase = read_pod_phase(kubectl, NAMESPACE, POD)
                got = "none" if phase is None else phase
        except PodReadError:
            got = "unreadable"
    with allure.step("then one read was sent"):
        label = r'{"\n"}{.metadata.labels.homelab\.teststuff\.net/gateway-session}' if two_lines else ""
        assert calls == [["kubectl", "-n", NAMESPACE, "get", "pod", POD, "--ignore-not-found",
                          "-o", "jsonpath={.status.phase}" + label]]
    with allure.step(f"then the answer is {row['answer?']}"):
        assert got == row["answer?"]


def test_white_space_around_a_phase_is_left_out() -> None:
    """Unlabelled (the page says `unverified — no row`)."""
    assert read_pod_phase(lambda _a, _i: Kubectl(0, " Running\n"), NAMESPACE, POD) == "Running"
