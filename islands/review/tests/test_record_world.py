"""The recorder of this island's worlds (homelab#5821). Unlabelled: proves a tool, not a spec row.

`gh` is a stand-in function throughout: no case makes a network call.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "record_world", Path(__file__).resolve().parent.parent / "scripts" / "record_world.py"
)
mod = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = mod  # dataclass looks its module up while the class is built
_SPEC.loader.exec_module(mod)

OID = "a" * 40
VIEW, COMMITS, EDITS, DIFF = mod.reads_for("o/r", [7], [OID])
VISIBILITY = ["gh", "api", "repos/o/r"]
ANSWERS = {
    "visibility": b'{"private": false}',
    VIEW.file: b'{"baseRefName":"master","commits":[],"reviews":[]}\n',
    COMMITS.file: b'[{"sha":"x"}]',
    EDITS.file: b'{"data":{"repository":{"pullRequest":{"number":7,"userContentEdits":{"nodes":[]}}}}}',
    DIFF.file: b"diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+b\n",
}
# Built in two parts so that no token-shaped literal stands in the repository.
TOKENS = ["ghs" + "_" + "A1" * 18, "ghs" + "_123456_" + "eyJh.eyJp.c2ln" * 3, "github" + "_pat_" + "x"]


def stand_in(answers: dict, calls: list):
    files = {tuple(r.argv): r.file for r in (VIEW, COMMITS, EDITS, DIFF)}
    files[tuple(VISIBILITY)] = "visibility"

    def run(argv):
        calls.append(argv)
        out = answers.get(files[tuple(argv)])
        return (1, b"") if out is None else (0, out)

    return run


def record(root: Path, answers: dict, calls: list | None = None):
    run = stand_in(answers, [] if calls is None else calls)
    return mod.record("w-1", "o/r", [7], [OID], root, run, lambda: "2027-01-02T03:04:05Z")


def refused(root: Path, answers: dict, why: str) -> list:
    calls: list = []
    with pytest.raises(mod.Refused, match=why):
        record(root, answers, calls)
    assert list(root.iterdir()) == []
    return calls


def test_records_every_answer_as_printed(tmp_path):
    calls: list = []
    prov = record(tmp_path, ANSWERS, calls)
    assert calls == [VISIBILITY, VIEW.argv, COMMITS.argv, EDITS.argv, DIFF.argv]
    world = tmp_path / "w-1"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["w-1"]
    assert {p.name for p in world.iterdir()} == {VIEW.file, COMMITS.file, EDITS.file, DIFF.file, "provenance.json"}
    assert json.loads((world / "provenance.json").read_text()) == prov
    for entry in prov["reads"]:
        assert (world / entry["file"]).read_bytes() == ANSWERS[entry["file"]]
        assert entry["sha256"] == hashlib.sha256(ANSWERS[entry["file"]]).hexdigest()
        assert entry["read_at"] == "2027-01-02T03:04:05Z"


@pytest.mark.parametrize(
    "visibility",
    [b'{"private": true}', b"{}", b"[]", b"not json", None],
    ids=["private", "no field", "not an object", "not JSON", "read failed"],
)
def test_refuses_a_repository_not_reported_public(tmp_path, visibility):
    calls = refused(tmp_path, ANSWERS | {"visibility": visibility}, "not reported as public")
    assert calls == [VISIBILITY]


@pytest.mark.parametrize("read", [VIEW, COMMITS, EDITS, DIFF], ids=lambda r: r.file)
def test_refuses_when_a_read_fails(tmp_path, read):
    refused(tmp_path, ANSWERS | {read.file: None}, "the read failed")


@pytest.mark.parametrize("read", [VIEW, COMMITS, EDITS], ids=lambda r: r.file)
def test_refuses_a_json_read_that_is_not_json(tmp_path, read):
    refused(tmp_path, ANSWERS | {read.file: b"<html>"}, "not JSON")


def test_refuses_an_empty_text_read(tmp_path):
    refused(tmp_path, ANSWERS | {DIFF.file: b""}, "answered nothing")


@pytest.mark.parametrize(
    ("read", "answer"),
    [
        (COMMITS, json.dumps([{}] * 100)),
        (EDITS, json.dumps({"data": {"userContentEdits": {"nodes": [{}] * 100}}})),
    ],
    ids=["REST list", "GraphQL nodes"],
)
def test_refuses_a_list_that_fills_its_page(tmp_path, read, answer):
    refused(tmp_path, ANSWERS | {read.file: answer.encode()}, "fills its page")


@pytest.mark.parametrize("token", TOKENS, ids=["classic", "long installation", "fine-grained"])
@pytest.mark.parametrize("read", [VIEW, DIFF], ids=["JSON answer", "text answer"])
def test_refuses_an_answer_that_holds_a_token(tmp_path, read, token):
    answer = json.dumps({"body": token}).encode()
    refused(tmp_path, ANSWERS | {read.file: answer}, "holds a GitHub token")


def test_refuses_an_existing_world_and_leaves_it_as_it_was(tmp_path):
    (tmp_path / "w-1").mkdir()
    (tmp_path / "w-1" / "kept").write_bytes(b"kept")
    calls: list = []
    with pytest.raises(mod.Refused, match="the world exists"):
        record(tmp_path, ANSWERS, calls)
    assert calls == [VISIBILITY]
    assert [(p.name, p.read_bytes()) for p in (tmp_path / "w-1").iterdir()] == [("kept", b"kept")]


def test_command_line_reports_a_refusal(tmp_path, capsys):
    argv = ["w-1", "o/r", "--pr", "7", "--diff", OID]
    run = stand_in(ANSWERS | {"visibility": b'{"private": true}'}, [])
    assert mod.main(argv, root=tmp_path, run=run) == 2
    assert "REFUSED" in capsys.readouterr().err
    assert mod.main(argv, root=tmp_path, run=stand_in(ANSWERS, [])) == 0
