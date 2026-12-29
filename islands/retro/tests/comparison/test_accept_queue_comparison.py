"""RETRO-ACCEPT-QUEUE comparison (unlabelled): the old member's `plan` and `apply` (agents/retro_queue.py,
loaded read-only) and the new component on the same `build` answer as each row's case. A difference needs a
rulings.json entry."""

import importlib.util
import sys

import pytest
from conftest import REPO
from rulings import check
from test_accept_queue import CANONICAL, FID, NOW, PLAN_ROWS, ROWS, act, build, build_plan, parser

from retro_island.accept_queue import AcceptRefused, plan
from retro_island.findings_reconcile import reconcile

REQ = "RETRO-ACCEPT-QUEUE"


def _old():
    path = str(REPO / "agents")
    sys.path.insert(0, path)
    try:
        spec = importlib.util.spec_from_file_location("old_retro_queue", REPO / "agents" / "retro_queue.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(path)
    return mod


def _old_answer(decision, batch, issue_state, touches, apply):
    q = _old()
    d, issue, batch_url, batch_issue = build(decision, batch, issue_state, touches)
    recorded = []

    def api(endpoint, method="GET", data=None):
        if method == "GET" and issue is not None and endpoint == "repos/o/r/issues/2":
            return {
                "state": issue["state"],
                "labels": [{"name": n} for n in issue["labels"]],
                "body": "---\nTouches: islands/retro/README.md\n---\n" if issue["touches"] else "",
            }
        if method == "GET" and batch_issue is not None and endpoint == "repos/o/r/issues/9":
            return batch_issue
        if method == "POST" and endpoint.endswith("/labels"):
            recorded.extend(data["labels"])
            return None
        raise AssertionError(f"unexpected call {method} {endpoint}")

    q.api = api

    def fetch(url):
        assert issue is not None and url == CANONICAL
        return {"state": issue["state"], "labels": issue["labels"]}

    state = {"findings": [{"id": FID, "related_work": []}]}
    decisions = {} if d is None else {FID: d}
    action = "—"
    try:
        entries = q.plan(state, decisions, fetch)
        action = entries[0]["action"] if entries else "no entry"
        if apply == "yes":
            q.apply(state, decisions, {}, lambda r: None, batch_url, fetch)
    except ValueError as e:
        return f"{action}; labels none; error {e}"
    return f"{action}; labels {', '.join(recorded) or 'none'}; error —"


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_accept_queue(row):
    description, decision, batch, issue_state, touches, apply = row[:6]
    old = _old_answer(decision, batch, issue_state, touches, apply)
    sys.path.insert(0, str(REPO / "agents"))
    try:
        import issue_body
    finally:
        sys.path.remove(str(REPO / "agents"))
    action, labels, error = act(decision, batch, issue_state, touches, apply, issue_body.parse_block)
    check(REQ, description, old, f"{action}; labels {labels}; error {error}")


def _old_plan(d, related_work, fetch):
    state = {"findings": [{"id": FID, "related_work": related_work}]}
    try:
        entries = _old().plan(state, {FID: d}, fetch)
    except ValueError as e:
        return f"—; error {e}"
    except (AttributeError, TypeError) as e:  # the old member's traceback
        return f"—; crash {type(e).__name__}"
    return f"{entries[0]['action'] if entries else 'no entry'}; error —"


@pytest.mark.parametrize("row", PLAN_ROWS, ids=[r["id"] for r in PLAN_ROWS])
def test_accept_plan(row):
    cells = [row[k] for k in ("accepted", "disposition", "matched_work", "canonical", "related", "issue")]
    old = _old_plan(*build_plan(*cells))
    d, related_work, fetch = build_plan(*cells)
    try:
        new = f"{plan(FID, d, reconcile(related_work, d, fetch, NOW), parser())['action']}; error —"
    except AcceptRefused as e:
        new = f"—; error {e}"
    check(REQ, row["id"], old, new)
