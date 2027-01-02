"""SCAN-LANE-WALK, the pass entry (specs/scan-decision.md), over the recorded worlds `issue-board` and `pr-board`, served together.

One case per row of `What does one pass print?` and of `What does one pass print for a worker pull request with
CHANGES_REQUESTED?` and of `What does one pass print for a worker pull request in conflict?` and of `What does one pass write for a no-op round?` and of `What does one pass write for a Renovate pull request in conflict?` and of `What does one pass write for a worker pull request in conflict?`, id = the description cell verbatim; every other header cell a
parameter read through tests/page.py and decoded here. The legend's state is applied as value overrides on the
recorded world. Unlabelled cases hold what the page marks "unverified, no row".
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

from scan_island import gh
from scan_island.scan.run import ENTRIES, ESCALATE, MARKER, MIDPOINT, RELABEL, TICK

from . import pass_standin
from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "What does one pass print?"
WORLD = "issue-board"
ALSO = "pr-board"
REPO = World(WORLD).provenance["repo"]
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
HOLDER, QUEUED = 3448, 3887
ISSUE_READ = f"api.issues.{QUEUED}.json"
HOLDER_READ = f"api.issues.{HOLDER}.json"
NAMES, CASES = params(TABLES, QUESTION)
PR_QUESTION = "What does one pass print for a worker pull request with CHANGES_REQUESTED?"
PR_NAMES, PR_CASES = params(TABLES, PR_QUESTION)
MC_QUESTION = "What does one pass print for a worker pull request in conflict?"
MC_NAMES, MC_CASES = params(TABLES, MC_QUESTION)
PR_LIST = f"{ALSO}/pr-list.json"
PR_PROBE = f"{ALSO}/pr-view-3557.commits,reviews.json"
PR_EDITED = f"{ALSO}/api.graphql.a904c9bffcad.json"
WORKER = "app/homelab-agents-1234"
CR_UNIT = "changes-requested|homelab|pr-3557"
CR_BASE = "goal/3490-scan-island-worlds"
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
    "redispatch": "spawn c4c5-redispatch|homelab|issue-3448|fix master",
    "undecidable": f"report c4c5-undecidable {REPO}#{HOLDER} recent",
    "redispatch-goal": "spawn c4c5-redispatch|homelab|issue-3448|fix goal/4944-scan-pass",
    "fix-round": f"spawn {CR_UNIT} {CR_BASE}",
    "rereview": f"report changes-requested-rereview-pending {REPO}#3557",
    "blocked": f"report changes-requested-blocked {REPO}#3557",
    "conflict": f"spawn merge-conflict|homelab|pr-3557 {CR_BASE}",
    "conflict-blocked": f"report merge-conflict-blocked {REPO}#3557",
    "seat-authored": f"report merge-conflict-seat-authored {REPO}#3557",
    "worker-live": f"report changes-requested-worker-live {REPO}#3557 source=#3491",
    "conflict-worker-live": f"report merge-conflict-worker-live {REPO}#3557 source=#3491",
    "noop-round": f"report changes-requested-noop-round {REPO}#3147",
    "arbitrated": f"report changes-requested-arbitrated {REPO}#3147",
    "arbitrate-failed": f"report changes-requested-arbitrate-failed {REPO}#3147",
    "fix-round-3147": "spawn changes-requested|homelab|pr-3147 master",
    "ticked": f"report renovate-rebase-ticked {REPO}#3147",
    "tick-failed": f"report renovate-rebase-tick-failed {REPO}#3147",
    "structural": f"hold structural pin-only-guarded {REPO}#{QUEUED} guarded=agents/coordinator/reflexes-argo.yaml,agents/coordinator/sentinel-argo.yaml",
}
ENV_OFF = ("REPO_MAX_WIP", "REPO_PR_CAP", "C4C5_PERSIST_S", "SCAN_FOOTPRINT_SH", "SCAN_ISSUE_BODY", "WORKER_AUTHOR")
FOUR = "GUARDED='argocd/platform/arc-runners\\.yaml|agents/coordinator/reflexes-argo\\.yaml|agents/coordinator/sentinel-argo\\.yaml|argocd/platform/openrouter-operator\\.yaml'\n"
THREE = "GOVERNANCE='^(\\.agents/|scripts/node-maintenance\\.sh$|policy/)'\n"
FAULTS = {"#3887's issue read fails": ISSUE_READ, "#3448's issue read fails": HOLDER_READ}
WALK = "islands/scan/src/scan_island/scan/walk.py"


def expect(cell: str, table: dict[str, str], item: int | None = None) -> list[str]:
    """The lines of a `lines?` cell: `item-unreadable` is the row's item's report line, `ring` the doorbell line, every other word the table's own."""
    named = {"item-unreadable": f"report item-unreadable {REPO}#{item}", "ring": f"ring {REPO}"}
    return [named.get(t.strip()) or table[t.strip()] for t in cell.split(";")]


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def body_of(touches: str) -> str:
    return f"---\nClass: build\nBase: goal/x\nTouches: {touches}\n---\n"


def board(holder_touches: str, age_s: int, armed: int, queued_touches: str = WALK, holder_base: str = "none") -> World:
    w = World(WORLD, also=ALSO)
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
    block = f"---\nTouches: {holder_touches}\n" + ("" if holder_base == "none" else f"Base: {holder_base}\n") + "---\n"
    w.set("issue-list.json", (h, "body"), block)
    w.set(HOLDER_READ, ("body",), block)
    w.set(HOLDER_READ, ("parent_issue_url",), None)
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


