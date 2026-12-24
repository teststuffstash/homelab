"""The `gateway-outcome` replay family as a COMPARISON — the old launcher's block of `agents/agent-session.sh` vs
`outcome_report.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

The family runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with the old launcher
unmodified and once with the test-side adapter (`compare/gateway-outcome-adapter.sh`) at that path. What is compared
per row is each `CALL` line of the stream, in order — the outcome request with its body, the session read, the release
(`gw_release`), the re-entry with its arguments and attempt — and the row's exit code. The printed lines are not compared:
the page does not pin their wording. The old side is checked before it is compared. `compare/gateway-outcome.rulings.tsv`
rules every difference (`<row>` or `*` for every row, TAB `spec|old|new`, TAB the sentence or row it stands on, TAB a
pattern over the `-`/`+` line); an unruled difference and a ruling with no difference both fail. A ruling of
`adhoc-succeeded` applies only while the family has no row `canary-failed` (PR #5107 adds it): without the row the old
launcher reports `clean` from the pod's phase, with it the old launcher agrees with the page.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, _run, judged, parse, row_ids
from test_compare import check_rulings, diff_lines, ledger

MEMBER = "agents/agent-session.sh"
FAMILY = "gateway-outcome"
ROWS = row_ids(FAMILY)
RULINGS = COMPARE / f"{FAMILY}.rulings.tsv"
# a row's rulings that stand only while the fixture lacks a row: row → the row whose presence retires them
WHILE_LACKING = {"adhoc-succeeded": "canary-failed"}
CONTROL = "# >>>REPLAY:gateway-outcome>>>\nGW_OUTCOME=''; GW_STRUCK=''\n# <<<REPLAY:gateway-outcome<<<\n"


def calls(stream: list[str]) -> list[str]:
    return [ln for ln in stream if ln.startswith(("CALL ", "RC "))]


def streams(target: Path) -> dict[str, list[str]]:
    """Row id → its `CALL` and `RC` lines, the recorded expectations emptied so run.sh prints what the target DID."""
    return {r: calls(s) for r, s in parse(_run(target, None, FAMILY, MEMBER, None, empty_expected=True), FAMILY).items()}


def old_side_problems(out: str, rows: list[str]) -> list[str]:
    want = [rf"{FAMILY}/{r} \(actions\) — \d+ actions match" for r in rows]
    want += [rf"{len(rows)} passed, 0 failed", r"Every clause fixture holds\."]
    return [w for w in want if not re.search(w, out)]


def judge(old: dict[str, list[str]], new: dict[str, list[str]], rulings, rows: list[str] = ROWS) -> tuple[list[str], list[str]]:
    """(unruled, stale) over every row; a `*` ruling is every row's, stale only when it matches no row's difference."""
    wild = rulings.get("*", [])
    unruled: list[str] = []
    stale: list[str] = []
    used: set[int] = set()
    for row in rows:
        own = [] if WHILE_LACKING.get(row) in rows else rulings.get(row, [])
        u, s = check_rulings({row: (old[row], new[row])}, {row: own + wild})
        unruled += u
        wild_text = {f"{row}: {r} /{p.pattern}/" for r, _, p in wild}
        stale += [x for x in s if x not in wild_text]
        used |= {i for i, (_, _, p) in enumerate(wild) if any(p.search(d) for d in diff_lines(old[row], new[row]))}
    stale += [f"*: {wild[i][0]} /{wild[i][2].pattern}/" for i in range(len(wild)) if i not in used]
    stale += [f"{row}: ruling of a row the family lacks" for row in rulings if row != "*" and row not in rows]
    return unruled, stale


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return streams(REPO / MEMBER)


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return streams(COMPARE / "gateway-outcome-adapter.sh")


def test_the_old_launcher_side_holds_before_it_is_compared() -> None:
    out = judged(REPO / MEMBER, FAMILY, MEMBER)
    assert old_side_problems(out, ROWS) == [], out


def test_an_old_side_that_degrades_fails_the_suite() -> None:
    assert old_side_problems(f"{len(ROWS)} passed, 1 failed", ROWS) != []


def test_every_row_ran_on_both_sides(old, new) -> None:
    assert ROWS and set(old) == set(new) == set(ROWS), (sorted(old), sorted(new))
    assert all(old[r] and new[r] for r in ROWS)


def test_every_difference_is_ruled_and_every_ruling_has_a_difference(old, new) -> None:
    report = "\n\n".join(
        f"{r}: {'same' if old[r] == new[r] else 'DIFFERENT'}\n  old {old[r]}\n  new {new[r]}" for r in ROWS)
    allure.attach(report, name=f"comparison {FAMILY}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    unruled, stale = judge(old, new, ledger(RULINGS))
    assert not unruled, f"differences with no ruling in {RULINGS.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{RULINGS.name} lines with no difference:\n" + "\n".join(stale)


def test_control_that_sends_nothing_differs_from_the_old_launcher(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = streams(control)
    assert set(stub) == set(ROWS)
    assert any(stub[r] != old[r] for r in ROWS)
    unruled, _ = judge(old, stub, ledger(RULINGS))
    assert unruled


def test_a_ruling_of_adhoc_succeeded_is_retired_by_the_row_canary_failed() -> None:
    old = {"adhoc-succeeded": ["CALL curl POST u {}"], "canary-failed": ["x"]}
    new = {"adhoc-succeeded": [], "canary-failed": ["x"]}
    rulings = {"adhoc-succeeded": [("old", "l", re.compile(r"^-CALL curl POST"))]}
    assert judge(old, new, rulings, ["adhoc-succeeded"]) == ([], [])
    unruled, stale = judge(old, new, rulings, ["adhoc-succeeded", "canary-failed"])
    assert unruled == ["adhoc-succeeded: -CALL curl POST u {}"] and stale == []
    old["adhoc-succeeded"] = new["adhoc-succeeded"] = ["x"]
    assert judge(old, new, rulings, ["adhoc-succeeded", "canary-failed"]) == ([], [])


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("gateway-outcome-adapter.sh", "gateway-outcome-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("worker-stop-report", "harness-gave-up", "salvage", "subclass", "DELETE /sessions"):
        assert word not in text, word
