"""RETRO-BUNDLE-FROZEN (specs/pipeline.md) — no world. No table row: the section's sentence that whatever JSON value the
store holds under the window's `bundle.json` key is the retry's bundle, on the value `null`, which a read with no default
cannot tell from an absent key. The call is `main` of the command over a store directory that holds what a fresh freeze
would need, so a run that reads the held `null` as no bundle freezes over it."""

from conftest import rule
from test_prepare import ALL, KEY
from test_prepare_cli import lay_out, snapshot

from retro_island.pipeline import main

pytestmark = rule("RETRO-BUNDLE-FROZEN")


def test_prepare_returns_a_held_null(tmp_path, capsys):
    store, output, argv = lay_out(tmp_path, "—", "—", ALL, "no", "8 tasks")
    held = store / KEY / "bundle.json"
    held.parent.mkdir(parents=True)
    held.write_text("null", encoding="utf-8")
    before = snapshot(store)

    code = main(["prepare", *argv])

    assert snapshot(store) == before
    assert (code, *capsys.readouterr()) == (0, "frozen activity bundle none\n", "")
    assert output.read_text(encoding="utf-8") == "null\n"
