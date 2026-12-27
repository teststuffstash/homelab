"""RETRO-BUNDLE-FROZEN (specs/pipeline.md) — no world. One case per row of the page's second table: every input is a cell
of the row or a constant its legend names, and the one call is `main` of the command over a store directory of a
temporary directory. The commit and the committed reports are the checkout's; nothing reaches GitHub or the bucket."""

import json

import allure
import pytest
from conftest import rule
from test_prepare import ALL, HELD, KEY, NOW, START

from retro_island.pipeline import main

pytestmark = rule("RETRO-BUNDLE-FROZEN")

HEADERS = "world, arguments, checkpoint, activity_until, held, ledger, expected_exit, expected_stdout, expected_output, expected_task_count, expected_store, expected_error"
FROZEN = "frozen activity bundle <id>"
ADDED = "the bundle is added"
SAME = "as it was"
FAILED = "retro pipeline failed: "
FAILED_CELL = "`retro pipeline failed: …`"
PUBLISHED = '{"until": "2026-09-28T00:00:00Z"}'

ROWS = [
    ("a week with enough tasks is frozen", "—", "--min-tasks 8", "—", ALL, "no", "8 tasks", 0, FROZEN, "the bundle", "8", ADDED, "—"),
    ("the floor is 8 when none is given", "—", "—", "—", ALL, "no", "7 tasks", 3, "—", "—", "—", SAME, "`GUARD REFUSED: 7 ledger task(s)…`"),
    ("⚖ a thin week is quiet and writes nothing", "—", "--min-tasks 8", "—", ALL, "no", "3 tasks", 3, "—", "—", "—", SAME, "`GUARD REFUSED: 3 ledger task(s)…`"),
    ("⚖ a week with no task is a failed run, not a quiet one", "—", "--min-tasks 8", "—", ALL, "no", "0 tasks", 1, "—", "—", "—", SAME, FAILED_CELL),
    ("⚖ a ledger the store does not hold is a week with no task", "—", "--min-tasks 8", "—", ALL, "no", "—", 1, "—", "—", "—", SAME, FAILED_CELL),
    ("with a floor of 0 an empty week is frozen", "—", "--min-tasks 0", "—", ALL, "no", "0 tasks", 0, FROZEN, "the bundle", "0", ADDED, "—"),
    ("⚖ a retry returns the held bundle whatever the floor", "—", "--min-tasks 8", "—", ALL, "yes", "3 tasks", 0, FROZEN, "the bundle", "—", SAME, "—"),
    ("a run with no ledger has no floor", "—", "--no-ledger --min-tasks 8", "—", "—", "no", "—", 0, FROZEN, "the bundle", "0", ADDED, "—"),
    ("coverage short of the cutoff fails the run", "—", "--min-tasks 8", "—", "2026-09-27T23:30:00Z", "no", "8 tasks", 1, "—", "—", "—", SAME, FAILED_CELL),
    ("a published week fails the run", "—", "--min-tasks 8", PUBLISHED, ALL, "no", "8 tasks", 1, "—", "—", "—", SAME, FAILED_CELL),
    ("a floor that is no number is a usage error", "—", "--min-tasks many", "—", ALL, "no", "8 tasks", 2, "—", "—", "—", SAME, "a usage error"),
    ("a floor below 0 is a usage error", "—", "--min-tasks -1", "—", ALL, "no", "8 tasks", 2, "—", "—", "—", SAME, "a usage error"),
    ("a thin week short of the cutoff is a failed run", "—", "--min-tasks 8", "—", "2026-09-27T23:30:00Z", "no", "3 tasks", 1, "—", "—", "—", SAME, FAILED_CELL),
    ("a held value without a `bundle_id` is named `none`", "—", "--min-tasks 8", "—", ALL, "no id", "8 tasks", 0, "frozen activity bundle none", "the bundle", "—", SAME, "—"),
]


def lay_out(tmp_path, arguments, checkpoint, activity_until, held, ledger):
    """The store directory, the output file's path and the argv of a row."""
    store, output = tmp_path / "store", tmp_path / "out" / "bundle.json"
    store.mkdir(parents=True)
    output.parent.mkdir()

    def write(key, text):
        (store / key).parent.mkdir(parents=True, exist_ok=True)
        (store / key).write_text(text, encoding="utf-8")

    if checkpoint != "—":
        write("platform/checkpoint.json", checkpoint)
    if activity_until != "—":
        write("activity.json", json.dumps({"version": 1, "events": [], "items": {}, "collected_until": activity_until, "observed_at": NOW}))
    if held == "yes":
        write(f"{KEY}/bundle.json", json.dumps(HELD))
    elif held == "no id":
        write(f"{KEY}/bundle.json", json.dumps({"series": "platform"}))
    if ledger != "—":
        count = int(ledger.split()[0])
        write("_ledger.jsonl", "".join(json.dumps({**START, "key": f"homelab#{2001 + i}"}) + "\n" for i in range(count)))
    argv = [] if arguments == "—" else arguments.split()
    return store, output, argv + ["--output", str(output), "--store", str(store), "--now", NOW]


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_prepare_command(tmp_path, capsys, world, arguments, checkpoint, activity_until, held, ledger, expected_exit, expected_stdout, expected_output, expected_task_count, expected_store, expected_error):
    allure.dynamic.parameter("world", world)
    store, output, argv = lay_out(tmp_path, arguments, checkpoint, activity_until, held, ledger)
    before = snapshot(store)

    code = main(["prepare", *argv])
    out, err = capsys.readouterr()

    assert code == expected_exit
    after = snapshot(store)
    if expected_store == ADDED:
        assert after == {**before, f"{KEY}/bundle.json": after[f"{KEY}/bundle.json"]} and len(after) == len(before) + 1
    else:
        assert after == before

    errors = err.splitlines()
    if expected_error == "—":
        assert errors == []
    elif expected_error == "a usage error":
        assert errors and errors[0].startswith("usage: ")
    elif expected_error == FAILED_CELL:
        assert errors and errors[-1].startswith(FAILED) and len(errors[-1]) > len(FAILED)
    else:
        assert len(errors) == 1 and errors[0].startswith(expected_error.strip("`").removesuffix("…"))

    if expected_output == "—":
        assert not output.exists()
        assert (out, expected_stdout, expected_task_count) == ("", "—", "—")
        return
    text = output.read_text(encoding="utf-8")
    assert text.endswith("\n") and text.count("\n") == 1
    bundle = json.loads(text)
    assert bundle == json.loads(after[f"{KEY}/bundle.json"])
    assert out == expected_stdout.replace("<id>", bundle.get("bundle_id", "")) + "\n"
    count = bundle.get("ledger", {}).get("population", {}).get("task_count")
    assert ("—" if count is None else str(count)) == expected_task_count
