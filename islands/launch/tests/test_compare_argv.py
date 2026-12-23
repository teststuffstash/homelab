"""The `argv-max-turns` replay family as a COMPARISON — the old launcher's `REPLAY:argv-parse` clause vs
`argv.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

Every row runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/argv-adapter.sh`) at that
path. `compare/argv-max-turns.rulings.tsv` rules every differing line; an unruled difference and a ruling
with no difference both fail. A row whose two streams are equal has no ledger line.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, row_ids, streams
from test_compare import check_rulings, ledger

FAMILY = "argv-max-turns"
MEMBER = "agents/agent-session.sh"
LEDGER = COMPARE / "argv-max-turns.rulings.tsv"
CONTROL = ":\n"  # the control's whole clause: it decides nothing (an empty clause is refused by run.sh)
FLAG_ROWS = ["documented-goose", "documented-claude", "unknown-flag"]


def _run(target: Path) -> dict[str, list[str]]:
    return streams(target, family=FAMILY, member=MEMBER)


@pytest.fixture(scope="module")
def comparison() -> dict[str, tuple[list[str], list[str]]]:
    old = _run(REPO / MEMBER)
    new = _run(COMPARE / "argv-adapter.sh")
    ids = row_ids(FAMILY)
    assert len(ids) == 4, ids
    missing = [r for r in ids if r not in old or r not in new]
    assert not missing, f"rows with no action stream: {missing}"
    return {r: (old[r], new[r]) for r in ids}


def test_every_difference_is_ruled_and_every_ruling_has_a_difference(comparison) -> None:
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name="comparison", attachment_type=allure.attachment_type.TEXT)
    print(report)
    unruled, stale = check_rulings(comparison, ledger(LEDGER))
    assert not unruled, f"differences with no ruling in {LEDGER.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{LEDGER.name} lines with no difference:\n" + "\n".join(stale)


def test_the_old_launchers_streams_are_the_recorded_ones(comparison) -> None:
    assert comparison["documented-goose"][0] == ["OUT GOOSE_MAX_TURNS=200", "OUT CLAUDE_MAX_TURNS=200", "RC 0"]
    assert comparison["unknown-flag"][0] == ["ERR unknown arg: --bogus-flag", "RC 2"]
    assert comparison["no-flag"][0] == ["OUT GOOSE_MAX_TURNS=<unset>", "OUT CLAUDE_MAX_TURNS=<unset>", "RC 0"]


def test_control_clause_differs_on_the_three_flag_rows_and_equals_on_no_flag(tmp_path: Path, comparison) -> None:
    src = (COMPARE / "argv-adapter.sh").read_text(encoding="utf-8")
    head, rest = src.split(">>>REPLAY:argv-parse>>>\n")
    tail = rest.split("# <<<REPLAY:argv-parse<<<")[1]
    control = tmp_path / "agent-session.sh"
    control.write_text(head + ">>>REPLAY:argv-parse>>>\n" + CONTROL + "# <<<REPLAY:argv-parse<<<" + tail, encoding="utf-8")
    stub = _run(control)
    differs = sorted(r for r in row_ids(FAMILY) if stub.get(r) != comparison[r][0])
    assert differs == sorted(FLAG_ROWS), differs
    assert stub["no-flag"] == comparison["no-flag"][0]


def test_adapter_translates_only() -> None:
    text = (COMPARE / "argv-adapter.sh").read_text(encoding="utf-8") + (COMPARE / "argv-adapter.py").read_text(encoding="utf-8")
    for word in ('"--max-turns"', "unknown arg", "bad value", "missing value"):
        assert word not in text.replace("`", ""), word