def run(w: World, tmp_path, facts: dict, guarded: str = FOUR, extra: tuple[str, ...] = ()):
    f = tmp_path / "facts.json"
    f.write_text(json.dumps(facts))
    argv = [sys.executable, "-m", "scan_island.scan.run", REPO, "--default-branch", "master", "--facts", str(f), *extra]
    return w.run(argv, env={**files(tmp_path, guarded), "PYTHONPATH": pass_standin.path_of()}, scrub=ENV_OFF)


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_one_pass_prints(
    tmp_path, world, pr3887_touches, pr3448_touches, pr3448_base, pr3448_updated, live_workers, session_pods, live_worker_pods, armed_on_goal_x, fault,
    expected_lines, expected_exit,
):
    assert world == f"{WORLD}, {ALSO}"
    w = board(tick(pr3448_touches), int(pr3448_updated.removesuffix(" s")), int(armed_on_goal_x), tick(pr3887_touches), pr3448_base)
    if fault != "none":
        assert fault in FAULTS
        w.fault(FAULTS[fault], "fail")
    facts = {k: v for k, v in (("live_workers", numbers(live_workers)), ("session_pods", numbers(session_pods)), ("live_worker_pods", int(live_worker_pods)), ("pr_session_pods", [])) if v is not None}
    r = run(w, tmp_path, facts)
    assert r.rc == int(expected_exit), r.stderr
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, LINES, {"#3887's issue read fails": QUEUED, "#3448's issue read fails": HOLDER}.get(fault))


CO_NAMES, CO_CASES = params(TABLES, "What does one pass print for a repository that runs no workers?")
CO_LINES = {
    "context-only-queued": f"report context-only {REPO}#{QUEUED} queued-dispatch",
    "context-only-redispatch": f"report context-only {REPO}#{HOLDER} c4c5-redispatch",
    "waits": f"hold transient queued-blocked {REPO}#{QUEUED} waiting=#{HOLDER}",
}


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(CO_NAMES), [c.values for c in CO_CASES], ids=[c.id for c in CO_CASES])
def test_one_pass_prints_for_a_repository_without_workers(
    tmp_path, world, flag, pr3448_touches, live_workers, live_worker_pods, pr3887_waits, expected_lines, expected_exit,
):
    assert world == f"{WORLD}, {ALSO}" and flag in ("yes", "no") and pr3887_waits in ("yes", "no")
    w = board(tick(pr3448_touches), 2000, 0)
    if pr3887_waits == "yes":
        deps = f"api.issues.{QUEUED}.dependencies.blocked_by@per_page=100.json"
        w.set(ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 1)
        w.set(deps, (0, "number"), HOLDER).set(deps, (0, "state"), "open").set(deps, (0, "issue_dependencies_summary", "blocked_by"), 0)
    facts = {"live_workers": numbers(live_workers), "session_pods": [], "live_worker_pods": int(live_worker_pods), "pr_session_pods": []}
    r = run(w, tmp_path, facts, extra=("--context-only",) if flag == "yes" else ())
    assert r.rc == int(expected_exit), r.stderr
    assert r.stdout.splitlines() == expect(expected_lines, {**LINES, **CO_LINES})


def pr_board(w: World, author: str, labels: str, edited: str, fault: str) -> World:
    """The legend's state of pull request #3557 on `pr-board`, as `build` of test_scan_pr_changes_requested.py applies it."""
    i = next(k for k, pr in enumerate(json.loads((World(ALSO).dir / "pr-list.json").read_text("utf-8"))) if pr["number"] == 3557)
    if author == "worker":
        w.set(PR_LIST, (i, "author", "login"), WORKER)
    if labels != "as recorded":
        first = w.get(PR_LIST, (i, "labels", 0))
        w.set(PR_LIST, (i, "labels"), [{**first, "name": tick(labels)}])
    if edited == "before the verdict":
        w.set(PR_EDITED, ("data", "repository", "pullRequest", "lastEditedAt"), "2026-11-19T22:20:00Z")
    if fault != "none":
        w.fault({"#3557's commit and review probe fails": PR_PROBE, "the changes-requested entry's open list read fails": PR_LIST}[fault], "fail")
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(PR_NAMES), [c.values for c in PR_CASES], ids=[c.id for c in PR_CASES])
def test_one_pass_prints_for_a_worker_pull_request(
    tmp_path, world, pr3557_author, pr3557_labels, pr3557_body_last_edited, pr3448_touches, live_workers, live_worker_pods, fault, expected_lines, expected_exit,
):
    assert world == f"{WORLD}, {ALSO}"
    w = pr_board(board(tick(pr3448_touches), 2000, 0), pr3557_author, pr3557_labels, pr3557_body_last_edited, fault)
    facts = {"live_workers": numbers(live_workers), "session_pods": [], "live_worker_pods": int(live_worker_pods), "pr_session_pods": []}
    r = run(w, tmp_path, facts)
    assert r.rc == int(expected_exit), r.stderr
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, LINES, 3557)


MC_FAULTS = {"the open pull request list reads fail": PR_LIST, "the merge-conflict entry's commit and review probe fails": PR_PROBE}


