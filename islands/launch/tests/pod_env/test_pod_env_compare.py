"""The `gateway-env-pull` and `cred-inject-unconditional` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:gateway-env-pull` and `REPLAY:cred-inject` clauses vs `pod_env.py` (rule 4 of `islands/README.md`). No case
here carries a `rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/pod-env-adapter.sh`) at that path.
One ledger per family, `compare/gateway-env-pull.rulings.tsv` and `compare/cred-inject-unconditional.rulings.tsv`,
rules every differing line; an unruled difference and a ruling with no difference both fail. The old side is checked
first: a case fails when `run.sh` does not report that a fixture holds.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds, row_ids, streams
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
ENV_PULL = "gateway-env-pull"
CRED = "cred-inject-unconditional"
ENV_PULL_ROWS = [f"{ENV_PULL}/off", f"{ENV_PULL}/on"]
CRED_FIXTURES = [f"{CRED}/{leg}" for leg in ("gateway", "claude-opt-out-ignored", "opt-out-ignored", "no-proxy-breakglass")]
CONTROL = (
    "# >>>REPLAY:gateway-env-pull>>>\nLLM_ENV=\"\"; GW_TOKEN_MOUNT=\"\"; GW_TOKEN_VOLUME=\"\"\n# <<<REPLAY:gateway-env-pull<<<\n"
    "# >>>REPLAY:cred-inject>>>\nOR_KEY_ENV=\"\"; CRED_BROKER_ENV=\"\"; OC_INJECT=\"\"\n# <<<REPLAY:cred-inject<<<\n"
)
ADAPTER = COMPARE / "pod-env-adapter.sh"


def _env_pull(target: Path) -> dict[str, tuple[int, list[str]]]:
    got = streams(target, family=ENV_PULL, member=MEMBER)
    return {f"{ENV_PULL}/{r}": (0, got[r]) for r in row_ids(ENV_PULL) if r in got}


def _all(target: Path) -> dict[str, tuple[int, list[str]]]:
    return {**_env_pull(target), **action_streams(target, CRED_FIXTURES)}


@pytest.fixture(scope="module")
def old() -> dict[str, tuple[int, list[str]]]:
    return _all(REPO / MEMBER)


@pytest.fixture(scope="module")
def new() -> dict[str, tuple[int, list[str]]]:
    return _all(ADAPTER)


def test_the_families_have_these_fixtures() -> None:
    assert row_ids(ENV_PULL) == ["off", "on"]
    assert {f for f in fixture_dirs(CRED)} >= set(CRED_FIXTURES)  # a fixture #5040 adds is not this item's


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, [ENV_PULL, *CRED_FIXTURES])
    assert held == dict.fromkeys([ENV_PULL, *CRED_FIXTURES], True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert any(ln.startswith("OUT → gateway(sessions): pod LLM env = pulled in-pod") for ln in old[f"{ENV_PULL}/on"][1])
    assert any("GOOSE_PROVIDER" in ln for ln in old[f"{ENV_PULL}/off"][1])
    assert any(ln.startswith("OUT → cred-inject") for ln in old[f"{CRED}/gateway"][1])
    assert "OUT OR_KEY: REAL (secretKeyRef)" in old[f"{CRED}/no-proxy-breakglass"][1]


@pytest.mark.parametrize("family, fixtures", [(ENV_PULL, ENV_PULL_ROWS), (CRED, CRED_FIXTURES)], ids=[ENV_PULL, CRED])
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family, fixtures, old, new) -> None:
    comparison = {fx: (old[fx][1], new[fx][1]) for fx in fixtures}
    assert all(n for _, n in comparison.values()), "a fixture with no action stream on the island's side"
    report = "\n".join(f"{fx}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for fx, (o, n) in comparison.items())
    allure.attach(report, name=f"comparison {family}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{family}.rulings.tsv"
    rulings = ledger(path)
    unruled, stale = check_rulings(comparison, rulings)
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_the_cred_ledger_says_what_the_comparison_cannot_see() -> None:
    head = [ln for ln in (COMPARE / f"{CRED}.rulings.tsv").read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
    text = "\n".join(head)
    assert "GIT_BROKER: set" in text and "#5040" in text and "LAUNCH-POD-CRED" in text


def test_control_target_differs_from_the_old_launcher_on_the_blocks_it_does_nothing_for(tmp_path: Path, old) -> None:
    src = (REPO / MEMBER).read_text(encoding="utf-8")
    assert ">>>REPLAY:gateway-env-pull>>>" in src and ">>>REPLAY:cred-inject>>>" in src
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = _all(control)
    for fx in (f"{ENV_PULL}/on", f"{CRED}/gateway"):
        assert stub[fx][1] != old[fx][1], fx


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("pod-env-adapter.sh", "pod-env-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("→", "git-token", "agent-gateway", "svc.cluster.local", "/var/run", "openrouter", "WARN", "REFUSED"):
        assert word not in text, word
