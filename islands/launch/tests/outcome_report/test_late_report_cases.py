"""The labelled LAUNCH-OUTCOME-GATEWAY cases of the late report: one per row of "What a late report sends".

id = the row's description cell; every cell is read from the page at collection. The list read answers the rows the
`sessions` cell states, each built on the whole session row of world `gw-list` and validated against the supplier's
list schema; a report's answer is the row's world. The log is built from the `end` cell, and the case first holds that
`outcome_class.classify` gives that log the class and kind the cell names. The cases without a `rule()` label hold what
no row states: the lines, the token, a list that names other pods after the ride's.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import allure
import pytest
from test_outcome_report_cases import answer_for, input_problems, sent_cells

from conftest import rule
from launch.gateway_admit import CallerTokenError, Reply, Request, TransportError
from launch.late_report import EndedRide, LateReport
from launch.outcome_class import Pod, classify
from page import table_under
from worlds import load_world, validate_body

OUTCOME = Path(__file__).resolve().parent.parent.parent / "specs" / "outcome.md"
ROWS = table_under("What a late report sends", page=OUTCOME)
BASE = "http://gateway.test"
SECRET = "caller-token-SECRET-0123"
POD = "agent-homelab-issue-42-r1"
CLOCK_POD = "agent-homelab-084512"  # the legend's pod of the `adhoc-1` row
SESSION = re.compile(r"(s\d+): attempt (\d+), pod ([\w-]+), (active|expired(?: \([\w-]+\))?|released \([\w-]+\)), outcome ([\w-]+)")
# a log line that `classify` reads as the class, for a cell that says `no stats line`
LOG_LINES = {"harness-death": "Unexpected server error", "quota": "Error code 429: Rate limit exceeded"}


def stats(**fields: str) -> str:
    return "AGENT_RUN_STATS " + json.dumps({"cost_usd": 0, **fields})


def ride_of(row) -> tuple[str | None, Pod]:
    """The log and the pod read the `end` cell states."""
    end = row["end"]
    phase = m[1] if (m := re.search(r"the pod reads (\w+)", end)) else "Failed"
    if end == "the pod is gone, no log":
        return None, Pod("gone")
    if end == "the log read failed":
        return None, Pod(phase)
    if end.startswith("no stats line"):
        return "starting", Pod(phase)
    if "an empty log" in end:
        return "", Pod(phase)
    if end == "no class, exit_status: clean":
        return stats(exit_status="clean"), Pod(phase)
    if end == "budget-403-key, key retry":
        return stats(exit_status="budget-403", error_class="budget-exhausted-key"), Pod(phase)
    cls, kind, where = end.split(", ")
    assert (kind, where) == ("strike", "no stats line"), end
    return LOG_LINES[cls], Pod(phase)


def check_log(row, log: str | None, pod: Pod) -> None:
    """The log really is the end the cell names."""
    if log is None:
        return
    end = row["end"]
    out = classify(log, "opencode", pod)
    if end.startswith("no stats line"):
        assert out.ended is False
    elif end.startswith("no class"):
        assert (out.ended, out.cls) == (True, "none")
    else:
        cls, kind = end.split(", ")[:2]
        assert (out.ended, out.cls, out.kind) == (True, cls, kind)


def session_row(sid: str, attempt: int, pod: str, state: str, reason: str | None, outcome: str) -> dict:
    row = copy.deepcopy(load_world("gw-list").get("body", "sessions")[0])
    row.update(id=sid, attempt=attempt, state=state, release_reason=reason,
               released_at="2026-11-01T13:00:00Z" if reason else None)
    row["bind"]["pod"] = pod
    if outcome != "null":
        record = copy.deepcopy(load_world("gw-outcome-strike").get("body", "outcome"))
        row["outcome"] = {**record, "class": outcome}
    return row


def listed(cell: str) -> list[dict]:
    """The `sessions` cell as the rows of a list answer, in the answer's order."""
    rows = []
    for part in [] if cell == "none" else cell.split("; "):
        m = SESSION.fullmatch(part)
        assert m, part
        sid, attempt, pod, stated, outcome = m.groups()
        state, _, reason = stated.partition(" ")
        rows.append(session_row(sid, int(attempt), pod, state, reason.strip("()") or None, outcome))
    assert validate_body(load_world("gw-list"), {"sessions": rows}) == []
    return rows


class Gateway:
    """The list read answers `sessions` (None = it fails); a report is answered by `world`."""

    def __init__(self, sessions: list[dict] | None, world: str, token: str = SECRET) -> None:
        self.sessions, self.world, self.token, self.requests = sessions, world, token, []

    def __call__(self, req: Request) -> Reply:
        self.requests.append(req)
        assert req.base == BASE and req.headers["Authorization"] == f"Bearer {self.token}"
        if req.method == "GET":
            if self.sessions is None:
                raise TransportError("unreachable")
            return Reply(200, {"sessions": self.sessions})
        assert req.method == "POST" and req.body is not None
        assert input_problems(req.body) == [], req.body
        return answer_for({"world": self.world}, req.body["class"])


