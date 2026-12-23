"""RETRO-RECONCILE-RUN (specs/reconcile.md) — no world. One case per row of the page's table: every input is a cell of
the row or a constant its legend names, and the one call is `main` of the command over a store directory. GitHub is
the one callable the command is given; nothing here reaches GitHub or the bucket."""

import hashlib
import json

import allure
import pytest
from conftest import rule

from retro_island.findings_identity import finding_id
from retro_island.pipeline import main

pytestmark = rule("RETRO-RECONCILE-RUN")

NOW = "2026-12-23T07:30:00Z"
FAILED = "retro pipeline failed: "
URL = "https://github.com/o/r/issues/1"
EVIDENCE = ["https://example.com/e"]
OPEN = {"state": "open", "merged_at": None, "updated_at": "2026-12-20T00:00:00Z", "labels": []}
PUBLICATIONS = {"p1": "platform/runs/20261214T000000Z/publication.json", "p2": "platform/runs/20261221T000000Z/publication.json"}
NONE_ERROR = "no report carries a valid retro-findings-json block: opus: report requires exactly one retro-findings-json block"
HEADERS = "world, publications, held, decisions, issue, expected_exit, expected_stdout, expected_findings, expected_dispositions, expected_occurrences, expected_work, expected_defects, expected_reads, expected_error"

ROWS = [
    ("no publication writes nothing", "—", "—", "—", "—", "open", 0, "no published findings to reconcile", "—", "—", "—", "—", "—", 0, "—"),
    ("a published finding is written", "—", "p1: opus = a", "—", "—", "open", 0, "reconciled platform: 1 findings, 0 report defects", "a", "insufficient_evidence", "1", "open", "none", 1, "—"),
    ("a later publication adds a finding and an occurrence", "—", "p1: opus = a; p2: opus = a+b", "—", "—", "open", 0, "reconciled platform: 2 findings, 0 report defects", "a, b", "insufficient_evidence, insufficient_evidence", "2, 1", "open, open", "none", 1, "—"),
    ("a run over the same publication adds nothing", "—", "p1: opus = a", "a", "—", "open", 0, "reconciled platform: 1 findings, 0 report defects", "a", "insufficient_evidence", "1", "open", "none", 1, "—"),
    ("a held finding no publication names is kept", "—", "p1: opus = b", "a", "—", "open", 0, "reconciled platform: 2 findings, 0 report defects", "a, b", "insufficient_evidence, insufficient_evidence", "1, 1", "open, open", "none", 1, "—"),
    ("a report with no block is a recorded defect", "—", "p1: opus = a, goose = none", "—", "—", "open", 0, "reconciled platform: 1 findings, 1 report defects", "a", "insufficient_evidence", "1", "open", "goose", 1, "—"),
    ("no report parses, and the held state stays", "—", "p1: opus = none", "a", "—", "open", 1, "—", "—", "—", "—", "—", "—", 0, NONE_ERROR),
    ("the seat's decision decides its finding", "—", "p1: opus = a", "—", "a: verified", "open", 0, "reconciled platform: 1 findings, 0 report defects", "a", "verified", "1", "open", "none", 1, "—"),
    ("⚖ a decision for no finding is ignored", "—", "p1: opus = a", "—", "b: verified", "open", 0, "reconciled platform: 1 findings, 0 report defects", "a", "insufficient_evidence", "1", "open", "none", 1, "—"),
    ("a decision without a URL refuses the run", "—", "p1: opus = a", "a", "a: evidence not-a-url", "open", 1, "—", "—", "—", "—", "—", "—", 0, "decision evidence must be URLs"),
    ("⚖ a decision the seat removed is gone", "—", "p1: opus = a", "a, verified", "—", "open", 0, "reconciled platform: 1 findings, 0 report defects", "a", "insufficient_evidence", "1", "open", "none", 1, "—"),
    ("⚖ a GitHub that gives no answer does not refuse the run", "—", "p1: opus = a", "—", "—", "no answer", 0, "reconciled platform: 1 findings, 0 report defects", "a", "insufficient_evidence", "1", "error", "none", 1, "—"),
    ("⚖ a URL two findings name is read once", "—", "p1: opus = a+b", "—", "—", "open", 0, "reconciled platform: 2 findings, 0 report defects", "a, b", "insufficient_evidence, insufficient_evidence", "1, 1", "open, open", "none", 1, "—"),
    ("a held state that is not JSON is never a first run", "—", "p1: opus = a", "not json", "—", "open", 1, "—", "—", "—", "—", "—", "—", 0, "the store's failure"),
]


def candidate(letter):
    return {"mechanism": letter, "surface": "s", "summary": "x", "evidence": list(EVIDENCE), "related_work": [URL]}


