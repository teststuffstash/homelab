"""The recorded worlds and their recorder (goal #3490 pins 1, 2): unlabelled — they prove no row."""

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

from .world import ISLAND, WORLDS, UnrecordedCall, World, parse_provenance

RECORDER = ISLAND / "scripts" / "record_world.py"
RECORDED = ["pr-handoff", "pr-board", "pr-merges", "goal-checkpoint", "issue-board"]
REPO = "teststuffstash/homelab"

# GitHub's token formats (classic/OAuth/user-to-server/server-to-server/refresh `gh[opsur]_`, fine-grained
# `github_pat_`) and an Authorization header carrying a credential.
TOKEN = re.compile(r"\bgh[opsur]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}")
AUTH_HEADER = re.compile(r"""(?i)["']?\bauthorization["']?\s*[:=]\s*["']?(?:bearer|token|basic)\s+[A-Za-z0-9+/=._-]{8,}""")


def leaks(text: str) -> list[str]:
    return [m.group(0)[:16] + "…" for m in (*TOKEN.finditer(text), *AUTH_HEADER.finditer(text))]


def world_files() -> list[Path]:
    return sorted(p for p in WORLDS.rglob("*") if p.is_file())


def test_no_world_file_holds_a_token_or_an_authorization_header():
    assert world_files(), "no file under specs/worlds/ — the scan below would pass on nothing"
    found = {str(p.relative_to(WORLDS)): leaks(p.read_text("utf-8", errors="replace")) for p in world_files()}
    assert not {k: v for k, v in found.items() if v}


@pytest.mark.parametrize(
    "text",
    [
        "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8",
        '{"token":"ghs_' + "x" * 36 + '"}',
        "github_pat_" + "11ABCDEFG0" * 6,
        'Authorization: Bearer abcdefgh12345678',
        '{"authorization": "token 0123456789abcdef"}',
    ],
)
def test_the_token_scan_catches_a_planted_credential(text):
    assert leaks(text)  # the control: the scan above can fail


def _private_world(tmp_path: Path, private: bool) -> World:
    w = tmp_path / "visibility"
    w.mkdir()
    # hand-written: the two fields of GET /repos/{owner}/{repo} the recorder reads
    (w / "api.repo.json").write_text(json.dumps({"full_name": REPO, "private": private, "visibility": "private" if private else "public"}))
    (w / "provenance.yaml").write_text(f'reads:\n  - argv: ["api", "repos/{REPO}"]\n    file: "api.repo.json"\nwrites:\n')
    return World("visibility", root=tmp_path)


def test_recorder_refuses_a_private_repo_before_any_other_read(tmp_path):
    out = tmp_path / "out"
    run = _private_world(tmp_path, private=True).run([sys.executable, str(RECORDER), "pr-handoff", "3344", "--out", str(out)])
    assert run.rc != 0 and "is private" in run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"]]
    assert not out.exists()


def test_recorder_goes_past_the_visibility_read_for_a_public_repo(tmp_path):
    # the control: with `private: false` the recorder issues its next read, which this world does not hold
    with pytest.raises(UnrecordedCall, match="gh pr view 3344"):
        _private_world(tmp_path, private=False).run([sys.executable, str(RECORDER), "pr-handoff", "3344", "--out", str(tmp_path / "out")])


