"""Every row of specs/own-verdict.md, run as the command against world `own-verdict`.

The case id is the row's description cell and its parameters are the row's cells. Each case also
checks the exact calls made.
"""

from __future__ import annotations

import re
import subprocess
import sys

import allure
import pytest

from .page import tables
from .rules import SPECS, rule
from .world import OWN, REPO, World, reads

TABLES = tables(SPECS / "own-verdict.md")
COVERED: set[str] = set()
DAY = "2026-12-18T"
CR, APPROVED = "CHANGES_REQUESTED", "APPROVED"


def rows(question: str):
    """One case per row of the table under `question`, labelled with the requirement it stands under."""
    table = TABLES[question]
    COVERED.add(question)

    def apply(fn):
        cases = [pytest.param(*row[1:], id=row[0]) for row in table.rows]
        return rule(table.rule_id)(allure.epic("own-verdict")(pytest.mark.parametrize(table.argnames, cases)(fn)))

    return apply


def at(clock: str) -> str:
    return f"{DAY}{clock}Z"


def unticked(cell: str) -> str:
    return cell.strip("`")


def optional(cell: str) -> str | None:
    return None if cell == "null" else cell


def then(claim: str, actual, expected) -> None:
    with allure.step(f"Then: {claim} = {expected}"):
        assert actual == expected


def given(text: str):
    return allure.step(f"Given: {text}")


# -- REVIEW-VERDICT-CONTENT ----------------------------------------------------------------------
@rows("Which commit is the content commit?")
def test_content_commit(world, a, b, expected_content_commit, tmp_path):
    state = World(world, 4673)
    made = []
    with given(f"A is {a}; B is {b}"):
        for index, cell in enumerate((a, b)):
            parts = re.fullmatch(r"([12])p, (\d\d:\d\d:\d\d)(?:, headline `(.*)`)?", cell)
            made.append(parts[2])
            state.set_commit(index, parents=int(parts[1]), at=at(parts[2]), headline=parts[3])
    run = state.run(tmp_path)
    index = "AB".index(expected_content_commit)
    then("content_commit", run.answer["content_commit"], state.view["commits"][index]["oid"])
    # The recorded CHANGES_REQUESTED (06:47:34, shown on A) stands by time or by place: then the edits are read.
    refusal_stands = made[index] <= "06:47:34" or made[0] >= made[index]
    then("calls", sorted(run.calls), reads(edits=refusal_stands))


# -- REVIEW-OWN-LIVE -----------------------------------------------------------------------------
def review_cells(cell: str) -> list[tuple[str, str, str]]:
    if cell == "none":
        return []
    out = []
    for part in cell.split("; "):
        login, state, clock = part.split(" ")
        out.append((OWN if login == "own" else unticked(login), state, at(clock)))
    return out


@rows("Does an own verdict hold the review back?")
def test_own_verdict_holds(world, reviews, shown_on, later_commit, expected_answer, expected_edits_read,
                           tmp_path):  # fmt: skip
    state = World(world, 4673)
    with given(f"reviews {reviews}, shown on {shown_on}, later commit {later_commit}"):
        wanted = review_cells(reviews)
        state.set_reviews(wanted)
        if shown_on != "—":
            [own] = [r for r in state.view["reviews"] if r["author"]["login"] == OWN and r["state"] != "COMMENTED"]
            own["commit"]["oid"] = state.oid(unticked(shown_on))
        if later_commit != "—":
            parents, clock = later_commit.split(", ")
            assert parents == "two parents"
            state.add_commit("a" * 40, parents=2, at=at(clock))
    run = state.run(tmp_path)
    then("answer", run.answer["answer"], expected_answer)
    then("calls", sorted(run.calls), reads(edits={"yes": True, "no": False}[expected_edits_read]))


