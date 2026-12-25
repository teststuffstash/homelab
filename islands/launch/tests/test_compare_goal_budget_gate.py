"""The `goal-budget-gate` replay family as a COMPARISON — the old launcher's `REPLAY:goal-budget-gate`
clause vs `goal_step.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

The family runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/goal-budget-gate-adapter.sh`)
at that path. The copy holds the checkout's `agents/goal-budget.sh`, `agents/machine-comment.sh` and
`agents/issue_body.py`, unedited, which the bridge sources and the adapter's parser calls.
The old side is checked before it is compared. `compare/goal-budget-gate.rulings.tsv` rules every differing line.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, judged, row_ids, streams
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FAMILY = "goal-budget-gate"
HELPERS = {f"agents/{f}": REPO / "agents" / f for f in ("goal-budget.sh", "machine-comment.sh", "issue_body.py")}
ROWS = ["terminal-validated", "terminal-reverted", "terminal-abandoned", "post-launch-open", "open-over-budget",
        "open-over-budget-degraded", "open-within", "cross-repo-within", "long-ledger-within", "colliding-number-exhausted",
        "degraded-walk-midtree-fail", "subscription-ride-within", "subscription-ride-rows"]
HOLDS = [rf"{FAMILY}/{r} \(actions\) — \d+ actions match" for r in ROWS] + [rf"{len(ROWS)} passed, 0 failed", r"Every clause fixture holds\."]
CONTROL = f"# >>>REPLAY:{FAMILY}>>>\n:\n# <<<REPLAY:{FAMILY}<<<\n"


def old_side_problems(out: str) -> list[str]:
    return [w for w in HOLDS if not re.search(w, out)]


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return streams(REPO / MEMBER, family=FAMILY, member=MEMBER, extra_files=HELPERS)


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return streams(COMPARE / "goal-budget-gate-adapter.sh", family=FAMILY, member=MEMBER, extra_files=HELPERS)


def test_the_family_has_the_rows() -> None:
    assert row_ids(FAMILY) == ROWS


def test_the_old_launcher_side_holds_before_it_is_compared() -> None:
    out = judged(REPO / MEMBER, FAMILY, MEMBER, HELPERS)
    assert old_side_problems(out) == [], out


def test_an_old_side_that_degrades_fails_the_suite() -> None:
    """The copy without the helpers: the old clause cannot run, and the check says so."""
    out = judged(REPO / MEMBER, FAMILY, MEMBER, None)
    assert old_side_problems(out) != []


@pytest.mark.parametrize("row", ROWS)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(row, old, new) -> None:
    assert new.get(row), f"{row}: no action stream"
    o, n = old[row], new[row]
    report = f"{row}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}"
    allure.attach(report, name=f"comparison {FAMILY}/{row}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{FAMILY}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings({row: (o, n)}, {k: v for k, v in rulings.items() if k == row})
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert set(rulings) <= set(ROWS), set(rulings) - set(ROWS)
    assert (o != n) == (row in rulings), row


def test_the_streams_agree_where_the_page_has_no_difference(old, new) -> None:
    for row in ROWS:
        for prefix in ("CALL gh issue view", "CALL gh api repos/", "ERR PREFLIGHT REFUSED", "ERR LEGACY-GRAMMAR", "RC "):
            assert [x for x in old[row] if x.startswith(prefix)] == [x for x in new[row] if x.startswith(prefix)], (row, prefix)


def test_every_ruling_is_old_and_names_the_page() -> None:
    for row, entries in ledger(COMPARE / f"{FAMILY}.rulings.tsv").items():
        for ruling, line, _ in entries:
            assert ruling == "old" and line.startswith("LAUNCH-PREFLIGHT-GOAL-BUDGET ⚖ "), (row, ruling, line)


def test_control_target_differs_from_the_old_launcher_on_each_row(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = streams(control, family=FAMILY, member=MEMBER, extra_files=HELPERS)
    assert [r for r in ROWS if stub.get(r) == old[r]] == []
    assert all(stub[r] == ["OUT REACHED: the dispatch continued past the pre-flight", "RC 0"] for r in ROWS), stub


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("goal-budget-gate-adapter.sh", "goal-budget-gate-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("AGENT_BUDGET_REFUSED", "agent-budget-refusal", "re-scope", "Goal budget", "Σ", "PREFLIGHT REFUSED", "overruns"):
        assert word not in text, word
