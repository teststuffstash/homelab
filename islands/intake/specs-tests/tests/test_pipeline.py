"""specs/pipeline.md — one rule()-labelled case per row (STATE, WAIT); every case runs the real script.

The issue list and the target states are served through the seams INTAKE_ISSUES_JSON and INTAKE_REFS_JSON;
no case calls GitHub. Expected values are literals, each read off the page's row.
"""

from __future__ import annotations

import json
from pathlib import Path

import allure
import pytest

import run
from conftest import rule

SELECT = "intake-select.sh"
ZERO = {"queued": 0, "riding": 0, "review": 0, "blocked": 0, "breaker": 0, "standing": 0, "unruled": 0}
VERDICT = "<!-- experiment-verdict id=scan-x -->\n**Experiment `scan-x`: fail**"


def _issue(number: int = 7, title: str = "scan island: a", labels: tuple[str, ...] = (), comments: tuple[str, ...] = (),
           touches: str | None = None) -> dict:
    body = f"---\nTouches: {touches}\n---\n\nfree text" if touches else ""
    return {"number": number, "title": title, "body": body, "labels": [{"name": n} for n in labels],
            "comments": [{"body": c} for c in comments], "createdAt": "2026-12-01T00:00:00Z",
            "updatedAt": "2026-12-02T00:00:00Z"}


def _pipeline(tmp_path: Path, island: str, issues: list[dict], refs: dict | None = None):
    f = tmp_path / "issues.json"
    f.write_text(json.dumps(issues), encoding="utf-8")
    env = {"INTAKE_ISSUES_JSON": str(f)}
    if refs is not None:
        r = tmp_path / "refs.json"
        r.write_text(json.dumps(refs), encoding="utf-8")
        env["INTAKE_REFS_JSON"] = str(r)
    return run.script(SELECT, "--source", "pipeline", "--island", island, env=env)


def _entry(r, number: int = 7) -> dict | None:
    assert r.returncode == 0, r.stderr
    got = [i for i in json.loads(r.stdout)["items"] if i["number"] == number]
    return got[0] if got else None


def _case(desc: str, marks):
    return pytest.param(desc, marks=marks, id=desc)


# (description, title, touches, labels, comments, in items?, state?, next?) — None = not read
STATE_ROWS = [
    ("queued-by-label", "scan island: a", None, ("agent-fix", "task/fix", "agent/queued"), (), "queued", "loop"),
    ("riding-by-label", "scan island: a", None, ("agent-fix", "agent/in-progress"), (), "riding", "loop"),
    ("in-review-by-label", "scan island: a", None, ("agent-fix", "agent/review"), (), "review", "loop"),
    ("breaker-outranks-blocked", "scan island: a", None, ("agent/blocked", "agent/error"), (), "breaker", "operator"),
    ("blocked-by-label", "scan island: a", None, ("agent-fix", "agent/blocked"), (), "blocked", None),
    ("seat-ruling-without-a-label", "scan island: a", None, (), ("intake: seat — entry (b): hands on the box",),
     "blocked", None),
    ("standing-ruling", "scan island: a", None, (), ("intake: standing — nothing reads it this month",),
     "standing", "nobody"),
    ("no-ruling-is-unruled", "scan island: a", None, (), (), "unruled", "intake"),
    ("forward-ruling-is-unruled", "scan island: a", None, (), ("intake: forward → scan — the gate is the scan's",),
     "unruled", "intake"),
    ("the-newest-ruling-decides", "scan island: a", None, (),
     ("intake: seat — entry (e): a ruling is pending", "the ruling: build it", "intake: standing — not this month"),
     "standing", "nobody"),
    ("label-outranks-ruling", "scan island: a", None, ("agent-fix", "agent/queued"),
     ("intake: standing — not this month",), "queued", "loop"),
    ("failed-verdict-cancels-the-ruling", "scan island: a", None, (),
     ("intake: standing — not this month", VERDICT), "unruled", "intake"),
    ("member-by-touches", "tidy the page", "islands/scan/specs/x.md", (), (), "unruled", "intake"),
]
STATE_MARKS = rule("INTAKE-PIPELINE-STATE")


@pytest.mark.parametrize("desc,title,touches,labels,comments,state,nxt",
                         [pytest.param(*r[:1], *r[1:], marks=STATE_MARKS, id=r[0]) for r in STATE_ROWS])