def mc_board(w: World, author: str, labels: str, decision: str, edited: str, fault: str) -> World:
    """The legend's state of pull request #3557 on `pr-board` for the `merge-conflict` entry."""
    i = next(k for k, pr in enumerate(json.loads((World(ALSO).dir / "pr-list.json").read_text("utf-8"))) if pr["number"] == 3557)
    if author == "worker":
        w.set(PR_LIST, (i, "author", "login"), WORKER)
    first = w.get(PR_LIST, (i, "labels", 0))
    w.set(PR_LIST, (i, "labels"), [{**first, "name": n.strip("`")} for n in labels.split(", ")])
    if decision != "as recorded":
        w.set(PR_LIST, (i, "reviewDecision"), tick(decision))
    if edited == "before the verdict":
        w.set(PR_EDITED, ("data", "repository", "pullRequest", "lastEditedAt"), "2026-11-19T22:20:00Z")
    if fault != "none":
        w.fault(MC_FAULTS[fault], "fail", occurrence=None if MC_FAULTS[fault] == PR_LIST else 2)
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(MC_NAMES), [c.values for c in MC_CASES], ids=[c.id for c in MC_CASES])
def test_one_pass_prints_for_a_worker_pull_request_in_conflict(
    tmp_path, world, pr3557_author, pr3557_labels, pr3557_review_decision, pr3557_body_last_edited, pr3448_touches, live_workers, live_worker_pods, fault,
    expected_lines, expected_exit,
):
    assert world == f"{WORLD}, {ALSO}"
    w = mc_board(board(tick(pr3448_touches), 2000, 0), pr3557_author, pr3557_labels, pr3557_review_decision, pr3557_body_last_edited, fault)
    facts = {"live_workers": numbers(live_workers), "session_pods": [], "live_worker_pods": int(live_worker_pods), "pr_session_pods": []}
    r = run(w, tmp_path, facts)
    assert r.rc == int(expected_exit), r.stderr
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    marked = {"marked": f"report merge-conflict-marked {REPO}#3557 " + ("e5c8c23d8fc3" if pr3557_review_decision == "as recorded" else "993289039ba3")}
    assert r.stdout.splitlines() == expect(expected_lines, {**LINES, **marked}, 3557)


ES_QUESTION = "What does one pass write for a no-op round?"
ES_NAMES, ES_CASES = params(TABLES, ES_QUESTION)
ES_COMMENTS = f"{ALSO}/api.issues.3147.comments@per_page=100.json"
ES_VIEW = f"{ALSO}/pr-view-3147.commits,reviews.json"
ISSUE_LISTS = "the open issue list reads fail"  # every read of the open issue list in the pass
ES_FAULTS = {"the label add fails": ("add-labels", 1), "the escalation's comments read fails": (ES_COMMENTS, 2), ISSUE_LISTS: ("issue-list.json", None)}
ES_PATHS = {"create-label": f"repos/{REPO}/labels", "add-labels": f"repos/{REPO}/issues/3147/labels"}
ES_FACTS = {"live_workers": [HOLDER], "session_pods": [], "live_worker_pods": 1, "pr_session_pods": []}


def es_board(first_comment: str, fault: str) -> World:
    """The legend's state of pull request #3147 on `pr-board`, as `build` of test_scan_pr_noop_round.py applies it."""
    w = board("docs/intake/scan.md", 2000, 0)
    i = next(k for k, pr in enumerate(json.loads((World(ALSO).dir / "pr-list.json").read_text("utf-8"))) if pr["number"] == 3147)
    w.set(PR_LIST, (i, "author", "login"), WORKER)
    w.set(PR_LIST, (i, "reviewDecision"), "CHANGES_REQUESTED")
    w.set(ES_VIEW, ("reviews",), w.get(PR_PROBE, ("reviews",)))
    if first_comment != "as recorded":
        times = [f"2026-11-10T{e.removeprefix('stats ')}:00Z" for e in tick(first_comment).removeprefix("summary: ").split(", ")]
        w.set(ES_COMMENTS, (0, "body"), "\n".join(["<!-- agent-summary -->", *(f"- `{t}` · run stats <!-- agent-event kind=stats ts={t} -->" for t in times)]))
    if fault != "none":
        target, occurrence = ES_FAULTS[fault]
        w.fault(target, "fail", occurrence=occurrence)
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(ES_NAMES), [c.values for c in ES_CASES], ids=[c.id for c in ES_CASES])
def test_one_pass_writes_for_a_no_op_round(tmp_path, world, pr3147_first_comment, fault, expected_writes, expected_lines, expected_exit):
    assert world == f"{WORLD}, {ALSO}"
    r = run(es_board(pr3147_first_comment, fault), tmp_path, ES_FACTS)
    assert r.rc == int(expected_exit), r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else [x.strip("`") for x in expected_writes.split(", ")]
    assert [c["op"] for c in writes] == [x.partition(" ")[0] for x in named], r.argvs
    for name, call in zip(named, writes, strict=True):
        op, _, ref = name.partition(" ")
        assert (ES_PATHS.get(op) or f"repos/{REPO}/issues/comments/{ref}") in call["argv"], call["argv"]
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, LINES, 3147)


RT_QUESTION = "What does one pass write for a Renovate pull request in conflict?"
RT_NAMES, RT_CASES = params(TABLES, RT_QUESTION)
RT_VIEW = f"{ALSO}/pr-view-3147.commits.json"
RT_PULL = f"{ALSO}/api.pulls.3147.json"
RT_FAULTS = {"the pull update fails": "update-pull", "#3147's comments read fails": ES_COMMENTS, ISSUE_LISTS: "issue-list.json"}
RT_PATHS = {"update-pull": f"repos/{REPO}/pulls/3147", "create-comment": f"repos/{REPO}/issues/3147/comments"}
RT_BOX = " - [ ] <!-- rebase-check -->If you want to rebase/retry this PR, check this box"


