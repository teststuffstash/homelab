"""RETRO-ACCEPT-QUEUE (specs/findings.md) — no world. One case per row of the page's second table: every input
is a cell of the row, and the one call of the component is `act`."""

import re

import allure
import pytest
from conftest import SPECS, rule

from retro_island.accept_act import act

pytestmark = rule("RETRO-ACCEPT-QUEUE")

NOW = "2026-12-14T05:00:00Z"
FID = "rf-0000000000000000"
MARKER = "<!-- retro-finding:rf-0000000000000000 -->"
EXISTING = "https://github.com/o/r/issues/2"
SECOND = "https://github.com/o/r/issues/4"
NEW = "https://github.com/o/r/issues/3"
ORIGIN = "https://github.com/o/r/issues/8"
BATCH = "https://github.com/o/r/issues/9"
TOUCHES = "islands/retro/README.md"
BODY = "---\nTouches: islands/retro/README.md\nBase: master\n---\n"
HEADERS = "world, decision, batch, receipt, marked, bound, issue_state, touches, expected_writes, expected_parent, expected_error"

ROWS = [
    ('new work is filed, bound and queued', 'accepted new work', 'open', 'none', '0', '—', '—', '—', 'create, receipt, bind, labels', 'batch', '—'),
    ('⚖ an issue found by its marker is not filed again', 'accepted new work', 'open', 'none', '1', 'no', 'open, no agent/*', 'yes', 'receipt, bind, labels', 'batch', '—'),
    ('⚖ a held receipt still binds', 'accepted new work', 'open', 'held', '1', 'no', 'open, no agent/*', 'yes', 'bind, labels', 'batch', '—'),
    ('a finished act run again writes nothing', 'accepted new work', 'open', 'held', '1', 'yes', 'open, agent/queued', 'yes', 'none', '—', '—'),
    ('two marked issues are refused', 'accepted new work', 'open', 'none', '2', 'no', 'open, no agent/*', 'yes', 'none', '—', 'duplicate finding issues require disposition'),
    ('new work with no parent is refused before filing', 'accepted new work', '—', 'none', '0', '—', '—', '—', 'none', '—', 'new findings require a --batch or origin_issue before filing'),
    ('a batch with another title refuses', 'accepted new work', 'open, titled sprint 12', 'none', '0', '—', '—', '—', 'none', '—', 'batch must be an open retro-batch container'),
    ('an origin issue is the parent', 'accepted new work with an origin_issue', '—', 'none', '0', '—', '—', '—', 'create, receipt, bind, labels', 'origin', '—'),
    ('an accepted canonical issue is queued and not bound', 'accepted canonical', '—', 'none', '0', 'no', 'open, no agent/*', 'yes', 'labels', '—', '—'),
    ('⚖ a marked issue that is closed is bound and not queued', 'accepted new work', 'open', 'none', '1', 'no', 'closed, no agent/*', 'yes', 'receipt, bind', 'batch', '—'),
    ('a held receipt whose issue is closed writes nothing', 'accepted new work', 'open', 'held', '1', 'no', 'closed, no agent/*', 'yes', 'none', '—', '—'),
    ('⚖ a held receipt with no parent is refused', 'accepted new work', '—', 'held', '1', 'no', 'open, no agent/*', 'yes', 'none', '—', 'new findings require a --batch or origin_issue before filing'),
    ('a finding with a held receipt is not looked for', 'accepted new work', 'open', 'held', '2', 'no', 'open, no agent/*', 'yes', 'bind, labels', 'batch', '—'),
    ('an origin issue goes before the batch', 'accepted new work with an origin_issue', 'open', 'none', '0', '—', '—', '—', 'create, receipt, bind, labels', 'origin', '—'),
    ('an accepted canonical issue is not bound under a batch', 'accepted canonical', 'open', 'none', '0', 'no', 'open, no agent/*', 'yes', 'labels', '—', '—'),
    ('the writes before a refusal of the queue write stand', 'accepted new work', 'open', 'none', '1', 'no', 'open, no agent/*', 'no', 'receipt, bind', 'batch', 'cannot queue issue without Touches'),
    ('⚖ a held receipt whose issue has another parent is queued and not bound', 'accepted new work', 'open', 'held', '1', 'elsewhere', 'open, no agent/*', 'yes', 'labels', '—', '—'),
    ('⚖ an issue found by its marker that has another parent gets its receipt and no bind', 'accepted new work', 'open', 'none', '1', 'elsewhere', 'open, no agent/*', 'yes', 'receipt, labels', '—', '—'),
    ('⚖ a finished act run again under another batch writes nothing', 'accepted new work', 'open', 'held', '1', 'elsewhere', 'open, agent/queued', 'yes', 'none', '—', '—'),
]


def page_rows(header):
    """The rows of the page's table under the header line `header`, each as its cells with backticks removed."""
    lines = (SPECS / "findings.md").read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines[lines.index(header) + 2:]:
        if not line.startswith("|"):
            break
        out.append(tuple(c.strip().replace("`", "") for c in re.split(r"(?<!\\)\|", line)[1:-1]))
    return out


# The rows on the value of `origin_issue` take their cells from the page: (description, the cells after `world`).
GIVEN_ORIGIN = " with the origin_issue "
PAGE_ROWS = [(r[0], *r[2:]) for r in page_rows("| " + " | ".join(
    ["description", *HEADERS.replace("expected_writes", "writes?").replace("expected_parent", "parent?").replace("expected_error", "error?").split(", ")]) + " |")
    if GIVEN_ORIGIN in r[2]]
