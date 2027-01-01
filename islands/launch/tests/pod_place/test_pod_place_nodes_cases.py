"""The 15 rows of LAUNCH-PLACE-NODES "Which nodes, and which names stay home" — one case per row, id = the row's description."""

from __future__ import annotations

import json

import allure
import jsonschema
import pytest
from pod_place_rows import NODE_ROWS, claim, parts, text

from conftest import SPECS, rule
from launch.pod_place import pod_place

SCHEMA = json.loads((SPECS / "pod-place.schema.json").read_text(encoding="utf-8"))
TOLERATION = {"key": "homelab.io/ephemeral", "operator": "Equal", "value": "true", "effect": "NoSchedule"}


def _expressions(affinity: dict | None) -> list[str] | None:
    if affinity is None:
        return None
    terms = affinity["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"]
    assert len(terms) == 1, "two terms would mean `or`"
    names = {"In": "in", "NotIn": "not in"}
    return [f"{e['key']} {names[e['operator']]} {', '.join(e['values'])}" for e in terms[0]["matchExpressions"]]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PLACE-NODES"), id=i) for i in NODE_ROWS])
def test_which_nodes_and_which_names_stay_home(case_id: str) -> None:
    row = NODE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    nodes = text(row["large_nodes"])
    avoided = text(row["avoid_nodes"])
    given = (("AGENT_LARGE_RIDE_NODES", nodes), ("AGENT_RIDE_AVOID_NODES", avoided))
    knobs = {name: value for name, value in given if value is not None}
    with allure.step(f"given harness {row['harness']}, class {row['class']}, large_nodes {row['large_nodes']}, avoid_nodes {row['avoid_nodes']}"):
        place = pod_place(None, claim(row["class"], row["enforce"], row["profile"]), row["harness"], False, knobs)
    with allure.step("then the pod tolerates the ride nodes' taint"):
        assert place.tolerations == [TOLERATION]
    with allure.step(f"then the affinity is {row['affinity?']}"):
        expected = None if row["affinity?"] == "none" else parts(row["affinity?"], " and ")
        got = _expressions(place.affinity)
        assert got == expected
    with allure.step(f"then the host aliases are {row['aliases?']}"):
        if row["aliases?"] == "none":
            assert place.host_aliases is None
        else:
            assert place.host_aliases is not None
            assert [e["hostnames"] for e in place.host_aliases] == [parts(e) for e in parts(row["aliases?"], "; ")]
            assert {e["ip"] for e in place.host_aliases} == {"127.0.0.1"}
    with allure.step("then the answer validates against pod-place.schema.json"):
        jsonschema.validate(place.schema(), SCHEMA)
