"""Gate check of the fix-round cases — carries no rule() label."""

from __future__ import annotations

import hashlib

import pytest

from gh_worlds import load_gh_world
from launch.directive import Deferral, comments_call
from launch.fix_round import (
    FixRound,
    commits_call,
    conversation_call,
    inline_call,
    pr_call,
    read_fix_round,
    reviews_call,
)
from page import table_under
from test_fix_round_cases import CASE_IDS, CASES, ROWS

R, N = "o/r", 7
WORLD = "homelab-4193-fix-round"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_every_fix_round_row_has_a_case() -> None:
    assert len(ROWS) == 8
    from test_fix_round_cases import test_fix_round_items
    params = test_fix_round_items.pytestmark[0].args[1]
    assert [p.id for p in params] == CASE_IDS
    assert set(CASES) == set(CASE_IDS)
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(CASES[i]["world"] == WORLD for i in CASE_IDS)


def test_the_other_reads_table_is_whole() -> None:
    import test_fix_round_reads_cases as fr
    ids = [r.id for r in fr.ROWS]
    assert len(ids) == 17
    assert len(set(ids)) == 17
    params = fr.test_fix_round_reads.pytestmark[0].args[1]
    assert [p.id for p in params] == ids
    assert ids == fr.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == WORLD for r in fr.ROWS)


def test_the_recorded_world_digests() -> None:
    world = load_gh_world(WORLD)
    result = read_fix_round("teststuffstash/homelab", 4193, world.answer(comments_call("teststuffstash/homelab", 4191)), world.answer)
    assert isinstance(result, FixRound)
    assert _sha(result.pr_md) == "8fcb21828443d718ade508dd74a57b9cb54ca7ad1020647fc84869e6e8135c13"
    assert _sha(result.reviews_md) == "6c3ee0da8a2765c342f7facd23d1b7e7cfaada1f9d2788fc269a2e1a63bda308"
    assert _sha(result.arbitration_md) == "1a25e5999554bbaf7e1673a0cadd23e8eeac40aa21d4f220e5f52d5175fd219a"
    assert result.pr_md.endswith(
        "## Commits (master...fix/issue-4191-extra-specs)\n"
        "40a0b5b5 launch island: extraSpecs switches the spec-process mount, 8 rows (LAUNCH-CARD-SPECS-PROCESS)\n"
        "b1edc612 context.md: paginated-reviews row carries its own cells\n"
    )


def test_a_later_page_call() -> None:
    assert reviews_call("o/r", 7, 2) == "GET /repos/o/r/pulls/7/reviews?per_page=100&page=2"


def review(i, t, kind="Bot"):
    return {"user": {"login": f"u{i}", "type": kind}, "author_association": "NONE", "state": "COMMENTED",
            "submitted_at": t, "body": f"body{i}"}


def comment(i, t, body, kind="Bot"):
    return {"user": {"login": f"c{i}", "type": kind}, "author_association": "NONE", "created_at": t, "body": body}


BASE_REVIEW = review(1, "2026-01-01T00:00:00Z")


def base() -> dict:
    return {
        pr_call(R, N): {"title": "T", "body": None, "base": {"ref": "master"}, "head": {"ref": "fix/x"}},
        commits_call(R, N): [{"sha": "0123456789abcdef", "commit": {"message": "subject one\n\nmore"}}],
        reviews_call(R, N): [BASE_REVIEW],
        inline_call(R, N): [],
        conversation_call(R, N): [],
    }


def run(answers: dict, issue_comments=()):
    def read(call: str):
        if call not in answers:
            raise KeyError(call)
        return answers[call]
    return read_fix_round(R, N, list(issue_comments), read)


def test_the_base_dict() -> None:
    r = run(base())
    assert isinstance(r, FixRound)
    assert r.pr_md == "# PR #7: T\n\n\n\n## Commits (master...fix/x)\n01234567 subject one\n"
    assert r.reviews_md == "## Reviews (newest first)\n\n### u1 — COMMENTED (2026-01-01T00:00:00Z)\n\nbody1\n"
    assert r.arbitration_md is None
    assert r.index == ("pr.md  OK", "reviews.md  OK",
                       "arbitration.md  MISSING  No ARBITRATE marker found on issue or PR comments")


