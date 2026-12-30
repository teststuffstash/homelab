"""The ten LAUNCH-ADMIT-LAUNCHER rows of "What an exit does to the session" (homelab#3956).

One case per page row; id = the row's description cell. `world`, `pod_created`, `pod`, `pod_read?`,
`released?` and `left_line?` are read from the page at collection. The dispatch each case starts
from is world `gw-dispatch-bound`, loaded through the strict reader and admitted by the island's
own `GatewayAdmit`; the gateway transport and the pod read are injected.
"""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from launch.exit_release import ExitRelease
from launch.gateway_admit import GatewayAdmit, Reply, Request
from launch.launcher_admission import DEFAULT_GATEWAY_URL
from launch.pod_gate import Kubectl
from page import table_under
from test_launcher_cases import OK_TOKEN
from worlds import load_world

ROWS = {r.id: r for r in table_under("What an exit does to the session")}
CASE_IDS = [
    "an exit before the pod create releases the session",
    "an exit while the pod runs leaves the session to its ride",
    "a pending pod is still the ride",
    "a succeeded pod's session is released",
    "a failed pod's session is released",
    "a pod that is gone holds no session",
    "a pod read that fails releases nothing",
    "a failed create beside another session's pod releases the session",
    "a failed create beside its own session's pod leaves it",
    "a failed create beside a pod with no session label leaves it",
]
CASES = {i: ROWS[i] for i in CASE_IDS if i in ROWS}
POD = "agent-homelab-issue-42-r1"
BIND = f"homelab/agentstack-worker/{POD}"


class Gateway:
    def __init__(self, dispatch) -> None:
        self.dispatch, self.requests = dispatch, []

    def __call__(self, req: Request) -> Reply:
        self.requests.append(req)
        if req.method == "DELETE":
            return Reply(200, {"released_at": "2026-11-01T15:00:00Z"})
        return Reply(self.dispatch.get("status"), self.dispatch.get("body"))


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-ADMIT-LAUNCHER"), id=i) for i in CASES])
def test_exit(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["world"].split(" · ") == ["stack-platform", "gw-dispatch-bound"]
    gw = Gateway(load_world("gw-dispatch-bound"))
    token = lambda: OK_TOKEN  # noqa: E731
    admission = GatewayAdmit(gw, token, DEFAULT_GATEWAY_URL).admit(
        ["--stack", "platform", "--role", "worker", "--task", "issue-42", "--round", "1", "--bind", BIND])
    assert admission.rc == 0 and admission.session_id == "s-coord-1"
    gw.requests.clear()

    pod_calls = []
    assert row["pod_created"] in ("no", "yes", "yes, and it failed")
    failed = row["pod_created"] == "yes, and it failed"

    def kubectl(argv, _stdin):
        pod_calls.append(argv)
        if row["pod"] == "unreadable":
            return Kubectl(1, "", "the pod read fails")
        if failed:
            phase, session = row["pod"].split(", of ")
            return Kubectl(0, phase + "\n" + ("" if session == "no session" else session.removeprefix("session ")))
        return Kubectl(0, "" if row["pod"] == "none" else row["pod"] + "\n")

    with allure.step(f"given pod_created {row['pod_created']}, pod {row['pod']}"):
        decision = ExitRelease(gw, kubectl).on_exit(
            admission, token, DEFAULT_GATEWAY_URL, BIND, row["pod_created"] != "no", failed)

    with allure.step(f"then pod read? {row['pod_read?']}"):
        assert len(pod_calls) == (1 if row["pod_read?"] == "yes" else 0)
        if pod_calls:
            label = r'{"\n"}{.metadata.labels.homelab\.teststuff\.net/gateway-session}' if failed else ""
            assert pod_calls == [["kubectl", "-n", "homelab", "get", "pod", POD, "--ignore-not-found",
                                  "-o", "jsonpath={.status.phase}" + label]]
    with allure.step(f"then released? {row['released?']}"):
        deletes = [r for r in gw.requests if r.method == "DELETE"]
        assert len(deletes) == (1 if row["released?"] == "yes" else 0)
        if deletes:
            assert deletes[0].path == "/sessions/s-coord-1" and deletes[0].base == DEFAULT_GATEWAY_URL
            assert deletes[0].headers["Authorization"] == f"Bearer {OK_TOKEN}"
    with allure.step(f"then left line {row['left_line?']}"):
        assert decision.stderr == (None if row["left_line?"] == "—" else row["left_line?"])
