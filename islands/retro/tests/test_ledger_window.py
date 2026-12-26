"""RETRO-LEDGER-WINDOW (specs/pipeline.md) — no world. One case per row of the page's table: every input is a cell of
the row or a constant its section names. The ledger holds the named ledger rows of the `ledger` cell, in its order.
The case over the ledger row `full` against the old member is unlabelled: the comparison reads only `ROWS`."""

import importlib.util
import json

import allure
import pytest
from conftest import REPO, rule

from retro_island.ledger_window import ledger_window


def labelled(case):
    """The rule's marks on one case: this file also holds an unlabelled one."""
    for mark in rule("RETRO-LEDGER-WINDOW"):
        case = mark(case)
    return case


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
    'again': '{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/blocked", "rounds": [{"model": "haiku", "exit_status": "max-turns"}]}',
    'undated': '{"key": "homelab#2006", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}',
    'keyless': '{"ts": "2026-09-25T10:00:00Z", "project": "homelab", "issue": 2001, "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}]}',
    'idle': '{"ts": "2026-09-25T11:00:00Z", "key": "homelab#2007", "terminal_label": "agent/blocked", "rounds": []}',
    'nomodel': '{"ts": "2026-09-25T12:00:00Z", "key": "homelab#2008", "terminal_label": "agent/done", "rounds": [{"exit_status": "clean", "ci": true}]}',
    'empties': '{"ts": "2026-09-25T13:00:00Z", "key": "homelab#2009", "terminal_label": "", "rounds": [{"model": "", "exit_status": "", "error_class": "", "ci": false}]}',
    'free': '{"ts": "2026-09-22T08:00:00Z", "key": "homelab#2010", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}',
    'later': '{"ts": "2026-09-22T10:00:00Z", "key": "homelab#2011", "terminal_label": "agent/done", "total_cost_usd": 0, "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}',
    'full': '{"ts": "2026-09-25T14:00:00Z", "key": "homelab#2012", "stack": "platform", "project": "homelab", "issue": 2012, "terminal_label": "agent/done", "issue_state": "closed", "snapshot": false, "budget_tier": "medium", "budget_cap_usd": 5, "total_cost_usd": 0, "wall_time_s": 60, "pr_url": "https://github.com/o/r/pull/1", "reviewer_rounds": 0, "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}',
    'unpriced': '{"ts": "2026-09-22T11:00:00Z", "key": "homelab#2013", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}',
    'counted': '{"ts": "2026-09-25T15:00:00Z", "key": "homelab#2014", "terminal_label": "agent/done", "rounds": 3}',
    'nullrounds': '{"ts": "2026-09-25T16:00:00Z", "key": "homelab#2015", "terminal_label": "agent/done", "rounds": null}',
    'noroundsfield': '{"ts": "2026-09-25T17:00:00Z", "key": "homelab#2016", "terminal_label": "agent/done"}',
}.items()}
# `n1` … `n26`: one finished task per minute, as the section's list spells them out
LEDGER_ROWS |= {f"n{i}": {"ts": f"2026-09-26T00:{i:02d}:00Z", "key": f"homelab#{3000 + i}", "terminal_label": "agent/done",
                          "rounds": [{"model": "m", "exit_status": "clean"}]} for i in range(1, 27)}

