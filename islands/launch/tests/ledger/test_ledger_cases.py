"""LAUNCH-PREFLIGHT-LEDGER: the 13 rows of "What the ledger answers" — one case per row, over a stand-in server."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import allure
import pytest
from ledger_support import PROXY_VARS, dead_address, pushgateway, sample

from conftest import rule
from launch.ledger_read import LedgerReadError, read_ledger
from page import table_under

PAGE = Path(__file__).resolve().parent.parent.parent / "specs" / "ledger.md"
ROWS = {r.id: r for r in table_under("What the ledger answers", page=PAGE)}
METRIC = {"cost": "agent_run_cost_usd", "tokens": "agent_run_tokens_in", "turns": "agent_run_turns"}
LINE = re.compile(r"^(\S+) (\S+) (\S+) r(\d+) = (\S+)$")


def body_of(lines: str) -> str:
    if lines.startswith("(none)"):
        return ""
    out = []
    for part in lines.split("; "):
        m = LINE.match(part.split(", status")[0])
        assert m, part
        metric, repo, issue, rnd, value = m.groups()
        out.append(sample(METRIC.get(metric, metric), repo, issue, rnd, value))
    return "\n".join(out) + "\n"


def entries_of(cell: str) -> dict[str, tuple[Decimal, bool]] | None:
    if cell == "the read fails":
        return None
    if cell == "none":
        return {}
    out = {}
    for part in cell.split("; "):
        m = re.match(r"^(\S+) \$(\S+)( \(subscription\))?$", part)
        assert m, part
        out[f"teststuffstash/{m.group(1)}"] = (Decimal(m.group(2)), bool(m.group(3)))
    return out


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-LEDGER"), id=i) for i in ROWS])
def test_ledger(case_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    for v in PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    asked = tuple(f"teststuffstash/{k.strip()}" for k in row["asked"].split(","))
    want = entries_of(row["entries?"])
    lines = row["lines"]
    status = int(m.group(1)) if (m := re.search(r"status (\d+)", lines)) else 200

    def run(address: str):
        monkeypatch.setenv("AGENT_PUSHGATEWAY_URL", address)
        try:
            return read_ledger(asked)
        except LedgerReadError as e:
            return e

    with allure.step(f"given the answer {lines}"):
        if lines == "nothing listens at the address":
            got, requests = run(dead_address()), []
        else:
            with pushgateway(status, body_of(lines)) as (address, requests):
                with allure.step(f"when the ledger is read for {row['asked']}"):
                    got = run(address)
    if want is None:
        with allure.step("then the read fails"):
            assert isinstance(got, LedgerReadError)
        return
    with allure.step(f"then the entries are {row['entries?']}"):
        assert not isinstance(got, Exception), got
        assert {k: (e.spend, e.subscription) for k, e in got.items()} == want
        assert requests == ["/metrics"]
