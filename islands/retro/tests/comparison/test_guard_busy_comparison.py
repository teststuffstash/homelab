"""RETRO-GUARD-BUSY comparison (unlabelled): the old member's map, `retro_project <stack>` of agents/retro-project.sh (run
read-only), against the namespace the island probes, or its refusal. A difference needs a rulings.json entry."""

import subprocess

import pytest
from conftest import REPO
from rulings import check, check_known

from retro_island.guard_busy import Answer, decide

REQ = "RETRO-GUARD-BUSY"
STACKS = ["platform", "oracle", "sleep", "circles"]


def old_project(stack: str) -> str:
    """`<PROJECT> rc <return code>` of the old map; `—` = it set no PROJECT."""
    script = 'PROJECT=; . agents/retro-project.sh; retro_project "$1"; rc=$?; printf "%s rc %s" "${PROJECT:-—}" "$rc"'
    return subprocess.run(["bash", "-c", script, "bash", stack], cwd=REPO, capture_output=True, text=True, check=True).stdout


def island_project(stack: str) -> str:
    """The same line for the island, asked with an idle probe: only an unknown stack is refused."""
    decision = decide(stack, lambda namespace: Answer(0, "", ""))
    return f"{decision.namespace or '—'} rc {decision.rc or 0}"


@pytest.mark.parametrize("stack", STACKS)
def test_stack_namespace(stack):
    check(REQ, stack, old_project(stack), island_project(stack))


def test_no_ruling_for_an_unknown_case():
    check_known(REQ, set(STACKS))
