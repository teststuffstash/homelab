"""The github-activity world is closed as its page says (unlabelled — proves no requirement row)."""

from __future__ import annotations

import json
import re

from retro_island import worlds

DIR = worlds.WORLDS / "github-activity"
H = "teststuffstash/homelab"
SHA = r"[0-9a-f]{40}"
N = r"[0-9]+"
PG = r"[1-9][0-9]*"
REPO = r"[^/\s?]+/[^/\s?]+"
SINCE = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
PAGED = {"per_page": "100"}
DECLARED = {
    "method": "GET",
    "path": "/repos/teststuffstash/sleep-iac/issues",
    "query": {"state": "all", "since": "2026-12-23T00:00:00Z", "sort": "updated", "direction": "asc",
              "per_page": "100", "page": "1"},
}


def kind(req: worlds.Request):
    """('changed'|'open'|'timeline'|'pull'|'reviews'|'commits'|'checks', repo, key, page) or None."""
    if req.method != "GET":
        return None
    q = dict(req.query)
    page = q.pop("page", None)
    if page is not None and not re.fullmatch(PG, page):
        return None
    m = re.fullmatch(rf"/repos/({REPO})/issues", req.path)
    if m and page:
        if q.keys() == {"state", "since", "sort", "direction", "per_page"} and q["state"] == "all" \
                and re.fullmatch(SINCE, q["since"]) and q["sort"] == "updated" and q["direction"] == "asc" \
                and q["per_page"] == "100":
            return ("changed", m[1], q["since"], page)
        if q == {"state": "open", **PAGED}:
            return ("open", m[1], None, page)
        return None
    m = re.fullmatch(rf"/repos/({REPO})/pulls/({N})", req.path)
    if m and not req.query:
        return ("pull", m[1], m[2], None)
    if page and q == PAGED:
        m = re.fullmatch(rf"/repos/({REPO})/(?:issues/({N})/(timeline)|pulls/({N})/(reviews|commits))", req.path)
        if m:
            return (m[3] or m[5], m[1], m[2] or m[4], page)
    if page and q == {"filter": "all", **PAGED}:
        m = re.fullmatch(rf"/repos/({REPO})/commits/({SHA})/check-runs", req.path)
        if m:
            return ("checks", m[1], m[2], page)
    return None


def expected_name(k) -> str:
    what, repo, key, page = k
    name = repo.split("/")[1]
    if what == "changed":
        return f"{name}.changed.{key.replace('-', '').replace(':', '')}.p{page}.json"
    if what == "open":
        return f"{name}.open.p{page}.json"
    if what == "pull":
        return f"{name}.{key}.pull.json"
    if what == "checks":
        return f"{name}.{key}.check-runs.p{page}.json"
    return f"{name}.{key}.{what}.p{page}.json"


def load_world(directory=DIR):
    return {p.name: worlds.load_path(p) for p in sorted(directory.glob("*.json"))}


def problems(world: dict) -> list[str]:
    out: list[str] = []
    declared = [n for n, e in world.items() if e.status is None]
    if len(declared) != 1:
        out.append(f"declared entries: {declared}")
    else:
        r = world[declared[0]].request
        if {"method": r.method, "path": r.path, "query": r.query} != DECLARED:
            out.append("the declared entry's request is not the one the page gives")
    index: dict = {}
    seen_req: dict = {}
    for name, e in world.items():
        key = json.dumps([e.request.method, e.request.path, e.request.query], sort_keys=True)
        if key in seen_req:
            out.append(f"{name} and {seen_req[key]} have one request")
        seen_req[key] = name
        k = kind(e.request)
        if k is None:
            out.append(f"{name}: not a read of the page")
            continue
        if name != expected_name(k):
            out.append(f"{name}: file name is not {expected_name(k)}")
        if e.status is None:
            continue
        if e.status == 200:
            try:
                body = json.loads(e.body)
            except ValueError:
                out.append(f"{name}: body is not JSON")
                continue
        else:
            body = None
        index[k] = (e, body)

    def rows(body):
        return body["check_runs"] if isinstance(body, dict) else body

    def paged(what, repo, key, start=1):
        """Rows of every page; flags a full page without its next."""
        rs, p = [], start
        while True:
            got = index.get((what, repo, key, str(p)))
            if got is None or got[1] is None:
                out.append(f"missing page {p} of {what} {repo} {key}")
                return rs
            page_rows = rows(got[1])
            rs += page_rows
            if len(page_rows) < 100:
                return rs
            p += 1

    for what in ("changed", "open"):
        if not any(k[0] == what and k[3] == "1" for k in index):
            out.append(f"no page 1 of the {what} items")
    items: dict = {}
    for what in ("changed", "open"):
        for (w, repo, key, page) in list(index):
            if w == what and page == "1":
                for r in paged(what, repo, key):
                    items[(repo, r["number"])] = r
    for (repo, n), r in items.items():
        paged("timeline", repo, str(n))
        if "pull_request" in r:
            if ("pull", repo, str(n), None) not in index:
                out.append(f"{repo} #{n}: no pull entry")
            paged("reviews", repo, str(n))
            for c in paged("commits", repo, str(n)):
                paged("checks", repo, c["sha"])
    # the homelab pull request carries its own full set
    if ("pull", H, "5076", None) not in index:
        out.append("no pull entry for homelab #5076")
    paged("timeline", H, "5076")
    paged("reviews", H, "5076")
    for c in paged("commits", H, "5076"):
        paged("checks", H, c["sha"])
    return out


