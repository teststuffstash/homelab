"""RETRO-ACCEPT-QUEUE (specs/findings.md) — no world. One case per row of the page's fifth table: every input
is a cell of the row, and the one call of the component is `accept`."""

import copy

import allure
import pytest
from conftest import rule
from test_accept_act import page_rows

from retro_island.accept_entry import accept

pytestmark = rule("RETRO-ACCEPT-QUEUE")

NOW = "2026-12-21T05:00:00Z"
IDS = {c: "rf-000000000000000" + c for c in "abc"}
LETTER = {v: k for k, v in IDS.items()}
CANON = {"a": "https://github.com/o/r/issues/2", "b": "https://github.com/o/r/issues/4", "c": "https://github.com/o/r/issues/6"}
BATCH = "https://github.com/o/r/issues/9"
FILED = "https://github.com/o/r/issues/3"
BODY = "---\nTouches: islands/retro/README.md\nBase: master\n---\n"
MARKER_B = "<!-- retro-finding:" + IDS["b"] + " -->"
HEADERS = "world, state, stored, given, batch, issues, apply, expected_plan, expected_writes, expected_decisions, expected_error"

ROWS = [
    ('plan only writes nothing', '—', 'a, b', '—', 'a canonical', '—', '—', 'no', 'a queue, b skip', 'none', '—', '—'),
    ('an accepted canonical issue is queued and the run recorded', '—', 'a, b', '—', 'a canonical', '—', '—', 'yes', 'a queue, b skip', 'decisions, a labels, decisions, acceptance', 'a → o/r#2', '—'),
    ('a stored decision is planned beside the given one', '—', 'a, b', 'b canonical', 'a canonical', '—', '—', 'yes', 'a queue, b queue', 'decisions, a labels, b labels, decisions, acceptance', 'a → o/r#2, b → o/r#4', '—'),
    ('⚖ a given decision replaces the stored one whole', '—', 'a, b', 'a canonical', 'a unaccepted', '—', '—', 'yes', 'a skip, b skip', 'decisions, decisions, acceptance', 'a', '—'),
    ('a decision that names no finding is refused', '—', 'a, b', '—', 'c canonical', '—', '—', 'yes', '—', 'none', '—', 'decision IDs must name existing findings'),
    ('⚖ a series with no finding state refuses every decision', '—', 'none', '—', 'a canonical', '—', '—', 'yes', '—', 'none', '—', 'decision IDs must name existing findings'),
    ('⚖ new work with no parent refuses the run before any write', '—', 'a, b', '—', 'a canonical, b new work', '—', '—', 'yes', 'a queue, b create-and-queue', 'none', '—', 'new findings require a --batch or origin_issue before filing'),
    ('⚖ a refused finding stops the run', '—', 'a, b', '—', 'a canonical, b canonical', '—', 'a without Touches', 'yes', 'a queue, b queue', 'decisions', 'a → o/r#2, b → o/r#4', 'cannot queue issue without Touches'),
    ('the writes sent before a refusal stand', '—', 'a, b', '—', 'a canonical, b canonical', '—', 'b without Touches', 'yes', 'a queue, b queue', 'decisions, a labels', 'a → o/r#2, b → o/r#4', 'cannot queue issue without Touches'),
    ('⚖ new work is filed and its issue is written into the decisions', '—', 'a, b', '—', 'b new work', 'open', '—', 'yes', 'a skip, b create-and-queue', 'decisions, b create, b receipt, b bind, b labels, decisions, acceptance', 'b → o/r#3', '—'),
    ('a held receipt gives its finding a canonical issue', '—', 'a, b', 'b new work, receipt b', 'a canonical', 'open', '—', 'yes', 'a queue, b queue', 'decisions, a labels, b bind, b labels, decisions, acceptance', 'a → o/r#2, b → o/r#4', '—'),
    ('⚖ a held receipt with no parent stops the run at its act', '—', 'a, b', 'receipt b', 'b new work', '—', '—', 'yes', 'a skip, b queue', 'decisions', 'b → o/r#4', 'new findings require a --batch or origin_issue before filing'),
    ('a stored decision that names no finding is refused', '—', 'a, b', 'c canonical', 'a canonical', '—', '—', 'yes', '—', 'none', '—', 'decision IDs must name existing findings'),
    ('a decision the reconciliation refuses is refused', '—', 'a, b', '—', 'a canonical, b no URL', '—', '—', 'yes', '—', 'none', '—', 'decision evidence must be URLs'),
]

# The rows on an unfit `origin_issue` take their cells from the page.
GIVEN_ORIGIN = "new work with origin "
PAGE_ROWS = [r for r in page_rows("| " + " | ".join(
    ["description", *(h.removeprefix("expected_") + "?" if h.startswith("expected_") else h for h in HEADERS.split(", "))]) + " |")
    if GIVEN_ORIGIN in r[4]]
assert len(PAGE_ROWS) == 2
ROWS += PAGE_ROWS

KEYS = ("platform/decisions.json", "platform/acceptance-receipts.json", "platform/acceptance.json")


def decision(kind, letter):
    d = {"disposition": "new_work_needed", "evidence": ["https://github.com/o/r/issues/1"]}
    if kind == "unaccepted":
        return d
    d.update({"accepted_by": "seat", "accepted_at": NOW})
    if kind.startswith(GIVEN_ORIGIN):
        d["origin_issue"] = kind.removeprefix(GIVEN_ORIGIN)
        kind = "new work"
    if kind == "no URL":
        d.update({"canonical_issue": CANON[letter], "evidence": ["not-a-url"]})
    elif kind == "refused block":
        body = BODY.replace("Base:", "Touches: islands/retro/README.md\nBase:")
        d["issue"] = {"repo": "o/r", "title": "a finding", "body": body, "labels": ["task/build"]}
    elif kind == "canonical":
        d["canonical_issue"] = CANON[letter]
    elif kind == "new work":
        d["issue"] = {"repo": "o/r", "title": "a finding", "body": BODY, "labels": ["task/build"]}
    else:
        pytest.fail(f"unknown decision kind {kind!r}")
    return d


