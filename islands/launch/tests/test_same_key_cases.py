"""The 15 LAUNCH-ADMIT-LAUNCHER rows of "A live same-key holder" (homelab#3713).

One case per page row; id = the row's description cell. `world`, `knobs`, `pod`, `sessions`,
`list_read?`, `request?`, `rc?` and `holder_line?` are read from the page at collection and
interpreted here (the page's legend says what each cell means). The gateway's answers are worlds
loaded through the strict reader — `gw-list` changed only by what the `sessions` cell says, on the
whole body, never a second file. Every request sent is validated against the supplier's `post.input`.
"""

from __future__ import annotations

import copy
import re
from datetime import UTC, datetime, timedelta

import allure
import pytest

from conftest import rule
from launch.gateway_admit import Reply, Request, TransportError
from launch.launcher_admission import DEFAULT_GATEWAY_URL, Asked, LauncherAdmission, Riding
from launch.same_key import PodReadError
from page import Row, table_under
from test_admit_cases import _request_validator
from test_launcher_cases import OK_TOKEN
from worlds import load_stack_world, load_world, validate_body

ROWS = {r.id: r for r in table_under("A live same-key holder")}
CASE_IDS = [
    "a fresh key asks the gateway",
    "a running pod of the same key is reported, not launched again",
    "a pending pod is a live holder",
    "a succeeded pod is no holder, and the list is not read",
    "a failed pod is no holder",
    "a launch admitted and not yet at its pod create is reported",
    "a session 299 s old with no pod is still a launch in progress",
    "at 300 s an active session with no pod is a leak, and the request goes out",
    "another pod's session of the same task is no holder",
    "a released session is no holder",
    "another attempt's session is no holder",
    "a pod read that fails falls through to the list",
    "with the pod unreadable a session holds whatever its age",
    "a list answered 503 is no holder",
    "a list read that gets no answer is no holder, and the request's own answer decides",
]
CASES = {i: ROWS[i] for i in CASE_IDS if i in ROWS}

POD = "agent-homelab-issue-42-r1"
CREATED = datetime(2026, 11, 1, 12, 0, 0, tzinfo=UTC)


class Gateway:
    """Injected transport: answers `GET /sessions?task=` and `POST /sessions` from the row's worlds."""

    def __init__(self, list_reply, post_reply):
        self.list_reply, self.post_reply, self.requests = list_reply, post_reply, []

    def __call__(self, req: Request) -> Reply:
        self.requests.append(req)
        reply = self.list_reply if req.method == "GET" else self.post_reply
        if req.method == "DELETE":
            return Reply(200, {"released_at": "2026-11-01T15:00:00Z"})
        if reply is None:
            raise TransportError("the row gives no answer")
        return Reply(reply[0], copy.deepcopy(reply[1]))

    def of(self, method):
        return [r for r in self.requests if r.method == method]


def _knobs(cell: str) -> dict[str, str]:
    return {} if cell == "—" else dict(kv.split("=", 1) for kv in cell.split(", "))


def _list_reply(row: Row, worlds: list[str]):
    """(status, body) the list read gets, or None when the transport raises."""
    cell = row["sessions"]
    if cell == "—":
        return 200, {"sessions": []}
    if cell == "503":
        err = load_world("gw-error")
        return err.get("status"), err.get("body")
    if cell == "no answer":
        return None
    assert cell.startswith("the gw-list row") and "gw-list" in worlds, cell
    world = load_world("gw-list")
    body = copy.deepcopy(world.get("body"))
    session = body["sessions"][0]
    if m := re.search(r"bound to (\S+?)(?:,|$)", cell):
        namespace, serviceaccount, pod = m.group(1).split("/")
        session["bind"] = {"namespace": namespace, "serviceaccount": serviceaccount, "pod": pod}
    if "state: released" in cell:
        session.update(state="released", released_at="2026-11-01T12:00:10Z", release_reason="released")
    assert validate_body(world, body) == [], body  # the changed body still validates
    return world.get("status"), body


def _age(row: Row) -> int:
    m = re.search(r"(\d+) s old", row["sessions"])
    return int(m.group(1)) if m else 0


