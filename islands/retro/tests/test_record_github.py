"""The GitHub recorder and the github-refs world (unlabelled — proves no requirement row)."""

from __future__ import annotations

import json
import re

import pytest

from retro_island import record_github as rg
from retro_island import worlds

HEAD = b"HTTP/2.0 200 OK\nContent-Type: application/json; charset=utf-8\r\nX-Github-Request-Id: 1\r\n\r\n"
NOW = "2026-01-02T03:04:05Z"
REPO = ("api", "repos/o/r")


def fake(answers: dict, repo=(0, b'{"private": false}')):
    calls: list = []
    table = {REPO: repo, **answers}

    def run(argv):
        calls.append(list(argv))
        return table.get(tuple(argv), (1, b""))

    return run, calls


def test_split_answer():
    assert rg.split_answer(HEAD + b'{"number": 7}') == (200, b'{"number": 7}')
    assert rg.split_answer(b"HTTP/2.0 404 Not Found\nServer: github.com\r\n\r\n{}") == (404, b"{}")
    assert rg.split_answer(HEAD + b"a\r\n\r\nb") == (200, b"a\r\n\r\nb")


@pytest.mark.parametrize(
    "raw",
    [b"", b'{"number": 7}', b"HTTP/2.0 200 OK\nServer: github.com\r\n", b"gh: Not Found\r\n\r\n{}"],
    ids=["empty", "no-head", "no-blank-line", "not-a-status-line"],
)
def test_split_answer_refuses(raw):
    with pytest.raises(rg.Refused):
        rg.split_answer(raw)


def test_record_issue():
    run, calls = fake({("api", "-i", "repos/o/r/issues/7"): (0, HEAD + b'{"number": 7}')})
    got = rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert got == {
        "surface": "github",
        "request": {"method": "GET", "path": "/repos/o/r/issues/7", "query": {}},
        "recorded_at": NOW,
        "recorded_by": "t",
        "status": 200,
        "body": '{"number": 7}',
    }
    assert list(got) == ["surface", "request", "recorded_at", "recorded_by", "status", "body"]
    assert calls == [["api", "repos/o/r"], ["api", "-i", "repos/o/r/issues/7"]]


def test_record_404_is_an_answer():
    run, _ = fake(
        {("api", "-i", "repos/o/r/pulls/8"): (1, b'HTTP/2.0 404 Not Found\nServer: github.com\r\n\r\n{"message":"Not Found"}')}
    )
    got = rg.record("/repos/o/r/pulls/8", run, NOW, "t")
    assert got["status"] == 404 and got["body"] == '{"message":"Not Found"}'
    assert worlds.parse(json.dumps(got))


@pytest.mark.parametrize(
    "path",
    [
        "repos/o/r/issues/7",
        "/repos/o/r/issues/7/comments",
        "/repos/o/r/issues/7?per_page=1",
        "/repos/o/r/commits/7",
        "/repos/o/issues/7",
        "/repos/o/r/issues/x",
    ],
)
def test_bad_path_refused_without_a_call(path):
    run, calls = fake({})
    with pytest.raises(rg.Refused):
        rg.record(path, run, NOW, "t")
    assert calls == []


@pytest.mark.parametrize(
    "repo",
    [(0, b'{"private": true}'), (0, b"{}"), (0, b"nope"), (1, b"")],
    ids=["private", "no-key", "not-json", "failed"],
)
def test_repo_not_public_refused(repo):
    run, calls = fake({}, repo=repo)
    with pytest.raises(rg.Refused):
        rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert calls == [["api", "repos/o/r"]]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param((0, b""), id="empty"),
        pytest.param((0, b'{"number": 7}'), id="no-head"),
        pytest.param((0, HEAD + b'{"body": "ghp_' + b"A" * 20 + b'"}'), id="token"),
        pytest.param((0, HEAD + b"\xff"), id="not-utf8"),
    ],
)
def test_bad_read_refused(answer):
    run, calls = fake({("api", "-i", "repos/o/r/issues/7"): answer})
    with pytest.raises(rg.Refused):
        rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert len(calls) == 2


