"""RETRO-BUNDLE-FROZEN's held value `null` (unlabelled — proves no requirement row: the section's prose says it, no table
row does). A read with no default cannot tell a held `null` from an absent key. The call is `main` of the command over a
store directory that holds what a fresh freeze would need, so a run that reads the `null` as no bundle freezes over it."""

from test_prepare import ALL, KEY
from test_prepare_cli import lay_out, snapshot

from retro_island.pipeline import main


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
