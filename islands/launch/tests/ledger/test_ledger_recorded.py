"""LAUNCH-PREFLIGHT-LEDGER, acceptance 3 and 4: the two recorded answers read as the old `gb_ledger` prints them,
and the function is what `goal_step` takes as `read_ledger`."""

from __future__ import annotations

import shutil
import subprocess
import typing
from decimal import Decimal
from pathlib import Path

import allure
import pytest
from ledger_support import PROXY_VARS, pushgateway

from conftest import REPO, rule
from launch import goal_step
from launch.ledger_read import read_ledger

FIX = REPO / "agents" / "replay" / "fixtures" / "goal-budget-gate" / "rows"
RECORDED = ["subscription-ride-within", "subscription-ride-rows"]
BASH = shutil.which("bash") or "/bin/bash"


def old_lines(metrics: Path) -> dict[tuple[str, str], str]:
    script = f'curl() {{ cat "{metrics}"; }}; source "{REPO}/agents/goal-budget.sh"; gb_ledger'
    p = subprocess.run([BASH, "-c", script], capture_output=True, text=True, check=True)
    return {(a, b): c for a, b, c in (ln.split() for ln in p.stdout.splitlines())}


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-PREFLIGHT-LEDGER"), id=r) for r in RECORDED])
def test_recorded_answer_reads_as_the_old_reader_prints_it(row: str, monkeypatch: pytest.MonkeyPatch) -> None:
    metrics = FIX / row / "pushgateway-metrics.txt"
    old = old_lines(metrics)
    assert old
    for v in PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    keys = tuple(f"teststuffstash/{repo}#{n}" for repo, n in old)
    with pushgateway(200, metrics.read_text()) as (address, _):
        monkeypatch.setenv("AGENT_PUSHGATEWAY_URL", address)
        with allure.step("when the recorded answer is read"):
            got = read_ledger(keys)
    with allure.step("then every amount is the old line's, and a 0.0000 line is a subscription entry"):
        assert set(got) == set(keys)
        for (repo, n), amount in old.items():
            e = got[f"teststuffstash/{repo}#{n}"]
            assert e.spend.quantize(Decimal("0.0001")) == Decimal(amount)
            assert e.subscription == (amount == "0.0000")


def test_read_ledger_is_what_goal_step_takes() -> None:
    hint = typing.get_type_hints(goal_step.Reads)["read_ledger"]
    with allure.step("then Reads takes it as is: tuple[str, ...] -> Mapping[str, LedgerEntry]"):
        assert typing.get_args(hint)[0] == [tuple[str, ...]]
        goal_step.Reads(read_parent=None, read_sub_issues=None, read_ledger=read_ledger, list_comments=None)  # type: ignore[arg-type]
