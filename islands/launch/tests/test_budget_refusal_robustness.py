"""Edges of keep_refusal the page's rows do not name — no rule() label."""

from __future__ import annotations

import pytest

from launch.budget_refusal import keep_refusal

BODY = "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: goal #278 — $3.0 settled + $0 live caps + $0 this dispatch = $3.0 over Budget: $1"
OLD = "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: goal #278 — $2.0 settled + $0 live caps + $0 this dispatch = $2.0 over Budget: $1"


class Calls:
    def __init__(self) -> None:
        self.created: list[str] = []
        self.patched: list[tuple[int, str]] = []

    def create(self, body: str) -> None:
        self.created.append(body)

    def patch(self, cid: int, body: str) -> None:
        self.patched.append((cid, body))


def test_the_first_refusal_comment_wins() -> None:
    c = Calls()
    got = keep_refusal(BODY, lambda: [(40, OLD), (41, "<!-- agent-budget-refusal -->\nAGENT_BUDGET_REFUSED: older")],
                       c.create, c.patch)
    assert got == "patch" and c.patched == [(40, BODY)] and c.created == []


def test_a_body_without_the_marker_is_refused_before_any_call() -> None:
    c = Calls()
    seen: list[str] = []

    def lister() -> list[tuple[int, str]]:
        seen.append("list")
        return []

    with pytest.raises(ValueError):
        keep_refusal("AGENT_BUDGET_REFUSED: no marker", lister, c.create, c.patch)
    assert seen == [] and c.created == [] and c.patched == []


def test_one_trailing_space_is_a_difference() -> None:
    c = Calls()
    got = keep_refusal(BODY, lambda: [(50, BODY + " ")], c.create, c.patch)
    assert got == "patch" and c.patched == [(50, BODY)] and c.created == []


def test_a_non_oserror_from_the_read_writes_nothing() -> None:
    c = Calls()

    def lister() -> list[tuple[int, str]]:
        raise RuntimeError("boom")

    assert keep_refusal(BODY, lister, c.create, c.patch) == "none"
    assert c.created == [] and c.patched == []


def test_an_exception_from_create_does_not_leave() -> None:
    sent: list[str] = []

    def create(body: str) -> None:
        sent.append(body)
        raise RuntimeError("boom")

    got = keep_refusal(BODY, lambda: [(1, "Looks good to me.")], create, lambda _i, _b: sent.append("patch"))
    assert got == "create" and sent == [BODY]


def test_an_exception_from_patch_does_not_leave_and_no_create_follows() -> None:
    sent: list[object] = []

    def patch(cid: int, body: str) -> None:
        sent.append((cid, body))
        raise RuntimeError("boom")

    got = keep_refusal(BODY, lambda: [(10, OLD)], sent.append, patch)
    assert got == "patch" and sent == [(10, BODY)]
