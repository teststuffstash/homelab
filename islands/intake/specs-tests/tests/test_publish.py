"""specs/publish.md — one rule()-labelled case per row of INTAKE-PUBLISH-GROUP; every case runs the real script.

The pipeline answers are served through the seam INTAKE_PIPELINE_DIR and `curl` is a recording stub first on
PATH: no case calls GitHub or a Pushgateway. Expected bodies are literals read off the page.
"""

from __future__ import annotations

import copy
import json
import os
import stat
import subprocess
from pathlib import Path

import allure
import pytest

import decl
import run
from conftest import rule

MARKS = rule("INTAKE-PUBLISH-GROUP")
PGW = "http://pgw:9091"
URL = f"{PGW}/metrics/job/island_intake_pipeline"
NO_PGW = "island-intake: no PUSHGATEWAY — island_intake_pipeline_* not pushed"
UNREACHABLE = ("island-intake: pushgateway unreachable — island_intake_pipeline_* not pushed "
               "(the previous publish stays in force)")

S1 = {"schema": "island-intake-pipeline/v1", "island": "scan", "repo": "teststuffstash/homelab",
      "ts": "2026-12-12T18:00:00Z",
      "counts": {"queued": 0, "riding": 0, "review": 0, "blocked": 1, "breaker": 0, "standing": 0, "unruled": 0},
      "items": [{"number": 7, "title": "scan island: a", "state": "blocked", "updated_at": "2026-12-12T08:00:00Z",
                 "waits_on": "issue=50", "wait_ended": "yes", "next": "intake",
                 "line": "intake: seat — waits on #50"}]}
S2 = {"schema": "island-intake-pipeline/v1", "island": "retro", "repo": "teststuffstash/homelab",
      "ts": "2026-12-12T18:00:00Z",
      "counts": {k: 0 for k in ("queued", "riding", "review", "blocked", "breaker", "standing", "unruled")},
      "items": []}

TS = ["# TYPE island_intake_pipeline_publish_timestamp_seconds gauge",
      "island_intake_pipeline_publish_timestamp_seconds 1797100000"]
ITEM = ('island_intake_pipeline_item_updated_timestamp_seconds{island="scan",repo="teststuffstash/homelab",'
        'item="7",state="blocked",waits_on="issue=50",wait_ended="yes",next="intake",title="%s",'
        'line="%s"} 1797062400')


def _items(isl: str, blocked: int) -> list[str]:
    counts = {"queued": 0, "riding": 0, "review": 0, "blocked": blocked, "breaker": 0, "standing": 0, "unruled": 0}
    return ["# TYPE island_intake_pipeline_items gauge"] + [
        f'island_intake_pipeline_items{{island="{isl}",state="{s}"}} {n}' for s, n in counts.items()]


def _probe(*pairs: tuple[str, int]) -> list[str]:
    return ["# TYPE island_intake_pipeline_probe_ok gauge"] + [
        f'island_intake_pipeline_probe_ok{{island="{i}"}} {v}' for i, v in pairs]


def _item_family(title: str = "scan island: a", line: str = "intake: seat — waits on #50") -> list[str]:
    return ["# TYPE island_intake_pipeline_item_updated_timestamp_seconds gauge", ITEM % (title, line)]


B1 = TS + _probe(("scan", 1)) + _items("scan", 1) + _item_family()
B2 = TS + _probe(("retro", 1)) + _items("retro", 0)
B3 = TS + _probe(("scan", 1), ("retro", 0)) + _items("scan", 1) + _item_family()
B4 = TS + _probe(("scan", 0))


