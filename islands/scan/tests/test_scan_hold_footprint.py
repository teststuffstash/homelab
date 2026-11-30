"""SCAN-HOLD-TRANSIENT, the footprint overlap (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `Does an in-progress issue's footprint hold an overlapping queued issue?`, id = the description
cell verbatim; every other header cell a parameter read through tests/page.py and decoded here. The recorded
`agent/in-progress` issues (#3884, #3886) become `agent/blocked`; #3448 and #3887 are overridden by value. The unit
line reaches standard input by a shell redirect from a file the case wrote. Unlabelled cases hold what the page
marks "unverified, no row".
"""

from __future__ import annotations

import json
import sys
import time

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "Does an in-progress issue's footprint hold an overlapping queued issue?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
PRS = json.loads((World(WORLD).dir / "pr-list.json").read_text("utf-8"))
HOLDER, QUEUED = 3448, 3887
NAMES, CASES = params(TABLES, QUESTION)
PR_NUMBER = 910001
STAMP = "%Y-%m-%dT%H:%M:%SZ"
RELEASED = f"report footprint-released {REPO}#{HOLDER}"
HELD = f"hold transient footprint {REPO}#{QUEUED} overlaps=#{HOLDER}"
UNIT = "unit {clause}|homelab|issue-3887|{cls} goal/x\n"


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def body_of(touches: str | None) -> str:
    line = "Origin: teststuffstash/homelab#1" if touches is None else f"Touches: {touches}"
    return f"---\n{line}\n---\n"


def board(labels: list[str], holder_touches: str | None, queued_touches: str | None, age_s: int, start: float | None = None) -> World:
    w = World(WORLD)
    for i, entry in enumerate(RECORDED):
        names = [x["name"] for x in entry["labels"]]
        if "agent/in-progress" in names:
            w.set("issue-list.json", (i, "labels"), labelled(entry, ["agent/blocked" if x == "agent/in-progress" else x for x in names]))
    h = INDEX[HOLDER]
    w.set("issue-list.json", (h, "labels"), labelled(RECORDED[h], labels))
    w.set("issue-list.json", (h, "body"), body_of(holder_touches))
    w.set("issue-list.json", (h, "updatedAt"), time.strftime(STAMP, time.gmtime((time.time() if start is None else start) - age_s)))
    w.set("issue-list.json", (INDEX[QUEUED], "body"), body_of(queued_touches))
    return w


def run(w: World, tmp_path, units: str, facts: dict | str | None, env: dict | None = None):
    path = tmp_path / "units.txt"
    path.write_text(units)
    f = tmp_path / "facts.json"
    if isinstance(facts, str):
        f.write_text(facts)
    elif facts is not None:
        f.write_text(json.dumps(facts))
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.holds.footprint", REPO, "--facts", str(f)]
    return w.run(argv, env={"UNITS": str(path), **(env or {})})


def clean_env(monkeypatch):
    for k in ("C4C5_PERSIST_S", "SCAN_FOOTPRINT_SH", "SCAN_ISSUE_BODY"):
        monkeypatch.delenv(k, raising=False)


def touches_of(cell: str) -> str | None:
    return None if cell == "no key" else ticks(cell)[0]


def numbers(cell: str) -> list[int] | None:
    return None if cell == "absent" else ([] if cell == "empty" else [int(x) for x in cell.split(",")])


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_footprint_hold(
    tmp_path, monkeypatch, world, pr3448_touches, pr3887_touches, the_unit_s_clause, the_unit_s_class, pr3448_labels, pr3448_updated,
    open_pr, live_workers, session_pods, fault, expected_lines, expected_exit,
):
    assert world == WORLD
    clean_env(monkeypatch)
    start = time.time()
    w = board(ticks(pr3448_labels), touches_of(pr3448_touches), touches_of(pr3887_touches), int(pr3448_updated.removesuffix(" s")), start)
    if open_pr != "none":
        w.add("pr-list.json", (), copy_of=0, changes={("number",): PR_NUMBER, ("body",): ticks(open_pr)[0]})
    if fault != "none":
        assert fault == "the open pull request list read fails"
        w.fault("pr-list.json", "fail")
    facts = {k: v for k, v in (("live_workers", numbers(live_workers)), ("session_pods", numbers(session_pods))) if v is not None}
    line = UNIT.format(clause=ticks(the_unit_s_clause)[0], cls=ticks(the_unit_s_class)[0])
    r = run(w, tmp_path, line, facts)
    assert r.rc == int(expected_exit)
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert r.stderr.startswith("UNREADABLE: ") and len(r.stderr.strip().splitlines()) == 1
        return
    want = [{"released": RELEASED, "held": HELD, "the unit": line.rstrip("\n")}[t.strip()] for t in expected_lines.split(";")]
    assert r.stdout.splitlines() == want