def test_main(tmp_path, capsys):
    run, _ = fake({("api", "-i", "repos/o/r/issues/7"): (0, HEAD + b'{"number": 7}')})
    out = tmp_path / "w" / "e.json"
    args = ["--path", "/repos/o/r/issues/7", "--out", str(out), "--recorded-by", "t"]
    assert rg.main(args, run) == 0
    assert capsys.readouterr().out == "recorded e.json: 200\n"
    e = worlds.load_path(out)
    assert (e.surface, e.status, e.body, e.request.query) == ("github", 200, '{"number": 7}', {})
    text = out.read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"
    assert rg.main(args, run) == 2
    assert capsys.readouterr().err == f"REFUSED: the entry exists: {out}\n"
    assert out.read_text(encoding="utf-8") == text
    other = tmp_path / "w" / "q.json"
    assert rg.main(["--path", "/repos/o/q/issues/7", "--out", str(other), "--recorded-by", "t"], run) == 2
    assert not other.exists()


R = "/repos/teststuffstash/homelab"
WANT = {
    "issue-open": (R + "/issues/3730", 200),
    "issue-closed": (R + "/issues/3429", 200),
    "pr-merged": (R + "/pulls/3337", 200),
    "missing": (R + "/issues/0", 404),
    "down": (R + "/issues/3730", None),
}


def test_world_entries():
    assert sorted(p.stem for p in (worlds.WORLDS / "github-refs").glob("*.json")) == sorted(WANT)


@pytest.mark.parametrize("name", sorted(WANT))
def test_world_entry(name):
    e = worlds.load("github-refs", name)
    assert (e.surface, e.request.method, e.request.query) == ("github", "GET", {})
    assert (e.request.path, e.status) == WANT[name]
    assert (e.body is None) == (name == "down")
    if e.body is not None:
        assert isinstance(json.loads(e.body), dict)
        assert re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_", e.body) is None


def _body(name):
    return json.loads(worlds.load("github-refs", name).body)


def test_world_says():
    o, c, m, x = (_body(n) for n in ("issue-open", "issue-closed", "pr-merged", "missing"))
    assert (o["number"], o["state"], "pull_request" in o) == (3730, "open", False)
    assert (c["number"], c["state"], c["state_reason"], c["closed_at"], "pull_request" in c) == (
        3429, "closed", "completed", "2026-11-29T21:16:49Z", False)
    assert (m["number"], m["state"], m["merged"], m["merged_at"]) == (3337, "closed", True, "2026-11-15T20:28:47Z")
    assert x["message"] == "Not Found"


Q = 'repo:o/r is:issue in:body "retro-finding:rf-1"'
Q_CALL = "search/issues?q=repo%3Ao%2Fr+is%3Aissue+in%3Abody+%22retro-finding%3Arf-1%22&per_page=100"
SUBS = "/repos/o/r/issues/7/sub_issues"
P100 = {"per_page": "100"}


def test_record_sub_issues():
    run, calls = fake({("api", "-i", "repos/o/r/issues/7/sub_issues?per_page=100"): (0, HEAD + b"[]")})
    q = dict(P100)
    got = rg.record(SUBS, run, NOW, "t", q)
    assert got["request"] == {"method": "GET", "path": SUBS, "query": P100}
    assert (got["status"], got["body"]) == (200, "[]")
    assert calls == [["api", "repos/o/r"], ["api", "-i", "repos/o/r/issues/7/sub_issues?per_page=100"]]
    assert q == P100
    assert worlds.parse(json.dumps(got))


def test_record_search():
    run, calls = fake({("api", "-i", Q_CALL): (0, HEAD + b'{"total_count": 0}')})
    query = {"q": Q, "per_page": "100"}
    got = rg.record("/search/issues", run, NOW, "t", query)
    assert got["request"] == {"method": "GET", "path": "/search/issues", "query": query}
    assert (got["status"], got["body"]) == (200, '{"total_count": 0}')
    assert calls == [["api", "repos/o/r"], ["api", "-i", Q_CALL]]
    assert worlds.parse(json.dumps(got))