def rt_board(labels: str, fault: str) -> World:
    """The legend's state of pull request #3147 on `pr-board`, as `build` of test_scan_pr_renovate_tick.py applies it."""
    w = board("docs/intake/scan.md", 2000, 0)
    listed = w.get(PR_LIST, ())
    i = next(k for k, pr in enumerate(listed) if pr["number"] == 3147)
    w.set(PR_LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    if labels != "none":
        label = next(pr["labels"][0] for pr in listed if pr["labels"])
        w.set(PR_LIST, (i, "labels"), [{**label, "name": tick(n)} for n in labels.split(", ")])
    for c, commit in enumerate(w.get(RT_VIEW, ("commits",))):
        for a in range(len(commit["authors"])):
            w.set(RT_VIEW, ("commits", c, "authors", a, "login"), "homelab-renovate-1234[bot]")
    w.set(RT_PULL, ("body",), w.get(RT_PULL, ("body",)) + "\n" + RT_BOX)
    if fault != "none":
        w.fault(RT_FAULTS[fault], "fail", occurrence=None if fault == ISSUE_LISTS else 1)
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(RT_NAMES), [c.values for c in RT_CASES], ids=[c.id for c in RT_CASES])
def test_one_pass_writes_for_a_renovate_pull_request_in_conflict(tmp_path, world, pr3147_labels, fault, expected_writes, expected_lines, expected_exit):
    assert world == f"{WORLD}, {ALSO}"
    r = run(rt_board(pr3147_labels, fault), tmp_path, ES_FACTS)
    assert r.rc == int(expected_exit), r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else [x.strip("`") for x in expected_writes.split(", ")]
    assert [c["op"] for c in writes] == named, r.argvs
    for op, call in zip(named, writes, strict=True):
        assert RT_PATHS[op] in call["argv"], call["argv"]
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, LINES, 3147)


CW_QUESTION = "What does one pass write for a worker pull request in conflict?"
CW_NAMES, CW_CASES = params(TABLES, CW_QUESTION)
CW_HEAD = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
CW_RUNS = f"{ALSO}/api.commits.{CW_HEAD}.check-runs@per_page=100.json"
CW_STATUS = f"{ALSO}/api.commits.{CW_HEAD}.status.json"
CW_FP = "6fe254f288fc"
CW_FAULTS = {
    "the conflict marker's open list read fails": (PR_LIST, 3, "fail"),
    "the check runs read fails": (CW_RUNS, 1, "fail"),
    "the status read fails": (CW_STATUS, 1, "fail"),
    "the marker's create is refused": ("create-comment", 1, "status"),
    ISSUE_LISTS: ("issue-list.json", None, "fail"),
}
CW_LINES = {
    "conflict": "spawn merge-conflict|homelab|pr-3147 master",
    "marked": f"report merge-conflict-marked {REPO}#3147 {CW_FP}",
    "unmarked": f"report merge-conflict-unmarked {REPO}#3147",
    "debounced": f"report merge-conflict-debounced {REPO}#3147 {CW_FP}",
    "spawn": LINES["spawn"],
}


def cw_board(first_comment: str, fault: str) -> World:
    """The legend's state of pull request #3147 on `pr-board`: the worker App's, labelled `merge-conflict`."""
    w = board("docs/intake/scan.md", 2000, 0)
    listed = w.get(PR_LIST, ())
    i = next(k for k, pr in enumerate(listed) if pr["number"] == 3147)
    w.set(PR_LIST, (i, "author", "login"), WORKER)
    label = next(pr["labels"][0] for pr in listed if pr["labels"])
    w.set(PR_LIST, (i, "labels"), [{**label, "name": "merge-conflict"}])
    if first_comment != "as recorded":
        w.set(ES_COMMENTS, (0, "body"), f"🤖 `state-fp:{tick(first_comment)}`")
    if fault != "none":
        target, occurrence, kind = CW_FAULTS[fault]
        w.fault(target, kind, occurrence=occurrence, **({"status": 403} if kind == "status" else {}))
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(CW_NAMES), [c.values for c in CW_CASES], ids=[c.id for c in CW_CASES])
def test_one_pass_writes_for_a_worker_pull_request_in_conflict(tmp_path, world, pr3147_first_comment, fault, expected_writes, expected_lines, expected_exit):
    assert world == f"{WORLD}, {ALSO}"
    r = run(cw_board(pr3147_first_comment, fault), tmp_path, ES_FACTS)
    assert r.rc == int(expected_exit), r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else [x.strip("`") for x in expected_writes.split(", ")]
    assert [c["op"] for c in writes] == named, r.argvs
    for call in writes:
        assert f"repos/{REPO}/issues/3147/comments" in call["argv"], call["argv"]
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, CW_LINES, 3147)


UM_QUESTION = "What does one pass print and write for an un-armed major pull request?"
UM_NAMES, UM_CASES = params(TABLES, UM_QUESTION)
UM_FP = "1d20cae7a2ff"
UM_FAULTS = {
    "the label add fails": ("add-labels", 1, "fail"),
    "the entry's comments read fails": (ES_COMMENTS, 1, "fail"),
    "the marker stage's check runs read fails": (CW_RUNS, 2, "fail"),
    ISSUE_LISTS: ("issue-list.json", None, "fail"),
}
UM_LINES = {
    "major": "spawn unarmed-major|homelab|pr-3147 master",
    "automerge": "spawn unarmed-major|homelab|pr-3147 master bump-class=automerge",
    "deps-review": "spawn unarmed-major|homelab|pr-3147 master bump-class=deps-review",
    "marked": f"report unarmed-major-marked {REPO}#3147 {UM_FP}",
    "unmarked": f"report unarmed-major-unmarked {REPO}#3147",
    "debounced": f"report unarmed-major-debounced {REPO}#3147 {UM_FP}",
    "noop-ride": f"report unarmed-major-noop-ride {REPO}#3147",
    "rides-exhausted": f"report unarmed-major-rides-exhausted {REPO}#3147",
    "blocked-on": f"report unarmed-major-blocked-on {REPO}#3147 human",
    "arbitrated": f"report unarmed-major-arbitrated {REPO}#3147",
    "arbitrate-failed": f"report unarmed-major-arbitrate-failed {REPO}#3147",
    "wip": LINES["wip"],
    "spawn": LINES["spawn"],
    "fix-round-3147": LINES["fix-round-3147"],
}


