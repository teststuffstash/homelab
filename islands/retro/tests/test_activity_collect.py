"""RETRO-ACTIVITY-COLLECT (specs/activity.md) — world github-activity. One case per row of the section's four tables,
inputs read through each table's legend, GitHub the committed world (`activity_world`). No case asks GitHub, sleeps or
reads `agents/`."""

import copy
from collections import Counter

import allure
import pytest
from activity_world import (
    NOW,
    PR_COMMITS,
    PR_HEAD,
    RECORDED,
    SINCE,
    H,
    S,
    World,
    body,
)
from conftest import rule

from retro_island.activity_collect import CollectError, collect, read_item

pytestmark = rule("RETRO-ACTIVITY-COLLECT")

WORLD = "github-activity"
LAST = "2026-12-24T00:00:00Z"
SHA_80 = PR_COMMITS[80][0]
BFFE = "bffe7b66530e03119478b1f07284e0cd9f5525a8"
UPDATED = {80: "2026-12-18T04:00:27Z", 119: "2026-10-12T18:29:56Z", 186: "2026-12-23T13:09:43Z"}
HELD_EVENT_URL = "https://github.com/{}/pull/{}"


def state_k(collected_until=LAST, pending=None):
    items = {}
    for n in (80, 119, 186):
        items[f"{S}#{n}"] = {"repo": S, "item": n, "title": "t", "url": f"https://github.com/{S}/issues/{n}",
                             "state": "open", "created_at": "2026-08-30T19:51:34Z", "labels": [],
                             "is_pr": n != 119, "updated_at": UPDATED[n]}
    if pending:
        items[f"{S}#80"]["pending_check_shas"] = [pending]
    return {"version": 1, "events": [], "items": items, "collected_until": collected_until,
            "observed_at": collected_until, "repos": [S], "scope_source": "explicit repo scope"}


def run_pass(world, held, until, since=SINCE):
    return collect(held, [S], "explicit repo scope", since, until, NOW, world.ask, world.wait)


# --- Which reads does a pass make? -------------------------------------------------------------------------------

LISTS = ["sleep-iac.changed.20261222T000000Z.p1", "sleep-iac.open.p1"]


def whole(n):
    if n == 119:
        return ["sleep-iac.119.timeline.p1"]
    return [f"sleep-iac.{n}.{x}" for x in ("timeline.p1", "pull", "reviews.p1", "commits.p1")] + \
        [f"sleep-iac.{sha}.check-runs.p1" for sha in PR_COMMITS[n]]


def head(n):
    return [f"sleep-iac.{n}.pull", f"sleep-iac.{PR_HEAD[n]}.check-runs.p1"]


READ_ROWS = [
    pytest.param(None, LAST, LISTS + whole(80) + whole(119) + whole(186), [80, 119, 186],
                 id="a first pass reads every item of both lists whole"),
    pytest.param("K", "2026-12-24T00:30:00Z", LISTS + head(80) + head(186), [80, 119, 186],
                 id="⚖ an item that did not change is not read whole again"),
    pytest.param("K until 12-23T12", LAST, LISTS + head(80) + whole(186), [80, 119, 186],
                 id="⚖ an item updated at or after the last pass's `until` is read whole again"),
    pytest.param("K pending", "2026-12-24T00:30:00Z",
                 LISTS + head(80) + [f"sleep-iac.{SHA_80}.check-runs.p1"] + head(186), [80, 119, 186],
                 id="the pending checks of a pull request are read again"),
]


def held_of(name):
    return {None: None, "K": state_k(), "K until 12-23T12": state_k("2026-12-23T12:00:00Z"),
            "K pending": state_k(pending=SHA_80)}[name]


@pytest.mark.parametrize("held, until, expected_reads, expected_items", READ_ROWS)
def test_reads(held, until, expected_reads, expected_items):
    allure.dynamic.parameter("world", WORLD)
    world = World()
    got = run_pass(world, held_of(held), until)
    with allure.step("the pass asks each request of the entries once"):
        assert sorted(world.asked) == sorted(expected_reads)
    with allure.step("the state's items"):
        assert sorted(got["items"]) == sorted(f"{S}#{n}" for n in expected_items)


# --- When does a pass fail? --------------------------------------------------------------------------------------

NOT_FOUND = [(404, '{"message": "Not Found"}')]
FAIL_ROWS = [
    pytest.param(None, "2026-12-23T00:00:00Z", LAST, {}, "sleep-iac.changed.20261223T000000Z.p1", "fails", 3,
                 id="no answer is asked three times, then fails the pass"),
    pytest.param(None, SINCE, LAST, {"sleep-iac.186.timeline.p1": [(504, ""), RECORDED]},
                 "sleep-iac.186.timeline.p1", "collected", 2, id="⚖ a transient 5xx is retried"),
    pytest.param(None, SINCE, LAST, {"sleep-iac.186.timeline.p1": [(504, "")]}, "sleep-iac.186.timeline.p1",
                 "fails", 3, id="a 5xx three times fails the pass"),
    pytest.param(None, SINCE, LAST, {"sleep-iac.186.timeline.p1": "0.timeline"}, "sleep-iac.186.timeline.p1",
                 "fails", 1, id="a permanent error fails the pass"),
    pytest.param(None, LAST, LAST, {}, None, "fails", 0, id="a pass that does not advance fails before any read"),
    pytest.param("K", SINCE, "2026-12-23T12:00:00Z", {}, None, "fails", 0, id="a pass never moves backwards"),
]