def _s(q, **kw):
    return ("/search/issues", {"q": q, "per_page": "100", **kw})


@pytest.mark.parametrize(
    "path,query",
    [
        ("/repos/o/r/issues/7", P100),
        (SUBS, {}),
        (SUBS, {"per_page": "50"}),
        (SUBS, {"per_page": "100", "page": "2"}),
        ("/repos/o/r/pulls/7/sub_issues", P100),
        ("/search/issues", {"q": Q}),
        ("/search/issues", {"q": Q, "per_page": "50"}),
        ("/search/issues", {"q": Q, "per_page": "100", "page": "2"}),
        _s('is:issue "retro-finding:rf-1"'),
        _s(Q + " repo:o/q"),
        _s(Q + " org:o"),
        _s(Q + " user:o"),
        _s(Q + " owner:o"),
        _s(Q + " ORG:o"),
        _s(Q + " User:o"),
        _s(Q + " (org:o)"),
        _s(Q + " -org:o"),
        _s(Q + "\torg:o"),
        _s(Q + "\nis:open"),
        _s(Q + " REPO:o/q"),
        _s("(" + Q + ")"),
        _s("REPO:o/r is:issue"),
        _s('repo:o is:issue "retro-finding:rf-1"'),
        ("/search/code", {"q": Q, "per_page": "100"}),
    ],
)
def test_lookup_refused_without_a_call(path, query):
    run, calls = fake({})
    with pytest.raises(rg.Refused):
        rg.record(path, run, NOW, "t", query)
    assert calls == []


def test_main_query(tmp_path, capsys):
    run, _ = fake({("api", "-i", "repos/o/r/issues/7/sub_issues?per_page=100"): (0, HEAD + b"[]")})
    out = tmp_path / "w" / "c.json"
    base = ["--path", SUBS, "--out", str(out), "--recorded-by", "t"]
    assert rg.main([*base, "--query", "per_page"], run) == 2
    assert rg.main([*base, "--query", "per_page=100", "--query", "per_page=100"], run) == 2
    assert not out.exists()
    capsys.readouterr()
    assert rg.main([*base, "--query", "per_page=100"], run) == 0
    assert capsys.readouterr().out == "recorded c.json: 200\n"
    e = worlds.load_path(out)
    assert (e.status, e.body, e.request.query) == (200, "[]", {"per_page": "100"})


LOOK = {
    "marked-one": ("/search/issues", "FID", 200),
    "marked-none": ("/search/issues", "NONE", 200),
    "marked-down": ("/search/issues", "FID", None),
    "children-some": (R + "/issues/3384/sub_issues", None, 200),
    "children-none": (R + "/issues/3429/sub_issues", None, 200),
    "children-missing": (R + "/issues/0/sub_issues", None, 404),
    "children-down": (R + "/issues/3384/sub_issues", None, None),
}
FID = "rf-0000000000000000"


def _search(fid):
    return {"q": 'repo:teststuffstash/homelab is:issue in:body "retro-finding:' + fid + '"', "per_page": "100"}


def test_lookup_entries():
    assert sorted(p.stem for p in (worlds.WORLDS / "github-lookups").glob("*.json")) == sorted(LOOK)


@pytest.mark.parametrize("name", sorted(LOOK))
def test_lookup_entry(name):
    path, kind, status = LOOK[name]
    want = {"FID": _search(FID), "NONE": _search("rf-ffffffffffffffff"), None: {"per_page": "100"}}[kind]
    e = worlds.load("github-lookups", name)
    assert (e.surface, e.request.method) == ("github", "GET")
    assert (e.request.path, e.request.query, e.status) == (path, want, status)
    assert (e.body is None) == name.endswith("-down")
    if e.body is not None:
        json.loads(e.body)
        assert re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_", e.body) is None


def _lbody(name):
    return json.loads(worlds.load("github-lookups", name).body)


