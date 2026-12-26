"""RETRO-REPORT-FLOOR comparison (unlabelled): the five replay family rows, then the old member and the new
component on the nine cases' texts, then the boundary and definition inputs. A difference needs a rulings.json entry."""

import hashlib

import pytest
from conftest import family_rows
from old_member import old_floor_outcome
from rulings import check
from test_report_floor import ROWS, make_text

from retro_island.report_floor import is_reason, report_floor

REQ = "RETRO-REPORT-FLOOR"
FAMILY = "retro-cell-report"


def new_outcome(text, kind):
    r = report_floor(text, kind)
    return r if is_reason(r) else "report sha256:" + hashlib.sha256(r.encode()).hexdigest()


@pytest.mark.parametrize("case", ["present", "missing", "skeleton", "multi-block", "longlog"])
def test_family_row(case):
    rows = family_rows(f"{FAMILY}/{case}")
    key = f"{FAMILY}-{case}"
    old = "missing" if key not in rows else ("green" if rows[key] else "red")
    check(REQ, f"{case} (family row)", old, "green")


@pytest.mark.parametrize("world, input, kind, expected_report, expected_reason, expected_rc", ROWS)
def test_old_vs_new(request, tmp_path, world, input, kind, expected_report, expected_reason, expected_rc):
    text = make_text(input)
    check(REQ, request.node.callspec.id, old_floor_outcome(tmp_path, text, kind), new_outcome(text, kind))


def test_boundary_19_and_20(tmp_path):
    for n, kind in ((20, "report"), (19, "report")):
        text = "".join(f"line {i}\n" for i in range(n))
        check(REQ, repr(text), old_floor_outcome(tmp_path, text, kind), new_outcome(text, kind))


def test_definitions_match_old(tmp_path):
    filler = "".join(f"c {i}\n" for i in range(20))
    cases = [
        ("report", ""),
        ("report", "\n\n  \n"),
        ("report", "  # indented counts\n" + filler[:-4]),
        ("log", f"BEGIN-RETRO-REPORT\n{filler}"),  # two-marker rule: BEGIN only
        ("log", "BEGIN-RETRO-REPORT\nBEGIN-RETRO-REPORT\nx\n"),  # two BEGINs, no END
        ("log", f"END-RETRO-REPORT\n{filler}BEGIN-RETRO-REPORT\n"),  # END precedes every BEGIN → empty
        ("log", f"BEGIN-RETRO-REPORT\nEND-RETRO-REPORT\n{filler}"),
        ("log", f"x BEGIN-RETRO-REPORT\n{filler}END-RETRO-REPORT y\n"),  # marker strings anywhere in a line
        ("log", f"BEGIN-RETRO-REPORT\n{filler.rstrip()}\nEND-RETRO-REPORT\n"),
        # bare \r / \f / U+2028 are not line breaks for the old awk/grep member
        ("log", "BEGIN-RETRO-REPORT\n" + "progress 10%\rprogress 100%\n" * 10 + "x\n" * 5 + "END-RETRO-REPORT\n"),
        ("log", "BEGIN-RETRO-REPORT\n" + "a\fb\n" * 10 + "x\n" * 5 + "END-RETRO-REPORT\n"),
        ("log", "BEGIN-RETRO-REPORT\n" + "a b\n" * 10 + "x\n" * 5 + "END-RETRO-REPORT\n"),
        ("report", "a\rb\n" * 10 + "x\n" * 5),
    ]
    for kind, text in cases:
        check(REQ, repr(text), old_floor_outcome(tmp_path, text, kind), new_outcome(text, kind))
    assert report_floor("END-RETRO-REPORT\nBEGIN-RETRO-REPORT\n", "log") == "empty"
    cr = "BEGIN-RETRO-REPORT\n" + "progress 10%\rprogress 100%\n" * 10 + "x\n" * 5 + "END-RETRO-REPORT\n"
    assert report_floor(cr, "log") == "under-floor: 15 content lines < 20"
