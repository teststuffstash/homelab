"""RETRO-HARVEST-PR (specs/harvest.md) — no world. One case per row of the page's two tables: the cells are read from the page,
and the body's sentences are the ones the second table's legend gives."""

import json
import re

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_name import thread

from retro_island.harvest_name import report_file_name
from retro_island.harvest_pr import BASE, OPEN_PR_HEAD, branch_name, decide, new_pr
from retro_island.harvest_stage import Staged

pytestmark = rule("RETRO-HARVEST-PR")

PAGE = SPECS / "harvest.md"
DECISIONS = rows("Which PR does the run publish under?", PAGE)
TEXTS = rows("What does a new PR say?", PAGE)
DEFS = json.loads((SPECS / "harvest.schema.json").read_text(encoding="utf-8"))["$defs"]

STARTS_FROM = {BASE: "the base", OPEN_PR_HEAD: "the open PR's head", None: "—"}
RULING = (
    "FU-058 scheduled retro output — merges on the bot review; the operator reads it after merge (operator ruling 2026-10-15). "
    "Window and population are frozen in the evidence bundle; findings require explicit acceptance before queueing."
)
LEGS = " Cross-review legs: run `agents/retro-session.sh <stack> --cell <other-cell> --review <report dir>/<report>.md` per report."


def yes_no(value: bool) -> str:
    return "yes" if value else "no"


def check_schema(value, definition: dict) -> None:
    """The keywords `$defs.pr` and `$defs.branch` use; an unknown one fails rather than passing unread."""
    unknown = set(definition) - {"type", "required", "properties", "const", "pattern", "minLength", "description", "x-requirements"}
    assert not unknown, f"keywords this check does not read: {sorted(unknown)}"
    if "const" in definition:
        assert value == definition["const"]
    if "type" in definition:
        assert isinstance(value, {"object": dict, "string": str}[definition["type"]]), value
    if "pattern" in definition:
        assert re.search(definition["pattern"], value), (definition["pattern"], value)
    if "minLength" in definition:
        assert len(value) >= definition["minLength"], value
    if "properties" in definition:
        assert set(definition.get("required", [])) <= set(value)
        for name, inner in definition["properties"].items():
            if name in value:
                check_schema(value[name], inner)


@pytest.mark.parametrize("row", DECISIONS, ids=[r["id"] for r in DECISIONS])
def test_the_pr_is_decided(row):
    thread(row)
    open_pr, merged_pr = (None if row[c] == "—" else row[c] for c in ("open PR", "merged PR"))
    equal = {"yes": True, "no": False, "—": None}[row["reports equal the base's"]]
    with allure.step("When: the PR is decided"):
        decision = decide(open_pr, merged_pr, equal)
        allure.attach(f"open {open_pr!r}\nmerged {merged_pr!r}\nequal {equal!r}\n{decision!r}", "the facts and the decision")
    answers = {
        "starts_from?": STARTS_FROM[decision.starts_from],
        "pushed?": yes_no(decision.push),
        "opened?": yes_no(decision.opens),
        "report_pr?": "the new PR" if decision.reuse is None else decision.reuse,
    }
    for column, answer in answers.items():
        with allure.step(f"Then: expected_{column[:-1]} = {row[column]}"):
            assert answer == row[column]


@pytest.mark.parametrize("row", TEXTS, ids=[r["id"] for r in TEXTS])
def test_a_new_pr_says(row):
    thread(row)
    slugs, count = row["staged"].split(" = ")
    files = tuple(report_file_name(row["prepared_at"], row["series"], row["run_id"], slug) for slug in slugs.split(", "))
    assert len(files) == int(count)
    staged = Staged(files, None if row["dead cell"] == "—" else row["dead cell"])
    with allure.step("When: the branch is named and the new PR written"):
        branch = branch_name(row["prepared_at"], row["series"], row["run_id"])
        pr = new_pr(
            repo=row["report repo"], base=row["base"], report_dir=row["report dir"], series=row["series"], stack=row["stack"],
            run_id=row["run_id"], harness_b=None if row["harness B"] == "—" else row["harness B"], staged=staged,
        )
        allure.attach(f"{branch}\n{pr.repo} ← {pr.base}\n{pr.title}\n\n{pr.body}", "the branch and the PR")

    with allure.step(f"Then: expected_branch = {row['branch?']}"):
        assert branch == row["branch?"]
        check_schema(branch, DEFS["branch"])
    with allure.step(f"Then: expected_opened_in = {row['opened_in?']}"):
        assert f"{pr.repo} ← {pr.base}" == row["opened_in?"]
    with allure.step(f"Then: expected_title = {row['title?']}"):
        assert pr.title == row["title?"]
    with allure.step(f"Then: expected_body = {row['body?']}"):
        parts = {"ruling": RULING, "legs": LEGS.replace("<stack>", row["stack"]).replace("<report dir>", row["report dir"])}
        if staged.note is not None:
            assert f"⚠ **PARTIAL RUN — no report from: {row['dead cell']}.**" in staged.note
            parts["note"] = f"\n\n{staged.note}"
        assert pr.body == "".join(parts[name] for name in row["body?"].split(" · "))
    with allure.step("Then: the PR is a $defs.pr of harvest.schema.json"):
        check_schema(pr._asdict(), DEFS["pr"])
    with allure.step("Then: a report path under the row's report dir is a $defs.report_path"):
        check_schema(f"{row['report dir']}/{files[0]}", DEFS["report_path"])
