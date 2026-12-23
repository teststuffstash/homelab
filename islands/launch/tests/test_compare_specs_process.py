"""The ten `specs-process` replay fixtures as a COMPARISON — the old launcher's `REPLAY:specs-process-volume` clause,
with the card line of its `REPLAY:render_env_card` clause, vs `specs_process.py` with the spec-process line of
`card.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

Every fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/specs-process-adapter.sh`) at
that path. The copy holds the checkout's `agents/issue_body.py` and `agents/footprint.sh`, unedited. One ledger per
fixture that differs, `compare/specs-process-<fixture>.rulings.tsv`, rules every differing line; an unruled
difference and a ruling with no difference both fail.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
NAMES = ["reached", "not-reached", "field-absent", "pin-missing", "pin-unpublished", "pair-only", "extra-reached",
         "extra-and-primary", "extra-not-reached", "extra-readme-unpinned"]
FIXTURES = [f"specs-process/{n}" for n in NAMES]
EXTRA = {"agents/issue_body.py": REPO / "agents" / "issue_body.py", "agents/footprint.sh": REPO / "agents" / "footprint.sh"}
CONTROL = (
    "# >>>REPLAY:preflight-body-parser>>>\n:\n# <<<REPLAY:preflight-body-parser<<<\n"
    "# >>>REPLAY:image-volumes>>>\n:\n# <<<REPLAY:image-volumes<<<\n"
    "# >>>REPLAY:specs-process-volume>>>\nSPECS_PROCESS=\"\"\n# <<<REPLAY:specs-process-volume<<<\n"
    "# >>>REPLAY:render_env_card>>>\nrender_env_card() { :; }\n# <<<REPLAY:render_env_card<<<\n"
)
EMPTY_STATE = {"specs-process/not-reached", "specs-process/field-absent", "specs-process/extra-not-reached"}


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES, extra_files=EXTRA)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(COMPARE / "specs-process-adapter.sh", FIXTURES, extra_files=EXTRA)


def test_the_family_has_these_ten_fixtures() -> None:
    assert fixture_dirs("specs-process") == sorted(FIXTURES)


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, FIXTURES, extra_files=EXTRA)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture, old_streams, new_streams) -> None:
    old, new = old_streams[fixture][1], new_streams[fixture][1]
    assert new, f"{fixture}: no action stream"
    report = f"{fixture}: {'same' if old == new else 'DIFFERENT'}\n  old {old}\n  new {new}"
    allure.attach(report, name=f"comparison {fixture}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{fixture.replace('/', '-')}.rulings.tsv"
    rulings = ledger(path) if path.exists() else {}
    unruled, stale = check_rulings({fixture: (old, new)}, rulings)
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert (old != new) == (fixture in rulings), fixture


@pytest.mark.parametrize("fixture", FIXTURES)
def test_the_state_the_card_and_the_reads_are_the_old_launchers(fixture, old_streams, new_streams) -> None:
    keep = ("CALL gh ", "CALL iv_digest_of ", "OUT SPECS_PROCESS:", "OUT - **Spec process", "OUT card:", "RC ")
    old, new = ([ln for ln in s[fixture][1] if ln.startswith(keep)] for s in (old_streams, new_streams))
    assert old == new and old, fixture


def test_every_ledger_names_a_fixture_of_the_family() -> None:
    names = {p.name.removeprefix("specs-process-").removesuffix(".rulings.tsv")
             for p in COMPARE.glob("specs-process-*.rulings.tsv")}
    assert names <= set(NAMES), names


def test_control_target_differs_from_the_old_launcher_where_the_state_is_not_empty(tmp_path: Path, old_streams) -> None:
    src = (REPO / MEMBER).read_text(encoding="utf-8")
    for clause in ("specs-process-volume", "render_env_card", "preflight-body-parser", "image-volumes"):
        assert f">>>REPLAY:{clause}>>>" in src  # the control stands in for a launcher that has the clauses
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = action_streams(control, FIXTURES, extra_files=EXTRA)
    same = {fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1]}
    assert same == EMPTY_STATE, same


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("specs-process-adapter.sh", "specs-process-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("→", "WARN", "NOT mounted", "iv-process", "pullPolicy", "ADR-135", "ADR-156"):
        assert word not in text, word