def test_lookup_says():
    from retro_island.accept_act import marker

    one, none, some = _lbody("marked-one"), _lbody("marked-none"), _lbody("children-some")
    assert (one["incomplete_results"], none["incomplete_results"]) == (False, False)
    assert len(one["items"]) == one["total_count"] and len(none["items"]) == none["total_count"]
    held = [i for i in one["items"] if marker(FID) in (i["body"] or "")]
    assert [(i["number"], i["html_url"], "pull_request" in i) for i in held] == [
        (4521, "https://github.com/teststuffstash/homelab/issues/4521", False)
    ]
    assert not [i for i in none["items"] if marker("rf-ffffffffffffffff") in (i["body"] or "")]
    assert [(c["number"], c["id"]) for c in some][:4] == [
        (3385, 6396378338), (3386, 6396378848), (3387, 6396379390), (3388, 6396379927)]
    urls = [c["html_url"] for c in some]
    assert "https://github.com/teststuffstash/homelab/issues/3385" in urls
    assert "https://github.com/teststuffstash/homelab/issues/3429" not in urls
    assert _lbody("children-none") == []
    assert _lbody("children-missing")["message"] == "Not Found"


SHA40 = "a" * 40
LIST_READS = [
    ("/repos/o/r/issues", {"state": "all", "since": "2026-12-22T00:00:00Z", "sort": "updated", "direction": "asc", "per_page": "100", "page": "2"}),
    ("/repos/o/r/issues", {"state": "open", "per_page": "100", "page": "1"}),
    ("/repos/o/r/issues/5/timeline", {"per_page": "100", "page": "1"}),
    ("/repos/o/r/pulls/5/reviews", {"per_page": "100", "page": "3"}),
    ("/repos/o/r/pulls/5/commits", {"per_page": "100", "page": "1"}),
    (f"/repos/o/r/commits/{SHA40}/check-runs", {"filter": "all", "per_page": "100", "page": "1"}),
]


@pytest.mark.parametrize("path,query", LIST_READS)
def test_list_reads_are_recorded(path, query):
    import urllib.parse

    url = path[1:] + "?" + urllib.parse.urlencode(query)
    run, _ = fake({("api", "-i", url): (0, HEAD + b"[]")})
    got = rg.record(path, run, NOW, "t", query)
    assert got["request"] == {"method": "GET", "path": path, "query": query}


@pytest.mark.parametrize(
    "path,query",
    [
        ("/repos/o/r/issues", {}),
        ("/repos/o/r/issues", {"state": "open", "per_page": "100", "page": "0"}),
        ("/repos/o/r/issues", {"state": "open", "per_page": "100", "page": "01"}),
        ("/repos/o/r/issues", {"state": "closed", "per_page": "100", "page": "1"}),
        ("/repos/o/r/issues", {"state": "all", "since": "2026-12-22", "sort": "updated", "direction": "asc", "per_page": "100", "page": "1"}),
        ("/repos/o/r/issues", {"state": "all", "since": "2026-12-22T00:00:00Z", "sort": "updated", "direction": "desc", "per_page": "100", "page": "1"}),
        ("/repos/o/r/issues/5/timeline", {"per_page": "100"}),
        ("/repos/o/r/issues/5/timeline", {"per_page": "50", "page": "1"}),
        ("/repos/o/r/pulls/5/reviews", {"per_page": "100", "page": "1", "x": "y"}),
        (f"/repos/o/r/commits/{SHA40}/check-runs", {"per_page": "100", "page": "1"}),
        (f"/repos/o/r/commits/{SHA40}/check-runs", {"filter": "latest", "per_page": "100", "page": "1"}),
        ("/repos/o/r/commits/ABC/check-runs", {"filter": "all", "per_page": "100", "page": "1"}),
    ],
)
def test_list_reads_refuse_other_queries(path, query):
    run, calls = fake({})
    with pytest.raises(rg.Refused):
        rg.record(path, run, NOW, "t", query)
    assert calls == []
