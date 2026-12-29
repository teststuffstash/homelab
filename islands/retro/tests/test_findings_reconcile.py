"""RETRO-FINDINGS-RECONCILE (specs/findings.md) — world github-refs. One case per row of the page's table:
ONE finding, ONE decision, every read answered from the recorded world."""

import allure
import pytest
from conftest import rule

from retro_island import worlds
from retro_island.findings_reconcile import ReconcileRefused, api_path, read_answer, reconcile

pytestmark = rule("RETRO-FINDINGS-RECONCILE")

NOW = "2026-12-12T05:00:00Z"
NAMES = ("issue-open", "issue-closed", "pr-merged", "missing", "down")
HEADERS = "world, related, matched, canonical, requested, evidence, accepted_at, expected_disposition, expected_queue_prepared, expected_error"

ROWS = [
    ('no decision', 'pr-merged', '—', '—', '—', '—', '—', 'insufficient_evidence', 'no', '—'),
    ('⚖ a matched merged PR is not proof', '—', 'pr-merged', '—', '—', 'yes', '—', 'implemented_unverified', 'no', '—'),
    ('a closed issue does not prove a fix', '—', 'issue-closed', '—', '—', 'yes', '—', 'insufficient_evidence', 'no', '—'),
    ('open matched work covers it', '—', 'issue-open', '—', '—', 'yes', '—', 'covered_by_existing_work', 'no', '—'),
    ('⚖ a merged match outranks an open one', '—', 'pr-merged, issue-open', '—', '—', 'yes', '—', 'implemented_unverified', 'no', '—'),
    ('matched work without evidence covers nothing', '—', 'issue-open', '—', '—', 'no', '—', 'insufficient_evidence', 'no', '—'),
    ('matched work that answers 404', '—', 'missing', '—', '—', 'yes', '—', 'insufficient_evidence', 'no', '—'),
    ('matched work with no answer', '—', 'down', '—', '—', 'yes', '—', 'insufficient_evidence', 'no', '—'),
    ('verified needs its own evidence', '—', '—', '—', 'verified', 'no', '—', 'insufficient_evidence', 'no', '—'),
    ('a verified decision with evidence', '—', '—', '—', 'verified', 'yes', '—', 'verified', 'no', '—'),
    ('an accepted decision with an open canonical issue is prepared', '—', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-16T00:00:00Z', 'new_work_needed', 'yes', '—'),
    ('⚖ a related PR merged after acceptance holds the queue', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-15T00:00:00Z', 'insufficient_evidence', 'no', '—'),
    ('a related PR merged before acceptance does not hold it', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-16T00:00:00Z', 'new_work_needed', 'yes', '—'),
    ('an unaccepted decision is not prepared', '—', '—', 'issue-open', 'new_work_needed', 'yes', '—', 'new_work_needed', 'no', '—'),
    ('a closed canonical issue is not prepared', '—', '—', 'issue-closed', 'new_work_needed', 'yes', '2026-11-16T00:00:00Z', 'new_work_needed', 'no', '—'),
    ('a related read that errors is not prepared', 'missing', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-16T00:00:00Z', 'new_work_needed', 'no', '—'),
    ('evidence that is not a URL', '—', '—', '—', 'verified', 'not-a-url', '—', '—', '—', 'decision evidence must be URLs'),
    ('matched work that is not a GitHub reference', '—', 'https://example.com/x', '—', '—', 'yes', '—', '—', '—', 'matched_work must contain canonical GitHub references'),
    ('a canonical issue that is a pull request', '—', '—', 'pr-merged', 'new_work_needed', 'yes', '—', '—', '—', 'canonical_issue must be a GitHub issue URL'),
    ('⚖ an acceptance written with an offset is compared as an instant', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-15T22:00:00+02:00', 'insufficient_evidence', 'no', '—'),
    ('⚖ an acceptance after the merge, written with an offset, does not hold it', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-15T19:30:00-02:00', 'new_work_needed', 'yes', '—'),
    ('a merge at the instant of the acceptance does not hold it', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-15T20:28:47Z', 'new_work_needed', 'yes', '—'),
    ('⚖ an acceptance without an offset names no instant', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '2026-11-16T00:00:00', 'insufficient_evidence', 'no', '—'),
    ('⚖ an acceptance that is no time names no instant', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', 'yesterday', 'insufficient_evidence', 'no', '—'),
    ('an acceptance that names no instant holds nothing without a merged PR', '—', '—', 'issue-open', 'new_work_needed', 'yes', 'yesterday', 'new_work_needed', 'yes', '—'),
    ('⚖ a decision with no acceptance time is held by a merged related PR', 'pr-merged', '—', 'issue-open', 'new_work_needed', 'yes', '—', 'insufficient_evidence', 'no', '—'),
    ('a disproved decision with evidence', '—', '—', '—', 'disproved', 'yes', '—', 'disproved', 'no', '—'),
    ('a decision that is no object', '—', '—', '—', '(no object)', '—', '—', '—', '—', 'decision must be an object'),
]

def _url(name: str) -> str:
    path = worlds.load("github-refs", name).request.path
    return "https://github.com" + path.removeprefix("/repos").replace("/pulls/", "/pull/")


def _items(cell: str) -> list[str]:
    if cell == "—":
        return []
    return [_url(i) if i in NAMES else i for i in cell.split(", ")]


def build(related, matched, canonical, requested, evidence, accepted_at):
    """(related_work, decision, fetch) for one row's input cells."""
    related_work = _items(related)
    if requested == "(no object)":
        decision = "verified"
    elif all(c == "—" for c in (matched, canonical, requested, evidence, accepted_at)):
        decision = None
    else:
        decision = {"evidence": {"yes": ["https://github.com/teststuffstash/homelab/issues/3429"], "no": []}.get(evidence, [evidence])}
        if matched != "—":
            decision["matched_work"] = _items(matched)
        if canonical != "—":
            (decision["canonical_issue"],) = _items(canonical)
        if requested != "—":
            decision["disposition"] = requested
        if accepted_at != "—":
            decision["accepted_by"] = "seat"
            decision["accepted_at"] = accepted_at
    named = {n for cell in (related, matched, canonical) for n in (cell.split(", ") if cell != "—" else []) if n in NAMES}
    by_path: dict[str, str] = {}
    entries = {}
    for n in sorted(named):
        e = worlds.load("github-refs", n)
        assert e.request.path not in by_path, f"{n} and {by_path[e.request.path]} read one request path"
        by_path[e.request.path] = n
        entries[e.request.path] = e

    def fetch(url):
        e = entries.get(api_path(url))
        if e is None:
            raise AssertionError(f"no world entry answers {url}")
        return read_answer(e.status, e.body)

    return related_work, decision, fetch


@pytest.mark.parametrize(HEADERS, [pytest.param("github-refs", *row[1:], id=row[0]) for row in ROWS])
def test_findings_reconcile(world, related, matched, canonical, requested, evidence, accepted_at, expected_disposition, expected_queue_prepared, expected_error):
    allure.dynamic.parameter("world", world)
    related_work, decision, fetch = build(related, matched, canonical, requested, evidence, accepted_at)
    try:
        answer = reconcile(related_work, decision, fetch, NOW)
    except ReconcileRefused as e:
        got = ("—", "—", str(e))
    else:
        got = (answer["disposition"], "yes" if answer["queue_prepared"] else "no", "—")
    assert got == (expected_disposition, expected_queue_prepared, expected_error)