def um_board(author: str, decision: str, comments: str, bump: str, fault: str) -> World:
    """The legend's state of pull request #3147 on `pr-board`: Renovate's, carrying the label of `bump`, un-armed for `major`, armed (as #3557 is) otherwise."""
    if author == "worker":
        assert decision == "CHANGES_REQUESTED", decision
        w = es_board("as recorded", "none")
    else:
        assert (author, decision) == ("Renovate", "as recorded"), (author, decision)
        w = board("docs/intake/scan.md", 2000, 0)
    listed = w.get(PR_LIST, ())
    i = next(k for k, pr in enumerate(listed) if pr["number"] == 3147)
    label = next(pr["labels"][0] for pr in listed if pr["labels"])
    name = bump.removesuffix(", armed")
    w.set(PR_LIST, (i, "labels"), [{**label, "name": name}])
    if bump.endswith(", armed"):
        w.set(PR_LIST, (i, "autoMergeRequest"), w.get(PR_LIST, (next(k for k, pr in enumerate(listed) if pr["number"] == 3557), "autoMergeRequest")))
    if author == "Renovate":
        w.set(PR_LIST, (i, "author", "login"), "app/homelab-renovate-1234")
    first = comments.split(",")[0].strip()
    if comments == "five rides":
        for j in range(1, 6):
            body = f"🤖 `state-fp:unarmed-major:00000000000{j}` — dispatching an `unarmed-major` unit"
            w.add(ES_COMMENTS, (), copy_of=0, changes={("created_at",): f"2026-11-09T0{j}:00:00Z", ("body",): body})
    elif comments == "`blocked-on: human`":
        w.set(ES_COMMENTS, (0, "body"), "blocked-on: human")
    elif comments.startswith("a marker"):
        hours = 25 if "25 hours before" in comments else 3
        h = comments.split("`")[1]
        w.set(ES_COMMENTS, (0, "body"), f"🤖 `state-fp:unarmed-major:{h}`")
        w.set(ES_COMMENTS, (0, "created_at"), time.strftime(STAMP, time.gmtime(time.time() - hours * 3600)))
    else:
        assert first == "as recorded", comments
    if fault != "none":
        target, occurrence, kind = UM_FAULTS[fault]
        w.fault(target, kind, occurrence=occurrence)
    return w


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(UM_NAMES), [c.values for c in UM_CASES], ids=[c.id for c in UM_CASES])
def test_one_pass_prints_and_writes_for_an_un_armed_major_pull_request(tmp_path, world, pr3147_author, pr3147_review_decision, pr3147_comments, pr3147_bump, live_worker_pods, fault, expected_writes, expected_lines, expected_exit):
    assert world == f"{WORLD}, {ALSO}"
    facts = {**ES_FACTS, "live_worker_pods": int(live_worker_pods)}
    r = run(um_board(pr3147_author, pr3147_review_decision, pr3147_comments, pr3147_bump, fault), tmp_path, facts)
    assert r.rc == int(expected_exit), r.stderr
    writes = [c for c in r.calls if c["kind"] == "write"]
    named = [] if expected_writes == "none" else [x.strip("`") for x in expected_writes.split(", ")]
    assert [c["op"] for c in writes] == named, r.argvs
    for call in writes:
        assert any(x in call["argv"] for x in (f"repos/{REPO}/issues/3147/comments", f"repos/{REPO}/issues/3147/labels", f"repos/{REPO}/labels")), call["argv"]
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert any(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()), r.stderr
        return
    assert r.stdout.splitlines() == expect(expected_lines, UM_LINES, 3147)


# --- unverified, no row ---


def _cw_row(tmp_path, description: str):
    values = next(c.values for c in CW_CASES if c.id == description)
    return run(cw_board(values[1], values[2]), tmp_path, ES_FACTS)


def test_the_marker_written_is_the_one_the_currency_gate_reads(tmp_path):
    from scan_island.grammar import state_fps

    r = _cw_row(tmp_path, "conflict-marked ⚖")
    [write] = [c for c in r.calls if c["kind"] == "write"]
    body = next(a for a in write["argv"] if a.startswith("body=")).removeprefix("body=")
    first = body.split("\n")[0]
    assert first.startswith(f"🤖 `state-fp:merge-conflict:{CW_FP}` — ")
    assert [(m["clause"], m["hash"]) for m in state_fps([body])] == [("merge-conflict", CW_FP)]
    pattern = json.loads((SPECS / "github-grammar.schema.json").read_text("utf-8"))["properties"]["markers"]["properties"]["state_fp"]["pattern"]
    import re

    assert re.match(pattern, first)


def test_a_refused_or_unreadable_marker_passes_its_warning_on(tmp_path):
    for description in ("create-refused-unmarked ⚖", "check-runs-unreadable-unmarked ⚖", "list-unreadable-unmarked ⚖"):
        r = _cw_row(tmp_path, description)
        assert [x for x in r.stderr.splitlines() if x.startswith(f"conflict-marker[{REPO}]: ")], (description, r.stderr)
        assert "UNREADABLE" not in r.stderr, description


def test_the_marker_makes_no_read_without_a_merge_conflict_spawn(tmp_path):
    r = _cw_row(tmp_path, "marker-equal-not-marked")
    assert sum(c.get("file") == CW_RUNS for c in r.calls) == 1
    assert sum(c.get("file") == PR_LIST for c in r.calls) == 2


def test_the_marker_reads_the_open_list_once(tmp_path):
    r = _cw_row(tmp_path, "conflict-marked ⚖")
    assert sum(c.get("file") == PR_LIST for c in r.calls) == 3


def _es_row(tmp_path, description: str):
    values = next(c.values for c in ES_CASES if c.id == description)
    return run(es_board(values[1], values[2]), tmp_path, ES_FACTS)


def _comments_reads(r) -> int:
    return sum(c.get("file") == ES_COMMENTS for c in r.calls)


