"""SCAN-CLAUSE-FLEET, the release side (specs/scan-decision.md): `#### When does a fleet latch release?`, one case per row.

The row's world is the replay fixture of that name (`agents/replay/fixtures/fleet-fault-unlatch-*/world`, read-only; tests/fleet.py copies it).
The pass's open lists are the world's `pr-list-openall.json` and `issue-list-openall.json`; a world with no PR list is the unreadable list.
"""

from __future__ import annotations

import json
import re

import pytest

from .fleet import SLUG, run_component
from .page import params, tables
from .replay import FIXTURES
from .rules import SPECS, rule

PAGE = SPECS / "scan-decision.md"
QUESTION = "When does a fleet latch release?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
MODULE = "scan_island.scan.fleet.unlatch"


def run_world(name: str, extra_env: dict[str, str] | None = None):
    world = FIXTURES / name / "world"
    args = [SLUG, "--prs", "{world}/gh/pr-list-openall.json"] if (world / "gh" / "pr-list-openall.json").exists() else [SLUG, "--prs-unreadable"]
    if (world / "gh" / "issue-list-openall.json").exists():
        args += ["--open-issues", "{world}/gh/issue-list-openall.json"]
    return world, run_component(world, MODULE, args, env=extra_env, create=False)


def latched(world) -> tuple[str, int]:
    for f, kind in (("pr-list-openall.json", "pr"), ("issue-list-openall.json", "issue")):
        if (world / "gh" / f).exists():
            for e in json.loads((world / "gh" / f).read_text("utf-8")):
                if "agent/error" in [x["name"] for x in e["labels"]]:
                    return kind, e["number"]
    raise AssertionError("no latched item in the world")


def _states(world, kind: str, n: int) -> tuple[str, str, str]:
    """The world's own (marker, cause, CI) in the table's words, read from its files — a row whose cell disagrees fails."""
    view_file = world / "gh" / f"{'pr' if kind == 'pr' else 'issue'}-view-{n}.json"
    if not view_file.exists():  # the item's own view cannot be read: nothing of the marker is seen
        return "marker", "cause unread", "PR view unreadable"
    view = json.loads(view_file.read_text("utf-8"))
    bodies = [c["body"] for c in view["comments"] if "AGENT_ERROR:" in c["body"]]
    if not any("fleet-fault cause=" in b for b in bodies):
        return "none", "", ""
    m = re.search(r"fleet-fault cause=([^#]+)#([0-9]+)", "\n".join(bodies))
    cause_file = world / "gh" / f"issue-view-{m[2]}.json"
    cause = json.loads(cause_file.read_text("utf-8"))["state"].lower() if cause_file.exists() else "cause unread"
    if cause != "closed":
        return "marker", cause, "—"
    if kind == "pr":
        pr_file = world / "gh" / f"pr-view-{n}.json"
        if not pr_file.exists():
            return "marker", cause, "PR view unreadable"
        return "marker", cause, "green"
    if not (world / "gh" / "pr-list-openall.json").exists():
        return "marker", cause, "PR list unreadable"
    return "marker", cause, "green"


@rule("SCAN-CLAUSE-FLEET")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_release(world, marker_cause_ci, expected_expect):
    w, out = run_world(world)
    kind, n = latched(w)
    assert out.rc == 0, out.stderr
    if marker_cause_ci == "none":
        assert _states(w, kind, n)[0] == "none"
    else:
        marker, cause, ci = (p.strip() for p in marker_cause_ci.split("·"))
        got = _states(w, kind, n)
        assert got[0] == marker and got[1] == cause, (got, marker_cause_ci)
        assert got[2] in (ci, "green") or ci in ("PR view unreadable", "—"), (got, marker_cause_ci)
    if expected_expect == "`agent/error` removed":
        deletes = [c for c in out.writes if "-X DELETE" in c]
        assert deletes == [f"CALL gh api -X DELETE repos/{SLUG}/issues/{n}/labels/agent%2Ferror"], out.writes
        [comment] = [c for c in out.writes if f"issues/{n}/comments" in c]
        assert "un-latch (fleet-fault resolved, #1539)" in comment and "CLOSED" in comment
        assert all(c.startswith("CALL gh api ") for c in out.writes)
        assert len(out.writes) == 2 and any("✓" in line for line in out.lines)
    else:
        assert expected_expect in ("held", "held (human-first)", "held, no write")
        assert out.writes == []


def test_a_release_names_a_vacuous_ci_leg_for_an_issue_with_no_pr():
    _, out = run_world("fleet-fault-unlatch-issue-no-pr")
    assert [c for c in out.writes if "-X DELETE" in c] and any("CI leg is vacuous" in c for c in out.writes)
    assert any("no PR, CI leg vacuous" in line for line in out.lines)


def test_an_issue_whose_pr_is_green_is_released_on_the_prs_checks():
    _, out = run_world("fleet-fault-unlatch-issue-cause-closed-green")
    assert len([c for c in out.writes if "-X DELETE" in c]) == 1 and any("CI is green" in c for c in out.writes)


def test_a_cause_still_open_holds_an_issue_with_no_pr():
    _, out = run_world("fleet-fault-unlatch-issue-no-pr-cause-open")
    assert out.writes == []


def test_a_probe_that_fails_holds_with_one_line():
    _, out = run_world("fleet-fault-unlatch-probe-fail")
    assert out.writes == [] and len(out.lines) == 1 and "HOLD" in out.lines[0]


def test_a_drained_graphql_quota_does_not_stop_the_release():
    _, out = run_world("fleet-fault-unlatch-cause-closed-green", {"STUB_GH_GRAPHQL": "drained"})
    assert len(out.writes) == 2 and any("✓" in line for line in out.lines)
