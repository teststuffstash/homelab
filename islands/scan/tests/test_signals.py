"""The signals contract (specs/signals.md): the phase marker and the board push, rows read from the page over `push-scan`.

Each row of `What does a phase transition push?` (SCAN-SIGNAL-PHASE) and `What reaches the board?`
(SCAN-SIGNAL-CLASS) is one case: the description cell is the case id, every other header cell a parameter
(tests/page.py). The component runs as a process through `PushWorld.run` against the island's fake pushgateway;
the cells are decoded here, against the legends of the page. The rows of `When does AgentCoordinateScanWedged fire?` are not cases here: the alert rule's promtool fixture proves them.
"""

from __future__ import annotations

import re
import sys
import time

import pytest

from .page import params, tables, ticks
from .push_world import PushWorld, _rec
from .rules import SPECS, rule
from .world import WORLDS

PAGE = SPECS / "signals.md"
TABLES = tables(PAGE)
METRICS = WORLDS / "push-scan" / "metrics.txt"
NS, POD = "platform-agents", "coordinate-perstack-7g2tl"
PHASE_PATH = f"/metrics/job/agent_scan_phase/namespace/{NS}"
BOARD_PATH = f"/metrics/job/agent_board/namespace/{NS}"
PHASE = [sys.executable, "-m", "scan_island.signals", "phase"]
BOARD = [sys.executable, "-m", "scan_island.signals", "board"]
SINCE = "agent_item_class_since_timestamp_seconds"
FIVE = ("repo", "item", "class", "who", "base")


def samples(body: str) -> list[tuple[str, dict[str, str], str]]:
    out = []
    for ln in body.splitlines():
        s = _rec.parse_sample(ln)
        if s is not None:
            out.append(s)
    return out


def sample_labels(ln: str) -> tuple[str, dict[str, str], str]:
    m = re.fullmatch(r"([a-z_]+)\{(.*)\} (\S+)", ln)
    assert m, ln
    return m.group(1), dict(re.findall(r'(\w+)="([^"]*)"', m.group(2))), m.group(3)


def gateway_world(cell: str) -> tuple[PushWorld, dict[str, str]]:
    """The `gateway` cell: the world, with its fault, and the env it adds."""
    w, env = PushWorld("push-scan"), {}
    if "set and empty" in cell:
        env["AGENT_PUSHGATEWAY_URL"] = ""
    elif "push is answered 503" in cell:
        w.fault("push", "status", status=503)
    elif "push's connection is closed" in cell:
        w.fault("push", "fail")
    elif "`GET /metrics` is answered 500" in cell:
        w.fault("metrics.txt", "status", status=500)
    else:
        assert cell.startswith("answers"), cell
    return w, env


def stderr_lines(run) -> int:
    return len(run.stderr.splitlines())


PHASE_ARGS, PHASE_ROWS = params(TABLES, "What does a phase transition push?")


@rule("SCAN-SIGNAL-PHASE")
@pytest.mark.parametrize(PHASE_ARGS, PHASE_ROWS)
def test_phase_transition(
    world, phase, pod, gateway, expected_request, expected_in_deterministic, expected_stderr_lines, expected_exit
):
    assert world == "push-scan"
    w, env = gateway_world(gateway)
    env |= {"SCAN_PHASE_NS": NS, "SCAN_PHASE_POD": "", "HOSTNAME": ""}
    name = None
    if pod != "none":
        [(name, _, value)] = [t.partition("=") for t in ticks(pod)]
        env[name] = value
    start = int(time.time())
    run = w.run([*PHASE, ticks(phase)[0]], env=env)
    end = int(time.time()) + 1
    if expected_request == "none":
        assert run.calls == []
        assert expected_in_deterministic == "not pushed"
    else:
        [call] = run.calls
        assert f"{call['method']} {call['path']}" == ticks(expected_request)[0]
        assert call["body"].endswith("\n")
        body = samples(call["body"])
        det = [v for n, lab, v in body if n == "agent_scan_in_deterministic" and lab == {"pod": value}]
        assert det == [expected_in_deterministic]
        [ts] = [v for n, lab, v in body if n == "agent_scan_phase_start_timestamp" and lab == {"pod": value}]
        assert re.fullmatch(r"\d+", ts) and start <= int(ts) <= end
    assert stderr_lines(run) == int(expected_stderr_lines)
    assert run.rc == int(expected_exit)


