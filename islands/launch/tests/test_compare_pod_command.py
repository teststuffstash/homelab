"""The pod-command replay families as a COMPARISON — the old launcher's `harness-run-cmd`,
`harness-enforce-default` and `opencode-session-config` clauses vs `pod_command.py` (rule 4 of
`islands/README.md`). No case here carries a `rule()` label.

Every fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/pod-command-adapter.sh`) at that
path. One ledger per family, `compare/<family>.rulings.tsv`, rules every differing line; an unruled difference and a
ruling with no difference both fail. A fixture whose two streams are equal has no ledger line. The six
`harness-run-cmd/re-review-*` fixtures replay `agents/re-review.sh`, another program, and are not compared.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
ADAPTER = COMPARE / "pod-command-adapter.sh"
RUN_CMD = [f"harness-run-cmd/{n}" for n in ("claude", "claude-gateway", "claude-mcp", "go", "goose", "goose-mcp", "opencode", "codex-mcp")]
ENFORCE = [f"harness-enforce-default/{n}" for n in ("flip", "explicit-wins", "monitor-untouched", "gateway")]
SESSION = ["opencode-session-config", "opencode-session-config/gateway", "opencode-session-config/with-mcp"]
FAMILIES = {"harness-run-cmd": RUN_CMD, "harness-enforce-default": ENFORCE, "opencode-session-config": SESSION}
FIXTURES = [fx for fxs in FAMILIES.values() for fx in fxs]
CLAUSES = ("harness-run-cmd", "harness-enforce-default", "opencode-session-config")
# a do-nothing target prints its own input back on these two, so they show no more than that
PRINTS_ITS_INPUT = ["harness-enforce-default/explicit-wins", "harness-enforce-default/monitor-untouched"]


@pytest.fixture(scope="module")
def old_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, FIXTURES)


@pytest.fixture(scope="module")
def new_streams() -> dict[str, tuple[int, list[str]]]:
    return action_streams(ADAPTER, FIXTURES)


def test_the_families_are_the_fifteen_fixtures_the_replay_has() -> None:
    assert len(FIXTURES) == 15
    for family, fixtures in FAMILIES.items():
        assert set(fixtures) <= set(fixture_dirs(family)), family


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    """The old side is checked before it is compared: a fixture run.sh does not report as holding fails here."""
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]


@pytest.mark.parametrize("family", list(FAMILIES))
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family, old_streams, new_streams) -> None:
    rows = FAMILIES[family]
    comparison = {fx: (old_streams[fx][1], new_streams[fx][1]) for fx in rows}
    empty = [fx for fx in rows if not new_streams[fx][1]]
    assert not empty, f"fixtures with no action stream: {empty}"
    path = COMPARE / f"{family}.rulings.tsv"
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name="comparison", attachment_type=allure.attachment_type.TEXT)
    print(report)
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled)
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_the_new_side_runs_every_fixture_to_the_end(new_streams) -> None:
    assert [fx for fx, (_, stream) in new_streams.items() if stream[-1:] != ["RC 0"]] == []


def test_control_target_differs_from_the_old_launcher_where_it_can(tmp_path: Path, old_streams) -> None:
    """A target whose three clauses do nothing: it differs on every run-cmd fixture, on all three session-config
    fixtures and on `flip` and `gateway`. `explicit-wins` and `monitor-untouched` print their own input back."""
    src = ADAPTER.read_text(encoding="utf-8")
    for name in CLAUSES:
        head, rest = src.split(f">>>REPLAY:{name}>>>\n")
        tail = rest.split(f"# <<<REPLAY:{name}<<<")[1]
        src = head + f">>>REPLAY:{name}>>>\n:\n# <<<REPLAY:{name}<<<" + tail
    control = tmp_path / "agent-session.sh"
    control.write_text(src, encoding="utf-8")
    stub = action_streams(control, FIXTURES)
    same = sorted(fx for fx in FIXTURES if stub[fx][1] == old_streams[fx][1])
    assert same == sorted(PRINTS_ITS_INPUT), same


def test_adapter_translates_only() -> None:
    text = (COMPARE / "pod-command-adapter.sh").read_text(encoding="utf-8") + (COMPARE / "pod-command-adapter.py").read_text(encoding="utf-8")
    for word in ("--dangerously-skip-permissions", "--max-turns", "GOOSE_MAX_TOKENS", "ANTHROPIC_MODEL", "allow_login_shell",
                 "Read /tmp/fix-recipe.yaml", "permission"):
        assert word not in text.replace("`", ""), word
