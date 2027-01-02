"""RETRO-ACCEPT-QUEUE comparison (unlabelled), the act: `apply` of the old member (agents/retro_queue.py,
loaded read-only) and the new component on the same `build` answer as each row's case. A difference needs a
rulings.json entry."""

import importlib.util
import sys

import pytest
from conftest import REPO
from rulings import check
from test_accept_act import BATCH, EXISTING, FID, MARKER, NEW, ORIGIN, ROWS, SECOND, build, run

REQ = "RETRO-ACCEPT-QUEUE"
NUMBERS = {EXISTING: 2, NEW: 3, SECOND: 4, ORIGIN: 8, BATCH: 9}
URLS = {n: u for u, n in NUMBERS.items()}
PARENTS = {9: "batch", 8: "origin"}


def _old():
    path = str(REPO / "agents")
    sys.path.insert(0, path)
    try:
        spec = importlib.util.spec_from_file_location("old_retro_queue", REPO / "agents" / "retro_queue.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        import issue_body
    finally:
        sys.path.remove(path)
    return mod, issue_body


def _wire(gh, url):
    i = gh.issues[url]
    n = NUMBERS[url]
    return {"id": n, "number": n, "html_url": url, "state": i["state"], "title": i["title"], "labels": [{"name": x} for x in i["labels"]], "body": i["body"]}


def _old_answer(decision, batch, receipt, marked, bound, issue_state, touches):
    q, _ = _old()
    d, receipts, batch_url, gh = build(decision, batch, receipt, marked, bound, issue_state, touches)
    gh.issues.setdefault(ORIGIN, {"state": "open", "labels": [], "title": "an origin", "body": ""})
    writes, parents = [], []

    def api(endpoint, method="GET", data=None):
        path = endpoint.split("?")[0]
        if path == "repos/o/r/issues":
            if method == "GET":
                return [_wire(gh, u) for u in gh.marked("o/r", MARKER)]
            if method == "POST":
                gh.create("o/r", data["title"], data["body"], data["labels"])
                writes.append("create")
                return _wire(gh, NEW)
        parts = path.split("/")
        if parts[:4] == ["repos", "o", "r", "issues"] and len(parts) >= 5 and parts[4].isdigit():
            n = int(parts[4])
            if len(parts) == 5 and method == "GET":
                return _wire(gh, URLS[n])
            if len(parts) == 6 and parts[5] == "sub_issues":
                if method == "GET":
                    return [{"id": NUMBERS[u]} for u in gh.children(URLS[n])]
                if method == "POST":
                    writes.append("bind")
                    parents.append(PARENTS[n])
                    return None
            if len(parts) == 6 and parts[5] == "labels" and method == "POST":
                assert data == {"labels": ["agent-fix", "agent/queued"]}
                writes.append("labels")
                return None
        raise AssertionError(f"unexpected call {method} {endpoint}")

    q.api = api

    def save(values):
        writes.append("receipt")

    def fetch(url):
        i = gh.issues[url]
        return {"state": i["state"], "labels": i["labels"]}

    decisions = {FID: d}
    if FID in receipts:
        decisions[FID]["canonical_issue"] = receipts[FID]
    state = {"findings": [{"id": FID, "related_work": []}]}
    try:
        q.apply(state, decisions, dict(receipts), save, batch_url, fetch)
    except ValueError as e:
        error = str(e)
    except TypeError as e:  # the old member's traceback
        error = f"crash {type(e).__name__}"
    else:
        error = "—"
    return f"writes {', '.join(writes) or 'none'}; parent {', '.join(parents) or '—'}; error {error}"


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_accept_act(row):
    description, decision, batch, receipt, marked, bound, issue_state, touches = row[:8]
    old = _old_answer(decision, batch, receipt, marked, bound, issue_state, touches)
    writes, parent, error = run(decision, batch, receipt, marked, bound, issue_state, touches, _old()[1].parse_block)
    check(REQ, description, old, f"writes {writes}; parent {parent}; error {error}")
