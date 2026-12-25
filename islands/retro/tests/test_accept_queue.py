"""RETRO-ACCEPT-QUEUE (specs/findings.md) — no world. One case per row of the page's table: every input is a
cell of the row, and the one call of the component is `decide`. The table "What does the plan say of one finding?" is
read from the page: its one call is `plan`, over a stand-in for GitHub and the checkout's `agents/issue_body.py`."""

import importlib.util

import allure
import pytest
from conftest import REPO, SPECS, rule
from switch_support import rows

from retro_island.accept_queue import AcceptRefused, decide, plan
from retro_island.findings_reconcile import reconcile

pytestmark = rule("RETRO-ACCEPT-QUEUE")

NOW = "2026-12-13T05:00:00Z"
FID = "rf-0000000000000000"
CANONICAL = "https://github.com/o/r/issues/2"
BATCH = "https://github.com/o/r/issues/9"
HEADERS = "world, decision, batch, issue_state, touches, apply, expected_action, expected_labels_written, expected_error"

ROWS = [
    ('⚖ a finding with no decision cannot queue', 'none', '—', '—', '—', 'yes', 'skip', 'none', '—'),
    ('plan only', 'accepted canonical', '—', 'open, no agent/*', 'yes', 'no', 'queue', 'none', '—'),
    ('accepted canonical issue queues', 'accepted canonical', '—', 'open, no agent/*', 'yes', 'yes', 'queue', 'agent-fix, agent/queued', '—'),
    ('⚖ an existing hold is preserved', 'accepted canonical', '—', 'open, agent/blocked', 'yes', 'yes', 'queue', 'none', '—'),
    ('⚖ an issue without Touches is refused', 'accepted canonical', '—', 'open, no agent/*', 'no', 'yes', 'queue', 'none', 'cannot queue issue without Touches'),
    ('a closed batch refuses', 'accepted new work', 'closed', '—', '—', 'yes', 'create-and-queue', 'none', 'batch must be an open retro-batch container'),
    ('⚖ new work cannot be a Goal', 'accepted new work labelled task/goal', '—', '—', '—', 'no', '—', 'none', 'acceptance cannot manufacture Goal or lifecycle labels'),
]

TOUCHES = "islands/retro/README.md"
BODY = f"---\nTouches: {TOUCHES}\nBase: master\n---\n"


def block(body):
    """The keys of the machine block of the body `build` writes."""
    assert body == BODY
    return {"Touches": TOUCHES, "Base": "master"}


def build(decision, batch, issue_state, touches):
    """(d, issue, batch_url, batch_issue) for one row's input cells."""
    if decision == "none":
        d = None
    else:
        d = {"disposition": "new_work_needed", "evidence": ["https://github.com/o/r/issues/1"], "accepted_by": "seat", "accepted_at": NOW}
        if decision == "accepted canonical":
            d["canonical_issue"] = CANONICAL
        else:
            assert decision.split(" labelled ")[0] == "accepted new work"
            label = decision.split(" labelled ")[1] if " labelled " in decision else "task/build"
            d["issue"] = {"repo": "o/r", "title": "a finding", "body": BODY, "labels": [label]}
    if issue_state == "—":
        assert touches == "—"
        issue = None
    else:
        state, labels = issue_state.split(", ")
        issue = {"state": state, "labels": [] if labels == "no agent/*" else [labels], "touches": TOUCHES if touches == "yes" else None}
    if batch == "—":
        return d, issue, None, None
    return d, issue, BATCH, {"state": batch, "title": "retro-batch: platform-r12"}


def act(decision, batch, issue_state, touches, apply, block):
    """(action?, labels_written?, error?) from the one call of `decide`."""
    d, issue, batch_url, batch_issue = build(decision, batch, issue_state, touches)

    def fetch(url):
        assert issue is not None and url == CANONICAL, f"unexpected read of {url}"
        return {"state": issue["state"], "merged_at": None, "updated_at": None, "labels": issue["labels"]}

    reconciliation = reconcile([], d, fetch, NOW)
    answer = decide(FID, d, reconciliation, block, apply == "yes", issue, batch_url, batch_issue)
    action = "—" if answer["plan"] is None else answer["plan"]["action"]
    labels = ", ".join(answer["labels"]) or "none"
    error = "—" if answer["error"] is None else answer["error"]
    return action, labels, error


