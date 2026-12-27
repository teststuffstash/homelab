"""RETRO-BUNDLE-FROZEN (specs/pipeline.md) — no world. One case per row of the page's table: every input is a cell of the
row or a constant its legend names. The store is a `DirStore` of a temporary directory holding what the input cells name."""

import hashlib
import json

import allure
import pytest
from conftest import ISLAND, rule
from switch_support import rows

from retro_island.prepare import CoverageError, prepare
from retro_island.store import DirStore
from retro_island.window import CheckpointError, WindowRefused

pytestmark = rule("RETRO-BUNDLE-FROZEN")

NOW = "2026-09-28T05:00:00Z"
REVISION = "0123456789abcdef0123456789abcdef01234567"
SAMPLE = {"population": {"task_count": 0}, "tasks": [], "late_arrivals": []}
START = json.loads('{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}], "total_cost_usd": 0.5}')
HELD = {"bundle_id": "0" * 64}
KEY = "platform/runs/20260928T000000Z"
ALL = "2026-09-28T00:00:00Z"
FINDINGS = [f"f{i}" for i in range(1, 32)]
IDS = FINDINGS[1:]

# the cells of the table's rows, as the page writes them (world first)
ROWS = [
    pytest.param("—", "platform", "—", ALL, "no", "no", "start", "—", "—", "frozen", KEY, "r1", "—", "1", "—", "0", id="a ledger-guarded run freezes the window's bundle"),
    pytest.param("—", "platform", "—", "(invalid)", "yes", "no", "start", "—", "—", "held", "—", "—", "—", "—", "—", "—", id="⚖ a retry returns the value the window's key holds"),
    pytest.param("—", "platform", "—", "2026-09-27T23:30:00Z", "no", "no", "start", "—", "—", "refused", "—", "—", "—", "—", "—", "—", id="coverage short of the cutoff refuses"),
    pytest.param("—", "platform", "—", "—", "no", "no", "start", "—", "—", "refused", "—", "—", "—", "—", "—", "—", id="⚖ no activity state refuses"),
    pytest.param("—", "platform", "—", "(invalid)", "no", "no", "start", "—", "—", "refused", "—", "—", "—", "—", "—", "—", id="⚖ an activity state with no `collected_until` refuses"),
    pytest.param("—", "feedback-triage", "—", "(invalid)", "no", "yes", "start", "—", "—", "frozen", "feedback-triage/runs/20260928T000000Z", "r1", "external", "0", "—", "0", id="⚖ a PromQL series freezes coordinates only"),
    pytest.param("—", "platform", '{"until": "2026-09-28T00:00:00Z"}', ALL, "no", "no", "start", "—", "—", "refused", "—", "—", "—", "—", "—", "—", id="a published week is refused"),
    pytest.param("—", "platform", '{"until": "2026-09-21T00:00:00Z", "run_id": "r14"}', ALL, "no", "no", "—", "2026-09-21-platform-r12-opus.md, 2026-09-14-oracle-r40-opus.md", "—", "frozen", KEY, "r15", "—", "0", "—", "0", id="the run id is one past the checkpoint's"),
    pytest.param("—", "platform", "—", ALL, "no", "no", "—", "2026-09-21-platform-r12-opus.md, 2026-09-14-platform-r9-goose.md, 2026-09-14-oracle-r40-opus.md", "—", "frozen", KEY, "r13", "—", "0", "—", "0", id="the run id counts only the series' own reports"),
    pytest.param("—", "platform", "—", ALL, "no", "no", "—", "—", "f1 … f31", "frozen", KEY, "r1", "—", "0", "f2 … f31", "31", id="the last 30 prior findings"),
    pytest.param("—", "form", "—", ALL, "no", "no", "—", "2026-09-21-platform-r12-opus.md", "—", "frozen", "form/runs/20260928T000000Z", "r1", "—", "0", "—", "0", id="⚖ the run id ignores a series whose name ends in this one's"),
]
NAMES = "world, series, checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings, outcome, storage_key, run_id, guard, task_count, previous_finding_ids, previous_findings_total"


def _write(root, key, value):
    p = root / key
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value), encoding="utf-8")


