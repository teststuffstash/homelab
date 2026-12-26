"""RETRO-BUNDLE-FROZEN (specs/pipeline.md) — no world. The labelled cases are the rows of the page's third table, "What
does the 60 000-byte budget cut?": every input is a cell of the row or a constant its legend names, and the call is the
island's `prepare` over a `DirStore` of a temporary directory.

Unlabelled, below them: the command's exit code on a refused bundle, and the comparison with the old member's `prepare`
(agents/retro_pipeline.py, imported read-only) on the same rows. Each member's bundle is sized to `bytes_before` on its
own: the old ledger-guarded bundle holds no `schema_version` (a standing difference, ruled in comparison/rulings.json),
so its commit is 21 bytes longer on those rows. Two differences are left, both ruled `old`, which is off the page."""

import importlib.util
import json
import re
import subprocess
from argparse import Namespace

import allure
import pytest
from conftest import REPO, rule

from retro_island import pipeline
from retro_island import prepare as component
from retro_island.store import DirStore

NOW = "2026-09-28T05:00:00Z"
UNTIL = "2026-09-28T00:00:00Z"
SERIES = "platform"
KEY = f"{SERIES}/runs/20260928T000000Z"
ITEM = 2998
STEP = 3000  # an item with the `, ` before the next one
UNCUT = 10**9

NAMES = ("world, no_ledger, tasks, ledger_rows, prior_findings, bytes_before, expected_outcome, expected_tasks, "
         "expected_ledger_rows, expected_previous_finding_ids, expected_selected_task_count, expected_task_count, "
         "expected_previous_findings_total, expected_bytes_after")

# the cells of the table's rows, as the page writes them (world first)
ROWS = [
    pytest.param("—", "no", "—", "—", "f1 … f31", "0 + 0 + 30 items of 3 000 + 2 000 = 92 000", "frozen", "—", "—", "f13 … f31", "0", "0", "31", "59 000", id="prior findings go oldest first"),
    pytest.param("—", "no", "t1 … t10", "l1 … l5", "f1 … f10", "10 + 5 + 10 items of 3 000 + 2 000 = 77 000", "frozen", "t1 … t10", "l1 … l5", "f7 … f10", "10", "5", "10", "59 000", id="⚖ prior findings go before any task or ledger row"),
    pytest.param("—", "no", "t1 … t15", "l1 … l10", "f1 … f5", "15 + 10 + 5 items of 3 000 + 2 000 = 92 000", "frozen", "t1 … t9", "l1 … l10", "—", "9", "10", "5", "59 002", id="⚖ then the longer sample is cut, `tasks` on a tie"),
    pytest.param("—", "no", "t1 … t5", "l1 … l20", "—", "5 + 20 + 0 items of 3 000 + 2 000 = 77 000", "frozen", "t1 … t5", "l1 … l14", "—", "5", "20", "0", "59 000", id="⚖ a longer ledger sample is cut before `tasks`"),
    pytest.param("—", "no", "t1 … t10", "l1 … l5", "f1 … f4", "10 + 5 + 4 items of 3 000 + 3 000 = 60 000", "frozen", "t1 … t10", "l1 … l5", "f1 … f4", "10", "5", "4", "60 000", id="a bundle of exactly the budget is not cut"),
    pytest.param("—", "no", "t1 … t10", "l1 … l5", "f1 … f4", "10 + 5 + 4 items of 3 000 + 3 001 = 60 001", "frozen", "t1 … t10", "l1 … l5", "f2 … f4", "10", "5", "4", "57 001", id="one byte over the budget drops one finding"),
    pytest.param("—", "yes", "—", "—", "f1 … f31", "0 + 0 + 30 items of 3 000 + 2 000 = 92 000", "frozen", "—", "—", "f13 … f31", "0", "0", "31", "59 000", id="⚖ a run with no ledger has the same budget"),
    pytest.param("—", "no", "t1", "—", "f1", "1 + 0 + 1 items of 3 000 + 60 001 = 66 001", "refused", "—", "—", "—", "—", "—", "—", "—", id="⚖ a bundle no cut brings within the budget is refused"),
]


def labelled(case):
    for mark in reversed(rule("RETRO-BUNDLE-FROZEN")):
        case = mark(case)
    return case


def names(cell):
    """`—` = none, `t1` = one, `t1 … t10` = the run from the first to the last."""
    if cell == "—":
        return []
    first, _, last = cell.partition(" … ")
    letter = first[0]
    return [f"{letter}{i}" for i in range(int(first[1:]), int((last or first)[1:]) + 1)]


def number(cell):
    return int(cell.replace(" ", ""))


def sized(record, field):
    """`record` with `field` padded so that it serializes to one item's size."""
    record[field] = ""
    record[field] = "x" * (ITEM - len(json.dumps(record)))
    assert len(json.dumps(record)) == ITEM
    return record


def size(bundle):
    """A bundle's size as the budget measures it."""
    return len(json.dumps({k: v for k, v in bundle.items() if k not in ("selected_task_count", "bundle_id")}).encode())


