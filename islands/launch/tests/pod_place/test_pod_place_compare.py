"""The `ride-size`, `opencode-hostaliases` and `guest-kmsg` replay fixtures as a COMPARISON — the old launcher's
clauses `REPLAY:ride-size`, `REPLAY:opencode-hostaliases` and `REPLAY:guest-kmsg` vs `pod_place.py` (rule 4 of
`islands/README.md`). No case here carries a `rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/pod-place-adapter.sh`) at that
path. One ledger per family, `compare/<family>.rulings.tsv`, rules every differing line; an unruled difference and a
ruling with no difference both fail. The old side is checked first: a case fails when `run.sh` does not report that a
fixture holds. The sidecar's script as a whole is held against the old launcher's in `test_pod_place_sidecar.py`.
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
ADAPTER = COMPARE / "pod-place-adapter.sh"
FAMILIES = {
    "ride-size": ["ride-size"],
    "opencode-hostaliases": [f"opencode-hostaliases/{leg}" for leg in
                             ("default-profile", "enforced-non-opencode", "monitor-mode", "node-profile", "non-opencode")],
    "guest-kmsg": ["guest-kmsg"],
}
ALL = [fx for fixtures in FAMILIES.values() for fx in fixtures]
CONTROL = (
    "# >>>REPLAY:ride-size>>>\nride_size_envelope() { AGENT_REQUESTS=\"\"; AGENT_LIMITS=\"\"; AFFINITY=\"\"; }\n# <<<REPLAY:ride-size<<<\n"
    "# >>>REPLAY:opencode-hostaliases>>>\nHOST_ALIASES=\"\"\n# <<<REPLAY:opencode-hostaliases<<<\n"
    "# >>>REPLAY:guest-kmsg>>>\nguest_kmsg_reader() { cat > /dev/null; }\n# <<<REPLAY:guest-kmsg<<<\n"
)


@pytest.fixture(scope="module")
def old() -> dict[str, tuple[int, list[str]]]:
    return action_streams(REPO / MEMBER, ALL)


@pytest.fixture(scope="module")
def new() -> dict[str, tuple[int, list[str]]]:
    return action_streams(ADAPTER, ALL)


def test_the_families_have_these_fixtures() -> None:
    assert fixture_dirs("ride-size") == ["ride-size"] and fixture_dirs("guest-kmsg") == ["guest-kmsg"]
    assert fixture_dirs("opencode-hostaliases") == sorted(FAMILIES["opencode-hostaliases"])


def test_the_old_launcher_holds_each_fixture_against_its_recorded_stream() -> None:
    held = holds(REPO / MEMBER, ALL)
    assert held == dict.fromkeys(ALL, True), [fx for fx, ok in held.items() if not ok]


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert sum(ln.startswith("OUT → ride size class: ") for ln in old["ride-size"][1]) == 13
    assert "OUT HOST_ALIASES: (empty)" in old["opencode-hostaliases/monitor-mode"][1]
    assert "OUT guest-kmsg: 4,12,300,-;I/O error, dev vdb" in old["guest-kmsg"][1]


@pytest.mark.parametrize("family", FAMILIES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(family, old, new) -> None:
    comparison = {fx: (old[fx][1], new[fx][1]) for fx in FAMILIES[family]}
    assert all(n for _, n in comparison.values()), "a fixture with no action stream on the island's side"
    report = "\n".join(f"{fx}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for fx, (o, n) in comparison.items())
    allure.attach(report, name=f"comparison {family}", attachment_type=allure.attachment_type.TEXT)
    print(report)
    path = COMPARE / f"{family}.rulings.tsv"
    unruled, stale = check_rulings(comparison, ledger(path))
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_control_target_differs_from_the_old_launcher_where_the_clauses_have_something_to_do(tmp_path: Path, old) -> None:
    src = (REPO / MEMBER).read_text(encoding="utf-8")
    assert all(f">>>REPLAY:{c}>>>" in src for c in ("ride-size", "opencode-hostaliases", "guest-kmsg"))
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = action_streams(control, ALL)
    differs = {fx for fx in ALL if stub[fx][1] != old[fx][1]}
    # three legs of the host-alias family print an empty list, which a clause that does nothing prints too
    assert differs == set(ALL) - {"opencode-hostaliases/monitor-mode", "opencode-hostaliases/non-opencode"}, differs


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("pod-place-adapter.sh", "pod-place-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("→", "WARN", "nx-01", "models.dev", "kyverno", "registry.npmjs.org", "awk", "kata", "dind-"):
        assert word not in text, word
