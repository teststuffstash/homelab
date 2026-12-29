"""The `argv-payload/over-ceiling` and `argv-payload/warn-band` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:argv-payload-ceiling` clause over `agents/argv-guard.sh` vs `pod_manifest.py` (rule 4 of
`islands/README.md`). No case here carries a `rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/pod-manifest-adapter.sh`) at that
path; both runs have `agents/argv-guard.sh` copied, unedited, beside it. One ledger per fixture,
`compare/argv-payload-over-ceiling.rulings.tsv` and `compare/argv-payload-warn-band.rulings.tsv`, rules every differing
line; an unruled difference and a ruling with no difference both fail. The old side is checked first: a case fails when
`run.sh` does not report that a fixture holds. `argv-payload/retro-handoff` is the retro launcher's and is not run.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FIXTURES = ["argv-payload/over-ceiling", "argv-payload/warn-band"]
GUARD = {"agents/argv-guard.sh": REPO / "agents" / "argv-guard.sh"}
ADAPTER = COMPARE / "pod-manifest-adapter.sh"
CONTROL = "# >>>REPLAY:argv-payload-ceiling>>>\n:\n# <<<REPLAY:argv-payload-ceiling<<<\n"


def _streams(target: Path) -> dict[str, tuple[int, list[str]]]:
    return action_streams(target, FIXTURES, extra_files=GUARD)


@pytest.fixture(scope="module")
def old() -> dict[str, tuple[int, list[str]]]:
    return _streams(REPO / MEMBER)


@pytest.fixture(scope="module")
def new() -> dict[str, tuple[int, list[str]]]:
    return _streams(ADAPTER)


def test_the_family_has_these_fixtures() -> None:
    assert set(fixture_dirs("argv-payload")) >= set(FIXTURES)


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, FIXTURES, extra_files=GUARD)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture, old, new) -> None:
    comparison = {fixture: (old[fixture][1], new[fixture][1])}
    assert all(n for _, n in comparison.values()), "a fixture with no action stream on the island's side"
    o, n = comparison[fixture]
    report = f"{fixture}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}"
    allure.attach(report, name=f"comparison {fixture}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{fixture.replace('/', '-')}.rulings.tsv"
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_control_target_differs_from_the_old_launcher_on_both(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = _streams(control)
    for fx in FIXTURES:
        assert stub[fx][1] != old[fx][1], fx


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("pod-manifest-adapter.sh", "pod-manifest-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("⚠", "REFUSED", "FATAL", "limit of one", "131072", "MAX_ARG_STRLEN"):
        assert word not in text, word
