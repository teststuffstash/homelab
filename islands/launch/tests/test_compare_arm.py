"""The eight `base-arm-*` and `major-arm-guard-*` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:base-arm-guard`, `REPLAY:research-arm-guard` and `REPLAY:major-arm-guard` clauses vs `arm.py`
(rule 4 of `islands/README.md`). No case here carries a `rule()` label.

Every fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/arm-adapter.sh`) at that
path. One ledger per fixture, `compare/<fixture>.rulings.tsv`, rules every differing line; an unruled
difference and a ruling with no difference both fail. A fixture whose two streams are equal has no ledger line.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FIXTURES = ["base-arm-master", "base-arm-nonprotected", "base-arm-research-goal", "base-arm-research-master",
            "major-arm-guard-ordinary", "major-arm-guard-armed-major", "major-arm-guard-unarmed-major",
            "major-arm-guard-unreadable"]
CONTROL = "# >>>REPLAY:{c}>>>\n:\n# <<<REPLAY:{c}<<<\n"  # a clause that decides nothing
CLAUSES = ["base-arm-guard", "research-arm-guard", "major-arm-guard"]


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(COMPARE / "arm-adapter.sh", FIXTURES)


def test_there_are_eight_fixtures() -> None:
    assert len(FIXTURES) == 8 and len(set(FIXTURES)) == 8
    for fx in FIXTURES:
        assert (REPO / "agents" / "replay" / "fixtures" / fx / "fixture.yaml").exists(), fx


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    """The old side is checked before it is compared: with the recorded expectations in place each holds."""
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old_streams) -> None:
    assert any(ln.startswith("CALL gh pr list --repo teststuffstash/homelab --head ") for ln in old_streams["major-arm-guard-unarmed-major"][1])
    assert any("UN-ARMED `major` PR #2033" in ln for ln in old_streams["major-arm-guard-unarmed-major"][1])
    assert not any(ln.startswith("CALL") for ln in old_streams["base-arm-master"][1])


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture, old_streams, new_streams) -> None:
    old, new = old_streams[fixture][1], new_streams[fixture][1]
    assert new, f"{fixture}: no action stream"
    report = f"{fixture}: {'same' if old == new else 'DIFFERENT'}\n  old {old}\n  new {new}"
    allure.attach(report, name=f"comparison {fixture}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{fixture}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings({fixture: (old, new)}, rulings)
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert (old != new) == (fixture in rulings), fixture


def test_control_target_differs_from_the_old_launcher_on_all_eight(tmp_path: Path, old_streams) -> None:
    src = (REPO / MEMBER).read_text(encoding="utf-8")
    control = tmp_path / "agent-session.sh"
    control.write_text("".join(CONTROL.format(c=c) for c in CLAUSES), encoding="utf-8")
    assert src.count(">>>REPLAY:") > 3  # the control stands in for a launcher that has the clauses
    stub = action_streams(control, FIXTURES)
    same = [fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1]]
    assert same == [], same


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("arm-adapter.sh", "arm-adapter.py") for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True)
                   if not ln.lstrip().startswith("#"))
    for word in ("→", "ARMED", "NOT armed", "goal/", "UN-ARMED", "rule #6", "weave"):
        assert word not in text, word