@pytest.mark.parametrize("world", RECORDED)
def test_provenance_names_every_answer_file(world):
    d = WORLDS / world
    prov = parse_provenance((d / "provenance.yaml").read_text("utf-8"))
    assert prov["repo"] == REPO and prov["visibility"] == "public" and prov["world"] == world
    assert re.fullmatch(r"[0-9a-f]{40}", prov["recorder_commit"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", prov["recorded_at"]) and prov["items"]
    listed = {r["file"] for r in prov["reads"]}
    on_disk = {p.name for p in d.iterdir() if p.is_file() and p.name != "provenance.yaml"}
    assert listed == on_disk
    for read in prov["reads"]:
        json.loads((d / read["file"]).read_bytes())  # every recorded answer is the JSON gh printed
    for read in prov["reads"]:  # a read added after the whole recording carries its own time and recorder commit
        if "recorded_at" in read:
            assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", read["recorded_at"]) and re.fullmatch(r"[0-9a-f]{40}", read["recorder_commit"])
    declared = {f"{w['op']}.{s}.json" for w in prov["writes"] for s in w.get("statuses", []) if s != "204"}  # 204: no content, no file
    if prov["writes"]:
        assert re.fullmatch(r"[0-9a-f]{40}", prov["rest_description"]["commit"])
        assert {p.name for p in (d / "schemas").iterdir()} == declared
        assert {p.name for p in (d / "writes").iterdir()} == declared
    else:  # a world that declares no write has no description, no schemas/ and no writes/
        assert "rest_description" not in prov and not (d / "schemas").exists() and not (d / "writes").exists()


def _answer(world: str, file: str):
    return json.loads((WORLDS / world / file).read_text("utf-8"))


def _reads(world: str, pattern: str) -> list[str]:
    prov = parse_provenance((WORLDS / world / "provenance.yaml").read_text("utf-8"))
    return [r["file"] for r in prov["reads"] if re.fullmatch(pattern, r["file"])]


def test_every_list_a_first_leg_row_varies_holds_a_recorded_element():
    view = _answer("pr-handoff", _reads("pr-handoff", r"pr-view-\d+\.state,labels,reviews,commits\.json")[0])
    for key in ("labels", "reviews", "commits"):
        assert view[key], f"pr-handoff view: {key} is empty"
    assert _answer("pr-handoff", _reads("pr-handoff", r"api\.issues\.\d+\.labels\.json")[0])

    board = _answer("pr-board", "pr-list.json")
    assert len(board) >= 2, "pr-board's snapshot holds fewer than two pull requests"
    for key in ("labels", "reviews", "latestReviews"):
        assert any(pr[key] for pr in board), f"pr-board snapshot: no PR has a recorded {key} element"
    assert all(_answer("pr-board", f)["commits"] for f in _reads("pr-board", r"pr-view-\d+\.commits(,reviews)?\.json"))
    assert any(_answer("pr-board", f)["reviews"] for f in _reads("pr-board", r"pr-view-\d+\.commits,reviews\.json"))
    runs = _reads("pr-board", r"api\.commits\.[0-9a-f]{40}\.check-runs@per_page=100\.json")
    assert runs and any(_answer("pr-board", f)["check_runs"] for f in runs)



def _recorder_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("record_world", RECORDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_recorder_fetches_the_board_snapshot_once_and_records_that_fetch(tmp_path):
    rw = _recorder_module()
    oid = "a" * 40
    plan = rw.plan_pr_board(["7"])
    snapshot_argv = plan.reads[0].argv
    w = tmp_path / "board-src"
    w.mkdir()
    reads = [(["api", f"repos/{REPO}"], {"private": False, "visibility": "public"}),
             (snapshot_argv, [{"number": 7, "headRefOid": oid}, {"number": 8, "headRefOid": "b" * 40}])]
    reads += [(argv, {"commits": [], "check_runs": [], "statuses": []}) for argv in rw.board_per_pr("7", oid)]
    lines = ["reads:"]
    for i, (argv, body) in enumerate(reads):
        (w / f"r{i}.json").write_text(json.dumps(body))
        lines += [f"  - argv: {json.dumps(argv)}", f'    file: "r{i}.json"']
    (w / "provenance.yaml").write_text("\n".join([*lines, "writes:"]) + "\n")
    # a hand-written description holding only the board's write operations (no download in the suite)
    ok = {"content": {"application/json": {"schema": {"type": "object"}}}}
    desc = {"paths": {f"/{x.op}": {"post": {"operationId": x.operation_id, "responses": dict.fromkeys(x.statuses, ok)}} for x in plan.writes},
            "components": {"schemas": {}, "responses": {}}}
    (tmp_path / "desc.json").write_text(json.dumps(desc))

    out = tmp_path / "out"
    run = World("board-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "7", "--out", str(out),
                                                "--rest-description", "c" * 40, "--description-file", str(tmp_path / "desc.json")])
    assert run.rc == 0, run.stderr
    assert sum(1 for a in run.argvs if a[:2] == ["pr", "list"]) == 1  # one snapshot fetch per recording
    assert (out / "pr-board" / "pr-list.json").read_bytes() == (w / "r1.json").read_bytes()
    assert (out / "pr-board" / f"api.commits.{oid}.status.json").is_file()  # per-PR reads follow that snapshot's head
    assert len(run.argvs) == len(reads)  # every read once, nothing else


def _issue_board_src(tmp_path: Path, issues: list[dict]) -> World:
    rw = _recorder_module()
    plan = rw.plan_issue_board(["7"])
    src = tmp_path / "ib-src"
    src.mkdir()
    reads = [(["api", f"repos/{REPO}"], {"private": False, "visibility": "public"})]
    reads += [(r.argv, issues if r.argv[:2] == ["issue", "list"] else []) for r in plan.reads]
    lines = ["reads:"]
    for i, (argv, body) in enumerate(reads):
        (src / f"r{i}.json").write_text(json.dumps(body))
        lines += [f"  - argv: {json.dumps(argv)}", f'    file: "r{i}.json"']
    (src / "provenance.yaml").write_text("\n".join([*lines, "writes:"]) + "\n")
    return World("ib-src", root=tmp_path)


def test_issue_board_plan_is_the_two_lists_and_each_named_issues_comments_and_events_and_no_write():
    plan = _recorder_module().plan_issue_board(["3448", "3461"])
    assert plan.writes == []
    assert [r.file for r in plan.reads] == [
        "issue-list.json", "pr-list.json",
        "api.issues.3448.comments@per_page=100.json", "api.issues.3448.events@per_page=100.json",
        "api.issues.3461.comments@per_page=100.json", "api.issues.3461.events@per_page=100.json",
    ]
    assert plan.reads[0].argv[:8] == ["issue", "list", "--repo", REPO, "--state", "open", "--limit", "200"]
    assert plan.reads[1].argv[:8] == ["pr", "list", "--repo", REPO, "--state", "open", "--limit", "100"]


def test_issue_board_records_each_read_once(tmp_path):
    out = tmp_path / "out"
    run = _issue_board_src(tmp_path, [{"number": 1}]).run([sys.executable, str(RECORDER), "issue-board", "7", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert len(run.argvs) == 1 + 4  # visibility, two lists, comments and events of #7
    prov = parse_provenance((out / "issue-board" / "provenance.yaml").read_text("utf-8"))
    assert prov["writes"] == [] and "rest_description" not in prov
    assert not (out / "issue-board" / "schemas").exists()


def test_issue_board_fails_when_the_issue_list_answers_200_entries(tmp_path):
    out = tmp_path / "out"
    run = _issue_board_src(tmp_path, [{"number": n} for n in range(200)]).run([sys.executable, str(RECORDER), "issue-board", "7", "--out", str(out)])
    assert run.rc != 0 and "200" in run.stderr
    assert not (out / "issue-board").exists()


def test_add_pull_commits_issues_the_visibility_read_then_one_read_per_item(tmp_path):
    rw = _recorder_module()
    src = tmp_path / "add-src"
    src.mkdir()
    reads = [(["api", f"repos/{REPO}"], {"private": False, "visibility": "public"}),
             (rw.pull_commits_read("7"), [{"sha": "a" * 40, "parents": [{"sha": "b" * 40}]}]),
             (rw.pull_commits_read("8"), [{"sha": "c" * 40, "parents": []}])]
    lines = ["reads:"]
    for i, (argv, body) in enumerate(reads):
        (src / f"r{i}.json").write_text(json.dumps(body))
        lines += [f"  - argv: {json.dumps(argv)}", f'    file: "r{i}.json"']
    (src / "provenance.yaml").write_text("\n".join([*lines, "writes:"]) + "\n")
    out = tmp_path / "out"
    recorded = out / "pr-merges"
    recorded.mkdir(parents=True)
    (recorded / "pr-view-7.commits.json").write_text("{}")
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        'world: "pr-merges"\nitems: [7, 8]\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["pr", "view", "7", "--repo", "{REPO}", "--json", "commits"]\n    file: "pr-view-7.commits.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "provenance.yaml").write_text(head)
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-merges", "--add", "pull-commits", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.pull_commits_read("7"), rw.pull_commits_read("8")]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0])  # no existing line changes or moves
    assert text.endswith("writes:\n")
    prov = parse_provenance(text)
    added = prov["reads"][1:]
    assert [r["file"] for r in added] == ["api.pulls.7.commits@per_page=100.json", "api.pulls.8.commits@per_page=100.json"]
    assert all(re.fullmatch(r"[0-9a-f]{40}(-dirty)?", r["recorder_commit"]) and "recorded_at" in r and r["auth"] == "token" for r in added)
    assert (recorded / added[0]["file"]).read_bytes() == (src / "r1.json").read_bytes()
    assert prov["recorded_at"] == "2026-11-19T22:18:15Z" and prov["recorder_commit"] == "d" * 40


def test_add_pull_commits_refuses_a_private_repo_after_the_visibility_read_alone(tmp_path):
    out = tmp_path / "out"
    (out / "pr-merges").mkdir(parents=True)
    (out / "pr-merges" / "provenance.yaml").write_text('world: "pr-merges"\nitems: [7]\nreads:\nwrites:\n')
    run = _private_world(tmp_path, private=True).run([sys.executable, str(RECORDER), "pr-merges", "--add", "pull-commits", "--out", str(out)])
    assert run.rc != 0 and "is private" in run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"]]


def test_the_recorded_pr_merges_world_holds_hand_titled_two_parent_merges():
    view = _answer("pr-merges", "pr-view-3615.commits.json")["commits"]
    listed = {e["sha"]: e for e in _answer("pr-merges", "api.pulls.3615.commits@per_page=100.json")}
    assert all(c["oid"] in listed for c in view)  # (a) every view commit has an element
    shapes = ("Merge branch ", "Merge remote-tracking branch ", "Merge pull request ")
    assert [c for c in view if len(listed[c["oid"]]["parents"]) >= 2 and not c["messageHeadline"].startswith(shapes)]  # (b)


def test_add_pull_commits_failing_second_read_leaves_the_world_byte_identical(tmp_path, monkeypatch):
    import argparse

    rw = _recorder_module()
    out = tmp_path / "out"
    recorded = out / "pr-merges"
    recorded.mkdir(parents=True)
    (recorded / "pr-view-7.commits.json").write_text("{}")
    (recorded / "provenance.yaml").write_text(
        'world: "pr-merges"\nitems: [7, 8, 9]\nreads:\n'
        f'  - argv: ["pr", "view", "7", "--repo", "{REPO}", "--json", "commits"]\n    file: "pr-view-7.commits.json"\n    auth: "token"\nwrites:\n'
    )
    before = {p.name: p.read_bytes() for p in recorded.iterdir()}
    monkeypatch.setattr(rw, "refuse_private", lambda repo: "public")
    monkeypatch.setattr(rw, "recorder_commit", lambda: "d" * 40)
    calls = []

    def perform(read):
        calls.append(read.argv)
        if len(calls) == 2:
            raise SystemExit("record_world: read failed")
        return b"[]"

    monkeypatch.setattr(rw, "perform", perform)
    args = argparse.Namespace(prs=[], world="pr-merges", out=str(out), add="pull-commits")
    with pytest.raises(SystemExit, match="read failed"):
        rw.add_pull_commits(args)
    assert len(calls) == 2
    assert {p.name: p.read_bytes() for p in recorded.iterdir()} == before


def _add_src(tmp_path, rw, reads, items):
    """A fake `gh` world holding the visibility read and the given (argv, body) reads, and a recorded pr-board to add to."""
    src = tmp_path / "add-src"
    src.mkdir()
    lines = ["reads:", f"  - argv: {json.dumps(['api', f'repos/{REPO}'])}", '    file: "r0.json"']
    (src / "r0.json").write_text(json.dumps({"private": False, "visibility": "public"}))
    for i, (argv, body) in enumerate(reads, 1):
        (src / f"r{i}.json").write_text(json.dumps(body))
        lines += [f"  - argv: {json.dumps(argv)}", f'    file: "r{i}.json"']
    (src / "provenance.yaml").write_text("\n".join([*lines, "writes:"]) + "\n")
    recorded = tmp_path / "out" / "pr-board"
    recorded.mkdir(parents=True)
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        f'world: "pr-board"\nitems: {json.dumps(items)}\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["pr", "list", "--repo", "{REPO}"]\n    file: "pr-list.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "pr-list.json").write_text("[]")
    (recorded / "provenance.yaml").write_text(head)
    return recorded, head, src


def test_add_branch_rules_issues_the_visibility_read_then_the_one_rules_read(tmp_path):
    rw = _recorder_module()
    recorded, head, src = _add_src(tmp_path, rw, [(rw.branch_rules_read(), [{"type": "deletion"}])], [7])
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "branch-rules", "--out", str(tmp_path / "out")])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], ["api", f"repos/{REPO}/rules/branches/master"]]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")
    [added] = parse_provenance(text)["reads"][1:]
    assert added["file"] == "api.rules.branches.master.json" and "recorded_at" in added and added["auth"] == "token"
    assert re.fullmatch(r"[0-9a-f]{40}(-dirty)?", added["recorder_commit"])
    assert (recorded / added["file"]).read_bytes() == (src / "r1.json").read_bytes()


