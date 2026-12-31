"""specs/sitting.md — one rule()-labelled case per row of INTAKE-SITTING-MASK; every case runs the launcher.

The chassis (the launcher copy, the recording stubs, the answer blocks) is `test_sitting.py`'s. What masks is the
`mask_page` of the pinned snippets release itself: the wheel `_snippets_fetch` of gateway/scripts/lib/snippets.sh
fetches and verifies against its sha256, extracted, handed to the launcher through `INTAKE_SNIPPETS_DIR`. A
release that cannot be fetched or verified fails every case. Parameters are the table cells verbatim.
"""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path

import allure
import pytest

import decl
from conftest import rule
from test_sitting import D1, ISSUE, REQUEST_Q, _claim, _posts, _sitting

MARKS = rule("INTAKE-SITTING-MASK")

T = ["| description | n | out? |", "|---|---|---|", "| alpha case | 1 | a |", "| beta case | 2 | b |"]
U = [line.replace("alpha case", "gamma case").replace("beta case", "delta case") for line in T]


def _indented(lines: list[str]) -> list[str]:
    return [f"   {line}" for line in lines]


AT_MARGIN = "Table T, its four lines at the margin"
INDENTED = "the line `1. Add the table:`, an empty line, then Table T, each of its lines indented three spaces"
FENCED = ("a line of four backticks and the word `markdown`; the lines `# Page`, `## Requirement index` and `### X-Y`, "
          "an empty line between them; Table T at the margin; a line of four backticks")
QUOTED = "the line `> #### Sub`, then Table T, each of its lines after `> `"
TWO = ("Table T at the margin, an empty line, the line `2. Then:`, an empty line, then Table U, each of its lines "
       "indented three spaces")
NO_SEPARATOR = "Table T at the margin without its separator line: its header line, then its two rows"
ONE_OF_TWO = "Table T at the margin, whole; an empty line; then Table U at the margin without its separator line"
NO_TABLE = ("one line of prose, an empty line, then a table at the margin whose header's first cell is `Requirement`, "
            "with its separator line and one row")
# `the spec section holds` → its lines
SECTION = {
    AT_MARGIN: T,
    INDENTED: ["1. Add the table:", "", *_indented(T)],
    FENCED: ["````markdown", "# Page", "", "## Requirement index", "", "### X-Y", *T, "````"],
    QUOTED: ["> #### Sub", *(f"> {line}" for line in T)],
    TWO: [*T, "", "2. Then:", "", *_indented(U)],
    NO_SEPARATOR: [T[0], *T[2:]],
    ONE_OF_TWO: [*T, "", U[0], *U[2:]],
    NO_TABLE: ["One line of prose.", "", "| Requirement | section |", "|---|---|", "| X-Y | here |"],
}

FIRST = "as the first row"
SIXTH = "as the sixth row"
MASKED_T = "holds `r1.1` and `r1.2`; holds neither `alpha case` nor `beta case`"
MASKED_TWO = ("holds `r1.1`, `r1.2`, `r2.1` and `r2.2`; holds none of `alpha case`, `beta case`, `gamma case`, "
              "`delta case`")
NO_PASS = "none: no pass 1 runs"
# `masked page?` → (what it holds, what it does not); None = no pass 1 runs
MASKED = {MASKED_T: (["r1.1", "r1.2"], ["alpha case", "beta case"]),
          MASKED_TWO: (["r1.1", "r1.2", "r2.1", "r2.2"], ["alpha case", "beta case", "gamma case", "delta case"]),
          NO_PASS: None}
ASKED = "yes: one `POST http://gw.test/sessions` with `<task>` = `intake-gateway-<day>-lens-rows-1`"
NOT_ASKED = "no: the request after the unit lens's is the repair's first, `<task>` = `intake-gateway-<day>-repair`"


def _record(status: str) -> str:
    return f'`{{"lens": "rows", "unit": 1, "status": "{status}", "runs": 0, "rail": "", "model": ""}}`'


RECORD_1_OF_1 = _record("failed: the mask left 1 of 1 description tables of #7 unkeyed")
RECORD_1_OF_2 = _record("failed: the mask left 1 of 2 description tables of #7 unkeyed")
RECORD_SKIP = _record("skipped: #7 carries no description-keyed spec table (nothing to mask)")
LINE_1_OF_1 = "`⚠ island-intake: rows lens 1 — the mask left 1 of 1 description tables of #7 unkeyed`"
LINE_1_OF_2 = "`⚠ island-intake: rows lens 1 — the mask left 1 of 2 description tables of #7 unkeyed`"

RULED_AND_HELD_BOTH = (f"INTAKE-RULED: {ISSUE} queue -\n"
                       f"INTAKE-HOLD: {ISSUE} add=agent-fix,agent/queued\n"
                       f"unit: {ISSUE} base=0123456789abcdef\n"
                       f"rows: {ISSUE} base=0123456789abcdef\n")


