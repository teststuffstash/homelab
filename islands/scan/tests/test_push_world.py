"""The island's fake pushgateway and `PushWorld` over the recorded world `push-scan`: unlabelled — it proves no row.

The process is a stand-in written here: it issues the request it is given against $AGENT_PUSHGATEWAY_URL
and prints the status and body it saw. Three more cases run the recorder itself against the fake.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from .push_world import PushWorld
from .world import ISLAND, WORLDS, OverrideRefused, UnrecordedCall

WORLD = "push-scan"
METRICS = WORLDS / WORLD / "metrics.txt"
RECORDER = ISLAND / "scripts" / "record_push_world.py"
STANDIN = (
    "import json, os, sys, urllib.error, urllib.request\n"
    "method, path = sys.argv[1], sys.argv[2]\n"
    "data = sys.argv[3].encode() if len(sys.argv) > 3 else None\n"
    "opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))\n"
    "req = urllib.request.Request(os.environ['AGENT_PUSHGATEWAY_URL'] + path, data=data, method=method)\n"
    "try:\n"
    "    with opener.open(req, timeout=10) as r:\n"
    "        out = {'status': r.status, 'body': r.read().decode()}\n"
    "except urllib.error.HTTPError as e:\n"
    "    out = {'status': e.code, 'body': e.read().decode()}\n"
    "except OSError as e:\n"
    "    out = {'error': type(e).__name__}\n"
    "print(json.dumps(out))\n"
)
BOARD = "/metrics/job/agent_board/namespace/platform-agents"


def standin(w: PushWorld, *args: str):
    run = w.run([sys.executable, "-c", STANDIN, *args])
    return run, json.loads(run.stdout)


def sample(job: str) -> tuple[str, dict[str, str]]:
    """The first recorded sample of `job`: (name, labels)."""
    from .push_world import _rec

    for ln in METRICS.read_text().splitlines():
        s = _rec.parse_sample(ln)
        if s and s[1].get("job") == job:
            return s[0], s[1]
    raise AssertionError(job)


def test_get_metrics_answers_the_bytes_of_metrics_txt():
    _, seen = standin(PushWorld(WORLD), "GET", "/metrics")
    assert seen["status"] == 200
    assert seen["body"].encode() == METRICS.read_bytes()


def test_the_query_string_is_not_part_of_the_key():
    _, seen = standin(PushWorld(WORLD), "GET", "/metrics?job=agent_board&namespace=platform-agents")
    assert seen["body"].encode() == METRICS.read_bytes()


def test_a_set_shows_in_the_answer_and_the_file_is_unchanged():
    name, labels = sample("agent_scan_phase")
    before = METRICS.read_bytes()
    w = PushWorld(WORLD).set(name, labels, "1.795e+09")
    _, seen = standin(w, "GET", "/metrics")
    assert seen["body"] != before.decode()
    assert any(ln.endswith(" 1.795e+09") and ln.startswith(name + "{") for ln in seen["body"].splitlines())
    assert len(seen["body"].splitlines()) == len(before.decode().splitlines())
    assert METRICS.read_bytes() == before


def test_an_add_shows_directly_after_the_sample_it_copied():
    name, labels = sample("agent_board")
    w = PushWorld(WORLD).add(name, labels, {"item": "issue-1"}, value="0")
    _, seen = standin(w, "GET", "/metrics")
    lines = seen["body"].splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.startswith(name + "{") and 'item="issue-1"' in ln)
    assert lines[i].endswith(" 0")
    assert lines[i - 1] == next(ln for ln in METRICS.read_text().splitlines() if ln.startswith(name + "{") and f'item="{labels["item"]}"' in ln)
    assert len(lines) == len(METRICS.read_text().splitlines()) + 1


def test_a_refused_set_and_a_refused_add_are_refused():
    name, labels = sample("agent_board")
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).set(name, {**labels, "item": "no-such-item"}, "1")  # a sample the world lacks
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).set("no_such_metric", {}, "1")
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).set(name, labels, 1)  # type: ignore[arg-type]  # not text
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).add(name, labels, {"nope": "x"})  # a label the sample lacks
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).add(name, labels, {})  # a duplicate of the answer's own sample
    with pytest.raises(OverrideRefused):
        PushWorld(WORLD).add(name, labels, {"item": "x"}, value=1)  # type: ignore[arg-type]


@pytest.mark.parametrize("method", ["POST", "PUT"])
def test_a_push_answers_200_and_is_recorded(method):
    run, seen = standin(PushWorld(WORLD), method, BOARD, "agent_board_x 1\n")
    assert seen == {"status": 200, "body": ""}
    (rec,) = run.calls
    assert rec["method"] == method and rec["body"] == "agent_board_x 1\n" and rec["path"] == BOARD
    assert rec["job"] == "agent_board" and rec["grouping"] == [("namespace", "platform-agents")] or rec["grouping"] == [["namespace", "platform-agents"]]


def test_a_get_after_a_push_answers_the_recorded_bytes():
    w = PushWorld(WORLD)
    with w.serve() as served:
        import urllib.request

        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        assert op.open(urllib.request.Request(served.url + BOARD, data=b"x 1\n", method="POST")).status == 200
        assert op.open(served.url + "/metrics").read() == METRICS.read_bytes()
        assert [r["method"] for r in served.requests] == ["POST", "GET"]


@pytest.mark.parametrize(
    "args",
    [("DELETE", BOARD), ("POST", "/metrics/job/other"), ("GET", "/api/v1/metrics"), ("POST", "/metrics/job/agent_board/namespace")],
)
def test_any_other_request_fails_the_case(args):
    with pytest.raises(UnrecordedCall):
        standin(PushWorld(WORLD), *args)


def test_a_fail_fault_on_push_gives_a_connection_error():
    _, seen = standin(PushWorld(WORLD).fault("push", "fail"), "POST", BOARD, "x 1\n")
    assert "error" in seen


def test_a_status_fault_answers_that_status():
    run, seen = standin(PushWorld(WORLD).fault("push", "status", status=503), "POST", BOARD, "x 1\n")
    assert seen == {"status": 503, "body": ""}
    assert len(run.calls) == 1


def test_a_fault_names_an_occurrence():
    w = PushWorld(WORLD).fault("metrics.txt", "status", occurrence=2, status=500)
    with w.serve() as served:
        import urllib.error
        import urllib.request

        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        assert op.open(served.url + "/metrics").status == 200
        with pytest.raises(urllib.error.HTTPError) as e:
            op.open(served.url + "/metrics")
        assert e.value.code == 500
        assert op.open(served.url + "/metrics").status == 200


def test_the_recorded_world_obeys_the_rule_of_the_recorder():
    spec = importlib.util.spec_from_file_location("rec", RECORDER)
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    text = METRICS.read_text()
    samples = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert samples
    for ln in samples:
        assert rec.keep_sample(ln), ln
    for private in ("oracle-fleet", "oracle-iac", "sleep-tracking", "snore-recorder"):
        assert private not in text
    for metric in (
        "agent_scan_phase_start_timestamp",
        "agent_scan_in_deterministic",
        "agent_item_class",
        "agent_item_class_since_timestamp_seconds",
        "agent_dispatch_phase_seconds",
    ):
        assert any(ln.startswith(metric + "{") or ln.startswith(metric + " ") for ln in samples), metric


def recorder(*args: str):
    return subprocess.run([sys.executable, str(RECORDER), *args], capture_output=True, text=True, check=False)


def test_the_recorder_refuses_another_world_before_any_request():
    with PushWorld(WORLD).serve() as served:
        p = recorder("nope", "--gateway", served.url)
        assert p.returncode == 2
        assert served.requests == []


def test_the_recorder_makes_one_get_and_drops_foreign_lines():
    name, labels = sample("agent_board")
    dname, dlabels = sample("agent_dispatch_phase")
    w = PushWorld(WORLD).add(name, labels, {"namespace": "other-agents"}).add(dname, dlabels, {"job": "other_job"})
    with w.serve() as served, tempfile.TemporaryDirectory() as out:
        p = recorder("push-scan", "--gateway", served.url, "--out", out)
        assert p.returncode == 0, p.stderr
        assert [(r["method"], r["path"]) for r in served.requests] == [("GET", "/metrics")]
        assert (Path(out) / WORLD / "metrics.txt").read_bytes() == METRICS.read_bytes()
        prov = (Path(out) / WORLD / "provenance.yaml").read_text()
        assert f'gateway: "{served.url}"' in prov


def test_the_recorder_writes_nothing_on_a_503():
    with PushWorld(WORLD).fault("metrics.txt", "status", status=503).serve() as served, tempfile.TemporaryDirectory() as out:
        p = recorder("push-scan", "--gateway", served.url, "--out", out)
        assert p.returncode != 0
        assert list(Path(out).iterdir()) == []


def test_run_gives_the_process_the_text_as_standard_input_and_none_an_empty_one():
    read = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
    assert PushWorld(WORLD).run(read, input="a b\nc\n").stdout == "a b\nc\n"
    assert PushWorld(WORLD).run(read).stdout == ""


def test_the_cases_env_wins_for_the_gateway_and_the_fake_still_serves_and_records():
    show = [sys.executable, "-c", "import os; print(repr(os.environ.get('AGENT_PUSHGATEWAY_URL')))"]
    run = PushWorld(WORLD).run(show, env={"AGENT_PUSHGATEWAY_URL": ""})
    assert run.stdout.strip() == "''" and run.calls == []
    run = PushWorld(WORLD).run(show, env={"AGENT_PUSHGATEWAY_URL": "http://127.0.0.1:9"})
    assert run.stdout.strip() == "'http://127.0.0.1:9'"
