"""The review reflex's run (specs/review-reflex.md SCAN-REFLEX-RUN, goal #4140), over `pr-board` and `kube-reviewers`.

Every row of `#### Which repos does a run gate, and what does it start?` is one `rule()` case: the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py) decoded here into value overrides on the recorded
worlds. `python3 -m scan_island.review_tick` runs as a process against the island's fake `gh` and fake `kubectl`; a stand-in
`bash` first on PATH records the arguments of the three helper scripts of the module's own checkout
(`agents/slo-teeth.sh`, `agents/reviewer-optout.sh`, `agents/reviewer-session.sh`) and answers for them, as
tests/test_switch.py does for the entry points. The case asserts the `kubectl` calls the fake records, the launcher's
arguments in start order, and the exit code.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import allure
import pytest

from .kube_world import KubeWorld
from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule
from .test_review_reflex import ITEMS, LIST, Board, last_edited
from .test_review_reflex import open_prs as decode_open_prs

COMPONENT = [sys.executable, "-m", "scan_island.review_tick"]
QUESTION = "Which repos does a run gate, and what does it start?"
TABLES = tables(SPECS / "review-reflex.md")
NAMES, PARAMS = params(TABLES, QUESTION)
ROOT = ISLAND.parent.parent
KUBE = "kube-reviewers"
NS = "platform-agents"
SELECTOR = "app=agent-reviewer"
LIVE_FILE = KubeWorld(KUBE).provenance["reads"][0]["file"]
STAND_IN = """#!/bin/sh
script="$1"; shift
case "$(basename "$script")" in
  slo-teeth.sh) echo "slo-teeth $script $*" >> "$LOG"; cat "$KEPT_SLO" ;;
  reviewer-optout.sh) echo "optout $script $*" >> "$LOG"; cat "$KEPT_OPTOUT" ;;
  reviewer-session.sh) echo "start $script $*" >> "$LOG"; sleep 0.4; echo "end $script $*" >> "$LOG"; exit "$LAUNCHER_EXIT" ;;
  *) echo "unexpected $script $*" >> "$LOG"; exit 99 ;;
