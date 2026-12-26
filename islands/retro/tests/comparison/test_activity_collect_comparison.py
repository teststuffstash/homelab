"""RETRO-ACTIVITY-COLLECT comparison (unlabelled): `collect` of agents/retro_activity.py beside the component, read-only.

Every row that answers a state (the rows of "Which reads does a pass make?", the retried 5xx row of "When does a pass
fail?", the `teststuffstash/sleep-iac` rows of "Which events does an answer give?" and the two `sleep-iac#80` rows of "What
does a second read change?") is run against the old `collect`, its `api` replaced by the same world answers (as
agents/retro-activity-test.py replaces it). The rows that fail a pass have no counterpart (the old `collect` raises, which
the page's rows read in the component); a row's projection is what the table reads of the state.

Not compared: the rows on `teststuffstash/homelab#5076` (`NOT_COMPARED`): they run the read of one item, which the old
member cannot be given without its list row — `collect` always reads the lists first, and the world holds no list of
`teststuffstash/homelab`.

A difference needs a rulings.json entry."""

import copy
import importlib.util
import json
from urllib.parse import parse_qsl

import pytest
from activity_world import NOW, SINCE, S, World
from conftest import REPO
from rulings import check
from test_activity_collect import (
    EVENT_ROWS,
    FAIL_ROWS,
    READ_ROWS,
    READ_UNTIL,
    SECOND_ROWS,
    held_of,
    run_pass,
    state_k,
)

REQ = "RETRO-ACTIVITY-COLLECT"
NOT_COMPARED = ("the old member cannot be given the item without its list row: `collect` reads the lists of a repo first "
                "and the world holds no list of teststuffstash/homelab")


@pytest.fixture(scope="module")
def old_activity():
    spec = importlib.util.spec_from_file_location("old_retro_activity_collect", REPO / "agents" / "retro_activity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def old_collect(mod, world, held, since, until):
    """The old `collect`, its `api` given the world's answers: the old retry loop, the sleep taken out."""
    def api(endpoint, attempts=3, pause=5):
        path, _, query = ("/" + endpoint).partition("?")
        for attempt in range(attempts):
            got = world.ask(path, dict(parse_qsl(query)))
            if got is not None and not 500 <= got[0] <= 599:
                if got[0] != 200:
                    raise RuntimeError(f"GitHub read failed: {endpoint}: {got[0]}")
                return json.loads(got[1])
            if attempt + 1 == attempts:
                raise RuntimeError(f"GitHub read failed: {endpoint}")
        raise AssertionError

    mod.api = api
    return mod.collect(copy.deepcopy(held) if held else {}, [S], since, until, NOW)


def shape(state, held_id=None):
    """What the rows read: the item keys, the events by kind, the fields of the records, and the held event's fields."""
    out = {"items": sorted(state["items"]),
           "fields": sorted({f for r in state["items"].values() for f in r}),
           "kinds": dict(sorted({k: sum(e["kind"] == k for e in state["events"]) for k in {e["kind"] for e in state["events"]}}.items()))}
    if held_id:
        out["held"] = [[e["occurred_at"], e["observed_at"], e["payload"]] for e in state["events"] if e["id"] == held_id]
    return json.dumps(out, sort_keys=True)


@pytest.mark.parametrize("held, until, expected_reads, expected_items", [pytest.param(*p.values, id=p.id) for p in READ_ROWS])
def test_reads_old_vs_new(request, old_activity, held, until, expected_reads, expected_items):
    old = old_collect(old_activity, World(), held_of(held), SINCE, until)
    new = run_pass(World(), held_of(held), until)
    check(REQ, request.node.callspec.id, shape(old), shape(new))


@pytest.mark.parametrize("held, since, until, answers, entry, expected_result, expected_tries",
                         [pytest.param(*p.values, id=p.id) for p in FAIL_ROWS if p.values[5] == "collected"])
def test_failures_old_vs_new(request, old_activity, held, since, until, answers, entry, expected_result, expected_tries):
    old = old_collect(old_activity, World(answers), held_of(held), since, until)
    new = run_pass(World(answers), held_of(held), until, since)
    check(REQ, request.node.callspec.id, shape(old), shape(new))


@pytest.mark.parametrize("item, until, kind, expected_events, expected_payload, expected_pending, expected_is_pr",
                         [pytest.param(*p.values, id=p.id) for p in EVENT_ROWS if p.values[0].startswith(S)])
def test_events_old_vs_new(request, old_activity, item, until, kind, expected_events, expected_payload, expected_pending,
                           expected_is_pr):
    old = old_collect(old_activity, World(), None, SINCE, until)
    new = run_pass(World(), None, until)
    mine = f"{S}#{item.split('#')[1]}"
    check(REQ, request.node.callspec.id, shape(_only(old, mine)), shape(_only(new, mine)))


def _only(state, key):
    return {"items": {key: state["items"][key]}, "events": [e for e in state["events"] if f"{e['repo']}#{e['item']}" == key]}


@pytest.mark.parametrize("item, held_event_, expected_events_after, expected_observed_at",
                         [pytest.param(*p.values, id=p.id) for p in SECOND_ROWS if p.values[0].startswith(S)])
def test_second_read_old_vs_new(request, old_activity, item, held_event_, expected_events_after, expected_observed_at):
    held = state_k(pending="495b80a21540ec3d498be8b95f8267c875f2bfab")
    held["events"] = [held_event_]
    old = old_collect(old_activity, World(), held, SINCE, READ_UNTIL)
    new = run_pass(World(), held, READ_UNTIL)
    check(REQ, request.node.callspec.id, shape(old, held_event_["id"]), shape(new, held_event_["id"]))
