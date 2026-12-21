"""RETRO-ACCEPT-QUEUE (specs/findings.md) — worlds github-refs and github-lookups. One case per row of the page's
third table: the read of the port that the row names, over the recorded entry that answers it."""

import json
import re

import allure
import pytest
from conftest import rule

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