def test_the_escalation_is_not_run_when_another_stage_stops_the_pass(tmp_path):
    assert _comments_reads(_es_row(tmp_path, "stopped-pass-writes-nothing ⚖")) == 0  # stopped at the pass's first stage
    assert _comments_reads(_es_row(tmp_path, "noop-round-escalated ⚖")) == 2


def test_the_escalation_makes_no_call_without_a_no_op_round(tmp_path):
    r = _es_row(tmp_path, "no-noop-round-no-write")
    assert _comments_reads(r) == 1 and not [c for c in r.calls if c["kind"] == "write"]


def _rt_row(tmp_path, description: str):
    values = next(c.values for c in RT_CASES if c.id == description)
    return run(rt_board(values[1], values[2]), tmp_path, ES_FACTS)


def test_the_tick_makes_the_one_comments_read_of_3147_and_none_when_another_stage_stops_the_pass(tmp_path):
    assert _comments_reads(_rt_row(tmp_path, "renovate-pr-ticked")) == 1
    assert _comments_reads(_rt_row(tmp_path, "stopped-pass-ticks-nothing ⚖")) == 0


def test_a_refused_update_passes_the_ticks_warning_on(tmp_path):
    r = _rt_row(tmp_path, "tick-refused-reported ⚖")
    assert [x for x in r.stderr.splitlines() if x.startswith(f"renovate-rebase-tick[{REPO}]: ")] and "UNREADABLE" not in r.stderr


def test_a_refused_add_passes_the_escalations_warning_on(tmp_path):
    r = _es_row(tmp_path, "add-refused-reported ⚖")
    assert [x for x in r.stderr.splitlines() if x.startswith(f"escalate[{REPO}]: ")] and "UNREADABLE" not in r.stderr


