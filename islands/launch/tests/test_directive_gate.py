"""Gate check of the directive cases — carries no rule() label."""

from __future__ import annotations

from launch.directive import Deferral, Directive, comments_call, issue_call, read_directive, trusted
from test_directive_cases import CASES, ROWS

REPO, N = "o/r", 7
WITHHELD = "_(1 comment(s) by non-collaborators withheld — untrusted input, never a directive.)_"


def _comment(i: int, kind: str = "bot") -> dict:
    user = {"login": f"u{i}", "type": "Bot" if kind == "bot" else "User"}
    return {"user": user, "author_association": "NONE", "created_at": "t", "body": f"body{i}"}


def _reader(pages: dict[int, list]):
    def read(call: str):
        if call == issue_call(REPO, N):
            return {"title": "T", "body": "B", "labels": []}
        for page, answer in pages.items():
            if call == comments_call(REPO, N, page):
                return answer
        raise AssertionError(call)
    return read


def test_every_directive_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 4
    assert set(CASES) == {r.id for r in ROWS}
    from test_directive_cases import test_required_reads
    params = test_required_reads.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)


def test_untrusted_comment_is_withheld_and_counted() -> None:
    outsider = {"user": {"login": "x", "type": "User"}, "author_association": "NONE",
                "created_at": "t", "body": "INJECT"}
    result = read_directive(REPO, N, _reader({1: [_comment(1), outsider]}))
    assert isinstance(result, Directive)
    assert result.issue_md.splitlines()[-1] == WITHHELD
    assert "INJECT" not in result.issue_md


def test_a_second_page_is_read() -> None:
    result = read_directive(REPO, N, _reader({1: [_comment(i) for i in range(100)], 2: [_comment(100)]}))
    assert isinstance(result, Directive)
    assert sum(ln.startswith("### ") for ln in result.issue_md.splitlines()) == 101


def test_a_none_issue_answer_defers() -> None:
    result = read_directive(REPO, N, lambda call: None)
    assert isinstance(result, Deferral)
    assert result.rc == 0


def test_trusted_edges() -> None:
    assert trusted({"user": None, "body": "x"}) is False
    assert trusted({"user": {"type": "User"}, "body": "x"}) is False
    assert trusted({"user": {"type": "Bot"}}) is True