def test_add_issue_comments_issues_the_visibility_read_then_one_read_per_item(tmp_path):
    rw = _recorder_module()
    reads = [(rw.issue_comments_read("7"), []), (rw.issue_comments_read("8"), [{"id": 1}])]
    recorded, head, src = _add_src(tmp_path, rw, reads, [7, 8])
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "issue-comments", "--out", str(tmp_path / "out")])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], *(argv for argv, _ in reads)]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")
    added = parse_provenance(text)["reads"][1:]
    assert [r["file"] for r in added] == ["api.issues.7.comments@per_page=100.json", "api.issues.8.comments@per_page=100.json"]
    assert all("recorded_at" in r and re.fullmatch(r"[0-9a-f]{40}(-dirty)?", r["recorder_commit"]) for r in added)
    assert (recorded / added[1]["file"]).read_bytes() == (src / "r2.json").read_bytes()


def test_add_writes_performs_no_read_and_declares_and_extracts_what_the_world_lacks(tmp_path):
    rw = _recorder_module()
    recorded = tmp_path / "out" / "pr-board"
    (recorded / "schemas").mkdir(parents=True)
    commit = "c" * 40
    head = (
        'world: "pr-board"\nitems: [7]\n'
        f'rest_description: {{"repo": "github/rest-api-description", "commit": "{commit}", "file": "x.json"}}\n'
        'reads:\nwrites:\n  - op: "add-labels"\n    method: "POST"\n    path: "p"\n    operation_id: "issues/add-labels"\n    statuses: ["200"]\n'
    )
    (recorded / "provenance.yaml").write_text(head)
    ok = {"content": {"application/json": {"schema": {"type": "object"}}}}
    paths = {"/c": {"post": {"operationId": "issues/create-comment", "responses": {"201": ok, "403": ok}}}, "/u": {"patch": {"operationId": "issues/update-comment", "responses": {"200": ok}}},
             "/d": {"put": {"operationId": "pulls/dismiss-review", "responses": {"200": ok, "422": ok}}},
             "/x": {"delete": {"operationId": "issues/delete-comment", "responses": {"204": {"description": "no content"}}}}}
    desc = {"paths": paths, "components": {"schemas": {}, "responses": {}}}
    (tmp_path / "desc.json").write_text(json.dumps(desc))
    import argparse

    args = argparse.Namespace(prs=[], world="pr-board", out=str(tmp_path / "out"), add="writes", description_file=str(tmp_path / "desc.json"))
    assert rw.add_writes(args) == 0  # no gh is on this process's PATH to call: a read would fail
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head)  # nothing existing changes or moves
    ops = [w["op"] for w in parse_provenance(text)["writes"]]
    assert ops == ["add-labels", "create-comment", "pr-merge-auto", "update-comment", "delete-comment", "dismiss-review"]
    assert sorted(p.name for p in (recorded / "schemas").iterdir()) == ["create-comment.201.json", "create-comment.403.json", "dismiss-review.200.json", "dismiss-review.422.json", "update-comment.200.json"]
    assert commit in json.loads((recorded / "schemas" / "create-comment.201.json").read_text())["$comment"]
    with pytest.raises(SystemExit, match="already declares"):  # a second run adds nothing
        rw.add_writes(args)