assert len(PAGE_ROWS) == 9
ROWS += PAGE_ROWS
UNFIT_ORIGIN = "origin_issue must be a GitHub issue URL"


def origin_value(cell):
    """The `origin_issue` a `decision` cell gives, as the legend reads it."""
    if cell.startswith("the number "):
        return int(cell.removeprefix("the number "))
    return {"null": None, "the empty text": ""}.get(cell, cell)


def block(body):
    """The keys of the machine block of the bodies `build` writes."""
    assert body in (BODY, BODY + "\n\n" + MARKER, MARKER, "")
    return {} if body in (MARKER, "") else {"Touches": TOUCHES, "Base": "master"}


class Gh:
    """The port, over the row's cells."""

    def __init__(self, issues, marked, bound):
        self.issues = issues
        self.sent = []
        self._marked = marked
        self._bound = bound == "yes"
        self._elsewhere = bound == "elsewhere"

    def read(self, url):
        assert url in self.issues, f"unexpected read of {url}"
        return {"merged_at": None, "updated_at": None, **self.issues[url]}

    def marked(self, repo, marker):
        assert (repo, marker) == ("o/r", MARKER)
        return list(self._marked)

    def create(self, repo, title, body, labels):
        assert (repo, title, body) == ("o/r", "a finding", BODY + "\n\n" + MARKER)
        self.issues[NEW] = {"state": "open", "labels": list(labels), "title": title, "body": body}
        self.sent.append(("create", NEW))
        return NEW

    def children(self, parent):
        return [EXISTING] if self._bound else []

    def bind(self, parent, url):
        if self._elsewhere:
            return False
        self.sent.append(("bind", parent, url))
        return True

    def label(self, url, labels):
        assert labels == ["agent-fix", "agent/queued"]
        self.sent.append(("labels", url))


def build(decision, batch, receipt, marked, bound, issue_state, touches):
    """(d, receipts, batch_url, gh) for one row's input cells."""
    d = {"disposition": "new_work_needed", "evidence": ["https://github.com/o/r/issues/1"], "accepted_by": "seat", "accepted_at": NOW}
    decision, given, value = decision.partition(GIVEN_ORIGIN)
    if given:
        d["origin_issue"] = origin_value(value)
    if decision == "accepted canonical":
        d["canonical_issue"] = EXISTING
    elif decision in ("accepted new work", "accepted new work with an origin_issue"):
        d["issue"] = {"repo": "o/r", "title": "a finding", "body": BODY, "labels": ["task/build"]}
        if decision.endswith("origin_issue"):
            d["origin_issue"] = ORIGIN
    else:
        pytest.fail(f"unknown decision {decision!r}")
    issues = {}
    if issue_state == "—":
        assert touches == "—" and bound == "—" and marked == "0"
    else:
        state, labels = issue_state.split(", ")
        if decision == "accepted canonical":
            body = "" if touches == "no" else BODY
        else:  # found by its marker, so the body holds it with or without the machine block
            body = MARKER if touches == "no" else BODY + "\n\n" + MARKER
        for url in (EXISTING, SECOND):
            issues[url] = {"state": state, "labels": [] if labels == "no agent/*" else [labels], "title": "a finding", "body": body}
    if batch == "—":
        batch_url = None
    else:
        batch_url = BATCH
        titles = {"open, titled sprint 12": "sprint 12", "open": "retro-batch: platform-r12"}
        if batch not in titles:
            pytest.fail(f"unknown batch {batch!r}")
        issues[BATCH] = {"state": "open", "labels": [], "title": titles[batch], "body": ""}
    receipts = {FID: EXISTING} if receipt == "held" else {}
    return d, receipts, batch_url, Gh(issues, [EXISTING, SECOND][: int(marked)], bound)


def not_asked(*args):
    pytest.fail(f"the port was asked {args!r} for a decision with an unfit origin_issue")


def run(decision, batch, receipt, marked, bound, issue_state, touches, block, refused_early=False):
    """(writes?, parent?, error?) from the one call of `act`."""
    d, receipts, batch_url, gh = build(decision, batch, receipt, marked, bound, issue_state, touches)
    if refused_early:
        gh.marked = gh.create = gh.bind = gh.label = not_asked
    saved = []

    def save(values):
        saved.append(values)
        gh.sent.append(("receipt", values[FID]))

    answer = act(FID, [], d, receipts, batch_url, gh, block, save, NOW)
    assert all(entry[-1] == answer["canonical_issue"] for entry in gh.sent)
    assert saved == ([{FID: answer["canonical_issue"]}] if "receipt" in answer["writes"] else [])
    assert answer["writes"] == [entry[0] for entry in gh.sent]
    writes = ", ".join(answer["writes"]) or "none"
    parent = {None: "—", BATCH: "batch", ORIGIN: "origin"}[answer["parent"]]
    error = "—" if answer["error"] is None else answer["error"]
    return writes, parent, error


@pytest.mark.parametrize(HEADERS, [pytest.param("—", *row[1:], id=row[0]) for row in ROWS])
def test_accept_act(world, decision, batch, receipt, marked, bound, issue_state, touches, expected_writes, expected_parent, expected_error):
    allure.dynamic.parameter("world", world)
    got = run(decision, batch, receipt, marked, bound, issue_state, touches, block, expected_error == UNFIT_ORIGIN)
    assert got == (expected_writes, expected_parent, expected_error)
