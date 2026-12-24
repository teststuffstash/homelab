"""RETRO-ACTIVITY-SCORE (specs/activity.md) — world none. One case per row of the section's two tables: every input is a
cell of the row or a constant its legend names. `build_state` builds the state of a row from its `items` and `events`
cells (an event is `(label, time)`, the label as the page spells it, `←P2` a reference from P2). Every sample answered
for a row is held to `$defs.task` and `$defs.bundle_population` of activity.schema.json by `check_schema`, with the
standard library only."""

import json

import allure
import pytest
from conftest import SPECS, rule

from retro_island.activity_score import score

pytestmark = rule("RETRO-ACTIVITY-SCORE")

T = {"W0": "2026-09-21T00:00:00Z", "Ta": "2026-09-27T23:00:00Z", "Tb": "2026-09-27T22:00:00Z"}
WINDOW = {"since": "2026-09-21T00:00:00Z", "until": "2026-09-28T00:00:00Z"}
COVERED_AT = "2026-09-21T05:00:00Z"
COLLECTED_UNTIL = "2026-09-28T00:30:00Z"
OBSERVED = "2026-09-28T00:30:00Z"
A, B = "a" * 40, "b" * 40
SCHEMA = json.loads((SPECS / "activity.schema.json").read_text(encoding="utf-8"))["$defs"]
TYPES = {"integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
         "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
         "string": lambda v: isinstance(v, str), "object": lambda v: isinstance(v, dict),
         "array": lambda v: isinstance(v, list), "null": lambda v: v is None}


def check_schema(sample):
    """Each task holds every `required` key of `$defs.task`; each task and `population` holds no key its definition's
    `properties` does not name, each value of the `type` given there; `events` at most 8."""
    for what, got in [("population", sample["population"])] + [("task", t) for t in sample["tasks"]]:
        definition = SCHEMA["task" if what == "task" else "bundle_population"]
        assert set(definition.get("required", [])) <= set(got), (what, got)
        assert set(got) <= set(definition["properties"]), (what, sorted(set(got) - set(definition["properties"])))
        for name, value in got.items():
            kinds = definition["properties"][name]["type"]
            kinds = [kinds] if isinstance(kinds, str) else kinds
            assert any(TYPES[k](value) for k in kinds), (what, name, value)
        assert len(got.get("events", [])) <= SCHEMA["task"]["properties"]["events"]["maxItems"]


def build_item(name, how=""):
    n = int(name[1:])
    got = {"repo": "o/r", "item": n, "title": "t", "url": f"https://github.com/o/r/issues/{n}", "state": "open",
           "created_at": "2026-09-01T00:00:00Z", "labels": [], "is_pr": name[0] == "P"}
    if how == "labelled agent/blocked":
        got["labels"] = ["agent/blocked"]
    if how == "head b":
        got["head_sha"] = B
    return got


def build_event(place, label, time, observed=OBSERVED):
    """`<kind>[:<arg>]@<item>[←<source>]` at `time`; `place` is the event's place in the cell, from 1."""
    head, _, target = label.partition("@")
    kind, _, arg = head.partition(":")
    name, _, source = target.partition("←")
    n = int(name[1:])
    payload = {}
    if kind == "commented":
        payload = {"body": "b"}
    elif kind == "check":
        conclusion, _, how = arg.partition("/")
        payload = {"name": "ci", "conclusion": conclusion, "sha": B if how == "b" else A}
        if how == "shutdown":
            payload.update(output_summary="The runner has received a shutdown signal.", output_text="")
    elif kind == "review":
        payload = {"state": arg, "body": ""}
    elif kind == "labeled":
        payload = {"label": {"name": arg}}
    elif kind == "cross-referenced":
        payload = {"source": {"type": "issue", "issue": {"number": int(source[1:]), "repository": {"full_name": "o/r"}}}}
    return {"id": f"o/r:{n}:{kind}:{place}", "occurred_at": T.get(time, time), "observed_at": observed, "repo": "o/r",
            "item": n, "kind": kind, "url": f"https://github.com/o/r/issues/{n}", "payload": payload}


def build_state(items, events, collected_until=COLLECTED_UNTIL):
    records = {}
    for name in items:
        name, _, how = name.partition(" ")
        records[f"o/r#{name[1:]}"] = build_item(name, how.strip())
    return {"version": 1, "events": [build_event(i, label, time) for i, (label, time) in enumerate(events, 1)],
            "items": records, "collected_until": collected_until, "observed_at": OBSERVED, "repos": ["o/r"],
            "scope_source": "explicit repo scope"}


def sample_of(state):
    got = score(state, WINDOW, COVERED_AT)
    check_schema(got)
    return got