@pytest.mark.parametrize("world", ["goal-checkpoint", "pr-board"])
def test_the_recorder_declares_delete_comment_as_the_world_does_and_extracts_no_schema_for_its_204(world):
    rw = _recorder_module()
    plan = rw.PLANS[world](["7", "8"])
    declared = next(w for w in parse_provenance((WORLDS / world / "provenance.yaml").read_text("utf-8"))["writes"] if w["op"] == "delete-comment")
    for writes in (plan.writes, rw.ADDED_WRITES[world]):  # a full re-record and `--add writes`
        write = next(w for w in writes if w.op == "delete-comment")
        assert parse_provenance("\n".join(["writes:", *rw.write_lines(write)]))["writes"] == [declared]
        assert rw.schema_statuses(write) == []


def test_a_full_record_declares_delete_comment_and_writes_no_schema_for_it(tmp_path):
    rw = _recorder_module()
    plan = rw.plan_goal_checkpoint(["7", "8"])
    src = tmp_path / "gc-src"
    src.mkdir()
    reads = [(["api", f"repos/{REPO}"], {"private": False, "visibility": "public"})] + [(r.argv, []) for r in plan.reads]
    lines = ["reads:"]
    for i, (argv, body) in enumerate(reads):
        (src / f"r{i}.json").write_text(json.dumps(body))
        lines += [f"  - argv: {json.dumps(argv)}", f'    file: "r{i}.json"']
    (src / "provenance.yaml").write_text("\n".join([*lines, "writes:"]) + "\n")
    ok = {"content": {"application/json": {"schema": {"type": "object"}}}}
    paths = {"/c": {"post": {"operationId": "issues/create-comment", "responses": {"201": ok, "403": ok}}},
             "/x": {"delete": {"operationId": "issues/delete-comment", "responses": {"204": {"description": "no content"}}}}}
    (tmp_path / "desc.json").write_text(json.dumps({"paths": paths, "components": {"schemas": {}, "responses": {}}}))

    out = tmp_path / "out"
    run = World("gc-src", root=tmp_path).run([sys.executable, str(RECORDER), "goal-checkpoint", "7", "8", "--out", str(out),
                                             "--rest-description", "c" * 40, "--description-file", str(tmp_path / "desc.json")])
    assert run.rc == 0, run.stderr
    recorded = out / "goal-checkpoint"
    assert [w["op"] for w in parse_provenance((recorded / "provenance.yaml").read_text("utf-8"))["writes"]] == ["create-comment", "delete-comment"]
    assert sorted(p.name for p in (recorded / "schemas").iterdir()) == ["create-comment.201.json", "create-comment.403.json"]