def test_which_state_an_item_is_in(desc, title, touches, labels, comments, state, nxt, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    # a blocked row with no marker reads no target, so no refs seam is needed
    e = _entry(_pipeline(tmp_path, "scan", [_issue(title=title, labels=labels, comments=comments, touches=touches)]))
    assert e is not None
    assert e["state"] == state
    if nxt is not None:
        assert e["next"] == nxt
    if state != "blocked":
        assert (e["waits_on"], e["wait_ended"], e["line"]) == ("", "", "")


LEFT_OUT = [
    ("touches-across-two-islands-left-out", "tidy two pages", "islands/scan/specs/x.md, islands/launch/specs/y.md", ()),
    ("goal-left-out", "scan island: a", None, ("task/goal",)),
    ("other-agent-label-left-out", "scan island: a", None, ("agent-fix", "agent/done")),
]


@pytest.mark.parametrize("desc,title,touches,labels",
                         [pytest.param(*r[:1], *r[1:], marks=STATE_MARKS, id=r[0]) for r in LEFT_OUT])
def test_left_out_of_items(desc, title, touches, labels, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    assert _entry(_pipeline(tmp_path, "scan", [_issue(title=title, labels=labels, touches=touches)])) is None


@pytest.mark.parametrize("desc", [_case("counts-name-every-state", STATE_MARKS)])
def test_counts_name_every_state(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r = _pipeline(tmp_path, "scan", [
        _issue(7, "scan island: a", ("agent/queued",)),
        _issue(8, "scan island: b", ("agent/blocked",)),
        _issue(9, "scan island: c"),
        _issue(10, "launch island: d", ("agent/queued",)),
    ])
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["counts"] == {"queued": 1, "riding": 0, "review": 0, "blocked": 1, "breaker": 0, "standing": 0,
                             "unruled": 1}
    assert [i["number"] for i in out["items"]] == [7, 8, 9]


@pytest.mark.parametrize("desc", [_case("no-members", STATE_MARKS)])
def test_no_members(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r = _pipeline(tmp_path, "scan", [])
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["counts"] == ZERO
    assert out["items"] == []


@pytest.mark.parametrize("desc", [_case("unknown-island", STATE_MARKS)])
def test_unknown_island(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r = _pipeline(tmp_path, "nosuch", [])
    assert r.stdout == ""
    assert r.stderr.splitlines() == ["intake-select: no membership row for island 'nosuch'"]
    assert r.returncode == 2


@pytest.mark.parametrize("desc", [_case("issue-list-unreadable", STATE_MARKS)])
def test_issue_list_unreadable(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--source", "pipeline", "--island", "scan",
                   env={"INTAKE_ISSUES_JSON": str(tmp_path / "absent.json")})
    assert r.stdout == ""
    lines = r.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith("intake-select:")
    assert r.returncode == 2


# ── INTAKE-PIPELINE-WAIT ───────────────────────────────────────────────────────────────────────

WAIT_MARKS = rule("INTAKE-PIPELINE-WAIT")
BLOCKED = ("agent-fix", "agent/blocked")
OPEN50 = {"50": {"state": "OPEN", "closed_at": None, "post_launch_at": None}}
CUT = "intake: seat — " + "x" * 185

# (description, labels, comments, refs, waits_on, wait_ended, next, line) — None next = not read
WAIT_ROWS = [
    ("waits-on-the-operator", BLOCKED, ("intake: seat — entry (a): a key mint\nblocked-on: human",), None,
     "human", "", "operator", "intake: seat — entry (a): a key mint"),
    ("waits-on-an-open-issue", BLOCKED, ("intake: seat — waits on #50\nblocked-on: issue=50",), OPEN50,
     "issue=50", "no", "target", "intake: seat — waits on #50"),
    ("target-closed-ends-the-wait", BLOCKED, ("intake: seat — waits on #50\nblocked-on: issue=50",),
     {"50": {"state": "CLOSED", "closed_at": "2026-12-05T00:00:00Z", "post_launch_at": None}},
     "issue=50", "yes", "intake", "intake: seat — waits on #50"),
    ("merged-pr-ends-the-wait", BLOCKED, ("intake: seat — waits on PR #60\nblocked-on: pr=60",),
     {"60": {"state": "MERGED", "closed_at": "2026-12-05T00:00:00Z", "post_launch_at": None}},
     "pr=60", "yes", "intake", "intake: seat — waits on PR #60"),
    ("goal-in-post-launch-ends-the-wait", BLOCKED, ("intake: seat — waits on #50\nblocked-on: issue=50",),
     {"50": {"state": "OPEN", "closed_at": None, "post_launch_at": "2026-12-01T00:00:00Z"}},
     "issue=50", "yes", "intake", "intake: seat — waits on #50"),
    ("deleted-target-does-not-end-the-wait", BLOCKED, ("intake: seat — waits on #50\nblocked-on: issue=50",),
     {"50": {"state": "missing", "closed_at": None, "post_launch_at": None}},
     "issue=50", "no", "unknown", "intake: seat — waits on #50"),
    ("the-newest-marker-decides", BLOCKED,
     ("intake: seat — waits on #50\nblocked-on: issue=50", "parked again: the operator's call\nblocked-on: human"),
     OPEN50, "human", "", "operator", "parked again: the operator's call"),
    ("seat-ruling-without-a-label-waits", (), ("intake: seat — entry (b): hands on the box\nblocked-on: human",), None,
     "human", "", "operator", "intake: seat — entry (b): hands on the box"),
    ("blocked-without-a-marker", BLOCKED, (), None, "none", "", "unknown", ""),
    ("line-cut-at-160-characters", BLOCKED, (CUT + "\nblocked-on: human",), None,
     "human", "", "operator", CUT[:160]),
    ("not-blocked-carries-no-wait", ("agent-fix", "agent/queued"),
     ("intake: seat — waits on #50\nblocked-on: issue=50",), None, "", "", None, ""),
]


@pytest.mark.parametrize("desc,labels,comments,refs,waits_on,ended,nxt,line",
                         [pytest.param(*r[:1], *r[1:], marks=WAIT_MARKS, id=r[0]) for r in WAIT_ROWS])
def test_what_a_blocked_item_waits_on(desc, labels, comments, refs, waits_on, ended, nxt, line,
                                      tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    e = _entry(_pipeline(tmp_path, "scan", [_issue(labels=labels, comments=comments)], refs))
    assert e is not None
    assert e["waits_on"] == waits_on
    assert e["wait_ended"] == ended
    if nxt is not None:
        assert e["next"] == nxt
    assert e["line"] == line
    if desc == "line-cut-at-160-characters":
        assert len(e["line"]) == 160


@pytest.mark.parametrize("desc", [_case("target-state-unread", WAIT_MARKS)])
def test_target_state_unread(desc: str, tmp_path: Path) -> None:
    allure.dynamic.title(desc)
    r = _pipeline(tmp_path, "scan",
                  [_issue(labels=BLOCKED, comments=("intake: seat — waits on #50\nblocked-on: issue=50",))], {})
    assert r.stdout == ""
    assert r.stderr.splitlines()[-1].startswith("intake-select:")
    assert r.returncode == 2
