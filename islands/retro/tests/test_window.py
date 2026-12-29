"""RETRO-WINDOW-CUTOFF (specs/pipeline.md) — no world. One case per row of the page's table: every input is a cell of
the row or a constant its legend names. The store holds the row's checkpoint and nothing else, and records every key
it is asked for and every write."""

import allure
import pytest
from conftest import rule

from retro_island.window import CheckpointError, WindowRefused, window

pytestmark = rule("RETRO-WINDOW-CUTOFF")

ROWS = [
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', '—', '—', '2026-09-21T00:00:00Z', '2026-09-28T00:00:00Z', 'window', id='first run covers the preceding week'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '2026-09-14T00:00:00Z', '2026-09-14T00:00:00Z', '2026-09-28T00:00:00Z', 'window', id='⚖ a missed week extends the next window'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '2026-09-28T00:00:00Z', '—', '—', 'refused', id='a published week is refused'),
    pytest.param('—', 'platform', '2026-09-28T00:00:00Z', '—', '—', '2026-09-21T00:00:00Z', '2026-09-28T00:00:00Z', 'window', id='a run at the cutoff itself ends there'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'feedback-triage', '2026-09-28T00:00:00Z', '2026-09-21T00:00:00Z', '2026-09-28T00:00:00Z', 'window', id="another series' checkpoint never moves this window"),
    pytest.param('—', 'feedback-triage', '2026-09-30T13:00:00Z', 'feedback-triage', '2026-09-14T00:00:00Z', '2026-09-14T00:00:00Z', '2026-09-28T00:00:00Z', 'window', id='a series reads its own checkpoint'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '(none)', '—', '—', 'raises', id='⚖ a checkpoint without an `until` is never a first run'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '2026-09-16T12:00:00Z', '2026-09-16T12:00:00Z', '2026-09-28T00:00:00Z', 'window', id='⚖ a checkpoint inside a week starts the window there'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '2026-09-14', '—', '—', 'raises', id='⚖ an `until` that is a date alone raises'),
    pytest.param('—', 'platform', '2026-09-30T13:00:00Z', 'platform', '(a list)', '—', '—', 'raises', id='⚖ a checkpoint that is no object raises'),
]


class RecordingStore:
    def __init__(self, held: dict):
        self.held, self.asked, self.writes = held, [], []

    def get(self, key, default=None):
        self.asked.append(key)
        return self.held.get(key, default)

    def put(self, key, value):
        self.writes.append(key)


def seeded(series, checkpoint_of, checkpoint_until):
    if checkpoint_of == "—":
        return {}
    shapes = {"(none)": {}, "(a list)": []}
    value = shapes.get(checkpoint_until, {"until": checkpoint_until})
    return {f"{checkpoint_of}/checkpoint.json": value}


@pytest.mark.parametrize("world, series, now, checkpoint_of, checkpoint_until, expected_since, expected_until, expected_outcome", ROWS)
def test_window(world, series, now, checkpoint_of, checkpoint_until, expected_since, expected_until, expected_outcome):
    allure.dynamic.parameter("world", world)
    store = RecordingStore(seeded(series, checkpoint_of, checkpoint_until))
    if expected_outcome == "window":
        got = window(series, now, store)
        assert got == {"since": expected_since, "until": expected_until}
    elif expected_outcome == "refused":
        with pytest.raises(WindowRefused):
            window(series, now, store)
    else:
        with pytest.raises(ValueError) as e:
            window(series, now, store)
        assert isinstance(e.value, CheckpointError)
        assert not isinstance(e.value, WindowRefused)
    assert store.asked == [f"{series}/checkpoint.json"]
    assert store.writes == []