# every value is the cell's text; the test decodes it by the legend under the table
ROWS = [
    pytest.param('—', 'aug, snap, done, cutoff', '2', '1', '0', '{"agent/done": 1}', '2', '{"clean": 2}', '{}', '{"haiku": {"tasks": 1, "non_clean": 0}}', 'oracle-fleet#753', '[["haiku", "clean", null, true], ["haiku", "clean", null, true]]', id='⚖ an August blocked task never re-ranks'),
    pytest.param('—', 'snap', '1', '1', '1', '{"agent/blocked": 1}', '1', '{"ci-failed": 1}', '{"ci-red": 1}', '{"m": {"tasks": 1, "non_clean": 1}}', 'oracle-fleet#753', '[["m", "ci-failed", "ci-red", false]]', id="a mid-flight snapshot alone is the task's row"),
    pytest.param('—', 'done, snap', '2', '1', '0', '{"agent/done": 1}', '2', '{"clean": 2}', '{}', '{"haiku": {"tasks": 1, "non_clean": 0}}', 'oracle-fleet#753', '[["haiku", "clean", null, true], ["haiku", "clean", null, true]]', id='⚖ the latest emit wins whatever its line'),
    pytest.param('—', 'start', '1', '1', '0', '{"agent/done": 1}', '1', '{"clean": 1}', '{}', '{"sonnet": {"tasks": 1, "non_clean": 0}}', 'homelab#2001', '[["sonnet", "clean", null, true]]', id="a row stamped at the window's start counts"),
    pytest.param('—', 'cutoff', '0', '0', '0', '{}', '0', '{}', '{}', '{}', '—', '—', id='a row stamped at the cutoff belongs to the next window'),
    pytest.param('—', 'start, stuck, costly, slow, done', '5', '5', '0', '{"agent/done": 4, "agent/blocked": 1}', '6', '{"clean": 5, "max-turns": 1}', '{"budget": 1}', '{"sonnet": {"tasks": 2, "non_clean": 1}, "opus": {"tasks": 2, "non_clean": 0}, "haiku": {"tasks": 1, "non_clean": 0}}', 'homelab#2002, oracle-fleet#753, homelab#2004, homelab#2003, homelab#2001', '[["sonnet", "max-turns", "budget", null]]', id='⚖ blocked first, then rounds, cost and wall time'),
    pytest.param('—', 'bare', '1', '1', '1', '{"none": 1}', '1', '{"unknown": 1}', '{}', '{"sonnet": {"tasks": 1, "non_clean": 1}}', 'homelab#2005', '[["sonnet", null, null, null]]', id='⚖ a task with no label and a round with no exit status'),
    pytest.param('—', '—', '0', '0', '0', '{}', '0', '{}', '{}', '{}', '—', '—', id='an empty ledger counts nothing'),
    pytest.param('—', 'start, again', '2', '1', '0', '{"agent/blocked": 1}', '1', '{"max-turns": 1}', '{}', '{"haiku": {"tasks": 1, "non_clean": 1}}', 'homelab#2001', '[["haiku", "max-turns", null, null]]', id='⚖ of two emits at one time the later line wins'),
    pytest.param('—', 'undated', '0', '0', '0', '{}', '0', '{}', '{}', '{}', '—', '—', id='a row with no time counts nowhere'),
    pytest.param('—', 'start, keyless', '2', '1', '0', '{"agent/done": 1}', '1', '{"clean": 1}', '{}', '{"opus": {"tasks": 1, "non_clean": 0}}', '(none)', '[["opus", "clean", null, true]]', id="⚖ a row with no key is its project's issue"),
    pytest.param('—', 'idle', '1', '1', '0', '{"agent/blocked": 1}', '0', '{}', '{}', '{}', 'homelab#2007', '[]', id='a task with no rounds counts in no round counter'),
    pytest.param('—', 'nomodel', '1', '1', '0', '{"agent/done": 1}', '1', '{"clean": 1}', '{}', '{"unknown": {"tasks": 1, "non_clean": 0}}', 'homelab#2008', '[[null, "clean", null, true]]', id='a first round that names no model counts as `unknown`'),
    pytest.param('—', 'empties', '1', '1', '0', '{"none": 1}', '1', '{"unknown": 1}', '{}', '{"unknown": {"tasks": 1, "non_clean": 1}}', 'homelab#2009', '[["", "", null, false]]', id='⚖ an empty label, status and class read as missing'),
    pytest.param('—', 'free, costly', '2', '2', '0', '{"agent/done": 2}', '2', '{"clean": 2}', '{}', '{"sonnet": {"tasks": 1, "non_clean": 0}, "opus": {"tasks": 1, "non_clean": 0}}', 'homelab#2003, homelab#2010', '[["opus", "clean", null, true]]', id='a row with no cost sorts after one with a cost'),
    pytest.param('—', 'later, free', '2', '2', '0', '{"agent/done": 2}', '2', '{"clean": 2}', '{}', '{"sonnet": {"tasks": 2, "non_clean": 0}}', 'homelab#2010, homelab#2011', '[["sonnet", "clean", null, true]]', id='⚖ a tie puts the earlier row first, a missing cost being 0'),
    pytest.param('—', 'unpriced, later', '2', '2', '0', '{"agent/done": 2}', '2', '{"clean": 2}', '{}', '{"sonnet": {"tasks": 2, "non_clean": 0}}', 'homelab#2011, homelab#2013', '[["sonnet", "clean", null, true]]', id='⚖ a missing cost does not sort above a cost of 0'),
    pytest.param('—', 'n26, n25, n24, n23, n22, n21, n20, n19, n18, n17, n16, n15, n14, n13, n12, n11, n10, n9, n8, n7, n6, n5, n4, n3, n2, n1', '26', '26', '0', '{"agent/done": 26}', '26', '{"clean": 26}', '{}', '{"m": {"tasks": 26, "non_clean": 0}}', 'homelab#3001, homelab#3002, homelab#3003, homelab#3004, homelab#3005, homelab#3006, homelab#3007, homelab#3008, homelab#3009, homelab#3010, homelab#3011, homelab#3012, homelab#3013, homelab#3014, homelab#3015, homelab#3016, homelab#3017, homelab#3018, homelab#3019, homelab#3020, homelab#3021, homelab#3022, homelab#3023, homelab#3024, homelab#3025', '[["m", "clean", null, null]]', id='no more than 25 tasks are sampled, and all are counted'),
    pytest.param('—', 'counted', '1', '1', '0', '{"agent/done": 1}', '0', '{}', '{}', '{}', 'homelab#2014', '[]', id='⚖ a row whose rounds are a number counts in no round counter'),
    pytest.param('—', 'nullrounds', '1', '1', '0', '{"agent/done": 1}', '0', '{}', '{}', '{}', 'homelab#2015', '[]', id='⚖ a row whose rounds are null counts in no round counter'),
    pytest.param('—', 'noroundsfield', '1', '1', '0', '{"agent/done": 1}', '0', '{}', '{}', '{}', 'homelab#2016', '[]', id='⚖ a row that holds no rounds counts in no round counter'),
]


