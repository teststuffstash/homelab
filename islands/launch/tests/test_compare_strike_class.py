"""The `strike-quota-classifier` replay family as a COMPARISON — the old launcher's classifier blocks of
`agents/agent-session.sh` vs `outcome_class.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

The family runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with the old launcher
unmodified and once with the test-side adapter (`compare/strike-class-adapter.sh`) at that path. What is compared
per row is the kind and the class: the old stream's `AGENT_STRIKE:` line is a strike with its `error_class`, a
`KEY-RETRY:` line a key retry with its own, `no strike emitted` is `neither` with the class in its brackets
(no class where they are empty: `none|none`). The comment's text is not compared. The old side is checked before
it is compared; `compare/strike-quota-classifier.rulings.tsv` rules every difference.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, _run, judged, parse, row_ids
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FAMILY = "strike-quota-classifier"
FIXTURE = f"{FAMILY}/{FAMILY}"  # the family's one table fixture, a leg under fixtures/<family>/
ROWS = row_ids(FIXTURE)
CONTROL = ("# >>>REPLAY:strike-classifier>>>\necho 'strike|unknown'\nexit 0\n# <<<REPLAY:strike-classifier<<<\n"
           "# >>>REPLAY:strike-line-format>>>\n:\n# <<<REPLAY:strike-line-format<<<\n"
           "# >>>REPLAY:strike-provider-append>>>\n:\n# <<<REPLAY:strike-provider-append<<<\n")


def reduce_old(stream: list[str]) -> list[str]:
    """The old stream's OUT line as `<kind>|<class>`."""
    out: list[str] = []
    for ln in stream:
        if not ln.startswith("OUT "):
            continue
        if m := re.search(r"\bAGENT_STRIKE: .*?error_class=(\S+)", ln):
            out.append(f"strike|{m[1]}")
        elif m := re.search(r"\bKEY-RETRY: .*?error_class=(\S+)", ln):
            out.append(f"key retry|{m[1]}")
        elif m := re.search(r"no strike emitted — error_class=\[(.*)\]", ln):
            out.append(f"neither|{m[1]}" if m[1] else "none|none")
        else:
            out.append(ln)
    return out


def island_side(stream: list[str]) -> list[str]:
    return [ln[4:] for ln in stream if ln.startswith("OUT ")]


def streams(target: Path) -> dict[str, list[str]]:
    """Row id → action stream, the recorded expectations emptied so run.sh prints what the target DID."""
    return parse(_run(target, None, FIXTURE, MEMBER, None, empty_expected=True), FAMILY)


def old_side_problems(out: str) -> list[str]:
    want = [rf"{FAMILY}/{r} \(actions\) — \d+ actions match" for r in ROWS]
    want += [rf"{len(ROWS)} passed, 0 failed", r"Every clause fixture holds\."]
    return [w for w in want if not re.search(w, out)]


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return {r: reduce_old(s) for r, s in streams(REPO / MEMBER).items()}


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return {r: island_side(s) for r, s in streams(COMPARE / "strike-class-adapter.sh").items()}


def test_the_family_has_its_34_rows() -> None:
    assert len(ROWS) == 34


def test_the_old_launcher_side_holds_before_it_is_compared() -> None:
    out = judged(REPO / MEMBER, FIXTURE, MEMBER)
    assert old_side_problems(out) == [], out


def test_an_old_side_that_degrades_fails_the_suite() -> None:
    assert old_side_problems("34 passed, 1 failed") != []


@pytest.mark.parametrize("row", ROWS)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(row, old, new) -> None:
    assert len(old.get(row, [])) == 1 and len(new.get(row, [])) == 1, (row, old.get(row), new.get(row))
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


def test_control_that_answers_unknown_for_every_row_differs_from_the_old_launcher(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = {r: island_side(s) for r, s in streams(control).items()}
    assert set(stub) == set(ROWS) and all(v == ["strike|unknown"] for v in stub.values())
    same = {r for r in ROWS if stub[r] == old[r]}
    assert same == {r for r in ROWS if old[r] == ["strike|unknown"]}
    assert len(same) < len(ROWS) // 2, same
    unruled, _ = check_rulings({r: (old[r], stub[r]) for r in ROWS}, {})
    assert unruled


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("strike-class-adapter.sh", "strike-class-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("Configuration is invalid", "OOMKilled", "DeadlineExceeded", "UnknownError", "auto-rejecting", "harness-death"):
        assert word not in text, word