# -- REVIEW-OWN-MOVED ----------------------------------------------------------------------------
@rows("Does a verdict GitHub moved still stand?")
def test_moved_verdict(world, own_verdict, shown_on, m, body_edit, expected_answer, expected_diffs_read,
                       tmp_path):  # fmt: skip
    state = World(world, 4673)
    merge = "a" * 40
    with given(f"own {own_verdict} at 08:00:00 shown on {shown_on}, M {m}, newest edit {body_edit}"):
        if m == "present":
            state.add_commit(merge, parents=2, at=at("09:20:00"))
        shown = merge if shown_on == "M" else state.oid(unticked(shown_on))
        state.set_reviews([(OWN, own_verdict, at("08:00:00"))], shown_on=shown)
        if body_edit != "07:07:53":
            state.add_edits([at(body_edit)])
    run = state.run(tmp_path)
    then("answer", run.answer["answer"], expected_answer)
    then("diffs read", sum(c.startswith("diff ") for c in run.calls), int(expected_diffs_read))
    then("calls", sorted(run.calls), reads(edits=own_verdict == CR))


# -- REVIEW-OWN-SAMEPATCH ------------------------------------------------------------------------
def change_content_diff(state: World, content: str, cell: str) -> None:
    if cell == "as recorded":
        return
    if cell == "hunk starts at line 26, not 16; other blob ids":
        state.change_diff(content, "@@ -16,7 +16,7 @@", "@@ -26,7 +26,7 @@")
        state.change_diff(content, "index 634c5f7e81..2cddae2f4d", "index 1111111111..2222222222")
    elif cell == "the added line says `2.4.30`, not `2.4.29`":
        state.change_diff(content, "+    targetRevision: 2.4.29", "+    targetRevision: 2.4.30")
    elif cell == "the added line has two more leading spaces":
        state.change_diff(content, "+    targetRevision", "+      targetRevision")
    else:
        raise ValueError(f"unknown diff cell: {cell}")


@rows("Does a verdict survive a rebase?")
def test_same_patch(world, its_state, diff_at_content, body_edit, expected_answer, expected_matched, tmp_path):
    state = World(world, 4687)
    content, older = state.oid("c3622af9"), state.oid("1d860ca4")
    with given(f"the verdict on 1d860ca4 is {its_state}; diff at content {diff_at_content}; edit {body_edit}"):
        state.review_at("2026-12-20T16:46:50Z")["state"] = "DISMISSED"
        state.review_at("2026-12-20T11:38:22Z")["state"] = its_state
        change_content_diff(state, content, diff_at_content)
        if body_edit != "never":
            state.add_edits([body_edit])
    run = state.run(tmp_path)
    matched = optional(unticked(expected_matched))
    then("answer", run.answer["answer"], expected_answer)
    then("matched_commit", run.answer["matched_commit"], matched and older)
    then("calls", sorted(run.calls),
         reads(edits=matched is not None and its_state == CR, diffs=(older[:8], content[:8])))  # fmt: skip


# -- REVIEW-OWN-EDIT -----------------------------------------------------------------------------
def edit_cells(cell: str) -> list[str]:
    return [] if cell == "none" else [at(clock) for clock in cell.split("; ")]


@rows("Does a body edit re-open the review?")
def test_body_edit(world, own_verdict, body_edits, expected_answer, expected_floor, tmp_path):
    state = World(world, 4673)
    with given(f"own {own_verdict} at 09:10:19; later body edits {body_edits}"):
        state.set_reviews([(OWN, own_verdict, at("09:10:19"))], shown_on=state.oid("70575913"))
        state.add_edits(edit_cells(body_edits))
    run = state.run(tmp_path)
    floor = optional(expected_floor)
    then("answer", run.answer["answer"], expected_answer)
    then("floor", run.answer["floor"], floor and at(floor))
    then("calls", sorted(run.calls), reads(edits=own_verdict == CR))


# -- REVIEW-OWN-ANOMALY --------------------------------------------------------------------------
@rows("Was every earlier verdict answered?")
def test_anomaly(world, standing_verdicts, body_edits, expected_answer, expected_edits_read, tmp_path):
    state = World(world, 4673)
    with given(f"standing verdicts {standing_verdicts}; later body edits {body_edits}"):
        wanted = [(OWN, v.split(" ")[0], at(v.split(" ")[1])) for v in standing_verdicts.split("; ")]
        state.set_reviews(wanted, shown_on=state.oid("70575913"))
        state.add_edits(edit_cells(body_edits))
    run = state.run(tmp_path)
    then("answer", run.answer["answer"], expected_answer)
    then("calls", sorted(run.calls), reads(edits={"yes": True, "no": False}[expected_edits_read]))