def answer(ledger):
    names = [] if ledger == "—" else ledger.split(", ")
    return ledger_window([LEDGER_ROWS[n] for n in names], WINDOW)


def run(world, ledger):
    """given the row's ledger, when the window is cut: the two steps every case starts with."""
    allure.dynamic.parameter("world", world)
    with allure.step(f"given world {world}, a ledger that holds the rows {ledger}"):
        allure.attach(json.dumps([] if ledger == "—" else [LEDGER_ROWS[n] for n in ledger.split(", ")], indent=1),
                      f"ledger {ledger}", allure.attachment_type.JSON)
    with allure.step(f"when the window {WINDOW['since']} to {WINDOW['until']} is cut from ledger {ledger}"):
        got = answer(ledger)
        allure.attach(json.dumps(got, indent=1), "ledger section", allure.attachment_type.JSON)
    return got


@labelled
@pytest.mark.parametrize(
    "world, ledger, expected_rows_emitted, expected_task_count, expected_snapshot_tasks, expected_by_terminal_label, expected_round_entries, expected_by_exit_status, expected_by_error_class, expected_first_touch_by_model, expected_sample, expected_first_rounds",
    ROWS,
)
def test_ledger_window(world, ledger, expected_rows_emitted, expected_task_count, expected_snapshot_tasks, expected_by_terminal_label, expected_round_entries, expected_by_exit_status, expected_by_error_class, expected_first_touch_by_model, expected_sample, expected_first_rounds):
    got = run(world, ledger)
    pop = got["population"]
    counters = (f"rows_emitted = {expected_rows_emitted}, task_count = {expected_task_count}, "
                f"snapshot_tasks = {expected_snapshot_tasks}, by_terminal_label = {expected_by_terminal_label}, "
                f"round_entries = {expected_round_entries}, by_exit_status = {expected_by_exit_status}, "
                f"by_error_class = {expected_by_error_class}, first_touch_by_model = {expected_first_touch_by_model}")
    with allure.step(f"then the population is {counters}"):
        with allure.step(f"then rows_emitted = {expected_rows_emitted}"):
            assert pop["rows_emitted"] == json.loads(expected_rows_emitted)
        with allure.step(f"then task_count = {expected_task_count}"):
            assert pop["task_count"] == json.loads(expected_task_count)
        with allure.step(f"then snapshot_tasks = {expected_snapshot_tasks}"):
            assert pop["snapshot_tasks"] == json.loads(expected_snapshot_tasks)
        with allure.step(f"then by_terminal_label = {expected_by_terminal_label}"):
            assert pop["by_terminal_label"] == json.loads(expected_by_terminal_label)
        with allure.step(f"then round_entries = {expected_round_entries}"):
            assert pop["round_entries"] == json.loads(expected_round_entries)
        with allure.step(f"then by_exit_status = {expected_by_exit_status}"):
            assert pop["by_exit_status"] == json.loads(expected_by_exit_status)
        with allure.step(f"then by_error_class = {expected_by_error_class}"):
            assert pop["by_error_class"] == json.loads(expected_by_error_class)
        with allure.step(f"then first_touch_by_model = {expected_first_touch_by_model}"):
            assert pop["first_touch_by_model"] == json.loads(expected_first_touch_by_model)
    with allure.step(f"then sample = {expected_sample}"):
        assert [r.get("key", "(none)") for r in got["rows"]] == ([] if expected_sample == "—" else expected_sample.split(", "))
    with allure.step(f"then first_rounds = {expected_first_rounds}"):
        if expected_first_rounds == "—":
            assert got["rows"] == []
        else:
            assert got["rows"][0]["rounds"] == json.loads(expected_first_rounds)


