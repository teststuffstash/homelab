"""The `fleet-reader-rekey` and `fleet-fault-unlatch` families (agents/replay/families.tsv) as a ruled comparison: old member against the fleet clause's components
(`scan_island.scan.fleet.strike`, `fleet_unlatch`, specs/scan-decision.md §SCAN-CLAUSE-FLEET).

Old: each `fleet-reader-rekey` row replayed through the adapter (`replay.run_row` over the family's own `rows.psv`, the row's `ROUTER_STATUS_JSON` / `CURL_RC` /
`STUB_GH_GRAPHQL` conditions), and each `fleet-fault-unlatch-*` directory (`mode: actions`, `replay.run_actions_case`). Both streams must be the fixture's own
`expected` before they are read: a moved old member is a failed comparison, not a decision.
New: the component over the same world, read-only (tests/fleet.py copies it), under the same `gh` stub; the cooled-cell read answered by a stand-in Prometheus from the
row's router condition (a pair cooled in `pair_cooldowns` is a sample ending after the read; `CURL_RC=1` is a failed query; the old `generations_24h` has no series, so it is
nothing). The create of a filing answers no number on either side (the old stub gives none), so no marker is written on either side and the decision does not hold it.

The decision is computed from each side's own writes and report lines, never written. Strike case: `<branch>; labels <issue numbers>; filings <n>` — branch is `provider`,
`model`, `us`, `unreadable` (a `⛔` line) or `none` (no line); labels the issues that got `agent/error` added; filings the issues created. Release case: `released #<n>
(<leg>)` — leg `ci green` or `no PR, CI leg vacuous` — or `held`. Not compared: the wording of a line, the comments written, the order of writes, the reads.
`tests/replay.py` and the family fixtures are imported or read, never edited.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .compare import parse_rulings
from .fleet import FAMILY, NOW, Prometheus, run_component
from .replay import FIXTURES, ReplayRed, compose_actions, load_family, load_rows, run_actions_case, run_row

RULINGS = Path(__file__).resolve().parent / "comparison" / "fleet-clause.rulings"
SLUG = "teststuffstash/homelab"
DIFFERS = "decision differs:"
STRIKE = "scan_island.scan.fleet.strike"
UNLATCH = "scan_island.scan.fleet.unlatch"


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # "strike" | "release"


def cases() -> list[Case]:
    rows = [Case(r.id, "strike") for r in load_rows(load_family(FAMILY))]
    return rows + [Case(d.name, "release") for d in sorted(FIXTURES.glob("fleet-fault-unlatch-*")) if d.is_dir()]


@dataclass
class Result:
    case: Case
    old: str | None
    new: str | None
    failure: str | None = None

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        return f"old: {self.old}; new: {self.new}"


def _branch(lines: list[str]) -> str:
    text = "\n".join(lines)
    for mark, name in (("⛔", "unreadable"), ("(provider)", "provider"), ("(model)", "model"), ("(us)", "us")):
        if mark in text:
            return name
    return "none"


def strike_decision(calls: list[str], lines: list[str]) -> str:
    """The decision from a side's recorded calls (`gh …` words) and its report lines."""
    labels = sorted(int(m[1]) for c in calls if (m := re.search(r"issues/([0-9]+)/labels .*labels\[\]=agent/error", c)))
    filings = sum(1 for c in calls if re.search(rf"issue create .*--title (fleet-strike|model-nomination)|api -X POST repos/{SLUG}/issues -f title=", c))
    return f"{_branch(lines)}; labels {labels}; filings {filings}"


def release_decision(calls: list[str]) -> str:
    deleted = [m[1] for c in calls if (m := re.search(r"issues/([0-9]+)/labels/agent%2Ferror", c))]
    if not deleted:
        return "held"
    said = " ".join(c for c in calls if "un-latch" in c)
    leg = "no PR, CI leg vacuous" if "vacuous" in said else "ci green" if "CI is green" in said else "?"
    return f"released #{deleted[0]} ({leg})"


def _env(row_env: str) -> dict[str, str]:
    return dict(e.partition("=")[::2] for e in row_env.split())


def _old_lines(stream: bytes) -> tuple[list[str], list[str]]:
    text = stream.decode().splitlines()
    return [ln for ln in text if ln.startswith("CALL gh")], [ln.removeprefix("OUT ") for ln in text if ln.startswith("OUT ORPHAN ")]


def compare(case: Case) -> Result:
    try:
        return _strike(case) if case.kind == "strike" else _release(case)
    except ReplayRed as e:
        return Result(case, None, None, f"the old member did not replay: {e}")


def _strike(case: Case) -> Result:
    fam = load_family(FAMILY)
    row = next(r for r in load_rows(fam) if r.id == case.name)
    with tempfile.TemporaryDirectory() as t:
        clause = Path(t) / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        actual, expected = run_row(fam, row, ["bash", str(clause)])
    if actual != expected:
        return Result(case, None, None, "the old member's stream is not its expected file")
    calls, lines = _old_lines(actual)
    old = strike_decision(calls, lines)
    env = _env(row.env)
    prom = Prometheus()
    router = json.loads(env["ROUTER_STATUS_JSON"]) if "ROUTER_STATUS_JSON" in env else {}
    prom.fails = env.get("CURL_RC") == "1"
    prom.samples = [("openrouter", c["model"], c["provider"], c["until"]) for c in router.get("pair_cooldowns", [])]
    extra = {"STUB_GH_GRAPHQL": env["STUB_GH_GRAPHQL"]} if "STUB_GH_GRAPHQL" in env else {}
    try:
        out = run_component(FAMILY / "worlds" / row.world, STRIKE, [SLUG, "--open-issues", "{world}/gh/issue-list-openall.json", "--now", str(NOW)],
                            env={"PROMETHEUS_URL": prom.url, **extra}, create=False)
    finally:
        prom.close()
    if out.rc != 0:
        return Result(case, old, None, f"the component exited {out.rc}: {out.stderr.strip()[:200]}")
    return Result(case, old, strike_decision(out.writes, out.lines))


def _release(case: Case) -> Result:
    d = FIXTURES / case.name
    stream, expected = run_actions_case(d)
    if stream != expected:
        return Result(case, None, None, "the old member's stream is not its expected/actions.txt")
    old = release_decision([ln for ln in stream.decode().splitlines() if ln.startswith("CALL gh")])
    world = d / "world"
    args = [SLUG, "--prs", "{world}/gh/pr-list-openall.json"] if (world / "gh" / "pr-list-openall.json").exists() else [SLUG, "--prs-unreadable"]
    if (world / "gh" / "issue-list-openall.json").exists():
        args += ["--open-issues", "{world}/gh/issue-list-openall.json"]
    out = run_component(world, UNLATCH, args, create=False)
    if out.rc != 0:
        return Result(case, old, None, f"the component exited {out.rc}: {out.stderr.strip()[:200]}")
    return Result(case, old, release_decision(out.writes))


def load_rulings() -> dict[str, tuple[str, str]]:
    return parse_rulings(RULINGS.read_text("utf-8"), {c.name for c in cases()}, RULINGS.name)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes. A failed comparison never passes; a differing case needs a ruling whose reason starts
    `decision differs:` and states both decisions as computed; a ruling for an equal case fails."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {RULINGS.name}: {result.decision_text()}"
    if not ruling[1].startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.decision_text() not in ruling[1]:
        return f"the ruling's reason does not state both decisions as computed: `{result.decision_text()}`"
    return None
