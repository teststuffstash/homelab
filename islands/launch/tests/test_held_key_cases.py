"""The four LAUNCH-ADMIT-LAUNCHER rows of "A key the gateway holds" (homelab#5212).

One case per page row; id = the row's description cell. `world`, `knobs`, `reply`, `calls?`, `rc?` and
`refusal?` are read from the page at collection. The gateway's answer is the row's status and error code in
the error envelope of world `gw-error` (its message), validated against the supplier's `error_envelope` and
its `errors` table. A pod read or a session list asked for by the admission fails the case.
"""

from __future__ import annotations

import re

import allure
import jsonschema
import pytest

from conftest import rule
from launch.gateway_admit import Reply, Request
from launch.launcher_admission import Asked, LauncherAdmission
from page import Row, table_under
from test_launcher_cases import OK_TOKEN
from worlds import load_stack_world, load_world, supplier_schema

ROWS = {r.id: r for r in table_under("A key the gateway holds")}
CASE_IDS = [
    "a held key is refused",
    "a wrapper's fallback exit does not take a held key",
    "a 409 with another code is a fail-closed",
    "a held key under a long message is still held",
]
CASES = {i: ROWS[i] for i in CASE_IDS if i in ROWS}


def _knobs(cell: str) -> dict[str, str]:
    return {} if cell == "—" else dict(kv.split("=", 1) for kv in cell.split(", "))


def _reply(row: Row) -> Reply:
    m = re.fullmatch(r"(\d+) ([a-z-]+)(?:, with a message of (\d+) x)?", row["reply"])
    assert m, row["reply"]
    status, code = int(m[1]), m[2]
    message = "x" * int(m[3]) if m[3] else load_world("gw-error").get("body", "error", "message")
    body = {"error": {"code": code, "message": message}}
    schema = supplier_schema()
    jsonschema.validate(body, schema["$defs"]["error_envelope"])
    assert schema["errors"][code]["status"] == status
    return Reply(status, body)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-ADMIT-LAUNCHER"), id=i) for i in CASES])
def test_held_key(case_id: str) -> None:
    row = ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["world"].split(" · ") == ["stack-platform", "gw-error"]
    knobs = _knobs(row["knobs"])
    requests: list[Request] = []

    def gateway(req: Request) -> Reply:
        requests.append(req)
        assert req.method == "POST", f"the admission made a {req.method} {req.path}: no pod read, no session list"
        return _reply(row)

    stack = load_stack_world("stack-platform").get("row")
    with allure.step(f"given reply {row['reply']}, knobs {knobs}"):
        result = LauncherAdmission(gateway, lambda _p: OK_TOKEN, lambda _sa: "unused").ask(
            knobs, stack, "homelab", "issue-42", round="1", run="r")
    with allure.step(f"then the calls are {row['calls?']}"):
        assert [f"{r.method} {r.path}" for r in requests] == [row["calls?"]]
    with allure.step(f"then exit {row['rc?']} and refusal {row['refusal?']}"):
        assert isinstance(result, Asked) and result.exit == int(row["rc?"])
        assert result.refusal == (None if row["refusal?"] == "—" else row["refusal?"])
        assert any("FAIL CLOSED" in ln for ln in result.admission.stderr)  # the admission's own line, every row