def inputs(tasks, ledger_rows, prior_findings, bytes_before):
    """(the sample's tasks, the ledger's rows, the findings, the size before the cut) of the input cells."""
    cell = re.fullmatch(r"(\d+) \+ (\d+) \+ (\d+) items of 3 000 \+ ([\d ]+) = ([\d ]+)", bytes_before)
    items = [int(cell[1]), int(cell[2]), int(cell[3])]
    total = number(cell[5])
    assert items == [len(names(tasks)), len(names(ledger_rows)), min(len(names(prior_findings)), 30)]
    assert sum(items) * STEP + number(cell[4]) == total
    sample = [sized({"key": k}, "pad") for k in names(tasks)]
    # equal in all but `ts`, so the pain order is the order written; the fields are in the order the sample keeps them
    rows = [sized({"key": k, "ts": f"2026-09-21T00:00:{i:02d}Z", "pr_url": "", "rounds": []}, "pr_url") for i, k in enumerate(names(ledger_rows))]
    findings = [{**sized({"id": k, "mechanism": "m", "surface": "s", "summary": "", "related_work": []}, "summary"), "status": "open"} for k in names(prior_findings)]
    return sample, rows, findings, total


def seed(root, no_ledger, rows, findings):
    """The row's store directory."""
    (root / SERIES).mkdir(parents=True)
    if findings:
        (root / SERIES / "findings.json").write_text(json.dumps({"findings": findings}), encoding="utf-8")
    if not no_ledger:
        state = {"version": 1, "events": [], "items": {}, "collected_until": UNTIL, "observed_at": NOW}
        (root / "activity.json").write_text(json.dumps(state), encoding="utf-8")
        (root / "_ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def activity(tasks):
    return {"window": {"since": "2026-09-21T00:00:00Z", "until": UNTIL}, "population": {"task_count": len(tasks)},
            "tasks": json.loads(json.dumps(tasks)), "late_arrivals": []}


def run(root, no_ledger, tasks, revision):
    store = DirStore(root)
    return component.prepare(SERIES, NOW, store, sample=lambda *_: activity(tasks), ledger=store.ledger, reports=[],
                             revision=revision, no_ledger=no_ledger, min_tasks=0)


def build(tmp_path, monkeypatch, no_ledger, tasks, rows, findings, total):
    """(the commit as long as `total` needs, the size of the uncut bundle `prepare` builds with it)."""
    with monkeypatch.context() as m:
        m.setattr(component, "BUDGET", UNCUT)
        for root in ("probe", "uncut"):
            seed(tmp_path / root, no_ledger, rows, findings)
        revision = "0" * (total - size(run(tmp_path / "probe", no_ledger, tasks, "")))
        return revision, size(run(tmp_path / "uncut", no_ledger, tasks, revision))


@labelled
@pytest.mark.parametrize(NAMES, ROWS)
def test_budget(tmp_path, monkeypatch, world, no_ledger, tasks, ledger_rows, prior_findings, bytes_before, expected_outcome, expected_tasks, expected_ledger_rows, expected_previous_finding_ids, expected_selected_task_count, expected_task_count, expected_previous_findings_total, expected_bytes_after):
    allure.dynamic.parameter("world", world)
    nolg = no_ledger == "yes"
    with allure.step(f"given a store and a sample whose bundle is {bytes_before} bytes before the cut"):
        sample, rows, findings, total = inputs(tasks, ledger_rows, prior_findings, bytes_before)
        revision, built = build(tmp_path, monkeypatch, nolg, sample, rows, findings, total)
        assert built == total
        root = tmp_path / "store"
        seed(root, nolg, rows, findings)
        before = snapshot(root)

    if expected_outcome == "refused":
        with allure.step("when `prepare` runs, then it refuses the run"), pytest.raises(component.OverBudget):
            run(root, nolg, sample, revision)
        with allure.step("then nothing is written"):
            assert snapshot(root) == before
        assert {expected_tasks, expected_ledger_rows, expected_previous_finding_ids, expected_selected_task_count,
                expected_task_count, expected_previous_findings_total, expected_bytes_after} == {"—"}
        return

    with allure.step("when `prepare` runs"):
        got = run(root, nolg, sample, revision)
    with allure.step(f"then the outcome is {expected_outcome}: the bundle is written and returned"):
        assert expected_outcome == "frozen"
        assert sorted(snapshot(root)) == sorted([*before, f"{KEY}/bundle.json"])
        assert DirStore(root).get(f"{KEY}/bundle.json") == got
    with allure.step(f"then tasks are {expected_tasks}"):
        assert [t["key"] for t in got["tasks"]] == names(expected_tasks)
    with allure.step(f"then ledger rows are {expected_ledger_rows}"):
        assert [r["key"] for r in got["ledger"]["rows"]] == names(expected_ledger_rows)
    with allure.step(f"then previous findings are {expected_previous_finding_ids}"):
        assert [f["id"] for f in got["previous_findings"]] == names(expected_previous_finding_ids)
    with allure.step(f"then selected_task_count is {expected_selected_task_count}"):
        assert got["selected_task_count"] == number(expected_selected_task_count)
    with allure.step(f"then task_count is {expected_task_count}"):
        assert got["ledger"]["population"]["task_count"] == number(expected_task_count)
    with allure.step(f"then previous_findings_total is {expected_previous_findings_total}"):
        assert got["previous_findings_total"] == number(expected_previous_findings_total)
    with allure.step(f"then the bundle is {expected_bytes_after} bytes"):
        assert size(got) == number(expected_bytes_after)


def test_command_exits_1_on_a_bundle_over_the_budget(tmp_path, monkeypatch, capsys):
    """The command cannot be given a commit, so the clone answers one that alone is over the budget."""
    seed(tmp_path / "store", True, [], [])
    monkeypatch.setattr(pipeline.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "0" * 60001))
    output = tmp_path / "out.json"

    code = pipeline.main(["prepare", "--no-ledger", "--store", str(tmp_path / "store"), "--output", str(output), "--now", NOW])

    out, err = capsys.readouterr()
    assert (code, out) == (1, "")
    assert err.splitlines()[-1].startswith(pipeline.FAILED)
    assert not output.exists() and snapshot(tmp_path / "store") == {}


