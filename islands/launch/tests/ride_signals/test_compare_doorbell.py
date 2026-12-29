"""The doorbell of the `strike-retry` replay family as a COMPARISON — the old launcher's `REPLAY:doorbell-ring`
clause vs `doorbell.py` (rule 4 of `islands/README.md`). No case here carries a `rule()` label.

The 16 rows run through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`doorbell-adapter.sh`) at that path.
Per row what is compared is the ring: its address and its body (as a JSON value), or that there is none. The
old side holds its recorded expectations before it is compared. `compare/strike-retry.rulings.tsv` rules every
differing line; an unruled difference and a ruling with no difference both fail.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, judged, row_ids, streams
from test_compare import check_rulings, ledger

HERE = Path(__file__).resolve().parent
MEMBER = "agents/agent-session.sh"
FAMILY = "strike-retry"
ENV = {"RIDE_SIGNALS_DIR": str(HERE)}
STACKS = {"agents/stacks.json": REPO / "agents" / "stacks.json"}  # the old clause reads it at `$HERE/stacks.json`
RULINGS = COMPARE / "strike-retry.rulings.tsv"
RING = re.compile(r"^CALL curl -m 5 -s -X POST -H Content-Type: application/json -d (?P<body>\{.*\}) (?P<url>\S+)$")
CONTROL = "# >>>REPLAY:strike-retry>>>\n:\n# <<<REPLAY:strike-retry<<<\n# >>>REPLAY:doorbell-ring>>>\n:\n# <<<REPLAY:doorbell-ring<<<\n"


def rings(stream: list[str]) -> list[str]:
    """The rings of a stream: `RING <address> <body as a canonical JSON value>` each, or `NO RING`."""
    found = []
    for ln in stream:
        if m := RING.match(ln):
            found.append(f"RING {m['url']} {json.dumps(json.loads(m['body']), sort_keys=True, separators=(',', ':'))}")
    return found or ["NO RING"]


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    return {r: rings(s) for r, s in streams(REPO / MEMBER, family=FAMILY, member=MEMBER, extra_files=STACKS).items()}


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return {r: rings(s) for r, s in streams(HERE / "doorbell-adapter.sh", extra_env=ENV, family=FAMILY, member=MEMBER, extra_files=STACKS).items()}


def test_the_family_has_16_rows() -> None:
    assert len(row_ids(FAMILY)) == 16


def test_the_old_launcher_side_holds_before_it_is_compared() -> None:
    out = judged(REPO / MEMBER, FAMILY, MEMBER, STACKS)
    assert "16 passed, 0 failed" in out and "Every clause fixture holds." in out, out


def test_an_old_side_that_degrades_fails_the_suite() -> None:
    """The copy without `stacks.json`: the old clause cannot run, and the check says so."""
    assert "16 passed, 0 failed" not in judged(REPO / MEMBER, FAMILY, MEMBER, None)


def test_the_ring_reader_reads_both_sides() -> None:
    line = 'CALL curl -m 5 -s -X POST -H Content-Type: application/json -d {"unit":"-","repo":"r"} http://d.test/coordinate/coordinate'
    assert rings(["OUT x", line]) == ['RING http://d.test/coordinate/coordinate {"repo":"r","unit":"-"}']
    assert rings(["CALL curl -m 5 http://router.test/router-status"]) == ["NO RING"]


@pytest.fixture(scope="module")
def comparison(old, new) -> dict[str, tuple[list[str], list[str]]]:
    ids = row_ids(FAMILY)
    assert [r for r in ids if r not in old or r not in new] == []
    return {r: (old[r], new[r]) for r in ids}


def test_every_difference_is_ruled_and_every_ruling_has_a_difference(comparison) -> None:
    report = "\n".join(f"{r}: {'same' if o == n else 'DIFFERENT'}\n  old {o}\n  new {n}" for r, (o, n) in comparison.items())
    allure.attach(report, name=f"comparison {FAMILY} doorbell", attachment_type=allure.attachment_type.TEXT)
    print(report)
    rulings = ledger(RULINGS)
    unruled, stale = check_rulings(comparison, rulings)
    assert not unruled, f"differences with no ruling in {RULINGS.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{RULINGS.name} lines with no difference:\n" + "\n".join(stale)
    assert set(rulings) <= set(comparison), set(rulings) - set(comparison)
    assert {r for r, (o, n) in comparison.items() if o != n} == set(rulings)


def test_control_that_sends_nothing_differs_from_the_old_launcher(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(CONTROL, encoding="utf-8")
    stub = {r: rings(s) for r, s in streams(control, family=FAMILY, member=MEMBER, extra_files=STACKS).items()}
    assert all(v == ["NO RING"] for v in stub.values())
    # on every row where the old launcher rings, the control differs from it
    assert [r for r in row_ids(FAMILY) if old[r] != ["NO RING"] and stub[r] == old[r]] == []


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("doorbell-adapter.sh", "doorbell-adapter.py")
                   for ln in (HERE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("loop_ns", "-agents", "agent-loop-eventsource", "svc.cluster.local"):
        assert word not in text, word