BOARD_ARGS, BOARD_ROWS = params(TABLES, "What reaches the board?")
BOARD_POST = ("POST", BOARD_PATH)


def recorded_labels(item: str) -> dict[str, str]:
    [labels] = [lab for n, lab, _ in samples(METRICS.read_text()) if n == SINCE and lab["item"] == item]
    return labels


def decode_lines(cell: str) -> list[str]:
    if cell == "none":
        return []
    return [ticks(seg)[0] if "`" in seg else "" for seg in (s.strip() for s in cell.split(";"))]


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(BOARD_ARGS, BOARD_ROWS)
def test_board(
    world,
    class_rows,
    previous_state,
    gateway,
    expected_requests,
    expected_items_in_the_post,
    expected_since,
    expected_stderr_lines,
    expected_exit,
):
    assert world == "push-scan"
    w, env = gateway_world(gateway)
    env |= {"SCAN_PHASE_NS": NS, "SCAN_PHASE_POD": POD}
    if "`SCAN_PHASE_POD` and `HOSTNAME` empty" in gateway:
        env |= {"SCAN_PHASE_POD": "", "HOSTNAME": ""}
    assert previous_state in ("as recorded", "not read") or previous_state.startswith("the since sample of")
    if previous_state.startswith("the since sample of"):
        item, value = ticks(previous_state)
        w.set(SINCE, recorded_labels(item), value)
    lines = decode_lines(class_rows)
    text = "".join(ln + "\n" for ln in lines)
    start = int(time.time())
    run = w.run(BOARD, env=env, input=text)
    end = int(time.time()) + 1

    expected_calls = [("GET", "/metrics") if t == "GET" else BOARD_POST for t in re.findall(r"GET|POST", expected_requests)]
    assert [(c["method"], c["path"]) for c in run.calls] == expected_calls
    posts = [c for c in run.calls if c["method"] == "POST"]
    if expected_items_in_the_post == "no POST":
        assert posts == [] and expected_since == "no POST"
    else:
        [post] = posts
        assert post["body"].endswith("\n")
        rows = [tuple(f[:5]) for f in (ln.split(" ") for ln in lines) if len(f) >= 5]
        body = samples(post["body"])
        assert {n for n, _, _ in body} == {"agent_item_class", SINCE}
        classes = [lab for n, lab, v in body if n == "agent_item_class" and v == "1"]
        items = [lab["item"] for lab in classes]
        assert items == ticks(expected_items_in_the_post)
        for lab in classes:
            assert {k for k in lab} == set(FIVE)
        assert [tuple(lab[k] for k in FIVE) for lab in classes] == [r for r in rows if r[1] in items]
        sinces = [(lab, v) for n, lab, v in body if n == SINCE]
        assert [lab for lab, _ in sinces] == classes
        for (_, got), want in zip(sinces, [s.strip() for s in expected_since.split(";")], strict=True):
            if ticks(want)[0] == "now":
                assert re.fullmatch(r"\d+", got) and start <= int(got) <= end
            else:
                assert got == ticks(want)[0]
    assert stderr_lines(run) == int(expected_stderr_lines)
    assert run.rc == int(expected_exit)


def test_every_metric_name_is_preceded_by_its_type_and_the_help_text_of_the_world():
    """Unlabelled: the page states it, marked unverified."""
    world_help = dict(re.findall(r"^# HELP (\S+) (.*)$", METRICS.read_text(), re.MULTILINE))
    env = {"SCAN_PHASE_NS": NS, "SCAN_PHASE_POD": POD}
    bodies = [
        PushWorld("push-scan").run([*PHASE, "dispatch"], env=env).calls[0]["body"],
        PushWorld("push-scan").run(BOARD, env=env, input="homelab issue-4242 queued-ready machine master\n").calls[-1]["body"],
    ]
    names = {"agent_scan_in_deterministic", "agent_scan_phase_start_timestamp", "agent_item_class", SINCE}
    seen = set()
    for body in bodies:
        lines = body.splitlines()
        for name in {n for n, _, _ in samples(body)}:
            first = next(i for i, ln in enumerate(lines) if ln.startswith(name + "{"))
            assert f"# TYPE {name} gauge" in lines[:first]
            assert f"# HELP {name} {world_help[name]}" in lines[:first]
            seen.add(name)
    assert seen == names