# The comparison with the old member (unlabelled).

def old_member(tmp_path, no_ledger, tasks, revision):
    """The old member's `prepare`, its two subprocess calls answered here: `git rev-parse` gives the commit, and the
    activity component's `bundle` writes the row's sample. It reads no committed report: its root is a scratch path."""
    spec = importlib.util.spec_from_file_location("old_retro_pipeline_budget", REPO / "agents" / "retro_pipeline.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    old.ROOT = tmp_path / "tree" / "agents"

    def answer(*command, **_):
        if command[0] == "git":
            return revision + "\n"
        with open(command[command.index("--output") + 1], "w", encoding="utf-8") as f:
            json.dump(activity(tasks), f)
        return ""

    old.run = answer
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    args = Namespace(series=SERIES, now=NOW, min_tasks=0, no_ledger=no_ledger, output=str(work / "out.json"))
    old.prepare(args, old.Store(tmp_path / "old"), work)
    return json.loads((tmp_path / "old" / KEY / "bundle.json").read_text(encoding="utf-8"))


def shown(bundle):
    """What the two members are compared on: the three lists, the counters and the size."""
    return {"tasks": [t["key"] for t in bundle["tasks"]], "ledger_rows": [r["key"] for r in bundle["ledger"]["rows"]],
            "previous_finding_ids": [f["id"] for f in bundle["previous_findings"]],
            "selected_task_count": bundle["selected_task_count"], "task_count": bundle["ledger"]["population"]["task_count"],
            "previous_findings_total": bundle["previous_findings_total"], "bytes_after": size(bundle)}


def lists(tasks, rows, finding_ids, selected, task_count, total, bytes_after):
    return {"tasks": names(tasks), "ledger_rows": names(rows), "previous_finding_ids": names(finding_ids),
            "selected_task_count": selected, "task_count": task_count, "previous_findings_total": total, "bytes_after": bytes_after}


# row -> (the old member, the island): ruled `old`, because the page holds every bundle to the budget
DIFFERENCES = {
    # the old member cuts no `--no-ledger` bundle
    "⚖ a run with no ledger has the same budget": (lists("—", "—", "f2 … f31", 0, 0, 31, 92000), lists("—", "—", "f13 … f31", 0, 0, 31, 59000)),
    # the old member writes what no cut brings within the budget
    "⚖ a bundle no cut brings within the budget is refused": (lists("—", "—", "—", 0, 0, 1, 60005), "refused"),
}


@pytest.mark.parametrize(NAMES, ROWS)
def test_old_vs_new(request, tmp_path, monkeypatch, world, no_ledger, tasks, ledger_rows, prior_findings, bytes_before, expected_outcome, expected_tasks, expected_ledger_rows, expected_previous_finding_ids, expected_selected_task_count, expected_task_count, expected_previous_findings_total, expected_bytes_after):
    case = request.node.callspec.id
    nolg = no_ledger == "yes"
    sample, rows, findings, total = inputs(tasks, ledger_rows, prior_findings, bytes_before)

    revision, built = build(tmp_path, monkeypatch, nolg, sample, rows, findings, total)
    assert built == total
    seed(tmp_path / "new", nolg, rows, findings)
    try:
        new = shown(run(tmp_path / "new", nolg, sample, revision))
    except component.OverBudget:
        new = "refused"

    old_revision = revision if nolg else revision + "0" * len('"schema_version": 1, ')
    seed(tmp_path / "old", nolg, rows, findings)
    old_bundle = old_member(tmp_path, nolg, sample, old_revision)
    # the old member's size before its cut: its bundle with the three whole lists put back
    whole = {**old_bundle, "tasks": sample, "ledger": {**old_bundle["ledger"], "rows": component.ledger_window(rows, old_bundle["window"])["rows"]},
             "previous_findings": [{k: v for k, v in f.items() if k != "status"} for f in findings[-30:]]}
    assert size(whole) == total
    old = shown(old_bundle)

    if case in DIFFERENCES:
        assert (old, new) == DIFFERENCES[case]
    else:
        assert old == new


def test_differences_name_rows():
    assert set(DIFFERENCES) <= {r.id for r in ROWS}