def _publish(tmp_path: Path, args: tuple[str, ...], files: dict[str, str], curl_exit: int = 0, pgw: bool = True):
    seam = tmp_path / "seam"
    seam.mkdir()
    for name, text in files.items():
        (seam / name).write_text(text, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "calls.txt"
    body = tmp_path / "body.txt"
    stub = bindir / "curl"
    stub.write_text('#!/bin/sh\n'
                    'echo "$@" >> "$CURL_CALLS"\n'
                    'for a in "$@"; do case "$a" in @*) cat "${a#@}" > "$CURL_BODY";; esac; done\n'
                    'exit "$CURL_EXIT"\n', encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = {"INTAKE_PIPELINE_DIR": str(seam), "INTAKE_NOW": "1797100000", "CURL_CALLS": str(calls),
           "CURL_BODY": str(body), "CURL_EXIT": str(curl_exit), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    if pgw:
        env["PUSHGATEWAY"] = PGW
    e = run.clean_env(env)
    if not pgw:
        e.pop("PUSHGATEWAY", None)
    path = decl.REPO / "islands" / "intake" / "scripts" / "pipeline-publish.sh"
    r = subprocess.run(["bash", str(path), *args], cwd=decl.REPO, capture_output=True, text=True, check=False, env=e)
    got_calls = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    got_body = body.read_text(encoding="utf-8").splitlines() if body.exists() else None
    return r, got_calls, got_body


def _put(calls: list[str]) -> None:
    assert len(calls) == 1, calls
    words = calls[0].split()
    assert "PUT" in words and words[words.index("-X") + 1] == "PUT"
    assert words[-1] == URL


def _answer(base: dict, **item) -> str:
    a = copy.deepcopy(base)
    a["items"][0].update(item)
    return json.dumps(a)


def _check(tmp_path, desc, args, files, want_body, stdout="", curl_exit=0):
    allure.dynamic.title(desc)
    r, calls, body = _publish(tmp_path, args, files, curl_exit)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == stdout
    _put(calls)
    assert body == want_body


@pytest.mark.parametrize("desc", [pytest.param("one-island-one-blocked-item", marks=MARKS, id="one-island-one-blocked-item")])
def test_one_island_one_blocked_item(desc, tmp_path: Path) -> None:
    _check(tmp_path, desc, ("scan",), {"scan.json": json.dumps(S1)}, B1)


@pytest.mark.parametrize("desc", [pytest.param("island-without-items ⚖", marks=MARKS, id="island-without-items ⚖")])
def test_island_without_items(desc, tmp_path: Path) -> None:
    _check(tmp_path, desc, ("retro",), {"retro.json": json.dumps(S2)}, B2)


@pytest.mark.parametrize("desc", [pytest.param("failed-read-of-one-island", marks=MARKS, id="failed-read-of-one-island")])
def test_failed_read_of_one_island(desc, tmp_path: Path) -> None:
    _check(tmp_path, desc, ("scan", "retro"), {"scan.json": json.dumps(S1)}, B3)


@pytest.mark.parametrize("desc", [pytest.param("answer-not-json ⚖", marks=MARKS, id="answer-not-json ⚖")])
def test_answer_not_json(desc, tmp_path: Path) -> None:
    _check(tmp_path, desc, ("scan",), {"scan.json": "not json"}, B4)


@pytest.mark.parametrize("desc", [pytest.param("label-values-escaped", marks=MARKS, id="label-values-escaped")])
def test_label_values_escaped(desc, tmp_path: Path) -> None:
    want = TS + _probe(("scan", 1)) + _items("scan", 1) + _item_family(r'a \"quoted\" \\ title', r"one\ntwo")
    _check(tmp_path, desc, ("scan",),
           {"scan.json": _answer(S1, title='a "quoted" \\ title', line="one\ntwo")}, want)


@pytest.mark.parametrize("desc", [pytest.param("title-cut-at-80-characters", marks=MARKS, id="title-cut-at-80-characters")])
def test_title_cut_at_80_characters(desc, tmp_path: Path) -> None:
    long = "scan island: " + "y" * 87
    assert len(long) == 100
    want = TS + _probe(("scan", 1)) + _items("scan", 1) + _item_family("scan island: " + "y" * 67)
    _check(tmp_path, desc, ("scan",), {"scan.json": _answer(S1, title=long)}, want)


@pytest.mark.parametrize("desc", [pytest.param("no-argument-takes-the-listed-islands ⚖", marks=MARKS,
                                               id="no-argument-takes-the-listed-islands ⚖")])
def test_no_argument_takes_the_listed_islands(desc, tmp_path: Path) -> None:
    listed = run.script("intake-select.sh", "--list-islands").stdout.split()
    assert listed
    want = TS + _probe(*[(n, 0) for n in listed])
    _check(tmp_path, desc, (), {}, want)


@pytest.mark.parametrize("desc", [pytest.param("no-pushgateway", marks=MARKS, id="no-pushgateway")])
def test_no_pushgateway(desc, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r, calls, _ = _publish(tmp_path, ("scan",), {"scan.json": json.dumps(S1)}, pgw=False)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == NO_PGW
    assert calls == []


@pytest.mark.parametrize("desc", [pytest.param("pushgateway-unreachable", marks=MARKS, id="pushgateway-unreachable")])
def test_pushgateway_unreachable(desc, tmp_path: Path) -> None:
    _check(tmp_path, desc, ("scan",), {"scan.json": json.dumps(S1)}, B1, stdout=UNREACHABLE, curl_exit=7)
