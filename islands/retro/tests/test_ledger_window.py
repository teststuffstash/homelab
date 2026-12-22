"""RETRO-LEDGER-WINDOW (specs/pipeline.md) — no world. One case per row of the page's table: every input is a cell of
the row or a constant its section names. The ledger holds the named ledger rows of the `ledger` cell, in its order."""

import json

import allure
import pytest
from conftest import rule

from retro_island.ledger_window import ledger_window

pytestmark = rule("RETRO-LEDGER-WINDOW")

WINDOW = {"since": "2026-09-21T00:00:00Z", "until": "2026-09-28T00:00:00Z"}

LEDGER_ROWS = {k: json.loads(v) for k, v in {
    'aug': '{"ts": "2026-08-25T10:00:00Z", "key": "homelab#913", "terminal_label": "agent/blocked", "rounds": [{"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}]}',
    'snap': '{"ts": "2026-09-27T18:30:34Z", "key": "oracle-fleet#753", "terminal_label": "agent/blocked", "snapshot": true, "rounds": [{"model": "m", "exit_status": "ci-failed", "error_class": "ci-red", "ci": false}]}',
    'done': '{"ts": "2026-09-27T20:00:00Z", "key": "oracle-fleet#753", "terminal_label": "agent/done", "rounds": [{"model": "haiku", "exit_status": "clean", "ci": true}, {"model": "haiku", "exit_status": "clean", "ci": true}]}',
    'cutoff': '{"ts": "2026-09-28T00:00:00Z", "key": "homelab#2000", "terminal_label": "agent/blocked", "rounds": [{"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}]}',
    'start': '{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}], "total_cost_usd": 0.5}',
    'stuck': '{"ts": "2026-09-22T09:00:00Z", "key": "homelab#2002", "terminal_label": "agent/blocked", "rounds": [{"model": "sonnet", "exit_status": "max-turns", "error_class": "budget"}], "total_cost_usd": 0.2}',
    'costly': '{"ts": "2026-09-23T09:00:00Z", "key": "homelab#2003", "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}], "total_cost_usd": 3.0}',
    'slow': '{"ts": "2026-09-24T09:00:00Z", "key": "homelab#2004", "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}], "total_cost_usd": 3.0, "wall_time_s": 900}',
    'bare': '{"ts": "2026-09-25T09:00:00Z", "key": "homelab#2005", "snapshot": true, "rounds": [{"model": "sonnet"}]}',
}.items()}

ROWS = [
    pytest.param('—', 'aug, snap, done, cutoff', 2, 1, 0, {'agent/done': 1}, 2, {'clean': 2}, {}, {'haiku': {'tasks': 1, 'non_clean': 0}}, ['oracle-fleet#753'], [['haiku', 'clean', None, True], ['haiku', 'clean', None, True]], id='⚖ an August blocked task never re-ranks'),
    pytest.param('—', 'snap', 1, 1, 1, {'agent/blocked': 1}, 1, {'ci-failed': 1}, {'ci-red': 1}, {'m': {'tasks': 1, 'non_clean': 1}}, ['oracle-fleet#753'], [['m', 'ci-failed', 'ci-red', False]], id="a mid-flight snapshot alone is the task's row"),
    pytest.param('—', 'done, snap', 2, 1, 0, {'agent/done': 1}, 2, {'clean': 2}, {}, {'haiku': {'tasks': 1, 'non_clean': 0}}, ['oracle-fleet#753'], [['haiku', 'clean', None, True], ['haiku', 'clean', None, True]], id='⚖ the latest emit wins whatever its line'),
    pytest.param('—', 'start', 1, 1, 0, {'agent/done': 1}, 1, {'clean': 1}, {}, {'sonnet': {'tasks': 1, 'non_clean': 0}}, ['homelab#2001'], [['sonnet', 'clean', None, True]], id="a row stamped at the window's start counts"),
    pytest.param('—', 'cutoff', 0, 0, 0, {}, 0, {}, {}, {}, [], None, id='a row stamped at the cutoff belongs to the next window'),
    pytest.param('—', 'start, stuck, costly, slow, done', 5, 5, 0, {'agent/done': 4, 'agent/blocked': 1}, 6, {'clean': 5, 'max-turns': 1}, {'budget': 1}, {'sonnet': {'tasks': 2, 'non_clean': 1}, 'opus': {'tasks': 2, 'non_clean': 0}, 'haiku': {'tasks': 1, 'non_clean': 0}}, ['homelab#2002', 'oracle-fleet#753', 'homelab#2004', 'homelab#2003', 'homelab#2001'], [['sonnet', 'max-turns', 'budget', None]], id='⚖ blocked first, then rounds, cost and wall time'),
    pytest.param('—', 'bare', 1, 1, 1, {'none': 1}, 1, {'unknown': 1}, {}, {'sonnet': {'tasks': 1, 'non_clean': 1}}, ['homelab#2005'], [['sonnet', None, None, None]], id='⚖ a task with no label and a round with no exit status'),
    pytest.param('—', '—', 0, 0, 0, {}, 0, {}, {}, {}, [], None, id='an empty ledger counts nothing'),
]


def answer(ledger):
    names = [] if ledger == "—" else ledger.split(", ")
    return ledger_window([LEDGER_ROWS[n] for n in names], WINDOW)


@pytest.mark.parametrize(
    "world, ledger, rows_emitted, task_count, snapshot_tasks, by_terminal_label, round_entries, by_exit_status, by_error_class, first_touch_by_model, sample, first_rounds",
    ROWS,
)
def test_ledger_window(world, ledger, rows_emitted, task_count, snapshot_tasks, by_terminal_label, round_entries, by_exit_status, by_error_class, first_touch_by_model, sample, first_rounds):
    allure.dynamic.parameter("world", world)
    got = answer(ledger)
    pop = got["population"]
    assert pop["rows_emitted"] == rows_emitted
    assert pop["task_count"] == task_count
    assert pop["snapshot_tasks"] == snapshot_tasks
    assert pop["by_terminal_label"] == by_terminal_label
    assert pop["round_entries"] == round_entries
    assert pop["by_exit_status"] == by_exit_status
    assert pop["by_error_class"] == by_error_class
    assert pop["first_touch_by_model"] == first_touch_by_model
    assert [r["key"] for r in got["rows"]] == sample
    if first_rounds is None:
        assert got["rows"] == []
    else:
        assert got["rows"][0]["rounds"] == first_rounds