def markdown(kind):
    if kind == "none":
        return "# report\n"
    letters = kind.split("+")
    envelope = {"schema_version": 1, "findings": [candidate(c) for c in letters]}
    return "# report\n```retro-findings-json\n" + json.dumps(envelope) + "\n```\n"


def decision_of(cell):
    """(letter, decision) of a `decisions` cell, or None."""
    if cell == "—":
        return None
    letter, what = cell.split(": ", 1)
    if what == "verified":
        return letter, {"disposition": "verified", "evidence": list(EVIDENCE)}
    return letter, {"disposition": "verified", "evidence": [what.removeprefix("evidence ")]}


def held_state(cell):
    letter = "a"
    finding = dict(candidate(letter), id=finding_id(letter, "s"), first_seen_at="2026-12-01T00:00:00Z", decision={})
    finding["occurrences"] = [{"model": "opus", "report": hashlib.sha256(markdown("a").encode()).hexdigest(), "summary": "x", "evidence": list(EVIDENCE)}]
    if cell == "a, verified":
        finding["decision"] = decision_of("a: verified")[1]
    return {"schema_version": 1, "findings": [finding], "checked_at": "2026-12-01T00:00:00Z"}


def lay_out(root, publications, held, decisions):
    platform = root / "platform"
    platform.mkdir(parents=True)
    if publications != "—":
        for part in publications.split("; "):
            name, reports = part.split(": ", 1)
            body = {m.strip(): markdown(k.strip()) for m, k in (r.split(" = ") for r in reports.split(", "))}
            path = root / PUBLICATIONS[name]
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"reports": body}))
    if held == "not json":
        (platform / "findings.json").write_text("not json")
    elif held != "—":
        (platform / "findings.json").write_text(json.dumps(held_state(held)))
    given = decision_of(decisions)
    if given:
        letter, d = given
        (platform / "decisions.json").write_text(json.dumps({finding_id(letter, "s"): d}))


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def cells_of(state) -> dict:
    """The five cells of a written state, as the legend reads them."""
    ids = {finding_id(c, "s"): c for c in "ab"}
    found = sorted(state["findings"], key=lambda f: ids[f["id"]])

    def work(f):
        w = f["reconciliation"]["work"][URL]
        return "error" if set(w) == {"error"} else "open" if w == OPEN else "other"

    return {
        "findings": ", ".join(ids[f["id"]] for f in found),
        "dispositions": ", ".join(f["reconciliation"]["disposition"] for f in found),
        "occurrences": ", ".join(str(len(f["occurrences"])) for f in found),
        "work": ", ".join(work(f) for f in found),
        "defects": ", ".join(d["model"] for d in state["report_defects"]) or "none",
    }


def run(tmp_path, capsys, publications, held, decisions, issue):
    root = tmp_path / "store"
    lay_out(root, publications, held, decisions)
    before = snapshot(root)
    reads = []

    def get(path, query):
        reads.append((path, query))
        if issue == "no answer":
            return None, None
        return 200, json.dumps({"state": "open", "updated_at": "2026-12-20T00:00:00Z", "labels": [], "title": "t", "body": "text"})

    code = main(["reconcile", "--series", "platform", "--store", str(root), "--now", NOW], get)
    out, err = capsys.readouterr()
    return code, out, err, root, before, reads


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_reconcile_run(tmp_path, capsys, world, publications, held, decisions, issue, expected_exit, expected_stdout, expected_findings, expected_dispositions, expected_occurrences, expected_work, expected_defects, expected_reads, expected_error):
    allure.dynamic.parameter("world", world)
    code, out, err, root, before, reads = run(tmp_path, capsys, publications, held, decisions, issue)
    assert code == expected_exit
    assert out == ("" if expected_stdout == "—" else expected_stdout + "\n")
    assert len(reads) == expected_reads
    assert all(path == "/repos/o/r/issues/1" for path, _ in reads)
    lines = err.splitlines()
    failed = [ln for ln in lines if ln.startswith(FAILED)]
    if expected_error == "—":
        assert failed == []
    elif expected_error == "the store's failure":
        assert failed == lines[-1:] and len(failed[0]) > len(FAILED)
    else:
        assert failed == lines[-1:] == [FAILED + expected_error]
    after = snapshot(root)
    if expected_findings == "—":
        assert after == before
        return
    assert {k for k in after if after[k] != before.get(k)} == {"platform/findings.json"}
    state = json.loads(after["platform/findings.json"])
    assert state["checked_at"] == NOW
    cells = cells_of(state)
    assert cells["findings"] == expected_findings
    assert cells["dispositions"] == expected_dispositions
    assert cells["occurrences"] == expected_occurrences
    assert cells["work"] == expected_work
    assert cells["defects"] == expected_defects
    for d in state["report_defects"]:
        assert d["report"] == hashlib.sha256(markdown("none").encode()).hexdigest()