def test_world_is_closed():
    assert problems(load_world()) == []


def test_every_recorded_body_loads():
    for e in load_world().values():
        if e.status == 200:
            json.loads(e.body)


# --- the checker catches each hole ---------------------------------------------------------------

def _copy(tmp_path):
    for p in DIR.glob("*.json"):
        (tmp_path / p.name).write_text(p.read_text())
    return tmp_path


def _drop(tmp_path, pattern):
    hits = [p for p in tmp_path.glob("*.json") if re.search(pattern, p.name)]
    assert hits, pattern
    for p in hits:
        p.unlink()


def test_checker_catches_missing_pieces(tmp_path):
    for pat in (r"^sleep-iac\.\d+\.timeline\.p1.*", r"^sleep-iac\.\d+\.pull", r"^sleep-iac\.\d+\.reviews",
                r"^sleep-iac\.\d+\.commits", r"^sleep-iac\.[0-9a-f]{40}\.check-runs", r"^sleep-iac\.open",
                r"^homelab\.5076\.pull", r"^sleep-iac\.changed\.20261223"):
        d = tmp_path / re.sub(r"\W", "_", pat)
        d.mkdir()
        _copy(d)
        _drop(d, pat)
        assert problems(load_world(d)), pat


def test_checker_catches_bad_name_and_double_request(tmp_path):
    _copy(tmp_path)
    (tmp_path / "sleep-iac.open.p1.json").rename(tmp_path / "sleep-iac.open.page1.json")
    assert problems(load_world(tmp_path))
    (tmp_path / "sleep-iac.open.page1.json").rename(tmp_path / "sleep-iac.open.p1.json")
    (tmp_path / "copy.json").write_text((tmp_path / "sleep-iac.open.p1.json").read_text())
    assert any("one request" in p for p in problems(load_world(tmp_path)))


def test_checker_catches_a_full_page_without_next(tmp_path):
    _copy(tmp_path)
    f = tmp_path / "sleep-iac.open.p1.json"
    d = json.loads(f.read_text())
    d["body"] = json.dumps([{"number": 1000 + i} for i in range(100)])
    f.write_text(json.dumps(d))
    assert problems(load_world(tmp_path))


# --- the facts of homelab #5076 -------------------------------------------------------------------

def _body(name):
    return json.loads(worlds.load_path(DIR / name).body)


def test_homelab_5076_facts():
    assert _body("homelab.5076.pull.json")["merged_at"] == "2026-12-23T16:09:44Z"
    commits = _body("homelab.5076.commits.p1.json")
    assert [c["sha"] for c in commits] == [
        "bb80e9594f5d1f5c9729b78b94e36c79d6fa67a1",
        "bffe7b66530e03119478b1f07284e0cd9f5525a8",
    ]
    assert any(
        "<!-- agent-summary -->" in (c.get("body") or "")
        and "<!-- agent-event kind=stats ts=2026-12-23T15:53:29Z -->" in (c.get("body") or "")
        for c in _body("homelab.5076.timeline.p1.json")
    )
    runs = _body("homelab.bffe7b66530e03119478b1f07284e0cd9f5525a8.check-runs.p1.json")["check_runs"]
    assert sum(r["conclusion"] == "cancelled" for r in runs) == 1
    assert any(r["conclusion"] == "success" for r in runs)