@pytest.mark.parametrize("held, since, until, answers, entry, expected_result, expected_tries", FAIL_ROWS)
def test_failures(held, since, until, answers, entry, expected_result, expected_tries):
    allure.dynamic.parameter("world", WORLD)
    answers = {k: (NOT_FOUND if v == "0.timeline" else v) for k, v in answers.items()}
    if entry == "sleep-iac.changed.20261223T000000Z.p1":
        answers = {entry: [None]}  # as recorded: the entry is declared, no answer
    world = World(answers)
    given = held_of(held)
    before = copy.deepcopy(given)
    if expected_result == "collected":
        got = run_pass(world, given, until, since)
        assert got["collected_until"] == until
    else:
        with pytest.raises(CollectError):
            run_pass(world, given, until, since)
    with allure.step("the held state is as it was given"):
        assert given == before
    with allure.step("the tries of the named request"):
        assert (world.asked.count(entry) if entry else len(world.asked)) == expected_tries


# --- Which events does an answer give? ---------------------------------------------------------------------------

TITLE_5076 = "retro island: RETRO-SWITCH-SELECT, RETRO-SWITCH-REPORT — entry point, fallback flag, run report, two alerts"
REF_SOURCE = {"source": {"type": "issue", "issue": {
    "number": 5020, "repository": {"full_name": H}, "html_url": "https://github.com/teststuffstash/homelab/issues/5020"}}}


def marker_line():
    (entry,) = [e for e in body("homelab.5076.timeline.p1") if e.get("id") == 7999108612]
    (line,) = [ln for ln in entry["body"].splitlines() if "agent-event kind=stats" in ln]
    return line


def read_5076(until, held=None):
    world = World()
    row = body("homelab.5076.pull")
    return read_item(H, 5076, row, held, until, NOW, world.ask, world.wait)


def kind_events(events, kind):
    return sorted((e["id"].split(":", 3)[3], e["occurred_at"]) for e in events if e["kind"] == kind)


T = "2026-12-23T"
EVENT_ROWS = [
    pytest.param(f"{S}#119", LAST, "opened", [("119", "2026-10-12T18:29:56Z")],
                 {"title": "snore-recorder: container can't start while the Jabra is unplugged (backstop lost)"},
                 None, False, id="a list row gives the item's `opened`"),
    pytest.param(f"{S}#186", LAST, "every kind", Counter(opened=1, committed=1, labeled=2, closed=1, merged=1, review=1,
                                                         check=1), None, [], True,
                 id="a timeline entry of another kind is no event"),
    pytest.param(f"{H}#5076", LAST, "opened", [("5076", f"{T}15:52:58Z")], {"title": TITLE_5076}, [], True,
                 id="⚖ a pull request no list holds is a pull request by its pull request answer"),
    pytest.param(f"{H}#5076", LAST, "committed", [("bb80e9594f5d1f5c9729b78b94e36c79d6fa67a1", f"{T}15:49:00Z"),
                                                  (BFFE, f"{T}16:06:06Z")], {}, [], True,
                 id="⚖ a commit is an event at its committer date, named by its sha"),
    pytest.param(f"{H}#5076", LAST, "cross-referenced",
                 [(f"{H}#5020@{T}16:18:47Z", f"{T}16:18:47Z"), (f"{H}#5177@{T}23:34:58Z", f"{T}23:34:58Z")],
                 REF_SOURCE, [], True, id="⚖ a reference is named by its source and its time, and keeps four fields of the source"),
    pytest.param(f"{H}#5076", LAST, "agent-stats", [(f"7999108612:stats:{T}15:53:29Z", f"{T}15:53:29Z")],
                 "MARKER", [], True, id="an agent-summary comment gives one event per marker, at the marker's time"),
    pytest.param(f"{H}#5076", LAST, "commented", [], None, [], True, id="an agent-summary comment is not a `commented` event"),
    pytest.param(f"{H}#5076", LAST, "check",
                 [("158727086643", f"{T}15:58:22Z"), ("158736896564", f"{T}16:06:15Z"), ("158736914320", f"{T}16:09:38Z"),
                  ("158739583178", f"{T}16:09:58Z"), ("158739583557", f"{T}16:10:39Z")],
                 {"of": "158736896564", "payload": {"name": "ci", "conclusion": "cancelled", "sha": BFFE}}, [], True,
                 id="every check run of every commit is an event, a cancelled one too"),
    pytest.param(f"{H}#5076", f"{T}16:09:45Z", "closed", [], None, [BFFE], True, id="an event at `until` is not stored"),
    pytest.param(f"{H}#5076", f"{T}16:09:00Z", "check", [("158727086643", f"{T}15:58:22Z"), ("158736896564", f"{T}16:06:15Z")],
                 None, [BFFE], True,
                 id="a check that completes at or after `until` is no event yet, and its commit is pending"),
]


