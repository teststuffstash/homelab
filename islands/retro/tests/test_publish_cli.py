"""RETRO-PUBLISH-CHECKPOINT (specs/pipeline.md) — no world. One case per row of the page's second table: every input is a
cell of the row or a constant its legend names, and the one call is `main` of the command over a store directory of a
temporary directory. Nothing reaches GitHub or the bucket."""

import hashlib
import json
import os

import allure
import pytest
from conftest import rule
from test_publish import BLOCK, NOW, PR, SINCE, UNTIL, make_bundle, snapshot

from retro_island.pipeline import main

pytestmark = rule("RETRO-PUBLISH-CHECKPOINT")

HEADERS = "world, arguments, bundle_file, report_files, expected_exit, expected_stdout, expected_reports, expected_checkpoint_after, expected_error"
FAILED = "retro pipeline failed: "
COVERED = "published evidence coverage through " + UNTIL
RUN = "platform/runs/20260928T000000Z/publication.json"

ROWS = [
    ("a published run prints its coverage", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "the bundle", "opus.md (block)", 0, COVERED, "opus", UNTIL, "—"),
    ("⚖ the model is the text before the first `=`", "—", "--bundle b.json --report 2026-09-28-platform-r2-opus.md=r=1.md --pr <pr>", "the bundle", "r=1.md (block)", 0, COVERED, "2026-09-28-platform-r2-opus.md", UNTIL, "—"),
    ("reports are published in the order given, a block-less one too", "—", "--bundle b.json --report opus=opus.md --report goose=goose.md --pr <pr>", "the bundle", "opus.md (block), goose.md (no block)", 0, COVERED, "opus, goose", UNTIL, "—"),
    ("a refused run writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "another series", "opus.md (block)", 1, "—", "—", "—", "`retro pipeline failed: …`"),
    ("no parseable report writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "the bundle", "opus.md (no block)", 1, "—", "—", "—", "`retro pipeline failed: …`"),
    ("a bundle file that is not JSON writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "not json", "opus.md (block)", 1, "—", "—", "—", "`retro pipeline failed: …`"),
    ("a report file that does not exist writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "the bundle", "—", 1, "—", "—", "—", "`retro pipeline failed: …`"),
    ("⚖ a run without `--pr` is a usage error", "—", "--bundle b.json --report opus=opus.md", "the bundle", "opus.md (block)", 2, "—", "—", "—", "a usage error"),
    ("⚖ a report without `=` is a usage error", "—", "--bundle b.json --report opus.md --pr <pr>", "the bundle", "opus.md (block)", 2, "—", "—", "—", "a usage error"),
    ("a report with no model is a usage error", "—", "--bundle b.json --report =opus.md --pr <pr>", "the bundle", "opus.md (block)", 2, "—", "—", "—", "a usage error"),
    ("a report with no path is a usage error", "—", "--bundle b.json --report opus= --pr <pr>", "the bundle", "opus.md (block)", 2, "—", "—", "—", "a usage error"),
    ("a bundle file that does not exist writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "—", "opus.md (block)", 1, "—", "—", "—", "`retro pipeline failed: …`"),
    ("a bundle without a `run_id` writes nothing", "—", "--bundle b.json --report opus=opus.md --pr <pr>", "no run id", "opus.md (block)", 1, "—", "—", "—", "`retro pipeline failed: …`"),
]


def prepare(tmp_path, arguments, bundle_file, report_files):
    """The working directory (b.json and the report files), the store directory and the argv of a row."""
    work, store = tmp_path / "work", tmp_path / "store"
    work.mkdir(parents=True)
    store.mkdir()
    if bundle_file == "not json":
        text = "not json"
    else:
        series = "feedback-triage" if bundle_file == "another series" else "platform"
        bundle = make_bundle(series, SINCE, UNTIL, "re-hashes")
        if bundle_file == "no run id":
            del bundle["run_id"], bundle["bundle_id"]
            bundle["bundle_id"] = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode("utf-8")).hexdigest()
        text = json.dumps(bundle)
    if bundle_file != "—":
        (work / "b.json").write_text(text, encoding="utf-8")
    if report_files != "—":
        for part in report_files.split(", "):
            name, kind = part.split(" (")
            (work / name).write_text(f"# {name}\n" + (BLOCK if kind == "block)" else ""), encoding="utf-8")
    return work, store, arguments.replace("<pr>", PR).split() + ["--store", str(store), "--now", NOW]


def run(tmp_path, capsys, arguments, bundle_file, report_files):
    work, store, argv = prepare(tmp_path, arguments, bundle_file, report_files)
    here = os.getcwd()
    os.chdir(work)
    try:
        code = main(["publish", *argv])
    finally:
        os.chdir(here)
    out, err = capsys.readouterr()
    return code, out, err, store


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_publish_command(tmp_path, capsys, world, arguments, bundle_file, report_files, expected_exit, expected_stdout, expected_reports, expected_checkpoint_after, expected_error):
    allure.dynamic.parameter("world", world)
    code, out, err, store = run(tmp_path, capsys, arguments, bundle_file, report_files)
    assert code == expected_exit
    assert out == ("" if expected_stdout == "—" else expected_stdout + "\n")
    lines = err.splitlines()
    if expected_error == "a usage error":
        assert lines and lines[0].startswith("usage: ") and not lines[-1].startswith(FAILED)
    elif expected_error == "`retro pipeline failed: …`":
        assert lines and lines[-1].startswith(FAILED) and len(lines[-1]) > len(FAILED)
    else:
        assert lines == []
    if expected_reports == "—":
        assert snapshot(store) == {}
        return
    publication = json.loads((store / RUN).read_text(encoding="utf-8"))
    assert list(publication["reports"]) == expected_reports.split(", ")
    assert publication["report_pr"] == PR and publication["published_at"] == NOW
    assert json.loads((store / "platform" / "checkpoint.json").read_text(encoding="utf-8"))["until"] == expected_checkpoint_after
