"""The signals contract (specs/signals.md): the phase marker and the board push, rows read from the page over `push-scan`.

Each row of `What does a phase transition push?` (SCAN-SIGNAL-PHASE) and `What reaches the board?`
(SCAN-SIGNAL-CLASS) is one case: the description cell is the case id, every other header cell a parameter
(tests/page.py). The component runs as a process through `PushWorld.run` against the island's fake pushgateway;
the cells are decoded here, against the legends of the page. The rows of `When does AgentCoordinateScanWedged fire?` are not cases here: the alert rule's promtool fixture proves them.
"""

from __future__ import annotations

import json
import math
import re
import sys
import time

import pytest

from scan_island import signals

from .kube_world import KubeWorld
from .page import params, table, tables, ticks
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
    world,
    phase,
    pod,
    gateway,
    expected_request,
    expected_in_deterministic,
    expected_stderr_lines,
    expected_exit,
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

    expected_calls = [
        ("GET", "/metrics") if t == "GET" else BOARD_POST for t in re.findall(r"GET|POST", expected_requests)
    ]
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


EMPTY_ARGS, EMPTY_ROWS = params(TABLES, "What does a pass with no row push?")


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(EMPTY_ARGS, EMPTY_ROWS)
def test_board_no_row(
    world,
    class_rows,
    argument,
    gateway,
    expected_requests,
    expected_put_body,
    expected_stderr_lines,
    expected_exit,
):
    assert world == "push-scan"
    w, env = gateway_world(gateway)
    env |= {"SCAN_PHASE_NS": NS, "SCAN_PHASE_POD": POD}
    if "`SCAN_PHASE_POD` and `HOSTNAME` empty" in gateway:
        env |= {"SCAN_PHASE_POD": "", "HOSTNAME": ""}
    lines = decode_lines(class_rows)
    text = "".join(ln + "\n" for ln in lines)
    args = [] if argument == "none" else ticks(argument)
    run = w.run([*BOARD, *args], env=env, input=text)
    expected_calls = [
        ("GET", "/metrics") if t == "GET" else (t, BOARD_PATH) for t in re.findall(r"GET|POST|PUT", expected_requests)
    ]
    assert [(c["method"], c["path"]) for c in run.calls] == expected_calls
    puts = [c for c in run.calls if c["method"] == "PUT"]
    if expected_put_body == "no PUT":
        assert puts == []
    else:
        assert expected_put_body == "empty"
        [put] = puts
        assert put["body"] == ""
    assert stderr_lines(run) == int(expected_stderr_lines)
    assert run.rc == int(expected_exit)


