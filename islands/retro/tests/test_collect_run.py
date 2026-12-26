"""RETRO-COLLECT-RUN (specs/collect.md) — no world. One case per row of the page's two tables: every input is a cell of
the row or a constant a legend names, and the one call is `main` of the command over a store directory. GitHub, the claim
read, the mirror and the way to wait are what the command is given; nothing here reaches GitHub, a cluster or the bucket."""

import json

import allure
import pytest
from conftest import rule

from retro_island.pipeline import main

pytestmark = rule("RETRO-COLLECT-RUN")

NOW = "2026-12-24T08:00:00Z"
FAILED = "retro pipeline failed: "
DONE = "activity collection persisted through "
URL = "https://github.com/o/r/issues/1"


def event(name, occurred, observed):
    return {"id": f"o/r:1:commented:{name}", "occurred_at": occurred, "observed_at": observed, "repo": "o/r", "item": 1,
            "kind": "commented", "url": URL, "payload": {}}


EVENTS = {
    "old": event("old", "2026-12-18T12:00:00Z", "2026-12-18T12:30:00Z"),
    "new": event("new", "2026-12-22T12:00:00Z", "2026-12-22T12:30:00Z"),
}
ITEM = {"repo": "o/r", "item": 1, "title": "t", "url": URL, "state": "closed", "created_at": "2026-12-18T12:00:00Z",
        "updated_at": "2026-12-19T12:00:00Z", "closed_at": "2026-12-19T12:00:00Z", "labels": [], "is_pr": False}
STATE = {"version": 1, "events": [EVENTS["old"], EVENTS["new"]], "items": {"o/r#1": ITEM},
         "collected_until": "2026-12-24T07:30:00Z", "observed_at": "2026-12-24T07:30:00Z", "repos": ["o/r"],
         "scope_source": "explicit repo scope"}
CHECKPOINTS = {
    "at 21": {"until": "2026-12-21T00:00:00Z", "covered_at": "2026-12-21T05:00:00Z"},
    "at 14": {"until": "2026-12-14T00:00:00Z", "covered_at": "2026-12-16T05:00:00Z"},
    "without covered_at": {"until": "2026-12-14T00:00:00Z"},
}
ERROR = "retro pipeline failed: …"
HEADERS = "world, held, checkpoints, GitHub, now, expected_exit, expected_stdout, expected_since, expected_collected_until, expected_events, expected_error"

ROWS = [
    ("a first run starts a week before the last Monday", "—", "—", "—", "empty", NOW, 0, DONE + NOW, "2026-12-14T00:00:00Z", NOW, "none", "—"),
    ("the next run starts where the last one ended", "—", "S", "—", "empty", NOW, 0, DONE + NOW, "2026-12-24T07:30:00Z", NOW, "old, new", "—"),
    ("what every series published is pruned", "—", "S", "platform at 21", "empty", NOW, 0, DONE + NOW, "2026-12-24T07:30:00Z", NOW, "new", "—"),
    ("a series that is behind keeps its evidence", "—", "S", "platform at 21, feedback-triage at 14", "empty", NOW, 0, DONE + NOW, "2026-12-24T07:30:00Z", NOW, "old, new", "—"),
    ("⚖ a held state without a `collected_until` is never a first run", "—", '{"version": 1}', "—", "empty", NOW, 1, "—", "—", "—", "—", ERROR),
    ("a held state that is not JSON is never a first run", "—", "not json", "—", "empty", NOW, 1, "—", "—", "—", "—", ERROR),
    ("⚖ a checkpoint without a `covered_at` refuses the run", "—", "S", "platform at 21, feedback-triage without covered_at", "empty", NOW, 1, "—", "—", "—", "—", ERROR),
    ("a GitHub that gives no answer fails the run", "—", "S", "platform at 21", "no answer", NOW, 1, "—", "2026-12-24T07:30:00Z", "—", "—", ERROR),
    ("a run never moves the state backwards", "—", "S", "—", "empty", "2026-12-24T07:00:00Z", 1, "—", "—", "—", "—", ERROR),
]