CARRIED = [
    pytest.param('—', 'empties', '{"key": "homelab#2009", "ts": "2026-09-25T13:00:00Z", "rounds": [["", "", null, false]]}', 'rounds = [model, exit_status, error_class, ci] per round', id='an empty text is not carried'),
    pytest.param('—', 'full', '{"key": "homelab#2012", "stack": "platform", "ts": "2026-09-25T14:00:00Z", "terminal_label": "agent/done", "issue_state": "closed", "snapshot": false, "budget_tier": "medium", "budget_cap_usd": 5, "total_cost_usd": 0, "wall_time_s": 60, "pr_url": "https://github.com/o/r/pull/1", "rounds": [["sonnet", "clean", null, true]]}', 'rounds = [model, exit_status, error_class, ci] per round', id='⚖ `false` and `0` are carried, a field outside the eleven is not'),
]


@labelled
@pytest.mark.parametrize("world, ledger, expected_first_row, expected_row_fields", CARRIED)
def test_ledger_window_sampled_row(world, ledger, expected_first_row, expected_row_fields):
    got = run(world, ledger)
    with allure.step(f"then first_row = {expected_first_row}"):
        assert got["rows"][0] == json.loads(expected_first_row)
    with allure.step(f"then row_fields = {expected_row_fields}"):
        assert got["row_fields"] == expected_row_fields


def test_full_row_old_vs_new():
    spec = importlib.util.spec_from_file_location("old_retro_pipeline", REPO / "agents" / "retro_pipeline.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    assert old.ledger_window([LEDGER_ROWS["full"]], WINDOW["since"], WINDOW["until"]) == answer("full")