def test_add_base_ci_issues_the_visibility_read_then_the_one_base_read(tmp_path):
    rw = _recorder_module()
    src = tmp_path / "add-src"
    src.mkdir()
    (src / "r0.json").write_text(json.dumps({"private": False, "visibility": "public"}))
    (src / "r1.json").write_text(json.dumps({"total_count": 1, "check_runs": [{"name": "ci"}]}))
    (src / "provenance.yaml").write_text(
        "\n".join(["reads:", f"  - argv: {json.dumps(['api', f'repos/{REPO}'])}", '    file: "r0.json"',
                   f"  - argv: {json.dumps(rw.base_ci_read())}", '    file: "r1.json"', "writes:"]) + "\n"
    )
    out = tmp_path / "out"
    recorded = out / "pr-board"
    recorded.mkdir(parents=True)
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        'world: "pr-board"\nitems: [7]\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["pr", "list", "--repo", "{REPO}"]\n    file: "pr-list.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "pr-list.json").write_text("[]")
    (recorded / "provenance.yaml").write_text(head)
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "base-ci", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.base_ci_read()]  # the visibility read, then the one read; nothing recorded is read again
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")  # no existing line changes or moves
    [added] = parse_provenance(text)["reads"][1:]
    assert added["file"] == "api.commits.heads.master.check-runs@per_page=100.json"
    assert re.fullmatch(r"[0-9a-f]{40}(-dirty)?", added["recorder_commit"]) and "recorded_at" in added and added["auth"] == "token"
    assert (recorded / added["file"]).read_bytes() == (src / "r1.json").read_bytes()


def _issue_reads_world(tmp_path, dependency_answer):
    rw = _recorder_module()
    src = tmp_path / "add-src"
    src.mkdir()
    (src / "r0.json").write_text(json.dumps({"private": False, "visibility": "public"}))
    (src / "r1.json").write_text(json.dumps({"number": 7, "parent_issue_url": None, "issue_dependencies_summary": {"blocked_by": 0, "total_blocked_by": 1}}))
    (src / "r2.json").write_text(json.dumps(dependency_answer))
    a, b = rw.issue_reads("7")
    (src / "provenance.yaml").write_text(
        "\n".join(["reads:", f"  - argv: {json.dumps(['api', f'repos/{REPO}'])}", '    file: "r0.json"',
                   f"  - argv: {json.dumps(a)}", '    file: "r1.json"', f"  - argv: {json.dumps(b)}", '    file: "r2.json"', "writes:"]) + "\n"
    )
    out = tmp_path / "out"
    recorded = out / "issue-board"
    recorded.mkdir(parents=True)
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        'world: "issue-board"\nitems: [7]\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["issue", "list", "--repo", "{REPO}"]\n    file: "issue-list.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "issue-list.json").write_text("[]")
    (recorded / "provenance.yaml").write_text(head)
    return rw, src, out, recorded, head


