"""SCAN-HOLD-TRANSIENT, the WIP-ceiling hold (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `Does the WIP ceiling hold?`; the description cell is the case id verbatim, every other
header cell a parameter read through tests/page.py and decoded here. The unit line reaches standard input by a
shell redirect from a file the case wrote; the facts file is written to the case's temp directory.
"""

from __future__ import annotations

import json
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "Does the WIP ceiling hold?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
MODULE = "scan_island.scan.holds.wip"
NAMES, CASES = params(TABLES, QUESTION)
UNIT = "unit {clause}|homelab|issue-3887|{cls} goal/x\n"


def run(tmp_path, stdin: str, facts: object | None = "missing", wip: str | None = None):
    """Run the entry; `facts` is a dict (written as JSON), a str (written raw), or None (no file)."""
    units = tmp_path / "units.txt"
    units.write_text(stdin)
    path = tmp_path / "facts.json"
    if isinstance(facts, dict):
        path.write_text(json.dumps(facts))
    elif isinstance(facts, str) and facts != "missing":
        path.write_text(facts)
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", MODULE, REPO, "--facts", str(path)]
    env = {"UNITS": str(units)}
    scrub: tuple[str, ...] = ("REPO_MAX_WIP",)
    if wip is not None:
        env["REPO_MAX_WIP"] = wip
        scrub = ()
    return World(WORLD).run(argv, env=env, scrub=scrub)


def facts_of(live_worker_pods: str) -> dict:
    facts: dict = {"live_workers": [], "session_pods": []}
    if live_worker_pods != "absent":
        facts["live_worker_pods"] = int(live_worker_pods)
    return facts


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_wip_ceiling(tmp_path, world, the_unit_s_clause, the_unit_s_class, live_worker_pods, repo_max_wip, expected_line, expected_gh_calls, expected_exit):
    assert world == WORLD
    clause = ticks(the_unit_s_clause)[0]
    if the_unit_s_class == "—":  # a unit with no class field; the `ci-red` unit's item is a pull request
        line = f"unit {clause}|homelab|{'pr' if clause == 'ci-red' else 'issue'}-3887 goal/x\n"
    else:
        line = UNIT.format(clause=clause, cls=ticks(the_unit_s_class)[0])
    wip = None if repo_max_wip == "unset" else ticks(repo_max_wip)[0]
    r = run(tmp_path, line, facts_of(live_worker_pods), wip)
    assert r.rc == int(expected_exit)
    assert len(r.argvs) == int(expected_gh_calls)
    if expected_line == "unreadable":
        assert r.stdout == ""
        assert r.stderr.startswith("UNREADABLE: ") and len(r.stderr.strip().splitlines()) == 1
    elif expected_line == "the unit":
        assert r.stdout == line
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n"


FACTS = {"live_workers": [], "session_pods": [], "live_worker_pods": 10}


def test_other_lines_pass_unchanged_in_order(tmp_path):
    lines = [
        "hold transient footprint-overlap teststuffstash/homelab#1 x",
        "unit queued-dispatch|homelab|issue-3887|build master",
        "unit c4c5-redispatch|homelab|issue-3887|build master",
        "unit queued-dispatch|homelab|issue-3888|build master",
        "not a unit line at all",
    ]
    r = run(tmp_path, "\n".join(lines) + "\n", FACTS)
    assert r.rc == 0
    assert r.stdout.splitlines() == [
        lines[0],
        f"hold transient wip-ceiling {REPO}#3887 live=10 ceiling=10",
        lines[2],
        f"hold transient wip-ceiling {REPO}#3888 live=10 ceiling=10",
        lines[4],
    ]


def test_five_field_unit_is_held(tmp_path):
    r = run(tmp_path, "unit queued-dispatch|homelab|issue-3887|build|3879 goal/x\n", FACTS)
    assert r.rc == 0
    assert r.stdout == f"hold transient wip-ceiling {REPO}#3887 live=10 ceiling=10\n"


@pytest.mark.parametrize(
    "facts",
    [None, "not json {", {"live_workers": [], "session_pods": [], "live_worker_pods": "10"}],
    ids=["missing-file", "not-json", "count-as-string"],
)
def test_unreadable_facts(tmp_path, facts):
    r = run(tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), facts)
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ")
