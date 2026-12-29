"""RETRO-GUARD-BUSY (specs/guard.md) — no world. One case per row of the page's table: the decision for a stack and the probe's
answer, and which namespace the probe was asked for, how often."""

import allure
import pytest
from conftest import rule

from retro_island.guard_busy import Answer, decide

pytestmark = rule("RETRO-GUARD-BUSY")

RUNNING = "agent-homelab-issue-1-r1   1/1   Running   0     5m\n"
STDOUT = {"nothing": "", "running": RUNNING, "finished": "agent-homelab-issue-1-r1   0/1   Completed   0     2h\n"}
STDERR = {
    "nothing": "",
    "refused": "Error from server (Forbidden): pods is forbidden\n",
    "empty": "No resources found in openrouter-operator namespace.\n",
}
HOMELAB = {"none": "", "one running": RUNNING}
RC = {"continue": None, "1": 1}


@pytest.mark.parametrize(
    "world, stack, probe_exit, probe_stdout, probe_stderr, pods_in_homelab, expected_namespace, expected_probes, expected_rc",
    [
        pytest.param("—", "platform", "0", "nothing", "nothing", "none", "openrouter-operator", "1", "continue", id="idle ride namespace"),
        pytest.param("—", "platform", "0", "running", "nothing", "none", "openrouter-operator", "1", "1", id="a worker rides the ride namespace"),
        pytest.param("—", "platform", "1", "nothing", "refused", "none", "openrouter-operator", "1", "1", id="⚖ the probe itself failed — busy, not idle"),
        pytest.param("—", "platform", "0", "nothing", "nothing", "one running", "openrouter-operator", "1", "continue", id="⚖ a fixer in a sibling platform namespace does not refuse"),
        pytest.param("—", "platform", "0", "nothing", "empty", "none", "openrouter-operator", "1", "continue", id="the stderr line of an empty list is not read"),
        pytest.param("—", "platform", "0", "finished", "nothing", "none", "openrouter-operator", "1", "1", id="⚖ a finished pod that is still listed is busy"),
        pytest.param("—", "oracle", "0", "nothing", "nothing", "none", "oracle-fleet", "1", "continue", id="the oracle stack rides `oracle-fleet`"),
        pytest.param("—", "sleep", "0", "running", "nothing", "none", "sleep-tracking", "1", "1", id="the sleep stack rides `sleep-tracking`"),
        pytest.param("—", "circles", "—", "—", "—", "none", "—", "0", "1", id="an unknown stack fails before any probe"),
    ],
)
def test_ride_namespace_busy(world, stack, probe_exit, probe_stdout, probe_stderr, pods_in_homelab, expected_namespace, expected_probes, expected_rc):
    allure.dynamic.parameter("world", world)
    # The page's headers hold spaces, which no argname can.
    allure.dynamic.parameter("probe exit", probe_exit)
    allure.dynamic.parameter("probe stdout", probe_stdout)
    allure.dynamic.parameter("probe stderr", probe_stderr)
    allure.dynamic.parameter("pods in `homelab`", pods_in_homelab)
    asked: list[str] = []

    def probe(namespace: str) -> Answer:
        asked.append(namespace)
        if namespace == "homelab":
            return sibling
        assert namespace == expected_namespace and answered, f"probe asked for {namespace}"
        return answered

    with allure.step(f"given world={world}: the probe answers probe exit={probe_exit} (probe_exit), probe stdout={probe_stdout} (probe_stdout), probe stderr={probe_stderr} (probe_stderr)"):
        answered = None if probe_exit == "—" else Answer(int(probe_exit), STDOUT[probe_stdout], STDERR[probe_stderr])
    with allure.step(f"given pods in `homelab`={pods_in_homelab} (pods_in_homelab)"):
        sibling = Answer(0, HOMELAB[pods_in_homelab], "")
    with allure.step(f"when the guard decides for stack={stack}"):
        decision = decide(stack, probe)
    with allure.step(f"then expected_namespace={expected_namespace}"):
        assert set(asked) == ({expected_namespace} if expected_namespace != "—" else set())
        assert decision.namespace == (expected_namespace if expected_namespace != "—" else None)
    with allure.step(f"then expected_probes={expected_probes}"):
        assert len(asked) == int(expected_probes)
    with allure.step(f"then expected_rc={expected_rc}"):
        assert decision.rc == RC[expected_rc]
