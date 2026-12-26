"""SCAN-CLAUSE-FLEET, a fleet stage whose open list cannot be read (specs/scan-decision.md): `#### What does a fleet stage do when its open list cannot be read?`.

Each stage is called with `<owner/repo>` alone; the row's `fault` read fails through the rig's `gh` (tests/fleet.py, `FLEET_LIST_FAILS`).
"""

from __future__ import annotations

import pytest

from .fleet import FAMILY, NOW, SLUG, Prometheus, run_component
from .page import params, tables
from .replay import FIXTURES
from .rules import SPECS, rule
from .test_scan_fleet_strike import samples_for

PAGE = SPECS / "scan-decision.md"
NAMES, ROWS = params(tables(PAGE), "What does a fleet stage do when its open list cannot be read?")
STAGES = {"strike": "scan_island.scan.fleet.strike", "unlatch": "scan_island.scan.fleet.unlatch"}
FAULTS = {"the open issue list read fails": "issues-open", "the open pull request list read fails": "prs-open"}


@rule("SCAN-CLAUSE-FLEET")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_an_unreadable_list_costs_its_items_never_the_run(world, stage, state, fault, expected_expect):
    env = {"FLEET_LIST_FAILS": FAULTS[fault]}
    prom = Prometheus()
    try:
        if stage == "strike":
            world_dir = FAMILY / "worlds" / world
            prom.samples, _ = samples_for("read, no cooled-cell sample for a struck pair", world_dir)
            out = run_component(world_dir, STAGES[stage], [SLUG, "--now", str(NOW)], env={**env, "PROMETHEUS_URL": prom.url})
        else:
            out = run_component(FIXTURES / world / "world", STAGES[stage], [SLUG], env=env, create=False)
    finally:
        prom.close()
    assert out.rc == 0, out.stderr
    if stage == "strike":
        assert expected_expect.startswith("no label, no marker, no filing; one `⛔` report line; exit 0")
        assert out.writes == [] and len(out.lines) == 1
        assert out.lines[0].startswith("[homelab] ⛔ FLEET READER: the open issue list unreadable")
    else:
        assert expected_expect.startswith("`agent/error` removed from the pull request; one `⏳` report line; exit 0")
        held = [ln for ln in out.lines if "⏳" in ln]
        assert len(held) == 1 and held[0].startswith("[homelab] ⏳ fleet-fault un-latch probe HOLD — the open issue list"), out.lines
        assert [c for c in out.writes if "-X DELETE" in c] == [f"CALL gh api -X DELETE repos/{SLUG}/issues/10/labels/agent%2Ferror"], out.writes


def test_an_unreadable_pull_request_list_holds_an_issue_and_prints_its_one_line():
    """Unverified in the page (no row): the line for the open pull request list; an issue whose release needs it is held."""
    out = run_component(FIXTURES / "fleet-fault-unlatch-issue-cause-closed-green" / "world", STAGES["unlatch"], [SLUG], env={"FLEET_LIST_FAILS": "prs-open"}, create=False)
    assert out.rc == 0 and out.writes == []
    assert len(out.lines) == 1 and out.lines[0].startswith("[homelab] ⏳ fleet-fault un-latch probe HOLD — the open pull request list")
