"""GitHub worlds recorded into the island: the recording and the strict reader.

Unlabelled on purpose — these prove the fixtures and the reader, not a spec row (homelab#4056).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil

import pytest

from gh_worlds import GH_WORLDS, gh_world_ids, load_gh_world
from worlds import WorldError

W = "homelab-1622-issue"
ISSUE = "GET /repos/teststuffstash/homelab/issues/1622"
COMMENTS = "GET /repos/teststuffstash/homelab/issues/1622/comments?per_page=100"
DIGESTS = {
    ISSUE: "a4af7ec2b120c80cbf8fa7f587029a45028d15c37dc2bafb30468d266ac3d63e",
    COMMENTS: "cddad1382b87d89895d871d3b878d492705dd9de0d5c82bd92f115de3999c030",
}


def digest(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def test_the_world_ids() -> None:
    assert gh_world_ids() == ["homelab-150-red-round", W, "homelab-278-parents", "homelab-3147-ci-red", "homelab-3480-sub-issues", "homelab-4193-fix-round", "homelab-open-prs", "homelab-snippets-pin"]


def test_the_answers_match_the_recorded_digests() -> None:
    world = load_gh_world(W)
    for call, want in DIGESTS.items():
        assert digest(world.answer(call)) == want


def test_the_answers_have_the_expected_shape() -> None:
    world = load_gh_world(W)
    issue = world.answer(ISSUE)
    assert issue["number"] == 1622
    assert [label["name"] for label in issue["labels"]] == ["agent-fix"]
    comments = world.answer(COMMENTS)
    assert isinstance(comments, list) and len(comments) == 2
    for item in comments:
        for key in ("id", "body", "user", "created_at", "author_association"):
            assert key in item


def test_an_unrecorded_call_raises() -> None:
    with pytest.raises(WorldError, match="1623"):
        load_gh_world(W).answer("GET /repos/teststuffstash/homelab/issues/1623")


def test_provenance_without_calls_raises(tmp_path) -> None:
    shutil.copytree(GH_WORLDS / W, tmp_path / W)
    prov = json.loads((tmp_path / W / "provenance.json").read_text())
    del prov["calls"]
    (tmp_path / W / "provenance.json").write_text(json.dumps(prov))
    with pytest.raises(WorldError):
        load_gh_world(W, tmp_path)


def test_a_missing_named_file_raises(tmp_path) -> None:
    shutil.copytree(GH_WORLDS / W, tmp_path / W)
    (tmp_path / W / "comments.json").unlink()
    with pytest.raises(WorldError):
        load_gh_world(W, tmp_path)


def test_an_unknown_world_raises() -> None:
    with pytest.raises(WorldError):
        load_gh_world("no-such-world")


def test_no_credential_in_the_recording() -> None:
    token = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_")
    for path in GH_WORLDS.rglob("*"):
        if path.is_file():
            assert not token.search(path.read_text(encoding="utf-8")), path


P = "homelab-278-parents"
PARENT = "GET /repos/teststuffstash/homelab/issues/{}/parent"
PARENT_DIGESTS = {
    "367": "ecb918dab51d402822cd11451b880271f2704905f0d08e363ae9c28312fab00e",
    "295": "91e231e3ab3a47bf20549a0a48a55df7629690be09e6710951fe9986a2da33ef",
    "291": "91e231e3ab3a47bf20549a0a48a55df7629690be09e6710951fe9986a2da33ef",
}


def test_the_parent_answers_match_the_recorded_digests() -> None:
    world = load_gh_world(P)
    for n, want in PARENT_DIGESTS.items():
        assert digest(world.answer(PARENT.format(n))) == want


def test_the_parent_of_367_is_the_unlabelled_bucket() -> None:
    answer = load_gh_world(P).answer(PARENT.format("367"))
    assert answer["number"] == 295
    assert answer["labels"] == []
    assert not any(line.startswith("Budget:") for line in answer["body"].splitlines())


def test_the_parent_of_295_is_the_goal() -> None:
    answer = load_gh_world(P).answer(PARENT.format("295"))
    assert answer["number"] == 278
    assert [label["name"] for label in answer["labels"]] == ["agent-fix", "task/goal", "goal/validated"]
    assert answer["title"] == "Goal: platform FU build-out — the designed-but-unbuilt blitz (FU-165 pilot)"
    lines = answer["body"].splitlines()
    assert "Budget: 60" in lines
    assert "## Acceptance" in lines
    assert "## Goal" not in lines


def test_the_parent_of_the_goal_is_not_recorded() -> None:
    with pytest.raises(WorldError):
        load_gh_world(P).answer(PARENT.format("278"))


FR = "homelab-4193-fix-round"
R = "GET /repos/teststuffstash/homelab"


def test_fix_round_provenance_and_digests() -> None:
    prov = load_gh_world(FR).provenance
    assert [c["call"] for c in prov["calls"]] == [
        R + "/issues/4191",
        R + "/issues/4191/comments?per_page=100",
        R + "/pulls/4193",
        R + "/pulls/4193/commits?per_page=100",
        R + "/pulls/4193/reviews?per_page=100",
        R + "/pulls/4193/comments?per_page=100",
        R + "/issues/4193/comments?per_page=100",
    ]
    assert prov["recorder"] == "islands/launch/scripts/record_gh_world.py"
    for entry in prov["calls"]:
        data = (GH_WORLDS / FR / entry["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]


def test_fix_round_pr() -> None:
    pr = load_gh_world(FR).answer(R + "/pulls/4193")
    assert pr["number"] == 4193
    assert pr["merged"] is True
    assert pr["head"]["ref"] == "fix/issue-4191-extra-specs"
    assert pr["base"]["ref"] == "master"
    assert pr["user"]["login"] == "homelab-agents-1234[bot]"
    assert pr["user"]["type"] == "Bot"
    assert pr["title"] == "launch island: extraSpecs switches the spec-process mount (LAUNCH-CARD-SPECS-PROCESS)"


def test_fix_round_commits() -> None:
    commits = load_gh_world(FR).answer(R + "/pulls/4193/commits?per_page=100")
    assert [c["sha"][:8] for c in commits] == ["40a0b5b5", "b1edc612"]


def test_fix_round_reviews() -> None:
    reviews = load_gh_world(FR).answer(R + "/pulls/4193/reviews?per_page=100")
    assert [(r["user"]["login"], r["user"]["type"], r["state"], r["submitted_at"]) for r in reviews] == [
        ("homelab-reviewer[bot]", "Bot", "DISMISSED", "2026-12-06T05:56:04Z"),
        ("homelab-specs-reviewer[bot]", "Bot", "CHANGES_REQUESTED", "2026-12-06T05:59:23Z"),
        ("homelab-reviewer[bot]", "Bot", "APPROVED", "2026-12-06T06:12:05Z"),
        ("homelab-specs-reviewer[bot]", "Bot", "APPROVED", "2026-12-06T06:15:18Z"),
    ]


def test_fix_round_no_inline_comments() -> None:
    assert load_gh_world(FR).answer(R + "/pulls/4193/comments?per_page=100") == []


def test_fix_round_pr_conversation_arbitrate() -> None:
    item = load_gh_world(FR).answer(R + "/issues/4193/comments?per_page=100")[1]
    assert item["created_at"] == "2026-12-06T06:06:32Z"
    assert item["user"]["type"] == "Bot"
    assert item["author_association"] == "CONTRIBUTOR"
    assert item["body"].startswith("ARBITRATE:")


def test_fix_round_issue() -> None:
    issue = load_gh_world(FR).answer(R + "/issues/4191")
    assert issue["number"] == 4191
    assert issue["state"] == "closed"


def test_fix_round_issue_arbitrate() -> None:
    item = load_gh_world(FR).answer(R + "/issues/4191/comments?per_page=100")[3]
    assert item["created_at"] == "2026-12-06T06:06:30Z"
    assert item["user"]["type"] == "Bot"
    assert item["author_association"] == "CONTRIBUTOR"
    assert item["body"].startswith("ARBITRATE:")


def test_fix_round_unrecorded_call_raises() -> None:
    with pytest.raises(WorldError):
        load_gh_world(FR).answer(R + "/pulls/4193/files")


OP = "homelab-open-prs"
OPEN = "GET /repos/teststuffstash/homelab/pulls?state=open&per_page=100"


def test_open_prs_provenance_and_digest() -> None:
    prov = load_gh_world(OP).provenance
    assert [c["call"] for c in prov["calls"]] == [OPEN]
    entry = prov["calls"][0]
    assert entry["file"] == "pulls@state=open&per_page=100.json"
    assert prov["recorder"] == "islands/launch/scripts/record_gh_world.py"
    raw = (GH_WORLDS / OP / entry["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == entry["sha256"]


def test_open_prs_is_one_page_with_a_pr() -> None:
    prs = load_gh_world(OP).answer(OPEN)
    assert isinstance(prs, list)
    assert 1 <= len(prs) < 100


def test_open_prs_each_pr_has_the_fields_the_rows_read() -> None:
    for pr in load_gh_world(OP).answer(OPEN):
        assert isinstance(pr, dict)
        assert pr["state"] == "open"
        assert isinstance(pr["number"], int)
        assert pr["body"] is None or isinstance(pr["body"], str)
        assert isinstance(pr["head"]["ref"], str)
        assert isinstance(pr["base"]["ref"], str)
        assert isinstance(pr["labels"], list)
        assert isinstance(pr["draft"], bool)
        assert isinstance(pr["user"]["login"], str)
        assert "auto_merge" in pr
        assert pr["auto_merge"] is None or isinstance(pr["auto_merge"], dict)


def test_open_prs_numbers_are_distinct() -> None:
    numbers = [pr["number"] for pr in load_gh_world(OP).answer(OPEN)]
    assert len(numbers) == len(set(numbers))


def test_open_prs_closed_list_is_not_recorded() -> None:
    with pytest.raises(WorldError):
        load_gh_world(OP).answer("GET /repos/teststuffstash/homelab/pulls?state=closed&per_page=100")


def test_open_prs_world_facts_the_worlds_page_indexes() -> None:
    OPEN = "GET /repos/teststuffstash/homelab/pulls?state=open&per_page=100"
    prs = load_gh_world("homelab-open-prs").answer(OPEN)
    assert [
        (p["number"], p["head"]["ref"], p["base"]["ref"], p["draft"], p["auto_merge"] is None, p["labels"])
        for p in prs
    ] == [
        (4226, "fix/issue-4222-fix-round-items", "master", False, False, []),
        (3147, "spike/agent-loop-subcut", "master", True, True, []),
        (3056, "fix/class6-kubernetes-1-37", "master", True, True, []),
        (2798, "exp/kargo-kind", "master", True, True, []),
    ]
    assert [p["user"]["login"] for p in prs] == [
        "homelab-agents-1234[bot]", "RasmusSoot", "RasmusSoot", "RasmusSoot"]
    bodies = {p["number"]: p["body"] for p in prs}
    assert bodies[4226].startswith("Refs #4222 ")
    assert "`Fixes #4222` is withheld" in bodies[4226]
    assert "Refs FU-319, FU-258, #1988." in bodies[3056]
    pattern = re.compile(r"(?i)\b(?:implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?):? #\d+")
    assert [(n, m.group(0)) for n, b in bodies.items() for m in pattern.finditer(b)] == [(4226, "Fixes #4222")]


CR = "homelab-3147-ci-red"
CR_SHA = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
CR_BRANCH = "spike/agent-loop-subcut"
CR_PR = R + "/pulls/3147"
CR_CHECKS = R + f"/commits/{CR_SHA}/check-runs?per_page=100"
CR_RUNS = R + f"/actions/runs?branch={CR_BRANCH}&per_page=100"
CR_JOBS = R + "/actions/runs/42514820511/jobs?per_page=100"
CR_NOTES = R + "/check-runs/128835415197/annotations?per_page=100"


def test_ci_red_provenance() -> None:
    prov = json.loads((GH_WORLDS / CR / "provenance.json").read_text())
    assert [c["call"] for c in prov["calls"]] == [CR_PR, CR_CHECKS, CR_RUNS, CR_JOBS, CR_NOTES]
    assert prov["recorder"] == "islands/launch/scripts/record_gh_world.py"
    for entry in prov["calls"]:
        data = (GH_WORLDS / CR / entry["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]


def test_ci_red_pr() -> None:
    pr = load_gh_world(CR).answer(CR_PR)
    assert pr["number"] == 3147
    assert pr["state"] == "open"
    assert pr["draft"] is True
    assert pr["head"]["ref"] == CR_BRANCH
    assert pr["head"]["sha"] == CR_SHA
    assert pr["base"]["ref"] == "master"
    assert pr["user"]["login"] == "RasmusSoot"


def test_ci_red_check_runs() -> None:
    ans = load_gh_world(CR).answer(CR_CHECKS)
    assert ans["total_count"] == 2
    assert len(ans["check_runs"]) == 2
    assert [(c["id"], c["name"], c["status"], c["conclusion"]) for c in ans["check_runs"]] == [
        (128835415197, "ci", "completed", "failure"),
        (128835409876, "approve / approve", "completed", "skipped"),
    ]
    assert [c["head_sha"] for c in ans["check_runs"]] == [CR_SHA, CR_SHA]
    assert ans["check_runs"][0]["html_url"] == (
        "https://github.com/teststuffstash/homelab/actions/runs/42514820511/job/128835415197")


def test_ci_red_run_list() -> None:
    ans = load_gh_world(CR).answer(CR_RUNS)
    runs = ans["workflow_runs"]
    assert ans["total_count"] == 10
    assert len(runs) == 10
    assert all(r["head_branch"] == CR_BRANCH and r["status"] == "completed" for r in runs)
    assert [(r["id"], r["name"], r["conclusion"], r["head_sha"][:8], r["created_at"]) for r in runs] == [
        (42514820511, "CI", "failure", "dd452d85", "2026-11-08T19:23:42Z"),
        (42514817988, "renovate-approve", "skipped", "dd452d85", "2026-11-08T19:23:40Z"),
        (42509882186, "CI", "failure", "f0d7d45f", "2026-11-08T18:24:47Z"),
        (42509879946, "renovate-approve", "skipped", "f0d7d45f", "2026-11-08T18:24:45Z"),
        (42418628796, "renovate-approve", "skipped", "f07fd57d", "2026-11-07T22:01:37Z"),
        (42418628791, "CI", "failure", "f07fd57d", "2026-11-07T22:01:37Z"),
        (42418546568, "renovate-approve", "skipped", "5dcbee8c", "2026-11-07T22:00:41Z"),
        (42418546609, "CI", "cancelled", "5dcbee8c", "2026-11-07T22:00:41Z"),
        (41344967716, "renovate-approve", "skipped", "c440d6ee", "2026-11-01T20:04:46Z"),
        (41344967595, "CI", "success", "c440d6ee", "2026-11-01T20:04:46Z"),
    ]


def test_ci_red_jobs() -> None:
    ans = load_gh_world(CR).answer(CR_JOBS)
    assert ans["total_count"] == 1
    assert len(ans["jobs"]) == 1
    job = ans["jobs"][0]
    assert (job["id"], job["run_id"], job["name"], job["conclusion"]) == (
        128835415197, 42514820511, "ci", "failure")
    assert [(s["number"], s["name"]) for s in job["steps"] if s["conclusion"] == "failure"] == [
        (38, "shellcheck-lint (devbox run shellcheck-lint)")]


def test_ci_red_annotations() -> None:
    notes = load_gh_world(CR).answer(CR_NOTES)
    assert [(n["annotation_level"], n["message"]) for n in notes] == [
        ("failure", "Process completed with exit code 1."),
        ("failure", "shellcheck-lint: agents/islands/scan/pilot/updater/family/bridge.sh SC2148 1 > baseline 0"),
    ]


def test_ci_red_log_is_not_recorded() -> None:
    with pytest.raises(WorldError):
        load_gh_world(CR).answer(R + "/actions/jobs/128835415197/logs")


RR = "homelab-150-red-round"
RR_SHA = "5c44ba0830bd1f253321bab95ce43e6f4139428e"
RR_FIRST_SHA = "52de29df"
RR_BRANCH = "fix/issue-148-resolve-leg-open-issue-no-comment"
RR_BOT = ("homelab-agents-1234[bot]", "Bot", "CONTRIBUTOR")
RR_ISSUE = R + "/issues/148"
RR_ISSUE_COMMENTS = R + "/issues/148/comments?per_page=100"
RR_PR = R + "/pulls/150"
RR_COMMITS = R + "/pulls/150/commits?per_page=100"
RR_REVIEWS = R + "/pulls/150/reviews?per_page=100"
RR_INLINE = R + "/pulls/150/comments?per_page=100"
RR_CONVERSATION = R + "/issues/150/comments?per_page=100"
RR_CHECKS = R + f"/commits/{RR_SHA}/check-runs?per_page=100"
RR_RUNS = R + f"/actions/runs?branch={RR_BRANCH}&per_page=100"
RR_JOBS = R + "/actions/runs/31271869336/jobs?per_page=100"


def _authors(items):
    return [(c["user"]["login"], c["user"]["type"], c["author_association"], c["created_at"]) for c in items]


def test_red_round_provenance_is_the_ten_calls() -> None:
    prov = load_gh_world(RR).provenance
    assert [c["call"] for c in prov["calls"]] == [
        RR_ISSUE, RR_ISSUE_COMMENTS, RR_PR, RR_COMMITS, RR_REVIEWS,
        RR_INLINE, RR_CONVERSATION, RR_CHECKS, RR_RUNS, RR_JOBS,
    ]
    assert prov["recorder"] == "islands/launch/scripts/record_gh_world.py"
    for entry in prov["calls"]:
        data = (GH_WORLDS / RR / entry["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]


def test_red_round_issue() -> None:
    world = load_gh_world(RR)
    issue = world.answer(RR_ISSUE)
    assert (issue["number"], issue["state"], issue["user"]["login"]) == (148, "closed", "RasmusSoot")
    assert [label["name"] for label in issue["labels"]] == ["agent-fix"]
    assert _authors(world.answer(RR_ISSUE_COMMENTS)) == [
        (*RR_BOT, "2026-08-08T18:13:40Z"),
        (*RR_BOT, "2026-08-08T18:32:39Z"),
    ]


def test_red_round_pr() -> None:
    world = load_gh_world(RR)
    pr = world.answer(RR_PR)
    assert (pr["number"], pr["merged"], pr["user"]["login"]) == (150, True, "homelab-agents-1234[bot]")
    assert (pr["head"]["ref"], pr["head"]["sha"], pr["base"]["ref"]) == (RR_BRANCH, RR_SHA, "master")
    assert [c["sha"][:8] for c in world.answer(RR_COMMITS)] == [RR_FIRST_SHA, RR_SHA[:8]]
    reviews = world.answer(RR_REVIEWS)
    assert [(r["user"]["login"], r["user"]["type"], r["author_association"], r["state"], r["submitted_at"])
            for r in reviews] == [("RasmusSoot", "User", "COLLABORATOR", "APPROVED", "2026-08-08T18:34:11Z")]
    assert world.answer(RR_INLINE) == []
    assert _authors(world.answer(RR_CONVERSATION)) == [
        (*RR_BOT, "2026-08-08T18:22:38Z"),
        (*RR_BOT, "2026-08-08T18:23:11Z"),
        (*RR_BOT, "2026-08-08T18:32:17Z"),
    ]


def test_red_round_has_no_arbitrate_comment() -> None:
    world = load_gh_world(RR)
    for item in [*world.answer(RR_ISSUE_COMMENTS), *world.answer(RR_CONVERSATION)]:
        assert not item["body"].startswith("ARBITRATE")


def test_red_round_check_runs() -> None:
    ans = load_gh_world(RR).answer(RR_CHECKS)
    assert ans["total_count"] == 2
    assert [(c["name"], c["status"], c["conclusion"]) for c in ans["check_runs"]] == [
        ("ci", "completed", "failure"),
        ("approve / approve", "completed", "skipped"),
    ]


def test_red_round_run_list() -> None:
    ans = load_gh_world(RR).answer(RR_RUNS)
    runs = ans["workflow_runs"]
    assert ans["total_count"] == 4
    assert all(r["head_branch"] == RR_BRANCH and r["status"] == "completed" for r in runs)
    assert [(r["id"], r["name"], r["conclusion"], r["head_sha"][:8]) for r in runs] == [
        (31271869336, "CI", "failure", RR_SHA[:8]),
        (31271868005, "renovate-approve", "skipped", RR_SHA[:8]),
        (31271718544, "renovate-approve", "skipped", RR_FIRST_SHA),
        (31271718411, "CI", "failure", RR_FIRST_SHA),
    ]
    assert runs[0]["created_at"] == "2026-08-08T18:25:01Z"


def test_red_round_jobs() -> None:
    ans = load_gh_world(RR).answer(RR_JOBS)
    assert ans["total_count"] == 1
    assert [(j["id"], j["run_id"], j["name"], j["conclusion"]) for j in ans["jobs"]] == [
        (93139103491, 31271869336, "ci", "failure")
    ]


def test_red_round_log_is_not_recorded() -> None:
    with pytest.raises(WorldError):
        load_gh_world(RR).answer(R + "/actions/jobs/93139103491/logs")
