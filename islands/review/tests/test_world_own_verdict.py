"""The recorded world `own-verdict` is what its provenance says (homelab#5821). Unlabelled: no spec row."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

WORLD = Path(__file__).resolve().parent.parent / "specs" / "worlds" / "own-verdict"
PROVENANCE = json.loads((WORLD / "provenance.json").read_text(encoding="utf-8"))
DIFFED = [
    "fd3da0d0f70ecfb37f47735c3a41c02f8671f4ff",
    "1d860ca4c2f49ccf3c55ba55e4634556c9507333",
    "c3622af9882c3429bbdd7f4cddf133ecbf25ef2f",
]


def test_every_answer_file_has_an_entry_and_every_entry_a_file():
    entries = [entry["file"] for entry in PROVENANCE["reads"]]
    assert len(entries) == len(set(entries))
    assert set(entries) == {p.name for p in WORLD.iterdir()} - {"provenance.json"}


def test_every_checksum_matches():
    for entry in PROVENANCE["reads"]:
        assert hashlib.sha256((WORLD / entry["file"]).read_bytes()).hexdigest() == entry["sha256"], entry["file"]
        assert entry["argv"][0] == "gh" and entry["read_at"], entry["file"]


def test_the_world_holds_exactly_these_reads():
    per_pr = ["pr-view.{}.json", "pulls.{}.commits.json", "graphql.user-content-edits.{}.json"]
    expected = {name.format(n) for n in (4673, 4687) for name in per_pr}
    expected |= {f"compare.master...{oid}.diff" for oid in DIFFED}
    assert {entry["file"] for entry in PROVENANCE["reads"]} == expected


def test_the_three_diffs_have_one_verbatim_patch_id():
    ids = []
    for oid in DIFFED:
        diff = (WORLD / f"compare.master...{oid}.diff").read_bytes()
        out = subprocess.run(["git", "patch-id", "--verbatim"], input=diff, capture_output=True, check=True)
        ids.append(out.stdout.split()[0].decode())
    assert len(set(ids)) == 1
    assert ids[0].startswith("3388896e5260")
