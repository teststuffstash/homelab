"""RETRO-ACCEPT-QUEUE (specs/findings.md) — no world. One case per row of the page's fourth table: every input
is a cell of the row, and the one call of the component is the write the row names on `GitHubPort`."""

import json
import re

import allure
import pytest
from conftest import rule

from retro_island.github_port import GitHubPort, Unread, Unsent

pytestmark = rule("RETRO-ACCEPT-QUEUE")

HEADERS = "world, write, issue, parent, labels, id_read, answer, expected_requests, expected_result"

ROWS = [
    ('a new issue is filed', '—', 'create', '—', '—', 'task/build', '—', '201, html_url https://github.com/o/r/issues/3', 'POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}', 'https://github.com/o/r/issues/3'),
    ('⚖ a filing whose answer names no issue of the repo is unsent', '—', 'create', '—', '—', 'task/build', '—', '201, html_url https://github.com/o/other/issues/3', 'POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}', 'unsent'),
    ('a filing GitHub refuses is unsent', '—', 'create', '—', '—', 'task/build', '—', '422', 'POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}', 'unsent'),
    ('a filing with no answer is unsent', '—', 'create', '—', '—', 'task/build', '—', 'none', 'POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}', 'unsent'),
    ('⚖ an issue is bound under its parent by its id', '—', 'bind', 'o/r#2', 'o/r#9', '—', '200, id 77', '201', 'GET /repos/o/r/issues/2, POST /repos/o/r/issues/9/sub_issues {"sub_issue_id": 77}', 'sent'),
    ('a parent in another repo is bound through that repo', '—', 'bind', 'o/r#2', 'p/q#9', '—', '200, id 77', '201', 'GET /repos/o/r/issues/2, POST /repos/p/q/issues/9/sub_issues {"sub_issue_id": 77}', 'sent'),
    ('⚖ an issue whose id read answers 404 is not bound', '—', 'bind', 'o/r#2', 'o/r#9', '—', '404', '—', 'GET /repos/o/r/issues/2', 'unread'),
    ('a bind GitHub refuses is unsent', '—', 'bind', 'o/r#2', 'o/r#9', '—', '200, id 77', '422', 'GET /repos/o/r/issues/2, POST /repos/o/r/issues/9/sub_issues {"sub_issue_id": 77}', 'unsent'),
    ('the queue labels are added', '—', 'label', 'o/r#2', '—', 'agent-fix, agent/queued', '—', '200', 'POST /repos/o/r/issues/2/labels {"labels": ["agent-fix", "agent/queued"]}', 'sent'),
    ('a label write with no answer is unsent', '—', 'label', 'o/r#2', '—', 'agent-fix, agent/queued', '—', 'none', 'POST /repos/o/r/issues/2/labels {"labels": ["agent-fix", "agent/queued"]}', 'unsent')
]


def url(cell):
    m = re.fullmatch(r"([^#]+)#([0-9]+)", cell)
    assert m, cell
    return f"https://github.com/{m.group(1)}/issues/{m.group(2)}"


def labels_of(cell):
    return [] if cell == "—" else cell.split(", ")


def answer_of(cell, field):
    """(status, body) the cell says: `none` = no answer; a status alone = an object without the field."""
    if cell == "none":
        return None, None
    status, _, value = cell.partition(", ")
    status = int(status)
    if not value:
        return status, json.dumps({})
    name, _, v = value.partition(" ")
    assert name == field, cell
    return status, json.dumps({field: int(v) if field == "id" else v})


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_github_port_writes(world, write, issue, parent, labels, id_read, answer, expected_requests, expected_result):
    allure.dynamic.parameter("world", world)
    requests = []

    def get(path, query):
        requests.append(f"GET {path}")
        assert query == {}
        assert id_read != "—", "no read expected"
        return answer_of(id_read, "id")

    def send(path, payload):
        requests.append(f"POST {path} {json.dumps(payload)}")
        assert answer != "—", "no POST expected"
        return answer_of(answer, "html_url")

    gh = GitHubPort(get, send)
    try:
        if write == "create":
            result = gh.create("o/r", "a finding", "text", labels_of(labels))
        elif write == "bind":
            gh.bind(url(parent), url(issue))
            result = "sent"
        else:
            gh.label(url(issue), labels_of(labels))
            result = "sent"
    except Unsent:
        result = "unsent"
    except Unread:
        result = "unread"
    assert ", ".join(requests) == expected_requests
    assert result == expected_result
