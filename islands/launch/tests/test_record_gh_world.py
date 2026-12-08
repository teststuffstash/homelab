"""The recorder of GitHub worlds (homelab#4213). Unlabelled: proves a tool, not a spec row."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from gh_worlds import load_gh_world

_SPEC = importlib.util.spec_from_file_location(
    "record_gh_world", Path(__file__).resolve().parent.parent / "scripts" / "record_gh_world.py"
)
mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mod)
Refused, record, file_name, main = mod.Refused, mod.record, mod.file_name, mod.main

NOW = "2026-01-02T03:04:05Z"
ISSUE = "/repos/o/r/issues/7"
COMMENTS = "/repos/o/r/issues/7/comments?per_page=2"
BASE = {
    "repos/o/r": (0, b'{"private": false}'),
    "repos/o/r/issues/7": (0, b'{"number": 7}\n'),
    "repos/o/r/issues/7/comments?per_page=2": (0, b'[{"id": 1}]'),
}


def fake(answers, calls):
    def run(argv):
        calls.append(argv)
        return answers.get(argv[1], (1, b""))

    return run


def test_file_name() -> None:
    assert file_name("/repos/o/r/pulls/7/reviews?per_page=100") == "pulls.7.reviews@per_page=100.json"
    assert file_name("/repos/o/r/issues/7") == "issues.7.json"


def test_record_writes_the_world(tmp_path) -> None:
    calls: list = []
    prov = record("w-1", [ISSUE, COMMENTS], tmp_path, fake(BASE, calls), NOW)
    assert calls == [["api", "repos/o/r"], ["api", "repos/o/r/issues/7"], ["api", "repos/o/r/issues/7/comments?per_page=2"]]
    world = tmp_path / "w-1"
    assert sorted(p.name for p in world.iterdir()) == ["issues.7.comments@per_page=2.json", "issues.7.json", "provenance.json"]
    assert (world / "issues.7.json").read_bytes() == b'{"number": 7}\n'
    assert prov["calls"] == [
        {"call": "GET /repos/o/r/issues/7", "file": "issues.7.json", "sha256": "9fe6045e2705ddbf40460cea9a644400cb499a67f308883663669cbbaed81b7f"},
        {"call": "GET /repos/o/r/issues/7/comments?per_page=2", "file": "issues.7.comments@per_page=2.json", "sha256": "01aa8ec06990002ed658e46cc2138aececc2663ae936be1765f466a1ed3f6fcb"},
    ]
    assert prov["recorded_at"] == NOW
    assert list(prov) == ["recorded_at", "source", "credentials", "recorder", "calls"]
    assert (world / "provenance.json").read_text(encoding="utf-8") == json.dumps(prov, indent=2, ensure_ascii=False) + "\n"
    assert load_gh_world("w-1", tmp_path).answer("GET /repos/o/r/issues/7") == {"number": 7}


def refuse(tmp_path, world, paths, answers, want_calls):
    before = sorted(p.name for p in tmp_path.iterdir())
    calls: list = []
    with pytest.raises(Refused) as info:
        record(world, paths, tmp_path, fake(answers, calls), NOW)
    assert calls == want_calls
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    return info


REPO = [["api", "repos/o/r"]]


def test_refusals_before_any_call(tmp_path) -> None:
    refuse(tmp_path, "W_1", [ISSUE], BASE, [])
    refuse(tmp_path, "w-1", [], BASE, [])
    refuse(tmp_path, "w-1", ["GET " + ISSUE], BASE, [])
    refuse(tmp_path, "w-1", [ISSUE, "/repos/o/q/issues/7"], BASE, [])
    refuse(tmp_path, "w-1", [ISSUE, ISSUE], BASE, [])


def test_existing_world_refused(tmp_path) -> None:
    (tmp_path / "w-1").mkdir()
    info = refuse(tmp_path, "w-1", [ISSUE], BASE, [])
    assert list((tmp_path / "w-1").iterdir()) == []
    assert str(info.value) == "the world exists: w-1"


def test_repo_read_refusals(tmp_path) -> None:
    refuse(tmp_path, "w-1", [ISSUE], {**BASE, "repos/o/r": (0, b'{"private": true}')}, REPO)
    refuse(tmp_path, "w-1", [ISSUE], {**BASE, "repos/o/r": (0, b"{}")}, REPO)
    refuse(tmp_path, "w-1", [ISSUE], {**BASE, "repos/o/r": (1, b"")}, REPO)


def test_path_read_refusals(tmp_path) -> None:
    refuse(tmp_path, "w-1", [ISSUE, "/repos/o/r/issues/8"], BASE, REPO + [["api", "repos/o/r/issues/7"], ["api", "repos/o/r/issues/8"]])
    two = REPO + [["api", "repos/o/r/issues/7"]]
    refuse(tmp_path, "w-1", [ISSUE], {**BASE, "repos/o/r/issues/7": (0, b"nope")}, two)
    refuse(tmp_path, "w-1", [COMMENTS], {**BASE, "repos/o/r/issues/7/comments?per_page=2": (0, b"[1, 2]")}, REPO + [["api", "repos/o/r/issues/7/comments?per_page=2"]])
    tok = b'{"body": "ghp_' + b"A" * 20 + b'"}'
    refuse(tmp_path, "w-1", [ISSUE], {**BASE, "repos/o/r/issues/7": (0, tok)}, two)


def test_main_usage() -> None:
    assert main([]) == 2
    assert main(["w-1"]) == 2
