"""SCAN-HOLD-TRANSIENT, the facts file's writer (specs/scan-decision.md), over the recorded worlds `kube-workers` + `kube-sessions`.

One case per row of `What does the facts file hold?`; the description cell is the case id verbatim, every other
header cell a parameter read through tests/page.py and decoded here.
"""

from __future__ import annotations

import json
import sys

import pytest

from .kube_world import KubeWorld
from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import UnrecordedCall

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "What does the facts file hold?"
MODULE = "scan_island.scan.facts"
REPO = "teststuffstash/homelab"
NAMES, CASES = params(TABLES, QUESTION)
WORKERS = "get.pods.homelab.agent-session.json"
SESSIONS = "get.pods.platform-agents.agent-coordinator.live.json"
READS = {"the worker pod read": WORKERS, "the session pod read": SESSIONS}


def worlds() -> tuple[KubeWorld, KubeWorld]:
    return KubeWorld("kube-workers"), KubeWorld("kube-sessions")


def plus(w: KubeWorld, file: str, cell: str) -> None:
    """`as recorded` is the world's answer; `..., plus <name> <phase>` adds one pod."""
    if "plus" not in cell:
        return
    name, phase = ticks(cell.split("plus", 1)[1])
    w.add(file, ("items",), copy_of=0, changes={("metadata", "name"): name, ("status", "phase"): phase})


def run(w: KubeWorld, k: KubeWorld, repo: str = REPO):
    return w.run([sys.executable, "-m", MODULE, repo], kube=k)


def numbers(cell: str) -> list[int]:
    return [] if cell == "empty" else [int(x) for x in cell.split(",")]


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_facts(world, worker_pods, session_pods, fault, expected_live_workers, expected_session_pods, expected_live_worker_pods, expected_pr_session_pods, expected_exit):
    assert world == "kube-workers + kube-sessions"
    w, k = worlds()
    plus(w, WORKERS, worker_pods)
    plus(k, SESSIONS, session_pods)
    if fault != "none":
        (w if READS[fault] == WORKERS else k).fault(READS[fault], "fail")
    r = run(w, k)
    assert r.rc == int(expected_exit)
    if expected_live_workers == "unreadable":
        assert r.stdout == ""
        assert r.stderr.strip().startswith("UNREADABLE: ")
        assert len(r.stderr.strip().splitlines()) == 1
        return
    assert json.loads(r.stdout) == {
        "live_workers": numbers(expected_live_workers),
        "session_pods": numbers(expected_session_pods),
        "live_worker_pods": int(expected_live_worker_pods),
        "pr_session_pods": numbers(expected_pr_session_pods),
    }


def test_unmatched_worker_pod_counts_in_pods_only():  # unverified, no row
    w, k = worlds()
    plus(w, WORKERS, "plus `agent-homelab-something-else` `Running`")
    out = json.loads(run(w, k).stdout)
    assert out["live_workers"] == [3461, 3888]
    assert out["live_worker_pods"] == 3


@pytest.mark.parametrize("file", [WORKERS, SESSIONS])
def test_non_json_answer_exits_4(file):  # unverified, no row
    w, k = worlds()
    (w if file == WORKERS else k).fault(file, "non-json")
    r = run(w, k)
    assert (r.rc, r.stdout) == (4, "")
    assert r.stderr.startswith("UNREADABLE: ")


def test_output_passes_read_facts(tmp_path):  # unverified, no row
    from scan_island.scan.__main__ import read_facts

    r = run(*worlds())
    path = tmp_path / "facts.json"
    path.write_text(r.stdout)
    assert read_facts(str(path))["live_workers"] == [3461, 3888]


def test_output_satisfies_the_schema():  # unverified, no row
    import jsonschema

    props = json.loads((SPECS / "scan-decision.schema.json").read_text("utf-8"))["properties"]
    jsonschema.validate(json.loads(run(*worlds()).stdout), props["facts_file"])


def test_the_session_read_goes_to_the_stack_s_own_namespace():  # no row: no world holds another stack's sessions
    w, k = worlds()
    with pytest.raises(UnrecordedCall, match=r"kubectl -n circles-agents get pods -l app=agent-coordinator "):
        w.run([sys.executable, "-m", MODULE, REPO], kube=k, env={"LOOP_NS": "circles-agents"})
    r = w.run([sys.executable, "-m", MODULE, REPO], kube=k, env={"LOOP_NS": ""})
    assert r.rc == 0
