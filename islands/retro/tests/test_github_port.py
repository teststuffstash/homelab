"""RETRO-ACCEPT-QUEUE (specs/findings.md) — worlds github-refs and github-lookups. One case per row of the page's
third table: the read of the port that the row names, over the recorded entry that answers it. The table "Which
answers of status 200 does a read take?" is read from the page and runs in no world: the answer is a cell of the row."""

import json
import re

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows

from retro_island import worlds
from retro_island.github_port import GitHubReads, Unread

pytestmark = rule("RETRO-ACCEPT-QUEUE")

REPO = "teststuffstash/homelab"
HEADERS = "world, read, entry, status, expected_answer"

ROWS = [
    ("an open issue answers its state", "github-refs", "read", "issue-open", "200", "open"),
    ("a merged pull request answers its merge", "github-refs", "read", "pr-merged", "200", "closed, merged `2026-11-15T20:28:47Z`"),
    ("a read that answers 404 errors", "github-refs", "read", "missing", "404", "error: `status 404`"),
    ("a read with no answer errors", "github-refs", "read", "down", "none", "error: `no answer`"),
    ("⚖ the marker look keeps only the issues whose body holds the marker", "github-lookups", "marked", "marked-one", "200", "#4521"),
    ("no issue holds the marker", "github-lookups", "marked", "marked-none", "200", "none"),
    ("a marker look with no answer is unread", "github-lookups", "marked", "marked-down", "none", "unread"),
    ("the sub-issues of a parent", "github-lookups", "children", "children-some", "200", "#3385, #3386, #3387, #3388, #3431"),
    ("a parent with no sub-issues", "github-lookups", "children", "children-none", "200", "none"),
    ("⚖ a parent that answers 404 is unread", "github-lookups", "children", "children-missing", "404", "unread"),
    ("sub-issues with no answer are unread", "github-lookups", "children", "children-down", "none", "unread"),
]


def issues(urls):
    nums = []
    for u in urls:
        m = re.fullmatch(r"https://github\.com/teststuffstash/homelab/issues/([0-9]+)", u)
        assert m, f"not an html_url: {u}"
        nums.append(f"#{m.group(1)}")
    return ", ".join(nums) or "none"


def read_cell(answer):
    if "error" in answer:
        return f"error: `{answer['error']}`"
    cell = answer["state"]
    return f"{cell}, merged `{answer['merged_at']}`" if answer["merged_at"] else cell


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_github_port(world, read, entry, status, expected_answer):
    allure.dynamic.parameter("world", world)
    e = worlds.load(world, entry)
    assert (str(e.status) if e.status else "none") == status
    calls = []

    def get(path, query):
        calls.append((path, query))
        return e.status, e.body

    gh = GitHubReads(get)
    path = e.request.path
    if read == "read":
        url = "https://github.com" + re.sub(r"^/repos|/pulls/", lambda m: "" if m.group() == "/repos" else "/pull/", path)
        answer = gh.read(url)
        got = read_cell(answer)
        if "error" not in answer:
            data = json.loads(e.body)
            assert answer["labels"] == [x["name"] for x in data["labels"]]
            assert answer["title"] == (data["title"] or "")
            assert answer["body"] == (data["body"] or "")
    else:
        try:
            if read == "marked":
                fid = re.search(r"retro-finding:(rf-[0-9a-f]{16})", e.request.query["q"]).group(1)
                got = issues(gh.marked(REPO, f"<!-- retro-finding:{fid} -->"))
            else:
                got = issues(gh.children("https://github.com" + path.removeprefix("/repos").removesuffix("/sub_issues")))
        except Unread:
            got = "unread"
    assert calls == [(e.request.path, e.request.query)]
    assert got == expected_answer


ANSWER_ROWS = rows("Which answers of status 200 does a read take?", SPECS / "findings.md")
ANSWER_HEADERS = "world, read, body, expected_answer"


def listed(n):
    return [f"https://github.com/o/r/issues/{i}" for i in range(1, n + 1)]


@pytest.mark.parametrize(ANSWER_HEADERS, [pytest.param(r["world"], r["read"], r["body"], r["answer?"], id=r["id"]) for r in ANSWER_ROWS])
def test_github_port_answers(world, read, body, expected_answer):
    allure.dynamic.parameter("world", world)
    many = re.fullmatch(r"a list of ([0-9]+) issues", body)
    text = json.dumps([{"html_url": u} for u in listed(int(many.group(1)))]) if many else body
    calls = []

    def get(path, query):
        calls.append(path)
        return 200, text

    gh = GitHubReads(get)
    try:
        if read == "read":
            answer = gh.read("https://github.com/o/r/issues/2")
            assert answer == json.loads(expected_answer)
        elif read == "marked":
            answer = gh.marked("o/r", "<!-- retro-finding:rf-0000000000000001 -->")
        else:
            kind = {"children": "issues", "children of a pull request": "pull"}[read]
            answer = gh.children(f"https://github.com/o/r/{kind}/9")
    except Unread:
        assert expected_answer == "unread"
    else:
        if read != "read":
            count = re.fullmatch(r"([0-9]+) issues", expected_answer)
            assert count, expected_answer
            assert answer == listed(int(count.group(1)))
    assert len(calls) == (0 if body == "no request" else 1)
