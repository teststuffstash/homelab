"""The island's gate is selected when what a comparison reads outside the island changes.

A comparison's old side lives under `agents/`: the replay family (`agents/replay/fixtures/<family>/`) and the old member
each of its fixtures names as `source:`. The path map `scripts/diff-ci.sh` selects the island's gate by one row; a
family or an old member the row does not match can change on master without this suite running, and the comparison goes
red there. The families are read from this directory's own sources (every `FIXTURES / "<family>"`), never listed here.
"""

import re
from pathlib import Path

import pytest

from . import compare_closeout
from .replay import FIXTURES, ROOT

TESTS = Path(__file__).resolve().parent
ROW = '"-- bash islands/scan/scripts/ci.sh:'
FAMILIES = sorted(
    {m for f in TESTS.glob("*.py") for m in re.findall(r'FIXTURES / "([a-z0-9-]+)"', f.read_text("utf-8"))}
    | {i.split("/")[0] for i in compare_closeout.IDS}  # the closeout comparison names its families through constants, not literals
)


def trigger() -> re.Pattern[str]:
    [line] = [s.strip() for s in (ROOT / "scripts" / "diff-ci.sh").read_text("utf-8").splitlines() if s.strip().startswith(ROW)]
    assert line.endswith('"'), line
    return re.compile(line[len(ROW) : -1])


def sources(family: str) -> set[str]:
    found = set()
    for fixture in (FIXTURES / family).rglob("fixture.yaml"):
        found |= set(re.findall(r"^source: (\S+)$", fixture.read_text("utf-8"), re.MULTILINE))
    return found


def test_the_suite_reads_replay_families():
    assert {"updater", "major-handoff", "review-pick"} <= set(FAMILIES)
    assert {"fu143-goal-child-closeout", "merged-closeout-label-free", "merged-closeout-default-branch"} <= set(FAMILIES)


@pytest.mark.parametrize("family", FAMILIES)
def test_the_gate_is_selected_by_a_family_this_suite_reads(family):
    path = f"agents/replay/fixtures/{family}/a-case/fixture.yaml"
    assert trigger().search(path), f"scripts/diff-ci.sh: the scan island's row does not select {path}"


@pytest.mark.parametrize("family", FAMILIES)
def test_the_gate_is_selected_by_the_old_member_of_a_family(family):
    for source in sorted(sources(family)):
        assert trigger().search(source), f"scripts/diff-ci.sh: the scan island's row does not select {source} (source of {family})"


def test_the_gate_is_selected_by_the_manifest_whose_filter_this_suite_runs():
    assert trigger().search("agents/coordinator/coordinate-argo.yaml")  # test_scan_wake_doorbell.py lifts its script


def test_control_the_row_does_not_select_an_unrelated_path():
    assert not trigger().search("agents/replay/fixtures/no-such-family/x/fixture.yaml")
    assert not trigger().search("docs/runbook.md")