def _pod_read(cell: str):
    calls = []

    def read(namespace, name):
        calls.append((namespace, name))
        if cell == "unreadable":
            raise PodReadError("the pod read fails")
        return None if cell == "none" else cell

    return read, calls


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-ADMIT-LAUNCHER"), id=i) for i in CASES])
def test_same_key(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    worlds = row["world"].split(" · ")
    knobs = _knobs(row["knobs"])
    post_reply = None
    if "gw-dispatch-bound" in worlds:
        dispatch = load_world("gw-dispatch-bound")
        post_reply = (dispatch.get("status"), dispatch.get("body"))
    gw = Gateway(_list_reply(row, worlds), post_reply)
    read, pod_calls = _pod_read(row["pod"])
    now = (CREATED + timedelta(seconds=_age(row))).strftime("%Y-%m-%dT%H:%M:%SZ")
    stack = load_stack_world("stack-platform").get("row")
    adm = LauncherAdmission(gw, lambda _p: OK_TOKEN, lambda _sa: "unused", read_pod=read, now=lambda: now)
    with allure.step(f"given world {row['world']}, knobs {knobs}, pod {row['pod']}, sessions {row['sessions']}"):
        result = adm.ask(knobs, stack, "homelab", "issue-42", round="1", run="r")

    with allure.step(f"then the pod of the name was read, and the list read? {row['list_read?']}"):
        assert pod_calls == [("homelab", POD)]
        gets = gw.of("GET")
        assert len(gets) == (1 if row["list_read?"] == "yes" else 0)
        base = DEFAULT_GATEWAY_URL
        assert gets == [Request("GET", "/sessions?task=issue-42", {"Authorization": f"Bearer {OK_TOKEN}"}, None, base)] \
            or row["list_read?"] == "no"
        if gets:  # the list is read before any request
            assert gw.requests[0] is gets[0]
    with allure.step(f"then request? {row['request?']}"):
        posts = gw.of("POST")
        if row["request?"] == "no request":
            assert posts == [] and gw.of("DELETE") == []
        else:
            assert len(posts) == 1, "one POST /sessions per admission"
            assert list(_request_validator().iter_errors(posts[0].body)) == []
            assert posts[0].body["bind"] == {"namespace": "homelab", "serviceaccount": "agentstack-worker", "pod": POD}
            if m := re.search(r"attempt: (\d+)", row["request?"]):
                assert posts[0].body["attempt"] == int(m.group(1))
    with allure.step(f"then exit {row['rc?']} and holder line {row['holder_line?']}"):
        assert result.exit == int(row["rc?"])
        if row["holder_line?"] == "—":
            assert isinstance(result, Asked)
        else:
            assert isinstance(result, Riding) and result.stderr == row["holder_line?"]
            assert result.stderr.startswith("→ already riding — ") and "\n" not in result.stderr


def test_fallback_exit_does_not_change_a_holder_report() -> None:
    """Unlabelled (the page says `unverified — no row`): a holder exits 0 whatever the fallback exit."""
    stack = load_stack_world("stack-platform").get("row")
    gw = Gateway(None, None)
    adm = LauncherAdmission(gw, lambda _p: OK_TOKEN, lambda _sa: "unused", read_pod=lambda _n, _p: "Running")
    result = adm.ask({"AGENT_GATEWAY_FALLBACK_EXIT": "75"}, stack, "homelab", "issue-42", round="1", run="r")
    assert isinstance(result, Riding) and result.exit == 0 and gw.requests == []


@pytest.mark.parametrize("task", ["retro-r10", "intake-3", ""])
def test_a_clock_named_launch_is_not_checked(task) -> None:
    """Unlabelled (the page says `unverified — no row`): no pod read, no list read; the request goes out."""
    dispatch = load_world("gw-dispatch-bound")
    gw = Gateway(None, (dispatch.get("status"), dispatch.get("body")))
    calls = []
    adm = LauncherAdmission(gw, lambda _p: OK_TOKEN, lambda _sa: "unused",
                            read_pod=lambda n, p: calls.append((n, p)))
    stack = load_stack_world("stack-platform").get("row")
    result = adm.ask({}, stack, "homelab", task, round="1", run="r")
    assert isinstance(result, Asked) and calls == [] and [r.method for r in gw.requests] == ["POST"]