@pytest.mark.parametrize("item, until, kind, expected_events, expected_payload, expected_pending, expected_is_pr", EVENT_ROWS)
def test_events(item, until, kind, expected_events, expected_payload, expected_pending, expected_is_pr):
    allure.dynamic.parameter("world", WORLD)
    repo, number = item.split("#")
    if repo == S:
        got = run_pass(World(), None, until)
        events = [e for e in got["events"] if e["item"] == int(number)]
        record = got["items"][item]
    else:
        record, found = read_5076(until)
        events = list(found.values())
    with allure.step("the events of the kind"):
        if kind == "every kind":
            assert Counter(e["kind"] for e in events) == expected_events
        else:
            assert kind_events(events, kind) == expected_events
            for e in events:
                if kind != "every kind" and e["kind"] == kind:
                    assert e["id"] == f"{repo}:{number}:{kind}:{e['id'].split(':', 3)[3]}"
    if expected_payload is not None and kind != "every kind":
        with allure.step("the payload"):
            want = expected_payload
            of = None
            if want == "MARKER":
                want = {"body": marker_line(), "comment_id": 7999108612, "duration_s": 734.0}
            elif isinstance(want, dict) and set(want) == {"of", "payload"}:
                of, want = want["of"], want["payload"]
            (event,) = [e for e in events if e["kind"] == kind and (of is None or e["id"].endswith(f":{of}"))][:1]
            assert event["payload"] == want
    with allure.step("the item's record"):
        if repo == S and number == "119":
            assert "pending_check_shas" not in record
        else:
            assert record["pending_check_shas"] == expected_pending
        assert record["is_pr"] is expected_is_pr


# --- What does a second read change? -----------------------------------------------------------------------------

READ_UNTIL = "2026-12-24T00:30:00Z"


def held_event(repo, n, kind, source_id, occurred, payload):
    return {"id": f"{repo}:{n}:{kind}:{source_id}", "occurred_at": occurred, "observed_at": LAST, "repo": repo, "item": n,
            "kind": kind, "url": f"https://github.com/{repo}/pull/{n}", "payload": payload}


CHECK_ID = "99312115003"
CI = {"name": "ci", "sha": SHA_80}
SECOND_ROWS = [
    pytest.param(f"{S}#80", held_event(S, 80, "check", CHECK_ID, "2026-08-30T19:51:40Z", {**CI, "conclusion": None}),
                 ("2026-08-30T19:51:53Z", {**CI, "conclusion": "success"}), NOW,
                 id="a check completing corrects its event"),
    pytest.param(f"{S}#80", held_event(S, 80, "check", CHECK_ID, "2026-08-30T19:51:53Z", {**CI, "conclusion": "success"}),
                 ("2026-08-30T19:51:53Z", {**CI, "conclusion": "success"}), LAST,
                 id="an event read again with an equal payload keeps its `observed_at`"),
    pytest.param(f"{H}#5076", held_event(H, 5076, "agent-stats", f"7999108612:stats:{T}15:53:29Z", f"{T}15:53:29Z",
                                         {"body": "old", "comment_id": 7999108612, "cost_usd": 1.0}),
                 (f"{T}15:53:29Z", "MARKER"), NOW, id="a stats correction is not a new round"),
]


@pytest.mark.parametrize("item, held_event_, expected_events_after, expected_observed_at", SECOND_ROWS)
def test_second_read(item, held_event_, expected_events_after, expected_observed_at):
    allure.dynamic.parameter("world", WORLD)
    repo, _number = item.split("#")
    if repo == S:
        held = state_k(pending=SHA_80)
        held["events"] = [held_event_]
        events = run_pass(World(), held, READ_UNTIL)["events"]
    else:
        held = {"version": 1, "events": [held_event_], "items": {}, "collected_until": LAST, "observed_at": LAST}
        events = list(read_5076(READ_UNTIL, held)[1].values())
    mine = [e for e in events if e["id"] == held_event_["id"]]
    occurred, payload = expected_events_after
    if payload == "MARKER":
        payload = {"body": marker_line(), "comment_id": 7999108612, "duration_s": 734.0}
    with allure.step("one event under the held event's id"):
        assert len(mine) == 1
        assert mine[0]["occurred_at"] == occurred
        assert mine[0]["payload"] == payload
    with allure.step("its observed_at"):
        assert mine[0]["observed_at"] == expected_observed_at