def expected_posts(cell: str) -> list[tuple[str, str, dict]]:
    """`POST /sessions/<id>/outcome {…}` → [("POST", path, body)]; `nothing` → []."""
    if cell == "nothing":
        return []
    m = re.fullmatch(r"POST (/sessions/\w+/outcome) (\{[^}]*\})", cell)
    assert m, cell
    [(method, body)] = sent_cells(f"POST {m[2]}")
    return [(method, m[1], body)]


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-OUTCOME-GATEWAY"), id=r.id) for r in ROWS])
def test_what_a_late_report_sends(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    task = row["task"]
    log, pod = ride_of(row)
    check_log(row, log, pod)
    gw = Gateway(None if row["sessions"] == "the read fails" else listed(row["sessions"]), row["world"])
    ride = EndedRide(task, CLOCK_POD if task.startswith("adhoc-") else POD, "opencode", log, pod)

    with allure.step(f"when a late report is given the ride that ended as: {row['end']}, with sessions: {row['sessions']}"):
        answer = LateReport(gw, lambda: SECRET).report(ride, BASE)
    with allure.step(f"then what is sent: {row['sent?']}"):
        reads = [r for r in gw.requests if r.method == "GET"]
        after = [r for r in gw.requests if r.method != "GET"]
        may_skip_the_read = row["sent?"] == "nothing" and (not task.startswith(("issue-", "pr-")) or log is None)
        if not (may_skip_the_read and not reads):
            assert [(r.path, r.body) for r in reads] == [(f"/sessions?task={task}", None)]
            assert gw.requests[0].method == "GET"
        assert [(r.method, r.path, r.body) for r in after] == expected_posts(row["sent?"])
        assert [(s.method, s.path, s.body) for s in answer.sent] == expected_posts(row["sent?"])
    assert answer.struck == (answer.sent[0].body["class"] if answer.sent and row["world"] == "gw-outcome-strike" else "")
    assert SECRET not in repr(answer)


REAPED = ("released", "pod-gone", "null")


def late(gw, task: str = "issue-42", log: str | None = "Unexpected server error", token=lambda: SECRET):
    return LateReport(gw, token).report(EndedRide(task, POD, "opencode", log, Pod("Failed")), BASE)


def test_another_pods_session_listed_later_is_passed_over() -> None:
    other = "agent-homelab-issue-42-r2"
    sessions = [session_row("s1", 2, POD, *REAPED), session_row("s2", 1, POD, *REAPED), session_row("s3", 3, other, *REAPED)]
    assert [s.path for s in late(Gateway(sessions, "gw-outcome-strike")).sent] == ["/sessions/s2/outcome"]


def test_a_session_with_no_bind_or_no_bound_pod_is_not_the_rides() -> None:
    unbound, any_pod = session_row("s1", 3, POD, *REAPED), session_row("s2", 3, POD, *REAPED)
    unbound["bind"] = None
    del any_pod["bind"]["pod"]
    sessions = [session_row("s3", 1, POD, *REAPED), unbound, any_pod]
    assert [s.path for s in late(Gateway(sessions, "gw-outcome-strike")).sent] == ["/sessions/s3/outcome"]


@pytest.mark.parametrize("task", ["canary-x", "adhoc-1"])
def test_an_untasked_ride_sends_no_request_at_all(task: str) -> None:
    gw = Gateway([session_row("s1", 1, POD, *REAPED)], "gw-outcome-strike")
    answer = late(gw, task=task, log=stats(exit_status="failed"))
    assert gw.requests == [] and answer.sent == [] and answer.lines == []


def test_a_list_read_that_fails_prints_one_warn_line_and_leaks_no_token() -> None:
    def no_token() -> str:
        raise CallerTokenError(f"cannot read {SECRET}")

    def refused(_req: Request) -> Reply:
        raise TransportError(f"unreachable with {SECRET}")

    answers = [late(refused), late(Gateway([], "gw-error"), token=no_token), late(lambda _r: Reply(503, {"error": SECRET})),
               late(lambda _r: Reply(200, {"error": SECRET}))]
    for answer in answers:
        assert answer.sent == [] and len(answer.lines) == 1 and answer.lines[0].startswith("WARN gateway(sessions)")
        assert SECRET not in repr(answer)


def test_a_report_the_gateway_does_not_accept_prints_the_launchers_warn_line() -> None:
    answer = late(Gateway([session_row("s1", 1, POD, *REAPED)], "gw-error"))
    assert answer.lines == ["WARN gateway(sessions): outcome harness-death for s1 NOT reported — no strike counted from this ride"]
    assert answer.struck == "" and SECRET not in repr(answer)


def test_each_request_takes_a_fresh_caller_token() -> None:
    tokens = iter(["first", "second"])
    seen: list[str] = []
    gw = Gateway([session_row("s1", 1, POD, *REAPED)], "gw-outcome-strike")

    def transport(req: Request) -> Reply:
        seen.append(req.headers["Authorization"])
        gw.token = req.headers["Authorization"].removeprefix("Bearer ")
        return gw(req)

    late(transport, token=lambda: next(tokens))
    assert seen == ["Bearer first", "Bearer second"]
