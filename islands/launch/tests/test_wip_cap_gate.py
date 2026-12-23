"""Gate checks of the WIP-cap cases — carry no rule() label."""

from __future__ import annotations

import test_wip_cap_cases as cases
import test_wip_cap_read_cases as read_cases
from launch.directive import Deferral
from launch.duplicate import Clear, Refusal
from launch.wip_cap import (
    CAP_LINE,
    DEFAULT_LIMIT,
    GRACE_S,
    check_wip_cap,
    holds_slot,
    live_pod_count,
    pods_call,
    read_wip_cap,
    wip_limit,
)

NOW = cases.NOW


def _params(fn):
    mark = fn.pytestmark[0]
    return mark.args[1]


def test_every_case_is_a_row_and_carries_the_rule() -> None:
    cap, pods = _params(cases.test_the_cap), _params(cases.test_which_pods_hold_a_slot)
    assert [p.id for p in cap] == cases.CAP_IDS == ["fu042-wip-cap", "below the cap"]
    assert [p.id for p in pods] == cases.POD_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in [*cap, *pods])
    assert len(set(cases.POD_IDS)) == 25 and not set(cases.POD_IDS) & set(cases.CAP_IDS)
    assert all(r["world"] == "launcher-vars" for r in cases.POD_ROWS)
    cells = [r["holds_slot?"] for r in cases.POD_ROWS]
    assert cells.count("yes") == 15 and cells.count("no") == 10


def test_the_cap_line() -> None:
    text = (
        "PREFLIGHT REFUSED: 4 agent pod(s) Running in ns n ≥ WIP limit 3"
        " (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch)."
    )
    assert CAP_LINE.format(live=4, namespace="n", limit=3) == text
    assert check_wip_cap("n", 4, 3) == Refusal(3, text)
    assert check_wip_cap("n", 3, 3).rc == 3
    assert check_wip_cap("n", 2, 3) == Clear(None)
    assert check_wip_cap("n", 0, 1) == Clear(None)
    assert GRACE_S == 30


def test_the_count() -> None:
    pods = {"items": [cases.pod_of(r) for r in cases.POD_ROWS]}
    assert live_pod_count(pods, NOW) == 15
    assert live_pod_count({"items": []}, NOW) == 0
    assert [holds_slot(p, NOW) for p in pods["items"]] == [r["holds_slot?"] == "yes" for r in cases.POD_ROWS]


def test_the_pod_list_and_the_limit_rows() -> None:
    params = _params(read_cases.test_the_pod_list_and_the_limit)
    assert [p.id for p in params] == read_cases.CASE_IDS == [r.id for r in read_cases.ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    ids = read_cases.CASE_IDS
    assert len(set(ids)) == 23 and not set(ids) & {*cases.CAP_IDS, *cases.POD_IDS}
    assert all(r["world"] == "launcher-vars" for r in read_cases.ROWS)
    cells = [r["rc?"] for r in read_cases.ROWS]
    assert cells.count("3") == 11 and cells.count("continues") == 4 and cells.count("0 (deferred)") == 8
    assert [holds_slot(read_cases.STATED[k], read_cases.NOW) for k in "RPSW"] == [True, True, False, False]


def test_the_pod_read_and_the_limit() -> None:
    assert pods_call("n") == "kubectl -n n get pods -l app=agent-session,project=n -o json"
    assert DEFAULT_LIMIT == 1
    values = (None, "", "0", "1", "3", "03", "many", "-2", " 3", "2.5", 3)
    assert [wip_limit(v) for v in values] == [1, 1, 1, 1, 3, 3, 1, 1, 1, 1, 1]
    line = (
        "→ dispatch deferred — agent-pod list unreadable"
        " (kubectl -n n get pods -l app=agent-session,project=n -o json),"
        " cannot run the WIP cap (FU-042) — the next pass retries"
    )
    for answer in ([], "text", None, {"items": None}):
        assert read_wip_cap("n", "3", lambda _c, a=answer: a, NOW) == Deferral(0, line)
    for items in (["text"], [7], [None], [{}, "text"]):
        assert read_wip_cap("n", "3", lambda _c, i=items: {"items": i}, NOW) == Deferral(0, line)
    assert read_wip_cap("n", "3", lambda _c: {"items": [{}]}, NOW) == Clear(None)