# --- unverified, no row ---

GOOD = {"live_workers": [HOLDER], "session_pods": []}


def default_board(**kw) -> World:
    return board(["agent/in-progress"], "islands/scan/src/scan_island/scan/", "islands/scan/src/scan_island/scan/walk.py", kw.get("age", 2000))


def test_passes_other_lines_unchanged_in_order(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    lines = [
        "hold transient pr-cap-per-base teststuffstash/homelab#1 x",
        "unit queued-dispatch|homelab|issue-3887|build goal/x",
        "unit queued-dispatch|homelab|issue-3887|goal goal/x",
        "not a unit line",
    ]
    r = run(default_board(), tmp_path, "\n".join(lines) + "\n", GOOD)
    assert r.rc == 0
    assert r.stdout.splitlines() == [lines[0], HELD, lines[2], lines[3]]


def test_unit_whose_issue_is_not_listed_is_unchanged(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    line = "unit queued-dispatch|homelab|issue-999999|build goal/x"
    r = run(default_board(), tmp_path, line + "\n", GOOD)
    assert r.rc == 0
    assert r.stdout.splitlines() == [line]


def test_refused_body_reads_as_everything(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    w = default_board()
    w.set("issue-list.json", (INDEX[HOLDER], "body"), "---\nTouches: a.md\nTouches: a.md\n---\n")
    r = run(w, tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), GOOD)
    assert r.rc == 0
    assert r.stdout.splitlines() == [HELD]


@pytest.mark.parametrize("holder, queued", [("", "docs/intake/scan.md"), ("docs/intake/scan.md", ""), ("  ", "docs/intake/scan.md"), ("docs/intake/scan.md", "  ")])
def test_bare_touches_reads_as_everything(tmp_path, monkeypatch, holder, queued):
    clean_env(monkeypatch)
    w = default_board()
    w.set("issue-list.json", (INDEX[HOLDER], "body"), body_of(holder))
    w.set("issue-list.json", (INDEX[QUEUED], "body"), body_of(queued))
    r = run(w, tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), GOOD)
    assert r.rc == 0
    assert r.stdout.splitlines() == [HELD]


def test_five_field_unit_is_held(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    r = run(default_board(), tmp_path, "unit queued-dispatch|homelab|issue-3887|build|3879 goal/x\n", GOOD)
    assert r.rc == 0
    assert r.stdout.splitlines() == [HELD]


def two_in_progress(tmp_path, facts) -> tuple:
    w = default_board()
    i = INDEX[3884]
    w.set("issue-list.json", (i, "labels"), labelled(RECORDED[INDEX[HOLDER]], ["agent/in-progress"]))
    w.set("issue-list.json", (i, "body"), body_of("islands/scan/src/scan_island/scan/"))
    w.set("issue-list.json", (i, "updatedAt"), time.strftime(STAMP, time.gmtime(time.time() - 2000)))
    return run(w, tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), facts)


def test_two_released_in_number_order(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    r = two_in_progress(tmp_path, {"live_workers": [], "session_pods": []})
    assert r.rc == 0
    assert r.stdout.splitlines() == [
        f"report footprint-released {REPO}#3448",
        f"report footprint-released {REPO}#3884",
        UNIT.format(clause="queued-dispatch", cls="build").rstrip("\n"),
    ]


def test_two_holding_overlaps_in_number_order(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    r = two_in_progress(tmp_path, {"live_workers": [3448, 3884], "session_pods": []})
    assert r.rc == 0
    assert r.stdout.splitlines() == [f"hold transient footprint {REPO}#3887 overlaps=#3448,#3884"]


def test_footprint_script_failure_is_unreadable(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    script = tmp_path / "fp.sh"
    script.write_text("fp_conflict() { return 2; }\n")
    r = run(default_board(), tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), {"live_workers": [], "session_pods": []}, {"SCAN_FOOTPRINT_SH": str(script)})
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ")


def test_persist_not_an_integer_is_unreadable(tmp_path, monkeypatch):
    clean_env(monkeypatch)
    r = run(default_board(), tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), GOOD, {"C4C5_PERSIST_S": "soon"})
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ")


@pytest.mark.parametrize("facts", [None, "not json", {"session_pods": []}], ids=["missing", "not-json", "lacks-live-workers"])
def test_bad_facts_file_is_unreadable(tmp_path, monkeypatch, facts):
    clean_env(monkeypatch)
    r = run(default_board(), tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), facts)
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ")
