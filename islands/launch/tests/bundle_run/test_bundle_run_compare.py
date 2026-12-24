"""The `context-prefetch/fix-round` and `fix-round-cm-*` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:context-prefetch` clause vs `bundle_run.py` (rule 4 of `islands/README.md`). No case here carries a
`rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with a target built from the test-side adapter
(`compare/bundle-run-adapter.sh`): the old clause's own reads of the bundle, up to its "Write the bundle to a
ConfigMap" comment, then the adapter's tail, which hands the bundle to the component. So what is compared is
the ConfigMap's part of the clause; the reads of the bundle are the old launcher's on both sides (the island's
own are the rows of `context.md`). One ledger per fixture, `compare/context-prefetch-<fixture>.rulings.tsv`,
rules every differing line; an unruled difference and a ruling with no difference both fail. The old side is
checked first: a case fails when `run.sh` does not report that a fixture holds.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FAMILY = "context-prefetch"
LEGS = ["fix-round", *(f"fix-round-cm-{n}" for n in (
    "refused", "forbidden", "live-pod", "orphan-old", "orphan-fresh", "stale-failed-pod", "stale-no-pod", "stale-no-owner"))]
FIXTURES = [f"{FAMILY}/{leg}" for leg in LEGS]
OPEN, CLOSE = "# >>>REPLAY:context-prefetch>>>", "# <<<REPLAY:context-prefetch<<<"
WRITE_MARK = "# ── Write the bundle to a ConfigMap"
SPLICE = "# @@OLD-READS@@"


def _old_reads() -> str:
    src = (REPO / MEMBER).read_text(encoding="utf-8").splitlines(keepends=True)
    opened = next(i for i, ln in enumerate(src) if ln.strip() == OPEN)
    start = next(i for i, ln in enumerate(src[opened:], opened) if ln.strip() == "if command -v gh >/dev/null 2>&1; then") + 1
    end = next(i for i, ln in enumerate(src) if ln.strip().startswith(WRITE_MARK))
    return "".join(src[start:end])


def _target(tmp: Path) -> Path:
    text = (COMPARE / "bundle-run-adapter.sh").read_text(encoding="utf-8")
    assert text.count(SPLICE) == 1
    target = tmp / "agent-session.sh"
    target.write_text(text.replace(SPLICE + "\n", _old_reads()), encoding="utf-8")
    return target


def _streams(target: Path) -> dict[str, list[str]]:
    got = action_streams(target, FIXTURES, member=MEMBER)
    return {fx: stream for fx, (_rc, stream) in got.items()}


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return _streams(REPO / MEMBER)


@pytest.fixture(scope="module")
def new(tmp_path_factory) -> dict[str, list[str]]:
    return _streams(_target(tmp_path_factory.mktemp("bundle-run-target")))


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert any(ln.startswith("CALL kubectl create -f -") for ln in old[f"{FAMILY}/fix-round"])
    stale = old[f"{FAMILY}/fix-round-cm-stale-no-pod"]
    assert "CALL kubectl -n agent-runs delete configmap agent-test-project-issue-1175-r1-context --ignore-not-found" in stale
    assert any("falling back to argv delivery: Error from server (Forbidden)" in ln for ln in old[f"{FAMILY}/fix-round-cm-forbidden"])


@pytest.mark.parametrize("leg", LEGS)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(leg: str, old, new) -> None:
    fixture = f"{FAMILY}/{leg}"
    assert new[fixture], "a fixture with no action stream on the island's side"
    o, n = old[fixture], new[fixture]
    report = f"{leg}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}"
    allure.attach(report, name=f"comparison {leg}", attachment_type=allure.attachment_type.TEXT)
    path = COMPARE / f"{FAMILY}-{leg}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings({fixture: (o, n)}, {fixture: rulings.get(fixture, [])} if rulings else {})
    # a ledger line is keyed by the fixture's path under `fixtures/`
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)
    assert set(rulings) <= {fixture}, f"{path.name} rules a row that is not {fixture}"


def test_control_target_differs_from_the_old_launcher_on_every_fixture(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(f"{OPEN}\n:\n{CLOSE}\n", encoding="utf-8")
    stub = _streams(control)
    for fx in FIXTURES:
        assert stub[fx] != old[fx], fx


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("bundle-run-adapter.sh", "bundle-run-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("AlreadyExists", "Forbidden", "falling back", "stale bundle", "ownerReference patch", "900"):
        assert word not in text, word
