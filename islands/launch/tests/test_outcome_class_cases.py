"""The labelled LAUNCH-OUTCOME-CLASSIFY cases: one per row of the three tables of the page.

id = the row's description cell; every input and expected cell is read from the page at collection.
In a `log` cell ` ⏎ ` is a line break and `␠` a space; `—` is empty.
"""

from __future__ import annotations

import json
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.outcome_class import Outcome, Pod, classify
from page import table_under

OUTCOME = Path(__file__).resolve().parent.parent / "specs" / "outcome.md"
ENDED = table_under("Has the ride ended", page=OUTCOME)
STATS = table_under("What a stats line says", page=OUTCOME)
POD = table_under("What the pod and the log say", page=OUTCOME)
PR = "https://github.com/teststuffstash/homelab/pull/942"


def cell(row, key: str) -> str:
    v = row[key]
    return "" if v == "—" else v


def log_lines(row) -> list[str]:
    text = cell(row, "log")
    return [ln.replace("␠", " ") for ln in text.split(" ⏎ ")] if text else []


def stats_line(**fields: str) -> str:
    return "AGENT_RUN_STATS " + json.dumps({"cost_usd": 0, **fields})


def expect(out: Outcome, row) -> None:
    with allure.step(f"then the class is {row['class?']} and the kind {row['kind?']}"):
        assert out.ended is True
        assert (out.cls, out.kind) == (row["class?"], row["kind?"])


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-OUTCOME-CLASSIFY"), id=r.id) for r in ENDED])
def test_has_the_ride_ended(case_id: str) -> None:
    row = next(r for r in ENDED if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    log = ("some line\n" + stats_line(exit_status="clean")) if row["stats"] == "yes" else "some line"
    phase = row["pod"]
    with allure.step(f"when the log has a stats line: {row['stats']}, and the pod reads {phase}"):
        out = classify(log, "opencode", Pod(phase))
    with allure.step(f"then the ride has ended: {row['ended?']}"):
        assert out.ended is (row["ended?"] == "yes")


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-OUTCOME-CLASSIFY"), id=r.id) for r in STATS])
def test_what_a_stats_line_says(case_id: str) -> None:
    row = next(r for r in STATS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    fields = {"exit_status": cell(row, "exit_status"), "error_class": cell(row, "error_class")}
    if row["pr"] == "yes":
        fields["pr_url"] = PR
    log = "\n".join([*log_lines(row), stats_line(**fields)])
    with allure.step(f"when the stats line says {fields} on a {row['harness']} ride"):
        out = classify(log, row["harness"], Pod("Running"))
    expect(out, row)
    assert out.pr_url == (PR if row["pr"] == "yes" else "")


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-OUTCOME-CLASSIFY"), id=r.id) for r in POD])
def test_what_the_pod_and_the_log_say(case_id: str) -> None:
    row = next(r for r in POD if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    pod = Pod("Failed", cell(row, "pod_reason"), cell(row, "agent_reason"),
              cell(row, "agent_exit"), cell(row, "dind_exit"), cell(row, "runtime"))
    with allure.step(f"when the pod ended with {pod} and the log is on a {row['harness']} ride"):
        out = classify("\n".join(log_lines(row)), row["harness"], pod)
    expect(out, row)
    assert out.pr_url == ""