def test_add_issue_reads_issues_the_visibility_read_then_two_reads_per_issue(tmp_path):
    rw, src, out, recorded, head = _issue_reads_world(tmp_path, [{"number": 6, "state": "closed", "issue_dependencies_summary": {"blocked_by": 0}}])
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "issue-board", "--add", "issue-reads", "7", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], *rw.issue_reads("7")]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")  # no existing line changes or moves
    added = parse_provenance(text)["reads"][1:]
    assert [r["file"] for r in added] == ["api.issues.7.json", "api.issues.7.dependencies.blocked_by@per_page=100.json"]
    assert all(re.fullmatch(r"[0-9a-f]{40}(-dirty)?", r["recorder_commit"]) and "recorded_at" in r and r["auth"] == "token" for r in added)
    assert (recorded / added[0]["file"]).read_bytes() == (src / "r1.json").read_bytes()
    assert (recorded / added[1]["file"]).read_bytes() == (src / "r2.json").read_bytes()


def test_add_issue_reads_fails_writing_nothing_when_a_dependency_read_answers_an_empty_list(tmp_path):
    _rw, _src, out, recorded, head = _issue_reads_world(tmp_path, [])
    before = {p.name: p.read_bytes() for p in recorded.iterdir()}
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "issue-board", "--add", "issue-reads", "7", "--out", str(out)])
    assert run.rc != 0 and "empty list" in run.stderr
    assert {p.name: p.read_bytes() for p in recorded.iterdir()} == before


def test_add_source_issue_issues_the_visibility_read_then_the_issue_read_alone(tmp_path):
    rw, src, out, recorded, head = _issue_reads_world(tmp_path, [])
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "issue-board", "--add", "source-issue", "7", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.issue_reads("7")[0]]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")  # no existing line changes or moves
    [added] = parse_provenance(text)["reads"][1:]
    assert added["file"] == "api.issues.7.json"
    assert re.fullmatch(r"[0-9a-f]{40}(-dirty)?", added["recorder_commit"]) and "recorded_at" in added and added["auth"] == "token"
    assert (recorded / added["file"]).read_bytes() == (src / "r1.json").read_bytes()


def test_add_source_issue_names_an_issue_and_refuses_one_already_recorded(tmp_path):
    _rw, _src, out, recorded, _head = _issue_reads_world(tmp_path, [])
    world = World("add-src", root=tmp_path)
    none = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-issue", "--out", str(out)])
    assert none.rc != 0 and "names the issues" in none.stderr and none.argvs == []
    assert world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-issue", "7", "--out", str(out)]).rc == 0
    before = {p.name: p.read_bytes() for p in recorded.iterdir()}
    again = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-issue", "7", "--out", str(out)])
    assert again.rc != 0 and "already holds api.issues.7.json" in again.stderr
    assert {p.name: p.read_bytes() for p in recorded.iterdir()} == before


def _with_comments_read(rw, src):
    """The fake gh of `_issue_reads_world` also answers the comments read of #7 (with r1.json's bytes)."""
    text = (src / "provenance.yaml").read_text().replace("writes:", f"  - argv: {json.dumps(rw.issue_comments_read('7'))}\n    file: \"r1.json\"\nwrites:")
    (src / "provenance.yaml").write_text(text)


def test_add_source_comments_issues_the_visibility_read_then_the_comments_read_alone(tmp_path):
    rw, src, out, recorded, head = _issue_reads_world(tmp_path, [])
    _with_comments_read(rw, src)
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "issue-board", "--add", "source-comments", "7", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.issue_comments_read("7")]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")  # no existing line changes or moves
    [added] = parse_provenance(text)["reads"][1:]
    assert added["file"] == "api.issues.7.comments@per_page=100.json"
    assert re.fullmatch(r"[0-9a-f]{40}(-dirty)?", added["recorder_commit"]) and "recorded_at" in added and added["auth"] == "token"
    assert (recorded / added["file"]).read_bytes() == (src / "r1.json").read_bytes()


def test_add_source_comments_names_an_issue_and_refuses_one_already_recorded(tmp_path):
    rw, src, out, recorded, _head = _issue_reads_world(tmp_path, [])
    _with_comments_read(rw, src)
    world = World("add-src", root=tmp_path)
    none = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-comments", "--out", str(out)])
    assert none.rc != 0 and "names the issues" in none.stderr and none.argvs == []
    assert world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-comments", "7", "--out", str(out)]).rc == 0
    before = {p.name: p.read_bytes() for p in recorded.iterdir()}
    again = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "source-comments", "7", "--out", str(out)])
    assert again.rc != 0 and "already holds api.issues.7.comments@per_page=100.json" in again.stderr
    assert {p.name: p.read_bytes() for p in recorded.iterdir()} == before


def _with_files_pages(rw, src, sizes):
    """The fake gh of `_issue_reads_world` also answers the files read of #7, one page per size (`p<k>.json`)."""
    text = (src / "provenance.yaml").read_text()
    for k, size in enumerate(sizes, 1):
        (src / f"p{k}.json").write_text(json.dumps([{"filename": f"f{k}-{i}", "sha": "a" * 40, "status": "modified"} for i in range(size)]))
        text = text.replace("writes:", f"  - argv: {json.dumps(rw.pull_files_read('7', k))}\n    file: \"p{k}.json\"\nwrites:")
    (src / "provenance.yaml").write_text(text)


