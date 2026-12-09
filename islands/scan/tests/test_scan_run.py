"""SCAN-LANE-WALK, the pass entry (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `What does one pass print?`, id = the description cell verbatim; every other header cell a
parameter read through tests/page.py and decoded here. The legend's state is applied as value overrides on the
recorded world. Unlabelled cases hold what the page marks "unverified, no row".
"""

from __future__ import annotations

import json
import shutil
import sys
import time

import pytest

from .page import params, tables
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "What does one pass print?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
HOLDER, QUEUED = 3448, 3887
ISSUE_READ = f"api.issues.{QUEUED}.json"
NAMES, CASES = params(TABLES, QUESTION)
STAMP = "%Y-%m-%dT%H:%M:%SZ"
PR_NUMBER = 910001
UNIT = f"queued-dispatch|homelab|issue-{QUEUED}|build"
LINES = {
    "spawn": f"spawn {UNIT} goal/x",
    "footprint": f"hold transient footprint {REPO}#{QUEUED} overlaps=#{HOLDER}",
    "released": f"report footprint-released {REPO}#{HOLDER}",
    "wip": f"hold transient wip-ceiling {REPO}#{QUEUED} live=10 ceiling=10",
    "session": f"hold transient item-session-in-flight {REPO}#{QUEUED}",
    "cap": f"hold transient pr-cap-per-base {REPO}#{QUEUED} base=goal/x armed=3 cap=3",
    "structural": f"hold structural pin-only-guarded {REPO}#{QUEUED} guarded=agents/coordinator/reflexes-argo.yaml,agents/coordinator/sentinel-argo.yaml",
}
ENV_OFF = ("REPO_MAX_WIP", "REPO_PR_CAP", "C4C5_PERSIST_S", "SCAN_FOOTPRINT_SH", "SCAN_ISSUE_BODY")
FOUR = "GUARDED='argocd/platform/arc-runners\\.yaml|agents/coordinator/reflexes-argo\\.yaml|agents/coordinator/sentinel-argo\\.yaml|argocd/platform/openrouter-operator\\.yaml'\n"
THREE = "GOVERNANCE='^(\\.agents/|scripts/node-maintenance\\.sh$|policy/)'\n"
WALK = "islands/scan/src/scan_island/scan/walk.py"


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def body_of(touches: str) -> str:
    return f"---\nClass: build\nBase: goal/x\nTouches: {touches}\n---\n"


def board(holder_touches: str, age_s: int, armed: int, queued_touches: str = WALK) -> World:
    w = World(WORLD)
    for i, entry in enumerate(RECORDED):
        names = [x["name"] for x in entry["labels"]]
        swap = {"agent/queued": "agent/blocked", "agent/in-progress": "agent/blocked"}
        if any(n in swap for n in names):
            w.set("issue-list.json", (i, "labels"), labelled(entry, [swap.get(n, n) for n in names]))
    q = INDEX[QUEUED]
    w.set("issue-list.json", (q, "labels"), labelled(RECORDED[q], ["agent/queued"]))
    w.set("issue-list.json", (q, "body"), body_of(queued_touches))
    w.set(ISSUE_READ, ("body",), body_of(queued_touches))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    w.set(ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 0)
    h = INDEX[HOLDER]
    w.set("issue-list.json", (h, "labels"), labelled(RECORDED[h], ["agent/in-progress"]))
    w.set("issue-list.json", (h, "body"), f"---\nTouches: {holder_touches}\n---\n")
    w.set("issue-list.json", (h, "updatedAt"), time.strftime(STAMP, time.gmtime(time.time() - age_s)))
    for k in range(armed):
        w.add(
            "pr-list.json", (), copy_of=0,
            changes={("number",): PR_NUMBER + k, ("body",): "", ("baseRefName",): "goal/x", ("reviewDecision",): "APPROVED"},
        )
    return w


def numbers(cell: str) -> list[int] | None:
    return None if cell == "absent" else ([] if cell == "empty" else [int(x) for x in cell.split(",")])


def tick(cell: str) -> str:
    return cell.strip("`")