esac
"""


def write_stacks(cell: str, tmp: Path) -> Path:
    """`platform` → `homelab`, `agent-runtime`; `sleep` → `sleep-tracking` — each stack optionally (`graduated: true|false`)."""
    stacks = []
    for part in cell.split("; "):
        m = re.fullmatch(r"`([\w-]+)`(?: \(`graduated: (true|false)`\))? → (.+)", part)
        if not m:
            raise ValueError(f"stacks-file cell {part!r}: no decoder")
        stack = {"name": m[1], "repos": ticks(m[3])}
        if m[2]:
            stack["graduated"] = m[2] == "true"
        stacks.append(stack)
    path = tmp / "stacks.json"
    path.write_text(json.dumps({"stacks": stacks}))
    return path


def kept_cell(cell: str) -> tuple[list[str] | None, list[str] | None]:
    """`<slo-teeth's repos> / <optout's repos>`: `—` = not called, `none` = prints nothing."""
    slo, optout = cell.split(" / ")

    def one(c: str) -> list[str] | None:
        return None if c == "—" else ([] if c == "none" else ticks(c))

    return one(slo), one(optout)


def live_pods(kube: KubeWorld, board: Board, cell: str) -> None:
    if cell == "—":
        kube.set(LIVE_FILE, ("items",), [])
        return
    m = re.fullmatch(r"`project=([\w-]+)`, `pr=(\d+)`", cell)
    if not m:
        raise ValueError(f"live-pods cell {cell!r}: no decoder")
    kube.set(LIVE_FILE, ("items", 0, "metadata", "labels", "project"), m[1])
    kube.set(LIVE_FILE, ("items", 0, "metadata", "labels", "pr"), str(board.n(f"#{m[2]}")))


def open_cell(board: Board, cell: str) -> None:
    """`open_prs` of tests/test_review_reflex.py, plus `, head `<ref>`` and a default head `fix/y`."""
    if cell == "—":
        return
    heads: dict[str, str] = {}
    parts = []
    for part in cell.split("; "):
        m = re.fullmatch(r"(`#\d+`) → (\S+?)(?:, head `([\w/.-]+)`)?", part)
        if not m:
            raise ValueError(f"open-PRs cell {part!r}: no decoder")
        heads[m[1].strip("`")] = m[3] or "fix/y"
        parts.append(f"{m[1]} → {m[2]}")
    decode_open_prs(board, "; ".join(parts))
    for page_n, head in heads.items():
        board.set(page_n, "headRefName", head)


def events(log: Path) -> list[tuple[str, str]]:
    """(`start`|`end`, arguments after the launcher's path) per launcher event, in the order recorded."""
    out = []
    for line in log.read_text().splitlines() if log.exists() else []:
        kind, _, rest = line.partition(" ")
        if kind in ("start", "end"):
            script, _, args = rest.partition(" ")
            assert script == str(ROOT / "agents" / "reviewer-session.sh"), script
            out.append((kind, args))
    return out


@rule("SCAN-REFLEX-RUN")
@allure.feature("review reflex")
@pytest.mark.parametrize(NAMES, PARAMS)
def test_which_repos_does_a_run_gate_and_what_does_it_start(
    tmp_path, monkeypatch, world, scan_stack, agent_repos, stacks_file, kept, review_concurrency, live_reviewer_pods, open_prs, fault,
    expected_slo_teeth_argv, expected_kube_calls, expected_launches, expected_exit,
) -> None:
    with allure.step(f"given {world} with stack {scan_stack}, stacks file {stacks_file}, kept {kept}, live pods {live_reviewer_pods}, open PRs {open_prs}; fault {fault}"):
        assert world == "`pr-board`; `kube-reviewers`; `stand-in`"
        b = Board()
        open_cell(b, open_prs)
        kube = KubeWorld(KUBE)
        live_pods(kube, b, live_reviewer_pods)
        slo, optout = kept_cell(kept)
        launcher_exit = "0"
        if fault == "the live read exits 1":
            kube.fault(LIVE_FILE, "fail")
        elif fault == "the launcher exits 3":
            launcher_exit = "3"
        elif fault == "the `gh pr list` call exits 1":
            b.w.fault(LIST, "fail")
        else:
            assert fault == "—", fault
        stand_in = tmp_path / "standin"
        stand_in.mkdir()
        (stand_in / "bash").write_text(STAND_IN)
        (stand_in / "bash").chmod(0o755)
        log = tmp_path / "helpers.log"
        for name, repos in (("slo", slo), ("optout", optout)):
            (tmp_path / f"kept-{name}").write_text("".join(f"{r}\n" for r in repos or []))
        env = {
            "PATH": f"{stand_in}{os.pathsep}{os.environ['PATH']}",
            "LOG": str(log), "KEPT_SLO": str(tmp_path / "kept-slo"), "KEPT_OPTOUT": str(tmp_path / "kept-optout"),
            "LAUNCHER_EXIT": launcher_exit,
            "SCAN_ISLAND_STACKS_FILE": str(write_stacks(stacks_file, tmp_path)),
        }
        for var in ("SCAN_STACK", "AGENT_REPOS", "REVIEWER_NS", "REVIEW_CONCURRENCY", "ORG"):
            monkeypatch.delenv(var, raising=False)
        if scan_stack != "unset":
            env["SCAN_STACK"] = ticks(scan_stack)[0]
        if agent_repos != "—":
            env["AGENT_REPOS"] = ticks(agent_repos)[0]
        if review_concurrency != "—":
            env["REVIEW_CONCURRENCY"] = review_concurrency
        for n in ITEMS:  # a recorded pull request the row does not name answers the last-edited read null
            if n not in b.alias.values():
                b.w.set(last_edited(n), ("data", "repository", "pullRequest", "lastEditedAt"), None)
    with allure.step("when the run executes"):
        run = kube.run(COMPONENT, env=env, gh=b.w)
    with allure.step(f"then the gate is called as `{expected_slo_teeth_argv}`, the kube calls are {expected_kube_calls}, the launches are {expected_launches}, the exit is {expected_exit}"):
        lines = log.read_text().splitlines() if log.exists() else []
        slo_lines = [x for x in lines if x.startswith("slo-teeth ")]
        teeth = f"slo-teeth {ROOT / 'agents' / 'slo-teeth.sh'}"
        assert slo_lines == ([] if expected_slo_teeth_argv == "none" else [f"{teeth} {ticks(expected_slo_teeth_argv)[0]}"]), lines
        optouts = [x for x in lines if x.startswith("optout ")]
        assert len(optouts) == (0 if optout is None else 1), lines
        if optouts:
            assert optouts[0].startswith(f"optout {ROOT / 'agents' / 'reviewer-optout.sh'} --filter "), optouts
            assert optouts[0].split("--filter ", 1)[1].split() == (slo or []), optouts
        if expected_kube_calls == "none":
            assert run.calls == [], run.calls
        else:
            assert expected_kube_calls == "`reap, live`"
            reap = ["-n", NS, "delete", "pod", "-l", SELECTOR, "--field-selector", "status.phase==X", "--ignore-not-found"]
            assert [c["argv"] for c in run.calls] == [
                [*reap[:7], "status.phase==Succeeded", reap[8]],
                [*reap[:7], "status.phase==Failed", reap[8]],
                ["-n", NS, "get", "pods", "-l", SELECTOR, "--field-selector=status.phase!=Succeeded,status.phase!=Failed", "-o", "json"],
            ], run.calls
            assert [c.get("op") for c in run.calls[:2]] == ["reap-finished"] * 2
        started = [a for k, a in events(log) if k == "start"]
        wanted = [] if expected_launches == "none" else ticks(expected_launches)
        wanted = [re.sub(r"^(\S+) (\d+)", lambda m: f"{m[1]} {b.n('#' + m[2])}", w) for w in wanted]
        assert started == wanted, (started, run.stderr)
        cap = int(review_concurrency) if review_concurrency != "—" else 2
        running = peak = 0
        for kind, _ in events(log):
            running += 1 if kind == "start" else -1
            peak = max(peak, running)
        assert peak <= cap, events(log)
        if "started after the first exited" in expected_launches:
            order = events(log)
            assert order.index(("end", wanted[0])) < order.index(("start", wanted[1])), order
        assert run.rc == int(expected_exit), run.stderr


def test_the_run_table_is_held_by_the_parameter_names_of_this_file():
    assert NAMES == [
        "world", "scan_stack", "agent_repos", "stacks_file", "kept", "review_concurrency", "live_reviewer_pods", "open_prs", "fault",
        "expected_slo_teeth_argv", "expected_kube_calls", "expected_launches", "expected_exit",
    ]