def _keys(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def _unreachable(*_):
    raise AssertionError("called")


def decode(checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings):
    """The row's input cells as the values they name: (checkpoint, activity state, held?, no_ledger?, ledger rows, findings, report names)."""
    state = None if activity_until == "—" else {"invalid": True} if activity_until == "(invalid)" else {"version": 1, "events": [], "items": {}, "collected_until": activity_until, "observed_at": NOW}
    return (None if checkpoint == "—" else json.loads(checkpoint), state, held == "yes", no_ledger == "yes",
            [START] if ledger == "start" else [], None if prior_findings == "—" else FINDINGS, [] if reports == "—" else reports.split(", "))


def seed(root, series, checkpoint, state, held, findings):
    if checkpoint is not None:
        _write(root, f"{series}/checkpoint.json", checkpoint)
    if state is not None:
        _write(root, "activity.json", state)
    if held:
        _write(root, f"{series}/runs/20260928T000000Z/bundle.json", HELD)
    if findings is not None:
        _write(root, f"{series}/findings.json", {"findings": [{"id": i, "mechanism": "m", "surface": "s", "summary": "x", "related_work": [], "status": "open"} for i in findings]})


@pytest.mark.parametrize(NAMES, ROWS)
def test_prepare(tmp_path, world, series, checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings, outcome, storage_key, run_id, guard, task_count, previous_finding_ids, previous_findings_total):
    allure.dynamic.parameter("world", world)
    cp, state, is_held, nolg, rows, findings, names = decode(checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings)
    seed(tmp_path, series, cp, state, is_held, findings)
    before = _keys(tmp_path)
    store = DirStore(tmp_path)
    guarded = outcome == "frozen" and not nolg
    kw = {"sample": (lambda *a: dict(SAMPLE)) if guarded else _unreachable, "ledger": (lambda: rows) if guarded else _unreachable,
          "reports": names, "revision": REVISION, "no_ledger": nolg}

    if outcome == "refused":
        expected = WindowRefused if checkpoint != "—" else CoverageError
        with pytest.raises(ValueError) as e:
            prepare(series, NOW, store, **kw)
        assert type(e.value) is expected
        assert not isinstance(e.value, CheckpointError)
        assert _keys(tmp_path) == before
        return
    got = prepare(series, NOW, store, **kw)
    if outcome == "held":
        assert got == HELD
        assert _keys(tmp_path) == before
        return
    assert _keys(tmp_path) == sorted(before + [f"{storage_key}/bundle.json"])
    assert store.get(f"{storage_key}/bundle.json") == got
    assert got["storage_key"] == storage_key
    assert got["run_id"] == run_id
    assert got.get("guard", "—") == guard
    assert got["ledger"]["population"]["task_count"] == int(task_count)
    assert ",".join(f["id"] for f in got["previous_findings"]) == ("" if previous_finding_ids == "—" else ",".join(FINDINGS[1:]))
    assert got["previous_findings_total"] == int(previous_findings_total)
    rest = {k: v for k, v in got.items() if k != "bundle_id"}
    assert got["bundle_id"] == hashlib.sha256(json.dumps(rest, sort_keys=True).encode("utf-8")).hexdigest()
    schema = json.loads((ISLAND / "specs" / "pipeline.schema.json").read_text(encoding="utf-8"))
    assert set(schema["$defs"]["bundle"]["required"]) <= set(got)


CARRIED = rows("What does the bundle carry beside its samples?", ISLAND / "specs" / "pipeline.md")


@pytest.mark.parametrize("row", CARRIED, ids=[r["id"] for r in CARRIED])
def test_bundle_carries(tmp_path, row):
    """Each row is the bundle of the row `a ledger-guarded run freezes the window's bundle`, with the one change `given` names."""
    allure.dynamic.parameter("world", row["world"])
    kind, _, text = row["given"].partition(" ")
    assert kind in ("—", "sample", "finding")
    seed(tmp_path, "platform", None, decode("—", ALL, "no", "no", "start", "—", "—")[1], False, None)
    if kind == "finding":
        _write(tmp_path, "platform/findings.json", {"findings": [json.loads(text)]})
    sample = {**SAMPLE, **(json.loads(text) if kind == "sample" else {})}
    got = prepare("platform", NOW, DirStore(tmp_path), sample=lambda *a: dict(sample), ledger=lambda: [START], reports=[], revision=REVISION)
    assert got[row["field"]] == json.loads(row["value?"])
