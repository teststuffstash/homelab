"""SCAN-WAKE-FASTPATH (specs/scan-decision.md), over the recorded worlds `pr-board`, `kube-workers` and `kube-sessions`.

One case per row of `#### When does a unit ring dispatch without the full scan?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3557's recorded answers
with the row's cells applied as value overrides, the worker App as its author unless the row says otherwise. The tests
without a row (the four doubts the page marks unverified) carry no `rule()` label.
"""

from __future__ import annotations

import json
import sys

import pytest

from .kube_world import KubeWorld
from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import WORLDS, World

QUESTION = "When does a unit ring dispatch without the full scan?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
OWNER = "teststuffstash"
REPO = f"{OWNER}/homelab"
MODULE = "scan_island.scan.wake.fast_path"
LIST = "pr-list.json"
PULL = "api.pulls.3557.json"
SOURCE = "api.issues.3491.json"
COMMENTS = "api.issues.3557.comments@per_page=100.json"
OTHER_COMMENTS = "api.issues.3147.comments@per_page=100.json"
WORKERS = "get.pods.homelab.agent-session.json"
SESSIONS = "get.pods.platform-agents.agent-coordinator.live.json"
WORKER = "app/homelab-agents-1234"
UNIT = "changes-requested|homelab|pr-3557"
BASE = "goal/3490-scan-island-worlds"


def index(w: World, number: int = 3557) -> int:
    board = json.loads((WORLDS / "pr-board" / LIST).read_text("utf-8"))
    return next(i for i, pr in enumerate(board) if pr["number"] == number)


def worlds(author: str = WORKER) -> tuple[World, KubeWorld, KubeWorld]:
    g, w, k = World("pr-board"), KubeWorld("kube-workers"), KubeWorld("kube-sessions")
    if author != "recorded":
        g.set(LIST, (index(g), "author", "login"), author)
    return g, w, k


def labelled(g: World, *names: str) -> None:
    first = g.get(LIST, (index(g), "labels", 0))
    g.set(LIST, (index(g), "labels"), [{**first, "name": n} for n in names])


def run(g: World, w: KubeWorld, k: KubeWorld, unit: str = UNIT, env: dict[str, str] | None = None):
    return w.run([sys.executable, "-m", MODULE, OWNER, unit], env={"REPO_MAX_WIP": "", **(env or {})}, gh=g, kube=k)


def state(unit_ring_state: str) -> tuple[World, KubeWorld, KubeWorld, str, dict[str, str]]:
    """The worlds, the unit and the env of a row's `unit ring state` cell."""
    t = ticks(unit_ring_state)
    clause = t[0]
    g, w, k = worlds("recorded" if "`RasmusSoot`" in unit_ring_state else WORKER)
    env: dict[str, str] = {}
    if "with head" in unit_ring_state:
        g.set(LIST, (index(g), "headRefName"), t[1])
    if "labelled" in unit_ring_state:
        labelled(g, t[-1])
    if "a `coordinator-homelab-pr-3557` pod Running" in unit_ring_state:
        k.set(SESSIONS, ("items", 0, "metadata", "name"), "coordinator-homelab-pr-3557")
    if "the session-pod probe fails" in unit_ring_state:
        k.fault(SESSIONS, "fail")
    if "`REPO_MAX_WIP` set to " in unit_ring_state:
        env["REPO_MAX_WIP"] = unit_ring_state.split("`REPO_MAX_WIP` set to ")[1].split(" ")[0].rstrip(";")
    if "a copy of it named" in unit_ring_state:
        name = ticks(unit_ring_state.split("a copy of it named")[1])[0]
        w.add(WORKERS, ("items",), copy_of=0, changes={("metadata", "name"): name})
    if "blocked-on: human" in unit_ring_state:
        g.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes={("body",): "blocked-on: human"})
    return g, w, k, f"{clause}|homelab|pr-3557", env


@rule("SCAN-WAKE-FASTPATH")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_unit_ring(world, unit_ring_state, expected_expect):
    if world == "—":
        assert unit_ring_state == "`changes-requested|homelab` (no item)"
        g, w, k = worlds()
        unit = ticks(unit_ring_state)[0]
        env: dict[str, str] = {}
    else:
        assert world == "pr-board, kube-workers, kube-sessions"
        g, w, k, unit, env = state(unit_ring_state)
    r = run(g, w, k, unit, env)
    line = ticks(expected_expect)[0]
    assert r.rc == 0, r.stdout + r.stderr
    assert r.stdout == line + "\n"
    if "no full scan" in expected_expect:
        assert [a[:2] for a in r.gh_run.argvs].count(["pr", "list"]) == 1  # type: ignore[attr-defined]
    if world == "—":
        assert r.calls == [] and r.gh_run.calls == []  # type: ignore[attr-defined]


def test_the_dispatch_reads_the_list_the_pods_the_pull_the_source_issue_and_the_comments():
    g, w, k = worlds()
    r = run(g, w, k)
    assert r.stdout == f"spawn {UNIT} {BASE}\n"
    heads = [" ".join(a) for a in r.gh_run.argvs]  # type: ignore[attr-defined]
    assert heads[0].startswith(f"pr list --repo {REPO} --state open --limit 100 --json ")
    assert heads[1:] == [f"api repos/{REPO}/pulls/3557", f"api repos/{REPO}/issues/3491", f"api repos/{REPO}/issues/3557/comments?per_page=100"]
    assert len(r.argvs) == 2  # the two pod reads


# ── the doubts the page marks unverified: no row, no rule label ─────────────────────────────────────────────────


def test_not_open_falls_through():
    g, w, k = worlds()
    r = run(g, w, k, "changes-requested|homelab|pr-1")
    assert r.stdout == f"report fast-path-fallthrough {REPO}#1 not-open\n"


def test_verdict_moved_falls_through():
    g, w, k = worlds()
    g.set(LIST, (index(g), "reviewDecision"), "APPROVED")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 verdict-moved\n"


def test_a_failed_open_list_falls_through_with_probe_failed():
    g, w, k = worlds()
    g.fault(LIST, "fail")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 probe-failed\n"


def test_a_failed_worker_pod_probe_falls_through_with_probe_failed():
    g, w, k = worlds()
    w.fault(WORKERS, "fail")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 probe-failed\n"


def test_a_failed_pull_read_falls_through_with_probe_failed():
    g, w, k = worlds()
    g.fault(PULL, "fail")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 probe-failed\n"


def test_source_blocked_falls_through():
    g, w, k = worlds()
    g.set(SOURCE, ("state",), "open")
    first = g.get(SOURCE, ("labels", 0))
    g.set(SOURCE, ("labels",), [{**first, "name": "agent/blocked"}])
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 source-blocked\n"


def test_a_worker_pod_riding_the_source_issue_falls_through_with_source_busy():
    g, w, k = worlds()
    w.set(WORKERS, ("items", 0, "metadata", "name"), "agent-homelab-issue-3491-r1")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 source-busy\n"


def test_a_session_pod_riding_the_source_issue_falls_through_with_source_busy():
    g, w, k = worlds()
    k.set(SESSIONS, ("items", 0, "metadata", "name"), "coordinator-homelab-issue-3491")
    assert run(g, w, k).stdout == f"report fast-path-fallthrough {REPO}#3557 source-busy\n"


def test_a_non_pull_item_of_the_whitelisted_clause_is_malformed():
    g, w, k = worlds()
    assert run(g, w, k, "changes-requested|homelab|issue-3557").stdout == "report fast-path-fallthrough - malformed\n"
