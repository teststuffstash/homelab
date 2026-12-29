"""The `nix-registry-env`, `python-profile-env`, `context-repos-prelude` and `claude-session-ref` replay fixtures as a
COMPARISON — the old launcher's clauses vs `pod_setup.py` (rule 4 of `islands/README.md`). No case here carries a
`rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/pod-setup-adapter.sh`) at that
path. One ledger per family, `compare/<family>.rulings.tsv`, rules every differing line; an unruled difference and a
ruling with no difference both fail. The old side is checked first: a case fails when `run.sh` does not report that a
fixture holds. A fixture whose two streams are equal has no ledger line.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
ADAPTER = COMPARE / "pod-setup-adapter.sh"
FAMILIES = {
    "nix-registry-env": ["nix-registry-env"],
    "python-profile-env": ["python-profile-env/python", "python-profile-env/other"],
    "context-repos-prelude": ["context-repos-prelude"],
    "claude-session-ref": ["claude-session-ref/gateway-ride"],
}
FIXTURES = [fx for fixtures in FAMILIES.values() for fx in fixtures]
CLAUSES = ("nix-registry-env", "python-profile-env", "context-repos-prelude", "claude-session-ref")


@pytest.fixture(scope="module")
def old() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES)


@pytest.fixture(scope="module")
def new() -> dict[str, tuple[int, list[str]]]:
    return action_streams(ADAPTER, FIXTURES)


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert "OUT         - name: NIX_CONFIG" in old["nix-registry-env"][1]
    assert "OUT         - name: UV_FROZEN" in old["python-profile-env/python"][1]
    assert "OUT PYTHON_ENV: (empty)" in old["python-profile-env/other"][1]
    assert any(ln.startswith("OUT CTX_PRELUDE: mkdir -p /work/context-repos; git clone") for ln in old["context-repos-prelude"][1])
    assert "OUT OTEL entries: 5" in old["claude-session-ref/gateway-ride"][1]


@pytest.mark.parametrize("family", list(FAMILIES))
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family, old, new) -> None:
    comparison = {fx: (old[fx][1], new[fx][1]) for fx in FAMILIES[family]}
    empty = [fx for fx, (_, n) in comparison.items() if not n]
    assert not empty, f"fixtures with no action stream on the island's side: {empty}"
    report = "\n".join(f"{fx}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for fx, (o, n) in comparison.items())
    allure.attach(report, name=f"comparison {family}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{family}.rulings.tsv"
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_the_new_side_runs_every_fixture_to_the_end(new) -> None:
    assert [fx for fx, (_, stream) in new.items() if stream[-1:] != ["RC 0"]] == []


@pytest.mark.parametrize("family", list(FAMILIES))
def test_a_ruling_with_no_difference_fails(family, old, new) -> None:
    """The ledger check is not vacuous: a line for a fixture that does not differ, or a pattern nothing matches, is stale."""
    comparison = {fx: (old[fx][1], new[fx][1]) for fx in FAMILIES[family]}
    bogus = {fx: [("spec", "a ruling nothing needs", re.compile("^NO SUCH LINE$"))] for fx in comparison}
    _, stale = check_rulings(comparison, bogus)
    assert len(stale) == len(comparison)


def test_control_target_differs_from_the_old_launcher_where_the_clauses_have_work(tmp_path: Path, old) -> None:
    """A target whose four clauses do nothing prints an empty fragment: it differs on every fixture whose old clause
    prints one — all but `python-profile-env/other`, whose fragment is empty on both sides."""
    src = ADAPTER.read_text(encoding="utf-8")
    for name in CLAUSES:
        head, rest = src.split(f">>>REPLAY:{name}>>>\n")
        tail = rest.split(f"# <<<REPLAY:{name}<<<")[1]
        src = head + f">>>REPLAY:{name}>>>\nNIX_ENV=; PYTHON_ENV=; CTX_PRELUDE=; CLAUDE_ENV=\n# <<<REPLAY:{name}<<<" + tail
    control = tmp_path / "agent-session.sh"
    control.write_text(src, encoding="utf-8")
    stub = action_streams(control, FIXTURES)
    same = sorted(fx for fx in FIXTURES if stub[fx][1] == old[fx][1])
    assert same == ["python-profile-env/other"], same


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("pod-setup-adapter.sh", "pod-setup-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("flake-registry", "192.168", "npm-cache", "otlp", "http/protobuf", "git clone", "WARN", "only-system"):
        assert word not in text, word
