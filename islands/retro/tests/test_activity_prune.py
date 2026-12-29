"""RETRO-ACTIVITY-PRUNE (specs/activity.md) — world none. One case per row of the section's two tables: every input is a
cell of the row or a constant its legend names. `build_state` builds the state of a row from its `items` and `events`
cells (an event is `(label, "T1/T2")`, the label as the page spells it, `←B` a reference to B, `+title` the extra field)."""

import allure
import pytest
from conftest import rule

from retro_island.activity_prune import prune, prune_floor

pytestmark = rule("RETRO-ACTIVITY-PRUNE")

T = {"T1": "2026-09-20T12:00:00Z", "T2": "2026-09-20T12:30:00Z", "T3": "2026-09-28T01:00:00Z",
     "T4": "2026-09-28T01:30:00Z", "T5": "2026-09-28T06:00:00Z"}
FLOOR = {"until": "2026-09-28T00:00:00Z", "covered_at": "2026-09-28T05:00:00Z"}
NUMBER = {"A": 1, "B": 2}


def checkpoint(until, covered_at):
    return {"until": until, "covered_at": covered_at, "bundle_id": "1" * 64, "run_id": "r1",
            "report_pr": "https://github.com/teststuffstash/homelab/pull/0"}


def build_item(name, how):
    n = NUMBER[name]
    got = {"repo": "o/r", "item": n, "title": "t", "url": f"https://github.com/o/r/issues/{n}", "state": "open",
           "created_at": "2026-09-20T12:00:00Z", "labels": [], "is_pr": False}
    if how != "open":
        got.update(state="closed", closed_at="2026-09-20T12:00:00Z")
    if how == "closed, pending":
        got.update(is_pr=True, pending_check_shas=["0123456789abcdef0123456789abcdef01234567"])
    return got


def build_event(label, times):
    kind, rest = label.split("@")
    title = rest.endswith("+title")
    name, _, source = rest.removesuffix("+title").partition("←")
    n = NUMBER[name]
    payload = {}
    if source:
        payload = {"source": {"type": "issue", "issue": {"number": NUMBER[source], "repository": {"full_name": "o/r"}}}}
        if title:
            payload["source"]["issue"]["title"] = "t"
    occurred, observed = (T[x] for x in times.split("/"))
    return {"id": f"o/r:{n}:{kind}:1", "occurred_at": occurred, "observed_at": observed, "repo": "o/r", "item": n,
            "kind": kind, "url": f"https://github.com/o/r/issues/{n}", "payload": payload}


def build_state(items, events):
    return {"version": 1, "events": [build_event(*e) for e in events],
            "items": {f"o/r#{NUMBER[n]}": build_item(n, how) for n, how in items},
            "collected_until": "2026-09-28T06:00:00Z", "observed_at": "2026-09-28T06:00:00Z"}


FLOOR_ROWS = [
    pytest.param([], None, None, id="no publication gives no floor"),
    pytest.param([("platform", "2026-09-28T00:00:00Z", "2026-09-28T05:00:00Z")],
                 "2026-09-28T00:00:00Z", "2026-09-28T05:00:00Z", id="one checkpoint is the floor"),
    pytest.param([("platform", "2026-09-28T00:00:00Z", "2026-09-28T05:00:00Z"),
                  ("feedback-triage", "2026-09-21T00:00:00Z", "2026-09-23T05:00:00Z")],
                 "2026-09-21T00:00:00Z", "2026-09-23T05:00:00Z", id="⚖ the oldest floor wins"),
    pytest.param([("platform", "2026-09-28T00:00:00Z", "2026-09-28T05:00:00Z"),
                  ("feedback-triage", "2026-09-21T00:00:00Z", "2026-09-30T05:00:00Z")],
                 "2026-09-21T00:00:00Z", "2026-09-28T05:00:00Z", id="⚖ each time is the earliest on its own"),
]


@pytest.mark.parametrize("checkpoints, until, covered_at", FLOOR_ROWS)
def test_prune_floor(checkpoints, until, covered_at):
    allure.dynamic.parameter("world", "—")
    got = prune_floor([checkpoint(u, c) for _, u, c in checkpoints])
    assert got == (None if until is None else {"until": until, "covered_at": covered_at})


A_CLOSED, A_OPEN, A_PENDING = ("A", "closed"), ("A", "open"), ("A", "closed, pending")
B_OPEN, B_CLOSED = ("B", "open"), ("B", "closed")
XREF = "cross-referenced@A←B"

PRUNE_ROWS = [
    pytest.param(False, [A_CLOSED], [("commented@A", "T1/T2")], ["commented@A"], ["A"], id="without a floor nothing is forgotten"),
    pytest.param(True, [A_CLOSED], [("opened@A", "T1/T2"), ("commented@A", "T1/T2")], [], [], id="an accounted event goes, and its retired item with it"),
    pytest.param(True, [A_OPEN], [("commented@A", "T1/T2"), ("check@A", "T3/T4")], ["check@A"], ["A"], id="an event at or after the floor's `until` is kept"),
    pytest.param(True, [A_CLOSED], [("opened@A", "T1/T2"), ("commented@A", "T1/T5")], ["opened@A", "commented@A"], ["A"], id="⚖ a late arrival is kept, and holds its item and the item's lifecycle"),
    pytest.param(True, [A_OPEN], [("opened@A", "T1/T2"), ("commented@A", "T1/T2")], ["opened@A"], ["A"], id="the lifecycle of an open item is kept"),
    pytest.param(True, [A_PENDING], [("opened@A", "T1/T2"), ("closed@A", "T1/T2"), ("check@A", "T1/T2")], ["opened@A", "closed@A"], ["A"], id="a closed item with pending checks is not retired"),
    pytest.param(True, [A_CLOSED, B_OPEN], [(XREF, "T1/T2")], [XREF], ["A", "B"], id="⚖ a reference is kept while its source is live"),
    pytest.param(True, [A_CLOSED, B_CLOSED], [(XREF, "T1/T2")], [], [], id="a reference between two retired items goes"),
    pytest.param(True, [A_CLOSED], [(XREF, "T1/T2")], [], [], id="⚖ an item the state does not hold is retired"),
    pytest.param(True, [A_CLOSED], [("opened@A", "T1/T2"), ("closed@A", "T1/T5")], ["opened@A", "closed@A"], ["A"], id="⚖ a late lifecycle event holds its item's other lifecycle events"),
    pytest.param(True, [A_CLOSED, B_OPEN], [(XREF + "+title", "T1/T2")], [XREF + "+title"], ["A", "B"], id="⚖ a kept reference keeps its `source` whole"),
]


@pytest.mark.parametrize("floor, items, events, events_kept, items_kept", PRUNE_ROWS)
def test_prune(floor, items, events, events_kept, items_kept):
    allure.dynamic.parameter("world", "—")
    times = dict(events)
    got = prune(build_state(items, events), FLOOR if floor else None)
    key = lambda e: e["id"]
    assert sorted(got["events"], key=key) == sorted((build_event(label, times[label]) for label in events_kept), key=key)
    assert sorted(got["items"]) == sorted(f"o/r#{NUMBER[n]}" for n in items_kept)
