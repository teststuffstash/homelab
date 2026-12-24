"""The labelled LAUNCH-OUTCOME-GATEWAY cases: one per row of "What is sent, and whether the round is tried again".

id = the row's description cell; every cell is read from the page at collection. The gateway's answer is the row's
world file; for a row that reports another class than the file holds, the case puts that class, and its scope from the
supplier's `x-scope`, into the answer. The pod read is injected and answers `Succeeded` unless the row names a phase.
One case without a `rule()` label chains `outcome_class.classify` into the report from a log.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import allure
import jsonschema
import pytest

from conftest import rule
from launch.gateway_admit import Admission, CallerTokenError, Reply, Request, TransportError
from launch.outcome_class import KEY_RETRY, NEITHER, NONE, STRIKE, Outcome, Pod, classify
from launch.outcome_report import OutcomeReport, Ride, salvage_verdict
from page import table_under
from worlds import load_world, supplier_schema, validate_body

OUTCOME = Path(__file__).resolve().parent.parent.parent / "specs" / "outcome.md"
ROWS = table_under("What is sent, and whether the round is tried again", page=OUTCOME)
BASE = "http://gateway.test"
BIND = "homelab/agentstack-worker/agent-homelab-issue-42-r1"
SECRET = "caller-token-SECRET-0123"
KINDS = {"strike": STRIKE, "key retry": KEY_RETRY, "neither": NEITHER}
STATS = {"exit_status", "error_class"}


def parse_end(row) -> tuple[Outcome, Ride, str]:
    """The ride's outcome (the class component's answer), the ride and the pod's phase, from the row's cells."""
    end, task = row["end"], row["task"]
    phase = (m[1] if (m := re.search(r"the pod(?:'s phase is| reads) (\w+)", end)) else "Succeeded")
    exit_status = m[1] if (m := re.search(r"exit_status: ([\w-]+)", end)) else ""
    error_class = m[1] if (m := re.search(r"error_class: ([\w-]+)", end)) else ""
    has_stats = bool(exit_status or error_class)
    first, _, rest = end.partition(", ")
    if end == "the launcher holds no session":
        cls, kind = "harness-death", STRIKE  # whatever the ride's end: with no session nothing is reported
    elif first == "no class":
        cls, kind = NONE, NONE
    elif first == "no stats line" or end.startswith("no stats line"):
        cls, kind = "unknown", STRIKE
    else:
        cls, kind = first, KINDS[rest.split(",")[0]]
    outcome = Outcome(
        ended=has_stats or phase in ("Succeeded", "Failed"), cls=cls, kind=kind, exit_status=exit_status,
        error_class=error_class, salvaged_branch="agent/issue-42-salvage" if "a salvaged_branch named" in end else "",
        pr_url="https://github.com/teststuffstash/homelab/pull/942" if "pr_url named" in end else "")
    ride = Ride(task, canary=task.startswith("canary-"), attempt=int(row["attempt"]), cap=2,
                work_branch="--work-branch set" in end)
    return outcome, ride, phase


def sent_cells(cell: str) -> list[tuple[str, dict | None]]:
    """`POST {class: x, subclass: y}`, `DELETE` → [("POST", {...}), ("DELETE", None)]; `nothing` → []."""
    if cell == "nothing":
        return []
    out: list[tuple[str, dict | None]] = []
    for m in re.finditer(r"POST \{([^}]*)\}|DELETE", cell):
        if m[0] == "DELETE":
            out.append(("DELETE", None))
        else:
            out.append(("POST", dict(kv.split(": ") for kv in m[1].split(", "))))
    return out


def again_cell(cell: str) -> tuple[int | None, str]:
    if m := re.fullmatch(r"attempt (\d+)", cell):
        return int(m[1]), ""
    assert cell == "no" or cell.startswith("no: "), cell
    return None, cell.removeprefix("no: ") if cell != "no" else ""


def answer_for(row, reported_class: str) -> Reply:
    """The row's world as the gateway's answer to a report of `reported_class`."""
    world = row["world"]
    if world == "launcher-vars":
        raise AssertionError("a row of world launcher-vars sends no report")
    w = load_world(world)
    body = copy.deepcopy(w.get("body"))
    if world.startswith("gw-outcome") and body["outcome"]["class"] != reported_class:
        scope = supplier_schema()["outcome"]["input"]["properties"]["class"]["x-scope"][reported_class]
        body["outcome"]["class"] = reported_class
        if body["strike"] is not None:
            body["strike"] = None if scope is None else {"class": reported_class, "scope": scope}
    assert validate_body(w, body) == []
    return Reply(w.get("status"), body)


def input_problems(body: dict) -> list[str]:
    schema = supplier_schema()
    v = jsonschema.Draft202012Validator({**schema["outcome"]["input"], "$defs": schema["$defs"]})
    return [e.message for e in v.iter_errors(body)]


class Gateway:
    def __init__(self, row, token: str = SECRET) -> None:
        self.row, self.requests, self.token = row, [], token

    def __call__(self, req: Request) -> Reply:
        self.requests.append(req)
        assert req.base == BASE and req.headers["Authorization"] == f"Bearer {self.token}"
        if req.method == "DELETE":
            return Reply(200, {"released_at": "2026-12-24T00:00:00Z"})
        assert req.path == "/sessions/0123abcd/outcome" and req.body is not None
        assert input_problems(req.body) == [], req.body  # acceptance 2: every body passes the supplier's input schema
        return answer_for(self.row, req.body["class"])


def admission(row) -> Admission:
    if row["end"] == "the launcher holds no session":
        return Admission(0, {})
    return Admission(0, {"GW_SESSION_ID": "0123abcd", **({"GW_RAIL": "anthropic"} if "rail anthropic" in row["end"] else {})})


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-OUTCOME-GATEWAY"), id=r.id) for r in ROWS])
def test_what_is_sent_and_whether_the_round_is_tried_again(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    outcome, ride, phase = parse_end(row)
    assert salvage_verdict(outcome, ride) == row["salvage"]
    gw = Gateway(row)
    pods: list[tuple[str, str]] = []

    def read_pod(namespace: str, name: str) -> str:
        pods.append((namespace, name))
        return phase

    with allure.step(f"when the ride ended as: {row['end']} (task {row['task']}, attempt {row['attempt']})"):
        answer = OutcomeReport(gw, lambda: SECRET, read_pod).report(outcome, ride, admission(row), BASE, BIND)
    with allure.step(f"then what is sent: {row['sent?']}"):
        assert [(s.method, s.body) for s in answer.sent] == sent_cells(row["sent?"])
        assert [(r.method, r.body) for r in gw.requests] == sent_cells(row["sent?"])
        assert [s.path for s in answer.sent] == [r.path for r in gw.requests]
    with allure.step(f"then the round is tried again: {row['again?']}"):
        again, blocked = again_cell(row["again?"])
        assert answer.again == again
        assert answer.blocked == (blocked if answer.struck or answer.uncounted else "")
    assert answer.uncounted == ("harness-death" if "rail anthropic" in row["end"] else "")
    assert answer.struck == ("" if row["world"] != "gw-outcome-strike" or not any(m == "POST" for m, _ in sent_cells(row["sent?"]))
                             else sent_cells(row["sent?"])[0][1]["class"])
    assert (len(pods) == 1) is (row["end"] != "the launcher holds no session")
    assert SECRET not in repr(answer)


def run(outcome: Outcome, ride: Ride, token=lambda: SECRET, transport=None, phase="Succeeded", world="gw-outcome-strike"):
    gw = transport or Gateway({"world": world})
    return OutcomeReport(gw, token, lambda _n, _p: phase).report(
        outcome, ride, Admission(0, {"GW_SESSION_ID": "0123abcd"}), BASE, BIND)


def test_the_caller_token_appears_in_no_answer_line_or_exception() -> None:
    strike, ride = Outcome(True, "harness-death", STRIKE), Ride("issue-42")

    def refused(_req: Request) -> Reply:
        raise TransportError(f"unreachable with {SECRET}")

    def no_token() -> str:
        raise CallerTokenError(f"cannot read {SECRET}")

    for answer in (run(strike, ride), run(strike, ride, transport=refused), run(strike, ride, token=no_token),
                   run(strike, ride, transport=lambda _r: Reply(500, {"error": SECRET}))):
        assert SECRET not in repr(answer)
        assert SECRET not in json.dumps([answer.lines, [vars(s) for s in answer.sent]])
        assert (answer.struck == "") is (answer.again is None)
    assert any(ln.startswith("WARN gateway(sessions)") for ln in run(strike, ride, transport=refused).lines)


def test_a_pod_that_has_not_ended_releases_nothing_and_blocks_the_round() -> None:
    answer = run(Outcome(True, "harness-death", STRIKE), Ride("issue-42"), phase="Running")
    assert [s.method for s in answer.sent] == ["POST"] and answer.again is None and answer.blocked == "the pod has not ended"


def test_a_pod_read_that_fails_releases_nothing_and_blocks_the_round() -> None:
    from launch.same_key import PodReadError

    def read(_n: str, _p: str) -> str:
        raise PodReadError("no")

    answer = OutcomeReport(Gateway({"world": "gw-outcome-strike"}), lambda: SECRET, read).report(
        Outcome(True, "harness-death", STRIKE), Ride("issue-42"), Admission(0, {"GW_SESSION_ID": "0123abcd"}), BASE, BIND)
    assert [s.method for s in answer.sent] == ["POST"] and answer.again is None and answer.blocked == "the pod has not ended"


LOG = "starting\nAGENT_RUN_STATS " + json.dumps({"exit_status": "harness-death", "error_class": ""})


def chained(log: str, world: str):
    outcome = classify(log, "opencode", Pod("Succeeded"))
    return run(outcome, Ride("issue-42"), world=world)


def test_chain_from_a_log_a_harness_death_is_reported_released_and_tried_again() -> None:
    answer = chained(LOG, "gw-outcome-strike")
    assert [(s.method, s.body) for s in answer.sent] == [("POST", {"class": "harness-death"}), ("DELETE", None)]
    assert answer.again == 2


def test_chain_from_a_log_a_later_clean_stats_line_is_reported_clean_and_not_tried_again() -> None:
    answer = chained(LOG + "\nAGENT_RUN_STATS " + json.dumps({"exit_status": "clean", "error_class": ""}), "gw-outcome-clean")
    assert [(s.method, s.body) for s in answer.sent] == [("POST", {"class": "clean"}), ("DELETE", None)]
    assert answer.again is None