def files(tmp_path, guarded: str = FOUR, governance: str = THREE) -> dict[str, str]:
    paths = {"SCAN_PIN_ONLY_LINT": ("pin.sh", guarded), "CLASSIFY_GOVERNANCE_LINT": ("gov.sh", governance), "CLASSIFY_CODEOWNERS": ("CODEOWNERS", "")}
    out = {}
    for k, (name, text) in paths.items():
        (tmp_path / name).write_text(text)
        out[k] = str(tmp_path / name)
    return out


def run(w: World, tmp_path, facts: dict, guarded: str = FOUR):
    f = tmp_path / "facts.json"
    f.write_text(json.dumps(facts))
    argv = [sys.executable, "-m", "scan_island.scan.run", REPO, "--default-branch", "master", "--facts", str(f)]
    return w.run(argv, env=files(tmp_path, guarded), scrub=ENV_OFF)


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_one_pass_prints(
    tmp_path, world, pr3887_touches, pr3448_touches, pr3448_updated, live_workers, session_pods, live_worker_pods, armed_on_goal_x, fault,
    expected_lines, expected_exit,
):
    assert world == WORLD
    w = board(tick(pr3448_touches), int(pr3448_updated.removesuffix(" s")), int(armed_on_goal_x), tick(pr3887_touches))
    if fault != "none":
        assert fault == "#3887's issue read fails"
        w.fault(ISSUE_READ, "fail")
    facts = {k: v for k, v in (("live_workers", numbers(live_workers)), ("session_pods", numbers(session_pods)), ("live_worker_pods", int(live_worker_pods))) if v is not None}
    r = run(w, tmp_path, facts)
    assert r.rc == int(expected_exit), r.stderr
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == [LINES[t.strip()] for t in expected_lines.split(";")]


# --- unverified, no row ---

GOOD = {"live_workers": [HOLDER], "session_pods": [], "live_worker_pods": 1}


def test_unreadable_guarded_set_holds_and_exits_0(tmp_path):
    w = board("docs/intake/scan.md", 2000, 0, "agents/coordinator/, " + WALK)
    r = run(w, tmp_path, GOOD, guarded="# no declaration\n")
    assert (r.rc, r.stdout) == (0, f"hold structural guarded-set-unreadable {REPO}#{QUEUED}\n"), r.stderr


def test_live_worker_of_an_unlisted_issue_changes_nothing(tmp_path):
    base = run(board("docs/intake/scan.md", 2000, 0), tmp_path, GOOD)
    extra = run(board("docs/intake/scan.md", 2000, 0), tmp_path, {**GOOD, "live_workers": [HOLDER, 999999]})
    assert (extra.rc, extra.stdout) == (base.rc, base.stdout) == (0, LINES["spawn"] + "\n")


def test_two_queued_on_one_base_give_one_spawn(tmp_path):
    """The lower number's spawn only; the other's `unit` line leaves standard output."""
    root = tmp_path / "worlds"
    shutil.copytree(World(WORLD).dir, root / WORLD)
    other = 3885
    shutil.copy(root / WORLD / ISSUE_READ, root / WORLD / f"api.issues.{other}.json")
    shutil.copy(root / WORLD / f"api.issues.{QUEUED}.dependencies.blocked_by@per_page=100.json", root / WORLD / f"api.issues.{other}.dependencies.blocked_by@per_page=100.json")
    w = board("docs/intake/scan.md", 2000, 0)
    w.dir = root / WORLD
    reads = w.provenance["reads"]
    for entry in [e for e in reads if f"/{QUEUED}" in e["argv"][1]]:
        reads.append({**entry, "argv": [entry["argv"][0], entry["argv"][1].replace(f"/{QUEUED}", f"/{other}")], "file": entry["file"].replace(str(QUEUED), str(other))})
    read = f"api.issues.{other}.json"
    w.set(read, ("body",), body_of("islands/scan/src/scan_island/scan/walk.py"))
    w.set(read, ("parent_issue_url",), None)
    w.set(read, ("issue_dependencies_summary", "total_blocked_by"), 0)
    i = INDEX[other]
    w.set("issue-list.json", (i, "labels"), labelled(RECORDED[i], ["agent/queued"]))
    w.set("issue-list.json", (i, "body"), body_of("islands/scan/src/scan_island/scan/walk.py"))
    r = run(w, tmp_path, GOOD)
    assert r.rc == 0, r.stderr
    assert r.stdout.splitlines() == [f"spawn queued-dispatch|homelab|issue-{other}|build goal/x"]
