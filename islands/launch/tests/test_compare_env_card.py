"""The nine `env-card-*` replay fixtures as a COMPARISON — the old launcher's `REPLAY:render_env_card` clause vs
`card.py` over the lines of `card_facts.py` and the block of `ground_rules.py` (rule 4 of `islands/README.md`).
No case here carries a `rule()` label.

Every fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness that holds
`agents/ground-rules.md` (the checkout's file, copied), once with `agents/agent-session.sh` unmodified and once
with the test-side adapter (`compare/card-adapter.sh`) at that path. One ledger per family,
`compare/<family>.rulings.tsv`, rules every differing line; an unruled difference and a ruling with no
difference both fail. A fixture whose two streams are equal has no ledger line.
"""

from __future__ import annotations

import os
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FAMILIES = ["env-card-ground-rules", "env-card-issue-context-gate", "env-card-machine-markers",
            "env-card-docker-buildkit", "env-card-context-repos", "env-card-mcp-present"]
FIXTURES = [fx for fam in FAMILIES for fx in fixture_dirs(fam)]
CONTROL = "render_env_card() { :; }\n"  # the control's whole clause: it prints no card


def _family(fx: str) -> str:
    return fx.split("/")[0]


def _row(fx: str) -> str:
    return fx


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(COMPARE / "card-adapter.sh", FIXTURES)


def test_the_run_is_by_a_user_that_is_not_root() -> None:
    assert os.geteuid() != 0, "env-card-ground-rules/unreadable needs a read that mode 000 refuses"


def test_there_are_nine_fixtures() -> None:
    assert len(FIXTURES) == 9, FIXTURES


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    """The old side is checked before it is compared: the copy holds agents/ground-rules.md, where six look for it."""
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_side_of_a_present_file_carries_that_files_text(old_streams) -> None:
    text = (REPO / "agents" / "ground-rules.md").read_text(encoding="utf-8").splitlines()[0]
    for fx in ("env-card-machine-markers/env-card-machine-markers-capture", "env-card-mcp-present"):
        assert f"OUT {text}" in old_streams[fx][1], fx


@pytest.mark.parametrize("family", FAMILIES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family, old_streams, new_streams) -> None:
    rows = [fx for fx in FIXTURES if _family(fx) == family]
    comparison = {_row(fx): (old_streams[fx][1], new_streams[fx][1]) for fx in rows}
    empty = [fx for fx in rows if not new_streams[fx][1]]
    assert not empty, f"fixtures with no action stream: {empty}"
    path = COMPARE / f"{family}.rulings.tsv"
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name="comparison", attachment_type=allure.attachment_type.TEXT)
    print(report)
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled)
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_control_clause_differs_from_the_old_launcher_on_all_nine(tmp_path: Path, old_streams) -> None:
    src = (COMPARE / "card-adapter.sh").read_text(encoding="utf-8")
    head, rest = src.split(">>>REPLAY:render_env_card>>>\n")
    tail = rest.split("# <<<REPLAY:render_env_card<<<")[1]
    control = tmp_path / "agent-session.sh"
    control.write_text(head + ">>>REPLAY:render_env_card>>>\n" + CONTROL + "# <<<REPLAY:render_env_card<<<" + tail, encoding="utf-8")
    stub = action_streams(control, FIXTURES)
    same = [fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1]]
    assert same == [], same


def test_adapter_translates_only() -> None:
    text = (COMPARE / "card-adapter.sh").read_text(encoding="utf-8") + (COMPARE / "card-adapter.py").read_text(encoding="utf-8")
    for word in ("Platform environment", "Docker: ", "Egress: ", "Round ", "WARN: the platform", "Write scope"):
        assert word not in text, word