def test_add_pull_files_reads_page_by_page_until_a_page_holds_fewer_than_100_entries(tmp_path):
    rw, src, out, recorded, head = _issue_reads_world(tmp_path, [])
    _with_files_pages(rw, src, [100, 100, 86])
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "issue-board", "--add", "pull-files", "7", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], *[rw.pull_files_read("7", k) for k in (1, 2, 3)]]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")  # no existing line changes or moves
    added = parse_provenance(text)["reads"][1:]
    assert [a["file"] for a in added] == [f"api.pulls.7.files@per_page=100&page={k}.json" for k in (1, 2, 3)]
    assert all(re.fullmatch(r"[0-9a-f]{40}(-dirty)?", a["recorder_commit"]) and "recorded_at" in a and a["auth"] == "token" for a in added)
    assert [len(json.loads((recorded / a["file"]).read_text())) for a in added] == [100, 100, 86]


def test_add_pull_files_names_a_pull_request_and_refuses_one_already_recorded(tmp_path):
    rw, src, out, recorded, _head = _issue_reads_world(tmp_path, [])
    _with_files_pages(rw, src, [3])
    world = World("add-src", root=tmp_path)
    none = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "pull-files", "--out", str(out)])
    assert none.rc != 0 and "names the pull requests" in none.stderr and none.argvs == []
    assert world.run([sys.executable, str(RECORDER), "issue-board", "--add", "pull-files", "7", "--out", str(out)]).rc == 0
    before = {p.name: p.read_bytes() for p in recorded.iterdir()}
    again = world.run([sys.executable, str(RECORDER), "issue-board", "--add", "pull-files", "7", "--out", str(out)])
    assert again.rc != 0 and "already holds api.pulls.7.files@per_page=100&page=1.json" in again.stderr
    assert {p.name: p.read_bytes() for p in recorded.iterdir()} == before


def test_a_graphql_read_is_named_by_a_key_of_its_arguments():
    rw = _recorder_module()
    a, b = rw.last_edited_read("1"), rw.last_edited_read("2")  # differ in one argument
    assert a[:2] == ["api", "graphql"] and rw.file_for(a) != rw.file_for(b)
    key = hashlib.sha1("\n".join(a[2:]).encode()).hexdigest()[:12]  # noqa: S324
    assert rw.file_for(a) == f"api.graphql.{key}.json"
    assert a == [
        "api", "graphql", "-f",
        "query=query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){number lastEditedAt}}}",
        "-f", "owner=teststuffstash", "-f", "name=homelab", "-F", "number=1",
    ]


def test_the_body_edits_read_is_one_query_per_item_with_its_own_file_name():
    rw = _recorder_module()
    a = rw.body_edits_read("1")
    assert a == [
        "api", "graphql", "-f",
        "query=query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){number userContentEdits(first:100){nodes{editedAt}}}}}",
        "-f", "owner=teststuffstash", "-f", "name=homelab", "-F", "number=1",
    ]
    names = {rw.file_for(r) for r in (a, rw.body_edits_read("2"), rw.last_edited_read("1"), rw.last_edited_read("2"))}
    assert len(names) == 4  # the same pull request's last-edited read and body-edits read are two files


def test_add_body_edits_reads_each_item_once(tmp_path):
    rw = _recorder_module()
    out = tmp_path / "out"
    recorded = out / "pr-board"
    recorded.mkdir(parents=True)
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        'world: "pr-board"\nitems: [7, 8]\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["pr", "list", "--repo", "{REPO}"]\n    file: "pr-list.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "pr-list.json").write_text("[]")
    (recorded / "provenance.yaml").write_text(head)
    src = tmp_path / "add-src"
    src.mkdir()
    (src / "r0.json").write_text(json.dumps({"private": False, "visibility": "public"}))
    reads = [
        {"argv": ["api", f"repos/{REPO}"], "file": "r0.json"},
        *({"argv": rw.body_edits_read(n), "file": f"r{n}.json"} for n in (7, 8)),
    ]
    for n in (7, 8):
        answer = {"data": {"repository": {"pullRequest": {"number": n, "userContentEdits": {"nodes": [{"editedAt": "2026-11-19T22:16:27Z"}]}}}}}
        (src / f"r{n}.json").write_text(json.dumps(answer))
    (src / "provenance.yaml").write_text(
        "\n".join(["reads:", *(f"  - argv: {json.dumps(r['argv'])}\n    file: {json.dumps(r['file'])}" for r in reads), "writes:"]) + "\n"
    )
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "body-edits", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.body_edits_read("7"), rw.body_edits_read("8")]
    added = parse_provenance((recorded / "provenance.yaml").read_text())["reads"][1:]
    assert [r["file"] for r in added] == [rw.file_for(rw.body_edits_read(n)) for n in ("7", "8")]
    assert all("recorded_at" in r and re.fullmatch(r"[0-9a-f]{40}(-dirty)?", r["recorder_commit"]) for r in added)
    again = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "body-edits", "--out", str(out)])
    assert again.rc != 0 and "already holds" in again.stderr  # nothing recorded is read again