# -- REVIEW-OWN-UNREADABLE -----------------------------------------------------------------------
def change(state: World, cell: str) -> None:
    if cell == "—":
        return
    if cell == "both commits have two parents":
        for index, commit in enumerate(state.view["commits"]):
            state.set_commit(index, parents=2, at=commit["committedDate"])
    elif cell == "the own verdicts are CHANGES_REQUESTED at 09:10:00 and 09:40:00 on 2026-12-18":
        state.set_reviews([(OWN, CR, at("09:10:00")), (OWN, CR, at("09:40:00"))], shown_on=state.oid("70575913"))
    elif cell == "the review of 16:46:50Z is DISMISSED":
        state.review_at("2026-12-20T16:46:50Z")["state"] = "DISMISSED"
    else:
        raise ValueError(f"unknown change cell: {cell}")


def break_read(state: World, cell: str) -> None:
    view, edits = f"pr-view.{state.pr}.json", f"graphql.user-content-edits.{state.pr}.json"
    if cell == "the view answers text":
        state.answer_text(view)
    elif cell == "one review has no `submittedAt`":
        del state.view["reviews"][0]["submittedAt"]
    elif cell == "`70575913` has no entry in the pull-commits answer":
        state.listed.remove(next(e for e in state.listed if e["sha"] == state.oid("70575913")))
    elif cell == "the body-edits call fails":
        state.fail(edits)
    elif cell == "the view answers text; the body-edits call fails":
        state.answer_text(view)
        state.fail(edits)
    elif cell == "the compare read at `c3622af9` fails":
        state.fail(state.diff_file(state.oid("c3622af9")))
    elif cell != "—":
        raise ValueError(f"unknown fault cell: {cell}")


@rows("What is answered when a read fails?")
def test_unreadable(world, pull_request, changed, fault, expected_answer, expected_body_edit, expected_warnings,
                    tmp_path):  # fmt: skip
    state = World(world, int(pull_request.removeprefix("#")))
    diffs = (state.oid("1d860ca4")[:8], state.oid("c3622af9")[:8]) if "compare" in fault else ()
    with given(f"{pull_request}; changed: {changed}; fault: {fault}"):
        change(state, changed)
        break_read(state, fault)
    run = state.run(tmp_path)
    then("answer", run.answer["answer"], expected_answer)
    then("body_edit", run.answer["body_edit"], expected_body_edit)
    then("warning lines", len(run.warnings), int(expected_warnings))
    then("calls", sorted(run.calls), reads(edits=not diffs, diffs=diffs))


# -- the recorded pull requests (homelab#5820's acid test): no page row ---------------------------
@pytest.mark.parametrize(
    ("pr", "dismissed", "matched"),
    [(4687, None, None), (4687, "2026-12-20T16:46:50Z", "1d860ca4c2f49ccf3c55ba55e4634556c9507333"), (4673, None, None)],
    ids=["4687 as recorded", "4687 with its verdict on the head dismissed", "4673 as recorded"],
)
def test_recorded_pull_request(pr, dismissed, matched, tmp_path):
    state = World("own-verdict", pr)
    if dismissed:
        state.review_at(dismissed)["state"] = "DISMISSED"
    run = state.run(tmp_path)
    assert (run.answer["answer"], run.answer["matched_commit"], run.warnings) == ("skip", matched, [])


# -- the gate on this file and the command line: no page row ---------------------------------------
def test_every_table_of_the_page_has_its_cases():
    assert set(TABLES) == COVERED
    assert all(table.rows for table in TABLES.values())


def test_a_label_naming_no_heading_is_refused():
    with pytest.raises(ValueError, match="no `### REVIEW-NOPE`"):
        rule("REVIEW-NOPE")


@pytest.mark.parametrize(
    "argv",
    [[], [REPO], ["homelab", "1"], [REPO, "0"], [REPO, "x"], [REPO, "1", "--bogus"], [REPO, "1", "--reviewer"]],
    ids=["nothing", "no number", "no owner", "zero", "not a number", "unknown flag", "flag without a value"],
)
def test_wrong_arguments_exit_2(argv):
    done = subprocess.run([sys.executable, "-m", "review_island.own_verdict", *argv],
                          capture_output=True, text=True, check=False)  # fmt: skip
    assert (done.returncode, done.stdout) == (2, "")
