"""The `fu042-guard-a` and `fu042-wip-cap` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:fu042-guard-a` and `REPLAY:fu042-wip-cap` clauses vs `duplicate.py` and `wip_cap.py`
(rule 4 of `islands/README.md`). No case here carries a `rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/dup-adapter.sh`) at that
path; `agents/kube.sh` is copied, unedited, into both (the wip-cap bridge sources it). One ledger per fixture,
`compare/<fixture>.rulings.tsv`; an unruled difference and a ruling with no difference both fail.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
KUBE = {"agents/kube.sh": REPO / "agents" / "kube.sh"}
FIXTURES = {"fu042-guard-a/fu042-guard-a": "fu042-guard-a", "fu042-wip-cap": "fu042-wip-cap"}  # path → ledger name
CONTROL = ("# >>>REPLAY:fu042-guard-a>>>\nfu042_guard_a() { :; }\n# <<<REPLAY:fu042-guard-a<<<\n"
           "# >>>REPLAY:fu042-wip-cap>>>\n:\n# <<<REPLAY:fu042-wip-cap<<<\n")


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, list(FIXTURES), extra_files=KUBE)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(COMPARE / "dup-adapter.sh", list(FIXTURES), extra_files=KUBE)


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, list(FIXTURES), extra_files=KUBE)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old_streams) -> None:
    guard, cap = old_streams["fu042-guard-a/fu042-guard-a"][1], old_streams["fu042-wip-cap"][1]
    assert len([ln for ln in guard if ln.startswith("CALL gh pr list --repo teststuffstash/homelab --state open")]) == 6
    assert any("multiple open PRs" in ln for ln in guard)
    assert cap[0] == "CALL kubectl -n agent-runs get pods -l app=agent-session,project=test-project -o json"
    assert cap[-1] == "RC 3"


@pytest.mark.parametrize("fixture", list(FIXTURES))
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture, old_streams, new_streams) -> None:
    old, new = old_streams[fixture][1], new_streams[fixture][1]
    assert new, f"{fixture}: no action stream"
    name = FIXTURES[fixture]
    report = f"{fixture}: {'same' if old == new else 'DIFFERENT'}\n  old {old}\n  new {new}"
    allure.attach(report, name=f"comparison {name}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{name}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings({name: (old, new)}, rulings)
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert (old != new) == (name in rulings), name


def test_control_target_differs_from_the_old_launcher_on_both(tmp_path: Path, old_streams) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = action_streams(control, list(FIXTURES), extra_files=KUBE)
    same = [fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1]]
    assert same == [], same


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("dup-adapter.sh", "dup-adapter.py") for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True)
                   if not ln.lstrip().startswith("#"))
    for word in ("PREFLIGHT", "multiple open", "already has", "does not match", "resuming", "WIP limit", "unreadable"):
        assert word not in text, word