GOOD = {"live_workers": [HOLDER], "session_pods": [], "live_worker_pods": 1, "pr_session_pods": []}
ABANDONED = {"live_workers": [], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
OVERLAP = "islands/scan/src/scan_island/scan/"
RELEASED = f"report footprint-released {REPO}#{HOLDER}"
SPAWN = LINES["spawn"]


def released_row(tmp_path, body=None, parent=None):
    w = board(OVERLAP, 2000, 0)
    if body is not None:
        w.set(HOLDER_READ, ("body",), body)
    if parent is not None:
        w.set(HOLDER_READ, ("parent_issue_url",), parent)
    return w, run(w, tmp_path, ABANDONED)


def test_malformed_block_is_reported_through_the_pass(tmp_path):
    _, r = released_row(tmp_path, "---\nTouches: a.md\nTouches: a.md\n---\n")
    assert r.rc == 0, r.stderr
    assert r.stdout.splitlines() == [RELEASED, f"report c4c5-block-malformed {REPO}#{HOLDER}", SPAWN]


def test_recovery_unit_with_a_parent_and_class_through_the_pass(tmp_path):
    parent = "https://api.github.com/repos/teststuffstash/homelab/issues/3389"
    _, r = released_row(tmp_path, "---\nClass: build\nTouches: islands/scan/src/scan_island/scan/\n---\n", parent)
    assert r.rc == 0, r.stderr
    assert r.stdout.splitlines() == [RELEASED, "spawn c4c5-redispatch|homelab|issue-3448|build|3389 master", SPAWN]


def test_two_issue_reads_in_order(tmp_path):
    _, r = released_row(tmp_path)
    assert r.rc == 0, r.stderr
    calls = [" ".join(a) for a in r.argvs if a[0] == "api"]
    assert calls == [f"api repos/{REPO}/issues/{HOLDER}/comments?per_page=100", f"api repos/{REPO}/issues/{HOLDER}", f"api repos/{REPO}/issues/{QUEUED}"]


def test_abandoned_read_failure_skips_the_item_and_the_queued_issue_is_still_read(tmp_path):
    w = board("docs/intake/scan.md", 2000, 0)
    w.fault(HOLDER_READ, "fail")
    r = run(w, tmp_path, ABANDONED)
    assert r.rc == 0, r.stderr
    assert r.stdout.splitlines() == [LINES["released"], f"report item-unreadable {REPO}#{HOLDER}", LINES["spawn"]]
    assert any(f"issues/{QUEUED}" in x for a in r.argvs for x in a)



def test_unreadable_guarded_set_holds_and_exits_0(tmp_path):
    w = board("docs/intake/scan.md", 2000, 0, "agents/coordinator/, " + WALK)
    r = run(w, tmp_path, GOOD, guarded="# no declaration\n")
    assert (r.rc, r.stdout) == (0, f"hold structural guarded-set-unreadable {REPO}#{QUEUED}\n"), r.stderr


def test_live_worker_of_an_unlisted_issue_changes_nothing(tmp_path):
    base = run(board("docs/intake/scan.md", 2000, 0), tmp_path, GOOD)
    extra = run(board("docs/intake/scan.md", 2000, 0), tmp_path, {**GOOD, "live_workers": [HOLDER, 999999]})
    assert (extra.rc, extra.stdout) == (base.rc, base.stdout) == (0, LINES["spawn"] + "\n")


def test_two_queued_on_one_base_give_one_spawn(tmp_path):
    """The lower number's spawn only; the other's `unit` line leaves standard output, and the pass rings for it."""
    root = tmp_path / "worlds"
    shutil.copytree(World(WORLD).dir, root / WORLD)
    shutil.copytree(World(ALSO).dir, root / ALSO)
    other = 3885
    shutil.copy(root / WORLD / ISSUE_READ, root / WORLD / f"api.issues.{other}.json")
    shutil.copy(root / WORLD / f"api.issues.{QUEUED}.dependencies.blocked_by@per_page=100.json", root / WORLD / f"api.issues.{other}.dependencies.blocked_by@per_page=100.json")
    w = board("docs/intake/scan.md", 2000, 0)
    w.dir = root / WORLD
    w.also_dir = root / ALSO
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
    assert r.stdout.splitlines() == [f"spawn queued-dispatch|homelab|issue-{other}|build goal/x", f"ring {REPO}"]


def test_a_faulted_probe_of_the_merge_conflict_entry_is_made_twice(tmp_path):
    """A probe of one pull request skips that item."""
    fault = "the merge-conflict entry's commit and review probe fails"
    w = mc_board(board("docs/intake/scan.md", 2000, 0), "worker", "`merge-conflict`", "as recorded", "before the verdict", fault)
    r = run(w, tmp_path, {"live_workers": [HOLDER], "session_pods": [], "live_worker_pods": 1, "pr_session_pods": []})
    recorded = next(x["argv"] for x in World(ALSO).provenance["reads"] if x["file"] == MC_FAULTS[fault].split("/", 1)[1])
    assert r.argvs.count(recorded) == 2
    assert sum(x.startswith("UNREADABLE: ") for x in r.stderr.splitlines()) == 1
    assert r.rc == 0, r.stderr
    assert f"report item-unreadable {REPO}#3557" in r.stdout.splitlines()


# --- SCAN-LANE-WALK: what one pass hands its stages (every stage but the walk a stand-in process) ---

HS_QUESTION = "What does one pass hand its stages?"
HS_NAMES, HS_CASES = params(TABLES, HS_QUESTION)
SHORT = {
    "cr": "scan_island.scan.prs.changes_requested",
    "um": "scan_island.scan.prs.unarmed_major",
    "ci": "scan_island.scan.prs.ci_red",
    "arb": "scan_island.scan.prs.arbitrate",
    "asm": "scan_island.scan.prs.assembly",
    "goal": "scan_island.scan.clauses.goal_lane",
    "close": "scan_island.scan.clauses.merged_closeout",
    "c4": "scan_island.scan.clauses.c4c5_redispatch",
    "queued": "scan_island.scan.clauses.queued_dispatch",
}
HOLD_MODULES = tuple(f"scan_island.scan.holds.{h}" for h in ("structural", "footprint", "wip", "item_session", "pr_cap"))
EVERY_STAGE = (*ENTRIES, *HOLD_MODULES, ESCALATE, MIDPOINT, RELABEL, TICK, MARKER)
DUE = f"report goal-checkpoint-due {REPO}#3118 child-set complete pre-launch; store 6 total / 6 dispositioned"
ENTRY_CELL = re.compile(r"(cr|um|ci|arb|asm|goal|close|c4|queued) (.*?)(?=; (?:cr|um|ci|arb|asm|goal|close|c4|queued) (?:`|on standard error)|$)")


def decode_texts(cell: str) -> list[str]:
    return [DUE if t == "due" else t.replace("<r>", REPO) for t in ticks(cell)]


def decode_entries(cell: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for short, rest in ENTRY_CELL.findall(cell):
        texts = decode_texts(rest)
        spec: dict = {}
        if "exit 4" in rest:
            spec["rc"] = 4
            spec["stderr"] = texts.pop(next(i for i, t in enumerate(texts) if t.startswith("UNREADABLE:"))) + "\n"
        spec["stdout"] = "".join(f"{t}\n" for t in texts)
        out[SHORT[short]] = spec
    return out


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(HS_NAMES), [c.values for c in HS_CASES], ids=[c.id for c in HS_CASES])
def test_one_pass_hands_its_stages(tmp_path, world, entries_print, aging_reads_answer, expected_lines, expected_stage_input, expected_exit):
    assert world == "stand-in"
    entries = decode_entries(entries_print)
    spec = {m: {"echo": True} for m in HOLD_MODULES}
    spec.update(entries)
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps(GOOD))
    log = tmp_path / "calls.jsonl"
    env = {**files(tmp_path), "PYTHONPATH": pass_standin.path_of(EVERY_STAGE), "STANDIN_SPEC": str(tmp_path / "spec.json"), "STANDIN_LOG": str(log)}
    argv = [sys.executable, "-m", "scan_island.scan.run", REPO, "--default-branch", "master", "--facts", str(facts)]
    r = World(WORLD).run(argv, env=env, scrub=ENV_OFF)
    assert r.rc == int(expected_exit), r.stderr
    calls = pass_standin.calls(log)
    if expected_lines == "none":
        want: list[str] = []
    elif expected_lines == "that line":  # the one line the one entry printed
        [(_, only)] = entries.items()
        want = only["stdout"].splitlines()
    elif expected_lines == "the two lines, in that order":  # the one entry's two lines
        [(_, only)] = entries.items()
        want = only["stdout"].splitlines()
    elif expected_lines.startswith("the `report` line;"):  # the entry's `report` line, then the spawn line of the unit the walk wins
        want = [ln for ln in entries[SHORT["close"]]["stdout"].splitlines() if ln.startswith("report ")] + decode_texts(expected_lines)[1:]
    elif expected_lines.startswith("the `arb`"):
        want = [ln for m in (SHORT["arb"], SHORT["cr"], SHORT["um"], SHORT["ci"]) for ln in entries[m]["stdout"].splitlines()]
    else:
        want = decode_texts(expected_lines)
    assert r.stdout.splitlines() == want
    stage, _, what = expected_stage_input.partition(": ")
    module = {"marker": MARKER, "escalation": ESCALATE, "midpoint": MIDPOINT, "relabel": RELABEL}[stage]
    seen = [c for c in calls if c["module"] == module]
    if what == "not started":
        assert seen == []
        return
    assert len(seen) == 1 and seen[0]["args"] == [REPO]
    if what == "started, with an empty input":
        assert seen[0]["stdin"] == ""
        return
    spawn = next((ln for ln in want if ln.startswith("spawn ")), "")
    if what.startswith("that `spawn`"):
        text = spawn + "\n"
    elif what in ("that line", "the two lines, in that order"):
        text = "".join(f"{ln}\n" for ln in want)
    elif what == "the first line":  # the midpoint stage is fed the `report goal-validated` line and not the `-open` one
        text = want[0] + "\n"
    elif what == "both `spawn` lines, in that order":
        text = "".join(f"{ln}\n" for ln in want if ln.startswith("spawn "))
    elif what.startswith("`due`"):
        text = DUE + "\n" + spawn + "\n"
    else:
        assert what.startswith("the four lines")
        text = "".join(entries[SHORT[k]]["stdout"] for k in ("cr", "um", "ci", "arb"))
    assert seen[0]["stdin"] == text