@pytest.fixture(scope="module")
def snippets(tmp_path_factory) -> Path:
    """The pinned release, extracted: the launcher's own fetch-and-verify. Fails (never skips) without it."""
    r = subprocess.run(["bash", "-c", '. gateway/scripts/lib/snippets.sh && _snippets_fetch && '
                        'printf "%s\\n" "${SNIPPETS_WHEEL_LOCAL#file://}"'],
                       cwd=decl.REPO, capture_output=True, text=True, check=False, timeout=900)
    assert r.returncode == 0, f"the pinned snippets release is not available: {r.stderr}"
    out = tmp_path_factory.mktemp("snippets")
    with zipfile.ZipFile(r.stdout.strip().splitlines()[-1]) as wheel:
        wheel.extractall(out)
    return out


HEADER = ("description", "the_spec_section_holds", "expected_masked_page", "expected_rows_lens_asked_for",
          "expected_lens_record", "expected_stdout_line")


def _row(desc: str, *cells):
    return pytest.param(desc, *cells, marks=MARKS, id=desc.removesuffix(" ⚖"))


@pytest.mark.parametrize(HEADER, [
    _row("at-the-margin", AT_MARGIN, MASKED_T, ASKED, "—", "—"),
    _row("indented-under-a-list-item", INDENTED, FIRST, FIRST, "—", "—"),
    _row("fenced-page-with-its-own-headings ⚖", FENCED, FIRST, FIRST, "—", "—"),
    _row("in-a-quote", QUOTED, FIRST, FIRST, "—", "—"),
    _row("one-table-indented-among-two", TWO, MASKED_TWO, FIRST, "—", "—"),
    _row("header-without-separator ⚖", NO_SEPARATOR, NO_PASS, NOT_ASKED, RECORD_1_OF_1, LINE_1_OF_1),
    _row("one-of-two-unkeyed ⚖", ONE_OF_TWO, SIXTH, SIXTH, RECORD_1_OF_2, LINE_1_OF_2),
    _row("no-decision-table ⚖", NO_TABLE, SIXTH, SIXTH, RECORD_SKIP, "none"),
])
def test_what_pass_1_is_given(description, the_spec_section_holds, expected_masked_page,
                              expected_rows_lens_asked_for, expected_lens_record, expected_stdout_line,
                              snippets: Path, tmp_path: Path) -> None:
    allure.dynamic.title(description)
    masked_cell = {FIRST: MASKED_T, SIXTH: NO_PASS}.get(expected_masked_page, expected_masked_page)
    asked_cell = {FIRST: ASKED, SIXTH: NOT_ASKED}.get(expected_rows_lens_asked_for, expected_rows_lens_asked_for)
    with allure.step(f"Given: the body's spec section holds {the_spec_section_holds}"):
        body = "\n".join(["## Deliverable", "One line of prose.", "## Spec changes",
                          *SECTION[the_spec_section_holds], "## Out of scope", "One line of prose."])
        plan = {"answers": {}, "default_answer": (200, D1), "claude": {"1": [RULED_AND_HELD_BOTH, 0]},
                "codex": {}, "issue_body": f"# gateway: one unruled input\n\n{body}"}
    with allure.step("When: the launcher runs a sitting with REVIEW=review-repair"):
        r, events, receipt, days = _sitting(tmp_path, plan, review="review-repair",
                                            extra_env={"INTAKE_SNIPPETS_DIR": str(snippets)})

    rows_runs = [e for e in events if e["program"] == "claude" and "Rows review" in (e.get("prompt") or "")]
    with allure.step(f"Then: masked page? = {masked_cell}"):
        if MASKED[masked_cell] is None:
            assert rows_runs == []
        else:
            assert rows_runs, r.stdout
            page = rows_runs[0]["masked"]
            assert page is not None, r.stdout
            holds, lacks = MASKED[masked_cell]
            assert [k for k in holds if k not in page] == [], page
            assert [d for d in lacks if d in page] == [], page

    bodies = [events[i]["body"] for i in _posts(events)]
    tasks = [json.loads(b)["task"] for b in bodies]
    mine = [t for t in tasks if "-lens-rows-" in t]
    with allure.step(f"Then: rows lens asked for? = {asked_cell}"):
        if asked_cell == ASKED:
            assert mine in [[f"intake-gateway-{d}-lens-rows-1"] for d in days], tasks
        else:
            assert mine == [], tasks
            after = next(i for i, t in enumerate(tasks) if t.endswith("-lens-unit-0")) + 1
            assert bodies[after] in [REQUEST_Q.replace("<task>", f"intake-gateway-{d}-repair") for d in days], tasks

    assert receipt is not None, r.stdout
    if expected_lens_record != "—":
        _claim("lens record?", [e for e in receipt["review"]["lenses"] if e["lens"] == "rows"],
               [json.loads(expected_lens_record.strip("`"))])
    if expected_stdout_line == "none":
        with allure.step("Then: stdout line? = none"):
            assert [x for x in r.stdout.splitlines() if x.startswith("⚠ island-intake: rows lens")] == []
    elif expected_stdout_line != "—":
        line = expected_stdout_line.strip("`")
        with allure.step(f"Then: stdout line? = {line}"):
            assert line in r.stdout.splitlines(), r.stdout
