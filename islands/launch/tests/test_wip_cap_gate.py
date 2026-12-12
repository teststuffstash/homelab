"""Gate checks of the WIP-cap cases — carry no rule() label."""

from __future__ import annotations

import test_wip_cap_cases as cases
from launch.duplicate import Clear, Refusal
from launch.wip_cap import CAP_LINE, GRACE_S, check_wip_cap, holds_slot, live_pod_count

NOW = cases.NOW


def _params(fn):
    mark = fn.pytestmark[0]
    return mark.args[1]


def test_every_case_is_a_row_and_carries_the_rule() -> None:
    cap, pods = _params(cases.test_the_cap), _params(cases.test_which_pods_hold_a_slot)
    assert [p.id for p in cap] == cases.CAP_IDS == ["fu042-wip-cap", "below the cap"]
    assert [p.id for p in pods] == cases.POD_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in [*cap, *pods])
    assert len(set(cases.POD_IDS)) == 11 and not set(cases.POD_IDS) & set(cases.CAP_IDS)
    assert all(r["world"] == "launcher-vars" for r in cases.POD_ROWS)
    cells = [r["holds_slot?"] for r in cases.POD_ROWS]
    assert cells.count("yes") == 6 and cells.count("no") == 5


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
    assert live_pod_count(pods, NOW) == 6
    assert live_pod_count({"items": []}, NOW) == 0
    assert [holds_slot(p, NOW) for p in pods["items"]] == [r["holds_slot?"] == "yes" for r in cases.POD_ROWS]
