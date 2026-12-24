"""RETRO-PUBLISH-CHECKPOINT (specs/pipeline.md) — no world. One case per row of the page's first and `covered` tables: every
input is a cell of the row or a constant its legend names. The store is a `DirStore` of a temporary directory holding what the `checkpoint` cell names."""

import hashlib
import json

import allure
import pytest
from conftest import ISLAND, rule

from retro_island.publish import PublishRefused, publish
from retro_island.store import DirStore

pytestmark = rule("RETRO-PUBLISH-CHECKPOINT")

SERIES = "platform"
NOW = "2026-09-28T06:00:00Z"
PR = "https://github.com/teststuffstash/homelab/pull/1"
SINCE = "2026-09-21T00:00:00Z"
UNTIL = "2026-09-28T00:00:00Z"
BLOCK = "```retro-findings-json\n" + '{"schema_version": 1, "findings": []}' + "\n```\n"
ERROR = "report requires exactly one retro-findings-json block"

ROWS = [
    pytest.param("—", "—", "platform", SINCE, UNTIL, "re-hashes", "opus (no block)", "refused", "—", "—", id="no parseable report is refused, and no checkpoint is written"),
    pytest.param("—", "—", "platform", SINCE, UNTIL, "re-hashes", "opus (block)", "published", UNTIL, "[]", id="a valid report publishes"),
    pytest.param("—", "—", "platform", SINCE, UNTIL, "re-hashes", "opus (block), goose (no block)", "published", UNTIL, "[goose]", id="⚖ one block-less cell is a recorded partial"),
    pytest.param("—", SINCE, "platform", SINCE, UNTIL, "re-hashes", "opus (block)", "published", UNTIL, "[]", id="a window that starts at the checkpoint publishes"),
    pytest.param("—", UNTIL, "platform", SINCE, UNTIL, "re-hashes", "opus (block)", "published", UNTIL, "[]", id="⚖ the published week publishes again"),
    pytest.param("—", "2026-09-14T00:00:00Z", "platform", SINCE, UNTIL, "re-hashes", "opus (block)", "refused", "2026-09-14T00:00:00Z", "—", id="a window that leaves a gap is refused"),
    pytest.param("—", "—", "feedback-triage", SINCE, UNTIL, "re-hashes", "opus (block)", "refused", "—", "—", id="a bundle of another series is refused"),
    pytest.param("—", "—", "platform", SINCE, UNTIL, "0…0", "opus (block)", "refused", "—", "—", id="a bundle that does not re-hash is refused"),
    pytest.param("—", "2026-10-05T00:00:00Z", "platform", "2026-10-05T00:00:00Z", UNTIL, "re-hashes", "opus (block)", "refused", "2026-10-05T00:00:00Z", "—", id="⚖ coverage never moves backwards"),
]
NAMES = "world, checkpoint, bundle_series, since, until, bundle_id, reports, outcome, checkpoint_after, report_defects"


def make_bundle(bundle_series, since, until, bundle_id):
    bundle = {
        "schema_version": 1, "series": bundle_series, "window": {"since": since, "until": until},
        "ledger": {"population": {"task_count": 0}, "rows": []}, "run_id": "r2",
        "source_revision": "0123456789abcdef0123456789abcdef01234567", "prepared_at": "2026-09-28T05:00:00Z",
        "storage_key": f"{bundle_series}/runs/" + until.replace("-", "").replace(":", ""),
    }
    bundle["bundle_id"] = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode("utf-8")).hexdigest() if bundle_id == "re-hashes" else "0" * 64
    return bundle


def make_reports(cell):
    """[(model, markdown)] in the order the cell gives them."""
    out = []
    for part in cell.split(", "):
        model, has = part.split(" (")
        out.append((model, f"# {model}\n" + (BLOCK if has == "block)" else "")))
    return out