def lay_out(root, held, checkpoints):
    root.mkdir(parents=True)
    if held != "—":
        (root / "activity.json").write_text(json.dumps(STATE) if held == "S" else held, encoding="utf-8")
    if checkpoints != "—":
        for part in checkpoints.split(", "):
            series, what = part.split(" ", 1)
            (root / series).mkdir()
            (root / series / "checkpoint.json").write_text(json.dumps(CHECKPOINTS[what]), encoding="utf-8")


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def no_claims():
    raise AssertionError("the claims are read")


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_collect_run(tmp_path, capsys, world, held, checkpoints, GitHub, now, expected_exit, expected_stdout, expected_since, expected_collected_until, expected_events, expected_error):
    allure.dynamic.parameter("world", world)
    root = tmp_path / "store"
    lay_out(root, held, checkpoints)
    before = snapshot(root)
    asked, waits = [], []

    def get(path, query):
        asked.append((path, query))
        return (None, None) if GitHub == "no answer" else (200, "[]")

    code = main(["collect", "--repo", "o/r", "--store", str(root), "--now", now], get, claims=no_claims, mirror=tmp_path / "no-mirror", wait=waits.append)
    out, err = capsys.readouterr()

    assert code == expected_exit
    assert out == ("" if expected_stdout == "—" else expected_stdout + "\n")
    since = [query["since"] for _, query in asked if "since" in query]
    assert (since[0] if asked else "—") == expected_since
    lines = err.splitlines()
    if expected_error == "—":
        assert not [ln for ln in lines if ln.startswith(FAILED)]
    else:
        assert lines[-1].startswith(FAILED) and len(lines[-1]) > len(FAILED)
    after = snapshot(root)
    if expected_events == "—":
        assert expected_collected_until == "—"
        assert after == before
        return
    assert {k for k in after if after[k] != before.get(k)} == {"activity.json"}
    state = json.loads(after["activity.json"])
    assert state["collected_until"] == expected_collected_until
    assert state["observed_at"] == now
    wanted = [] if expected_events == "none" else [EVENTS[name] for name in expected_events.split(", ")]
    assert sorted(state["events"], key=lambda e: e["id"]) == sorted(wanted, key=lambda e: e["id"])


SCOPE_HEADERS = "world, repo_arg, mirror, claims, expected_repos, expected_scope_source, expected_claims_read"
LIVE = "live claims over committed mirror"
MIRROR = "committed mirror (live claim read unavailable)"

SCOPE_ROWS = [
    ("a claim replaces the mirror's stack of its name, and a stack without a claim stays", "—", "—", "a: x, y; b: z", "a: x, w", "teststuffstash/w, teststuffstash/x, teststuffstash/z", LIVE, "yes"),
    ("a claim the mirror does not know is in scope", "—", "—", "a: x", "a: x; c: v", "teststuffstash/v, teststuffstash/x", LIVE, "yes"),
    ("⚖ a claim read that fails leaves the mirror", "—", "—", "a: x; b: z", "the read fails", "teststuffstash/x, teststuffstash/z", MIRROR, "yes"),
    ("a claim answer that is not JSON leaves the mirror", "—", "—", "a: x; b: z", "not json", "teststuffstash/x, teststuffstash/z", MIRROR, "yes"),
    ("⚖ one claim without repos makes the read unavailable", "—", "—", "a: x; b: z", "a: w; b without repos", "teststuffstash/x, teststuffstash/z", MIRROR, "yes"),
    ("a repo two stacks name is read once, and a name with an owner keeps it", "—", "—", "a: x, o/y; b: x", "the read fails", "o/y, teststuffstash/x", MIRROR, "yes"),
    ("an explicit scope reads no claims", "—", "o/r", "a: x", "a: x", "o/r", "explicit repo scope", "no"),
]


def stacks(cell):
    """[(name, repos | None)] of a `mirror` or `claims` cell; None = `without repos`."""
    out = []
    for part in cell.split("; "):
        if part.endswith(" without repos"):
            out.append((part.removesuffix(" without repos"), None))
        else:
            name, repos = part.split(": ", 1)
            out.append((name, repos.split(", ")))
    return out


def claim_answer(cell):
    if cell == "the read fails":
        return 1, ""
    if cell == "not json":
        return 0, cell
    items = [{"metadata": {"name": name}, "spec": {} if repos is None else {"repos": [{"name": r} for r in repos]}}
             for name, repos in stacks(cell)]
    return 0, json.dumps({"items": items})


@pytest.mark.parametrize(SCOPE_HEADERS, [pytest.param(*row[1:], id=row[0]) for row in SCOPE_ROWS])
def test_collect_scope(tmp_path, capsys, world, repo_arg, mirror, claims, expected_repos, expected_scope_source, expected_claims_read):
    allure.dynamic.parameter("world", world)
    root = tmp_path / "store"
    root.mkdir()
    committed = tmp_path / "stacks.json"
    committed.write_text(json.dumps({"stacks": [{"name": name, "repos": repos} for name, repos in stacks(mirror)]}), encoding="utf-8")
    asked, reads = [], []

    def get(path, query):
        asked.append((path, query))
        return 200, "[]"

    def read_claims():
        reads.append(True)
        return claim_answer(claims)

    argv = ["collect", "--store", str(root), "--now", NOW] + ([] if repo_arg == "—" else ["--repo", repo_arg])
    code = main(argv, get, claims=read_claims, mirror=committed, wait=lambda seconds: None)
    capsys.readouterr()

    assert code == 0
    state = json.loads((root / "activity.json").read_text(encoding="utf-8"))
    repos = expected_repos.split(", ")
    assert state["repos"] == repos
    assert [path for path, query in asked if "since" in query] == [f"/repos/{r}/issues" for r in repos]
    assert {path for path, _ in asked} == {f"/repos/{r}/issues" for r in repos}
    assert state["scope_source"] == expected_scope_source
    assert len(reads) == (1 if expected_claims_read == "yes" else 0)