def decisions_of(cell):
    """{finding id: decision} for a `stored` or `given` cell."""
    out = {}
    for part in (p for p in cell.split(", ") if p != "—" and not p.startswith("receipt ")):
        letter, kind = part.split(" ", 1)
        out[IDS[letter]] = decision(kind, letter)
    return out or None


def receipts_of(cell):
    """{finding id: issue URL} for the receipts a `stored` cell names; the one receipt is `b` → `o/r#4`."""
    return {IDS["b"]: CANON["b"]} if "receipt b" in cell.split(", ") else None


class Store:
    def __init__(self, state, stored, log, receipts=None):
        self.held = {}
        if state == "a, b":
            self.held["platform/findings.json"] = {"schema_version": 1, "findings": [{"id": IDS[c], "related_work": []} for c in "ab"]}
        elif state != "none":
            pytest.fail(f"unknown state {state!r}")
        if stored is not None:
            self.held["platform/decisions.json"] = stored
        if receipts is not None:
            self.held["platform/acceptance-receipts.json"] = receipts
        self.log = log

    def get(self, key, default=None):
        return copy.deepcopy(self.held[key]) if key in self.held else default

    def put(self, key, value):
        if key not in KEYS:
            pytest.fail(f"unexpected put of {key}")
        self.held[key] = copy.deepcopy(value)
        if key.endswith("/decisions.json"):
            self.log.append("decisions")
        elif key.endswith("/acceptance.json"):
            self.log.append("acceptance")
        else:
            (fid,) = value
            self.log.append(LETTER[fid] + " receipt")


class Gh:
    def __init__(self, batch, issues, log):
        self.issues = {}
        for c in "abc":
            body = "" if issues == c + " without Touches" else BODY
            self.issues[CANON[c]] = {"state": "open", "labels": [], "title": "a finding", "body": body}
        if batch == "open":
            self.issues[BATCH] = {"state": "open", "labels": [], "title": "retro-batch: platform-r12", "body": ""}
        elif batch != "—":
            pytest.fail(f"unknown batch {batch!r}")
        self.log = log

    def read(self, url):
        assert url in self.issues, f"unexpected read of {url}"
        return {"merged_at": None, "updated_at": None, **self.issues[url]}

    def marked(self, repo, marker):
        return []

    def children(self, parent):
        return []

    def create(self, repo, title, body, labels):
        assert (repo, title, body) == ("o/r", "a finding", BODY + "\n\n" + MARKER_B)
        self.issues[FILED] = {"state": "open", "labels": list(labels), "title": title, "body": body}
        self.log.append("b create")
        return FILED

    def bind(self, parent, url):
        assert parent == BATCH
        self.log.append(("b" if url == FILED else LETTER_OF_ISSUE[url]) + " bind")
        return True

    def label(self, url, labels):
        assert labels == ["agent-fix", "agent/queued"]
        letter = "b" if url == FILED else LETTER_OF_ISSUE[url]
        self.log.append(letter + " labels")


LETTER_OF_ISSUE = {v: k for k, v in CANON.items()}


def block(body):
    assert body in ("", BODY, BODY + "\n\n" + MARKER_B)
    return {} if body == "" else {"Touches": "islands/retro/README.md", "Base": "master"}


def letters(text):
    for fid, letter in LETTER.items():
        text = text.replace(fid, letter)
    return text


def run(state, stored, given, batch, issues, apply):
    log = []
    store = Store(state, decisions_of(stored), log, receipts_of(stored))
    gh = Gh(batch, issues, log)
    answer = accept("platform", decisions_of(given), store, gh, block, None if batch == "—" else BATCH, apply == "yes", NOW)
    assert [letters(w) for w in answer["writes"]] == log
    if "acceptance" in log:
        assert store.held["platform/acceptance.json"] == {
            "checked_at": NOW,
            "actions": answer["plan"],
            "receipts": store.held.get("platform/acceptance-receipts.json", {}),
        }
    plan = "—" if answer["plan"] is None else ", ".join(LETTER[e["id"]] + " " + e["action"] for e in answer["plan"])
    writes = ", ".join(log) or "none"
    if "decisions" in log:
        held = store.held["platform/decisions.json"]
        parts = []
        for fid in sorted(held):
            canonical = held[fid].get("canonical_issue")
            parts.append(LETTER[fid] + ("" if canonical is None else " → o/r#" + canonical.rsplit("/", 1)[1]))
        decisions = ", ".join(parts)
    else:
        decisions = "—"
    error = "—" if answer["error"] is None else answer["error"]
    return plan, writes, decisions, error


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_accept_entry(world, state, stored, given, batch, issues, apply, expected_plan, expected_writes, expected_decisions, expected_error):
    allure.dynamic.parameter("world", world)
    assert run(state, stored, given, batch, issues, apply) == (expected_plan, expected_writes, expected_decisions, expected_error)


def test_a_null_decision_for_a_finding_that_holds_a_receipt_writes_nothing():
    log = []
    store = Store("a, b", decisions_of("b canonical"), log, {IDS["b"]: CANON["b"]})
    before = copy.deepcopy(store.held)
    answer = accept("platform", {IDS["b"]: None}, store, Gh("—", "—", log), block, None, True, NOW)
    assert answer["error"] == "decision must be an object"
    assert (log, store.held) == ([], before)
