"""`agents/estimate_budget.py` as a COMPARISON — the old estimator, called in place with `--issue-chars`,
`--price-per-mtok`, `--cache-hit` and `--label`, vs `budget_estimate.py` on every row of "Estimate and tier" and
"What a launcher reserves for a child" (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

Per row the five answers `estimate_usd`, `tier`, `cap_usd`, `escalate`, `requests_per_round` are compared; a
refused label is `error` in all five. `compare/estimate-budget.rulings.tsv` rules every differing line
(`<row>` TAB `spec|old|new` TAB the sentence or row it stands on TAB a pattern over the `-`/`+` line); an
unruled difference and a ruling with no difference both fail.
"""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal

import allure
import pytest
from test_budget_estimate_cases import RESERVE_ROWS, ROWS, TIER_ROWS, inputs

from compare.harness import COMPARE, REPO
from launch.budget_estimate import RESERVE_PRICE, estimate
from test_compare import check_rulings, ledger

OLD = REPO / "agents" / "estimate_budget.py"
RULINGS = COMPARE / "estimate-budget.rulings.tsv"
FIELDS = ("estimate_usd", "tier", "cap_usd", "escalate", "requests_per_round")


def num(x: object) -> str:
    return str(Decimal(str(x)).normalize())


def old_answer(chars: int, price: Decimal, cache: Decimal, label: str | None) -> list[str]:
    argv = [sys.executable, str(OLD), "--issue-chars", str(chars), "--price-per-mtok", str(price), "--cache-hit", str(cache)]
    if label:
        argv += ["--label", label]
    done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)
    if done.returncode != 0:
        return [f"{f}: error" for f in FIELDS]
    got = json.loads(done.stdout)
    return [f"{f}: {num(got[f]) if f in ('estimate_usd', 'cap_usd') else str(got[f]).lower()}" for f in FIELDS]


def new_answer(chars: int, price: Decimal, cache: Decimal, label: str | None) -> list[str]:
    try:
        got = estimate(chars, price, cache, label)
    except ValueError:
        return [f"{f}: error" for f in FIELDS]
    return [f"{f}: {num(getattr(got, f)) if f in ('estimate_usd', 'cap_usd') else str(getattr(got, f)).lower()}" for f in FIELDS]


@pytest.fixture(scope="module")
def comparison() -> dict[str, tuple[list[str], list[str]]]:
    return {r.id: (old_answer(*inputs(r)), new_answer(*inputs(r))) for r in ROWS}


def test_the_comparison_covers_every_row_of_both_tables() -> None:
    assert len(TIER_ROWS) == 8 and len(RESERVE_ROWS) == 5 and len({r.id for r in ROWS}) == 13


def test_the_reserve_rows_run_at_the_launchers_price() -> None:
    assert RESERVE_PRICE == Decimal("0.025")
    assert all("price" not in r.cells for r in RESERVE_ROWS)


def test_every_difference_is_ruled_and_every_ruling_has_a_difference(comparison) -> None:
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name="comparison estimate_budget", attachment_type=allure.attachment_type.TEXT)
    print(report)
    rulings = ledger(RULINGS)
    unruled, stale = check_rulings(comparison, rulings)
    assert not unruled, f"differences with no ruling in {RULINGS.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{RULINGS.name} lines with no difference:\n" + "\n".join(stale)
    assert set(rulings) <= set(comparison), set(rulings) - set(comparison)


def test_control_with_another_price_differs_from_the_old_estimator_on_every_priced_row(comparison) -> None:
    for r in ROWS:
        chars, price, cache, label = inputs(r)
        if label:
            continue
        assert new_answer(chars, price * 2, cache, label) != comparison[r.id][0], r.id