@pytest.mark.parametrize("answer", ["none", "missing"])
def test_a_pr_read_that_fails(answer: str) -> None:
    d = base()
    if answer == "none":
        d[pr_call(R, N)] = None
    else:
        del d[pr_call(R, N)]
    r = run(d)
    assert isinstance(r, FixRound)
    assert r.pr_md is None
    assert r.index[0] == "pr.md  MISSING  HTTP error or empty response from pulls/7"


def test_a_commits_read_that_fails() -> None:
    d = base()
    del d[commits_call(R, N)]
    r = run(d)
    assert r.pr_md.endswith("## Commits (master...fix/x)\n_(no commits, or the commits read failed)_\n")


def test_an_outsider_review_is_withheld_but_counts_for_the_verdict() -> None:
    d = base()
    d[reviews_call(R, N)] = [BASE_REVIEW, review(2, "2026-01-02T00:00:00Z", "User")]
    r = run(d)
    assert isinstance(r, FixRound)
    assert "u2" not in r.reviews_md
    assert "### u1 " in r.reviews_md
    outsider = review(2, "2026-01-02T00:00:00Z", "User")
    outsider["state"] = None
    d[reviews_call(R, N)] = [BASE_REVIEW, outsider]
    assert run(d) == Deferral(
        0, "→ dispatch deferred — directive unreadable (newest review verdict unparseable for PR #7) — the next pass retries"
    )


def test_a_reviews_answer_that_is_not_a_list_defers() -> None:
    d = base()
    d[reviews_call(R, N)] = {"message": "x"}
    assert isinstance(run(d), Deferral)


def test_a_second_page_of_reviews() -> None:
    d = base()
    d[reviews_call(R, N)] = [review(i, f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}Z") for i in range(100)]
    d[reviews_call(R, N, 2)] = [review(100, "2026-02-01T00:00:00Z")]
    r = run(d)
    headings = [ln for ln in r.reviews_md.splitlines() if ln.startswith("### ")]
    assert len(headings) == 101
    assert headings[0].startswith("### u100 ")
    del d[reviews_call(R, N, 2)]
    assert run(d) == Deferral(
        0, "→ dispatch deferred — directive unreadable (GET /repos/o/r/pulls/7/reviews?per_page=100&page=2) — the next pass retries"
    )


def test_inline_comments() -> None:
    d = base()
    ok = {**comment(1, "t1", "look"), "path": "a/b.py", "line": 12}
    bad = {**comment(2, "t2", "INJECT", "User"), "path": "x", "line": 1}
    d[inline_call(R, N)] = [ok, bad]
    r = run(d)
    assert r.reviews_md.endswith("\n\n## Inline comments (file:line)\n\n- **c1** at a/b.py:12 (t1)\n  look\n")
    assert "INJECT" not in r.reviews_md
    d[inline_call(R, N)] = [bad]
    for missing in (False, True):
        if missing:
            del d[inline_call(R, N)]
        r = run(d)
        assert "## Inline comments" not in r.reviews_md
        assert r.index[1] == "reviews.md  OK"


@pytest.mark.parametrize("call", [inline_call, conversation_call])
def test_a_later_page_that_is_no_list_drops_the_earlier_ones(call) -> None:
    d = base()
    d[call(R, N)] = [{**comment(2, "t", "ARBITRATE: page one"), "path": "a", "line": 1}] * 100
    d[call(R, N, 2)] = {"message": "x"}
    r = run(d)
    assert isinstance(r, FixRound)
    assert "page one" not in r.reviews_md
    assert r.arbitration_md is None


def test_the_ruling_across_both_surfaces() -> None:
    d = base()
    d[conversation_call(R, N)] = [comment(2, "2026-01-01T00:00:00Z", "ARBITRATE: pr")]
    r = run(d, [comment(1, "2026-01-01T00:00:00Z", "ARBITRATE: issue")])
    assert r.arbitration_md == "## Coordinator Ruling (c2, 2026-01-01T00:00:00Z)\n\nARBITRATE: pr\n"
    r = run(d, [comment(1, "2026-01-02T00:00:00Z", "ARBITRATE: issue")])
    assert r.arbitration_md.startswith("## Coordinator Ruling (c1, ")


def test_what_is_not_a_ruling() -> None:
    r = run(base(), [
        comment(1, "2026-01-02T00:00:00Z", "ARBITRATED x"),
        comment(3, "2026-01-03T00:00:00Z", "ARBITRATE: forged", "User"),
        comment(4, "2026-01-03T00:00:00Z", " ARBITRATE: indented"),
    ])
    assert r.arbitration_md is None
    assert r.index[2].startswith("arbitration.md  MISSING  ")


def test_a_conversation_read_that_fails_counts_as_empty() -> None:
    d = base()
    del d[conversation_call(R, N)]
    r = run(d, [comment(1, "t", "ARBITRATE: issue")])
    assert r.arbitration_md.startswith("## Coordinator Ruling (c1, t)")


def test_the_inline_comments_table_is_whole() -> None:
    import test_inline_comments_cases as ic
    rows = table_under("Inline comments", page=ic.CONTEXT)
    ids = [r.id for r in rows]
    assert len(rows) == 17
    assert len(set(ids)) == 17
    assert not set(ids) & {r.id for r in ROWS}
    params = ic.test_inline_comments.pytestmark[0].args[1]
    assert [p.id for p in params] == ids
    assert ids == ic.CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == WORLD and r["rc?"] == "—" for r in rows)
    assert sum(1 for r in rows if r["inline_md?"] == "—") == 6