@pytest.mark.parametrize(HEADERS, [pytest.param("—", *row[1:], id=row[0]) for row in ROWS])
def test_accept_queue(world, decision, batch, issue_state, touches, apply, expected_action, expected_labels_written, expected_error):
    allure.dynamic.parameter("world", world)
    assert act(decision, batch, issue_state, touches, apply, block) == (expected_action, expected_labels_written, expected_error)


PLAN_ROWS = rows("What does the plan say of one finding?", SPECS / "findings.md")
PLAN_HEADERS = "world, accepted, disposition, matched_work, canonical, related, issue, expected_action, expected_error"
OTHER = "https://github.com/o/r/issues/4"
PULL = "https://github.com/o/r/pull/5"
RELATED = "https://github.com/o/r/issues/6"
MATCHED = {"—": [], "canonical": [CANONICAL], "canonical, open pull request": [CANONICAL, PULL], "another open issue": [OTHER]}


def parser():
    """`parse_block` of the checkout's `agents/issue_body.py`, the parser the command is given."""
    spec = importlib.util.spec_from_file_location("issue_body_of_plan_rows", REPO / "agents" / "issue_body.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse_block


def new_issue(cell):
    """The decision's `issue` for an `issue` cell: that of `accepted new work` with the change the cell names."""
    issue = {"repo": "o/r", "title": "a finding", "body": BODY, "labels": ["task/build"]}
    if cell == "the text x":
        issue = "x"
    elif cell.endswith(" the number 1") and not cell.startswith("labels "):
        issue[cell.removesuffix(" the number 1")] = 1
    elif cell.startswith("without "):
        del issue[cell.removeprefix("without ")]
    elif cell.startswith("body without "):
        key = cell.removeprefix("body without ")
        issue["body"] = "".join(line for line in BODY.splitlines(True) if not line.startswith(key + ":"))
    elif cell.startswith("body with "):
        key, value = cell.removeprefix("body with ").split(": ")
        issue["body"] = BODY.replace(f"{key}: master", f"{key}: {value}")
    elif cell.startswith("labels "):
        issue["labels"] = [1 if x == "the number 1" else x for x in cell.removeprefix("labels ").split(", ")]
    else:
        pytest.fail(f"unknown issue cell {cell!r}")
    assert issue != {"repo": "o/r", "title": "a finding", "body": BODY, "labels": ["task/build"]}
    return issue


def build_plan(accepted, disposition, matched_work, canonical, related, issue):
    """(decision, related_work, fetch) for one row's input cells."""
    d = {"disposition": "verified" if disposition == "verified" else "new_work_needed", "evidence": ["https://github.com/o/r/issues/1"]}
    d.update({k: v for k, v in (("accepted_by", "seat"), ("accepted_at", NOW)) if accepted in ("both", k.removeprefix("accepted_") + " only")})
    assert accepted in ("both", "by only", "at only"), accepted
    reads = {}
    if canonical != "—":
        d["canonical_issue"] = CANONICAL
        reads[CANONICAL] = {"error": "status 500"} if canonical == "errored" else {"state": canonical}
    if matched_work != "—":
        d["matched_work"] = MATCHED[matched_work]
        reads.update({u: {"state": "open"} for u in d["matched_work"] if u != CANONICAL})
    assert related in ("—", "errored"), related
    related_work = [] if related == "—" else [RELATED]
    reads.update({u: {"error": "status 500"} for u in related_work})
    if issue != "—":
        d["issue"] = new_issue(issue)

    def fetch(url):
        assert url in reads, f"unexpected read of {url}"
        answer = reads[url]
        return dict(answer) if "error" in answer else {"merged_at": None, "updated_at": None, "labels": [], **answer}

    return d, related_work, fetch


@pytest.mark.parametrize(PLAN_HEADERS, [pytest.param(
    r["world"], r["accepted"], r["disposition"], r["matched_work"], r["canonical"], r["related"], r["issue"], r["action?"], r["error?"],
    id=r["id"]) for r in PLAN_ROWS])
def test_accept_plan(world, accepted, disposition, matched_work, canonical, related, issue, expected_action, expected_error):
    allure.dynamic.parameter("world", world)
    d, related_work, fetch = build_plan(accepted, disposition, matched_work, canonical, related, issue)
    reconciliation = reconcile(related_work, d, fetch, NOW)
    assert reconciliation["disposition"] == disposition
    try:
        got = plan(FID, d, reconciliation, parser())["action"], "—"
    except AcceptRefused as e:
        got = "—", str(e)
    assert got == (expected_action, expected_error)
