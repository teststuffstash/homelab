"""The two `image-volumes` replay fixtures as a COMPARISON — the old launcher's `REPLAY:image-volumes` clause vs
`image_volumes.py` with the image-volume lines of `card_facts.py` (rule 4 of `islands/README.md`). No case here
carries a `rule()` label.

Every fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/image-volumes-adapter.sh`) at
that path. One ledger per fixture, `compare/image-volumes-<leg>.rulings.tsv`, rules every differing line; an
unruled difference and a ruling with no difference both fail.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FIXTURES = ["image-volumes/resolve", "image-volumes/absent"]
CONTROL = "# >>>REPLAY:image-volumes>>>\nresolve_image_volumes() { IV_MOUNT=\"\"; IV_VOLUME=\"\"; IV_CARD=\"\"; }\n# <<<REPLAY:image-volumes<<<\n"


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(COMPARE / "image-volumes-adapter.sh", FIXTURES)


def test_the_family_has_these_two_fixtures() -> None:
    assert fixture_dirs("image-volumes") == sorted(FIXTURES)


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old_streams) -> None:
    resolve, absent = old_streams[FIXTURES[0]][1], old_streams[FIXTURES[1]][1]
    assert sum(ln.startswith("CALL iv_probe ") for ln in resolve) == 3
    assert sum("→ image volume" in ln for ln in resolve) == 2
    assert sum("WARN" in ln for ln in resolve) == 12
    assert any("fixer.imageVolumes is unreadable" in ln for ln in absent)


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture, old_streams, new_streams) -> None:
    old, new = old_streams[fixture][1], new_streams[fixture][1]
    assert new, f"{fixture}: no action stream"
    report = f"{fixture}: {'same' if old == new else 'DIFFERENT'}\n  old {old}\n  new {new}"
    allure.attach(report, name=f"comparison {fixture}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{fixture.replace('/', '-')}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings({fixture: (old, new)}, rulings)
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert (old != new) == (fixture in rulings), fixture


def test_the_island_asks_about_the_references_the_old_launcher_probed(old_streams, new_streams) -> None:
    fx = FIXTURES[0]
    calls = [[ln for ln in s[fx][1] if ln.startswith("CALL")] for s in (old_streams, new_streams)]
    assert calls[0] == calls[1] and len(calls[0]) == 3


def test_control_target_differs_from_the_old_launcher_on_both(tmp_path: Path, old_streams) -> None:
    src = (REPO / MEMBER).read_text(encoding="utf-8")
    assert ">>>REPLAY:image-volumes>>>" in src  # the control stands in for a launcher that has the clause
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = action_streams(control, FIXTURES)
    same = [fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1]]
    assert same == [], same


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("image-volumes-adapter.sh", "image-volumes-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("→", "WARN", "NOT mounted", "REFUSED", "mounted READ-ONLY", "IGNORED", "ADR-135"):
        assert word not in text, word
