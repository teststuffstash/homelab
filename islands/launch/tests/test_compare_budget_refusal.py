"""The `goal-budget-refusal` replay family as a COMPARISON — the old launcher's `REPLAY:goal-budget-refusal`
clause vs `budget_refusal.py` given the refusal `goal_step.refusal_body` states (rule 4 of `islands/README.md`).
No case here carries a `rule()` label.

The family runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/budget-refusal-adapter.sh`)
at that path. The copy holds the checkout's `agents/machine-comment.sh`, unedited, which the bridge sources.
The old side is checked before it is compared. `compare/goal-budget-refusal.rulings.tsv` rules every differing line.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, judged, row_ids, streams
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FAMILY = "goal-budget-refusal"
HELPER = {"agents/machine-comment.sh": REPO / "agents" / "machine-comment.sh"}
ROWS = ["first-touch", "interleaved", "legacy", "unchanged", "unreadable"]
HOLDS = [rf"{FAMILY}/{r} \(actions\) — \d+ actions match" for r in ROWS] + [r"5 passed, 0 failed", r"Every clause fixture holds\."]
CONTROL = f"# >>>REPLAY:{FAMILY}>>>\n:\n# <<<REPLAY:{FAMILY}<<<\n"


def old_side_problems(out: str) -> list[str]:
    return [w for w in HOLDS if not re.search(w, out)]


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return streams(REPO / MEMBER, family=FAMILY, member=MEMBER, extra_files=HELPER)


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return streams(COMPARE / "budget-refusal-adapter.sh", family=FAMILY, member=MEMBER, extra_files=HELPER)


def test_the_family_has_the_five_rows() -> None:
    assert row_ids(FAMILY) == ROWS


def test_the_old_launcher_side_holds_before_it_is_compared() -> None:
    out = judged(REPO / MEMBER, FAMILY, MEMBER, HELPER)
    assert old_side_problems(out) == [], out


def test_an_old_side_that_degrades_fails_the_suite() -> None:
    """The copy without the helper: the old clause cannot run, and the check says so."""
    out = judged(REPO / MEMBER, FAMILY, MEMBER, None)
    assert old_side_problems(out) != []


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert set(old) == set(ROWS)
    for row in ROWS:
        assert old[row][0] == "CALL gh api repos/teststuffstash/circles/issues/29/comments --paginate", row
        assert old[row][-1] == "RC 1", row
    assert any(ln.startswith("CALL gh api --method POST ") for ln in old["first-touch"])
    assert any(ln.startswith("CALL gh api --method PATCH repos/teststuffstash/circles/issues/comments/5231000042") for ln in old["legacy"])
    assert not any("--method" in ln for ln in old["unchanged"] + old["unreadable"])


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


def test_the_island_writes_the_page_s_third_line_on_every_write(new) -> None:
    for row in ("first-touch", "interleaved", "legacy", "unchanged"):
        writes = [ln for ln in new[row] if "--method" in ln]
        assert len(writes) == 1, (row, writes)
        assert "$0.75 settled + $1 live caps + $0 this dispatch = $1.75" in writes[0].split("\\n")[2] or \
            "$0.75 settled + $1 live caps + $0 this dispatch = $1.75" in writes[0], writes[0]
    assert not [ln for ln in new["unreadable"] if "--method" in ln]


def test_control_target_differs_from_the_old_launcher_on_each_row(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = streams(control, family=FAMILY, member=MEMBER, extra_files=HELPER)
    assert [r for r in ROWS if stub.get(r) == old[r]] == []
    assert all(stub[r] == ["OUT REACHED: the dispatch continued past the pre-flight", "RC 0"] for r in ROWS), stub


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("budget-refusal-adapter.sh", "budget-refusal-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("AGENT_BUDGET_REFUSED", "agent-budget-refusal", "re-scope", "Goal budget", "Σ"):
        assert word not in text, word