def test_add_last_edited_reads_each_item_once_and_refuses_one_name_twice(tmp_path):
    rw = _recorder_module()
    out = tmp_path / "out"
    recorded = out / "pr-board"
    recorded.mkdir(parents=True)
    head = (
        '# Written by scripts/record_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).\n'
        'world: "pr-board"\nitems: [7, 8]\nrecorded_at: "2026-11-19T22:18:15Z"\nrecorder_commit: "' + "d" * 40 + '"\nreads:\n'
        f'  - argv: ["pr", "list", "--repo", "{REPO}"]\n    file: "pr-list.json"\n    auth: "token"\nwrites:\n'
    )
    (recorded / "pr-list.json").write_text("[]")
    (recorded / "provenance.yaml").write_text(head)
    src = tmp_path / "add-src"
    src.mkdir()
    (src / "r0.json").write_text(json.dumps({"private": False, "visibility": "public"}))
    reads = [
        {"argv": ["api", f"repos/{REPO}"], "file": "r0.json"},
        *({"argv": rw.last_edited_read(n), "file": f"r{n}.json"} for n in (7, 8)),
    ]
    for n in (7, 8):
        (src / f"r{n}.json").write_text(json.dumps({"data": {"repository": {"pullRequest": {"number": n, "lastEditedAt": None}}}}))
    (src / "provenance.yaml").write_text(
        "\n".join(["reads:", *(f"  - argv: {json.dumps(r['argv'])}\n    file: {json.dumps(r['file'])}" for r in reads), "writes:"]) + "\n"
    )
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "last-edited", "--out", str(out)])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{REPO}"], rw.last_edited_read("7"), rw.last_edited_read("8")]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0]) and text.endswith("writes:\n")
    added = parse_provenance(text)["reads"][1:]
    assert [r["file"] for r in added] == [rw.file_for(rw.last_edited_read(n)) for n in ("7", "8")] and len({r["file"] for r in added}) == 2
    assert all("recorded_at" in r and re.fullmatch(r"[0-9a-f]{40}(-dirty)?", r["recorder_commit"]) for r in added)
    again = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "last-edited", "--out", str(out)])
    assert again.rc != 0 and "already holds" in again.stderr  # nothing recorded is read again
    import argparse

    rw.refuse_private = lambda repo: "public"  # in-process: no visibility read; the refusal comes before any other read
    args = argparse.Namespace(out=str(out), world="pr-board", prs=[])
    with pytest.raises(SystemExit, match="twice"):  # one run never writes one name twice
        rw._add_reads(args, "x", lambda items: [rw.last_edited_read("9"), rw.last_edited_read("9")])


def test_the_pr_list_all_and_run_reads_have_their_own_file_names():
    rw = _recorder_module()
    assert rw.file_for(rw.pr_list_all_read()) == "pr-list-all.json"
    assert rw.file_for(rw.run_list_read(["--commit", "abc"], "failure")) == "run-list.commit.abc.status-failure.json"
    assert rw.file_for(rw.run_list_read(["--commit", "abc"])) == "run-list.commit.abc.json"
    assert rw.file_for(rw.run_list_read(["--branch", "master"], "completed", "1")) == "run-list.branch.master.status-completed.json"
    assert rw.file_for(rw.run_view_read(7)) == "run-view-7.jobs.json"


def test_the_pull_events_read_is_one_page_of_the_issue_events_with_its_own_file_name():
    rw = _recorder_module()
    assert rw.pull_events_read("3147") == ["api", f"repos/{rw.REPO}/issues/3147/events?per_page=100"]
    assert rw.file_for(rw.pull_events_read("3147")) == "api.issues.3147.events@per_page=100.json"


def test_the_pull_reviews_read_is_one_page_of_the_reviews_with_its_own_file_name():
    rw = _recorder_module()
    assert rw.pull_reviews_read("3147") == ["api", f"repos/{rw.REPO}/pulls/3147/reviews?per_page=100"]
    assert rw.file_for(rw.pull_reviews_read("3147")) == "api.pulls.3147.reviews@per_page=100.json"
    assert [w.op for w in rw.ADDED_WRITES["pr-board"]][-1] == "dismiss-review"


def test_add_marker_targets_reads_the_visibility_of_each_named_repository_before_its_read(tmp_path):
    rw = _recorder_module()
    other = "teststuffstash/agent-runtime"
    argvs = [["api", f"repos/{other}/issues/181"], ["api", f"repos/{other}/pulls/215"]]
    public = {"private": False, "visibility": "public"}
    recorded, head, _src = _add_src(tmp_path, rw, [(["api", f"repos/{other}"], public), (argvs[0], {"state": "closed"}), (argvs[1], {"state": "open"})], [7])
    markers = [f"issue={other}#181", f"pr={other}#215"]
    run = World("add-src", root=tmp_path).run([sys.executable, str(RECORDER), "pr-board", "--add", "marker-targets", *markers, "--out", str(tmp_path / "out")])
    assert run.rc == 0, run.stderr
    assert run.argvs == [["api", f"repos/{other}"], ["api", f"repos/{REPO}"], *argvs]
    text = (recorded / "provenance.yaml").read_text()
    assert text.startswith(head.split("writes:")[0])
    assert [r["file"] for r in parse_provenance(text)["reads"][1:]] == ["agent-runtime.api.issues.181.json", "agent-runtime.api.pulls.215.json"]