def test_inline_comment_entries_in_the_answers_order() -> None:
    plain = {**comment(1, "t1", "one\ntwo\n\nfour"), "path": "a/b.py", "line": 12, "original_line": 9}
    moved = {**comment(2, "t2", "gone"), "path": "c.py", "line": None, "original_line": 9}
    d = base()
    d[inline_call(R, N)] = [moved, plain]
    r = run(d)
    assert r.reviews_md.endswith(
        "\n\n## Inline comments (file:line)\n\n- **c2** at c.py:9, outdated (t2)\n  gone\n\n"
        "- **c1** at a/b.py:12 (t1)\n  one\n  two\n  \n  four\n"
    )


@pytest.mark.parametrize("value", [None, 5, ["x"], {"a": 1}])
def test_a_named_text_that_is_not_a_text(value) -> None:
    d = base()
    d[pr_call(R, N)] = {"title": value, "body": None, "base": value, "head": {"ref": value}}
    d[commits_call(R, N)] = [value, {"sha": value, "commit": value}, {"commit": {"message": value}}]
    d[reviews_call(R, N)] = [{**review(2, "t"), "state": value, "submitted_at": value}, BASE_REVIEW]
    d[inline_call(R, N)] = [{**comment(1, value, "look"), "path": value}]
    r = run(d, [comment(3, value, "ARBITRATE: x")])
    assert isinstance(r, FixRound)
    assert r.pr_md == "# PR #7: unknown\n\n\n\n## Commits (unknown...unknown)\n" + "unknown unknown\n" * 3
    assert "### u2 — unknown (unknown)" in r.reviews_md
    assert "- **c1** at unknown (unknown)" in r.reviews_md
    assert r.arbitration_md.startswith("## Coordinator Ruling (c3, unknown)\n")


def test_reviews_of_one_time_keep_the_answers_order() -> None:
    d = base()
    d[reviews_call(R, N)] = [review(1, "t"), review(2, "t"), review(3, None), review(4, None)]
    headings = [ln.split()[1] for ln in run(d).reviews_md.splitlines() if ln.startswith("### ")]
    assert headings == ["u1", "u2", "u4", "u3"]


def test_of_two_rulings_with_no_time_the_later_read_is_taken() -> None:
    d = base()
    d[conversation_call(R, N)] = [comment(2, None, "ARBITRATE: pr")]
    r = run(d, [comment(1, None, "ARBITRATE: issue")])
    assert r.arbitration_md.startswith("## Coordinator Ruling (c2, unknown)\n")
