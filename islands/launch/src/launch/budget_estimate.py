"""What a launcher reserves for a child of a funded Goal — LAUNCH-BUDGET-ESTIMATE (specs/budget.md).

`estimate(issue_chars, price, cache_hit, label)` sizes the ride in dollars and picks its tier and cap. It
computes in `Decimal`, reads nothing, prints nothing and ends no process. A label that names no tier raises
`ValueError` and no estimate is given.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

RESERVE_PRICE = Decimal("0.025")  # dollars per million input tokens: the launcher names no model
ROUNDS = 3
CONTEXT_TOKENS = 50_000
BUFFER = Decimal("2.0")
# (tier, selection ceiling, cap — what is reserved)
TIERS = (
    ("xs", Decimal("0.25"), Decimal("0.50")),
    ("sm", Decimal("0.50"), Decimal("1.00")),
    ("md", Decimal("1.00"), Decimal("2.00")),
    ("lg", Decimal("2.00"), Decimal("4.00")),
)


@dataclass(frozen=True)
class Estimate:
    estimate_usd: Decimal
    tier: str
    cap_usd: Decimal
    escalate: bool
    issue_tokens: int
    requests_per_round: int


def requests_per_round(issue_tokens: int) -> int:
    if issue_tokens < 500:
        return 50
    if issue_tokens < 2000:
        return 90
    return 160


def estimate(
    issue_chars: int,
    price: Decimal = RESERVE_PRICE,
    cache_hit: Decimal = Decimal(0),
    label: str | None = None,
    rounds: int = ROUNDS,
    context_tokens: int = CONTEXT_TOKENS,
) -> Estimate:
    forced = None
    if label:
        forced = label.rsplit("/", 1)[-1]
        if forced not in {name for name, _, _ in TIERS}:
            raise ValueError(f"a label that names no tier: {label!r}")
    tokens = max(0, issue_chars) // 4
    rpr = requests_per_round(tokens)
    cost = Decimal(rpr * rounds) * context_tokens * price * (1 - cache_hit) / 1_000_000
    if forced:
        name, _, cap = next(t for t in TIERS if t[0] == forced)
        return Estimate(cost, name, cap, False, tokens, rpr)
    for name, ceiling, cap in TIERS:
        if ceiling >= cost * BUFFER:
            return Estimate(cost, name, cap, False, tokens, rpr)
    _, _, top_cap = TIERS[-1]
    return Estimate(cost, TIERS[-1][0], top_cap, True, tokens, rpr)