def test_the_entries_get_the_arguments_their_sections_state(tmp_path):
    spec = {m: {"echo": True} for m in HOLD_MODULES}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps(GOOD))
    log = tmp_path / "calls.jsonl"
    env = {**files(tmp_path), "PYTHONPATH": pass_standin.path_of(EVERY_STAGE), "STANDIN_SPEC": str(tmp_path / "spec.json"), "STANDIN_LOG": str(log)}
    r = World(WORLD).run([sys.executable, "-m", "scan_island.scan.run", REPO, "--default-branch", "master", "--facts", str(facts)], env=env, scrub=ENV_OFF)
    assert r.rc == 0, r.stderr
    got = [(c["module"], c["args"]) for c in pass_standin.calls(log) if c["module"] in ENTRIES]
    alone = {SHORT[k] for k in ("arb", "asm", "goal")}
    assert [m for m, _ in got] == [e for e in ENTRIES]
    for module, args in got:
        branch = ["--default-branch", "master"] if module == SHORT["close"] else []
        assert args == ([REPO] if module in alone else [REPO, "--facts", str(facts), *branch])


# --- SCAN-LANE-WALK: which list reads of a pass reach `gh` (every stage but the walk a stand-in, the transport as it is) ---

LR_QUESTION = "Does a pass send a list read twice?"
LR_NAMES, LR_CASES = params(TABLES, LR_QUESTION)
_OPEN_PRS = ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100", "--json"]
LR_READS = {
    "I": ["issue", "list", "--repo", REPO, "--state", "open", "--limit", "200", "--json", "number"],
    "P": [*_OPEN_PRS, "number"],
    "P2": [*_OPEN_PRS, "number,title"],
    "V": ["api", f"repos/{REPO}/issues/{HOLDER}"],
}
LR_STAGES = {
    "ownership entry": "scan_island.scan",
    "queued clause": SHORT["queued"],
    "structural hold": HOLD_MODULES[0],
    "arbitrate entry": SHORT["arb"],
    "assembly entry": SHORT["asm"],
    "changes-requested entry": SHORT["cr"],
    "tick": TICK,
    "marker stage": MARKER,
    "`c4c5-redispatch` entry": SHORT["c4"],
}
RECORDING_GH = """import json, os, sys
with open(os.environ["RECORDING_GH_LOG"], "a+", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
    f.seek(0)
    k = len(f.readlines())
if str(k) == os.environ.get("RECORDING_GH_FAILS"):
    sys.exit(1)
sys.stdout.write(f"A{k}")
"""


def lr_read(cell: str) -> tuple[str, list[str], bool, bool]:
    """A `first read` / `second read` cell: the stage's module, the read, whether it fails, whether the stage runs alone."""
    m = re.fullmatch(r"(.+?)(, run alone(?: again)?)?: `(\w+)`(, which fails)?", cell)
    assert m, cell
    return LR_STAGES[m[1]], LR_READS[m[3]], bool(m[4]), bool(m[2])


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(",".join(LR_NAMES), [c.values for c in LR_CASES], ids=[c.id for c in LR_CASES])
def test_a_pass_sends_a_list_read(tmp_path, world, first_read, second_read, expected_second_sent, expected_second_answer):
    assert world == "stand-in"
    one, two = lr_read(first_read), lr_read(second_read)
    spec: dict = {m: {"reads": []} for m, *_ in (one, two)}
    for module, read, *_ in (one,) if one[3] else (one, two):  # run alone, each of the two runs makes the one read
        spec[module]["reads"].append(read)
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(f"#!{sys.executable}\n{RECORDING_GH}")
    (tmp_path / "bin" / "gh").chmod(0o755)
    (tmp_path / "facts.json").write_text(json.dumps(GOOD))
    log, sent = tmp_path / "calls.jsonl", tmp_path / "gh.jsonl"
    env = {
        **{k: v for k, v in os.environ.items() if k not in (*ENV_OFF, gh.KEPT)},
        **files(tmp_path),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": pass_standin.path_of(EVERY_STAGE),
        "STANDIN_SPEC": str(tmp_path / "spec.json"),
        "STANDIN_LOG": str(log),
        "RECORDING_GH_LOG": str(sent),
        "RECORDING_GH_FAILS": "1" if one[2] else "",
    }
    facts = ["--facts", str(tmp_path / "facts.json")]
    if one[3]:
        argvs = [[sys.executable, "-m", module, REPO, *facts] for module, *_ in (one, two)]
    else:
        argvs = [[sys.executable, "-m", "scan_island.scan.run", REPO, "--default-branch", "master", *facts]]
    for argv in argvs:
        r = subprocess.run(argv, env=env, input="", capture_output=True, text=True, check=False)
        assert r.returncode == 0, r.stderr
    answers = [a for c in pass_standin.calls(log) for a in c.get("answers", [])]
    got = [json.loads(x) for x in sent.read_text("utf-8").splitlines()]
    assert got == [one[1], two[1]][: 2 if expected_second_sent == "yes" else 1]
    assert len(answers) == 2
    assert answers[1] == expected_second_answer.strip("`")