def snapshot(root):
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(NAMES, ROWS)
def test_publish(tmp_path, world, checkpoint, bundle_series, since, until, bundle_id, reports, outcome, checkpoint_after, report_defects):
    allure.dynamic.parameter("world", world)
    if checkpoint != "—":
        held = {"until": checkpoint, "covered_at": "2026-09-14T05:00:00Z", "bundle_id": "1" * 64, "run_id": "r1", "report_pr": "https://github.com/teststuffstash/homelab/pull/0"}
        (tmp_path / SERIES).mkdir()
        (tmp_path / SERIES / "checkpoint.json").write_text(json.dumps(held), encoding="utf-8")
    before = snapshot(tmp_path)
    store = DirStore(tmp_path)
    bundle, given = make_bundle(bundle_series, since, until, bundle_id), make_reports(reports)

    if outcome == "refused":
        with pytest.raises(ValueError) as e:
            publish(SERIES, NOW, store, bundle=bundle, reports=given, pr=PR)
        assert type(e.value) is PublishRefused
        assert snapshot(tmp_path) == before
        got = store.get(f"{SERIES}/checkpoint.json")
        assert (got["until"] if got else "—") == checkpoint_after
        return

    got = publish(SERIES, NOW, store, bundle=bundle, reports=given, pr=PR)
    key = bundle["storage_key"]
    assert store.get(f"{key}/publication.json") == got
    assert got["bundle_id"] == bundle["bundle_id"] and got["window"] == bundle["window"]
    assert got["report_pr"] == PR and got["published_at"] == NOW
    assert got["reports"] == dict(given)
    findings = got["findings"]
    assert findings["schema_version"] == 1 and findings["findings"] == [] and findings["checked_at"] == NOW
    assert [d["model"] for d in findings["report_defects"]] == ([] if report_defects == "[]" else report_defects.strip("[]").split(", "))
    texts = dict(given)
    for d in findings["report_defects"]:
        assert d["error"] == ERROR
        assert d["report"] == hashlib.sha256(texts[d["model"]].encode("utf-8")).hexdigest()
    cp = store.get(f"{SERIES}/checkpoint.json")
    assert cp == {"until": until, "covered_at": bundle["prepared_at"], "bundle_id": bundle["bundle_id"], "run_id": bundle["run_id"], "report_pr": PR}
    assert cp["until"] == checkpoint_after
    schema = json.loads((ISLAND / "specs" / "pipeline.schema.json").read_text(encoding="utf-8"))
    assert set(schema["$defs"]["publication"]["required"]) <= set(got)
    assert set(schema["$defs"]["checkpoint"]["required"]) <= set(cp)


COVERED_ROWS = [
    pytest.param("—", "2026-09-28T04:30:00Z", "2026-09-28T04:30:00Z", id="⚖ a week is covered up to the pass its bundle was made from"),
    pytest.param("—", "—", "2026-09-28T05:00:00Z", id="a bundle that read no activity state is covered up to its own time"),
]
COVERED_NAMES = "world, bundle_covered_at, expected_covered_at"


def make_covered_bundle(bundle_covered_at):
    """The bundle of the row `a valid report publishes`, holding `covered_at` unless the cell is `—`; its id re-hashes."""
    bundle = make_bundle(SERIES, SINCE, UNTIL, "re-hashes")
    if bundle_covered_at != "—":
        del bundle["bundle_id"]
        bundle["covered_at"] = bundle_covered_at
        bundle["bundle_id"] = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode("utf-8")).hexdigest()
    return bundle


@pytest.mark.parametrize(COVERED_NAMES, COVERED_ROWS)
def test_checkpoint_covered_at(tmp_path, world, bundle_covered_at, expected_covered_at):
    allure.dynamic.parameter("world", world)
    store = DirStore(tmp_path)
    bundle = make_covered_bundle(bundle_covered_at)
    publish(SERIES, NOW, store, bundle=bundle, reports=make_reports("opus (block)"), pr=PR)
    assert store.get(f"{SERIES}/checkpoint.json")["covered_at"] == expected_covered_at
