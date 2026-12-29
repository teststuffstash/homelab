"""RETRO-HARVEST-PR (specs/harvest.md): which PR a run publishes under, and what a new one says.

Pure; standard library only. The caller reads the branch's open and merged PR and the base's reports.
"""

from __future__ import annotations

from typing import NamedTuple

from retro_island.harvest_name import report_day
from retro_island.harvest_stage import Staged

BASE = "base"
OPEN_PR_HEAD = "open-pr-head"

_RULING = (
    "FU-058 scheduled retro output — merges on the bot review; the operator reads it after merge (operator ruling 2026-10-15). "
    "Window and population are frozen in the evidence bundle; findings require explicit acceptance before queueing."
)


class Decision(NamedTuple):
    """`starts_from` is BASE, OPEN_PR_HEAD or None (nothing is pushed); `reuse` is the PR the run is published under, None = the new one."""

    starts_from: str | None
    reuse: str | None

    @property
    def push(self) -> bool:
        return self.starts_from is not None

    @property
    def opens(self) -> bool:
        return self.reuse is None


class NewPR(NamedTuple):
    """`$defs.pr` of specs/harvest.schema.json."""

    repo: str
    base: str
    title: str
    body: str


def decide(open_pr: str | None, merged_pr: str | None, reports_equal_base: bool | None = None) -> Decision:
    """Decide from the branch's PRs. `reports_equal_base` is read only with a merged PR and no open one, and is required then."""
    if open_pr:
        return Decision(OPEN_PR_HEAD, open_pr)
    if merged_pr:
        if reports_equal_base is None:
            raise ValueError(f"a merged PR and no open one: whether the reports equal the base's must be read ({merged_pr})")
        if reports_equal_base:
            return Decision(None, merged_pr)
    return Decision(BASE, None)


def branch_name(prepared_at: str, series: str, run_id: str) -> str:
    return f"retro/{report_day(prepared_at)}-{series}-{run_id}"


def new_pr(*, repo: str, base: str, report_dir: str, series: str, stack: str, run_id: str, harness_b: str | None, staged: Staged) -> NewPR:
    """The PR to open. No `harness_b` (None or empty) = the series names one harness: no cross-review sentence."""
    body = _RULING
    if harness_b:
        body += f" Cross-review legs: run `agents/retro-session.sh {stack} --cell <other-cell> --review {report_dir}/<report>.md` per report."
    if staged.note is not None:
        body += f"\n\n{staged.note}"
    return NewPR(repo, base, f"retros: {series} {run_id} ({len(staged.files)} report(s), scheduled retro)", body)
