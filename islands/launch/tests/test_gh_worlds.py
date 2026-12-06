"""GitHub worlds recorded into the island: the recording and the strict reader.

Unlabelled on purpose — these prove the fixtures and the reader, not a spec row (homelab#4056).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil

import pytest

from gh_worlds import GH_WORLDS, gh_world_ids, load_gh_world
from worlds import WorldError

W = "homelab-1622-issue"
ISSUE = "GET /repos/teststuffstash/homelab/issues/1622"
COMMENTS = "GET /repos/teststuffstash/homelab/issues/1622/comments?per_page=100"
DIGESTS = {
    ISSUE: "a4af7ec2b120c80cbf8fa7f587029a45028d15c37dc2bafb30468d266ac3d63e",
    COMMENTS: "cddad1382b87d89895d871d3b878d492705dd9de0d5c82bd92f115de3999c030",
}


def digest(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def test_the_world_ids() -> None:
    assert gh_world_ids() == [W, "homelab-278-parents"]


def test_the_answers_match_the_recorded_digests() -> None:
    world = load_gh_world(W)
    for call, want in DIGESTS.items():
        assert digest(world.answer(call)) == want


def test_the_answers_have_the_expected_shape() -> None:
    world = load_gh_world(W)
    issue = world.answer(ISSUE)
    assert issue["number"] == 1622
    assert [label["name"] for label in issue["labels"]] == ["agent-fix"]
    comments = world.answer(COMMENTS)
    assert isinstance(comments, list) and len(comments) == 2
    for item in comments:
        for key in ("id", "body", "user", "created_at", "author_association"):
            assert key in item


def test_an_unrecorded_call_raises() -> None:
    with pytest.raises(WorldError, match="1623"):
        load_gh_world(W).answer("GET /repos/teststuffstash/homelab/issues/1623")


def test_provenance_without_calls_raises(tmp_path) -> None:
    shutil.copytree(GH_WORLDS / W, tmp_path / W)
    prov = json.loads((tmp_path / W / "provenance.json").read_text())
    del prov["calls"]
    (tmp_path / W / "provenance.json").write_text(json.dumps(prov))
    with pytest.raises(WorldError):
        load_gh_world(W, tmp_path)


def test_a_missing_named_file_raises(tmp_path) -> None:
    shutil.copytree(GH_WORLDS / W, tmp_path / W)
    (tmp_path / W / "comments.json").unlink()
    with pytest.raises(WorldError):
        load_gh_world(W, tmp_path)


def test_an_unknown_world_raises() -> None:
    with pytest.raises(WorldError):
        load_gh_world("no-such-world")


def test_no_credential_in_the_recording() -> None:
    token = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_")
    for path in GH_WORLDS.rglob("*"):
        if path.is_file():
            assert not token.search(path.read_text(encoding="utf-8")), path


P = "homelab-278-parents"
PARENT = "GET /repos/teststuffstash/homelab/issues/{}/parent"
PARENT_DIGESTS = {
    "367": "ecb918dab51d402822cd11451b880271f2704905f0d08e363ae9c28312fab00e",
    "295": "91e231e3ab3a47bf20549a0a48a55df7629690be09e6710951fe9986a2da33ef",
    "291": "91e231e3ab3a47bf20549a0a48a55df7629690be09e6710951fe9986a2da33ef",
}


def test_the_parent_answers_match_the_recorded_digests() -> None:
    world = load_gh_world(P)
    for n, want in PARENT_DIGESTS.items():
        assert digest(world.answer(PARENT.format(n))) == want


def test_the_parent_of_367_is_the_unlabelled_bucket() -> None:
    answer = load_gh_world(P).answer(PARENT.format("367"))
    assert answer["number"] == 295
    assert answer["labels"] == []
    assert not any(line.startswith("Budget:") for line in answer["body"].splitlines())


def test_the_parent_of_295_is_the_goal() -> None:
    answer = load_gh_world(P).answer(PARENT.format("295"))
    assert answer["number"] == 278
    assert [label["name"] for label in answer["labels"]] == ["agent-fix", "task/goal", "goal/validated"]
    assert answer["title"] == "Goal: platform FU build-out — the designed-but-unbuilt blitz (FU-165 pilot)"
    lines = answer["body"].splitlines()
    assert "Budget: 60" in lines
    assert "## Acceptance" in lines
    assert "## Goal" not in lines


def test_the_parent_of_the_goal_is_not_recorded() -> None:
    with pytest.raises(WorldError):
        load_gh_world(P).answer(PARENT.format("278"))
