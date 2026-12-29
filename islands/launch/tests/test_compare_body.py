"""The `preflight-malformed-block` and `base-arm-authoring` replay families as a COMPARISON — the old
launcher's `REPLAY:preflight-body-parser` and `REPLAY:base-declared-read` clauses vs `base_read.py` (rule 4
of `islands/README.md`). No case here carries a `rule()` label.

Each family runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/body-adapter.sh`) at
that path. The copy holds the checkout's `agents/issue_body.py`, unedited, where both fixtures' `HERE`
looks for it. The old side is checked before it is compared: it must hold against the recorded
expectations. `compare/<family>.rulings.tsv` rules every differing line; an unruled difference and a ruling
with no difference both fail. A stream that is equal has no ledger line.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, judged, row_ids, streams
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
PARSER_COPY = {"agents/issue_body.py": REPO / "agents" / "issue_body.py"}
FAMILIES = {"preflight-malformed-block": 1, "base-arm-authoring": 3}
HOLDS = {
    "preflight-malformed-block": [r"preflight-malformed-block \(actions\) — 7 actions match"],
    "base-arm-authoring": [
        r"base-arm-authoring/block-authored \(actions\) — 5 actions match",
        r"base-arm-authoring/legacy-line \(actions\) — 6 actions match",
        r"base-arm-authoring/block-malformed \(actions\) — 4 actions match",
    ],
}


def old_side_problems(family: str, out: str) -> list[str]:
    """What is wrong with the old launcher's side: it must hold against the recorded expectations."""
    want = [*HOLDS[family], r"Every clause fixture holds\."]
    return [w for w in want if not re.search(w, out)]


def _control(tmp: Path) -> Path:
    """The control target: the old member's two clauses reduced to ones that decide nothing."""
    f = tmp / "agent-session.sh"
    f.write_text(
        "# >>>REPLAY:preflight-body-parser>>>\nib_get() { cat >/dev/null; }\nib_refuse_malformed() { :; }\n"
        "# <<<REPLAY:preflight-body-parser<<<\n"
        "# >>>REPLAY:base-declared-read>>>\n:\n# <<<REPLAY:base-declared-read<<<\n",
        encoding="utf-8",
    )
    return f


def _run(family: str, target: Path) -> dict[str, list[str]]:
    return streams(target, family=family, member=MEMBER, extra_files=PARSER_COPY)


@pytest.fixture(scope="module")
def comparisons() -> dict[str, dict[str, tuple[list[str], list[str]]]]:
    out = {}
    for family, n in FAMILIES.items():
        old = _run(family, REPO / MEMBER)
        new = _run(family, COMPARE / "body-adapter.sh")
        ids = row_ids(family)
        assert len(ids) == n, ids
        missing = [r for r in ids if r not in old or r not in new]
        assert not missing, f"{family}: rows with no action stream: {missing}"
        out[family] = {r: (old[r], new[r]) for r in ids}
    return out


@pytest.mark.parametrize("family", list(FAMILIES))
def test_the_old_launcher_side_holds_before_it_is_compared(family: str) -> None:
    out = judged(REPO / MEMBER, family, MEMBER, PARSER_COPY)
    assert old_side_problems(family, out) == [], out


@pytest.mark.parametrize("family", list(FAMILIES))
def test_an_old_side_that_degrades_fails_the_suite(family: str) -> None:
    """The copy without the parser: the old launcher reads no block at all, and the check says so."""
    out = judged(REPO / MEMBER, family, MEMBER, None)
    assert old_side_problems(family, out) != []


def test_the_old_launchers_streams_are_the_recorded_ones(comparisons) -> None:
    fixture = comparisons["preflight-malformed-block"]["preflight-malformed-block"][0]
    assert any(ln.startswith("ERR issue_body: ") for ln in fixture) and fixture[-1] == "RC 1"
    assert "OUT malformed_rc=2" in fixture
    arm = comparisons["base-arm-authoring"]
    assert any(ln.startswith("ERR issue_body: ") for ln in arm["block-malformed"][0]) and arm["block-malformed"][0][-1] == "RC 1"
    assert "ERR LEGACY-GRAMMAR Base teststuffstash/homelab#1460" in arm["legacy-line"][0]


@pytest.mark.parametrize("family", list(FAMILIES))
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family: str, comparisons) -> None:
    comparison = comparisons[family]
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name=f"comparison {family}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{family}.rulings.tsv"
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_the_equal_streams_have_no_ledger_line(comparisons) -> None:
    for family, comparison in comparisons.items():
        rulings = ledger(COMPARE / f"{family}.rulings.tsv")
        for row, (old, new) in comparison.items():
            assert (old != new) == (row in rulings), (family, row)


def test_control_target_differs_from_the_old_launcher_on_all_four_streams(tmp_path: Path, comparisons) -> None:
    for family, comparison in comparisons.items():
        stub = _run(family, _control(tmp_path))
        for row, (old, _new) in comparison.items():
            assert stub.get(row) not in (None, old), (family, row)
    assert sum(len(c) for c in comparisons.values()) == 4


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("body-adapter.sh", "body-adapter.py") for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True)
                   if not ln.lstrip().startswith("#"))
    for word in ("PREFLIGHT REFUSED", "LEGACY-GRAMMAR", "WARN", "malformed machine block", "goal/"):
        assert word not in text, word