def test_every_metric_name_is_preceded_by_its_type_and_the_help_text_of_the_world():
    """Unlabelled: the page states it, marked unverified."""
    world_help = dict(re.findall(r"^# HELP (\S+) (.*)$", METRICS.read_text(), re.MULTILINE))
    env = {"SCAN_PHASE_NS": NS, "SCAN_PHASE_POD": POD}
    bodies = [
        PushWorld("push-scan").run([*PHASE, "dispatch"], env=env).calls[0]["body"],
        PushWorld("push-scan")
        .run(BOARD, env=env, input="homelab issue-4242 queued-ready machine master\n")
        .calls[-1]["body"],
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


# ── SCAN-SIGNAL-DISPATCH: the entry over `kube-workflows` and `push-scan` ──────────────────────────────

DISPATCH = [sys.executable, "-m", "scan_island.signals", "dispatch"]
WF_FILE = "get.workflows.platform-agents.json"
CRON_LABEL = "workflows.argoproj.io/cron-workflow"
PHASE_SECONDS = "agent_dispatch_phase_seconds"
DISPATCH_GROUP = "/metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan"
WAKE_STAMPS = ("agent_dispatch_edge_woken_timestamp", "agent_dispatch_cron_woken_timestamp")
CLAUSE_STAMP = "agent_dispatch_wake_clause_timestamp"


def workflow_index(name: str) -> int:
    items = json.loads((WORLDS / "kube-workflows" / WF_FILE).read_text("utf-8"))["items"]
    [i] = [i for i, it in enumerate(items) if it["metadata"]["name"] == name]
    return i


@pytest.fixture(autouse=True)
def no_inherited_rings(monkeypatch):
    """`SCAN_RINGS_ABSORBED` is unset unless a case sets it."""
    monkeypatch.delenv("SCAN_RINGS_ABSORBED", raising=False)


def source_parameter_index(item: dict) -> int:
    [i] = [i for i, p in enumerate(item["spec"]["arguments"]["parameters"]) if p["name"] == "source"]
    return i


def change_siblings(kw: KubeWorld, clause: str) -> None:
    """`the phase of …` / `the `source` parameter of …` `<a>` and `<b>` is `<value>`."""
    if clause.startswith("the phase of"):
        first, second, value = ticks(clause)
    else:
        assert clause.startswith("the `source` parameter of"), clause
        _, first, second, value = ticks(clause)
    items = json.loads((WORLDS / "kube-workflows" / WF_FILE).read_text("utf-8"))["items"]
    for name in (first, second):
        i = workflow_index(name)
        if clause.startswith("the phase of"):
            kw.set(WF_FILE, ("items", i, "status", "phase"), value)
        else:
            path = ("spec", "arguments", "parameters", source_parameter_index(items[i]), "value")
            kw.set(WF_FILE, ("items", i, *path), value)


def dispatch_kube(list_cell: str, pod: str) -> KubeWorld:
    kw = KubeWorld("kube-workflows")
    if list_cell.startswith("as recorded, and a copy of"):
        list_cell, _, clause = list_cell.partition("; ")
        if clause:
            change_siblings(kw, clause)
        src, name, label = ticks(list_cell)[0], ticks(list_cell)[1], ticks(list_cell)[3]
        assert ticks(list_cell)[2] == CRON_LABEL and name == pod
        kw.add(
            WF_FILE,
            ("items",),
            copy_of=workflow_index(src),
            changes={("metadata", "name"): name, ("metadata", "labels", CRON_LABEL): label},
        )
    elif list_cell == "the read fails":
        kw.fault(WF_FILE, "fail")
    else:
        assert list_cell == "as recorded"
    return kw


def dispatch_env(url: str, pod: str, janitor: str) -> dict[str, str]:
    return {
        "AGENT_PUSHGATEWAY_URL": url,
        "SCAN_PHASE_NS": "platform-agents",
        "SCAN_PHASE_POD": pod,
        "HOSTNAME": "",
        "SCAN_JANITOR": "" if janitor == "unset" else ticks(janitor)[0],
    }


def dispatch_world(gateway: str) -> PushWorld:
    w = PushWorld("push-scan")
    if gateway.startswith("every push is answered 503"):
        w.fault("push", "status", occurrence=None, status=503)
    else:
        assert gateway in ("answers", "`AGENT_PUSHGATEWAY_URL` set and empty"), gateway
    return w


def sample_values(body: str, name: str, labels: dict[str, str] | None = None) -> list[str]:
    return [v for n, lab, v in samples(body) if n == name and (labels is None or lab == labels)]


def assert_typed_and_helped(body: str) -> None:
    lines = body.splitlines()
    for name in {n for n, _, _ in samples(body)}:
        first = next(i for i, ln in enumerate(lines) if ln.startswith(name))
        assert f"# TYPE {name} gauge" in lines[:first]
        assert any(ln.startswith(f"# HELP {name} ") for ln in lines[:first])


def served_run(
    kw: KubeWorld,
    w: PushWorld,
    argv: list[str],
    pod: str,
    janitor: str = "unset",
    gateway_empty: bool = False,
):
    with w.serve() as served:
        env = dispatch_env("" if gateway_empty else served.url, pod, janitor)
        run = kw.run(argv, env=env)
    return run, served.requests


def decode_request(cell: str) -> str:
    return (
        ticks(cell)[0].replace("…", f"POST {DISPATCH_GROUP}") if cell not in ("none", "no request") else cell
    )


def request_line(call: dict) -> str:
    return f"{call['method']} {call['path']}"


WAKE_ARGS, WAKE_ROWS = params(TABLES, "What does a dispatch push for its wake?")


@rule("SCAN-SIGNAL-DISPATCH")
@pytest.mark.parametrize(WAKE_ARGS, WAKE_ROWS)
def test_dispatch_wake(
    monkeypatch,
    world,
    pod,
    workflow_list,
    scan_start,
    mark,
    scan_janitor,
    scan_rings_absorbed,
    expected_first_request,
    expected_ring_to_scan,
    expected_scan,
    expected_wake_stamp,
    expected_stderr_lines,
    expected_exit,
):
    assert world == "kube-workflows, push-scan"
    pod = ticks(pod)[0]
    if scan_rings_absorbed != "unset":
        monkeypatch.setenv("SCAN_RINGS_ABSORBED", ticks(scan_rings_absorbed)[0])
    argv = [*DISPATCH, "homelab", "--scan-start", scan_start]
    if mark != "none":
        argv += ["--mark", mark]
    start = int(time.time())
    run, requests = served_run(
        dispatch_kube(workflow_list, pod), PushWorld("push-scan"), argv, pod, scan_janitor
    )
    end = int(time.time()) + 1
    [call] = requests
    assert request_line(call) == ticks(expected_first_request)[0]
    assert call["body"].endswith("\n")
    body = call["body"]
    assert {n for n, _, _ in samples(body)} <= {PHASE_SECONDS, *WAKE_STAMPS}
    ring = sample_values(body, PHASE_SECONDS, {"phase": "ring-to-scan"})
    assert ring == ([] if expected_ring_to_scan == "no sample" else [expected_ring_to_scan])
    epoch = int(re.fullmatch(r"now − (\d+)", expected_scan).group(1))
    [scan] = sample_values(body, PHASE_SECONDS, {"phase": "scan"})
    assert re.fullmatch(r"\d+", scan) and start - epoch <= int(scan) <= end - epoch
    stamps = [(n, v) for n, _, v in samples(body) if n in WAKE_STAMPS]
    if expected_wake_stamp == "no sample":
        assert stamps == []
    else:
        [(n, v)] = stamps
        assert n == ticks(expected_wake_stamp)[0]
        assert re.fullmatch(r"\d+", v) and start <= int(v) <= end
    assert_typed_and_helped(body)
    assert stderr_lines(run) == int(expected_stderr_lines)
    assert run.rc == int(expected_exit)


GROUP_ARGS, GROUP_ROWS = params(TABLES, "Which groups does a dispatch push to?")


@rule("SCAN-SIGNAL-DISPATCH")
@pytest.mark.parametrize(GROUP_ARGS, GROUP_ROWS)
def test_dispatch_groups(
    world,
    base,
    clause,
    unit,
    scan_janitor,
    expected_first_request,
    expected_second_request,
    expected_sample_in_the_second_request,
):
    assert world == "kube-workflows, push-scan"
    pod = "coordinate-perstack-bhj9j"
    argv = [*DISPATCH, "homelab", "--scan-start", "1796008446"]
    for flag, cell in (("--base", base), ("--clause", clause), ("--unit", unit)):
        if cell != "none":
            argv += [flag, ticks(cell)[0]]
    start = int(time.time())
    run, requests = served_run(
        dispatch_kube("as recorded", pod), PushWorld("push-scan"), argv, pod, scan_janitor
    )
    end = int(time.time()) + 1
    assert request_line(requests[0]) == decode_request(expected_first_request)
    if expected_second_request == "none":
        assert len(requests) == 1
        assert expected_sample_in_the_second_request == "no request"
    else:
        assert len(requests) == 2
        second = requests[1]
        assert request_line(second) == decode_request(expected_second_request)
        assert second["body"].endswith("\n")
        [(name, labels, value)] = samples(second["body"])
        assert (name, labels) == (ticks(expected_sample_in_the_second_request)[0], {})
        assert name == CLAUSE_STAMP
        assert re.fullmatch(r"\d+", value) and start <= int(value) <= end
        assert_typed_and_helped(second["body"])
    assert stderr_lines(run) == 0
    assert run.rc == 0


FAIL_ARGS, FAIL_ROWS = params(TABLES, "What does a dispatch do when it cannot push?")


@rule("SCAN-SIGNAL-DISPATCH")
@pytest.mark.parametrize(FAIL_ARGS, FAIL_ROWS)
def test_dispatch_cannot_push(
    world,
    project,
    pod,
    gateway,
    clause,
    expected_kubectl_calls,
    expected_requests,
    expected_stderr_lines,
    expected_exit,
):
    assert world == "kube-workflows, push-scan"
    argv = [*DISPATCH, "" if project == "empty" else ticks(project)[0], "--scan-start", "1796008446"]
    if clause != "none":
        argv += ["--clause", ticks(clause)[0]]
    pod_name = "" if pod == "none" else ticks(pod)[0]
    run, requests = served_run(
        dispatch_kube("as recorded", pod_name),
        dispatch_world(gateway),
        argv,
        pod_name,
        gateway_empty="set and empty" in gateway,
    )
    assert len(run.calls) == int(expected_kubectl_calls)
    assert len(requests) == int(expected_requests)
    assert stderr_lines(run) == int(expected_stderr_lines)
    assert run.rc == int(expected_exit)


def test_every_dispatch_metric_name_is_preceded_by_its_type_and_the_help_text_of_the_world():
    """Unlabelled: the page states it, marked unverified."""
    world_help = dict(re.findall(r"^# HELP (\S+) (.*)$", METRICS.read_text(), re.MULTILINE))
    names = [PHASE_SECONDS, *WAKE_STAMPS, CLAUSE_STAMP]
    pod = "coordinate-perstack-bhj9j"
    kw = dispatch_kube("as recorded", pod)
    _, edge = served_run(
        kw, PushWorld("push-scan"), [*DISPATCH, "homelab", "--scan-start", "1796008446", "--clause", "c"], pod
    )
    cell = next(
        r[3] for r in table(TABLES, "What does a dispatch push for its wake?")[1] if r[0] == "cron-woken"
    )
    cron_kw = dispatch_kube(cell, "coordinate-platform-1796008500")
    _, cron = served_run(
        cron_kw,
        PushWorld("push-scan"),
        [*DISPATCH, "homelab", "--scan-start", "1796008446"],
        "coordinate-platform-1796008500",
    )
    seen = set()
    for call in [*edge, *cron]:
        lines = call["body"].splitlines()
        for name in {n for n, _, _ in samples(call["body"])}:
            first = next(i for i, ln in enumerate(lines) if ln.startswith(name))
            assert f"# TYPE {name} gauge" in lines[:first]
            assert f"# HELP {name} {world_help[name]}" in lines[:first]
            seen.add(name)
    assert seen == set(names)


SPINUP_ARGS, SPINUP_ROWS = params(TABLES, "What does the launcher push for its spin-up?")
SPINUP_MANIFEST = {"apiVersion": "v1", "kind": "Pod", "metadata": {"labels": {"app": "agent-coordinator"}}, "spec": {}}
SPINUP_FAULTS = {"the wait fails": "wait-ready", "the create fails": "create-pod"}


@rule("SCAN-SIGNAL-DISPATCH")
@pytest.mark.parametrize(SPINUP_ARGS, SPINUP_ROWS)
def test_dispatch_spinup(
    tmp_path,
    world,
    item,
    same_key_pod,
    main_repo,
    gateway,
    fault,
    expected_request,
    expected_spin_up,
    expected_stdout,
    expected_stderr_starts,
    expected_exit,
):
    assert world == "kube-sessions, push-scan"
    mf = tmp_path / "manifest.json"
    mf.write_text(json.dumps(SPINUP_MANIFEST))
    argv = [sys.executable, "-m", "scan_island.dispatch", "create", "--item", ticks(item)[0],
            "--loop-ns", "platform-agents", "--manifest", str(mf)]
    if main_repo != "none":
        argv += ["--main-repo", ticks(main_repo)[0]]
    kw = KubeWorld("kube-sessions")
    if same_key_pod != "none":
        assert same_key_pod == "as recorded"
    if fault != "—":
        kw.fault(SPINUP_FAULTS[fault], "fail")
    pw = PushWorld("push-scan")
    if "answered 503" in gateway:
        pw.fault("push", "status", status=503)
    else:
        assert gateway == "answers" or "set and empty" in gateway, gateway
    with pw.serve() as served:
        env = {"AGENT_PUSHGATEWAY_URL": "" if "set and empty" in gateway else served.url}
        before = time.time()
        run = kw.run(argv, env=env)
        after = time.time()
    requests = served.requests
    if expected_request == "none":
        assert requests == []
        assert expected_spin_up == "no request"
    else:
        [call] = requests
        assert request_line(call) == ticks(expected_request)[0]
        lines = call["body"].splitlines()
        assert lines[:2] == [
            "# TYPE agent_dispatch_phase_seconds gauge",
            f"# HELP agent_dispatch_phase_seconds {signals.HELP['agent_dispatch_phase_seconds']}",
        ]
        [(name, labels, value)] = samples(call["body"])
        assert (name, labels) == (PHASE_SECONDS, {"phase": "coordinator-spinup"})
        assert len(lines) == 3 and re.fullmatch(r"\d+", value)
        assert 0 <= int(value) <= math.ceil(after - before)
    if expected_stdout == "—":
        assert run.stdout == ""
    else:
        assert run.stdout.splitlines() == [ticks(expected_stdout)[0]]
    if expected_stderr_starts == "—":
        assert run.stderr == ""
    else:
        first = run.stderr.splitlines()[0]
        assert first.startswith(ticks(expected_stderr_starts)[0]), run.stderr
    assert run.rc == int(expected_exit), run.stderr