# (description, items, events, tasks?, counts?, population?)
SCORE_ROWS = [
    pytest.param(["I1"], [("commented@I1", "Ta")] * 2, [("o/r#1", 20, 0)], {}, {}, id="every direct event counts"),
    pytest.param(["P1"], [("check:failure@P1", "Ta"), ("check:timed_out@P1", "Ta"), ("review:CHANGES_REQUESTED@P1", "Ta")],
                 [("o/r#1", 3048, 3600)], {"o/r#1": {"failure_events": 3}}, {},
                 id="a failed check, a timed-out check and a review that asks for changes are failures"),
    pytest.param(["I1 labelled agent/blocked", "P2"],
                 [("labeled:agent/blocked@I1", "W0")] + [("check:cancelled@P2", "Ta")] * 3,
                 [("o/r#1", 4034, 604800), ("o/r#2", 3048, 3600)],
                 {"o/r#1": {"agent_pain_events": 1}, "o/r#2": {"failure_events": 3}}, {},
                 id="⚖ a blocked issue outranks a cancellation-only PR"),
    pytest.param(["P1 head b"], [("check:cancelled@P1", "Ta")], [("o/r#1", 28, 3600)],
                 {"o/r#1": {"superseded_cancellations": 1}}, {},
                 id="a cancellation on a commit that is not the head is superseded, not a failure"),
    pytest.param(["P1"], [("check:cancelled@P1", "Tb"), ("check:success/b@P1", "Ta")], [("o/r#1", 38, 3600)],
                 {"o/r#1": {"superseded_cancellations": 1}}, {},
                 id="on a record without a head the latest check's commit is the head"),
    pytest.param(["P1"], [("check:cancelled/shutdown@P1", "Ta")], [("o/r#1", 528, 3600)],
                 {"o/r#1": {"infra_failure_events": 1}}, {},
                 id="a cancellation the runner's shutdown caused is an infra failure"),
    pytest.param(["I1"], [("agent-dispatch@I1", "Ta")] * 3 + [("agent-stats@I1", "Ta")], [("o/r#1", 1040, 0)],
                 {"o/r#1": {"round_count": 3}}, {}, id="every round after the first counts"),
    pytest.param(["I1", "P2"],
                 [("commented@I1", "Ta"), ("cross-referenced@I1←P2", "Ta"), ("check:failure@P2", "Ta"), ("check:failure@P2", "Ta")],
                 [("o/r#2", 2038, 3600), ("o/r#1", 2030, 0)],
                 {"o/r#2": {"failure_events": 2}, "o/r#1": {"failure_events": 2, "direct_event_count": 3}},
                 {"failure_events": 2}, id="⚖ PR failures roll up to the linked issue"),
    pytest.param(["P1", "P2"],
                 [("commented@P1", "Ta"), ("cross-referenced@P1←P2", "Ta"), ("check:failure@P2", "Ta")],
                 [("o/r#2", 1028, 3600), ("o/r#1", 28, 3600)], {"o/r#2": {"failure_events": 1}}, {},
                 id="a PR → PR reference credits nothing"),
    pytest.param(["I1", "I2"], [("cross-referenced@I1←I2", "Ta")], [], {}, {"event_count": 1, "task_count": 0},
                 id="an item with a reference alone is no task"),
]
COUNTS = ("failure_events", "infra_failure_events", "superseded_cancellations", "agent_pain_events")


@pytest.mark.parametrize("items, events, tasks, counts, population", SCORE_ROWS)
def test_score(items, events, tasks, counts, population):
    allure.dynamic.parameter("world", "—")
    got = sample_of(build_state(items, events))
    assert [(t["key"], t["score"], t["standing_stall_seconds"]) for t in got["tasks"]] == tasks
    for t in got["tasks"]:
        want = {name: 0 for name in COUNTS} | counts.get(t["key"], {})
        assert {name: t[name] for name in want} == want
    for name, value in population.items():
        assert got["population"][name] == value


EIGHT = [("commented@I1", f"2026-09-27T23:0{i}:00Z") for i in range(9)]
KEEP_ROWS = [
    pytest.param([f"I{n}" for n in range(1, 42)], [(f"commented@I{n}", "Ta") for n in range(1, 42)], COLLECTED_UNTIL,
                 "sampled", 41, 40, "o/r#9", None, 0, id="⚖ the worst 40 are kept, equal scores by key as text"),
    pytest.param(["I1"], EIGHT, COLLECTED_UNTIL, "sampled", 1, 1, None, (8, 9, "2026-09-27T23:00:00Z"), 0,
                 id="a task carries its last 8 events"),
    pytest.param(["I1"], [("commented@I1", "2026-09-20T12:00:00Z")], COLLECTED_UNTIL, "sampled", 0, 0, None, None, 1,
                 id="an event before the window that was observed after `covered_at` is a late arrival"),
    pytest.param(["I1"], [("commented@I1", "Ta")], "2026-09-27T23:30:00Z", "refused", None, None, None, None, None,
                 id="a state collected short of the window's end is refused"),
]


@pytest.mark.parametrize("items, events, collected_until, outcome, task_count, selected, left_out, carried, late", KEEP_ROWS)
def test_keep(items, events, collected_until, outcome, task_count, selected, left_out, carried, late):
    allure.dynamic.parameter("world", "—")
    state = build_state(items, events, collected_until)
    if outcome == "refused":
        with pytest.raises(ValueError):
            score(state, WINDOW, COVERED_AT)
        return
    if late:  # the one row that is observed after `covered_at`
        state["events"][0]["observed_at"] = "2026-09-22T00:00:00Z"
    got = sample_of(state)
    assert got["population"]["task_count"] == task_count
    assert got["selected_task_count"] == selected == len(got["tasks"])
    if left_out:
        assert {f"o/r#{n}" for n in range(1, 42)} - {t["key"] for t in got["tasks"]} == {left_out}
    if carried:
        first = got["tasks"][0]
        kept, total, missing = carried
        assert (len(first["events"]), first["event_count"]) == (kept, total)
        assert missing not in [e["at"] for e in first["events"]]
    assert got["late_arrival_count"] == late
